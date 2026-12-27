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
- **Time zone.** The only date-based endpoint so far, `GET /meters/{id}/consumption` (F115), buckets
  by **UTC** date. §3 asks for **Dutch local time** (Europe/Amsterdam, including summer time).
- **Money.** The service has no money, tariff or `billing` code yet. `factory/risk-map.yaml` already
  makes `app/src/main/java/**/billing/**` **red tier** (domain owner). Under ADR-0005 and ADR-0003,
  that means two review families plus a human.
- **Test slices constrain where code may go.** About ten web tests slice `@WebMvcTest(ReadingController.class)`
  and import only `MeterService`. A new constructor dependency on `ReadingController` stops them
  from starting, and editing them is a protected change (AGENTS.md "Ask first"; D68 is the same
  failure class). The F115 ADR lists "a second endpoint under `/meters/{id}/...` needs reading data"
  as a **re-evaluation trigger**. This idea is exactly that trigger.
- **No access control.** No endpoint has authentication or authorisation today.

## Reading the requirement critically

Some points in the document have to be settled before acceptance criteria can be written:

1. **The worked example contradicts the tariff rule.** §3 says night runs 23:00-07:00, but §5 prices
   *Monday 2 March 2026, 22:30* as **night** (4 kWh × € 0.21 = € 0.84). Under §3, 22:30 on a weekday
   is **day**: 4 × € 0.30 = € 1.20, so the total would be **€ 5.25, not € 4.89**. Either the night
   window starts earlier (22:00 is common in Dutch double tariffs), or the example's time is a typo
   (23:30?). This cannot be guessed. (The dates themselves check out: 2 March 2026 is a Monday and
   7 March a Saturday.)
2. **"Half a cent rounded up" is ambiguous for solar.** For a negative amount, "up" can mean toward
   zero (−0.805 → −0.80) or away from zero, the usual commercial reading (−0.805 → −0.81). That is
   one cent in the customer's favour or against it, so Billing decides.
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
and `"0.00"`. The rounding mode is `HALF_UP` for positive totals. For negative totals the mode
waits on open question 2. The pure calculation lives in a `com.example.meter.billing` package, so the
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

**Recommendation: 3c.** Ship 3a. Add per-reading lines only if open question 5 says employees need
them in the response itself.

### Decision 4: where the endpoint lives (code structure, not a Billing question)

`GET /meters/{id}/cost?month=YYYY-MM` needs the readings (in `ReadingController`), the meter's type
(`MeterService`) and the tariffs (a new bean).

- **4a. Add it to `ReadingController`** with a tariff dependency. This breaks every
  `@WebMvcTest(ReadingController.class)` test that imports only `MeterService` (about ten protected
  edits), and it puts billing logic in a non-billing, amber-tier class.
- **4b. Load tariffs statically inside `ReadingController`** (no new constructor parameter). This
  avoids the test edits, but it bends production code around test slices (the D68 alternative D
  anti-pattern) and makes tariffs hard to substitute in tests.
- **4c. First move the readings into a `ReadingStore` service** (no behaviour change), then add a
  `CostController` in the billing package that depends on `ReadingStore`, `MeterService` and the
  tariffs. This is what the F115 ADR's re-evaluation trigger asks for. It costs the same protected
  test edits as 4a, once and as a separate change, and every later reading-based endpoint then
  avoids them.
- **4d. A `CostController` that injects `ReadingController`.** Already rejected in the F115 ADR
  (controller depending on controller).

**Recommendation: 4c**, as its own first feature, with the protected test edits declared at the
plan gate (via D68's proposed declared-test mechanism if it is accepted by then, otherwise as an
explicit protected-change request). If the maintainer does not want to pay that now, 4a is the
honest fallback, not 4b (open question 6).

### Decision 5: audit reproducibility and access (§8): not decided here

Both are Billing or governance decisions. The design only keeps the options open:
- every response names its `tariffVersion`, and tariff versions are never edited, so the tariff side
  of an old amount can always be reproduced;
- the readings side needs either persistence (contradicts §7 "no database yet"), an append-only
  record of issued amounts (new durable storage on a single instance), or the *caller* archiving the
  response it gave the customer. See open questions 3 and 4.

