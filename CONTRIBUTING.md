# Contributing

## Development setup

Use Python 3.13 as the default local development interpreter. The supported
runtime range is Python 3.11 through 3.14, with Windows CI explicitly testing
3.11, 3.12, 3.13, and 3.14.5.

Install the project and development tools:

```powershell
python -m pip install -e ".[dev]"
```

## Required checks

Run before proposing a change:

```powershell
python -m ruff check .
python -m ruff format --check .
python -m mypy
python -m pytest
python -m build
```

Do not describe a check as passing unless its command completed successfully
and the output is available.

## Third-party code

Do not copy code or configuration from another project without checking its
license and recording its exact source and modifications in
`docs/SOURCE_ATTRIBUTION.md`.
