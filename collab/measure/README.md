# Measurement: five features through the factory, factory unchanged

Rule: nothing under `factory/`, `.github/` or `tools/` changes during these runs. A problem is written down here, not fixed. Only a run that is completely stuck is unblocked, and that is written down too.

| Run | Input | What it stresses | When |
| --- | --- | --- | --- |
| 1 | `run1-consumption.md` (feature) | domain logic and edge cases | alone, baseline |
| 2 | `run2-duplicates.md` (feature) | changing existing behaviour, concurrent requests | together with run 3 |
| 3 | `run3-design.md` (design idea) and `docs/design/inputs/meter-health.png` | an image as input, design stage, several work items | together with run 2 |
| 4 | `run4-ui.md` (feature) and `docs/design/inputs/meter-overview.png` | a UI design as input; HTTP scenarios cannot judge a screen, so a person compares page and picture | after run 1 |
| 5 | `run5-document.md` (design idea) and `docs/design/inputs/monthly-cost.pdf` | a two-page business document as input; the result is a design, ADR proposals and features | after run 3 |

Per run and per stage: machine time, waiting time for the maintainer, every command the maintainer types, every failure.

## Results

State on 2026-12-27 11:00 UTC. Times are GitHub timestamps.

| Run | Stage | Machine | Typed by the maintainer | What happened |
| --- | --- | --- | --- | --- |
| 1 (#115) | label to spec PR | 3m41 | label; scenarios: read, run, push | first draft refused (`java.math.BigDecimal`), second written |
| 1 (#115) | spec merge to verified PR (#118) | 8m18 | merge of #116 | all 8 criteria passed first time; review found year edge cases |
| 1 (#115) | merge to production | | approve, merge, approve deployment | released |
| 2 (#119) | scenarios | | run, push, label | 3 refusals on `java.math.BigDecimal`: stuck, unblocked by allowing `java.math` (#125) |
| 2 (#119) | label to spec PR (#126) | 3m42 | merge of #126 | |
| 2 (#119) | spec merge to PR (#128) | 9m05 | | Maven Central 429 broke the tester gate, rerun by hand. Red: two older tests expect 201 for a repeated reading, which the new criteria forbid. The builder may not edit them: waits for the maintainer |
| 3 (#120) | label to design PR (#123) | 3m15 | label | design writer read the picture; held for open questions |
| 4 (#121) | scenarios | | edit of the issue, run, push, label | 6 of 6 drafts refused (processes, files), then 3 of 3 (unicode escapes): stuck, unblocked by sharper criteria and one prompt line |
| 4 (#121) | label to spec PR (#129) | 3m04 | merge of #129 | |
| 4 (#121) | spec merge to verified PR (#131) | 5m54 | | all 4 criteria passed first time; review: overlapping refreshes can show stale rows; the page itself is not judged by any check |
| 5 (#122) | label to design PR (#124) | 5m34 | label | found the planted contradiction in the document; held for open questions |

## What the runs show so far

- Machine time per stage is 3 to 9 minutes. The long gaps are the factory waiting for the maintainer.
- Both times a feature got stuck before the build, it was the scenario writer's filter, and nothing retried or explained it on its own.
- A requirement that contradicts an older test is caught, but only after a full build, and no stage says so in words.
