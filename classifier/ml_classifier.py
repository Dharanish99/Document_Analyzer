"""
ml_classifier.py — TF-IDF + Logistic Regression document classifier.

PRIMARY classifier in the routing chain.
Trained on noisy OCR text (not clean text) for robustness.

Model files stored in classifier/model/ as .pkl files.
Training is manual — NOT triggered during server startup.

If model files do not exist, predict_ml() returns (None, 0.0).
"""

from pathlib import Path

from processor.file_utils import log_step

# Model file paths
_MODEL_DIR = Path(__file__).resolve().parent / "model"
_VECTORIZER_PATH = _MODEL_DIR / "vectorizer.pkl"
_CLASSIFIER_PATH = _MODEL_DIR / "classifier.pkl"

# Cached model objects (loaded once on first predict call)
_vectorizer = None
_classifier = None
_models_loaded = False


def _ensure_model_dir() -> None:
    """Create the model directory if it does not exist."""
    _MODEL_DIR.mkdir(parents=True, exist_ok=True)


def _load_models() -> bool:
    """
    Load serialised models from disk. Returns True if successful.
    Models are cached globally — loaded only once per process.
    """
    global _vectorizer, _classifier, _models_loaded

    if _models_loaded:
        return _vectorizer is not None and _classifier is not None

    _models_loaded = True  # Mark as attempted regardless of outcome

    if not _VECTORIZER_PATH.exists() or not _CLASSIFIER_PATH.exists():
        return False

    try:
        import joblib

        _vectorizer = joblib.load(str(_VECTORIZER_PATH))
        _classifier = joblib.load(str(_CLASSIFIER_PATH))
        log_step("--------", "TFIDF_INIT", "success", "model loaded")
        return True
    except Exception:
        _vectorizer = None
        _classifier = None
        return False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def train_model(training_data: list[dict]) -> dict:
    """
    Train a TF-IDF + LogisticRegression classifier from labelled data.

    Args:
        training_data: list of {"text": str, "label": str}

    Training text should be raw OCR output (noisy) for best
    real-world performance. Lowercase normalisation is applied
    automatically by the vectorizer.

    Saves vectorizer.pkl and classifier.pkl to classifier/model/.
    Returns a summary dict.

    Call this manually (e.g. from a script or endpoint), NOT at startup.
    """
    if not training_data or len(training_data) < 2:
        raise ValueError("Need at least 2 training samples.")

    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    import joblib

    texts = [d["text"] for d in training_data]
    labels = [d["label"] for d in training_data]

    # Unigrams + bigrams, lowercase, 5000 features max
    vectorizer = TfidfVectorizer(
        max_features=5000,
        ngram_range=(1, 2),
        lowercase=True,
        stop_words="english",
    )
    X = vectorizer.fit_transform(texts)

    clf = LogisticRegression(max_iter=1000, solver="lbfgs", multi_class="auto")
    clf.fit(X, labels)

    # Save models
    _ensure_model_dir()
    joblib.dump(vectorizer, str(_VECTORIZER_PATH))
    joblib.dump(clf, str(_CLASSIFIER_PATH))

    # Invalidate cache so next predict() picks up the new model
    global _vectorizer, _classifier, _models_loaded
    _vectorizer = vectorizer
    _classifier = clf
    _models_loaded = True

    return {
        "status": "trained",
        "samples": len(training_data),
        "classes": list(clf.classes_),
    }


def predict_ml(text: str) -> tuple[str | None, float]:
    """
    Predict document type using the trained ML model.

    Returns (doc_type, confidence) where confidence = max predict_proba.
    If model files do not exist or text is empty, returns (None, 0.0).
    """
    if not text or not text.strip():
        return (None, 0.0)

    if not _load_models():
        return (None, 0.0)

    try:
        X = _vectorizer.transform([text.lower()])
        proba = _classifier.predict_proba(X)[0]
        best_idx = proba.argmax()
        confidence = float(proba[best_idx])
        doc_type = _classifier.classes_[best_idx]
        return (doc_type, round(confidence, 4))
    except Exception:
        return (None, 0.0)
