# Product plan: independent verification for coding agents

Status: draft, 2026-12-27. Goal chosen by the maintainer: open source, and credible as more than a hobby. Nothing is sold.

## Position

> Green tests are not enough. Check behaviour the coding agent never saw, and publish what that catches.

The product is a gate for Java/Spring repositories: sealed acceptance scenarios that a coding agent cannot read,
run against the built artifact, with an evidence record per change. It works beside any agent (Copilot, Claude Code,
Codex, GitHub Agentic Workflows). The existing factory stays as the reference demo and is not the product.

## Why not "another agentic factory"

- Orchestration from issue to pull request is becoming standard, including in GitHub's own tooling.
- Gates enforced by the platform and cross-model review already exist in several places.
- Sealed tests are the rarest part. The idea is not new, and the hard part (real isolation, feedback that leaks
  nothing) is where the small projects found so far are weak. This gap is small and closing.

## What would make it credible

1. A measured answer, including a negative one, to: what do sealed scenarios catch that visible tests and AI review miss?
2. A threat model, with tests that try to steal the scenarios.
3. Every run published, failures included, with human minutes and model cost.
4. A stranger installs it on their own repository within an hour.

No claim of being first or only.

## Experiment (fix this before running it)

- 30 agent tasks on 2 or 3 public Spring repositories.
- Baseline: the agent with visible tests and AI review. Treatment: the same plus sealed scenarios.
- Record per task: defects caught only by sealed scenarios, false alarms, visible-green but sealed-red, leak
  attempts, human minutes, tokens and cost, who wrote and who read each scenario.
- Risk to test openly: a model that writes scenarios from the same specification as the coder may share its blind
  spots. Skipping the human reading step makes this worse and has to be reported.

## Phases

Assumes about 10 hours a week. Halve the scope if there is less.

| Phase | Weeks | Content | Done when |
|---|---|---|---|
| 0 Safe to publish | 1 | licence (AGPL-3.0, chosen 2026-12-27), third-party notices, pinned actions, secret scanning, opt-in auto-merge and bypass, placeholders instead of owner names, internal notes moved out | a fresh clone shows no maintainer-specific defaults and GitHub detects the licence |
| 1 Trustworthy core | 1-2 | model-run code cannot reach any key; correct model names in records; durable run ledger with cost | a canary test proves the isolation |
| 2 Extract the gate | 2-3 | one action plus one small manifest, no dependency on the demo service | it runs on an outside Spring repository |
| 3 Measure | 4-5 | the experiment above | raw data published, kill criteria applied |
| 4 Try by strangers | 6 | quickstart, one unedited recording with a failure in it, threat model | three people install it while observed |
| 5 Tell it | 7-8 | write-up, v0.1.0, one talk proposal, then wider channels | published |

Later, only if outside users ask: a manifest for the whole factory, reusable workflows, a second language.
A hosted service is not planned.

## Kill criteria

Downgrade to a written case study, without a tool, if any of these holds: no defect found in 30 tasks that visible
tests missed; false alarms outnumber real catches; no stranger installs it within an hour; fewer than 3 outside users
eight weeks after launch.

## Success, eight weeks after launch

5 outsiders ran it on their own repository, 2 opened a substantial issue or pull request, 1 talk or article accepted,
and someone else can reproduce the published result.

## Against this plan

- A clear specification and good tests may catch the same defects. Then the sealed layer is ceremony.
- GitHub or a review vendor could add sealed evaluation within a quarter. Acceptable for reputation, weak as a
  durable product.
- A reference factory might show more senior engineering than a narrow gate. That choice depends on whether the aim
  is users or reputation.

## Open decisions for the maintainer

1. Users or reputation first.
2. Hours per week.
3. Publication rights with respect to an employer (needs a check, possibly legal advice).
4. Personal e-mail addresses in the git history: accept, or publish a fresh snapshot.
5. Licence: decided, AGPL-3.0.

## Sources

- https://dora.dev/insights/balancing-ai-tensions/
- https://metr.org/blog/2026-02-24-uplift-update/
- https://www.infoq.com/news/2026/11/github-agentic-workflows-ga/
- https://github.com/agentrail-co/software-factory
- https://github.com/isumitjha/holdout
- https://arxiv.org/html/2605.21384v1 (preprint, not checked beyond a summary)
- https://code.claude.com/docs/en/legal-and-compliance
