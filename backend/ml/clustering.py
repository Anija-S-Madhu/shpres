"""DBSCAN haversine hotspot clustering and transparent aggregation.

DBSCAN groups nearby reports from the same night window, but proximity does NOT
prove two reports describe different people. Therefore, cluster counts are
aggregated using the MEDIAN of report min/max/midpoint counts rather than a sum.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from backend.config import Config
from backend.database.models import Report
from backend.utils.exceptions import ValidationError

EARTH_RADIUS_METERS = 6_371_000.0
_UNVISITED = -2
_NOISE = -1


def _haversine_distance_matrix_rad(coords_rad: np.ndarray) -> np.ndarray:
    """Compute pairwise haversine distances (in radians) for (lat, lon) pairs."""
    lat = coords_rad[:, 0:1]
    lon = coords_rad[:, 1:2]
    dlat = lat - lat.T
    dlon = lon - lon.T
    a = np.sin(dlat / 2.0) ** 2 + np.cos(lat) * np.cos(lat.T) * np.sin(dlon / 2.0) ** 2
    return 2.0 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _dbscan_haversine(
    coords_rad: np.ndarray,
    *,
    eps_radians: float,
    min_samples: int,
) -> list[int]:
    """Exact DBSCAN using pairwise haversine distances (pure NumPy).

    Implemented directly in NumPy because scikit-learn 1.10.0's native
    ``_isfinite`` DLL is blocked by Windows Application Control on this host.
    """
    n_points = coords_rad.shape[0]
    dist_matrix = _haversine_distance_matrix_rad(coords_rad)
    neighbors_by_point = [
        np.flatnonzero(dist_matrix[i] <= eps_radians).tolist()
        for i in range(n_points)
    ]

    labels = [_UNVISITED] * n_points
    cluster_id = 0

    for point_idx in range(n_points):
        if labels[point_idx] != _UNVISITED:
            continue
        neighbors = neighbors_by_point[point_idx]
        if len(neighbors) < min_samples:
            labels[point_idx] = _NOISE
            continue

        labels[point_idx] = cluster_id
        queue = list(neighbors)
        seen = set(queue)

        while queue:
            current = queue.pop(0)
            if labels[current] == _NOISE:
                labels[current] = cluster_id
            elif labels[current] != _UNVISITED:
                continue
            else:
                labels[current] = cluster_id
                current_neighbors = neighbors_by_point[current]
                if len(current_neighbors) >= min_samples:
                    for nxt in current_neighbors:
                        if nxt not in seen and labels[nxt] in (_UNVISITED, _NOISE):
                            seen.add(nxt)
                            queue.append(nxt)

        cluster_id += 1

    return labels


def _resolve_setting(config: Any, key: str) -> Any:
    if isinstance(config, dict):
        return config.get(key, getattr(Config, key))
    if config is not None:
        return getattr(config, key, getattr(Config, key))
    return getattr(Config, key)


def assign_night_key(
    timestamp: str,
    *,
    start_hour: int = 18,
    end_hour: int = 8,
    tz_name: str = "Asia/Kolkata",
) -> str | None:
    """Map an ISO 8601 timestamp to its outreach night date (YYYY-MM-DD).

    With default ``start_hour=18`` and ``end_hour=8`` in ``Asia/Kolkata``:
      - 18:00..23:59 on day D maps to night ``D``.
      - 00:00..07:59 on day D+1 maps to night ``D``.
      - 08:00..17:59 is outside the night window and returns ``None``.
    """
    normalized = timestamp[:-1] + "+00:00" if timestamp.endswith("Z") else timestamp
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationError(f"Invalid ISO 8601 timestamp: '{timestamp}'.") from exc

    local_dt = dt.astimezone(ZoneInfo(tz_name))
    hour = local_dt.hour
    if hour >= start_hour:
        return local_dt.date().isoformat()
    if hour < end_hour:
        return (local_dt.date() - timedelta(days=1)).isoformat()
    return None


def _confidence_label(report_count: int) -> str:
    if report_count <= 1:
        return "low"
    if report_count == 2:
        return "medium"
    return "high"


def _aggregate_cluster(
    cluster_reports: list[Report],
    hotspot_id: str,
    night: str,
) -> dict[str, Any]:
    """Aggregate member reports into a single hotspot using median counts."""
    count = len(cluster_reports)
    lat_centroid = float(np.mean([r.latitude for r in cluster_reports]))
    lon_centroid = float(np.mean([r.longitude for r in cluster_reports]))

    mins = [r.min_people for r in cluster_reports]
    maxs = [r.max_people for r in cluster_reports]
    midpoints = [(r.min_people + r.max_people) / 2.0 for r in cluster_reports]

    # Deterministic mode (tie-broken alphabetically) for zone and location labels.
    zone_counts = Counter(r.zone_id for r in cluster_reports)
    zone_id = sorted(zone_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]

    location_counts = Counter(r.location for r in cluster_reports)
    location = sorted(location_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]

    return {
        "hotspot_id": hotspot_id,
        "night": night,
        "zone_id": zone_id,
        "location": location,
        "latitude": round(lat_centroid, 6),
        "longitude": round(lon_centroid, 6),
        "report_ids": sorted(r.report_id for r in cluster_reports),
        "report_count": count,
        "min_people": round(float(median(mins)), 2),
        "max_people": round(float(median(maxs)), 2),
        "expected_people": round(float(median(midpoints)), 2),
        "children": any(r.children for r in cluster_reports),
        "elderly": any(r.elderly for r in cluster_reports),
        "disability": any(r.disability for r in cluster_reports),
        "confidence": _confidence_label(count),
        "source": "reports",
        "is_synthetic": any(r.is_synthetic for r in cluster_reports),
    }


def cluster_reports(
    reports: Iterable[Report],
    *,
    eps_meters: float | None = None,
    min_samples: int | None = None,
    night_filter: str | None = None,
    enforce_night_window: bool = True,
    config: Any = None,
) -> list[dict[str, Any]]:
    """Cluster outreach reports into hotspots using haversine DBSCAN per night.

    Reports from different nights are never merged. With ``min_samples=1``
    (default), isolated single reports form low-confidence hotspots rather than
    being silently dropped. When ``min_samples > 1``, DBSCAN noise points
    (label ``-1``) are excluded from hotspot output.
    """
    eps_m = (
        float(_resolve_setting(config, "CLUSTER_EPS_METERS"))
        if eps_meters is None
        else float(eps_meters)
    )
    samples = (
        int(_resolve_setting(config, "CLUSTER_MIN_SAMPLES"))
        if min_samples is None
        else int(min_samples)
    )
    tz_name = str(_resolve_setting(config, "CLUSTER_TIME_WINDOW_TZ"))
    start_hour = int(_resolve_setting(config, "CLUSTER_NIGHT_START_HOUR"))
    end_hour = int(_resolve_setting(config, "CLUSTER_NIGHT_END_HOUR"))

    if eps_m <= 0:
        raise ValidationError(f"eps_meters must be > 0, got {eps_m}.")
    if samples < 1:
        raise ValidationError(f"min_samples must be >= 1, got {samples}.")

    report_list = list(reports)
    if not report_list:
        return []

    grouped: dict[str, list[Report]] = defaultdict(list)
    for report in report_list:
        night_key = assign_night_key(
            report.timestamp,
            start_hour=start_hour,
            end_hour=end_hour,
            tz_name=tz_name,
        )
        if night_key is None:
            if enforce_night_window:
                continue
            night_key = report.timestamp[:10]
        if night_filter is not None and night_key != night_filter:
            continue
        grouped[night_key].append(report)

    eps_radians = eps_m / EARTH_RADIUS_METERS
    hotspots: list[dict[str, Any]] = []

    for night_key in sorted(grouped.keys()):
        night_reports = grouped[night_key]
        coords_rad = np.radians([[r.latitude, r.longitude] for r in night_reports])

        labels = _dbscan_haversine(
            coords_rad,
            eps_radians=eps_radians,
            min_samples=samples,
        )

        clusters: dict[int, list[Report]] = defaultdict(list)
        for report, label in zip(night_reports, labels):
            if int(label) == -1:
                continue
            clusters[int(label)].append(report)

        for idx, cluster_label in enumerate(sorted(clusters.keys()), start=1):
            hotspot_id = f"hs_{night_key}_{idx:03d}"
            hotspots.append(
                _aggregate_cluster(clusters[cluster_label], hotspot_id, night_key)
            )

    return hotspots
