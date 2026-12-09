"""
embedding.py — Lightweight OCR-resilient semantic similarity classifier (Layer 2).
"""

from document_analyzer.storage import repository as storage

_MIN_SIMILARITY = 0.15

LABEL_DESCRIPTIONS: dict[str, str] = {
    "AADHAAR": (
        "unique identification authority india uidai aadhaar aadhar "
        "government of india enrolment enrollment number identity card "
        "biometric date of birth address male female"
    ),
    "PAN": (
        "income tax department permanent account number pan card "
        "govt of india taxpayer identification father name date of birth"
    ),
    "MARKSHEET": (
        "statement of marks roll number grade marks obtained "
        "examination result subject total percentage pass fail "
        "board university semester academic"
    ),
    "UTILITY_BILL": (
        "consumer number bill amount due date meter reading "
        "electricity water supply connection units consumed "
        "billing period payment outstanding charges"
    ),
    "CERTIFICATE": (
        "certificate certify awarded issued by institution authority "
        "completion course training program hereby conferred "
        "signed director principal registrar"
    ),
}

_vectorizer = None
_label_vectors = None
_label_names = None
_init_attempted = False


def _init_matcher() -> bool:
    """Initialize word+char TF-IDF vectorizer and cache label description vectors."""
    global _vectorizer, _label_vectors, _label_names, _init_attempted

    if _init_attempted:
        return _vectorizer is not None

    _init_attempted = True

    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.pipeline import FeatureUnion

        _label_names = list(LABEL_DESCRIPTIONS.keys())
        descriptions = list(LABEL_DESCRIPTIONS.values())

        _vectorizer = FeatureUnion(
            [
                ("word", TfidfVectorizer(lowercase=True, ngram_range=(1, 2), max_features=3000)),
                (
                    "char",
                    TfidfVectorizer(
                        lowercase=True,
                        analyzer="char_wb",
                        ngram_range=(4, 5),
                        max_features=4000,
                    ),
                ),
            ],
            transformer_weights={"word": 0.55, "char": 0.45},
        )
        _label_vectors = _vectorizer.fit_transform(descriptions)

        storage.log_step("--------", "EMBED_INIT", "success", "model loaded")
        return True

    except Exception as exc:
        _vectorizer = None
        _label_vectors = None
        _label_names = None
        storage.log_step("--------", "EMBED_INIT", "error", str(exc))
        return False


def predict_embedding(text: str) -> tuple[str | None, float]:
    """Classify text by word+char TF-IDF cosine similarity to canonical descriptions."""
    if not text or not text.strip():
        return (None, 0.0)

    if not _init_matcher():
        return (None, 0.0)

    try:
        from sklearn.metrics.pairwise import cosine_similarity

        text_vec = _vectorizer.transform([text.lower()])
        sims = cosine_similarity(text_vec, _label_vectors).flatten()

        best_idx = int(sims.argmax())
        best_sim = float(sims[best_idx])

        if best_sim < _MIN_SIMILARITY:
            return (None, 0.0)

        return (_label_names[best_idx], round(best_sim, 4))

    except Exception:
        return (None, 0.0)
