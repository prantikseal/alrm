# AGENTS.md

Canonical entry point for all AI agents and human contributors. Read this file before acting in this repository.

## Project

`alrm` is a dependency-free Python 3.11+ CLI alarm clock. It has no web UI and no database.

- Engineering plan and six-PR roadmap: `docs/plan.md`
- Product requirements: `docs/prd.md`
- Architecture and dependency rules: `docs/architecture.md`
- Accepted/proposed decisions: `docs/adr/`
- Feature specifications and template: `docs/specs/`
- Requirement-to-code traceability: `docs/traceability.md`
- Reusable governance blueprint: `docs/engineering/constitution.md`

Public contract lives at `src/alrm/{types,errors,service}.py`. Implementation lives in `src/alrm/internal/`. The CLI is a thin adapter in `src/alrm/cli/`.

## Mandatory Engineering Principles

1. **Specification before implementation:** do not write feature code without an approved `SPEC-NNN`.
2. **Architecture before significant changes:** read `docs/architecture.md` and `docs/adr/` before modifying structure.
3. **Understand existing code first:** inspect relevant modules, specs, and tests before proposing edits.
4. **No unnecessary abstractions:** prefer explicit, well-named modules over speculative frameworks.
5. **No duplicated business logic:** domain rules live in the service/internal layer; `cli/` stays thin.
6. **No unrelated refactoring:** each PR addresses one logical change.
7. **No undocumented architectural changes:** boundary, storage, contract, or security changes require an ADR.
8. **No silent public API changes:** update specs and tests when public behavior changes.
9. **No fake tests:** assert real state, timestamps, transitions, and failure paths.
10. **No unverified assumptions:** check files and behavior; ask when requirements are ambiguous.
11. **No claiming completion without verification:** run required checks and report actual results.
12. **No bypassing quality gates:** formatting, linting, typing, tests, and the PR checklist are mandatory.

## Agent Operating Protocol

For every non-trivial task:

1. Read this file, applicable rules, `docs/prd.md`, the target `SPEC-NNN`, `docs/architecture.md`, and relevant ADRs.
2. Inspect existing implementation and tests; perform impact analysis.
3. Check architectural implications against `docs/architecture.md` and ADRs.
4. Propose an implementation plan (files, changes, verification).
5. Obtain required approvals (spec, architecture) before writing feature code.
6. Implement only the approved scope; keep types strict and comments limited to *why*.
7. Write and run Given/When/Then tests, including edge cases and failures.
8. Verify every acceptance criterion in the spec and update `docs/traceability.md`.
9. Run all verification commands below.
10. Perform a line-by-line self-review of `git diff`; remove debug code and dead code.
11. Complete the PR template and produce a delivery report with exact commands and results.
12. Stop for human review at PR checkpoints; never merge PRs.

## Rule Discovery

Always load these rules:

| Rule | Scope |
|---|---|
| `docs/engineering/rules/core-engineering.md` | Naming, functions, comments, dead code, simplicity |
| `docs/engineering/rules/git-and-pr.md` | Branches, commits, PR template, self-review |
| `docs/engineering/rules/testing.md` | Given/When/Then naming, determinism, failure paths |

Load these when the task touches the relevant area:

| Rule | Load when |
|---|---|
| `docs/engineering/rules/architecture.md` | Modules, boundaries, public contracts, storage, concurrency |
| `docs/engineering/rules/error-handling.md` | Domain errors, CLI output, exit codes |
| `docs/engineering/rules/security.md` | Subprocesses, paths, filesystem, user-controlled input |
| `docs/engineering/rules/observability.md` | CLI output, JSON events, long-running loops |
| `docs/engineering/rules/documentation.md` | PRD, specs, ADRs, README, docs |
| `docs/engineering/rules/dependencies.md` | `pyproject.toml`, lockfile, CI |

Each rule file states whether it is tool-enforced, review-enforced, or instruction-guided.

## Approval Boundaries

Human approval is mandatory before:

- implementing a feature whose `SPEC-NNN` is not approved;
- changing module boundaries, public contracts, storage, dependencies, concurrency, security-sensitive execution, or accepted ADRs;
- editing `AGENTS.md`, engineering rules, or governance files (propose in a delivery report or separate reviewed PR);
- merging any pull request.

Coding agents must not redefine requirements or relax acceptance criteria to fit an implementation. If a spec is ambiguous, conflicting, or infeasible, stop and report the issue with options.

## Verification Commands

Run from the repository root before opening or updating a PR:

```sh
uv sync --locked
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run pytest -v
```

`pytest` includes `tests/test_architecture.py`, which enforces import boundaries with stdlib `ast`.

## Current Scope

PR 1 establishes the engineering foundation only: governance, PRD, architecture, ADRs, templates, package metadata, smoke test, architecture check, and CI. Feature implementation starts in PR 2 after `SPEC-001` is approved; `SPEC-002` and `SPEC-003` are written before PR 3 and PR 5 respectively.
