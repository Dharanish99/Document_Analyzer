"""
extraction.py — Text extraction from PDFs (embedded + scanned OCR) and images.
"""

from pathlib import Path

import cv2
import numpy as np
from pdfminer.high_level import extract_text as pdfminer_extract

from document_analyzer.config import (
    get_max_image_height,
    get_max_image_pixels,
    get_max_image_width,
    get_max_pdf_pages,
    get_min_embedded_text_chars,
    get_pdf_render_dpi,
)
from document_analyzer.ocr import paddle as paddle_ocr
from document_analyzer.pipeline.preprocess import clean_image_array
from document_analyzer.storage import repository as storage


def _has_meaningful_text(text: str, min_chars: int) -> bool:
    compact = "".join(text.split())
    if len(compact) < min_chars:
        return False
    return any(ch.isalnum() for ch in compact)


def _render_pdf_page_to_bgr(pdf_doc, page_index: int) -> np.ndarray:
    """Render a PDF page via pypdfium2 within configured resolution bounds."""
    page = pdf_doc[page_index]
    try:
        width_pt, height_pt = page.get_size()
        if width_pt <= 0 or height_pt <= 0:
            raise ValueError(f"PDF page {page_index + 1} has invalid dimensions.")

        dpi_scale = get_pdf_render_dpi() / 72.0
        max_w = get_max_image_width()
        max_h = get_max_image_height()
        max_pixels = get_max_image_pixels()

        dim_scale = min(max_w / width_pt, max_h / height_pt)
        scale = max(0.2, min(dpi_scale, dim_scale))
        while (width_pt * scale) * (height_pt * scale) > max_pixels and scale > 0.2:
            scale *= 0.8

        bitmap = page.render(scale=scale)
        try:
            pil_img = bitmap.to_pil()
            rgb = np.asarray(pil_img.convert("RGB"))
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        finally:
            bitmap.close()
    finally:
        page.close()


def render_pdf_page_to_file(
    pdf_path: str | Path,
    page_number: int,
    output_path: str | Path,
) -> Path:
    """Render a 1-based PDF page to *output_path* as PNG for debug comparison."""
    import pypdfium2 as pdfium

    if page_number < 1:
        raise ValueError("Page number must be >= 1.")

    pdf_doc = pdfium.PdfDocument(str(pdf_path))
    try:
        total = len(pdf_doc)
        if page_number > total:
            raise ValueError(f"Page {page_number} out of range (PDF has {total} pages).")
        bgr = _render_pdf_page_to_bgr(pdf_doc, page_number - 1)
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out), bgr)
        return out
    finally:
        pdf_doc.close()


def extract_text_from_pdf_detailed(pdf_path: str | Path, doc_id: str) -> dict:
    """
    Extract text from a PDF up to DOC_ANALYZER_MAX_PDF_PAGES.

    Per page:
      1. Try embedded-text extraction via pdfminer.six.
      2. If empty/insufficient, render via pypdfium2, preprocess, and OCR via PaddleOCR.
    """
    import pypdfium2 as pdfium

    storage.ensure_storage_dirs()
    path_str = str(pdf_path)
    max_pages = get_max_pdf_pages()
    min_chars = get_min_embedded_text_chars()

    storage.log_step(doc_id, "pdf_extract", "start", "inspecting PDF pages")

    try:
        pdf_doc = pdfium.PdfDocument(path_str)
    except Exception as exc:
        raise ValueError(f"Could not open PDF (corrupted or password-protected): {exc}") from exc

    page_texts: list[str] = []
    embedded_pages = 0
    ocr_pages = 0
    total_blocks = 0
    conf_weighted_sum = 0.0
    total_pages = 0
    pages_to_process = 0

    try:
        total_pages = len(pdf_doc)
        if total_pages <= 0:
            raise ValueError("PDF contains 0 pages.")

        pages_to_process = min(total_pages, max_pages)
        if total_pages > pages_to_process:
            storage.log_step(
                doc_id,
                "pdf_extract",
                "warning",
                f"page limit applied: processing {pages_to_process} of {total_pages} pages",
            )

        for page_idx in range(pages_to_process):
            try:
                embedded = pdfminer_extract(path_str, page_numbers=[page_idx]).strip()
            except Exception as exc:
                storage.log_step(
                    doc_id,
                    "pdf_extract",
                    "warning",
                    f"pdfminer failed on page {page_idx + 1}: {exc}",
                )
                embedded = ""

            if _has_meaningful_text(embedded, min_chars):
                embedded_pages += 1
                page_texts.append(embedded)
                continue

            storage.log_step(
                doc_id,
                "pdf_ocr",
                "start",
                f"running OCR on scanned PDF page {page_idx + 1}/{pages_to_process}",
            )
            bgr = _render_pdf_page_to_bgr(pdf_doc, page_idx)
            cleaned_page_path = storage.CLEANED_DIR / f"{doc_id}_page_{page_idx + 1}.png"
            clean_image_array(bgr, cleaned_page_path, doc_id)

            ocr_result = paddle_ocr.extract_text(str(cleaned_page_path))
            ocr_pages += 1
            blocks = int(ocr_result.get("block_count", 0))
            conf = float(ocr_result.get("confidence_mean", 0.0))
            total_blocks += blocks
            conf_weighted_sum += conf * blocks

            page_text = (ocr_result.get("text") or "").strip()
            if page_text:
                page_texts.append(page_text)
    finally:
        pdf_doc.close()

    combined_text = "\n\n".join(t for t in page_texts if t).strip()

    if ocr_pages > 0 and embedded_pages > 0:
        method = "pdf_hybrid"
    elif ocr_pages > 0:
        method = "pdf_ocr"
    else:
        method = "pdf_embedded"

    confidence_mean = (
        round(conf_weighted_sum / total_blocks, 4)
        if total_blocks > 0
        else (0.0 if ocr_pages > 0 else None)
    )

    storage.log_step(
        doc_id,
        "pdf_extract",
        "success",
        f"method={method} pages={pages_to_process}/{total_pages} chars={len(combined_text)}",
    )

    return {
        "text": combined_text,
        "extraction_method": method,
        "pages_total": total_pages,
        "pages_processed": pages_to_process,
        "ocr_pages": ocr_pages,
        "pages_truncated": total_pages > pages_to_process,
        "block_count": total_blocks,
        "confidence_mean": confidence_mean,
    }


def extract_text_from_pdf(pdf_path: str | Path, doc_id: str) -> str:
    """Extract text from a PDF (embedded text with scanned-PDF OCR fallback)."""
    return extract_text_from_pdf_detailed(pdf_path, doc_id)["text"]


def extract_image_ocr_detailed(image_path: str | Path, doc_id: str) -> dict:
    """Run OCR on the given image via the unified PaddleOCR singleton."""
    storage.log_step(doc_id, "ocr", "start", "running PaddleOCR on image")
    result = paddle_ocr.extract_text(str(image_path))
    storage.log_step(
        doc_id,
        "ocr",
        "success",
        f"text extracted (blocks={result['block_count']} conf_mean={result['confidence_mean']})",
    )
    return result


def extract_text_from_image(image_path: str | Path, doc_id: str) -> str:
    """Run OCR on *image_path* and return extracted text."""
    return extract_image_ocr_detailed(image_path, doc_id)["text"]


def save_extracted_text(doc_id: str, text: str) -> Path:
    """Write extracted text to storage/text/{doc_id}.txt."""
    return storage.save_text(doc_id, text)
