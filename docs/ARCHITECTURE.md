# Architecture Guide

This document describes the internal architecture, execution model, resource bounds, and classification design of **Document Analyzer**.

---

## 1. End-to-End Processing Flow

```text
Client Upload (PNG / JPG / JPEG / PDF)
  │
  ▼  POST /upload
[1. Synchronous Validation]
  ├── Extension whitelist (.png, .jpg, .jpeg, .pdf)      ──► 400 Bad Request
  ├── Bounded chunked read (DOC_ANALYZER_MAX_UPLOAD_BYTES)──► 413 Payload Too Large
  ├── Empty check & magic-byte header verification        ──► 400 Bad Request
  ├── Optional SHA-256 deduplication (?deduplicate=true)  ──► Reuse completed job
  └── Save raw file + create SQLite job (status="queued") ──► 200 OK {doc_id}
  │
  ▼  Background Dispatch (process pool or inline)
[2. Preprocessing / PDF Inspection]
  ├── Images: header pixel-limit check → proportional resize → grayscale →
  │           bilateral denoise → soft CLAHE → unsharp mask → deskew (2°–15°)
  └── PDFs:   open with pypdfium2 → bound pages to DOC_ANALYZER_MAX_PDF_PAGES
  │
  ▼
[3. Text Extraction]
  ├── Images: PaddleOCR singleton on cleaned PNG (with 90°/270° vertical fallback)
  └── PDFs:   per-page pdfminer.six embedded text → fallback to pypdfium2 render +
              OpenCV clean + PaddleOCR for pages below MIN_EMBEDDED_TEXT_CHARS
  │
  ▼
[4. Classification & Field Extraction]
  ├── Layer 1: ML (TF-IDF + LogisticRegression, threshold >= 0.6)
  ├── Layer 2: Word+Char TF-IDF cosine similarity (threshold >= 0.42)
  ├── Layer 3: Word-boundary-safe rule keywords (threshold >= 0.4)
  ├── Fallback: UNKNOWN (confidence=0.0, method="unknown")
  └── Structured field extraction + default Aadhaar/VID digit masking
  │
  ▼
SQLite `jobs.db` updated (`completed` or `failed` with explicit error)
```

---

## 2. Package Architecture

| Package | Responsibility |
| --- | --- |
| `document_analyzer.config` | `.env` auto-loading (`load_local_env`) and typed getters for all runtime bounds. |
| `document_analyzer.storage` | `validation.py` (UUID/ID path-traversal guard, magic-byte validation) and `repository.py` (WAL-mode SQLite `jobs.db`, atomic JSON metadata writes, artifact tracking, deletion, TTL cleanup, structured file logger). |
| `document_analyzer.pipeline` | `preprocess.py` (header pixel check + OpenCV pipeline), `extraction.py` (hybrid/embedded/scanned PDF + image extraction), and `worker.py` (`ProcessPoolExecutor(max_workers=1)` isolation & startup warmup). |
| `document_analyzer.ocr` | `paddle.py` (lazy singleton `PaddleOCR`, confidence >= 0.6 filter, reading-order sorting, 90°/270° orientation retry, debug bounding-box renderer). |
| `document_analyzer.classification` | `router.py`, `ml.py`, `embedding.py`, `rules.py`, and `extractor.py` for 3-layer classification and domain field extraction. |
| `document_analyzer.api` | `app.py` FastAPI lifespan, REST endpoints, and static serving of `web/index.html`. |

---

## 3. Process Isolation & Concurrency

PaddlePaddle native extensions and cold model loading acquire Python's GIL and import lock during initialization. To keep `GET /status/{doc_id}`, `GET /result/{doc_id}`, and `GET /health` responsive while OCR runs:

- **`DOC_ANALYZER_EXECUTION_MODE=process` (default):** `worker.dispatch_document()` submits jobs to a single persistent `ProcessPoolExecutor(max_workers=1)`. The child worker loads the `PaddleOCR` singleton once and shares state with the API process via WAL-mode `sqlite3` (`PRAGMA busy_timeout=15000`) and atomic file writes.
- **`DOC_ANALYZER_EXECUTION_MODE=inline`:** Executes `process_document()` inside FastAPI's background threadpool, useful for resource-constrained single-process environments and fast in-process mocked unit tests.
- **`DOC_ANALYZER_PREWARM_OCR=1`:** Triggers asynchronous PaddleOCR initialization at server startup via FastAPI `lifespan` so the first upload avoids cold-start latency.

---

## 4. Safety Bounds & Failure Guarantees

- **No silent fake `UNKNOWN` on crashes:** Unlike best-effort tombstones, any unreadable/corrupted file, encrypted PDF, or oversized image triggers a catch-all transition to `status="failed"`, `stage="error"`, and a non-empty `error` message. `GET /result/{doc_id}` and `GET /classify/{doc_id}` return HTTP `422` with the exact error reason.
- **Decompression bomb protection:** `preprocess.validate_image_dimensions()` inspects image dimensions from file headers using `PIL.Image` before allocating full BGR buffers in OpenCV, rejecting images above `DOC_ANALYZER_MAX_IMAGE_PIXELS` (25 MP default).
- **PDF page & render clamping:** `extraction.extract_text_from_pdf_detailed()` caps page iteration at `DOC_ANALYZER_MAX_PDF_PAGES`, clamps render scale so rendered pages fit within `MAX_IMAGE_WIDTH` × `MAX_IMAGE_HEIGHT` and `MAX_IMAGE_PIXELS`, and reports `pages_truncated` plus a warning banner when truncated.
- **PII masking:** `extractor.extract_fields()` masks 12-digit Aadhaar and 16-digit VID strings to `XXXX XXXX <last4>` / `XXXX XXXX XXXX <last4>` by default.
