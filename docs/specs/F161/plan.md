# F161 plan: GET /meters/health (OK / SILENT)

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json). ADR followed: [proposed-meter-health-on-demand](../../adr/proposed-meter-health-on-demand.md) (no new ADR).

## Modules that change

All files are in `com.example.meter`; no new package, no new bean.

| File | WI | Change |
| --- | --- | --- |
| `ReadingController.java` | WI-1 | `MeterHealth` record, constants, `@GetMapping("/meters/health")`, static `status(latest, now)` |
| `MeterController.java` | WI-1 | `@Pattern(regexp = "(?s)(?!health\\z).*", message = "is reserved")` on `RegisterMeterRequest.id` |
| `README.md` | WI-1 | new `GET /meters/health` row; `POST /meters` row mentions reserved id `health` (keep tokens `POST`, `/meters`, `201`, `400`, `409` on that row for `ReadmeHttpApiSectionTest`) |
| `MeterHealthTest.java` (new test) | WI-1 | AC-F161-1..5 |

## Ordered steps

### WI-1: health endpoint and reserved id (AC-F161-1, -2, -3, -4, -5)
1. `MeterController`: add the `@Pattern` constraint to `RegisterMeterRequest.id` (import `jakarta.validation.constraints.Pattern`).
2. `ReadingController`: add `MeterHealth`, `SILENT_AFTER = Duration.ofHours(24)`, `STATUS_OK`, `STATUS_SILENT`.
3. Add `health()`: read `Instant now = Instant.now()` once; one pass over the `readings` snapshot building `Map<String, Instant>` of the greatest `takenAt` per meter, skipping `takenAt.isAfter(now)`; map `meters.findAll()` to `MeterHealth(id, List.of(status(map.get(id), now)))`.
4. Add `static String status(Instant latest, Instant now)`: `latest == null || latest.isBefore(now.minus(SILENT_AFTER))` -> `SILENT`, else `OK`.
5. Tests in `MeterHealthTest` with `@WebMvcTest(controllers = {ReadingController.class, MeterController.class})` + `@Import(MeterService.class)` (both controllers so the literal-vs-template route resolution is exercised, and AC-F161-5 can be checked through `GET /meters`), `@DirtiesContext` per method since the stores are shared:
   - AC-F161-1: register `m-b`, `m-a`, `m-c` out of order -> array of 3 in order `m-a`, `m-b`, `m-c`, each with exactly `meterId` and `statuses`; empty registry -> `[]`.
   - AC-F161-2: no reading -> `["SILENT"]`; only a reading now-25h -> `["SILENT"]`.
   - AC-F161-3: now-1h -> `["OK"]`; now-1h posted first, then now-25h -> `["OK"]`.
   - AC-F161-4: only now+48h -> `["SILENT"]`; now+48h and now-25h -> `["SILENT"]`; `GET /readings/latest` still returns the +48h reading (unchanged).
   - AC-F161-5: `POST /meters` id `health` -> 400, `type` `/problems/validation-failed`, `errors[?(@.field=='id')]` present; `GET /meters` and `GET /meters/health` contain no `health`. `healthy` and `Health` still register with 201.
   - Unit test `status(...)` directly: `null`, now-25h, now-1h, now+0, and the exact now-24h edge (OK) using fixed instants (no real clock needed).
   - Truncate offsets to whole seconds; use hour-scale offsets only against the real clock.
6. Update `README.md`, run `mvn -B -f app/pom.xml verify`.

## Risks

- **Route resolution across controllers.** Relies on Spring MVC ranking the literal `/meters/health` above `/meters/{id}`. Holds in a full context and in a slice loading both controllers; a `MeterController`-only slice gets 404 meter-not-found. Hidden scenarios must load `ReadingController` (ADR consequence).
- **Real clock in tests.** No `Clock` bean (D120 decision 5). Offsets are hours, never the 24 h edge; the edge is covered by the static `status` unit test.
- **`@Pattern` regex.** Must be `(?s)(?!health\z).*` with `matches()` semantics: without `(?s)` ids containing a line break (valid today) would be rejected; with `$` instead of `\z`, `health\n` would be rejected. Existing tests register ids such as `m-1`; none uses `health`, so no existing test changes.
- **Scan cost.** One pass over at most `meter.limits.max-readings` (default 10000) readings per request, plus the meter list (unbounded). Acceptable per the ADR.
- **Feature 2 (SPIKE)** will edit the same method and test file; it depends on this WI having merged.
