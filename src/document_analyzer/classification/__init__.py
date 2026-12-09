"""Document classification and structured field extraction package."""

from document_analyzer.classification.extractor import extract_fields
from document_analyzer.classification.router import classify_document

__all__ = ["classify_document", "extract_fields"]
