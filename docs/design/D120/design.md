# D120: Signal silent and unusual meters

Idea: #120. Status: sparring document for the idea sign-off (ADR-0018). The rules and constraints
come from the proposal drawing `docs/design/inputs/meter-health.png`, which is part of the idea.

## What the drawing fixes (input, not up for debate here)

- **New endpoint:** `GET /meters/health`. An operator sees every meter as OK, SILENT or SPIKE.
- **SILENT:** the latest reading is older than 24 h, or the meter has no reading at all.
- **SPIKE:** the latest reading's kWh is greater than 3 × the mean of the 10 readings before it.
  A meter with fewer than 10 earlier readings is never SPIKE.
- **Decided when asked. No scheduler.** The evaluator reads the meter registry (to list meters) and
  the reading store, and keeps no state of its own.
- **Constraints:** no database, no new dependency, one instance. The 24 h and 3 × / 10 limits are
  fixed, not configurable. A meter can be SILENT and SPIKE at the same time.

## What exists today (grounding)

- **Meter registry:** `MeterService` holds meters in a `ConcurrentHashMap`. `findAll()` returns
  them ordered by id. `GET /meters` and `GET /meters/{id}` live in `MeterController`.
- **Reading store:** the readings are **not** in `MeterService`. They are a private
  `CopyOnWriteArrayList` inside `ReadingController`, the controller that also serves
  `GET /meters/{id}/consumption`
  ([proposed-consumption-endpoint-in-reading-controller](../../adr/proposed-consumption-endpoint-in-reading-controller.md)).
  That ADR explains why the readings could not move: ten web tests slice `ReadingController` with
  only `MeterService` imported, `ReadingControllerTest` mocks `MeterService`, and three tests slice
  `MeterController` alone. Changing any of them is a protected change. The F7 proposal to move the
  readings into `MeterService` ([proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md))
  is still not built.
- **"Latest" is already defined.** `GET /readings/latest` picks the reading with the greatest
  `takenAt`. A meter cannot hold two readings with the same `takenAt`: an equal repost returns 200
  and stores nothing, another `kwh` returns 409. So "latest" and "the 10 before it" are unambiguous
  by `takenAt` alone.
- **Input limits and store cap (F142).** `kwh` has at most 12 integer digits and 30 decimal places,
  `id` and `meterId` at most 64 characters, `takenAt` lies in
  `0000-01-01T00:00:00Z`..`9999-12-31T23:59:59Z`, and the store holds at most
  `meter.limits.max-readings` readings (default 10000). The SPIKE sum therefore cannot overflow and
  one request scans a bounded store. A `takenAt` far in the future is still accepted.
- **Readings are interval kWh, not counter values.** `GET /meters/{id}/consumption` adds up
  `kwh`, so the SPIKE rule compares like with like. A cumulative register would make every reading
  look like a spike.
- **There is no clock abstraction.** `ReadingController` has no `Clock`. Nothing so far has needed
  "now".
- **Spring Boot Actuator is already a dependency** (`app/pom.xml`), so `/actuator/health` exists.
  That endpoint reports whether the *service* is up. `GET /meters/health` reports on the *meters*.
  The two are unrelated even though the names are similar (see Alternative D).
- **Path overlap:** `GET /meters/{id}` exists. Spring prefers the literal `/meters/health` over the
  template, so a meter with the id `health` could no longer be fetched. `POST /meters` accepts that
  id today (decision 1).

## The problem

Today an operator has to poll `GET /readings/latest` meter by meter and compare the numbers by
hand. A meter that stops reporting is noticed when someone misses its data. A meter that suddenly
uses three times its normal amount is noticed when someone happens to look. The service already
has all the data it needs to answer "which meters need a look?". It just does not ask the question.

The real design questions are therefore not *what* the rules are (the drawing fixes them). They are:

1. Where does the evaluation live, given that the registry and the reading store are in two
   different beans and the tests pin that split?
2. What shape does the answer have, given that one meter can carry two signals?
3. How do "now" and "latest" get defined so the result can be tested and does not depend on the
   order requests arrive in?
