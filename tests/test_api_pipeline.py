"""
Fast end-to-end API, worker-mode, SQLite lifecycle, and error-handling tests.
"""

from fastapi.testclient import TestClient

from document_analyzer.api.app import app
from document_analyzer.ocr import paddle as paddle_ocr
from document_analyzer.storage import repository as storage
from tests.conftest import (
    make_synthetic_png,
    make_synthetic_scanned_pdf,
    make_synthetic_text_pdf,
)


def test_demo_ui_and_health_endpoints():
    with TestClient(app) as client:
        r_ui = client.get("/")
        assert r_ui.status_code == 200
        assert "text/html" in r_ui.headers["content-type"]
        assert "Document Analyzer" in r_ui.text

        r_health = client.get("/health")
        assert r_health.status_code == 200
        body = r_health.json()
        assert body["status"] == "ok"
        assert "max_upload_bytes" in body["limits"]
        assert "max_pdf_pages" in body["limits"]
        assert "fallback_layers" in body["classifier"]


def test_direct_classify_endpoint_and_unknown_fallback():
    with TestClient(app) as client:
        r_known = client.post(
            "/classify",
            json={"text": "Electricity Consumer Number Bill Amount Due Date Meter Reading"},
        )
        assert r_known.status_code == 200
        assert r_known.json()["doc_type"] == "UTILITY_BILL"

        r_unknown = client.post("/classify", json={"text": "Random weekend grocery list"})
        assert r_unknown.status_code == 200
        assert r_unknown.json() == {
            "doc_type": "UNKNOWN",
            "confidence": 0.0,
            "method": "unknown",
            "fields": {},
        }


def test_png_upload_to_result_and_legacy_endpoints(monkeypatch):
    def fake_extract(_image_path: str) -> dict:
        return {
            "text": "GOVERNMENT OF INDIA\nUNIQUE IDENTIFICATION AUTHORITY\nAADHAAR ENROLMENT NO 1234 5678 9012",
            "block_count": 3,
            "confidence_mean": 0.96,
        }

    def fake_debug(image_path: str, doc_id: str, debug_name: str | None = None) -> dict:
        storage.DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        target = debug_name or doc_id
        (storage.DEBUG_DIR / f"{target}_paddle_boxes.png").write_bytes(
            make_synthetic_png(["BOX"])
        )
        return fake_extract(image_path)

    monkeypatch.setattr(paddle_ocr, "extract_text", fake_extract)
    monkeypatch.setattr(paddle_ocr, "extract_text_with_debug", fake_debug)

    png_bytes = make_synthetic_png([
        "GOVERNMENT OF INDIA",
        "UNIQUE IDENTIFICATION AUTHORITY",
        "AADHAAR ENROLMENT NO 1234 5678 9012",
    ])

    with TestClient(app) as client:
        r_up = client.post("/upload", files={"file": ("aadhaar.png", png_bytes, "image/png")})
        assert r_up.status_code == 200
        up_json = r_up.json()
        assert up_json["status"] == "received"
        doc_id = up_json["doc_id"]

        r_status = client.get(f"/status/{doc_id}")
        assert r_status.status_code == 200
        status_json = r_status.json()
        assert status_json["status"] == "completed"
        assert status_json["classification"]["doc_type"] == "AADHAAR"

        r_result = client.get(f"/result/{doc_id}")
        assert r_result.status_code == 200
        res_json = r_result.json()
        assert "UNIQUE IDENTIFICATION AUTHORITY" in res_json["text"]
        assert res_json["extraction"]["method"] == "image_ocr"
        assert res_json["extraction"]["block_count"] == 3
        assert res_json["classification"]["doc_type"] == "AADHAAR"
        assert res_json["fields"]["aadhaar_number_masked"] == "XXXX XXXX 9012"

        r_cls = client.get(f"/classify/{doc_id}")
        assert r_cls.status_code == 200
        assert r_cls.json()["doc_type"] == "AADHAAR"

        r_ocr = client.get(f"/ocr/paddle/{doc_id}")
        assert r_ocr.status_code == 200
        assert r_ocr.json()["engine"] == "paddle"
        assert r_ocr.json()["block_count"] == 3

        r_dbg = client.get(f"/ocr/paddle_debug/{doc_id}")
        assert r_dbg.status_code == 200
        assert r_dbg.json()["cleaned_block_count"] == 3

        assert client.get(f"/debug/{doc_id}/boxes").status_code == 200
        assert client.get(f"/debug/{doc_id}/cleaned").status_code == 200

        r_docs = client.get("/documents")
        assert r_docs.status_code == 200
        assert any(d["doc_id"] == doc_id for d in r_docs.json()["documents"])


