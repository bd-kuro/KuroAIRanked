# Play

## Sub-features

- First-run onboarding modal (`#modal.show`) with name `#oname`, race `#orace`, server `#oregion`, submit `#ogo` labelled `Start` on the private ladder.
- Play page `#/play` with race segment `#races`, mode segment `#modes`, and `#find` labelled `Find match`.
- Match overlay `#overlay.show` with stage `Searching for an opponent` and `#cancel`.
- Fake-runner win lands on `#/match/<id>` with `victory` on the score screen.
- `GET /api/state` records `player.s_wins` and `player.placements_left`.

## How to get to it (user POV)

Open the app. If the save is new, the welcome modal asks for a name, race, and server. Press Start. The Play page shows rank, last games, and Find match. Press Find match, wait through search and the versus card, then read the score screen.

## Driving it with Playwright

After `launch` and `doctor`:

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive play
```

The helper opens the app URL from `run.json`, fills `#oname` with `Verifier`, clicks `#orace button[data-v="zerg"]`, clicks `#oregion button[data-v="NA"]`, clicks `#ogo`, waits for `#find`, clicks `#find`, waits for `#overlay.show`, then waits until `location.hash` starts with `#/match/`. It asserts `victory` and `s_wins == 1`. Screenshots: `shots/play-onboarding.png`, `shots/play-play.png`, `shots/play-searching.png`, `shots/play-match.png`.

The same flow through the engine API, used by `qa/common.py` `App.play_sc2`: `POST /api/onboard`, `POST /api/queue` `{"mode":"ranked"}`, `POST /api/launch`, poll `GET /api/current` until `phase` is `review` or `done`.

## Gotchas

- Without `KL_LICENSE_KEY` and a reachable license server the window shows `Subscription required` with `#lockey` and `#locact`. Local runs must use the key granted by `serve.mjs`.
- Search lasts several seconds (`search_s` on the current match). Wait for the hash change; do not treat a still-visible overlay as a failure.
- `KL_RUNNER` must point at `qa/fake_runner.py`. A real StarCraft II install is not present in this checkout.
- Ranked placement games do not put the player on the ranked ladder until five placements (`placements_left`).
- `#find` is missing while a match overlay is open or before onboarding finishes.
