"""
paddle_engine.py — PaddleOCR text extraction (CPU-only, singleton).

This is the SINGLE AUTHORITATIVE OCR implementation.
All OCR calls (background tasks + manual endpoints) MUST route through here.

Features:
  - Global singleton initialisation (model loaded exactly once)
  - Confidence filtering (threshold: 0.6)
  - Reading-order sort (top-Y, then left-X)
  - Debug bounding-box visualisation
  - Structured return: {"text", "block_count", "confidence_mean"}
  - [PADDLE_INIT] log on first model load
  - LOW_TEXT_DETECTION warning if < 3 detections
"""

import cv2
import numpy as np
from pathlib import Path

from processor.file_utils import DEBUG_DIR, log_step

# ---------------------------------------------------------------------------
# PaddleOCR singleton — the ONLY instance in the entire project
# ---------------------------------------------------------------------------
_ocr_engine = None

# Minimum confidence to keep a detection
_CONFIDENCE_THRESHOLD = 0.6


def _get_ocr():
    """
    Lazily initialise the PaddleOCR engine ONCE.
    No other file may call PaddleOCR() directly.
    """
    global _ocr_engine
    if _ocr_engine is None:
        from paddleocr import PaddleOCR

        _ocr_engine = PaddleOCR(
            use_angle_cls=True,
            lang="en",
            use_gpu=False,
            show_log=False,
        )
        log_step("--------", "PADDLE_INIT", "success", "model loaded")
    return _ocr_engine


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _parse_ocr_result(result):
    """
    Parse raw PaddleOCR result into a list of dicts:
      [{"box": [[x1,y1], ...], "text": str, "confidence": float}, ...]

    Filters detections below _CONFIDENCE_THRESHOLD.
    Sorts by reading order: top-Y first, then left-X.
    """
    detections = []

    if not result or not result[0]:
        return detections

    for line_info in result[0]:
        if not line_info or len(line_info) < 2:
            continue

        box = line_info[0]           # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
        text_conf = line_info[1]     # (text, confidence)

        if not isinstance(text_conf, (list, tuple)) or len(text_conf) < 2:
            continue

        text = str(text_conf[0])
        confidence = float(text_conf[1])

        # --- Confidence filter ---
        if confidence < _CONFIDENCE_THRESHOLD:
            continue

        # Use top-left corner (first point of the box) for sorting
        top_y = float(box[0][1])
        left_x = float(box[0][0])

        detections.append({
            "box": box,
            "text": text,
            "confidence": confidence,
            "top_y": top_y,
            "left_x": left_x,
        })

    # --- Reading-order sort: top Y first, then left X ---
    detections.sort(key=lambda d: (d["top_y"], d["left_x"]))

    return detections


def _build_result(detections: list) -> dict:
    """
    Build the standardised OCR output contract:
      {"text": str, "block_count": int, "confidence_mean": float}
    """
    text = "\n".join(d["text"] for d in detections)
    block_count = len(detections)
    confidence_mean = (
        round(sum(d["confidence"] for d in detections) / block_count, 4)
        if block_count > 0
        else 0.0
    )
    return {
        "text": text,
        "block_count": block_count,
        "confidence_mean": confidence_mean,
    }


def _draw_debug_boxes(image_path: str, detections: list, doc_id: str) -> Path:
    """
    Draw green bounding boxes on a copy of the image and save to
    storage/debug/{doc_id}_paddle_boxes.png.
    """
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"Could not read image for debug drawing: {image_path}")

    for det in detections:
        box = det["box"]
        pts = np.array(box, dtype=np.int32).reshape((-1, 1, 2))
        cv2.polylines(img, [pts], isClosed=True, color=(0, 255, 0), thickness=2)

        label = f"{det['confidence']:.2f}"
        org = (int(box[0][0]), max(0, int(box[0][1]) - 5))
        cv2.putText(
            img, label, org,
            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1,
        )

    DEBUG_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DEBUG_DIR / f"{doc_id}_paddle_boxes.png"
    cv2.imwrite(str(out_path), img)
    return out_path


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_text(image_path: str) -> dict:
    """
    Run PaddleOCR on the given image.

    Returns standardised dict:
      {"text": str, "block_count": int, "confidence_mean": float}

    - Filters detections with confidence < 0.6
    - Sorts results in reading order (top-Y, left-X)
    - Logs text_len on success; warns LOW_TEXT_DETECTION if < 3 detections
    """
    ocr = _get_ocr()
    result = ocr.ocr(image_path, cls=True)

    detections = _parse_ocr_result(result)

    # --- Low detection warning ---
    if len(detections) < 3:
        log_step("--------", "PADDLE_OCR", "warning", "LOW_TEXT_DETECTION")

    output = _build_result(detections)
    log_step(
        "--------", "PADDLE_OCR", "success",
        f"text_len={len(output['text'])} blocks={output['block_count']} "
        f"conf_mean={output['confidence_mean']}",
    )

    return output


def extract_text_with_debug(image_path: str, doc_id: str) -> dict:
    """
    Run PaddleOCR, apply confidence filter + reading-order sort,
    draw debug bounding boxes, and return standardised result dict.

    Debug image saved to: storage/debug/{doc_id}_paddle_boxes.png
    """
    ocr = _get_ocr()
    result = ocr.ocr(image_path, cls=True)

    detections = _parse_ocr_result(result)

    if len(detections) < 3:
        log_step(doc_id, "PADDLE_OCR", "warning", "LOW_TEXT_DETECTION")

    # --- Draw debug bounding boxes ---
    try:
        debug_path = _draw_debug_boxes(image_path, detections, doc_id)
        log_step(doc_id, "PADDLE_OCR", "debug", f"boxes saved to {debug_path.name}")
    except Exception as exc:
        log_step(doc_id, "PADDLE_OCR", "error", f"debug drawing failed: {exc}")

    output = _build_result(detections)
    log_step(
        doc_id, "PADDLE_OCR", "success",
        f"text_len={len(output['text'])} blocks={output['block_count']} "
        f"conf_mean={output['confidence_mean']}",
    )

    return output
