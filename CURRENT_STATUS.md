# Project Status: Document Analyzer

**Date:** February 28, 2026
**Current Branch:** `dev-dharanish`

---

## 🟢 Overall Architecture
The project is a lightweight, CPU-only Document Intelligence backend built with **FastAPI**. It processes documents (images and PDFs) asynchronously through a multi-stage pipeline and provides immediate RESTful API responses.

## ✅ Completed Milestones

### 1. Robust Upload & Storage
* **Endpoint:** `POST /upload`
* **Status:** Fully functional. Generates unique `doc_id`, computes SHA-256 hashes, saves raw files safely to `storage/raw/`, and immediately hands off processing to a background thread to ensure the API never blocks.

### 2. OpenCV Preprocessing Pipeline
* **Engine:** `processor/preprocess.py`
* **Status:** Highly optimized for Indian ID cards, bills, and dirty documents.
* **Pipeline Steps:** Grayscale conversion → Bilateral Denoising → Soft CLAHE (Contrast enhancement) → Unsharp Masking → Auto-deskew/rotate → Median Blur. Outputs clean images to `storage/cleaned/`.

### 3. Unified OCR Extraction (PaddleOCR)
* **Engine:** `ocr_engines/paddle_engine.py`
* **Status:** Unified and stable.
* We removed heavy, redundant OCR engines (Tesseract, EasyOCR, DocTR) and unified around a **Singleton PaddleOCR implementation**. 
* **Key Features:** Memory efficiently capped at ~500MB, filters low-confidence detections (<60%), enforces strict visual reading-order sorting (Top-to-Bottom, Left-to-Right).

### 4. Advanced 3-Layer Document Classification
* **Engine:** `classifier/document_router.py`
* **Status:** 100% Implemented and CPU-only Pi-compatible (Zero heavy Deep Learning dependencies like PyTorch).
* **Routing Priority:**
  1. **Primary (`ml_classifier.py`):** TF-IDF + Logistic Regression. Triggers if confidence ≥ 0.6. *(Note: Requires manual training data to activate).*
  2. **Fallback (`embedding_classifier.py`):** Semantic similarity using Scikit-Learn TF-IDF Cosine Matching against canonical descriptions. Triggers if similarity ≥ 0.5.
  3. **Final Fallback (`rule_classifier.py`):** Deterministic keyword bounding for AADHAAR, PAN, MARKSHEET, UTILITY_BILL, CERTIFICATE. Triggers if confidence ≥ 0.4.
  4. **UNKNOWN:** Safe fallthrough mechanism.

### 5. API Endpoints
* `POST /upload` — Entry point for file ingestion.
* `GET /classify/{doc_id}` — Retrieves JSON metadata (type, confidence, matching method).
* `GET /ocr/paddle/{doc_id}` — Retrieves extracted OCR text, block counts, and average confidence.
* `GET /ocr/paddle_debug/{doc_id}` — Development endpoint comparing raw input vs. cleaned preprocessing results.

### 6. Version Control Cleanup
* Purged massive hidden virtual environments (`venv`) and cached dependencies from Git history.
* Set up a strict `.gitignore` to prevent confidential user data, images (`*.png`, `*.jpg`), PDFs, and local DBs from being pushed to GitHub.

---

## 🚀 Next Steps / Current Focus for `dev-dharanish` branch

1. **Train ML Classifier:** The primary `TF-IDF + Logistic Regression` classifier is fully coded but currently dormant until training vectors (`classifier/model/*.pkl`) are generated. We need to feed it labelled OCR text strings.
2. **Frontend UI Integration:** The backend API is highly robust. Next steps involve connecting a React, Streamlit, or Next.js frontend to visualize the `paddle_debug` endpoints and bounding boxes.
3. **Database Integration (Optional):** Currently, metadata is stored in flat `.json` and `.txt` files in the `storage/` directory. For production, these should map to PostgreSQL or MongoDB via SQLAlchemy/Motor.
