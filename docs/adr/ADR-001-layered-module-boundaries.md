# ADR-001: Root Public Contract, Internal Implementation, and Thin CLI Layering

- **Status:** Proposed (accept on PR 1 merge)
- **Date:** 2026-12-22
- **Deciders:** Prantik Kumar Seal (project owner)
- **Related references:** FR-1–FR-6, SPEC-001, SPEC-002, SPEC-003, `src/alrm/{types,errors,service}.py`, `src/alrm/internal/`, `src/alrm/cli/`, `tests/test_architecture.py`, PR 1

## Context

`alrm` is a small Python CLI, but Better's backend architecture pattern (the module layout shown in the Backend Architecture Loom) separates the public module contract (`types`, `errors`, `service`) from private internals (`store`, `reader`, `writer`, `util`) and from the transport layer. The CLI is the transport layer here, analogous to routes/views. The project also needs a CI-enforced boundary so future feature PRs do not turn into one large script that mixes argparse, domain rules, and file persistence.

## Problem

How should `alrm` be structured so domain scheduling logic is testable without the CLI, public contracts remain explicit, and internals can change without leaking into callers?

## Considered Alternatives

### Alternative 1: Single-file CLI script

- Summary: One `alrm.py` module containing argparse handlers, time parsing, state transitions, and JSON file I/O.
- Pros: Least initial code and fastest to prototype.
- Cons: Mixes transport, domain, and persistence concerns; unit tests must invoke the CLI or reach into private helpers; increases the risk of duplicated logic and broken windows as commands are added.

### Alternative 2: Flat package without an internal boundary

- Summary: A package containing `cli.py`, `service.py`, `store.py`, `util.py` all equally importable.
- Pros: Simple module count; moderate separation of concerns.
- Cons: No explicit public contract; callers and CLI can import store/util directly, creating hidden coupling and making later storage changes risky.

### Alternative 3: Root contract + `internal/` + thin `cli/` (chosen)

- Summary: Public `types.py`, `errors.py`, and `service.py` at the package root; private implementations in `internal/`; `cli/` only wires argparse to the service and formats results.
- Pros: Mirrors Better's backend module shape; domain tests depend only on the public service/types/errors; store can be replaced behind the `AlarmStore` protocol without touching CLI; clear ownership per file.
- Cons: More files than a single script for a small tool; requires an explicit import rule and a check to prevent drift.

## Decision

Adopt Alternative 3 with these binding rules:

- `src/alrm/types.py` holds `Alarm`, `AlarmStatus`, `ErrorCode`, and side-effect protocols (`Clock`, `Sleeper`, `Notifier`, `AlarmStore`).
- `src/alrm/errors.py` holds `AppError` and typed subclasses.
- `src/alrm/service.py` exposes `AlarmService` as the only implementation boundary the CLI may call.
- `src/alrm/internal/` holds `store.py`, `reader.py`, `writer.py`, and `util.py`; these are private implementation details.
- `src/alrm/cli/` holds `parser.py`, `handlers.py`, `presenter.py`, `notifier.py`, and `__init__.py`; it parses arguments, calls `AlarmService`, formats output, and maps `AppError` to exit codes.
- `alrm.cli` may import only `alrm.service`, `alrm.types`, `alrm.errors`, and its own submodules. It must never import `alrm.internal`.
- `alrm.internal` must never import `alrm.cli` or `alrm.service`.
- `alrm.types` and `alrm.errors` must not import `alrm.internal`, `alrm.service`, or `alrm.cli`.
- `alrm.service` must not import `alrm.cli`.
- `tests/test_architecture.py` enforces these rules using stdlib `ast` in CI.
- Do not add a dependency-injection container or generic framework; constructor parameters are the injection mechanism.

## Consequences

- **Positive:** Domain and store tests are fast and CLI-independent; the CLI has no business rules to diverge; public API surface is explicit; matches Better backend mental model at an appropriate scale.
- **Negative / trade-offs:** Slightly more files and imports than a single script; contributors must respect the boundary rather than taking shortcuts into `internal/`.
- **Invariants created:** Dependency direction above is a CI-enforced contract. Changing it requires a superseding ADR.
- **Deferred / follow-up:** Concrete method and field signatures are specified in `SPEC-001` and `SPEC-002`, not here.

## Related Specifications and Implementation

- Requirements: FR-1 through FR-6
- Specifications: SPEC-001, SPEC-002, SPEC-003
- Modules: `src/alrm/types.py`, `src/alrm/errors.py`, `src/alrm/service.py`, `src/alrm/internal/*`, `src/alrm/cli/*`
- Tests: `tests/test_architecture.py` and feature test suites added in PRs 2–5
