# Proposed: the meter overview page is one static HTML file, served by a controller and filled in the browser from the existing JSON endpoints

- **Status:** Proposed (spec writer, feature F121); to be accepted at the plan gate
- **Modules:** `com.example.meter` (new `OverviewController`), `app/src/main/resources/pages/`, `application.properties` (deliberately unchanged)
- **Related:** [proposed-problem-global-errors](proposed-problem-global-errors.md) (the 404 problem for unknown paths, which this keeps)

## Context

F121 adds the service's first HTML page, `GET /overview.html`, a read-only table of meters and their latest readings. The ACs require the raw response (scripts not run) to contain the static table header and the strings `/meters` and `/readings/latest`, and every `src`/`href` in it must be relative. The service has no template engine. `application.properties` sets `spring.web.resources.add-mappings=false`, so a file under `static/` is not served, and every unknown path gives a 404 problem from `MeterProblemHandler` (NoHandlerFoundException) instead of Spring's resource handling. This is the first UI, so whatever it does becomes the pattern for later pages (for example `meter-health.png` in the design inputs).

## Decision

1. The page is one static file, `app/src/main/resources/pages/overview.html`, with its CSS and JavaScript inline. It has no external assets and no `src`/`href` that points anywhere.
2. A controller, `OverviewController`, maps exactly `GET /overview.html` and returns that classpath resource with `Content-Type: text/html;charset=UTF-8`. Static resource mappings stay off.
3. The browser fills the table by calling the existing `GET /meters` and `GET /readings/latest?meterId=` through relative addresses (`./meters`, ...). The server renders no data into the HTML and gets no new JSON endpoint.

## Alternatives

- **Turn static resources back on** (drop `add-mappings=false`, put the file in `static/`). This needs no Java, but it changes the 404/405 behaviour of every unknown path, which existing tests and the problem ADRs pin down. Rejected.
- **Server-side rendering with Thymeleaf or Mustache.** This needs an `app/pom.xml` dependency (a protected, amber change). The raw response would also hold data instead of the endpoint addresses AC-F121-4 asks for. Rejected.
- **Build the HTML as a Java string in the controller.** This needs no dependency, but HTML in Java strings is hard to review against a design and easy to break when escaping. A file under `resources/` keeps markup and code apart. Rejected.
- **A combined `GET /overview` JSON endpoint** (meters with their latest reading in one call) instead of one `/readings/latest` call per meter. This avoids N+1 calls, but it adds API surface the issue does not ask for and puts reading-holder access somewhere new (see proposed-consumption-endpoint-in-reading-controller). Deferred until meter counts make N+1 a problem.

## Consequences

- Each new page adds one mapping and one file under `pages/`. Undoing this decision (for example by adopting a template engine) means moving those files and replacing the mappings.
- Unknown paths keep their 404 problem, and no existing test changes.
- The page depends on the public JSON shapes of `/meters` and `/readings/latest`. A breaking change there breaks the page, and no server test catches it. Only a browser test, or review, would.
- Values reach the DOM from the API, so the page must use `textContent` (meter ids are free text). Review has to check this, because no scenario runs the script.
