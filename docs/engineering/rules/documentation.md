# Documentation Rules

**Loading:** Conditional — load when editing PRD, specs, ADRs, README, architecture docs, or public API docs.  
**Enforcement:** PR template and review enforce completeness; no automated doc linter is configured.

## Sources of Truth

- **PRD (`docs/prd.md`):** problem, personas, use cases, high-level requirements (`FR-*`), and non-goals.
- **Feature specs (`docs/specs/SPEC-NNN-*.md`):** detailed contracts, acceptance criteria (`AC-*`), state transitions, edge cases, and test requirements. Use `docs/specs/TEMPLATE.md`.
- **ADRs (`docs/adr/ADR-NNN-*.md`):** architectural decisions that alter boundaries, storage, contracts, concurrency, or security. Use `docs/adr/TEMPLATE.md`.
- **Architecture (`docs/architecture.md`):** current structure and invariants; must reflect accepted ADRs.
- **Traceability (`docs/traceability.md`):** links requirements, specs, ADRs, modules, tests, and PRs.
- **README:** user-facing installation and usage; added in the release PR.

## Rules

1. **Specs before code.** A feature PR cites an approved `SPEC-NNN`. If behavior changes during implementation, update and re-approve the spec rather than drifting.
2. **Keep docs truthful.** Update affected docs and traceability in the same PR as the behavior change.
3. **No redundant comments or docstrings.** Public contracts may document non-obvious invariants and *why* decisions exist; do not restate parameter names.
4. **Use identifiers consistently.** `FR-*`, `AC-NNN.n`, `SPEC-NNN`, `ADR-NNN` must match across PRD, specs, ADRs, traceability, PR body, and tests.
5. **Keep links relative and working.** Do not reference local absolute paths in committed docs.
6. **Preserve approved decisions.** Evolve plans and specs incrementally; record conflicts and trade-offs instead of silently rewriting history.
7. **Governance edits are reviewed.** Changes to `AGENTS.md`, `docs/engineering/rules/*`, or accepted ADRs require dedicated human review.
