"""
rules.py — Keyword-based document type classification fallback (Layer 3).
"""

import re

_KEYWORD_MAP: dict[str, list[str]] = {
    "AADHAAR": [
        "unique identification authority",
        "uidai",
        "aadhaar",
        "government of india",
        "enrolment",
        "vid",
    ],
    "PAN": [
        "income tax department",
        "permanent account number",
        "govt. of india",
        "pan",
    ],
    "MARKSHEET": [
        "statement of marks",
        "roll number",
        "grade",
        "marks obtained",
        "examination",
        "result",
        "subject",
    ],
    "UTILITY_BILL": [
        "consumer number",
        "bill amount",
        "due date",
        "meter reading",
        "electricity",
        "water supply",
    ],
    "CERTIFICATE": [
        "certificate",
        "issued by",
        "certify",
        "awarded",
        "completion",
        "institution",
    ],
}

_WORD_BOUNDARY_KEYWORDS = {"pan", "vid"}
_MIN_CONFIDENCE = 0.4


def _keyword_matches(keyword: str, text_lower: str) -> bool:
    if keyword in _WORD_BOUNDARY_KEYWORDS:
        return re.search(rf"\b{re.escape(keyword)}\b", text_lower) is not None
    return keyword in text_lower


def classify_by_rules(text: str) -> tuple[str, float]:
    """Classify document text using keyword matching."""
    if not text or not text.strip():
        return ("UNKNOWN", 0.0)

    text_lower = text.lower()
    best_type = "UNKNOWN"
    best_confidence = 0.0

    for doc_type, keywords in _KEYWORD_MAP.items():
        hits = sum(1 for kw in keywords if _keyword_matches(kw, text_lower))
        confidence = hits / len(keywords) if keywords else 0.0

        if confidence > best_confidence:
            best_confidence = confidence
            best_type = doc_type

    if best_confidence >= _MIN_CONFIDENCE:
        return (best_type, round(best_confidence, 4))

    return ("UNKNOWN", 0.0)
