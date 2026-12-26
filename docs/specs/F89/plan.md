# F89 plan: list registered meters

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json). No ADR proposal; follows [proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md) and the bare-array list convention of `GET /readings`.

## Modules that change

All in `com.example.meter` (no new package):

- `MeterService`: new `findAll()`.
- `MeterController`: new `@GetMapping` `list()`.
- Tests: one new class, `MeterListTest`. No existing test changes.
- `README.md`: one row `GET /meters` in the HTTP API table (the table does not list `GET /meters/{id}` today; adding that row as well is harmless).

`Meter`, `MeterType`, `MeterProblemHandler`, `app/pom.xml`, resources: unchanged. No migration, no red-tier path.

One work item: all three ACs are properties of the same endpoint and the same two methods; splitting would give a serial chain with merge conflicts.

## Ordered steps (WI-1)

1. `MeterService.findAll()`: `meters.values().stream().sorted(Comparator.comparing(Meter::id)).toList()`.
2. `MeterController.list()`: `@GetMapping`, map each `Meter` to `MeterResponse`, keep order; return `List<MeterResponse>`.
3. `MeterListTest` (`@WebMvcTest(MeterController.class)`, `@Import(MeterService.class)`), tagged per AC:
   - `@Tag("AC-F89-1")`: register meters of two types, `GET /meters` returns 200 JSON array; each registered id appears once with `type` and `unit` equal to `GET /meters/{id}`.
   - `@Tag("AC-F89-2")`: register ids out of order (e.g. `c`, `a`, `b`, plus `m-10`/`m-2`), the returned ids for those meters are in `String` ascending order, and the whole array is sorted.
   - `@Tag("AC-F89-3")`: with a fresh `MeterService` (no registrations), `GET /meters` is 200 with `[]`. Use `@DirtiesContext` on that test (or a separate nested test class with its own context) because the Spring context, and with it the registry, is shared and cached across test classes.
4. `README.md`: add `GET /meters` row: 200 OK, JSON array of `{"id", "type", "unit"}` ordered by `id` (empty if none); errors: none specific.
5. `mvn -B -f app/pom.xml verify`.

## Risks

- **Shared in-memory state in tests.** Other test classes register meters in the same cached context, so AC-F89-1/2 tests must assert on their own ids (and on global sortedness), not on the whole array's size; AC-F89-3 needs a clean context. Hidden scenarios face the same constraint.
- **Ordering rule** (spec Open questions 1). If natural/numeric order is wanted, step 1's comparator changes; the endpoint shape does not.
- **ArchitectureTest** rules (constructor injection, controllers not depending on `@Repository`) are already met by the existing wiring; no new bean.
