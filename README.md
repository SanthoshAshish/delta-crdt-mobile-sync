# When Does Scheduling Help? Delta-CRDT Synchronization on Battery-Constrained Replicas

**Y. Santhosh Ashish** · VIT-AP University, CSE (Data Analytics)

An empirical evaluation of **BW-δSync**, a rule-based layer that decides when a mobile replica sends pending Delta-CRDT state and whether to compress it, without changing merge semantics. The repository holds a Python simulator, the evaluation protocol, scripts and results. The paper is not included.

> **The results changed.** This project first reported bandwidth savings for BW-δSync. A later, stricter evaluation does **not** support that claim, or any benefit from adaptivity. The current results are below; the [original ones](#original-study-superseded) are kept for the record.

## Findings

Simulation of 5 replicas, 5 synthetic scenarios and 200 seeds each. Devices switch off at empty battery, senders learn a receiver's state only from acknowledgements and received data, and comparisons and decision rules were [fixed in a protocol](evaluation_v2/PROTOCOL.md) before the evaluation seeds were run.

- **Bytes:** no benefit over immediate sync with the same compression rule, in any scenario.
- **Energy per delivered megabyte:** 15–23% lower than immediate sync in four scenarios, and equivalent in `intermittent_mobile`. This held under all 31 changed settings tested.
- **Adaptivity:** not shown. In every scenario, at least one fixed timer period delivered as much within 30 ticks (to within 2 points) without BW-δSync being measurably cheaper.
- **Meaning of "energy":** with limited batteries, BW-δSync and immediate sync used similar total energy; BW-δSync delivered more data with it.

BW-δSync + T_max relative to each alternative, all using the same energy-based compression rule. Energy is the ratio of energy per delivered MB (below 1 favours BW-δSync); delivery is the difference in the share delivered within 30 ticks.

| Scenario | vs immediate: energy | delivery | vs 5-tick timer: energy | delivery |
|---|---|---|---|---|
| stable_good | 0.81 | +13.3 points | 1.06 | −8.2 points |
| degrading_network | 0.81 | +12.1 points | 1.06 | −6.8 points |
| low_battery_pressure | 0.85 | +2.5 points | 1.12 | −1.9 points (inconclusive) |
| bursty_urgent_updates | 0.77 | +16.9 points | 1.07 | −10.0 points |
| intermittent_mobile | 0.99 | +0.1 points | 1.31 | +4.1 points |

Intervals, byte costs and sensitivity results are in [`evaluation_v2/results/`](evaluation_v2/results/). Some cost intervals in `low_battery_pressure` and `intermittent_mobile` are wider than planned. These are simulated results with assumed energy constants, not measurements.

## Research question

Delta-state CRDTs reduce how much state replicas exchange. They do not decide when to send it. Does adapting that decision to bandwidth, connectivity, battery, pending size and urgency do better than sending immediately or on a fixed timer?

Minimal deltas, batching, compression and adaptive synchronization are established techniques, and this project does not claim to invent them.

## Approach

![BW-δSync architecture](BW_DeltaSync/figures/fig1_bwdeltasync_architecture.png)

The controller first removes what the receiver already knows, giving the effective delta size `Q_eff`. If nothing is new, it does nothing (`NOOP`). Otherwise it computes two scores:

```
Availability  A = 0.4·B + 0.3·C + 0.3·E      (bandwidth, connectivity, energy)
Pressure      P = 0.6·U + 0.4·Q_norm         (urgency, effective delta size)
```

| | P ≥ 0.5 | P < 0.5 |
|---|---|---|
| **A ≥ 0.5** | `SEND` | `AGGREGATE` |
| **A < 0.5** | `COMPRESS` | `DEFER` |

Overrides handle a large backlog (`Q_norm > 0.7`), very urgent updates (`U ≥ 0.9`) and critically low battery (`E < 0.05`, not charging).

**BW-δSync + T_max** adds a staleness valve: an `AGGREGATE` or `DEFER` decision becomes a transmission if that sender-to-receiver direction has not transmitted for more than 30 ticks, or has never transmitted. The timer tracks the last transmission, not the age of individual updates, and it acts only when the replicas are in contact. The base controller is kept separately so the effect of this safeguard is visible. This describes the controller; the findings above show that its adaptivity did not pay off against fixed timers.

The full decision workflow is in [Figure 2](BW_DeltaSync/figures/fig2_bwdeltasync_decision_flow.png).

## Project structure

```
.
├── requirements.txt            # original study
├── evaluation_v2/              # current evaluation: protocol, code, results
└── BW_DeltaSync/               # original study
    ├── crdt.py                     # GSet Delta-CRDT and compression model
    ├── controller.py               # BW-δSync, T_max extension, baselines
    ├── simulator.py                # Traces, replicas, energy model, metrics
    ├── experiments.py              # Five scenarios, CSVs and plots
    ├── sensitivity.py              # Weight and threshold sweep
    ├── receiver_knowledge_experiment.py
    ├── make_*.py                   # Figures 1 to 3
    ├── figures/
    └── results/
```

## How to run

Requires Python 3.11 or newer. Tested on Windows with Python 3.11.9.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate

# current evaluation
pip install -r evaluation_v2/requirements.txt
cd evaluation_v2
python freeze.py          # protocol and model code unchanged?
python test_analysis.py
python run_main.py        # writes to output/, leaves results/ untouched
```

See [`evaluation_v2/README.md`](evaluation_v2/README.md) for the other scripts. To reproduce the original study:

```bash
pip install -r requirements.txt
cd BW_DeltaSync
python experiments.py     # overwrites files in results/
python sensitivity.py
python receiver_knowledge_experiment.py
```

## Limitations

- **Simulation only.** No physical devices or measured network traces; data messages are never lost.
- **Energy, battery drain and compression are assumed models**, not calibrated to hardware.
- **Small scale:** one data type (GSet), five replicas, 250 ticks.
- **One hand-tuned controller.** The results do not show that no adaptive policy can beat a timer.
- **The best timer period was found after the fact** and differs between scenarios.
- **The same author built the controller and the evaluation**, and earlier results informed the hypotheses.

## References

- P. S. Almeida, A. Shoker and C. Baquero, *Delta State Replicated Data Types*, 2018.
- V. Enes et al., *Efficient Synchronization of State-Based CRDTs*, 2019.

## Original study (superseded)

**Do not rely on the conclusions in this section.** The numbers reproduce with the code in `BW_DeltaSync/`, but the design behind them has these problems:

- A device with an empty battery keeps transmitting.
- Each scenario has a single random seed.
- Senders read the receiver's exact state from the simulator.
- The byte savings come from compressing more often than the baseline, not from the choice of when to send.

Setup: 5 replicas, 250 ticks, seeds 1 to 5. In `degrading_network` conditions worsen toward mid-run and then recover. T_max is measured since the last transmission in a direction (never having transmitted counts as expired), not per update.

BW-δSync + T_max compared with the compressed delta baseline (simulated values):

| Scenario | Bytes, millions (baseline → T_max) | Transmissions | Estimated energy | Avg. delay, ticks |
|---|---|---|---|---|
| stable_good | 9.48 → 9.43 | 669 → 299 | 10,930 → 9,048 | 1.09 → 4.82 |
| degrading_network | 10.03 → 7.25 | 691 → 387 | 11,483 → 8,248 | 1.14 → 3.78 |
| low_battery_pressure | 9.47 → 6.29 | 688 → 405 | 11,020 → 7,735 | 1.02 → 3.06 |
| bursty_urgent_updates | 5.50 → 4.30 | 571 → 297 | 7,259 → 5,261 | 1.40 → 5.68 |
| intermittent_mobile | **19.24** → 20.16 | 262 → 228 | **16,996** → 17,596 | 6.38 → 7.11 |

- Fewer transmissions come at the cost of **higher average delay** in every scenario.
- In `intermittent_mobile`, the simpler compressed baseline uses fewer bytes and less energy.
- In `stable_good`, the byte difference is marginal (about 0.5%).
- The base controller without T_max sends slightly fewer bytes than the T_max version, but **did not converge** in any of the five scenarios.
- BW-δSync + T_max converged in all five scenarios and in all 65 sensitivity runs (13 parameter settings × 5 scenarios).

![Total bytes: compressed delta baseline vs BW-δSync + T_max](BW_DeltaSync/figures/fig3_total_bytes_comparison.png)

All strategies and metrics are in [`summary_metrics.csv`](BW_DeltaSync/results/summary_metrics.csv); the parameter sweep is in [`sensitivity_analysis.csv`](BW_DeltaSync/results/sensitivity_analysis.csv).

### Additional experiment: limited receiver knowledge

> **Correction: this experiment overstates the cost of limited knowledge.** The script makes a sender forget which updates it received *from* a peer, so it sends them straight back. This echo is about half of the data transmitted. A real sender would know the peer already has those updates, with no extra messages. The **"3.6 to 4.8 times more bytes"** figure should not be read as the cost of not knowing the receiver's state.

The results above are the **original experiments**, in which the sender reads the receiver's exact state from the simulator. This follow-up, run separately afterwards, tests how much the results depend on that assumption. Its numbers are not part of the original CSVs, figures or sensitivity analysis.

**What changed:** the sender knows only what it has itself already sent to that receiver. It sends every other update it holds, including ones the receiver already got from a third replica. Traces, seeds and controller parameters are unchanged.

| Scenario | Compressed baseline: bytes, millions (original → limited) | BW-δSync + T_max: bytes, millions (original → limited) |
|---|---|---|
| stable_good | 9.48 → 38.54 (4.1×) | 9.43 → 33.53 (3.6×) |
| degrading_network | 10.03 → 39.99 (4.0×) | 7.25 → 34.55 (4.8×) |
| low_battery_pressure | 9.47 → 38.25 (4.0×) | 6.29 → 29.42 (4.7×) |
| bursty_urgent_updates | 5.50 → 24.15 (4.4×) | 4.30 → 18.43 (4.3×) |
| intermittent_mobile | 19.24 → 89.53 (4.7×) | 20.16 → 90.94 (4.5×) |

- BW-δSync + T_max transmitted **3.6 to 4.8 times more bytes** than in the original runs. The baseline transmitted 4.0 to 4.7 times more.
- Compared with each other under limited knowledge, BW-δSync + T_max still used fewer bytes and less estimated energy in the same four scenarios, and more in `intermittent_mobile`.
- All these runs converged.

**Limitations of this experiment:**

- It is a pessimistic case. A real system could learn part of the receiver's state from acknowledgements, version vectors or digests, and would pay some metadata overhead to do so. Neither is modeled.
- Only the compressed baseline and BW-δSync + T_max are compared here. The other strategies and the sensitivity sweep were not rerun.
- It is simulation only, on the same five synthetic traces.

**Reproduce it:**

```bash
cd BW_DeltaSync
python receiver_knowledge_experiment.py
```

[`receiver_knowledge_experiment.py`](BW_DeltaSync/receiver_knowledge_experiment.py) imports the original code and changes its behaviour in memory only: the controller is told the receiver knows none of the pending delta, and `SEND` and `COMPRESS` transmit all of it. It also reruns the original mode and stops with an error if that no longer matches `summary_metrics.csv`. All values, including transmissions, energy and delay, are written to [`receiver_knowledge_experiment.csv`](BW_DeltaSync/results/receiver_knowledge_experiment.csv).
