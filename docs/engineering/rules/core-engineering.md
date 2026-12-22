# Core Engineering Rules

**Loading:** Always mandatory.  
**Enforcement:** Naming and structure are review-enforced; formatting and basic lint rules are tool-enforced by `ruff`.

## Rules

1. **Names express intent.** Use precise nouns and verbs; avoid abbreviations except established domain terms (`tz`, `ID`). Functions say what they do (`resolve_next_trigger`, not `process`).
2. **Small, single-purpose functions.** Split functions that mix parsing, domain decisions, and output formatting.
3. **Keep behavior in the right layer.** Domain rules belong in `service`/`internal`; `cli` only parses, calls, and formats. Never duplicate business logic.
4. **Comments explain *why*, not *what*.** Do not write docstrings that repeat parameter names or return types. Write a brief comment only for non-obvious decisions (for example, why a lock file is used instead of locking the data file).
5. **No commented-out code, no `# TODO` clutter.** Record deferred work in the PR description, an approved spec, or an issue.
6. **No dead code or unused parameters.** Remove debug prints, unused imports, and unreachable branches before review.
7. **No speculative abstractions.** Add a protocol, factory, or base class only when a current requirement or accepted ADR needs it.
8. **Follow surrounding style.** Match existing naming, structure, and patterns before introducing a new convention.
9. **Type everything.** Public and private functions, fixtures, and test functions carry complete type annotations. `mypy --strict` must pass.
10. **Keep diffs focused.** Do not mix refactoring, formatting sweeps, or unrelated fixes into a feature PR.

## Self-Check

- Are names clear without needing comments?
- Does every function do one thing at one level of abstraction?
- Are there any duplicated rules or magic constants that should be shared?
- Did I remove all debug code and dead code?
- Does `uv run ruff format --check .`, `uv run ruff check .`, and `uv run mypy src tests` pass?
