# REST API Reference

Base URL (local default): `http://127.0.0.1:8000`
Interactive OpenAPI UI: `http://127.0.0.1:8000/docs`

---

## 1. Web UI & Health

### `GET /`
Serves the built-in single-page web demo interface (`src/document_analyzer/web/index.html`).

### `GET /health`
Returns server version, active runtime bounds, worker execution mode, and Layer-1 ML classifier availability.

**Response (`200 OK`):**
```json
{
  "status": "ok",
  "version": "0.2.0",
  "limits": {
    "allowed_extensions": ["jpeg", "jpg", "pdf", "png"],
    "max_upload_bytes": 15728640,
    "max_pdf_pages": 10,
    "pdf_render_dpi": 180,
    "max_image_width": 1400,
    "max_image_height": 2000,
    "max_image_pixels": 25000000,
    "min_embedded_text_chars": 20,
    "dedup_uploads": false,
    "job_ttl_hours": 0.0,
    "execution_mode": "process",
    "prewarm_ocr": false
  },
  "classifier": {
    "available": false,
    "loaded": false,
    "model_dir": "E:\\Document_Analyzer\\src\\document_analyzer\\classification\\models",
    "fallback_layers": ["embedding", "rule", "unknown"]
  }
}
```

---

## 2. Document Ingestion & Tracking

### `POST /upload`
Accepts a multipart file upload (`file`) and enqueues background preprocessing, extraction, and classification.

- **Query Parameters:**
  - `deduplicate` (`bool`, optional): When `true`, returns an existing `completed` job with matching SHA-256 instead of creating a duplicate job. Defaults to `DOC_ANALYZER_DEDUP_UPLOADS`.
- **Responses:**
  - `200 OK`: `{ "status": "received", "doc_id": "...", "message": "processing started", "deduplicated": false, "filename": "...", "size_bytes": 16111, "status_url": "/status/...", "result_url": "/result/..." }`
  - `400 Bad Request`: Unsupported extension, empty file, or invalid PNG/JPEG/PDF signature bytes.
  - `413 Payload Too Large`: Upload exceeds `DOC_ANALYZER_MAX_UPLOAD_BYTES`.

### `GET /status/{doc_id}`
Returns current job state (`queued`, `processing`, `completed`, `failed`), current stage (`upload`, `preprocess`, `extract`, `classify`, `done`, `error`), extraction summary, warnings, and errors.

- **Responses:**
  - `200 OK`: Job state JSON.
  - `400 Bad Request`: Invalid `doc_id` format.
  - `404 Not Found`: Unknown `doc_id`.

### `GET /result/{doc_id}`
Retrieves full extracted text, extraction metrics, classification metadata, extracted domain fields, warnings, and debug image URLs.

- **Responses:**
  - `200 OK` (completed):
    ```json
    {
      "doc_id": "7bc47e3c-adf2-4f43-819c-70b0b096f8e2",
      "filename": "sample_pan.png",
      "ext": "png",
      "size_bytes": 16111,
      "status": "completed",
      "created_at": "2026-12-09T16:00:24.100000",
      "completed_at": "2026-12-09T16:00:45.600000",
      "text": "INCOME TAX DEPARTMENT\nPERMANENT ACCOUNT NUMBER\nGOVT OF INDIA PAN ABCDE1234F",
      "text_length": 75,
      "extraction": {
        "method": "image_ocr",
        "text_length": 75,
        "block_count": 3,
        "confidence_mean": 0.987,
        "pages_total": 1,
        "pages_processed": 1,
        "ocr_pages": 1,
        "pages_truncated": false
      },
      "classification": {
        "doc_id": "7bc47e3c-adf2-4f43-819c-70b0b096f8e2",
        "doc_type": "PAN",
        "confidence": 0.7349,
        "method": "embedding",
        "timestamp": "2026-12-09T16:00:45.592558"
      },
      "fields": {
        "pan_number": "ABCDE1234F"
      },
      "warnings": [],
      "artifacts": {
        "has_raw": true,
        "has_cleaned": true,
        "has_text": true,
        "has_debug_binary": true,
        "has_debug_boxes": false
      },
      "debug_urls": {
        "cleaned_image": "/debug/7bc47e3c-adf2-4f43-819c-70b0b096f8e2/cleaned",
        "run_paddle_debug": "/ocr/paddle_debug/7bc47e3c-adf2-4f43-819c-70b0b096f8e2"
      }
    }
    ```
  - `202 Accepted`: Job is still `queued` or `processing`.
  - `422 Unprocessable Entity`: Job `failed`; response includes `{"doc_id", "status": "failed", "stage", "error", "warnings"}`.
  - `404 Not Found`: Unknown `doc_id`.

---

## 3. Document Listing & Lifecycle

### `GET /documents`
Lists recent jobs newest first.

- **Query Parameters:** `limit` (`1..100`, default `25`), `sha256` (optional 64-char hex filter).

### `DELETE /documents/{doc_id}`
Deletes the SQLite record and all generated files under `storage/` for `doc_id`. Returns `200` on deletion or `404` if not found.

### `POST /documents/cleanup`
Deletes expired terminal jobs (`completed`/`failed`) older than `ttl_hours` query param (or `DOC_ANALYZER_JOB_TTL_HOURS`).

---

## 4. Classification & OCR Debug Endpoints

### `POST /classify`
Classifies arbitrary text directly without uploading a file.

- **Request Body:** `{"text": "..."}`
- **Response (`200 OK`):** `{"doc_type": "...", "confidence": 0.72, "method": "embedding", "fields": {...}}`

### `GET /classify/{doc_id}`
Returns cached classification metadata for `doc_id` (`200`), `409` while still processing, `422` if failed, or `404` if missing.

### `GET /ocr/paddle/{doc_id}?page=1`
Runs PaddleOCR on the preprocessed image (or scanned PDF `page`) and returns `{"doc_id", "page", "engine": "paddle", "text_length", "block_count", "confidence_mean", "preview", "text"}`.

### `GET /ocr/paddle_debug/{doc_id}?page=1`
Compares raw vs. preprocessed OCR metrics and saves a green bounding-box overlay image under `storage/debug/`. Supports single images and scanned PDF pages (`?page=N`).

### `GET /debug/{doc_id}/cleaned` & `GET /debug/{doc_id}/boxes`
Serves preprocessed grayscale and bounding-box overlay PNG images (supports optional `?page=N` for multi-page scanned PDFs).
