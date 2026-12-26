# F100 plan: count readings for one meter

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json). No ADR proposal; the change follows the existing optional-`meterId` filter of `GET /readings` and the existing 404 for unregistered meters.

## Modules that change

All in `com.example.meter` (no new package):

- `ReadingController`: `count()` gains `@RequestParam(required = false) String meterId`; `ReadingCount` Javadoc updated.
- Tests: one new class, `ReadingCountByMeterTest`. `ReadingCountTest` (F21) is not edited; it covers AC-F100-4 as a regression.
- `README.md`: one new row in the HTTP API table.

`MeterService`, `MeterProblemHandler`, `Meter`, `app/pom.xml`, resources: unchanged. No migration, no red-tier path.

One work item: all four ACs are properties of the same method; splitting would give a serial chain on one file.

## Ordered steps (WI-1)

1. `ReadingController.count(String meterId)`: if `meterId == null` return `readings.size()`; else `meters.find(meterId)` (throws -> 404), then count readings with `r.meterId().equals(meterId)`.
2. `ReadingCountByMeterTest` (`@WebMvcTest(ReadingController.class)`, `@Import(MeterService.class)`, `@DirtiesContext(BEFORE_EACH_TEST_METHOD)` as `ReadingCountTest` does), one test per AC, tagged `@Tag("AC-F100-n")`:
   - AC-F100-1: register `a` and `b`; post 2 readings for `a`, 3 for `b`; `?meterId=a` -> `count` 2, `?meterId=b` -> 3.
   - AC-F100-2: register `c` (and post readings for another meter); `?meterId=c` -> 200, `count` 0.
   - AC-F100-3: `?meterId=unknown` -> 404, content type `application/problem+json`, `type` `/problems/meter-not-found`.
   - AC-F100-4: with readings for two meters, `GET /readings/count` (no param) -> total of both.
3. `README.md`: keep the existing `GET /readings/count` row exactly as is (`ReadmeHttpApiSectionTest` needs a row with `200` and `none specific`), and add a row below it: `` `GET /readings/count?meterId={id}` `` | 200 OK, `{"count": n}` for that meter (0 if none) | 404: meter not registered (`/problems/meter-not-found`).
4. `mvn -B -f app/pom.xml verify`.

## Risks

- **README test coupling.** `ReadmeHttpApiSectionTest` looks for a `GET /readings/count` line containing `none specific`; editing that row to mention 404 would break an existing test (protected). Adding a separate row avoids it.
- **Shared in-memory state.** Readings live in the controller bean; tests must use `@DirtiesContext` or unique meter ids. Hidden scenarios face the same constraint.
- **Empty `meterId`** (spec Open question 1). If the answer is 400 or "treat as absent", step 1 adds one branch; the endpoint shape does not change.
- **ArchitectureTest:** no new bean or injection; already satisfied.
