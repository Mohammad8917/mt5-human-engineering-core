from __future__ import annotations

import cv2
import numpy as np
from rapidocr import RapidOCR


def test_rapidocr_recognizes_known_text_without_network_access() -> None:
    """Exercise the packaged OCR models and CPU inference on a deterministic image."""
    image = np.full((220, 760, 3), 255, dtype=np.uint8)
    cv2.putText(
        image,
        "XAUUSD",
        (24, 150),
        cv2.FONT_HERSHEY_SIMPLEX,
        3.2,
        (0, 0, 0),
        6,
        cv2.LINE_AA,
    )

    result = RapidOCR()(image)

    assert result.txts
    assert result.boxes is not None
    assert result.scores is not None
    assert len(result.txts) == len(result.boxes) == len(result.scores)
    normalized_text = " ".join(result.txts).upper().replace(" ", "")
    assert "XAUUSD" in normalized_text
    assert all(0.0 <= float(score) <= 1.0 for score in result.scores)
