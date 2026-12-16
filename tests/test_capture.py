from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from mt5_human_engineering_core.capture import CaptureError, DXcamCapture, FrameBuffer


class FakeCamera:
    def __init__(self, **kwargs: Any) -> None:
        self.factory_kwargs = kwargs
        self.start_kwargs: dict[str, Any] | None = None
        self.released = False
        self.result: object = None
        self.stop_calls = 0

    def start(self, **kwargs: Any) -> None:
        self.start_kwargs = kwargs

    def get_latest_frame(self, **kwargs: Any) -> object:
        assert kwargs == {"copy": True, "with_timestamp": True}
        return self.result

    def stop(self) -> None:
        self.stop_calls += 1

    def release(self) -> None:
        self.released = True


def frame(value: int = 0) -> np.ndarray:
    return np.full((12, 16, 3), value, dtype=np.uint8)


def test_buffer_rejects_exact_duplicate_and_retains_pixel_change() -> None:
    buffer = FrameBuffer(capacity=4)
    first = buffer.push(frame(10), 1.0)
    duplicate = buffer.push(frame(10), 2.0)
    changed = buffer.push(frame(11), 3.0)

    assert first is not None and first.sequence == 1
    assert duplicate is None
    assert changed is not None and changed.sequence == 2
    assert buffer.duplicate_count == 1
    assert len(buffer) == 2


def test_buffer_keeps_shape_changes_and_one_pixel_changes() -> None:
    buffer = FrameBuffer()
    assert buffer.push(frame(), 1.0) is not None
    one_pixel_change = frame()
    one_pixel_change[0, 0, 0] = 1
    assert buffer.push(one_pixel_change, 2.0) is not None
    assert buffer.push(np.zeros((13, 16, 3), dtype=np.uint8), 3.0) is not None


def test_buffer_is_bounded_and_reports_evictions() -> None:
    buffer = FrameBuffer(capacity=2)
    for timestamp, value in enumerate((1, 2, 3), start=1):
        assert buffer.push(frame(value), float(timestamp)) is not None
    assert [packet.sequence for packet in buffer.snapshot()] == [2, 3]
    assert buffer.evicted_count == 1


def test_buffer_owns_input_and_snapshot_memory() -> None:
    buffer = FrameBuffer()
    source = frame(7)
    packet = buffer.push(source, 1.0)
    assert packet is not None
    source[:] = 99
    packet.image[:] = 88
    snapshot = buffer.snapshot()
    assert np.all(snapshot[0].image == 7)
    snapshot[0].image[:] = 44
    assert np.all(buffer.snapshot()[0].image == 7)


@pytest.mark.parametrize("timestamp", [-1.0, float("nan"), float("inf")])
def test_buffer_rejects_invalid_timestamp(timestamp: float) -> None:
    with pytest.raises(ValueError, match="timestamp"):
        FrameBuffer().push(frame(), timestamp)


def test_buffer_rejects_out_of_order_timestamp() -> None:
    buffer = FrameBuffer()
    buffer.push(frame(1), 2.0)
    with pytest.raises(ValueError, match="monotonic"):
        buffer.push(frame(2), 1.0)


@pytest.mark.parametrize(
    "invalid",
    [
        np.zeros((10, 10), dtype=np.uint8),
        np.zeros((10, 10, 4), dtype=np.uint8),
        np.zeros((10, 10, 3), dtype=np.float32),
    ],
)
def test_buffer_rejects_invalid_frame_contract(invalid: np.ndarray) -> None:
    with pytest.raises(ValueError):
        FrameBuffer().push(invalid, 1.0)


def test_buffer_clear_resets_deduplication_state() -> None:
    buffer = FrameBuffer()
    assert buffer.push(frame(), 1.0) is not None
    buffer.clear()
    assert len(buffer) == 0
    assert buffer.push(frame(), 1.0) is not None


def test_dxcam_adapter_uses_fresh_frames_and_caller_owned_copy() -> None:
    camera = FakeCamera()
    factory_calls: list[dict[str, Any]] = []

    def factory(**kwargs: Any) -> FakeCamera:
        factory_calls.append(kwargs)
        return camera

    source = DXcamCapture(
        target_fps=25,
        max_buffer_len=4,
        camera_factory=factory,  # type: ignore[arg-type]
    )
    source.start()
    camera.result = (frame(5), 10.0)
    result = source.read()

    assert factory_calls == [{"output_color": "BGR", "max_buffer_len": 4}]
    assert camera.start_kwargs == {
        "region": None,
        "target_fps": 25,
        "video_mode": False,
    }
    assert result is not None
    result[0][:] = 77
    assert np.all(camera.result[0] == 5)


