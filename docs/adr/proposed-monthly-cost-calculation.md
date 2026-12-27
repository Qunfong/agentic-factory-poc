# Proposed: the monthly cost is exact decimal arithmetic in Dutch local time, rounded once on the total

- **Status:** Proposed (design writer, idea D122); to be accepted at the idea sign-off or the plan gate.
  Billing has not yet confirmed the night window or the rounding of credits.
- **Modules:** `com.example.meter.billing` (red tier), `ReadingController`, cost endpoint
- **Design:** [docs/design/D122/design.md](../design/D122/design.md), decisions 2 and 4

## Context

Energy Billing (requirement v0.3) asks for the kWh and the euro amount of one meter for one calendar
month. Day and night rates apply. Night is 23:00-07:00, and Saturdays and Sundays are night all day, in
Dutch local time including summer time. The amount is rounded once on the month total, half a cent up,
and never with floating point. A solar meter gives a negative amount. A reading is
`{meterId, takenAt (Instant), kwh >= 0}` and holds consumed energy, not a register value. The only
existing date endpoint (F115 consumption) uses UTC dates.

## Decision

1. **Zone.** Month membership and band are decided by converting `takenAt` to Europe/Amsterdam with the
   JDK zone rules. EU clock changes fall on Sundays, which are night all day, so DST never moves a
   reading between bands. It does move month edges, and those follow local time.
2. **Band per reading.** Each reading is priced entirely at the band of its own `takenAt`. A reading is
   night when the local day is Saturday or Sunday, or the local time is in `[23:00, 07:00)`. The
   requirement's worked example prices 22:30 as night; the written rule wins (D122 decision A).
3. **Arithmetic.** `kwh × rate` is computed as exact `BigDecimal` with no scale limit. Band subtotals
   and the month total stay exact. Only the month total is rounded, once, to 2 decimals with `HALF_UP`,
   so a half cent goes away from zero for charges and credits. No `double` or `float` appears
   anywhere in the billing package, and an architecture test can enforce that.
4. **Solar.** `kwh` is reported as measured (positive). Amounts (bands and total) are negated. A zero
   total is `0.00`, never `-0.00`.
5. **Empty month.** A registered meter with no readings in the month gives kWh 0 and amount `0.00`.
6. **Placement.** The calculation is a pure class in `com.example.meter.billing`, where the existing
   red-tier rule applies. It is served by a `CostController` in the same package. The readings stay
   in `ReadingController`, which implements a read-only `ReadingSource` interface that
   `CostController` depends on. No existing test changes.

## Alternatives

1. **Integer micro-cents.** Also no floating point, but readings have arbitrary scale, so each reading
   would need its own rounding, which the requirement forbids.
2. **Round each reading, then sum.** The current spreadsheet practice, forbidden by the requirement,
   and the cause of differences between employees.
3. **UTC months and bands**, consistent with F115. Simpler, but contradicts "Dutch local time" and
   misprices every reading between 22:00 and 00:00 UTC.
4. **Split a reading across bands by an assumed interval.** More physically accurate, but readings
   carry no interval start, and the worked example prices whole readings.
5. **Add the endpoint to `ReadingController`.** Billing logic lands in a non-billing, amber-tier
   class, and about ten `@WebMvcTest(ReadingController.class)` tests would need protected edits.
6. **Move the readings into a `ReadingStore` service first.** Cleaner, but the same protected edits,
   which no factory role can make.

## Consequences

- Daily consumption (UTC, F115) and monthly cost (local) can disagree for readings near midnight. That
  is intended, and it must be documented in the README's HTTP API section.
- The billing package is red tier: two review families and a human, no plain auto-merge.
- A controller bean supplies billing data through an interface. When the readings move to a service
  or to persistence, the interface moves with them.

## Re-evaluation triggers

- Readings start to carry an interval, or billing must split energy across bands.
- Public holidays come into scope (they would be a third "night all day" rule).
- Billing decides the night window or the rounding of credits differently.
