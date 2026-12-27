# Agentic factory POC: feature to production

A proof of concept of a software factory on GitHub Actions. You describe a feature in a GitHub issue; AI agents write the spec, the tests and the code; scripts gate every step; a person decides what is merged and what goes to production. It follows the *Agentic Software Factory – Logical Reference Architecture*. The code it builds is a deliberately small Spring Boot service (`app/`, meter readings).

## What happens to one feature

1. You open a feature issue and label it `gate:intent-approved`.
2. An agent opens a pull request with a spec, a plan and work items. Merging it approves the plan.
3. Per work item, a tester from one model family writes failing tests and a builder from another makes them pass.
4. The pull request is built, scanned and checked against hidden acceptance scenarios that the agents are not given.
5. Reviewers from three other model families comment on it.
6. It is merged, deployed to staging, and waits for a person to approve production.

[The flow in detail](docs/design/factory-flow.md) · [decisions](docs/adr/index.md) · [security](SECURITY.md)

## Before you run it

This is a proof of concept, not a product, and it comes without warranty or support.

- **Bring your own model keys. You pay.** Every run calls paid models on your accounts: a Claude subscription token and Azure AI deployments. Nothing here caps your spend. Set budgets with your providers, and check that their terms allow use from CI.
- **Your code goes to the model providers.** Specs, issues, source code and diffs are sent to Anthropic and to the models you deploy in Azure AI.
- **Do not run it on a repository with real secrets or real data.** Agents act on issue and comment text, and run code they wrote on a runner with network access, in jobs that hold a model credential. Use a repository you can afford to lose, with keys made for it that you can revoke.

## What you need

A GitHub repository (public on a Free plan, because of the rulesets), a factory-bot GitHub App, the model accounts above, a second private repository for the acceptance scenarios, and locally Java 21, Maven, Python 3 and the `gh` CLI. Fork or copy the repository, replace the owner in `.github/CODEOWNERS` with your own login or team, and follow [One-time setup](#one-time-setup-github).

## HTTP API

Run the meter service with `mvn -f app/pom.xml spring-boot:run`. It listens on `http://localhost:8080`, and errors come back as `application/problem+json` (RFC 9457). Every endpoint can also return 405 for the wrong method, 415 for the wrong content type and 500 for a server error. These are not repeated in the table.

| Endpoint | Success | Errors |
| --- | --- | --- |
| `POST /meters` | 201 Created, body `{"id", "type", "unit"}` | 400: `id` blank or missing, `type` missing or unknown (`electricity`, `solar`, `ev_charger`, `gas`, `battery`, `transformer`; case-sensitive), or unreadable JSON. 409: `id` already registered (`/problems/meter-already-registered`) |
| `GET /meters` | 200 OK, JSON array of `{"id", "type", "unit"}` ordered by `id` (empty if none) | none specific |
| `POST /readings` | 201 Created, body echoes the reading | 400: `meterId` blank or missing, `takenAt` missing or not an ISO-8601 instant, `kwh` missing or negative, or unreadable JSON |
| `GET /readings?meterId={id}` | 200 OK, JSON array of readings (empty if none) | 400: `meterId` parameter missing |
| `GET /readings/count` | 200 OK, `{"count": n}` | none specific |
| `GET /readings/count?meterId={id}` | 200 OK, `{"count": n}` for that meter (0 if none) | 404: meter not registered (`/problems/meter-not-found`) |
| `DELETE /readings?meterId={id}` | 204 No Content, also when the meter has no readings | 400: `meterId` parameter missing |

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

## Flow

| Stage | Trigger | Who | Workflow |
| --- | --- | --- | --- |
| 1 Design and intent | Feature issue (template) + label `gate:intent-approved` | Product owner | `10-spec.yml` checks the role |
| 2 Spec and plan | Intent gate | Spec writer (Claude + spec-shape skill) opens a spec PR | `10-spec.yml` |
| 3 Breakdown | **Merging the spec PR = plan gate** (CODEOWNERS: tech lead) | Script creates work-item issues | `20-breakdown.yml`, `25-dispatch.yml` (WIP limit) |
| 4 Implementation | Dispatch per work item | Tester (OpenAI Codex) writes tests, builder (Claude Code + its pinned skills) implements | `30-build.yml` |
| 5 Verify | PR or merge queue | Build, tests, gitleaks, Semgrep, hidden acceptance (separate repo) | `40-verify.yml`, `45-fix-round.yml` (max 2 rounds) |
| 6 Review and merge | Verify green | AI review: OpenAI, Moonshot and DeepSeek, 2-of-3 consensus, cross-family verification of single-source findings; **merge = human** | `50-review.yml`, branch protection |
| 7 Release | Merge to `master` | Staging automatic; **production = release owner** (environment approval) | `60-release.yml` |

Orchestration in this POC is GitHub Actions plus issue labels and workflow dispatch. Production replaces this with a durable workflow engine (ADR-015).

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
tools/bootstrap.sh --org <your-login> --repo <your-repo> --po-logins <your-login> --release-owner <your-login> \
  --factory-bot-login '<app-slug>[bot]' --factory-app-client-id <app-client-id> --no-merge-queue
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
