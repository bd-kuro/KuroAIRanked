---
name: verify-kuroairanked
description: Launch an isolated KuroAIRanked stack, doctor local and live read-only surfaces, drive mapped user flows, keep proof artifacts, and tear down only the PIDs this run started.
---

# Verify KuroAIRanked

Use this skill to prove KuroAIRanked user flows against the real app. Drive the local HTML window the engine serves, the local fake-D1 shared ladder, and read-only checks of `https://kuroairanked.pages.dev` and `https://kuroairanked.bd-enryu.workers.dev`.

Do not deploy. Do not write to the live Worker. Do not rotate or set production secrets. Do not point `KL_ONLINE_URL` at the live Worker during a verification run.

Feature map: [features/README.md](features/README.md).

Helper: `python3 .cursor/skills/verify-kuroairanked/helpers/verify.py`

Evidence root: `$VERIFY_EVIDENCE` if set, otherwise `/tmp/verify-kuroairanked`. Each launch writes a timestamped directory and records it in `/tmp/verify-kuroairanked/current` (or `$VERIFY_EVIDENCE/current`).

## Launch

From the repo root:

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py launch
```

The helper:

1. Picks a free `127.0.0.1` port and starts `node --no-warnings server/test/serve.mjs <port>` from the repo root. That process is the shared-ladder Worker on a fake D1. It grants the local test license `KURO-TEST-TEST-TEST-TEST`.
2. Starts the app with `python3 -m kuroladder --no-window` from `app/`, with an isolated save:
   - `PYTHONPATH=<repo>/app`
   - `KL_DATA=<evidence>/data`
   - `KL_ROOT=<evidence>/root`
   - `KL_ONLINE_URL=http://127.0.0.1:<service-port>`
   - `KL_LICENSE_KEY=KURO-TEST-TEST-TEST-TEST`
   - `KL_RUNNER=<repo>/qa/fake_runner.py`
   - `QA_OUTCOME=win`
   - `QA_GAME_S=0.4`
   - `KL_NO_DISCORD=1`
   - `KL_NO_WORLD=1`
   - `KL_UPDATE_API=http://127.0.0.1:9/version.json`
3. Waits until `<KL_DATA>/app.port` exists and `GET /api/ping` returns `{"ok": true}`.
4. Writes `run.json` with `service_pid`, `app_pid`, ports, and the evidence path.

The QA suite documents the same local service on port 8799 (`qa/README.md`, `qa/run_all.sh`). This skill uses a free port so a verification run does not collide with another local copy.

Windows players start the shipping app with `KuroLadder.bat` (`runtime\pythonw.exe -m kuroladder.qt`). This Linux checkout drives the engine HTTP API and the HTML spec in `app/kuroladder/web/`.

If Playwright is missing:

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
```

## Doctor

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py doctor
```

Local checks, all against the run in `current`:

- Recorded `service_pid` and `app_pid` are alive.
- `GET <service>/health` returns `ok: true`. `behind_minutes` should stay at 0 or 1 (`server/README.md`).
- `GET <service>/` returns `name` containing `shared ladder`.
- `GET <app>/api/ping` returns `ok: true`.
- `GET <app>/api/license` returns `ok: true` for the local test key.
- `GET <app>/api/state` returns a `player` object.
- `GET <app>/` contains `id="app"` and `id="nav"`.

Live read-only checks:

- `GET https://kuroairanked.bd-enryu.workers.dev/health` returns `ok: true` and `behind_minutes` <= 2.
- `GET https://kuroairanked.pages.dev` contains `KuroAIRanked` and `id="ranks"`.

Doctor writes `doctor.json` in the evidence directory. Exit code 0 means every check passed.

Stand-in caveats (local stack versus live production):

- Local Worker uses `server/test/serve.mjs` and a fake D1, not production `kuroladder-db`.
- `qa/fake_runner.py` stands in for StarCraft II.
- The git checkout has no `maps/*.SC2Map`. `core.scan_maps()` falls back to `PersephoneLE`, `PylonLE`, `TorchesLE`.
- Drive uses `--no-window` HTML. Shipping Windows uses the Qt window (`kuroladder.qt`).
- Pages source is `site/`. `python3 qa/t_site.py` checks the local copy; the live site changes only when it is deployed.
- Live Worker checks are GET-only.
- License uses the local test key, not a Ko-fi production license.

## Drive

Drive at least one mapped feature after doctor. Playwright Chromium is the harness.

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive play
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive ladder
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive clans
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive pages
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive worker
```

Local UI handles come from `app/kuroladder/web/app.js` and `clans.js`:

- Onboarding modal: `#oname`, `#orace button[data-v="zerg"]`, `#oregion button[data-v="NA"]`, `#ogo`
- Play: `#find`, overlay `#overlay.show`, stage text `Searching for an opponent`
- After a fake win the hash becomes `#/match/<id>` and the score screen contains `victory`
- Ladder: `#nav a[href="#/ladder"]`, heading `Ladder`, search `#q` (`placeholder="Search a name or clan"`)
- Clans: `#nav a[href="#/clans"]`, `#cstart`, `#cname`, `#ctag`, `#cmake`

Pages handles come from the live HTML: `#ranks`, `#filters button[data-league="grandmaster"]`, `nav.nav-links a[href="#discord"]`, `#discord`.

Worker handles are public GET routes from `server/src/index.js`: `/health`, `/ladder`, `/profile?id=6666`, `/clans`.

Each drive writes `drive-<feature>.json` and screenshots under `shots/`.

## Evidence

Proof lives under the run directory named in `current`, for example `/tmp/verify-kuroairanked/<run-id>/`.

Expected files after a full pass:

- `run.json` — PIDs, ports, URLs
- `doctor.json` — local and live checks plus caveats
- `drive-play.json` (or another mapped feature)
- `shots/play-onboarding.png`, `shots/play-play.png`, `shots/play-searching.png`, `shots/play-match.png` when `drive play` ran
- `service.log`, `app.log`
- `cleanup.json` after teardown

List them:

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py artifacts
```

Cleanup must leave this directory in place.

## Cleanup

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py cleanup
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py artifacts
```

Cleanup reads PIDs from `run.json` only:

1. `POST <app>/api/quit` with `{}`.
2. If that PID is still alive, `SIGTERM` then `SIGKILL` that PID.
3. `SIGTERM` then `SIGKILL` the recorded service PID.

Never kill by process name (`python`, `node`, `chrome`, `kuroladder`). Never delete the evidence directory. After cleanup, `artifacts` must still list `run.json`, `doctor.json`, drive output, and screenshots.

## Helpers

| Command | What it does |
| --- | --- |
| `verify.py launch` | Isolated service + app, writes `run.json` |
| `verify.py doctor` | Local health plus live GET checks, writes `doctor.json` |
| `verify.py drive <feature>` | Playwright or HTTP drive of one mapped feature |
| `verify.py cleanup` | Stop only this run's PIDs, keep evidence |
| `verify.py artifacts` | Print evidence file paths |

Repo harnesses this skill reuses, without replacing:

- `qa/common.py` `App` — same env isolation and `--no-window` start
- `qa/fake_runner.py` — SC2 stand-in
- `server/test/serve.mjs` — local Worker
- `qa/ui_sc2_flow.py` — Find match through the window with Playwright