def test_text_pdf_and_scanned_pdf_end_to_end(monkeypatch):
    text_pdf = make_synthetic_text_pdf([
        ["INCOME TAX DEPARTMENT", "PERMANENT ACCOUNT NUMBER PAN GOVT OF INDIA"],
    ])
    scanned_pdf = make_synthetic_scanned_pdf([
        ["CERTIFICATE", "ISSUED BY INSTITUTION", "AWARDED FOR COMPLETION"],
        ["PAGE TWO"],
        ["PAGE THREE"],
    ])

    monkeypatch.setattr(
        paddle_ocr,
        "extract_text",
        lambda _p: {
            "text": "CERTIFICATE\nISSUED BY INSTITUTION\nAWARDED FOR COMPLETION",
            "block_count": 3,
            "confidence_mean": 0.94,
        },
    )
    monkeypatch.setenv("DOC_ANALYZER_MAX_PDF_PAGES", "2")

    with TestClient(app) as client:
        r1 = client.post("/upload", files={"file": ("pan.pdf", text_pdf, "application/pdf")})
        assert r1.status_code == 200
        doc1 = r1.json()["doc_id"]
        res1 = client.get(f"/result/{doc1}").json()
        assert res1["extraction"]["method"] == "pdf_embedded"
        assert res1["classification"]["doc_type"] == "PAN"
        assert "PERMANENT ACCOUNT NUMBER" in res1["text"]

        r2 = client.post("/upload", files={"file": ("cert.pdf", scanned_pdf, "application/pdf")})
        assert r2.status_code == 200
        doc2 = r2.json()["doc_id"]
        res2 = client.get(f"/result/{doc2}").json()
        assert res2["extraction"]["method"] == "pdf_ocr"
        assert res2["extraction"]["pages_total"] == 3
        assert res2["extraction"]["pages_processed"] == 2
        assert res2["extraction"]["pages_truncated"] is True
        assert res2["warnings"]
        assert res2["classification"]["doc_type"] == "CERTIFICATE"


def test_invalid_uploads_and_processing_failures(monkeypatch):
    monkeypatch.setenv("DOC_ANALYZER_MAX_UPLOAD_BYTES", "1024")
    monkeypatch.setenv("DOC_ANALYZER_MAX_IMAGE_PIXELS", "50000")

    with TestClient(app) as client:
        assert client.post("/upload", files={"file": ("notes.txt", b"hello", "text/plain")}).status_code == 400
        assert client.post("/upload", files={"file": ("empty.png", b"", "image/png")}).status_code == 400
        assert client.post("/upload", files={"file": ("fake.png", b"not png", "image/png")}).status_code == 400
        assert client.post("/upload", files={"file": ("fake.pdf", b"not pdf", "application/pdf")}).status_code == 400

        oversized = b"\x89PNG\r\n\x1a\n" + (b"0" * 1500)
        assert client.post("/upload", files={"file": ("huge.png", oversized, "image/png")}).status_code == 413

        monkeypatch.setenv("DOC_ANALYZER_MAX_UPLOAD_BYTES", "1048576")
        corrupt_png = b"\x89PNG\r\n\x1a\n" + b"corrupted-payload"
        r_corrupt = client.post("/upload", files={"file": ("broken.png", corrupt_png, "image/png")})
        assert r_corrupt.status_code == 200
        broken_id = r_corrupt.json()["doc_id"]
        assert client.get(f"/status/{broken_id}").json()["status"] == "failed"
        assert client.get(f"/result/{broken_id}").status_code == 422
        assert client.get(f"/classify/{broken_id}").status_code == 422

        corrupt_pdf = b"%PDF-1.4\ncorrupted-pdf-body"
        r_bad_pdf = client.post("/upload", files={"file": ("bad.pdf", corrupt_pdf, "application/pdf")})
        assert r_bad_pdf.status_code == 200
        bad_pdf_id = r_bad_pdf.json()["doc_id"]
        assert client.get(f"/status/{bad_pdf_id}").json()["status"] == "failed"
        assert client.get(f"/result/{bad_pdf_id}").status_code == 422

        big_dim_png = make_synthetic_png(["LARGE"], size=(300, 300))
        r_dim = client.post("/upload", files={"file": ("large.png", big_dim_png, "image/png")})
        assert r_dim.status_code == 200
        dim_id = r_dim.json()["doc_id"]
        assert client.get(f"/status/{dim_id}").json()["status"] == "failed"
        assert "pixel" in client.get(f"/result/{dim_id}").json()["error"].lower()

        assert client.get("/status/nonexistent").status_code == 404
        assert client.get("/result/nonexistent").status_code == 404
        assert client.get("/classify/nonexistent").status_code == 404
        assert client.get("/status/bad..id").status_code == 400


def test_in_progress_status_returns_202_and_409():
    doc_id = "pending-doc-123"
    storage.create_job(doc_id, "sample.png", "png", 100, "abc")
    storage.update_job(doc_id, status="processing", stage="extract")

    with TestClient(app) as client:
        assert client.get(f"/status/{doc_id}").json()["status"] == "processing"
        assert client.get(f"/result/{doc_id}").status_code == 202
        assert client.get(f"/classify/{doc_id}").status_code == 409


