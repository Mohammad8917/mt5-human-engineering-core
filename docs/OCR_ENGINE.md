# OCR engine selection and verification

## Selected upstream components

The initial OCR integration uses the official RapidOCR 3.x line:

- `rapidocr==3.10.1`
- `onnxruntime==1.24.4` (CPU execution provider)
- RapidOCR default PP-OCRv6 small detection and recognition models, plus the
  bundled PP-OCRv4 mobile text-line orientation classifier.

The application consumes the upstream packages; it does not fork or copy
RapidOCR implementation files. OpenCV is already a pinned project dependency
and RapidOCR 3.10+ uses the headless OpenCV distribution.

Upstream references:

- https://github.com/RapidAI/RapidOCR/tree/v3.10.1
- https://github.com/RapidAI/RapidOCR/blob/v3.10.1/python/MODEL_LICENSES.md
- https://github.com/microsoft/onnxruntime/tree/v1.24.4

## Runtime contract

- OCR inference is local and CPU-based by default.
- The default small ONNX models are bundled with the RapidOCR wheel.
- Tests must not download models, dictionaries, fonts, or images at runtime.
- The selected dependency pins are exact; the generated uv lock must include
  hashes for every resolved distribution.
- OCR output must preserve text, confidence scores, and quadrilateral boxes.
- OCR is an observation component only. It must not issue mouse/keyboard input,
  place or modify orders, or bypass human confirmation.
- No MT5 Python API or MQL5 bridge is introduced.

## Project adapter contract

`src/mt5_human_engineering_core/ocr.py` is a narrow integration adapter over
the pinned upstream RapidOCR package; it does not reimplement detection or
recognition. It accepts only non-empty uint8 BGR NumPy images and returns
immutable observations containing text, confidence, quadrilateral coordinates,
image dimensions, and elapsed time.

The adapter validates collection alignment, box shape and finite coordinates,
confidence bounds, and elapsed-time validity. Empty detections are represented
as an empty observation. Calls through one engine instance are serialized to
avoid assuming concurrent inference safety from the upstream backend. Invalid
inputs fail before inference; malformed backend output raises
`OCREngineError`.

NumPy is declared as a direct, exact runtime dependency because the public
adapter contract accepts and validates NumPy arrays. This adapter is
observation-only: it has no desktop input, window-control, or trading API.

## Current automated verification

`tests/test_rapidocr_engine.py` creates a deterministic high-contrast image
in memory, runs the actual RapidOCR detector and recognizer with the CPU
inference provider, and checks:

1. the known token `XAUUSD` is recognized;
2. text, confidence and bounding-box collections are present and aligned;
3. all confidence values are within the valid [0, 1] range.

The test is included in the Windows CI matrix for Python 3.11, 3.12, 3.13,
and exactly 3.14.5. A successful CI run is required before claiming that this
integration works across the supported matrix.

This synthetic regression test is necessary but not sufficient for production
acceptance. It does not establish accuracy on real MT5 screenshots, small
toolbar labels, anti-aliased chart text, different DPI scales, dark/light
themes, Persian/RTL text, or noisy/partially occluded UI elements.

## Required next validation before production use

Build a versioned, license-cleared MT5 screenshot corpus with ground-truth
annotations for at least:

- symbol and timeframe labels;
- bid/ask and OHLC values;
- chart object names and dialog labels;
- toolbar/menu text and numeric values;
- different window sizes, DPI scaling, themes, and chart zoom levels.

Measure character error rate (CER), word error rate (WER), field-level exact
match, bounding-box intersection-over-union, confidence calibration, cold
start, warm latency, peak memory, and failure/empty-output rates. Report
results per field and per display condition; do not hide failures in an
aggregate accuracy percentage.

Compare the selected engine against at least one independent OCR baseline on
the same frozen corpus. A model change is accepted only when the benchmark
shows a meaningful improvement without unacceptable regression in latency,
memory, compatibility, or licensing.

## Candidate not selected for production pin

RapidOCRLite 5.0.0a18 is a newer native C++ implementation with Windows wheels
for the four target CPython minor versions and published claims of faster CPU
inference. It is currently an alpha prerelease, uses the same Python import
namespace as RapidOCR, and must not be installed alongside the official
RapidOCR distribution. It remains a benchmark candidate only; it is not added
to this environment until its release maturity, API compatibility, license
inventory, wheel provenance, and behavior on the project's MT5 corpus are
independently accepted.

## Supply-chain caveat

PyPI reports no provenance attestation for the selected RapidOCR 3.10.1 and
ONNX Runtime 1.24.4 files. The lockfile hashes protect against unexpected
artifact changes relative to the lock, but they do not prove who built or
uploaded those artifacts. This limitation remains open.
