# ADR-0027: A work item that declares `tools/` paths is built by a person

- **Status:** Proposed (implemented)
- **Date:** 2026-12-27
- **Modules:** `tools/route_work_item.py`, `30-build.yml`

## Context

`tools/` holds the factory's own guards. The tester writes Java tests, so for such a work item the builder cannot pass, and an agent editing its own guards is the change that most needs a person.

## Decision

`30 build` labels the work item `factory:manual`, comments, and starts no agent. The person builds it on branch `wi-<n>`, so dependent items unblock when it merges.

## Alternatives considered

- Python tests from the tester and `tools/**` write access for the builder: widens the agent's reach into the controls.

## Consequences

The factory does not build itself. Those changes reach `master` through the solo-maintainer exception (ADR-0021).
