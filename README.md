# SubnetShield

**Stress-test your Bittensor subnet's incentive mechanism before the chain does.**

SubnetShield is a local testing framework for subnet owners and validator
operators. Feed it miner scores from your validators and it shows you —
before mainnet, before emissions are real money — how your mechanism
behaves under honest conditions and under attack: Sybil clusters,
weight-copying validators, and colluding validators pumping a favourite
miner.

Built for the **2026 Bittensor Global Hackathon, Track 2: Developer Tools
and Infrastructure** (testing frameworks / performance evaluation).

## Why

Every subnet lives or dies by its incentive mechanism. The failure modes
are well known — one operator running many UIDs, validators copying
weights instead of doing work, a colluding validator inflating a friend —
but subnet builders usually discover them after launch, when emissions
are already flowing to the wrong miners. SubnetShield moves that
discovery to your laptop.

## What it does

1. **Robust scoring** — median/MAD normalisation with z-score clipping.
   A miner (or a friendly validator) inflating a score to 100× cannot
   stretch the scale the way mean/std normalisation allows.
2. **Median aggregation across validators** — stake-weighted median, not
   mean. A colluding minority of validators cannot move a miner's score.
3. **Temperature allocation + EMA smoothing** — emission shares that
   reward quality without letting one lucky or gamed round drain the pool.
4. **Sybil detection** — miners whose response fingerprints are
   near-duplicates (cosine similarity) are clustered and flagged.
5. **Weight-copying detection** — validators submitting near-identical
   weight vectors are flagged.
6. **Attack report** — quantifies how much an attack moves a target
   miner's emission share under SubnetShield vs a naive
   mean-of-raw-scores baseline.

Pure Python 3.10+ standard library. No dependencies, no chain connection,
no keys — it never touches your wallet.

## Quick start

```bash
git clone <this repo>
cd subnetshield
python3 -m subnetshield.cli demo
```

The demo runs a seeded synthetic subnet (12 miners, 5 validators,
6 rounds) containing a 3-UID Sybil cluster, a weight-copying validator,
and a colluding validator that starts pumping the Sybil cluster in
round 4. It prints final emission shares, every flag raised, and the
attack-impact comparison against the naive baseline. All demo data is
synthetic and labelled as such.

## Audit your own scores

```bash
python3 -m subnetshield.cli audit examples/scores.json
```

Input format: `{"rounds": [{"validator-id": {"miner-id": score, ...}}, ...],
"fingerprints": {"miner-id": [float, ...]}}` (`fingerprints` optional).
Output is JSON: per-round emission weights and flags.

## Library use

```python
from subnetshield import ScoringConfig, simulate, attack_report

results = simulate(rounds, ScoringConfig(temperature=0.8, ema_alpha=0.3),
                   fingerprints=fingerprints)
print(results[-1].weights, results[-1].flags)
```

## Tests

```bash
python3 -m pytest tests/ -q
```

## Honest scope

- This is a **local simulation and audit tool**, not a live subnet and
  not connected to Bittensor mainnet/testnet. It makes no on-chain claims.
- Detection thresholds (fingerprint similarity ≥ 0.98, weight-vector
  similarity ≥ 0.995) are configurable defaults, not magic numbers;
  tune them against your subnet's real response distribution.
- Roadmap: import real metagraph snapshots, per-subnet parameter
  sweeps, HTML report export.

## Who it is for

Subnet owners designing incentive mechanisms, validator operators who
want to prove their weights are independently computed, and researchers
comparing mechanism designs on equal footing.
