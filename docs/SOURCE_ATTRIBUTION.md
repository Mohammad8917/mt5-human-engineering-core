# Third-party source and dependency attribution

This register records upstream components selected for the project. The project
consumes the upstream distributions at exact versions; it does not copy,
rename, or claim authorship of their implementation files. The upstream source
repositories and their license notices remain authoritative.

## Approved runtime dependencies

| Component | Exact distribution | Upstream source | License | Intended use |
|---|---|---|---|---|
| pywinauto | `pywinauto==0.6.9` | https://github.com/pywinauto/pywinauto/tree/0.6.9 | BSD-3-Clause | Native Windows UI interaction, application/window discovery, keyboard and mouse control |
| MSS | `mss==10.2.0` | https://github.com/BoboTiG/python-mss/tree/v10.2.0 | MIT | Screen and monitor capture |
| OpenCV Python | `opencv-python-headless==5.1.0.95` | https://github.com/opencv/opencv-python/tree/95 | Wrapper: MIT; OpenCV native library: Apache-2.0 | Image processing and computer vision; headless build avoids adding OpenCV GUI facilities |

## Compatibility and evidence status

- The project targets CPython 3.11, 3.12, 3.13, and exactly 3.14.5 on Windows.
- MSS 10.2.0 declares CPython 3.10+ and Python 3.14 support in its upstream
  project metadata.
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
- CI import smoke checks validate package availability only. Real interaction
  with supported Windows controls and the target MetaTrader 5 terminal still
  requires dedicated integration tests on a controlled Windows desktop.

## License and redistribution notes

- Preserve the complete BSD-3-Clause notice for pywinauto and the complete MIT
  notice for MSS whenever their source or binary distributions are redistributed.
- OpenCV's Python packaging scripts are MIT-licensed; OpenCV itself is
  Apache-2.0. The wheel also contains third-party binaries with their own
  notices. Review the upstream `LICENSE-3RD-PARTY.txt` and package contents
  before redistributing a bundled application.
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

- pywinauto 0.6.9 release: https://github.com/pywinauto/pywinauto/releases/tag/0.6.9
- MSS 10.2.0 release: https://github.com/BoboTiG/python-mss/releases/tag/v10.2.0
- OpenCV Python 5.1.0.95 release: https://github.com/opencv/opencv-python/releases/tag/95
- OpenCV Python package licensing: https://github.com/opencv/opencv-python#licensing
