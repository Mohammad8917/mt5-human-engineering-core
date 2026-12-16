# Engineering baseline

## Initial quality gates

Every pull request is expected to pass the Windows CI matrix for Python 3.11,
3.12, 3.13, and 3.14.5. The bootstrap gates are Ruff lint, Ruff formatting,
MyPy strict type checking, Pytest, and building the distributable package.

These gates establish a starting point. They do not, by themselves, establish
production readiness, application correctness, security assurance, or
compatibility with a running MetaTrader 5 terminal.

## Safety boundary

The eventual application must remain human-operated. Automated order execution
must remain disabled, and human confirmation must remain mandatory for any
trade-related action. The core must not use the MetaTrader5 Python package or
an MQL5 bridge as its control channel. Desktop interaction is to be performed
through visible UI, screen capture, mouse, and keyboard, subject to explicit
safety controls and tests.

## Evidence policy

A capability is verified only by reproducible tests or direct runtime evidence.
Configuration, documentation, a test plan, or a green lint result alone is not
proof that a runtime capability works.
