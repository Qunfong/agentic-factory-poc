# Proposed ADR: exception to "the tester writes new files only" for files created in the same run

- **Status:** Proposed (Claude Code, 2026-12-26). Needs @Qunfong's explicit sign-off on the PR that adds it.
- **Modules:** `tools/tester_loop.py`

## Context

`write_file` refused every existing path, including a file the tester had written a moment earlier. The
completion check (F72) sends the tester back to repair a rejected test, which was therefore impossible.

## Decision

A conscious, narrow exception: `write_file` may rewrite a path that the same run created through
`write_file`. Every other existing file stays refused.

- The list of own files is kept by the loop. A value for it in the model's tool arguments is overwritten.
- A symlink, or a path that resolves outside the repository, is refused even when it is an own file.
- Each rewrite is counted and printed as `own_file_rewrites`.

## Consequences

The publish guard does not change: it compares with the base commit, so an own file is still an added
file there. The tester can now also weaken a test it wrote earlier in the same run; the completion
check, hidden acceptance scenarios and review remain the controls.

## Revisit when

`own_file_rewrites` is high on accepted runs, or a rewrite is used to water a test down.
