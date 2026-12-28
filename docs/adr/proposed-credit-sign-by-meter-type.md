# Proposed: the code marks a meter type as a credit, and the sign goes on the amounts, not the rate

- **Status:** Proposed (spec writer, F165); to be accepted at the plan gate.
- **Modules:** `com.example.meter.billing` (`CostController`, `MonthlyCost`), red tier
- **Follows:** [proposed-monthly-cost-calculation](proposed-monthly-cost-calculation.md) decision 4 (solar amounts negated, `kwh` positive, never `-0.00`)

## Context

A solar meter's monthly amount must be negative (a credit). `tariffs.yaml` already lists solar rates as positive strings (`"0.08"`). The F163 validation rejects a rate that is not a non-negative decimal, and AC-F165-1 expects the response to show `rate` `"0.08"`. Something has to decide which meter types are credits, and where the minus sign is applied.

## Decision

1. **Which types are credits** is a code constant, `CostController.CREDIT_TYPES = EnumSet.of(SOLAR)`. It is a subset of `PRICED_TYPES`.
2. **Where the sign goes:** `MonthlyCost.calculate` takes a `Direction` (`CHARGE` or `CREDIT`). It negates each band amount (`kwh × rate`). `kwh` and `rate` stay positive. The unrounded total is the sum of the signed band amounts. The total is rounded once with `HALF_UP`, which is symmetric around zero, so a half cent of credit goes away from zero.

## Alternatives

1. **A `credit: true` flag per meter type in `tariffs.yaml`.** Non-Java people could change it. But whether energy is bought or sold is a property of the meter type, not of a tariff version. It would also need a schema change, a `TariffsTest` change and new startup validation, for a fact that has never changed.
2. **Negative rates in `tariffs.yaml`** (`solar: {day: "-0.08"}`). The calculation would need no sign logic. But it breaks the F163 rule that rates are non-negative, shows `rate` `"-0.08"` (contrary to AC-F165-1), and changes `GET /tariffs` (F163 AC-1).
3. **Negate in the controller after the calculation.** This keeps `MonthlyCost` sign-free. But the controller would then have to negate four values consistently and re-round. The money logic would leak out of the pure, unit-tested class.
4. **Negate the kWh** (report solar `kwh` as negative). Rejected by D122 decision 2a ("`kwh` stays positive for solar").

## Consequences

- Adding another credit type (for example battery discharge) is a one-line code change in a red-tier file, so it gets a human review.
- `tariffs.yaml` and `GET /tariffs` stay as they are and always show positive rates.
- `MonthlyCost` keeps a three-argument `calculate` that means `CHARGE`, so existing callers and tests are untouched.

## Re-evaluation triggers

- A meter type that is a charge in some months and a credit in others, or a net meter that measures both directions.
- Billing wants credit types to be configurable without a release.
