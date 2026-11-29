"""Score wines with the registered @champion model: loaded directly, or via a served endpoint.

Usage:
    python src/predict.py                                   # load models:/...@champion in-process
    python src/predict.py --server http://127.0.0.1:5001    # call `mlflow models serve`
"""
import argparse
import json
import urllib.request

import mlflow

from common import CHAMPION, MODEL_NAME, TARGET, load_data, split


def sample_rows(n=3):
    _, test_x, _, test_y = split(load_data())
    return test_x.head(n), test_y.head(n)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", help="base URL of `mlflow models serve`")
    parser.add_argument("-n", type=int, default=3, help="number of test wines to score")
    args = parser.parse_args()

    rows, actual = sample_rows(args.n)
    if args.server:
        # MLflow's scoring protocol: POST /invocations with {"dataframe_split": {...}}
        body = json.dumps({"dataframe_split": rows.to_dict(orient="split")}).encode()
        req = urllib.request.Request(f"{args.server}/invocations", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as resp:
            predictions = json.load(resp)["predictions"]
        source = f"{args.server}/invocations"
    else:
        uri = f"models:/{MODEL_NAME}@{CHAMPION}"
        predictions = mlflow.pyfunc.load_model(uri).predict(rows).tolist()
        source = uri

    print(f"Scored by {source}:")
    for pred, true in zip(predictions, actual):
        print(f"  predicted {TARGET} {pred:.2f}   actual {true}")


if __name__ == "__main__":
    main()
