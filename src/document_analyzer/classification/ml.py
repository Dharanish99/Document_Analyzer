"""
ml.py — TF-IDF + Logistic Regression document classifier (Layer 1).

Trained models are saved as vectorizer.pkl and classifier.pkl inside
`src/document_analyzer/classification/models/`. When model files are absent,
predict_ml() returns (None, 0.0) so fallback layers handle classification.
"""

from pathlib import Path

from document_analyzer.storage import repository as storage

_MODEL_DIR = Path(__file__).resolve().parent / "models"
_VECTORIZER_FILENAME = "vectorizer.pkl"
_CLASSIFIER_FILENAME = "classifier.pkl"
_VECTORIZER_PATH = _MODEL_DIR / _VECTORIZER_FILENAME
_CLASSIFIER_PATH = _MODEL_DIR / _CLASSIFIER_FILENAME

_vectorizer = None
_classifier = None
_models_loaded = False
_loaded_dir: Path | None = None


def _resolve_model_paths(model_dir: Path | None = None) -> tuple[Path, Path, Path]:
    base = Path(model_dir).resolve() if model_dir is not None else _MODEL_DIR.resolve()
    return base, base / _VECTORIZER_FILENAME, base / _CLASSIFIER_FILENAME


def _ensure_model_dir(model_dir: Path | None = None) -> Path:
    base, _, _ = _resolve_model_paths(model_dir)
    base.mkdir(parents=True, exist_ok=True)
    return base


def reset_model_cache() -> None:
    """Clear the cached ML classifier state."""
    global _vectorizer, _classifier, _models_loaded, _loaded_dir
    _vectorizer = None
    _classifier = None
    _models_loaded = False
    _loaded_dir = None


def is_model_available(model_dir: Path | None = None) -> bool:
    """Return True if trained vectorizer.pkl and classifier.pkl exist on disk."""
    _, vec_path, clf_path = _resolve_model_paths(model_dir)
    return vec_path.exists() and clf_path.exists()


def get_ml_status(model_dir: Path | None = None) -> dict:
    """Return status metadata for the optional ML classifier layer."""
    base, vec_path, clf_path = _resolve_model_paths(model_dir)
    available = vec_path.exists() and clf_path.exists()
    return {
        "available": available,
        "loaded": bool(
            _models_loaded
            and _vectorizer is not None
            and _classifier is not None
            and _loaded_dir == base
        ),
        "model_dir": str(base),
    }


def _load_models(model_dir: Path | None = None) -> bool:
    global _vectorizer, _classifier, _models_loaded, _loaded_dir

    base, vec_path, clf_path = _resolve_model_paths(model_dir)

    if _models_loaded and _loaded_dir == base:
        return _vectorizer is not None and _classifier is not None

    _models_loaded = True
    _loaded_dir = base

    if not vec_path.exists() or not clf_path.exists():
        _vectorizer = None
        _classifier = None
        return False

    try:
        import joblib

        _vectorizer = joblib.load(str(vec_path))
        _classifier = joblib.load(str(clf_path))
        storage.log_step("--------", "TFIDF_INIT", "success", "model loaded")
        return True
    except Exception:
        _vectorizer = None
        _classifier = None
        return False


def train_model(training_data: list[dict], model_dir: Path | None = None) -> dict:
    """
    Train a TF-IDF + LogisticRegression classifier from labelled samples.

    Args:
        training_data: list of {"text": str, "label": str}
        model_dir: optional target directory (defaults to classification/models/)
    """
    if not training_data or len(training_data) < 2:
        raise ValueError("Need at least 2 training samples.")

    labels = [d["label"] for d in training_data]
    if len(set(labels)) < 2:
        raise ValueError("Need at least 2 distinct label classes to train classifier.")

    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    import joblib

    texts = [d["text"] for d in training_data]

    vectorizer = TfidfVectorizer(
        max_features=5000,
        ngram_range=(1, 2),
        lowercase=True,
        stop_words="english",
    )
    X = vectorizer.fit_transform(texts)

    clf = LogisticRegression(max_iter=1000, solver="lbfgs", C=5.0)
    clf.fit(X, labels)

    base = _ensure_model_dir(model_dir)
    _, vec_path, clf_path = _resolve_model_paths(base)
    joblib.dump(vectorizer, str(vec_path))
    joblib.dump(clf, str(clf_path))

    global _vectorizer, _classifier, _models_loaded, _loaded_dir
    _vectorizer = vectorizer
    _classifier = clf
    _models_loaded = True
    _loaded_dir = base

    return {
        "status": "trained",
        "samples": len(training_data),
        "classes": list(clf.classes_),
    }


def predict_ml(text: str, model_dir: Path | None = None) -> tuple[str | None, float]:
    """Predict document type using the trained ML model, or (None, 0.0) if unavailable."""
    if not text or not text.strip():
        return (None, 0.0)

    if not _load_models(model_dir=model_dir):
        return (None, 0.0)

    try:
        X = _vectorizer.transform([text.lower()])
        proba = _classifier.predict_proba(X)[0]
        best_idx = proba.argmax()
        confidence = float(proba[best_idx])
        doc_type = str(_classifier.classes_[best_idx])
        return (doc_type, round(confidence, 4))
    except Exception:
        return (None, 0.0)
