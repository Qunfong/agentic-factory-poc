# Architecture review, 2026-12-27: first design against what runs today

Base: `master` at `87da79f`, plus PR 141 (`7aa9fe4`). Current diagram: [factory architecture](../design/factory-flow.md).

**How to read "Checked":** `code` = read in workflows, `tools/`, `factory/` or `app/` at that commit. `live` = read from GitHub (rulesets, environments, secret names, pull requests) on 2026-12-27. `docs` = only a document says so; not verified.

## Baseline

The reference, *Agentic Software Factory – Logical Reference Architecture*, is not in this repository, and ADR-0001 has no file. The public history starts with a one-commit snapshot (`6f98c65`, 2026-11-18, [ADR-0008](../adr/0008-public-repo-from-fresh-snapshot.md)); earlier history is in a private archive. The baseline here is that snapshot's README, `HANDOFF.md`, `collab/` and the [pre-run design review](2026-11-10-design-review.md).

## First design

One feature from intent to production with four human gates (intent, plan, merge, release). GitHub Actions and labels as a stand-in for a durable workflow engine. Claude as spec writer and builder, OpenAI Codex as tester, AI review by other families, merge by a person. Hidden acceptance tests in a private repository. Path guard per role, run records, a model gateway in a later phase. Checked: `docs`, snapshot README.

## Current design

The same seven stages, plus a design-idea stage in front, a feedback loop, a merge-record check and an automatic merge path. One maintainer holds every human role. Checked: `code`.

## What changed, and why

| Area | First design | Today | Why | Checked |
| --- | --- | --- | --- | --- |
| Entry | Feature issue | Also a design idea (`08`, `12`) | [ADR-0018](../adr/0018-design-idea-tier.md) | code |
| Tester | Codex action | Own tool loop on the Responses API, no transcript in logs | [ADR-0010](../adr/0010-tester-without-public-transcript.md) | code |
| Tester output | Trusted | Gate: has test methods and compiles | [proposed ADR](../adr/proposed-tester-output-gate.md) | code |
| Model-written code | Agent ran `mvn` on the runner | Container without network; no shell grants | [ADR-0025](../adr/0025-model-written-maven-runs-in-a-sandbox.md) | code |
| Builder paths | `app/src/main/**` | The work item's `Paths:` | [ADR-0020](../adr/0020-builder-guard-follows-work-item-paths.md) | code |
| `tools/` work items | Built by the factory | Marked manual, no agent | [ADR-0027](../adr/0027-tools-work-items-are-manual.md) | code |
| Reviewers | OpenAI, Gemini, Claude-free | OpenAI, Moonshot, DeepSeek, 2 of 3 | [ADR-0015](../adr/0015-three-family-review-consensus.md), [ADR-0016](../adr/0016-deepseek-replaces-gemini.md), [ADR-0023](../adr/0023-reviewer-swaps-and-review-deadline.md) | code |
| Hidden scenarios | Fail closed, all in scope | Informational, except a work-item PR's own ACs | [ADR-0022](../adr/0022-scenario-gate-for-new-work.md) | code |
| Scenario authors | Product owner or QA | Drafted by a model, approved by the maintainer | [ADR-0024](../adr/0024-scenario-writer.md) | code |
| Merge | A person, never the bot | Person, or the factory App after a complete review | [ADR-0019](../adr/0019-auto-merge-work-items.md) | code, live |
| Solo maintainer | Two people | Review bypass through `tools/solo_merge.py`, recorded and checked | [ADR-0002](../adr/0002-single-maintainer-bypass.md), [ADR-0021](../adr/0021-solo-maintainer-merge-exception.md) | code, live |
| Fix rounds | On any red verify | Only for build or static failures; the classifier escalates what a builder cannot fix | [ADR-0022](../adr/0022-scenario-gate-for-new-work.md), [proposed ADR](../adr/proposed-fix-round-classifier-input.md) | code |
| PR feedback | None | `factory:fix` starts a round with maintainer comments | [ADR-0026](../adr/0026-maintainer-feedback-starts-a-fix-round.md) | code |
| Model keys | Environment limited to `master` (ADR-0011) | Repository secrets | [ADR-0028](../adr/0028-model-keys-stay-repository-secrets.md) | code, live |
| Supply chain | Tags and unpinned packages | Actions pinned by commit SHA, images by digest, Python by hash | [ADR-0009](../adr/0009-supply-chain-pinning.md) | code |
| Merge queue | Required | None (personal account); strict up-to-date check instead | [ADR-0002](../adr/0002-single-maintainer-bypass.md) | live |
| Public demo | None | Vercel builds `master`, outside the release gate | [ADR-0029](../adr/0029-public-demo-deploys-outside-the-release-gate.md) | code (config); connection not verified |
| Purpose | POC of the reference architecture | Also the demo for a product: an independent verification gate | [product plan](../product/plan.md) (draft) | docs |

