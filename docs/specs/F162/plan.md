# F162 plan: SPIKE in GET /meters/health

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json). ADR followed: [proposed-meter-health-on-demand](../../adr/proposed-meter-health-on-demand.md) (no new ADR). Builds on F161 (merged).

## Modules that change

All files are in `com.example.meter`; no new package, no new bean.

| File | WI | Change |
| --- | --- | --- |
| `ReadingController.java` | WI-1 | constants `STATUS_SPIKE`, `SPIKE_WINDOW`, `SPIKE_FACTOR`; `health()` keeps readings (not only latest `takenAt`) per meter; static `spike(...)` and `statuses(...)`; Javadoc of `MeterHealth` |
| `MeterHealthSpikeTest.java` (new test) | WI-1 | AC-F162-1..4 |
| `README.md` | WI-1 | `GET /meters/health` row: describe SPIKE and the `["SILENT", "SPIKE"]` combination |

`MeterHealthTest.java` (F161) is an existing test and is not touched.

## Ordered steps

### WI-1: SPIKE status (AC-F162-1, -2, -3, -4)
1. `ReadingController`: add `STATUS_SPIKE = "SPIKE"`, `SPIKE_WINDOW = 10`, `SPIKE_FACTOR = BigDecimal.valueOf(3)`; update the `MeterHealth` Javadoc.
2. `health()`: keep `Instant now = Instant.now()` once. In one pass over the snapshot, group readings with `!takenAt.isAfter(now)` into `Map<String, List<Reading>>`. For each meter from `meters.findAll()`: sort its list by `takenAt` descending; `latest` = first or `null`; `before` = the `kwh` of elements 1..`SPIKE_WINDOW` (fewer if not available).
3. `static boolean spike(BigDecimal latest, List<BigDecimal> before)`: `false` if `latest == null` or `before.size() < SPIKE_WINDOW`; otherwise `latest.multiply(BigDecimal.valueOf(SPIKE_WINDOW)).compareTo(SPIKE_FACTOR.multiply(sum of first SPIKE_WINDOW)) > 0`. No division, no rounding.
4. `static List<String> statuses(Instant latest, Instant now, boolean spike)`: list with `SILENT` if `status(latest, now)` is SILENT, then `SPIKE` if `spike`; `List.of(STATUS_OK)` if empty. Keep `status(Instant, Instant)` unchanged.
5. Tests in new `MeterHealthSpikeTest` with `@WebMvcTest(controllers = {ReadingController.class, MeterController.class})` + `@Import(MeterService.class)`, `@DirtiesContext` per method (same slice as `MeterHealthTest`). Base instant = `Instant.now()` truncated to seconds; hour offsets only.
   - AC-F162-1: 10 x 1 kWh at now-2h..now-11h + 3.1 kWh at now-1h -> `["SPIKE"]`; same with the 3.1 kWh posted first -> `["SPIKE"]`; with 3 kWh (and `3.000`) -> `["OK"]`.
   - AC-F162-2: 9 x 1 kWh + 100 kWh latest -> `["OK"]`; 1 reading only -> `["OK"]`.
   - AC-F162-3: 1000 kWh at now-20h, 10 x 1 kWh at now-2h..now-11h, 4 kWh at now-1h -> `["SPIKE"]`; 10 x 1 + 3.1 latest + 1 kWh at now+48h -> `["SPIKE"]`; 10 x 1 (now-2h..now-11h) + 100 kWh at now+48h -> `["OK"]`.
   - AC-F162-4: 10 x 1 kWh at now-26h..now-35h + 10 kWh at now-25h -> `["SILENT", "SPIKE"]` (assert the whole array in order); assert across all test responses that `OK` only appears alone.
   - Unit tests of the static helpers with fixed values: `spike` (null latest, 9 before, exactly 3x, 3x + epsilon, zeros with positive latest, more than 10 before where only the first 10 count); `statuses` all four combinations.
6. Update `README.md`, run `mvn -B -f app/pom.xml verify`.

## Risks

- **Existing `MeterHealthTest` must stay green.** Its meters hold at most two readings, so `spike` is always false and the F161 results stay `["OK"]` / `["SILENT"]`. Do not edit it (protected).
- **Real clock.** Offsets in hours; no assertion near the 24 h edge. The spike rule itself does not depend on the clock, so the helpers are unit-tested with fixed values.
- **Posting 11-12 readings per test meter.** Well under the default cap (10000); the `ReadingStoreLimitTest` cap of 3 applies only to its own context.
- **Scan cost.** Per request: one pass plus a per-meter sort, bounded by `meter.limits.max-readings`. Acceptable per the ADR; if it ever matters, a bounded top-11 selection replaces the sort without changing behaviour.
- **BigDecimal scale.** Use `compareTo`, never `equals`, so `3` and `3.000` compare equal (exactly 3 x stays OK).
