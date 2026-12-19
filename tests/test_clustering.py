"""Tests for Module A: DBSCAN hotspot clustering (synthetic data)."""

from collections import Counter

from backend.database.models import Report
from backend.database.repositories import LocalJSONRepository
from backend.ml.clustering import assign_night_key, cluster_reports


def _adjusted_rand_index(labels_true: list, labels_pred: list) -> float:
    """Exact Hubert-Arabie Adjusted Rand Index without scikit-learn DLLs."""
    n = len(labels_true)
    if n < 2:
        return 1.0

    def comb2(k: int) -> int:
        return k * (k - 1) // 2

    contingency = Counter(zip(labels_true, labels_pred))
    true_counts = Counter(labels_true)
    pred_counts = Counter(labels_pred)

    sum_comb_c = sum(comb2(c) for c in contingency.values())
    sum_comb_a = sum(comb2(a) for a in true_counts.values())
    sum_comb_b = sum(comb2(b) for b in pred_counts.values())
    total_comb = comb2(n)

    expected = (sum_comb_a * sum_comb_b) / total_comb
    max_index = 0.5 * (sum_comb_a + sum_comb_b)
    if max_index == expected:
        return 1.0 if sum_comb_c == expected else 0.0
    return (sum_comb_c - expected) / (max_index - expected)


def _make_report(
    report_id: str,
    lat: float,
    lon: float,
    *,
    zone_id: str = "zone_test",
    min_p: int = 10,
    max_p: int = 14,
    children: bool = False,
    elderly: bool = False,
    disability: bool = False,
    timestamp: str = "2026-12-01T18:00:00Z",  # 23:30 IST
) -> Report:
    return Report(
        report_id=report_id,
        zone_id=zone_id,
        location=zone_id,
        latitude=lat,
        longitude=lon,
        min_people=min_p,
        max_people=max_p,
        children=children,
        elderly=elderly,
        disability=disability,
        timestamp=timestamp,
        is_synthetic=True,
    )


def test_empty_input_returns_empty_list():
    assert cluster_reports([]) == []


def test_close_reports_merge_and_aggregate_median_not_sum():
    # Two close reports (~30m apart) + one within ~60m -> 1 cluster (high confidence)
    r1 = _make_report("r1", 28.66750, 77.22820, min_p=10, max_p=14, elderly=True)
    r2 = _make_report("r2", 28.66770, 77.22840, min_p=12, max_p=16, children=True)
    r3 = _make_report("r3", 28.66790, 77.22850, min_p=20, max_p=26, disability=False)

    hotspots = cluster_reports([r1, r2, r3], eps_meters=150.0)
    assert len(hotspots) == 1

    hs = hotspots[0]
    assert hs["report_count"] == 3
    assert hs["confidence"] == "high"
    # Median of [10,12,20]=12, [14,16,26]=16, midpoints [12,14,23]=14 (NOT sum 49!)
    assert hs["min_people"] == 12.0
    assert hs["max_people"] == 16.0
    assert hs["expected_people"] == 14.0
    assert hs["children"] is True
    assert hs["elderly"] is True
    assert hs["disability"] is False
    assert hs["is_synthetic"] is True


def test_distant_reports_stay_separate_and_single_report_is_low_confidence():
    r1 = _make_report("r1", 28.6675, 77.2282, zone_id="zone_north")
    r2 = _make_report("r2", 28.5672, 77.2100, zone_id="zone_south")

    hotspots = cluster_reports([r1, r2], eps_meters=150.0)
    assert len(hotspots) == 2
    assert all(h["report_count"] == 1 for h in hotspots)
    assert all(h["confidence"] == "low" for h in hotspots)


