import sys
from pathlib import Path

import numpy as np
import pytest
from tensorboard.backend.event_processing.event_accumulator import EventAccumulator

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import tb_sweep  # noqa: E402


def synthetic_data(n_train=600, n_val=200, n_test=200):
    """Small random 28x28 'images' with learnable structure: each class brightens its own rows."""
    rng = np.random.default_rng(0)

    def make(n):
        y = rng.integers(0, 10, n)
        x = rng.uniform(0, 0.3, (n, 28, 28)).astype("float32")
        for i, c in enumerate(y):
            x[i, c * 2:c * 2 + 3, :] += 0.7
        return x, y

    return make(n_train), make(n_val), make(n_test)


def tags(event_dir):
    acc = EventAccumulator(str(event_dir), size_guidance={"tensors": 0, "images": 0, "histograms": 0})
    acc.Reload()
    return acc


@pytest.fixture(scope="module")
def sweep(tmp_path_factory):
    logdir = tmp_path_factory.mktemp("logs")
    # Poison the test set: if the sweep touched it, NaNs would break training or selection
    train, val, (x_test, y_test) = synthetic_data()
    data = (train, val, (np.full_like(x_test, np.nan), y_test))
    trials, best, model = tb_sweep.run_sweep(logdir, data, max_epochs=3,
                                             grid=[[16, 32], [0.2], ["adam", "sgd"]])
    return logdir, trials, best, model


# ---------- confusion-matrix image ----------

def test_confusion_image_shape_and_perfect_diagonal():
    y = np.arange(10)
    img = tb_sweep.confusion_image(y, y, cell=4)
    assert img.shape == (1, 40, 40, 1) and img.dtype == np.uint8
    grid = img[0, ::4, ::4, 0]
    assert (np.diag(grid) == 255).all() and grid.sum() == 255 * 10  # all mass on the diagonal


def test_confusion_image_rows_are_normalised():
    img = tb_sweep.confusion_image(np.array([0, 0, 0, 0]), np.array([0, 0, 1, 1]), cell=1)
    assert img[0, 0, 0, 0] == 127 and img[0, 0, 1, 0] == 127  # class 0: half right, half wrong


# ---------- sweep ----------

def test_sweep_runs_every_combination(sweep):
    _, trials, _, _ = sweep
    assert [(t["num_units"], t["optimizer"]) for t in trials] == [
        (16, "adam"), (16, "sgd"), (32, "adam"), (32, "sgd")]
    assert all(1 <= t["epochs_trained"] <= 3 for t in trials)


def test_best_is_chosen_by_validation_accuracy_not_test(sweep):
    _, trials, best, _ = sweep
    assert best["best_val_accuracy"] == max(t["best_val_accuracy"] for t in trials)
    # The poisoned (all-NaN) test set never reached training or selection
    assert np.isfinite(best["best_val_loss"])


def test_same_config_gives_same_result(tmp_path):
    data = synthetic_data()
    hp = {tb_sweep.HP_UNITS: 16, tb_sweep.HP_DROPOUT: 0.2, tb_sweep.HP_OPTIMIZER: "adam"}
    r1, _ = tb_sweep.run_trial(tmp_path / "a", hp, data, max_epochs=2)
    r2, _ = tb_sweep.run_trial(tmp_path / "b", hp, data, max_epochs=2)
    assert r1["best_val_accuracy"] == pytest.approx(r2["best_val_accuracy"])


# ---------- what TensorBoard will show ----------

def test_hparams_config_written_at_top_level(sweep):
    logdir, _, _, _ = sweep
    assert "_hparams_/experiment" in tags(logdir).Tags()["tensors"]


def test_each_trial_logs_hparams_and_result_metrics(sweep):
    logdir, trials, _, _ = sweep
    for t in trials:
        assert "_hparams_/session_start_info" in tags(logdir / t["name"]).Tags()["tensors"]
        results = tags(logdir / t["name"] / tb_sweep.RESULTS_GROUP).Tags()["tensors"]
        assert {"best_val_accuracy", "best_val_loss", "epochs_trained"} <= set(results)


def test_training_curves_histograms_and_graph(sweep):
    logdir, trials, _, _ = sweep
    train = tags(logdir / trials[0]["name"] / "train")
    t = train.Tags()
    assert "epoch_loss" in t["tensors"] and "epoch_accuracy" in t["tensors"]
    assert "epoch_learning_rate" in t["tensors"]           # logged by Keras itself
    assert any("hidden" in name for name in t["tensors"])   # weight histograms (stored as tensors)
    assert "keras" in t["tensors"]                          # conceptual (layer) graph for the Graphs tab
    val = tags(logdir / trials[0]["name"] / "validation").Tags()
    assert "epoch_loss" in val["tensors"]


def test_confusion_matrix_image_logged_every_epoch(sweep):
    logdir, trials, _, _ = sweep
    acc = tags(logdir / trials[0]["name"] / "validation")
    events = acc.Tensors("confusion_matrix")
    assert len(events) == trials[0]["epochs_trained"]


def test_metrics_declared_with_a_named_group():
    # An empty group triggers TensorBoard's Windows path bug (no metric values in HParams)
    assert all(m.as_proto().name.group == tb_sweep.RESULTS_GROUP for m in tb_sweep.METRICS)