## Designed, never built

| Item | State | Checked |
| --- | --- | --- |
| Model gateway with a key per run | `factory/gateway/litellm-config.yaml` exists, nothing uses it, and its OpenAI entry is out of date | code |
| `factory-models` environment (ADR-0011) | No such environment, no job declares it | code, live |
| Real staging and production deploy | Both steps print a line | code |
| Separation of duties at release ([ADR-0017](../adr/0017-separation-of-duties-not-enforced-in-poc.md)) | Self-approval is on; its "revisit when" has fired | live |
| Durable workflow engine, dead letters, reconciliation | Labels and dispatch only | code |
| Append-only run store, cost and tokens per run | Run records are 7-day artifacts without cost | code |
| Kill switch ([runbook draft](../design/kill-switch-runbook.md)) | No pause variable | code |
| Golden set and evaluation per factory change | One task (`G001`); `tools/skill_eval.py` is local | code |
| Feature issue as hub with sub-issues (brief 017) | Not built | code |
| Automatic repair of a red build-test (issue #68) | Only the fix round and its classifier | code |
| Evaluation of Open Code Review (brief 015) | `tools/bench_reviewer.py` compares deployments; the tool itself was not evaluated | code |
| Context hygiene (brief 002) | No evidence it was done | docs |
| Proof of the automatic merge | No merged pull request has a bot as merger | live |

## Built without a decision record

Drafted as **Proposed** in this review; only the maintainer accepts them.

| Decision | ADR |
| --- | --- |
| Model-written Maven runs in a sandbox without network | [0025](../adr/0025-model-written-maven-runs-in-a-sandbox.md) |
| Maintainer review comments start a fix round | [0026](../adr/0026-maintainer-feedback-starts-a-fix-round.md) |
| Work items touching `tools/` are built by a person | [0027](../adr/0027-tools-work-items-are-manual.md) |
| Model keys stay repository secrets for now | [0028](../adr/0028-model-keys-stay-repository-secrets.md) |
| A public demo deploys outside the release gate | [0029](../adr/0029-public-demo-deploys-outside-the-release-gate.md) |

Left without one on purpose: `tools/factory_status.py`, the parallel test runner, the reviewer benchmark (tooling that enforces nothing). The `proposed-*.md` files from merged spec PRs are not listed in the index.

## Weak points, ranked

| # | Weakness | Consequence | Checked |
| --- | --- | --- | --- |
| 1 | Model keys and the App key are repository secrets, not limited to the default branch | Secret protection rests on who can write to the repository | code, live |
| 2 | No independent check on the maintainer's own and factory-code PRs: author and approver are one person, and the scenario gate covers only `wi-*` PRs | Controls are tests, static checks, advisory AI review and self-reading | code |
| 3 | Sealed scenarios gate only the new ACs; 25 older ACs had no scenario on 2026-12-27, so `acceptance` is red on every PR | Regressions do not block, and a permanently red job is ignored | code (gate); docs (count, `collab/STATUS.md`) |
| 4 | The factory App can bypass the review rule; the only condition is the review script's own decision plus `required`. Never exercised successfully | A defect in one script or in the reviewers is enough to merge. Red tier is excluded | code, live |
| 5 | Scenarios are model-written code from issue text, run outside a container, filtered by an allow-list | A text filter is not a sandbox | docs ([learnings](../design/learnings.md)) |
| 6 | No durable evidence: records expire after 7 days, no tokens or cost, the builder's model name is written in the workflow | The product plan's measurement cannot be done on this data | code |
| 7 | No spend cap and no kill switch | A loop or abuse is stopped by hand | code |
| 8 | Agent jobs hold a model credential in a process with network access; the sandbox covers Maven, not the agent | Prompt injection is limited by tool grants, not by isolation | code |
| 9 | Release is a placeholder, and the only real deploy (the demo) skips the gate; no `concurrency` on `60-release`, so waiting approvals pile up | The last gate proves nothing yet | code |
| 10 | No merge queue plus strict up-to-date | Every merge sends other PRs back through verify and review, at model cost | live |
| 11 | The review comment is found by marker only, on the first page of comments; diffs are cut at 120 000 characters (the PR is then labelled for a person) | Possible duplicate or overwritten comment; partial review | code |
| 12 | Charters, the builder prompt and the gateway config describe tools the agents no longer have | Misleads readers and can mislead agents | code |

### The demo service (`app/`)

Checked: `code`. Meters and readings live in memory: a restart loses everything, and nothing bounds input or storage (issue #142). No authentication. `ReadingController` holds storage, locking, queries, aggregation and CSV in one class with no service or repository, so the ArchUnit rule on repository access matches nothing (`allowEmptyShould(true)`). Every query scans the whole list, and `CopyOnWriteArrayList` copies it on every write. This is acceptable for a factory target and wrong as an example of Spring design.

## Recommended next steps

1. Keys: ADR-0028 accepted on 2026-12-27. Build the `master`-only environment before a second person gets write access or outsiders are asked to install the factory.
2. Make `acceptance` green or meaningful: write the missing scenarios or retire those ACs, then gate the whole scope.
3. Write a durable run ledger with model, tokens and cost. The product plan's experiment depends on it (phase 1).
4. Build `FACTORY_PAUSED` and set spend budgets at the providers.
5. Decide on auto-merge: remove the App from the bypass list until a scenario gate covers regressions, or prove it on one PR.
6. Run scenarios in a container, as ADR-0025 does for Maven.
7. Add `concurrency` to the production job; record who accepts ADR-0017 now that its trigger fired.
8. Accept or reject the proposed ADRs; many older ones are built but still "Proposed".

## Changes needed in files this review did not touch

| File | Change |
| --- | --- |
| `factory/charters/builder.yaml` | `tools`: "edit the work item's paths, run `sandbox-mvn`" instead of "edit app/src/main, run mvn" |
| `factory/charters/tester.yaml` | Tool list and comment still mean Codex and direct `mvn` |
| `factory/prompts/builder.md`, `tester.md` | Say `sandbox-mvn` (today `30-build` appends a correction for the builder) |
| `factory/gateway/litellm-config.yaml` | Remove, or regenerate from `models.yaml` (still `azure/gpt-5`) |
| `AGENTS.md` | Commands: agents use `sandbox-mvn`. Run-summary reason codes differ from what `tools/run_record.py` writes |
| `CLAUDE.md`, `.claude/**` | None |
| `.github/workflows/60-release.yml` | Header comment says reviewers cannot be configured; they are |
| `.github/workflows/30-build.yml` | Header comment names Codex; model ID hardcoded here and in `08`, `10` |
| `tools/bootstrap.sh`, `.ps1` | Still ask for the legacy `FACTORY_APP_ID` variable |
| `README.md`, after PR 138 and 141 merge | Flow table still says Codex; setup still lists `FACTORY_APP_ID` as read by publish and asks for a merge queue without saying a personal account has none |
