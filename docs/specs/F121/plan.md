# F121 plan: meter overview page

Spec: [spec.md](spec.md). One work item (WI-1). All four ACs check one static response, so splitting them would give PRs that cannot each stand alone.

## Modules that change

- `com.example.meter`: new `OverviewController` (one `GET /overview.html` mapping that returns the classpath page as `text/html;charset=UTF-8`).
- `app/src/main/resources/pages/overview.html`: new static page with inline CSS and JS.
- `README.md`: one row for `GET /overview.html` in the HTTP API section (do not reword the existing rows; `ReadmeHttpApiSectionTest` matches them).
- New test `app/src/test/java/com/example/meter/OverviewPageTest.java`.

Unchanged: `MeterController`, `ReadingController`, `MeterService`, `MeterProblemHandler`, `application.properties` (`spring.web.resources.add-mappings=false` stays), `app/pom.xml`.

## Steps (WI-1)

1. Write `pages/overview.html` following the skeleton and tokens in the spec: static `<thead>` (AC-F121-2), no `src`/`href` (AC-F121-3), script constants `'./meters'` and `'./readings/latest?meterId='` (AC-F121-4). Implement behaviour items 1 to 8: load and Refresh, one row per meter, the "No readings yet" badge on a 404, the summary line, the empty and error states, and `textContent` only.
2. Add `OverviewController` with the mapping and media type from the spec (AC-F121-1).
3. Add `OverviewPageTest` (`@SpringBootTest` + `MockMvc`, or `@WebMvcTest(OverviewController.class)`). It covers: 200 + `text/html` (AC-F121-1); `id="meters"` and the five `<th>` texts in order (AC-F121-2); a regex over `(src|href)="..."` asserting none is absolute, protocol-relative or root-relative (AC-F121-3); the body contains `/meters` and `/readings/latest` (AC-F121-4); and `POST /overview.html` still gives 405 (regression).
4. Add the README row.
5. `mvn -B -f app/pom.xml verify`.

## Risks

- **Static resources stay off.** If someone "fixes" this by putting the file in `static/` and removing `spring.web.resources.add-mappings=false`, every unknown path changes from a 404 problem to Spring's resource handling, and existing 404/405 tests break. The controller approach avoids that (ADR proposal).
- **Content negotiation.** `produces = text/html` plus a request `Accept: application/json` gives 406. AC-F121-1 uses a plain request, so this is fine, but do not drop `produces` either, or the `Content-Type` may depend on the converter.
- **XSS.** Meter ids are free text. Rendering with `innerHTML` would run injected markup. Review must check `textContent` (behaviour item 8).
- **N+1 calls.** One `/readings/latest` call per meter. That is fine for the POC's meter counts. A combined endpoint is out of scope.
- **Hidden-scenario shape for AC-F121-3.** If the scenario needs at least one `src`/`href` to exist, a page with none fails it (spec Open question 1). Settle this at the spec PR.
- **Precision.** `kwh` is parsed as a JS number, so display-only precision loss can happen above about 15 significant digits (spec Open question 2).
