"""
text_extract.py — Text extraction from PDFs and images.

•  PDF   → pdfminer.six       (embedded text)
•  Image → paddle_engine      (delegated — single authoritative OCR)

NOTE: This file does NOT initialise PaddleOCR.
      All OCR calls are routed through ocr_engines.paddle_engine
      to ensure a single model instance and consistent output.
"""

from pathlib import Path

from pdfminer.high_level import extract_text as pdfminer_extract

from processor.file_utils import TEXT_DIR, log_step


# ---------------------------------------------------------------------------
# PDF text extraction
# ---------------------------------------------------------------------------

def extract_text_from_pdf(pdf_path: str | Path, doc_id: str) -> str:
    """Extract embedded text from a PDF using pdfminer.six."""
    log_step(doc_id, "pdf_extract", "start", "extracting embedded text from PDF")
    text = pdfminer_extract(str(pdf_path))
    log_step(doc_id, "pdf_extract", "success", "text extracted from PDF")
    return text.strip()


# ---------------------------------------------------------------------------
# Image OCR — delegated to paddle_engine singleton
# ---------------------------------------------------------------------------

def extract_text_from_image(image_path: str | Path, doc_id: str) -> str:
    """
    Run OCR on the given image via the unified paddle_engine.

    Returns the extracted text string.
    Logs block_count and confidence_mean for diagnostics.
    """
    from ocr_engines.paddle_engine import extract_text

    log_step(doc_id, "ocr", "start", "running PaddleOCR on image")
    result = extract_text(str(image_path))

    log_step(
        doc_id, "ocr", "success",
        f"text extracted (blocks={result['block_count']} "
        f"conf_mean={result['confidence_mean']})",
    )
    return result["text"]


# ---------------------------------------------------------------------------
# Unified save helper
# ---------------------------------------------------------------------------

def save_extracted_text(doc_id: str, text: str) -> Path:
    """Write extracted text to storage/text/{doc_id}.txt."""
    dest = TEXT_DIR / f"{doc_id}.txt"
    dest.write_text(text, encoding="utf-8")
    return dest
