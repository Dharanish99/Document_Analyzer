"""
Real CPU PaddleOCR smoke tests (no OCR mocking).
"""

import pytest
from fastapi.testclient import TestClient

from document_analyzer.api.app import app
from tests.conftest import make_synthetic_png, make_synthetic_scanned_pdf


@pytest.mark.ocr_smoke
def test_real_cpu_paddleocr_smoke():
    aadhaar_png = make_synthetic_png([
        "GOVERNMENT OF INDIA",
        "UNIQUE IDENTIFICATION AUTHORITY",
        "AADHAAR ENROLMENT NO 1234 5678 9012",
    ])
    pan_scanned_pdf = make_synthetic_scanned_pdf([
        [
            "INCOME TAX DEPARTMENT",
            "PERMANENT ACCOUNT NUMBER",
            "GOVT OF INDIA PAN ABCDE1234F",
        ]
    ])
    unknown_png = make_synthetic_png([
        "WEEKEND GROCERY SHOPPING LIST",
        "APPLES BANANAS BREAD COFFEE",
    ])

    with TestClient(app) as client:
        r1 = client.post("/upload", files={"file": ("aadhaar.png", aadhaar_png, "image/png")})
        assert r1.status_code == 200
        id1 = r1.json()["doc_id"]
        res1 = client.get(f"/result/{id1}")
        assert res1.status_code == 200
        body1 = res1.json()
        assert body1["status"] == "completed"
        assert body1["extraction"]["block_count"] >= 1
        assert "AADHAAR" in body1["text"].upper()
        assert body1["classification"]["doc_type"] == "AADHAAR"
        assert body1["fields"]["aadhaar_number_masked"] == "XXXX XXXX 9012"

        r2 = client.post(
            "/upload", files={"file": ("pan_scanned.pdf", pan_scanned_pdf, "application/pdf")}
        )
        assert r2.status_code == 200
        id2 = r2.json()["doc_id"]
        res2 = client.get(f"/result/{id2}")
        assert res2.status_code == 200
        body2 = res2.json()
        assert body2["status"] == "completed"
        assert body2["extraction"]["method"] == "pdf_ocr"
        assert body2["extraction"]["ocr_pages"] == 1
        assert body2["classification"]["doc_type"] == "PAN"
        assert body2["fields"]["pan_number"] == "ABCDE1234F"

        r3 = client.post("/upload", files={"file": ("grocery.png", unknown_png, "image/png")})
        assert r3.status_code == 200
        id3 = r3.json()["doc_id"]
        res3 = client.get(f"/result/{id3}")
        assert res3.status_code == 200
        body3 = res3.json()
        assert body3["status"] == "completed"
        assert body3["extraction"]["block_count"] >= 1
        assert body3["classification"]["doc_type"] == "UNKNOWN"
        assert body3["fields"] == {}
