# F121: Meter overview page (`GET /overview.html`)

Source: feature issue #121. Design input: [`docs/design/inputs/meter-overview.png`](../../design/inputs/meter-overview.png).

## Problem

An operator has no screen. To see which meters exist and what each one last reported, they call the API by hand. They need one read-only page that lists every meter with its type, unit and latest reading.

## Grounding

- Capabilities touched: meters and readings, package `com.example.meter`. No new package. The page itself is greenfield: the service serves no HTML today.
  - `MeterController`: `GET /meters` returns `List<MeterResponse(String id, MeterType type, String unit)>`, ordered by id ascending (`MeterService.findAll`). `type` is the wire value (`electricity`, `solar`, `ev_charger`, `gas`, `battery`, `transformer`), and `unit` is fixed per type (`kWh`, `m3` or `kW`).
  - `ReadingController`: `GET /readings/latest?meterId=` returns `Reading(String meterId, Instant takenAt, BigDecimal kwh)`. `takenAt` goes on the wire as an ISO-8601 UTC string. It returns 404 `/problems/meter-not-found` for an unregistered meter and 404 `/problems/reading-not-found` when the meter has no reading.
  - `application.properties` sets `spring.web.resources.add-mappings=false`: Spring serves no static resources, so an unknown path raises `NoHandlerFoundException` and gets a 404 problem from `MeterProblemHandler` for every method. Dropping a file into `static/` would therefore **not** serve it.
- ADRs read: 0001; [proposed-problem-global-errors](../../adr/proposed-problem-global-errors.md) (404/405 shapes, unchanged here).
- Real choice: how the page is served, and where its data is assembled (in the browser or on the server). See [proposed-overview-page-static-html-via-controller](../../adr/proposed-overview-page-static-html-via-controller.md).
- No `app/pom.xml` change (no template engine), no migration, no red-tier path, no edit to an existing test. The page calls only existing endpoints. No new JSON endpoint.

## Data shape

The page is one static HTML document, served unchanged. It holds its CSS and JavaScript inline, so it has no `src` or `href` attribute that points anywhere. The table rows are filled in the browser from the two existing endpoints. The server renders no meter data into the HTML.

```java
package com.example.meter;

/** Serves the operator's read-only meter overview page; the page loads its data from /meters and /readings/latest. */
@RestController
public class OverviewController {

    // the file lives outside static/: resource mappings are off (application.properties) and stay off
    static final String PAGE = "pages/overview.html";   // classpath: app/src/main/resources/pages/overview.html
    static final MediaType TEXT_HTML_UTF8 = new MediaType("text", "html", StandardCharsets.UTF_8);

    @GetMapping(value = "/overview.html", produces = MediaType.TEXT_HTML_VALUE)
    public ResponseEntity<Resource> overview() {
        // not implemented: ResponseEntity.ok().contentType(TEXT_HTML_UTF8).body(new ClassPathResource(PAGE))
    }
}
```

The document skeleton is binding where an AC names it (marked `AC`). The rest follows the design picture:

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Meter overview</title>
  <style>/* inline, tokens below */</style>
</head>
<body>
  <header><h1>Meter overview</h1><button type="button" id="refresh">Refresh</button></header>
  <main>
    <p id="summary"></p>                                   <!-- "4 meters, 1 without readings" -->
    <table id="meters">                                    <!-- AC: id="meters" -->
      <thead><tr>
        <th>Meter</th><th>Type</th><th>Unit</th><th>Last reading</th><th>kWh</th>   <!-- AC: these texts, this order -->
      </tr></thead>
      <tbody></tbody>
    </table>
    <section id="empty" hidden><h2>No meters</h2><p>No meters registered yet.</p></section>
    <section id="error" hidden><h2>The service does not answer</h2><p>Could not load the meters. Press Refresh.</p></section>
  </main>
  <script>
    const METERS = './meters';                   // AC: text contains "/meters"
    const LATEST = './readings/latest?meterId='; // AC: text contains "/readings/latest"
    // not implemented: load(), render(), formatting helpers (behaviour below)
  </script>
</body>
</html>
```

Design tokens, read off the picture (approximate; the builder may round them):

| Token | Value | Used for |
| --- | --- | --- |
| header background | `#124E5E` (dark teal) | top bar; header text white, bold |
| page background | `#F3F4F6` | body |
| card | `#FFFFFF`, border `#E5E7EB`, radius 8px | table container, empty-state box |
| muted text | `#6B7280` | summary line, `<th>` texts, empty-state body |
| zebra row | `#F9FAFB` | every second body row |
| Refresh button | white background, teal (`#124E5E`) bold text, radius 6px | header, right-aligned |
| "No readings yet" badge | background `#FEF3C7`, text `#92400E`, bold, pill | Last reading cell |
| error box | background `#FEF2F2`, border `#F87171`, text `#991B1B` | error state |
| font | system sans-serif stack | everything |

## Interfaces

