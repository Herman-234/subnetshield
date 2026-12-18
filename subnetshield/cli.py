"""CLI: python -m subnetshield.cli demo | audit <scores.json>"""
from __future__ import annotations

import argparse
import json
import random
import sys

from .core import ScoringConfig, attack_report, simulate


def demo_data(seed: int = 7) -> tuple[list[dict], dict]:
    """Seeded synthetic subnet: 12 miners, 5 validators, 6 rounds.
    Miner 'sybil-a/b/c' are one operator; validator 'v-copy' copies 'v1'.
    Synthetic data, labelled as such everywhere it is shown."""
    rng = random.Random(seed)
    miners = [f"miner-{i}" for i in range(9)] + ["sybil-a", "sybil-b", "sybil-c"]
    quality = {m: rng.uniform(0.4, 1.0) for m in miners}
    quality["sybil-a"] = quality["sybil-b"] = quality["sybil-c"] = 0.55
    rounds = []
    for _ in range(6):
        validators = {}
        for v in range(4):
            validators[f"v{v + 1}"] = {
                m: max(0.0, quality[m] + rng.gauss(0, 0.05)) for m in miners
            }
        validators["v-copy"] = dict(validators["v1"])  # weight copying
        # One colluding validator pumps the Sybil cluster in later rounds.
        if len(rounds) >= 3:
            for m in ("sybil-a", "sybil-b", "sybil-c"):
                validators["v4"][m] = 5.0
        rounds.append(validators)
    base = [rng.random() for _ in range(16)]
    fingerprints = {m: [rng.random() for _ in range(16)] for m in miners}
    for m in ("sybil-a", "sybil-b", "sybil-c"):
        fingerprints[m] = [x + rng.gauss(0, 0.001) for x in base]
    return rounds, fingerprints


def cmd_demo(_args) -> int:
    rounds, fingerprints = demo_data()
    cfg = ScoringConfig()
    results = simulate(rounds, cfg, fingerprints=fingerprints)
    print("SubnetShield demo (synthetic data, seed 7)")
    print("12 miners, 5 validators (1 weight-copying, 1 colluding from round 4),")
    print("3 Sybil miners run by one operator.\n")
    final = results[-1]
    for miner, w in sorted(final.weights.items(), key=lambda kv: -kv[1]):
        print(f"  {miner:10s} emission share {w:.4f}")
    print("\nFlags:")
    for flag in final.flags:
        print(f"  [{flag.kind}] {', '.join(flag.members)} "
              f"(similarity {flag.similarity}) — {flag.detail}")
    honest = {v: dict(s) for v, s in rounds[0].items()}
    attacked = {v: dict(s) for v, s in rounds[-1].items()}
    report = attack_report(honest, attacked, "sybil-a", cfg)
    print("\nAttack impact on sybil-a share (colluding validator pumps 5.0):")
    print(f"  naive mean-of-scores : {report['naive_honest_share']:.4f} -> "
          f"{report['naive_attacked_share']:.4f}")
    print(f"  SubnetShield pipeline: {report['shield_honest_share']:.4f} -> "
          f"{report['shield_attacked_share']:.4f}")
    return 0


def cmd_audit(args) -> int:
    with open(args.scores, encoding="utf-8") as fh:
        data = json.load(fh)
    rounds = data["rounds"]
    fingerprints = data.get("fingerprints")
    results = simulate(rounds, ScoringConfig(), fingerprints=fingerprints)
    out = [
        {"round": r.round_index, "weights": r.weights,
         "flags": [vars(f) for f in r.flags]}
        for r in results
    ]
    json.dump(out, sys.stdout, indent=2)
    print()
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="subnetshield")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="run the seeded synthetic attack demo")
    audit = sub.add_parser("audit", help="audit a JSON file of validator scores")
    audit.add_argument("scores")
    args = parser.parse_args(argv)
    return cmd_demo(args) if args.cmd == "demo" else cmd_audit(args)


if __name__ == "__main__":
    raise SystemExit(main())
