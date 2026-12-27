# Proposed: tariffs live in a versioned file in the repo, one version per whole month

- **Status:** Proposed (design writer, idea D122); to be accepted at the idea sign-off or the plan gate
- **Modules:** `app/src/main/resources` (tariff file), `com.example.meter.billing`, `factory/risk-map.yaml` (human change)
- **Design:** [docs/design/D122/design.md](../design/D122/design.md), decision 1

## Context

The monthly cost per meter (Energy Billing requirement v0.3) needs day and night rates per meter type.
Rates change about twice a year. The people who change them do not write Java. The service has no
database, runs as one instance and may not add external services. Audit wants to reproduce, a year
later, an amount given to a customer, so the service must know which rates applied in which month.
Tariffs that change mid-month are explicitly out of scope for now.

## Decision

1. The tariffs are `app/src/main/resources/tariffs.yaml`, shipped with the application and changed by
   a reviewed PR. The first version has `effectiveFrom: 2026-01`.
2. The file is a list of **versions**. Each has an `effectiveFrom` month (`YYYY-MM`) and, per meter
   type, a day and a night rate per kWh. A version applies from its month until the next version's month.
   A tariff never starts in the middle of a month.
3. Rates are written as **quoted decimal strings** and read straight into exact decimals. No YAML float
   parsing touches a rate.
4. The file is validated at startup. An invalid rate, an invalid or duplicate `effectiveFrom`, or an
   unknown meter type stops the application, with an error that names the entry. A bad file never
   reaches a request.
5. Versions are only added, never edited or removed once a month they cover has been billed. Every
   cost response names the version it used (`tariffVersion` = its `effectiveFrom`).
6. A meter type without rates in the applicable version has no tariff. A request for it is refused
   (422 `/problems/no-tariff`) rather than priced at zero.
7. The tariff file path gets a red rule in `factory/risk-map.yaml` (domain owner), the same tier as
   the billing code that applies it. The maintainer adds it before the tariff feature is built.

## Alternatives

1. **Rates as Java constants or an enum.** Simplest and type-safe, but every change needs a Java
   developer, which the requirement excludes.
2. **An external file outside the jar.** Changes without a build, but there is no review or history
   unless one is built, a restart is needed anyway, and the repo no longer shows the deployed rates.
3. **An admin endpoint that sets rates.** No release needed, but rates are lost on restart (no
   database) and the endpoint needs access control that has not been decided.
4. **Versions keyed by date or instant.** Ready for mid-month changes, but that is deferred, and it
   would force splitting a month's readings by tariff, which no requirement covers yet.

## Consequences

- A rate change is a small PR to one file, reviewed as red tier, followed by a release. Twice a year,
  that is cheap.
- Git history plus `tariffVersion` in each response reproduce the **tariff** side of any past amount.
  The **reading** side is not covered (see D122 decision E).
- The non-Java team edits YAML through a PR. The startup validation is their safety net, so its error
  messages must be readable.

## Re-evaluation triggers

- Tariffs that change during a month, public holidays or VAT come into scope.
- Rates must change without a release, or more often than a few times a year.
- A database becomes available.
