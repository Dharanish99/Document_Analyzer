"""
rule_classifier.py — Keyword-based document type classification.

Supported types:
  AADHAAR, PAN, MARKSHEET, UTILITY_BILL, CERTIFICATE, UNKNOWN

Logic: case-insensitive keyword matching against extracted OCR text.
Confidence = (keyword hits) / (total keywords for that type).
Returns the highest-confidence match if confidence > 0.4.
"""


# ---------------------------------------------------------------------------
# Keyword dictionaries per document type
# ---------------------------------------------------------------------------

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

# Minimum confidence to accept a rule-based classification
_MIN_CONFIDENCE = 0.4


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def classify_by_rules(text: str) -> tuple[str, float]:
    """
    Classify document text using keyword matching.

    Returns (doc_type, confidence).
    confidence = hits / total_keywords_for_type.
    If no type exceeds _MIN_CONFIDENCE, returns ("UNKNOWN", 0.0).
    """
    if not text or not text.strip():
        return ("UNKNOWN", 0.0)

    text_lower = text.lower()

    best_type = "UNKNOWN"
    best_confidence = 0.0

    for doc_type, keywords in _KEYWORD_MAP.items():
        hits = sum(1 for kw in keywords if kw in text_lower)
        confidence = hits / len(keywords) if keywords else 0.0

        if confidence > best_confidence:
            best_confidence = confidence
            best_type = doc_type

    if best_confidence >= _MIN_CONFIDENCE:
        return (best_type, round(best_confidence, 4))

    return ("UNKNOWN", 0.0)
