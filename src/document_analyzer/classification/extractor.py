"""
extractor.py — Lightweight structured field extraction per document type.
"""

import re

_DATE_RE = re.compile(r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}[/-]\d{1,2}[/-]\d{1,2})\b")
_DOB_RE = re.compile(
    r"(?:dob|date\s*of\s*birth|birth|yob)\s*[:\-]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4})",
    re.IGNORECASE,
)
_AADHAAR_RE = re.compile(r"(?<!\d)(\d{4}[\s-]?\d{4}[\s-]?\d{4})(?!\d)")
_VID_RE = re.compile(r"(?<!\d)(\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4})(?!\d)")
_PAN_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{5}[0-9]{4}[A-Z])(?![A-Z0-9])")
_PAN_PREFIXED_RE = re.compile(r"PAN\s*[:\-]?\s*([A-Z]{5}[0-9]{4}[A-Z])(?![A-Z0-9])")


def _mask_digits(raw_digits: str, group_size: int = 4) -> str:
    digits = re.sub(r"\D", "", raw_digits)
    if len(digits) <= 4:
        return digits
    combined = "X" * (len(digits) - 4) + digits[-4:]
    return " ".join(combined[i:i + group_size] for i in range(0, len(combined), group_size))


def _extract_aadhaar_fields(text: str, mask_sensitive: bool) -> dict:
    fields: dict[str, str] = {}

    vid_match = _VID_RE.search(text)
    if vid_match:
        raw_vid = vid_match.group(1)
        fields["vid_masked" if mask_sensitive else "vid"] = (
            _mask_digits(raw_vid) if mask_sensitive else re.sub(r"\D", "", raw_vid)
        )

    aadhaar_match = _AADHAAR_RE.search(text)
    if aadhaar_match:
        raw_num = aadhaar_match.group(1)
        fields["aadhaar_number_masked" if mask_sensitive else "aadhaar_number"] = (
            _mask_digits(raw_num) if mask_sensitive else re.sub(r"\D", "", raw_num)
        )

    dob_match = _DOB_RE.search(text) or _DATE_RE.search(text)
    if dob_match:
        fields["dob"] = dob_match.group(1)

    gender_match = re.search(r"\b(MALE|FEMALE|TRANSGENDER)\b", text, re.IGNORECASE)
    if gender_match:
        fields["gender"] = gender_match.group(1).upper()

    return fields


def _extract_pan_fields(text: str, mask_sensitive: bool) -> dict:
    fields: dict[str, str] = {}
    upper = text.upper()
    pan_match = _PAN_RE.search(upper) or _PAN_PREFIXED_RE.search(upper)
    if pan_match:
        pan = pan_match.group(1)
        fields["pan_number"] = f"{pan[:2]}XXXXX{pan[7:]}" if mask_sensitive else pan

    dob_match = _DOB_RE.search(text) or _DATE_RE.search(text)
    if dob_match:
        fields["dob"] = dob_match.group(1)

    return fields


def _extract_marksheet_fields(text: str) -> dict:
    fields: dict[str, str] = {}

    roll_match = re.search(
        r"roll\s*(?:no\.?|number)\s*[:\-]?\s*([A-Z0-9/-]{3,20})",
        text,
        re.IGNORECASE,
    )
    if roll_match:
        fields["roll_number"] = roll_match.group(1).upper()

    pct_match = re.search(r"\b(\d{1,3}(?:\.\d{1,2})?)\s*%", text)
    if pct_match:
        fields["percentage"] = f"{pct_match.group(1)}%"

    cgpa_match = re.search(
        r"\b(?:cgpa|sgpa|gpa)\s*[:\-]?\s*(\d{1,2}(?:\.\d{1,2})?)",
        text,
        re.IGNORECASE,
    )
    if cgpa_match:
        fields["cgpa"] = cgpa_match.group(1)

    status_match = re.search(r"\b(PASSED|PASS|FAILED|FAIL)\b", text, re.IGNORECASE)
    if status_match:
        val = status_match.group(1).upper()
        fields["result_status"] = "PASS" if val.startswith("PASS") else "FAIL"

    return fields


def _extract_utility_bill_fields(text: str) -> dict:
    fields: dict[str, str] = {}

    consumer_match = re.search(
        r"consumer\s*(?:no\.?|number|id)\s*[:\-]?\s*([A-Z0-9/-]{4,24})",
        text,
        re.IGNORECASE,
    )
    if consumer_match:
        fields["consumer_number"] = consumer_match.group(1).upper()

    amount_match = re.search(
        r"(?:bill\s*amount|total\s*amount|amount\s*payable|amount\s*due)\s*[:\-]?\s*(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d{1,2})?)",
        text,
        re.IGNORECASE,
    )
    if amount_match:
        fields["bill_amount"] = amount_match.group(1).replace(",", "")

    due_match = re.search(
        r"due\s*date\s*[:\-]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}[/-]\d{1,2}[/-]\d{1,2})",
        text,
        re.IGNORECASE,
    )
    if due_match:
        fields["due_date"] = due_match.group(1)

    units_match = re.search(
        r"(?:units\s*consumed|consumption)\s*[:\-]?\s*(\d+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    if units_match:
        fields["units_consumed"] = units_match.group(1)

    return fields


def _extract_certificate_fields(text: str) -> dict:
    fields: dict[str, str] = {}

    cert_match = re.search(
        r"(?:certificate\s*(?:no\.?|id)|serial\s*no\.?)\s*[:\-]?\s*([A-Z0-9/-]{4,24})",
        text,
        re.IGNORECASE,
    )
    if cert_match:
        fields["certificate_id"] = cert_match.group(1).upper()

    date_match = re.search(
        r"(?:issued\s*(?:on|date)|date)\s*[:\-]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}[/-]\d{1,2}[/-]\d{1,2})",
        text,
        re.IGNORECASE,
    ) or _DATE_RE.search(text)
    if date_match:
        fields["issue_date"] = date_match.group(1)

    return fields


def extract_fields(
    doc_type: str,
    text: str,
    mask_aadhaar: bool = True,
    mask_pan: bool = False,
) -> dict[str, str]:
    """Extract structured domain fields from *text*, masking Aadhaar/VID by default."""
    if not text or not text.strip():
        return {}

    dtype = (doc_type or "UNKNOWN").upper()
    if dtype == "AADHAAR":
        return _extract_aadhaar_fields(text, mask_sensitive=mask_aadhaar)
    if dtype == "PAN":
        return _extract_pan_fields(text, mask_sensitive=mask_pan)
    if dtype == "MARKSHEET":
        return _extract_marksheet_fields(text)
    if dtype == "UTILITY_BILL":
        return _extract_utility_bill_fields(text)
    if dtype == "CERTIFICATE":
        return _extract_certificate_fields(text)
    return {}
