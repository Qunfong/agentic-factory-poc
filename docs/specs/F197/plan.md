# F197 plan

One work item (WI-1), one PR.

## Modules that change
- `app/src/main/java/com/example/meter/ReadingController.java`: in `health()`, move `meters.findAll()` before the
  loop over `readings`, store the result in a local variable, and map that variable. Nothing else in the file changes.
- `app/src/test/java/com/example/meter/MeterHealthConsistencyTest.java` (new): the AC-F197-1 ordering test and the
  AC-F197-2 regression test.

No change to `MeterService`, `app/pom.xml`, existing tests, README or factory config.

## Steps
1. Write `MeterHealthConsistencyTest` with the AC-F197-1 test first: construct `ReadingController` directly with a
   `MeterService` subclass (or Mockito spy) whose `findAll()` registers a meter and stores a recent reading through the
   controller before it returns. Run it against the current code and confirm it fails (the meter shows `["SILENT"]`).
2. Reorder `health()`: `now`, then `meters.findAll()`, then the readings snapshot loop, then the mapping. Confirm that
   the test from step 1 passes.
3. Add the AC-F197-2 test: several meters with mixed readings, each id exactly once, in id order, with the expected
   statuses. It can be a `@WebMvcTest` like `MeterHealthTest`, or direct construction.
4. Run `mvn -B -f app/pom.xml verify`. `MeterHealthTest` and `MeterHealthSpikeTest` must pass unchanged.

## Risks
- **Test that does not prove ordering.** The test only proves AC-F197-1 if it fails on the old order. Step 1 checks
  that before the fix.
- **Re-entrancy in the test hook.** Calling `controller.add` from inside `findAll()` is safe: `add` calls
  `meters.find` (not `findAll`) and takes `writeLock`, which `health()` does not hold. Make sure the stub only injects
  once, so a recursive or repeated `findAll()` cannot loop.
- **`now` vs. the injected reading.** Give the injected reading a `takenAt` clearly in the past (for example, 1 hour
  ago), so the F161 future-reading filter does not hide it.
- **Behaviour drift.** The mapping code must stay byte-for-byte the same apart from the source of the meter list.
  Existing tests guard this.
