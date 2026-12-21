# Local bot packs

Optional supporter and custom packs live in this folder. The core ladder does not
need any pack: if `packs/` is missing or contains no pack folders, KuroAIRanked
starts with KuroBot and the built-in league tiers.

Set `KL_PACKS` to load packs from another directory.

Each pack is a subdirectory with a `manifest.json` file. Loose files in `packs/`
(including this README) are ignored. Hidden folders are ignored.

## Manifest contract (`schema`: 1)

```json
{
  "schema": 1,
  "id": "supporter-pro",
  "name": "Supporter early-access bots",
  "version": "1.0.0",
  "bots": [
    {
      "id": "early-gm",
      "name": "Early GM",
      "entrypoint": "bot.py:create_bot",
      "races": ["terran", "zerg", "protoss", "random"]
    }
  ],
  "tiers": [
    {
      "id": "early-gm-tier",
      "name": "Early-access GM",
      "bot_id": "early-gm",
      "mmr_min": 5000,
      "mmr_max": 6500
    }
  ],
  "matchups": [
    {
      "id": "tvz-pressure",
      "name": "TvZ pressure",
      "human_race": "terran",
      "bot_race": "zerg",
      "bot_id": "early-gm"
    }
  ]
}
```

Rules:

- `id` values are lowercase slugs: `^[a-z][a-z0-9_-]{0,63}$`.
- A pack must declare at least one bot, tier, or matchup.
- `entrypoint` is `relative/path.py:callable`. The path must stay inside the pack
  folder. The callable is invoked as `create_bot(mmr, profile)` and must return
  the StarCraft II bot AI used for that match.
- `bot_id` on a tier or matchup must name a core bot (`kurobot`) or a bot from
  the same pack.
- Duplicate pack, bot, tier, or matchup ids are rejected.
- Invalid JSON, the wrong schema number, missing files, and wrong types are
  rejected. Broken packs are not loaded.

There is no license check on pack folders. Drop a valid pack in and restart the
app (or set `KL_PACKS`) to register it.
