# F161: GET /meters/health lists every registered meter as OK or SILENT

Source: feature issue #161, decomposed from design idea [D120](../../design/D120/design.md) (feature 1 of 2; SPIKE follows in a later feature).

## Problem

An operator cannot see which meters have stopped reporting without polling `GET /readings/latest` meter by meter. The service already holds the registry and the readings; it needs one endpoint that judges every registered meter, when asked, as `OK` or `SILENT` (no reading, or latest reading more than 24 h old). The new literal path `/meters/health` overlaps `GET /meters/{id}`, so the id `health` must stop being registrable.

## Grounding

- Capability touched: meters and readings, package `com.example.meter`. No new package.
  - `MeterService` holds the registry (`ConcurrentHashMap`); `findAll()` already returns meters ordered by id ascending (String natural order).
  - `ReadingController` holds the readings (`CopyOnWriteArrayList<Reading>`, snapshot iteration for reads, `writeLock` for writes) and already serves `GET /meters/{id}/consumption`.
  - `MeterController` serves `POST /meters`, `GET /meters`, `GET /meters/{id}`; `RegisterMeterRequest` is validated with `@Valid` at the boundary.
  - `MeterProblemHandler` turns bean-validation failures into 400 `/problems/validation-failed` with `errors: [{field, message}]`.
  - There is no `Clock` bean anywhere in `app/`.
- ADRs read and followed (no new ADR needed; this feature follows them):
  - [proposed-meter-health-on-demand](../../adr/proposed-meter-health-on-demand.md) (D120): mapping in `ReadingController`, on demand, one "now" per request, future readings ignored, constants in code, no new bean, `health` rejected on `POST /meters`.
  - [proposed-consumption-endpoint-in-reading-controller](../../adr/proposed-consumption-endpoint-in-reading-controller.md) (F115): readings stay in `ReadingController`; tests slice it with `@Import(MeterService.class)`.
  - [proposed-problem-field-errors](../../adr/proposed-problem-field-errors.md) (F34): 400 shape.
  - [proposed-bounded-input-constraints](../../adr/proposed-bounded-input-constraints.md) (F142): messages never echo the rejected value.
  - [proposed-reading-natural-key-idempotency](../../adr/proposed-reading-natural-key-idempotency.md) (F119): one reading per (`meterId`, `takenAt`), so "latest" by `takenAt` needs no tie-break.
- Routing: Spring prefers the literal `/meters/health` (in `ReadingController`) over the template `/meters/{id}` (in `MeterController`) in a full context. A slice of `MeterController` alone still maps `/meters/health` to `GET /meters/{id}` (404 meter-not-found); tests for AC-F161-1 to AC-F161-4 must slice `ReadingController` (+ `@Import(MeterService.class)`) or load the full context.
- No `app/pom.xml` change, no migration, no red-tier path, no existing test changed.
- **Protected change needed:** none.

## Data shape

```java
package com.example.meter;

// ReadingController: new response record
/** Health of one registered meter; statuses is exactly ["OK"] or ["SILENT"] in this feature. */
public record MeterHealth(String meterId, List<String> statuses) {}

// ReadingController: constants (D120 decision 4: fixed, not configuration)
static final Duration SILENT_AFTER = Duration.ofHours(24);
static final String STATUS_OK = "OK";
static final String STATUS_SILENT = "SILENT";
```

`statuses` is a `List<String>`, not an enum set, so feature 2 can add `"SPIKE"` without changing the wire shape (D120: `["OK"]` or a non-empty subset of `["SILENT", "SPIKE"]` in that order).

Request record change in `MeterController` (wire shape unchanged, one constraint added):

```java
public record RegisterMeterRequest(
        @NotBlank
        @Size(max = 64, message = "must be at most 64 characters")
        @Pattern(regexp = "(?s)(?!health\\z).*", message = "is reserved")
        String id,
        @NotNull MeterType type) {}
```

- `@Pattern` uses `Matcher.matches()`, so the whole value must match; `(?s)` keeps ids containing line breaks valid as today; `\z` makes only the exact string `health` fail (not `health\n`, not `Health`, not `healthy`).
- `null` is valid for `@Pattern` (`@NotBlank` already covers it). The message does not echo the value.

Time: `Instant` (UTC) throughout. "Now" is `Instant.now()` read once at the start of the request; no `Clock` bean (D120 decision 5).

Error cases:

| Case | Status | `type` | Notes |
| --- | --- | --- | --- |
| `POST /meters` with `id` = `health` | 400 | `/problems/validation-failed` | `errors` holds `{"field": "id", "message": "is reserved"}`; nothing registered |
| `GET /meters/health` | — | — | no endpoint-specific error; never 404, an empty registry gives `[]` |

