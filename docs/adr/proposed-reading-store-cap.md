# Proposed: the reading store cap is a constructor `@Value` on `ReadingController`, checked under the write lock after the natural-key lookup

- **Status:** Proposed (spec writer, feature F142); to be accepted at the plan gate
- **Modules:** `com.example.meter` (`ReadingController`, `ReadingStoreFullException`, `MeterProblemHandler`), `application.properties`

## Context

F142 AC-5 limits stored readings to `meter.limits.max-readings` (default 10000). A new reading beyond that gets 507 `/problems/store-full`. In a full store, a repost must still return 200 and a conflict must still return 409. Readings live in `ReadingController` behind one `writeLock` (ADR proposed-reading-natural-key-idempotency). Hidden scenarios share one app instance and slice with `@WebMvcTest(ReadingController.class)` + `@Import(MeterService.class)`, so a scenario for the cap needs its own small limit, set through properties.

## Decision

1. **Config.** `ReadingController` takes `@Value("${meter.limits.max-readings:10000}") int maxReadings` in its constructor. `application.properties` also states the default. A negative value fails startup.
2. **Order.** Inside the existing `writeLock` block, the natural-key lookup runs first: an equal stored reading gives 200, a different `kwh` gives 409. Only when the post would add a reading does `readings.size() >= maxReadings` give 507. The size check and the add happen in the same locked step.
3. **Status.** 507 Insufficient Storage, type `/problems/store-full`, handled in `MeterProblemHandler` like the other domain exceptions.

## Alternatives

1. **`@ConfigurationProperties("meter.limits")` record.** It is typed and groups future limits, but it needs `@EnableConfigurationProperties` or scanning. A `@WebMvcTest(ReadingController.class)` slice without an extra `@Import` would then fail to start, and that slice is the one every existing test and hidden scenario uses.
2. **Check the cap before the lookup.** Simpler, but a client retrying a stored reading in a full store would get 507 instead of 200. That breaks idempotent retries and AC-5.
3. **Evict the oldest readings (ring buffer).** It never refuses a write, but data disappears silently, and the stable order that `GET /readings` and the export rely on changes. The issue asks for a refusal.
4. **A per-meter cap.** With meters unbounded (out of scope), a per-meter cap would not bound memory.
5. **Move the cap into `MeterService`.** That fits proposed-meter-service-storage, but the readings are not there yet. Moving them is a separate refactor.

## Consequences

- Memory is bounded: at most `max-readings` readings, each with an `id` of at most 64 characters and a `kwh` of at most 19 characters (F142 ADR proposed-bounded-input-constraints).
- One client can fill the store and lock others out until a `DELETE`. That is accepted for the demo, since rate limiting and auth are out of scope.
- `POST /readings` stays O(n) under the lock, with n capped at 10000 by default.

## Re-evaluation triggers

- Readings move into `MeterService` or into persistence (the cap moves with them, and the order of checks stays the same).
- More limits are added (then group them in a `@ConfigurationProperties` record and import it in the test slices).
