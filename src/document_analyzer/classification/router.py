"""
router.py — Three-layer document classification router.

Priority order:
  1. TF-IDF + Logistic Regression  (primary,   threshold >= 0.6)
  2. Word+Char TF-IDF similarity   (fallback,  threshold >= 0.42)
  3. Rule-based keyword matching   (final,     threshold >= 0.4)
  4. UNKNOWN
"""

from document_analyzer.classification.embedding import predict_embedding
from document_analyzer.classification.ml import predict_ml
from document_analyzer.classification.rules import classify_by_rules


def classify_document(text: str) -> dict:
    """
    Classify document text using the three-layer strategy.

    Returns:
        {"doc_type": str, "confidence": float,
         "method": "ml" | "embedding" | "rule" | "unknown"}
    """
    if not text or not text.strip():
        return {"doc_type": "UNKNOWN", "confidence": 0.0, "method": "unknown"}

    try:
        ml_type, ml_conf = predict_ml(text)
        if ml_type is not None and ml_conf >= 0.6:
            return {"doc_type": ml_type, "confidence": ml_conf, "method": "ml"}
    except Exception:
        pass

    try:
        emb_type, emb_sim = predict_embedding(text)
        if emb_type is not None and emb_sim >= 0.42:
            return {"doc_type": emb_type, "confidence": emb_sim, "method": "embedding"}
    except Exception:
        pass

    try:
        rule_type, rule_conf = classify_by_rules(text)
        if rule_type != "UNKNOWN" and rule_conf >= 0.4:
            return {"doc_type": rule_type, "confidence": rule_conf, "method": "rule"}
    except Exception:
        pass

    return {"doc_type": "UNKNOWN", "confidence": 0.0, "method": "unknown"}
