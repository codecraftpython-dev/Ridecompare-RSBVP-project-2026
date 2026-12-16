"""Server-side geocoding and location search service (Google Places API New / Nominatim)."""

from __future__ import annotations

import re
import time
from typing import Any
import requests

from ridecompare.services.cache import TTLCache
from ridecompare.services.feasibility_service import extract_place_country
from ridecompare.services.geo_validation import CoordinateValidationError, validate_coordinates

_VALID_PLACE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,256}$")
_VALID_SESSION_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_GENERIC_PLACE_TYPES = {"point_of_interest", "establishment", "geocode", "political"}


class LocationValidationError(ValueError):
    """Raised when a search query or place identifier fails input validation."""


class LocationTimeoutError(TimeoutError):
    """Raised when the upstream geocoding provider times out."""


class LocationProviderError(RuntimeError):
    """Raised when the upstream geocoding provider returns an error or invalid payload."""

    http_status: int = 502
    error_type: str = "provider_error"


class LocationRateLimitError(LocationProviderError):
    """Raised when Google Places / Nominatim rate limits or transient QPS limits trigger."""

    http_status: int = 429
    error_type: str = "rate_limit"


class LocationQuotaError(LocationProviderError):
    """Raised when upstream billing or project quota prevents location lookup."""

    http_status: int = 503
    error_type: str = "quota_error"


class LocationAuthError(LocationProviderError):
    """Raised when Google Places API key / API enablement authorization fails."""

    http_status: int = 502
    error_type: str = "auth_error"


