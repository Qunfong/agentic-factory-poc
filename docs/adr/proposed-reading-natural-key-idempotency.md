# Proposed: `POST /readings` is idempotent on the natural key (`meterId`, `takenAt`), checked under one write lock

- **Status:** Proposed (spec writer, feature F119); to be accepted at the plan gate
- **Modules:** `com.example.meter` (`ReadingController`, `MeterProblemHandler`)

## Context

Gateways resend readings when they get no answer, and every resend is stored again. F119 requires a resend with an equal `kwh` to return 200 and store nothing, a resend with a different `kwh` to return 409, and 20 simultaneous identical posts to store exactly one reading. Readings live in memory in `ReadingController` (`CopyOnWriteArrayList`), in insertion order, which `GET /readings` (stable sort) and `GET /readings/export` rely on. There is no persistence, and adding it is a protected change.

## Decision

1. **Key.** Two posts are the same reading when `meterId` (exact `String.equals`) and `takenAt` (`Instant.equals`) are equal. `kwh` (compared with `BigDecimal.compareTo`) only decides between 200 (equal) and 409 (different). No request header or client id.
2. **Atomicity.** `ReadingController` keeps its `CopyOnWriteArrayList`. One private lock object guards every write: the dedup scan plus add in `POST`, and `removeIf` in `DELETE`. Reads stay lock-free on snapshot iterators.

## Alternatives

1. **`Idempotency-Key` request header** (Stripe style). Works for any payload, but the gateway would have to send a stable key per reading, which the issue does not mention, and it does not catch a resend with a new key. The issue defines sameness by `meterId` + `takenAt`, so the natural key is what the ACs test.
2. **Client-generated reading id in the body.** Same drawback as 1, and it changes the wire shape of `Reading`.
3. **Replace the list with a `ConcurrentHashMap<key, Reading>` and `putIfAbsent`.** Lock-free and O(1), but loses insertion order (stable sort and export order would change), and `DELETE` plus list views become harder. A `ConcurrentHashMap` key index next to the list needs the lock anyway to keep both consistent with `DELETE`.
4. **`synchronized` on the whole `add` method.** Same effect, but it would also hold the lock over `meters.find` and leaves `DELETE` unguarded unless it is synchronized too; an explicit lock object makes the guarded region and its two users obvious.

## Consequences

- Two readings of one meter can no longer share a `takenAt`; a correction must use a different `takenAt` (updating is out of scope). Tests that posted duplicates must change (two existing tests, see F119 spec Open question 1).
- `POST /readings` is O(number of readings) under a lock. Fine for the in-memory POC.
- The guarantee holds within one JVM only.
- Moving to persistence later turns the key into a unique constraint on (`meter_id`, `taken_at`) with insert-or-select; the HTTP contract does not change.

## Re-evaluation triggers

- Readings are persisted, or a second instance is deployed (the lock no longer suffices; use a unique constraint).
- POST latency grows with the number of stored readings (add a key index under the same lock).
- Gateways need to correct a stored reading (then 409 needs a companion update endpoint).
