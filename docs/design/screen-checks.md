# Checking built screens (design, not built)

Decision: [proposed-screen-checks.md](../adr/proposed-screen-checks.md). Build after the five measured runs.

## Flow

```mermaid
flowchart LR
    B[build-test: jar] --> A[acceptance: hidden HTTP and browser scenarios]
    B --> S[screens: public fixtures, PNGs]
    A --> R[required]
    S --> R
    R --> V[advise after verify: model compares PNG and mockup, comments]
    V --> H[person looks, merges]
```

## 1. Gate: browser scenarios in `acceptance`

One job and one AC namespace, so `acceptance_scope.py` and the verdict logic of `acceptance_run.py` stay as they are. What changes is where things run.

| Container | Image | Mounted | Not in it |
| --- | --- | --- | --- |
| `app` | JRE, by digest | the jar, read-only | scenarios, tokens |
| `checks` | Playwright Java, by digest | scenarios, a filled Maven repository, a private log directory | tokens, model keys |

- Both join one `docker network create --internal` network. This replaces the `iptables` rule for `nobody`. Keep a negative egress probe, from both containers.
- The job itself still holds `ACCEPTANCE_REPO_TOKEN` for the checkout. No container gets it.
- Maven needs a filled repository before the network is cut: a warm-up step with network, then `mvn -o` in `checks`. The warm-up must include the surefire JUnit provider, which Maven resolves late.
- `checks` runs as `pwuser` with `--init`, `--ipc=host` and the Playwright seccomp profile, committed under a red path.
- HTTP scenarios take the base URL from `app.url` as today; it becomes `http://app:8080`. `write_scenarios.py` allows only `localhost:8080` literals, which is fine as long as scenarios read the property.

What a browser scenario asserts:

| Check | How |
| --- | --- |
| Texts and columns | roles and visible text: column headers in order, one row per seeded meter, cell values |
| Filled state | seed through `POST /meters` and `POST /readings` with random ids |
| Empty state | answer `GET /meters` with `[]` in the browser (request interception), so the shared app needs no reset |
| Error state | abort or answer 500 on the API calls in the browser, then check the message; release and press Refresh |
| No outside calls | fail on any request to a host other than the app |

Select by role and visible text. An `id` or CSS class is used only when the criterion names it, else the builder is judged on something it was never told.

## 2. Evidence: the `screens` job

- No secrets, no scenario checkout, same two containers.
- Fixtures per page: `docs/design/screens/<page>.json` (path, viewport, seed data, states), read from the **base commit**, so a build PR cannot choose what gets photographed.
- Fixed viewport (the mockup is 1400x900), time zone UTC, locale, animations off, fixed timestamps in the seed data.
- One PNG per state, uploaded with `actions/upload-artifact`. Version 7 has `archive: false` for a single unzipped file. Whether it then shows in the browser is not verified.
- The job is in `required` so a page that cannot be photographed is red. It judges nothing else.

GitHub has no API to attach a picture to a comment. The first version links the artifact from a PR comment (it expires). An inline picture would need the bot to push it to a branch through `publish.yml`; decide that only if clicking the link proves to be a bar.

## 3. Advice: compare with the mockup

Runs after verify, like `50-review`: trusted checkout, model secret in `factory-models`, no agent code executed.

- Input: the PNGs, and the mockup from the base commit. Nothing from the scenarios.
- Output: a list of differences (missing or extra text, column order, colour, alignment) in one PR comment that says it is advice.
- The model gets no tools. The PNG and the model's answer are untrusted: neutralise mentions and links before posting.
- Model: a non-Anthropic family from `factory/models.yaml`. Image input on the current Azure deployments is **not verified**.
- A failed call posts "no advice" and stays green.

## 4. Later: pixel diff

- Baseline: a PNG a person copied to `docs/design/approved/<page>-<state>.png` in a PR. Today only the work item's `paths` keep an agent out of it (ADR-0020), so the path guard needs a rule that refuses this folder.
- Compare only PNGs made by the same pinned image. An image bump means new baselines in the same PR.
- No screenshot assertion is documented for Playwright Java, so this is a small compare of our own that writes a diff picture.

## Supply chain

| Item | Pin |
| --- | --- |
| Playwright image | `tag@sha256:` in the workflow; bump by reviewed PR, at least 14 days old |
| Playwright library | exact version, equal to the image tag, or the browser is not found |
| JRE image for the app | `tag@sha256:` |
| Seccomp profile | committed file |
| Maven artifacts | exact versions; no hashes (gap). Look at Maven Resolver trusted checksums |

The acceptance repo is private, so its `pom.xml` is outside this repository's review and policy checks. The verify job should refuse a library version that differs from the image tag.

## What the builder can see

| Sees | Does not see |
| --- | --- |
| criteria, mockup, screen fixtures, its own screenshot | scenario code, selectors, seed values of the scenarios, the private log |

- The only result that leaves `acceptance` is `AC-…: pass|FAIL`. No screenshot, video or Playwright trace from that run is uploaded: they show the scenario data and steps.
- The public fixtures are not the scenario data. A page that hard-codes the fixture rows must still fail the gate.
- Residual risk: the browser runs the agent's page in the container that holds the scenarios. A sandbox escape could read them or forge a result. It could not send them out, except to the `app` container, whose log is never published.

## Drafting scenarios

`write_scenarios.py` needs a browser variant: allow `com.microsoft.playwright.` imports, and tell the model to use roles and visible text. `java.io` and `java.nio` stay forbidden. Widening the allow-list widens what a draft from untrusted issue text can do, so the person reading it remains the control.

For #121 this needs criteria such as: "with no meters the page shows `No meters registered yet.`" or "a meter without readings shows `No readings yet` in the column `Last reading`". The issue form should ask a UI feature for the visible texts of each state.

## Stays a human check

- Does it look right: spacing, colour, hierarchy, readability.
- Is the mockup itself right.
- Other screen sizes, keyboard use, screen readers. None of this is covered.
- Approving a pixel-diff baseline.
- Reading each drafted scenario.

## Open before building

- Whether the Playwright Java image contains Maven and a JDK 21; its documentation says neither. If not, another pinned way to run the tests is needed.
- Whether container user and runner user can share the private log directory.
- Which path pattern means "UI file" (proposed: `app/src/main/resources/static/**`).
- Image pull time per verify run.

Sources: [Playwright Java Docker](https://playwright.dev/java/docs/docker), [upload-artifact](https://github.com/actions/upload-artifact), [Playwright Java assertions](https://playwright.dev/java/docs/test-assertions).
