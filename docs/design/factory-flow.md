# Factory architecture (as built)

Last verified against code and repository settings: 2026-12-27, `master` at `87da79f`. Why it differs from the first design: [architecture review](../review/2026-12-27-architecture-review.md). Decisions: [docs/adr](../adr/index.md). The design this page replaces (walking-skeleton status, run links, backlog of 2026-11-13) is in this file's git history.

## Flow

```mermaid
flowchart TD
  I([Issue: feature or design<br/>label gate:intent-approved]) --> D{kind}
  D -->|design| S08[08 design<br/>design writer] --> DPR[design PR] -->|person merges| S12[12 decompose<br/>draft feature issues]
  S12 --> I
  D -->|feature| S10[10 spec<br/>spec writer] --> SPR[spec PR]
  SPR -->|person merges = plan gate| S20[20 breakdown<br/>work-item issues]
  S20 --> S25[25 dispatch<br/>WIP limit, unblock]
  S25 --> R{work item declares tools/ paths?}
  R -->|yes| MAN([factory:manual, a person builds it])
  R -->|no| T[30 build: tester<br/>OpenAI family, tool loop,<br/>Maven sandbox without network]
  T --> TG[tester gate<br/>has tests, compiles] --> B[builder<br/>Claude, no shell except sandbox-mvn]
  B --> WPR[work-item PR]
  WPR --> V[40 verify<br/>build, static, scope, acceptance]
  V -->|build or static red| S45[45 fix round<br/>classify, max 2] --> T
  WPR -->|label factory:fix| S46[46 feedback<br/>maintainer comments] --> T
  V -->|required green| S50[50 review<br/>three families, 2 of 3]
  S50 -->|complete, no open blocker or major,<br/>not red tier| AM[publish: auto-merge]
  S50 -->|otherwise| HUM([person merges<br/>tools/solo_merge.py])
  AM --> M[(master)]
  HUM --> M
  M --> S55[55 merge record<br/>approval, bot merge or solo record]
  M -->|app/** changed| S60[60 release<br/>records, image, staging, production approval]
  M -.-> DEMO([public demo on Vercel<br/>no release gate, ADR-0029])
  ACC[(private acceptance repo<br/>sealed scenarios)] -.read by one job.-> V
```

## Trust boundaries

| Boundary | How it is enforced | Where |
| --- | --- | --- |
| Who may start an agent | Maintainer, admin or the factory bot | `tools/authorize.py`, `authorize` jobs |
| Agents cannot write to GitHub | Agent jobs hold a read-only token and hand over a patch; only `publish.yml` holds the App key and pushes | [ADR-0004](../adr/0004-single-write-path-factory-bot.md) |
| What an agent may change | Path guard from the workflow's own commit; builder follows its work item's `Paths:` | [ADR-0005](../adr/0005-path-guard-and-risk-tier.md), [ADR-0020](../adr/0020-builder-guard-follows-work-item-paths.md) |
| Model-written code and model keys | Agent jobs run Maven only in a container without network; agents get no shell | [ADR-0025](../adr/0025-model-written-maven-runs-in-a-sandbox.md) |
| Sealed scenarios | Separate private repo, read by one `40 verify` job; app runs as `nobody` with egress blocked; only AC IDs and pass/fail are printed | [ADR-0007](../adr/0007-verify-fail-closed-and-ac-scope.md), [ADR-0022](../adr/0022-scenario-gate-for-new-work.md) |
| Merge | Ruleset: `required` check without bypass; review rule with bypass for repository admins and the factory App | `tools/bootstrap.sh`, [ADR-0019](../adr/0019-auto-merge-work-items.md), [ADR-0021](../adr/0021-solo-maintainer-merge-exception.md) |
| Model keys | Repository secrets; not restricted to `master` | [ADR-0028](../adr/0028-model-keys-stay-repository-secrets.md) |

## Stages

| Workflow | Does | Human action |
| --- | --- | --- |
| `08-design` | Design idea to design doc and ADR proposals | Intent label; merge the design PR |
| `12-decompose` | Merged design doc to draft feature issues | Approve each feature |
| `10-spec` | Feature to spec, plan, work items | Intent label |
| `20-breakdown`, `25-dispatch` | Work-item issues, WIP limit, unblock | Merge of the spec PR starts it |
| `30-build` | Tester, tester gate, builder, publish | None |
| `40-verify` | `required` = build-test + static + scope, plus a passing scenario for a work-item PR's own ACs | Write and approve scenarios (`tools/write_scenarios.py`, [ADR-0024](../adr/0024-scenario-writer.md)) |
| `45-fix-round`, `46-feedback` | Next build round, at most 2 | Review comments plus `factory:fix` |
| `50-review` | AI review, merge decision | Merge what is not auto-merged |
| `55-merge-record` | Fails when a commit reached `master` without approval or record | Post the record |
| `60-release` | Image to GHCR; staging and production deploy steps are placeholders | Approve production |

`tools/factory_status.py` lists everything that waits for the maintainer.

## Models

`factory/models.yaml` is the source of truth. On 2026-12-27: spec writer, design writer and builder are Claude through claude-code-action; the tester and one reviewer are the OpenAI family; the other reviewers are Moonshot and DeepSeek. All non-Claude models are Azure AI deployments behind one key. A verifier from another family checks a single-source finding. The Claude model ID is also written into the workflows.
