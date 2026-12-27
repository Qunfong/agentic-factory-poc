# Proposed: store limits are checked inside the existing write critical sections and configured with `@Value` defaults

- **Status:** Proposed (spec writer, feature F142); to be accepted at the plan gate
- **Modules:** `com.example.meter` (`MeterService`, `ReadingController`, `MeterProblemHandler`, `StoreFullException`)

## Context

F142 caps stored meters (`meter.limits.max-meters`, default 1000) and readings (`meter.limits.max-readings`, default 10000). A new item beyond the cap gets 507 `/problems/store-full`, the existing 409/200 outcomes keep priority, and the cap must hold under concurrent requests. The meter registry is a `ConcurrentHashMap` written by a lock-free `putIfAbsent`. Readings are a `CopyOnWriteArrayList` whose writes already sit under one `writeLock` (F119). Web tests are `@WebMvcTest` slices that `@Import(MeterService.class)`, and the hidden scenarios must be able to set small limits.

## Decision

1. **Readings.** The cap is checked inside the existing `writeLock` block, after the natural-key lookup and before `add`. A repost (200) or conflict (409) never reaches the check, and `DELETE`, under the same lock, frees room right away.
2. **Meters.** `MeterService.register` takes a private lock: containsKey gives 409, then `size() >= maxMeters` gives 507, then put. Reads stay lock-free.
3. **Configuration.** Each limit is a constructor parameter, `@Value("${meter.limits.max-…:<default>}") int`, on the class that owns the store. The defaults live in the expression, so every slice starts without extra setup, and `@TestPropertySource` can override them.
4. **Policy.** Reject new data. Never evict.

## Alternatives

1. **An `AtomicInteger` reservation counter (increment, check, roll back on 409).** Lock-free, but the counter and the map can drift apart on exceptions, and `DELETE` must keep it in step. More moving parts than one lock for a demo-scale store.
2. **`@ConfigurationProperties("meter.limits") record MeterLimits`.** Typed and validated, but every `@WebMvcTest` slice, including the hidden scenarios, would need `@EnableConfigurationProperties` or an extra `@Import`, much as F7 made every slice import `MeterService`.
3. **Evict the oldest readings (a ring buffer).** Keeps the demo writable, but data silently disappears, and the issue asks for 507.
4. **A servlet filter that counts requests.** It cannot tell a new item from a repost, so it cannot keep the 200/409 priority.

## Consequences

- `POST /meters` is serialised. That is fine at demo scale.
- The limits hold within one JVM only.
- The constructors of `MeterService` and `ReadingController` gain an `int` parameter. Code that calls `new` on them directly (none today) must pass it.
- Moving to persistence replaces the in-memory check with a count query (or a quota table) in the same transaction as the insert. The HTTP contract does not change.

## Re-evaluation triggers

- Persistence, or a second instance, arrives (the lock no longer covers every writer).
- The limits need validation at startup, or more than two of them exist (switch to alternative 2).
- An operator needs per-meter quotas.
