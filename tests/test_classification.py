"""
Unit tests for the 3-layer document classification router, field extractor, and training CLI.
"""

from document_analyzer.classification import extractor, ml as ml_classifier, router


def test_missing_ml_models_falls_back_cleanly(tmp_path):
    empty_model_dir = tmp_path / "missing_models"
    assert ml_classifier.is_model_available(model_dir=empty_model_dir) is False
    doc_type, conf = ml_classifier.predict_ml(
        "Income Tax Department Permanent Account Number",
        model_dir=empty_model_dir,
    )
    assert doc_type is None
    assert conf == 0.0


def test_all_supported_document_types_classify_without_ml(monkeypatch, tmp_path):
    monkeypatch.setattr(ml_classifier, "_MODEL_DIR", tmp_path / "no_models")
    ml_classifier.reset_model_cache()

    samples = {
        "AADHAAR": "Government of India Unique Identification Authority UIDAI Aadhaar Enrolment 1234",
        "PAN": "Income Tax Department Permanent Account Number Govt. of India PAN ABCDE1234F",
        "MARKSHEET": "Statement of Marks Roll Number Examination Result Subject Marks Obtained Grade",
        "UTILITY_BILL": "Electricity Consumer Number Meter Reading Bill Amount Due Date Billing Period",
        "CERTIFICATE": "Certificate Issued by Institution Completion Awarded Certify Principal",
    }

    for expected_type, text in samples.items():
        res = router.classify_document(text)
        assert res["doc_type"] == expected_type
        assert res["method"] in {"embedding", "rule"}
        assert res["confidence"] >= 0.4


def test_unknown_fallback_and_no_substring_false_positives(monkeypatch, tmp_path):
    monkeypatch.setattr(ml_classifier, "_MODEL_DIR", tmp_path / "no_models")
    ml_classifier.reset_model_cache()

    for unknown_text in [
        "",
        "   \n\t  ",
        "Grocery receipt: apples, bananas, milk, bread, coffee total 25.40",
        "Our company provided a valid video conference schedule for Wednesday.",
    ]:
        res = router.classify_document(unknown_text)
        assert res == {"doc_type": "UNKNOWN", "confidence": 0.0, "method": "unknown"}


def test_trained_ml_classifier_takes_priority(monkeypatch, tmp_path):
    model_dir = tmp_path / "ml_models"
    monkeypatch.setattr(ml_classifier, "_MODEL_DIR", model_dir)
    ml_classifier.reset_model_cache()

    training_data = [
        {"text": "aadhaar uidai biometric identity government india", "label": "AADHAAR"},
        {"text": "aadhaar enrolment card address date of birth", "label": "AADHAAR"},
        {"text": "aadhaar unique identification authority india", "label": "AADHAAR"},
        {"text": "uidai aadhaar number citizen biometric male", "label": "AADHAAR"},
        {"text": "government of india aadhaar enrolment identity", "label": "AADHAAR"},
        {"text": "aadhaar card address uidai enrolment number", "label": "AADHAAR"},
        {"text": "income tax permanent account pan card taxpayer", "label": "PAN"},
        {"text": "pan card father name income tax department", "label": "PAN"},
        {"text": "permanent account number govt india pan", "label": "PAN"},
        {"text": "income tax department taxpayer pan identification", "label": "PAN"},
        {"text": "permanent account pan card income tax india", "label": "PAN"},
        {"text": "govt of india income tax pan card", "label": "PAN"},
        {"text": "electricity consumer number bill amount due date", "label": "UTILITY_BILL"},
        {"text": "water supply meter reading billing units consumed", "label": "UTILITY_BILL"},
        {"text": "utility electricity charges bill payment due date", "label": "UTILITY_BILL"},
        {"text": "consumer number electricity bill meter reading", "label": "UTILITY_BILL"},
        {"text": "outstanding charges due date utility water bill", "label": "UTILITY_BILL"},
        {"text": "billing period electricity units consumed amount", "label": "UTILITY_BILL"},
    ]
    summary = ml_classifier.train_model(training_data, model_dir=model_dir)
    assert summary["status"] == "trained"
    assert summary["samples"] == len(training_data)
    assert ml_classifier.is_model_available(model_dir=model_dir) is True

    res = router.classify_document("income tax department permanent account pan taxpayer")
    assert res["doc_type"] == "PAN"
    assert res["method"] == "ml"
    assert res["confidence"] >= 0.6