## Tradeoffs summary

| Concern | Recommended | Main cost |
| --- | --- | --- |
| Tariff changes without Java (§7) | 1b versioned file, monthly versions | A release per rate change |
| No floats, round once (§4) | 2a exact `BigDecimal`, round total only | None significant |
| Explainable (§2) | 3a bands now, 3c per-reading later | §5-style per-reading table not in v1 |
| Money safe for clients | Decimal strings + currency | Unlike `kwh`, which stays a JSON number |
| Code structure | 4c `ReadingStore` first | One protected test-change round |
| Audit a year later (§8) | Tariff half now; readings half open | Not fully met without persistence |

## What this means for existing ADRs

- **proposed-consumption-endpoint-in-reading-controller (F115):** its re-evaluation trigger fires.
  Recommendation 4c supersedes decision 1 ("readings stay in `ReadingController`"), and
  `/meters/{id}/consumption` moves with the readings.
- **proposed-meter-service-storage (F7, not implemented):** 4c chooses that ADR's alternative 2 (a
  separate reading store) over putting readings in `MeterService`. That keeps `ReadingControllerTest`'s
  mocked `MeterService` from emptying the store. The F7 proposal should be withdrawn or revised.
- **ADR-0005 / `factory/risk-map.yaml`:** billing code is red already. The tariff file needs its own
  red rule (`app/src/main/resources/tariffs*.yaml`, domain owner). That is a human change under `factory/**`.
- **ADR-0019 (auto-merge):** red-tier billing work items get two families and a human (ADR-0003), so
  they do not merge themselves on `required` alone. That is intended for money.
- **D68 / proposed-tester-updates-declared-tests:** feature 1 below is a direct use case for
  declaring existing tests a work item may update.
- **proposed-problem-\*:** the new 422 `/problems/no-tariff` follows the existing problem-detail
  shape.
- New proposals: [proposed-tariff-file](../../adr/proposed-tariff-file.md),
  [proposed-monthly-cost-calculation](../../adr/proposed-monthly-cost-calculation.md),
  [proposed-money-as-decimal-string](../../adr/proposed-money-as-decimal-string.md).

## Proposed features

Order: 1 → 2 → 3, then 4 and 5 in any order. Features 3 and 4 should go out in the same release so
that no meter type gets an undefined answer. Feature 5 waits for open question 2 only for its
rounding tie. The 22:30 boundary case from §5 is deliberately absent until open question 1 is
answered. The answer then becomes an extra AC on feature 3.

- Readings move from ReadingController into a ReadingStore service with no behaviour change
  AC-1: Every existing endpoint (POST/GET/DELETE /readings, /readings/count, /readings/latest, /readings/export, GET /meters/{id}/consumption) returns the same status, headers and body as before for the same requests.
  AC-2: A reading posted through POST /readings is returned by GET /meters/{id}/consumption and GET /readings in the same application context, with ReadingController holding no reading collection field of its own.
  AC-3: Existing tests change only in their Spring context setup (an added import of the store); no assertion is removed or altered.
- Tariff table from a versioned file, readable over HTTP
  AC-1: GET /tariffs returns 200 with every tariff version from the shipped file, each with effectiveFrom as YYYY-MM and, per meter type, day and night rates as JSON strings, including electricity "0.30"/"0.21", ev_charger "0.34"/"0.24" and solar "0.08"/"0.08".
  AC-2: The application fails to start, naming the offending entry, when the tariff file has a rate that is not a non-negative decimal written as a string, an effectiveFrom that is not YYYY-MM, two versions with the same effectiveFrom, or a meter type that does not exist.
  AC-3: Adding a new version with a later effectiveFrom leaves the rates returned for earlier versions unchanged.
