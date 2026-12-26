# ADR-0023: A reviewer swap edits only factory/models.yaml, and no reviewer may hang the review

- **Status:** Proposed (Claude Code, 2026-12-26, asked for by @Qunfong). Merging the PR that adds it accepts it.
- **Decision makers:** @Qunfong
- **Modules:** `tools/review.py`, `tools/bench_reviewer.py`, `50-review.yml`, `factory/models.yaml`

## Context

In 12 of 30 review comments the grok-4.7 reviewer timed out twice at 480 s and returned nothing, so a review took about
20 minutes. Model names were also written into tests, messages and the workflow, so replacing a model meant changing
code. Measured on 2026-12-26 with `tools/bench_reviewer.py`: on PR #94 grok-4.7 at default effort gave no answer
within 600 s; Kimi-K3.1-Pro answered in 61 s.

## Decision

- A review call gives up at its first timeout. The tester keeps two attempts, because losing it loses a build.
- What must hold for any set of models is tested against `factory/models.yaml`: three different reviewers for amber
  and red, none the builder, red still needs a person, each reachable with the Azure values the workflow passes, and no
  reviewer timeout above 300 s. No test or code names a reviewer model.
- To swap a model: deploy it, measure it with `tools/bench_reviewer.py`, edit `factory/models.yaml`.

## Consequences

- A model that is slow once is lost for that review; with three reviewers two still answer.
- Kimi-K3.1-Pro is listed as Preview, which the maintainer accepted when merging. If it is withdrawn, its calls fail,
  the review completes with the other two, and `infra-failure` labels the PR until `factory/models.yaml` names another.
- A model outside Azure also needs a secret and a workflow change, on purpose: it sends the diff to a new party.
- Speed is measured, quality is not: nothing yet shows that a replacement finds what the old reviewer found.

## Re-evaluation Triggers

- A way to score reviewers on diffs with known defects exists: make it a condition of a swap.
