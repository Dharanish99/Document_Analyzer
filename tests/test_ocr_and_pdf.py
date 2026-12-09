"""
Unit tests for image dimension bounds, OpenCV preprocessing, 90° orientation recovery,
and PDF extraction (embedded, scanned OCR, hybrid, and page bounds).
"""

import cv2
import numpy as np
import pytest

from document_analyzer.ocr import paddle as paddle_ocr
from document_analyzer.pipeline import extraction, preprocess
from tests.conftest import (
    make_synthetic_png,
    make_synthetic_scanned_pdf,
    make_synthetic_text_pdf,
)


def test_preprocess_bounds_wide_and_tall_images(tmp_path):
    wide_path = tmp_path / "wide.png"
    wide_img = np.full((800, 2800, 3), 255, dtype=np.uint8)
    cv2.imwrite(str(wide_path), wide_img)
    out_wide = preprocess.clean_image(wide_path, "doc_wide")
    cleaned_wide = cv2.imread(str(out_wide), cv2.IMREAD_GRAYSCALE)
    assert cleaned_wide.shape[1] <= 1400
    assert cleaned_wide.shape[0] <= 2000

    tall_path = tmp_path / "tall.png"
    tall_img = np.full((4000, 900, 3), 255, dtype=np.uint8)
    cv2.imwrite(str(tall_path), tall_img)
    out_tall = preprocess.clean_image(tall_path, "doc_tall")
    cleaned_tall = cv2.imread(str(out_tall), cv2.IMREAD_GRAYSCALE)
    assert cleaned_tall.shape[0] <= 2000
    assert cleaned_tall.shape[1] <= 1400


def test_preprocess_rejects_excessive_pixel_count(tmp_path, monkeypatch):
    monkeypatch.setenv("DOC_ANALYZER_MAX_IMAGE_PIXELS", "50000")
    big_path = tmp_path / "big.png"
    big_path.write_bytes(make_synthetic_png(["TOO LARGE"], size=(300, 300)))

    with pytest.raises(ValueError, match="pixel"):
        preprocess.clean_image(big_path, "doc_big")


def test_embedded_text_pdf_skips_ocr(tmp_path, monkeypatch):
    def fail_if_called(_path):
        raise AssertionError("OCR should not run on embedded-text PDFs")

    monkeypatch.setattr(paddle_ocr, "extract_text", fail_if_called)

    pdf_path = tmp_path / "embedded.pdf"
    pdf_path.write_bytes(
        make_synthetic_text_pdf([
            ["INCOME TAX DEPARTMENT", "PERMANENT ACCOUNT NUMBER PAN GOVT OF INDIA"],
        ])
    )

    result = extraction.extract_text_from_pdf_detailed(pdf_path, "pdf_emb")
    assert result["extraction_method"] == "pdf_embedded"
    assert result["pages_total"] == 1
    assert result["pages_processed"] == 1
    assert result["ocr_pages"] == 0
    assert "INCOME TAX DEPARTMENT" in result["text"]


def test_scanned_pdf_triggers_ocr_and_respects_page_limit(tmp_path, monkeypatch):
    ocr_calls: list[str] = []

    def fake_ocr(image_path: str) -> dict:
        ocr_calls.append(image_path)
        page_num = len(ocr_calls)
        return {
            "text": f"AADHAAR UIDAI PAGE {page_num} GOVERNMENT OF INDIA",
            "block_count": 2,
            "confidence_mean": 0.91,
        }

    monkeypatch.setattr(paddle_ocr, "extract_text", fake_ocr)
    monkeypatch.setenv("DOC_ANALYZER_MAX_PDF_PAGES", "2")

    pdf_path = tmp_path / "scanned_4pages.pdf"
    pdf_path.write_bytes(
        make_synthetic_scanned_pdf([
            ["Page 1 AADHAAR"],
            ["Page 2 UIDAI"],
            ["Page 3 SHOULD NOT BE PROCESSED"],
            ["Page 4 SHOULD NOT BE PROCESSED"],
        ])
    )

    result = extraction.extract_text_from_pdf_detailed(pdf_path, "pdf_scan")
    assert result["extraction_method"] == "pdf_ocr"
    assert result["pages_total"] == 4
    assert result["pages_processed"] == 2
    assert result["ocr_pages"] == 2
    assert result["pages_truncated"] is True
    assert len(ocr_calls) == 2
    assert result["block_count"] == 4
    assert result["confidence_mean"] == 0.91
    assert "PAGE 1" in result["text"]
    assert "PAGE 2" in result["text"]
    assert "PAGE 3" not in result["text"]


def test_hybrid_pdf_combines_embedded_and_scanned_pages(tmp_path, monkeypatch):
    import pypdfium2 as pdfium

    text_pdf = make_synthetic_text_pdf([
        ["STATEMENT OF MARKS ROLL NUMBER EXAMINATION RESULT GRADE SUBJECT"],
    ])
    scanned_pdf = make_synthetic_scanned_pdf([["Scanned attachment page"]])

    doc_out = pdfium.PdfDocument.new()
    doc_a = pdfium.PdfDocument(text_pdf)
    doc_b = pdfium.PdfDocument(scanned_pdf)
    try:
        doc_out.import_pages(doc_a)
        doc_out.import_pages(doc_b)
        hybrid_path = tmp_path / "hybrid.pdf"
        doc_out.save(str(hybrid_path))
    finally:
        doc_a.close()
        doc_b.close()
        doc_out.close()

    monkeypatch.setattr(
        paddle_ocr,
        "extract_text",
        lambda _p: {"text": "MARKS OBTAINED SEMESTER", "block_count": 1, "confidence_mean": 0.95},
    )

    result = extraction.extract_text_from_pdf_detailed(hybrid_path, "pdf_hybrid")
    assert result["extraction_method"] == "pdf_hybrid"
    assert result["pages_total"] == 2
    assert result["pages_processed"] == 2
    assert result["ocr_pages"] == 1
    assert "STATEMENT OF MARKS" in result["text"]
    assert "MARKS OBTAINED SEMESTER" in result["text"]


def test_paddle_engine_90deg_rotation_fallback(tmp_path, monkeypatch):
    img_path = tmp_path / "rotated.png"
    arr = np.full((120, 400, 3), 255, dtype=np.uint8)
    arr[40:80, 40:360] = 0
    cv2.imwrite(str(img_path), arr)

    class FakeOCR:
        def ocr(self, img_or_path, cls=True):
            if isinstance(img_or_path, str):
                return [[[[[10, 10], [25, 10], [25, 90], [10, 90]], ("|", 0.70)]]]
            h, w = img_or_path.shape[:2]
            if h == 400 and w == 120:
                return [[
                    [[[10, 20], [100, 20], [100, 40], [10, 40]], ("GOVERNMENT OF INDIA", 0.96)],
                    [[[10, 50], [110, 50], [110, 70], [10, 70]], ("AADHAAR CARD", 0.94)],
                ]]
            return [[]]

    monkeypatch.setattr(paddle_ocr, "_get_ocr", lambda: FakeOCR())

    result = paddle_ocr.extract_text(str(img_path))
    assert result["block_count"] == 2
    assert "GOVERNMENT OF INDIA" in result["text"]
    assert "AADHAAR CARD" in result["text"]
