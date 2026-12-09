# Document Analyzer

Document Analyzer is a local FastAPI prototype for extracting text from document uploads and classifying documents. Its implementation lives on [`dev-dharanish`](https://github.com/Dharanish99/Document_Analyzer/tree/dev-dharanish).

The default `main` branch retains an earlier lead-discovery snapshot. Start from `dev-dharanish` to run Document Analyzer.

## How it works

- `POST /upload` accepts JPEG and PNG images and PDFs. It returns a document ID and starts in-process background processing.
- Images go through OpenCV preprocessing and PaddleOCR. PDFs use pdfminer.six to extract embedded text.
- The classifier tries an ML model, then similarity scoring, then keyword rules. It can return `UNKNOWN`.
- `GET /classify/{doc_id}` returns the available classification. The prototype writes uploads, extracted text and metadata to local storage.

## Run locally

Use a Python installation with a compatible PaddlePaddle build. Check out the Document Analyzer branch and create a virtual environment before installing dependencies.

```bash
git clone --branch dev-dharanish https://github.com/Dharanish99/Document_Analyzer.git
cd Document_Analyzer
python -m pip install -r requirements.txt
python -m uvicorn app:app --reload
```

Open the interactive API reference at http://127.0.0.1:8000/docs. Try a synthetic image or a small PDF with selectable text.

## Project status

The current implementation is under development. It does not provide an image-OCR fallback for scanned PDFs. Use synthetic examples when testing it locally.

[Project status](docs/PROJECT_STATUS.md) · [API implementation](https://github.com/Dharanish99/Document_Analyzer/blob/73c0a8a2bb1a329cfdbb525fcee374475e52e4f2/app.py) · [Dependencies](https://github.com/Dharanish99/Document_Analyzer/blob/73c0a8a2bb1a329cfdbb525fcee374475e52e4f2/requirements.txt)
