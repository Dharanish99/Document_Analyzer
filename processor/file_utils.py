"""
file_utils.py — Storage helpers, hashing, and structured logging.
"""

import hashlib
import logging
import os
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Directory layout (relative to project root)
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = BASE_DIR / "storage"

RAW_DIR = STORAGE_DIR / "raw"
CLEANED_DIR = STORAGE_DIR / "cleaned"
TEXT_DIR = STORAGE_DIR / "text"
DEBUG_DIR = STORAGE_DIR / "debug"
METADATA_DIR = STORAGE_DIR / "metadata"
LOG_DIR = STORAGE_DIR / "logs"
LOG_FILE = LOG_DIR / "process.log"


def ensure_storage_dirs() -> None:
    """Create the full storage tree if it does not exist."""
    for d in (RAW_DIR, CLEANED_DIR, TEXT_DIR, DEBUG_DIR, METADATA_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Hashing
# ---------------------------------------------------------------------------

def compute_sha256(data: bytes) -> str:
    """Return the hex SHA-256 digest of *data*."""
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# File I/O
# ---------------------------------------------------------------------------

def save_raw_file(doc_id: str, ext: str, data: bytes) -> Path:
    """Persist the original upload to storage/raw/{doc_id}.{ext}."""
    dest = RAW_DIR / f"{doc_id}.{ext}"
    dest.write_bytes(data)
    return dest


def save_text(doc_id: str, text: str) -> Path:
    """Write extracted text to storage/text/{doc_id}.txt."""
    dest = TEXT_DIR / f"{doc_id}.txt"
    dest.write_text(text, encoding="utf-8")
    return dest


def create_empty_text(doc_id: str) -> Path:
    """Create an empty tombstone text file (used on processing failure)."""
    return save_text(doc_id, "")


# ---------------------------------------------------------------------------
# Structured logger
# ---------------------------------------------------------------------------

class _ProcessFormatter(logging.Formatter):
    """
    Produces lines in the required format:
        [HH:MM:SS] DOC_ID STEP STATUS MESSAGE
    """

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.now().strftime("%H:%M:%S")
        # Extra fields are injected by log_step()
        doc_id = getattr(record, "doc_id", "----")
        step = getattr(record, "step", "unknown")
        status = getattr(record, "status", "info")
        msg = record.getMessage()
        return f"[{ts}] {doc_id} {step} {status} {msg}"


_logger: logging.Logger | None = None


def get_logger() -> logging.Logger:
    """Return (and lazily initialise) the process logger."""
    global _logger
    if _logger is not None:
        return _logger

    ensure_storage_dirs()

    _logger = logging.getLogger("homevault.process")
    _logger.setLevel(logging.DEBUG)
    _logger.propagate = False

    fh = logging.FileHandler(str(LOG_FILE), encoding="utf-8")
    fh.setFormatter(_ProcessFormatter())
    _logger.addHandler(fh)

    return _logger


def log_step(doc_id: str, step: str, status: str, message: str) -> None:
    """Convenience wrapper — adds structured extra fields to the log record."""
    logger = get_logger()
    # Use the first 8 chars of the doc_id for readability
    short_id = doc_id[:8] if len(doc_id) > 8 else doc_id
    logger.info(
        message,
        extra={"doc_id": short_id, "step": step, "status": status},
    )
