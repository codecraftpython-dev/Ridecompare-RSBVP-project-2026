"""Geometry-based route similarity and alternative-route deduplication helpers."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import math
from typing import Any

logger = logging.getLogger("ridecompare.routing.similarity")

EARTH_RADIUS_METERS = 6_371_000.0
METERS_PER_DEGREE_LAT = EARTH_RADIUS_METERS * (math.pi / 180.0)

# Default 40 m tolerance captures parallel carriageways/ramps while distinguishing
# separate streets. Default 0.90 requires >= 90% overlap in both directions so
# routes sharing a main corridor with meaningfully distinct sections stay available.
DEFAULT_TOLERANCE_METERS = 40.0
DEFAULT_SIMILARITY_THRESHOLD = 0.90
DEFAULT_ADAPTIVE_INTERVAL_METERS = 500.0
DEFAULT_MIN_SAMPLES = 60
DEFAULT_MAX_SAMPLES = 250
DEFAULT_EXACT_OVERLAP_THRESHOLD = 0.98
DEFAULT_MIN_DURATION_DIFF_MINUTES = 10.0
DEFAULT_MIN_DURATION_DIFF_RATIO = 0.25


@dataclass(frozen=True)
class RouteSimilarityResult:
    """Detailed geometric comparison result for two routes."""

    overlap_ratio: float
    mean_overlap: float
    a_to_b_overlap: float
    b_to_a_overlap: float
    sample_count_a: int
    sample_count_b: int
    is_similar: bool
    reason: str


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in metres between two WGS84 [lat, lon] points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    sin_half_phi = math.sin(d_phi * 0.5)
    sin_half_lambda = math.sin(d_lambda * 0.5)
    a = sin_half_phi * sin_half_phi + math.cos(phi1) * math.cos(phi2) * sin_half_lambda * sin_half_lambda
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return EARTH_RADIUS_METERS * c


def point_to_segment_distance_meters(
    p_lat: float,
    p_lon: float,
    a_lat: float,
    a_lon: float,
    b_lat: float,
    b_lon: float,
) -> float:
    """Compute minimum distance in metres from point P to segment AB using a local tangent plane."""
    cos_lat = max(0.05, abs(math.cos(math.radians((a_lat + b_lat) * 0.5))))
    meters_per_deg_lon = METERS_PER_DEGREE_LAT * cos_lat

    bx = (b_lon - a_lon) * meters_per_deg_lon
    by = (b_lat - a_lat) * METERS_PER_DEGREE_LAT
    px = (p_lon - a_lon) * meters_per_deg_lon
    py = (p_lat - a_lat) * METERS_PER_DEGREE_LAT

    seg_len_sq = bx * bx + by * by
    if seg_len_sq <= 1e-12:
        return math.hypot(px, py)

    t = max(0.0, min(1.0, (px * bx + py * by) / seg_len_sq))
    dx = px - (t * bx)
    dy = py - (t * by)
    return math.hypot(dx, dy)


def extract_route_points(route: Any) -> list[tuple[float, float]]:
    """Safely extract valid [lat, lon] points from a normalized route dictionary."""
    if not isinstance(route, dict):
        return []

    raw_coords = route.get("route_coordinates")
    if isinstance(raw_coords, list) and len(raw_coords) >= 2:
        points: list[tuple[float, float]] = []
        for pair in raw_coords:
            if not isinstance(pair, (list, tuple)) or len(pair) < 2:
                return []
            try:
                lat = float(pair[0])
                lon = float(pair[1])
            except (TypeError, ValueError):
                return []
            if not (math.isfinite(lat) and math.isfinite(lon)):
                return []
            points.append((lat, lon))
        return points

    geometry = route.get("geometry")
    if isinstance(geometry, dict) and geometry.get("type") == "LineString":
        geo_coords = geometry.get("coordinates")
        if isinstance(geo_coords, list) and len(geo_coords) >= 2:
            points = []
            for pair in geo_coords:
                if not isinstance(pair, (list, tuple)) or len(pair) < 2:
                    return []
                try:
                    lon = float(pair[0])
                    lat = float(pair[1])
                except (TypeError, ValueError):
                    return []
                if not (math.isfinite(lat) and math.isfinite(lon)):
                    return []
                points.append((lat, lon))
            return points

    return []


def _choose_sample_count(total_length_meters: float, sample_count: int | None) -> int:
    if sample_count is not None and sample_count > 0:
        return int(sample_count)
    adaptive = round(total_length_meters / DEFAULT_ADAPTIVE_INTERVAL_METERS)
    return max(DEFAULT_MIN_SAMPLES, min(DEFAULT_MAX_SAMPLES, adaptive))


def sample_route_points(
    points: list[tuple[float, float]],
    sample_count: int | None = None,
) -> list[tuple[float, float]]:
    """Sample interior points at equal cumulative-distance intervals along a polyline."""
    if len(points) < 2:
        return []
    if sample_count is not None and sample_count < 0:
        return []

    cumulative_distances = [0.0]
    total_length = 0.0
    for idx in range(len(points) - 1):
        seg_len = haversine_meters(
            points[idx][0],
            points[idx][1],
            points[idx + 1][0],
            points[idx + 1][1],
        )
        total_length += seg_len
        cumulative_distances.append(total_length)

    if total_length <= 1e-6:
        return [points[0]]

    count = _choose_sample_count(total_length, sample_count)
    samples: list[tuple[float, float]] = []
    seg_idx = 0
    num_segments = len(points) - 1

    for i in range(count):
        # Strictly interior fractions prevent shared endpoints from skewing short trips
        target_dist = ((i + 0.5) / count) * total_length
        while seg_idx < num_segments - 1 and cumulative_distances[seg_idx + 1] < target_dist:
            seg_idx += 1

        seg_start_dist = cumulative_distances[seg_idx]
        seg_end_dist = cumulative_distances[seg_idx + 1]
        seg_span = seg_end_dist - seg_start_dist
        fraction = 0.0 if seg_span <= 1e-9 else (target_dist - seg_start_dist) / seg_span
        fraction = max(0.0, min(1.0, fraction))

        a_lat, a_lon = points[seg_idx]
        b_lat, b_lon = points[seg_idx + 1]
        samples.append((a_lat + (b_lat - a_lat) * fraction, a_lon + (b_lon - a_lon) * fraction))

    return samples


def _is_point_near_polyline(
    p_lat: float,
    p_lon: float,
    polyline_points: list[tuple[float, float]],
    tolerance_meters: float,
) -> bool:
    """Return True if point P lies within tolerance_meters of any segment of polyline_points."""
    lat_margin = (tolerance_meters / 111_000.0) + 0.0002
    cos_lat = max(0.1, abs(math.cos(math.radians(p_lat))))
    lon_margin = lat_margin / cos_lat

    for idx in range(len(polyline_points) - 1):
        a_lat, a_lon = polyline_points[idx]
        b_lat, b_lon = polyline_points[idx + 1]

        min_lat = a_lat if a_lat < b_lat else b_lat
        max_lat = b_lat if a_lat < b_lat else a_lat
        if p_lat < min_lat - lat_margin or p_lat > max_lat + lat_margin:
            continue

        min_lon = a_lon if a_lon < b_lon else b_lon
        max_lon = b_lon if a_lon < b_lon else a_lon
        if p_lon < min_lon - lon_margin or p_lon > max_lon + lon_margin:
            continue

        if point_to_segment_distance_meters(p_lat, p_lon, a_lat, a_lon, b_lat, b_lon) <= tolerance_meters:
            return True

    return False


def _directional_overlap(
    samples: list[tuple[float, float]],
    target_polyline: list[tuple[float, float]],
    tolerance_meters: float,
) -> float:
    if not samples or len(target_polyline) < 2:
        return 0.0
    matched = sum(
        1
        for p_lat, p_lon in samples
        if _is_point_near_polyline(p_lat, p_lon, target_polyline, tolerance_meters)
    )
    return matched / len(samples)


def _has_substantial_duration_difference(route_a: dict[str, Any], route_b: dict[str, Any]) -> bool:
    try:
        dur_a = float(route_a.get("duration_minutes"))
        dur_b = float(route_b.get("duration_minutes"))
    except (TypeError, ValueError):
        return False

    if not (math.isfinite(dur_a) and math.isfinite(dur_b)) or dur_a < 0 or dur_b < 0:
        return False

    diff = abs(dur_a - dur_b)
    max_dur = max(dur_a, dur_b, 1e-6)
    return diff >= DEFAULT_MIN_DURATION_DIFF_MINUTES and (diff / max_dur) >= DEFAULT_MIN_DURATION_DIFF_RATIO


def _route_label(route: Any, fallback: str) -> str:
    if not isinstance(route, dict):
        return fallback
    summary = str(route.get("summary") or "").strip() or fallback
    dist = route.get("distance_km")
    dur = route.get("duration_minutes")
    if dist is not None and dur is not None:
        return f"{summary} ({dist} km, {dur} min)"
    return summary


def compare_routes(
    route_a: dict[str, Any],
    route_b: dict[str, Any],
    tolerance_meters: float = DEFAULT_TOLERANCE_METERS,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    sample_count: int | None = None,
) -> RouteSimilarityResult:
    """Compare two route geometries bidirectionally using equal-distance sampling."""
    tol = max(1.0, float(tolerance_meters))
    threshold = max(0.0, min(1.0, float(similarity_threshold)))

    points_a = extract_route_points(route_a)
    points_b = extract_route_points(route_b)
    if len(points_a) < 2 or len(points_b) < 2:
        return RouteSimilarityResult(
            overlap_ratio=0.0,
            mean_overlap=0.0,
            a_to_b_overlap=0.0,
            b_to_a_overlap=0.0,
            sample_count_a=0,
            sample_count_b=0,
            is_similar=False,
            reason="missing_or_invalid_geometry",
        )

    effective_count = sample_count if (sample_count is not None and sample_count > 0) else None
    samples_a = sample_route_points(points_a, sample_count=effective_count)
    samples_b = sample_route_points(points_b, sample_count=effective_count)
    if not samples_a or not samples_b:
        return RouteSimilarityResult(
            overlap_ratio=0.0,
            mean_overlap=0.0,
            a_to_b_overlap=0.0,
            b_to_a_overlap=0.0,
            sample_count_a=len(samples_a),
            sample_count_b=len(samples_b),
            is_similar=False,
            reason="empty_samples",
        )

    a_to_b = _directional_overlap(samples_a, points_b, tol)
    b_to_a = _directional_overlap(samples_b, points_a, tol)
    # Require both directions to meet the threshold (min(A->B, B->A) >= threshold)
    symmetric_overlap = min(a_to_b, b_to_a)
    mean_overlap = (a_to_b + b_to_a) * 0.5

    if a_to_b < threshold or b_to_a < threshold:
        return RouteSimilarityResult(
            overlap_ratio=round(symmetric_overlap, 4),
            mean_overlap=round(mean_overlap, 4),
            a_to_b_overlap=round(a_to_b, 4),
            b_to_a_overlap=round(b_to_a, 4),
            sample_count_a=len(samples_a),
            sample_count_b=len(samples_b),
            is_similar=False,
            reason="distinct_geometry",
        )

    if symmetric_overlap < DEFAULT_EXACT_OVERLAP_THRESHOLD and _has_substantial_duration_difference(route_a, route_b):
        return RouteSimilarityResult(
            overlap_ratio=round(symmetric_overlap, 4),
            mean_overlap=round(mean_overlap, 4),
            a_to_b_overlap=round(a_to_b, 4),
            b_to_a_overlap=round(b_to_a, 4),
            sample_count_a=len(samples_a),
            sample_count_b=len(samples_b),
            is_similar=False,
            reason="substantial_duration_difference",
        )

    return RouteSimilarityResult(
        overlap_ratio=round(symmetric_overlap, 4),
        mean_overlap=round(mean_overlap, 4),
        a_to_b_overlap=round(a_to_b, 4),
        b_to_a_overlap=round(b_to_a, 4),
        sample_count_a=len(samples_a),
        sample_count_b=len(samples_b),
        is_similar=True,
        reason="overlapping_geometry",
    )


def deduplicate_routes(
    primary_route: dict[str, Any],
    alternative_routes: list[dict[str, Any]],
    tolerance_meters: float = DEFAULT_TOLERANCE_METERS,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    sample_count: int | None = None,
) -> list[dict[str, Any]]:
    """Filter out alternative routes whose geometry duplicates primary or prior kept routes."""
    if not alternative_routes:
        return []

    kept: list[tuple[str, dict[str, Any]]] = [(_route_label(primary_route, "Primary"), primary_route)]
    distinct_alternatives: list[dict[str, Any]] = []

    for alt_idx, candidate in enumerate(alternative_routes, start=1):
        cand_label = _route_label(candidate, f"Alternative {alt_idx}")
        is_duplicate = False

        for ref_label, reference in kept:
            comparison = compare_routes(
                reference,
                candidate,
                tolerance_meters=tolerance_meters,
                similarity_threshold=similarity_threshold,
                sample_count=sample_count,
            )
            decision = "REMOVE" if comparison.is_similar else "RETAIN"
            logger.info(
                "Route comparison: ref='%s' vs cand='%s' | samples=(%d, %d) | "
                "overlap_a_to_b=%.1f%% overlap_b_to_a=%.1f%% symmetric=%.1f%% "
                "(tol=%.1fm, threshold=%.1f%%) | decision=%s | reason=%s",
                ref_label,
                cand_label,
                comparison.sample_count_a,
                comparison.sample_count_b,
                comparison.a_to_b_overlap * 100.0,
                comparison.b_to_a_overlap * 100.0,
                comparison.overlap_ratio * 100.0,
                tolerance_meters,
                similarity_threshold * 100.0,
                decision,
                comparison.reason,
            )
            if comparison.is_similar:
                is_duplicate = True
                break

        if not is_duplicate:
            kept.append((cand_label, candidate))
            distinct_alternatives.append(candidate)

    return distinct_alternatives
