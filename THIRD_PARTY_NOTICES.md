# Third-party notices

The `AGPL-3.0-only` [LICENSE](LICENSE) covers this repository's own work. The material below keeps its own licence.

## Included in this repository

| Path | Origin | Licence | Full text |
| --- | --- | --- | --- |
| `factory/skills/vendor/create-verification-skill/` | pstack in [cursor/plugins](https://github.com/cursor/plugins), commit `5866df557357d005b3c0c9d3da0d9e739b4bdde3`, unmodified copy. Copyright (c) 2026 Lauren Tan | MIT | [LICENSE](factory/skills/vendor/create-verification-skill/LICENSE) |
| `factory/skills/minimal-change/SKILL.md` | Adapted from [ponytail](https://github.com/DietrichGebert/ponytail), commit `96608e078b2d5ea607c5c3b8b5a54d1c1fba6846`. Copyright (c) 2026 DietrichGebert | MIT | [NOTICE](factory/skills/minimal-change/NOTICE) |

`factory/skills/verify-meter/` was drafted with the vendored `create-verification-skill`.

## Fetched or used at run time

These are not redistributed here. The factory downloads or calls them when it runs, and their own terms apply. Check the licence of the version you use.

| Tool | Used for | Licence or terms |
| --- | --- | --- |
| [gitleaks](https://github.com/gitleaks/gitleaks) (container image) | secret scan | MIT |
| [Semgrep](https://github.com/semgrep/semgrep) (container image) | static analysis | LGPL-2.1 |
| Semgrep Registry ruleset `p/java` (downloaded per run; `factory/semgrep-p-java.ids` lists its rule IDs) | static analysis rules | [Semgrep Rules License](https://semgrep.dev/legal/rules-license), which is not an open-source licence and restricts redistribution and hosted use |
| [actionlint](https://github.com/rhysd/actionlint) | workflow lint | MIT |
| [ShellCheck](https://github.com/koalaman/shellcheck) | shell lint | GPL-3.0 |
| [LiteLLM](https://github.com/BerriAI/litellm) and its dependencies (`tools/requirements-review.txt`) | model calls | MIT for LiteLLM outside its `enterprise/` directory |
| [PyYAML](https://github.com/yaml/pyyaml) | config files | MIT |
| [claude-code-action](https://github.com/anthropics/claude-code-action) | agent runs | MIT |
| Claude Code and the model APIs (Anthropic, Azure AI) | agents and reviewers | the provider's commercial terms |
| GitHub Actions `actions/*` and `docker/login-action` | workflows | MIT and Apache-2.0 |
| Spring Boot, ArchUnit and other Maven dependencies (`app/pom.xml`) | the sample service and its tests | mostly Apache-2.0; JUnit is EPL-2.0 |
| `maven` container image (`tools/sandbox_mvn.py`, `app/Dockerfile.vercel`) | building and testing model-written code, building the demo | Apache-2.0 for Maven, on an `eclipse-temurin` image |
| `eclipse-temurin` base image (`app/Dockerfile`, `app/Dockerfile.vercel`) | running the sample service | GPL-2.0 with Classpath Exception, plus the image's OS packages |
