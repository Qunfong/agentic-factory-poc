# Checking built screens (design, not built)

Decision: [proposed-screen-checks.md](../adr/proposed-screen-checks.md). Build after the five measured runs.

Scope: only work items marked as UI/UX. API work runs exactly as today.

## The mark

A work item carries `"ui": true` in `docs/specs/F<n>/work-items.json`.

- The spec writer proposes it; a person approves it at the plan gate, like `no_scenario`.
- `acceptance_scope.py` reads it from the **base commit** and outputs `ui=true|false`. A build PR that sets or removes it in its own tree changes nothing for itself.
- Not an issue label: a label can change after approval and is not part of the reviewed diff.
- A spec PR is red when an item without the mark has a `paths` entry that can match `app/src/main/resources/static/**`. The builder stays within its item's `paths` (ADR-0020), so an unmarked item cannot build a screen there. A page produced by Java code escapes this; the plan gate has to catch it.

| Work item | Runs |
| --- | --- |
| not marked | today's `acceptance` job, unchanged; no browser, no screenshot, auto-merge as now |
| marked | `acceptance-ui` instead, plus `screens`, `advise`, no auto-merge |

Scope for an unmarked PR, and for a PR that is not a work item, leaves out the ACs of marked items: their scenarios need a browser. The price: an API change that breaks a page is only seen at the next UI item.

## 1. Gate: `acceptance-ui`

Same scope, verdicts and `AC-…: pass|FAIL` output as `acceptance`; `required` takes the gate of whichever of the two ran. HTTP and browser scenarios both run here.

| Container | Image | Mounted | Not in it |
| --- | --- | --- | --- |
| `app` | JRE, by digest | the jar, read-only | scenarios, tokens |
| `checks` | Playwright Java, by digest | scenarios, a filled Maven repository, a private log directory | tokens, model keys |

- Both join one `docker network create --internal` network. Keep a negative egress probe from both.
- The job holds `ACCEPTANCE_REPO_TOKEN` for the checkout. No container gets it.
- Maven fills its repository in a warm-up step with network, then runs with `-o` in `checks`.
- `checks` runs as `pwuser` with `--init`, `--ipc=host` and the Playwright seccomp profile, committed under a red path.
- The base URL reaches the scenarios through `app.url`, here `http://app:8080`.

A browser scenario checks:

| Check | How |
| --- | --- |
| Texts and columns | column headers in order, one row per seeded meter, cell values |
| Filled state | seed through `POST /meters` and `POST /readings` with random ids |
| Empty state | answer `GET /meters` with `[]` in the browser (request interception) |
| Error state | answer 500 on the API calls in the browser, check the message, release, press Refresh |

Select by role and visible text. An `id` or CSS class only when the criterion names it, else the builder is judged on something it was never told.

## 2. Screenshot: `screens`

- No secrets, no scenario checkout, same two containers.
- `docs/design/screens/<page>.json` (path, viewport, seed data, states), read from the base commit.
- Fixed viewport (the mockup is 1400x900), UTC, fixed locale, animations off, fixed timestamps.
- One PNG per state as an artifact, linked from a PR comment. GitHub has no API to attach a picture to a comment, and the link expires.
- In `required` for marked items: a page that cannot be photographed is red.

## 3. Advice: `advise`

Runs after verify, like `50-review`: trusted checkout, model secret in `factory-models`, no agent code executed.

- Input: the PNGs and the mockup from the base commit. Output: one comment with differences, marked as advice.
- The model gets no tools. Picture and answer are untrusted: neutralise mentions and links.
- A non-Anthropic family from `factory/models.yaml`. A failed call posts "no advice" and stays green.

## 4. Later: pixel diff

Compare with a PNG a person copied to `docs/design/approved/`, made by the same pinned image. Advisory. The path guard must refuse that folder to agents. Playwright Java documents no screenshot assertion, so this is a small compare of our own.

## Supply chain

| Item | Pin |
| --- | --- |
| Playwright image | `tag@sha256:`, bumped by reviewed PR, at least 14 days old |
| Playwright library | exact version equal to the image tag; verify refuses a mismatch, because the acceptance `pom.xml` is outside this repository's review |
| JRE image | `tag@sha256:` |
| Seccomp profile | committed file |
| Maven artifacts | exact versions, no hashes (gap) |

## What the builder can see

It sees the criteria, the mockup, the screen fixtures and its screenshot. It does not see scenario code, selectors, scenario seed values or the private log.

- Only `AC-…: pass|FAIL` leaves `acceptance-ui`. No screenshot, video or trace from that run is uploaded.
- The public fixtures are not the scenario data: a page that hard-codes the fixture rows must still fail.
- Residual risk: the browser runs the agent's page next to the scenarios. A sandbox escape could read them or forge a result, but has no way out except the `app` log, which is never published.

## Writing a UI item

Criteria name what a person sees, for example: "with no meters the page shows `No meters registered yet.`". #121 has none like that. `write_scenarios.py` needs a `--ui` variant that also allows `com.microsoft.playwright.` imports; `java.io` and `java.nio` stay forbidden, and a person reads every draft.

## Stays a human check

Looks (spacing, colour, hierarchy, readability), whether the mockup is right, other screen sizes, keyboard and screen readers, approving a baseline, reading the scenarios, and marking the item at the plan gate.

## Open before building

- Whether the Playwright Java image contains Maven and a JDK 21; its documentation says neither.
- Whether the Azure deployments accept image input.
- Whether container user and runner user can share the private log directory.

Sources: [Playwright Java Docker](https://playwright.dev/java/docs/docker), [upload-artifact](https://github.com/actions/upload-artifact), [Playwright Java assertions](https://playwright.dev/java/docs/test-assertions).
