# Document Analyzer

A lightweight, robust, CPU-only document intelligence and processing pipeline built with FastAPI, OpenCV, and PaddleOCR. Designed for processing Indian identity documents, certificates, bills, and generic documents.

![License](https://img.shields.io/badge/license-MIT-blue)
![Python](https://img.shields.io/badge/python-3.10%2B-brightgreen)
![FastAPI](https://img.shields.io/badge/FastAPI-0.104.0%2B-teal)
![PaddleOCR](https://img.shields.io/badge/PaddleOCR-2.9.0%2B-orange)

## Features

- **Asynchronous Pipeline**: Upload returns instantly; preprocessing, OCR, and classification run in the background.
- **Advanced Preprocessing**: Bespoke OpenCV pipeline tailored for OCR (grayscale, bilateral denoising, soft CLAHE, unsharp mask, auto-deskew), optimized for speed and clarity.
- **Unified OCR via PaddleOCR**: Uses a single instantiated PaddleOCR engine (singleton pattern) to keep memory footprint low (~500MB) while maintaining high accuracy and confidence tracking.
- **Intelligent Document Routing**: A 3-layer classification system:
  1. **ML Fallback (TF-IDF + Logistic Regression):** Trainable custom classifier.
  2. **Semantic Embedding:** Lightweight TF-IDF cosine similarity against canonical document descriptions.
  3. **Rule-Based:** Deterministic keyword matching (AADHAAR, PAN, MARKSHEET, UTILITY_BILL, CERTIFICATE).
- **CPU-Only & Raspberry Pi Ready**: Zero torch/GPU dependencies. Built to run on edge devices and standard servers alike.

## Architecture

```text
Upload (Stage 1)  →  Preprocess (Stage 2)  →  OCR Extraction (Stage 3)  →  Classification (Stage 4)
(Returns doc_id)     (storage/cleaned/)       (storage/text/)              (storage/metadata/)
```

## Directory Structure
```
Document_Analyzer/
├── app.py                      # FastAPI application entry point
├── requirements.txt            # Project dependencies
├── classifier/                 # 3-Layer Classification Routing logic
│   ├── document_router.py      # Main router prioritizing ML → Embed → Rule
│   ├── rule_classifier.py      # Keyword matcher
│   ├── embedding_classifier.py # TF-IDF Cosine similarity
│   └── ml_classifier.py        # TF-IDF + LogisticRegression model
├── ocr_engines/                
│   └── paddle_engine.py        # Unified OCR Singleton
├── processor/                  
│   ├── file_utils.py           # Storage & logging helpers
│   ├── preprocess.py           # OpenCV processing pipeline
│   └── text_extract.py         # Text extraction orchestration
└── storage/                    # Ignored in git (Runtime data)
    ├── raw/                    # Original uploads
    ├── cleaned/                # Preprocessed grayscale images
    ├── debug/                  # Debug artifacts (Otsu generic binary, Bounding boxes)
    ├── text/                   # Extracted OCR text dumps
    ├── metadata/               # Router classification metadata (JSON)
    └── logs/                   # process.log
```

## Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/Dharanish99/Document_Analyzer.git
   cd Document_Analyzer
   ```

2. **Create a virtual environment (Recommended):**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\\Scripts\\activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

## Usage

Start the FastAPI server:
```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```

### Endpoints
The interactive Swagger UI is available at `http://localhost:8000/docs`.

- `POST /upload`: Upload a document (Image/PDF). Returns a `doc_id` instantly.
- `GET /classify/{doc_id}`: Retrieve the classification metadata (doc_type, confidence, method).
- `GET /ocr/paddle/{doc_id}`: Retrieve the extracted text and OCR metadata (block_count, confidence_mean).
- `GET /ocr/paddle_debug/{doc_id}`: Compare OCR results between the raw uploaded image and the cleaned, preprocessed image.
