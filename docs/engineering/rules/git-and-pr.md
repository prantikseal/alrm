# Git and Pull Request Rules

**Loading:** Always mandatory.  
**Enforcement:** Commit/branch conventions and PR completeness are review-enforced; CI enforces code checks, not commit text.

## Branches

- Branch from `main` as `author/type/description`, for example `prantik/docs/prd-architecture-ci`.
- Use one branch and one pull request per logical milestone. Do not mix feature work with governance or documentation changes unless the approved PR plan explicitly combines them.

## Commits

- Use semantic commits: `type: imperative summary` (max 50 characters).
- Allowed types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`.
- Use imperative mood: `add`, not `added` or `adds`.
- Keep commits atomic and buildable. Never commit secrets, `.venv/`, caches, or personal state files.

## Pull Requests

- Complete every section of `.github/pull_request_template.md`:
  - Description and why (scope, what changed, what was deliberately not changed);
  - API / database / storage changes (write `None` explicitly when none);
  - Automated tests added;
  - Manual tests run with exact commands and observed output.
- Link requirements, specs, and ADRs using their identifiers.
- Update `docs/traceability.md` when requirements, specs, modules, or tests are added or changed.
- Perform a line-by-line self-review of `git diff` before requesting review.
- Stop after opening a PR and wait for human review and merge. Agents must never merge.

## Review-First Workflow

- Leave a PR open at each checkpoint; do not start the next PR until the current one is merged.
- If review feedback changes behavior, update the spec first if acceptance criteria changed, then update code and tests in the same PR.
- Do not amend or force-push over review comments unless asked; add fix commits so reviewers can see what changed.
