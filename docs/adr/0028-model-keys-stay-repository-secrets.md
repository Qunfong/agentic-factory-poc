# ADR-0028: Model keys stay repository secrets until the environment of ADR-0011 is built

- **Status:** Accepted (@Qunfong, 2026-12-27): the risk is taken knowingly. Supersedes ADR-0011
- **Date:** 2026-12-27
- **Modules:** agent and review workflows, `tools/bootstrap.sh`

## Context

ADR-0011 was accepted: model secrets in a `factory-models` environment limited to `master`. It was never built. No job declares the environment and bootstrap stores the keys with `--repo`.

## Decision

Keep repository secrets while one maintainer is the only person with write access. Compensating controls: `authorize` before every job that spends model budget, the policy check, read-only agent tokens, agent code only in the sandbox (ADR-0025).

## Alternatives considered

- Build ADR-0011 now: the better control. The cost is one environment, one `environment:` line per model job and moving two secrets.

## Consequences

The keys are not limited to the default branch. **Revisit when:** a second person gets write access, or before asking outsiders to install the factory.
