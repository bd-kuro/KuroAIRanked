# bench: what real players do, by rank band and position

- `benchmarks.json` holds real numbers per band (Herald to Immortal, tier-2 pro, tier-1 pro) and per position (1-5). Bots are graded against it.
- `hero_order.json` ranks every hero by ranked pick count. Hero modules are written in this order.
- `../tools/grade_replay.py` grades each bot in a replay against its band: `python3 grade_replay.py X.dem --general general.lua` or `--rating 2700` (add `--brief` for flagged metrics only).

## Layout of benchmarks.json

`bands.<band>.by_pos.<1..5>.<metric>` holds `{n, p10, p25, med, p75, p90, mean}`. Items are under `items.<short name>` and add `bought_pct` and `of`. Timings count only the players who bought the item. `bought_pct` is the share of players in games of 25+ minutes who bought it. `game_length.<band>` gives the length distribution. Bands `pro_t1_replay` and `pro_t2_replay` are a cross-check only (see below).

| metric | meaning |
|---|---|
| `lh5..lh30`, `dn5..`, `nw5..`, `xp5..`, `earned5..` | last hits, denies, net worth, XP and total gold earned at that minute. Only games still running then count. |
| `kills_per10`, `deaths_per10`, `assists_per10` | per 10 minutes of game |
| `fight_participation_pct` | (kills + assists) / team kills, same as OpenDota's teamfight_participation |
| `obs_per10`, `sen_per10`, `obs_total`, `sen_total`, `obs_10`, `obs_20` | wards placed (the `_10`/`_20` ones by that minute, ranked only) |
| `stacks_per10`, `stacks_total`, `stacks_10/20` | camps stacked |
| `runes_per10`, `runes_total` | runes picked up or bottled |
| `neutral_kills_per10` | neutral creeps killed (the "camps" metric) |
| `tower_dmg_per10`, `tower_dmg_20` | building damage |
| `dead_pct`, `dead_s_per10` | time spent dead |
| `core1_min`, `core2_min` | minute of the 1st and 2nd purchase of a completed item costing 2500+ gold (`bench_common.BIG_ITEMS`) |
| `items.<x>` | first purchase of Blink, BKB, Battle Fury, Manta, Midas, Bottle, Force, Glimmer, Pipe and others (`bench_build.ITEMS`) |
| `win_pct` | share of wins in that cell |

Positions use one rule for real games and bots alike (`bench_common.assign_positions`). Within each team, the mid (lane_role 2), safe-lane (1) and off-lane (3) players with the most last hits at 10:00 are pos 2, 1 and 3. Of the other two, the safe-lane one is pos 5 and the off-lane one pos 4. If both share a lane, the richer at 10:00 is pos 4.

## Sources and sample sizes

