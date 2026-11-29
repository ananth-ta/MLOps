"""Shared settings and helpers for training, sweeping and predicting."""
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split

LAB_DIR = Path(__file__).resolve().parent.parent
# The same Wine Quality (red) data the original downloaded from MLflow's GitHub; a copy ships
# with the sibling Lab2, so runs don't depend on the network and always see identical data
DEFAULT_DATA = LAB_DIR.parent / "Lab2" / "data" / "winequality-red.csv"

EXPERIMENT_NAME = "wine-quality"
MODEL_NAME = "wine-quality-elasticnet"
CHAMPION = "champion"      # registry alias of the version that should be served
CHALLENGER = "challenger"  # latest version that did NOT beat the champion
TARGET = "quality"
SPLIT_SEED = 42            # fixed, so every run is scored on exactly the same test rows


def load_data(path=DEFAULT_DATA):
    df = pd.read_csv(path)
    if TARGET not in df.columns:
        raise ValueError(f"{path} has no '{TARGET}' column")
    return df


def split(df):
    """75/25 train/test split, identical for every run."""
    train, test = train_test_split(df, test_size=0.25, random_state=SPLIT_SEED)
    return (train.drop(columns=[TARGET]), test.drop(columns=[TARGET]),
            train[TARGET], test[TARGET])


def eval_metrics(actual, predicted):
    return {
        "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
        "mae": float(mean_absolute_error(actual, predicted)),
        "r2": float(r2_score(actual, predicted)),
    }
