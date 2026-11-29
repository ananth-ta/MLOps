# MLflow Lab: Experiment Tracking, Model Registry and a Promotion Gate

This lab uses **MLflow** to track machine-learning experiments, keep versions of the trained models, and serve the right version. The task is predicting red-wine quality (scored 3–9 by tasters) from 11 chemical measurements, using scikit-learn's ElasticNet regression.

The original lab files are kept unchanged in this folder: `linear_regression.py`, `serving.py`, the three notebooks and `course_notes.pdf`. The original script logs one run's parameters and metrics, and registers the model only when a database-backed tracking server is set up, which the lab never does. `serving.py` actually demonstrates how to record a model's package requirements; nothing in the original serves a model.

This version adds a complete tracking-to-serving workflow:

- **A hyperparameter sweep** where every run's parameters, metrics and training data are tracked, and runs are grouped under one parent run.
- **The Model Registry in use:** the best run of each sweep becomes a new model version.
- **A promotion gate:** the `@champion` alias, the version that gets served, moves to a new version **only if it beats the current champion**. Otherwise the new version is labelled `@challenger` and production is left alone.
- **Serving by alias:** `models:/wine-quality-elasticnet@champion`, so deploying a better model needs no change to the serving command.
- **Tests and CI** that check the gate, and serve and call the model.

---

## What changed from the original lab

| Original | Problem | Now |
|---|---|---|
| Model registered only `if tracking_url_type_store != "file"` | That workaround is obsolete. MLflow 3 records runs in a local SQLite database (`mlflow.db`) by default, which supports the registry. As written, the registry was never used. | Every sweep registers its best run as a new version, and an alias marks which version to serve. |
| Downloads the CSV from MLflow's GitHub `master` branch; on failure it logs the error and then crashes on the next line | Depends on the network and on a file in someone else's repository. | Reads the same dataset from the course repository's own copy (`../Lab2/data/winequality-red.csv`). |
| `train_test_split(data)` with no fixed seed | Runs are only comparable if every run is scored on the same rows. | A fixed seed (`split_seed=42`, logged as a parameter): all runs use the same 400 test wines. |
| One run per script invocation, with parameters from `sys.argv` | Comparing settings means running the script by hand, repeatedly. | `src/sweep.py` runs a whole grid, with the runs grouped under a parent. |
| No record of which data a run used | You can't tell later what a model was trained on. | `mlflow.log_input` records the dataset, its source and a digest of its contents with every run. |
| Unpinned `requirements.txt` that includes `xgboost` and `ipykernel` | Results change as packages update; unused packages. | `mlflow` 3.18.0, `scikit-learn` 1.9.1, `pandas` 3.1.0, pinned. |
| Print statement says `l2_ratio` | It means `l1_ratio`. | Fixed. |
| Every model saved with MLflow's automatic dependency scan | Slow: about 10 s per run on Windows. | Only the winning run saves its model, and its requirements are stated explicitly. **A 15-run sweep went from 2 m 32 s to 17.6 s.** |

### How the promotion gate works ([src/sweep.py](src/sweep.py))
1. Train one run for each (`alpha`, `l1_ratio`) pair, as child runs of a parent `sweep-<timestamp>` run.
2. Pick the run with the lowest test RMSE, save its model, and register it as a new version of `wine-quality-elasticnet`.
3. Compare it with the version currently aliased `@champion`:
   - **no champion yet:** it becomes `@champion`
   - **RMSE better by more than `--min-improvement`** (default 0.001): it becomes `@champion`
   - **otherwise:** it becomes `@challenger`, and **the champion is unchanged**
4. Record the reason as a `promotion_decision` tag on the version and on the sweep run.

The served model (`@champion`) therefore changes only when the evidence says it should, and the registry records why.

---

## Project structure
```
Lab1/
├── src/
│   ├── common.py         # data path, split, metrics, experiment/model/alias names
│   ├── train.py          # one tracked run (params, metrics, dataset, model)
│   ├── sweep.py          # grid sweep + register best + promotion gate
│   └── predict.py        # score with @champion: loaded in-process, or via the model server
├── tests/
│   ├── conftest.py       # gives each test its own throwaway tracking database
│   └── test_lab.py
├── requirements.txt
├── .gitignore            # mlflow.db, mlruns/ (local results, not source code)
├── linear_regression.py  # ┐
├── serving.py            # │ original lab materials, unchanged
├── *.ipynb, *.png, course_notes.pdf  # ┘
└── README.md
```
The data is read from `../Lab2/data/winequality-red.csv` (1,599 wines), which is part of the same repository.

---

## Prerequisites

