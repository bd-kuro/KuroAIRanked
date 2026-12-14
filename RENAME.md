# KuroLadder → Kuro's AI Ranked System: the rename

## Done in the code (branch `native`)
- One place for the name: `app/kuroladder/brand.py` (NAME, SHORT, LOGO, APP_ID `Kuro.AIRanked`, SLUG `KuroAIRanked`).
- Window, sidebar logo, installer, shortcuts, taskbar identity, Discord presence text, Discord webhook name,
  the "linked to this channel" message, the Learn text, the service's bot-chat prompts and its `/` answer.
- Save folder: `%LOCALAPPDATA%\KuroLadder` is moved once to `%LOCALAPPDATA%\KuroAIRanked` on the first start
  (`core.migrate_data_dir`: one rename; if Windows holds a file in it, the old folder is used and the move is tried
  next start). A `moved_from.txt` is left inside.
- Kept on purpose (nobody sees them, and changing them breaks existing copies): the Python package name
  `kuroladder`, the `KuroLadder/<version>` User-Agent (the service decides what to send by it, `worldFor`), Lua
  comments in the Dota bot script.

## Done on 14 Dec 2026 (Will's OK)
- **Worker**: D1 pinned in wrangler.jsonc (`kuroladder-db`, id 2cb810b1-f733-4b94-95a1-9ad140e40057), then renamed in the
  dashboard to `kuroairanked` and `"name"` changed to match. Same database, all data kept.
  New address: https://kuroairanked.bd-enryu.workers.dev
- **Old address** https://kuroladder.bd-enryu.workers.dev is a small dashboard-only Worker named `kuroladder` with a
  **service binding** `LADDER` → `kuroairanked` and this code:
  `export default { async fetch(request, env) { return env.LADDER.fetch(request); } };`
  (a plain fetch() to the other workers.dev address does not work between Workers of one account). Keep it until no
  copy older than 2.0.1 is in use.
- **GitHub**: repo renamed to `bd-kuro/KuroAIRanked` (GitHub redirects KuroLadder and the briefly used
  Kuro-s-AI-Ranked-System). 2.0.1 uses the new name for updates and Discord art.
- **Still Will's**: rename the Discord application (Developer Portal → General Information → Name). No code change.

## How it was planned (kept for reference)
Order matters: old copies must keep finding updates until they have the new app.

1. **GitHub repo** `bd-kuro/KuroLadder` → `bd-kuro/KuroAIRanked` (Will: repo Settings → General → Repository name).
   GitHub redirects the old name for git, the web and raw files, so old copies still find `version.json` and the
   update zip. Then change `REPO` in `app/kuroladder/update.py` and `ART` in `discord.py` to the new name.
2. **Cloudflare Worker**: do NOT change `"name"` in `server/wrangler.jsonc` on its own. The D1 binding has no
   database id, so a new Worker name makes Cloudflare create a new, EMPTY database: the shared ladder would be
   wiped. Safe way:
   a. Cloudflare dashboard → D1 → note the database's name and id (the one bound to `kuroladder`).
   b. Put `"database_name"` and `"database_id"` of that database into the `d1_databases` entry in wrangler.jsonc.
   c. Dashboard → Workers → `kuroladder` → Settings → rename to `kuroairanked` (keeps bindings, secrets, crons).
      The new address is `https://kuroairanked.bd-enryu.workers.dev`.
   d. Change `"name"` in wrangler.jsonc to `kuroairanked` (matches the renamed Worker) and push.
   e. Old copies still call `kuroladder.bd-enryu.workers.dev`. Keep that address answering until everyone has
      updated: a tiny Worker named `kuroladder` with no database that forwards every request to the new address
      (`fetch(new Request("https://kuroairanked.bd-enryu.workers.dev" + url.pathname + url.search, request))`).
   f. Change `SERVICE` in `app/kuroladder/online.py` to the new address in the same release.
3. **Discord**: the presence says "Playing <application name>": rename the Discord application in the Discord
   Developer Portal (same client id, nothing to change in the code). The webhook name is already new.
4. **Installer**: new AppId (old zip copies were never "installed", nothing to uninstall). Will's `dev.json` and
   `my_links.json` must be copied next to the new install's `app` folder (`%LOCALAPPDATA%\Programs\KuroAIRanked`)
   or Dota mode and the dev tools stay hidden.