| Method and path | Status | Content type | Body |
| --- | --- | --- | --- |
| `GET /overview.html` | 200 | `text/html;charset=UTF-8` | the static page above |
| `HEAD /overview.html` | 200 | `text/html;charset=UTF-8` | none (Spring's built-in HEAD for a GET mapping) |
| other methods on `/overview.html` | 405 | `application/problem+json` | the existing default 405 problem from `MeterProblemHandler` (no new code) |

Browser behaviour (not covered by an AC; it implements the design and is checked in review, not by a scenario):

1. On load and on every press of **Refresh**, the script calls `GET ./meters`. Then, for every meter, it calls `GET ./readings/latest?meterId=<encodeURIComponent(id)>` (the calls may run in parallel). There is no automatic refresh.
2. One body row per meter, in the order `/meters` returns them (id ascending). The cells are: id (bold), `type` wire value, `unit`, last reading, kWh (right-aligned).
3. Last reading: `takenAt` shown as `yyyy-MM-dd HH:mm UTC`, taken from the ISO string (seconds dropped, no conversion to the browser's time zone). kWh: the reading's `kwh` with two decimals (`12.5` -> `12.50`, as in the picture). See Open question 2.
4. A 404 from `/readings/latest` means "no reading". The last-reading cell then shows the badge **No readings yet**, and the kWh cell stays empty.
5. Summary line: `<n> meters, <m> without readings`. Singular and zero forms: see Open question 3.
6. `/meters` returns an empty list: the table is hidden, and the **No meters** box is shown.
7. `/meters` fails (network error or status >= 400), or a `/readings/latest` call fails with anything other than 404: the table is hidden, and the **The service does not answer** box is shown. Refresh tries again.
8. Every value from the API is written with `textContent`, never with `innerHTML`, because meter ids are free text from `POST /meters`.

The "Other states" heading in the picture labels the two alternative states (items 6 and 7). It is not a section the live page renders next to the table.

## Behaviour per acceptance criterion

### AC-F121-1: the page answers 200 as HTML
`GET /overview.html` with no special headers (a plain request, any or no `Accept`) returns status 200. The `Content-Type` media type is `text/html` (with `charset=UTF-8`). It needs no authentication and no prior data.

### AC-F121-2: the table and its header cells are in the raw response
The response body, read as text without running scripts, contains the attribute `id="meters"` (on the `<table>`) and a `<th>` for each of `Meter`, `Type`, `Unit`, `Last reading`, `kWh`, in that order in the text. The `<thead>` is static markup. The script does not create it. Each `<th>` holds exactly its text, with no extra markup inside.

### AC-F121-3: every `src` and `href` is relative
Every `src="..."` and `href="..."` value in the response text is a relative reference: no scheme (`http:`, `https:`, `data:`, `javascript:` and so on), no leading `//`, and no leading `/`. The page as specified inlines its CSS and JavaScript and contains no `src` or `href` attribute at all. If the builder adds one (for example a favicon), it must use the `./name` form and be served by this app. No CDN, web font or external image. The `./` prefixes in the script's fetch addresses follow the same rule, so the page also works behind a path prefix. See Open question 1.

### AC-F121-4: the page names its data sources
The response text contains the literal strings `/meters` and `/readings/latest`. They come from the inline script's endpoint constants (`'./meters'`, `'./readings/latest?meterId='`), which are the addresses it actually calls (behaviour item 1).

## Out of scope

Editing data, sign-in, charts, automatic refresh and other pages (from the issue). Also out of scope: a new JSON endpoint (such as a combined "meters with latest reading" endpoint), server-side rendering or a template engine, turning static resource mappings back on, paging the meter list, and localisation.

## Open questions

1. **What counts as "relative" in AC-F121-3?** Is a root-relative path such as `/style.css` acceptable, or only a path without a leading `/`? The spec takes the strict reading (no scheme, no `//`, no leading `/`). It meets that reading by having no `src`/`href` at all and by using `./` in the script. If the hidden scenario needs at least one `src` or `href` to exist, say so, and the builder will add `./`-form ones.
2. **kWh display rule.** The picture shows two decimals (`12.50`, `3.75`). The issue gives no rule for a reading with more decimals (`0.125`): round half-up, round half-even, or show it in full? The spec uses two decimals from the picture and leaves rounding to the tech lead. `kwh` reaches the browser as a JSON number. A value with more than about 15 significant digits loses precision in JavaScript. That is accepted for a display-only page unless you say otherwise.
3. **Summary line wording for 1 and 0.** "1 meters, 0 without readings" or "1 meter, all with readings"? The picture shows only the plural case. When no meter is registered, the summary line is hidden (the No meters box says it).
4. **Non-kWh meters.** A `gas` meter has unit `m3` and a `transformer` has unit `kW`, but every reading's value is `kwh` and the column is headed `kWh` (fixed by AC-F121-2). The page shows the value as stored, with no unit conversion. Is that what the operator expects?
5. **Row order.** The picture lists meters in a different order from `/meters` (id ascending). The spec keeps the API order and reads the picture's order as illustrative.
