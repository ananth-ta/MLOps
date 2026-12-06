"""Hyperparameter sweep on Fashion-MNIST, fully logged to TensorBoard.

For every trial TensorBoard gets: training/validation curves and the learning rate (Scalars),
weight histograms (Histograms/Distributions), the model's layer graph (Graphs), a confusion-matrix
image per epoch (Images), and the trial's hyperparameters + results (HParams).

Model selection uses a held-out VALIDATION set; the TEST set is used once, for the winner only.

Usage:
    python src/tb_sweep.py                    # full sweep (8 trials, up to 15 epochs each)
    python src/tb_sweep.py --quick            # small, fast sweep for a smoke test
    tensorboard --logdir logs                 # then open http://localhost:6006
"""
import argparse
import itertools
import shutil
import sys
from pathlib import Path

import numpy as np
import tensorflow as tf
from tensorboard.plugins.hparams import api as hp

LAB_DIR = Path(__file__).resolve().parent.parent
CLASS_NAMES = ["T-shirt/top", "Trouser", "Pullover", "Dress", "Coat",
               "Sandal", "Shirt", "Sneaker", "Bag", "Ankle boot"]
VAL_SIZE = 10_000
SEED = 42

HP_UNITS = hp.HParam("num_units", hp.Discrete([64, 128]))
HP_DROPOUT = hp.HParam("dropout", hp.Discrete([0.2, 0.4]))  # Discrete: only these are tried
HP_OPTIMIZER = hp.HParam("optimizer", hp.Discrete(["adam", "sgd"]))
HPARAMS = [HP_UNITS, HP_DROPOUT, HP_OPTIMIZER]
# Learning rate each optimizer starts from (SGD needs a much larger one than Adam)
START_LR = {"adam": 1e-3, "sgd": 5e-2}

# The trial's results are written to a "results" sub-run and declared with group="results".
# With the default empty group, TensorBoard 2.22's HParams plugin builds the run name with
# os.path.join(trial, "") and strips only a trailing "/", so on Windows it looks for a run
# named "trial\" (trailing backslash), finds none, and shows no metric values. A named group works on every OS.
RESULTS_GROUP = "results"
METRICS = [
    hp.Metric("best_val_accuracy", group=RESULTS_GROUP, display_name="Best val accuracy"),
    hp.Metric("best_val_loss", group=RESULTS_GROUP, display_name="Best val loss"),
    hp.Metric("epochs_trained", group=RESULTS_GROUP, display_name="Epochs trained"),
]


# ---------- data ----------

def load_data(quick=False):
    """Fashion-MNIST as float32 in [0, 1], split into train / validation / test."""
    (x, y), (x_test, y_test) = tf.keras.datasets.fashion_mnist.load_data()
    x, x_test = x.astype("float32") / 255.0, x_test.astype("float32") / 255.0
    # The last 10,000 training images become the validation set (fixed, not shuffled)
    x_train, y_train, x_val, y_val = x[:-VAL_SIZE], y[:-VAL_SIZE], x[-VAL_SIZE:], y[-VAL_SIZE:]
    if quick:
        x_train, y_train, x_val, y_val = x_train[:3000], y_train[:3000], x_val[:1000], y_val[:1000]
        x_test, y_test = x_test[:1000], y_test[:1000]
    return (x_train, y_train), (x_val, y_val), (x_test, y_test)


# ---------- model ----------

def build_model(units, dropout, optimizer):
    tf.keras.utils.set_random_seed(SEED)  # same initial weights for every trial
    model = tf.keras.Sequential([
        tf.keras.Input(shape=(28, 28), name="image"),
        tf.keras.layers.Flatten(),
        tf.keras.layers.Dense(units, activation="relu", name="hidden"),
        tf.keras.layers.Dropout(dropout),
        tf.keras.layers.Dense(10, activation="softmax", name="output"),
    ])
    opt = {"adam": tf.keras.optimizers.Adam, "sgd": tf.keras.optimizers.SGD}[optimizer]
    model.compile(optimizer=opt(learning_rate=START_LR[optimizer]),
                  loss="sparse_categorical_crossentropy", metrics=["accuracy"])
    return model


# ---------- a callback that adds to what keras.callbacks.TensorBoard logs ----------

def confusion_image(y_true, y_pred, cell=28):
    """Confusion matrix as a (1, H, W, 1) uint8 image: row = true class, column = predicted.
    Each row is normalised, so brightness = fraction of that class predicted as each class.
    Drawn with numpy only (no plotting library needed)."""
    cm = tf.math.confusion_matrix(y_true, y_pred, num_classes=10).numpy().astype("float64")
    cm = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1)
    img = np.kron(cm, np.ones((cell, cell)))  # upscale each cell to cell x cell pixels
    return (img * 255).astype("uint8")[np.newaxis, :, :, np.newaxis]


class ConfusionMatrixLogger(tf.keras.callbacks.Callback):
    """Logs a validation confusion-matrix image every epoch (TensorBoard Images tab)."""

    def __init__(self, log_dir, x_val, y_val):
        super().__init__()
        self.writer = tf.summary.create_file_writer(str(Path(log_dir) / "validation"))
        self.x_val, self.y_val = x_val, y_val

    def on_epoch_end(self, epoch, logs=None):
        y_pred = np.argmax(self.model.predict(self.x_val, verbose=0), axis=1)
        with self.writer.as_default():
            tf.summary.image("confusion_matrix", confusion_image(self.y_val, y_pred), step=epoch)




