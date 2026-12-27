### Problem and user

A meter gateway resends a reading when it gets no answer. Today every resend is stored again, so counts and sums are too high. The gateway operator needs resending to be safe.

### Acceptance criteria

AC-1: `POST /readings` with a `meterId` and `takenAt` not stored before returns 201.
AC-2: posting the same `meterId`, `takenAt` and a numerically equal `kwh` again (`12.5` and `12.50` are equal) returns 200 with the stored reading and stores nothing.
AC-3: posting the same `meterId` and `takenAt` with a different `kwh` returns 409 as `application/problem+json` with `type` `/problems/reading-conflict` and keeps the stored reading.
AC-4: the same `takenAt` for a different meter returns 201.
AC-5: `2026-01-01T00:00:00Z` and `2026-01-01T00:00:00.000Z` are the same `takenAt`.
AC-6: of 20 identical requests sent at the same time, exactly one returns 201, the others return 200, and one reading is stored.
AC-7: after `DELETE /readings?meterId=<id>`, the same reading can be posted again and returns 201.

### Out of scope

Cleaning up duplicates that are already stored, updating a stored reading.
