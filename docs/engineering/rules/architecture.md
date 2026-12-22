# Architecture Rules

**Loading:** Conditional — load when adding/moving modules, changing public contracts, storage, dependencies, concurrency/lifecycle, security-sensitive execution, or existing ADRs.  
**Enforcement:** Import boundaries are tool-enforced by `tests/test_architecture.py`; design quality and ADR compliance are review-enforced.

## Before Changing Architecture

1. Read `docs/architecture.md` and all files in `docs/adr/`.
2. Confirm the change is consistent with accepted ADRs. If it conflicts, stop and propose a superseding ADR for human approval.
3. Identify every affected module, public symbol, test, and spec.

## Mandatory Architectural Review Triggers

Human architectural approval is required before implementation when a change touches:

- module boundaries or the package export surface (`src/alrm/__init__.py`, `types.py`, `errors.py`, `service.py`);
- public interfaces, CLI command contracts, or `--json` schemas;
- persistence and storage (`AlarmStore`, `JsonAlarmStore`, locking, atomicity, file format);
- dependency direction or adding runtime dependencies;
- core domain scheduling invariants (timezone resolution, DST, rollover, state machine);
- concurrency and lifecycle management (`watch` loop, signals, cross-process reload);
- security-sensitive operations (`--notify`, `--exec`, path handling);
- any accepted ADR.

## Dependency Rules (Enforced in CI)

- `alrm.cli` may import `alrm.service`, `alrm.types`, `alrm.errors`, and its own submodules; never `alrm.internal`.
- `alrm.internal` must never import `alrm.cli` or `alrm.service`.
- `alrm.types` and `alrm.errors` must not import `alrm.internal`, `alrm.service`, or `alrm.cli`.
- `alrm.service` must not import `alrm.cli`.
- No module under `src/alrm/` may import a third-party package.

## ADRs

- Location: `docs/adr/ADR-NNN-short-title.md`, using `docs/adr/TEMPLATE.md`.
- Required fields: ID and title, status, context, problem, considered alternatives, decision, consequences, related specs/implementation references.
- Statuses: `Proposed`, `Accepted`, `Superseded by ADR-XXX`, `Deprecated`.
- Naming rule: decisions that alter a boundary or invariant get an ADR; small internal choices do not.

## Simplicity

- Do not add architecture frameworks, dependency-injection containers, or generic event systems.
- Protocols are for real side-effect seams (`Clock`, `Sleeper`, `Notifier`, `AlarmStore`), not for every class.
- Keep the CLI thin and the service explicit.
