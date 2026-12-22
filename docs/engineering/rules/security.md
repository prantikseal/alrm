# Security Rules

**Loading:** Conditional — load when touching subprocesses, OS notification commands, `--exec`, file paths, environment overrides, or user-controlled input.  
**Enforcement:** Review-enforced; tests verify subprocess invocation style where practical.

## Subprocess Safety

- Never use `shell=True`. Invoke subprocesses with an argv sequence and `shell=False`.
- For user-supplied `--exec CMD`, parse with `shlex.split` and execute the resulting argv directly; do not pass it through a shell.
- For `--notify`, use fixed platform commands (`osascript` on macOS, `notify-send` on Linux) with static argument structure. Never interpolate user labels or other input into shell syntax.
- Set a bounded timeout for notification/hook subprocesses and capture output so they cannot block the watch loop indefinitely.
- A failed or missing notification command is non-fatal; handle `FileNotFoundError`, `subprocess.SubprocessError`, and timeouts explicitly.
- Do not log or echo arbitrary command output unless it is safe and useful to the user.

## Filesystem Safety

- Never load state with `pickle`, `eval`, or executable formats. State is JSON parsed with `json.loads` and schema-validated.
- Resolve and use the configured state path only; do not follow user-supplied arbitrary path operations outside the store implementation.
- Write state atomically using a temporary file in the same directory and `os.replace`; lock with `fcntl.flock` on a sibling lock file.
- Do not silently overwrite corrupted or invalid-schema state; raise `StorageError`.
- Avoid creating files with broad permissions; rely on the user's umask and normal state-directory permissions.

## Input and Privacy

- Validate user input (times, timezones, ID prefixes, durations, labels) at the domain boundary.
- Do not add telemetry, analytics, update checks, or outbound network calls.
- Do not commit secrets, personal state files, or credentials. `.gitignore` excludes virtualenvs, caches, and local artifacts.

## Testing

- Verify subprocess calls use argv lists without a shell.
- Verify a missing or failing notifier/hook does not alter alarm state or terminate `watch`.
- Verify invalid state files raise `StorageError`.
