# ADR-0022: A work-item PR needs a passing hidden scenario for each of its own ACs

- **Status:** Proposed (Claude Code, 2026-12-26, asked for by @Qunfong). Merging the PR that adds it accepts it.
- **Decision makers:** @Qunfong
- **Modules:** `tools/acceptance_scope.py`, `tools/acceptance_run.py`, `40-verify.yml`, `45-fix-round.yml`, policy check

## Context

Since 2026-11-20 `acceptance` only reports (ADR-0007). In the first end-to-end run (issue #89) no scenario existed for
any of the three ACs, `required` was green, and the feature reached production checked only by tests an agent wrote.
Making `acceptance` block again is not possible as it was: 25 merged ACs have no scenario, so every PR would be red.

## Decision

`required` fails a `wi-*` PR unless every AC of **its own** work item has a scenario and that scenario passes.

- ACs of already merged work items, and the whole scope of other PRs, still only report.
- An AC that cannot be tested over HTTP is listed under `no_scenario` in its item in `work-items.json`. It is read from
  the base commit, so only a spec PR, approved at the plan gate, can exempt it; a build PR cannot exempt itself.
- A red scenario gate starts no fix round: the builder can neither see nor write a scenario.

## Consequences

- Without a scenario there is also no AI review and no auto-merge, because both wait for a green `required`. Write the
  scenarios while reviewing the spec PR. If they come later, rerun `40 verify`.
- A broken acceptance repo blocks every work-item PR.
- An AC must sit in the work item that delivers its behaviour, or that item stays red until a later one merges, which
  it blocks.
- Verify runs its tools and its workflow from the PR head, as before. The builder's path guard keeps agents out of
  them; a person's PR can change them, and only review catches that.

## Re-evaluation Triggers

- The 25 older ACs have scenarios: make the whole scope block again.
- Exemptions become common: the ACs are not testable enough, fix the issue form and spec writer instead.
