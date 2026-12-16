from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from mt5_human_engineering_core.ocr import OCREngineError, RapidOCREngine


class _StubBackend:
    def __init__(self, result: object) -> None:
        self.result = result

    def __call__(self, image: np.ndarray) -> object:
        return self.result


def _image() -> np.ndarray:
    return np.zeros((80, 240, 3), dtype=np.uint8)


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

    observation = RapidOCREngine().recognize(image)

    assert observation.image_width == 760
    assert observation.image_height == 220
    assert observation.regions
    assert any("XAUUSD" in region.text.upper().replace(" ", "") for region in observation.regions)
    assert observation.elapsed_seconds >= 0.0
    assert all(0.0 <= region.confidence <= 1.0 for region in observation.regions)
    assert all(len(region.polygon) == 4 for region in observation.regions)


@pytest.mark.parametrize(
    ("image", "message"),
    [
        (np.zeros((20, 20), dtype=np.uint8), "shape"),
        (np.zeros((20, 20, 4), dtype=np.uint8), "shape"),
        (np.zeros((20, 20, 3), dtype=np.float32), "dtype"),
        (np.zeros((0, 20, 3), dtype=np.uint8), "non-zero"),
    ],
)
def test_rejects_invalid_image_contract(image: np.ndarray, message: str) -> None:
    engine = RapidOCREngine(backend=_StubBackend(object()))

    with pytest.raises(ValueError, match=message):
        engine.recognize(image)


def test_empty_detection_is_a_valid_empty_observation() -> None:
    backend = _StubBackend(
        SimpleNamespace(boxes=None, txts=None, scores=None, elapse=0.0)
    )

    observation = RapidOCREngine(backend=backend).recognize(_image())

    assert observation.regions == ()
    assert observation.elapsed_seconds == 0.0


def test_rejects_misaligned_backend_collections() -> None:
    backend = _StubBackend(
        SimpleNamespace(
            boxes=np.zeros((1, 4, 2), dtype=np.float32),
            txts=("EURUSD",),
            scores=(),
            elapse=0.01,
        )
    )

    with pytest.raises(OCREngineError, match="counts do not match"):
        RapidOCREngine(backend=backend).recognize(_image())


def test_rejects_out_of_range_confidence() -> None:
    backend = _StubBackend(
        SimpleNamespace(
            boxes=np.zeros((1, 4, 2), dtype=np.float32),
            txts=("EURUSD",),
            scores=(1.01,),
            elapse=0.01,
        )
    )

    with pytest.raises(OCREngineError, match="within"):
        RapidOCREngine(backend=backend).recognize(_image())


def test_rejects_non_finite_bounding_boxes() -> None:
    boxes = np.zeros((1, 4, 2), dtype=np.float32)
    boxes[0, 0, 0] = np.nan
    backend = _StubBackend(
        SimpleNamespace(boxes=boxes, txts=("EURUSD",), scores=(0.99,), elapse=0.01)
    )

    with pytest.raises(OCREngineError, match="non-finite"):
        RapidOCREngine(backend=backend).recognize(_image())
