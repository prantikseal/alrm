## Description and Why

<!-- A few sentences describing the overall goal of this PR and why it is needed. Explain what changed and what was deliberately not changed. -->
<!-- Link requirements, specs, and ADRs: FR-*, SPEC-*, ADR-*. -->

## API / Database / Storage Changes

<!-- Document any public CLI/API/JSON contract changes and any storage/schema changes. Write "None" explicitly if there are none. -->

- Public contract changes:
- Database / storage changes:

## Screenshots

<!-- Required for visual changes. For CLI-only PRs, include terminal output/snippets or write "Not applicable (CLI text output captured under Manual tests)." -->

## Tests

### Automated test cases added

<!-- List each new or changed test and the behavior/acceptance criterion it verifies. -->

-

### Manual test cases run

<!-- For each manual test, give exact commands and observed output. -->

```sh
# command
# observed output
```

## Specification and Architecture

- Requirements / specs:
- ADRs referenced or added:
- Traceability updated (`docs/traceability.md`):
- Architecture boundary impact:

## Quality Gates

- [ ] **G1 Specification approval** — approved `SPEC-NNN` exists before implementation (feature PRs), or not applicable (foundation/docs PR).
- [ ] **G2 Architectural approval** — no conflict with accepted ADRs; required ADR exists if boundaries/contracts/storage/dependencies/security changed.
- [ ] **G3 Implementation verification** — every acceptance criterion verified and mapped to code/tests.
- [ ] **G4 Automated testing** — `uv run pytest -v` passes locally (includes `tests/test_architecture.py`).
- [ ] **G5 Static analysis and types** — `uv run ruff format --check .`, `uv run ruff check .`, and `uv run mypy src tests` pass.
- [ ] **G6 Architecture conformance** — import boundaries and zero third-party runtime imports verified by CI.
- [ ] **G7 Documentation and traceability** — docs, traceability, and all PR template sections completed.
- [ ] **G8 Human review and merge** — PR is ready for human review; merge is left to the reviewer.

## Self-Review Checklist

- [ ] Line-by-line self-review of `git diff` completed.
- [ ] Tests added/updated; no fake tests; existing tests pass.
- [ ] Debug code, dead code, commented-out code, and `# TODO` clutter removed.
- [ ] Comments explain *why*, not *what*.
- [ ] No unrelated refactoring or scope creep.
- [ ] Commits use semantic `type: imperative summary` (<=50 chars).
- [ ] `docs/traceability.md` updated (or not applicable for docs-only foundation PR, with reason).

## Known Limitations / Follow-ups

<!-- Honest list of limitations, deferred items, or governance proposals. Write "None" if none. -->
