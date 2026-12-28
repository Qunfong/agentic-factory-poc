# Agentic factory: feature to production

You describe a feature in a GitHub issue, and AI agents on GitHub Actions write its spec, tests and code. Scripts gate every step, acceptance scenarios that the building agents cannot read check the result, and a person approves the plan and the production release.

**Status: proof of concept.** One maintainer, one small demo service (`app/`, meter readings), no real deployment yet. See [what is proven and what is not](#what-is-proven-and-what-is-not).

```mermaid
flowchart LR
  I([Feature issue]) -->|person labels| S[Spec PR]
  S -->|person merges| T[Tester<br/>OpenAI]
  T --> B[Builder<br/>Claude]
  B --> V{Verify<br/>build, static,<br/>sealed scenarios}
  V -->|build or static red<br/>max 2 rounds| B
  V -->|green| R[Review<br/>3 model families]
  R --> M([Merge])
  M --> P([Production<br/>person approves])
```

A person merges, except that a cleanly reviewed pull request outside the red risk tier may merge by itself. Every stage, trust boundary and design step: [factory architecture](docs/design/factory-flow.md).

![The meter overview page of the demo service: six made-up meters with their type, unit and last reading](docs/images/meter-overview.png)

*The demo service's overview page, built by the factory ([PR 131](https://github.com/Qunfong/agentic-factory-poc/pull/131)). The data is made up.*

## From issue to production

One real feature, the monthly cost of a meter ([issue 164](https://github.com/Qunfong/agentic-factory-poc/issues/164)), from what you type to what the service answers. The screens are real; GitHub's top bar and the avatars are cut out or hidden.

[Input](#input-the-issue) → [Process](#process) (spec, build, feedback, merge and release) → [Result](#result-the-running-feature)

### Input: the issue

**You do:** open **Issues → New issue → Feature**, fill in the title, *Problem and user* and numbered *Acceptance criteria*, tick the two readiness boxes and click **Create**.

![Recording of the Feature issue form being filled in with the title and acceptance criteria of issue 164, not submitted](docs/images/issue-form.gif)

![The filled Feature issue form](docs/images/issue-form.png)

The title and criteria of issue 164, exactly as they stand:

```text
GET /meters/{id}/cost?month=YYYY-MM returns the monthly cost of an electricity or ev_charger meter
```

```text
AC-1: For an electricity meter with 10 kWh at 2026-03-02T11:00:00Z and 5 kWh at 2026-03-07T11:00:00Z, GET /meters/{id}/cost?month=2026-03 returns 200 with {"meterId", "month": "2026-03", "tariffVersion": "2026-01", "currency": "EUR", "kwh": 15, "unroundedAmount": "4.05", "amount": "4.05", "bands": [{"band": "day", "kwh": 10, "rate": "0.30", "amount": "3.00"}, {"band": "night", "kwh": 5, "rate": "0.21", "amount": "1.05"}]}; both bands are always present, money is a JSON string with at least 2 decimals and no further trailing zeros, kwh is a JSON number.
AC-2: Month and band follow Europe/Amsterdam, night being 23:00 (inclusive) to 07:00 (exclusive) and all of Saturday and Sunday: on a weekday 2026-03-02T21:30:00Z (22:30) is day and 2026-03-02T22:00:00Z (23:00) is night; 2026-01-05T04:30:00Z and 2026-07-06T03:30:00Z (05:30) are night; 2026-03-02T06:00:00Z (07:00) is day; 2026-03-31T22:30:00Z counts in month 2026-04.
AC-3: Only the month total is rounded, half up to 2 decimals: three weekday day readings of 0.025 kWh give a day band amount "0.0225" and amount "0.02", and one of 0.15 kWh gives unroundedAmount "0.045" and amount "0.05".
AC-4: A month without readings gives kwh 0 and amount "0.00"; an unregistered meter gives 404 /problems/meter-not-found; a missing month or one not strictly YYYY-MM gives 400 /problems/validation-failed naming month; a gas, battery or transformer meter, or a month before 2026-01, gives 422 /problems/no-tariff with a detail naming the meter type or the month. A solar meter also gives 422 until the solar feature ships, so no scenario asserts on solar here.
```

Issue 164 was drafted by the factory from a [design idea](https://github.com/Qunfong/agentic-factory-poc/issues/122), so it has no *Problem and user* text; the recording leaves that field empty. The form requires it when you file one yourself.

Before you label it, draft the sealed scenarios, read them and commit them to your private acceptance repository ([commands](#local-maintainer-tools)). Then add the label: on the issue, **Labels → `gate:intent-approved`**. Nothing runs until a product owner does this.

![Issue 164 with the labels feature and gate:intent-approved](docs/images/feature-issue.png)

### Process

| Step | The factory does | A person decides |
| --- | --- | --- |
| Spec | Opens a spec PR with spec, plan and work items | Merge it: the plan gate |
| Build | Creates work-item issues, writes tests and code, opens a PR, runs the checks and the AI review | Nothing, unless you want changes |
| Feedback | Runs the builder again with your comments | Comment, then add `factory:fix` |
| Merge | Merges by itself only a cleanly reviewed PR outside the red risk tier | Merge everything else |
| Release | Builds an image and runs the staging step | Approve production |

Work that touches `tools/` is built by a person. Larger ideas start one step earlier: a design issue with the same label gives a design PR, and merging it gives draft feature issues. Workflow by workflow: [factory architecture](docs/design/factory-flow.md).

#### 1. Spec pull request

**You do:** read `spec.md`, `plan.md` and `work-items.json` under **Files changed**. Then approve (**Submit review → Approve**) and click **Squash and merge**. As the only maintainer you cannot approve as a second person; use [`solo_merge.py`](#local-maintainer-tools), which records why.

![Recording of spec pull request 183: overview, changed files and the recorded solo-maintainer exception](docs/images/spec-pr.gif)

![Spec pull request 183, opened by the factory bot](docs/images/spec-pr.png)

For this feature the maintainer ran a script that merged the spec PR; the record on the PR says so.

#### 2. Work-item pull request

**Automatic:** the tester writes tests, the builder writes the code, the PR opens, `40 verify` runs, and three model families review it.

![Recording of pull request 185: overview, verify run, AI review and changed files](docs/images/work-item-pr.gif)

![Pull request 185 with the labels agent, tier:red and needs-human-review](docs/images/work-item-pr.png)

![Verify run for pull request 185: build-test, static, scope and required are green, acceptance is red](docs/images/verify-run.png)

The red `acceptance` job is real. All four criteria of this work item passed; three older criteria failed. Only the work item's own criteria block its pull request, which is a [known gap](#what-is-proven-and-what-is-not).

![AI review comment: three reviewer families, single-source findings verified by another family, red tier so a person must review](docs/images/ai-review.png)

The review is advisory. This pull request touched billing code, which is red tier, so a person had to merge it.

#### 3. Give feedback on the pull request

**You do:**

1. Under **Files changed**, click **+** on a line, write what must change and click **Comment**, or **Start a review** and then submit the review. A pending review is not visible to the factory.
2. On the pull request, **Labels → `factory:fix`**.

![Recording of adding a line comment and finding the factory:fix label, without submitting or applying either](docs/images/feedback.gif)

![A line comment on a changed file, typed but not submitted](docs/images/feedback-comment.png)

![The label picker showing factory:fix](docs/images/feedback-label.png)

**What the builder reads:** line comments, conversation comments and review summaries on that open PR, written by a maintainer or admin. The newest 50 are passed on, each cut at 2000 characters. Comments from bots, the AI review included, and from people with less access are left out: to have a review finding fixed, say so in your own comment. Only the builder runs again; the tests of the first round stay.

**Limits:** two fix rounds per work item, shared with the automatic rounds after a red build or static check. The label removes itself. After the cap the work item gets `escalated` and you take over: push your own commits to the `wi-<n>` branch, or close the PR.

**Spec and design pull requests** have no feedback loop, so `factory:fix` does nothing there. Edit the files on the PR's branch yourself. You can also change the issue text and add the intent label again, which runs the writer once more; it reads the issue, not the PR comments.

#### 4. Merge and release

**You do:** merge as in step 1. Then open **Actions → 60 release →** the run, click **Review deployments**, tick `production` and click **Approve and deploy**.

![Release run with four green jobs and a production deployment approved by the maintainer](docs/images/release-approval.png)

The approval is real; the deployment is not yet. The staging and production steps only print a line. Orchestration in this POC is GitHub Actions plus issue labels and workflow dispatch; production would replace it with a durable workflow engine (ADR-015).

### Result: the running feature

There is no hosted environment behind the release, so run the merged code yourself:

```bash
mvn -f app/pom.xml spring-boot:run
```

Register a meter, post the two readings of AC-1 and ask for the month:

```bash
curl -i -X POST http://localhost:8080/meters -H 'Content-Type: application/json' -d '{"id":"m-1","type":"electricity"}'
curl -i -X POST http://localhost:8080/readings -H 'Content-Type: application/json' -d '{"meterId":"m-1","takenAt":"2026-03-02T11:00:00Z","kwh":10}'
curl -i -X POST http://localhost:8080/readings -H 'Content-Type: application/json' -d '{"meterId":"m-1","takenAt":"2026-03-07T11:00:00Z","kwh":5}'
curl "http://localhost:8080/meters/m-1/cost?month=2026-03"
```

The response, which matches AC-1:

```json
{"meterId":"m-1","month":"2026-03","tariffVersion":"2026-01","currency":"EUR","kwh":15,"unroundedAmount":"4.05","amount":"4.05","bands":[{"band":"day","kwh":10,"rate":"0.30","amount":"3.00"},{"band":"night","kwh":5,"rate":"0.21","amount":"1.05"}]}
```

![Recording of the cost request for an empty month and for March in a browser](docs/images/request.gif)

![The pretty-printed cost response for March 2026](docs/images/cost-response.png)

## What is proven and what is not

State on 2026-12-28.

| Proven | Evidence |
| --- | --- |
| Agents wrote 23 work-item pull requests that were merged; 15 without a commit by a person (branch updates aside), 8 needed one | [merged PRs by the factory bot](https://github.com/Qunfong/agentic-factory-poc/pulls?q=is%3Apr+is%3Amerged+author%3Aapp%2Fagentic-factory-bot-qunfong) |
| A feature goes from label to spec PR in about 3 to 4 minutes, and from spec merge to verified PR in about 6 to 9 | [measured runs](collab/measure/README.md) |
| Sealed scenarios run against the built app and block a work-item PR whose own criteria have no passing scenario | [ADR-0022](docs/adr/0022-scenario-gate-for-new-work.md), [measured runs](collab/measure/README.md) |
| AI review raised problems that the other checks passed | [measured runs](collab/measure/README.md) |
| A design idea became a design doc and then draft feature issues | [design D68](https://github.com/Qunfong/agentic-factory-poc/pull/69), [issue 70](https://github.com/Qunfong/agentic-factory-poc/issues/70) |
| A maintainer's review comment started a fix round | [PR 92](https://github.com/Qunfong/agentic-factory-poc/pull/92) |

| Not yet | State |
| --- | --- |
| Real deployment | The release builds an image and asks for approval; the staging and production steps only print a line |
| Proof that sealed scenarios catch what tests and AI review miss | Not measured; the experiment is in the [product plan](docs/product/plan.md) |
| Regression gate | Older criteria do not block a work-item PR. On 2026-12-28 three of them fail, so the `acceptance` job is red without blocking |
| Auto-merge and the automatic fix round | Built; no merge by the bot yet, and no recorded run that turned a red PR green |
| Cost control | No spend cap, no kill switch, no cost record per run |
| Separation of duties | One person holds every human role |
| Use on another repository | Never tried |

The full list of weak points: [architecture review](docs/review/2026-12-27-architecture-review.md).

## Try it

**The demo service**, with Java 21 and Maven. Data lives in memory, and the page is empty until you register a meter (examples under [HTTP API](#http-api)):

```bash
mvn -f app/pom.xml spring-boot:run
```

Then open <http://localhost:8080/overview.html>.

**The factory's own checks**, with Python 3 and no model keys:

```bash
python tools/run_tests.py
```

**The factory on your own repository** needs a GitHub App, a second private repository and paid model accounts: see [one-time setup](#one-time-setup-github). Read [before you run it](#before-you-run-it) first.

## Before you run it

This is a proof of concept, not a product, and it comes without warranty or support.

- **Bring your own model keys. You pay.** Every run calls paid models on your accounts: a Claude subscription token and Azure AI deployments. Nothing here caps your spend. Set budgets with your providers, and check that their terms allow use from CI.
- **Your code goes to the model providers.** Specs, issues, source code and diffs are sent to Anthropic and to the models you deploy in Azure AI.
- **Do not run it on a repository with real secrets or real data.** Agents act on issue and comment text in jobs that hold a model credential. The code they write runs in a sandbox without network, which is one control, not a guarantee. Use a repository you can afford to lose, with keys made for it that you can revoke.

## What you need

A GitHub repository (public on a Free plan, because of the rulesets), a factory-bot GitHub App, the model accounts above, a second private repository for the acceptance scenarios, and locally Java 21, Maven, Python 3 and the `gh` CLI. Fork or copy the repository, replace the owner in `.github/CODEOWNERS` with your own login or team, and follow [One-time setup](#one-time-setup-github).

## Documentation

- [Factory architecture](docs/design/factory-flow.md): flow, trust boundaries, stages, models
- [Decisions (ADRs)](docs/adr/index.md)
- [Architecture review](docs/review/2026-12-27-architecture-review.md)
- [Learnings](docs/design/learnings.md): what broke and what changed because of it
- [Product plan](docs/product/plan.md) (draft)
- [Security](SECURITY.md)
- [Demo deploy on Vercel](docs/deploy-vercel.md)
- [Contributing and licence](#contributing-and-licence): AGPL-3.0-only

## HTTP API

Run the meter service with `mvn -f app/pom.xml spring-boot:run`. It listens on `http://localhost:8080`, and errors come back as `application/problem+json` (RFC 9457). Every endpoint can also return 405 for the wrong method, 415 for the wrong content type and 500 for a server error. These are not repeated in the table.

| Endpoint | Success | Errors |
| --- | --- | --- |
| `POST /meters` | 201 Created, body `{"id", "type", "unit"}` | 400: `id` blank, missing or longer than 64 characters (UTF-16 code units), exactly `health` (reserved, message `is reserved`), `type` missing or unknown (`electricity`, `solar`, `ev_charger`, `gas`, `battery`, `transformer`; case-sensitive), or unreadable JSON. 409: `id` already registered (`/problems/meter-already-registered`) |
| `GET /meters` | 200 OK, JSON array of `{"id", "type", "unit"}` ordered by `id` (empty if none) | none specific |
| `POST /readings` | 201 Created, body echoes the reading; 200 OK with the stored reading when `meterId`, `takenAt` and `kwh` match one | 400: `meterId` blank, missing or longer than 64 characters (UTF-16 code units), `takenAt` missing, not an ISO-8601 instant or outside `0000-01-01T00:00:00Z`..`9999-12-31T23:59:59Z`, `kwh` missing, negative, or with more than 12 integer digits or 30 decimal places, or unreadable JSON. 404: meter not registered (`/problems/meter-not-found`). 409: same meter and time with another `kwh` (`/problems/reading-conflict`). 507: new reading while the store holds `meter.limits.max-readings` readings (default 10000, all meters; `/problems/store-full`); delete readings to free room |
| `GET /meters/health` | 200 OK, JSON array of `{"meterId", "statuses"}`, one per registered meter ordered by `meterId` (empty if none); `statuses` is `["SILENT"]` when the meter has no reading dated not after now or its latest such reading is more than 24 h old, else `["OK"]`; future-dated readings are ignored | none specific |
| `GET /meters/{id}` | 200 OK, `{"id", "type", "unit"}` | 404: meter not registered |
| `GET /readings?meterId={id}` | 200 OK, JSON array ordered by `takenAt` (empty if none). Optional `from`, `to` (instants, inclusive), `page` (from 0), `size` (1 to 100, default 20). Without `meterId`: all meters | 400: invalid `from`, `to`, `page` or `size` |
| `GET /readings/latest?meterId={id}` | 200 OK, the newest reading | 400: `meterId` missing. 404: meter not registered, or no reading (`/problems/reading-not-found`) |
| `GET /meters/{id}/consumption?from={date}&to={date}` | 200 OK, `[{"date", "kwh"}]`, one entry per UTC date | 400: date missing or not `YYYY-MM-DD`, `from` after `to`, or more than 31 dates. 404: meter not registered |
| `GET /meters/{id}/cost?month={YYYY-MM}` | 200 OK, `{"meterId", "month", "tariffVersion", "currency", "kwh", "unroundedAmount", "amount", "bands"}` for an `electricity` or `ev_charger` meter; `bands` is `[{"band": "day", ...}, {"band": "night", ...}]` with `kwh`, `rate`, `amount`. Money values are decimal strings; only `amount` is rounded (half up, 2 decimals). Month and band are in Europe/Amsterdam time; night is Saturday, Sunday, or 23:00 to 07:00 | 400: `month` missing or not `YYYY-MM`. 404: meter not registered. 422: meter type not priced, or month before the first tariff version (`/problems/no-tariff`) |
| `GET /readings/export` | 200 OK, all readings as CSV (`meterId,timestamp,value`) | none specific |
| `GET /overview.html` | 200 OK, read-only overview page | none specific |
| `GET /readings/count` | 200 OK, `{"count": n}` | none specific |
| `GET /readings/count?meterId={id}` | 200 OK, `{"count": n}` for that meter (0 if none) | 404: meter not registered (`/problems/meter-not-found`) |
| `DELETE /readings?meterId={id}` | 204 No Content, also when the meter has no readings | 400: `meterId` parameter missing |

Cost months are Europe/Amsterdam calendar months, while daily consumption uses UTC dates. A reading at `2026-03-31T22:30:00Z` is on 2026-03-31 in `/consumption` but is billed in `2026-04` by `/cost`.

Register a meter:

```bash
curl -i -X POST http://localhost:8080/meters \
  -H 'Content-Type: application/json' \
  -d '{"id": "m-1", "type": "electricity"}'
```

Post a reading (`takenAt` is a UTC ISO-8601 instant, `kwh` is a non-negative decimal):

```bash
curl -i -X POST http://localhost:8080/readings \
  -H 'Content-Type: application/json' \
  -d '{"meterId": "m-1", "takenAt": "2026-01-01T00:00:00Z", "kwh": 12.5}'
```

Diagram, trust boundaries and stages: [factory architecture](docs/design/factory-flow.md).

## Local maintainer tools

Run these from a clone of your repository, with Python 3 and a signed-in `gh` CLI.

See what waits for you:

```bash
python tools/factory_status.py
```

Draft the sealed scenarios for feature issue 12. This needs a local clone of the acceptance repository, Java and Maven, and the Azure AI key in `AZURE_OPENAI_API_KEY` (the script asks if it is missing):

```bash
python tools/write_scenarios.py 12 --repo-dir ../meter-acceptance
```

Read the file it wrote. Then start the service from `master` and run the scenarios against it:

```bash
python tools/write_scenarios.py 12 --repo-dir ../meter-acceptance --app-url http://localhost:8080
```

Bring a pull request up to date with `master`. It verifies, commits in a temporary worktree and prints the push command. It runs the branch's tests on your machine, so read an agent's pull request first:

```bash
python tools/merge_master.py 34
```

Merge as the only maintainer, with a recorded reason ([ADR-0021](docs/adr/0021-solo-maintainer-merge-exception.md)). `--dry-run` shows what would happen:

```bash
python tools/solo_merge.py 34 --reason "read the diff and the review" --dry-run
```

## Model families

| Role | Family | Why |
| --- | --- | --- |
| Spec writer, builder | Claude (Claude Code) | Strongest coding harness; skills and plugins |
| Tester | OpenAI (Codex) | Another family than the builder, so tests do not share its blind spots |
| Reviewers amber and red | OpenAI + Moonshot (Kimi) + DeepSeek | Three independent families, none the builder's. A finding raised by 2 of 3 is strong; a single-source finding is verified by another family |

Routing and the exact model and deployment names live in `factory/models.yaml`. The OpenAI, Moonshot and DeepSeek models are deployments on one Azure AI resource with one key; deploy them under those names or change the file. Red-tier PRs always get `needs-human-review`. A reviewer the providers rate-limit is an `infra-failure`; with fewer than 2 reviewers answering the review is incomplete and gets `needs-human-review`, never a pass. `python tools/check_secrets_env.py` shows which roles can run.

## One-time setup (GitHub)

1. **Secrets:** `CLAUDE_CODE_OAUTH_TOKEN` (`claude setup-token`), `AZURE_OPENAI_API_KEY`, `ACCEPTANCE_REPO_TOKEN` (read-only, acceptance repo only), `FACTORY_APP_PRIVATE_KEY`.
2. **Variables:**
   - `GATE_ROLES` = `{"gate:intent-approved": ["<po-login>"]}`
   - `WIP_LIMIT` = `3`
   - `AZURE_OPENAI_ENDPOINT` = `https://<resource>.openai.azure.com` (no trailing slash)
   - `AZURE_AI_V1_ENDPOINT` = `https://<resource>.services.ai.azure.com/openai/v1` (tester and reviewers; same key as `AZURE_OPENAI_API_KEY`)
   - `ACCEPTANCE_REPO` = `<org>/meter-acceptance`
   - `FACTORY_APP_ID` = the factory-bot App's id (publish reads it; `FACTORY_APP_CLIENT_ID` replaces it once publish moves to `client-id`)
   - `FACTORY_APP_CLIENT_ID` = the App's public client id
3. **Labels:** `feature`, `gate:intent-approved`, `spec`, `work-item`, `queued`, `blocked`, `agent`, `escalated`, `tier:green`, `tier:amber`, `tier:red`, `round:1`, `round:2`, `factory:builder-failed`, `needs-human-review`, `infra-failure`.
4. **Branch protection on the default branch, `master`:**
   - require a PR with 1 approval, plus CODEOWNERS review;
   - dismiss stale approvals on new commits (ADR-009);
   - require the status check `required`, reported by GitHub Actions only ([ADR-0013](docs/adr/0013-ruleset-tightenings.md));
   - squash merges only, and linear history (ADR-0013);
   - require the merge queue, which squashes too;
   - do not let agents (factory-bot) approve.
5. **Environments:** `staging`; `production` with required reviewer = release owner and "prevent self-review".
6. **Acceptance repo:** create a private repo from `acceptance-repo-example/`. Only the product owner and QA can write to it. `python tools/write_scenarios.py <issue> --repo-dir <clone>` drafts a feature's scenarios for you to read and commit (ADR-0024).
7. **Skills:** each agent loads only its charter's skills, pinned by hash in `factory/skills.lock.yaml`, via `tools/load_skills.py <role>`. Third-party skills are vendored at a reviewed commit by `tools/vendor_skills.sh`. No workflow installs a plugin.

### Bootstrap

`tools/bootstrap.sh` (bash) and `tools/bootstrap.ps1` (Windows PowerShell 5.1+) script steps 2 to 5: labels, variables, environments and two rulesets on the default branch (`~DEFAULT_BRANCH`, here `master`). `factory-default-branch` blocks deletion and force pushes, requires linear history, and requires the `required` check and, unless `--no-merge-queue`, the merge queue with squash merges. The check is pinned to the GitHub Actions app (`integration_id` 15368), so a commit status named `required` from any other app or token does not satisfy it. `factory-default-branch-review` requires a code-owner approval and allows only squash merges. `--apply` reads both rulesets back and stops unless GitHub shows these values. The scripts print what they would do by default; add `--apply` / `-Apply` to execute. They never set secrets: they print the `gh secret set` commands for you to run.

```bash
tools/bootstrap.sh --org my-org --repo agentic-factory-poc --po-logins po-user --release-owner rel-owner \
  --factory-bot-login '<app-slug>[bot]'
tools/bootstrap.sh --org my-org --repo agentic-factory-poc --po-logins po-user --release-owner rel-owner \
  --factory-bot-login '<app-slug>[bot]' --apply
```

```powershell
.\tools\bootstrap.ps1 -Org my-org -Repo agentic-factory-poc -PoLogins po-user -ReleaseOwner rel-owner -FactoryBotLogin '<app-slug>[bot]'
.\tools\bootstrap.ps1 -Org my-org -Repo agentic-factory-poc -PoLogins po-user -ReleaseOwner rel-owner -FactoryBotLogin '<app-slug>[bot]' -Apply
```

Run with `--help` / `-Help` for team slugs, `--azure-openai-endpoint` and the other options.

**Personal account.** Bootstrap looks up whether `--org` is a user or an organisation, or takes `--owner-type user|org` for a dry run without network. A personal account has no teams, so code owners are logins and the team checks are skipped. A merge queue needs an organisation, so pass `--no-merge-queue`. With one maintainer, two weakenings are approved in [ADR 0002](docs/adr/0002-single-maintainer-bypass.md), each behind its own flag and off by default: `--admin-bypass-via-pr` lets repository admins merge a PR without an approving review. It bypasses only `factory-default-branch-review`, so required checks still block and direct pushes stay blocked. It also skips the squash-only setting, but linear history still holds, so a bypassed merge can squash or rebase and never adds a merge commit. `--allow-self-review` lets the production reviewer approve their own deploy. Run `--apply` only after the repo is public. Before that, GitHub Free refuses rulesets on the private repo, and bootstrap stops before it changes anything.

```bash
tools/bootstrap.sh --org '<your-login>' --repo '<your-repo>' --po-logins '<your-login>' --release-owner '<your-login>' \
  --factory-bot-login '<app-slug>[bot]' --factory-app-client-id '<app-client-id>' --no-merge-queue
```

This prints what it would do. Add `--apply` to execute. Add the two bypass flags only if you have read ADR 0002 and accept what they give up.

`--apply` also turns Discussions off, turns on private vulnerability reporting (the route in `SECURITY.md`), and makes every outside contributor's fork PR wait for approval before workflows run. GitHub accepts the last two only on a public repo, so rerun `--apply` right after the repo goes public. `FACTORY_BOT_LOGIN` is the App's bot login: the `authorize` job lets it, a maintainer or an admin start an agent, and nobody else.

### Before the repo goes public

Run the pre-publish scan on a full clone (not a linked worktree), with the client-name deny-list kept outside the repo. It needs Docker and prints only counts and commit or file ids. It exits 0 only when gitleaks and the deny-list both pass.

```bash
tools/prepublish_check.sh --deny-list ~/private/deny-list.txt --repo path/to/clone
```

```powershell
.\tools\prepublish_check.ps1 -DenyList $HOME\private\deny-list.txt -Repo path\to\clone
```

## Local or cloud

- **Local (devcontainer or your machine with Claude Code):** write and test skills, prompts and charters; run one builder by hand on a branch.
- **Cloud (GitHub Actions):** every factory run. Only there do you get ephemeral runners, scoped secrets per job, run records and required checks.

## Demo deploy

For a free public demo outside the release gate, see [docs/deploy-vercel.md](docs/deploy-vercel.md).

## POC shortcuts (fix before production)

| Shortcut | Production form |
| --- | --- |
| Provider keys as job secrets | Model gateway with a key per run (`factory/gateway/litellm-config.yaml`) |
| Path guard script after each agent | Tool gateway with per-tool scopes |
| Labels and workflow dispatch as state | Durable workflow engine |
| Run records as artifacts | Append-only, hash-chained store |
| Factory config in this repo under CODEOWNERS | Separate factory-config repo that agents cannot write to |
| GitHub-hosted runners | Untrusted runner pool without network access to internal systems |
| One Azure OpenAI deployment is both the tester and a verifier/reviewer | A separate model family, or at least a separate deployment, per role (ANSWERS Q1) |
| DeepSeek reviewer is a flash model the Azure catalog lists as Preview; red tier keeps mandatory human review | A generally available DeepSeek model, and a decision on the red-tier rule from brief 015's measurements |
| A reverted work item's ACs stay in the regression scope: the regression goes red and a person decides. Retiring them takes a spec PR that marks them retired | An AC lifecycle with an explicit retire step (ANSWERS Q25) |

## Contributing and licence

See [CONTRIBUTING.md](CONTRIBUTING.md). The factory is licensed under the [GNU Affero General Public License v3.0 only](LICENSE) (`AGPL-3.0-only`); see [NOTICE](NOTICE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). If you change the factory and distribute it, or let others use your changed version over a network, the licence requires you to offer them your source.

The licence covers the factory: the files in this repository. It does not by itself apply to code the agents write for you in your own repository. Code that copies or is built on files from this repository, including the sample service in `app/`, stays under the AGPL. Your model providers' terms also apply to what their models produce. This is a plain-language summary, not legal advice; the [licence text](LICENSE) decides.
