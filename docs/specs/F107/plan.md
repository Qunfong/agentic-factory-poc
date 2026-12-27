# F107 plan: latest reading for one meter

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json). No ADR proposal; the change follows the existing registration check, problem-handler pattern and 400 shape.

## Modules that change

All in `com.example.meter` (no new package):

- `ReadingController`: new `GET /readings/latest` mapping, `latest(@RequestParam String meterId)`.
- `ReadingNotFoundException` (new): unchecked, message `Meter '<id>' has no readings`.
- `MeterProblemHandler`: new `@ExceptionHandler` for `ReadingNotFoundException` -> 404 `/problems/reading-not-found`.
- Tests: one new class, `LatestReadingTest`. No existing test is edited.
- `README.md`: one new row in the HTTP API table.

`MeterService`, `Meter`, `app/pom.xml`, resources: unchanged. No migration, no red-tier path.

One work item: the four ACs are the four outcomes of one endpoint (200 / two 404s / 400); splitting would give a serial chain on the same files, and none of the slices is useful alone.

## Ordered steps (WI-1)

1. `ReadingNotFoundException(String meterId)` alongside `MeterNotFoundException`.
2. `MeterProblemHandler.readingNotFound(...)`: copy `notFound(MeterNotFoundException)` with type `/problems/reading-not-found`, title `Reading not found`.
3. `ReadingController.latest(String meterId)`: `meters.find(meterId)` first; then filter by exact `meterId`, pick greatest `takenAt` (on ties, the one posted last: e.g. a `reduce((a, b) -> b.takenAt().isBefore(a.takenAt()) ? a : b)` over the insertion-ordered list; spec Open question 1); empty -> `ReadingNotFoundException`. `meterId` is a required `@RequestParam`, so absence is handled by the existing 400 handler.
4. `LatestReadingTest` (`@WebMvcTest(ReadingController.class)`, `@Import({MeterService.class, MeterProblemHandler.class})` if not picked up automatically, `@DirtiesContext(BEFORE_EACH_TEST_METHOD)` as `ReadingCountByMeterTest` does), one test per AC, tagged `@Tag("AC-F107-n")`:
   - AC-F107-1: register `a` and `b`; post for `a` takenAt `T2`, `T3`, `T1` (latest not posted last) and for `b` a later `T4`; `?meterId=a` -> 200, `takenAt` `T3` with its `kwh`, `meterId` `a`.
   - AC-F107-2: register `c` (readings exist for another meter); `?meterId=c` -> 404, `application/problem+json`, `type` `/problems/reading-not-found`. Also after posting and then `DELETE /readings?meterId=c`.
   - AC-F107-3: `?meterId=unknown` -> 404, `application/problem+json`, `type` `/problems/meter-not-found`.
   - AC-F107-4: `GET /readings/latest` -> 400, `type` `/problems/validation-failed`.
5. `README.md`: add a row after the `GET /readings/count?meterId={id}` row: `` `GET /readings/latest?meterId={id}` `` | 200 OK, the reading with the most recent `takenAt` | 400: `meterId` missing; 404: meter not registered (`/problems/meter-not-found`) or no readings (`/problems/reading-not-found`). Do not edit existing rows (`ReadmeHttpApiSectionTest` matches them).
6. `mvn -B -f app/pom.xml verify`.

## Risks

- **AC-F107-3 "readings posted under that id"** cannot be set up through the API (POST rejects unregistered ids). The guarantee comes from calling `meters.find` before reading the list; a test can only cover the plain unregistered case. Hidden scenarios face the same limit.
- **Ties on `takenAt`** (spec Open question 1): if the answer differs, step 3 changes one comparator; the endpoint shape does not change.
- **Empty `meterId`** (spec Open question 2): if the answer is 400, step 3 adds one check.
- **Shared in-memory state.** Readings live in the controller bean; tests must use `@DirtiesContext` or unique meter ids.
- **README test coupling.** A new row containing `/readings/latest` does not match any existing `ReadmeHttpApiSectionTest` pattern; editing existing rows could break it.
- **ArchitectureTest:** no new bean, no field injection; already satisfied.
