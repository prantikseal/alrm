# Reusable Engineering Constitution & Agent Operating System

> **Scope:** Project-agnostic governance blueprint for human contributors and AI coding agents.  
> **Usage:** Installed at repository root as `AGENTS.md` + modular rule files in `docs/engineering/rules/`.  
> **Companion Document:** Project-specific implementation plans (in this repository: [`docs/plan.md`](../plan.md)) reference this constitution without merging project roadmaps into governance rules. This published copy normalizes only that link; the reusable governance rules are unchanged.

---

## 1. Core Philosophy & Principles

This constitution operationalizes high-craft, product-minded software engineering (aligned with the Better Engineering Handbook: *Code Quality Obsessed*, *Clean Code*, *Type Safety*, *Broken Window Policy*, and *Product-Minded Ownership*).

### Mandatory Engineering Principles (Non-Negotiable)
1. **Specification before implementation:** No feature code is written without an approved specification (`SPEC-NNN`) containing verifiable acceptance criteria.
2. **Architecture before significant code changes:** Understand and respect existing boundaries before altering structure; escalate boundary changes for architectural review.
3. **Understand existing architecture first:** Read relevant specs, ADRs, and surrounding modules before proposing or writing edits.
4. **No unnecessary abstractions:** Prefer simple, explicit, well-named modules and protocols over speculative frameworks or generic wrappers.
5. **No duplicated business logic:** Keep domain rules in the service/domain layer; transport layers (`cli`, HTTP routes, UI) remain thin adapters.
6. **No unrelated refactoring:** Keep every PR focused on one logical change; avoid drive-by rewrites outside task scope.
7. **No undocumented architectural changes:** Decisions affecting structure, storage, security, or public contracts require an ADR.
8. **No silent public API changes:** Never alter public symbols, CLI flags, error codes, or JSON schemas without updating the spec and tests.
9. **No fake tests:** Tests must assert real domain invariants, state transitions, and failure paths—never tautological mocks.
10. **No unverified assumptions:** Verify file paths, behaviors, edge cases, and dependencies directly; ask when requirements are ambiguous.
11. **No claiming completion without verification:** Never report work done without running required checks and observing actual outputs.
12. **No bypassing quality gates:** Formatting, linting, type checking, tests, architecture conformance, and PR checklists cannot be skipped.

---

## 2. Central `AGENTS.md` & Multi-Agent Discovery

### Canonical Entry Point (`AGENTS.md`)
Keep `AGENTS.md` concise (**target < 150 lines**) so every agent reliably loads it without context bloat. It contains:
1. Repository mission & high-level architecture map (3–5 lines + pointer to `docs/architecture.md`).
2. The 12 Mandatory Engineering Principles.
3. The 12-Step Agent Operating Protocol & Escalation Rules.
4. **Rule Discovery Index** (table mapping always-loaded vs. conditionally-loaded files in `docs/engineering/rules/`).
5. Verification commands (`format`, `lint`, `typecheck`, `test`, `arch-check`).

### Multi-Agent Compatibility (Zero Rule Duplication)
Other tools discover different filenames. Keep **`AGENTS.md` as the single source of truth** and use thin 3–5 line pointer shims (or symlinks where appropriate):
- **`CLAUDE.md` (repo root):** Instructs Claude Code to read and follow `AGENTS.md` and the referenced `docs/engineering/rules/` files before acting.
- **`.github/copilot-instructions.md`:** Instructs GitHub Copilot to follow `AGENTS.md` and `docs/engineering/rules/`.

Never copy rule text into `CLAUDE.md` or `.github/copilot-instructions.md`—duplication creates drift and Broken Windows.

---

## 3. Modular Engineering Rules (`docs/engineering/rules/`)

Rules are split by concern and categorized by **loading policy** and **enforcement mechanism**.

### Rule Loading Matrix
| Rule File | Loading Policy | Core Contents |
|---|---|---|
| `core-engineering.md` | **Always Mandatory** | Naming, single-responsibility functions, "why not what" comments, zero dead code/TODOs, no unnecessary abstractions. |
| `git-and-pr.md` | **Always Mandatory** | Branch naming (`author/type/desc`), imperative semantic commits (`<=50` chars), small single-purpose PRs, mandatory PR template & self-review. |
| `testing.md` | **Always Mandatory** | Given/When/Then test naming, deterministic fake injection (`Clock`/`Sleeper`), testing failure paths, prohibition on fake unit tests. |
| `architecture.md` | **Conditional** (new modules, boundaries, storage, public APIs) | Layering rules, dependency direction, mandatory architectural review triggers, ADR process. |
| `error-handling.md` | **Conditional** (domain errors, CLI/API responses) | Typed `AppError` hierarchy (`code`, status/exit code, user message), structured JSON errors, no swallowed exceptions. |
| `security.md` | **Conditional** (subprocess, OS commands, file paths, user input, auth) | Safe command invocation (`shell=False`, arg lists or explicit quoting), path validation, atomic writes, least privilege. |
| `observability.md` | **Conditional** (CLI output, logging, long-running loops) | Deterministic error codes, clean stdout/stderr separation, structured `--json` / JSONL streams, no sensitive/noisy logs. |
| `documentation.md` | **Conditional** (PRD, specs, README, public APIs) | PRD structure, Spec template rules, keeping docs synced with shipped behavior, avoiding redundant docstrings. |
| `dependencies.md` | **Conditional** (`pyproject.toml`, lockfiles, CI) | Minimizing runtime dependencies, pinning/reproducible dev tooling, license/security review before adding packages. |

