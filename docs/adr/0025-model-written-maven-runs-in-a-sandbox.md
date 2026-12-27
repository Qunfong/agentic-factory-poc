# ADR-0025: Model-written Maven runs in a container without network, and agents get no shell

- **Status:** Proposed (implemented, PR 137)
- **Date:** 2026-12-27
- **Modules:** `tools/sandbox_mvn.py`, `tools/sandbox_fetch.py`, `30-build.yml`, policy check

## Context

Agent jobs hold model credentials. Maven runs any code the tests, the sources and the build file contain, so an agent that can run `mvn` can run its own code next to those credentials.

## Decision

Tester and builder run Maven only through `sandbox-mvn`: a digest-pinned image, no network, read-only file system, unprivileged user, capped memory and time, with `app/` and a dependency cache mounted read-only. The cache is filled beforehand from the workflow's own commit. No workflow grants a shell; the policy check enforces this.

## Alternatives considered

- Allow-list of shell commands: every entry is a new way to run code.
- Network rules on the runner: the agent's own process needs the network.

## Consequences

A work item that needs a new dependency cannot be built by an agent. `target/` stays in the sandbox. The sandbox covers Maven, not the agent process itself. PR 144 (open) makes the tester use a wrapper installed outside the checkout.
