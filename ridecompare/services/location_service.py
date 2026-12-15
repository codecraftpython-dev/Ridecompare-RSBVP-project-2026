"""Server-side geocoding and location search service (Google Places API New / Nominatim)."""

from __future__ import annotations

import re
from typing import Any
import requests

from ridecompare.services.cache import TTLCache
from ridecompare.services.geo_validation import CoordinateValidationError, validate_coordinates

_VALID_PLACE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,256}$")
_GENERIC_PLACE_TYPES = {"point_of_interest", "establishment", "geocode", "political"}


class LocationValidationError(ValueError):
    """Raised when a search query or place identifier fails input validation."""


class LocationTimeoutError(TimeoutError):
    """Raised when the upstream geocoding provider times out."""


class LocationProviderError(RuntimeError):
    """Raised when the upstream geocoding provider returns an error or invalid payload."""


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
    ) -> None:
        self.provider = (provider or "nominatim").strip().lower()
        self.base_url = base_url.rstrip("/")
        self.google_base_url = google_base_url.rstrip("/")
        self.google_api_key = (google_api_key or "").strip()
        self.user_agent = (user_agent or "").strip() or "RideCompare-RSBVP/1.0"
        self.timeout_seconds = float(timeout_seconds)
        self.max_results = max(1, min(int(max_results), 10))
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

    def autocomplete(self, query: str, limit: int | None = None) -> list[dict[str, Any]]:
        """Return type-ahead location suggestions (coordinates resolved on selection if needed)."""
        cleaned = self._validate_query(query)
        effective_limit = self.max_results if limit is None else max(1, min(int(limit), 10))
        cache_key = f"autocomplete:{self.provider}:{cleaned.lower()}:{effective_limit}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        if self._is_google():
            results = self._autocomplete_google_places(cleaned, effective_limit)
        elif self.provider == "nominatim":
            results = self._search_nominatim(cleaned, effective_limit)
        else:
            raise LocationProviderError(f"Unsupported geocoding provider: '{self.provider}'.")

        self._cache.set(cache_key, results)
        return results

    def get_place_details(self, place_id: str) -> dict[str, Any]:
        """Resolve a Google Place ID to validated coordinates and formatted display name."""
        cleaned_id = (place_id or "").strip()
        if not cleaned_id:
            raise LocationValidationError("Parameter 'place_id' cannot be empty.")
        if not _VALID_PLACE_ID_RE.match(cleaned_id):
            raise LocationValidationError("Invalid 'place_id' format.")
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
            "X-Goog-FieldMask": "id,displayName,formattedAddress,location,primaryType,types",
            "Accept": "application/json",
        }
        try:
            response = self._session.get(
                url,
                params={"languageCode": "en"},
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
            raise LocationProviderError("Google Maps server API key is not configured.")

    def _parse_google_response(self, response: requests.Response, context: str) -> dict[str, Any]:
        if response.status_code == 429:
            raise LocationProviderError(f"{context} rate limit reached. Please try again shortly.")

        try:
            payload = response.json()
        except ValueError as exc:
            if response.status_code >= 400:
                raise LocationProviderError(f"Google Places returned HTTP {response.status_code}.") from exc
            raise LocationProviderError("Google Places returned invalid JSON.") from exc

        if not isinstance(payload, dict):
            raise LocationProviderError("Unexpected Google Places response format.")

        if response.status_code >= 400:
            err_msg = ""
            err_obj = payload.get("error")
            if isinstance(err_obj, dict):
                err_msg = str(err_obj.get("message") or "").strip()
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
                "places.location,places.primaryType,places.types"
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

    def _autocomplete_google_places(self, query: str, limit: int) -> list[dict[str, Any]]:
        """Query Places API (New) Autocomplete endpoint and normalize place predictions."""
        self._require_google_key()
        url = f"{self.google_base_url}/v1/places:autocomplete"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.google_api_key,
            "Accept": "application/json",
        }
        body = {
            "input": query,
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
            raise LocationTimeoutError("Location autocomplete timed out while contacting Google Places.") from exc
        except requests.RequestException as exc:
            raise LocationProviderError("Location autocomplete failed while contacting Google Places.") from exc

        payload = self._parse_google_response(response, context="Google Places autocomplete")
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

            normalized.append(entry)

        return normalized
