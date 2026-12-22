# `alrm` Engineering Plan

> **Status:** Evolved Plan (approved plan snapshot)  
> **Published copy note:** This is the approved engineering plan copied into the repository for demo visibility. Workspace-local paths were normalized to repository-relative wording; all sections, decisions, and the six-PR sequence are unchanged. The original remains in the planning workspace.  
> **Companion Governance Document:** [`engineering/constitution.md`](engineering/constitution.md) (reusable, project-agnostic rules governing humans and AI agents)  
> **Reference Standard:** Better Engineering Handbook review brief (reference material supplied with the project; not part of this repository)  
> **Demo Visibility Note:** PR 1 publishes this plan alongside `AGENTS.md`, `docs/prd.md`, `docs/architecture.md`, `docs/adr/`, `docs/specs/TEMPLATE.md`, and `docs/traceability.md` inside this repository so every planning artifact is visible during the demo.

---

## Preservation & Evolution Notice

Sections **1 through 5** below preserve the approved baseline `alrm` engineering plan verbatim in intent, technical decisions, module layout, and six-PR implementation sequence. New software-factory layers (Spec-Driven Development, Architectural Governance & ADRs, Traceability, Expanded Quality Gates, Continuous Improvement, and PR Strategy Amendments) are added incrementally in **§3A, §4A, §5A, and Sections 6–9** without replacing or weakening prior decisions.

---

## 1. Repository & Environment Setup (Pre-PR 1)

- **Location:** Create a dedicated `alrm/` repository directory (keeping the handbook review brief outside the published package repo).
- **GitHub Remote:** New repository `prantikseal/alrm` with `main` as the protected target branch.
- **Git Hygiene (Handbook §1 & §9):** Configure the three Better-recommended git defaults if not already set:
  ```sh
  git config --global pull.rebase true
  git config --global fetch.prune true
  git config --global diff.colorMoved zebra
  ```
- **Toolchain (`uv` + Python 3.12):**
  - Runtime: **0 third-party dependencies** (`argparse`, `zoneinfo`, `dataclasses`, `json`, `fcntl`, `tempfile`, `signal`), targeting `requires-python = ">=3.11"`.
  - Dev/CI tooling (managed via `uv` dependency groups): `pytest`, `ruff` (formatting + linting), `mypy` (strict type checking).
  - Package entry point in `pyproject.toml`: `[project.scripts] alrm = "alrm.cli:main"` so it can be installed globally with `uv tool install` or `pipx install` (and later published to PyPI).

---

## 2. Product-Minded Scope & Pre-Coding Thinking (Handbook §1, §4, §5)

Because the assignment emphasizes *"how you make engineering decisions, define problems, direct AI, review output, validate the result"* and Better's handbook emphasizes **5 Whys**, **PRDs**, and **practical edge cases**, `docs/prd.md` will document our thinking before any feature code lands.

### Problem & 5 Whys Summary
- **Why?** Terminal-first developers lose focus when context-switching to GUI clocks/phones for timeboxing or timezone-aligned reminders.
- **Primary Persona:** Developer working across terminal sessions (including remote/SSH or multi-timezone setups) who also wants scriptable `--json` output.

### v1 Feature Surface
| Command | Purpose | Key Options |
|---|---|---|
| `alrm set <time>` | Schedule an alarm (`HH:MM`, `HH:MM:SS`, or relative `+15m`, `+1h30m`, `+45s`) | `--label TEXT`, `--tz IANA`, `--json` |
| `alrm list` | List active/snoozed/ringing alarms sorted by next trigger | `--all` (include cancelled/dismissed), `--json` |
| `alrm cancel <id>` | Cancel an alarm (supports unambiguous short-ID prefixes) | `--json` |
| `alrm snooze <id>` | Snooze a ringing/scheduled alarm from `now` (default `5m`) | `--minutes N`, `--json` |
| `alrm dismiss <id>` | Dismiss a ringing/snoozed alarm | `--json` |
| `alrm watch` | Foreground loop monitoring due alarms (`Ctrl+C` safe) | `--interval S`, `--notify`, `--exec CMD`, `--once`, `--json` |

