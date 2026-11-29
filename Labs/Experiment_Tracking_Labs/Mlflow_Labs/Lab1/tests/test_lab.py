import mlflow
import numpy as np
import pytest
from mlflow import MlflowClient

from common import CHALLENGER, CHAMPION, EXPERIMENT_NAME, MODEL_NAME, eval_metrics, load_data, split
from sweep import run_sweep
from train import train_one


@pytest.fixture(scope="module")
def df():
    return load_data()


# ---------- data and metrics ----------

def test_data_and_split_are_fixed(df):
    assert len(df) == 1599 and "quality" in df.columns
    a, b = split(df), split(df)
    assert list(a[1].index) == list(b[1].index)  # same test rows every time
    assert len(a[1]) == 400


def test_eval_metrics_perfect_and_known():
    y = np.array([3.0, 5.0, 7.0])
    assert eval_metrics(y, y) == {"rmse": 0.0, "mae": 0.0, "r2": 1.0}
    m = eval_metrics(y, y + 1)
    assert m["rmse"] == pytest.approx(1.0) and m["mae"] == pytest.approx(1.0)


# ---------- tracking ----------

def test_train_one_logs_params_metrics_dataset_and_model(tracking, df):
    mlflow.set_experiment(EXPERIMENT_NAME)
    run_id, metrics, _ = train_one(df, alpha=0.1, l1_ratio=0.5)
    run = MlflowClient().get_run(run_id)
    assert run.data.params["alpha"] == "0.1" and run.data.params["l1_ratio"] == "0.5"
    assert run.data.metrics["rmse"] == pytest.approx(metrics["rmse"])
    assert run.inputs.dataset_inputs[0].dataset.name == "winequality-red"
    model = mlflow.pyfunc.load_model(f"runs:/{run_id}/model")
    assert model.metadata.get_input_schema() is not None
    assert len(model.predict(split(df)[1].head(2))) == 2


def test_same_params_reproduce_same_metrics(tracking, df):
    mlflow.set_experiment(EXPERIMENT_NAME)
    _, m1, _ = train_one(df, 0.01, 0.5, save_model=False)
    _, m2, _ = train_one(df, 0.01, 0.5, save_model=False)
    assert m1 == m2


# ---------- sweep + promotion gate ----------

def aliases():
    return MlflowClient().get_registered_model(MODEL_NAME).aliases


def test_first_sweep_promotes_best_to_champion(tracking, df):
    best, version, decision, parent = run_sweep(df, [0.001, 1.0], [0.5])
    assert best["alpha"] == 0.001                       # lower regularisation wins here
    assert aliases() == {CHAMPION: int(version)}
    assert "no champion yet" in decision
    # sweep runs are children of the parent run, and only the winner has a saved model
    children = mlflow.search_runs(filter_string=f"tags.mlflow.parentRunId = '{parent}'")
    assert len(children) == 2


def test_worse_model_does_not_replace_champion(tracking, df):
    _, v1, _, _ = run_sweep(df, [0.001], [0.5])
    _, v2, decision, _ = run_sweep(df, [1.0], [0.9])    # much worse
    assert aliases() == {CHAMPION: int(v1), CHALLENGER: int(v2)}
    assert "champion unchanged" in decision


def test_better_model_replaces_champion(tracking, df):
    _, v1, _, _ = run_sweep(df, [1.0], [0.9])
    _, v2, decision, _ = run_sweep(df, [0.001], [0.5], min_improvement=0)
    assert aliases()[CHAMPION] == int(v2)
    assert "promoted" in decision


def test_margin_blocks_tiny_improvement(tracking, df):
    _, v1, _, _ = run_sweep(df, [0.001], [0.1])
    # alpha=0.0005 is only ~0.001 RMSE better: not enough with a 0.01 margin
    _, v2, _, _ = run_sweep(df, [0.0005], [0.1], min_improvement=0.01)
    assert aliases()[CHAMPION] == int(v1)


def test_champion_loads_by_alias(tracking, df):
    run_sweep(df, [0.001], [0.5])
    model = mlflow.pyfunc.load_model(f"models:/{MODEL_NAME}@{CHAMPION}")
    preds = model.predict(split(df)[1].head(5))
    assert len(preds) == 5 and all(3 <= p <= 9 for p in preds)