# ---------- one trial ----------

def run_trial(run_dir, hparams, data, max_epochs, patience=3):
    """Train one configuration; log everything under run_dir. Returns (results, model)."""
    (x_train, y_train), (x_val, y_val), _ = data
    model = build_model(hparams[HP_UNITS], hparams[HP_DROPOUT], hparams[HP_OPTIMIZER])
    callbacks = [
        # Scalars (loss, accuracy and learning rate per epoch), weight Histograms,
        # and the model's conceptual Graph
        tf.keras.callbacks.TensorBoard(log_dir=str(run_dir), histogram_freq=1, write_graph=True),
        # Stop when validation loss stops improving, and keep the best epoch's weights
        tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=patience,
                                         restore_best_weights=True),
        # Halve the learning rate when validation loss plateaus
        tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.5, patience=1, min_lr=1e-5),
        ConfusionMatrixLogger(run_dir, x_val, y_val),
    ]
    history = model.fit(x_train, y_train, validation_data=(x_val, y_val), epochs=max_epochs,
                        batch_size=128, callbacks=callbacks, verbose=0)
    best_epoch = int(np.argmin(history.history["val_loss"]))
    results = {
        "best_val_accuracy": float(history.history["val_accuracy"][best_epoch]),
        "best_val_loss": float(history.history["val_loss"][best_epoch]),
        "epochs_trained": len(history.history["val_loss"]),
    }
    # The HParams dashboard reads the trial's hyperparameters from the trial folder...
    with tf.summary.create_file_writer(str(run_dir)).as_default():
        hp.hparams({h.name: v for h, v in hparams.items()}, trial_id=Path(run_dir).name)
    # ...and its result metrics from the "results" sub-run (see RESULTS_GROUP)
    with tf.summary.create_file_writer(str(Path(run_dir) / RESULTS_GROUP)).as_default():
        for name, value in results.items():
            tf.summary.scalar(name, value, step=results["epochs_trained"])
    return results, model


# ---------- the sweep ----------

def run_sweep(logdir, data, max_epochs, grid=None):
    """Run every combination in the grid. Returns (trials, best_trial, best_model)."""
    logdir = Path(logdir)
    with tf.summary.create_file_writer(str(logdir)).as_default():
        hp.hparams_config(hparams=HPARAMS, metrics=METRICS)

    grid = grid or [h.domain.values for h in HPARAMS]
    trials, best, best_model = [], None, None
    for i, values in enumerate(itertools.product(*grid)):
        hparams = dict(zip(HPARAMS, values))
        name = f"trial-{i:02d}-u{values[0]}-d{values[1]}-{values[2]}"
        results, model = run_trial(logdir / name, hparams, data, max_epochs)
        trial = {"name": name, **{h.name: v for h, v in hparams.items()}, **results}
        trials.append(trial)
        print(f"  {name:<26} val_acc={results['best_val_accuracy']:.4f}  "
              f"val_loss={results['best_val_loss']:.4f}  epochs={results['epochs_trained']}")
        # Select on VALIDATION accuracy; the test set plays no part in choosing
        if best is None or results["best_val_accuracy"] > best["best_val_accuracy"]:
            best, best_model = trial, model
    return trials, best, best_model


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--logdir", default=str(LAB_DIR / "logs"))
    parser.add_argument("--epochs", type=int, default=15, help="max epochs (early stopping may end sooner)")
    parser.add_argument("--quick", action="store_true", help="small data subset, 2 epochs: a fast smoke test")
    parser.add_argument("--keep-logs", action="store_true", help="don't clear --logdir before the sweep")
    args = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    if not args.keep_logs:
        shutil.rmtree(args.logdir, ignore_errors=True)  # portable, unlike the notebook's `!rm -rf`
    epochs = 2 if args.quick else args.epochs
    data = load_data(quick=args.quick)
    print(f"Sweep: {np.prod([len(h.domain.values) for h in HPARAMS])} trials, up to {epochs} epochs, "
          f"{len(data[0][0])} train / {len(data[1][0])} val / {len(data[2][0])} test images")

    trials, best, model = run_sweep(args.logdir, data, epochs)
    test_loss, test_acc = model.evaluate(*data[2], verbose=0)
    print(f"Best (by validation accuracy): {best['name']}  val_acc={best['best_val_accuracy']:.4f}")
    print(f"Test accuracy of the best model (test set used only now): {test_acc:.4f}")

    model_path = LAB_DIR / "models" / "best.keras"
    model_path.parent.mkdir(exist_ok=True)
    model.save(model_path)
    print(f"Saved best model -> {model_path.relative_to(LAB_DIR)}")
    print(f"View: tensorboard --logdir {Path(args.logdir).relative_to(LAB_DIR) if Path(args.logdir).is_relative_to(LAB_DIR) else args.logdir}")


if __name__ == "__main__":
    main()
