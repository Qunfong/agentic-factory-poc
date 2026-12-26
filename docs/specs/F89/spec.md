# F89: List registered meters (`GET /meters`)

Source: feature issue #89.

## Problem

An operator can register a meter (`POST /meters`) and look one up by id (`GET /meters/{id}`), but cannot see which meters are registered. The service needs a read-only list of every registered meter.

## Grounding

- Capability touched: meter registry, package `com.example.meter`. No new package.
  - `MeterController` (`@RequestMapping("/meters")`): `POST` registers, `GET /{id}` looks up; both return `MeterResponse(String id, MeterType type, String unit)`.
  - `MeterService`: in-memory `ConcurrentMap<String, Meter>`; `register(id, type)`, `find(id)`. No method returns all meters.
  - `Meter(String id, MeterType type)` with derived `unit()`. `MeterType` serialises to its lowercase wire value.
- ADRs: 0001; [proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md) (F7, meters live in `MeterService`) is followed. The response is a bare JSON array, as `GET /readings` already is ([proposed-readings-page-as-array](../../adr/proposed-readings-page-as-array.md)); this follows the existing list convention, and the issue rules out paging, so no new ADR is proposed.
- No `app/pom.xml` change, no migration, no red-tier path, no edit to an existing test.

## Data shape

Unchanged types. `MeterResponse` is reused so each entry has exactly the shape of `GET /meters/{id}`.

```java
package com.example.meter;

public record Meter(String id, MeterType type) { /* unchanged */ }

// in MeterController, unchanged
public record MeterResponse(String id, MeterType type, String unit) {}
```

Example:

```json
GET /meters
-> 200 application/json
[{"id": "m-1", "type": "electricity", "unit": "kWh"},
 {"id": "m-2", "type": "gas", "unit": "m3"}]

GET /meters          (nothing registered)
-> 200 application/json
[]
```

## Interfaces

```java
// MeterController
@GetMapping
public List<MeterResponse> list() {
    // not implemented: service.findAll() mapped to MeterResponse, order kept
}

// MeterService
/** Every registered meter, ordered by id ascending (String natural order). Never null; empty when none. */
public List<Meter> findAll() { /* not implemented */ }
```

- Validation at the boundary: the endpoint takes no parameters and no body; unknown query parameters are ignored as elsewhere in the service.
- Read-only; no write, so no idempotency key.
- Error cases: none specific. 405/415/500 behave as for every endpoint (README).
- The list is a snapshot of the map at call time; a meter registered concurrently may or may not appear.

## Behaviour per AC

### AC-F89-1

`GET /meters` returns 200 `Content-Type: application/json` with a JSON array holding exactly one entry per registered meter. Each entry is an object with `id`, `type` (wire value, e.g. `electricity`) and `unit` (e.g. `kWh`), and no other properties, the same as the body of `GET /meters/{id}` for that meter. `GET /meters/{id}` and `POST /meters` do not change.

### AC-F89-2

The entries are ordered by `id` ascending, using Java `String` natural order (`String.compareTo`, case-sensitive, by UTF-16 code unit). So `m-10` comes before `m-2`, and `M-1` before `m-1`. See Open questions 1.

### AC-F89-3

When no meter is registered, `GET /meters` returns 200 `Content-Type: application/json` with body `[]` (an empty JSON array, not 404 and not an empty body).

## Out of scope

- Paging, filtering, sorting by other fields, counts or envelopes.
- Changing or deleting meters; any change to `POST /meters` or `GET /meters/{id}`.
- Persistence; the list holds what the in-memory registry holds since start-up.

## Open questions

1. **What "ordered by id, ascending" means.** Ids are free-form strings. The spec uses plain `String` natural order (case-sensitive, not numeric-aware), so `m-10` sorts before `m-2`. If operators expect natural/numeric ordering or case-insensitive ordering, that rule must be given.
2. **Empty list as a bare array.** The spec reads "an empty list" as the JSON body `[]`, consistent with `GET /readings`. If a wrapper object (e.g. `{"meters": []}`) is intended, it changes the shape for AC-F89-1 too.
