# ADR-0024: Hidden scenarios are drafted from the acceptance criteria and approved by a person

- **Status:** Proposed
- **Date:** 2026-12-26
- **Decision makers:** Qun
- **Confidence:** medium

## Context

ADR-0022 blocks a work-item PR without passing scenarios for its own ACs. Writing them by hand is the
bottleneck: the run for F100 reported every AC in scope without a scenario. The builder is a Claude model,
and an oracle written by the same model family can share its mistakes.

## Decision

`tools/write_scenarios.py` drafts one test class per feature into a local clone of the acceptance repository.

- Input: the issue's title and acceptance criteria and the `HTTP API` section of `README.md` on `master`. Not the spec,
  the plan or the code.
- Model: the `scenario-writer` role in `factory/models.yaml`, else the `tester` role. Never the builder's family.
- A draft is refused unless every AC has a tagged test, it compiles, and it stays within `java.net`,
  `java.util`, `java.time` and JUnit.
- An existing file is never overwritten, the draft is not printed, and `--repo-dir` must be outside this repository.
- Drafting and running are two calls: `--app-url` runs only a file that already exists, so it can be read first.
- A person reads it, commits it and pushes it. Nothing is pushed or merged by the tool.

## Options considered

| Option | Verdict |
| --- | --- |
| Keep writing by hand | Independent, but in practice not done |
| Workflow in this repository | Rejected: public logs, and it would need write access to the oracle |
| The builder writes its own scenarios | Rejected: marks its own exam |
| Given/When/Then templates without a model | No model bias, but only trivial shapes |
| Draft by another model family, a person approves | Chosen |

## Consequences

- Vague criteria give weak tests: criteria must name status codes and problem types.
- Issue text is untrusted and ends up as code that runs in verify. The person reading it is the control;
  the allow-list only narrows the damage.
- Approving without reading turns the gate into theatre.
- `required`, the read-only `ACCEPTANCE_REPO_TOKEN` and the `gate:*` labels do not change.
- A later phase may run this as a workflow inside the acceptance repository, at a pinned commit of this tool.

## Re-evaluation Triggers

- Drafts are merged with a wrong or empty assertion, or reviewing one takes as long as writing it.
