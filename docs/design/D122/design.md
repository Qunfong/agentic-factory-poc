# D122: Monthly cost per meter

Idea: #122. Status: sparring document for the idea sign-off (ADR-0018).
Source: [`docs/design/inputs/monthly-cost.pdf`](../inputs/monthly-cost.pdf), "Monthly cost per meter",
Energy Billing team, version 0.3 (draft). This document cites it by section number (§1-§8).

## What exists today (grounding)

- **Meter registry.** `MeterService` holds registered meters in memory (`ConcurrentHashMap`). A meter has
  an `id` and a `MeterType`: `electricity`, `solar`, `ev_charger`, `gas` (m3), `battery` (kWh) and
  `transformer` (kW). The tariff table in §3 covers only the first three.
- **Reading store.** The readings live in a private `CopyOnWriteArrayList` inside `ReadingController`
  ([proposed-consumption-endpoint-in-reading-controller](../../adr/proposed-consumption-endpoint-in-reading-controller.md),
  F115). A reading is `{meterId, takenAt (Instant), kwh (BigDecimal >= 0)}`. Today `kwh` already
  means "energy consumed", not a cumulative register value: `GET /meters/{id}/consumption` sums it.
  Readings are lost on restart and `DELETE /readings?meterId=` removes them for good.
- **Input limits and store cap (F142).** `kwh` has at most 12 integer digits and 30 decimal places,
  `takenAt` lies in `0000-01-01T00:00:00Z`..`9999-12-31T23:59:59Z`, ids have at most 64 characters,
  and the store holds at most 10000 readings by default. One meter cannot hold two readings with
  the same `takenAt`. A month total therefore stays small enough for exact `BigDecimal`, and a
  computed amount can carry up to 32 decimals.
- **Time zone.** The only date-based endpoint so far, `GET /meters/{id}/consumption` (F115), buckets
  by **UTC** date. §3 asks for **Dutch local time** (Europe/Amsterdam, including summer time).
- **Money.** The service has no money, tariff or `billing` code yet. `factory/risk-map.yaml` already
  makes `app/src/main/java/**/billing/**` **red tier** (domain owner). Under ADR-0005 and ADR-0003,
  that means two review families plus a human.
- **Test slices constrain where code may go.** About ten web tests slice `@WebMvcTest(ReadingController.class)`
  and import only `MeterService`. A new constructor dependency on `ReadingController`, or a new bean
  it needs, stops them from starting, and editing them is a protected change (AGENTS.md "Ask first";
  D68 is the same failure class). The tester role cannot make that edit: its `write_file` refuses
  to overwrite an existing file. The F115 ADR lists "a second endpoint under `/meters/{id}/...`
  needs reading data" as a **re-evaluation trigger**. This idea is exactly that trigger.
- **No access control.** No endpoint has authentication or authorisation today.

## Reading the requirement critically

Some points in the document had to be settled before acceptance criteria could be written. The
choices are listed under "Decisions taken".

1. **The worked example contradicts the tariff rule.** §3 says night runs 23:00-07:00, but §5 prices
   *Monday 2 March 2026, 22:30* as **night** (4 kWh × € 0.21 = € 0.84). Under §3, 22:30 on a weekday
   is **day**: 4 × € 0.30 = € 1.20, so the total would be **€ 5.25, not € 4.89**. Either the night
   window starts earlier (22:00 is common in Dutch double tariffs), or the example's time is a typo
   (23:30?). Decision A takes the written rule. (The dates themselves check out: 2 March 2026 is a Monday and
   7 March a Saturday.)
2. **"Half a cent rounded up" is ambiguous for solar.** For a negative amount, "up" can mean toward
   zero (−0.805 → −0.80) or away from zero, the usual commercial reading (−0.805 → −0.81). That is
   one cent in the customer's favour or against it (decision B).
3. **Band boundaries.** "23:00 to 07:00" does not say which band a reading at exactly 23:00:00 or
   07:00:00 falls in. The natural reading is night = `[23:00, 07:00)`, but it is a billing rule, not a
   technical one.
4. **A reading is priced by its timestamp.** The document and the example price each reading
   entirely at the rate of its `takenAt`. A reading taken at 07:30 may contain energy used at night.
   That matches the example and the data model (there is no interval start), so this design adopts
   it and states it explicitly in the ADR. Billing should know that this is what the number means.
5. **Calendar month in which zone?** A month in Dutch local time differs from UTC at the edges: a
   reading at `2026-03-31T22:30Z` is 00:30 on 1 April in Amsterdam. §3 makes local time the rule,
   so the month is local too. It then disagrees, deliberately, with F115's UTC daily consumption
   for readings near midnight.
6. **Summer time is mostly harmless here.** EU clock changes happen on Sundays at 01:00 UTC, and
   Sundays are night all day, so a DST change never moves a reading between bands. Converting each
   `Instant` with the Europe/Amsterdam zone rules is still required for the hour-of-day and the
   month edges.
