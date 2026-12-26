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

## Review round 2026-12-26: findings and fixes

Latest AI review of every open PR, each blocker and major checked against the code. All eight branches still squash-stack without conflicts: 395 tool tests OK (10 skipped), 32 policy rules, 0 violations. Simulated locally, not run live. Suggested merge order: **#87, #83, #81, #84, #82, #85, #86, #59**.

A push starts a new review. Stop rule: fix real bugs, accept the rest with a reason. Do not keep fixing until a review is empty.

### Fixed

| PR | Finding | Problem | Fix |
|---|---|---|---|
| #87 | #4 (old review) | any account's approval on the public repo skipped the merge record | `5eec8c1`: owner, member or collaborator, on the merged head, not the author |
| #87 | #11 | a push during `update-branch` was merged unreviewed, with the old tier | `282eef0`: full reassessment on the new head, refuse on any change |
| #81, #84 | #1 | `@Test` inside a Java string counted as a test | `ea56f76` (merged into `f72-wi2` as `5aa61d0`) |
| #81 | #6 | writing onto a directory crashed the tester loop; missing `mvn` skipped the infra-failure path | `ea56f76` |
| #59 | #6 | no concurrency group: two label events could start the same round twice | `ec41bf4` |

### Not fixed: reasons for `--accept`

| PR | Finding | Reason |
|---|---|---|
| #87 | #1 | false: `gh pr comment --body-file -` reads stdin (see `gh pr comment --help`) |
| #87 | #7, #14 | false: for a squash merge `merge_commit_sha` is the squash commit (checked on #65, `630609c`) |
| #87 | #2/#5/#9 (old review) | false: `--slurp` gives `[[]]`; the oldest adding commit is the stricter choice; the tree comparison is exact and fails closed |
| #81 | #3/#8 | false: the publish gate step has no model key in its environment |
| #81 | #7 | false: a path is recorded only after a successful write |
| #81 | #2 | false: no `errors="ignore"` write in `tester_loop.py` |
| #82 | #2, #3, #4, #6, #12 | false: `issues: write` is set; `curl --max-filesize` caps the file; `fetch-depth: 0`; an unmatched prefix dispatches; git quotes unusual path names |
| #82 | #5 | false: the totals pattern matches only the final total line |
| #82 | #1, #8 | intended: spec AC-F71-3, a failed classifier falls back to dispatch, capped at 2 rounds |
| #86 | #1, #2, #4, #5, #8 | intended: every case fails closed; the workflow always passes `--changed` |

### Open, real but not fixed

- #59 #3: each fix round receives all maintainer comments again, including answered ones. "Since the last round" needs a definition first.
- #85 #4: the test-count guard counts annotations, so gutted assertions pass. Known limit; your diff review is the control.
- #83: `ANSWERS.md` keeps Cowork's wrong claims as history; the correction is in `STATUS.md`.

## Second round 2026-12-26, after PR #87 merged

#87 is merged (`4163047`) through `tools/solo_merge.py`. The other seven branches still squash-stack on the new `master` without conflicts: 397 tool tests OK (10 skipped), 32 policy rules, 0 violations. Simulated locally.

### Fixed

| PR | Finding | Problem | Fix |
|---|---|---|---|
| #81 | from #84 #7 | a test-compile timeout went to the model as a compile error | `b32805a`, test import `c4c89bc`: infra failure |
| #84 | #10 | `secrets['X']`, `toJSON(secrets)`, `github['token']` and a workflow-level `env` passed the no-credential rule | `850e426`, second caller `3e50d02` |

`b32805a` and `850e426` were committed with red tests (a pipe hid the exit code). Both are repaired by the commit that follows them; the PRs squash on merge.

### Not fixed: reasons for `--accept`

| PR | Finding | Reason |
|---|---|---|
| #81 | #5/#6 | intended: compile findings are reported together with methodless files, bounded by the deadline |
| #59 | #1 | false: `gh api --paginate` returns one JSON array (checked, 5 pages, gh 2.98) |
| #59 | #5 | false: `30 build` has its own concurrency group per issue, a second round is queued |
| #59 | #2 | fails loudly, starts no duplicate round |
| #59 | #9, #11 | one open PR per head; the fix-round group now serialises the count |
| #59 | #10 | open, same as #3 in the first round |
| #83 | all | Cowork's files keep their history; corrections are in `STATUS.md` |

