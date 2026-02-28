"""
app.py — FastAPI server for the Document Analyzer pipeline.

Stages implemented:
  1. Upload    → save raw file, return immediately
  2. Preprocess → clean image (OpenCV)     [background]
  3. Extract   → OCR / PDF text extraction [background]
  4. Classify  → document type routing     [background]
"""

import json
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile

from processor.file_utils import (
    RAW_DIR,
    CLEANED_DIR,
    TEXT_DIR,
    METADATA_DIR,
    compute_sha256,
    create_empty_text,
    ensure_storage_dirs,
    log_step,
    save_raw_file,
)
from classifier.document_router import classify_document
from processor.preprocess import clean_image
from processor.text_extract import (
    extract_text_from_image,
    extract_text_from_pdf,
    save_extracted_text,
)

# ---------------------------------------------------------------------------
# App init
# ---------------------------------------------------------------------------
app = FastAPI(title="HomeVault Document Analyzer", version="0.1.0")

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "pdf"}
IMAGE_EXTENSIONS = {"jpg", "jpeg", "png"}


@app.on_event("startup")
async def startup() -> None:
    """Ensure the storage directory tree exists before accepting requests."""
    ensure_storage_dirs()


# ---------------------------------------------------------------------------
# Background processing pipeline
# ---------------------------------------------------------------------------

def process_document(doc_id: str, ext: str, raw_path: Path) -> None:
    """
    Orchestrate Stage 2 (preprocess), Stage 3 (text extraction),
    and Stage 4 (document classification).

    Runs in a background thread — never raises to the caller.
    """
    text = ""

    try:
        if ext in IMAGE_EXTENSIONS:
            # --- Stage 2: Image preprocessing ---
            try:
                cleaned_path = clean_image(raw_path, doc_id)
            except Exception as exc:
                log_step(doc_id, "preprocess", "error", str(exc))
                cleaned_path = raw_path  # fall back to raw image for OCR

            # --- Stage 3: OCR ---
            try:
                text = extract_text_from_image(str(cleaned_path), doc_id)
                save_extracted_text(doc_id, text)
            except Exception as exc:
                log_step(doc_id, "ocr", "error", str(exc))
                create_empty_text(doc_id)

        elif ext == "pdf":
            # --- Stage 3 only: PDF text extraction ---
            try:
                text = extract_text_from_pdf(str(raw_path), doc_id)
                save_extracted_text(doc_id, text)
            except Exception as exc:
                log_step(doc_id, "pdf_extract", "error", str(exc))
                create_empty_text(doc_id)

        # --- Stage 4: Document classification ---
        try:
            classification = classify_document(text)
            meta = {
                "doc_id": doc_id,
                "doc_type": classification["doc_type"],
                "confidence": classification["confidence"],
                "method": classification["method"],
                "timestamp": datetime.now().isoformat(),
            }
            meta_path = METADATA_DIR / f"{doc_id}.json"
            meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            log_step(
                doc_id, "ROUTER", "success",
                f"type={meta['doc_type']} confidence={meta['confidence']} "
                f"method={meta['method']}",
            )
        except Exception as exc:
            log_step(doc_id, "ROUTER", "error", str(exc))

        log_step(doc_id, "pipeline", "success", "processing complete")

    except Exception as exc:
        # Catch-all: guarantee we never crash the background worker
        log_step(doc_id, "pipeline", "error", f"unexpected failure: {exc}")
        create_empty_text(doc_id)


# ---------------------------------------------------------------------------
# Upload endpoint
# ---------------------------------------------------------------------------

