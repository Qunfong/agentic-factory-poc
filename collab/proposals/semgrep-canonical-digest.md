# Proposal: pin the Semgrep rules, not their serialisation

Date: 2026-12-27. Needs the maintainer's OK: the patch touches `.github/**` and `factory/**`.

## Root cause

`https://semgrep.dev/c/p/java` answers with YAML or with JSON, chosen by the request's `Accept` header. CloudFront keys its cache on the URL and `Accept-Encoding`, not on `Accept`. So the first client to fill a cache entry decides the format every later client gets until the entry expires.

The workflow's `curl` sends no preference. It gets YAML (matches the pin), unless a client asking for JSON filled that edge's entry first. That is the mismatch, and why a rerun passes later.

Observed on 2026-12-27, one edge location (AMS56-P2):

- Uncached key, `Accept: application/json`: JSON. A following plain `curl` on the same key also got JSON (`X-Cache: Hit`).
- Uncached key, plain `curl` or other `Accept` and `User-Agent` values: YAML.
- Live URL: the uncompressed entry held YAML (158,082 bytes), the gzip/br entry held JSON (142,839 bytes).
- Both hold the same 60 rules in the same order. The JSON form adds a top-level `"missed": 181`.

Not observed: the bodies of the two failed CI runs, and which client fills the JSON entry (probably the Semgrep CLI).

## Change

`tools/canonical_semgrep_rules.py` (on this branch) parses either form and writes only `rules` as compact JSON with sorted keys. `semgrep-canonical-digest.patch` then:

- runs it between `curl` and `sha256sum -c` in `static`, so the scanner reads exactly the bytes that were hashed;
- re-pins both `SEMGREP_RULES_SHA256` values and `factory/semgrep-p-java.ids` to the canonical digest (ID list unchanged);
- updates ADR-0009.

The pin stays fail-closed: any change to a rule, or to rule order, changes the digest. Nothing is vendored, so the licence limit (Q55) holds. No new dependency: PyYAML is already hash-pinned in that job. The Q55 fallback (own rules) is not needed for this.

## Checked

- Unit tests for the tool: YAML and JSON give identical bytes; a changed rule does not; non-rulesets fail and write nothing.
- Both live variants give the same digest.
- On a throwaway copy with the patch applied: `check_workflow_policy.py` 0 violations, all tool tests pass.
- Not checked: the Semgrep container scanning the canonical file (Docker was not running). The PR's own `static` run is that check.

## Rejected

- Send `Accept: text/yaml`: a cache hit ignores it.
- Bust the cache with a query string: the cache key ignores it.
- Pin both digests: two pins per bump, and it breaks on any reformatting.
- Retry: the bad entry lived for more than 40 minutes.

## Apply

```powershell
git apply collab/proposals/semgrep-canonical-digest.patch
```

If `static` then reports a changed digest, the rules changed upstream since 2026-12-27: bump as usual.
