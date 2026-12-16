# Third-party source and dependency attribution

This register records upstream components selected for the project. The project
consumes the upstream distributions at exact versions; it does not copy,
rename, or claim authorship of their implementation files. The upstream source
repositories and their license notices remain authoritative.

## Approved runtime dependencies

| Component | Exact distribution | Upstream source | License | Intended use |
|---|---|---|---|---|
| DXcam | `dxcam==0.3.0` | https://github.com/ra1nty/DXcam/tree/de356cb5a39f50645d495c522fabb03e984728e7 | MIT | Continuous Windows desktop capture using the Desktop Duplication API |
| pywinauto | `pywinauto==0.6.9` | https://github.com/pywinauto/pywinauto/tree/0.6.9 | BSD-3-Clause | Native Windows UI interaction, application/window discovery, keyboard and mouse control |
| OpenCV Python | `opencv-python-headless==5.1.0.95` | https://github.com/opencv/opencv-python/tree/95 | Wrapper: MIT; OpenCV native library: Apache-2.0 | Image processing and computer vision; headless build avoids adding OpenCV GUI facilities |
| RapidOCR | `rapidocr==3.10.1` | https://github.com/RapidAI/RapidOCR/tree/v3.10.1 | Apache-2.0 for source and models registered in upstream model registry; dictionaries/fonts are separately licensed | Text detection, orientation classification and recognition from screenshots |
| ONNX Runtime | `onnxruntime==1.24.4` | https://github.com/microsoft/onnxruntime/tree/v1.24.4 | MIT | CPU inference engine for RapidOCR ONNX models |

## Compatibility and evidence status

- The project targets CPython 3.11, 3.12, 3.13, and exactly 3.14.5 on Windows.
- DXcam 0.3.0 is an upstream Beta release, not a production-maturity claim.
  PyPI publishes Windows x86-64 wheels for CPython 3.11, 3.12, 3.13, and
  3.14, with PyPI provenance attestations and Trusted Publishing. This supports
  installation compatibility and artifact-origin verification, not proof of
  capture correctness or reliability on this project's MT5 setup.
- DXcam uses Windows desktop-capture APIs. Its continuous capture behavior,
  target-FPS stability, resource usage, frame freshness, behavior with
  occluded/minimized MT5 windows, multi-monitor handling, and shutdown/restart
  behavior must be validated on controlled Windows systems before production
  acceptance. CI import checks do not exercise a real desktop capture session.
- OpenCV 5.1.0.95 publishes Windows x86-64 ABI3 wheels, including a wheel
  usable across the selected CPython versions. PyPI currently reports no
  provenance attestation for these release files; the generated uv lock must
  record artifact hashes, and this residual provenance limitation remains open.
- pywinauto 0.6.9 is the latest stable release exposed by its GitHub releases
  endpoint. Its release classifiers do not declare modern Python versions
  beyond 3.7. Therefore, its installation/import in the four-version Windows
  CI matrix is a compatibility gate, not proof of full GUI behavior. The
  upstream 1.0.0b1 is a prerelease and is deliberately not selected as the
  production dependency.
- RapidOCR 3.10.1 publishes a universal Python wheel and declares a broad
  Python range, but its classifiers stop at Python 3.13. ONNX Runtime 1.24.4
  publishes Windows x86-64 wheels for CPython 3.11 through 3.14. These facts
  support a compatibility candidate, not a claim of verified Python 3.14.5
  behavior. The Windows CI matrix must pass before compatibility is accepted.
- PyPI reports no provenance attestation for RapidOCR 3.10.1 or ONNX Runtime
  1.24.4. Exact artifact hashes in uv.lock improve integrity and repeatability,
  but do not prove the build or publishing origin. This residual supply-chain
  risk remains open and must not be described as resolved.
- RapidOCR's upstream model-license notice covers model artifacts registered
  in its default model registry under Apache-2.0. It explicitly excludes
  dictionaries, fonts, third-party sample images, inference runtimes, and
  unrelated assets; these require their own license review. This project uses
  the default bundled ONNX models only and must not silently add unreviewed
  language dictionaries, fonts, or alternative models.
- RapidOCR 3.10 lazily loads models on first inference. The package wheel
  bundles the default small detection, orientation-classification, and
  recognition models, so the intended default inference path does not require
  model downloads at test/runtime. This must be verified against the locked
  wheel contents and runtime behavior.
- CI import smoke checks validate package availability only. A successful
  dependency installation is not proof of capture correctness, OCR accuracy,
  bounding-box quality, latency, memory behavior, or recognition on real
  MetaTrader 5 screenshots. Those require dedicated, deterministic evaluation
  and controlled Windows desktop integration tests.

## License and redistribution notes

- Preserve the complete MIT notice for DXcam and the complete BSD-3-Clause
  notice for pywinauto whenever their source or binary distributions are
  redistributed.
- OpenCV's Python packaging scripts are MIT-licensed; OpenCV itself is
  Apache-2.0. The wheel also contains third-party binaries with their own
  notices. Review the upstream `LICENSE-3RD-PARTY.txt` and package contents
  before redistributing a bundled application.
- RapidOCR's upstream source license is Apache-2.0. Retain the license and
  applicable copyright/NOTICE material when redistributing its code or models.
  Do not assume its dictionary/font assets inherit the model license.
- ONNX Runtime is MIT-licensed. Preserve its license notice when redistributing
  its binaries.
- Exact dependency pins and uv lock hashes improve repeatability; they do not
  replace vulnerability review, artifact provenance verification, or license
  review of transitive dependencies.

## Architecture restrictions

These dependencies are infrastructure only. They do not authorize or introduce:

- MetaTrader5 Python API control or an MQL5 bridge;
- automated order placement or modification;
- custom chart rendering instead of native MetaTrader chart tools;
- unattended trading.

The project contract remains:
`automated_order_execution = false` and
`human_confirmation_required = true`.

## Upstream references

- DXcam 0.3.0 source and release: https://github.com/ra1nty/DXcam/tree/de356cb5a39f50645d495c522fabb03e984728e7
- DXcam PyPI release and provenance: https://pypi.org/project/dxcam/0.3.0/
- pywinauto 0.6.9 release: https://github.com/pywinauto/pywinauto/releases/tag/0.6.9
- OpenCV Python 5.1.0.95 release: https://github.com/opencv/opencv-python/releases/tag/95
- OpenCV Python package licensing: https://github.com/opencv/opencv-python#licensing
- RapidOCR 3.10.1 release: https://github.com/RapidAI/RapidOCR/releases/tag/v3.10.1
- RapidOCR model licensing and attribution: https://github.com/RapidAI/RapidOCR/blob/v3.10.1/python/MODEL_LICENSES.md
- ONNX Runtime 1.24.4 release: https://github.com/microsoft/onnxruntime/releases/tag/v1.24.4
