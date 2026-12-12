# QA suite

One command, from the repo root: `bash qa/run_all.sh` (about 75 minutes; `QA_QUICK=1 bash qa/run_all.sh` for a 20 minute pass).
It needs python3 with playwright's chromium, and node. It runs the shared-ladder service locally (port 8799) and
never talks to the live one. Logs land in `qa/out/`.

| file | what it does |
| --- | --- |
| `ui_robot.py` | Walks every page and presses every control in the four modes (owner with Dota, friend on the private ladder, friend registered on the shared ladder, a new copy in shared mode) at 1400x900, 1100x650 and 800x600. Reports console errors, unexpected failed /api calls, unhandled rejections, blank pages, "Something went wrong", controls off the side, em dashes, light backgrounds, HTML that got through a text field. Also: reload on every route, bad routes, rapid navigation, back/forward, double presses, awkward text in every field. |
| `ui_party.py` | The Dota party flow through the window: invite, Play page, lineup, party chat, remove, disband. |
| `ui_sc2_flow.py` | A whole StarCraft II game through the window (win, loss, tie, a game that never starts) on the private and the shared ladder. `fake_runner.py` stands in for the game. |
| `ui_clock.py` | The app closed over a month change and for 50 days, then opened: timings, new act, every page. |
| `t_party.py` | Dota parties end to end through the calls the pages make: friends, invites, parties of 2 to 5, results for everyone, long games, restarts, cups, team matches. |
| `t_friends_sc2.py` | Real friends on the shared ladder against the local service: codes, friend games reported by both apps, a result that waits while the service is down. |
| `t_api_fuzz.py` | Every GET and POST route with missing, wrong-typed and huge values in each mode: no 500s, no hangs, readable refusals. |
| `t_soak_dota.py`, `t_soak_sc2.py`, `soak_server.mjs` | 75 to 80 simulated days across a soft act change and a new episode, with invariants checked every day; long absences; a clock set back. |
| `t_double_start.py` | The app opened three times in a row while the first copy is still starting: one copy on the save, not three. |
| `t_server_unit.py` | Request cleaning helpers; one Dota ladder however many pages ask at once. |
| `common.py`, `seed_dota.py`, `fake_runner.py` | Helpers: start the app in any mode, fake a Dota install and a finished Dota game, a stand-in for the StarCraft II match runner. |
