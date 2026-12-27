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
  `takenAt`. When two readings have the same `takenAt`, the one posted last wins. `GET /readings`
  sorts by `takenAt` and keeps insertion order for ties. Health should use the same order. If it
  did not, "latest" would mean two different readings in two endpoints.
- **Readings are interval kWh, not counter values.** `GET /meters/{id}/consumption` adds up
  `kwh`, so the SPIKE rule compares like with like. A cumulative register would make every reading
  look like a spike.
- **There is no clock abstraction.** `ReadingController` has no `Clock`. Nothing so far has needed
  "now".
- **Spring Boot Actuator is already a dependency** (`app/pom.xml`), so `/actuator/health` exists.
  That endpoint reports whether the *service* is up. `GET /meters/health` reports on the *meters*.
  The two are unrelated even though the names are similar (see Alternative D).
- **Path overlap:** `GET /meters/{id}` exists. Spring prefers the literal `/meters/health` over the
  template, so after this change a meter registered with the id `health` can no longer be fetched
  through `GET /meters/{id}`. `POST /meters` accepts that id today (Open question 1).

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

Choices the recommendation makes, which a human can overturn at sign-off:

- **Response shape:** a JSON array with one entry per registered meter, ordered by id ascending
  (the same order as `GET /meters`): `{"meterId": "...", "statuses": [...]}`. `statuses` is either
  exactly `["OK"]` or a non-empty subset of `["SILENT", "SPIKE"]` in that fixed order. A list, not a
  single value, because the drawing says a meter can be both. `OK` is spelled out rather than
  shown as an empty list, because the drawing shows OK as a status the operator sees. When no meter
  is registered, the answer is `[]`. Meters that only have readings under an unregistered id do not
  appear, because the evaluator lists meters from the registry.
- **"Latest" and "the 10 before it"** use the reading order of `GET /readings`: by `takenAt`, ties
  in insertion order. The 10 readings before the latest are the ten immediately before it in that
  order. Older readings are ignored.
- **Boundaries are strict, as drawn.** SILENT means `takenAt` is *more than* 24 h before the moment
  the request is evaluated, so a reading exactly 24 h old is not silent. SPIKE means latest kWh
  *greater than* 3 × the mean, so exactly 3 × is not a spike. The mean is computed exactly (decimal,
  no rounding before the comparison), because `kwh` is a `BigDecimal`.
- **"Now"** is read once per request, so every meter in one response is judged against the same
  instant. How the time is read must not add a bean that existing `ReadingController` slices
  lack. Hidden scenarios will post readings relative to the real clock (for example now − 25 h and
  now − 1 h), so the ACs avoid exact-boundary cases that cannot be tested without a fake clock.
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
  AC-1: GET /meters/health returns 200 with a JSON array holding one object {"meterId", "statuses"} per registered meter, ordered by meterId ascending, and [] when no meter is registered; readings stored under an unregistered meter id never produce an entry.
  AC-2: A registered meter with no readings, or whose latest reading (greatest takenAt) is more than 24 hours before the request, for example 25 hours, has statuses ["SILENT"].
  AC-3: A registered meter whose latest reading is less than 24 hours before the request, for example 1 hour, has statuses ["OK"], even if it also has readings older than 24 hours.
  AC-4: GET /meters/{id} for any id other than health, GET /meters and every existing /readings endpoint behave exactly as before.
- GET /meters/health also flags SPIKE when the latest reading exceeds 3 x the mean of the 10 before it
  AC-1: A meter whose latest reading (by takenAt, ties broken by the order the readings were posted) has kwh greater than 3 x the exact mean kwh of the 10 readings immediately before it includes "SPIKE" in statuses; a latest kwh of exactly 3 x that mean does not.
  AC-2: A meter with fewer than 10 readings before its latest one never includes "SPIKE", however large the latest kwh is.
  AC-3: Only the 10 readings immediately before the latest count toward the mean; readings older than those 10 do not change the result.
  AC-4: A meter that is both silent and spiking has statuses ["SILENT", "SPIKE"] in that order, and "OK" never appears together with another status.

## Open questions

1. **What happens to a meter with the id `health`?** With `GET /meters/health` in place, that
   meter can no longer be fetched through `GET /meters/{id}`. The options are: (a) accept and
   document the shadowing, (b) reject `health` in `POST /meters` (this changes an existing
   endpoint's behaviour, and existing tests or scenarios might register arbitrary ids), or
   (c) move the endpoint to a path that cannot collide, such as `GET /meter-health`, which departs
   from the drawing. The recommendation assumes (a), and AC-4 of the first feature excludes `health`
   for that reason. This needs a human call.
2. **A spike over a mean of zero.** If the 10 earlier readings are all 0 kWh, the rule as drawn
   makes *any* positive latest reading a SPIKE (anything > 3 × 0). That is literally correct, and
   it may even be what an operator wants (a dead meter coming back to life), but it may also be
   noise. Keep the literal rule, or add a minimum absolute kWh? The drawing says the limits are fixed
   and not configurable, so this design does not invent a threshold.
3. **Readings dated in the future.** `POST /readings` accepts any `takenAt`. One reading with a
   future timestamp becomes "latest" and keeps the meter OK until that time passes, even if the
   meter has gone quiet. It also becomes the reading that is checked for SPIKE. Should health ignore
   future-dated readings, treat them as they come (the literal rule, assumed here), or should
   `POST /readings` reject them? The last option is a change to an existing endpoint.
4. **"Latest" by measurement time or by arrival time.** This design uses `takenAt`, to match
   `GET /readings/latest`. A gateway that sends a late batch of old readings therefore does not
   make a meter look alive. If operators instead mean "the gateway has not delivered anything for
   24 h", the answer is arrival time, which the store does not record today. That would need a new
   field and is out of scope unless a human says otherwise.
