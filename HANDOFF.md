# Handoff to Claude Code

For interactive sessions that work on the factory itself. Factory agents do not read this.

State on 2026-12-27: the factory runs end to end, from issue to production approval. Staging and production deploy nothing yet.

## Read first
- [Factory architecture](docs/design/factory-flow.md): flow, trust boundaries, stages
- [Architecture review 2026-12-27](docs/review/2026-12-27-architecture-review.md): weak points, next steps, changes still owed to protected files
- [ADR index](docs/adr/index.md)
- [Product plan](docs/product/plan.md) (draft)
- `collab/STATUS.md`: run history, bypass log, open items

## Rules
- Small commits on a branch, one PR per task. The maintainer pushes and merges.
- Do not weaken a control to make something pass (gates, path guards, secret scoping, rulesets).
- `factory/**` is protected: propose the change, explain why.
- App features go through the factory: file an issue, do not implement by hand.
- When something is unknown (model names, limits), stop and ask.
- Open questions on a feature, spec or PR go as a comment there; the work waits for the reply there.

## Checks
- `python tools/run_tests.py`
- `mvn -B -f app/pom.xml verify`
- `python tools/factory_status.py` lists what waits for the maintainer

## Merging as the only maintainer
`python tools/solo_merge.py <PR> --reason "..."` ([ADR-0021](docs/adr/0021-solo-maintainer-merge-exception.md)). A merge without approval or record blocks the release.

## Skills
Interactive only; factory agents get the pinned skills in `factory/charters/`.
`pstack:poteto-mode`, `java-backend-skills:*` for the service, `doc-authoring-skills:write-adr` for decisions.
