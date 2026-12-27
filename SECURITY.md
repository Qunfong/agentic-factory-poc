# Security policy

## Reporting a vulnerability

Please report a vulnerability privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**. This creates a private security advisory that only the maintainers can see.

Do not open a public issue, pull request or discussion about a vulnerability.

## Supported version

This is a proof of concept. Only the latest commit on the default branch receives fixes. There is no promised response time.

## Who can start agents

Agent workflows check every actor behind a run before any model call (`tools/authorize.py`). They start only for:

- collaborators with the `maintain` or `admin` role;
- the factory-bot GitHub App;
- a workflow of the same repository dispatching another one.

The intent gate also requires a login listed in the `GATE_ROLES` variable. An outside contributor cannot start an agent. Their pull request runs the build and checks without model keys, and only after a maintainer approves the run, once `tools/bootstrap` has been applied to a public repository.

## What agents can reach

- The content of the repository, and the issue and pull request text they are given. That text is untrusted input to a model.
- A runner with network access on which they compile and run code, including code they wrote.
- A model credential in the same job. Model keys are repository secrets.

Agent jobs do not push or merge. They hand over a patch, and a separate publish job checks the changed paths and writes to GitHub.

The model may be misled by its input, and path guards and tool lists do not fully contain code that runs. So:

- use keys made for this repository only, with a spending limit, and revoke them if in doubt;
- give write access only to people you would give those keys;
- keep other secrets and real data out of the repository;
- read what you merge.

[The decision records](docs/adr/index.md) describe each control and which gaps are accepted.