class LocationService:
    """Provider-configurable geocoding client with coordinate validation and caching."""

    def __init__(
        self,
        provider: str = "nominatim",
        base_url: str = "https://nominatim.openstreetmap.org",
        google_base_url: str = "https://places.googleapis.com",
        google_api_key: str = "",
        user_agent: str = "RideCompare-RSBVP/1.0",
        timeout_seconds: float = 8.0,
        cache_ttl_seconds: int = 300,
        max_results: int = 6,
        session: requests.Session | None = None,
        rate_limit_backoff_seconds: float = 0.35,
    ) -> None:
        self.provider = (provider or "nominatim").strip().lower()
        self.base_url = base_url.rstrip("/")
        self.google_base_url = google_base_url.rstrip("/")
        self.google_api_key = (google_api_key or "").strip()
        self.user_agent = (user_agent or "").strip() or "RideCompare-RSBVP/1.0"
        self.timeout_seconds = float(timeout_seconds)
        self.max_results = max(1, min(int(max_results), 10))
        self.rate_limit_backoff_seconds = max(0.0, float(rate_limit_backoff_seconds))
        self._cache = TTLCache(ttl_seconds=cache_ttl_seconds, max_size=256)
        self._session = session or requests.Session()

    def _is_google(self) -> bool:
        return self.provider in ("google", "google_places", "places")

    def _validate_query(self, query: str) -> str:
        cleaned = (query or "").strip()
        if not cleaned:
            raise LocationValidationError("Search query parameter 'q' cannot be empty.")
        if len(cleaned) < 2:
            raise LocationValidationError("Search query must contain at least 2 characters.")
        if len(cleaned) > 200:
            raise LocationValidationError("Search query is too long (maximum 200 characters).")
        return cleaned

    def search(self, query: str, limit: int | None = None) -> list[dict[str, Any]]:
        """Search geographical locations with coordinates via the configured provider."""
        cleaned = self._validate_query(query)
        effective_limit = self.max_results if limit is None else max(1, min(int(limit), 10))
        cache_key = f"search:{self.provider}:{cleaned.lower()}:{effective_limit}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        if self._is_google():
            results = self._search_google_places(cleaned, effective_limit)
        elif self.provider == "nominatim":
            results = self._search_nominatim(cleaned, effective_limit)
        else:
            raise LocationProviderError(f"Unsupported geocoding provider: '{self.provider}'.")

        self._cache.set(cache_key, results)
        return results

    @staticmethod
    def _validate_session_token(session_token: str | None) -> str | None:
        if session_token is None:
            return None
        cleaned = str(session_token).strip()
        if not cleaned:
            return None
        if not _VALID_SESSION_TOKEN_RE.match(cleaned):
            raise LocationValidationError("Invalid 'session_token' format.")
        return cleaned

    def autocomplete(
        self,
        query: str,
        limit: int | None = None,
        session_token: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return type-ahead location suggestions (coordinates resolved on selection if needed)."""
        cleaned = self._validate_query(query)
        cleaned_token = self._validate_session_token(session_token)
        effective_limit = self.max_results if limit is None else max(1, min(int(limit), 10))
        cache_key = f"autocomplete:{self.provider}:{cleaned.lower()}:{effective_limit}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        if self._is_google():
            results = self._autocomplete_google_places(
                cleaned, effective_limit, session_token=cleaned_token
            )
        elif self.provider == "nominatim":
            results = self._search_nominatim(cleaned, effective_limit)
        else:
            raise LocationProviderError(f"Unsupported geocoding provider: '{self.provider}'.")

        self._cache.set(cache_key, results)
        return results

    def get_place_details(
        self,
        place_id: str,
        session_token: str | None = None,
    ) -> dict[str, Any]:
        """Resolve a Google Place ID to validated coordinates and formatted display name."""
        cleaned_id = (place_id or "").strip()
        if not cleaned_id:
            raise LocationValidationError("Parameter 'place_id' cannot be empty.")
        if not _VALID_PLACE_ID_RE.match(cleaned_id):
            raise LocationValidationError("Invalid 'place_id' format.")
        cleaned_token = self._validate_session_token(session_token)
        if not self._is_google():
            raise LocationProviderError("Place details lookup requires Google Places provider.")

        cache_key = f"details:{self.provider}:{cleaned_id}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        self._require_google_key()
        url = f"{self.google_base_url}/v1/places/{cleaned_id}"
        headers = {
            "X-Goog-Api-Key": self.google_api_key,
            "X-Goog-FieldMask": (
                "id,displayName,formattedAddress,location,primaryType,types,addressComponents"
            ),
            "Accept": "application/json",
        }
        req_params: dict[str, str] = {"languageCode": "en"}
        if cleaned_token:
            req_params["sessionToken"] = cleaned_token
        try:
            response = self._session.get(
                url,
                params=req_params,
                headers=headers,
                timeout=self.timeout_seconds,
            )
        except requests.Timeout as exc:
            raise LocationTimeoutError("Place details lookup timed out while contacting Google Places.") from exc
        except requests.RequestException as exc:
            raise LocationProviderError("Place details request failed while contacting Google Places.") from exc

        payload = self._parse_google_response(response, context="Place details")
        normalized = self._normalize_google_place(payload)
        if normalized is None:
            raise LocationProviderError("Google Places did not return valid coordinates for the selected place.")

        self._cache.set(cache_key, normalized)
        return normalized

    def _require_google_key(self) -> None:
        if not self.google_api_key:
            raise LocationAuthError("Google Maps server API key is not configured.")

    def _parse_google_response(self, response: requests.Response, context: str) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            if response.status_code == 429:
                raise LocationRateLimitError(
                    f"{context} rate limit reached. Please pause briefly and try again."
                ) from exc
            if response.status_code >= 400:
                if response.status_code in (401, 403):
                    raise LocationAuthError(
                        "Google Places API key authorization failed. Check API key restrictions and enabled APIs."
                    ) from exc
                raise LocationProviderError(f"Google Places returned HTTP {response.status_code}.") from exc
            raise LocationProviderError("Google Places returned invalid JSON.") from exc

        if not isinstance(payload, dict):
            if response.status_code == 429:
                raise LocationRateLimitError(
                    f"{context} rate limit reached. Please pause briefly and try again."
                )
            raise LocationProviderError("Unexpected Google Places response format.")

        if response.status_code >= 400 or (isinstance(payload.get("error"), dict) and payload["error"]):
            err_obj = payload.get("error") if isinstance(payload.get("error"), dict) else {}
            err_msg = str(err_obj.get("message") or "").strip()
            err_status = str(err_obj.get("status") or "").strip().upper()
            reasons: list[str] = []
            quota_limits: list[str] = []
            quota_units: list[str] = []
            quota_values: list[str] = []
            for d in (err_obj.get("details") or []):
                if not isinstance(d, dict):
                    continue
                if d.get("reason"):
                    reasons.append(str(d["reason"]).upper())
                meta = d.get("metadata")
                if isinstance(meta, dict):
                    if meta.get("quota_limit"):
                        quota_limits.append(str(meta["quota_limit"]))
                    if meta.get("quota_unit"):
                        quota_units.append(str(meta["quota_unit"]))
                    if meta.get("quota_limit_value"):
                        quota_values.append(str(meta["quota_limit_value"]))

            msg_lower = err_msg.lower()
            is_daily_quota = (
                "per day" in msg_lower
                or any("perday" in q.lower() for q in quota_limits)
                or any(u.lower().startswith("1/d") for u in quota_units)
            )
            if is_daily_quota:
                limit_note = f" ({quota_values[0]}/day limit)" if quota_values else ""
                raise LocationQuotaError(
                    f"Google Places daily quota exceeded{limit_note}. Increase the Places API quota in Google Cloud Console or try again after the daily reset."
                )

            if (
                response.status_code == 429
                or err_status == "RESOURCE_EXHAUSTED"
                or "RATE_LIMIT_EXCEEDED" in reasons
                or "OVER_QUERY_LIMIT" in err_msg.upper()
                or "rate limit" in msg_lower
            ):
                if "billing" in msg_lower:
                    raise LocationQuotaError(
                        "Google Places billing is not enabled or billing quota is exhausted."
                    )
                if "quota" in msg_lower and "rate" not in msg_lower:
                    raise LocationQuotaError(
                        "Google Places quota limit reached. Check Cloud project quota settings."
                    )
                raise LocationRateLimitError(
                    f"{context} rate limit reached. Please pause briefly and try again."
                )

            if "billing" in msg_lower or "BILLING_DISABLED" in reasons:
                raise LocationQuotaError(
                    "Google Places billing is not enabled for this Google Cloud project."
                )

            if (
                response.status_code in (401, 403)
                or err_status in ("UNAUTHENTICATED", "PERMISSION_DENIED")
                or "API_KEY_INVALID" in reasons
                or "api key" in msg_lower
            ):
                raise LocationAuthError(
                    "Google Places authorization failed. Check server API key validity and Places API (New) enablement."
                )

            raise LocationProviderError(
                err_msg or f"Google Places returned HTTP {response.status_code}."
            )

        return payload

    def _search_google_places(self, query: str, limit: int) -> list[dict[str, Any]]:
        """Query Places API (New) Text Search endpoint and normalize results."""
        self._require_google_key()
        url = f"{self.google_base_url}/v1/places:searchText"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.google_api_key,
            "X-Goog-FieldMask": (
                "places.id,places.displayName,places.formattedAddress,"
                "places.location,places.primaryType,places.types,places.addressComponents"
            ),
            "Accept": "application/json",
        }
        body = {
            "textQuery": query,
            "maxResultCount": limit,
            "languageCode": "en",
        }

        try:
            response = self._session.post(
                url,
                json=body,
                headers=headers,
                timeout=self.timeout_seconds,
            )
        except requests.Timeout as exc:
            raise LocationTimeoutError("Location search timed out while contacting Google Places.") from exc
        except requests.RequestException as exc:
            raise LocationProviderError("Location search failed while contacting Google Places.") from exc

        payload = self._parse_google_response(response, context="Google Places search")
        raw_places = payload.get("places")
        if raw_places is None:
            return []
        if not isinstance(raw_places, list):
            raise LocationProviderError("Unexpected Google Places search response format.")

        normalized: list[dict[str, Any]] = []
        for item in raw_places:
            entry = self._normalize_google_place(item)
            if entry is not None:
                normalized.append(entry)
        return normalized

    def _autocomplete_google_places(
        self,
        query: str,
        limit: int,
        session_token: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query Places API (New) Autocomplete endpoint with session token and controlled single retry."""
        self._require_google_key()
        url = f"{self.google_base_url}/v1/places:autocomplete"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.google_api_key,
            "Accept": "application/json",
        }
        body: dict[str, Any] = {
            "input": query,
            "languageCode": "en",
        }
        if session_token:
            body["sessionToken"] = session_token

        max_attempts = 2
        payload: dict[str, Any] | None = None
        for attempt in range(max_attempts):
            try:
                response = self._session.post(
                    url,
                    json=body,
                    headers=headers,
                    timeout=self.timeout_seconds,
                )
            except requests.Timeout as exc:
                raise LocationTimeoutError(
                    "Location autocomplete timed out while contacting Google Places."
                ) from exc
            except requests.RequestException as exc:
                raise LocationProviderError(
                    "Location autocomplete failed while contacting Google Places."
                ) from exc

            try:
                payload = self._parse_google_response(
                    response, context="Google Places autocomplete"
                )
                break
            except LocationRateLimitError:
                if attempt + 1 < max_attempts:
                    if self.rate_limit_backoff_seconds > 0:
                        time.sleep(self.rate_limit_backoff_seconds)
                    continue
                raise

        assert payload is not None
        suggestions = payload.get("suggestions")
        if suggestions is None:
            return []
        if not isinstance(suggestions, list):
            raise LocationProviderError("Unexpected Google Places autocomplete response format.")

        normalized: list[dict[str, Any]] = []
        for suggestion in suggestions:
            if not isinstance(suggestion, dict):
                continue
            prediction = suggestion.get("placePrediction")
            if not isinstance(prediction, dict):
                continue

            place_id = str(prediction.get("placeId") or "").strip()
            if not place_id:
                continue

            text_obj = prediction.get("text") if isinstance(prediction.get("text"), dict) else {}
            structured = (
                prediction.get("structuredFormat")
                if isinstance(prediction.get("structuredFormat"), dict)
                else {}
            )
            main_obj = structured.get("mainText") if isinstance(structured.get("mainText"), dict) else {}
            sec_obj = (
                structured.get("secondaryText")
                if isinstance(structured.get("secondaryText"), dict)
                else {}
            )

            main_text = str(main_obj.get("text") or "").strip()
            secondary_text = str(sec_obj.get("text") or "").strip()
            display_name = str(text_obj.get("text") or "").strip() or (
                f"{main_text}, {secondary_text}" if main_text and secondary_text else main_text
            )
            if not display_name:
                continue

            entry: dict[str, Any] = {
                "place_id": place_id,
                "display_name": display_name,
                "main_text": main_text or display_name,
                "secondary_text": secondary_text,
            }
            place_type = self._pick_place_type(None, prediction.get("types"))
            if place_type:
                entry["place_type"] = place_type

            normalized.append(entry)
            if len(normalized) >= limit:
                break

        return normalized

    def _normalize_google_place(self, item: Any) -> dict[str, Any] | None:
        if not isinstance(item, dict):
            return None

        loc = item.get("location")
        if not isinstance(loc, dict):
            return None

        try:
            lat, lon = validate_coordinates(loc.get("latitude"), loc.get("longitude"), label="place result")
        except CoordinateValidationError:
            return None

        display_obj = item.get("displayName") if isinstance(item.get("displayName"), dict) else {}
        short_name = str(display_obj.get("text") or "").strip()
        formatted_address = str(item.get("formattedAddress") or "").strip()

        if short_name and formatted_address:
            if formatted_address.lower().startswith(short_name.lower()):
                display_name = formatted_address
            else:
                display_name = f"{short_name}, {formatted_address}"
        else:
            display_name = short_name or formatted_address

        if not display_name:
            return None

        entry: dict[str, Any] = {
            "display_name": display_name,
            "latitude": round(lat, 6),
            "longitude": round(lon, 6),
        }
        if short_name:
            entry["name"] = short_name
        if formatted_address:
            entry["formatted_address"] = formatted_address
        place_id = str(item.get("id") or "").strip()
        if place_id:
            entry["place_id"] = place_id

        place_type = self._pick_place_type(item.get("primaryType"), item.get("types"))
        if place_type:
            entry["place_type"] = place_type

        country_code, country_name = extract_place_country(
            {
                "addressComponents": item.get("addressComponents"),
                "formatted_address": formatted_address,
                "display_name": display_name,
            }
        )
        if country_code:
            entry["country_code"] = country_code
        if country_name:
            entry["country"] = country_name

        return entry

    @staticmethod
    def _pick_place_type(primary_type: Any, types: Any) -> str | None:
        if primary_type:
            return str(primary_type).replace("_", " ")
        if isinstance(types, list):
            for t in types:
                t_str = str(t or "").strip()
                if t_str and t_str not in _GENERIC_PLACE_TYPES:
                    return t_str.replace("_", " ")
            if types and types[0]:
                return str(types[0]).replace("_", " ")
        return None

    def _search_nominatim(self, query: str, limit: int) -> list[dict[str, Any]]:
        """Query OpenStreetMap Nominatim search endpoint and normalize results."""
        url = f"{self.base_url}/search"
        params = {
            "q": query,
            "format": "jsonv2",
            "addressdetails": 1,
            "limit": limit,
        }
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }

        try:
            response = self._session.get(
                url,
                params=params,
                headers=headers,
                timeout=self.timeout_seconds,
            )
        except requests.Timeout as exc:
            raise LocationTimeoutError("Location search timed out while contacting geocoding service.") from exc
        except requests.RequestException as exc:
            raise LocationProviderError(f"Geocoding request failed: {exc}") from exc

        if response.status_code == 429:
            raise LocationProviderError("Geocoding provider rate limit reached. Please try again shortly.")
        if response.status_code >= 400:
            raise LocationProviderError(f"Geocoding provider returned HTTP {response.status_code}.")

        try:
            raw_items = response.json()
        except ValueError as exc:
            raise LocationProviderError("Geocoding provider returned invalid JSON.") from exc

        if not isinstance(raw_items, list):
            raise LocationProviderError("Unexpected geocoding response format.")

        normalized: list[dict[str, Any]] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            display_name = str(item.get("display_name") or "").strip()
            if not display_name:
                continue
            try:
                lat, lon = validate_coordinates(item.get("lat"), item.get("lon"), label="geocoding result")
            except CoordinateValidationError:
                continue

            entry: dict[str, Any] = {
                "display_name": display_name,
                "latitude": round(lat, 6),
                "longitude": round(lon, 6),
            }
            place_type = item.get("type") or item.get("addresstype") or item.get("class")
            if place_type:
                entry["place_type"] = str(place_type)

            country_code, country_name = extract_place_country(
                {
                    "address": item.get("address"),
                    "display_name": display_name,
                }
            )
            if country_code:
                entry["country_code"] = country_code
            if country_name:
                entry["country"] = country_name

            normalized.append(entry)

        return normalized