def test_dxcam_adapter_lifecycle_is_idempotent() -> None:
    camera = FakeCamera()
    source = DXcamCapture(camera_factory=lambda **_: camera)  # type: ignore[arg-type]
    source.start()
    source.stop()
    source.stop()
    source.release()
    source.release()
    assert camera.stop_calls == 1
    assert camera.released


def test_dxcam_adapter_rejects_read_before_start_and_after_release() -> None:
    camera = FakeCamera()
    source = DXcamCapture(camera_factory=lambda **_: camera)  # type: ignore[arg-type]
    with pytest.raises(CaptureError, match="not running"):
        source.read()
    source.release()
    with pytest.raises(CaptureError, match="released"):
        source.start()


def test_dxcam_adapter_rejects_invalid_camera_result() -> None:
    camera = FakeCamera()
    source = DXcamCapture(camera_factory=lambda **_: camera)  # type: ignore[arg-type]
    source.start()
    camera.result = ("not an image", 1.0)
    with pytest.raises(CaptureError, match="non-array"):
        source.read()
    source.release()


@pytest.mark.parametrize("capacity", [0, -1, True, 1.5])
def test_buffer_rejects_invalid_capacity(capacity: object) -> None:
    with pytest.raises(ValueError, match="capacity"):
        FrameBuffer(capacity=capacity)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "invalid",
    [np.zeros((0, 4, 3), dtype=np.uint8), np.zeros((4, 0, 3), dtype=np.uint8)],
)
def test_buffer_rejects_empty_frame_dimensions(invalid: np.ndarray) -> None:
    with pytest.raises(ValueError, match="dimensions"):
        FrameBuffer().push(invalid, 1.0)


@pytest.mark.parametrize("timestamp", [True, "1", float("-inf")])
def test_buffer_rejects_non_numeric_or_boolean_timestamp(timestamp: object) -> None:
    with pytest.raises(ValueError, match="timestamp"):
        FrameBuffer().push(frame(), timestamp)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"target_fps": 0}, "target_fps"),
        ({"target_fps": True}, "target_fps"),
        ({"max_buffer_len": 1}, "max_buffer_len"),
        ({"max_buffer_len": False}, "max_buffer_len"),
    ],
)
def test_dxcam_constructor_rejects_invalid_configuration(
    kwargs: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        DXcamCapture(camera_factory=lambda **_: FakeCamera(), **kwargs)  # type: ignore[arg-type]


def test_dxcam_rejects_second_start_and_invalid_frame_pairs() -> None:
    camera = FakeCamera()
    source = DXcamCapture(camera_factory=lambda **_: camera)  # type: ignore[arg-type]
    source.start()
    with pytest.raises(CaptureError, match="already running"):
        source.start()
    for result in (("bad",), (frame(), True), (frame(), float("nan"))):
        camera.result = result
        with pytest.raises(CaptureError):
            source.read()
    source.release()


def test_dxcam_returns_none_when_camera_has_no_new_frame() -> None:
    camera = FakeCamera()
    source = DXcamCapture(camera_factory=lambda **_: camera)  # type: ignore[arg-type]
    source.start()
    assert source.read() is None
    source.release()


def test_dxcam_context_manager_starts_and_releases_camera() -> None:
    camera = FakeCamera()
    source = DXcamCapture(camera_factory=lambda **_: camera)  # type: ignore[arg-type]
    with source as active:
        assert active is source
        assert camera.start_kwargs is not None
    assert camera.released
    with pytest.raises(CaptureError, match="released"):
        source.read()


def test_dxcam_uses_default_factory_when_none_is_injected(monkeypatch) -> None:
    import sys
    from types import SimpleNamespace

    camera = FakeCamera()
    calls: list[dict[str, Any]] = []

    def create(**kwargs: Any) -> FakeCamera:
        calls.append(kwargs)
        return camera

    monkeypatch.setitem(sys.modules, "dxcam", SimpleNamespace(create=create))
    source = DXcamCapture()
    assert calls == [{"output_color": "BGR", "max_buffer_len": 8}]
    source.release()


def test_buffer_rejects_non_array_frame_type() -> None:
    with pytest.raises(TypeError, match="NumPy ndarray"):
        FrameBuffer().push("not an ndarray", 1.0)  # type: ignore[arg-type]