| Requirement | Version used | Notes |
|---|---|---|
| Python | 3.13 (3.11+ works) | [python.org/downloads](https://www.python.org/downloads/). On Windows, tick **"Add python.exe to PATH"** in the installer. |
| Git | any recent | [git-scm.com](https://git-scm.com/downloads) |
| `curl` | any | Optional, for calling the model server by hand. Built into Windows 10+, macOS and Linux. |

No cloud account, Docker or database server is needed. MLflow stores everything in `mlflow.db` and `mlruns/` in the lab folder.

---

## Setup
```bash
git clone https://github.com/ananth-ta/MLOps.git
cd MLOps/Labs/Experiment_Tracking_Labs/Mlflow_Labs/Lab1

python -m venv .venv
# Windows (PowerShell):   .venv\Scripts\activate
# Windows (Git Bash):     source .venv/Scripts/activate
# macOS / Linux:          source .venv/bin/activate

pip install -r requirements.txt pytest
pytest -q tests          # 9 passed
```
**Run every command below from this `Lab1` folder.** MLflow finds `mlflow.db` relative to where you start it.

MLflow prints `INFO` log lines alongside the output below. Set `MLFLOW_DISABLE_AGENT_HINT=1` to hide one that isn't relevant here.

---

## Running the lab

The output shown is from an actual run.

### Step 1: One tracked run
```bash
python src/train.py --alpha 0.5 --l1-ratio 0.5
```
```
ElasticNet(alpha=0.5, l1_ratio=0.5): RMSE=0.7436  MAE=0.6043  R2=0.1060  run_id=d062c288ec1e4dbd826d5f67a5f1ecfa
```
The run is recorded in the `wine-quality` experiment, with its parameters, metrics, dataset and saved model (including its input schema and an example input).

### Step 2: Sweep, register, promote
```bash
python src/sweep.py
```
```
Sweep: 15 runs
  alpha=0.001  l1_ratio=0.1  RMSE=0.6257  R2=0.3671
  alpha=0.001  l1_ratio=0.5  RMSE=0.6260  R2=0.3665
  alpha=0.001  l1_ratio=0.9  RMSE=0.6263  R2=0.3660
  alpha=0.01   l1_ratio=0.1  RMSE=0.6374  R2=0.3433
  alpha=0.01   l1_ratio=0.5  RMSE=0.6406  R2=0.3367
  alpha=0.01   l1_ratio=0.9  RMSE=0.6424  R2=0.3329
  alpha=0.1    l1_ratio=0.1  RMSE=0.6721  R2=0.2698
  alpha=0.1    l1_ratio=0.5  RMSE=0.6916  R2=0.2267
  alpha=0.1    l1_ratio=0.9  RMSE=0.6973  R2=0.2140
  alpha=0.5    l1_ratio=0.1  RMSE=0.7025  R2=0.2021
  alpha=0.5    l1_ratio=0.5  RMSE=0.7436  R2=0.1060
  alpha=0.5    l1_ratio=0.9  RMSE=0.7845  R2=0.0051
  alpha=1.0    l1_ratio=0.1  RMSE=0.7254  R2=0.1493
  alpha=1.0    l1_ratio=0.5  RMSE=0.7851  R2=0.0036
  alpha=1.0    l1_ratio=0.9  RMSE=0.7844  R2=0.0053
Successfully registered model 'wine-quality-elasticnet'.
Created version '1' of model 'wine-quality-elasticnet'.
Best: alpha=0.001 l1_ratio=0.1 RMSE=0.6257 R2=0.3671 -> registered wine-quality-elasticnet v1
Promotion gate: no champion yet -> v1 becomes @champion
```
The pattern is clear: **more regularisation (larger `alpha`) hurts**. This model has few features and needs little shrinkage. The best R² is about 0.37: a linear model only partly explains wine quality.

### Step 3: The gate protects the champion
A sweep that only tries heavily regularised models:
```bash
python src/sweep.py --alphas 0.5 1.0 --l1-ratios 0.5 0.9
```
```
Best: alpha=0.5 l1_ratio=0.5 RMSE=0.7436 R2=0.1060 -> registered wine-quality-elasticnet v2
Promotion gate: v2 RMSE 0.7436 does not beat @champion v1 RMSE 0.6257 by > 0.001 -> @challenger; champion unchanged
```
A sweep that tries even less regularisation:
```bash
python src/sweep.py --alphas 0.0001 0.0005 --l1-ratios 0.1 --min-improvement 0
```
```
Best: alpha=0.0001 l1_ratio=0.1 RMSE=0.6236 R2=0.3714 -> registered wine-quality-elasticnet v3
Promotion gate: v3 RMSE 0.6236 beats @champion v1 RMSE 0.6257 -> promoted to @champion
```
The registry now holds three versions, each recording why it did or didn't become the champion:
```
aliases: {'challenger': 2, 'champion': 3}
v1: rmse=0.6257 | no champion yet -> v1 becomes @champion
v2: rmse=0.7436 | v2 RMSE 0.7436 does not beat @champion v1 RMSE 0.6257 by > 0.001 -> @challenger; champion unchanged
v3: rmse=0.6236 | v3 RMSE 0.6236 beats @champion v1 RMSE 0.6257 -> promoted to @champion
```

### Step 4: Browse in the MLflow UI
```bash
mlflow ui --port 5000
```
Open **http://127.0.0.1:5000**:
- **Experiments → wine-quality:** each sweep is a parent run with its child runs nested underneath. Select several runs and click **Compare** to chart RMSE against `alpha`.
- **Models → wine-quality-elasticnet:** the versions, their `@champion` / `@challenger` aliases, and the `promotion_decision` tags.

Stop it with **Ctrl+C**.

### Step 5: Use the champion
Load it by alias, in Python:
```bash
python src/predict.py
```
```
Scored by models:/wine-quality-elasticnet@champion:
  predicted quality 5.35   actual 6
  predicted quality 5.05   actual 5
  predicted quality 5.64   actual 6
```
Or serve it as a REST API with MLflow's built-in model server:
```bash
mlflow models serve -m "models:/wine-quality-elasticnet@champion" --env-manager local -p 5001
```
`--env-manager local` serves with the current Python environment. Without it, MLflow builds a separate environment first, which is slow, especially on Windows. In a second terminal (same folder, environment activated):
```bash
python src/predict.py --server http://127.0.0.1:5001
```
```
Scored by http://127.0.0.1:5001/invocations:
  predicted quality 5.35   actual 6
  predicted quality 5.05   actual 5
  predicted quality 5.64   actual 6
```
Or with `curl` (in PowerShell, use `curl.exe`):
```bash
curl -X POST http://127.0.0.1:5001/invocations -H "Content-Type: application/json" -d '{"dataframe_split":{"columns":["fixed acidity","volatile acidity","citric acid","residual sugar","chlorides","free sulfur dioxide","total sulfur dioxide","density","pH","sulphates","alcohol"],"data":[[7.4,0.7,0.0,1.9,0.076,11.0,34.0,0.9978,3.51,0.56,9.4]]}}'
```
```json
{"predictions": [5.058770713903061]}
```
Input that doesn't match the model's logged schema, such as missing columns, is rejected with **HTTP 400** (`"error_code": "INVALID_PARAMETER_VALUE"`). Because the server loads `@champion`, deploying a newly promoted model only means restarting the server. The command stays the same.

---

## Tests and CI
[tests/test_lab.py](tests/test_lab.py): 9 tests, each against its own throwaway tracking database, so they never touch your `mlflow.db`. They cover:
- a fixed data split, and the metric calculations
- each run records its parameters, metrics, dataset and a loadable model
- identical parameters give identical metrics
- the promotion gate: first champion, worse model rejected, better model promoted, and a too-small improvement blocked by the margin
- the champion loads by its alias

[`.github/workflows/lab5_mlflow.yml`](../../../../.github/workflows/lab5_mlflow.yml) runs on every push that touches this lab. It runs the tests, then a real sweep, then checks that a worse sweep leaves the champion unchanged. Finally it **serves `@champion`** and scores wines over HTTP.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `Registered Model with name=wine-quality-elasticnet not found` | No sweep has registered a model in this `mlflow.db` yet: run `python src/sweep.py` first, from the `Lab1` folder. |
| The UI shows no runs | `mlflow ui` was started from a different folder; start it from `Lab1`, where `mlflow.db` is. |
| `mlflow models serve` hangs creating an environment | Add `--env-manager local`. |
| Port 5000 or 5001 already in use | Use another port, e.g. `--port 5050` / `-p 5051`. |
| Start fresh | Stop any MLflow servers, then delete `mlflow.db` and `mlruns/`. |

---

## Acknowledgements
Based on the [MLflow lab](https://github.com/raminmohammadi/MLOps/tree/main/Labs/Experiment_Tracking_Labs/Mlflow_Labs/Lab1) from the IE 7374 course repository. Dataset: P. Cortez et al., *Modeling wine preferences by data mining from physicochemical properties*, Decision Support Systems, 2009 (UCI Wine Quality). Implementation and README written with assistance from Claude Code (Anthropic).
