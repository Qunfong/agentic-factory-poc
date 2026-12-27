# ADR-0021: A solo maintainer uses the review bypass only through one tool, and every use is recorded and checked

- **Status:** Proposed (Claude Code, 2026-12-26, asked for by @Qunfong). Merging the PR that adds it accepts it.
- **Decision makers:** @Qunfong
- **Modules:** `tools/solo_merge.py`, `tools/check_merge_records.py`, `60-release.yml`

## Context

The review ruleset asks for a code-owner approval that the last pusher cannot give. Qun is the only person with push
access, so every PR Qun wrote or pushed to can only be merged with `--admin`. That was typed by hand and logged by
hand, so it was easy to merge a red or unreviewed head, or to forget the log.

## Decision

The rulesets do not change. The bypass is used only through `tools/solo_merge.py PR --reason TEXT`.

| Class | When |
| --- | --- |
| E1 | an agent PR the maintainer pushed to, or has to bring up to date |
| E2 | a PR the maintainer wrote |
| E3 | every changed path is tier green |

It refuses: a PR by anyone else; a draft, fork or non-`master` PR; an agent PR that can simply be approved; a
`required` check that is not green on the merged head; and, outside E3, an AI review that is missing, incomplete
(fewer than two reviewers), about another commit, or has a blocker or major finding without `--accept N=REASON`.
A head that only adds clean merges of `master` on top of the reviewed commit counts as reviewed. Red tier asks
for the PR number to be typed. The record is a PR comment bound to the merged head.

`60 release` fails when a commit on `master` since this check was added has neither an approval of the merged head
by another owner, member or collaborator (anyone can approve on a public repo; only theirs count),
nor the factory bot's auto-merge (ADR-0019), nor a record written by the person who merged it.

## Consequences

- This gives **no second pair of eyes**. It makes the bypass conditional, visible and checked. ADR-0017 stays.
- The check is detective: it runs after the merge, and a maintainer can add a record afterwards. The
  comment timestamp shows that.
- `55 merge record` runs the same check on every push to `master`, so a missing record shows at once, also for
  merges that do not touch `app/**`. The release still runs it and still blocks.
- Production approval stays a manual step and is not part of this tool.
- The check and the tool live in `tools/`, which the maintainer can change; red-tier review is the only control,
  as for every check.

## Revisit when

A second person can approve. Then delete the tool and use normal review.
