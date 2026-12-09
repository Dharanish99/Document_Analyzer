"""
Shared fixtures and synthetic document generators for Document Analyzer tests.

All PNG and PDF test fixtures are generated dynamically in memory / tmp_path
so no binary samples or generated OCR outputs are stored in Git.
"""

import io
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
for p in (str(SRC_DIR), str(ROOT_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from document_analyzer.classification import ml as ml_classifier
from document_analyzer.storage import repository as storage


def _get_font(size: int = 28):
    """Load a crisp TrueType font if available, else Pillow's sized default font."""
    for font_name in ("arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(font_name, size=size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def make_synthetic_image(
    lines: list[str],
    size: tuple[int, int] = (1000, 420),
    font_size: int = 30,
) -> Image.Image:
    """Render black text lines onto a clean white RGB image."""
    img = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(img)
    font = _get_font(font_size)
    y = 40
    for line in lines:
        draw.text((40, y), line, fill="black", font=font)
        y += font_size + 24
    return img


def make_synthetic_png(
    lines: list[str],
    size: tuple[int, int] = (1000, 420),
    font_size: int = 30,
) -> bytes:
    """Return PNG bytes containing rendered synthetic text."""
    img = make_synthetic_image(lines, size=size, font_size=font_size)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_synthetic_scanned_pdf(
    pages_lines: list[list[str]],
    size: tuple[int, int] = (1000, 420),
    font_size: int = 30,
) -> bytes:
    """Return image-only (scanned) multi-page PDF bytes via Pillow."""
    pages = [
        make_synthetic_image(lines, size=size, font_size=font_size)
        for lines in pages_lines
    ]
    buf = io.BytesIO()
    pages[0].save(
        buf,
        format="PDF",
        resolution=150.0,
        save_all=True,
        append_images=pages[1:],
    )
    return buf.getvalue()


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_synthetic_text_pdf(pages_lines: list[list[str]]) -> bytes:
    """Construct a valid multi-page PDF with embedded Type1 Helvetica text streams."""
    objects: list[bytes] = []
    page_count = len(pages_lines)
    page_obj_ids = [4 + i * 2 for i in range(page_count)]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {page_count} >>\nendobj\n".encode("ascii")
    )
    objects.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")

    for idx, lines in enumerate(pages_lines):
        page_id = 4 + idx * 2
        content_id = page_id + 1

        stream_cmds = ["BT", "/F1 16 Tf", "72 720 Td"]
        for line_i, line in enumerate(lines):
            if line_i > 0:
                stream_cmds.append("0 -24 Td")
            stream_cmds.append(f"({_escape_pdf_text(line)}) Tj")
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1", errors="replace")

        page_obj = (
            f"{page_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>\n"
            f"endobj\n"
        ).encode("ascii")
        content_obj = (
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )
        objects.append(page_obj)
        objects.append(content_obj)

    buf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj)

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(buf)


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    """Isolate storage directories and inline execution per test."""
    monkeypatch.setenv("DOC_ANALYZER_EXECUTION_MODE", "inline")
    storage.set_storage_root(tmp_path / "storage")
    ml_classifier.reset_model_cache()
    yield
    ml_classifier.reset_model_cache()
