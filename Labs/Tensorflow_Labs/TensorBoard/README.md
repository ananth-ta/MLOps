# TensorBoard Lab: A Properly Validated Hyperparameter Sweep, Fully Logged

This lab uses **TensorBoard**, TensorFlow's visualisation toolkit, to watch and compare model training. The task is classifying [Fashion-MNIST](https://github.com/zalandoresearch/fashion-mnist) images (28×28 grayscale pictures of 10 clothing types) with a small neural network.

The original lab is the four notebooks kept unchanged in this folder:

| Notebook | Topic |
|---|---|
| `Lab1.ipynb` | Training curves (Scalars) and the Debugger, on a toy regression |
| `Lab2.ipynb` | Model graphs |
| `lAB3.ipynb` | The Profiler |
| `Lab4.ipynb` | Hyperparameter tuning with the **HParams** dashboard |

This version replaces the notebooks with **one script**, [src/tb_sweep.py](src/tb_sweep.py). It runs a hyperparameter sweep **validated the right way**, and logs every trial to every relevant TensorBoard dashboard:
- **Scalars:** loss, accuracy and learning rate per epoch
- **Histograms / Distributions:** the weights
- **Graphs:** the model's layers
- **Images:** a confusion matrix every epoch
- **HParams:** each trial's settings and results side by side

---

## What changed from the original lab

### Problems fixed in the HParams lab (`Lab4.ipynb`)

