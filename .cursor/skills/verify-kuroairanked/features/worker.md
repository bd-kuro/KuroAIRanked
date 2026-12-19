# Shared ladder Worker

## Sub-features

- `GET /` → `{"name":"Kuro's AI Ranked System shared ladder","version":1}`.
- `GET /health` → `ok`, `behind_minutes`, `season`, `online`, `in_game`, `usage`.
- `GET /ladder` → `{at, total, rows}` with rows `[id, name, clan, country, race, mmr, s_wins, s_losses, streak, region]`.
- `GET /profile?id=6666` → `who.name` `Lucifer Morningstar`.
- `GET /clans` → `{at, limits, clans, humans}`.
- Other public reads named in `server/README.md`: `/roster`, `/world`, `/scene`, `/clan`.

## How to get to it (user POV)

The desktop app talks to this service when the shared ladder is on. The marketing site links Open Ladder to the Worker origin. Operators check `GET /health` and expect `behind_minutes` at 0 or 1.

## Driving it with HTTP

Read-only against production, or against the local `serve.mjs` URL from `run.json`:

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive worker
```

The helper GETs live `/health`, `/ladder`, `/profile?id=6666`, and `/clans`, writes JSON snippets into the evidence directory, and asserts Lucifer Morningstar on id 6666.

Local equivalent after launch: `GET <service_url>/health` and `GET <service_url>/ladder`. Local `/ladder` `total` is the seeded fake-D1 roster, not the live 3000-row world.

## Gotchas

- Player routes (`/register`, `/ping`, `/queue`, `/result`, …) need license headers `x-kuro-license`, `x-kuro-device`, `x-kuro-session`. Do not exercise those against production from this skill.
- Admin routes need `x-admin-key`. Do not call them on the live Worker.
- `HEAD /` on the live Worker returned 405; use GET.
- Local `serve.mjs` prints `test license KURO-TEST-TEST-TEST-TEST` and listens on the port given as argv.
- Production D1 is `kuroladder-db`. Local verification must keep `KL_ONLINE_URL` on `127.0.0.1`.
