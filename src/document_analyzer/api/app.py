"""
app.py — FastAPI application for the Document Analyzer pipeline.
"""

from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
import uuid

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from document_analyzer import __version__
from document_analyzer.classification.extractor import extract_fields
from document_analyzer.classification.ml import get_ml_status
from document_analyzer.classification.router import classify_document
from document_analyzer.config import (
    ALLOWED_EXTENSIONS,
    IMAGE_EXTENSIONS,
    get_dedup_uploads,
    get_job_ttl_hours,
    get_limits_summary,
    get_max_upload_bytes,
    get_prewarm_ocr,
)
from document_analyzer.ocr import paddle as paddle_ocr
from document_analyzer.pipeline.extraction import render_pdf_page_to_file
from document_analyzer.pipeline.worker import (
    dispatch_document,
    process_document,  # noqa: F401
    shutdown_worker_pool,
    trigger_prewarm,
)
from document_analyzer.storage import repository as storage
from document_analyzer.storage.validation import validate_doc_id, validate_upload_content

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
_UPLOAD_CHUNK_BYTES = 256 * 1024


class ClassifyRequest(BaseModel):
    """Request body for direct text classification."""

    text: str


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Ensure storage exists, optionally prewarm OCR, and shut down worker on exit."""
    storage.ensure_storage_dirs()
    if get_prewarm_ocr():
        trigger_prewarm()
    try:
        yield
    finally:
        shutdown_worker_pool()


app = FastAPI(
    title="Document Analyzer",
    version=__version__,
    lifespan=lifespan,
)


def _validated_doc_id(doc_id: str) -> str:
    try:
        return validate_doc_id(doc_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Demo UI & Health endpoints
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def demo_ui():
    """Serve the local web demo interface."""
    index_path = WEB_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Demo UI not found.")
    return FileResponse(str(index_path), media_type="text/html")


@app.get("/health")
def health():
    """Return runtime status, configured bounds, and active classifier info."""
    return {
        "status": "ok",
        "version": __version__,
        "limits": get_limits_summary(),
        "classifier": {
            **get_ml_status(),
            "fallback_layers": ["embedding", "rule", "unknown"],
        },
    }


# ---------------------------------------------------------------------------
# Upload endpoint
# ---------------------------------------------------------------------------

async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Read *file* in chunks, aborting with HTTP 413 if size exceeds *max_bytes*."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"File exceeds maximum allowed size of {max_bytes:,} bytes "
                    f"({max_bytes / (1024 * 1024):.1f} MB)."
                ),
            )
        chunks.append(chunk)
    return b"".join(chunks)


@app.post("/upload")
async def upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    deduplicate: bool | None = Query(
        default=None,
        description="Reuse completed job with matching SHA-256",
    ),
):
    """Accept an image or PDF upload, validate it, and enqueue background processing."""
    raw_name = Path(file.filename or "").name
    ext = raw_name.rsplit(".", 1)[-1].lower() if "." in raw_name else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '.{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    max_bytes = get_max_upload_bytes()
    try:
        data = await _read_upload_bounded(file, max_bytes)
    finally:
        await file.close()

    try:
        validate_upload_content(ext, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sha256 = storage.compute_sha256(data)
    use_dedup = get_dedup_uploads() if deduplicate is None else deduplicate
    if use_dedup:
        existing = storage.find_completed_job_by_sha256(sha256)
        if existing is not None:
            existing_id = existing["doc_id"]
            storage.log_step(
                existing_id,
                "upload",
                "dedup",
                f"matched existing completed doc for sha256={sha256[:16]}…",
            )
            return {
                "status": "received",
                "doc_id": existing_id,
                "message": "duplicate file matched existing completed document",
                "deduplicated": True,
                "filename": existing.get("filename") or raw_name,
                "size_bytes": len(data),
                "status_url": f"/status/{existing_id}",
                "result_url": f"/result/{existing_id}",
            }

    doc_id = str(uuid.uuid4())
    raw_path = storage.save_raw_file(doc_id, ext, data)
    storage.create_job(doc_id, raw_name or f"{doc_id}.{ext}", ext, len(data), sha256)
    storage.log_step(
        doc_id,
        "upload",
        "success",
        f"saved raw file ({len(data)} bytes, sha256={sha256[:16]}…)",
    )

    ttl_hours = get_job_ttl_hours()
    if ttl_hours > 0:
        storage.cleanup_expired_jobs(ttl_hours)

    background_tasks.add_task(dispatch_document, doc_id, ext, raw_path)

    return {
        "status": "received",
        "doc_id": doc_id,
        "message": "processing started",
        "deduplicated": False,
        "filename": raw_name or f"{doc_id}.{ext}",
        "size_bytes": len(data),
        "status_url": f"/status/{doc_id}",
        "result_url": f"/result/{doc_id}",
    }


# ---------------------------------------------------------------------------
# Status, Result & Document Management endpoints
# ---------------------------------------------------------------------------

@app.get("/status/{doc_id}")
def get_status(doc_id: str):
    """Return current processing status and metadata for *doc_id*."""
    doc_id = _validated_doc_id(doc_id)
    job = storage.load_job(doc_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail=f"Document '{doc_id}' not found. Upload a document first.",
        )
    return job


@app.get("/result/{doc_id}")
def get_result(doc_id: str):
    """Retrieve extracted text, classification, and extracted fields for *doc_id*."""
    doc_id = _validated_doc_id(doc_id)
    job = storage.load_job(doc_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail=f"Document '{doc_id}' not found. Upload a document first.",
        )

    status = job["status"]
    if status in {"queued", "processing"}:
        return JSONResponse(
            status_code=202,
            content={
                "doc_id": doc_id,
                "status": status,
                "stage": job.get("stage"),
                "message": "Document processing is still in progress.",
            },
        )

    if status == "failed":
        return JSONResponse(
            status_code=422,
            content={
                "doc_id": doc_id,
                "filename": job.get("filename"),
                "status": "failed",
                "stage": job.get("stage"),
                "error": job.get("error") or "Document processing failed.",
                "warnings": job.get("warnings", []),
            },
        )

    text_path = storage.TEXT_DIR / f"{doc_id}.txt"
    text = text_path.read_text(encoding="utf-8") if text_path.exists() else ""

    artifacts = job.get("artifacts", {})
    ext_val = job.get("ext")
    ocr_pages = (job.get("extraction") or {}).get("ocr_pages", 0)
    debug_urls = {}
    if artifacts.get("has_cleaned"):
        debug_urls["cleaned_image"] = (
            f"/debug/{doc_id}/cleaned?page=1" if ext_val == "pdf" else f"/debug/{doc_id}/cleaned"
        )
    if artifacts.get("has_debug_boxes"):
        debug_urls["bounding_boxes"] = (
            f"/debug/{doc_id}/boxes?page=1" if ext_val == "pdf" else f"/debug/{doc_id}/boxes"
        )
    if ext_val in IMAGE_EXTENSIONS or (ext_val == "pdf" and ocr_pages > 0):
        debug_urls["run_paddle_debug"] = (
            f"/ocr/paddle_debug/{doc_id}?page=1"
            if ext_val == "pdf"
            else f"/ocr/paddle_debug/{doc_id}"
        )

    return {
        "doc_id": doc_id,
        "filename": job.get("filename"),
        "ext": job.get("ext"),
        "size_bytes": job.get("size_bytes"),
        "status": status,
        "created_at": job.get("created_at"),
        "completed_at": job.get("completed_at"),
        "text": text,
        "text_length": len(text),
        "extraction": job.get("extraction"),
        "classification": job.get("classification"),
        "fields": job.get("fields", {}),
        "warnings": job.get("warnings", []),
        "artifacts": artifacts,
        "debug_urls": debug_urls,
    }


@app.get("/documents")
def list_documents(
    limit: int = Query(default=25, ge=1, le=100),
    sha256: str | None = Query(default=None, min_length=64, max_length=64),
):
    """List recent uploaded documents and their processing status."""
    return {"documents": storage.list_jobs(limit=limit, sha256=sha256)}


@app.delete("/documents/{doc_id}")
def remove_document(doc_id: str):
    """Delete a document record and all associated stored artifacts."""
    doc_id = _validated_doc_id(doc_id)
    removed = storage.delete_document(doc_id)
    if not removed:
        raise HTTPException(
            status_code=404,
            detail=f"Document '{doc_id}' not found.",
        )
    return {"status": "deleted", "doc_id": doc_id}


@app.post("/documents/cleanup")
def cleanup_documents(ttl_hours: float | None = Query(default=None, ge=0.0)):
    """Remove terminal jobs older than *ttl_hours* (or configured DOC_ANALYZER_JOB_TTL_HOURS)."""
    effective_ttl = get_job_ttl_hours() if ttl_hours is None else ttl_hours
    if effective_ttl <= 0:
        return {"deleted_count": 0, "deleted_ids": [], "ttl_hours": effective_ttl}
    result = storage.cleanup_expired_jobs(effective_ttl)
    return {**result, "ttl_hours": effective_ttl}


# ---------------------------------------------------------------------------
# PaddleOCR endpoints
# ---------------------------------------------------------------------------

def _ensure_job_ready(doc_id: str) -> dict | None:
    doc_id = _validated_doc_id(doc_id)
    job = storage.load_job(doc_id)
    if job is not None:
        if job["status"] in {"queued", "processing"}:
            raise HTTPException(
                status_code=409,
                detail=f"Document '{doc_id}' is still processing (stage={job['stage']}).",
            )
        if job["status"] == "failed":
            raise HTTPException(
                status_code=422,
                detail=job.get("error") or "Document processing failed.",
            )
    return job


def _resolve_image_path(doc_id: str, page: int = 1) -> Path | None:
    candidates = [storage.CLEANED_DIR / f"{doc_id}_page_{page}.png"]
    if page == 1:
        candidates.insert(0, storage.CLEANED_DIR / f"{doc_id}.png")

    for candidate in candidates:
        if candidate.exists():
            return candidate

    if page == 1:
        for ext in ("png", "jpg", "jpeg"):
            raw = storage.RAW_DIR / f"{doc_id}.{ext}"
            if raw.exists():
                return raw

    return None


@app.get("/ocr/paddle/{doc_id}")
def ocr_paddle(doc_id: str, page: int = Query(default=1, ge=1)):
    """Run PaddleOCR on the document image or scanned PDF page and return extracted text."""
    doc_id = _validated_doc_id(doc_id)
    _ensure_job_ready(doc_id)

    image_path = _resolve_image_path(doc_id, page=page)
    if image_path is None:
        raise HTTPException(
            status_code=404,
            detail=f"No image found for doc_id '{doc_id}' (page={page}). Upload an image or scanned PDF first.",
        )

    try:
        storage.log_step(doc_id, "paddle", "start", f"running PaddleOCR (page={page})")
        result = paddle_ocr.extract_text(str(image_path))
        storage.log_step(
            doc_id, "paddle", "success", f"text extracted ({len(result['text'])} chars)"
        )
    except Exception as exc:
        storage.log_step(doc_id, "paddle", "error", str(exc))
        raise HTTPException(status_code=500, detail=f"PaddleOCR failed: {exc}") from exc

    out_path = storage.TEXT_DIR / f"{doc_id}_paddle.txt"
    out_path.write_text(result["text"], encoding="utf-8")

    return {
        "doc_id": doc_id,
        "page": page,
        "engine": "paddle",
        "text_length": len(result["text"]),
        "block_count": result["block_count"],
        "confidence_mean": result["confidence_mean"],
        "preview": result["text"][:500],
        "text": result["text"],
    }


@app.get("/ocr/paddle_debug/{doc_id}")
def ocr_paddle_debug(doc_id: str, page: int = Query(default=1, ge=1)):
    """Compare raw vs cleaned PaddleOCR output and save debug bounding boxes."""
    doc_id = _validated_doc_id(doc_id)
    _ensure_job_ready(doc_id)

    raw_img_path = next(
        (
            storage.RAW_DIR / f"{doc_id}.{ext}"
            for ext in ("png", "jpg", "jpeg")
            if (storage.RAW_DIR / f"{doc_id}.{ext}").exists()
        ),
        None,
    )
    raw_pdf_path = storage.RAW_DIR / f"{doc_id}.pdf"

    if raw_img_path is not None:
        cleaned_path = storage.CLEANED_DIR / f"{doc_id}.png"
        if not cleaned_path.exists():
            raise HTTPException(
                status_code=404,
                detail=(
                    f"No cleaned image found for doc_id '{doc_id}'. "
                    "The preprocessing stage may not have run yet."
                ),
            )
        raw_result = paddle_ocr.extract_text(str(raw_img_path))
        cleaned_result = paddle_ocr.extract_text_with_debug(str(cleaned_path), doc_id)
        debug_url = f"/debug/{doc_id}/boxes"
    elif raw_pdf_path.exists():
        cleaned_path = storage.CLEANED_DIR / f"{doc_id}_page_{page}.png"
        if not cleaned_path.exists():
            raise HTTPException(
                status_code=404,
                detail=f"No cleaned OCR page image found for doc_id '{doc_id}' page {page}.",
            )
        raw_page_path = storage.DEBUG_DIR / f"{doc_id}_page_{page}_raw.png"
        try:
            render_pdf_page_to_file(raw_pdf_path, page, raw_page_path)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        raw_result = paddle_ocr.extract_text(str(raw_page_path))
        cleaned_result = paddle_ocr.extract_text_with_debug(
            str(cleaned_path),
            doc_id,
            debug_name=f"{doc_id}_page_{page}",
        )
        debug_url = f"/debug/{doc_id}/boxes?page={page}"
    else:
        raise HTTPException(
            status_code=404,
            detail=f"No raw document found for doc_id '{doc_id}'. Upload a document first.",
        )

    return {
        "doc_id": doc_id,
        "page": page,
        "raw_text_length": len(raw_result["text"]),
        "raw_block_count": raw_result["block_count"],
        "raw_confidence_mean": raw_result["confidence_mean"],
        "cleaned_text_length": len(cleaned_result["text"]),
        "cleaned_block_count": cleaned_result["block_count"],
        "cleaned_confidence_mean": cleaned_result["confidence_mean"],
        "raw_preview": raw_result["text"][:500],
        "cleaned_preview": cleaned_result["text"][:500],
        "debug_image_url": debug_url,
    }


@app.get("/debug/{doc_id}/boxes", include_in_schema=False)
def get_debug_boxes_image(doc_id: str, page: int | None = Query(default=None, ge=1)):
    """Serve the PaddleOCR debug bounding-box PNG for *doc_id*."""
    doc_id = _validated_doc_id(doc_id)
    candidates = []
    if page is not None:
        candidates.append(storage.DEBUG_DIR / f"{doc_id}_page_{page}_paddle_boxes.png")
    if page in (None, 1):
        candidates.append(storage.DEBUG_DIR / f"{doc_id}_paddle_boxes.png")
        if page is None:
            candidates.append(storage.DEBUG_DIR / f"{doc_id}_page_1_paddle_boxes.png")

    for box_path in candidates:
        if box_path.exists():
            return FileResponse(str(box_path), media_type="image/png")

    raise HTTPException(
        status_code=404,
        detail=f"No bounding-box image found for doc_id '{doc_id}'. Run /ocr/paddle_debug/{doc_id} first.",
    )


@app.get("/debug/{doc_id}/cleaned", include_in_schema=False)
def get_cleaned_image(doc_id: str, page: int | None = Query(default=None, ge=1)):
    """Serve the preprocessed grayscale PNG for *doc_id*."""
    doc_id = _validated_doc_id(doc_id)
    candidates = []
    if page is not None:
        candidates.append(storage.CLEANED_DIR / f"{doc_id}_page_{page}.png")
    if page in (None, 1):
        candidates.append(storage.CLEANED_DIR / f"{doc_id}.png")
        if page is None:
            candidates.append(storage.CLEANED_DIR / f"{doc_id}_page_1.png")

    for candidate in candidates:
        if candidate.exists():
            return FileResponse(str(candidate), media_type="image/png")

    raise HTTPException(
        status_code=404,
        detail=f"No cleaned image found for doc_id '{doc_id}'.",
    )


# ---------------------------------------------------------------------------
# Document classification endpoints
# ---------------------------------------------------------------------------

@app.post("/classify")
def classify_raw_text(payload: ClassifyRequest):
    """Classify arbitrary input text through the 3-layer router and extract fields."""
    classification = classify_document(payload.text)
    return {
        **classification,
        "fields": extract_fields(classification["doc_type"], payload.text),
    }


@app.get("/classify/{doc_id}")
def classify_doc(doc_id: str):
    """Return cached or freshly computed classification metadata for *doc_id*."""
    doc_id = _validated_doc_id(doc_id)
    _ensure_job_ready(doc_id)

    meta_path = storage.METADATA_DIR / f"{doc_id}.json"
    cached = storage.read_json_safe(meta_path)
    if cached is not None:
        return cached

    text_path = storage.TEXT_DIR / f"{doc_id}.txt"
    if not text_path.exists():
        raise HTTPException(
            status_code=404,
            detail=(
                f"No text found for doc_id '{doc_id}'. "
                "Upload a document and wait for processing to complete."
            ),
        )

    text = text_path.read_text(encoding="utf-8")

    try:
        classification = classify_document(text)
    except Exception:
        classification = {
            "doc_type": "UNKNOWN",
            "confidence": 0.0,
            "method": "unknown",
        }

    result = {
        "doc_id": doc_id,
        "doc_type": classification["doc_type"],
        "confidence": classification["confidence"],
        "method": classification["method"],
        "timestamp": datetime.now().isoformat(),
    }

    try:
        storage.write_json_atomic(meta_path, result)
    except Exception:
        pass

    storage.log_step(
        doc_id,
        "ROUTER",
        "success",
        f"type={result['doc_type']} confidence={result['confidence']} method={result['method']}",
    )

    return result
