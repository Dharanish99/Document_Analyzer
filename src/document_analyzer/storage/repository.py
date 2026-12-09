"""
repository.py — Storage layout, SQLite job repository, hashing, and structured logging.
"""

import hashlib
import json
import logging
import os
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

from document_analyzer.config import get_storage_dir
from document_analyzer.storage.validation import validate_doc_id

STORAGE_DIR = get_storage_dir()
RAW_DIR = STORAGE_DIR / "raw"
CLEANED_DIR = STORAGE_DIR / "cleaned"
TEXT_DIR = STORAGE_DIR / "text"
DEBUG_DIR = STORAGE_DIR / "debug"
METADATA_DIR = STORAGE_DIR / "metadata"
LOG_DIR = STORAGE_DIR / "logs"
LOG_FILE = LOG_DIR / "process.log"
DB_FILE = STORAGE_DIR / "jobs.db"

_logger: logging.Logger | None = None
_db_lock = threading.RLock()
_initialized_dbs: set[Path] = set()


def set_storage_root(storage_root: str | Path) -> None:
    """
    Point all storage directories and the SQLite job DB to *storage_root*.

    Intended for isolated test runs, custom DOC_ANALYZER_STORAGE_DIR paths,
    and worker synchronization.
    """
    global STORAGE_DIR, RAW_DIR, CLEANED_DIR, TEXT_DIR, DEBUG_DIR, METADATA_DIR
    global LOG_DIR, LOG_FILE, DB_FILE, _logger

    root = Path(storage_root).resolve()
    STORAGE_DIR = root
    RAW_DIR = root / "raw"
    CLEANED_DIR = root / "cleaned"
    TEXT_DIR = root / "text"
    DEBUG_DIR = root / "debug"
    METADATA_DIR = root / "metadata"
    LOG_DIR = root / "logs"
    LOG_FILE = LOG_DIR / "process.log"
    DB_FILE = root / "jobs.db"

    with _db_lock:
        _initialized_dbs.discard(DB_FILE)

    if _logger is not None:
        for handler in list(_logger.handlers):
            handler.close()
            _logger.removeHandler(handler)
        _logger = None

    ensure_storage_dirs()


def ensure_storage_dirs() -> None:
    """Create the storage directory tree and SQLite schema if missing."""
    for d in (RAW_DIR, CLEANED_DIR, TEXT_DIR, DEBUG_DIR, METADATA_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)
    _ensure_db_initialized()


# ---------------------------------------------------------------------------
# SQLite Job Store
# ---------------------------------------------------------------------------