def test_same_night_time_window_separates_different_nights():
    # 2026-12-01T16:30Z = 22:00 IST (night 2026-12-01)
    # 2026-12-01T22:00Z = 03:30 IST next day (still night 2026-12-01)
    # 2026-12-02T16:30Z = 22:00 IST (night 2026-12-02)
    assert assign_night_key("2026-12-01T16:30:00Z") == "2026-12-01"
    assert assign_night_key("2026-12-01T22:00:00Z") == "2026-12-01"
    assert assign_night_key("2026-12-02T16:30:00Z") == "2026-12-02"
    assert assign_night_key("2026-12-02T06:00:00Z") is None  # 11:30 IST (daytime)

    r1 = _make_report("r1", 28.6675, 77.2282, timestamp="2026-12-01T16:30:00Z")
    r2 = _make_report("r2", 28.6675, 77.2282, timestamp="2026-12-01T22:00:00Z")
    r3 = _make_report("r3", 28.6675, 77.2282, timestamp="2026-12-02T16:30:00Z")

    hotspots = cluster_reports([r1, r2, r3], eps_meters=150.0)
    assert len(hotspots) == 2
    counts = sorted(h["report_count"] for h in hotspots)
    assert counts == [1, 2]


def test_noise_excluded_when_min_samples_gt_one():
    r1 = _make_report("r1", 28.6675, 77.2282)
    r2 = _make_report("r2", 28.6676, 77.2283)
    r_far = _make_report("r_far", 28.5672, 77.2100)

    hotspots = cluster_reports([r1, r2, r_far], eps_meters=150.0, min_samples=2)
    assert len(hotspots) == 1
    assert hotspots[0]["report_ids"] == ["r1", "r2"]


def test_synthetic_data_clustering_quality_ari():
    repo = LocalJSONRepository()
    reports = repo.list_reports()
    report_zone = {r.report_id: r.zone_id for r in reports}

    # Evaluate ARI per night on the generated synthetic dataset (sigma~220m jitter,
    # while Kashmere Gate and ISBT are ~410m apart).
    nights = sorted({assign_night_key(r.timestamp) for r in reports if assign_night_key(r.timestamp)})
    for eps_m in (150.0, 500.0):
        ari_scores = []
        for night in nights:
            hotspots = cluster_reports(reports, eps_meters=eps_m, night_filter=night)
            y_true = []
            y_pred = []
            for idx, hs in enumerate(hotspots):
                for rid in hs["report_ids"]:
                    y_true.append(report_zone[rid])
                    y_pred.append(idx)
            ari_scores.append(_adjusted_rand_index(y_true, y_pred))
        mean_ari = sum(ari_scores) / len(ari_scores)
        print(f"\n[SYNTHETIC] Mean DBSCAN ARI (eps={eps_m:.0f}m, {len(nights)} nights): {mean_ari:.4f}")
        if eps_m == 500.0:
            assert mean_ari >= 0.55

    # Verify exact recovery (ARI == 1.0) on well-separated synthetic zones.
    separated = [
        _make_report("s1", 28.6675, 77.2282, zone_id="z_a"),
        _make_report("s2", 28.6677, 77.2284, zone_id="z_a"),
        _make_report("s3", 28.5672, 77.2100, zone_id="z_b"),
        _make_report("s4", 28.5674, 77.2102, zone_id="z_b"),
        _make_report("s5", 28.6469, 77.3164, zone_id="z_c"),
    ]
    hs_sep = cluster_reports(separated, eps_meters=150.0)
    sep_zone = {r.report_id: r.zone_id for r in separated}
    y_true = [sep_zone[rid] for hs in hs_sep for rid in hs["report_ids"]]
    y_pred = [idx for idx, hs in enumerate(hs_sep) for _ in hs["report_ids"]]
    sep_ari = _adjusted_rand_index(y_true, y_pred)
    print(f"[SYNTHETIC] Well-separated zones DBSCAN ARI (eps=150m): {sep_ari:.4f}")
    assert sep_ari == 1.0


def test_demo_scenario_merges_three_reports_to_median():
    import json
    from pathlib import Path
    from backend.utils.validators import validate_report

    demo_path = Path(__file__).resolve().parents[1] / "data" / "synthetic" / "demo_scenario.json"
    raw = json.loads(demo_path.read_text(encoding="utf-8"))
    reports = [validate_report(item) for item in raw]

    hotspots = cluster_reports(reports, eps_meters=150.0)
    assert len(hotspots) == 1
    hs = hotspots[0]
    assert hs["source"] == "reports"
    assert hs["report_count"] == 3
    assert hs["confidence"] == "high"
    # Counts are (10, 12, 9) -> median is 10.0 (NOT sum 31!)
    assert hs["expected_people"] == 10.0
    assert hs["is_synthetic"] is True
