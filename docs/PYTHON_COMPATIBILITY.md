# Python compatibility contract

The declared support range is Python 3.11 through the Python 3.14 series
(`>=3.11,<3.15`). The Windows CI matrix explicitly exercises Python 3.11,
3.12, 3.13, and 3.14.5.

A `requires-python` declaration and classifiers are metadata, not proof of
runtime compatibility. Compatibility is considered verified only for a
matrix entry whose complete CI job passes on Windows. Do not claim support
for a version based only on successful installation or metadata.

When changing dependencies, verify that each dependency provides compatible
Windows distributions or a supported source build for every matrix version.
`uv.lock` must be generated and checked with uv after the initial dependency
set is reviewed; it must never be copied from another repository or edited by
hand.