7. **Meter types without a tariff.** `gas`, `battery` and `transformer` meters exist but have no
   rate. Gas is in m3 and transformer in kW, so a kWh price would be wrong for them anyway.
8. **§7 and §8 pull against each other.** The service has "no database yet" and readings vanish on
   restart or delete, but audit wants "to reproduce an amount given to a customer a year earlier".
   With today's store, the service itself cannot do that. The tariff half of the problem can be
   solved now. The reading half cannot without persistence, which §7 rules out for now.

## Decisions to take, with alternatives

### Decision 1: where tariffs live (§7: changed twice a year by non-Java people, no DB, no new services)

| | Alternative | For | Against |
| --- | --- | --- | --- |
| 1a | Rates as Java constants or an enum | Simplest, compile-time safe | Every change needs a Java developer; violates §7 |
| 1b | **A versioned tariff file in the repo** (`app/src/main/resources`, YAML), one entry per version with an `effectiveFrom` month, validated at startup | Editable without Java; every change is a reviewed PR with git history (audit trail for free); no new service or dependency (Spring Boot already reads YAML) | Needs a release to change a rate; a broken file must fail startup, not a request |
| 1c | An external file outside the jar, path set by configuration | Ops can swap it without a build | No review or history unless someone builds that; a restart is needed anyway (one instance, read at start); the deployed rates become invisible to the repo |
| 1d | An admin HTTP endpoint that sets rates | No release needed | Kept in memory, so lost on restart (no DB); needs the access control that §8 has not decided |

