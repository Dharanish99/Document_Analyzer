"""
worker.py — Isolated document processing worker (process-pool or inline).
"""

from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
import os
from pathlib import Path
import threading

from document_analyzer.classification.extractor import extract_fields
from document_analyzer.classification.router import classify_document
from document_analyzer.config import (
    IMAGE_EXTENSIONS,
    get_execution_mode,
    get_max_pdf_pages,
)
from document_analyzer.pipeline.extraction import (
    extract_image_ocr_detailed,
    extract_text_from_pdf_detailed,
    save_extracted_text,
)
from document_analyzer.pipeline.preprocess import clean_image
from document_analyzer.storage import repository as storage

_SRC_DIR = str(Path(__file__).resolve().parent.parent.parent)
_pool_lock = threading.Lock()
_executor: ProcessPoolExecutor | None = None


def _ensure_src_in_pythonpath() -> None:
    """Guarantee spawned worker subprocesses can import `document_analyzer` even without editable install."""
    existing = os.environ.get("PYTHONPATH", "")
    parts = [p for p in existing.split(os.pathsep) if p]
    if _SRC_DIR not in parts:
        os.environ["PYTHONPATH"] = os.pathsep.join([_SRC_DIR, *parts]) if parts else _SRC_DIR


def process_document(doc_id: str, ext: str, raw_path: Path | str) -> None:
    """
    Orchestrate Stage 2 (preprocess), Stage 3 (text extraction),
    and Stage 4 (classification + structured field extraction).
    """
    raw_file = Path(raw_path)
    warnings: list[str] = []
    text = ""
    extraction_info: dict = {}

    try:
        if ext in IMAGE_EXTENSIONS:
            storage.update_job(doc_id, status="processing", stage="preprocess")
            cleaned_path = clean_image(raw_file, doc_id)

            storage.update_job(doc_id, status="processing", stage="extract")
            ocr_result = extract_image_ocr_detailed(str(cleaned_path), doc_id)
            text = ocr_result["text"]
            save_extracted_text(doc_id, text)

            extraction_info = {
                "method": "image_ocr",
                "text_length": len(text),
                "block_count": ocr_result["block_count"],
                "confidence_mean": ocr_result["confidence_mean"],
                "pages_total": 1,
                "pages_processed": 1,
                "ocr_pages": 1,
                "pages_truncated": False,
            }
            if ocr_result["block_count"] == 0:
                warnings.append("No high-confidence text detected in image.")

        elif ext == "pdf":
            storage.update_job(doc_id, status="processing", stage="extract")
            pdf_result = extract_text_from_pdf_detailed(str(raw_file), doc_id)
            text = pdf_result["text"]
            save_extracted_text(doc_id, text)

            extraction_info = {
                "method": pdf_result["extraction_method"],
                "text_length": len(text),
                "block_count": pdf_result["block_count"],
                "confidence_mean": pdf_result["confidence_mean"],
                "pages_total": pdf_result["pages_total"],
                "pages_processed": pdf_result["pages_processed"],
                "ocr_pages": pdf_result["ocr_pages"],
                "pages_truncated": pdf_result["pages_truncated"],
            }
            if pdf_result["pages_truncated"]:
                warnings.append(
                    f"PDF has {pdf_result['pages_total']} pages; processed first "
                    f"{pdf_result['pages_processed']} pages (limit={get_max_pdf_pages()})."
                )
            if not text:
                warnings.append("No readable text extracted from PDF.")

        else:
            raise ValueError(f"Unsupported document extension '.{ext}'.")

        storage.update_job(doc_id, status="processing", stage="classify")
        classification = classify_document(text)
        fields = extract_fields(classification["doc_type"], text)
        meta = {
            "doc_id": doc_id,
            "doc_type": classification["doc_type"],
            "confidence": classification["confidence"],
            "method": classification["method"],
            "timestamp": datetime.now().isoformat(),
        }
        meta_path = storage.METADATA_DIR / f"{doc_id}.json"
        storage.write_json_atomic(meta_path, meta)
        storage.log_step(
            doc_id,
            "ROUTER",
            "success",
            f"type={meta['doc_type']} confidence={meta['confidence']} method={meta['method']}",
        )

        storage.update_job(
            doc_id,
            status="completed",
            stage="done",
            completed_at=datetime.now().isoformat(),
            error=None,
            warnings=warnings,
            extraction=extraction_info,
            classification=meta,
            fields=fields,
        )
        storage.log_step(doc_id, "pipeline", "success", "processing complete")

    except Exception as exc:
        error_msg = str(exc) or exc.__class__.__name__
        storage.log_step(doc_id, "pipeline", "error", error_msg)
        storage.update_job(
            doc_id,
            status="failed",
            stage="error",
            completed_at=datetime.now().isoformat(),
            error=error_msg,
            warnings=warnings,
        )


