"""
document_router.py — Three-layer document classification router.

Priority order:
  1. TF-IDF + Logistic Regression  (primary,   threshold ≥ 0.6)
  2. Embedding similarity          (fallback,  threshold ≥ 0.5)
  3. Rule-based keyword matching   (final,     threshold ≥ 0.4)
  4. UNKNOWN

Each layer is independently safe — if one crashes, the next is tried.

Returns:
  {"doc_type": str, "confidence": float, "method": "ml"|"embedding"|"rule"|"unknown"}
"""

from classifier.rule_classifier import classify_by_rules
from classifier.ml_classifier import predict_ml
from classifier.embedding_classifier import predict_embedding


def classify_document(text: str) -> dict:
    """
    Classify document text using the three-layer strategy.

    Returns:
        {"doc_type": str, "confidence": float,
         "method": "ml" | "embedding" | "rule" | "unknown"}
    """
    # --- Safety: empty text → UNKNOWN ---
    if not text or not text.strip():
        return {
            "doc_type": "UNKNOWN",
            "confidence": 0.0,
            "method": "unknown",
        }

    # --- Layer 1: TF-IDF + Logistic Regression (primary) ---
    try:
        ml_type, ml_conf = predict_ml(text)
        if ml_type is not None and ml_conf >= 0.6:
            return {
                "doc_type": ml_type,
                "confidence": ml_conf,
                "method": "ml",
            }
    except Exception:
        pass  # ML failure is non-fatal

    # --- Layer 2: Embedding similarity (fallback) ---
    try:
        emb_type, emb_sim = predict_embedding(text)
        if emb_type is not None and emb_sim >= 0.5:
            return {
                "doc_type": emb_type,
                "confidence": emb_sim,
                "method": "embedding",
            }
    except Exception:
        pass  # Embedding failure is non-fatal

    # --- Layer 3: Rule-based keyword matching (final fallback) ---
    try:
        rule_type, rule_conf = classify_by_rules(text)
        if rule_type != "UNKNOWN" and rule_conf >= 0.4:
            return {
                "doc_type": rule_type,
                "confidence": rule_conf,
                "method": "rule",
            }
    except Exception:
        pass  # Rule failure is non-fatal

    # --- No layer could classify ---
    return {
        "doc_type": "UNKNOWN",
        "confidence": 0.0,
        "method": "unknown",
    }
