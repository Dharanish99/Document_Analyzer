"""
config.py — Runtime configuration, .env loading, and safety bounds.

All limits can be overridden via environment variables or a local `.env` file.
"""

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "pdf"}
IMAGE_EXTENSIONS = {"jpg", "jpeg", "png"}

DEFAULT_MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB
DEFAULT_MAX_PDF_PAGES = 10
DEFAULT_PDF_RENDER_DPI = 180
DEFAULT_MAX_IMAGE_WIDTH = 1400
DEFAULT_MAX_IMAGE_HEIGHT = 2000
DEFAULT_MAX_IMAGE_PIXELS = 25_000_000  # 25 megapixels
DEFAULT_MIN_EMBEDDED_TEXT_CHARS = 20
DEFAULT_JOB_TTL_HOURS = 0.0


def load_local_env() -> None:
    """Load key=value pairs from `<repo_root>/.env` without overwriting existing env vars."""
    env_path = REPO_ROOT / ".env"
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, value)
    except OSError:
        pass


load_local_env()


def _read_positive_int(env_name: str, default: int) -> int:
    raw = os.getenv(env_name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
        return value if value > 0 else default
    except ValueError:
        return default


def _read_non_negative_float(env_name: str, default: float) -> float:
    raw = os.getenv(env_name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
        return value if value >= 0.0 else default
    except ValueError:
        return default


def _read_bool(env_name: str, default: bool) -> bool:
    raw = os.getenv(env_name)
    if raw is None or not raw.strip():
        return default
    val = raw.strip().lower()
    if val in {"1", "true", "yes", "on"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    return default


def get_storage_dir() -> Path:
    """Resolve runtime storage directory (defaults to `<repo_root>/storage`)."""
    raw = os.getenv("DOC_ANALYZER_STORAGE_DIR")
    if not raw or not raw.strip():
        return REPO_ROOT / "storage"
    path = Path(raw.strip())
    return path if path.is_absolute() else (REPO_ROOT / path).resolve()


def get_max_upload_bytes() -> int:
    """Maximum permitted raw upload size in bytes."""
    return _read_positive_int("DOC_ANALYZER_MAX_UPLOAD_BYTES", DEFAULT_MAX_UPLOAD_BYTES)


def get_max_pdf_pages() -> int:
    """Maximum number of PDF pages processed per document."""
    return _read_positive_int("DOC_ANALYZER_MAX_PDF_PAGES", DEFAULT_MAX_PDF_PAGES)


def get_pdf_render_dpi() -> int:
    """Target DPI when rendering scanned PDF pages for OCR."""
    return _read_positive_int("DOC_ANALYZER_PDF_RENDER_DPI", DEFAULT_PDF_RENDER_DPI)


def get_max_image_width() -> int:
    """Maximum preprocessed image width in pixels."""
    return _read_positive_int("DOC_ANALYZER_MAX_IMAGE_WIDTH", DEFAULT_MAX_IMAGE_WIDTH)


def get_max_image_height() -> int:
    """Maximum preprocessed image height in pixels."""
    return _read_positive_int("DOC_ANALYZER_MAX_IMAGE_HEIGHT", DEFAULT_MAX_IMAGE_HEIGHT)


def get_max_image_pixels() -> int:
    """Maximum raw decoded pixel count (width * height) accepted for images."""
    return _read_positive_int("DOC_ANALYZER_MAX_IMAGE_PIXELS", DEFAULT_MAX_IMAGE_PIXELS)


def get_min_embedded_text_chars() -> int:
    """Minimum non-whitespace characters before a PDF page falls back to OCR."""
    return _read_positive_int(
        "DOC_ANALYZER_MIN_EMBEDDED_TEXT_CHARS",
        DEFAULT_MIN_EMBEDDED_TEXT_CHARS,
    )


def get_dedup_uploads() -> bool:
    """Whether identical SHA-256 uploads reuse completed jobs by default."""
    return _read_bool("DOC_ANALYZER_DEDUP_UPLOADS", False)


def get_job_ttl_hours() -> float:
    """Hours before terminal jobs expire during cleanup (0 = disabled)."""
    return _read_non_negative_float("DOC_ANALYZER_JOB_TTL_HOURS", DEFAULT_JOB_TTL_HOURS)


def get_execution_mode() -> str:
    """
    Pipeline execution mode:
      - 'process': isolated single-worker subprocess (keeps HTTP/status responsive)
      - 'inline':  in-process FastAPI background thread (fast testability)
    """
    raw = (os.getenv("DOC_ANALYZER_EXECUTION_MODE") or "process").strip().lower()
    return raw if raw in {"process", "inline"} else "process"


def get_prewarm_ocr() -> bool:
    """Whether to pre-load PaddleOCR during server startup."""
    return _read_bool("DOC_ANALYZER_PREWARM_OCR", False)


def get_limits_summary() -> dict:
    """Return active runtime bounds for health and UI display."""
    return {
        "allowed_extensions": sorted(ALLOWED_EXTENSIONS),
        "max_upload_bytes": get_max_upload_bytes(),
        "max_pdf_pages": get_max_pdf_pages(),
        "pdf_render_dpi": get_pdf_render_dpi(),
        "max_image_width": get_max_image_width(),
        "max_image_height": get_max_image_height(),
        "max_image_pixels": get_max_image_pixels(),
        "min_embedded_text_chars": get_min_embedded_text_chars(),
        "dedup_uploads": get_dedup_uploads(),
        "job_ttl_hours": get_job_ttl_hours(),
        "execution_mode": get_execution_mode(),
        "prewarm_ocr": get_prewarm_ocr(),
    }
