# QA suite

One command, from the repo root: `bash qa/run_all.sh` (about 75 minutes; `QA_QUICK=1 bash qa/run_all.sh` for a 20 minute pass).
It needs python3 with playwright's chromium and PySide6, and node. It runs the shared-ladder service locally (port 8799) and
never talks to the live one. Logs land in `qa/out/`.

| file | what it does |
| --- | --- |
| `ui_robot.py` | Walks every page and presses every control in the four modes (owner, friend on the private ladder, friend registered on the shared ladder, a new copy in shared mode) at 1400x900, 1100x650 and 800x600. Reports console errors, unexpected failed /api calls, unhandled rejections, blank pages, "Something went wrong", controls off the side, em dashes, light backgrounds, HTML that got through a text field. Also: reload on every route, bad routes, rapid navigation, back/forward, double presses, awkward text in every field. |
| `qt_robot.py` | The same idea for the Qt window players actually get: opens every page and presses every button in it, offscreen. Reports exceptions, engine errors and "Something went wrong" pages. |
| `ui_sc2_flow.py` | A whole StarCraft II game through the window (win, loss, tie, a game that never starts) on the private and the shared ladder. `fake_runner.py` stands in for the game. |
| `ui_clock.py` | The app closed over a month change and for 50 days, then opened: timings, new act, every page. |
| `t_friends_sc2.py` | Real friends on the shared ladder against the local service: codes, friend games reported by both apps, a result that waits while the service is down. |
| `t_api_fuzz.py` | Every GET and POST route with missing, wrong-typed and huge values in each mode: no 500s, no hangs, readable refusals. |
| `t_soak_sc2.py`, `soak_server.mjs` | 75 to 80 simulated days across a soft act change and a new episode, with invariants checked every day; long absences; a clock set back. |
| `t_update.py` | The update players are about to get: a 2.0.1.4 copy finds it, installs it, restarts, and the player's old shared ladder account goes on once a license is active. |
| `t_double_start.py` | The app opened three times in a row while the first copy is still starting: one copy on the save, not three. |
| `t_server_unit.py` | Request cleaning helpers; one chat store however many pages ask at once. |
| `common.py`, `fake_runner.py` | Helpers: start the app in any mode, a stand-in for the StarCraft II match runner. |
