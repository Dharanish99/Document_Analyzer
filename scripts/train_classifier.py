"""
train_classifier.py — CLI tool to train and evaluate the Layer-1 ML document classifier.

Examples:
    python scripts/train_classifier.py --input path/to/labeled_ocr.json
    python scripts/train_classifier.py --bootstrap-synthetic
"""

import argparse
import json
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from document_analyzer.classification.ml import _MODEL_DIR, train_model


def _load_training_records(input_path: Path) -> list[dict]:
    raw = input_path.read_text(encoding="utf-8").strip()
    if not raw:
        raise ValueError(f"Training file is empty: {input_path}")

    if raw.startswith("["):
        records = json.loads(raw)
    else:
        records = [json.loads(line) for line in raw.splitlines() if line.strip()]

    cleaned = []
    for item in records:
        text = str(item.get("text") or "").strip()
        label = str(item.get("label") or "").strip().upper()
        if text and label:
            cleaned.append({"text": text, "label": label})
    return cleaned


def build_synthetic_training_data() -> list[dict]:
    """Generate synthetic noisy OCR samples across all 5 document types."""
    templates = {
        "AADHAAR": [
            "GOVERNMENT OF INDIA UNIQUE IDENTIFICATION AUTHORITY AADHAAR ENROLMENT 1234 5678 9012 MALE",
            "UIDAI AADHAAR CARD GOVERNMENTOF INDIA DOB 01/01/1995 ADDRESS FEMALE",
            "UNIQUE IDENTIFICATION AUTHORITY INDIA AADHAR VID 1234 5678 9012 3456",
            "AADHAAR IDENTITY CARD ENROLMENT NO 9988 7766 5544 DOB 14-08-1992",
            "GOVERNMENT OF INDIA UIDAI BIOMETRIC IDENTITY AADHAAR NUMBER 4321 8765 1122",
            "AADHAR CARD GOVERNMENT OF INDIA DATE OF BIRTH MALE ADDRESS PIN 560001",
        ],
        "PAN": [
            "INCOME TAX DEPARTMENT GOVT OF INDIA PERMANENT ACCOUNT NUMBER PAN ABCDE1234F",
            "PERMANENT ACCOUNT NUMBER CARD INCOMETAX DEPARTMENT FATHER NAME DOB 12/05/1990",
            "GOVT. OF INDIA INCOME TAX PAN CARD TAXPAYER IDENTIFICATION XYZPQ5678K",
            "INCOME TAX DEPARTMENT PERMANENT ACCOUNT PAN NUMBER ABCDE9876M",
            "TAXPAYER PERMANENT ACCOUNT NUMBER GOVT OF INDIA PAN LMNOP4321Q",
            "INCOMETAX DEPARTMENT GOVT INDIA PAN CARD DATE OF BIRTH 03/11/1988",
        ],
        "MARKSHEET": [
            "STATEMENT OF MARKS ROLL NUMBER 2024CS01 GRADE A MARKS OBTAINED 450 PASS",
            "BOARD EXAMINATION RESULT STATEMENT OF MARKS SUBJECT MATHEMATICS TOTAL 92% PASS",
            "UNIVERSITY SEMESTER MARKSHEET ROLL NO 19EE042 CGPA 8.75 PASSED",
            "STATEMENTOF MARKS EXAMINATION RESULT GRADE A+ MARKS OBTAINED 480/500",
            "ACADEMIC STATEMENT OF MARKS SUBJECT PHYSICS CHEMISTRY ROLL NUMBER 7781",
            "SEMESTER EXAMINATION MARKS OBTAINED TOTAL PERCENTAGE 84.5% RESULT PASS",
        ],
        "UTILITY_BILL": [
            "ELECTRICITY BOARD CONSUMER NUMBER C99812 BILL AMOUNT RS 1450.50 DUE DATE 25/12/2026",
            "WATER SUPPLY BILLING PERIOD METER READING UNITS CONSUMED 120 AMOUNT DUE 640.00",
            "ELECTRICITY BILL CONSUMER NO EL44102 METER READING 4521 DUE DATE 10-01-2027",
            "UTILITY BILL CONSUMER NUMBER W10293 BILL AMOUNT 820.00 OUTSTANDING CHARGES",
            "ELECTRICITY CONNECTION UNITS CONSUMED 310 BILL AMOUNT 2180.00 DUE DATE 18/11/2026",
            "WATER SUPPLY CONSUMER NUMBER WS7712 BILLING PERIOD PAYMENT DUE DATE 05/02/2027",
        ],
        "CERTIFICATE": [
            "CERTIFICATE OF COMPLETION THIS IS TO CERTIFY AWARDED ISSUED BY INSTITUTION",
            "CERTIFICATE ISSUED BY TECHNICAL INSTITUTE COURSE COMPLETION SIGNED PRINCIPAL",
            "HEREBY CONFERRED CERTIFICATE AWARDED FOR TRAINING PROGRAM DIRECTOR REGISTRAR",
            "COMPLETION CERTIFICATE ISSUED ON 15/06/2026 CERTIFICATE NO CERT-2026-09",
            "THIS CERTIFICATE IS AWARDED BY INSTITUTION FOR COURSE COMPLETION",
            "CERTIFICATE ISSUED BY AUTHORITY COMPLETION TRAINING PROGRAM SIGNED DIRECTOR",
        ],
    }
    samples: list[dict] = []
    for label, texts in templates.items():
        for text in texts:
            samples.append({"text": text, "label": label})
    return samples


def train_and_evaluate(
    records: list[dict],
    model_dir: Path | None = None,
    eval_split: float = 0.2,
) -> dict:
    """Optionally run stratified holdout evaluation, then train & save on all records."""
    val_accuracy = None
    labels = [r["label"] for r in records]
    unique_labels = set(labels)
    if 0.0 < eval_split < 0.5 and len(records) >= len(unique_labels) * 4:
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import accuracy_score
        from sklearn.model_selection import train_test_split

        texts = [r["text"] for r in records]
        X_train, X_val, y_train, y_val = train_test_split(
            texts,
            labels,
            test_size=eval_split,
            random_state=42,
            stratify=labels,
        )
        vec = TfidfVectorizer(max_features=5000, ngram_range=(1, 2), lowercase=True, stop_words="english")
        clf = LogisticRegression(max_iter=1000, solver="lbfgs", C=5.0)
        clf.fit(vec.fit_transform(X_train), y_train)
        preds = clf.predict(vec.transform(X_val))
        val_accuracy = round(float(accuracy_score(y_val, preds)), 4)

    summary = train_model(records, model_dir=model_dir)
    if val_accuracy is not None:
        summary["validation_accuracy"] = val_accuracy
    summary["model_dir"] = str((model_dir or _MODEL_DIR).resolve())
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train TF-IDF + LogisticRegression document classifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=Path, help="Path to JSON or JSONL file with {text, label} entries.")
    group.add_argument(
        "--bootstrap-synthetic",
        action="store_true",
        help="Train using built-in synthetic noisy OCR samples.",
    )
    parser.add_argument(
        "--model-dir",
        type=Path,
        default=None,
        help="Output directory for vectorizer.pkl and classifier.pkl.",
    )
    parser.add_argument(
        "--eval-split",
        type=float,
        default=0.2,
        help="Holdout fraction for validation accuracy check (0 to disable).",
    )
    args = parser.parse_args(argv)

    records = (
        build_synthetic_training_data()
        if args.bootstrap_synthetic
        else _load_training_records(args.input)
    )
    summary = train_and_evaluate(records, model_dir=args.model_dir, eval_split=args.eval_split)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