def test_router_survives_layer_exceptions(monkeypatch):
    def boom(_text):
        raise RuntimeError("simulated classifier failure")

    monkeypatch.setattr(router, "predict_ml", boom)
    monkeypatch.setattr(router, "predict_embedding", boom)

    res = router.classify_document(
        "Income Tax Department Permanent Account Number Govt. of India PAN"
    )
    assert res["doc_type"] == "PAN"
    assert res["method"] == "rule"

    monkeypatch.setattr(router, "classify_by_rules", boom)
    fallback = router.classify_document("Any text here")
    assert fallback == {"doc_type": "UNKNOWN", "confidence": 0.0, "method": "unknown"}


def test_noisy_ocr_embedding_matching(monkeypatch, tmp_path):
    monkeypatch.setattr(ml_classifier, "_MODEL_DIR", tmp_path / "no_models")
    ml_classifier.reset_model_cache()

    noisy_aadhaar = "GOVERNMENTOF INDIA UNIQUE IDENTlFICATION AUTHORITY AADHAR ENROLMENT 1234"
    res = router.classify_document(noisy_aadhaar)
    assert res["doc_type"] == "AADHAAR"
    assert res["method"] == "embedding"
    assert res["confidence"] >= 0.42


def test_field_extractor_per_document_type():
    aadhaar_fields = extractor.extract_fields(
        "AADHAAR",
        "GOVERNMENT OF INDIA UIDAI DOB: 15/08/1994 MALE 1234 5678 9012 VID: 9876 5432 1098 7654",
    )
    assert aadhaar_fields["aadhaar_number_masked"] == "XXXX XXXX 9012"
    assert aadhaar_fields["vid_masked"] == "XXXX XXXX XXXX 7654"
    assert aadhaar_fields["dob"] == "15/08/1994"
    assert aadhaar_fields["gender"] == "MALE"

    pan_fields = extractor.extract_fields("PAN", "INCOME TAX DEPARTMENT PAN ABCDE1234F DOB 01-02-1990")
    assert pan_fields["pan_number"] == "ABCDE1234F"
    assert pan_fields["dob"] == "01-02-1990"

    merged_pan = extractor.extract_fields("PAN", "GOVT OF INDIAPANABCDE1234F")
    assert merged_pan["pan_number"] == "ABCDE1234F"

    marksheet_fields = extractor.extract_fields(
        "MARKSHEET",
        "STATEMENT OF MARKS Roll Number: CS-2026-42 CGPA: 8.95 Total 89.5% RESULT: PASSED",
    )
    assert marksheet_fields["roll_number"] == "CS-2026-42"
    assert marksheet_fields["cgpa"] == "8.95"
    assert marksheet_fields["percentage"] == "89.5%"
    assert marksheet_fields["result_status"] == "PASS"

    bill_fields = extractor.extract_fields(
        "UTILITY_BILL",
        "Consumer Number: EL99120 Units Consumed: 245 Bill Amount: Rs. 1,540.75 Due Date: 31/12/2026",
    )
    assert bill_fields["consumer_number"] == "EL99120"
    assert bill_fields["units_consumed"] == "245"
    assert bill_fields["bill_amount"] == "1540.75"
    assert bill_fields["due_date"] == "31/12/2026"

    cert_fields = extractor.extract_fields(
        "CERTIFICATE",
        "Certificate No: CERT-2026-01 Issued On: 10/11/2026",
    )
    assert cert_fields["certificate_id"] == "CERT-2026-01"
    assert cert_fields["issue_date"] == "10/11/2026"

    assert extractor.extract_fields("UNKNOWN", "random text 1234 5678 9012") == {}


def test_train_classifier_cli_bootstrap(monkeypatch, tmp_path):
    from scripts import train_classifier

    model_dir = tmp_path / "cli_models"
    monkeypatch.setattr(ml_classifier, "_MODEL_DIR", model_dir)
    ml_classifier.reset_model_cache()

    exit_code = train_classifier.main([
        "--bootstrap-synthetic",
        "--model-dir",
        str(model_dir),
    ])
    assert exit_code == 0
    assert (model_dir / "vectorizer.pkl").exists()
    assert (model_dir / "classifier.pkl").exists()

    res = router.classify_document(
        "INCOME TAX DEPARTMENT PERMANENT ACCOUNT NUMBER PAN ABCDE1234F"
    )
    assert res["doc_type"] == "PAN"
    assert res["method"] == "ml"

    unknown = router.classify_document("random weekend grocery shopping list apples")
    assert unknown["doc_type"] == "UNKNOWN"
    assert unknown["method"] == "unknown"
