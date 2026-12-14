#!/bin/sh
# Rebuilds app/kuroladder/dota/overlay/bots/kuro/builds_data.lua from public data. Needs python3 with lupa, and the
# network for the two fetch steps (OpenDota; they skip what is already downloaded).
#   KL_BUILDS_DATA  where the downloads and worked-out files go (default /home/claude/builds_data)
#   KL_CRAWL        the replay crawl by medal (players.jsonl with first purchase times), used by rank_stats.py
# Also needed in $KL_BUILDS_DATA/raw: OpenDota constants as const_items.json, const_heroes.json, const_ability_ids.json,
# const_hero_abilities.json (api.opendota.com/api/constants/<name>), and herodata/<npc_dota_hero_x>.json from
# www.dota2.com/datafeed/herodata?language=english&hero_id=N.
set -e
cd "$(dirname "$0")"
python3 fetch_od.py 7.42 1000        # professional matches of the current patch
python3 fetch_od.py 7.41 9200        # and of the one before, for heroes with few games
python3 fetch_pub.py 36              # public ranked matches per medal (skill order by rank)
python3 upstream_lists.py            # what Open Hyper AI itself buys (the late-game tail)
python3 rank_stats.py                # item habits by medal, from the replay crawl
python3 derive.py                    # builds per hero and role
python3 rank_curves.py               # the by-rank numbers
python3 gen_lua.py                   # the Lua data file
python3 ../../app/kuroladder/dota/tests/test_builds.py -v
python3 -m pytest -q ../../app/kuroladder/dota/tests/test_kl_builds_sane.py
