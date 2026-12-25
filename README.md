# KuroAIRanked

KuroAIRanked is a local StarCraft II ranked ladder. You play real games in your own StarCraft II client against bots whose speed, scouting, and decision timing are tuned to a chosen MMR. A private ladder of about 1,000 simulated opponents keeps moving while the app is open: placements, leagues, match history, cups, and a pro circuit.

The product name in the window is **Kuro's AI Ranked System**. The Python package is still `kuroladder`.

This repository is the application source. A Windows install also needs StarCraft II, the bundled Python runtime, and the map pool. Those runtime pieces are not stored here.

## Architecture

| Path | Role |
| --- | --- |
| `app/kuroladder/` | Ladder engine, SQLite save, local HTTP API on `127.0.0.1`, HTML spec UI, Qt window |
| `app/bot/kurobot.py` | Built-in opponent (`KuroBot`). One engine covers every league by interpolating MMR |
| `app/bot/match_runner.py` | Starts the two StarCraft II clients, runs the match, writes the result and replay |
| `app/kuroladder/packs.py` | Loads optional local bot packs into the bot/tier registry |
| `packs/` | Default pack directory. Empty except for the contract README |
| `server/` | Optional shared-ladder Cloudflare Worker and D1 database |
| `site/` | The website, https://kuroairanked.pages.dev. Plain HTML, CSS and JavaScript with no build step |
| `qa/` | Local end-to-end suite. Uses `qa/fake_runner.py` instead of StarCraft II |

On start, `python -m kuroladder` serves the engine API. The shipping Windows build opens the Qt window (`python -m kuroladder.qt`). `--no-window` keeps the API only.

The private ladder is the default. Bot-vs-bot games on that ladder are simulated from hidden skill, form, and habits. Your own games launch `match_runner.py`. The runner asks the pack registry for the opponent AI and falls back to `KuroBot`.

League lines are fixed MMR cuts in `app/kuroladder/core.py`. Grandmaster is the top 50 of the current ladder.

## Setup

Python 3.12 is enough for the engine and the unit tests. Bot tests also need the `burnysc2` package (`import sc2`). Qt tests need PySide6 and the usual Linux EGL/XCB libraries.

From the repository root:

```bash
python3 -m pip install pytest burnysc2 PySide6-Essentials==6.8.3
```

StarCraft II is required only to play a real match. The unit tests and the `--no-window` engine do not start the game.

### Run the engine

```bash
cd app
PYTHONPATH=. python3 -m kuroladder --no-window
```

The process writes the listen port to the save directory (`KL_DATA`, or `app/../data` on Linux) as `app.port`. Then:

```bash
curl -s http://127.0.0.1:PORT/api/ping
# {"ok": true, ...}

curl -s http://127.0.0.1:PORT/api/packs
```

On Windows, a full install starts with `KuroLadder.bat` (`runtime\pythonw.exe -m kuroladder.qt`). Use `KuroLadder (show errors).bat` when the window fails to open.

Useful environment variables:

| Variable | Meaning |
| --- | --- |
| `KL_DATA` | Save directory (ladder DB, logs, replays) |
| `KL_ROOT` | Folder that holds `maps/` and optional `dev.json` |
| `KL_PACKS` | Pack directory. Default: `<KL_ROOT or repo root>/packs` |
| `KL_RUNNER` | Alternate match runner. QA sets `qa/fake_runner.py` |
| `KL_ONLINE_URL` | Shared-ladder Worker URL |
| `KL_LICENSE_KEY` | Shared-ladder license key |

## Tests

These commands were run from the repository root on this checkout.

Bot unit tests (no StarCraft II process):

```bash
PYTHONPATH=app/bot python3 -m pytest -q app/bot/tests
```

Result: **473 passed**.

Ladder, pack-loader, and client unit tests:

```bash
PYTHONPATH=app python3 -m pytest -q app/kuroladder/tests
```

Result: **46 passed**. That count includes `app/kuroladder/tests/test_packs.py`.

Offline property and rules tests:

```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=app python3 -m pytest -q app/tests
```

Result: **34 passed, 3 skipped**. The skipped modules (`test_botdm_online`, `test_circuit_online`, `test_orgs_online`) run only when a local Worker is already listening on `8799` or `18801`.

Qt window tests:

```bash
QT_QPA_PLATFORM=offscreen PYTHONPATH=app python3 -m pytest -q app/kuroladder/qt/tests
```

Result: **54 passed**.

License client checks:

```bash
PYTHONPATH=app python3 app/kuroladder/tests/test_license.py
PYTHONPATH=app python3 app/kuroladder/tests/test_license_lockout_api.py
```

Both print `all checks passed`.

Shared-ladder Worker checks that do not need an older Worker snapshot:

```bash
node --no-warnings server/test/license.mjs
node --no-warnings server/test/clans.mjs
node --no-warnings server/test/rating-properties.mjs
```

`license.mjs` prints `license: all checks passed`.

Pack-loader contract tests alone:

```bash
PYTHONPATH=app python3 -m pytest -q app/kuroladder/tests/test_packs.py
```

Result: **11 passed**. They cover a missing packs directory, an empty directory, a valid pack loaded from a temp folder, engine startup, and rejection of bad JSON, wrong schema, missing entrypoints, duplicate ids, and path escape.

Website (needs Playwright and its Chromium):

```bash
python3 qa/t_site.py
```

Prints `site: all checks passed`. It checks the league numbers on the page against `core.py` and `kurobot.py`, every link and file, and the menu and rank picker at five screen widths.

There is no separate benchmark binary in this repository. Bot strength work lives in `app/bot/tests/` and `app/bot/tools/`.

## Open core and supporter packs (Ko-fi)

The private ladder, local runner, rating and match tracking, and `KuroBot` run with no pack installed and no pack license check. If `packs/` is missing or has no pack folders, startup is a no-op and the registry still contains `kurobot` plus the built-in league tiers.

Optional packs are ordinary folders. Drop a pack into `packs/`, or point `KL_PACKS` at another directory, then restart the app. The loader reads each subdirectory's `manifest.json`, imports the declared entrypoint, and registers the pack's bots, tiers, and matchups. Invalid packs are rejected with a recorded error and are not loaded. The contract is in [`packs/README.md`](packs/README.md).

`GET /api/packs` returns the live registry. An unranked queue may pass `opts.engine` set to a registered pack bot id. Ranked games stay on `KuroBot`.

Ko-fi page already used by the app: [https://ko-fi.com/xkuroge](https://ko-fi.com/xkuroge).

The shared ladder is a separate online mode. Player routes on that Worker still expect the existing Ko-fi monthly license. That check does not apply to the private ladder and is not used to unlock pack folders.

## Website

Edit the files in `site/`, then publish them with a Cloudflare login that owns the Pages project:

```bash
npx wrangler pages deploy site --project-name kuroairanked
```

The rank emblems are the app's own pictures (`app/kuroladder/qt/assets/ranks/`), made smaller. If they change there, run `python3 qa/t_site.py --emblems` to remake `site/img/ranks/`.

## What this repository does not contain

- StarCraft II itself
- The Windows embeddable Python runtime
- The `.SC2Map` pool (the engine falls back to `PersephoneLE`, `PylonLE`, and `TorchesLE` when `maps/` is empty)

Save data stays on the machine. On Windows the live folder is `%LOCALAPPDATA%\KuroAIRanked`.

KuroAIRanked is a fan project and is not affiliated with Blizzard Entertainment.
