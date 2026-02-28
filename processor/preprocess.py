"""
preprocess.py — Minimal, clarity-focused OpenCV image-cleaning pipeline.

Designed for government documents (Aadhaar, PAN, certificates) where
text stability matters more than maximum contrast.

KEY DESIGN DECISION:
  PaddleOCR performs its own internal binarisation and works BEST when
  given a clean, high-contrast GRAYSCALE image — NOT a binary one.
  Therefore this pipeline outputs grayscale only. A binary version is
  saved separately for visual debugging, but NEVER used for OCR.

Pipeline:
  1. Resize (only if width > 1400 px, never upscale)
  2. Grayscale conversion
  3. Bilateral filter (edge-preserving denoising)
  4. Soft CLAHE (skipped if image already high-contrast)
  5. Unsharp-mask sharpening (gentle text edge boost)
  6. Auto-rotate if skew > 2°

NO adaptive threshold. NO morphological ops.
NO erosion, dilation, or aggressive sharpening.
CPU-only, Raspberry Pi compatible.
"""

import cv2
import numpy as np
from pathlib import Path

from processor.file_utils import CLEANED_DIR, DEBUG_DIR, log_step


# ---------------------------------------------------------------------------
# Tuning constants
# ---------------------------------------------------------------------------

# If grayscale standard deviation is already high, CLAHE is unnecessary
_CLAHE_SKIP_STD = 55.0

# Otsu debug image: if black > this, note it in logs as over-thresholded
_BLACK_PIXEL_WARN = 0.65


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _resize_if_needed(image: np.ndarray, max_w: int = 1400) -> np.ndarray:
    """Resize only if width exceeds *max_w*. Never upscale."""
    h, w = image.shape[:2]
    if w <= max_w:
        return image
    scale = max_w / w
    new_h = int(h * scale)
    return cv2.resize(image, (max_w, new_h), interpolation=cv2.INTER_AREA)


def _to_grayscale(image: np.ndarray) -> np.ndarray:
    """Standard BGR → grayscale."""
    if len(image.shape) == 3:
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return image


def _bilateral_denoise(gray: np.ndarray) -> np.ndarray:
    """
    Bilateral filter: smooths flat regions while preserving text edges.
    Much gentler than median blur — ideal for printed text on ID cards.
    """
    return cv2.bilateralFilter(gray, d=9, sigmaColor=75, sigmaSpace=75)


def _soft_clahe(gray: np.ndarray) -> np.ndarray:
    """
    Apply CLAHE with conservative clipLimit (1.5).
    Skipped entirely if image already has strong contrast (high std dev).
    """
    std = float(np.std(gray))
    if std > _CLAHE_SKIP_STD:
        return gray  # Already good contrast — CLAHE would over-amplify
    clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
    return clahe.apply(gray)


def _unsharp_mask(gray: np.ndarray, strength: float = 0.5) -> np.ndarray:
    """
    Gentle unsharp-mask to boost text edges without introducing noise.
    A Gaussian-blurred copy is subtracted from the original.
    """
    blurred = cv2.GaussianBlur(gray, (0, 0), sigmaX=2)
    # sharpened = original + strength * (original - blurred)
    sharpened = cv2.addWeighted(gray, 1.0 + strength, blurred, -strength, 0)
    return sharpened


def _auto_orient(image: np.ndarray, threshold_deg: float = 2.0) -> np.ndarray:
    """
    Deskew if detected skew angle is between threshold_deg and 15°.
    Uses the largest contour's minimum-area rectangle.
    """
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


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def clean_image(input_path: str | Path, doc_id: str) -> Path:
    """
    Run the cleaning pipeline and save:
      - storage/cleaned/{doc_id}.png         ← grayscale (used for OCR)
      - storage/cleaned/{doc_id}_binary.png  ← Otsu binary (debug only)

    Returns the path to the grayscale cleaned image.
    """
    output_path = CLEANED_DIR / f"{doc_id}.png"
    binary_path = DEBUG_DIR / f"{doc_id}_binary.png"

    img = cv2.imread(str(input_path))
    if img is None:
        raise ValueError(f"Could not read image: {input_path}")

    log_step(doc_id, "preprocess", "start", "cleaning pipeline started")

    # Step 1 — Resize only if too wide
    img = _resize_if_needed(img, max_w=1400)

    # Step 2 — Grayscale
    gray = _to_grayscale(img)

    # Step 3 — Bilateral filter (edge-preserving denoising)
    gray = _bilateral_denoise(gray)

    # Step 4 — Soft CLAHE (skipped if already high contrast)
    gray = _soft_clahe(gray)

    # Step 5 — Gentle unsharp-mask sharpening
    gray = _unsharp_mask(gray, strength=0.5)

    # Step 6 — Auto-rotate if skew > 2°
    gray = _auto_orient(gray, threshold_deg=2.0)

    # --- Diagnostic metrics ---
    mean_val = float(np.mean(gray))
    std_val = float(np.std(gray))
    log_step(doc_id, "preprocess", "diag", f"mean={mean_val:.1f} std={std_val:.1f}")

    # --- Save grayscale (this is the OCR input) ---
    cv2.imwrite(str(output_path), gray)

    # --- Save Otsu binary for debug comparison only ---
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    cv2.imwrite(str(binary_path), binary)

    black_pct = 100.0 * np.count_nonzero(binary == 0) / binary.size
    log_step(
        doc_id, "preprocess", "diag",
        f"binary black%={black_pct:.1f}% ({'OK' if black_pct < _BLACK_PIXEL_WARN * 100 else 'HIGH'})",
    )

    log_step(doc_id, "preprocess", "success", "grayscale image saved for OCR")
    return output_path
