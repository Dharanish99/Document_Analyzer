"""
app.py — ASGI entrypoint shim for `uvicorn app:app`.
"""

from pathlib import Path
import sys

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from document_analyzer.api.app import app  # noqa: E402, F401
