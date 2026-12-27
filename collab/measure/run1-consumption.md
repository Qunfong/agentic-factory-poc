### Problem and user

An energy analyst can list raw readings, but has to add them up by hand to see how much a meter used per day. They need the consumption of one meter per day. Each reading's `kwh` is the amount used in that interval, not a running meter total.

### Acceptance criteria

AC-1: `GET /meters/{id}/consumption?from=<date>&to=<date>` with dates as `YYYY-MM-DD` returns 200 and a JSON array with one `{"date", "kwh"}` entry for every date from `from` to `to`, both included, in ascending order, where `kwh` is the sum of that meter's readings of that date.
AC-2: a date is a UTC date, so a reading at `23:59:59Z` counts for that date and a reading at `00:00:00Z` counts for the next date.
AC-3: a date without readings is listed with `kwh` 0.
AC-4: readings of other meters are not counted.
AC-5: for a meter id that is not registered it returns 404 as `application/problem+json` with `type` `/problems/meter-not-found`.
AC-6: a missing or malformed `from` or `to` returns 400 as `application/problem+json`.
AC-7: `from` after `to` returns 400 as `application/problem+json`.
AC-8: a range of 31 dates returns 200 and a range of 32 dates returns 400.

### Out of scope

Other bucket sizes, several meters at once, time zones other than UTC.
