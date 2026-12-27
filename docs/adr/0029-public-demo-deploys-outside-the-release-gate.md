# ADR-0029: A public demo on Vercel deploys from `master` outside the release gate

- **Status:** Proposed (config merged, PR 141; whether the Vercel project is connected is not verified)
- **Date:** 2026-12-27
- **Modules:** `app/vercel.json`, `app/Dockerfile.vercel`, `docs/deploy-vercel.md`

## Context

The release workflow deploys nothing yet, and outsiders cannot try the service.

## Decision

A throwaway demo on Vercel Hobby builds `master`. It is not a factory release: no staging, no release owner, no production approval. No secrets, database or real data behind it.

## Alternatives considered

- Make `60-release` deploy somewhere real: needs a target, credentials and cost.
- No demo: nothing to show.

## Consequences

Every merge to `master` can go live without the release owner. The app has no authentication and does not bound input or storage (issue #142). The demo must never be described as the factory's production.
