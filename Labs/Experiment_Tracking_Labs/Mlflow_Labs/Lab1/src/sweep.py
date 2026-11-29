"""Hyperparameter sweep with a promotion gate in the MLflow Model Registry.

1. Train one run per (alpha, l1_ratio) pair, as child runs of a parent "sweep" run.
2. Register the best run (lowest test RMSE) as a new version of the registered model.
3. Promotion gate: point the `@champion` alias at the new version ONLY if it beats the current
   champion's RMSE by more than --min-improvement. Otherwise it becomes `@challenger`, and the
   served model doesn't change.

Usage: python src/sweep.py [--alphas 0.01 0.1 1.0] [--l1-ratios 0.1 0.5 0.9] [--min-improvement 0.001]
"""
import argparse
import itertools
import sys
from datetime import datetime

import mlflow
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

from common import CHALLENGER, CHAMPION, DEFAULT_DATA, EXPERIMENT_NAME, MODEL_NAME, load_data, split
from train import log_model, train_one

DEFAULT_ALPHAS = [0.001, 0.01, 0.1, 0.5, 1.0]
DEFAULT_L1_RATIOS = [0.1, 0.5, 0.9]


def current_champion(client):
    """(version, rmse) of the version behind @champion, or (None, None) if there isn't one."""
    try:
        mv = client.get_model_version_by_alias(MODEL_NAME, CHAMPION)
    except MlflowException:
        return None, None
    return mv, client.get_run(mv.run_id).data.metrics["rmse"]


def promote(client, version, rmse, min_improvement):
    """Apply the promotion gate. Returns a human-readable decision."""
    champ, champ_rmse = current_champion(client)
    if champ is None:
        decision = f"no champion yet -> v{version} becomes @{CHAMPION}"
        alias = CHAMPION
    elif champ_rmse - rmse > min_improvement:
        decision = (f"v{version} RMSE {rmse:.4f} beats @{CHAMPION} v{champ.version} "
                    f"RMSE {champ_rmse:.4f} -> promoted to @{CHAMPION}")
        alias = CHAMPION
    else:
        decision = (f"v{version} RMSE {rmse:.4f} does not beat @{CHAMPION} v{champ.version} "
                    f"RMSE {champ_rmse:.4f} by > {min_improvement} -> @{CHALLENGER}; champion unchanged")
        alias = CHALLENGER
    client.set_registered_model_alias(MODEL_NAME, alias, version)
    client.set_model_version_tag(MODEL_NAME, version, "promotion_decision", decision)
    return decision


def run_sweep(df, alphas, l1_ratios, min_improvement=0.001, data_path=DEFAULT_DATA):
    mlflow.set_experiment(EXPERIMENT_NAME)
    client = MlflowClient()
    results = []
    with mlflow.start_run(run_name=f"sweep-{datetime.now():%Y%m%d-%H%M%S}") as parent:
        for alpha, l1 in itertools.product(alphas, l1_ratios):
            # Every run logs params + metrics; only the winner's model is saved (below),
            # since saving a model per run is by far the slowest part and only one is registered
            run_id, metrics, model = train_one(df, alpha, l1, data_path,
                                               run_name=f"a={alpha} l1={l1}", save_model=False)
            results.append({"run_id": run_id, "alpha": alpha, "l1_ratio": l1, "model": model, **metrics})
            print(f"  alpha={alpha:<6} l1_ratio={l1:<4} RMSE={metrics['rmse']:.4f}  R2={metrics['r2']:.4f}")

        best = min(results, key=lambda r: r["rmse"])
        with mlflow.start_run(run_id=best["run_id"], nested=True):
            log_model(best["model"], split(df)[1])
        mlflow.log_metrics({"best_rmse": best["rmse"], "best_r2": best["r2"], "n_runs": len(results)})
        mlflow.log_params({"best_alpha": best["alpha"], "best_l1_ratio": best["l1_ratio"]})

        mv = mlflow.register_model(f"runs:/{best['run_id']}/model", MODEL_NAME)
        decision = promote(client, mv.version, best["rmse"], min_improvement)
        mlflow.set_tag("promotion_decision", decision)
        return best, mv.version, decision, parent.info.run_id


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--alphas", type=float, nargs="+", default=DEFAULT_ALPHAS)
    parser.add_argument("--l1-ratios", type=float, nargs="+", default=DEFAULT_L1_RATIOS)
    parser.add_argument("--min-improvement", type=float, default=0.001,
                        help="RMSE a new model must win by to replace the champion")
    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # keep our prints in order with MLflow's logs

    print(f"Sweep: {len(args.alphas) * len(args.l1_ratios)} runs")
    best, version, decision, _ = run_sweep(load_data(), args.alphas, args.l1_ratios, args.min_improvement)
    print(f"Best: alpha={best['alpha']} l1_ratio={best['l1_ratio']} RMSE={best['rmse']:.4f} "
          f"R2={best['r2']:.4f} -> registered {MODEL_NAME} v{version}")
    print(f"Promotion gate: {decision}")


if __name__ == "__main__":
    main()