Rules check: no money/energy values are produced; time is `Instant` UTC; validation of the reserved id happens at the HTTP boundary (bean validation on the request record); `GET /meters/health` is a read with no side effects, and `POST /meters` keeps its existing idempotency semantics (duplicate id 409); no new package, no new bean.

## Interfaces

```java
// ReadingController (no class-level @RequestMapping)
@GetMapping("/meters/health")
public List<MeterHealth> health() {
    // not implemented:
    // Instant now = Instant.now();                       // once per request
    // latest takenAt per meterId over readings with !takenAt.isAfter(now), one pass over the snapshot
    // meters.findAll() (ordered by id) -> MeterHealth(id, List.of(status(latest, now)))
}

/** SILENT if latest is null or latest.isBefore(now.minus(SILENT_AFTER)); otherwise OK. Pure, static, unit-testable. */
static String status(Instant latestNotAfterNow, Instant now) { /* not implemented */ }
```

| Method and path | Change |
| --- | --- |
| `GET /meters/health` | new: 200, `application/json`, array of `{"meterId", "statuses"}` ordered by `meterId` ascending, `[]` if no meter is registered |
| `POST /meters` | `id` exactly `health` -> 400 validation-failed (field `id`) |
| `GET /meters/{id}` and all other endpoints | unchanged (`GET /readings/latest` still includes future readings, D120 decision 2) |

## Behaviour per acceptance criterion

### AC-F161-1: one object per registered meter, ordered by meterId
`GET /meters/health` returns 200 with a JSON array. It holds exactly one object `{"meterId": "<id>", "statuses": [...]}` per meter in `MeterService.findAll()`, in that order (meterId ascending, `String` natural order, the same as `GET /meters`). Readings whose `meterId` is not registered never add an entry (they cannot be stored today anyway, since `POST /readings` returns 404 for them). With no registered meter the body is `[]`. Each object has exactly the two properties `meterId` and `statuses`.

### AC-F161-2: no reading, or latest reading more than 24 h old -> ["SILENT"]
For a registered meter, "latest" is the reading with the greatest `takenAt` among that meter's readings with `takenAt` not after "now" (`!takenAt.isAfter(now)`). If there is no such reading, or `latest.isBefore(now.minus(24h))` (more than 24 h old, for example 25 h), `statuses` is `["SILENT"]`. A meter whose readings were all deleted (`DELETE /readings?meterId=`) is SILENT.

### AC-F161-3: latest reading less than 24 h old -> ["OK"]
If the latest reading (as defined in AC-F161-2) is less than 24 h old, for example 1 h, `statuses` is `["OK"]`, also when the meter has older readings more than 24 h old. Posting order does not matter: a reading 1 h old posted before one 25 h old still makes the meter OK. A reading exactly 24 h old is not "more than 24 h old" and is therefore OK (D120: strict boundary); this edge is not asserted by tests because it cannot be hit without a fake clock.

### AC-F161-4: readings dated after the request are ignored
A reading with `takenAt` after "now" (for example 48 h ahead) is left out before "latest" is chosen. A meter with only such a reading is `["SILENT"]`; a meter with such a reading and one 25 h old is `["SILENT"]`. All meters in one response are judged against the same "now". Readings are not changed or removed.

### AC-F161-5: `POST /meters` rejects the id `health`
`POST /meters` with `{"id": "health", "type": "<valid type>"}` returns 400 with `type` `/problems/validation-failed`, `errors` containing an entry with `field` `"id"` (message `is reserved`), `detail` naming `id`, and Content-Type `application/problem+json`. No meter is registered: `GET /meters` does not list `health` and `GET /meters/health` has no entry with `meterId` `"health"`. Combined with other invalid fields, all field errors come back at once (existing bean-validation behaviour).

## Out of scope

- SPIKE (D120 feature 2) and any status other than OK and SILENT.
- Query filters (`?status=`), a single-meter variant (`GET /meters/{id}/health`), paging.
- An Actuator `HealthIndicator` or any change to `/actuator/health`.
- A `Clock` bean or configurable limits.
- Rejecting future-dated readings on `POST /readings`; changing `GET /readings/latest`.
- Reserving other ids (for example `Health`, `count`) or other path segments under `/meters/`.
- Moving the readings out of `ReadingController`.

## Open questions

1. **Case of the reserved id.** The spec rejects only the exact, case-sensitive id `health` (D120 decision 1: "rejects exactly `health`"). `Health` and ` health` stay valid, since paths are case-sensitive and `/meters/Health` still reaches `GET /meters/{id}`. Please confirm.
2. **Error message text for the reserved id.** The issue fixes only status, type and field. The spec uses the message `is reserved` (no value echoed, per F142).
3. **Exactly 24 h.** AC-F161-2 says "more than 24 hours", AC-F161-3 "less than 24 hours"; exactly 24 h is covered by neither. The spec follows D120 (strict: exactly 24 h old is OK). Not testable against the real clock, so no test asserts it.
