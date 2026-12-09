"""
preprocess.py — Clarity-focused OpenCV image-cleaning and dimension-bounding pipeline.
"""

from pathlib import Path
import warnings

import cv2
import numpy as np
from PIL import Image

from document_analyzer.config import (
    get_max_image_height,
    get_max_image_pixels,
    get_max_image_width,
)
from document_analyzer.storage import repository as storage

_CLAHE_SKIP_STD = 55.0
_BLACK_PIXEL_WARN = 0.65


def validate_image_dimensions(input_path: str | Path) -> tuple[int, int]:
    """
    Inspect image dimensions via header metadata before decoding full pixels.

    Raises ValueError if unreadable, empty, or above DOC_ANALYZER_MAX_IMAGE_PIXELS.
    """
    max_pixels = get_max_image_pixels()
    previous_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(str(input_path)) as pil_img:
                width, height = pil_img.size
    except Image.DecompressionBombError as exc:
        raise ValueError(
            f"Image exceeds maximum allowed pixel limit ({max_pixels:,} pixels): {exc}"
        ) from exc
    except Exception as exc:
        raise ValueError(f"Could not read image '{Path(input_path).name}': {exc}") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = previous_max

    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid image dimensions: {width}x{height}")

    total_pixels = width * height
    if total_pixels > max_pixels:
        raise ValueError(
            f"Image resolution {width}x{height} ({total_pixels:,} pixels) "
            f"exceeds maximum allowed {max_pixels:,} pixels."
        )

    return width, height


def _resize_if_needed(
    image: np.ndarray,
    max_w: int | None = None,
    max_h: int | None = None,
) -> np.ndarray:
    """Resize proportionally if width > *max_w* or height > *max_h*. Never upscale."""
    bound_w = max_w if max_w is not None else get_max_image_width()
    bound_h = max_h if max_h is not None else get_max_image_height()
    h, w = image.shape[:2]
    if w <= bound_w and h <= bound_h:
        return image
    scale = min(bound_w / w, bound_h / h)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)


def _to_grayscale(image: np.ndarray) -> np.ndarray:
    if len(image.shape) == 3:
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return image


def _bilateral_denoise(gray: np.ndarray) -> np.ndarray:
    return cv2.bilateralFilter(gray, d=9, sigmaColor=75, sigmaSpace=75)


def _soft_clahe(gray: np.ndarray) -> np.ndarray:
    std = float(np.std(gray))
    if std > _CLAHE_SKIP_STD:
        return gray
    clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
    return clahe.apply(gray)


def _unsharp_mask(gray: np.ndarray, strength: float = 0.5) -> np.ndarray:
    blurred = cv2.GaussianBlur(gray, (0, 0), sigmaX=2)
    return cv2.addWeighted(gray, 1.0 + strength, blurred, -strength, 0)


def _auto_orient(image: np.ndarray, threshold_deg: float = 2.0) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image.copy()
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return image

    largest = max(contours, key=cv2.contourArea)
    rect = cv2.minAreaRect(largest)

    angle = rect[-1]
    if angle < -45:
        angle = 90 + angle
    elif angle > 45:
        angle = angle - 90

    if abs(angle) < threshold_deg or abs(angle) > 15:
        return image

    h, w = image.shape[:2]
    center = (w // 2, h // 2)
    mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(
        image, mat, (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_REPLICATE,
    )


def _run_cleaning_steps(img: np.ndarray, doc_id: str) -> tuple[np.ndarray, np.ndarray]:
    h, w = img.shape[:2]
    max_pixels = get_max_image_pixels()
    if w <= 0 or h <= 0 or (w * h) > max_pixels:
        raise ValueError(
            f"Image resolution {w}x{h} exceeds maximum allowed {max_pixels:,} pixels."
        )

    img = _resize_if_needed(img)
    gray = _to_grayscale(img)
    gray = _bilateral_denoise(gray)
    gray = _soft_clahe(gray)
    gray = _unsharp_mask(gray, strength=0.5)
    gray = _auto_orient(gray, threshold_deg=2.0)

    mean_val = float(np.mean(gray))
    std_val = float(np.std(gray))
    storage.log_step(doc_id, "preprocess", "diag", f"mean={mean_val:.1f} std={std_val:.1f}")

    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    black_pct = 100.0 * np.count_nonzero(binary == 0) / binary.size
    storage.log_step(
        doc_id,
        "preprocess",
        "diag",
        f"binary black%={black_pct:.1f}% ({'OK' if black_pct < _BLACK_PIXEL_WARN * 100 else 'HIGH'})",
    )
    return gray, binary


def clean_image_array(
    image: np.ndarray,
    output_path: Path,
    doc_id: str,
    binary_path: Path | None = None,
) -> Path:
    """Preprocess an in-memory image array and write grayscale PNG to *output_path*."""
    if image is None or image.size == 0:
        raise ValueError("Empty image array provided for preprocessing.")

    storage.ensure_storage_dirs()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    gray, binary = _run_cleaning_steps(image, doc_id)
    cv2.imwrite(str(output_path), gray)
    if binary_path is not None:
        binary_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(binary_path), binary)
    return output_path


def clean_image(input_path: str | Path, doc_id: str) -> Path:
    """
    Validate dimensions, clean the input image, and save grayscale + debug Otsu outputs.
    """
    storage.ensure_storage_dirs()
    output_path = storage.CLEANED_DIR / f"{doc_id}.png"
    binary_path = storage.DEBUG_DIR / f"{doc_id}_binary.png"

    validate_image_dimensions(input_path)

    img = cv2.imread(str(input_path))
    if img is None:
        raise ValueError(f"Could not decode image: {input_path}")

    storage.log_step(doc_id, "preprocess", "start", "cleaning pipeline started")
    gray, binary = _run_cleaning_steps(img, doc_id)

    cv2.imwrite(str(output_path), gray)
    cv2.imwrite(str(binary_path), binary)

    storage.log_step(doc_id, "preprocess", "success", "grayscale image saved for OCR")
    return output_path
