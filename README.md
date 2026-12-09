# Document Analyzer

A lightweight, CPU-only document intelligence service built with **FastAPI**, **OpenCV**, **PaddleOCR**, **pdfminer.six**, **pypdfium2**, and **scikit-learn**. Designed to ingest images and PDFs, preprocess scans, extract text (embedded and OCR), classify document types across a 3-layer fallback router, and extract structured domain fields locally without GPU dependencies.

![Python](https://img.shields.io/badge/python-3.10--3.12-brightgreen)
![FastAPI](https://img.shields.io/badge/FastAPI-0.104--0.119-teal)
![PaddleOCR](https://img.shields.io/badge/PaddleOCR-2.9.1-orange)
![Tests](https://img.shields.io/badge/tests-pytest-blue)

## Key Capabilities

- **Validated Ingestion & Bounded Processing**: Validates extensions (`.png`, `.jpg`, `.jpeg`, `.pdf`), non-empty payloads, file-signature magic bytes, streaming upload size limits, decoded image pixel limits, proportional width/height downscaling, and PDF page caps.
- **Isolated Worker & SQLite Job Store**: Persists job states (`queued` → `processing` → `completed` / `failed`), extraction metadata, and SHA-256 hashes in WAL-mode `sqlite3` (`storage/jobs.db`). Executes OCR in an isolated single-worker subprocess (`DOC_ANALYZER_EXECUTION_MODE=process`) so status polling stays responsive.
- **Deduplication & Retention Controls**: Supports optional SHA-256 upload deduplication (`?deduplicate=true`), single-document deletion (`DELETE /documents/{doc_id}`), and TTL-based terminal job cleanup (`POST /documents/cleanup`).
- **Dual PDF & Image Pipeline**:
  - **Images**: OpenCV grayscale conversion, bilateral denoising, soft CLAHE, unsharp masking, skew correction, and automatic 90°/270° rotation fallback in PaddleOCR when detected text boxes are vertical or missing.
  - **PDFs**: Extracts embedded text per page via `pdfminer.six` and falls back to `pypdfium2` page rendering + OpenCV preprocessing + PaddleOCR for scanned or hybrid pages, with per-page visual debug support.
- **3-Layer Classification + Structured Field Extraction**:
  1. **Layer 1 — ML (`ml.py`)**: Optional TF-IDF + Logistic Regression (`src/document_analyzer/classification/models/*.pkl`), trainable via `scripts/train_classifier.py`.
  2. **Layer 2 — Semantic Similarity (`embedding.py`)**: Word + character-wb TF-IDF `FeatureUnion` cosine similarity against canonical descriptions (`>= 0.42`).
  3. **Layer 3 — Rules (`rules.py`)**: Word-boundary-safe keyword matching (`>= 0.4`) for `AADHAAR`, `PAN`, `MARKSHEET`, `UTILITY_BILL`, and `CERTIFICATE`.
  4. **Safe Fallthrough & Field Extraction (`extractor.py`)**: Falls through to `UNKNOWN` when unrecognized and extracts domain fields (masking 12-digit Aadhaar and 16-digit VID identifiers as `XXXX XXXX <last4>` by default).
- **Built-in Web Demo UI**: Self-contained browser dashboard served at `/` for uploads, SHA-256 deduplication toggle, live status polling, extracted text and structured fields, per-page bounding-box inspection, and document deletion.

---

## Project Layout

```text
Document_Analyzer/
├── .github/workflows/
│   └── ci.yml                          # GitHub Actions CI test pipeline (Python 3.12)
├── docs/
│   ├── API.md                          # Complete REST API specification & examples
│   └── ARCHITECTURE.md                 # System design, bounds, worker & classifier internals
├── scripts/
│   └── train_classifier.py             # CLI trainer & evaluator for Layer-1 ML classifier
├── src/
│   └── document_analyzer/
│       ├── __init__.py
│       ├── config.py                   # .env loader & env-overridable runtime bounds
│       ├── api/
│       │   ├── __init__.py
│       │   └── app.py                  # FastAPI routes, validation & lifecycle management
│       ├── classification/
│       │   ├── __init__.py
│       │   ├── embedding.py            # Layer 2: word + char TF-IDF cosine similarity
│       │   ├── extractor.py            # Per-type structured field extraction & masking
│       │   ├── ml.py                   # Layer 1: optional TF-IDF + LogisticRegression
│       │   ├── router.py               # 3-layer priority router + UNKNOWN fallthrough
│       │   ├── rules.py                # Layer 3: word-boundary-safe keyword matching
│       │   └── models/.gitkeep         # Optional trained .pkl artifacts (gitignored)
│       ├── ocr/
│       │   ├── __init__.py
│       │   └── paddle.py               # CPU PaddleOCR singleton + 90°/270° fallback
│       ├── pipeline/
│       │   ├── __init__.py
│       │   ├── extraction.py           # Image OCR & embedded/scanned/hybrid PDF extraction
│       │   ├── preprocess.py           # OpenCV cleaning & pixel/dimension bounds
│       │   └── worker.py               # Process-pool / inline background job runner
│       ├── storage/
│       │   ├── __init__.py
│       │   ├── repository.py           # SQLite WAL job store, file I/O & structured logging
│       │   └── validation.py           # Document ID & magic-byte payload validators
│       └── web/
│           └── index.html              # Local web demo interface served at GET /
├── tests/
│   ├── conftest.py                     # Isolated tmp_path storage & synthetic fixture generators
│   ├── test_api_pipeline.py            # End-to-end API, worker-mode, dedup & error tests
│   ├── test_classification.py          # Classifier layers, field extraction & CLI tests
│   ├── test_ocr_and_pdf.py             # Bounds, 90° rotation fallback & hybrid PDF tests
│   └── test_ocr_smoke.py               # Real CPU PaddleOCR smoke test
├── .dockerignore
├── .env.example                        # Environment configuration template
├── .gitignore
├── app.py                              # ASGI entrypoint shim (`uvicorn app:app`)
├── Dockerfile                          # CPU-only Python 3.12 container image
├── pyproject.toml                      # Package metadata & pytest configuration
├── README.md
└── requirements.txt                    # Tested Python 3.10–3.12 dependency pins
```

---

## Installation & Setup

> **Python Compatibility:** `paddlepaddle==2.6.2` publishes prebuilt wheels for **Python 3.10, 3.11, and 3.12** (Python 3.13+ is not supported). `requirements.txt` pins `setuptools<81`, `numpy<2`, `scipy<1.16`, and `opencv*<4.11` so PaddleOCR `2.9.1` resolves reproducibly in a clean virtual environment.

### 1. Local Virtual Environment (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install --no-deps -e .
copy .env.example .env
```

### 2. Local Virtual Environment (Linux / macOS)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install --no-deps -e .
cp .env.example .env
```

### 3. Docker (CPU)

```bash
docker build -t document-analyzer .
docker run --rm -p 8000:8000 --env-file .env.example document-analyzer
```

> **First OCR Run Note:** PaddleOCR automatically downloads its English PP-OCR detection/recognition/angle models (~15 MB) into `~/.paddleocr` on first inference. `src/document_analyzer/classification/models/` ships without `.pkl` files, so classification runs on the `embedding` and `rule` layers until custom ML weights are trained.

---

## Configuration

Copy [.env.example](file:///E:/Document_Analyzer/.env.example) to `.env` (gitignored) to customize runtime settings. The application automatically loads `<repo_root>/.env` on startup without overriding exported shell variables.

| Variable | Default | Description |
| --- | --- | --- |
| `DOC_ANALYZER_STORAGE_DIR` | `storage` | Runtime directory for uploads, SQLite `jobs.db`, and logs |
| `DOC_ANALYZER_EXECUTION_MODE` | `process` | `process` (isolated OCR worker subprocess) or `inline` |
| `DOC_ANALYZER_PREWARM_OCR` | `0` | Set `1` to pre-load PaddleOCR asynchronously on server startup |
| `DOC_ANALYZER_DEDUP_UPLOADS` | `0` | Set `1` to deduplicate identical SHA-256 uploads by default |
| `DOC_ANALYZER_JOB_TTL_HOURS` | `0` | Hours before terminal jobs expire on cleanup (`0` disables) |
| `DOC_ANALYZER_MAX_UPLOAD_BYTES` | `15728640` | Max upload size in bytes (15 MB; returns `413` if exceeded) |
| `DOC_ANALYZER_MAX_PDF_PAGES` | `10` | Max pages extracted or OCR'd per PDF |
| `DOC_ANALYZER_PDF_RENDER_DPI` | `180` | Render DPI for scanned PDF pages |
| `DOC_ANALYZER_MAX_IMAGE_WIDTH` | `1400` | Max preprocessed image width in pixels (downscales only) |
| `DOC_ANALYZER_MAX_IMAGE_HEIGHT` | `2000` | Max preprocessed image height in pixels (downscales only) |
| `DOC_ANALYZER_MAX_IMAGE_PIXELS` | `25000000` | Max raw image pixel count (25 MP) before rejection |
| `DOC_ANALYZER_MIN_EMBEDDED_TEXT_CHARS` | `20` | Minimum alphanumeric chars on a PDF page before OCR fallback |

---

## Training the Layer-1 ML Classifier (Optional)

Train `vectorizer.pkl` and `classifier.pkl` from labeled OCR samples (JSON array or JSONL of `{"text": "...", "label": "..."}`) or synthetic bootstrap data:

```powershell
# Train from labeled JSON/JSONL data
python scripts/train_classifier.py --input path/to/labeled_ocr.json

# Or bootstrap locally using built-in synthetic noisy OCR samples
python scripts/train_classifier.py --bootstrap-synthetic
```

---

## Running the Demo & API

Start the FastAPI server (using either the root `app:app` shim or package path):

```powershell
uvicorn app:app --host 127.0.0.1 --port 8000
```

- **Local Web Demo UI**: `http://127.0.0.1:8000/`
- **Interactive OpenAPI / Swagger Docs**: `http://127.0.0.1:8000/docs`
- **Health & Limits JSON**: `http://127.0.0.1:8000/health`

### Quick CLI Demo (PowerShell)

```powershell
# 1. Generate a synthetic PAN PNG locally (ignored by Git) and upload it
python -c "from PIL import Image, ImageDraw; img = Image.new('RGB', (900, 300), 'white'); d = ImageDraw.Draw(img); d.text((40, 40), 'INCOME TAX DEPARTMENT\nPERMANENT ACCOUNT NUMBER\nGOVT OF INDIA PAN ABCDE1234F', fill='black'); img.save('sample_pan.png')"
$up = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/upload -Form @{ file = Get-Item .\sample_pan.png }
$docId = $up.doc_id

# 2. Poll processing status and fetch extracted text, classification, and fields
Invoke-RestMethod http://127.0.0.1:8000/status/$docId
Invoke-RestMethod http://127.0.0.1:8000/result/$docId
Invoke-RestMethod http://127.0.0.1:8000/classify/$docId

# 3. Verify invalid upload rejection (HTTP 400)
"bad" | Set-Content .\invalid.txt
curl.exe -i -F "file=@invalid.txt" http://127.0.0.1:8000/upload
```

---

## Testing

All automated tests generate synthetic PNG/PDF fixtures dynamically in isolated temporary directories so no generated media or database artifacts pollute `storage/` or Git.

```powershell
# Fast unit, API, worker-mode, and classification suite (mocked OCR)
pytest -m "not ocr_smoke" -v

# Real CPU PaddleOCR smoke test (synthetic PNG + scanned PDF + UNKNOWN fallback)
pytest -m ocr_smoke -v

# Complete test suite
pytest -v
```

---

## Documentation

- [Architecture Guide](docs/ARCHITECTURE.md) — Pipeline stages, process isolation, SQLite WAL persistence, safety bounds, and 3-layer classification design.
- [API Reference](docs/API.md) — Endpoint specifications, request/response schemas, status codes, and curl/PowerShell usage.
