# Review guide: open factory PRs (Claude Code, 2026-12-26)

Merge order: **#81, #84, #82, #85, #86**. Squash-merging them in this order was simulated locally: no conflicts. Stacked together: 356 tool tests OK (9 skipped), 32 policy rules, 0 violations. Not run live.

Each merge puts the others behind `master`: `update-branch`, wait for `required`, merge. #82 is independent; #84 must follow #81; #86 goes last because its policy rule then also covers what the others add.

## #81 (F72 WI-1): blocker fixed, needs your explicit yes

- **Conscious exception:** `write_file` may now rewrite files the tester created in the same run (`docs/adr/proposed-tester-may-rewrite-own-files.md`). Before this, a rejected test could never be repaired. Pre-existing files and symlinks stay refused, the model cannot supply the list, and rewrites are printed as `own_file_rewrites`. Merge only if you accept that exception.
- #84 already contains the fix (`f72-wi1` merged into `f72-wi2`).

Real but minor:
- A `"@Test"` inside a string literal counts as a test method (`strip_comments` keeps strings, `publish.py` in #85 removes them).
- A missing or failing `mvn` is reported as a model finding instead of infra-failure.

Not real: path traversal (`unsafe()` rejects `..`), failed writes counted (the path is added only after a successful write), unscrubbed environment (`run_mvn` scrubs it), symlink reported as methodless (intended, fail closed).

## #84 (F72 WI-2): after #81

Check by hand:
- **Needs your explicit yes:** `publish_uses_only_the_pinned_app_token` now exempts jobs that `holds_no_credential` accepts. Confirm that `permissions: {}`, no `secrets.`, no `github.token` and no persisted checkout is enough. It does not look at a workflow-level `env:`.
- `tester-gate` runs `mvn test-compile` on agent code: it must stay `permissions: {}`.
- `publish` uses `!cancelled()`: confirm a failed gate blocks the tester publish and a skipped gate does not block builder or spec writer.

Minor: `factory:tester-failed` is also set when `publish-tests` fails for infrastructure reasons.

## #82 (F71 WI-1): independent

Check by hand:
- Every failure of `classify` leads to `dispatch`, the old behaviour. `next-round` deliberately does not require `classify` to succeed.
- Only `escalate` stops a round. It requires `static` and `scope` green and only pre-existing, undeclared test files failing.

The three AI "blockers" do not hold: an oversized log fails `classify` and then dispatches; `next-round` has `issues: write`; the download is capped by `curl --max-filesize` before the file is read.

Not proven: no live run of this workflow.

## #85 (F70): the riskiest one

Check by hand:
- A `Paths:` line now lets the tester **edit existing tests**. From now on review `work-items.json` in every spec PR for test paths.
- The count check only counts test annotations. A tester can keep the count and gut the assertions; your diff review is the only control.
- Guard only: `tester_loop` still refuses to overwrite, so the feature does not work end to end yet (`write_file` still refuses pre-existing files, also after #81).

## #86 (audit R5, B1, B2): last

No AI review comment on it. Check by hand:
- The B1 check runs from the PR head, so a PR can disable it; review of `.github/**` and `tools/**` is the control.
- `FACTORY_BOT` pattern in `check_run_records.py` matches your bot's noreply address.

## AI review coverage

On #81, #82, #84 and #85 the third reviewer (`openai/grok-4.7`) timed out after 969 s, so only two model families looked. Worth fixing before relying on the review.

## Second AI review (commits a5df6e7 and 3502d2a, 2026-12-26)

`openai/grok-4.7` returned no JSON this time, so again two families. Checked against the code:

- **Real, older than these PRs:** `write_file` does not resolve the parent of a new path, so a symlinked directory or a dangling symlink under `app/src/test` would be followed outside it (#81 finding 2). Worth fixing in a follow-up.
- **Not real:** "symlinks are not refused for own files" (`resolve_contained` refuses them), "a failed write is counted as own" (the path is added only after success), "stray model arguments crash the loop" (`TypeError` is caught).

## Solo-maintainer merge (ADR-0021, branch `solo-merge`)

Once that branch is pushed as a PR, `python tools/solo_merge.py <pr> --reason "..."` replaces the hand-typed `--admin` commands. It refuses open blocker or major findings until each has `--accept N=REASON`.

## Update 2026-12-26: write-through-link fix and PR #59

- #81 and #84: `write_file` now refuses any path that passes through a link (commit on `f72-wi1`, merged into `f72-wi2`).
- #59 has `master` merged in. All eight branches (#81, #84, #82, #85, #86, #87, #59) stack without conflicts: 386 tool tests OK, 32 policy rules, 0 violations.
- #59 review triage: **real, fixed with a test:** a comment body containing `</untrusted-review-feedback>` closed the wrapper early (finding 2). **Not real:** `gh api --paginate` output fails to parse (checked with gh 2.98 over several pages); `$ISSUE` undefined (it is set on the job). Not checked: the label and concurrency findings on `46-feedback.yml` (3, 10, 11).
