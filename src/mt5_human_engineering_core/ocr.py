"""Validated, observation-only adapter for the pinned RapidOCR engine."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from threading import RLock
from time import perf_counter
from typing import Any, Protocol, SupportsFloat, cast

import numpy as np
from rapidocr import RapidOCR


class OCREngineError(RuntimeError):
    """Raised when the OCR backend returns an invalid or unusable result."""


@dataclass(frozen=True, slots=True)
class TextRegion:
    """One recognized text line and its quadrilateral in source-image pixels."""

    text: str
    confidence: float
    polygon: tuple[
        tuple[float, float],
        tuple[float, float],
        tuple[float, float],
        tuple[float, float],
    ]


@dataclass(frozen=True, slots=True)
class OCRObservation:
    """Immutable OCR observation; it contains no desktop or trading actions."""

    image_width: int
    image_height: int
    regions: tuple[TextRegion, ...]
    elapsed_seconds: float
    engine: str = "rapidocr"


class _OCRBackend(Protocol):
    def __call__(self, image: np.ndarray[Any, Any]) -> object: ...


class RapidOCREngine:
    """Run RapidOCR against an in-memory BGR image and validate its output.

    The backend is serialized because model initialization is lazy and a single
    engine instance should not be assumed safe for concurrent inference.
    """

    def __init__(self, backend: _OCRBackend | None = None) -> None:
        self._backend: _OCRBackend = (
            backend if backend is not None else cast(_OCRBackend, RapidOCR())
        )
        self._lock = RLock()

    def recognize(self, image: np.ndarray[Any, Any]) -> OCRObservation:
        """Recognize text in a non-empty uint8 BGR image.

        This method never performs mouse/keyboard input, interacts with MT5,
        or initiates, changes, or closes an order.
        """
        self._validate_image(image)
        contiguous_image = np.ascontiguousarray(image)

        started = perf_counter()
        try:
            with self._lock:
                raw_result = self._backend(contiguous_image)
        except Exception as exc:
            raise OCREngineError("RapidOCR inference failed") from exc
        measured_elapsed = perf_counter() - started

        boxes = getattr(raw_result, "boxes", None)
        texts = getattr(raw_result, "txts", None)
        scores = getattr(raw_result, "scores", None)

        if boxes is None and texts is None and scores is None:
            regions: tuple[TextRegion, ...] = ()
        elif boxes is None or texts is None or scores is None:
            raise OCREngineError("RapidOCR returned incomplete result collections")
        else:
            regions = self._build_regions(boxes, texts, scores)

        elapsed_value = getattr(raw_result, "elapse", None)
        if elapsed_value is None:
            elapsed = measured_elapsed
        else:
            elapsed = self._validate_elapsed(elapsed_value)

        height, width = image.shape[:2]
        return OCRObservation(
            image_width=int(width),
            image_height=int(height),
            regions=regions,
            elapsed_seconds=elapsed,
        )

    @staticmethod
    def _validate_image(image: np.ndarray[Any, Any]) -> None:
        if not isinstance(image, np.ndarray):
            raise TypeError("image must be a NumPy ndarray")
        if image.dtype != np.uint8:
            raise ValueError("image dtype must be uint8")
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("image must have shape (height, width, 3) in BGR order")
        if image.shape[0] <= 0 or image.shape[1] <= 0:
            raise ValueError("image dimensions must be non-zero")

    @staticmethod
    def _build_regions(
        boxes: object,
        texts: object,
        scores: object,
    ) -> tuple[TextRegion, ...]:
        if not isinstance(texts, Sequence) or isinstance(texts, (str, bytes)):
            raise OCREngineError("RapidOCR text output must be a sequence")
        if not isinstance(scores, Sequence) or isinstance(scores, (str, bytes)):
            raise OCREngineError("RapidOCR score output must be a sequence")

        try:
            box_array = np.asarray(boxes, dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise OCREngineError("RapidOCR returned invalid bounding boxes") from exc

        if box_array.shape != (len(texts), 4, 2):
            raise OCREngineError("RapidOCR boxes must have shape (N, 4, 2)")
        if len(texts) != len(scores):
            raise OCREngineError("RapidOCR text, box, and score counts do not match")
        if not np.isfinite(box_array).all():
            raise OCREngineError("RapidOCR returned non-finite box coordinates")

        regions: list[TextRegion] = []
        for index, (raw_text, raw_score) in enumerate(zip(texts, scores, strict=True)):
            if not isinstance(raw_text, str):
                raise OCREngineError("RapidOCR text entries must be strings")

            text = raw_text.strip()
            if not text:
                continue

            try:
                confidence = float(cast(SupportsFloat, raw_score))
            except (TypeError, ValueError) as exc:
                raise OCREngineError("RapidOCR returned a non-numeric confidence") from exc
            if not isfinite(confidence) or not 0.0 <= confidence <= 1.0:
                raise OCREngineError("RapidOCR confidence must be finite and within [0, 1]")

            points = box_array[index]
            polygon = (
                (float(points[0, 0]), float(points[0, 1])),
                (float(points[1, 0]), float(points[1, 1])),
                (float(points[2, 0]), float(points[2, 1])),
                (float(points[3, 0]), float(points[3, 1])),
            )
            regions.append(TextRegion(text=text, confidence=confidence, polygon=polygon))

        return tuple(regions)

    @staticmethod
    def _validate_elapsed(value: object) -> float:
        try:
            elapsed = float(cast(SupportsFloat, value))
        except (TypeError, ValueError) as exc:
            raise OCREngineError("RapidOCR returned an invalid elapsed time") from exc
        if not isfinite(elapsed) or elapsed < 0.0:
            raise OCREngineError("RapidOCR elapsed time must be finite and non-negative")
        return elapsed