### Enforcement Classification (Realism Check)
Writing a rule in Markdown does **not** enforce it. Every rule is classified explicitly:

| Category | Mechanism | Examples |
|---|---|---|
| **Tool-Enforced (CI / Local)** | Automated scripts fail the build | Formatting (`ruff format --check`), lint (`ruff check`), strict types (`mypy --strict`), unit/integration tests (`pytest`), import-boundary AST conformance (`tests/test_architecture.py`). |
| **Review-Enforced (Human / Independent Agent)** | Checked explicitly at PR / Spec / ADR gates | Spec acceptance criteria match implementation, no fake unit tests, ADR justification, PR template completeness, manual smoke-test evidence, no unrelated refactoring. |
| **Instruction-Guided (Agent Discipline)** | Followed by agents via `AGENTS.md` + self-review | Reading specs/ADRs before coding, escalating ambiguity instead of guessing, explaining *why* in PR descriptions, keeping commits atomic. |

---

## 4. Standard Agent Operating Protocol

Every non-trivial task follows this 12-step execution loop:

1. **Understand task & instructions:** Read `AGENTS.md` and applicable `docs/engineering/rules/*`.
2. **Read specs & architecture:** Read `docs/prd.md`, target `SPEC-NNN`, `docs/architecture.md`, and relevant `ADR-*`.
3. **Inspect existing code:** Read target modules and existing tests thoroughly.
4. **Impact analysis:** Identify affected files, public contracts, invariants, and tests.
5. **Check architectural implications:** Determine if mandatory architectural review triggers apply (per `docs/architecture.md` and `docs/engineering/rules/architecture.md`).
6. **Propose implementation plan:** List exact files, changes, and verification steps.
7. **Obtain required approvals:** Confirm Spec approval (`G1`) and Architectural approval (`G2`) before writing feature code.
8. **Implement approved change:** Keep changes minimal, typed, clean, and scoped strictly to the approved spec.
9. **Write & run tests:** Add Given/When/Then tests covering happy paths, edge cases, and failure modes; run full suite.
10. **Verify spec compliance:** Check every `AC-*` in `SPEC-NNN` and update `docs/traceability.md`.
11. **Perform self-review:** Inspect full `git diff`, remove debug artifacts/redundant comments, verify PR template & commit style.
12. **Produce delivery report:** Summarize changes, exact commands & results run, manual verification output, and any conflicts/follow-ups.

### Logical Role Hats (No Unnecessary Multi-Agent Orchestration)
Rather than complex autonomous agent swarms, a single coding agent (or reviewer model) explicitly adopts distinct role perspectives at checkpoints:
- **Specification Hat:** Drafts `SPEC-NNN` with concrete I/O contracts, edge cases, and `AC-*`; never writes application code while drafting.
- **Architecture Reviewer Hat:** Audits proposed designs/diffs against `docs/architecture.md` and `ADR-*`.
- **Implementation Hat:** Writes production code strictly bounded by approved `SPEC-NNN` and `ADR-*`.
- **Testing Hat:** Writes adversarial Given/When/Then tests checking real state and failure paths.
- **Code Review Hat:** Performs line-by-line diff audit against `AGENTS.md` and `git-and-pr.md` before human submission.

### Decision Authority Matrix
| Decision Type | Autonomous (Agent) | Requires Human Approval |
|---|---|---|
| Internal helper refactoring within approved spec/architecture | Yes | No (verified in PR review) |
| Adding tests for edge cases in approved spec | Yes | No |
| Creating or changing `PRD` scope or `SPEC-NNN` acceptance criteria | Draft only | **Yes (before implementation)** |
| Changing public contracts, storage format, dependencies, or ADRs | Propose ADR/change | **Yes (before implementation)** |
| Modifying `AGENTS.md`, `docs/engineering/rules/*`, or CI gates | Propose via report/PR | **Yes (dedicated review)** |
| Merging any PR into `main` | Never | **Yes** |

---

## 5. Spec-Driven & ADR Governance Rules

1. **Mandatory Spec-First:** Implementation tasks must cite `SPEC-NNN`. If no approved spec exists, draft `SPEC-NNN` first and wait for approval.
2. **Ambiguity Escalation:** If a spec is contradictory, incomplete, or technically infeasible, stop and report the exact conflict + options rather than guessing.
3. **ADR Compliance:** Check `docs/adr/` before altering boundaries, storage, concurrency, security-sensitive execution, or public APIs. Conflicting approaches require a superseding ADR proposal before code changes.

---

## 6. Continuous Engineering Improvement

1. **Capture Signals:** Log repeated review comments, escaped bugs, spec ambiguities, or agent anti-patterns in PR retrospectives or issues.
2. **Prefer Automated Enforcement:** Whenever a repeated mistake can be checked mechanically (e.g., forbidden imports, missing types, commit format), promote it from Markdown guidance to a CI check.
3. **Protected Governance Evolution:** Agents cannot silently rewrite `AGENTS.md`, `docs/engineering/rules/*`, or accepted ADRs while implementing a feature PR. Governance updates must happen as deliberate, human-reviewed changes so the constitution stays trustworthy across projects.
