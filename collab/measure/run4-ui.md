### Problem and user

An operator has no screen: to see which meters exist and what each one last reported they have to call the API by hand. They need one page that shows this.

### Acceptance criteria

AC-1: `GET /overview.html` returns 200 with content type `text/html`.
AC-2: the page contains a table with `id="meters"` and the column headers `Meter`, `Type`, `Unit`, `Last reading` and `kWh`, in that order.
AC-3: the page loads nothing from another host: every script, style and image is part of the page or served by this service.
AC-4: the page gets its data from `GET /meters` and `GET /readings/latest`.

### Out of scope

Editing data, sign-in, charts, automatic refresh, other pages.

### Design link (tokens, reference images, mockups)

`docs/design/inputs/meter-overview.png`. Read that picture first: the page follows its layout, texts and colours.