4. How can this be split into features that each ship on their own (the issue's hunch)?

## Alternatives

### A. A health mapping in `ReadingController` that reads its own list and lists meters through `MeterService` (the drawing, placed where the data is)

`GET /meters/health` is one more method in `ReadingController`, next to the consumption mapping.
It calls `meters.findAll()` for the registry, walks its own reading list once, and computes each
meter's signals when the request comes in.

- **For:** no new bean, so every existing `@WebMvcTest(ReadingController.class)` +
  `@Import(MeterService.class)` slice keeps starting. No existing test changes. Follows the pattern
  ADR "consumption endpoint in ReadingController" already set, and adds no state and no scheduler.
- **Against:** `ReadingController` gets a third path family under `/meters`, and its growing logic
  stays in the web layer. A scenario that slices only `MeterController` gets 404 for
  `/meters/health`, so scenario writers need to know which slice to load.

### B. A new `MeterHealthService` bean that owns the rule, fed by both stores

The evaluation moves into a dedicated `@Service` that `MeterController` calls. For that service to
see the readings, they first have to move out of `ReadingController` (into `MeterService` or a new
`ReadingStore`).

- **For:** clean ownership, with the rule in one plain class that can be unit-tested without MVC.
  `/meters/*` paths would all be served by `MeterController`.
- **Against:** this is the refactor that the consumption ADR rejected, for the same reasons. Moving
  the readings breaks `ReadingControllerTest` (mocked `MeterService`), and adding a bean breaks
  every slice that does not import it. Both need protected test changes. That is a large up-front
  cost for a small feature, and it is not something "keep it small" allows.

### C. Add health to the existing `GET /meters` response

Each item of `GET /meters` gets a `health` field. There is no new endpoint.

- **For:** one call for the operator, and no path overlap with a meter id.
- **Against:** it contradicts the drawing, which names `GET /meters/health`. `GET /meters` is
  served by `MeterController`, which cannot see readings (the same problem as B). It also changes
  the response of an existing endpoint that existing tests and hidden scenarios assert on, and it
  makes every registry listing pay for a scan of all readings.

### D. Report meter health through Actuator (`/actuator/health` contributor)

A custom `HealthIndicator` reports silent and spiking meters inside the Actuator health document.
Actuator is already a dependency, so this adds none.

- **For:** it reuses an existing, well-known operational endpoint.
- **Against:** the Actuator health status is about whether the *service* is up. A silent meter
  would turn the service `DOWN` or require a custom status mapping, and liveness or readiness
  probes could then restart a healthy instance because a field device went quiet. It also does not
  match the path in the drawing, and Actuator exposure is configuration (amber at least), not a
  feature.

(A scheduled evaluator that stores state or pushes alerts is ruled out by "decided when asked, no
scheduler", so it is not listed as an alternative.)

## Tradeoffs

| | A: in `ReadingController` | B: new health service | C: field on `GET /meters` | D: Actuator |
| --- | --- | --- | --- | --- |
| Matches the drawing's path | yes | yes | no | no |
| Existing tests changed (protected) | none | several | likely | none |
| New beans / dependencies | none | 1–2 beans | none | none |
| Rule unit-testable without MVC | if kept in a static helper | yes | as A | yes |
| Risk to existing endpoints | none (new path) | refactor of reading paths | changes `GET /meters` body | can flip service health |

## Recommendation

**A, shipped as two features: first SILENT, then SPIKE.**

A is the only option that follows the drawing and changes no existing test or bean. It is the same
placement the consumption endpoint already uses, so it adds no new kind of decision. B is the
right move once readings leave `ReadingController`. At that point the health mapping moves with
them, along with the consumption mapping, and both of the proposed storage ADRs cover that move.
Rejected: C (wrong path, changes an existing contract) and D (it mixes up device health with
service health).

Choices the recommendation makes (see also "Decisions"):

- **Response shape:** a JSON array with one entry per registered meter, ordered by id ascending
  (the same order as `GET /meters`): `{"meterId": "...", "statuses": [...]}`. `statuses` is either
  exactly `["OK"]` or a non-empty subset of `["SILENT", "SPIKE"]` in that fixed order. A list, not a
  single value, because the drawing says a meter can be both. `OK` is spelled out rather than
  shown as an empty list, because the drawing shows OK as a status the operator sees. When no meter
  is registered, the answer is `[]`.
- **"Latest" and "the 10 before it"** are ordered by `takenAt`, over the meter's readings that are
  not dated after "now". The 10 readings before the latest are the ten immediately before it in that
  order. Older readings are ignored.
- **Boundaries are strict, as drawn.** SILENT means `takenAt` is *more than* 24 h before the moment
  the request is evaluated, so a reading exactly 24 h old is not silent. SPIKE means latest kWh
  *greater than* 3 x the mean, so exactly 3 x is not a spike. The comparison is exact
  (`latest x 10 > 3 x sum` in `BigDecimal`), with no rounding.
- **"Now"** is read once per request, so every meter in one response is judged against the same
  instant. How the time is read must not add a bean that existing `ReadingController` slices
  lack. Scenarios post readings relative to the real clock (for example now - 25 h and
  now - 1 h), so the ACs avoid exact-boundary cases that cannot be tested without a fake clock.
- **No query filter** (`?status=SILENT`) and **no single-meter variant**
  (`GET /meters/{id}/health`) in this round. Both are cheap to add later, and neither is in the
  drawing.

Splitting into SILENT first and SPIKE second follows the hunch. SILENT alone already answers the
most common question ("which meter stopped?") and fixes the response shape. SPIKE then only adds
a value to `statuses` and does not change the contract.

## What this means for existing ADRs

- **[proposed-consumption-endpoint-in-reading-controller](../../adr/proposed-consumption-endpoint-in-reading-controller.md):**
  this design reaches one of its re-evaluation triggers ("a second endpoint under
  `/meters/{id}/...` needs reading data"). Strictly, `/meters/health` is not under `/meters/{id}/`,
  but it is the same situation. The recommendation is to keep the decision and extend it: a second
  `/meters/...` mapping lands in `ReadingController`. The proposed ADR
  [proposed-meter-health-on-demand](../../adr/proposed-meter-health-on-demand.md) records that and
  why the readings still do not move.
- **[proposed-meter-service-storage](../../adr/proposed-meter-service-storage.md) (F7):** unchanged
  and still not built. If it is ever built, the health mapping moves together with the readings.
  One more endpoint now depends on where the readings live, which makes that eventual move a little
  larger.
- **ADR-0007 / ADR-0022 / ADR-0024 (hidden scenarios by AC ID):** health ACs depend on the time.
  Scenario writers should post readings at clear offsets from the real time (hours, not seconds)
  and avoid the exact 24 h boundary. The ACs below are written that way.
- **ADR-0005 (risk tier):** the change touches only `app/src/main/**` paths that are not billing,
  security or migration paths, and no `pom.xml`. It should be green or amber, not red.
- No accepted ADR is contradicted.

## Proposed features

- GET /meters/health lists every registered meter as OK or SILENT
  AC-1: GET /meters/health returns 200 with a JSON array that holds exactly one object {"meterId": "<id>", "statuses": [...]} for every registered meter, the objects ordered by meterId ascending.
  AC-2: A registered meter with no readings, or whose latest reading (greatest takenAt that is not after the request) is more than 24 hours old, for example 25 hours, has statuses ["SILENT"].
  AC-3: A registered meter whose latest reading is less than 24 hours old, for example 1 hour, has statuses ["OK"], also when it has older readings from more than 24 hours ago.
  AC-4: A reading dated after the request, for example 48 hours ahead, is ignored: a meter with only such a reading, or with such a reading and one 25 hours old, has statuses ["SILENT"].
  AC-5: POST /meters with id "health" returns 400 with type /problems/validation-failed and an errors entry for field "id", and registers no meter.
- GET /meters/health also flags SPIKE when the latest reading exceeds 3 x the mean of the 10 before it
  AC-1: A meter with 10 readings of 1 kWh and a later one (greatest takenAt, whatever the posting order) of 3.1 kWh 1 hour ago has statuses ["SPIKE"]; with exactly 3 kWh as that latest reading it has statuses ["OK"].
  AC-2: A meter with fewer than 10 readings before its latest one never includes "SPIKE", for example 9 readings of 1 kWh followed by one of 100 kWh gives statuses ["OK"].
  AC-3: Only the 10 readings immediately before the latest (by takenAt) count: one reading of 1000 kWh, then 10 of 1 kWh, then a latest of 4 kWh gives statuses ["SPIKE"]; a reading dated after the request never counts.
  AC-4: A meter with 10 readings of 1 kWh and a latest reading of 10 kWh that is 25 hours old has statuses ["SILENT", "SPIKE"] in that order, and "OK" never appears together with another status.

## Decisions

Taken on the maintainer's instruction to pick a default for every open choice. Merging this design
accepts them. Each can be changed by editing this file before the merge.

| # | Choice | Decision | Why | Rejected |
| - | ------ | -------- | --- | -------- |
| 1 | A meter with id `health` | `POST /meters` rejects exactly `health` (400, field `id`), in the first feature | No registered resource is ever unreachable; the store is in memory, so there is no old data to migrate | Shadowing it; moving to `/meter-health`, which departs from the drawing |
| 2 | Readings dated after "now" | Health ignores them for SILENT and SPIKE | `takenAt` may be as late as year 9999, and one bad timestamp would keep a dead meter OK for good | The literal rule; rejecting them in `POST /readings`, which changes an existing endpoint |
| 3 | "Latest" by measurement or arrival time | `takenAt` | Matches `GET /readings/latest`; arrival time is not stored | A new stored field |
| 4 | Spike over a mean of zero | Keep the literal rule: any positive latest reading is a SPIKE | The drawing fixes the limits; no invented threshold | A minimum absolute kWh |
| 5 | Existing tests | Not changed by anyone | Recommendation A needs no change to them | Moving the readings first |

Consequences of decision 2: `GET /readings/latest` can return a future reading that health ignores,
and a gateway whose clock runs ahead has its newest reading ignored until that moment passes.
