# Measurement: three features through the factory, factory unchanged

Rule: nothing under `factory/`, `.github/` or `tools/` changes during these runs. A problem is written down here, not fixed. Only a run that is completely stuck is unblocked, and that is written down too.

| Run | Input | What it stresses | When |
| --- | --- | --- | --- |
| 1 | `run1-consumption.md` (feature) | domain logic and edge cases | alone, baseline |
| 2 | `run2-duplicates.md` (feature) | changing existing behaviour, concurrent requests | together with run 3 |
| 3 | `run3-design.md` (design idea) and `docs/design/inputs/meter-health.png` | an image as input, design stage, several work items | together with run 2 |

Per run and per stage: machine time, waiting time for the maintainer, every command the maintainer types, every failure.

## Results

| Run | Stage | Machine | Waiting | Typed | What happened |
| --- | --- | --- | --- | --- | --- |
