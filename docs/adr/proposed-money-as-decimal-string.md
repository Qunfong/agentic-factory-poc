# Proposed: money on the wire is a decimal string with an explicit currency

- **Status:** Proposed (design writer, idea D122); to be accepted at the idea sign-off or the plan gate
- **Modules:** `com.example.meter.billing` responses (`/tariffs`, `/meters/{id}/cost`), README HTTP API
- **Design:** [docs/design/D122/design.md](../design/D122/design.md), decision 3

## Context

The service is about to return its first money values: rates, exact band amounts and a rounded
monthly total. The requirement forbids floating point for money. Inside the service, `BigDecimal`
satisfies that. On the wire, a JSON number is read as an IEEE double by many clients (JavaScript,
default settings of several JSON libraries), so `0.21` or `4.89` can already be inexact in the
client. Band amounts are exact and can carry more than two decimals (`0.0075`).

## Decision

1. Every money value (rate, band amount, unrounded total, rounded total) is a JSON **string** in plain
   decimal notation: no exponent, a `.` separator, a leading `-` for credits, for example `"4.89"`,
   `"0.0075"`, `"-1.20"`.
2. The rounded total always has exactly 2 decimals. Exact amounts have at least 2 decimals and no
   further trailing zeros (`"3.00"`, `"0.0225"`), so they do not depend on how a reading was
   written. Rates appear as written in the tariff file.
3. Each response that carries money has one `"currency": "EUR"` field. Other currencies are out of
   scope, but the field means adding one later is not a wire break.
4. Energy (`kwh`) stays a JSON number, consistent with the existing readings and consumption endpoints.

## Alternatives

1. **JSON number.** Consistent with `kwh` and zero friction, but it hands clients a float and silently
   breaks the "no floating point" rule at the boundary.
2. **Integer minor units (cents).** Float-safe and common in payment APIs, but it cannot express the
   exact unrounded band amounts the breakdown needs, and rates (`0.30`/kWh) would need a different unit.
3. **An object `{ "value": "4.89", "currency": "EUR" }` per value.** Self-describing, but verbose for a
   single-currency service. It could still replace (3) later if multi-currency arrives.

## Consequences

- Clients must parse strings into a decimal type, which is what they should do anyway.
- Money and energy use different JSON types in the same response. The README states this once.
- Changing this later would be a wire break for every billing client, which is why it is decided before
  the first money endpoint ships.

## Re-evaluation triggers

- Multiple currencies or VAT come into scope.
