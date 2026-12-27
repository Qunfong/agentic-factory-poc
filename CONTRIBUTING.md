# Contributing

This is a proof of concept with one maintainer. Open an issue before you start on anything larger than a small fix, so you do not spend time on something that will not be merged. Report vulnerabilities as [SECURITY.md](SECURITY.md) describes, never in an issue.

## Making a change

1. Fork the repository and branch from `master`. One change per pull request.
2. Run both checks and make sure they pass:

   ```bash
   python tools/run_tests.py
   mvn -B -f app/pom.xml verify
   ```

3. Do not add code comments; express intent through names and small methods.
4. Changes to `.github/`, `factory/`, `tools/`, `.claude/`, `AGENTS.md` and `CLAUDE.md` are in the highest risk tier and get the closest review.
5. Sign off every commit.

## Developer Certificate of Origin

Contributions are accepted under the [GNU Affero General Public License v3.0 only](LICENSE) (`AGPL-3.0-only`). Instead of a contributor licence agreement, you certify the Developer Certificate of Origin below by adding a `Signed-off-by` line to each commit. `git commit -s` adds it, with your name and email address from your git configuration.

```text
Developer Certificate of Origin
Version 1.1

Copyright (C) 2004, 2006 The Linux Foundation and its contributors.

Everyone is permitted to copy and distribute verbatim copies of this
license document, but changing it is not allowed.


Developer's Certificate of Origin 1.1

By making a contribution to this project, I certify that:

(a) The contribution was created in whole or in part by me and I
    have the right to submit it under the open source license
    indicated in the file; or

(b) The contribution is based upon previous work that, to the best
    of my knowledge, is covered under an appropriate open source
    license and I have the right under that license to submit that
    work with modifications, whether created in whole or in part
    by me, under the same open source license (unless I am
    permitted to submit under a different license), as indicated
    in the file; or

(c) The contribution was provided directly to me by some other
    person who certified (a), (b) or (c) and I have not modified
    it.

(d) I understand and agree that this project and the contribution
    are public and that a record of the contribution (including all
    personal information I submit with it, including my sign-off) is
    maintained indefinitely and may be redistributed consistent with
    this project or the open source license(s) involved.
```
