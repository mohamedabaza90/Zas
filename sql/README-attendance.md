# Attendance and work-day tracking

- `attend.html`: the page. Same accounts as Plan vs Actual.
- `sql/attendance.sql`: new tables and functions. Changes nothing that exists.
- `edge/att-track/index.ts`: receives points from the free Traccar Client app (Android and iPhone). Deploy as `att-track` with `verify_jwt = false`.

Turn on in this order: SQL, edge function, then merge this branch into `gh-pages`.

Read a day: `select priv.att_report('2026-12-27');` One session's route: `select priv.att_track(s) from pva_att s where id = 1;`

Points are stored only between check-in and check-out. A session with no check-out stops counting after 14 hours. `priv.backup()` does not include these tables.