**Recommendation: 1b.** Twice a year is too rare to justify runtime mutability. A PR is the
control: the change becomes reviewable, attributable and reproducible. Versions are keyed by
**whole months** (`effectiveFrom: 2026-07`). That fits §6 ("tariffs that change during a month:
later") and makes "which tariff applied to March 2025" a lookup. Versions are only added, never
edited, which is the tariff half of the audit need. Rates are written as quoted decimal strings so
that no YAML float parsing ever touches them (§4). Proposed:
[proposed-tariff-file](../../adr/proposed-tariff-file.md). The tariff file path should get its own
red rule in `factory/risk-map.yaml` (a human change to `factory/**`): today a rate change would be
amber, while the code that applies it is red.

### Decision 2: how the amount is calculated (§3, §4)

Calculation alternatives:

- **2a. Exact decimal arithmetic, rounded once.** Each reading's amount is `kwh × rate` as an exact
  `BigDecimal`. Band subtotals and the month total stay exact. Only the total is rounded, to scale 2,
  with one rounding mode. This is what §4 describes literally.
- **2b. Integer micro-cents** (`long`, for example 1e-6 euro). Also free of floating point, but `kwh`
  has arbitrary scale, so it would need its own rounding step per reading, which §4 forbids.
- **2c. Round per reading, then sum** (the spreadsheet habit). Forbidden by §4 and produces drift.

**Recommendation: 2a**, with these fixed choices: Europe/Amsterdam for band and month, band by
`takenAt`, `kwh` stays positive for solar while the **amount** is negated (§4 "a solar meter gives a
negative amount"; the energy figure is what the meter measured), and an empty month gives `0` kWh
and `"0.00"`. The rounding mode is `HALF_UP`, which rounds a half cent away from zero for
charges and credits alike. The pure calculation lives in a `com.example.meter.billing` package, so the
existing red-tier rule covers it without a new rule. Proposed:
[proposed-monthly-cost-calculation](../../adr/proposed-monthly-cost-calculation.md).

### Decision 3: what the answer looks like (§2: "the total and how it is built up")

| | Alternative | For | Against |
| --- | --- | --- | --- |
| 3a | **Total plus per-band breakdown** (day, night: kWh, rate, exact amount) | Small, fixed size; explains every cent of the total with two multiplications; band amounts are exact, so they add up to the unrounded total | Does not list single readings, which the worked example (§5) does |
| 3b | Total plus one line per reading | Matches §5's table exactly | Unbounded size; duplicates `GET /readings`; per-line amounts tempt clients to round per line |
| 3c | 3a now, 3b later as an opt-in (`?detail=readings`) | Ships the essential part first | Two shapes to keep consistent |

Money on the wire: JSON numbers are parsed as binary floating point by many clients (JavaScript,
for one), which reintroduces exactly what §4 forbids. Alternatives are a decimal **string**
(`"4.89"`), integer **cents** (`489`), or a JSON number. **Recommendation: decimal strings with an
explicit `"currency": "EUR"`**. Cents cannot carry the exact, unrounded band amounts (`"0.0075"`).
A number is unsafe. Proposed:
[proposed-money-as-decimal-string](../../adr/proposed-money-as-decimal-string.md).

Illustrative shape, for the reader rather than as a contract (the feature spec fixes the contract):

```json
{ "meterId": "m-1", "month": "2026-03", "tariffVersion": "2026-01", "currency": "EUR",
  "kwh": 15, "unroundedAmount": "4.05", "amount": "4.05",
  "bands": [ {"band": "day",   "kwh": 10, "rate": "0.30", "amount": "3.00"},
             {"band": "night", "kwh": 5,  "rate": "0.21", "amount": "1.05"} ] }
```

**Recommendation: 3c.** Ship 3a. Per-reading lines wait until employees ask for them (decision D).

### Decision 4: where the endpoint lives (code structure, not a Billing question)

`GET /meters/{id}/cost?month=YYYY-MM` needs the readings (in `ReadingController`), the meter's type
(`MeterService`) and the tariffs (a new bean).

- **4a. Add it to `ReadingController`** with a tariff dependency. This breaks every
  `@WebMvcTest(ReadingController.class)` test that imports only `MeterService` (about ten protected
  edits), and it puts billing logic in a non-billing, amber-tier class.
- **4b. Load tariffs statically inside `ReadingController`** (no new constructor parameter). This
  avoids the test edits, but it bends production code around test slices (the D68 alternative D
  anti-pattern) and makes tariffs hard to substitute in tests.
- **4c. First move the readings into a `ReadingStore` service**, then add a `CostController` in the
  billing package. This is what the F115 ADR's re-evaluation trigger asks for, but it needs edits in
  about ten protected test files that no factory role can make.
- **4d. A `CostController` that injects `ReadingController`.** Rejected in the F115 ADR
  (controller depending on controller).
- **4e. A read-only `ReadingSource` interface in `com.example.meter`, implemented by
  `ReadingController`; a `CostController` in the billing package depends on that interface, on
  `MeterService` and on the tariffs.** The web slices of `ReadingController` load no other
  controller, so no existing test changes.

**Recommendation: 4e.** Billing code lands in the red-tier package from the start and no protected
test changes. The price is that a controller bean still supplies the data, only behind an
interface. That interface is the seam where a `ReadingStore` can replace it later.

### Decision 5: audit reproducibility and access (§8): not decided here

The design takes the smallest default (decisions E and F):
- every response names its `tariffVersion`, and tariff versions are never edited, so the tariff side
  of an old amount can always be reproduced;
- the service stores no issued amounts. The system that gives a customer an amount keeps the
  response it got. Reproducing it from the service alone needs persistence, which §7 rules out;
- the cost endpoint has the same exposure as the readings (data class internal, no authentication).

## Tradeoffs summary

| Concern | Recommended | Main cost |
| --- | --- | --- |
| Tariff changes without Java (§7) | 1b versioned file, monthly versions | A release per rate change |
| No floats, round once (§4) | 2a exact `BigDecimal`, round total only | None significant |
| Explainable (§2) | 3a bands now, 3c per-reading later | §5-style per-reading table not in v1 |
| Money safe for clients | Decimal strings + currency | Unlike `kwh`, which stays a JSON number |
| Code structure | 4e `ReadingSource` interface | A controller still holds the data |
| Audit a year later (§8) | Tariff version in the response; caller archives | Not fully met without persistence |

## What this means for existing ADRs

- **proposed-consumption-endpoint-in-reading-controller (F115):** its re-evaluation trigger fires.
  The readings stay in `ReadingController`; 4e adds a read-only interface on it.
- **proposed-meter-service-storage (F7, not implemented):** unchanged. Moving the readings later
  means moving the `ReadingSource` implementation.
- **ADR-0005 / `factory/risk-map.yaml`:** billing code is red already. The tariff file needs its own
  red rule (`app/src/main/resources/tariffs*.yaml`, domain owner). That is a human change under `factory/**`.
- **ADR-0019 (auto-merge):** red-tier billing work items get two families and a human (ADR-0003), so
  they do not merge themselves on `required` alone. That is intended for money.
- **ADR-0022 (scenario gate):** every AC below is checked over HTTP, except where it says so.
- **proposed-problem-\*:** the new 422 `/problems/no-tariff` follows the existing problem-detail
  shape.
- New proposals: [proposed-tariff-file](../../adr/proposed-tariff-file.md),
  [proposed-monthly-cost-calculation](../../adr/proposed-monthly-cost-calculation.md),
  [proposed-money-as-decimal-string](../../adr/proposed-money-as-decimal-string.md).

## Proposed features

Order: 1, then 2, then 3, each merged before the next starts. Before feature 1 is built, the
maintainer adds a red rule for `app/src/main/resources/tariffs.yaml` to `factory/risk-map.yaml`.

- GET /tariffs returns the day and night rates from a versioned tariff file
  AC-1: GET /tariffs returns 200 with {"currency": "EUR", "versions": [{"effectiveFrom": "2026-01", "rates": {"electricity": {"day": "0.30", "night": "0.21"}, "ev_charger": {"day": "0.34", "night": "0.24"}, "solar": {"day": "0.08", "night": "0.08"}}}]}, every rate a JSON string.
  AC-2: Not testable over HTTP, list under no_scenario: the application fails to start, naming the entry, when app/src/main/resources/tariffs.yaml has a rate that is not a non-negative decimal written as a string, an effectiveFrom that is not YYYY-MM, a duplicate effectiveFrom or an unknown meter type.
- GET /meters/{id}/cost?month=YYYY-MM returns the monthly cost of an electricity or ev_charger meter
  AC-1: For an electricity meter with 10 kWh at 2026-03-02T11:00:00Z and 5 kWh at 2026-03-07T11:00:00Z, month=2026-03 returns 200 with {"meterId", "month": "2026-03", "tariffVersion": "2026-01", "currency": "EUR", "kwh": 15, "unroundedAmount": "4.05", "amount": "4.05", "bands": [{"band": "day", "kwh": 10, "rate": "0.30", "amount": "3.00"}, {"band": "night", "kwh": 5, "rate": "0.21", "amount": "1.05"}]}; both bands are always present, money is a JSON string with at least 2 decimals and no further trailing zeros, kwh is a JSON number.
  AC-2: Month and band follow Europe/Amsterdam, night being 23:00 (inclusive) to 07:00 (exclusive) and all of Saturday and Sunday: on a weekday 2026-03-02T21:30:00Z (22:30) is day and 2026-03-02T22:00:00Z (23:00) is night; 2026-01-05T04:30:00Z and 2026-07-06T03:30:00Z (05:30) are night; 2026-03-02T06:00:00Z (07:00) is day; 2026-03-31T22:30:00Z counts in month 2026-04.
  AC-3: Only the month total is rounded, half up to 2 decimals: three weekday day readings of 0.025 kWh give a day band amount "0.0225" and amount "0.02", and one of 0.15 kWh gives unroundedAmount "0.045" and amount "0.05".
  AC-4: A month without readings gives kwh 0 and amount "0.00"; an unregistered meter gives 404 /problems/meter-not-found; a missing month or one not strictly YYYY-MM gives 400 /problems/validation-failed naming month; a gas, battery or transformer meter, or a month before 2026-01, gives 422 /problems/no-tariff with a detail naming the meter type or the month. A solar meter also gives 422 until the solar feature ships, so no scenario asserts on solar here.
- Solar meters give a credit from GET /meters/{id}/cost
  AC-1: For a solar meter with 10 kWh at 2026-03-02T11:00:00Z and 5 kWh at 2026-03-08T11:00:00Z, month=2026-03 returns kwh 15, amount "-1.20" and both bands at rate "0.08" with amounts "-0.80" (day) and "-0.40" (night).
  AC-2: A half cent of credit rounds away from zero: one weekday day reading of 0.0625 kWh gives unroundedAmount "-0.005" and amount "-0.01".
  AC-3: A solar meter with no readings in the month gives amount "0.00", never "-0.00".

## Decisions taken

Taken on the maintainer's instruction to pick a default for every open choice. Merging this design
accepts them. The Energy Billing team has not confirmed A, B, C, D, E and G; ask them before real
amounts are given to customers.

| # | Choice | Decision | Why | Rejected |
| - | ------ | -------- | --- | -------- |
| A | Night window | 23:00 to 07:00 as §3 says, night = [23:00, 07:00). The 22:30 line in §5 is wrong; with it priced as day the example totals EUR 5.25, not 4.89 | The written tariff rule outranks one example line, and 22:30 is not guessed into the night | Night from 22:00 |
| B | Negative half cent | Away from zero (-0.805 to -0.81) | Usual commercial rounding, symmetric with charges | Toward plus infinity |
| C | First tariff version | `effectiveFrom` 2026-01; earlier months give 422 | Covers the worked example | Guessing rates for older months |
| D | Breakdown | Day and night bands only | `GET /readings?meterId=&from=&to=` already lists the readings | A line per reading |
| E | Audit a year later | `tariffVersion` in the response; the caller keeps the response | §7 rules out a database | Storing issued amounts |
| F | Who may see amounts | Same as readings: no authentication. The public demo shows the endpoint too | Data class internal, demo data only, no access control exists yet | A switch that keeps it off; a security feature first |
| G | Meter types without a tariff | 422 `/problems/no-tariff` | Never a price of zero | Pricing gas or battery now |
| H | Code structure and existing tests | 4e. Nobody changes an existing test | No factory role can, and no protected change is needed | 4a, 4b, 4c, 4d |

If a work item turns out to need an edit to an existing test after all, the factory stops: the
maintainer makes that edit in their own PR.
