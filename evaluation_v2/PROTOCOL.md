# BW-δSync evaluation protocol

Status: **approved and frozen on 2026-12-31**, including items 2-11 of section 9.
Only bug fixes are allowed from here; each is logged in section 10 and every
affected run is repeated.

## 1. What was already known when this was written

- The original results on seeds 1-5, and the finding that compress-everything
  immediate sync is expected to use fewer bytes than BW-δSync on those seeds.
- Development runs on seeds 1-5 (stages 1-6), used to check correctness.

The hypotheses are informed by these. The pilot (900-909) and main (1000-1199)
seeds have not been run.

## 2. Methods

| Name | Timing | Compression |
|---|---|---|
| BW-orig | BW-δSync with `T_max` = 30 | Its own choice |
| BW-base-orig | BW-δSync without `T_max` | Its own choice |
| imm / fix / bw + N, A, E | Immediate, fixed period 5, BW+`T_max` | Never, always, only if it saves energy |
| imm-H | Immediate | Above 64,000 bytes (existing baseline) |

E compresses when the payload exceeds `cpu / (0.0008 × (1 − ratio))`, which is
6,250 bytes at ratio 0.6 and CPU cost 2. At exactly that size it does not.

## 3. Primary conditions

| Item | Setting |
|---|---|
| Knowledge | Acknowledgements, 0% reply loss, 1-tick delay, inference from received data |
| Replies | 16 + 8 per origin + 8 per exception bytes; receiver pays energy; no wake-up cost |
| Battery | Shutdown on; off at 0, on again at 0.02 or more; no idle drain while off; drain ×1 |
| Compression | Ratio 0.6, CPU cost 2 |
| Scenarios | The five in `experiments.py`, each re-seeded with every run seed |

Data messages are never lost. All other constants are those in `simulator.py`
and `controller.py`.

## 4. Primary comparisons

| ID | Comparison (A − B) | Question |
|---|---|---|
| P1 | bw-N − imm-N | Scheduling effect without compression |
| P2 | bw-E − imm-E | Scheduling effect with sensible compression |
| P3 | bw-E − fix-E | Adaptive versus fixed timing |
| M1 | BW-orig − imm-E | Whole method versus a strong simple baseline; no scheduling claim |

## 5. Metrics

| Metric | Definition | Margin |
|---|---|---|
| DR30 | Pairs delivered within 30 ticks ÷ offered pairs | ±0.02 (difference) |
| Byte cost | (data + reply bytes) ÷ delivered payload bytes | 0.98-1.02 (ratio) |
| Energy cost | Total energy ÷ delivered payload MB | 0.98-1.02 (ratio) |

A pair is (update, non-origin replica). Offered pairs include dropped updates.
Updates created in the last 30 ticks have a shorter window; this affects every
method and is not corrected.

Secondary, reported without claims: final delivery ratio, size-weighted DR30,
total bytes and energy, transmissions, delay capped at 60 ticks, dropped,
pending (active, stranded), unacknowledged, redundant receptions, shutdowns,
uptime, convergence (Wilson intervals).

## 6. Seeds and statistics

**Pilot.** Seeds 900-909; only bw-N, imm-N, bw-E, imm-E, fix-E and BW-orig.
Paired values per seed: `A − B` for DR30, `ln A − ln B` for costs. The script
keeps per-seed results in memory only and outputs standard deviations, counts
of undefined values and the resulting n. No means, signs or rankings.

**Sample size.** For each of 60 cells (4 comparisons × 3 metrics × 5 scenarios):
`h(n) = t(n−1, 1−α′/2) × s_U / √n`, with `α′ = 0.05/12`,
`s_U = s × √(9/χ²₀.₂₀,₉)` (about 1.29 s). Targets: h ≤ 0.01 for DR30 and
h ≤ ln(1.02)/2 for costs. n is the smallest of 50, 100, 200 meeting every cell.
If 200 is not enough, 200 is used and the imprecise cells are labelled.

**Main run.** The first n of seeds 1000-1199. No interim looks.

**Intervals.** Paired percentile bootstrap at level 1 − 0.05/12, 100,000
resamples, bootstrap seed 20261231. Cost intervals are computed on log ratios
and reported as ratios. Also median, interquartile range, win rate and the
realized half-width. SciPy, needed for the t quantile, is pinned at stage 7.

**Undefined values.** A run that delivers nothing has no cost. It is reported
as a failure, never dropped silently, and that cell is inconclusive.

## 7. Verdicts and claims

| Adjusted interval | Verdict |
|---|---|
| Entirely beyond the margin | Better or worse |
| Entirely within it | Practically equivalent |
| Crosses a margin | Inconclusive |

A comparison **succeeds** for a cost in a scenario if the cost is Better and
the DR30 difference has its lower bound above −0.02. If A's final delivery is
more than 2 points below B's, that is stated beside the claim. Claims are per
scenario.

| Result | Allowed claim |
|---|---|
| P1 and P2 succeed | Scheduling improves that cost there |
| Only one succeeds | The benefit depends on the compression policy |
| P3 succeeds and BW beats the fixed-period curve | Adaptivity helps beyond batching |
| P3 or the curve fails | No adaptivity claim |
| Only M1 succeeds | The whole method wins; scheduling is not shown to be the cause |
| Benefit only with exact knowledge or no shutdown | No claim under realistic limits |
| Equivalent, inconclusive or worse | Say exactly that; reconsider "Bandwidth-Aware" in the title |

**The fixed-period curve.** For periods p in {1, 2, 3, 5, 8, 12} with policy E,
period p *dominates* bw-E if its DR30 is not worse than bw-E's (lower bound of
fix − bw above −0.02) and bw-E's cost is not Better than its cost. BW beats the
curve only if no period dominates it.

## 8. Sensitivity tests

Run after the main analysis, on the same seeds, changing one thing at a time.
They can weaken or remove a claim, never create one.

| ID | Change |
|---|---|
| S1 | Fixed periods 1, 2, 3, 5, 8, 12 |
| S2 | Knowledge: exact, limited, limited-infer, ack without inference |
| S3 | No shutdown; radio drain 2×, 0.5×, 0.25× |
| S4 | Per-update deadline in place of `T_max` (dl-N, A, E, orig) |
| S5 | 64,000-byte threshold for fixed and BW |
| S6 | Ratio 0.4 and 0.8; CPU cost 1 and 4 |
| S7 | Reply loss 10% and 30%; delay 5; full wake-up cost; 16-byte data headers |
| S8 | The 13 controller settings, for bw-N, bw-E and BW-orig |
| S9 | Recovery run: 200 more ticks, all charging, no new updates |

## 9. Changes since the approved plan (revision 3)

Approved separately:
1. A device treats a peer that sent it an update as holding it. The old
   behaviour is the "without inference" ablation.

Approved with this protocol:
2. Sequence numbers are assigned when an update is accepted.
3. A powered-off device has no idle drain.
4. A reply arrives after that tick's power check and before its contacts.
5. In exact mode the deadline ignores updates the receiver already has.
6. A tiny tolerance keeps the 6,250-byte tie uncompressed.
7. New S2 mode `limited-infer`, because `limited` sends data back to its source.
8. S6 values (ratio 0.4, 0.8; CPU 1, 4), which the plan did not specify.
9. The fixed-period "dominates" rule in section 7, which the plan did not specify.
10. S9 replays the first 200 ticks' links and contacts.
11. Bootstrap seed 20261231.

## 10. Log of fixes after freezing

None yet.

## Still to be written

Pilot, main-run and analysis scripts (stages 7 and 8). They implement sections
6 and 7 and are tested on synthetic numbers before touching pilot or main seeds.
