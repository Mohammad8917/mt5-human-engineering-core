"""DXcam-backed desktop capture and bounded, exact-frame deduplication."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from threading import RLock
from typing import Literal, Protocol, cast

import cv2
import numpy as np


class CaptureError(RuntimeError):
    """Raised when the desktop capture source violates its public contract."""


@dataclass(frozen=True, slots=True)
class FramePacket:
    """An owned BGR frame with its source timestamp and accepted sequence."""

    sequence: int
    timestamp: float
    image: np.ndarray


class _DXCamera(Protocol):
    def start(
        self,
        region: tuple[int, int, int, int] | None = None,
        target_fps: int = 60,
        video_mode: bool = False,
        delay: int = 0,
    ) -> None: ...

    def get_latest_frame(self, copy: bool = True, with_timestamp: bool = False) -> object: ...

    def stop(self) -> None: ...

    def release(self) -> None: ...


CameraFactory = Callable[..., _DXCamera]


class FrameBuffer:
    """Thread-safe bounded buffer that rejects exact pixel duplicates.

    Comparison is exact (OpenCV infinity norm == 0). No perceptual threshold
    is applied, so a one-pixel change is retained rather than discarded.
    Frames are copied at ingress and when returned to callers.
    """

    def __init__(self, capacity: int = 8) -> None:
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self._frames: deque[FramePacket] = deque(maxlen=capacity)
        self._previous: np.ndarray | None = None
        self._last_timestamp: float | None = None
        self._next_sequence = 1
        self._duplicate_count = 0
        self._evicted_count = 0
        self._lock = RLock()

    @staticmethod
    def _validate_frame(image: np.ndarray) -> None:
        if not isinstance(image, np.ndarray):
            raise TypeError("frame must be a NumPy ndarray")
        if image.dtype != np.uint8:
            raise ValueError("frame dtype must be uint8")
        if image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("frame must have shape (height, width, 3) in BGR order")
        if image.shape[0] < 1 or image.shape[1] < 1:
            raise ValueError("frame dimensions must be non-zero")

    def push(self, image: np.ndarray, timestamp: float) -> FramePacket | None:
        """Add a fresh frame, or return None for an exact duplicate."""
        self._validate_frame(image)
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
            raise ValueError("timestamp must be a finite non-negative number")
        source_time = float(timestamp)
        if not isfinite(source_time) or source_time < 0.0:
            raise ValueError("timestamp must be a finite non-negative number")

        owned = np.array(image, dtype=np.uint8, order="C", copy=True)
        with self._lock:
            if self._last_timestamp is not None and source_time < self._last_timestamp:
                raise ValueError("frame timestamps must be monotonic")
            self._last_timestamp = source_time

            if (
                self._previous is not None
                and self._previous.shape == owned.shape
                and cv2.norm(self._previous, owned, cv2.NORM_INF) == 0.0
            ):
                self._duplicate_count += 1
                return None

            if len(self._frames) == self._frames.maxlen:
                self._evicted_count += 1

            sequence = self._next_sequence
            self._next_sequence += 1
            self._previous = owned.copy()
            self._frames.append(FramePacket(sequence, source_time, owned.copy()))
            return FramePacket(sequence, source_time, owned.copy())

    def snapshot(self) -> tuple[FramePacket, ...]:
        """Return a stable, caller-owned snapshot of buffered packets."""
        with self._lock:
            return tuple(
                FramePacket(item.sequence, item.timestamp, item.image.copy())
                for item in self._frames
            )

    def clear(self) -> None:
        """Clear temporary frames and deduplication state."""
        with self._lock:
            self._frames.clear()
            self._previous = None
            self._last_timestamp = None

    @property
    def duplicate_count(self) -> int:
        with self._lock:
            return self._duplicate_count

    @property
    def evicted_count(self) -> int:
        with self._lock:
            return self._evicted_count

    def __len__(self) -> int:
        with self._lock:
            return len(self._frames)


class DXcamCapture:
    """Lifecycle-safe adapter for DXcam's continuous desktop capture API.

    DXcam's own ring buffer is left under DXcam's control. This adapter reads
    caller-owned frames from it; FrameBuffer performs application-side dedupe.
    """

    def __init__(
        self,
        *,
        target_fps: int = 30,
        max_buffer_len: int = 8,
        region: tuple[int, int, int, int] | None = None,
        camera_factory: CameraFactory | None = None,
    ) -> None:
        if isinstance(target_fps, bool) or not isinstance(target_fps, int) or target_fps < 1:
            raise ValueError("target_fps must be a positive integer")
        if (
            isinstance(max_buffer_len, bool)
            or not isinstance(max_buffer_len, int)
            or max_buffer_len < 2
        ):
            raise ValueError("max_buffer_len must be at least 2")
        if camera_factory is None:
            import dxcam  # type: ignore[import-untyped]

            camera_factory = cast(CameraFactory, dxcam.create)

        self._camera = camera_factory(
            output_color="BGR",
            max_buffer_len=max_buffer_len,
        )
        self._target_fps = target_fps
        self._region = region
        self._started = False
        self._released = False
        self._lock = RLock()

    def start(self) -> None:
        """Start capture without synthesizing repeated frames."""
        with self._lock:
            if self._released:
                raise CaptureError("capture source has been released")
            if self._started:
                raise CaptureError("capture source is already running")
            self._camera.start(
                region=self._region,
                target_fps=self._target_fps,
                video_mode=False,
            )
            self._started = True

    def read(self) -> tuple[np.ndarray, float] | None:
        """Block for the latest fresh frame and return an owned BGR copy."""
        with self._lock:
            if self._released:
                raise CaptureError("capture source has been released")
            if not self._started:
                raise CaptureError("capture source is not running")

        raw = self._camera.get_latest_frame(copy=True, with_timestamp=True)
        if raw is None:
            return None
        if not isinstance(raw, tuple) or len(raw) != 2:
            raise CaptureError("DXcam returned an invalid frame/timestamp pair")

        image, timestamp = raw
        if not isinstance(image, np.ndarray):
            raise CaptureError("DXcam returned a non-array frame")
        FrameBuffer._validate_frame(image)
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
            raise CaptureError("DXcam returned an invalid frame timestamp")
        source_time = float(timestamp)
        if not isfinite(source_time) or source_time < 0.0:
            raise CaptureError("DXcam returned an invalid frame timestamp")
        return np.array(image, dtype=np.uint8, order="C", copy=True), source_time

    def stop(self) -> None:
        """Stop the DXcam capture thread; safe to call more than once."""
        with self._lock:
            if self._started:
                self._camera.stop()
                self._started = False

    def release(self) -> None:
        """Stop capture and release DXcam resources exactly once."""
        with self._lock:
            if self._released:
                return
            try:
                if self._started:
                    self._camera.stop()
                    self._started = False
            finally:
                self._camera.release()
                self._released = True

    def __enter__(self) -> DXcamCapture:
        self.start()
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> Literal[False]:
        self.release()
        return False
