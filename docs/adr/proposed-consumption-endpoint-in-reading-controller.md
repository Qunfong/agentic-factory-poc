# Proposed: `GET /meters/{id}/consumption` is served by `ReadingController`, which owns the readings

- **Status:** Proposed (spec writer, feature F115); to be accepted at the plan gate
- **Modules:** `com.example.meter` (`ReadingController`, web tests and hidden scenarios)
- **Related:** [proposed-meter-service-storage](proposed-meter-service-storage.md) (F7; proposed readings in `MeterService`, not implemented)

## Context

Feature F115 adds `GET /meters/{id}/consumption`, a path under `/meters`, that sums readings. The readings live in a private list inside `ReadingController` (class-level `@RequestMapping("/readings")`); `MeterController` and `MeterService` cannot see them. The existing tests constrain where the data may go, and changing them is a protected change:

- ten web tests use `@WebMvcTest(ReadingController.class)` or `@WebMvcTest` with `@Import(MeterService.class)` only, so a new `@Service` bean (for example `ReadingStore`) would not be in their context and `ReadingController` would fail to start;
- `ReadingControllerTest` replaces `MeterService` with a `@MockitoBean` and still posts and lists readings, so moving the readings into `MeterService` would make its list empty and fail it;
- three tests slice `@WebMvcTest(MeterController.class)`, so `MeterController` cannot gain a dependency on a reading holder outside that slice.

## Decision

1. The readings stay in `ReadingController`. The class drops its class-level `@RequestMapping("/readings")`; each existing method carries its full path (`/readings`, `/readings/count`, ...), with no change to any path or behaviour.
2. `ReadingController` gets one more mapping, `GET /meters/{id}/consumption`, that reads its own list and checks registration through the `MeterService` it already has.
3. Tests and hidden scenarios for this endpoint slice `ReadingController` (or all controllers) and import `MeterService`, the pattern the reading tests already use.

## Alternatives

1. **Move the readings into `MeterService`** (as proposed for F7). Single store, controllers stateless, and `MeterController` could serve the path. Breaks `ReadingControllerTest` (mocked `MeterService`), an existing test that needs a protected change; a larger refactor than the feature.
2. **New `ReadingStore` service used by both controllers.** Clean ownership, but every test that imports only `MeterService` stops starting; ten existing tests would need a protected edit.
3. **New `ConsumptionController` that injects `ReadingController`.** Keeps paths grouped by controller, but a controller depending on another controller is unusual, and a scenario slicing `@WebMvcTest(ReadingController.class)` would not load it.
4. **Path under `/readings`** (for example `/readings/consumption?meterId=`). No refactor at all, but the issue fixes the path `/meters/{id}/consumption`.

## Consequences

- One controller serves paths under two prefixes; the full path on each method keeps that visible in the code.
- A test or scenario that slices only `MeterController` gets 404 `/problems/not-found` for the consumption path; scenario writers need to know the slice.
- Moving the readings into a service later (alternative 1 or 2) moves this mapping with them and needs the same protected test changes it avoids now; that is the part a later change would undo.

## Re-evaluation triggers

- Readings move to persistence or a service bean (for example when F7's storage proposal is implemented).
- A second endpoint under `/meters/{id}/...` needs reading data.
