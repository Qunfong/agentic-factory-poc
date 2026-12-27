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

| Run | Stage | Machine | Waiting | Typed | What happened |
| --- | --- | --- | --- | --- | --- |
| 1 (#115) | label to spec PR | 3m41 | | label, scenarios: read, run, push | first draft refused (`java.math.BigDecimal`), second written |
| 1 (#115) | spec merge to verified PR (#118) | 8m18 | | merge of #116 | all 8 criteria passed first time; review found year edge cases |
| 1 (#115) | merge of #118 | | | approve and merge | production approval pending at 02:09 UTC |
| 2 (#119) | scenarios | | | read, run, push, label | 3 refusals on `java.math.BigDecimal`: stuck, unblocked by allowing `java.math` |
| 3 (#120) | label to design PR (#123) | 3m15 | | label | design writer read the picture |
| 4 (#121) | scenarios | | | | 6 of 6 drafts refused (processes, files): stuck |
| 5 (#122) | design | | | label | running at 02:09 UTC |
