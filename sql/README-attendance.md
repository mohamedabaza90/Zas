# Attendance and work-day tracking

- `attend.html`: the page. Same accounts as Plan vs Actual. A person signs in, presses check-in, and later check-out.
- `sql/attendance.sql`, `sql/attendance-simple.sql`, `sql/attendance-worker.sql`, `sql/attendance-driver.sql`, then `sql/attendance-driver-always.sql`, `sql/attendance-linked.sql`: tables and functions. They change nothing that existed before them.
- `edge/att-track/index.ts`: receives points from the free Traccar Client app (Android and iPhone). Deploy as `att-track` with `verify_jwt = false`.

Reports: `select priv.att_report('2026-12-27');` for a day, `select priv.att_week('2026-12-27');` for the Friday to Thursday week around a day. One session's route: `select priv.att_track(s) from pva_att s where id = 1;`

Management names a new place once, from the first check-in there; every check-in within its radius is then recognised, past ones included. Working hours follow the person's role (`priv.shift`): site, technical office and PM 08:00 to 16:00, everyone else 10:00 to 18:00.

A person sees their place and hours. Only management sees routes and stops.

Points are stored only between check-in and check-out. A driver has no buttons: points are stored inside the window they agreed to (`pva_att_free`, all day, every day), they can stop it from the page, and a phone alert goes out between 9 am and 9 pm after an hour with no signal. Changing the window needs their agreement again. A session with no check-out after 14 hours has no hours until management fills in the time. `priv.backup()` does not include these tables.
