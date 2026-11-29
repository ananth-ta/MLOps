"""Train one ElasticNet model and log everything about the run to MLflow.

Usage: python src/train.py [--alpha 0.5] [--l1-ratio 0.5]
"""
import argparse
import sys
from pathlib import Path

import mlflow
import sklearn
from mlflow.models import infer_signature
from sklearn.linear_model import ElasticNet

from common import DEFAULT_DATA, EXPERIMENT_NAME, SPLIT_SEED, TARGET, eval_metrics, load_data, split

# Stating the serving requirements explicitly skips MLflow's slow automatic dependency scan
PIP_REQUIREMENTS = [f"mlflow=={mlflow.__version__}", f"scikit-learn=={sklearn.__version__}"]


def log_model(model, test_x):
    """Save the model to the active run, with its input/output schema and an example input."""
    mlflow.sklearn.log_model(
        model,
        name="model",
        signature=infer_signature(test_x, model.predict(test_x)),
        input_example=test_x.head(3),
        pip_requirements=PIP_REQUIREMENTS,
    )


def train_one(df, alpha, l1_ratio, data_path=DEFAULT_DATA, run_name=None, save_model=True):
    """
    Fit ElasticNet and log params, metrics and the dataset (and, if save_model, the model)
    as one MLflow run. Call after mlflow.set_experiment; nests under an active run.
    Returns (run_id, metrics, fitted model).
    """
    train_x, test_x, train_y, test_y = split(df)
    with mlflow.start_run(run_name=run_name, nested=mlflow.active_run() is not None) as run:
        model = ElasticNet(alpha=alpha, l1_ratio=l1_ratio, random_state=42).fit(train_x, train_y)
        metrics = eval_metrics(test_y, model.predict(test_x))

        mlflow.log_params({"alpha": alpha, "l1_ratio": l1_ratio, "split_seed": SPLIT_SEED})
        mlflow.log_metrics(metrics)
        # Records which data (and its digest) the run was trained on
        mlflow.log_input(mlflow.data.from_pandas(df, source=Path(data_path).resolve().as_uri(), targets=TARGET,
                                                 name="winequality-red"), context="training")
        if save_model:
            log_model(model, test_x)
        return run.info.run_id, metrics, model


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--alpha", type=float, default=0.5)
    parser.add_argument("--l1-ratio", type=float, default=0.5)
    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # keep our prints in order with MLflow's logs

    mlflow.set_experiment(EXPERIMENT_NAME)
    run_id, m, _ = train_one(load_data(), args.alpha, args.l1_ratio)
    print(f"ElasticNet(alpha={args.alpha}, l1_ratio={args.l1_ratio}): "
          f"RMSE={m['rmse']:.4f}  MAE={m['mae']:.4f}  R2={m['r2']:.4f}  run_id={run_id}")


if __name__ == "__main__":
    main()
