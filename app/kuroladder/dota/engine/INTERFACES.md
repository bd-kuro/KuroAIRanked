# KuroLadder Dota engine (`bots/kl/`): layout and interfaces

Owner: core. Branch `engine`. This file is the contract the role, team, hero, herodata and bench engineers build
against. Where the code and this file disagree, the code in `engine` is right and this file gets fixed: tell core.
Status marks: **[built]** exists on `engine` with tests, **[stub]** exists with a baseline that others replace,
**[yours]** is written by the named agent against this shape.

## Changelog
- **14 Dec, rev 16 (L16: where the lane creeps go).** Tower rule in lane is tower aggro, not "never inside": a creep
  inside their tower's range may be taken while `Threat.Tower` there is 0.15 or less (tower on a creep, two of ours
  in its range); `ctx.avoidTower` is set for melee heroes only (they go in for the creep and out); no hero is
  attacked from inside. `Predict.Window` primes on any known timeline (tower shots, creep swings), not only a
  single killing hit. One safety budget: `Brain.AwaySpend(ctx, rule, dt)` / `Brain.AwayOver(ctx)`; rules of other
  layers that pull a core off its wave should book and check it too. `KLS` gains `aw=exposed/careful/retreat/drag`
  (seconds). A support takes an enemy creep its core is more than reach + 600 from (`kl_sup_take` 1). Arena: tower
  aggro on a hero that attacks a hero under it, `S.W.creepDeaths` by killer type. `tools/creep_deaths.py` (real-game
  gate). Knobs: `kl_away_budget` 0.08 (x3.1 at the bottom rating), `kl_away_grace` 8, `kl_tower_farm` 0.15,
  `kl_sup_take_far` 600.
  (L17) `KLS` gains `pr=issued/got/lost` (priming hits) and `un=died/untaken` (enemy creeps that died within 700 of
  the bot / of those not taken by it). The timeline counts a tower's next target. A plan's `standOff` is inside
  the `lastHit < 1` allowance. `kl_heal_top` 0.35, `kl_tp_home` 0 (off), `kl_tp_home_min` 5000.
  (L18) With perfect hands the deny share is 1 for every position. A core's trade needs its health after the
  expected answer to stay above the go-home line (`kl_trade_back` 1.0). `kl_flask_hp` 0.7. The 2v2 arena scene gives
  every hero a TP scroll and a salve use every 90 s.
  (L19) `mem.sideways` (budget spent: the spot shifts along the wave, away from the nearest enemy hero); `aw=` has a
  fifth number, `role`; lane spot uses the creep line as cover against a ranged enemy hero (`kl_cover` 1,
  `kl_cover_behind` 170, `kl_cover_max_melee` 330, `kl_side_shift` 160); `kl_away_role` 0.
- **14 Dec, rev 15 (L14: hit prediction).** `Predict.Window(bot, target, dmg, delay, cooldown, horizon, margin)`: a hit
  counts as landed before the bot's own only if it lands `margin` earlier; `res.near` = waiting out a hit that lands
  with its own; timeline events may carry a third field `true` (a swing seen exactly at its attack point: unsure
  whether its damage is in the health already). No try is opened while the attack has more than 0.3 s to cool.
  `M.Threatened` also returns `{ kind = "zone", loc, radius, dist, ability, src }` (enemy ground areas from the game's
  avoidance zones); a hero's `Dodge(ctx, th)` hook sees it first, else the bot steps out. `stats.zoneOut`.
  Knobs: `kl_lh_margin` 0.07 (x1 at the top .. x0.35 by timing error), `kl_lh_margin_err` 0.1, `kl_lh_latency` 0,
  `kl_lh_max_cd` 0.3, `kl_pred_now` 0.02, `kl_zone_out` 100, `kl_zone_stay_odds` 0.6, `kl_trade_min_hp` 0.5.
  (L15) `kl_tp_lane_min` 4500 for the lane's own teleport (`kl_tp_min` 3500 stays for the rest), `kl_trade_friend` 1000.
- **13 Dec, rev 14 (L13: posture by rating, pro carry notes).** `Rating.Nerve(bot)` (0 at 3000 and below .. 1 at 8000)
  and `Rating.ByNerve(bot, cautious, bold)`: the exposed line (x1.27 .. x0.86), careful health (x1.2 .. x0.8),
  guard release, exposed keep-out distance (x1.6 .. x0.6), last-hit walk distance (x0.7 .. x1.15), harass rate
  (x0.8 .. x1.5) and re-aggro use (0.15 .. 0.9) read it. Role and hero layers may use it for their own thresholds.
  Lane plan gains `plan.window` ("level" / "ahead") when the core raises `plan.harass` to 0.45. KLS is unchanged;
  `stats.reaggro` counts re-aggro orders. `Builds.ValidOrder(order, ult, ultLv)` and `Builds.ULT_LV` (Meepo 3/10/17;
  a data row may carry `ultLv`). Knobs: `kl_trade_hp` 0.55, `kl_lvl_window` 25, `kl_punish_odds` 0.62,
  `kl_window_harass` 0.45, `kl_reaggro` 1, `kl_reaggro_cd` 9, `kl_reaggro_odds` 0.58, `kl_reaggro_hp` 0.6.
  `ctx.fountain` is now chosen by agreement with `DistanceFromFountain()` (`Brain.FOUNTAIN[team]`); the home shop's
  place is only one candidate. `benchmarks.json` has a new top-level key `coach`.
