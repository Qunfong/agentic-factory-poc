### Problem and user

An operator registers meters one by one and can only look up a meter whose id they already know. They need to see which meters are registered.

### Acceptance criteria

AC-1: `GET /meters` returns 200 with one entry per registered meter, each with `id`, `type` and `unit`, the same shape as `GET /meters/{id}`.
AC-2: the entries are ordered by `id`, ascending.
AC-3: with no registered meters, `GET /meters` returns 200 with an empty list.

### Out of scope

Paging, filtering, changing or deleting meters. No change to existing endpoints.
