# ADR-0030: Criteria listed under `no_scenario` show as `waived` in the acceptance report

- **Status:** Proposed (Claude Code, 2026-12-27, approved for a PR by @Qunfong). Merging the PR that adds it accepts it.
- **Date:** 2026-12-27
- **Modules:** `tools/acceptance_scope.py`, `tools/acceptance_run.py`, `docs/specs/*/work-items.json`

## Context

`no_scenario` (ADR-0022) removed an AC from a work item's gate, but the acceptance report still printed it as FAIL and
the `acceptance` job stayed red. Four merged ACs cannot be tested over HTTP: AC-F35-1, -2 and -3 describe `README.md`,
and AC-F60-1 needs a class-level constraint that the service does not have.

## Decision

- The same `no_scenario` list is the only waiver list. Those four ACs are added to it, with `no_scenario_reason`.
- `acceptance_scope.py` reads the list from the base commit and writes each listed AC as `waived:<AC ID>` in the
  `scope` output. `40-verify.yml` passes that string to `acceptance_run.py` unchanged.
- A waived AC without a scenario is printed as `waived`, counted in the summary, and does not fail the job.
- The waiver covers only a missing scenario. A listed AC whose scenario exists runs as usual and can FAIL.
- The work-item gate (ADR-0022) holds every AC of the work item. A waived AC satisfies it only while it has no
  scenario, so a failing scenario always fails the gate.
- An AC that is not listed and has no scenario still fails.

## Alternatives considered

- Let `acceptance_run.py` read the base specs itself: the `acceptance` job does not check them out, so the workflow
  would need a change.
- A second waiver list for the report: two lists that can disagree.

## Consequences

- A PR cannot waive its own criteria by editing `docs/specs`. Verify still runs its tools and workflow from the PR head
  (ADR-0022), so a PR that edits `tools/acceptance_*.py` or `40-verify.yml` can change this; the builder's path guard
  keeps agents out of them, and only review catches a person's change.
- The PR that adds an entry does not benefit from it: the entry takes effect once it is on the base branch.
- `no_scenario_reason` is not checked by any tool; the reviewer of the change reads it.

## Re-evaluation Triggers

- A waived AC becomes testable over HTTP: write the scenario and remove the entry.
- The waived count grows: the ACs are not testable enough, fix the issue form and spec writer instead.
