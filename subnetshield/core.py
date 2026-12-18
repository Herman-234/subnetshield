"""SubnetShield core: incentive-mechanism stress-testing for Bittensor subnets.

Pure standard library. A subnet owner feeds in miner scores (per validator,
per round) and gets back:
  * robust, gaming-resistant miner weights (median/MAD normalisation,
    clipping, EMA smoothing, temperature allocation),
  * Sybil / collusion flags (miners whose response fingerprints are
    near-duplicates of each other),
  * weight-copying flags (validators whose weight vectors are
    near-duplicates of another validator's),
  * an emission simulation showing who gets paid under honest vs
    adversarial conditions.

Nothing here talks to the chain; it is the local testing framework the
hackathon's Track 2 asks for ("simulate network conditions locally to
stress-test miners, validators, and edge cases").
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


# ---------------------------------------------------------------- helpers
def median(xs: list[float]) -> float:
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return 0.0
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2.0


def mad(xs: list[float], med: float | None = None) -> float:
    """Median absolute deviation, scaled to a std-dev estimate."""
    if not xs:
        return 0.0
    m = median(xs) if med is None else med
    return 1.4826 * median([abs(x - m) for x in xs])


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def normalise(weights: dict[str, float]) -> dict[str, float]:
    total = sum(max(0.0, w) for w in weights.values())
    if total <= 0:
        n = len(weights) or 1
        return {k: 1.0 / n for k in weights}
    return {k: max(0.0, w) / total for k, w in weights.items()}


# ---------------------------------------------------------------- scoring
@dataclass
class ScoringConfig:
    clip_z: float = 3.0          # robust z-scores are clipped to +/- this
    temperature: float = 1.0     # <1 sharpens, >1 flattens allocation
    ema_alpha: float = 0.35      # weight given to the newest round
    min_score_floor: float = 0.0


def robust_scores(raw: dict[str, float], cfg: ScoringConfig) -> dict[str, float]:
    """Turn one validator's raw miner scores into bounded positive scores.

    Median/MAD normalisation means a single miner inflating its own score
    (or a validator inflating a friend) cannot stretch the scale the way
    mean/std normalisation allows; clipping caps the upside of gaming.
    """
    if not raw:
        return {}
    vals = list(raw.values())
    med = median(vals)
    scale = mad(vals, med)
    out: dict[str, float] = {}
    for miner, v in raw.items():
        if scale == 0.0:
            z = 0.0
        else:
            z = (v - med) / scale
        z = max(-cfg.clip_z, min(cfg.clip_z, z))
        # Shift so the median miner sits at 1.0 and nobody goes negative.
        out[miner] = max(cfg.min_score_floor, 1.0 + z / cfg.clip_z)
    return out


def aggregate_round(
    validator_scores: dict[str, dict[str, float]],
    cfg: ScoringConfig,
    validator_stake: dict[str, float] | None = None,
) -> dict[str, float]:
    """Stake-weighted median across validators, per miner.

    The median (not mean) across validators is the anti-collusion core:
    a minority of validators pumping one miner cannot move its score.
    """
    miners: set[str] = set()
    for scores in validator_scores.values():
        miners.update(scores)
    stake = validator_stake or {}
    result: dict[str, float] = {}
    for miner in miners:
        per_validator = []
        for vid, scores in validator_scores.items():
            if miner in scores:
                robust = robust_scores(scores, cfg)
                per_validator.append((robust[miner], stake.get(vid, 1.0)))
        if not per_validator:
            continue
        per_validator.sort(key=lambda t: t[0])
        total_stake = sum(s for _, s in per_validator)
        acc = 0.0
        chosen = per_validator[-1][0]
        for value, s in per_validator:
            acc += s
            if acc >= total_stake / 2.0:
                chosen = value
                break
        result[miner] = chosen
    return result


def allocate(scores: dict[str, float], cfg: ScoringConfig) -> dict[str, float]:
    """Temperature allocation of a unit emission pool."""
    if cfg.temperature <= 0:
        raise ValueError("temperature must be positive")
    powered = {k: (max(0.0, v) ** (1.0 / cfg.temperature)) for k, v in scores.items()}
    return normalise(powered)


def ema_smooth(
    previous: dict[str, float], current: dict[str, float], cfg: ScoringConfig
) -> dict[str, float]:
    """Smooth weights across rounds so one lucky/gamed round cannot drain
    the pool; new miners start from their current value."""
    keys = set(previous) | set(current)
    out = {}
    for k in keys:
        if k not in previous:
            out[k] = current[k]
        elif k not in current:
            out[k] = previous[k] * (1.0 - cfg.ema_alpha)
        else:
            out[k] = cfg.ema_alpha * current[k] + (1.0 - cfg.ema_alpha) * previous[k]
    return normalise(out)


# ------------------------------------------------------------- detection
@dataclass
class Flag:
    kind: str            # "sybil_cluster" | "weight_copying"
    members: list[str]
    similarity: float
    detail: str


def detect_sybil_clusters(
    fingerprints: dict[str, list[float]], threshold: float = 0.98
) -> list[Flag]:
    """Miners answering with near-identical fingerprints are likely one
    operator running many UIDs. Returns clusters (union-find)."""
    names = sorted(fingerprints)
    parent = {n: n for n in names}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    sims: dict[tuple[str, str], float] = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            s = cosine(fingerprints[a], fingerprints[b])
            if s >= threshold:
                sims[(a, b)] = s
                parent[find(a)] = find(b)
    clusters: dict[str, list[str]] = {}
    for n in names:
        clusters.setdefault(find(n), []).append(n)
    flags = []
    for members in clusters.values():
        if len(members) > 1:
            pair_sims = [s for (a, b), s in sims.items() if a in members and b in members]
            flags.append(Flag(
                kind="sybil_cluster",
                members=sorted(members),
                similarity=round(min(pair_sims) if pair_sims else threshold, 4),
                detail=f"{len(members)} miners with response-fingerprint "
                       f"cosine similarity >= {threshold}",
            ))
    return sorted(flags, key=lambda f: -len(f.members))


def detect_weight_copying(
    validator_weights: dict[str, dict[str, float]], threshold: float = 0.995
) -> list[Flag]:
    """A validator that copies another's weights does no independent work.
    Near-identical weight vectors across the same miner set are flagged."""
    miners = sorted({m for w in validator_weights.values() for m in w})
    vectors = {v: [w.get(m, 0.0) for m in miners] for v, w in validator_weights.items()}
    flags = []
    vids = sorted(vectors)
    for i, a in enumerate(vids):
        for b in vids[i + 1:]:
            s = cosine(vectors[a], vectors[b])
            if s >= threshold:
                flags.append(Flag(
                    kind="weight_copying",
                    members=[a, b],
                    similarity=round(s, 4),
                    detail=f"validator weight vectors cosine similarity {s:.4f} "
                           f">= {threshold}",
                ))
    return flags


# ------------------------------------------------------------ simulation
@dataclass
class RoundResult:
    round_index: int
    weights: dict[str, float]
    flags: list[Flag] = field(default_factory=list)


def simulate(
    rounds: list[dict[str, dict[str, float]]],
    cfg: ScoringConfig | None = None,
    validator_stake: dict[str, float] | None = None,
    fingerprints: dict[str, list[float]] | None = None,
) -> list[RoundResult]:
    """Run the full pipeline over successive rounds of validator scores."""
    cfg = cfg or ScoringConfig()
    results: list[RoundResult] = []
    smoothed: dict[str, float] = {}
    for i, validator_scores in enumerate(rounds):
        aggregated = aggregate_round(validator_scores, cfg, validator_stake)
        weights = allocate(aggregated, cfg)
        smoothed = ema_smooth(smoothed, weights, cfg) if smoothed else weights
        flags = detect_weight_copying(validator_scores)
        if fingerprints and i == len(rounds) - 1:
            flags = flags + detect_sybil_clusters(fingerprints)
        results.append(RoundResult(i, dict(smoothed), flags))
    return results


def attack_report(
    honest_round: dict[str, dict[str, float]],
    attacked_round: dict[str, dict[str, float]],
    target_miner: str,
    cfg: ScoringConfig | None = None,
) -> dict:
    """Quantify how much an attack moves the target miner's emission share
    under SubnetShield vs a naive mean-of-raw-scores baseline."""
    cfg = cfg or ScoringConfig()

    def shield_share(round_: dict[str, dict[str, float]]) -> float:
        return allocate(aggregate_round(round_, cfg), cfg).get(target_miner, 0.0)

    def naive_share(round_: dict[str, dict[str, float]]) -> float:
        totals: dict[str, float] = {}
        counts: dict[str, int] = {}
        for scores in round_.values():
            for m, v in scores.items():
                totals[m] = totals.get(m, 0.0) + v
                counts[m] = counts.get(m, 0) + 1
        means = {m: totals[m] / counts[m] for m in totals}
        return normalise(means).get(target_miner, 0.0)

    return {
        "target_miner": target_miner,
        "shield_honest_share": round(shield_share(honest_round), 6),
        "shield_attacked_share": round(shield_share(attacked_round), 6),
        "naive_honest_share": round(naive_share(honest_round), 6),
        "naive_attacked_share": round(naive_share(attacked_round), 6),
    }
