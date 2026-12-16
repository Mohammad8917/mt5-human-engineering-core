from __future__ import annotations

import sys

from mt5_human_engineering_core import __version__


def test_package_exposes_semantic_version() -> None:
    assert __version__ == "0.1.0"


def test_runtime_is_inside_declared_python_support_range() -> None:
    assert sys.version_info >= (3, 11)
    assert sys.version_info < (3, 15)