| bands | source | sample |
|---|---|---|
| Herald to Immortal | Valve replays of ranked 7.42 games, parsed with gem-dota: the dota-laning crawl of 12 Dec 2026 (`/home/claude/team/data/dota-laning`, players.jsonl and games/*.json.gz). A game's band is the medal of its median player rank tier. | 107-110 games (214-220 player-games per position) per band, 869 games in all |
| tier-2 pro | OpenDota explorer (`player_matches`), patch 7.41 + 7.42, fetched 13 Dec 2026 (`tools/bench_fetch_pro.py`). Leagues: EPL Masters 2026, DreamLeague S29/S30 Qualifiers, DreamLeague Division 2 S4/S5, 1win Essence I-III, Road to EWC 2026 qualifiers, TI 2026 regional qualifiers (EU, SEA, SA), ESL Challenger China, PARI Universe closed qualifiers, BLAST Slam qualifiers. Games with a leaver or under 15 minutes are dropped. | 2,314 games (2,251 on 7.41, 63 on 7.42) |
| tier-1 pro | the same source. Leagues: TI 2026, DreamLeague S29/S30, BLAST Slam VII/VIII/IX, PGL Wallachia S8/S9, PARI Universe by FISSURE, Esports World Cup 2026. | 1,276 games (993 on 7.41, 283 on 7.42) |
| game length, Herald to Divine | OpenDota `public_matches`: every ranked All Pick game in a two-day window, with no length filter (dota-macro crawl, `findings/dota-macro.json` duration_public) | 673 (Herald) to 15,773 (Legend) games |
| hero order | OpenDota `/api/heroStats`, fetched 13 Dec 2026 19:22 UTC (about the last week of public games). Positions come from the replay sample above and from the pro sample. | 128 heroes |

Tiers follow Liquipedia, by league. OpenDota's own `tier` field labels almost every league "professional", so it could not be used.

**Patch.** All ranked data is 7.42. Most pro games are 7.41 (7.42 came out on 18 Nov 2026), and 7.42 moved XP and gold: a pro pos 5 had 2,090 XP at 10:00 on 7.41 and 2,690 on 7.42. So for the pro bands, `xp*`, `earned*`, `core*_min` and items use the 7.42 games only (126 tier-2 and 566 tier-1 player-games per position). Every other pro metric pools 7.41 and 7.42, because last hits, deaths, wards and so on barely moved (pos 1 LH at 10:00 is 66 on both patches).

**Definitions checked.** 54 of the replay sample's pro games are also on OpenDota. On their 540 player-games, the gem numbers equal OpenDota's exactly for kills, deaths, last hits, XP and gold earned by minute, wards, stacks, runes and neutral kills. Tower damage per 10 minutes agrees within about 3% (median ratio 1.003). So the ranked (gem) and pro (OpenDota) tables can be compared directly. The grader uses the same gem fields.

## Gaps and estimates

- **Net worth by minute is missing for the pro bands.** OpenDota keeps no per-minute net worth, so `nw*` has n = 0 there. Use `earned*` (gold earned), which every band has. The grader switches to it on its own. The replay-parsed pro games (`pro_t1_replay`, 20 games; `pro_t2_replay`, 34 games) do have net worth, as a small-sample cross-check.
- **Immortal game length is an estimate** (`game_length.immortal.estimate = true`). OpenDota's public match list has no Immortal tier. The estimate is Divine's true length moved 1 minute shorter. The Immortal replay sample (median 37.6, length-biased) is stored alongside it.
- **The ranked replay sample is a little short-biased.** Part of it was crawled with a 25-60 minute filter, and part was taken about 100 minutes after game start (see findings/dota-macro.md, section 1). This matters for `lh30`/`nw30` and for per-10-minute rates in long games. It hardly touches the 5-20 minute numbers.
- **Hero order has no Immortal picks.** OpenDota's heroStats `8_pick` is 0 for every hero, so the order is Herald to Divine. Per-hero positions in the ranked replays rest on small samples (often 50-150 games); read them as a guide.
- **Not used: Stratz or published articles.** Stratz's API needs a key. OpenDota's replay-parsed data covered every metric asked for, so published articles weren't searched. Nothing here comes from either.
- Tier-1 and tier-2 pros barely differ on these per-player numbers (pos 1 LH at 10:00 is 66 for both). The gap between the tiers is in decisions, not farm rates.

## Rebuild

```
python3 -I tools/bench_fetch_pro.py PRO_DIR <leagueids...>
python3 -I tools/bench_build.py benchmarks --ranked .../dota-laning/players.jsonl --games .../dota-laning/games \
        --pro PRO_DIR --public-length findings/dota-macro.json --out bench/benchmarks.json
curl -s https://api.opendota.com/api/heroStats -o heroStats.json
python3 -I tools/bench_build.py hero_order --herostats heroStats.json --herostats-date "<UTC time>" \
        --ranked .../players.jsonl --pro PRO_DIR --out bench/hero_order.json
```
Tests: `tests/test_bench_grader.py`.