def _connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_FILE), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def _ensure_db_initialized() -> None:
    db_path = DB_FILE.resolve()
    with _db_lock:
        if db_path in _initialized_dbs and db_path.exists():
            return
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = _connect_db()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    doc_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    ext TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT,
                    status TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT,
                    error TEXT,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_jobs_created_at
                    ON jobs (created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_jobs_sha256_status
                    ON jobs (sha256, status);
                """
            )
            conn.commit()
            _initialized_dbs.add(db_path)
        finally:
            conn.close()


def _upsert_job_row(job: dict) -> None:
    _ensure_db_initialized()
    payload = json.dumps(job)
    with _db_lock:
        conn = _connect_db()
        try:
            conn.execute(
                """
                INSERT INTO jobs (
                    doc_id, filename, ext, size_bytes, sha256,
                    status, stage, created_at, updated_at, completed_at, error, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(doc_id) DO UPDATE SET
                    filename=excluded.filename,
                    ext=excluded.ext,
                    size_bytes=excluded.size_bytes,
                    sha256=excluded.sha256,
                    status=excluded.status,
                    stage=excluded.stage,
                    created_at=excluded.created_at,
                    updated_at=excluded.updated_at,
                    completed_at=excluded.completed_at,
                    error=excluded.error,
                    payload_json=excluded.payload_json
                """,
                (
                    job["doc_id"],
                    job.get("filename") or "",
                    job.get("ext") or "",
                    int(job.get("size_bytes") or 0),
                    job.get("sha256"),
                    job["status"],
                    job.get("stage") or "",
                    job["created_at"],
                    job["updated_at"],
                    job.get("completed_at"),
                    job.get("error"),
                    payload,
                ),
            )
            conn.commit()
        finally:
            conn.close()


# ---------------------------------------------------------------------------
# Hashing & Atomic JSON I/O
# ---------------------------------------------------------------------------

def compute_sha256(data: bytes) -> str:
    """Return the hex SHA-256 digest of *data*."""
    return hashlib.sha256(data).hexdigest()


def write_json_atomic(path: Path, payload: dict) -> None:
    """Atomically write JSON to *path* so readers never see partial writes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp_path, path)


def read_json_safe(path: Path) -> dict | None:
    """Read JSON from *path*, returning None if missing or unreadable."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# File I/O
# ---------------------------------------------------------------------------

def save_raw_file(doc_id: str, ext: str, data: bytes) -> Path:
    """Persist the original upload to storage/raw/{doc_id}.{ext}."""
    ensure_storage_dirs()
    dest = RAW_DIR / f"{doc_id}.{ext}"
    dest.write_bytes(data)
    return dest


def save_text(doc_id: str, text: str) -> Path:
    """Write extracted text to storage/text/{doc_id}.txt."""
    ensure_storage_dirs()
    dest = TEXT_DIR / f"{doc_id}.txt"
    dest.write_text(text, encoding="utf-8")
    return dest


def create_empty_text(doc_id: str) -> Path:
    """Create an empty tombstone text file (used on processing failure)."""
    return save_text(doc_id, "")


# ---------------------------------------------------------------------------
# Job Status, Deduplication & Cleanup
# ---------------------------------------------------------------------------

def _artifact_flags(doc_id: str, ext: str | None = None) -> dict:
    """Check which generated artifacts currently exist on disk for *doc_id*."""
    if ext:
        has_raw = (RAW_DIR / f"{doc_id}.{ext}").exists()
    else:
        has_raw = any((RAW_DIR / f"{doc_id}.{e}").exists() for e in ("png", "jpg", "jpeg", "pdf"))

    has_cleaned = (CLEANED_DIR / f"{doc_id}.png").exists() or any(
        CLEANED_DIR.glob(f"{doc_id}_page_*.png")
    )
    has_debug_boxes = (DEBUG_DIR / f"{doc_id}_paddle_boxes.png").exists() or any(
        DEBUG_DIR.glob(f"{doc_id}_page_*_paddle_boxes.png")
    )
    return {
        "has_raw": has_raw,
        "has_cleaned": has_cleaned,
        "has_text": (TEXT_DIR / f"{doc_id}.txt").exists(),
        "has_debug_binary": (DEBUG_DIR / f"{doc_id}_binary.png").exists(),
        "has_debug_boxes": has_debug_boxes,
    }


def create_job(
    doc_id: str,
    filename: str,
    ext: str,
    size_bytes: int,
    sha256: str,
) -> dict:
    """Persist an initial queued job record in SQLite."""
    ensure_storage_dirs()
    now = datetime.now().isoformat()
    job = {
        "doc_id": doc_id,
        "filename": filename,
        "ext": ext,
        "size_bytes": size_bytes,
        "sha256": sha256,
        "status": "queued",
        "stage": "upload",
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
        "error": None,
        "warnings": [],
        "extraction": {
            "method": None,
            "text_length": 0,
            "block_count": 0,
            "confidence_mean": None,
            "pages_total": 1 if ext != "pdf" else 0,
            "pages_processed": 0,
            "ocr_pages": 0,
            "pages_truncated": False,
        },
        "classification": None,
        "fields": {},
        "artifacts": _artifact_flags(doc_id, ext),
    }
    _upsert_job_row(job)
    return job


def update_job(doc_id: str, **updates) -> dict | None:
    """Atomically update job fields in SQLite and refresh timestamps/artifacts."""
    with _db_lock:
        job = load_job(doc_id)
        if job is None:
            return None

        for key, value in updates.items():
            if key == "extraction" and isinstance(value, dict) and isinstance(job.get("extraction"), dict):
                job["extraction"].update(value)
            else:
                job[key] = value

        job["updated_at"] = datetime.now().isoformat()
        job["artifacts"] = _artifact_flags(doc_id, job.get("ext"))
        _upsert_job_row(job)
        return job


def load_job(doc_id: str) -> dict | None:
    """Load job metadata for *doc_id* from SQLite."""
    _ensure_db_initialized()
    with _db_lock:
        conn = _connect_db()
        try:
            row = conn.execute(
                "SELECT payload_json FROM jobs WHERE doc_id = ?",
                (doc_id,),
            ).fetchone()
        finally:
            conn.close()

    if row is None:
        return None
    job = json.loads(row["payload_json"])
    job["artifacts"] = _artifact_flags(doc_id, job.get("ext"))
    return job


def find_completed_job_by_sha256(sha256: str) -> dict | None:
    """Return the most recent completed job matching *sha256* whose extracted text exists."""
    if not sha256:
        return None
    _ensure_db_initialized()
    with _db_lock:
        conn = _connect_db()
        try:
            row = conn.execute(
                """
                SELECT payload_json FROM jobs
                WHERE sha256 = ? AND status = 'completed'
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (sha256,),
            ).fetchone()
        finally:
            conn.close()

    if row is None:
        return None
    job = json.loads(row["payload_json"])
    doc_id = job["doc_id"]
    if not (TEXT_DIR / f"{doc_id}.txt").exists():
        return None
    job["artifacts"] = _artifact_flags(doc_id, job.get("ext"))
    return job


