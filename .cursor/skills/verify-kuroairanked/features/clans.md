# Clans

## Sub-features

- Nav link `#nav a[href="#/clans"]` opens `#/clans`.
- Heading `Clans`, search `#cq` with placeholder `Search a clan, tag or owner`.
- Empty roster panel button `#cstart` labelled `Start a clan`.
- Create form `#cname`, `#ctag`, `#cabout`, submit `#cmake` labelled `Start it`.
- After create, hash `#/clan/<id>` and roster actions from `clans.js`.
- Engine: `GET /api/sc2_clans` and `POST /api/sc2_clans` with `what: "create"`.

## How to get to it (user POV)

Open Clans in the StarCraft II section of the rail. If you have no clan, press Start a clan, type a name and tag, then Start it. Open a clan row to see the roster, ask to join, or invite.

## Driving it with Playwright

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive clans
```

The helper onboards, opens `#/clans`, asserts the clan table, clicks `#cstart`, fills `#cname` with `Night Shift` and `#ctag` with `NS`, and clicks `#cmake`. Screenshots: `shots/clans-page.png`, `shots/clans-form.png`, `shots/clans-after-create.png`.

## Gotchas

- Private-ladder clans live in the local save. Shared-ladder clans come from the Worker (`v.mode === "shared"`).
- Tag length is enforced by the engine (`limits.tag_min` to `limits.tag_max`). `NS` is inside that range.
- `#cq` filters on `change`.
- A player already in a clan sees `Open the roster` instead of `#cstart`. Use a fresh `KL_DATA` from `launch`.
- `GET /api/sc2_clans` lists clans. `POST /api/sc2_clans` is what `clans.js` sends for `what: "create"`. This checkout's `api_post` in `app/kuroladder/server.py` has no `sc2_clans` branch, so Start it toasts `Unknown request.` The drive records that toast.