def _sync_worker_storage(storage_root_str: str) -> None:
    target = Path(storage_root_str).resolve()
    if storage.STORAGE_DIR.resolve() != target:
        storage.set_storage_root(target)


def run_document_job_in_worker(
    doc_id: str,
    ext: str,
    raw_path_str: str,
    storage_root_str: str,
    env_overrides: dict[str, str] | None = None,
) -> None:
    """Top-level picklable entrypoint executed inside the worker process."""
    if env_overrides:
        os.environ.update(env_overrides)
    _sync_worker_storage(storage_root_str)
    process_document(doc_id, ext, raw_path_str)


def prewarm_ocr(storage_root_str: str | None = None) -> bool:
    """Pre-load the PaddleOCR singleton so the first upload avoids cold start."""
    if storage_root_str:
        _sync_worker_storage(storage_root_str)
    try:
        from document_analyzer.ocr.paddle import _get_ocr

        _get_ocr()
        return True
    except Exception as exc:
        storage.log_step("--------", "PADDLE_WARMUP", "warning", f"warmup skipped: {exc}")
        return False


def _get_worker_pool() -> ProcessPoolExecutor:
    global _executor
    with _pool_lock:
        if _executor is None:
            _ensure_src_in_pythonpath()
            _executor = ProcessPoolExecutor(max_workers=1)
        return _executor


def _reset_worker_pool() -> None:
    global _executor
    with _pool_lock:
        if _executor is not None:
            try:
                _executor.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
            _executor = None


def dispatch_document(doc_id: str, ext: str, raw_path: Path | str) -> None:
    """Execute document processing in an isolated worker process or inline."""
    if get_execution_mode() == "inline":
        process_document(doc_id, ext, raw_path)
        return

    storage_root_str = str(storage.STORAGE_DIR.resolve())
    env_overrides = {
        k: v for k, v in os.environ.items() if k.startswith("DOC_ANALYZER_")
    }
    try:
        pool = _get_worker_pool()
        future = pool.submit(
            run_document_job_in_worker,
            doc_id,
            ext,
            str(raw_path),
            storage_root_str,
            env_overrides,
        )
        future.result()
    except Exception as exc:
        _reset_worker_pool()
        error_msg = f"Worker execution failed: {exc}"
        storage.log_step(doc_id, "worker", "error", error_msg)
        storage.update_job(
            doc_id,
            status="failed",
            stage="error",
            completed_at=datetime.now().isoformat(),
            error=error_msg,
        )


def trigger_prewarm() -> None:
    """Kick off non-blocking OCR warmup in the active execution mode."""
    storage_root_str = str(storage.STORAGE_DIR.resolve())
    if get_execution_mode() == "process":
        try:
            pool = _get_worker_pool()
            pool.submit(prewarm_ocr, storage_root_str)
        except Exception:
            pass
    else:
        thread = threading.Thread(target=prewarm_ocr, args=(storage_root_str,), daemon=True)
        thread.start()


def shutdown_worker_pool() -> None:
    """Gracefully shut down the isolated worker pool on server exit."""
    global _executor
    with _pool_lock:
        if _executor is not None:
            _executor.shutdown(wait=True, cancel_futures=False)
            _executor = None