- Monthly cost per electricity or ev_charger meter, with a day/night breakdown
  AC-1: For an electricity meter with readings of 10 kWh at Monday 2026-03-02 12:00 Europe/Amsterdam and 5 kWh at Saturday 2026-03-07 12:00 Europe/Amsterdam, GET /meters/{id}/cost?month=2026-03 returns 200 with kwh 15, currency "EUR", amount "4.05", a day band of 10 kWh at rate "0.30" with amount "3.00" and a night band of 5 kWh at rate "0.21" with amount "1.05", and the tariffVersion it used.
  AC-2: Month and band use Europe/Amsterdam: a reading at 2026-03-31T22:30:00Z counts in month 2026-04 and not in 2026-03, and readings at 05:30 local time on a weekday are night both in January (UTC+1) and in July (UTC+2).
  AC-3: The amount is rounded once, on the exact month total, to 2 decimals with half up: an electricity meter with three weekday day readings of 0.025 kWh returns day band amount "0.0225" and amount "0.02" (not "0.03"), and an electricity meter with one weekday day reading of 0.15 kWh returns amount "0.05" (not "0.04").
  AC-4: A registered meter with no readings in the month returns kwh 0 and amount "0.00"; an unregistered meter returns 404 /problems/meter-not-found; a missing month or one that is not strict YYYY-MM returns 400 /problems/validation-failed naming month.
- Meters and months without a tariff are refused
  AC-1: GET /meters/{id}/cost for a gas, battery or transformer meter returns 422 with type /problems/no-tariff and a detail naming the meter type; no amount is returned.
  AC-2: GET /meters/{id}/cost for a month before the earliest tariff version's effectiveFrom returns 422 /problems/no-tariff with a detail naming the month.
- Solar meters give a credit (negative amount)
  AC-1: For a solar meter with 10 kWh on a weekday at 12:00 local and 5 kWh on a Sunday at 12:00 local in one month, GET /meters/{id}/cost returns kwh 15 (positive), both bands at rate "0.08", and amount "-1.20".
  AC-2: Every nonzero solar amount and band amount is negative, and a solar meter with no readings in the month returns amount "0.00" (not "-0.00").

## Open questions

These need a person, mostly Billing, to decide. They must also be posted on this idea's PR.

1. **Worked example vs. night window (blocks one AC of feature 3).** §5 prices Monday 22:30 as night,
   but §3 says night starts at 23:00. Which is right: night from 22:00 (example total € 4.89), or
   night from 23:00 with the example corrected (total € 5.25)? Also: is a reading at exactly 23:00:00
   night and one at exactly 07:00:00 day (`[23:00, 07:00)`)?
2. **Rounding a negative half cent (blocks the tie AC of feature 5).** Should a solar credit of
   −€ 0.805 become −€ 0.81 (half away from zero) or −€ 0.80 (half toward +∞)?
3. **Audit reproduction (§8).** What exactly must be reproducible a year later: the amount from the
   same inputs (met by the versioned tariff file plus `tariffVersion` in the response, *if* someone
   keeps the readings), or the amount from the service alone (needs persisted readings, which §7
   rules out "for now")? Who keeps the issued answer: the caller's system, or this service in new
   durable storage? Until this is answered, readings can still be deleted with
   `DELETE /readings?meterId=`, which makes any service-side reproduction impossible.
4. **Who may see amounts (§8).** The service has no authentication. Can the cost endpoint go to
   production with the same exposure as readings (data class internal), or must it stay off (for
   example behind a configuration switch) until access is decided? This also decides whether a
   `security/` (red-tier) feature comes before feature 3 in production.
5. **Breakdown granularity (§2 vs §5).** Is a day/night band breakdown enough for an employee to
   explain the amount, or do they need one line per reading in the response itself, as in §5?
   (Per-reading data is already available from `GET /readings?meterId=&from=&to=`.)
6. **Pay the protected test change now (4c) or later (4a)?** 4c means about ten existing test files
   get an added import, in a separate PR, so the cost endpoint can sit in its own red-tier controller.
   4a avoids the refactor but puts billing logic into `ReadingController` and needs the same test
   edits anyway. This is a maintainer decision about test-change risk.
7. **Unpriced meter types.** Is 422 `/problems/no-tariff` the final answer for `gas`, `battery` and
   `transformer`, or does Billing intend to price `battery` (kWh) or `gas` (m3, a different unit)
   soon? If gas is coming, the tariff file needs a per-unit rate, not a per-kWh rate.
8. **First tariff version.** From which month do the §3 rates apply (the first `effectiveFrom`)? Months
   before it are refused (feature 4).
