"""
paddle.py — PaddleOCR text extraction (CPU-only, singleton).

This is the single authoritative OCR engine for the application.
All OCR calls (worker jobs and debug endpoints) route through this module.
"""

from pathlib import Path

import cv2
import numpy as np

from document_analyzer.storage import repository as storage

_ocr_engine = None
_CONFIDENCE_THRESHOLD = 0.6


def _get_ocr():
    """Lazily initialise the PaddleOCR engine once per process."""
    global _ocr_engine
    if _ocr_engine is None:
        from paddleocr import PaddleOCR

        _ocr_engine = PaddleOCR(
            use_angle_cls=True,
            lang="en",
            use_gpu=False,
            show_log=False,
        )
        storage.log_step("--------", "PADDLE_INIT", "success", "model loaded")
    return _ocr_engine


def _parse_ocr_result(result) -> list[dict]:
    """Filter low-confidence detections and sort in top-Y, left-X reading order."""
    detections = []

    if not result or not result[0]:
        return detections

    for line_info in result[0]:
        if not line_info or len(line_info) < 2:
            continue

        box = line_info[0]
        text_conf = line_info[1]

        if not isinstance(text_conf, (list, tuple)) or len(text_conf) < 2:
            continue

        text = str(text_conf[0])
        confidence = float(text_conf[1])
        if confidence < _CONFIDENCE_THRESHOLD:
            continue

        xs = [float(pt[0]) for pt in box]
        ys = [float(pt[1]) for pt in box]
        width = max(xs) - min(xs)
        height = max(ys) - min(ys)

        detections.append({
            "box": box,
            "text": text,
            "confidence": confidence,
            "top_y": float(box[0][1]),
            "left_x": float(box[0][0]),
            "width": width,
            "height": height,
        })

    detections.sort(key=lambda d: (d["top_y"], d["left_x"]))
    return detections


def _should_try_90deg_rotation(detections: list[dict], image_path: str) -> bool:
    """Trigger 90°/270° fallback when detections are vertical or absent on non-blank content."""
    if not detections:
        img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            return False
        return float(np.std(img)) > 10.0

    vertical_count = sum(1 for d in detections if d["height"] > 1.6 * max(1.0, d["width"]))
    return vertical_count > (len(detections) / 2.0)


def _score_detections(detections: list[dict]) -> tuple[int, int, float]:
    """Rank OCR orientations by horizontal boxes, total boxes, then confidence sum."""
    horiz = sum(1 for d in detections if d["width"] >= d["height"])
    total_conf = sum(d["confidence"] for d in detections)
    return (horiz, len(detections), round(total_conf, 4))


def _run_ocr_with_orientation_fallback(
    ocr,
    image_path: str,
) -> tuple[list[dict], np.ndarray | None, int | None]:
    """Run PaddleOCR and retry 90°/270° rotation when detections appear vertical or empty."""
    raw_result = ocr.ocr(image_path, cls=True)
    best_dets = _parse_ocr_result(raw_result)

    if not _should_try_90deg_rotation(best_dets, image_path):
        return best_dets, None, None

    base_img = cv2.imread(image_path)
    if base_img is None:
        return best_dets, None, None

    best_score = _score_detections(best_dets)
    best_img: np.ndarray | None = None
    best_deg: int | None = None

    for deg, rot_flag in ((90, cv2.ROTATE_90_CLOCKWISE), (270, cv2.ROTATE_90_COUNTERCLOCKWISE)):
        candidate_img = cv2.rotate(base_img, rot_flag)
        cand_raw = ocr.ocr(candidate_img, cls=True)
        cand_dets = _parse_ocr_result(cand_raw)
        cand_score = _score_detections(cand_dets)
        if cand_score > best_score:
            best_score = cand_score
            best_dets = cand_dets
            best_img = candidate_img
            best_deg = deg

    if best_deg is not None:
        storage.log_step(
            "--------",
            "PADDLE_ORIENT",
            "info",
            f"auto-rotated image {best_deg}deg for readable text ({len(best_dets)} blocks)",
        )

    return best_dets, best_img, best_deg


def _build_result(detections: list[dict]) -> dict:
    """Build standardised OCR output: {"text", "block_count", "confidence_mean"}."""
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


def _draw_debug_boxes(
    image_path: str,
    detections: list[dict],
    debug_name: str,
    image_override: np.ndarray | None = None,
) -> Path:
    """Draw green bounding boxes on a copy of the image and save under storage/debug/."""
    img = image_override.copy() if image_override is not None else cv2.imread(image_path)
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

    storage.DEBUG_DIR.mkdir(parents=True, exist_ok=True)
    out_path = storage.DEBUG_DIR / f"{debug_name}_paddle_boxes.png"
    cv2.imwrite(str(out_path), img)
    return out_path


def extract_text(image_path: str) -> dict:
    """Run PaddleOCR on *image_path* and return text, block count, and mean confidence."""
    ocr = _get_ocr()
    detections, _, _ = _run_ocr_with_orientation_fallback(ocr, image_path)

    if len(detections) < 3:
        storage.log_step("--------", "PADDLE_OCR", "warning", "LOW_TEXT_DETECTION")

    output = _build_result(detections)
    storage.log_step(
        "--------", "PADDLE_OCR", "success",
        f"text_len={len(output['text'])} blocks={output['block_count']} "
        f"conf_mean={output['confidence_mean']}",
    )
    return output


def extract_text_with_debug(
    image_path: str,
    doc_id: str,
    debug_name: str | None = None,
) -> dict:
    """Run PaddleOCR, draw bounding boxes to storage/debug/, and return result dict."""
    ocr = _get_ocr()
    detections, rotated_img, _ = _run_ocr_with_orientation_fallback(ocr, image_path)

    if len(detections) < 3:
        storage.log_step(doc_id, "PADDLE_OCR", "warning", "LOW_TEXT_DETECTION")

    target_name = debug_name or doc_id
    try:
        debug_path = _draw_debug_boxes(
            image_path,
            detections,
            target_name,
            image_override=rotated_img,
        )
        storage.log_step(doc_id, "PADDLE_OCR", "debug", f"boxes saved to {debug_path.name}")
    except Exception as exc:
        storage.log_step(doc_id, "PADDLE_OCR", "error", f"debug drawing failed: {exc}")

    output = _build_result(detections)
    storage.log_step(
        doc_id, "PADDLE_OCR", "success",
        f"text_len={len(output['text'])} blocks={output['block_count']} "
        f"conf_mean={output['confidence_mean']}",
    )
    return output