### Practical Edge Cases Handled in v1
1. **Day Rollover:** Setting `07:00` at `10:36` schedules `07:00` tomorrow in the alarm's IANA timezone.
2. **Timezone & DST Safety:** Reject naive `datetime` internally; resolve local times with `zoneinfo.ZoneInfo`. Document and test spring-forward (non-existent wall times) and fall-back (`fold=0` first occurrence) explicitly.
3. **Drift / Late Wake Recovery:** `watch` evaluates `now >= trigger_at` rather than exact second equality so overdue alarms still fire instead of silently being skipped.
4. **Cross-Terminal Consistency without a Database:** `JsonAlarmStore` (`~/.local/state/alrm/alarms.json`, overridable via `ALRM_STATE_FILE` / `--store`) uses `fcntl.flock` + atomic `tempfile` + `os.replace`. `watch` reloads state each poll tick so `alrm set` / `alrm cancel` / `alrm snooze` in another terminal takes effect immediately.
5. **Short-ID Ergonomics:** Alarms get compact unique IDs (e.g., 8-char hex) and commands accept unique prefixes, raising `AmbiguousAlarmIdError` if multiple alarms match.
6. **Clean JSON Errors:** When `--json` is passed, `AppError` exceptions emit structured JSON `{"error": {"code": ..., "message": ...}}` consistently with non-zero exit codes.

### Explicit Non-Goals (Deferred to v2 in PRD & `README.md`)
- **No database** (explicit assignment constraint; storage lives behind `AlarmStore` protocol so swapping later touches zero service code).
- **No background OS daemon** (`launchd`/`systemd`) — foreground `alrm watch` keeps lifecycle explicit and portable.
- **No recurring weekday schedules** (`--days mon,wed,fri`) in v1.
- **No bundled audio playback backends** — uses terminal bell (`\a`), optional OS notification (`--notify` via `osascript`/`notify-send`), and extensible `--exec CMD` hook.

---

## 3. Architecture (Mirrored from Better's Backend Architecture Loom §14)

Strict separation between **root public contract**, **`internal/` implementation**, and **thin CLI transport layer**:

```text
alrm/
├── AGENTS.md                      # Canonical engineering constitution (added via §4A / Constitution)
├── CLAUDE.md                      # Thin pointer shim -> AGENTS.md
├── pyproject.toml
├── README.md
├── LICENSE
├── .github/
│   ├── copilot-instructions.md    # Thin pointer shim -> AGENTS.md
│   ├── pull_request_template.md
│   └── workflows/
│       └── ci.yml
├── docs/
│   ├── prd.md                     # Better PM Handbook PRD Template + Non-goals
│   ├── architecture.md            # Module boundary, store seam, Clock/Sleeper DI, governance
│   ├── traceability.md            # FR -> SPEC -> ADR -> Module -> Test -> PR matrix
│   ├── adr/                       # Architecture Decision Records (TEMPLATE + ADR-001..004)
│   ├── specs/                     # Feature Specifications (TEMPLATE in PR1; SPEC-001..003 incrementally)
│   └── engineering/
│       └── rules/                 # Modular reusable rules referenced by AGENTS.md
├── src/
│   └── alrm/
│       ├── __init__.py            # Re-exports public contract only
│       ├── __main__.py            # python -m alrm entry point
│       ├── types.py               # Alarm, AlarmStatus, ErrorCode, Clock/Sleeper/Notifier/AlarmStore protocols
│       ├── errors.py              # AppError(code, exit_code, message) + domain subclasses
│       ├── service.py             # Public AlarmService (only boundary CLI imports)
│       ├── internal/              # Private: never imported by cli/ or external callers
│       │   ├── store.py           # InMemoryAlarmStore + JsonAlarmStore (atomic + flock + schema validation)
│       │   ├── reader.py          # Read queries + AlarmNotFoundError / AmbiguousAlarmIdError
│       │   ├── writer.py          # State transitions & atomic persistence
│       │   └── util.py            # Time/relative parsing, rollover, DST, ID gen, record <-> DTO
│       └── cli/                   # Thin transport adapter (like Flask blueprints/views)
│           ├── __init__.py        # main(argv) entry point
│           ├── parser.py          # argparse subcommands & flags
│           ├── handlers.py        # Dispatches parsed commands -> AlarmService; maps AppError -> exit_code
│           ├── presenter.py       # Human tables / ring banners + --json formatting
│           └── notifier.py        # Terminal bell (\a), optional OS notify, optional --exec hook
└── tests/
    ├── test_smoke.py
    ├── test_architecture.py       # CI-enforced AST import-boundary & layering verification
    ├── test_store.py
    ├── test_alarm_service.py
    ├── test_cli.py
    └── test_watch.py
```

