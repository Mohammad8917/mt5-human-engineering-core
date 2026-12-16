# Source attribution and reuse register

No third-party application source files have been copied into this repository
in the bootstrap commit.

Candidate references reviewed for engineering patterns:

- `pywinauto/pywinauto`: Windows UI automation API and mouse/keyboard testing
  patterns. Prefer the maintained package as a dependency if selected; do not
  copy its implementation.
- `astral-sh/uv` documentation: project metadata and lockfile workflow.
- `pytest` documentation: test configuration and test organization.
- `actions/setup-python` documentation: Windows/Python CI matrix pattern.

Before importing or adapting any third-party code, record the exact upstream
repository, commit or release, file paths, license, copyright notices,
modifications, and local tests here. No upstream license is assumed or granted
by this register. This file is not a substitute for legal review.