- **13 Dec, rev 13 (after L11a-i).** `ctx.fountain` is the home shop's place (`GetShopLocation(team, SHOP_HOME)`), the
  guess behind the Ancient only as a fallback; a heal trip is over at `DistanceFromFountain() < 350`.
  `Move.Retreat` orders the goal itself when no enemy hero is within 1200 (the game's pathfinder walks it).
  `mem.killable` (they can take what is left outright); a careful or exposed core still takes a last hit that is
  due unless killable. buildaudit 78945e5 merged (skill orders). Knobs: `kl_lane_focus_s` 3, `kl_lane_after_run_s` 3,
  `kl_guard_hp` 0.4, `kl_guard_max_s` 20, `kl_budget` 0.18 (+0.14 x aggression), `kl_budget_s` 5, `kl_budget_hp` 0.6,
  `kl_lane_kill_sup` 0.85, `kl_tango_rebuy` 100, `kl_peel_hold` 2.5, `kl_peel_hp` 0.5, `kl_peel_disable_odds` 0.5.
- **13 Dec, rev 12 (after L10a-e, reviews 7 to 9).** Watchdog redefined: stuck = somewhere to go more than 200 away
  (an executor move in the last 2 s, or the fountain on a retreat/heal) and under 60 moved in `kl_stuck_s`; it
  re-issues the move and clears cast/combo state only. `KLS dr=` has twelve numbers: intent/replan/swap/reach/slow/
  time/other/cast/move/stun/**disarm/hex**. `KLW disarmed by <modifier>` once per modifier. In lane `Move.To` is
  `Move.SafeTo` (whole leg checked against the enemy tower's range). New memory: `mem.guard` (return guard after a
  lane retreat), `mem.budget` (damage budget: safe posture until then), `mem.peel` (support hitting the hero on
  its core). Knobs: `kl_guard_hp` 0.5, `kl_guard_home_s` 12, `kl_budget` 0.15, `kl_budget_s` 15, `kl_peel` 1,
  `kl_peel_walk` 350, `kl_peel_odds` 0.4, `kl_tango_walk` 450, `kl_tower_pass` 200.
- **13 Dec, rev 11 (after L9, review 6).** `KLS dr=` has ten numbers: intent/replan/swap/reach/slow/time/other/
  **cast/move/stun**, then `stuck=N` (watchdog firings). New trace line `KLW stuck <intent> <layer>`.
  `Fight.BurstNear` counts heroes within reach + 300, attacks for at most 2.5 s of disables, `approaching` = closer
  than half a second ago; `B.raw` is the value before the reading error. `mem.exposedOn` (on under 1.1x, off over
  1.2x). In lane `plan.noTower` and `ctx.avoidTower` are set (knob `kl_lane_tower` 1 = old behaviour): no last hit,
  harass or lane spot inside the enemy tower's range. The bot's own fight read is smoothed (`kl_read_tau` 2.5 s).
  Knobs: `kl_stuck_s` 2, `kl_exposed_off` 1.2, `kl_burst_leave` 1.0, `kl_burst_home_hp` 0.3, `kl_replan_hold` 0.25.
- **13 Dec, rev 10 (after L8, review 5).** `KLS` gains `dr=intent/replan/swap/reach/slow/time/other` (dropped last-hit
  tries by reason). `Fight.BurstNear(ctx)` = `{ burst, far, n, approaching }`: what the heroes seen in the last 5 s
  can do to the bot at once, and the longest disable range among them. `Fight.Power` now returns `lockRange` and
  counts passives (damage rows of passive abilities into `dps`, Bristleback-type passives into `ehp`).
  `ctx.mem.exposed` (time until which the bot is exposed), `plan.exposed` for hero `Lane` hooks.
  `Move.RoundNeutrals(ctx, from, goal)`. Core lane end is 10:00 for every position (`kl_lane_end`). Knobs:
  `kl_exposed` 1.1, `kl_burst_leave` 0.8, `kl_burst_home_hp` 0.5, `kl_safe_hp` 0.5, `kl_burst_mem` 5,
  `kl_burst_reach` 400, `kl_exposed_keep` 150, `kl_tower_leash` 270, `kl_danger_hold` 2, `kl_creep_run_hp` 0.3,
  `kl_neutral_gap` 500, `kl_sup_rebuy` 45 (was 3).
- **13 Dec, rev 9 (after L7, reviews 3 and 4).** `KLS ln=` has eight numbers: dist/careful/overrun/safe/empty/travel/
  **prewave/gap** (shares of lane time; empty = travel + prewave + gap; only `gap` is a positioning number). `t=` order
  is lane/fight/retreat/heal/base/other/dead. New memory fields other layers may read: `ctx.mem.hitBy[pid]` (time an
  enemy hero last hit the bot), `ctx.mem.regenDue` (a salve is on the courier until then; set by own/shop).
  `Move.FarCreeps(ctx)` = centre of visible enemy lane creeps out to 1600. A melee hero's `plan.harass` is no longer
  zeroed in careful posture above 40% health. Knobs: `kl_answer_odds` 0.5, `kl_hit_mem` 3, `kl_hit_keep` 180,
  `kl_hit_kite` 1, `kl_melee_trade_hp` 0.4, `kl_wait_tower` 1000, `kl_wait_back` 600, `kl_regen_wait` 40,
  `kl_heal_turn` 4000, `kl_heal_after_run` 0.3. takeover2 (f81dde5) merged: own/inv, own/glyph, own/pickup, upkeep
  every frame.
- **13 Dec, rev 8 (after L6).** `KLS` gains `ns=notlane/plan/far/lapse/walk/wait/other` (creeps that died near and
  were never judged takeable, by reason). A fractional `plan.lastHit` now skips only creeps within a hero's reach
  + 100 when the read is under 0.35 and the bot under 60% health. No shape changes.

- **13 Dec, rev 7 (after L5).** `KLS` `ln=` has six numbers: `dist/careful%/overrun%/safe%/empty%/travel%`.
  The takeover's skill-up and shop fall back to `Heroes.NextSkill(ctx)` and `Heroes.Build(ctx)` (`{ start, build }`)
  when `kuro/builds.lua` has no pick for the hero and position. No shape changes.

- **13 Dec, rev 6 (after L4 and review 2).**
  1. **Positions of team-mates:** use `U.position(unit)` or `ctx.W.allies[pid].pos` (always set now). Never read
     `unit.assignedRole` off another bot's handle: it is empty in the real game.
  2. **Support last hits:** with a core of its team alive within 2500 a pos 4 / 5 takes none (the core ignores
     `plan.lastHit` there unless `plan.lastHitForce = true`); with no core it takes `kl_sup_alone_share` (0.3).
     The roles' "steals last hits" roll therefore needs `lastHitForce` to have any effect.
  3. **Careful posture** keeps a ranged hero's harass; `plan.harass` is zeroed only for melee.
  4. **Ownership:** `kl/own/*` and `kl/mech/items.lua` are being extended on branch `takeover2` (wards, dust, smoke,
     selling, slots, pickups, more item actives, glyph, scan). The core will not make large edits there.
  5. `KLS` has a new field `ln=dist/careful%/overrun%/safe%/empty%`.

- **13 Dec, rev 5 (full takeover v1, after L3).**
  1. **Full takeover** (knob `kl_takeover`, default 1): an engine bot is run from `bot_generic.lua`'s `Think` only
     (`kl/entry.lua TakeoverThink`). No Valve mode and no old-base code decides anything for it, so **"base" intents
     no longer exist under takeover**: what a role or the team does not propose, and the core does not do itself,
     does not happen. New files: `kl/own/skills.lua` (skill-up from the build), `kl/own/shop.lua` (buying, courier),
     `kl/own/safe.lua` (fail-safe). `Skills.Build(ctx)` returns the bot's `kuro/builds.lua` pick
     (`buy`, `sell`, `skills`, `talents`).
  2. **Hero modules:** do not rely on the old base's ability or item usage for anything. Consumables the core now
     uses itself: salve, clarity, wand / stick, faerie fire, mango, tango. Not written by anyone yet: wards, dust,
     smoke, Midas, armlet, neutral items, glyph, scan, picking up items.
  3. **Lane:** `plan.careful` / `ctx.mem.laneCareful` (set by the core when the bot is harassed or hurt) forces
     `posture = "safe"` and no harass for a few seconds. A support beside a living core never takes last hits unless
     its plan sets `lastHitForce = true`.

- **13 Dec, rev 4 (after E2 and review 1).**
  1. **Lane first.** Until a bot's lane ends: old-base modes are not offered (wards and shops only, capped 0.44);
     `src = "team"` intents are capped at `kl_lane_cap` 0.45 for everyone; role and hero intents are capped for
     pos 1 to 3 except `rune` for pos 2 and anything `urgent`. Supports' own role intents are free. Knob
     `kl_lane_only` 1 drops team, role and hero proposals and all old-base modes.
  2. **Dwell.** An intent stands for `kl_dwell` 1.5 s (a retreat 3 s) unless the new one is `urgent` or scores 0.2
     higher. Do not propose things for a single tick and expect them to run.
  3. **Units.** `U.valid` is now `U.seen`: a real handle, alive, in sight, with a place. `ctx.creeps.*` and
     `ctx.towers.*` are cleaned once per frame. In your own code never call `u:IsNull()` on something that may not
     be a handle: use `U.seen(u)`. (`team/state.lua`'s `standing` was made type-safe; ten other raw `IsNull()`
     calls in roles and team remain.)
  4. **Denies.** `P.denyRate` is 0.06 to 0.30 (real numbers); for pos 4 and 5 the core multiplies the plan's
     `deny` by `kl_sup_deny` 0.2. A role that sets `deny = 1` gets that share of chances, not every creep.
  5. **Support last hits.** With `lastHit = 0` and `protect`, a support takes only creeps its core is more than
     `kl_sup_lh_far` 1100 from.
  6. **`KLS` line** has new fields: `sw near try= dtry= err bias lead t=`. `KLA` (API probe) at 1:30 and 5:00.
     `KLN` for odd inputs. No pings except the seven counters at the minute marks with `trace_ping` 1.
  7. **`ctx.act.say`** is for the team brain's replies to the person only.

- **13 Dec, rev 3 (after the first real game E1; `roles_core`, `roles_sup`, `teambrain`, `heroes1` merged).**
  1. **Executors added** (`acts.lua`; `CC.Exec(kind, fallback)` now reaches them):
     - `rune`: `loc`, `data.rune` (RUNE_* id), `data.at` (spawn time). Walks there, waits, picks it up; returns
       false once the rune is seen taken.
     - `stack`: `data.camp` or `loc`; optional `data.hitAt` (second of the minute; default 53.5 melee / 54.5
       ranged), `data.away` (where to lead), `data.lead` (1100), `data.leadTime` (4.5).
     - `pull`: `loc` or `data.camp`; optional `data.hitAt` (second of the half minute), `data.to`, `data.leadTime` (6).
  2. **Lane plan, now honoured:** `equilibrium = "freeze"` (every deny, no harass from inside their creeps' reach);
     `posture = "zone"` (stands between their hero and the wave while the read is above `kl_zone_odds` 0.55);
     `lastHit` between 0 and 1 (only safe last hits: none near a hero that wins the trade, less walking);
     `lastHit = 0` with `protect = pid` (takes only the creeps that core cannot reach, or all when he is dead or
     away); `plan.take = function(ctx, creep, isEnemy) -> false to skip` (any other partial rule).
  3. **Hero hooks the core now calls:** `H.LastHit(ctx, creep, hp)` (a last hit the right-click will not get),
     `H.Farm(ctx, group)` (in farm / push with no enemy in sight), `H.Dodge(ctx, threat)` with
     `threat = { kind = "tracking" | "linear", src, ability, loc, eta, radius, off, dir }`. Without `H.Dodge` a line
     skill-shot is side-stepped (from rating `kl_dodge_from` 0.3, after the bot's reaction time).
  4. **Fight:** `Fight.WinIfJoin(ctx, F, rec) -> odds` with that hero there in full. `acts.fight` uses
     `Team.Stance` (`focus` = a view record, `first`) and then the role's `Stance` (`line`, `first`): a bot that is
     not the one to open (`line = "back"`, `first = "follow" | "save"`) waits at the edge until one of ours is in.
  5. **Team:** `Team.Buyback(bot)` is asked from `BuybackUsageThink` while an engine bot is dead (the old base's
     buyback rule no longer runs for engine bots). `ctx.act.say(text, all)` added.
     **Not wired:** `Team.BuybackReserve`, `Team.SmokeBuy`, `R.Shopping`, courier: buying is still the old base's.
  6. **Items:** when the role has save logic (`role.Save` is a function, or `role.Saves = true`), `mech/items.lua`
     leaves Glimmer / Force / Pike / Lotus to it outside retreats.
  7. **Benchmarks:** `kl/data/bench.lua` is generated by `tools/gen_bench_lua.py`.
     `Rating.Bench(metric, pos, mmr) -> median, p25, p75` and `Rating.Target(bot, metric, pos)`. Measured rating
     rows go in through `--calibration` (`bench.rating.<name> = { {mmr, value}, ... }`, piecewise linear).
  8. **Fail-safe:** five engine errors inside a minute rest the engine for that bot for 60 s (old base meanwhile),
     then it runs again. `KLE` lines carry the engine file:line chain. A nil place passed to `U.dist` reads as
     very far and is traced once per call site as `KLN nil place at file:line`.
  9. **Rule for everyone:** a fight read kept on `ctx.mem` goes stale. Never keep a view record across frames
     without re-checking `v.live`, `v.alive` and `v.loc ~= nil` before using its place.

- **13 Dec, rev 2 (core built, head of `engine`).** Shapes that changed or were pinned down since rev 1:
  1. **Rating scale runs to 8000.** `P.s = MMR / 8000` (knob `kl_mmr_top`): 8000 = tier-1 pro = the engine's best,
     7000 = tier-2 pro (0.875), 6000 = Immortal (0.75). The table in section 8 is now "0 MMR" and "8000". Form and
     tilt still come from `kuro/skill.lua`.
  2. **Where it lives:** `app/kuroladder/dota/engine/bots/` is copied over the build by `setup.py` (`ENGINE`), then
     the hooks run. `herodata` and `bench` are merged into `engine`.
  3. **Data tables (herodata) accepted as delivered**, extras included: the extra fields, effect keys (`cyclone`,
     `banish`, `leash`, `mute`, `blind`, `ethereal`) and tags stay. `talents[lvl] = { first, second }` is KV order;
     nobody may rely on which side it is until someone checks it in the client. No backswing in the files: the
     core uses `min(0.5, 0.3 x attack time)`. Camps come from `GetNeutralSpawners()` at run time.
     `kl/data/builtin.lua` is merged over the generated table (judgment tags for the reference heroes).
  4. **Records and handles:** test with `U.isRec(x)` (never `x.enemy` on something that may be a handle).
     An enemy record is live when `v.live` (on this bot's screen and registered): only then is `v.unit` set.
     `v.visible` alone means "was on the minimap at this bot's last look".
  5. **Hero module, added optional hooks:** `H.Reserve(ctx) -> mana to keep` (Wraith King),
     `H.AttackBonus(ctx, target) -> extra last-hit damage` (quelling, passives), `spells[name].manual = true`
     (generic never casts it; only `H.Think` / combos do), `spells[name].aim = "lead" | "cone" | "line"`.
     **Order, added fields:** `attack = true` (an attack-modifier cast: treated as a swing), `instant = true`
     (no reaction delay: combo steps, toggles), `clamp = true` (a ground target beyond range is pulled in to range
     instead of walking). Combo step `on`: `"target" "self" "target_loc" "near_target" "target_dir" "toggle"`;
     `optional = true` skips a step that is not castable.
  6. **Lane plan, added fields the core sets:** `plan.overrun`, `plan.noWalk` (their wave with none of ours: a
     melee hero does not walk in). A role may set `noWalk` itself.
  7. **Mode names** the engine reports: `laning attack retreat farm push_top|mid|bot defend_top|mid|bot roam
     team_roam roshan rune ward secret_shop side_shop assemble outpost`. Role intents `roshan`, `ward`, `deward`
     report `roam` (those mode files have no script Think to carry the engine). An intent may set `modeKind`.
  8. **"base" intents.** Until roles and team replace them, the old base's modes (farm, push, defend, roam,
     team_roam, Roshan, rune, ward, shops, outpost, with every kuro hook) are offered to the arbitration as
     `{ kind = "base", data = { kind = "<mode>" }, score = desire x kl_base_gain (0.75) }` and run by their own
     Think, with the engine's spells and items on top. A role or team intent that scores higher simply wins.
     To take a mode over completely, propose your own intent and (if needed) lower `kl_base_gain`.
  9. **Bench table:** `kl/data/bench.lua` does not exist yet (bench delivered `bench/benchmarks.json` and the
     grader). `Rating.FromBench` reads `bench.rating = { react = { {mmr, value}, ... }, lhErr = ..., ... }` when
     someone generates it. Until then section 8's numbers are core's estimates.

## 0. Rules for every file
- Source lives in `app/kuroladder/dota/engine/bots/kl/` and is installed as `bots/kl/` by `setup.py`. It is not
  under `overlay/` (overlay replaces upstream files; the engine is its own tree).
- Lua 5.1 and LuaJIT 2.1: no `goto`, no integer division, no `bit` without a guard, no `#` on sparse tables.
- A module is `local M = {} ... return M`, loaded with `require(GetScriptDirectory() .. "/kl/<path>")`.
  One Lua VM per team: module-level tables are shared by the team's five bots. Per-bot state goes in
  `ctx.mem` (a table kept on the bot handle), never in module locals.
- No unseen information. Never call on an enemy handle: `GetAbilityByName(..):GetCooldownTimeRemaining()`,
  `IsCooldownReady`, `IsFullyCastable`, `GetGold`, `GetNetWorth`, `GetBuybackCooldown`, `HasBuyback`, or anything
  when `CanBeSeen()` is false. Enemy facts come from `ctx.W.enemies[pid]` (section 3). The test sim raises an error
  on those calls.
- Never issue `Action_*` yourself from a role, team or hero file. Return intents and orders; the core issues them
  (that is what keeps swings and casts from being cancelled, and what applies the rating).
- Every number that is a judgment gets a knob: `U.knob("name", default)` (read from `Customize.KuroKnobs`).
- Trace: `U.note(bot, "KLx text", kind, value)` (chat when knob `trace` = 1, map-ping code when `trace_ping` = 1),
  same style as `kuro/skill.lua`. Keep lines under 100 characters.
- Budget: a bot's whole frame must stay under about 0.2 ms on average. Anything heavier than a few dozen table
  reads goes behind `U.every(mem, "key", seconds)` or the tick the core already gives you (section 2).

## 1. Files

```
kl/entry.lua          [built] the switch (which bots run the engine), mode mirroring, fail-safe back to the old base
kl/util.lua           [built] U: knobs, maths, geometry, timers, trace
kl/rating.lua         [built] rating + persona -> profile P (section 8)
kl/world.lua          [built] perception and memory: team blackboard W, per-bot view (section 3)
kl/predict.lua        [built] creep and unit HP prediction (attackers in swing, projectiles in flight)
kl/threat.lua         [built] danger at a place: towers, seen enemies, guesses about unseen ones
kl/fight.lua          [built] fight read: power of each side, win chance, targets, commit / disengage, saves
kl/move.lua           [built] movement and safety: safe walks, retreat routes, tower aggro, spacing
kl/mech/attack.lua    [built] swing state machine: last hit, deny, harass, orb-walk, kite (never cancels a swing)
kl/mech/cast.lua      [built] spell orders: cast point, range walk-in, AoE placement, leading, combo runner
kl/mech/items.lua     [built] item actives
kl/mech/tp.lua        [built] Town Portal use
kl/brain.lua          [built] per-bot loop: context, intents from core + role + team + hero, arbitration, execution
kl/acts.lua           [built] executors for the intent kinds (lane, farm, fight, retreat, push, defend, ...)
kl/stats.lua          [built] counters and trace lines the grader reads (section 9)
kl/roles/init.lua     [built] role loader          kl/roles/base.lua [stub] baseline for any position
kl/roles/pos1.lua .. pos5.lua                      [yours: roles]
kl/team/init.lua      [stub] team brain baseline (bridges to kuro/skill.lua plans)   [yours: team]
kl/heroes/init.lua    [built] hero loader          kl/heroes/generic.lua [built] data-driven hero from the tables
kl/heroes/<short>.lua                              [yours: mids, heroes]  (short = name without npc_dota_hero_)
kl/data/abilities.lua kl/data/heroes.lua kl/data/items.lua kl/data/units.lua   [yours: herodata] (section 6)
kl/data/bench.lua                                  [yours: bench] (section 9)
```

## 2. The frame

Dota calls every mode's `GetDesire` and the winning mode's `Think`. For an engine bot every mode file is wrapped
(`entry.lua`): the engine decides once per frame what it is doing, the one Valve mode that matches it reports
desire 0.95 and all others 0, and that mode's `Think` runs the engine. `GetActiveMode()` therefore still tells
old-base team-mates the truth (retreat, attack, laning, farm, push_x, defend_x, roam, rune, roshan, ward ...).
If the engine raises an error it is counted and traced; after `kl_max_errors` (5) the bot goes back to the old
base for the rest of the game.

Order inside one frame (`brain.lua`):
1. `ctx = Brain.Context(bot)`: section 3. Built every frame, cheap parts only; heavy parts are lazy fields.
2. If the bot is committed (swing in its attack point, spell in its cast point, channel, combo step pending,
   TP channel) the commitment continues and nothing else is asked. Only `retreat` with `urgent = true` may break a
   channel or a TP; nothing breaks an attack point (it is at most about 0.5 s).
3. On a decision tick (every `P.think` seconds, 0.1 at the top to 0.35 at the bottom, plus at once on an
   "event": took hero damage, enemy appeared or vanished within 1600, target died, an order arrived):
   intents are collected in this order and written to one array:
   core reflexes (`retreat`, `dodge`, `heal`), `team.Assign(ctx, out)`, `role.Propose(ctx, out)`,
   core defaults (`lane`, `farm`, `fight`, `push`, `defend`, `rune`, `tp`), `hero.Propose(ctx, out)` if present.
4. Arbitration: each intent's `score` gets the role's `Weights`, the bot's judgment noise and bias (rating), and
   +`kl_stick` (0.08) if it is the current intent. The best wins. An intent keeps running for its `ttl`.
5. Execution: `acts[intent.kind](ctx, intent)` or `intent.act(ctx, intent)`. While executing, the hero layer is
   asked for spell orders for the situation (section 5), then item actives, then the attack / move layer.

### ctx (read-only for roles, team, heroes, except `ctx.mem`)

```lua
ctx = {
  bot,            -- handle
  t, dt,          -- DotaTime(), seconds since this bot's last frame
  team, enemyTeam,
  pid, name, short,          -- player id, "npc_dota_hero_x", "x"
  pos,            -- 1..5 (kuro/skill Position; falls back to 1..5 by seat)
  lane,           -- LANE_TOP / LANE_MID / LANE_BOT assigned
  P,              -- rating profile (section 8)
  W,              -- team blackboard (section 3)
  mem,            -- this bot's own memory table (yours to write under your own key: ctx.mem.role, ctx.mem.hero)
  me = { loc, hp, maxHp, hpPct, mana, maxMana, manaPct, level, gold, netWorth, melee (bool), range, hull,
         dmg, aps (seconds per attack), ap (attack point s), projSpeed (0 = melee), ms, armor, magicRes,
         stunned, silenced, rooted, disarmed, hexed, immune, invis, channeling, lastHitByHero (s ago) },
  allies,         -- array of ally hero records within 1600 (section 3 "A"), self excluded
  foes,           -- array of enemy hero records this bot is aware of within 1600 (visible, or seen < 2 s ago)
  creeps = { enemy = {...}, ally = {...}, neutral = {...} },   -- handles within 1200, nearest first
  towers = { enemy = handle or nil, ally = handle or nil },    -- nearest within 1600
  sit,            -- situation name for the hero layer: "lane" "farm" "fight" "push" "defend" "retreat" "travel" "idle"
  intent,         -- the running intent (may be nil on the first frame)
  hero, role,     -- the loaded modules
  -- lazy (computed on first read in a frame, then cached):
  fight,          -- fight read around this bot (section 4)
  danger,         -- threat.At(ctx, ctx.me.loc): 0..1+
}
```

## 3. Perception and memory (`world.lua`) [built]

`W = World.Team()` is one table per team, refreshed at most once per frame by whichever bot thinks first.
It holds only what the team can see or has seen.

```lua
W = {
  t,
  enemies = { [pid] = E },          -- one record per enemy player, always present once seen
  allies  = { [pid] = A },
  missing = n,                      -- enemy heroes alive and unseen for more than 4 s
  events = { ring of { t, kind, pid, loc } },   -- "seen" "lost" "death" "tp" "cast" "smoke?" (for reactions)
  plan,                             -- team.Plan() result, for convenience
}

E = {                               -- enemy hero as this TEAM knows it
  pid, name, alive, respawnAt,      -- scoreboard facts (always known)
  level,                            -- scoreboard
  unit,                             -- handle while visible, else nil
  visible, seenAt, lostAt,          -- times
  loc,                              -- last seen position (the real one while visible)
  vel, facing, ms,                  -- as last seen
  hp, maxHp, mana, maxMana,         -- as last seen (hp regenerates in the estimate: E.hpNow(t))
  range, dmg, aps, armor, magicRes, melee,
  items = { [item_name] = true }, itemsAt,          -- inventory as last inspected while visible
  cds = { [ability_name] = readyAt },               -- only from casts that were SEEN (cooldown from the data table)
  stunsUp, blinkUp, bkbUp,          -- derived from items + cds: nil = unknown (never seen it used), true, false
  buybackUsedAt,                    -- seen buybacks only
  guess = { loc, radius, conf },    -- where it probably is now when unseen (see below)
  lane, pos,                        -- guessed lane and position (from where it laned and its farm priority)
  tpTo, tpAt,                       -- a seen incoming teleport
}

A = { pid, name, unit, alive, loc, hp, maxHp, hpPct, mana, manaPct, level, pos, mode, engine (bool),
      intent = { kind, loc, target } or nil,   -- what an engine team-mate is doing (shared by the team VM)
      needHelp, buyback }
```

Guess for an unseen enemy (`World.Guess(ctx, v) -> loc, radius, trust`): `radius = min(ms * seconds unseen, 7000)`
around the last seen place, `trust = 0.5 ^ (seconds / (3 x P.memHalf))`. A seen TP puts the guess at the TP target.
A hero that respawned has no place until it is seen again. **Not built yet:** pulling the guess toward where that
hero farms (roles / team may add it), `E.lane`, `E.pos`, `E.stunsUp / blinkUp / bkbUp`, `E.buybackUsedAt`,
`W.towers`, `W.fronts`, `F.winIfJoin`, `F.us.heal`. Use `v.items`, `v.cds` and `World.CooldownDown(v, name)` meanwhile.
`World.MaybeNear(ctx, loc, radius)` returns the list of `E` whose guess disc overlaps the place, each with a
probability: that is what "missing" danger is made of.

### The bot's own view
The blackboard is what the team could know. What one bot actually knows is filtered by its rating:
- things within 1600 of the bot ("on screen") are known after its reaction time `P.react`;
- things elsewhere are known from the bot's last look at the minimap. A bot looks every `P.glance` seconds
  (1.2 s at 8000, 12 s at 0) and each look misses an off-screen fact with chance `P.glanceMiss`;
- it tracks at most `P.trackN` unseen enemies, drops items and cooldowns it noted after `P.memHalf * 3`.

The bot's view is `ctx.view[pid]` (also `World.Enemy(ctx, pid)`, `ctx.foes` for those within 1600, and
`World.Enemies(ctx)`): the same fields as `E`, as this bot last registered them, plus `live` (on its screen now:
`unit` is set), `at` (when it last registered it) and `forgot` (not tracked: over its `trackN`).
Do not read `ctx.W.enemies` (the raw blackboard) for decisions.

Functions:
```lua
World.Team() -> W                         World.Enemies(ctx) -> array of E (alive, as this bot knows them)
World.Enemy(ctx, pid) -> E                World.MaybeNear(ctx, loc, radius) -> { {E, p}, ... }
World.Missing(ctx) -> n, list             World.SeenCast(E, ability_name) -> seconds since, or nil
World.CanSee(ctx, loc) -> bool (our team has vision there now)
World.Event(kind, pid, loc)               -- team and hero files may post events ("call", "ping")
```

## 4. Fight read (`fight.lua`) [built]

```lua
F = Fight.Read(ctx, center, radius)   -- center defaults to the bot, radius 1600; cached 0.25 s per bot
F = {
  us  = { n, hp (sum of effective HP), dps, burst, lock (seconds of disable on demand), heal, heroes = { rec... } },
  them = { the same, from E records; unseen-but-probably-near enemies count by their probability },
  odds,          -- our win chance 0..1 as this bot reads it (true model + rating noise + persona bias)
  oddsTrue,      -- the same without the bot's noise (for tests and the grader; do not act on it)
  ttk = { [pid] = seconds for us to kill that enemy with what is in range },
  target,        -- E to focus (section 4.1)
  threatToMe,    -- damage per second aimed at this bot if the fight is on
  winIfJoin = { [ally pid] = odds if that ally arrives },      -- for roles deciding to rotate
  shouldFight, shouldLeave,   -- booleans after hysteresis (commit at odds > 0.55 + bias, leave at < 0.38 + bias)
  towers = { ours, theirs },   -- tower damage counted on each side
}
Fight.Target(ctx, F) -> E, why         -- focus: killable first (ttk), then highest threat per effective HP,
                                       --  in reach now, not behind their team; team-mates' focus adds +0.25
Fight.Power(ctx, rec) -> { ehpPhys, ehpMagic, dps, burst, lock, save, mob }   -- one hero; hero layer may override
Fight.Save(ctx) -> ally A, kind        -- an ally who dies within 2 s without a save, and which save fits
Fight.KillChance(ctx, E) -> 0..1       -- for ganks and lane kills (burst + lock chain vs hp, escape, tower)
```
`odds` is a logistic of `log(usPower / themPower)` where power = effective HP x damage, adjusted for disables
(a locked hero deals nothing), numbers, towers, buybacks known, and ultimates known to be down.
The bot's reading adds `N(0, P.readSd)` held for 6 to 15 s (a misread persists, it does not flicker), and a bias
from persona `aggr` and tilt.

## 5. Hero layer [yours: mids, heroes]; `heroes/generic.lua` [built] is the fallback and the example

A hero module returns a table. Every field is optional; a hero with only data tables is played by `generic`.

```lua
local H = {}
H.name = "npc_dota_hero_queenofpain"

-- 5.1 What each spell is for. Merged over kl/data/abilities.lua (section 6); write only what differs or is
-- judgment. `use` is the list of situations it is cast in and how.
H.spells = {
  queenofpain_shadow_strike = { use = { harass = { minMana = 0.45 }, fight = true, lasthit = false } },
  queenofpain_blink         = { use = { escape = true, gapclose = { minOdds = 0.6 }, travel = { minDist = 2500 } } },
  queenofpain_scream_of_pain= { use = { fight = true, farm = { minUnits = 3 }, lasthit = { minKills = 2 } } },
  queenofpain_sonic_wave    = { use = { fight = { minHeroes = 2, orKill = true } }, aim = "cone" },
}

-- 5.2 Combos: ordered steps the core runs with cast points and the bot's combo gap. A combo is offered to the
-- fight read as burst + lock when all its steps are castable.
H.combos = {
  { name = "blink_scream_wave",
    steps = { { "queenofpain_blink", on = "near_target", dist = 350 },
              { "queenofpain_scream_of_pain", on = "self" },
              { "queenofpain_sonic_wave", on = "target_dir" } },
    when = function(ctx, E) return ctx.fight.odds > 0.55 end,      -- optional
    range = 1200 + 300,                                           -- how far the first step reaches
    minRating = 0.3 },                                            -- below this rating the bot does not know it
}

-- 5.3 Hand-written spell intent. Called every frame the bot is free to cast, before the generic rules.
-- Return an order, or nil to let the generic rules and combos decide.
function H.Think(ctx, sit) return nil end

-- 5.4 Optional hooks
function H.Power(ctx, rec) return nil end        -- override fight-model inputs for this hero (us or as an enemy)
function H.Propose(ctx, out) end                 -- extra intents (Storm zip farm route, Ember remnant travel ...)
function H.Lane(ctx, plan) return plan end       -- change the role's lane plan (e.g. ranged harasser)
function H.Farm(ctx, group) return nil end       -- order for clearing a wave / camp (group = { units, loc, hp })
function H.LastHit(ctx, creep, hpAtHit) return nil end   -- order that secures a last hit with a spell
function H.Dodge(ctx, threat) return nil end     -- order that avoids a projectile / spell (threat = { kind, src, eta, loc })
H.items = { blink = "init" | "escape" | "both", bkb = { minHeroes = 2 }, ... }   -- preferences for items.lua
return H
```

### Order (what Think / Farm / LastHit / Dodge return, and what a combo step becomes)
```lua
order = {
  ability = "ability_or_item_name" or handle,
  on = "target" | "point" | "self" | "tree" | "toggle",     -- how it is issued
  target = unit handle or E,        -- for "target"
  loc = Vector,                     -- for "point" (the core clamps to cast range and walks in if needed)
  aim = nil | "lead" | "aoe" | "cone" | "line",   -- let the core place it: lead a moving target by projectile
                                    --  speed + cast point, or centre an AoE on the most targets
  why = "short text for the trace",
  prio = 0..1,                      -- against other orders this frame (default 0.5; a save or dodge is 0.9+)
  hold = seconds,                   -- do nothing else for this long after the cast (channels)
  walk = true | false,              -- may the bot walk into range (default true in fight, false in lane)
}
```
The core applies the rating to an order: reaction delay before it starts, aim error on `loc`, a small chance to
drop a combo step, and it never starts an order it cannot finish (mana, cooldown, silence, range after walk-in).

### Helpers the hero layer may call (`mech/cast.lua`)
```lua
Cast.Ready(ctx, name) -> handle or nil           -- trained, off cooldown, mana, not silenced / hidden
Cast.Spec(ctx, name) -> merged spec (data + H.spells)       Cast.Level(ctx, name) -> n
Cast.Val(ctx, name, key) -> number at the current level (data table, checked against GetSpecialValueFloat)
Cast.Damage(ctx, name, target) -> expected damage after resist / armor
Cast.Lead(ctx, target, speed, delay) -> Vector   -- where the target will be
Cast.BestAoE(ctx, units, radius, range) -> loc, count
Cast.BestLine(ctx, units, width, length) -> loc, count
Cast.InRange(ctx, name, target, pad) -> bool      Cast.Killable(ctx, name, target) -> bool
Cast.Units(ctx, "enemy_heroes"|"enemy_creeps"|"neutrals"|"ally_heroes", range) -> array
```

## 6. Data tables [yours: herodata]

Generated from the game files (`npc_abilities.txt` / `npc_heroes.txt` / `items.txt` / `npc_units.txt`, 7.41 /
7.42) by a generator kept in `tools/herodata/`. Output: plain Lua tables, one `return { ... }` per file, no
functions, numbers per level as arrays. Files over 200 KB are fine. Keys are the game's internal names.
Missing value = leave the key out (never 0 for unknown).

```lua
-- kl/data/abilities.lua
return {
  version = "7.42x", built = "2026-12-13",
  ember_spirit_searing_chains = {
    hero = "npc_dota_hero_ember_spirit", slot = 1,             -- 1..6 as on the bar (ult = 6); talents left out
    ult = false, innate = false, scepter = false, shard = false,   -- granted by
    behavior = "none",              -- primary: "target" "point" "none" "passive" "toggle" "vector"
    flags = { channel = false, aoe = true, autocast = false, attack = false, immediate = false, hidden = false,
              rootDisables = false, dontCancelMove = false },
    team = "enemy",                 -- "enemy" "ally" "both" "self"
    targets = "hero",               -- "hero" "unit" "tree" "building" "any"
    dmgType = "magical",            -- "magical" "physical" "pure" or absent
    pierce = false,                 -- pierces debuff immunity
    dispel = "basic",               -- "basic" "strong" "none" (how the debuff comes off)
    castPoint = 0.0, castRange = 0, -- numbers or per-level arrays; castRange 0 for no-target
    radius = 400,                   -- AoE radius / search radius
    width = nil, speed = nil,       -- line width, projectile speed (absent = instant)
    travel = "instant",             -- "instant" "tracking" "linear" "delay" (lands after `delay` seconds) "attack"
    delay = nil,
    cd = { 13, 12, 11, 10 }, mana = { 90, 100, 110, 120 }, charges = nil, chargeTime = nil,
    channel = nil,                  -- channel seconds per level
    damage = nil, dps = { 50, 75, 100, 125 }, duration = { 1.5, 2.0, 2.5, 3.0 },
    effect = {                      -- what it does, seconds / percent per level; leave out what it does not do
      stun = nil, root = { 1.5, 2.0, 2.5, 3.0 }, slow = nil, slowPct = nil, silence = nil, hex = nil,
      disarm = nil, fear = nil, taunt = nil, sleep = nil, knockback = nil, pull = nil,
      heal = nil, shield = nil, invis = nil, blink = nil (distance), haste = nil, immune = nil, invuln = nil,
      dispelSelf = nil, dispelEnemy = nil, summon = nil, illusion = nil, vision = nil, armor = nil, break_ = nil },
    maxTargets = 2,
    tags = { "root", "aoe" },       -- from: stun root slow silence hex disarm nuke dot aoe escape gapclose save
                                    --  heal buff debuff summon channel farm wave global vision init steroid
    values = { radius = { 400 }, unit_count = { 2 }, ... },   -- every AbilityValues key, raw, per level
  },
  ...
}

-- kl/data/heroes.lua
return {
  npc_dota_hero_ember_spirit = {
    id = 106, short = "ember_spirit", attr = "agi",          -- "str" "agi" "int" "all"
    melee = true, range = 150, projSpeed = 0,
    bat = 1.7, attackPoint = 0.4, backswing = 0.3,           -- AttackAnimationPoint; backswing if derivable
    baseDmg = { 52, 56 }, armor = 0.0, magicRes = 25, ms = 300, turn = 0.6,
    str = 21, agi = 22, int = 20, strGain = 2.6, agiGain = 3.2, intGain = 1.8,
    hpBase = 120, hpRegen = 0.25, manaBase = 75, manaRegen = 0,
    vision = { 1800, 800 }, hull = 24,
    abilities = { "ember_spirit_searing_chains", "ember_spirit_sleight_of_fist", "ember_spirit_flame_guard",
                  "ember_spirit_activate_fire_remnant", "ember_spirit_fire_remnant" },     -- bar order, no hidden fillers
    talents = { [10] = { "left_name", "right_name" }, [15] = {...}, [20] = {...}, [25] = {...} },
    facets = { ... names ... }, innate = "ember_spirit_immolation",
    roles = { carry = 2, nuker = 1, escape = 3, ... },        -- the game's own Role / Rolelevels
  }, ...
}

-- kl/data/items.lua : same shape as an ability for the active part, plus
--   cost, recipe = {...}, passive = { str, agi, int, dmg, as, armor, hp, mana, ms, ... }, charges, sharedCd
-- kl/data/units.lua : lane creeps, siege, neutrals, towers, Roshan:
--   npc_dota_creep_goodguys_melee = { hp, hpRegen, armor, magicRes, dmg = {min,max}, bat, attackPoint, range,
--     projSpeed, ms, bountyGold = {min,max}, bountyXp, hull, upgrade = { every = 450 (s), hp, dmg, gold } }, ...
--   neutral camps: kl/data/units.lua camps = { { id, team, tier = "small|medium|large|ancient", loc = {x,y},
--     stackAt = seconds-in-minute, pullTo = {x,y} or nil } }
```
Until the tables land the core runs on live API values (`GetCastRange`, `GetSpecialValue*`, `GetAttackPoint` ...)
and the small built-in table in `kl/data/builtin.lua`. When they land, `Cast.Spec` prefers the table for what the
API cannot say (tags, effect, travel, speed, pierce, dispel) and the live API for numbers that items and talents
change (range, cooldown, mana, cast point).

## 7. Role brains [yours: roles] and team brain [yours: team]

### 7.1 Role module (`kl/roles/pos1.lua` ... `pos5.lua`; `base.lua` is what runs until yours exists)
```lua
local R = {}
R.pos = 1
-- Intents for this decision tick. Append to `out`; never keep `out`.
function R.Propose(ctx, out) end
-- How this role lanes right now. The core's lane executor does the last hits, denies, harass and spacing from it.
function R.Lane(ctx) return {
  posture = "farm",        -- "farm" (last hits first) "trade" (harass when free) "zone" (stand between enemy and
                           --  wave) "safe" (behind the wave, spells only) "pull" (wave not here)
  lastHit = 1.0,           -- weight of taking last hits against harassing, 0..1
  deny = 0.8,              -- share of deny chances to play
  harass = 0.3,            -- how readily it trades hits (the fight read still vetoes losing trades)
  equilibrium = "hold",    -- "hold" (only last hits) "push" (hit the wave) "freeze" (keep it near our tower)
  standOff = 0,            -- extra distance behind the creep line (units), negative = in front
  protect = nil,           -- pid of the core this support lanes for
} end
-- Where to farm after the lane: an ordered list; the core walks it, clears, and re-asks when it is empty.
function R.FarmRoute(ctx) return {
  { kind = "wave" | "camp" | "stack" | "pull", loc = Vector, lane = LANE_*, camp = camp record, value = gold },
} end
-- Multipliers on the core's own intent scores for this role and moment (missing = 1).
function R.Weights(ctx) return { lane = 1, farm = 1, fight = 1, push = 1, defend = 1, rune = 1, gank = 1, roshan = 1 } end
-- In a fight: where this role stands and what it does first.
function R.Stance(ctx, F) return { line = "front" | "mid" | "back", first = "init" | "follow" | "save" | "damage",
                                    peel = pid or nil } end
return R
```

### 7.2 Intent
```lua
intent = {
  kind = "lane" | "farm" | "fight" | "retreat" | "push" | "defend" | "gank" | "rune" | "roshan" | "ward" |
         "deward" | "stack" | "pull" | "tp" | "heal" | "shop" | "follow" | "hold" | "group" | "custom",
  score = 0..1,          -- how much it is worth now. Guide: 0.9+ life or the Ancient, 0.7 a won fight or a
                         --  called objective, 0.5 normal farm / lane, 0.3 nice to have
  loc = Vector, target = unit or E, lane = LANE_*,     -- what the executor needs for that kind
  why = "pos4 gank mid: 2v1, stun up",                 -- goes to the trace
  src = "role" | "team" | "hero" | "core",
  ttl = 1.5,             -- seconds it keeps running without being re-proposed (commitment)
  urgent = false,        -- may break channels / TP
  mode = BOT_MODE_*,     -- Valve mode to report (default by kind)
  act = function(ctx, intent) ... return true end,     -- only for "custom": issue through ctx.do (below)
  data = {},
}
```
Executors the core has for each kind (what `loc` / `target` mean):
`lane` (lane = which), `farm` (loc or data.route), `fight` (target optional), `retreat` (loc optional = to
safety), `push` (lane), `defend` (lane or loc), `gank` (target E, data.with = pids), `rune` (data.rune),
`roshan`, `ward` (loc, data.item), `deward` (loc), `stack` (data.camp), `pull` (data.camp), `tp` (loc),
`heal` (go to fountain / use regen), `shop` (secret shop), `follow` (target ally), `hold` (loc),
`group` (loc). `custom` calls `act`.

For `custom` executors only: `ctx.act` is the order API (the only way to make the bot do things):
```lua
ctx.act.move(loc, why)          ctx.act.attack(unit, why)        ctx.act.amove(loc, why)
ctx.act.cast(order)             ctx.act.item(name, order_fields) ctx.act.stop(why)
ctx.act.safeMove(loc, why)      -- walks around known danger
```
Each returns false if the bot is committed to a swing / cast and the order was not issued.

### 7.3 Team brain (`kl/team/init.lua`)
```lua
local T = {}
function T.Update(W) end                 -- once per kl_team_tick (0.5 s) per team, before any bot's decision tick
function T.Assign(ctx, out) end          -- this bot's share of the team's plan, as intents (src = "team")
function T.Plan() return {               -- the current call, or nil
  kind = "push" | "defend" | "roshan" | "highground" | "gank" | "smoke" | "group" | "closeout" | "retreat",
  lane = LANE_*, loc = Vector, target = E, since = t, until = t,
  members = { [pid] = true }, caller = pid, why = "text" } end
function T.Stance(ctx, F) return nil end -- optional team-level override of who initiates / who is focus
function T.Buyback(ctx) return false end -- asked when the bot is dead and can buy back
function T.Order(pid, text) end          -- the person's chat order (already parsed by kuro/skill where it exists)
return T
```
The baseline (`team/init.lua` today) reads the plans `kuro/skill.lua` already makes (objective, push, Roshan, high
ground, close-out, orders, smurf rule) and turns the bot's share into intents. The team engineer ports those
rules onto `W` and `Fight` and removes the bridge.

## 8. Rating model (`rating.lua`) [built]

`P = Rating.Profile(bot)` (cached; form and tilt refresh every 2 s). `s` = 0..1 from MMR / 8000 with form and tilt
on the 8000 scale (changelog 1); every parameter below is `lo + (hi - lo) * curve(s)` with knobs
`r_<name>_lo` (MMR 0) and `r_<name>_hi` (MMR 8000), then moved by persona. Rating only ever takes away: the
values at `s = 1` are the engine's best.

| field | meaning | 0 MMR | 8000 |
|---|---|---|---|
| `react` | seconds from seeing to acting (mean; sd = 25%) | 0.65 | 0.20 |
| `think` | seconds between decision ticks | 0.35 | 0.10 |
| `lhErr` | sd of last-hit timing error, seconds | 0.16 | 0.022 |
| `lhLapse` | chance a killable creep is not contested at all | 0.30 | 0.015 |
| `denyRate` | share of deny chances played | 0.08 | 0.90 |
| `aaCancel` | share of the backswing cut by moving (orb-walk) | 0.0 | 0.95 |
| `aimErr` | sd of skill-shot error in units per 1000 range | 220 | 25 |
| `leadQ` | how much of the target's movement is led (0 = aims at where it is) | 0.2 | 0.97 |
| `comboGap` | extra seconds between combo steps | 0.55 | 0.03 |
| `comboDrop` | chance a combo step is fumbled (delayed by 1 s) | 0.25 | 0.01 |
| `glance` | seconds between looks at the minimap | 12 | 1.2 |
| `glanceMiss` | chance one look misses an off-screen fact | 0.5 | 0.04 |
| `memHalf` | seconds until an unseen enemy's position stops being trusted (half) | 6 | 25 |
| `trackN` | unseen enemies tracked at once | 1 | 5 |
| `cdTrack` | chance a seen enemy cast is remembered as a cooldown | 0.05 | 0.9 |
| `readSd` | sd of the fight-read error (in log-odds) | 1.1 | 0.22 |
| `greedBias` | shift of commit thresholds from persona (aggr, greed) x this | 0.25 | 0.08 |
| `posErr` | sd of positioning error, units | 260 | 40 |
| `lapse` | attention lapses per minute (each 0.6 to 2.5 s of doing nothing new) | 2.2 | 0.08 |
| `apm` | orders per minute ceiling | 70 | 420 |

Helpers every layer uses, so that noise is stable and testable (seeded per bot, never `math.random`):
```lua
Rating.Profile(bot) -> P
Rating.Noise(bot, key, hold) -> N(0,1) value that stays the same for `hold` seconds for this bot and key
Rating.Roll(bot, key, p, hold) -> bool, stable for `hold` seconds
Rating.Reacted(bot, key, since) -> bool: true once t - since >= this bot's reaction time for that event
Rating.Lapsed(bot) -> bool: in an attention lapse now
```
Knob `kl_perfect` = 1 turns all noise off (s = 1, no persona): the engine's ceiling, used by tests and by the
benchmark of the top end.

## 9. Benchmarks and the grader [yours: bench]

### 9.1 Table the engine reads (`kl/data/bench.lua`)
```lua
return {
  version = "2026-12", source = "...",
  bands = { 0, 770, 1540, 2310, 3080, 3850, 4620, 5420, 6000, 7500, 9000 },   -- MMR at which rows are given
  -- metric -> position -> row per band: { p25, p50, p75 }  (position 0 = any)
  lh10 = { [1] = { {..}, ... }, [2] = ..., [3] = ..., [4] = ..., [5] = ... },
  dn10 = ..., lh20 = ..., gpm = ..., xpm = ..., deaths = ..., deaths10 = ..., kp = ...,       -- kill participation
  lhShare10 = ...,   -- last hits taken / creeps that died in the bot's lane while it was there
  obs = ..., sentries = ..., dewards = ..., stacks = ..., smokes = ..., pulls = ...,
  tpDefend = ...,    -- TP reactions to a tower under attack per game
  heroDmgMin = ..., towerDmg = ..., healing = ...,
  fightWin = ...,    -- share of fights (3+ heroes a side) won when the bot's team had odds > 0.6 / < 0.4
  reaction = ...,    -- seconds, where measured (disjoint sources: say which)
  tier2 = { ... same metrics, one row }, tier1 = { ... },
}
```
`Rating` uses `lhShare10`, `dn10`, `reaction` to set `lhErr`, `lhLapse`, `denyRate`, `react` per band once the
table exists (until then the knob defaults in section 8, which are core's estimates and are marked unverified).

### 9.2 What the engine writes for the grader (`stats.lua`)
Per bot, a chat line (knob `trace` = 1) and ping codes (`trace_ping` = 1) at 5:00, 10:00, 20:00, 30:00 and at the end:
```
KLS <mm> pos=<n> lh=<n> dn=<n> seen=<killable creeps it could reach> tried=<swings at them> miss=<swings that did not kill>
    den=<deny chances>/<denies> hit=<harass hits> took=<hero damage taken> casts=<n> combos=<started>/<landed>
    fights=<joined>/<won> left=<disengages> dead=<n> tp=<n> glance=<looks> mis=<misreads>
```
and one line per decision change when `trace` = 1 and `kl_trace_intent` = 1:
`KLI <pid> <kind> <score> <why>`. Ping kinds 16..24 are reserved for the engine in `tools/replay_trace.py`
(16 lh-seen, 17 lh-tried, 18 lh-miss, 19 deny-chances, 20 denies, 21 fights-joined, 22 fights-won, 23 intent kind,
24 engine-error).

The grader (yours) reads a replay (`tools/replay_trace.py` + the usual parser) and scores each bot against
`bench.lua` for its seat's MMR and position: per metric a z-score inside the band's p25..p75, a total, and a list
of the three worst metrics. Output JSON, one object per bot:
`{ "pid":, "hero":, "pos":, "mmr":, "band":, "metrics": { "lh10": { "value":, "p50":, "z": }, ... }, "score":, "worst": [..] }`.

## 10. Switch (`setup.py`, `entry.lua`) [built]
- `render_lineup(..., engine=...)`: `engine` is `None` (default rule), `"kl"`, `"base"`, or a dict
  `{ "npc_dota_hero_x": "kl" | "base", "radiant": ..., "dire": ..., "default": ... }` written as `Customize.KuroEngine`.
- Default rule (`Customize.KuroEngine` absent or no entry): a bot runs the engine when `kl/heroes/<short>.lua`
  exists, the old base otherwise. Knob `engine`: 0 = old base for everyone, 1 = the rule above, 2 = engine for
  everyone (heroes without a module use `generic`).
- A bot without a lineup skill (no `KuroSkill`) never runs the engine.