| Original | Problem | Now |
|---|---|---|
| Each trial runs `model.evaluate(x_test, y_test)`, and the best trial is picked from those test scores | **Tuning on the test set.** Choosing the configuration by test accuracy leaks the test set into model selection, so the reported accuracy is optimistic. | Selection uses a separate **validation set**: the last 10,000 training images. The test set is used **once**, to report the chosen model's accuracy. |
| `model.fit(..., epochs=1)` | One epoch per trial. Trials are compared before any of them has learned much, and there are no training curves at all. | Up to 15 epochs, with **early stopping** on validation loss (keeping the best epoch's weights), and a learning rate **halved when validation loss stalls**. |
| Logs a single number per trial | The HParams dashboard can compare results, but you can't see *how* any trial trained. | Every trial also logs curves, the learning rate, weight histograms, the graph and confusion matrices. |
| `tf.debugging.experimental.enable_dump_debug_info(..., "FULL_HEALTH", circular_buffer_size=-1)` left on | Copied from the Debugger lab. It records every tensor operation with no size limit: **much slower training and large logs**, for no purpose in a tuning lab. | Removed. |
| `HP_DROPOUT = hp.RealInterval(0.1, 0.2)`, but only the two ends are tried | The dashboard is told dropout is continuous when it's really a two-value grid. | `hp.Discrete([0.2, 0.4])`, matching what's actually tried. |
| `!rm -rf ./logs/`; notebooks only | Doesn't work on Windows; can't be run or tested as a program. | A command-line script (`shutil.rmtree` clears old logs on any OS), with tests and CI. |
| SGD at Keras' default learning rate (0.01) | Gives SGD a poor setting, so the Adam-vs-SGD comparison is unfair. | Each optimizer starts from a sensible rate: Adam 1e-3, SGD 5e-2. |

### Added
- **A confusion-matrix image every epoch** (Images tab), drawn with numpy alone, so no plotting library is needed. Row = true class, column = predicted class, brightness = the fraction of that class. Stepping through the epochs shows which classes the model untangles first.
- **The same starting weights for every trial** (a fixed seed), so differences between trials come from the hyperparameters, not luck.
- **The winning model is saved** to `models/best.keras`.
- **A fix for a TensorBoard bug on Windows** (below), plus a test that guards it.
- **Tests** ([tests/test_tb_sweep.py](tests/test_tb_sweep.py)) and **CI** ([lab6_tensorboard.yml](../../../.github/workflows/lab6_tensorboard.yml)), which starts the real TensorBoard server and checks that every dashboard has data.

### A TensorBoard bug on Windows, and the fix
In TensorBoard 2.22 (the latest), the HParams dashboard shows **no metric values on Windows** when the metrics use the default empty `group`. The plugin builds the run name with `os.path.join(trial, "")`, which on Windows gives `trial\`, and then strips only a trailing `/`. It looks for a run named `trial\`, finds none, and leaves the metric columns empty. Linux is unaffected.

The fix, which works on every OS: write each trial's results into a `results` sub-folder and declare the metrics with `group="results"`. The plugin then joins `trial` + `results` with the system's own separator, which matches the real run name. Before the fix, querying TensorBoard returned `{}` for every trial's metrics; after it, the values appear.

---

## Project structure
```
TensorBoard/
├── src/
│   └── tb_sweep.py         # data, model, callbacks, sweep, selection, saving
├── tests/
│   └── test_tb_sweep.py
├── requirements.txt        # tensorflow 2.22.0 + tensorboard 2.22.0
├── .gitignore              # logs/ and models/ are generated output
├── Lab1.ipynb Lab2.ipynb lAB3.ipynb Lab4.ipynb   # the original lab, unchanged
└── README.md
```
Running the sweep creates:
```
logs/
├── (experiment definition: the hyperparameters and metrics, for the HParams dashboard)
└── trial-04-u128-d0.2-adam/      # one folder per trial: num_units, dropout, optimizer
    ├── train/          # training loss/accuracy/learning rate, weight histograms, model graph
    ├── validation/     # validation loss/accuracy, confusion-matrix images
    └── results/        # best val accuracy, best val loss, epochs trained (HParams metrics)
models/best.keras       # the selected model
```

---

## Prerequisites

| Requirement | Version used | Notes |
|---|---|---|
| Python | 3.13 (3.11+ works) | [python.org/downloads](https://www.python.org/downloads/). On Windows, tick **"Add python.exe to PATH"** in the installer. |
| Git | any recent | [git-scm.com](https://git-scm.com/downloads) |
| Disk / RAM | ~2 GB free, 4 GB RAM | TensorFlow is a large install (the environment is about 1.8 GB). |
| Internet | first run only | Fashion-MNIST (~30 MB) downloads automatically to `~/.keras/datasets/`. |

A GPU is **not** needed. The full sweep takes about 6 minutes on a laptop CPU.

Python packages: `tensorflow` 2.22.0 and `tensorboard` 2.22.0. Since TensorFlow 2.22, TensorBoard is no longer installed with TensorFlow, so both are listed.

---

## Setup
```bash
git clone https://github.com/ananth-ta/MLOps.git
cd MLOps/Labs/Tensorflow_Labs/TensorBoard

python -m venv .venv
# Windows (PowerShell):   .venv\Scripts\activate
# Windows (Git Bash):     source .venv/Scripts/activate
# macOS / Linux:          source .venv/bin/activate

pip install -r requirements.txt pytest
pytest -q tests          # 10 passed (uses small synthetic images; no download)
```
TensorFlow prints `oneDNN` and CPU-instruction notices when it starts; they're informational. To hide them, set `TF_CPP_MIN_LOG_LEVEL=2`.

---

## Running the lab

### Step 1: Quick smoke test (~30 s)
```bash
python src/tb_sweep.py --quick
```
This uses 3,000 / 1,000 / 1,000 images and 2 epochs. It checks everything works before the full run.

### Step 2: The full sweep (~6 min)
```bash
python src/tb_sweep.py
```
```
Sweep: 8 trials, up to 15 epochs, 50000 train / 10000 val / 10000 test images
  trial-00-u64-d0.2-adam     val_acc=0.8848  val_loss=0.3197  epochs=15
  trial-01-u64-d0.2-sgd      val_acc=0.8691  val_loss=0.3665  epochs=15
  trial-02-u64-d0.4-adam     val_acc=0.8777  val_loss=0.3333  epochs=15
  trial-03-u64-d0.4-sgd      val_acc=0.8627  val_loss=0.3779  epochs=15
  trial-04-u128-d0.2-adam    val_acc=0.8886  val_loss=0.3062  epochs=15
  trial-05-u128-d0.2-sgd     val_acc=0.8697  val_loss=0.3626  epochs=15
  trial-06-u128-d0.4-adam    val_acc=0.8864  val_loss=0.3138  epochs=15
  trial-07-u128-d0.4-sgd     val_acc=0.8697  val_loss=0.3642  epochs=15
Best (by validation accuracy): trial-04-u128-d0.2-adam  val_acc=0.8886
Test accuracy of the best model (test set used only now): 0.8855
Saved best model -> modelsest.keras
View: tensorboard --logdir logs
```
The sweep took 5 m 44 s on a laptop CPU. Running it twice gave identical numbers, thanks to the fixed seed.

The test accuracy (**88.55%**) is close to the validation accuracy the model was chosen on (88.86%). That's what an honest selection looks like: the test set was never used for choosing, so it gives an unbiased estimate. In the original, which picked the best of several test scores, the reported number is biased upward.

No trial stopped early: validation loss was still (slowly) improving at epoch 15. `--epochs 30` lets early stopping decide.

### Step 3: Open TensorBoard
```bash
tensorboard --logdir logs
```
```
TensorBoard 2.22.0 at http://localhost:6006/ (Press CTRL+C to quit)
```
Open **http://localhost:6006**. What each tab shows:

| Tab | What to look at |
|---|---|
| **Scalars** | `epoch_loss` / `epoch_accuracy` for every trial's `train` and `validation` runs. Training accuracy keeps rising while validation flattens: that gap is overfitting. `epoch_learning_rate` shows the steps where the rate was halved. |
| **HParams** | **Table view:** one row per trial with its settings and best validation accuracy/loss; sort by a column. **Parallel coordinates:** each trial is a line from its settings to its score, which shows at a glance which settings lead to high accuracy. **Scatter plot matrix:** each setting against each metric. |
| **Images** | `confusion_matrix` under each trial's `validation` run. Drag the step slider to watch it sharpen over the epochs. The brightest off-diagonal cells are the classes the model confuses. |
| **Histograms / Distributions** | How the `hidden` and `output` layers' weights spread out as training progresses. |
| **Graphs** | The model's layers: input → flatten → hidden (dense + ReLU) → dropout → output (softmax). |

What the HParams dashboard shows for this sweep (its table view, as returned by TensorBoard):

| num_units | dropout | optimizer | best val accuracy | best val loss | epochs |
|---|---|---|---|---|---|
| 64 | 0.2 | adam | 0.8848 | 0.3197 | 15 |
| 64 | 0.2 | sgd | 0.8691 | 0.3665 | 15 |
| 64 | 0.4 | adam | 0.8777 | 0.3333 | 15 |
| 64 | 0.4 | sgd | 0.8627 | 0.3779 | 15 |
| **128** | **0.2** | **adam** | **0.8886** | **0.3062** | 15 |
| 128 | 0.2 | sgd | 0.8697 | 0.3626 | 15 |
| 128 | 0.4 | adam | 0.8864 | 0.3138 | 15 |
| 128 | 0.4 | sgd | 0.8697 | 0.3642 | 15 |

Reading it:
- **The optimizer matters most:** every Adam trial beats every SGD trial, by about 1.5–2 points.
- **A bigger hidden layer helps a little:** 128 units beat 64 in every pairing.
- **Heavier dropout (0.4) slightly hurts or ties** (lower in 3 pairings, equal in 1): with only 15 epochs, the model isn't overfitting enough for more dropout to pay off.

The overfitting gap is visible in Scalars. For the best trial, training accuracy rose from 0.7856 to 0.9061, while validation went from 0.8395 to 0.8886. The learning rate (`epoch_learning_rate`) was 0.001 for 7 epochs, halved to 0.0005 at epoch 8 and to 0.00025 at epoch 12, each time validation loss stalled.

Stop TensorBoard with **Ctrl+C**.

### Options
```bash
python src/tb_sweep.py --epochs 30            # allow longer training (early stopping still applies)
python src/tb_sweep.py --logdir runs/exp2     # log somewhere else
python src/tb_sweep.py --keep-logs            # don't clear the log folder first
```

---

## Tests and CI
[tests/test_tb_sweep.py](tests/test_tb_sweep.py): 10 tests on small synthetic images, so they need no download. They cover:
- **the confusion-matrix image:** its shape, a perfect diagonal, and rows normalised to 1
- **the sweep:** every combination runs, the best trial is chosen by validation accuracy, and the same configuration gives the same result
- **the test set plays no part in selection:** the tests replace it with all-NaN values, and the sweep is unaffected
- **TensorBoard's log files contain every dashboard's data:** the HParams experiment and per-trial sessions, result metrics, curves, the learning rate, weight histograms, the graph, and one confusion matrix per epoch
- **the Windows fix:** metrics are declared with a named group

[`.github/workflows/lab6_tensorboard.yml`](../../../.github/workflows/lab6_tensorboard.yml) runs on every push that touches this lab. It runs the tests and a quick sweep on the real Fashion-MNIST, then **starts TensorBoard** and fails unless the Scalars, Histograms, Images, Graphs and HParams dashboards all report data. The logs are uploaded as a build artifact, `lab6-tensorboard-logs`, for viewing locally.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError: No module named 'tensorboard'` | You installed only `tensorflow`. Since 2.22 TensorBoard is separate: `pip install -r requirements.txt`. |
| The HParams tab shows trials but **empty metric columns** | Logs from code that used the default empty metric `group` hit the Windows bug above. Re-run the sweep with this version. |
| TensorBoard shows nothing | Start it from this folder with `--logdir logs`, after running a sweep; refresh the browser. |
| Port 6006 already in use | `tensorboard --logdir logs --port 6007` |
| Old trials mixed with new ones | The script clears `logs/` unless you pass `--keep-logs`. Restart TensorBoard after a re-run. |

---

## Acknowledgements
Based on the [TensorBoard labs](https://github.com/raminmohammadi/MLOps/tree/main/Labs/Tensorflow_Labs/TensorBoard) from the IE 7374 course repository. Dataset: [Fashion-MNIST](https://github.com/zalandoresearch/fashion-mnist) by Zalando Research (MIT licence). Implementation and README written with assistance from Claude Code (Anthropic).