def list_jobs(limit: int = 50, sha256: str | None = None) -> list[dict]:
    """Return recent jobs ordered newest first, optionally filtered by *sha256*."""
    _ensure_db_initialized()
    with _db_lock:
        conn = _connect_db()
        try:
            if sha256:
                rows = conn.execute(
                    """
                    SELECT payload_json FROM jobs
                    WHERE sha256 = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (sha256, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM jobs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        finally:
            conn.close()

    results = []
    for row in rows:
        job = json.loads(row["payload_json"])
        job["artifacts"] = _artifact_flags(job["doc_id"], job.get("ext"))
        results.append(job)
    return results


def delete_document(doc_id: str) -> bool:
    """
    Delete a document's SQLite record and all stored artifacts for *doc_id*.

    Returns True if anything existed and was removed, False otherwise.
    """
    validate_doc_id(doc_id)
    _ensure_db_initialized()

    removed = False
    with _db_lock:
        conn = _connect_db()
        try:
            cur = conn.execute("DELETE FROM jobs WHERE doc_id = ?", (doc_id,))
            conn.commit()
            if cur.rowcount > 0:
                removed = True
        finally:
            conn.close()

    for directory in (RAW_DIR, CLEANED_DIR, TEXT_DIR, DEBUG_DIR, METADATA_DIR):
        if not directory.exists():
            continue
        for pattern in (f"{doc_id}.*", f"{doc_id}_*"):
            for path in directory.glob(pattern):
                if path.is_file():
                    path.unlink()
                    removed = True

    return removed


def cleanup_expired_jobs(ttl_hours: float) -> dict:
    """
    Delete terminal jobs ('completed' or 'failed') older than *ttl_hours*.

    Returns {"deleted_count": int, "deleted_ids": list[str]}.
    """
    if ttl_hours <= 0:
        return {"deleted_count": 0, "deleted_ids": []}

    cutoff = (datetime.now() - timedelta(hours=ttl_hours)).isoformat()
    _ensure_db_initialized()
    with _db_lock:
        conn = _connect_db()
        try:
            rows = conn.execute(
                """
                SELECT doc_id FROM jobs
                WHERE status IN ('completed', 'failed') AND updated_at < ?
                """,
                (cutoff,),
            ).fetchall()
        finally:
            conn.close()

    deleted_ids: list[str] = []
    for row in rows:
        doc_id = row["doc_id"]
        if delete_document(doc_id):
            deleted_ids.append(doc_id)

    return {"deleted_count": len(deleted_ids), "deleted_ids": deleted_ids}


# ---------------------------------------------------------------------------
# Structured logger
# ---------------------------------------------------------------------------

class _ProcessFormatter(logging.Formatter):
    """Formats lines as `[HH:MM:SS] DOC_ID STEP STATUS MESSAGE`."""

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.now().strftime("%H:%M:%S")
        doc_id = getattr(record, "doc_id", "----")
        step = getattr(record, "step", "unknown")
        status = getattr(record, "status", "info")
        msg = record.getMessage()
        return f"[{ts}] {doc_id} {step} {status} {msg}"


def get_logger() -> logging.Logger:
    """Return (and lazily initialise) the process logger."""
    global _logger
    if _logger is not None:
        return _logger

    ensure_storage_dirs()

    _logger = logging.getLogger("document_analyzer.process")
    _logger.setLevel(logging.DEBUG)
    _logger.propagate = False

    fh = logging.FileHandler(str(LOG_FILE), encoding="utf-8")
    fh.setFormatter(_ProcessFormatter())
    _logger.addHandler(fh)

    return _logger


def log_step(doc_id: str, step: str, status: str, message: str) -> None:
    """Log a structured pipeline event."""
    logger = get_logger()
    short_id = doc_id[:8] if len(doc_id) > 8 else doc_id
    logger.info(
        message,
        extra={"doc_id": short_id, "step": step, "status": status},
    )
