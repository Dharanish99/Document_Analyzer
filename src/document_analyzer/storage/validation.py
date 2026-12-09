"""
validation.py — Document ID and upload payload signature validation.
"""

import re

_DOC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def validate_doc_id(doc_id: str) -> str:
    """Ensure *doc_id* is a safe path component without traversal characters."""
    if not doc_id or not _DOC_ID_RE.fullmatch(doc_id):
        raise ValueError("Invalid document ID format.")
    return doc_id


def validate_upload_content(ext: str, data: bytes) -> None:
    """
    Validate non-empty payload and basic file-signature (magic bytes) for *ext*.

    Raises ValueError with a clear message on invalid content.
    """
    if not data:
        raise ValueError("Uploaded file is empty.")

    ext_lower = ext.lower()
    if ext_lower == "png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("File content does not match '.png' image signature.")
    elif ext_lower in {"jpg", "jpeg"}:
        if not data.startswith(b"\xff\xd8\xff"):
            raise ValueError(f"File content does not match '.{ext_lower}' JPEG signature.")
    elif ext_lower == "pdf":
        header = data[:1024].lstrip(b"\xef\xbb\xbf \t\r\n")
        if not header.startswith(b"%PDF-"):
            raise ValueError("File content does not match '.pdf' document signature.")
