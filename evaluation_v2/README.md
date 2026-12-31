# Corrected evaluation

This folder holds the evaluation that supersedes the original results in `../BW_DeltaSync`.
It adds battery shutdown, acknowledgement-based receiver knowledge, controlled compression
policies and 200 seeds per scenario. The original code is not modified.

## Contents

| Path | What it is |
|---|---|
| `PROTOCOL.md` | Comparisons, metrics, margins and verdict rules, frozen before the evaluation seeds were run |
| `src/` | Model code. `freeze.py` checks it and the protocol against `freeze_manifest.json` |
| `analysis/` | Sample-size and verdict rules |
| `run_pilot.py`, `run_main.py`, `run_sensitivity.py` | The experiments |
| `test_analysis.py`, `test_acknowledgements.py` | Tests |
| `results/` | Result files; `runs.csv` has one row for each of the 12,000 main runs |

`PROTOCOL.md` mentions development "stages". Their scripts are not published, apart from
those listed above. It was not registered with any external body.

## Run

Tested on Windows with Python 3.11.9. From this folder:

```bash
pip install -r requirements.txt
python freeze.py
python test_analysis.py
python test_acknowledgements.py
python run_pilot.py
python run_main.py
python run_sensitivity.py
```

Outputs go to `output/`, so the committed results are never overwritten. The published run
scripts differ from the ones that produced `results/` only in file locations and in dropping
a check of unpublished local files.

## Reading the results

- **Costs are per delivered payload byte.** Under battery limits, lower energy cost mostly
  means more data delivered for similar total energy, not less energy used.
- `verdict` is relative to a 2% margin (costs) or 2 points (delivery within 30 ticks).
- Rows with `precise = False` in `primary_comparisons.csv` missed the planned precision.
- Sensitivity results can weaken a claim but cannot create one.
