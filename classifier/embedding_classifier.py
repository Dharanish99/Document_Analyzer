"""
embedding_classifier.py — Lightweight semantic similarity classifier.

FALLBACK classifier — used when TF-IDF model is unavailable or uncertain.

Uses scikit-learn TF-IDF to compute document-vs-label cosine similarity.
No torch, no GPU, no heavy frameworks — pure numpy + sklearn.

Features:
  - Precomputed label description TF-IDF vectors (cached globally)
  - Cosine similarity matching against canonical label descriptions
  - [EMBED_INIT] log on first initialization
  - Returns (None, 0.0) if similarity < 0.15

CPU-only, Raspberry Pi compatible, ~0 MB extra memory.
"""

import numpy as np
from processor.file_utils import log_step

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Minimum cosine similarity to accept a match
_MIN_SIMILARITY = 0.15

# Canonical descriptions for each document type.
# These are written to match the vocabulary we'd expect from OCR text.
LABEL_DESCRIPTIONS: dict[str, str] = {
    "AADHAAR": (
        "unique identification authority india uidai aadhaar "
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


# ---------------------------------------------------------------------------
# Singleton TF-IDF vectorizer + cached label vectors
# ---------------------------------------------------------------------------

_vectorizer = None
_label_vectors = None
_label_names = None
_init_attempted = False


def _init_matcher() -> bool:
    """
    Initialize the TF-IDF vectorizer and precompute label description
    vectors. Called once — all subsequent calls are no-ops.
    """
    global _vectorizer, _label_vectors, _label_names, _init_attempted

    if _init_attempted:
        return _vectorizer is not None

    _init_attempted = True

    try:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity  # noqa: F401

        _label_names = list(LABEL_DESCRIPTIONS.keys())
        descriptions = list(LABEL_DESCRIPTIONS.values())

        # Fit vectorizer on label descriptions
        _vectorizer = TfidfVectorizer(
            lowercase=True,
            ngram_range=(1, 2),
            max_features=3000,
        )
        _label_vectors = _vectorizer.fit_transform(descriptions)

        log_step("--------", "EMBED_INIT", "success", "model loaded")
        return True

    except Exception as exc:
        _vectorizer = None
        _label_vectors = None
        _label_names = None
        log_step("--------", "EMBED_INIT", "error", str(exc))
        return False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def predict_embedding(text: str) -> tuple[str | None, float]:
    """
    Classify text by TF-IDF cosine similarity to canonical label descriptions.

    Returns (label, similarity_score).
    Returns (None, 0.0) if:
      - initialization failed
      - text is empty
      - best similarity < _MIN_SIMILARITY
    """
    if not text or not text.strip():
        return (None, 0.0)

    if not _init_matcher():
        return (None, 0.0)

    try:
        from sklearn.metrics.pairwise import cosine_similarity

        # Transform the input text using the same vectorizer
        text_vec = _vectorizer.transform([text.lower()])

        # Cosine similarity against all label vectors
        sims = cosine_similarity(text_vec, _label_vectors).flatten()

        best_idx = int(sims.argmax())
        best_sim = float(sims[best_idx])

        if best_sim < _MIN_SIMILARITY:
            return (None, 0.0)

        return (_label_names[best_idx], round(best_sim, 4))

    except Exception:
        return (None, 0.0)