@app.post("/upload")
async def upload(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    """
    Accept an image or PDF upload.

    Returns immediately with a ``doc_id``; processing happens in the background.
    """
    # --- Validate extension ---
    filename = file.filename or ""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '.{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    # --- Read file bytes ---
    data = await file.read()

    # --- Generate identifiers ---
    doc_id = str(uuid.uuid4())
    sha256 = compute_sha256(data)

    # --- Save raw file ---
    raw_path = save_raw_file(doc_id, ext, data)
    log_step(doc_id, "upload", "success", f"saved raw file ({len(data)} bytes, sha256={sha256[:16]}…)")

    # --- Enqueue background processing ---
    background_tasks.add_task(process_document, doc_id, ext, raw_path)

    return {
        "status": "received",
        "doc_id": doc_id,
        "message": "processing started",
    }


# ---------------------------------------------------------------------------
# PaddleOCR — sole OCR engine
# ---------------------------------------------------------------------------

from ocr_engines import paddle_engine


def _resolve_image_path(doc_id: str) -> Path | None:
    """
    Find the best image for OCR:
      1. storage/cleaned/{doc_id}.png  (preprocessed)
      2. storage/raw/{doc_id}.*        (fallback to any raw image)
    Returns None if nothing found.
    """
    cleaned = CLEANED_DIR / f"{doc_id}.png"
    if cleaned.exists():
        return cleaned

    for ext in ("png", "jpg", "jpeg"):
        raw = RAW_DIR / f"{doc_id}.{ext}"
        if raw.exists():
            return raw

    return None


# ---------------------------------------------------------------------------
# Manual OCR endpoint (PaddleOCR only)
# ---------------------------------------------------------------------------

@app.get("/ocr/paddle/{doc_id}")
def ocr_paddle(doc_id: str):
    """Run PaddleOCR on the document and return extracted text."""
    image_path = _resolve_image_path(doc_id)
    if image_path is None:
        raise HTTPException(
            status_code=404,
            detail=f"No image found for doc_id '{doc_id}'. Upload a document first.",
        )

    try:
        log_step(doc_id, "paddle", "start", "running PaddleOCR")
        result = paddle_engine.extract_text(str(image_path))
        log_step(doc_id, "paddle", "success", f"text extracted ({len(result['text'])} chars)")
    except Exception as exc:
        log_step(doc_id, "paddle", "error", str(exc))
        result = {"text": "", "block_count": 0, "confidence_mean": 0.0}

    # Save output
    out_path = TEXT_DIR / f"{doc_id}_paddle.txt"
    out_path.write_text(result["text"], encoding="utf-8")

    return {
        "doc_id": doc_id,
        "engine": "paddle",
        "text_length": len(result["text"]),
        "block_count": result["block_count"],
        "confidence_mean": result["confidence_mean"],
        "preview": result["text"][:500],
    }



# ---------------------------------------------------------------------------
# Debug comparison endpoint: raw vs cleaned OCR
# ---------------------------------------------------------------------------

@app.get("/ocr/paddle_debug/{doc_id}")
def ocr_paddle_debug(doc_id: str):
    """
    Compare PaddleOCR results on the raw image vs the cleaned image.

    Also generates a debug bounding-box visualisation saved to
    storage/debug/{doc_id}_paddle_boxes.png.
    """
    from processor.file_utils import CLEANED_DIR, RAW_DIR

    # --- Locate raw image ---
    raw_path = None
    for ext in ("png", "jpg", "jpeg"):
        candidate = RAW_DIR / f"{doc_id}.{ext}"
        if candidate.exists():
            raw_path = candidate
            break

    if raw_path is None:
        raise HTTPException(
            status_code=404,
            detail=f"No raw image found for doc_id '{doc_id}'. Upload a document first.",
        )

    # --- Locate cleaned image ---
    cleaned_path = CLEANED_DIR / f"{doc_id}.png"
    if not cleaned_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"No cleaned image found for doc_id '{doc_id}'. "
                   "The preprocessing stage may not have run yet.",
        )

    # --- Run OCR on raw image ---
    raw_result = paddle_engine.extract_text(str(raw_path))

    # --- Run OCR on cleaned image (with debug bounding boxes) ---
    cleaned_result = paddle_engine.extract_text_with_debug(str(cleaned_path), doc_id)

    return {
        "doc_id": doc_id,
        "raw_text_length": len(raw_result["text"]),
        "raw_block_count": raw_result["block_count"],
        "raw_confidence_mean": raw_result["confidence_mean"],
        "cleaned_text_length": len(cleaned_result["text"]),
        "cleaned_block_count": cleaned_result["block_count"],
        "cleaned_confidence_mean": cleaned_result["confidence_mean"],
        "raw_preview": raw_result["text"][:500],
        "cleaned_preview": cleaned_result["text"][:500],
    }


# ---------------------------------------------------------------------------
# Document classification endpoint
# ---------------------------------------------------------------------------

@app.get("/classify/{doc_id}")
def classify_doc(doc_id: str):
    """
    Classify a previously uploaded document by its OCR text.

    Does NOT re-run OCR — reads the stored text file.
    Returns classification metadata (doc_type, confidence, method).
    """
    # --- Check for cached metadata first ---
    meta_path = METADATA_DIR / f"{doc_id}.json"
    if meta_path.exists():
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            pass  # Fall through to re-classify

    # --- Load OCR text ---
    text_path = TEXT_DIR / f"{doc_id}.txt"
    if not text_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"No text found for doc_id '{doc_id}'. "
                   "Upload a document and wait for processing to complete.",
        )

    text = text_path.read_text(encoding="utf-8")

    # --- Classify ---
    try:
        classification = classify_document(text)
    except Exception:
        classification = {
            "doc_type": "UNKNOWN",
            "confidence": 0.0,
            "method": "rule",
        }

    result = {
        "doc_id": doc_id,
        "doc_type": classification["doc_type"],
        "confidence": classification["confidence"],
        "method": classification["method"],
        "timestamp": datetime.now().isoformat(),
    }

    # --- Cache the result ---
    try:
        meta_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    except Exception:
        pass  # Non-fatal — classification still returned

    log_step(
        doc_id, "ROUTER", "success",
        f"type={result['doc_type']} confidence={result['confidence']} "
        f"method={result['method']}",
    )

    return result
