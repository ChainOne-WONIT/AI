"""평가·SHAP 시각화 (STEP 18~19). 실제 학습 결과로만 그린다(Agg 백엔드, PNG)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import shap  # noqa: E402
from sklearn.metrics import precision_recall_curve, roc_curve  # noqa: E402

DPI = 150


def _save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, bbox_inches="tight")
    plt.close(fig)
    return path


def roc_plot(curves: dict[str, tuple[np.ndarray, np.ndarray, float]], path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(5.5, 5))
    for name, (y, p, score) in curves.items():
        fpr, tpr, _ = roc_curve(y, p)
        ax.plot(fpr, tpr, label=f"{name} (ROC-AUC {score:.3f})")
    ax.plot([0, 1], [0, 1], linestyle="--", color="grey", linewidth=1, label="chance")
    ax.set(xlabel="False positive rate", ylabel="True positive rate", title="ROC curve")
    ax.legend(loc="lower right", fontsize=8)
    return _save(fig, path)


def pr_plot(curves: dict[str, tuple[np.ndarray, np.ndarray, float]], path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(5.5, 5))
    for name, (y, p, score) in curves.items():
        precision, recall, _ = precision_recall_curve(y, p)
        line, = ax.step(recall, precision, where="post", label=f"{name} (AP {score:.3f})")
        ax.axhline(float(np.mean(y)), linestyle=":", linewidth=1, color=line.get_color())
    ax.set(xlabel="Recall", ylabel="Precision", title="Precision-Recall curve "
           "(dotted: positive rate)", xlim=(0, 1), ylim=(0, 1.02))
    ax.legend(loc="upper right", fontsize=8)
    return _save(fig, path)


def confusion_plot(matrices: dict[str, dict], path: Path) -> Path:
    fig, axes = plt.subplots(1, len(matrices), figsize=(4.2 * len(matrices), 4))
    axes = np.atleast_1d(axes)
    for ax, (name, m) in zip(axes, matrices.items(), strict=True):
        grid = np.array([[m["tn"], m["fp"]], [m["fn"], m["tp"]]])
        ax.imshow(grid, cmap="Blues")
        for (i, j), value in np.ndenumerate(grid):
            ax.text(j, i, str(value), ha="center", va="center",
                    color="white" if value > grid.max() / 2 else "black", fontsize=12)
        ax.set(xticks=[0, 1], yticks=[0, 1], xticklabels=["pred 0", "pred 1"],
               yticklabels=["true 0", "true 1"], title=name)
    fig.suptitle("Confusion matrix")
    return _save(fig, path)


def calibration_plot(tables: dict[str, pd.DataFrame], path: Path) -> Path:
    fig, ax = plt.subplots(figsize=(5.5, 5))
    for name, table in tables.items():
        used = table[table["n"] > 0]
        ax.plot(used["mean_predicted"], used["observed_rate"], marker="o", label=name)
    ax.plot([0, 1], [0, 1], linestyle="--", color="grey", linewidth=1,
            label="perfectly calibrated")
    ax.set(xlabel="Mean predicted probability (uncalibrated)", ylabel="Observed positive rate",
           title="Calibration curve (10 equal-width bins)", xlim=(0, 1), ylim=(0, 1))
    ax.legend(loc="upper left", fontsize=8)
    return _save(fig, path)


def shap_bar(explanation: shap.Explanation, path: Path, title: str) -> Path:
    shap.plots.bar(explanation, max_display=10, show=False)
    fig = plt.gcf()
    fig.suptitle(title, fontsize=10)
    return _save(fig, path)


def shap_beeswarm(explanation: shap.Explanation, path: Path, title: str) -> Path:
    shap.plots.beeswarm(explanation, max_display=10, show=False)
    fig = plt.gcf()
    fig.suptitle(title, fontsize=10)
    return _save(fig, path)


def shap_waterfall(explanation_row: shap.Explanation, path: Path, title: str) -> Path:
    shap.plots.waterfall(explanation_row, max_display=11, show=False)
    fig = plt.gcf()
    fig.suptitle(title, fontsize=10)
    return _save(fig, path)
