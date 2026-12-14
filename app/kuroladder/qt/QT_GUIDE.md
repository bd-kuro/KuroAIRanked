# Building pages for the native app (Qt)

The app is becoming **Kuro's AI Ranked System**: a native Qt (PySide6) window. **No HTML, no browser, no web
views.** The old interface is `app/kuroladder/web/app.js` (+ `clans.js`, `style.css`): it is the **spec**. Every page,
control, sentence, number, colour and behaviour it has must exist in the Qt page. Port the logic faithfully; do not
invent features or drop any. Use the old wording exactly, except that the product name is `brand.NAME`
("Kuro's AI Ranked System") wherever the old text said "KuroLadder".

## How it fits together
- The engine (ladder, bots, games, updates) is unchanged: `python -m kuroladder --no-window` serves a JSON API on
  `127.0.0.1`. The window calls the same routes the old `app.js` called (`api("ladder?...")` → `self.fetch("ladder", {...})`,
  `api("queue", {...})` → `self.post("queue", {...})`). **Do not change the engine** (server.py, ladder code) unless a page
  truly cannot work otherwise; if so, keep it backward compatible and say so in your report.
- `qt/shell.py`: `MainWindow` (sidebar, page area, toasts, router), `Page` base class, `hooks`.
- `qt/widgets.py`: every building block (Panel, Banner, Button, Seg, tabs, Toggle, Tile/tiles, Table, Chip/race_chip/
  region_tag/badge/dot/count_tag, Bar, Pips, emblem, trophy, Face, LineChart/mmr_chart, Columns, FlowLayout/flow,
  hbox/vbox, label/h1/h2/h3/sub/empty, text helpers fmt_dur/fmt_num/ago/date_str/signed/pct/league_html/name_html).
  Add a widget there only if it is general; otherwise keep it in your page module.
- `qt/common.py`: mem() (page filters kept while the app is open), player_cell, streak_cell, pager, page_head.
- `qt/pages/<module>.py`: one module per page or small group, registered with `@page("route", ...)`. **Reference
  implementation: `qt/pages/ladder.py`.** Modules never import each other's pages (shared bits go in common.py, and only
  if two of your own pages need them; tell the PM if you add to common.py/widgets.py so merges stay clean).

## Rules
- Never block the window: all engine calls go through `self.fetch / self.post / self.fetch_many` (thread pool).
  Callbacks are dropped if the page was closed. Timers: `self.every(ms, fn)` (stopped when the page closes).
- Text from the engine is **plain text**. Use `label(text)` (PlainText). If you need rich text, escape every engine value
  with `W.esc()` (the helpers `league_html`, `name_html`, `color_span` already do). Never put engine text into rich text
  unescaped (the old QA fed names like `<img onerror=...>`).
- Dark UI only; colours from `theme.C`, league/race/medal colours from theme. Never a white or light background.
- No em dashes in UI text (QA checks). Use the en dash only where the old app did (records like 4–1).
- Keep the layout working at 1400x900, 1100x650 and 980x640 (the minimum window). Use `W.Columns` for side-by-side panels.
- Pages that are links in the old app (`onclick="go('profile/5')"`) are `self.go("profile/5")` here.
- `toast(...)` → `self.toast(...)`. `confirm(...)` → `QMessageBox.question` styled dark (helper: ask in widgets if added).
- Images the person uploads (profile pictures): `W.Face(person, size)` loads `avatar_url`. File pickers: `QFileDialog`.
- Copy to clipboard: `QApplication.clipboard().setText(...)`.
- Overlays in the old app (`#overlay` match flow, onboarding, recap/promotion/trophy popups): build them as frameless
  dark QDialogs or a widget over the page area, owned by the window.

## Running and checking your pages
1. Start an engine with data (owner mode: Dota on, dev tools on, a seeded Dota ladder, 4 SC2 games played, a cup):
   `cd /home/claude/kl/qa && python3 /home/claude/tools/ref_shots.py` (uses `qa/common.App`; it also screenshots the
   OLD pages into `/home/claude/ref/`). Copy that script and change OUT if you need your own engine; several engines
   can run at once (each gets its own port; see `<OUT>/app.json`). Kill it with the pid in app.json when done.
2. Reference screenshots of the old pages: `/home/claude/ref/<route>.png` (1400x900) and `/home/claude/ref/calls.json`
   (which API routes each old page called).
3. Screenshot your Qt pages: `python3 tools/qt_shots.py --url http://127.0.0.1:PORT --out /tmp/mine --errors route1 route2`.
   Look at every screenshot (Read the png) next to the old one. Also try 1100x650 (`--size 1100x650`).
4. Drive the controls: write a small offscreen script (or a pytest under `app/kuroladder/qt/tests/`) that opens your
   page, clicks its buttons (`btn.click()`), types in fields, and checks the engine got the call / the page changed.
   Run every button that does not leave the app or launch a game. Games: the QA fake runner stands in
   (`KL_RUNNER=qa/fake_runner.py`, see `qa/common.App.play_sc2`; Dota: `qa/common.play_dota`).
5. `python3 -m pytest app/kuroladder/qt/tests -q` must pass (add tests for your pages there; offscreen).

## Report
Commit on your branch (one commit per page or group, clear messages), push your branch, and write
`/home/claude/team/native/<your-lane>.md`: pages done, what was checked and how, anything you could not match and why,
any engine change, any widget added to widgets.py/common.py.
