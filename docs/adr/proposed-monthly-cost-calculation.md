# Proposed: the monthly cost is exact decimal arithmetic in Dutch local time, rounded once on the total

- **Status:** Proposed (design writer, idea D122); to be accepted at the idea sign-off or the plan gate.
  Two points wait for Billing (D122 open questions 1 and 2).
- **Modules:** `com.example.meter.billing` (red tier), reading store, cost endpoint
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
   night when the local day is Saturday or Sunday, or the local time is in the night window. The
   window and its boundary inclusivity are configuration-free constants, pending D122 open question 1
   (the requirement's worked example contradicts its 23:00 start).
3. **Arithmetic.** `kwh × rate` is computed as exact `BigDecimal` with no scale limit. Band subtotals
   and the month total stay exact. Only the month total is rounded, once, to 2 decimals. Positive
   totals use `HALF_UP`. The mode for negative totals waits on D122 open question 2. No `double`
   or `float` appears anywhere in the billing package, and an architecture test can enforce that.
4. **Solar.** `kwh` is reported as measured (positive). Amounts (bands and total) are negated. A zero
   total is `0.00`, never `-0.00`.
5. **Empty month.** A registered meter with no readings in the month gives kWh 0 and amount `0.00`.
6. **Placement.** The calculation is a pure class in `com.example.meter.billing`, where the existing
   red-tier rule applies. It is served by a `CostController` in the same package, which reads from a
   `ReadingStore` service that replaces `ReadingController`'s private list. That move is a separate
   prior change with no behaviour change (it fires the re-evaluation trigger of
   proposed-consumption-endpoint-in-reading-controller).

## Alternatives

1. **Integer micro-cents.** Also no floating point, but readings have arbitrary scale, so each reading
   would need its own rounding, which the requirement forbids.
2. **Round each reading, then sum.** The current spreadsheet practice, forbidden by the requirement,
   and the cause of differences between employees.
3. **UTC months and bands**, consistent with F115. Simpler, but contradicts "Dutch local time" and
   misprices every reading between 22:00 and 00:00 UTC.
4. **Split a reading across bands by an assumed interval.** More physically accurate, but readings
   carry no interval start, and the worked example prices whole readings.
5. **Add the endpoint to `ReadingController`.** No refactor, but billing logic lands in a
   non-billing, amber-tier class, and about ten `@WebMvcTest(ReadingController.class)` tests need the
   same protected edits anyway.

## Consequences

- Daily consumption (UTC, F115) and monthly cost (local) can disagree for readings near midnight. That
  is intended, and it must be documented in the README's HTTP API section.
- The billing package is red tier: two review families and a human, no plain auto-merge.
- The `ReadingStore` move touches existing tests (protected change, one time) and supersedes decision
  1 of proposed-consumption-endpoint-in-reading-controller and the storage choice of
  proposed-meter-service-storage.

## Re-evaluation triggers

- Readings start to carry an interval, or billing must split energy across bands.
- Public holidays come into scope (they would be a third "night all day" rule).
- Billing answers open questions 1 or 2 differently from the defaults assumed in the design.
