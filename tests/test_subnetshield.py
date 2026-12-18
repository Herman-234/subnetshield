import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from subnetshield import (
    ScoringConfig, aggregate_round, allocate, attack_report,
    detect_sybil_clusters, detect_weight_copying, ema_smooth,
    robust_scores, simulate,
)
from subnetshield.cli import demo_data


def test_robust_scores_clip_inflation():
    cfg = ScoringConfig()
    raw = {"a": 0.5, "b": 0.6, "c": 0.55, "d": 0.65, "cheat": 100.0}
    out = robust_scores(raw, cfg)
    assert out["cheat"] <= 2.0  # clipped, cannot stretch the scale
    assert all(v >= 0 for v in out.values())


def test_median_aggregation_resists_colluding_minority():
    cfg = ScoringConfig()
    honest = {f"v{i}": {"x": 0.5, "y": 0.9} for i in range(4)}
    attacked = dict(honest)
    attacked["v0"] = {"x": 50.0, "y": 0.1}
    before = aggregate_round(honest, cfg)
    after = aggregate_round(attacked, cfg)
    assert after["x"] <= before["x"] + 0.34  # one validator cannot flip it
    assert after["y"] > after["x"]


def test_allocate_sums_to_one_and_temperature():
    sharp = allocate({"a": 2.0, "b": 1.0}, ScoringConfig(temperature=0.5))
    flat = allocate({"a": 2.0, "b": 1.0}, ScoringConfig(temperature=2.0))
    assert abs(sum(sharp.values()) - 1.0) < 1e-9
    assert sharp["a"] > flat["a"] > 0.5


def test_ema_smooth_new_and_departed_miners():
    out = ema_smooth({"a": 1.0}, {"b": 1.0}, ScoringConfig(ema_alpha=0.5))
    assert abs(sum(out.values()) - 1.0) < 1e-9
    assert out["b"] > out["a"]


def test_sybil_detection():
    fps = {"m1": [1.0, 0.0, 0.0], "m2": [0.999, 0.001, 0.0],
           "m3": [0.0, 1.0, 0.0]}
    flags = detect_sybil_clusters(fps, threshold=0.98)
    assert len(flags) == 1
    assert flags[0].members == ["m1", "m2"]


def test_weight_copying_detection():
    weights = {"v1": {"a": 0.7, "b": 0.3}, "v2": {"a": 0.7, "b": 0.3},
               "v3": {"a": 0.2, "b": 0.8}}
    flags = detect_weight_copying(weights)
    assert len(flags) == 1
    assert flags[0].members == ["v1", "v2"]


def test_demo_end_to_end_flags_attacks():
    rounds, fingerprints = demo_data()
    results = simulate(rounds, fingerprints=fingerprints)
    kinds = {f.kind for f in results[-1].flags}
    assert "sybil_cluster" in kinds
    assert "weight_copying" in kinds
    assert abs(sum(results[-1].weights.values()) - 1.0) < 1e-6


def test_shield_beats_naive_under_attack():
    rounds, _ = demo_data()
    report = attack_report(rounds[0], rounds[-1], "sybil-a")
    naive_gain = report["naive_attacked_share"] - report["naive_honest_share"]
    shield_gain = report["shield_attacked_share"] - report["shield_honest_share"]
    assert shield_gain < naive_gain
