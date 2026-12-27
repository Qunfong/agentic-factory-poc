# Proposed: Built screens are gated by hidden browser assertions; pictures only advise

Status: Proposed (Claude Code, 2026-12-27, asked for by @Qunfong). Design only; nothing is built until the five measured runs are done. Modules: `40-verify.yml`, `50-review.yml`, `tools/`, `factory/`, acceptance repo. Design: [screen-checks.md](../design/screen-checks.md).

## Context

The hidden scenarios speak HTTP only, so the factory cannot judge what a browser shows. Issue #121 (meter overview, mockup `docs/design/inputs/meter-overview.png`) shows the gap: its four criteria read the raw response text without running scripts. A page with the right table head, an empty body and a broken script passes all four.

## Decision

This applies only to work items marked `"ui": true` in `work-items.json`: proposed by the spec writer, approved by a person at the plan gate, read from the base commit so a build PR cannot set or remove it. API-only work runs as today.

1. **Browser assertions gate.** Hidden scenarios may drive a headless Chromium (Playwright for Java): visible texts, columns, cell values, empty state, error state. They keep the `AC-F<n>-<m>` tags, so ADR-0022 applies unchanged. App and browser run in containers on a Docker network without internet, with no secret in either.
2. **A screenshot goes with the PR**, taken in a separate job from public fixtures. That job never checks out the scenarios.
3. **A vision model lists differences against the mockup.** Advice only: it never fails a check, starts a fix round or counts in the 2-of-3 review. It is not the builder's family.
4. **Later, a pixel diff against the last screenshot a person approved**, advisory until it has run without false alarms. Never against the mockup.
5. **A marked work item does not auto-merge** (exception to ADR-0019). A person opens the screenshot first.

## Alternatives

- **Run the browser for every PR.** Rejected: API work has nothing to see, and it would move today's `acceptance` job into containers.
- **An issue label as the mark.** Rejected: it can change after approval and is not in the reviewed diff.
- **A vision model as the gate.** Rejected: not reproducible, it can be steered by text rendered on the page, and a red result gives the builder nothing exact to fix.
- **Pixel diff against the mockup.** Rejected: a mockup is drawn with other fonts and spacing and carries notes such as "Other states". It never matches.
- **Browser tests in `app/src/test`.** Rejected as the gate: written by agents and visible to the builder.
- **HtmlUnit or another DOM emulator.** No browser image, but it is not what the user's browser runs and gives no screenshot.
- **Browser on the runner host, installed by `playwright install`.** Rejected: an unpinned download, and the existing egress rule covers only the user `nobody`.

## Consequences

- New CI dependency: the Playwright Java image (digest-pinned), the Playwright library in the acceptance repo and in the screenshot driver, and a JRE image for the app.
- Maven artifacts are pinned by version, not by hash. This is weaker than ADR-0009 asks.
- Playwright says its image is for testing and not for untrusted websites. The page under test is written by an agent, so the browser runs as a non-root user with the Chromium sandbox on, a seccomp profile, no internet and no secrets.
- UI regressions are only checked when a marked item runs: an API change that breaks a page stays unseen until then.
- A person who forgets the mark gets no screen check. A spec check catches items whose `paths` reach the static folder.
- UI criteria must name what a person sees. Criteria like those of #121 stay untestable in a browser.
- A UI work item costs one manual look before merge.

## Re-evaluation Triggers

- The advice is mostly noise over five UI PRs: drop step 3.
- The pixel diff raises no false alarm over five UI PRs: consider making it block.
- A second UI page or a front-end build tool appears: revisit the choice of Java for the browser code.