def test_dedup_delete_and_ttl_cleanup(monkeypatch):
    calls = {"count": 0}

    def fake_extract(_path: str) -> dict:
        calls["count"] += 1
        return {
            "text": "INCOME TAX DEPARTMENT\nPERMANENT ACCOUNT NUMBER PAN ABCDE1234F",
            "block_count": 2,
            "confidence_mean": 0.95,
        }

    monkeypatch.setattr(paddle_ocr, "extract_text", fake_extract)
    pan_png = make_synthetic_png(["INCOME TAX DEPARTMENT", "PAN ABCDE1234F"])

    with TestClient(app) as client:
        r1 = client.post("/upload?deduplicate=true", files={"file": ("pan.png", pan_png, "image/png")})
        assert r1.status_code == 200
        doc1 = r1.json()["doc_id"]
        assert r1.json()["deduplicated"] is False
        assert calls["count"] == 1

        r2 = client.post("/upload?deduplicate=true", files={"file": ("pan_copy.png", pan_png, "image/png")})
        assert r2.status_code == 200
        assert r2.json()["doc_id"] == doc1
        assert r2.json()["deduplicated"] is True
        assert calls["count"] == 1

        res = client.get(f"/result/{doc1}").json()
        assert res["fields"]["pan_number"] == "ABCDE1234F"

        r_del = client.delete(f"/documents/{doc1}")
        assert r_del.status_code == 200
        assert client.get(f"/status/{doc1}").status_code == 404
        assert client.delete(f"/documents/{doc1}").status_code == 404

        old_id = "expired-doc-001"
        storage.create_job(old_id, "old.png", "png", 10, "0" * 64)
        storage.update_job(old_id, status="completed", stage="done")
        conn = storage._connect_db()
        try:
            conn.execute(
                "UPDATE jobs SET updated_at = '2020-01-01T00:00:00' WHERE doc_id = ?",
                (old_id,),
            )
            conn.commit()
        finally:
            conn.close()

        r_clean = client.post("/documents/cleanup?ttl_hours=1")
        assert r_clean.status_code == 200
        assert old_id in r_clean.json()["deleted_ids"]
        assert client.get(f"/status/{old_id}").status_code == 404


def test_scanned_pdf_per_page_debug_endpoint(monkeypatch):
    scanned_pdf = make_synthetic_scanned_pdf([
        ["PAGE 1 AADHAAR"],
        ["PAGE 2 UIDAI GOVERNMENT OF INDIA"],
    ])

    def fake_extract(_path: str) -> dict:
        return {
            "text": "GOVERNMENT OF INDIA UNIQUE IDENTIFICATION AUTHORITY AADHAAR 1234 5678 9012",
            "block_count": 2,
            "confidence_mean": 0.93,
        }

    def fake_debug(image_path: str, doc_id: str, debug_name: str | None = None) -> dict:
        storage.DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        target = debug_name or doc_id
        (storage.DEBUG_DIR / f"{target}_paddle_boxes.png").write_bytes(
            make_synthetic_png(["BOX"])
        )
        return fake_extract(image_path)

    monkeypatch.setattr(paddle_ocr, "extract_text", fake_extract)
    monkeypatch.setattr(paddle_ocr, "extract_text_with_debug", fake_debug)

    with TestClient(app) as client:
        r_up = client.post("/upload", files={"file": ("scan2.pdf", scanned_pdf, "application/pdf")})
        assert r_up.status_code == 200
        doc_id = r_up.json()["doc_id"]

        r_dbg = client.get(f"/ocr/paddle_debug/{doc_id}?page=2")
        assert r_dbg.status_code == 200
        assert r_dbg.json()["page"] == 2
        assert r_dbg.json()["debug_image_url"] == f"/debug/{doc_id}/boxes?page=2"

        assert client.get(f"/debug/{doc_id}/boxes?page=2").status_code == 200
        assert client.get(f"/debug/{doc_id}/cleaned?page=2").status_code == 200


def test_process_worker_execution_mode(monkeypatch):
    monkeypatch.setenv("DOC_ANALYZER_EXECUTION_MODE", "process")
    text_pdf = make_synthetic_text_pdf([
        ["INCOME TAX DEPARTMENT", "PERMANENT ACCOUNT NUMBER PAN ABCDE1234F GOVT OF INDIA"],
    ])

    with TestClient(app) as client:
        r_up = client.post("/upload", files={"file": ("worker_pan.pdf", text_pdf, "application/pdf")})
        assert r_up.status_code == 200
        doc_id = r_up.json()["doc_id"]

        res = client.get(f"/result/{doc_id}")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "completed"
        assert body["extraction"]["method"] == "pdf_embedded"
        assert body["classification"]["doc_type"] == "PAN"
        assert body["fields"]["pan_number"] == "ABCDE1234F"
