# ADR-0026: A maintainer's review comments start a builder fix round

- **Status:** Proposed (implemented, brief 033)
- **Date:** 2026-12-27
- **Modules:** `46-feedback.yml`, `tools/feedback.py`, `30-build.yml`

## Context

The builder reads the spec and the work item, not the conversation on the pull request. A review comment changed nothing.

## Decision

The label `factory:fix` on a `wi-<n>` pull request starts the next build round. Only comments from maintain or admin collaborators are passed on, size-capped and marked as data. The label is single-use. The round cap of 2 is shared with `45-fix-round`.

## Alternatives considered

- React to every comment: unbounded spend, and anyone who can comment could steer the agent.
- Brief 019's wider design (reply per thread, spec-writer revisions, no cap on human requests): not built.

## Consequences

Spec and design pull requests have no feedback loop. After two rounds a person takes over.
