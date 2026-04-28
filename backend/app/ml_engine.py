"""
XGBoost bottleneck classifier + SHAP explainability.
Trained on synthetic I/O spike patterns at import / first predict.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable

import joblib
import numpy as np
import pandas as pd
import shap
import xgboost as xgb
from sklearn.model_selection import train_test_split

FEATURE_ORDER = [
    "await_ms_1m",
    "avgqu_sz_1m",
    "util_pct_1m",
    "ctx_switches_1m",
    "page_faults_1m",
    "await_ms_5m",
    "avgqu_sz_5m",
    "util_pct_5m",
]

_model: xgb.XGBClassifier | None = None
_explainer: Any = None
_background: pd.DataFrame | None = None


def _synthetic_dataset(n: int = 4000, seed: int = 42) -> tuple[pd.DataFrame, np.ndarray]:
    rng = np.random.default_rng(seed)
    X = pd.DataFrame(
        {
            "await_ms_1m": rng.exponential(15, n) + rng.normal(0, 3, n),
            "avgqu_sz_1m": rng.exponential(0.8, n) + rng.normal(0, 0.1, n),
            "util_pct_1m": rng.uniform(5, 40, n),
            "ctx_switches_1m": rng.normal(8000, 1500, n),
            "page_faults_1m": rng.normal(400, 80, n),
            "await_ms_5m": rng.exponential(12, n),
            "avgqu_sz_5m": rng.exponential(0.6, n),
            "util_pct_5m": rng.uniform(5, 35, n),
        }
    )
    X = X.clip(lower=0)
    # Label: bottleneck if high queue + high await + high util
    score = (
        0.35 * (X["await_ms_1m"] / 80)
        + 0.35 * (X["avgqu_sz_1m"] / 8)
        + 0.2 * (X["util_pct_1m"] / 95)
        + 0.1 * (X["ctx_switches_1m"] / 20000)
    )
    noise = rng.normal(0, 0.08, n)
    s = score + noise
    thr = float(np.quantile(s, 0.42))
    y = (s > thr).astype(np.int32)
    return X, y


def _model_path() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "io_risk_xgb.joblib"


def _proba_positive_fn(model: xgb.XGBClassifier) -> Callable[[np.ndarray], np.ndarray]:
    def f(x: np.ndarray) -> np.ndarray:
        arr = np.asarray(x, dtype=np.float64)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        return model.predict_proba(arr)[:, 1]

    return f


def _make_explainer(model: xgb.XGBClassifier, background: pd.DataFrame) -> Any:
    """TreeExplainer breaks on XGBoost 3.x base_score format; use masker Explainer."""
    return shap.Explainer(_proba_positive_fn(model), background)


def ensure_model() -> tuple[xgb.XGBClassifier, Any]:
    global _model, _explainer, _background  # noqa: PLW0603
    if _model is not None and _explainer is not None:
        return _model, _explainer

    path = _model_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and os.environ.get("IO_ANALYZER_RETRAIN", "").lower() not in ("1", "true", "yes"):
        bundle = joblib.load(path)
        _model = bundle["model"]
        bg = bundle.get("background")
        if isinstance(bg, pd.DataFrame) and len(bg):
            _background = bg
        else:
            _background, _ = _synthetic_dataset(200)
        _explainer = _make_explainer(_model, _background)
        return _model, _explainer

    X, y = _synthetic_dataset()
    try:
        X_train, X_val, y_train, y_val = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )
    except ValueError:
        X_train, X_val, y_train, y_val = train_test_split(X, y, test_size=0.2, random_state=42)
    model = xgb.XGBClassifier(
        n_estimators=120,
        max_depth=5,
        learning_rate=0.08,
        subsample=0.9,
        colsample_bytree=0.9,
        eval_metric="logloss",
        random_state=42,
    )
    model.fit(X_train, y_train, eval_set=[(X_val, y_val)], verbose=False)
    bg = X_train.iloc[: min(200, len(X_train))].copy()
    explainer = _make_explainer(model, bg)
    joblib.dump(
        {"model": model, "features": FEATURE_ORDER, "background": bg},
        path,
    )
    _model = model
    _explainer = explainer
    _background = bg
    return _model, _explainer


def feature_vector_from_rolling(rolling: dict[str, float]) -> np.ndarray:
    row = [float(rolling.get(k, 0.0)) for k in FEATURE_ORDER]
    return np.array(row, dtype=np.float64).reshape(1, -1)


def predict_risk(
    rolling: dict[str, float], risk_threshold: float | None = None
) -> tuple[float, dict[str, float] | None]:
    """
    Returns risk score 0..1 and SHAP value dict (feature -> contribution) if risk high.
    """
    model, explainer = ensure_model()
    X = feature_vector_from_rolling(rolling)
    proba = float(model.predict_proba(X)[0, 1])
    shap_vals: dict[str, float] | None = None
    thr = risk_threshold if risk_threshold is not None else float(
        os.environ.get("RISK_THRESHOLD", "0.72")
    )
    if proba >= thr:
        X_df = pd.DataFrame(X, columns=FEATURE_ORDER)
        explanation = explainer(X_df)
        flat = np.asarray(explanation.values).reshape(-1)
        if flat.size < len(FEATURE_ORDER):
            flat = np.pad(flat, (0, len(FEATURE_ORDER) - flat.size))
        shap_vals = {FEATURE_ORDER[i]: float(flat[i]) for i in range(len(FEATURE_ORDER))}
    return proba, shap_vals


def top_shap_features(shap_vals: dict[str, float], k: int = 3) -> list[tuple[str, float]]:
    return sorted(shap_vals.items(), key=lambda x: abs(x[1]), reverse=True)[:k]