*(Note: The `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `docs/engineering/rules/`, `docs/adr/`, `docs/specs/`, `docs/traceability.md`, and `tests/test_architecture.py` entries above extend the original tree without altering any `src/alrm/` module responsibility or boundary.)*

### Handbook Standards Enforced Across All Files
- **Comments (§15 & §15A):** Code expresses *what* via small, single-purpose functions and precise names; comments only explain *why* (e.g., why `Clock`/`Sleeper` are injected, why `os.replace` + `flock` are used). Zero redundant parameter docstrings, zero commented-out code, zero `# TODO` comments.
- **Type Safety (§2):** Full type annotations checked by `mypy --strict`.
- **Unit Test Naming (§16) & No Fake Tests (§18):** Tests follow `Given / When / Then` naming (`test_given_past_time_today_when_setting_alarm_then_schedules_for_tomorrow`) and assert actual timestamps, status transitions, persisted JSON schemas, and `AppError.code` values using injected fake `Clock` and `Sleeper` objects.

### §3A. Architectural Governance & Decision Records (Amendment)

Architectural quality is governed through three distinct, lightweight processes:

1. **Architecture Design:** Documented in `docs/architecture.md` and `docs/adr/` before implementation.
2. **Mandatory Architectural Review:** Human (or explicit Architecture Reviewer gate + human sign-off) review is required before implementing any change touching:
   - Module boundaries or package export surface (`src/alrm/__init__.py`, `types.py`, `errors.py`, `service.py`).
   - Public interfaces, CLI command contracts, or `--json` schemas.
   - Persistence and storage (`AlarmStore` protocol, `JsonAlarmStore` locking/atomicity/file format).
   - Dependency direction (adding runtime dependencies or cross-layer imports).
   - Core domain scheduling invariants (timezone resolution, DST handling, rollover, alarm state machine).
   - Concurrency and lifecycle management (`watch` polling loop, `SIGINT`/`SIGTERM` shutdown, cross-process reload).
   - Security-sensitive operations (`--notify` OS command invocation, `--exec` hook execution, path/environment handling).
   - Any modification or reversal of an accepted ADR.
3. **Architecture Conformance Verification (CI-Enforced):**
   - `tests/test_architecture.py` parses Python ASTs using stdlib `ast` (zero extra dependencies) and runs automatically inside `pytest` in CI.
   - Enforced invariants:
     - `alrm.cli` imports only from `alrm.service`, `alrm.types`, `alrm.errors` (never `alrm.internal.*`).
     - `alrm.internal` never imports `alrm.cli`.
     - `alrm.types` and `alrm.errors` never import `alrm.internal`, `alrm.service`, or `alrm.cli`.
     - No external third-party imports exist anywhere under `src/alrm/`.
   - Paired with `mypy --strict` and `ruff check`.

#### Standard ADR Format (`docs/adr/TEMPLATE.md`)
- **ID & Title:** `ADR-NNN: <Concise Decision Title>`
- **Status:** `Proposed | Accepted | Superseded by ADR-XXX | Deprecated`
- **Context:** Technical/product situation and constraints.
- **Problem:** Specific architectural question requiring a decision.
- **Considered Alternatives:** At least 2 concrete options with pros/cons.
- **Decision:** Chosen option and exact design rules.
- **Consequences:** Trade-offs, invariants created, and deferred options.
- **Related References:** `FR-*`, `SPEC-*`, modules, and tests.

#### Initial ADRs Established in PR 1
- `ADR-001`: Root Public Contract / `internal/` / Thin `cli/` Layering (Better Backend Loom §14).
- `ADR-002`: Protocol-Backed File Store (`JsonAlarmStore` with `flock` + atomic `os.replace`) vs. Database.
- `ADR-003`: Dependency-Injected `Clock`, `Sleeper`, and `Notifier` Protocols for Deterministic Testing.
- `ADR-004`: Safe Subprocess Execution Boundaries for `--notify` and `--exec` Hooks.

Agents must inspect `docs/adr/` before coding and escalate immediately if a task conflicts with an `Accepted` ADR.

---

## 4. Separated PR Breakdown (Review-First Workflow)

Every PR follows Better's PR Guidelines (§2 & §19):
- **Branch format:** `prantik/<type>/<short-description>` targeting `main`
- **Commit format:** `<type>: <imperative summary>` (`<= 50` chars)
- **PR body:** Complete `.github/pull_request_template.md` (`Description & Why`, `Database / Storage changes`, `Automated tests added`, `Manual tests run` + terminal output)
- **Gate:** After each PR is pushed and opened on GitHub, **execution pauses for your review and merge** before starting the next PR.

### Original 6-PR Sequence (Preserved)
1. **PR 1 (`prantik/docs/prd-architecture-ci`):** Project Bootstrap, Better PRD, Architecture Doc, PR Template & CI.
2. **PR 2 (`prantik/feat/alarm-domain-and-store`):** Public Contract (`types.py`, `errors.py`) & Storage Layer (`internal/store.py`).
3. **PR 3 (`prantik/feat/alarm-service-core`):** Time Parsing, Reader/Writer & `AlarmService`.
4. **PR 4 (`prantik/feat/cli-commands`):** Thin CLI Adapter (`set`, `list`, `cancel`, `snooze`, `dismiss`) & `--json` Output.
5. **PR 5 (`prantik/feat/watch-and-notifications`):** Foreground `watch` Loop, Terminal Bell, OS Notify & `--exec` Hook.
6. **PR 6 (`prantik/docs/readme-and-release`):** Final README, Packaging Verification & Review Walkthrough.

### §4A. Amendment: Software-Factory Artifacts & Incremental Spec Gates Across the 6 PRs

Instead of creating extra PRs, PR 1 is strengthened into the complete engineering foundation, and `SPEC-001`..`SPEC-003` are authored, reviewed, and approved immediately before their implementation PRs begin:

| PR | Branch | Foundation / Spec / Governance Gate (Before Feature Code) | Code & Verification Deliverables |
|---|---|---|---|
| **PR 1** | `prantik/docs/prd-architecture-ci` | Establishes the full software factory before any feature code: `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, modular rules (`docs/engineering/rules/`), `docs/prd.md`, `docs/architecture.md`, `docs/specs/TEMPLATE.md`, `docs/adr/TEMPLATE.md` + `ADR-001`..`004`, `docs/traceability.md`, `.github/pull_request_template.md`, copy of approved plan in `docs/plan.md` (for demo visibility). | `pyproject.toml`, `.gitignore`, `.github/workflows/ci.yml` (`ruff`, `mypy --strict`, `pytest` matrix 3.11–3.13), minimal `src/alrm/__init__.py`, `tests/test_smoke.py`, `tests/test_architecture.py` (CI-enforced boundary test). |
| **PR 2** | `prantik/feat/alarm-domain-and-store` | **Pre-code Gate:** Author & obtain human approval for `docs/specs/SPEC-001-domain-and-store.md` (Domain DTOs, `ErrorCode`/`AppError` contracts, `AlarmStore` invariants, atomic JSON schema & failure scenarios). | `src/alrm/types.py`, `src/alrm/errors.py`, `src/alrm/internal/store.py`, `tests/test_store.py`, update `docs/traceability.md`. |
| **PR 3** | `prantik/feat/alarm-service-core` | **Pre-code Gate:** Author & obtain human approval for `docs/specs/SPEC-002-scheduling-and-cli.md` (Time/relative/TZ/DST parsing, alarm state machine, `AlarmService` contracts, and CLI I/O/exit-code contracts covering PR 3 + PR 4). | `src/alrm/internal/util.py`, `reader.py`, `writer.py`, `src/alrm/service.py`, `src/alrm/__init__.py`, `tests/test_alarm_service.py`, update `docs/traceability.md`. |
| **PR 4** | `prantik/feat/cli-commands` | Governed by approved `SPEC-002` (CLI surface, human tables, `--json` success/error envelopes, exit codes). Verify no spec drift during implementation. | `src/alrm/cli/parser.py`, `handlers.py`, `presenter.py`, `__init__.py`, `src/alrm/__main__.py`, `tests/test_cli.py`, update `docs/traceability.md`. |
| **PR 5** | `prantik/feat/watch-and-notifications` | **Pre-code Gate:** Author & obtain human approval for `docs/specs/SPEC-003-watch-and-notifications.md` (Polling loop, overdue recovery, live reload, `SIGINT`/`SIGTERM` cleanup, bell/OS notify/`--exec` safety, JSONL stream). | `AlarmService.watch(...)`, `src/alrm/cli/notifier.py`, `watch` CLI wiring, `tests/test_watch.py`, update `docs/traceability.md`. |
| **PR 6** | `prantik/docs/readme-and-release` | Final Spec-to-Code traceability audit & continuous-improvement review across PRs 1–5. | `README.md`, `LICENSE` (MIT), `docs/traceability.md` final sign-off, `uv tool install .` & end-to-end manual CLI verification. |

> **Incremental Spec Approval Workflow for PRs 2, 3, and 5:**  
> Coding agents **must not** write `src/alrm/` implementation code for PR 2, PR 3, or PR 5 until the corresponding `SPEC-NNN` Markdown file has been drafted, checked against `docs/prd.md` and `docs/adr/`, and explicitly approved by the human reviewer.

---

## 5. Mandatory Self-Review Gate Before Every PR

Before opening or handing over any PR, run and verify:
1. `uv run ruff format --check .` and `uv run ruff check .`
2. `uv run mypy src tests`
3. `uv run pytest -v`
4. Import boundary check: confirm `cli/` only imports `alrm.service`, `alrm.types`, `alrm.errors` (never `alrm.internal.*`).
5. Comment & Broken Window audit: no redundant comments, no dead code, no `# TODO` clutter, semantic commits `<= 50` chars.
6. Manual CLI smoke run and paste exact output into the PR description.

### §5A. Expanded Independent Quality Gates (Amendment)

| # | Quality Gate | Applies To | Enforcement Mode | Pass Criteria |
|---|---|---|---|---|
| **G1** | **Specification Approval** | Feature PRs (PR 2, PR 3/4, PR 5) | Human Review | Approved `SPEC-NNN` exists in `docs/specs/` before implementation begins. |
| **G2** | **Architectural Approval** | Conditional (triggers in §3A) | Human Review | No unresolved conflict with `ADR-*`; new/changed boundary has an accepted ADR. |
| **G3** | **Implementation Verification** | All Code PRs | Agent Self-Check + Human Review | Every Acceptance Criterion (`AC-*`) in `SPEC-NNN` mapped to code & verified behavior. |
| **G4** | **Automated Testing** | All PRs | CI-Enforced (`pytest`) | `uv run pytest -v` passes; Given/When/Then unit & integration tests; zero fake tests. |
| **G5** | **Static Analysis & Type Safety** | All PRs | CI-Enforced (`ruff`, `mypy`) | `ruff format --check`, `ruff check`, `mypy --strict src tests` exit 0. |
| **G6** | **Architecture Conformance** | All PRs | CI-Enforced (`test_architecture.py`) | AST import-boundary rules & zero external runtime deps pass in CI. |
| **G7** | **Docs & Traceability Completeness** | All PRs | Agent Self-Check + PR Template | `docs/traceability.md`, PRD/README if affected, and all 4 PR template sections completed (incl. manual CLI proof). |
| **G8** | **Human PR Review & Merge** | All PRs | Human Review | GitHub PR reviewed and merged into `main` before starting next PR. |

---

## 6. Spec-Driven Development Lifecycle

Every feature change in `alrm` follows a strict 8-stage pipeline:

```text
Product Requirement (docs/prd.md)
  -> Feature Specification (docs/specs/SPEC-NNN.md) [Human Approval]
    -> Architectural Review (docs/adr/) [Conditional Human Approval]
      -> Implementation Plan (PR scope + task list)
        -> Implementation (src/alrm/)
          -> Verification (pytest + ruff + mypy + AST check + manual CLI run)
            -> Self-Review & PR Template
              -> Human Review & Merge
```

### Mandatory Feature Specification Template (`docs/specs/TEMPLATE.md`)
1. **Metadata:** Spec ID (`SPEC-NNN`), Status (`Draft | Approved | Implemented`), Related `FR-*`, Related `ADR-*`, Target PR(s).
2. **Functional Requirements:** Exact behaviors traced to `FR-*` identifiers.
3. **Non-Functional Requirements:** Latency/polling responsiveness, file atomicity, zero runtime deps, platform portability.
4. **Acceptance Criteria:** Numbered `AC-NNN.1`, `AC-NNN.2`, ... directly testable as Given/When/Then assertions.
5. **Input / Output Contracts:** CLI signatures, argument formats, human output layout, `--json` schemas, `ErrorCode` & `exit_code` mappings.
6. **State Transitions & Invariants:** Valid `AlarmStatus` transitions (`SCHEDULED -> RINGING -> SNOOZED/DISMISSED/CANCELLED`, etc.) and timezone/ID invariants.
7. **Edge Cases & Failure Scenarios:** Rollover, DST spring-forward/fall-back, corrupted JSON store, lock contention, ambiguous short IDs, overdue wakeups, signal interrupts.
8. **Testing Requirements:** Required unit, store, CLI, and fake-clock/fake-sleeper tests.
9. **Observability Requirements (CLI-Scoped):** Structured `--json` envelopes, deterministic `ErrorCode`s, stderr diagnostics, zero telemetry/network calls.
10. **Explicit Scope & Non-Goals:** Boundaries preventing scope creep during implementation.

**Non-Redefinition Rule:** Coding agents must never silently relax an Acceptance Criterion, invent unapproved flags, or redefine a requirement to fit buggy code. Any ambiguity, gap, or technical infeasibility must pause implementation and be escalated to the user.

---

## 7. Specification-to-Code Traceability (`docs/traceability.md`)

A lightweight Markdown matrix maintained across PRs 1–6 (no external tracking tool):

| Req ID | Feature Spec | ADRs | Implementation Module(s) | Automated Test(s) | Target PR | Status |
|---|---|---|---|---|---|---|
| `FR-1` (`set`) | `SPEC-001`, `SPEC-002` | `ADR-001`, `ADR-002`, `ADR-003` | `types.py`, `errors.py`, `store.py`, `util.py`, `writer.py`, `service.py`, `cli/*` | `test_store.py`, `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-2` (`list`) | `SPEC-001`, `SPEC-002` | `ADR-001`, `ADR-002` | `reader.py`, `service.py`, `cli/presenter.py` | `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-3` (`cancel`) | `SPEC-001`, `SPEC-002` | `ADR-001`, `ADR-002` | `util.py`, `writer.py`, `service.py`, `cli/handlers.py` | `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-4` (`snooze`) | `SPEC-001`, `SPEC-002` | `ADR-001`, `ADR-003` | `writer.py`, `service.py`, `cli/handlers.py` | `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-5` (`dismiss`) | `SPEC-001`, `SPEC-002` | `ADR-001` | `writer.py`, `service.py`, `cli/handlers.py` | `test_alarm_service.py`, `test_cli.py` | PR 2, PR 3, PR 4 | Planned |
| `FR-6` (`watch`) | `SPEC-003` | `ADR-001`, `ADR-002`, `ADR-003`, `ADR-004` | `service.py`, `cli/notifier.py`, `cli/handlers.py` | `test_watch.py`, `test_architecture.py` | PR 5 | Planned |

PR 1 initializes this table; PRs 2–6 fill in exact symbol names, test function names, and PR numbers as each milestone merges.

---

## 8. Continuous Engineering Improvement

Feedback discovered during PR reviews, failing tests, or agent execution improves the software factory systematically:
- **Architectural violations** -> strengthen `tests/test_architecture.py` or `docs/engineering/rules/architecture.md`.
- **Testing gaps / flaky tests** -> update `docs/engineering/rules/testing.md` and `docs/specs/TEMPLATE.md`.
- **Ambiguous specs** -> refine `docs/specs/TEMPLATE.md` checklists before the next `SPEC-NNN`.
- **Repeated agent mistakes** -> clarify `AGENTS.md` or add a CI check where enforceable.

**Governance Lock:** Agents **must never** autonomously modify `AGENTS.md`, `docs/engineering/rules/*`, or `Accepted` ADRs during a feature PR. Proposed governance improvements must be logged in the PR delivery report (or raised in a dedicated reviewed PR) and approved by the human owner.

---

## 9. Immediate vs. Future Repository Artifacts

- **Created in PR 1 (Immediate):** `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `docs/engineering/rules/*.md`, `docs/prd.md`, `docs/architecture.md`, `docs/plan.md`, `docs/specs/TEMPLATE.md`, `docs/adr/TEMPLATE.md` + `ADR-001..004`, `docs/traceability.md`, `.github/pull_request_template.md`, `.github/workflows/ci.yml`, `pyproject.toml`, `.gitignore`, `src/alrm/__init__.py`, `tests/test_smoke.py`, `tests/test_architecture.py`.
- **Created Incrementally (PRs 2–6):** `SPEC-001..003` (prior to PRs 2, 3, 5), application modules, unit/integration tests, `README.md`, `LICENSE`.
- **Future / Optional Recommendations (Post-v1):** `.github/CODEOWNERS`, automated PyPI publish workflow on git tags, `pip-audit` / SBOM workflow (once dependencies or public releases expand).
