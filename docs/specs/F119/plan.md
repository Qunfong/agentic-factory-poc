# F119 plan: idempotent `POST /readings`

Spec: [spec.md](spec.md). Work items: [work-items.json](work-items.json). ADR proposal: [proposed-reading-natural-key-idempotency](../../adr/proposed-reading-natural-key-idempotency.md).

**Precondition:** the protected-change request in spec Open question 1 (edit `ReadingCountTest` and `ReadingRangePageTest`) is approved at the plan gate. Without it WI-1 cannot pass verify.

## Modules that change

All in `com.example.meter` (no new package):

- `ReadingController`: `POST /readings` returns `ResponseEntity<Reading>` (201 or 200) and does check-then-add under a private `writeLock`; `DELETE /readings` takes the same lock. GET endpoints unchanged.
- `ReadingConflictException` (new): unchecked, carries the stored reading.
- `MeterProblemHandler`: new `@ExceptionHandler` -> 409 `/problems/reading-conflict`.
- Tests: one new class `IdempotentReadingTest`; two existing tests adjusted per the protected-change request.
- `README.md`: the `POST /readings` row names 200 and 409.

`MeterService`, `MeterController`, `app/pom.xml`, resources: unchanged. No migration, no red-tier path.

One work item: all seven ACs are outcomes of the same write path in the same files; a split would be a serial chain (AC-F119-2 and -3 need the key of AC-F119-5, AC-F119-6 needs the lock around all of them) where no slice is useful alone.

## Ordered steps (WI-1)

1. Adjust the two existing tests as approved (spec Open question 1). Run `mvn -B -f app/pom.xml verify`: still green on the old code (both edits only remove reliance on duplicates).
2. `ReadingConflictException(Reading stored)` with message `Meter '<meterId>' already has a reading at <takenAt> with a different kwh`.
3. `MeterProblemHandler.readingConflict(...)`: copy the shape of `alreadyRegistered` (409, `type` `/problems/reading-conflict`, `title` `Reading conflict`, `fillDetail`, `application/problem+json`).
4. `ReadingController`:
   - add `private final Object writeLock = new Object();`
   - `add(...)`: drop `@ResponseStatus(CREATED)`, return `ResponseEntity<Reading>`; `meters.find(...)` first, then inside `synchronized (writeLock)`: find a stored reading with `meterId.equals` and `takenAt.equals`; none -> add, 201 with the posted reading; `kwh.compareTo == 0` -> 200 with the stored reading; otherwise throw `ReadingConflictException(stored)`.
   - `deleteByMeter(...)`: wrap `removeIf` in `synchronized (writeLock)`.
   - (A private `ReadingKey` record is optional; a direct field comparison in the scan is enough.)
5. `IdempotentReadingTest` (`@WebMvcTest(ReadingController.class)`, `@Import(MeterService.class)`, `@DirtiesContext(BEFORE_EACH_TEST_METHOD)`, meters registered through `MeterService`, `electricity` type), at least one test per AC, tagged `@Tag("AC-F119-n")`:
   - AC-F119-1: new reading -> 201, body echoes it, count 1.
   - AC-F119-2: post `12.5`, then `12.50` -> 200, body `kwh` compares equal to 12.5, count still 1, list has one reading.
   - AC-F119-3: post `12.5`, then `13` -> 409 `application/problem+json`, `type` `/problems/reading-conflict`; list still shows one reading with `kwh` 12.5.
   - AC-F119-4: same `takenAt` for `m-1` and `m-2` (and `M-1`) -> 201 each; counts 1 per meter.
   - AC-F119-5: `...00:00:00Z` then `...00:00:00.000Z` with equal `kwh` -> 200 and count 1; with different `kwh` -> 409. `...00:00:00.001Z` -> 201.
   - AC-F119-6: 20 threads, a `CountDownLatch` start gate, each `mvc.perform(post(...))` of the identical body; collect statuses -> one 201, nineteen 200; count 1. Use a timeout on the executor so a deadlock fails the test instead of hanging the build.
   - AC-F119-7: post, `DELETE /readings?meterId=`, post the same body -> 201; count 1.
6. `README.md`: edit the `POST /readings` row to `201 Created, body echoes the reading; 200 OK with the stored reading if the same meterId, takenAt and an equal kwh are already stored (nothing stored)` | keep the existing 400 text, add `404: meter not registered (/problems/meter-not-found); 409: same meterId and takenAt with a different kwh (/problems/reading-conflict)`. The row must still contain `POST`, `/readings`, `201` and `400` (`ReadmeHttpApiSectionTest`).
7. `mvn -B -f app/pom.xml verify`.

## Risks

- **Existing tests and hidden scenarios that post duplicates** (spec Open question 1). Two visible tests are known; hidden scenarios of F21/F33 may do the same and would turn red on WI-1. Check them before the build.
- **Shared test contexts.** `ReadingDeleteTest` and `ReadingRangePageTest` share one cached context without `@DirtiesContext`; a reading posted twice across those classes would now return 200/409 instead of 201. Today they use distinct meter ids; new tests use `@DirtiesContext`.
- **Concurrency test flakiness.** MockMvc calls run in the test's threads, so the lock is really exercised; the start latch makes overlap likely. A test that sometimes passes without the lock is acceptable; one that fails with it is not (it must not depend on timing for correctness, only for coverage).
- **Lock scope.** The lock is held only around an in-memory scan and add; no I/O inside. Reads do not take it. O(n) scan per POST is fine for the POC (ADR re-evaluation trigger: data size or persistence).
- **Return type change.** `add` moves from `@ResponseStatus(CREATED)` + `Reading` to `ResponseEntity<Reading>`; the 201 body and content type stay identical, so existing 201 assertions keep passing.
- **`BigDecimal` scale in the 200 body.** The stored scale is returned; tests compare numerically.
