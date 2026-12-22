# Dependency and Tooling Rules

**Loading:** Conditional — load when editing `pyproject.toml`, `uv.lock`, CI workflows, or considering a new package.  
**Enforcement:** Zero third-party runtime imports are tool-enforced by `tests/test_architecture.py`; dependency additions are review-enforced.

## Runtime Dependencies

- `alrm` must keep **zero third-party runtime dependencies** in v1 using Python 3.11+ standard library modules (`argparse`, `zoneinfo`, `dataclasses`, `json`, `fcntl`, `tempfile`, `signal`, `subprocess`, `shlex`).
- Adding any runtime dependency requires human approval and an ADR explaining the need, alternatives, maintenance, and security impact.
- The build backend (`hatchling`) is build-time only and not a runtime dependency.

## Development Dependencies

- Keep dev tooling minimal: `pytest`, `ruff`, and `mypy` in the `dev` dependency group.
- Commit `uv.lock` for reproducible installs. CI installs with `uv sync --locked`.
- Do not add formatters, linters, type checkers, test frameworks, or architecture tools beyond the approved stack without approval.
- Pin Python target compatibility at `>=3.11`; CI tests 3.11, 3.12, and 3.13.

## Evaluation Checklist for Any New Package

1. Is the capability impossible or unreasonable with the standard library?
2. Is the package maintained, licensed compatibly, and free of known critical vulnerabilities?
3. Can its behavior be isolated behind a small protocol or adapter?
4. Does the benefit justify the added install, supply-chain, and maintenance surface?

## CI Rules

- CI must run locked dependency installation, `ruff format --check`, `ruff check`, `mypy src tests`, and `pytest -v`.
- Changes to quality gates are governance changes and require dedicated review.
