"""SubnetShield — incentive-mechanism stress-testing for Bittensor subnets."""
from .core import (
    Flag,
    RoundResult,
    ScoringConfig,
    aggregate_round,
    allocate,
    attack_report,
    detect_sybil_clusters,
    detect_weight_copying,
    ema_smooth,
    robust_scores,
    simulate,
)

__all__ = [
    "Flag", "RoundResult", "ScoringConfig", "aggregate_round", "allocate",
    "attack_report", "detect_sybil_clusters", "detect_weight_copying",
    "ema_smooth", "robust_scores", "simulate",
]
__version__ = "0.1.0"
