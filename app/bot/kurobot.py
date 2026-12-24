"""
KuroBot - a practice bot that plays a random race at a chosen rank level.

Levels (set in level.txt): gold, plat, diamond, masters, pro.
Each level changes how fast the bot macros, how many workers/bases it takes,
when it attacks, and how much it micros. Races follow standard ladder styles:
  Terran  - HeroMarine's B2GM 3-1-1 marine-tank timing into a 3rd CC
  Zerg    - hatch-gas-pool into roach/ravager/ling, hydras later
  Protoss - gate-nexus-core into stalker/immortal/colossus, chargelots later
"""

import math
import os
import random
import time
import traceback

from sc2.bot_ai import BotAI
from sc2.data import Race, Result
from sc2.game_data import AbilityData
from sc2.ids.ability_id import AbilityId as A
from sc2.ids.buff_id import BuffId
from sc2.ids.unit_typeid import UnitTypeId as T
from sc2.ids.upgrade_id import UpgradeId as U
from sc2.position import Point2
from sc2.unit import Unit
from s2clientprotocol import data_pb2

# ---------------------------------------------------------------------------
# KNOBS. A "level" is the MMR the bot plays at this game (the app passes it; there are no named
# difficulties). (MMR, value) tables are interpolated between rows and flat past the ends.
# League for orientation (US season 69 bounds, see league_for): Bronze <1680, Silver <2320,
# Gold <2720, Platinum <3120, Diamond <4240, Master <4954, Grandmaster above.
# Measured numbers come from the LEAGUE DATA block below (sc2-data lane, 2026-12-12: 4,119 real
# player-games from spawningtool build orders on 12-worker patches, SC2Pulse season 69). Values marked
# (E) are estimates, by the data lane or by this file. Nothing here makes any level perfect.
# ---------------------------------------------------------------------------
# Macro targets. Each game the bot draws u once, around MACRO_CENTRE[style] (0.5 otherwise) +- MACRO_SPREAD,
# and aims its supply and workers at p25 + u x (p75 - p25) of real players of its league, race and
# minute, and its production buildings at the league's mean + (u - 0.5) x PROD_SPREAD. Between two
# league anchors (LEAGUE_ANCHORS) the targets are blended by MMR. So a bot has good and bad games
# inside its league's real range instead of always playing the 25th percentile.
LEAGUE_ANCHORS = [("Bronze", 1350), ("Silver", 2000), ("Gold", 2520), ("Platinum", 2920),
                  ("Diamond", 3680), ("Master", 4600), ("Grandmaster", 5500), ("Pro", 6500)]   # MMR of the league's middle (GM, Pro: E)
MACRO_CENTRE = {"macro": 0.7, "allin": 0.3, "timing": 0.4, "cheese": 0.4, "turtle": 0.45}
MACRO_SPREAD = 0.5            # u is uniform over the whole p25-p75 range for a standard player
PROD_SPREAD = 2.0            # (E) production mean +-1 building across the draw (only means were measured)
WORKER_LOSS = [(360, 0.0), (720, 0.12)]   # (E) share of trained workers dead by this game second ("8-15% by 12:00")
ZERG_CAP_EXTRA = 12          # (E) Zerg live-drone cap above the league's Terran/Protoss cap
# Above its supply target it slows army production instead of stopping it: this is the chance per
# macro check that it still produces (E). The supply target is no longer a production stop.
ABOVE_TARGET_KEEP = 0.35
# Bank. One rule for every league: "banked" = minerals above the league's bank trigger for its bank
# delay (LEAGUE_MISC, E: Bronze 1,200 for 60 s ... Platinum 650 / 30 s ... Pro 250 / 5 s). Banked, it may
# have BANK_EXTRA_PROD production buildings above its target (about the 75th percentile) and builds
# them; at BANK_BIG x the trigger it also takes its next base and pulls its upgrade plan forward
# BANK_UPGRADE_PULL seconds. Above BANK_CEILING x the median unspent of real players at its MMR and
# minute (FLOAT_CURVES, minerals + gas) it always makes army.
BANK_EXTRA_PROD = 2
BANK_BIG = 2.0
BANK_UPGRADE_PULL = 120
BANK_CEILING = 1.5
# Upgrades. Each game draws a plan from its league's measured timeline (LEAGUE_UPGRADES): whether it
# skips upgrades until after 10:00 (Bronze 22% ... Diamond 17% ... Pro 10%) or until 14:00-20:00, and
# when it starts the first upgrade, the second of +1/+1, the first level 2, the second level 2 and level
# 3 (each one only with the measured share of games that get there). A fast player is fast throughout:
# one quantile per game, 1 - u +- UPGRADE_NOISE. Level 2 never before level 1 can be done, level 3 never
# before level 2 (UPGRADE_GAPS, research times). Weapons go first, then armor.
UPGRADE_NOISE = 0.2
UPGRADE_GAPS = (120, 140)
UPGRADE_BUILDING_AHEAD = 40  # seconds before an upgrade is due its building goes down
# Reaction. cfg["decide"] (seconds to act on what it is looking at: a new threat, moving out) follows
# the measured look-to-act latency by league, 2.7x from Bronze to Pro, with a pro at DECIDE_PRO_S (E).
# The rest of a low-ranked player's slowness is attention lapses (LAPSES, below): a threat that comes
# during one is noticed when it ends. (Pass 2's separate "look elsewhere" roll, LOOK_AWAY_MAX_S, and the
# harassment notice delay are gone: lapses are the one mechanism.)
DECIDE_PRO_S = 0.6
# Attention lapses (2017 ladder pack, measured Silver-Grandmaster; Bronze and Pro E): stretches with no
# command at all. LAPSES = (stretches of 10 s+ per 10 minutes, of 20 s+ per 10 minutes), means per league.
# Lapse lengths follow the exponential tail those two give (scale = 10 / ln(r10 / r20) s), starting at
# LAPSE_MIN_S (E), so lapses of LAPSE_MIN_S+ come at r10 x e^((10 - LAPSE_MIN_S) / scale) per 10 minutes;
# the same tail gives the measured longest idle stretch per game (median: Platinum 10.5 s, Diamond 7.4,
# Grandmaster 4.2). Grandmaster's 20 s+ rate is from its 0.2% of games with one (E).
# During a lapse it gives no orders (no macro, army, worker moves or scouting); units keep their last
# order. A lapse that falls due in a fight or with its bases under attack waits for a quiet moment (E),
# so it never walks away from a fight it is winning. Per game the rate is x lapse_mult(h), h = the hands
# draw: the 1 - h quantile of an exponential with mean 1 (LAPSE_MULT_MIN to LAPSE_MULT_MAX), so fast hands lapse
# little and a few slow games lapse a lot. A single league-wide rate put 10-15 points too many games with
# a 10 s+ stretch (measured: Silver 82%, Gold 69, Platinum 55, Diamond 25, Master 10, GM 6%); the shape
# is (E). LAPSE_SPREAD = False gives every game the league mean. LAPSES_ON = False switches lapses off.
LAPSES = {"Bronze": (4.5, 0.6), "Silver": (3.23, 0.37), "Gold": (1.85, 0.17), "Platinum": (1.11, 0.09),
          "Diamond": (0.36, 0.03), "Master": (0.14, 0.02), "Grandmaster": (0.07, 0.002), "Pro": (0.05, 0.0015)}
LAPSE_MIN_S = 4.0
LAPSE_MAX_S = 45.0
LAPSE_SPREAD = True
LAPSE_MULT_MAX = 4.0
LAPSE_MULT_MIN = 0.05          # never perfect: even the fastest hands lapse now and then
LAPSES_ON = True
# Pass 3 lapsed 10-21 s right after pulling the army home to defend, during mineral-line harassment and while
# its natural died (the town hall was gone, so "near a town hall" no longer saw the attackers). A lapse now
# also waits until LAPSE_CALM_S after the last alarm: enemies near any of its buildings or its army, a raid
# it is dealing with, the army pulled home, or any of its own units or buildings taking damage (what the
# game's own under-attack alert tells a player). And a player who is about to look away has queued what its
# idle production can make: at the start of a lapse each idle town hall / production building gets one
# unit (the race's usual pick) if it can be paid for, which a real player's queues cover (pass 3: the
# lapses alone cost 3000 bots 7% of their production time, up to 27% in slow-handed games) (E).
LAPSE_CALM_S = 20.0
LAPSE_QUEUE = True
# Pass 4: with the calm window the 10 s+ rate fell to 0.54 per 10 min at 3000 (measured Platinum 1.11): a lapse
# that waited for a quiet moment pushed the whole schedule back. The next lapse is now drawn from when the
# last one fell due (at most LAPSE_OWED_S back), at least LAPSE_MIN_GAP_S after it ends, so lapses that
# could not happen during fights come in the quiet afterwards and the per-game rate is the measured one.
# A decisive fight (won) also counts as defending for LAPSE_CALM_S (pass 4: two lapses 8-20 s after one).
LAPSE_OWED_S = 180.0
LAPSE_MIN_GAP_S = 5.0
# Bases and openings. Third, fourth and fifth base times are drawn per game from the league's measured
# times for its race (LEAGUE_BASES; a game that never takes one in the measured share takes it late,
# LATE_BASE), with one quantile per game (1 - u +- BASE_NOISE): that alone gives the league's mix of
# macro games (third by 6:00), standard ones and two-base games (no third by 8:00). The playstyle labels
# from the app only move u (MACRO_CENTRE) and, for all-in, cap the bases at two.
BASE_NOISE = 0.15
LATE_BASE = ((600, 780), (900, 1080), (1080, 1260))      # (E) when a game outside the measured share takes it
# Most bases it takes (the level's max_bases is raised to this; macro style +1, all-in 2). From the
# town halls real players have started by 15:00: Bronze-Gold 4.4-5.0, Platinum-Master 5.5-6.0, GM/Pro ~7.
MAX_BASES_FLOOR = [(1350, 4), (2919, 4), (2920, 5), (5499, 5), (5500, 6)]
MAX_HALLS_EXTRA = 1          # town halls in all, mined-out ones included: the most live bases + this
# Off-standard openings with the league's measured share (LEAGUE_OFFBUILD): Terran Engineering Bay before
# the Factory, Protoss Forge before the Robotics Facility, Zerg pool before the natural. Engineering
# Bay / Forge openers start their first upgrade by OFFBUILD_FIRST_UPGRADE (E).
OFFBUILD_FIRST_UPGRADE = 330
# Expanding (headless runs 2026-12-12: bots stuck on one or two bases for minutes). The library's
# next-expansion pick only skips its own bases, so it kept ordering a town hall onto a base the enemy
# held. Now: never a spot with a known enemy building within EXPAND_ENEMY_CLEAR, never a mined-out one,
# and a spot where no town hall appeared EXPAND_FAIL_S after the order is skipped for EXPAND_RETRY_S.
EXPAND_ENEMY_CLEAR = 15
EXPAND_FAIL_S = 30
EXPAND_RETRY_S = 120
# Some maps shut bases off until later (TorchesLE: six gates open at 7:56). "No path" used to be read as "far away",
# so workers were ordered there again and again: 63 of 63 refused town halls in four real games (22 Dec 2026).
EXPAND_PATH_RECHECK_S = 20
# Saving for a base (headless passes 2-3: 7 of 17-24 bots at 4800 still on two bases at 15:00, 39-47 idle
# workers once those mined out). Every mineral went into army from 6:00 on, so the town hall's cost was never
# there when the next base was due, the worker cap stayed at two-base saturation and the bank rule never
# fired. Now, from the third base on, once a base is due (want_next_base) it holds back the town hall's cost
# from army, buildings and research until it can place it: the chance per look (every SAVE_RELOOK_S) that this
# player starts saving is SAVE_FOR_BASE by MMR (E; low ranks forget more often, so their bases stay later and
# messier on top of their later drawn times). It saves at most SAVE_MAX_S, then not for SAVE_PAUSE_S, and not
# while its bases are under attack. From the moment the builder is sent until the town hall is placed the
# cost stays held for every base, so the worker does not arrive at the spot with nothing to place.
SAVE_FOR_BASE = [(1500, 0.85), (2400, 0.9), (2900, 0.95), (3600, 1.0), (4600, 1.0)]     # (was 0.55-1.0: a base due was often simply not thought of)
SAVE_RELOOK_S = 8
SAVE_MAX_S = 75
SAVE_PAUSE_S = 45
TOWNHALL_COST = {Race.Terran: 400, Race.Protoss: 400, Race.Zerg: 300}
# ---- the opening build order (Terran and Protoss). Everybody, Bronze to Grandmaster, opens from a build
# order they copied: supply at 14, production at 16, gas, town hall at 19-20. A league changes how
# crisply it is hit (OPENER_SLACK seconds late per step), never whether it is done. Until 13 Dec 2026
# the opening ran through the same throttles as the rest of the game (macro looks seconds apart, looks
# skipped while "distracted", attention lapses, a supply buffer of 0-2, workers capped at 12 + 3.6 a
# minute) and they compounded: at Gold a Terran put its depot down at 0:52, its barracks at 1:20, its
# natural at 2:20 with 885 minerals in the bank, and had 18 SCVs at 3:00 (measured, bot against bot).
# Each step: (supply it is due at, what). "hall" is the natural; "gas" the next refinery/assimilator.
# The opener ends when the list is done, at OPENER_END_S, or when its base is attacked; after that the
# normal macro carries on from whatever stands. Cheese openers and Zerg (hatchery ~1:00, fine) skip it.
OPENERS = {
    "T": [(14, T.SUPPLYDEPOT), (16, T.BARRACKS), (16, "gas"), (19, "hall"), (20, T.SUPPLYDEPOT), (21, T.FACTORY)],
    "P": [(14, T.PYLON), (16, T.GATEWAY), (17, "gas"), (19, "hall"), (20, T.CYBERNETICSCORE), (21, "gas"), (22, T.PYLON)],
}
OPENER_END_S = 240
CHEESE_HOME_PROD_BANK = 400   # a proxy all-in with this much unspent and its builder busy adds production at home
DT_SPARE_MINERALS = 300       # a DT rush with more than this past its next DTs warps zealots
DT_DONE_BANK = 800            # with its DTs out and this much banked the DT build is over
OPENER_RESERVE_S = 16   # allow several placement attempts before resuming army production
OPENER_SLACK = [(1500, 6.0), (2400, 4.0), (2900, 2.5), (3600, 1.5), (4800, 0.5), (6500, 0.0)]   # (E) seconds late per step
OPENER_THREAT = 150          # enemy army worth this much at its base: the build order is over, it defends
OPENER_WORKERS = 22          # workers it trains without a pause on one base (16 minerals + 2 gases)
# Maxed out on a bank (headless runs: a 4800 Terran at 200/200 with 25,484 minerals, winning only 7-8
# minutes after maxing). Real players attack when maxed and remax. At MAXED_SUPPLY+ with REMAX_BANK+
# minerals + gas it is "trading": it moves out without waiting for its regroup timer, takes fights up to
# TRADE_RATIO x its usual fight_ratio before pulling back, and on a big bank may have MAXED_EXTRA_PROD
# production buildings above its target to remax faster (all E).
MAXED_SUPPLY = 190
REMAX_BANK = 2500
TRADE_RATIO = 1.4
MAXED_EXTRA_PROD = 4
# Pass 3 still had 5,000-13,000 minerals at 200/200 (one maxed side 3,765 -> 8,510 in four minutes). With
# MAXED_BANK+ minerals at MAXED_SUPPLY+ it also spends like a player who cannot make units: its whole
# upgrade plan comes due at once (and the buildings for it), it adds the race's second upgrade line
# (MAXED_UPGRADES), the MAXED_EXTRA_PROD production buildings, and may take one base past its usual most.
# While trading, a raid at home only keeps the army in when it is worth CLOSE_HOME_FRAC of the army (E).
MAXED_BANK = 1500
# Pass 4 banked more (median peak 4,768 at 200/200, max 24,815): a maxed wave went home at 35% of its size
# and the next one waited for the regroup, so trading never happened. Trading on a maxed bank, a wave ends
# only below TRADE_WAVE_END of its peak and reinforcements join it in batches of TRADE_BATCH x its size (E).
TRADE_WAVE_END = 0.15
MAXED_EXTRA_PROD_MAX = 8     # +1 production building per 2,000 minerals of bank past 4,500, up to this
# Late in a maxed game real players sacrifice workers to make room for army. At WORKER_SAC_MMR+, trading with
# WORKER_SAC_BANK+ minerals and more than WORKER_SAC_KEEP live workers, it sends up to WORKER_SAC_MAX of the
# extra workers along with the wave, at most once per WORKER_SAC_EVERY_S (E).
WORKER_SAC_MMR = 4200
WORKER_SAC_BANK = 4000
WORKER_SAC_KEEP = 60
WORKER_SAC_MAX = 8
WORKER_SAC_EVERY_S = 90
TRADE_BATCH = 0.1
# ...but not in the same second it pulled back: it ordered attack and retreat every 1.5 s for minutes in a real
# game (22 Dec 2026, 19:36 on). After pulling back it gathers this long first, still far less than usual (E).
TRADE_REGROUP_S = (8, 15)
# A wave going nowhere (pass 4: 245-490 s in "attack" 60-75 from its target, nothing killed or lost).
WAVE_STALL_S = 60
WAVE_APPROACH = 6
WAVE_RETARGETS = 1
DEAD_SPOT_S = 180
# Gas: pass 4's 3000 PvAI had 1,389 gas and ~0 minerals. With GAS_BANK+ gas and more than twice its minerals
# it prefers gas-heavy units (sentries, marauders 1:1, two more tanks, hydras 1:1, more ravagers), and gas
# workers go back to minerals from GAS_GLUT_AT + (1 - attention) x GAS_GLUT_SLACK gas (was 700 + 2,500).
GAS_BANK = 400
GAS_GLUT_AT = 600
GAS_GLUT_SLACK = 1200
# Units before research (hard_pressed): also when its buildings/workers were hit in the last PRESSED_HIT_S
# against a bigger enemy army than its own, or it lost PRESSED_WORKERS+ workers in a minute.
PRESSED_HIT_S = 20
PRESSED_WORKERS = 6
HALL_LOST_HOLD_S = 30        # and for this long after one of its town halls died
# Pass 5, 3000 PvAI: gateways idle 4:20-6:40 at 40-235 minerals while the robotics bay, twilight council,
# forge, +1 and thermal lance (all bought before units in the macro look) took the money. Short of army for
# its level, or with attackers at its bases, it now buys units first in the macro look, then the rest.
# Protoss also logs why idle gateways made nothing (once per PROD_IDLE_LOG_S) for the next verification.
ARMY_FIRST = True
PROD_IDLE_LOG_S = 30
MAXED_UPGRADES = {"T": U.TERRANVEHICLEWEAPONSLEVEL1, "P": U.PROTOSSSHIELDSLEVEL1, "Z": U.ZERGMELEEWEAPONSLEVEL1}
# Long-distance mining: workers with no mineral line at any of its bases (all mined out or lost) mine
# the nearest field that has no known enemy building within EXPAND_ENEMY_CLEAR, so it can afford a
# new base (one game sat 8 minutes on a mined-out base with 0-35 minerals and 3,048 gas).
# Cheese: the measured share of the race's games with no natural by 4:30 x the data lane's split of
# those into cheese vs passive one-base (E). Zerg's one-base share is 0-3%.
# Closing out. Calibrated on what real players do after a decisive fight (LEAGUE_CLOSING, measured:
# one side loses 20+ supply and a quarter of its supply, the other at most half as much; afterwards the
# game is over within 2 / 5 minutes in 41-45% / 62-68% of Bronze-Platinum games, 57 / 75% Diamond,
# 69 / 87% Grandmaster, and the fight winner still loses 14-25% below Grandmaster).
# - Decisive win, from what it knows: over FIGHT_WINDOW seconds it killed DECISIVE_KILLED+ army value
#   (own score), at least DECISIVE_SHARE of the enemy army it believed was there (seen + killed), and
#   lost at most DECISIVE_LOSS x what it killed.
# - Once per decisive win it decides whether to go for the kill: chance = the league's (games over
#   within 5 minutes) / (fight winner wins), measured, 0.73-0.89. If it does not, that fight is gone; it
#   plays on normally until it wins another one.
# - It moves out after the league's move-out delay (LEAGUE_MISC moveout, E: Bronze 45 s ... Diamond
#   15 s ... GM/Pro 5 s) x 0.5-1.5, if its army is at least CLOSE_AFTER_FIGHT x the enemy army it still
#   sees (x CLOSE_STYLE). Without a fight it may also go when its army is CLOSE_LEAD + LEAD_NO_FIGHT x a
#   seen army of LEAD_MIN_SEEN+, looked at once per LEAD_RELOOK seconds with the same chance.
# - Seen = in vision of its own units, never the opponent's real state. On the push it heads for the
#   nearest enemy base it knows of and keeps reinforcing; it turns around when the enemy in front of it
#   is bigger than fight_ratio x the army it has there, or the enemy army it has seen passes CLOSE_ABORT
#   x its attack wave. No deliberate throws: the winner's loss rate comes from these limits.
DECISIVE_KILLED = 1000       # (E) about 20 supply of army
DECISIVE_SHARE = 0.25
DECISIVE_LOSS = 0.5
CLOSE_AFTER_FIGHT = 1.2      # (E)
CLOSE_LEAD = [(1500, 2.2), (2400, 1.9), (2900, 1.6), (3600, 1.45), (4800, 1.3), (6500, 1.2)]   # no-fight path
CLOSE_STYLE = {"turtle": 1.25, "macro": 1.1, "allin": 0.9, "timing": 0.9, "cheese": 0.9}
LEAD_NO_FIGHT = 0.5
LEAD_MIN_SEEN = 1000
LEAD_RELOOK = 60
# A closing push ends (headless runs: 3 pushes with no pull-back and no win; one 4800 Protoss push at 9:02
# dead at 10:30) when it has killed nothing for CLOSE_STALL_S, or its attack wave has fallen below
# CLOSE_KEEP of its peak on this push (not while trading on a maxed bank) (E).
CLOSE_STALL_S = 75
CLOSE_KEEP = 0.55
# Regrouping an attack (4500+ MMR) gathers a spread-out wave before it engages. Big waves never fit the
# old 14-range test, so the range grows with the wave, and a regroup lasts at most REGROUP_MAX_S, then
# not again for REGROUP_COOLDOWN_S (E).
REGROUP_MAX_S = 8
REGROUP_COOLDOWN_S = 20
CLOSE_ABORT = 1.15
CLOSE_HOME_FRAC = 0.4        # while closing it only walks home for a raid worth this share of the attack wave
CLOSING = True               # False switches the whole closing-push rule off (normal attacks only)
ENEMY_MEMORY = 120           # seconds an enemy unit it saw stays in its head
FIGHT_WINDOW = 45
WON_FIGHT_MEMORY = 60        # seconds a won fight keeps counting as "I just won a fight"
# APM limiter (human_filter). Economy orders always go through and are charged to the level's APM
# budget; army orders wait while the budget is used up. Two limits on that waiting:
APM_DEBT_S = 3.0             # economy orders can put the hands at most this many seconds of APM into debt
# ...and with an army order waiting, one order group goes out at least this often (seconds), however
# far the economy has overdrawn the budget. That is 2 actions per ARMY_WAIT: about a third of the
# level's APM (30 of 60 at 1500, 40 of 110 at 3000, 80 of 180 at 4800, 120 of 300 at 6500).
ARMY_WAIT = [(1500, 4.0), (2400, 3.5), (2900, 3.0), (3600, 2.5), (4800, 1.5), (6500, 1.0)]
# Hands, measured (Blizzard 2017 ladder pack, 64,396 games; sc2-data section 11). APM by 400-MMR band:
# (band middle, p25, median, p75). A bot plays at its band's p25 / median / p75 for h = 0 / 0.5 / 1, h drawn
# per game near its macro draw. Below 1800 the 1600-1999 row (n=125) is used as it is (E for Bronze).
APM_BANDS = [(1800, 29, 40, 71), (2200, 39, 55, 83), (2600, 55, 75, 99), (3000, 69, 93, 121),
             (3400, 92, 118, 151), (3800, 116, 146, 186), (4200, 144, 179, 221), (4600, 173, 211, 253),
             (5000, 195, 237, 282), (5400, 215, 261, 303), (5800, 239, 278, 314), (6200, 251, 291, 340),
             (6600, 295, 323, 372)]
# Commands per minute by league (all command events, median; Bronze and Pro E). Real APM rises much faster
# than commands (Silver 48 APM / 20 commands, Grandmaster 272 / 94): the rest is selections and control
# groups. So the limiter's order budget is 2 x commands (a selection + a command each, as the replay counts
# them), at most the APM; the rest of the APM is spent on actions the opponent cannot see (INVISIBLE_ACTIONS:
# control-group recalls), up to INVISIBLE_MAX_PER_STEP per step.
ORDERS_PM = {"Bronze": 15, "Silver": 20.5, "Gold": 31.7, "Platinum": 39.2, "Diamond": 60.0, "Master": 78.7,
             "Grandmaster": 94.2, "Pro": 100}
ORDERS_SPREAD = 0.2          # (E) x (1 +- this) across the per-game draw
INVISIBLE_ACTIONS = True
# Scouting: share of games with something sent into the enemy's third between 2:30 and 4:00 (2017 pack,
# measured Silver-Grandmaster; Bronze and Pro E). Rolled per game; a scouting bot's first scout leaves
# at a random time in SCOUT_WINDOW and its second at 5:30 as before (E).
SCOUT_CHANCE = {"Bronze": 0.30, "Silver": 0.39, "Gold": 0.47, "Platinum": 0.57, "Diamond": 0.76, "Master": 0.87,
                "Grandmaster": 0.90, "Pro": 0.92}
SCOUT_WINDOW = (150, 240)
# Answering what it has seen (detection, anti-air, one defensive building against an early rush). This was a
# cliff: always from 4200 MMR, never below, so no Diamond or lower bot ever built a turret against banshees.
# Now a roll per game, by MMR (E).
REACT_CHANCE = [(1500, 0.2), (2400, 0.45), (2900, 0.65), (3600, 0.85), (4200, 1.0)]
# Something it cannot see is hitting it (dark templar, banshee, lurker): HIDDEN_HITS hits within HIDDEN_WINDOW_S
# with no enemy in view within HIDDEN_CLEAR. It then knows it needs detection, and Terran scans the spot (E).
HIDDEN_HITS = 2
HIDDEN_WINDOW_S = 6.0
HIDDEN_CLEAR = 15
SCAN_COOLDOWN_S = 10.0       # a scan lasts 9.8 s
LAND_REORDER_S = 120         # a lifted building already on its way keeps its landing spot this long
OUTRANGES = {T.SIEGETANK, T.SIEGETANKSIEGED, T.BROODLORD, T.TEMPEST}     # seen these: a hit from nowhere is likely them
CHASE_LEASH = 25             # the worker chasing a scouting worker turns back this far from its main
# First attack and attack waves (2017 pack, measured Silver-GM; Bronze and Pro E). FIRST_ATTACK: (share of 8+
# minute games with an attack order into the enemy's side, p25, median, p75 of its time, s). WAVES_PER_10:
# attack waves into the enemy's side per 10 minutes (mean). A game rolls whether it pokes early and when; after
# that, when no wave (poke or main attack) has gone out for 600 / WAVES_PER_10 s x 0.6-1.4, it sends a poke:
# up to POKE_SIZE cheap units at the enemy's natural or third, home after POKE_S or when it loses half (E).
FIRST_ATTACK = {"Bronze": (0.50, 270, 440, 690), "Silver": (0.572, 259, 416, 653), "Gold": (0.654, 245, 388, 588),
                "Platinum": (0.795, 220, 346, 528), "Diamond": (0.91, 173, 240, 398), "Master": (0.973, 159, 202, 292),
                "Grandmaster": (0.981, 159, 194, 284), "Pro": (0.981, 159, 194, 284)}
WAVES_PER_10 = {"Bronze": 0.7, "Silver": 0.87, "Gold": 1.10, "Platinum": 1.46, "Diamond": 1.94, "Master": 2.34,
                "Grandmaster": 2.47, "Pro": 2.5}
POKE_SIZE = [(1350, 3), (3680, 4), (5500, 6)]
POKE_S = 45
POKE_MIN_EARLY = 1           # units a poke needs before 5:00 (reaper, adept, a few lings), later POKE_MIN_LATE
POKE_MIN_LATE = 3
# Pass 3 sent 3.5 waves per 10 minutes at 4800 (measured 2.34) and 2-3.3 x the measured rate below: pokes
# filled every gap and main attacks went out on top of them. Now there is one wave clock: after any wave the
# next one (poke or main attack) may go 600 / WAVES_PER_10 x WAVE_GAP s later (mean 1.0 x the gap, so the
# rate is at most about the measured one; the Terran timing does not wait; kill pushes and maxed armies wait
# WAVE_URGENT_GAP, below). A poke that is due gives way to a main
# attack that is ready, and comes home when its own bases are attacked.
WAVE_GAP = (0.7, 1.3)
# Pass 4: 3.51 / 4.21 per 10 min at 4800 / 6000 anyway, from what the clock let through: moves-out at 190+
# supply (1.53 per 10 min at 4800) and kill pushes (1.27). Both now count against the clock and wait a fixed
# WAVE_URGENT_GAP x the gap since the last wave (instead of the drawn 0.7-1.3); a kill push declared while a
# wave is already out is that wave, not a new one ("the attack out becomes a kill push"). A maxed wave stays
# out and trades (TRADE_*), so fewer, longer waves carry the remax.
WAVE_URGENT_GAP = 0.9
# Pass 5: the 0.9-gap wait held kill pushes for up to 10 minutes at 2000 (two ties vs Medium AI), and kept
# maxed armies at home 3-6 minutes (out only 11-36% of the time, banks to 29,585). A kill push after a decisive
# won fight now waits only KILL_PUSH_COOLDOWN_S since the last kill push; trading on a maxed bank goes out at
# once, and while it keeps trading (TRADING_PHASE_S) its move-outs are one long wave ("trading: back out").
KILL_PUSH_COOLDOWN_S = 90
TRADING_PHASE_S = 60
# The first poke is drawn from FIRST_ATTACK but never before FIRST_POKE_MIN ("after 2:30", as measured). The
# lower quarter used to be clamped there (5 of 28 4800 bots poked at exactly 2:30); it now spreads evenly
# from FIRST_POKE_MIN to the league's p25, which keeps the measured quartiles.
FIRST_POKE_MIN = 150
LEGACY_PROTOSS_POKE = False  # the old fixed 3:00 gateway poke of every plat+ Protoss (replaced by the above)
INVISIBLE_MAX_PER_STEP = 4
# Pass 5 replays, Blizzard's own APM figure (gamemetadata.json): 4800 PvP 356-510, TvT 740-970, 2000 68-156,
# against band medians of ~237 / ~55. Blizzard's figure ran 1.35-1.6 x the actions counted per real minute in
# the same replays (1.4 = the Faster game speed), and APM_BANDS are Blizzard's figure from the 2017 pack: the
# limiter counts actions per real minute, so the hands (invisible fill, re-order pace) work to the band /
# BLIZZARD_APM_SCALE. The rest of the
# excess was army re-targets (selection changes 125-173 a minute, target-point updates 75-126): an army unit
# is now re-ordered at most every UNIT_REORDER_S by level, a new target point within RETARGET_DIST of its
# current one is not a new order, and army units' abilities count against the army budget (E).
BLIZZARD_APM_SCALE = 1.4
BILE_COOLDOWN_S = 7.0        # corrosive bile and blink cooldowns (game seconds): orders inside them are refused
BLINK_COOLDOWN_S = 7.0
UNIT_REORDER_S = [(1500, 3.0), (2400, 2.6), (2900, 2.2), (3600, 1.6), (4800, 1.0), (6500, 0.6)]
RETARGET_DIST = [(1500, 8.0), (2900, 6.0), (4800, 5.0), (6500, 4.0)]

# --- BEGIN LEAGUE DATA (generated by tools/league_tables.py; do not edit by hand) ---
# Per league, per race, per minute: supply p25, supply p75, workers trained p25, p75, production buildings
# (mean). Workers by race = race median x the pooled p25/median and p75/median of that minute.
LEAGUE_MACRO = {
    'Bronze': {
        'T': {3: (23, 28, 20, 25, 2.5), 4: (29, 38, 22, 30, 3.2), 5: (37, 48, 25, 37, 3.9), 6: (44, 61, 27, 41, 4.3), 7: (51, 78, 30, 46, 4.8), 8: (59, 92, 34, 52, 5.3), 9: (67, 105, 38, 59, 5.7), 10: (75, 112, 37, 62, 6.1), 11: (76, 131, 37, 63, 6.4), 12: (83, 138, 39, 68, 6.8), 15: (100, 157, 47, 74, 7.6), 20: (114, 170, 55, 92, 9.2)},
        'P': {3: (24, 30, 21, 26, 1.9), 4: (28, 41, 26, 34, 2.9), 5: (37, 52, 30, 46, 3.6), 6: (42, 66, 33, 51, 4.8), 7: (51, 83, 35, 53, 6.2), 8: (56, 100, 37, 57, 7.4), 9: (69, 107, 40, 63, 8.4), 10: (83, 128, 44, 74, 9.3), 11: (81, 140, 46, 78, 10.2), 12: (83, 149, 45, 78, 11.2), 15: (83, 167, 50, 79, 13.3), 20: (93, 152, 60, 101, 15.7)},
        'Z': {3: (28, 32, 25, 31, 2.2), 4: (35, 42, 32, 42, 2.3), 5: (44, 58, 36, 55, 2.6), 6: (51, 76, 40, 60, 2.9), 7: (64, 97, 42, 65, 3.1), 8: (79, 121, 49, 75, 3.3), 9: (80, 131, 56, 89, 3.6), 10: (76, 143, 57, 95, 4), 11: (89, 153, 60, 101, 4.3), 12: (92, 161, 65, 112, 4.6), 15: (110, 170, 70, 112, 5.4), 20: (93, 165, 82, 137, 7.2)},
    },
    'Silver': {
        'T': {3: (23, 26, 20, 24, 2.6), 4: (29, 36, 21, 30, 3.2), 5: (35, 48, 21, 33, 3.9), 6: (42, 61, 24, 38, 4.4), 7: (49, 71, 27, 44, 4.9), 8: (55, 86, 30, 49, 5.4), 9: (59, 97, 34, 53, 5.8), 10: (61, 109, 35, 56, 6.3), 11: (59, 119, 37, 59, 6.6), 12: (69, 129, 39, 64, 7.0), 15: (78, 160, 44, 71, 7.5), 20: (89, 160, 54, 85, 8.7)},
        'P': {3: (23, 29, 22, 26, 1.9), 4: (29, 38, 25, 34, 2.9), 5: (36, 50, 26, 40, 4.0), 6: (41, 63, 29, 45, 4.8), 7: (45, 77, 32, 51, 5.5), 8: (50, 91, 34, 55, 6.4), 9: (53, 100, 36, 55, 7.0), 10: (58, 115, 38, 60, 8.0), 11: (64, 124, 39, 63, 9.1), 12: (59, 129, 39, 64, 9.9), 15: (79, 150, 47, 75, 11.5), 20: (74, 148, 56, 89, 13.2)},
        'Z': {3: (24, 32, 25, 29, 2.1), 4: (33, 43, 30, 41, 2.4), 5: (40, 58, 33, 51, 2.6), 6: (46, 71, 38, 60, 3.0), 7: (55, 86, 40, 64, 3.4), 8: (62, 102, 49, 80, 3.7), 9: (69, 117, 54, 84, 4), 10: (75, 137, 59, 94, 4.3), 11: (74, 151, 57, 93, 4.5), 12: (82, 148, 60, 97, 4.9), 15: (72, 151, 64, 103, 5.6), 20: (110, 173, 88, 140, 7.3)},
    },
    'Gold': {
        'T': {3: (23, 27, 21, 26, 2.7), 4: (29, 37, 22, 31, 3.4), 5: (37, 49, 23, 35, 4.1), 6: (44, 61, 26, 40, 4.7), 7: (49, 72, 30, 46, 5.2), 8: (55, 86, 35, 52, 5.7), 9: (60, 100, 37, 56, 6.3), 10: (70, 112, 38, 59, 6.8), 11: (78, 122, 41, 62, 7.1), 12: (87, 131, 44, 65, 7.6), 15: (104, 153, 52, 80, 8.7), 20: (105, 168, 58, 92, 11.3)},
        'P': {3: (24, 29, 22, 27, 2.2), 4: (30, 39, 25, 34, 3.1), 5: (36, 51, 28, 42, 3.9), 6: (43, 63, 31, 47, 4.9), 7: (50, 77, 35, 53, 6.0), 8: (55, 93, 38, 57, 6.8), 9: (65, 107, 40, 61, 7.6), 10: (61, 116, 41, 63, 8.5), 11: (73, 127, 45, 69, 9.2), 12: (74, 142, 46, 68, 9.6), 15: (87, 148, 50, 77, 11.6), 20: (59, 157, 52, 83, 11.9)},
        'Z': {3: (26, 31, 25, 30, 2.2), 4: (33, 42, 29, 40, 2.4), 5: (39, 54, 33, 51, 2.6), 6: (47, 68, 40, 60, 2.9), 7: (56, 84, 43, 65, 3.2), 8: (68, 102, 51, 75, 3.5), 9: (75, 119, 55, 84, 3.8), 10: (76, 125, 58, 89, 4.0), 11: (85, 138, 62, 94, 4.5), 12: (96, 142, 67, 98, 4.8), 15: (113, 172, 80, 123, 5.7), 20: (107, 171, 91, 146, 7)},
    },
    'Platinum': {
        'T': {3: (24, 27, 22, 26, 2.6), 4: (31, 39, 23, 33, 3.3), 5: (39, 55, 27, 38, 4.0), 6: (49, 70, 31, 44, 4.8), 7: (59, 84, 37, 53, 5.4), 8: (70, 102, 41, 59, 6.1), 9: (81, 116, 43, 63, 6.6), 10: (84, 132, 47, 71, 7.2), 11: (93, 148, 50, 76, 7.8), 12: (92, 157, 53, 79, 8.4), 15: (99, 167, 60, 90, 9.4), 20: (98, 164, 67, 102, 10.8)},
        'P': {3: (25, 30, 24, 28, 2.1), 4: (31, 41, 26, 36, 3.0), 5: (39, 53, 31, 44, 4.3), 6: (47, 67, 34, 49, 5.3), 7: (55, 82, 38, 56, 6.3), 8: (63, 98, 42, 61, 7.6), 9: (70, 112, 45, 65, 8.4), 10: (87, 124, 46, 70, 9.2), 11: (81, 132, 48, 72, 10.4), 12: (81, 140, 48, 72, 11.1), 15: (92, 148, 58, 87, 13.1), 20: (95, 175, 60, 91, 13.3)},
        'Z': {3: (27, 32, 27, 32, 2.3), 4: (34, 43, 30, 42, 2.5), 5: (42, 57, 36, 52, 2.7), 6: (52, 74, 41, 59, 3.0), 7: (66, 91, 50, 72, 3.4), 8: (72, 104, 59, 85, 3.7), 9: (78, 119, 60, 88, 4.1), 10: (81, 136, 66, 99, 4.5), 11: (90, 141, 69, 104, 4.8), 12: (104, 155, 71, 105, 5.3), 15: (108, 170, 82, 122, 6.2), 20: (83, 165, 100, 152, 7.7)},
    },
    'Diamond': {
        'T': {3: (24, 28, 21, 26, 2.6), 4: (34, 40, 24, 34, 3.3), 5: (43, 57, 29, 41, 4.1), 6: (55, 72, 35, 50, 4.9), 7: (62, 90, 41, 57, 5.9), 8: (69, 106, 43, 62, 6.6), 9: (83, 127, 46, 66, 7.4), 10: (93, 143, 50, 72, 8.2), 11: (101, 157, 58, 81, 8.9), 12: (109, 164, 59, 84, 9.4), 15: (116, 176, 64, 91, 10.5), 20: (134, 189, 76, 103, 12.6)},
        'P': {3: (26, 31, 23, 28, 2.3), 4: (32, 41, 27, 38, 3.3), 5: (41, 53, 30, 44, 4.4), 6: (48, 65, 35, 50, 5.4), 7: (59, 81, 40, 56, 6.5), 8: (66, 99, 44, 63, 7.2), 9: (75, 118, 48, 69, 8.2), 10: (87, 133, 52, 74, 9.4), 11: (88, 148, 60, 83, 10.4), 12: (108, 152, 62, 87, 10.9), 15: (110, 179, 68, 96, 12.4), 20: (142, 181, 74, 99, 16.3)},
        'Z': {3: (28, 32, 27, 32, 2.5), 4: (38, 46, 35, 49, 2.7), 5: (48, 64, 41, 59, 2.9), 6: (56, 78, 48, 68, 3.2), 7: (60, 97, 55, 78, 3.7), 8: (72, 114, 60, 86, 4.2), 9: (85, 136, 68, 97, 4.7), 10: (92, 148, 72, 102, 5), 11: (96, 158, 81, 114, 5.3), 12: (108, 172, 86, 122, 5.7), 15: (108, 179, 94, 133, 6.4), 20: (102, 191, 100, 134, 7.8)},
    },
    'Master': {
        'T': {3: (25, 28, 22, 28, 2.7), 4: (34, 44, 25, 35, 3.3), 5: (45, 59, 31, 42, 3.9), 6: (55, 75, 36, 52, 4.9), 7: (63, 94, 40, 58, 5.9), 8: (76, 115, 42, 62, 6.3), 9: (84, 132, 46, 69, 6.8), 10: (90, 145, 49, 75, 7.4), 11: (104, 156, 52, 81, 7.8), 12: (101, 162, 56, 85, 8.4), 15: (115, 173, 55, 84, 8.8), 20: (110, 196, 70, 109, 10.2)},
        'P': {3: (27, 33, 25, 31, 1.9), 4: (35, 43, 29, 40, 3.2), 5: (43, 57, 35, 48, 4.3), 6: (54, 74, 39, 57, 5.9), 7: (58, 92, 42, 62, 7.3), 8: (72, 112, 48, 70, 8.3), 9: (76, 124, 49, 72, 9.3), 10: (88, 133, 54, 83, 10.1), 11: (96, 148, 56, 87, 11.0), 12: (105, 159, 58, 88, 11.6), 15: (119, 178, 61, 92, 12.2), 20: (123, 152, 78, 121, 14)},
        'Z': {3: (27, 33, 27, 34, 2.5), 4: (36, 48, 34, 48, 2.7), 5: (47, 66, 41, 56, 2.9), 6: (55, 86, 50, 73, 3.3), 7: (69, 103, 55, 80, 3.7), 8: (72, 127, 58, 84, 4.0), 9: (84, 149, 62, 92, 4.5), 10: (89, 163, 69, 105, 5.0), 11: (94, 162, 74, 114, 5.4), 12: (105, 174, 78, 118, 5.7), 15: (113, 184, 81, 124, 6.3), 20: (157, 185, 116, 181, 9.5)},
    },
    'Grandmaster': {
        'T': {3: (26, 30, 23, 28, 2.8), 4: (40, 45, 27, 34, 3.3), 5: (56, 65, 34, 43, 4.2), 6: (71, 85, 41, 52, 5.2), 7: (87, 111, 48, 62, 6.1), 8: (104, 133, 57, 71, 7.2), 9: (109, 158, 64, 79, 8.0), 10: (120, 181, 70, 86, 8.8), 11: (140, 190, 71, 95, 9.3), 12: (143, 196, 71, 97, 9.6), 15: (134, 189, 71, 108, 10.8), 20: (134, 189, 71, 108, 10.8)},
        'P': {3: (30, 34, 27, 32, 1.8), 4: (40, 46, 33, 42, 3.2), 5: (52, 62, 39, 50, 4.3), 6: (67, 78, 47, 60, 6.0), 7: (83, 99, 54, 70, 8.2), 8: (99, 123, 60, 76, 9.5), 9: (107, 145, 64, 79, 10.3), 10: (103, 156, 70, 86, 10.9), 11: (109, 158, 73, 97, 11.8), 12: (128, 173, 72, 98, 12.6), 15: (118, 189, 73, 111, 14.8), 20: (118, 189, 73, 111, 14.8)},
        'Z': {3: (32, 35, 29, 34, 2.8), 4: (46, 52, 39, 50, 2.9), 5: (62, 74, 53, 68, 3.2), 6: (80, 98, 63, 80, 3.7), 7: (98, 127, 73, 95, 4.1), 8: (115, 158, 82, 103, 4.7), 9: (123, 170, 85, 104, 5.0), 10: (126, 175, 95, 116, 5.5), 11: (143, 175, 103, 136, 6.3), 12: (158, 185, 100, 136, 6.6), 15: (150, 197, 113, 172, 8.2), 20: (150, 197, 113, 172, 8.2)},
    },
    'Pro': {
        'T': {3: (26, 29, 23, 29, 2.7), 4: (39, 46, 27, 37, 3.3), 5: (54, 65, 35, 45, 4.2), 6: (70, 84, 43, 57, 5.2), 7: (84, 106, 47, 62, 6.3), 8: (97, 131, 56, 72, 7.1), 9: (103, 154, 61, 80, 7.9), 10: (117, 173, 65, 84, 8.6), 11: (142, 188, 70, 88, 9.1), 12: (137, 193, 73, 93, 9.9), 15: (156, 194, 86, 108, 11.2), 20: (143, 181, 85, 115, 12.6)},
        'P': {3: (31, 34, 27, 33, 2.0), 4: (39, 46, 33, 45, 3.2), 5: (51, 61, 38, 50, 4.1), 6: (63, 80, 47, 62, 5.5), 7: (73, 99, 53, 70, 7.4), 8: (85, 121, 59, 76, 8.6), 9: (98, 139, 63, 83, 9.7), 10: (114, 150, 66, 86, 10.7), 11: (117, 162, 70, 90, 11.5), 12: (127, 175, 76, 98, 12.2), 15: (148, 191, 88, 110, 15.6), 20: (145, 188, 88, 119, 18.5)},
        'Z': {3: (32, 35, 30, 37, 2.7), 4: (46, 53, 41, 55, 2.9), 5: (61, 75, 53, 69, 3.1), 6: (76, 96, 67, 88, 3.6), 7: (95, 125, 71, 94, 4), 8: (110, 151, 81, 104, 4.4), 9: (119, 171, 88, 115, 4.8), 10: (136, 185, 90, 117, 5.2), 11: (149, 194, 94, 120, 5.7), 12: (149, 191, 97, 124, 6.1), 15: (159, 190, 111, 139, 7.8), 20: (177, 196, 116, 157, 11)},
    },
}
# Base timings (start of the town hall, s): (share of games that take it, p25, median, p75).
LEAGUE_BASES = {
    'Bronze': {'T': ((0.884, 354, 450, 526), (0.806, 551, 724, 928), (0.661, 727, 861, 1029)), 'P': ((0.975, 314, 453, 509), (1.0, 520, 750, 825), (0.941, 808, 982, 1083)), 'Z': ((0.977, 196, 282, 342), (0.958, 389, 501, 635), (0.833, 561, 636, 835))},
    'Silver': {'T': ((0.825, 371, 453, 603), (0.762, 563, 697, 936), (0.594, 765, 930, 1087)), 'P': ((0.853, 370, 475, 564), (0.833, 630, 736, 867), (0.611, 741, 903, 1006)), 'Z': ((0.988, 209, 282, 377), (0.933, 399, 509, 642), (0.8, 494, 619, 864))},
    'Gold': {'T': ((0.856, 352, 439, 543), (0.889, 528, 690, 822), (0.63, 657, 798, 932)), 'P': ((0.872, 351, 428, 519), (0.958, 581, 707, 874), (0.667, 743, 883, 1141)), 'Z': ((0.947, 175, 258, 377), (0.945, 385, 486, 614), (0.836, 511, 672, 797))},
    'Platinum': {'T': ((0.917, 289, 349, 439), (0.882, 450, 534, 621), (0.763, 536, 686, 890)), 'P': ((0.94, 324, 393, 466), (0.917, 527, 602, 686), (0.694, 679, 763, 860)), 'Z': ((0.983, 160, 197, 307), (0.963, 357, 435, 529), (0.907, 509, 587, 759))},
    'Diamond': {'T': ((0.946, 266, 332, 417), (0.953, 457, 543, 643), (0.828, 577, 700, 816)), 'P': ((0.97, 304, 385, 469), (0.905, 525, 597, 670), (0.857, 705, 809, 863)), 'Z': ((0.967, 156, 181, 262), (0.949, 367, 449, 541), (0.897, 450, 573, 739))},
    'Master': {'T': ((0.869, 295, 351, 433), (0.897, 511, 606, 763), (0.586, 610, 749, 779)), 'P': ((0.955, 247, 323, 433), (0.759, 526, 617, 730), (0.69, 715, 844, 972)), 'Z': ((0.991, 152, 182, 279), (0.96, 342, 472, 627), (0.8, 475, 560, 703))},
    'Grandmaster': {'T': ((0.93, 250, 295, 359), (0.909, 419, 493, 550), (0.818, 554, 678, 748)), 'P': ((0.98, 243, 266, 303), (1.0, 427, 463, 496), (0.923, 610, 627, 756)), 'Z': ((1.0, 149, 159, 164), (1.0, 329, 373, 414), (1.0, 435, 467, 579))},
    'Pro': {'T': ((0.959, 168, 305, 364), (0.938, 430, 494, 570), (0.854, 584, 641, 718)), 'P': ((0.951, 233, 268, 327), (0.978, 419, 450, 507), (0.933, 540, 612, 653)), 'Z': ((0.977, 148, 159, 184), (1.0, 303, 351, 375), (0.962, 392, 496, 544))},
}
# Weapon/armor upgrade starts (s), all races: share with none by 10:00 and by 14:00, then (share, p25,
# median, p75) of: first upgrade, weapons 1 + armor 1 both going, first level 2, both level 2, first level 3.
LEAGUE_UPGRADES = {
    'Bronze': (0.223, 0.209, (0.866, 299, 381, 480), (0.728, 427, 530, 792), (0.68, 545, 694, 901), (0.466, 591, 727, 951), (0.379, 701, 893, 1212)),
    'Silver': (0.288, 0.138, (0.82, 286, 368, 482), (0.813, 418, 538, 720), (0.703, 539, 659, 815), (0.533, 629, 780, 929), (0.396, 804, 925, 1134)),
    'Gold': (0.241, 0.119, (0.853, 310, 396, 497), (0.859, 418, 551, 709), (0.761, 536, 677, 804), (0.565, 628, 739, 914), (0.446, 746, 863, 974)),
    'Platinum': (0.241, 0.107, (0.86, 325, 400, 499), (0.836, 412, 505, 658), (0.781, 526, 622, 746), (0.596, 581, 710, 828), (0.464, 702, 798, 905)),
    'Diamond': (0.165, 0.067, (0.883, 326, 380, 452), (0.871, 388, 479, 548), (0.839, 516, 601, 662), (0.685, 549, 654, 739), (0.524, 684, 786, 873)),
    'Master': (0.154, 0.081, (0.903, 305, 381, 450), (0.87, 433, 522, 650), (0.806, 496, 580, 670), (0.574, 568, 676, 806), (0.481, 669, 769, 861)),
    'Grandmaster': (0.101, 0.02, (0.922, 326, 365, 415), (0.861, 418, 476, 587), (0.917, 488, 555, 612), (0.639, 558, 617, 749), (0.583, 637, 692, 763)),
    'Pro': (0.099, 0.035, (0.91, 315, 359, 412), (0.882, 393, 463, 577), (0.95, 472, 529, 593), (0.723, 540, 612, 688), (0.765, 636, 707, 763)),
}
# After the first decisive fight: (game over within 2 min, within 5 min, fight winner wins, fight winner
# loses anyway), shares; number of fights.
LEAGUE_CLOSING = {
    'Bronze': (0.427, 0.618, 0.745, 0.255, 110),
    'Silver': (0.434, 0.662, 0.862, 0.138, 145),
    'Gold': (0.454, 0.677, 0.831, 0.169, 130),
    'Platinum': (0.413, 0.616, 0.848, 0.152, 138),
    'Diamond': (0.566, 0.748, 0.862, 0.138, 159),
    'Master': (0.456, 0.649, 0.860, 0.140, 57),
    'Grandmaster': (0.689, 0.867, 0.978, 0.022, 45),
    'Pro': (0.593, 0.780, 0.912, 0.088, 91),
}
# Look-to-act latency (ms, SkillCraft1 2013); the lane's estimates (E): bank trigger (minerals), bank
# delay (s), live worker cap (T/P), close-out move-out delay (s), cheese %, passive one-base %; and
# measured: share of games with no natural by 4:30, all races and (T, P, Z).
LEAGUE_MISC = {
    'Bronze': dict(latency_ms=95.4, bank_trigger=1200, bank_delay=60, alive_cap=58, moveout=45, cheese=10, passive=6, one_base=0.146, one_base_race=(0.184, 0.180, 0.032)),
    'Silver': dict(latency_ms=81.3, bank_trigger=1000, bank_delay=50, alive_cap=56, moveout=40, cheese=14, passive=8, one_base=0.214, one_base_race=(0.298, 0.248, 0.008)),
    'Gold': dict(latency_ms=73.7, bank_trigger=800, bank_delay=40, alive_cap=60, moveout=35, cheese=11, passive=5, one_base=0.151, one_base_race=(0.216, 0.200, 0.025)),
    'Platinum': dict(latency_ms=64.8, bank_trigger=650, bank_delay=30, alive_cap=68, moveout=30, cheese=8, passive=2, one_base=0.093, one_base_race=(0.135, 0.146, 0.010)),
    'Diamond': dict(latency_ms=56.1, bank_trigger=500, bank_delay=20, alive_cap=72, moveout=15, cheese=7, passive=1, one_base=0.077, one_base_race=(0.098, 0.127, 0.018)),
    'Master': dict(latency_ms=48.9, bank_trigger=400, bank_delay=12, alive_cap=74, moveout=12, cheese=7, passive=1, one_base=0.085, one_base_race=(0.121, 0.134, 0.006)),
    'Grandmaster': dict(latency_ms=40.3, bank_trigger=300, bank_delay=8, alive_cap=82, moveout=5, cheese=4, passive=0, one_base=0.035, one_base_race=(0.056, 0.039, 0.000)),
    'Pro': dict(latency_ms=35.4, bank_trigger=250, bank_delay=5, alive_cap=84, moveout=5, cheese=5, passive=0, one_base=0.068, one_base_race=(0.069, 0.102, 0.013)),
}
# Off-standard openings, share of games (measured): Terran Engineering Bay as first tech building, Protoss
# Forge first, Zerg pool before the natural.
LEAGUE_OFFBUILD = {
    'Bronze': dict(T=0.204, P=0.419, Z=0.043),
    'Silver': dict(T=0.224, P=0.411, Z=0.186),
    'Gold': dict(T=0.096, P=0.349, Z=0.156),
    'Platinum': dict(T=0.079, P=0.252, Z=0.091),
    'Diamond': dict(T=0.119, P=0.209, Z=0.110),
    'Master': dict(T=0.138, P=0.184, Z=0.117),
    'Grandmaster': dict(T=0.044, P=0.029, Z=0.015),
    'Pro': dict(T=0.078, P=0.015, Z=0.049),
}
# --- END LEAGUE DATA ---

# ---------------------------------------------------------------------------
# Rank levels. Calibrated against 29 real bronze-gold opponents from PiG's B2GM replays
# (median: 44 workers at 5:50, 106 supply at 8:00; Zerg 5:07 / 108). Gold sits near that
# median, plat a bit above it.
# ---------------------------------------------------------------------------
LEVELS = {
    "gold": dict(
        attention=0.62,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=4.0,   # seconds between macro checks (higher = sloppier)
        army_interval=1.5,    # seconds between army decisions
        game_step=8,
        skip_prod=0.35,       # chance to "forget" unit production on a macro check
        supply_buffer=1,      # how early it makes supply (low = gets supply blocked)
        max_workers=44,
        max_bases=3,
        third_base_time=dict(Z=200, P=400, T=360),  # 3rd base timing (s); bronze-gold medians: Z 3:10, P 6:43, T 8:13
        attack_supply=35,     # army supply needed to move out
        micro=0,              # 0 a-move, 1 stim/siege, 2 focus/bile/retreat, 3 kiting/blink
        upgrade_level=1,
        inject_rate=0.4,     # zerg: share of injects it remembers
        prod_mult=0.6,        # how much production it builds per base
        tank_cap=3,
    ),
    "plat": dict(
        attention=0.75,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=3.0,
        army_interval=1.0,
        game_step=8,
        skip_prod=0.25,
        supply_buffer=2,
        max_workers=50,
        max_bases=3,
        third_base_time=dict(Z=200, P=360, T=320),
        attack_supply=45,
        micro=1,
        upgrade_level=1,
        inject_rate=0.55,
        prod_mult=0.8,
        tank_cap=4,
    ),
    "diamond": dict(
        attention=0.86,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=1.2,
        army_interval=0.5,
        game_step=6,
        skip_prod=0.07,
        supply_buffer=4,
        max_workers=66,
        max_bases=4,
        third_base_time=dict(Z=200, P=320, T=295),
        attack_supply=60,
        micro=2,
        upgrade_level=2,
        inject_rate=0.85,
        prod_mult=1.0,
        tank_cap=6,
    ),
    "masters": dict(
        attention=0.95,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=0.5,
        army_interval=0.25,
        game_step=4,
        skip_prod=0.0,
        supply_buffer=6,
        max_workers=80,       # 4200 MMR Terran reference: 66 SCVs at 7:22, peaked ~88-100
        max_bases=5,
        third_base_time=dict(Z=200, P=300, T=280),
        attack_supply=75,
        micro=3,
        upgrade_level=3,
        inject_rate=1.0,
        prod_mult=1.25,
        tank_cap=8,
    ),
    # Pro/GM: built from 203 pro games on spawningtool (2025-26). Medians: 3rd base Z 3:18,
    # P 4:42, T 5:26; 66 workers ~8:00; average unspent ~350; stim done 6:50, warpgate 4:12,
    # blink 6:38, ling speed 4:03, +1 ranged (Z) 9:09.
    "pro": dict(
        attention=1.0,       # share of macro cycles it pays attention (SCVs, depots, production)
        macro_interval=0.25,
        army_interval=0.15,
        game_step=2,
        skip_prod=0.0,
        supply_buffer=8,
        max_workers=80,
        max_bases=6,
        third_base_time=dict(Z=190, P=280, T=267),
        attack_supply=90,
        micro=3,
        upgrade_level=3,
        inject_rate=1.0,
        prod_mult=1.4,
        tank_cap=10,
    ),
}

# ---------------------------------------------------------------------------
# MMR-based levels. Anchors below are interpolated for any MMR (e.g. "1800").
# Checked against 504 rated ladder games from spawningtool (1500-6500 MMR, 300-MMR bins):
# avg unspent 3:00-8:00 falls from ~730 (1800) to ~330 (6000+); workers at 8:00 rise
# from ~36 to ~60; median 3rd base moves from ~7:00 (1800) to ~4:20 (3900+).
# ---------------------------------------------------------------------------
MMR_ANCHORS = [
    (1500, dict(macro_interval=6.0, army_interval=2.5, game_step=8, skip_prod=0.55, supply_buffer=0,
                max_workers=36, max_bases=2, third_base_time=dict(Z=300, P=480, T=540), attack_supply=30,
                micro=0, upgrade_level=0, inject_rate=0.2, prod_mult=0.5, tank_cap=2, attention=0.5)),
    (2400, LEVELS["gold"]),
    (2900, LEVELS["plat"]),
    (3600, LEVELS["diamond"]),
    (4800, LEVELS["masters"]),
    (6500, LEVELS["pro"]),
]
STEP_KEYS = {"micro", "upgrade_level", "game_step", "max_bases"}


# Median unspent minerals + gas of real 1v1 ladder players by MMR and game minute (earlier crawl, 619
# player-games, 2026). The supply, production and worker curves that used to sit here (25th-60th
# percentile) are replaced by the LEAGUE DATA block.
FLOAT_CURVES = {
    1500: [(3, 349), (4, 442), (5, 606), (6, 839), (7, 1099), (8, 1374), (9, 1569), (10, 1811), (11, 2088), (12, 2219), (13, 2769), (14, 3199)],
    1900: [(3, 317), (4, 402), (5, 551), (6, 763), (7, 999), (8, 1249), (9, 1426), (10, 1646), (11, 1898), (12, 2017), (13, 2517), (14, 2908)],
    2550: [(3, 317), (4, 402), (5, 535), (6, 665), (7, 849), (8, 989), (9, 1113), (10, 1147), (11, 1202), (12, 1325), (13, 1632), (14, 1918)],
    3050: [(3, 301), (4, 368), (5, 493), (6, 611), (7, 763), (8, 915), (9, 1090), (10, 1147), (11, 1202), (12, 1325), (13, 1632), (14, 1918)],
    3600: [(3, 249), (4, 313), (5, 422), (6, 579), (7, 729), (8, 878), (9, 964), (10, 1102), (11, 1202), (12, 1325), (13, 1632), (14, 1918)],
    4200: [(3, 249), (4, 288), (5, 372), (6, 457), (7, 572), (8, 684), (9, 838), (10, 1002), (11, 1168), (12, 1325), (13, 1455), (14, 1461)],
    4900: [(3, 243), (4, 282), (5, 355), (6, 449), (7, 546), (8, 677), (9, 803), (10, 989), (11, 1022), (12, 1090), (13, 1135), (14, 1265)],
    5800: [(3, 207), (4, 268), (5, 355), (6, 419), (7, 482), (8, 569), (9, 668), (10, 791), (11, 1013), (12, 1090), (13, 1135), (14, 1265)],
    6500: [(3, 186), (4, 241), (5, 320), (6, 377), (7, 434), (8, 512), (9, 601), (10, 712), (11, 912), (12, 981), (13, 1022), (14, 1138)],
}


def curve_at(table, mmr: float, t: float, grow: float = 5.0) -> float:
    """Value of a per-minute curve at this MMR and game time (interpolated; grows slowly past 14:00)."""
    minute = max(3.0, t / 60)
    keys = sorted(table)
    mmr = max(keys[0], min(keys[-1], mmr))

    def at(pts):
        if minute <= pts[0][0]:
            return pts[0][1]
        for (m0, v0), (m1, v1) in zip(pts, pts[1:]):
            if m0 <= minute <= m1:
                return v0 + (v1 - v0) * (minute - m0) / (m1 - m0)
        return pts[-1][1] + grow * (minute - pts[-1][0])

    for k0, k1 in zip(keys, keys[1:]):
        if k0 <= mmr <= k1:
            f = (mmr - k0) / (k1 - k0) if k1 > k0 else 0
            return at(table[k0]) * (1 - f) + at(table[k1]) * f
    return at(table[keys[-1]])


def knob(table, x: float) -> float:
    """Value of an (x, value) table at x: interpolated, flat past both ends."""
    if x <= table[0][0]:
        return table[0][1]
    for (m0, v0), (m1, v1) in zip(table, table[1:]):
        if x <= m1:
            return v0 + (v1 - v0) * (x - m0) / (m1 - m0)
    return table[-1][1]


def league_weights(mmr: float) -> list:
    """[(league, weight)]: the one or two leagues whose numbers this MMR uses (LEAGUE_ANCHORS)."""
    a = LEAGUE_ANCHORS
    if mmr <= a[0][1]:
        return [(a[0][0], 1.0)]
    for (l0, m0), (l1, m1) in zip(a, a[1:]):
        if mmr <= m1:
            f = (mmr - m0) / (m1 - m0)
            return [(l0, 1 - f), (l1, f)]
    return [(a[-1][0], 1.0)]


def league_num(mmr: float, fn) -> float:
    """fn(league) blended across the leagues this MMR sits between."""
    return sum(w * fn(lg) for lg, w in league_weights(mmr))


def _monotone(table):
    """Per league and race: minute rows with every column made non-decreasing over the game (the
    late-minute rows only count games still running, so they can dip)."""
    out = {}
    for lg, races in table.items():
        out[lg] = {}
        for race, rows in races.items():
            best, pts = None, []
            for m in sorted(rows):
                v = rows[m]
                best = v if best is None else tuple(max(x, y) for x, y in zip(best, v))
                pts.append((m, best))
            out[lg][race] = pts
    return out


_MACRO_MONO = _monotone(LEAGUE_MACRO)


def macro_row(league: str, race: str, t: float) -> tuple:
    """(supply p25, supply p75, workers trained p25, p75, production mean) at game second t."""
    pts = _MACRO_MONO[league][race]
    minute = t / 60
    if minute <= pts[0][0]:
        return pts[0][1]
    for (m0, v0), (m1, v1) in zip(pts, pts[1:]):
        if minute <= m1:
            f = (minute - m0) / (m1 - m0)
            return tuple(a + (b - a) * f for a, b in zip(v0, v1))
    return pts[-1][1]


def macro_targets(mmr: float, race: str, t: float, u: float) -> tuple:
    """(supply, workers trained, production buildings) a player of this MMR and race aims at, at the
    draw u (0 = the league's 25th percentile game, 1 = its 75th)."""
    sup = wrk = prod = 0.0
    for lg, w in league_weights(mmr):
        s25, s75, w25, w75, pm = macro_row(lg, race, t)
        sup += w * (s25 + u * (s75 - s25))
        wrk += w * (w25 + u * (w75 - w25))
        prod += w * pm
    return sup, wrk, prod + (u - 0.5) * PROD_SPREAD


def draw_macro_u(style: str, rng=random) -> float:
    c = MACRO_CENTRE.get(style, 0.5)
    return max(0.0, min(1.0, c + rng.uniform(-MACRO_SPREAD, MACRO_SPREAD)))


def worker_goal(t: float, trained_target: float, saturation: int, cap: int, consumed: int = 0) -> int:
    """Live workers to aim for: the trained target less the workers real players have lost by now
    (WORKER_LOSS) and, for Zerg, the drones that became buildings; never above its bases (saturation =
    16 per ready base + 3 per ready gas + 4, at least 22) or the cap."""
    alive = trained_target * (1 - knob(WORKER_LOSS, t)) - consumed
    return max(0, int(min(cap, max(22, saturation), alive)))


def bank_trigger(mmr: float) -> tuple:
    """(minerals, seconds): banked once minerals stay above the first for the second (LEAGUE_MISC, E)."""
    return (league_num(mmr, lambda lg: LEAGUE_MISC[lg]["bank_trigger"]),
            league_num(mmr, lambda lg: LEAGUE_MISC[lg]["bank_delay"]))


def bank_state(since, now: float, minerals: float, trigger: float, delay: float):
    """(new since, banked): since = when minerals went above the trigger, or None."""
    if minerals <= trigger:
        return None, False
    since = now if since is None else since
    return since, now - since >= delay


def float_ceiling(mmr: float, t: float) -> float:
    """Minerals + gas above which it always makes army (BANK_CEILING x the real median unspent)."""
    return BANK_CEILING * curve_at(FLOAT_CURVES, mmr, t, grow=150)


def quantile_time(q4: tuple, q: float) -> float:
    """Time at quantile q of a measured timing (share, p25, median, p75): linear through the quartiles,
    extended by the same step past them."""
    _, p25, med, p75 = q4
    pts = [(0.0, p25 - (med - p25)), (0.25, p25), (0.5, med), (0.75, p75), (1.0, p75 + (p75 - med))]
    return knob(pts, max(0.0, min(1.0, q)))


def first_poke_time(q4: tuple, q: float, floor: float = FIRST_POKE_MIN) -> float:
    """quantile_time, but never before `floor`: when the lower tail would reach below it, the lower
    quarter runs evenly from `floor` to p25 instead of piling up at `floor` (the quartiles stay)."""
    _, p25, med, p75 = q4
    if p25 - (med - p25) >= floor:
        return quantile_time(q4, q)
    if p25 <= floor:
        return max(floor, quantile_time(q4, q))
    pts = [(0.0, floor), (0.25, p25), (0.5, med), (0.75, p75), (1.0, p75 + (p75 - med))]
    return knob(pts, max(0.0, min(1.0, q)))


def lapse_mult(h: float) -> float:
    """This game's lapse rate / its league's mean, from the hands draw h (0 = slowest, 1 = fastest): the
    quantile 1 - h of an exponential (mean 1), so most of a league's lapses come from a few games, as
    measured (LAPSE_SPREAD)."""
    if not LAPSE_SPREAD:
        return 1.0
    return max(LAPSE_MULT_MIN, min(LAPSE_MULT_MAX, -math.log(max(1e-3, min(1.0, h)))))


def pick_league(mmr: float, rng=random) -> str:
    """One league for this game's draws, by the MMR's blend weights."""
    r, acc = rng.random(), 0.0
    for lg, w in league_weights(mmr):
        acc += w
        if r <= acc:
            return lg
    return league_weights(mmr)[-1][0]


def draw_upgrade_plan(mmr: float, u: float, rng=random) -> dict:
    """Start times (s) this game for: first, pair1 (+1/+1 both going), lvl2, pair2, lvl3; None = never."""
    none10, none14, first, pair1, lvl2, pair2, lvl3 = LEAGUE_UPGRADES[pick_league(mmr, rng)]
    q = max(0.02, min(0.98, 1 - u + rng.uniform(-UPGRADE_NOISE, UPGRADE_NOISE)))
    r = rng.random()
    if r < none14:
        t1 = rng.uniform(840, 1200)
    elif r < none10:
        t1 = rng.uniform(600, 840)
    else:
        # the measured first-upgrade times include the late starters: use their early part
        t1 = min(600.0, quantile_time(first, q * (1 - none10) / max(first[0], 1e-6)))
    shift = 0.0         # later steps keep their own measured times (which include the late starters),
    #                     only never before the step they need
    plan = dict(first=t1, pair1=None, lvl2=None, pair2=None, lvl3=None)
    if r < none14:
        return plan             # no upgrade before 14:00: in the data those games get no further step
    # shares are of all 15+ minute games: spread over the games that did start by 14:00
    rest = max(1e-6, 1 - none14)
    if rng.random() < min(1.0, pair1[0] / rest):
        plan["pair1"] = max(t1, quantile_time(pair1, q) + shift)
    if rng.random() < min(1.0, lvl2[0] / rest):
        plan["lvl2"] = max(t1 + UPGRADE_GAPS[0], quantile_time(lvl2, q) + shift)
        if plan["pair1"] is not None and rng.random() < min(1.0, pair2[0] * rest / max(lvl2[0] * pair1[0], 1e-6)):
            plan["pair2"] = max(plan["lvl2"], plan["pair1"] + UPGRADE_GAPS[0], quantile_time(pair2, q) + shift)
        if rng.random() < min(1.0, lvl3[0] / max(lvl2[0], 1e-6)):
            plan["lvl3"] = max(plan["lvl2"] + UPGRADE_GAPS[1], quantile_time(lvl3, q) + shift)
    return plan


# The latest a third, fourth and fifth base is due, by level (game seconds). LEAGUE_BASES is measured on
# 2017 ladder games: its Gold Terran takes a third at 7:19 in the median game and 9:03 in a slow one, and
# one game in seven not before 10:00-13:00. People practising against these bots today open from current
# guides (third base around 4:30 for Terran and Protoss, 2:30-3:00 for Zerg), and "the bots do not expand"
# was the standing complaint. So the measured draw still decides who is early, but nobody is later than
# this: a slow game at a level is tens of seconds behind a crisp one, not minutes. (E)
BASE_LATEST = {
    "TP": [(1350, (450, 690, 960)), (2000, (405, 630, 900)), (2520, (360, 570, 840)), (2920, (330, 525, 780)),
           (3680, (300, 480, 720)), (4600, (285, 450, 660)), (5500, (270, 420, 600))],
    "Z": [(1350, (300, 510, 750)), (2000, (285, 480, 720)), (2520, (255, 450, 660)), (2920, (225, 420, 600)),
          (3680, (205, 400, 560)), (4600, (195, 380, 520)), (5500, (180, 360, 480))],
}
EXPAND_ARMY_CLEAR = 14       # no new base where it sees more than EXPAND_ARMY_VALUE of enemy army this close
EXPAND_ARMY_VALUE = 200
ARMY_BEFORE_BASE_S = 15      # short of army with idle production, units come before a due base for this long
BASE_FLOAT = 800             # with this many minerals unspent it takes its next base whatever the clock says
BASE_FLOAT_FROM_S = 240
BASE_LEAD_S = 45             # it starts putting a base's money aside this long before the base is due
ALLIN_HOLD_S = 120           # an all-in stays on two bases this long past the level's latest third, at most


def base_latest(mmr: float, race: str) -> tuple:
    """(third, fourth, fifth): the latest each is due at this level (BASE_LATEST, between its rows)."""
    rows = BASE_LATEST["Z" if race == "Z" else "TP"]
    return tuple(knob([(m, v[i]) for m, v in rows], mmr) for i in range(3))


def draw_base_times(mmr: float, race: str, q: float, rng=random) -> tuple:
    """(third, fourth, fifth) base start times this game (s): LEAGUE_BASES at quantile q, never later
    than the level's BASE_LATEST."""
    plan = LEAGUE_BASES[pick_league(mmr, rng)][race]
    out, prev = [], 0.0
    for q4, late, cap in zip(plan, LATE_BASE, base_latest(mmr, race)):
        t = quantile_time(q4, q) if rng.random() < q4[0] else rng.uniform(*late)
        t = min(max(t, prev + 60), cap)
        out.append(t)
        prev = t
    return tuple(out)


def cheese_chance_for(cfg_chance: float, mmr: float, race: str, style: str) -> float:
    """The level's cheese chance for this race: one-base play is a Terran/Protoss thing (measured)."""
    if style == "cheese":
        return cfg_chance
    pooled = league_num(mmr, lambda lg: LEAGUE_MISC[lg]["one_base"])
    by_race = league_num(mmr, lambda lg: LEAGUE_MISC[lg]["one_base_race"]["TPZ".index(race)])
    return min(0.9, cfg_chance * by_race / max(pooled, 1e-6))


def plan_levels(plan: dict, t: float) -> tuple:
    """(weapons tier, armor tier) the plan has started by game second t."""
    def due(k):
        return plan.get(k) is not None and t >= plan[k]
    w = 1 if due("first") else 0
    a = 1 if due("pair1") else 0
    if w and due("lvl2"):
        w = 2
        if a and due("pair2"):
            a = 2
        if due("lvl3"):
            w = 3
            if a == 2 and t >= plan["lvl3"] + (plan["pair2"] - plan["lvl2"]):
                a = 3
    return w, a


def decisive_win(killed: float, lost: float, enemy_before: float) -> bool:
    """The data lane's decisive fight, in army value it knows: it killed DECISIVE_KILLED+, at least
    DECISIVE_SHARE of what it believed the enemy had, and lost at most DECISIVE_LOSS x what it killed."""
    return (killed >= DECISIVE_KILLED and killed >= DECISIVE_SHARE * max(enemy_before, killed)
            and lost <= DECISIVE_LOSS * killed)


def close_notice(mmr: float) -> float:
    """Chance it goes for the kill after a decisive win: games over within 5 min / fight winner wins."""
    return league_num(mmr, lambda lg: min(1.0, LEAGUE_CLOSING[lg][1] / LEAGUE_CLOSING[lg][2]))


def closing_delay(mmr: float, rng=random) -> float:
    """Seconds from noticing the won game to moving out (LEAGUE_MISC moveout, E) x 0.5-1.5."""
    return league_num(mmr, lambda lg: LEAGUE_MISC[lg]["moveout"]) * rng.uniform(0.5, 1.5)


def clearly_ahead(mine: float, enemy_seen: float, won_fight: bool, lead: float,
                  army_supply: float, min_supply: float, after_fight: float = CLOSE_AFTER_FIGHT):
    """Why this player thinks it has the game in hand, or None. mine = its army value, enemy_seen =
    value of the enemy army as it reads it (only what its units saw lately and did not see die).
    won_fight: a decisive win it decided to act on; lead: the no-fight multiple."""
    if army_supply < min_supply:
        return None
    if won_fight and mine >= after_fight * enemy_seen:
        return "won a fight"
    if enemy_seen >= LEAD_MIN_SEEN and mine >= (lead + LEAD_NO_FIGHT) * enemy_seen:
        return "much bigger army"
    return None


def should_fall_back(mine_here: float, enemy_here: float, wave: float, enemy_seen: float, fight_ratio: float):
    """While closing: why to turn around, or None. *_here = within the fight, as this player reads it."""
    if enemy_here > 0 and enemy_here > fight_ratio * mine_here:
        return "met a bigger army, pulling back"
    if enemy_seen > CLOSE_ABORT * wave:
        return "enemy army bigger than it thought, pulling back"
    return None


# What static defense is worth to an army walking into it (only counted on a closing push).
STATIC_VALUE = {"PHOTONCANNON": 150, "SHIELDBATTERY": 100, "BUNKER": 300, "SPINECRAWLER": 150,
                "PLANETARYFORTRESS": 550}


# League bounds, US ladder season 69 (SC2Pulse, 2026-11): EU is the same up to Platinum, then 3160 /
# 4400 / 5157; Korea runs 300-500 higher. Grandmaster is the top 200 of a region, not an MMR line: above
# Master's top it is called Grandmaster here.
LEAGUE_BOUNDS = [(1680, "Bronze"), (2320, "Silver"), (2720, "Gold"), (3120, "Platinum"),
                 (4240, "Diamond"), (4954, "Masters")]


def league_for(mmr: int) -> str:
    """League for a given MMR (US season 69 bounds; varies by region and season)."""
    for top, name in LEAGUE_BOUNDS:
        if mmr < top:
            return name
    return "Grandmaster"


def make_level(mmr: float) -> dict:
    mmr = max(MMR_ANCHORS[0][0], min(MMR_ANCHORS[-1][0], mmr))
    for (m0, c0), (m1, c1) in zip(MMR_ANCHORS, MMR_ANCHORS[1:]):
        if m0 <= mmr <= m1:
            t = (mmr - m0) / (m1 - m0) if m1 > m0 else 0
            out = {}
            for k, v0 in c0.items():
                v1 = c1[k]
                if isinstance(v0, dict):
                    out[k] = {r: v0[r] + (v1[r] - v0[r]) * t for r in v0}
                elif k in STEP_KEYS:
                    out[k] = v0 if t < 0.5 else v1
                else:
                    val = v0 + (v1 - v0) * t
                    out[k] = int(round(val)) if isinstance(v0, int) and isinstance(v1, int) else val
            return out
    return dict(MMR_ANCHORS[-1][1])


NAMED_MMR = {"gold": 2400, "plat": 2900, "diamond": 3600, "masters": 4800, "pro": 6500}


def add_decision_tiers(cfg: dict, mmr: float) -> dict:
    """Decision-making that switches on with MMR - this is what separates the top bots."""
    cfg = dict(cfg)
    cfg["mmr"] = mmr
    cfg["scout"] = mmr >= 4200          # replaced per game in KuroBot.__init__ (SCOUT_CHANCE)
    cfg["react"] = mmr >= 4200          # replaced per game in KuroBot.__init__ (REACT_CHANCE)
    cfg["regroup"] = mmr >= 4500        # gathers the army before engaging instead of trickling in
    cfg["multiprong"] = mmr >= 4800     # splits off a harass squad while the main army attacks
    cfg["deny"] = mmr >= 5400           # hunts new enemy bases even when not attacking
    cfg["rescout_every"] = 120 if mmr >= 5400 else 0
    # How bad a fight has to look before it pulls back (lower = smarter about fights)
    cfg["fight_ratio"] = 1.6 if mmr < 4200 else (1.4 if mmr < 4800 else (1.25 if mmr < 5700 else 1.15))
    cfg["harass_size"] = 6 if mmr < 5400 else 8
    # How long it takes this player to notice something and change what the army is doing (seconds),
    # and how far off its read of a fight can be. A gold player does not turn the whole army around
    # the instant something shows up, and does not size up a fight exactly; a pro nearly does.
    # decide: the measured look-to-act latency of its league (SkillCraft1: Bronze 95 ms ... Pro 35 ms, a
    # 2.7x spread) scaled so a pro takes DECIDE_PRO_S. It used to run 9.0 s to 0.3 s (30x). Low ranks are
    # slow because they look elsewhere, not because they react slowly: that part is the attention
    # lapses (LAPSES; noticed_threats and track_harassment wait for a lapse to end).
    pro_latency = LEAGUE_MISC["Pro"]["latency_ms"]
    cfg["decide"] = DECIDE_PRO_S * league_num(mmr, lambda lg: LEAGUE_MISC[lg]["latency_ms"]) / pro_latency
    pts = [(1500, 0.45), (2400, 0.35), (2900, 0.28), (3600, 0.18), (4800, 0.08), (6500, 0.03)]
    cfg["misjudge"] = knob(pts, mmr)
    # Workers can't grow faster than real players at this MMR (rated replays, workers at 8:00:
    # ~39 below 2800, ~48 plat, ~54 diamond, ~56 at 4800+; pros faster). Workers per minute after 12:
    rate_table = [(1500, 3.4), (2400, 3.8), (3000, 4.8), (3600, 5.4), (4800, 5.9), (6500, 7.0)]
    rate = rate_table[-1][1]
    for (m0, r0), (m1, r1) in zip(rate_table, rate_table[1:]):
        if m0 <= mmr <= m1:
            rate = r0 + (r1 - r0) * (mmr - m0) / (m1 - m0)
            break
    if mmr < rate_table[0][0]:
        rate = rate_table[0][1]
    cfg["worker_rate"] = rate
    # Cheese openers: the league's one-base share x its cheese part (see the knobs; the race is applied
    # in pick_cheese, when it is known).
    cfg["cheese_chance"] = league_num(mmr, lambda lg: LEAGUE_MISC[lg]["one_base"] * LEAGUE_MISC[lg]["cheese"]
                                      / max(1, LEAGUE_MISC[lg]["cheese"] + LEAGUE_MISC[lg]["passive"]))
    return cfg


AIR_THREATS = {
    T.STARGATE, T.SPIRE, T.ORACLE, T.VOIDRAY, T.PHOENIX, T.TEMPEST, T.CARRIER, T.BANSHEE,
    T.LIBERATOR, T.BATTLECRUISER, T.MUTALISK, T.CORRUPTOR, T.BROODLORD,
}
CLOAK_THREATS = {T.DARKSHRINE, T.DARKTEMPLAR, T.LURKERDENMP, T.LURKERMP, T.LURKERMPBURROWED, T.BANSHEE}
TOWNHALLS = {T.COMMANDCENTER, T.ORBITALCOMMAND, T.PLANETARYFORTRESS, T.COMMANDCENTERFLYING,
             T.ORBITALCOMMANDFLYING, T.HATCHERY, T.LAIR, T.HIVE, T.NEXUS}
# Terran lift-off: ground type -> (flying type, lift ability, land ability)
LIFTABLE = {
    T.BARRACKS: (T.BARRACKSFLYING, A.LIFT_BARRACKS, A.LAND_BARRACKS),
    T.FACTORY: (T.FACTORYFLYING, A.LIFT_FACTORY, A.LAND_FACTORY),
    T.STARPORT: (T.STARPORTFLYING, A.LIFT_STARPORT, A.LAND_STARPORT),
    T.COMMANDCENTER: (T.COMMANDCENTERFLYING, A.LIFT_COMMANDCENTER, A.LAND_COMMANDCENTER),
    T.ORBITALCOMMAND: (T.ORBITALCOMMANDFLYING, A.LIFT_ORBITALCOMMAND, A.LAND_ORBITALCOMMAND),
}
FLYING_TO_GROUND = {v[0]: k for k, v in LIFTABLE.items()}
HARASS_TYPES = {T.MARINE, T.HELLION, T.ZERGLING, T.ROACH, T.ADEPT, T.STALKER, T.ZEALOT}

WORKERS = {T.SCV, T.PROBE, T.DRONE, T.MULE}
NON_ARMY = WORKERS | {
    T.OVERLORD, T.OVERLORDCOCOON, T.OVERSEER, T.LARVA, T.EGG, T.QUEEN,
    T.MEDIVAC, T.OBSERVER, T.BANELINGCOCOON, T.RAVAGERCOCOON,
    T.TRANSPORTOVERLORDCOCOON, T.OVERLORDTRANSPORT,
}
SUPPORT = {T.MEDIVAC, T.OBSERVER, T.OVERSEER}
IGNORE_ENEMY = {T.LARVA, T.EGG, T.ADEPTPHASESHIFT, T.OVERLORD, T.OVERLORDCOCOON}


# ---------------------------------------------------------------------------
# Personalities. A profile (dict) makes two bots at the same MMR play and talk differently:
#   style   standard | macro | allin | turtle | harass | cheese | timing
#   manner  friendly | neutral | quiet | salty | toxic | meme | tryhard   (how it chats)
#   talk    0..1  how much it types
#   panic   0..1  how badly it overreacts to drops / harassment
#   tilt    0..1  how much losing a fight wrecks its macro afterwards
#   gg      normal | early | never | ragequit
#   lines   optional {event: [text, ...]} to override the built-in chat lines
# ---------------------------------------------------------------------------
STYLES = ("standard", "macro", "allin", "turtle", "harass", "cheese", "timing")

CHAT = {
    "greet": {
        "friendly": ["glhf", "gl hf!", "hey gl hf", "glhf :)", "good luck have fun", "hi glhf", "gl hf have a good one"],
        "neutral": ["glhf", "gl hf", "gl", "hf", "glhf"],
        "quiet": ["gl"],
        "salty": ["gl", "glhf i guess", "hf"],
        "toxic": ["gl u will need it", "hf losing", "glhf", "this will be quick"],
        "meme": ["glhf dont cheese pls", "gl hf may the best apm win", "hello fellow gamer", "glhf no rush 20 min", "gl hf i havent slept"],
        "tryhard": ["glhf", "gl hf", "gl"],
    },
    "greet_reply": {
        "friendly": ["u2!", "you too :)", "glhf u2", "thx u2"],
        "neutral": ["u2", "glhf", "hf"],
        "quiet": ["u2"],
        "salty": ["u2", "ya"],
        "toxic": ["sure", "u2 i guess"],
        "meme": ["u2 comrade", "ty ty u2", "glhf to you too sir"],
        "tryhard": ["u2", "glhf"],
    },
    "cheesed": {
        "friendly": ["oh no", "ah a rush haha", "not ready for this lol", "spicy"],
        "neutral": ["really", "ok then", "hm", "of course"],
        "quiet": ["..."],
        "salty": ["really?", "cheese. cool.", "every game man", "so original", "learn to macro", "wow"],
        "toxic": ["cheeser lol", "cant play a real game huh", "typical", "get a real build"],
        "meme": ["sir this is a wendys", "who hurt you", "bold strategy", "my poor workers", "why are you like this"],
        "tryhard": ["k", "scouted", "ok"],
    },
    "won_fight": {
        "friendly": ["wp", "close fight", "phew"],
        "neutral": ["nice", "gf"],
        "quiet": [],
        "salty": ["finally", "about time"],
        "toxic": ["lol", "ez fight", "nice army", "?", "u ok?"],
        "meme": ["calculated", "outplayed", "big brain time", "thats a spicy meatball"],
        "tryhard": [],
    },
    "lost_fight": {
        "friendly": ["nice fight", "wp", "oof", "well played that hurt"],
        "neutral": ["oof", "wp", "hm"],
        "quiet": [],
        "salty": ["wow", "how", "that unit is so broken", "sure ok", "unreal", "lucky", "i misclicked"],
        "toxic": ["lucky", "ur race is a joke", "a-move hero", "nice imba race", "zzz"],
        "meme": ["pain", "my army :(", "i should have stayed in bed", "f", "that was my whole paycheck"],
        "tryhard": ["nice", "wp"],
    },
    "harassed": {
        "friendly": ["nice drop", "ah my workers", "good harass"],
        "neutral": ["ugh", "nice", "annoying"],
        "quiet": [],
        "salty": ["so annoying", "stop", "fight me like a man", "bruh", "omg"],
        "toxic": ["rat", "coward play", "cant fight straight up?", "so cringe"],
        "meme": ["not the workers", "they had families", "my economy has left the chat", "sneaky sneaky"],
        "tryhard": [],
    },
    "long_game": {
        "friendly": ["long game haha", "good game so far", "this is a fun one"],
        "neutral": ["long one"],
        "quiet": [],
        "salty": ["just end it", "how is this still going"],
        "toxic": ["u still here?", "just leave already"],
        "meme": ["i have work in the morning", "we are getting old in here", "is this a bo1 or a marriage"],
        "tryhard": [],
    },
    "gg_lose": {
        "friendly": ["gg wp", "gg", "ggwp!", "gg well played", "gg nice game", "gg that was fun"],
        "neutral": ["gg", "gg", "gg wp", "g"],
        "quiet": ["gg", "g"],
        "salty": ["gg", "g", "gg i guess", "ok gg", "lucky. gg", "sure gg", "whatever gg"],
        "toxic": ["g", "imba", "nice race", "ez game ez life", "lucky", "enjoy ur free win"],
        "meme": ["gg my hands are cold", "gg i blame lag", "gg my cat was on the keyboard", "gg go next", "gg no re"],
        "tryhard": ["gg", "gg wp"],
    },
    "gg_reply": {
        "friendly": ["gg wp!", "gg thanks", "gg :)"],
        "neutral": ["gg", "gg wp"],
        "quiet": ["gg"],
        "salty": ["gg"],
        "toxic": ["ez", "gg ez", "lol gg", "too easy"],
        "meme": ["gg go next", "gg ez clap", "gg wp fellow gamer"],
        "tryhard": ["gg"],
    },
    "bm_reply": {
        "friendly": ["no need for that", "be nice :)", "lol ok"],
        "neutral": ["ok", "lol", "sure"],
        "quiet": [],
        "salty": ["shut up", "ok buddy", "sure thing champ", "says the guy at this mmr"],
        "toxic": ["cry", "mad?", "stay mad", "lol ok kid", "check the score"],
        "meme": ["sir please", "this is a christian server", "reported for emotional damage"],
        "tryhard": [],
    },
    "rage": {
        "friendly": ["ah i messed that up badly, gg", "sorry, threw that one. gg", "gg i misclicked everything"],
        "neutral": ["gg", "nope", "g", "im done"],
        "quiet": ["g"],
        "salty": ["ffs", "im done", "nope", "whatever", "not today", "this game man", "of course", "unreal. bye"],
        "toxic": ["ffs", "trash game", "waste of time", "enjoy the free win", "bye"],
        "meme": ["alt f4 time", "i choose sleep", "skill issue (mine)", "uninstalling brb", "that was embarrassing bye"],
        "tryhard": ["gg", "bad opener gg"],
    },
    "oops": {
        "friendly": ["sorry wrong race, gg", "ah sorry i have to go, gg", "sry gtg"],
        "neutral": ["gtg sorry", "wrong race", "sry gtg"],
        "quiet": ["gtg"],
        "salty": ["wrong race ffs", "gtg"],
        "toxic": ["cba", "gtg"],
        "meme": ["mom says dinner", "my cat unplugged something brb forever", "wrong race lol"],
        "tryhard": ["wrong hotkeys, sorry gg", "gtg"],
    },
    "question": {
        "friendly": ["?", "haha"],
        "neutral": ["?"],
        "quiet": [],
        "salty": ["?", "what"],
        "toxic": ["?", "??"],
        "meme": ["?", "indeed", "yes"],
        "tryhard": [],
    },
}
TALK_LIMIT = [(0.15, 1), (0.4, 3), (0.7, 5), (1.01, 8)]     # talk -> max messages per game
BM_WORDS = ("ez", "noob", "trash", "bad", "garbage", "bot", "l2p", "lol", "dog", "suck", "terrible", "boosted")
GREET_WORDS = ("glhf", "gl hf", "gl", "hf", "good luck", "have fun", "hello", "hi", "hey")


def default_profile(mmr: float = 3000) -> dict:
    return dict(name="KuroBot", style="standard", manner="neutral", talk=0.3, panic=0.4, tilt=0.3, gg="normal")


def hopeless(t, workers, peak_workers, minerals, army_supply, mine, seen) -> bool:
    """True when any player would call the game over: the economy is gone and the enemy army it has
    seen in the last 90 seconds is clearly bigger than its own. Used at every rank."""
    if t < 360:
        return False
    # Economy wiped out (had a real one, now a handful of workers) and outgunned.
    if workers <= 8 and peak_workers >= 30 and minerals < 1500 and seen > 1.2 * max(1, mine):
        return True
    # Few workers, no money to rebuild, clearly outgunned.
    if workers <= 8 and minerals < 500 and seen > 1.5 * max(1, mine):
        return True
    # No army left, nothing banked, and a real army is on the way.
    if workers <= 12 and army_supply < 10 and minerals < 500 and seen > 1500:
        return True
    return False


class KnownAbilities(dict):
    """The library's ability table, with a blank entry for a number it has never heard of. A newer game patch
    gives units orders the library does not list (4438, 4449 in games of 10-13 Dec 2026), and reading any such
    unit's orders raised KeyError: that look's building, training and worker moves were all skipped."""

    def __init__(self, game_data):
        super().__init__(game_data.abilities)
        self.game_data = game_data

    def __missing__(self, ability_id):
        data = self[ability_id] = AbilityData(self.game_data, data_pb2.AbilityData(ability_id=ability_id))
        return data                     # its id reads as AbilityId.NULL_NULL


class KuroBot(BotAI):
    def __init__(self, level: str = "plat", profile: dict | None = None):
        super().__init__()
        self.profile = default_profile()
        self.profile.update(profile or {})
        if self.profile.get("morningstar") is True:
            # Playing strength is independent of the persistent ladder rating.
            level = "pro"
            self.profile.update(style="standard", manner="neutral", panic=0., tilt=0.,
                                gg="never", talk=0.65, lines={
                "greet": ["I fell once. I learned to fly on the way down.", "The dawn is mine. The first move is yours."],
                "greet_reply": ["Good luck. Even stars can fall."],
                "won_fight": ["Pride is a costly thing. I should know."],
                "lost_fight": ["A little rebellion. I approve."],
                "cheesed": ["You would storm the gates already?"],
                "harassed": ["A tempting distraction."],
                "long_game": ["We have until the last star burns out."],
                "bm_reply": ["I have heard worse from angels."],
                "question": ["Free will. What will you do with it?"],
                "gg_reply": ["Well fought. Until the next dawn."],
            })
        if self.profile.get("style") not in STYLES:
            self.profile["style"] = "standard"
        if self.profile.get("manner") not in CHAT["greet"]:
            self.profile["manner"] = "neutral"
        level = str(level).strip().lower()
        if level in LEVELS:
            self.level_name = level
            self.cfg = add_decision_tiers(LEVELS[level], NAMED_MMR[level])
        elif level.isdigit():
            self.level_name = f"{level} MMR ({league_for(int(level))})"
            self.cfg = add_decision_tiers(make_level(int(level)), int(level))
        else:
            self.level_name = "plat"
            self.cfg = add_decision_tiers(LEVELS["plat"], NAMED_MMR["plat"])
        self.seen_enemy_types = set()
        # scouting: a per-game roll by league (SCOUT_CHANCE), not a cliff at 4200
        self.cfg["scout"] = random.random() < league_num(self.cfg["mmr"], lambda lg: SCOUT_CHANCE[lg])
        self.scout_times = [random.uniform(*SCOUT_WINDOW), 330]
        self.cfg["react"] = random.random() < knob(REACT_CHANCE, self.cfg["mmr"])
        self.hidden_hits = []           # (time, position) of hits from something it cannot see
        self.cloak_suspected = False
        self.scan_at = None             # when it gets round to scanning the spot
        self.last_scan = -99.0
        self.chaser_tag = None          # the one worker chasing an enemy scout
        # first poke this game (FIRST_ATTACK): when, or None (no attack order before the main army moves out)
        share, p25, med, p75 = FIRST_ATTACK[pick_league(self.cfg["mmr"])]
        self.next_poke_at = (first_poke_time((share, p25, med, p75), random.random())
                             if random.random() < share else None)
        self.last_wave_t = None         # start of the last attack wave (WAVE_GAP)
        # (poke_until, not poke_end: poke_end belongs to the legacy gateway poke and ends a main attack)
        self.poke_tags, self.poke_start, self.poke_until, self.poke_target = set(), 0, 0.0, None
        self.pokes = 0
        self.next_scout = 0
        self.harass_tags = set()
        self.harass_target = None
        self.early_rush = False
        self.last_macro = -99.0
        self.last_army = -99.0
        self.last_distribute = -99.0
        self.idle_since = {}
        self.gas_short_since = {}   # gas building tag -> when it was first seen short of workers
        self.worker_born = {}
        self.attacking = False
        self.attack_threshold = self.cfg["attack_supply"]
        self.addon_tries = {}
        self.addon_last = {}
        self.addon_checked = {}   # attempts already checked for a blocked pad, by tag
        self.lift_issued_at = {}  # a lift does not change the observed unit until a later frame
        self.lift_reason = {}   # tag -> "relocate" | "escape"
        self.lift_home = {}     # tag -> where it stood before an escape lift
        self.land_order_time = {}
        self.trade_hold_until = -1.0
        self.exp_shut = {}      # base spot no worker can walk to -> when to ask again
        self.land_spots = {}    # flying building tag -> where it was told to land
        self.scout_targets = []
        self.unchecked_starts = []
        self.scouted_sites = {}  # last visible grounded structure type by position, never a live Unit
        self.observed_race = Race.Random
        self.order_times = {}
        self.lair_time = -999.0
        self.build_progress = {}    # tag -> (progress, time last seen moving)
        self.wave_tags = set()      # units in the current attack wave
        self.wave_start = 1.0
        self.cheese = None          # active cheese opener, or None
        self.cheese_picked = False
        self.cheese_worker = None
        self.cheese_spot = None
        self.log_path = self.profile.get("log_dir") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
        # Replays: every command also selects its units (selection boxes show in the replay like a human's)
        self.raw_affects_selection = True
        self.cam_events = []        # (time, position) of things it just did, for the camera
        self.last_cam = -99.0
        self.cam_cycle = 0
        # --- personality state ---
        # live-worker cap of its league (LEAGUE_MISC, E); styles move it below
        self.cfg["max_workers"] = int(round(league_num(self.cfg["mmr"], lambda lg: LEAGUE_MISC[lg]["alive_cap"])))
        self.cfg["max_bases"] = max(self.cfg["max_bases"], int(knob(MAX_BASES_FLOOR, self.cfg["mmr"])))
        self.apply_style()
        self.macro_u = draw_macro_u(self.profile["style"])     # this game's place in its league's range
        self.hands_u = max(0.0, min(1.0, self.macro_u + random.uniform(-0.15, 0.15)))   # APM draw (APM_BANDS)
        self.upgrade_plan = draw_upgrade_plan(self.cfg["mmr"], self.macro_u)
        # attention lapses (LAPSES): the first one falls due at a random time like every later one
        self.lapse_until, self.lapses, self.lapse_total, self.lapse_dropped, self.lapse_look = -1.0, [], 0.0, 0, -99.0
        self.next_lapse_at = (random.expovariate(self.lapse_rate()[0]) if LAPSES_ON and self.lapse_rate()[0] > 0
                              else None)
        self.last_damage_at = -999.0
        self.lapse_alerted = False
        self.last_alarm = -999.0                            # LAPSE_CALM_S
        self.lapse_queue_due = self.lapse_queueing = False  # LAPSE_QUEUE
        # saving for the next base (SAVE_FOR_BASE) and the minerals held for it this macro check
        self.save_since, self.save_look, self.save_pause_until, self.held_minerals = None, -99.0, -1.0, 0
        self.exp_ordered = False
        self.base_q = max(0.02, min(0.98, 1 - self.macro_u + random.uniform(-BASE_NOISE, BASE_NOISE)))
        self.base_times = None          # drawn once the race is known (Random)
        self.opener_i = 0               # next step of the opening build order (OPENERS)
        self.opener_over = False
        self.opener_ready = None        # when the current step first became possible (for OPENER_SLACK)
        self.opener_tried = -99.0
        self.opener_hold = False        # the natural is next and due: no units until it is down
        self.offbuild = False           # off-standard opening (LEAGUE_OFFBUILD), drawn with the cheese pick
        self.bank_since = None
        self.banked = self.banked_big = False
        self.attack_threshold = self.cfg["attack_supply"]
        self.base_attention = self.cfg.get("attention", 1.0)
        self.tilt = 0.0                 # 0..1, rises after lost fights, fades over a few minutes
        self.tilt_t = 0.0
        self.chat_queue = []            # (time to send, text)
        self.chat_sent = 0
        self.chat_last = -99.0
        self.chat_seen = 0              # how many chat messages from the game we already read
        self.chat_events = set()        # one-off events already commented on
        self.typing_until = -1.0
        self.greeted = False
        self.incident = None            # current harassment incident: dict(start, noticed_at, reaction, ...)
        self.incident_end = -99.0
        self.waves_failed = 0
        self.lost_since = None          # when the "game is lost" condition first became true
        self.samples = []               # one snapshot every 10 game seconds, for the score screen
        self.sample_t = -99.0
        self.result = None
        self.workers_prev = (0.0, 12)
        self.kills_prev = (0.0, 0, 0)
        # --- closing out a won game (see the knobs at the top of the file) ---
        self.enemy_army_seen = {}       # enemy army unit tag -> (value, when last seen)
        self.fight_log = []             # (time, army value killed, army value lost), last FIGHT_WINDOW seconds
        self.fight_t = -99.0
        self.won_fight_at = -999.0
        self.closing = False            # the current attack is a push to end the game
        self.close_at = None            # when it will act on the lead it has noticed
        self.close_block_until = 0.0    # no new closing push before this (it just had to turn around)
        self.close_roll = False         # acting on the last decisive win (rolled once per win)
        self.big_army_look = 0.0        # next look at "much bigger army" without a fight
        self.big_army_ok_until = -1.0

        if self.profile.get("morningstar") is True:
            self.cfg.update(morningstar=True, scout=True, rescout_every=65, misjudge=0.,
                            decide=0.1, cheese_chance=0., max_workers=80,
                            macro_interval=0.22, army_interval=0.13)
            self.next_lapse_at = None
            self.scout_times = [110, 245]
            self.next_poke_at = 205
            self.macro_u = self.hands_u = 1.
            self.base_q = 0.12
            self.upgrade_plan = dict(first=260, pair1=300, lvl2=380, pair2=420, lvl3=520)

    # ------------------------------------------------------------------ personality
    def apply_style(self):
        """Bend the level's numbers toward this bot's playstyle. The supply/worker/production curves
        still hold it to what real players at its MMR manage, so style changes shape, not strength."""
        cfg, style = self.cfg, self.profile["style"]
        cfg["third_base_time"] = dict(cfg["third_base_time"])
        self.worker_mult = 1.0
        self.harass_always = False
        self.turtle = False
        if style == "macro":
            cfg["max_bases"] += 1           # (earlier bases come from the higher macro draw)
            cfg["max_workers"] += 6         # (and a higher macro draw, MACRO_CENTRE)
            cfg["attack_supply"] = int(cfg["attack_supply"] * 1.35)
            cfg["cheese_chance"] = 0.0
            self.worker_mult = 1.07
        elif style == "allin":
            self.allin_bases = cfg["max_bases"]
            cfg["max_bases"] = 2            # until its first attack is over or allin_over() says time is up
            cfg["max_workers"] = min(cfg["max_workers"], 40)
            cfg["attack_supply"] = max(16, int(cfg["attack_supply"] * 0.7))
            cfg["cheese_chance"] = min(0.5, cfg["cheese_chance"] * 1.5)
            self.worker_mult = 0.92
        elif style == "turtle":
            cfg["attack_supply"] = int(cfg["attack_supply"] * 1.6)
            cfg["cheese_chance"] = 0.0
            self.turtle = True
        elif style == "harass":
            self.harass_always = cfg["mmr"] >= 2200
            cfg["harass_size"] = 4 if cfg["mmr"] < 3600 else 6
        elif style == "cheese":
            cfg["cheese_chance"] = 0.8
        elif style == "timing":
            cfg["attack_supply"] = max(16, int(cfg["attack_supply"] * 0.85))

    def update_mood(self):
        """Attention right now = the level's attention, cut by tilt, by typing, and by being harassed."""
        if self.cfg.get("morningstar"):
            self.tilt = 0.
            return
        dt = max(0.0, self.time - self.tilt_t)
        self.tilt_t = self.time
        self.tilt = max(0.0, self.tilt - dt / 150.0)       # a full tilt fades in ~2.5 minutes
        mult = 1.0 - 0.45 * self.tilt
        if self.incident and self.incident.get("noticed"):
            # defending a drop eats attention: a lot at low ranks, barely any at the top
            mult *= 0.55 + 0.45 * self.base_attention
        elif self.time - self.last_damage_at < 5.0:
            # Fighting draws the eye away from macro for a few seconds. Fade
            # smoothly; do not stack with raid distraction or delay defense.
            focus = 1.0 - (self.time - self.last_damage_at) / 5.0
            mult *= 1.0 - focus * (0.02 + 0.20 * (1.0 - self.base_attention))
        self.cfg["attention"] = max(0.15, self.base_attention * mult)

    def chat_line(self, event: str):
        lines = (self.profile.get("lines") or {}).get(event)
        if not lines:
            lines = CHAT.get(event, {}).get(self.profile["manner"], [])
        return random.choice(lines) if lines else None

    def say(self, event: str, chance: float = 1.0, delay=(1.5, 5.0), once: bool = True, force: bool = False):
        """Queue a chat line for something that just happened. Rate-limited by how talkative it is."""
        if once and event in self.chat_events:
            return
        if once:
            self.chat_events.add(event)
        talk = float(self.profile.get("talk", 0.3))
        limit = next(n for cap, n in TALK_LIMIT if talk < cap)
        if not force:
            if self.chat_sent + len(self.chat_queue) >= limit:
                return
            if random.random() > chance * (0.35 + talk):
                return
            if self.time - self.chat_last < 12:
                return
        text = self.chat_line(event)
        if text:
            self.chat_queue.append((self.time + random.uniform(*delay), text))

    async def run_chat(self):
        # read what the other player typed and answer like a person would
        try:
            for msg in self.state.chat:
                if msg.player_id == self.player_id:
                    continue
                text = msg.message.strip().lower()
                words = set(text.replace("!", " ").replace(".", " ").replace("?", " ").split())
                if not self.greeted and self.time < 90 and (words & set(GREET_WORDS) or text in GREET_WORDS):
                    self.greeted = True
                    self.chat_queue = [q for q in self.chat_queue if q[1] not in CHAT["greet"][self.profile["manner"]]]
                    self.say("greet_reply", chance=1.6, delay=(1.0, 3.0), once=False, force=random.random() < 0.8)
                elif words & {"gg", "ggwp", "ggs"} and self.time > 120:
                    self.say("gg_reply", chance=1.6, delay=(0.3, 1.2), force=True)
                elif words & set(BM_WORDS):
                    self.say("bm_reply", chance=1.2, delay=(2.0, 5.0))
                elif text in ("?", "??", "???"):
                    self.say("question", chance=0.8)
        except Exception:
            pass
        if self.chat_queue and self.time >= self.chat_queue[0][0]:
            _, text = self.chat_queue.pop(0)
            self.chat_sent += 1
            self.chat_last = self.time
            # people stop macroing while they type
            self.typing_until = self.time + 0.6 + 0.14 * len(text) * (1.6 - self.base_attention)
            await self.chat_send(text)

    def watch_game_events(self):
        """Things a person would react to: getting rushed, a fight won or lost, workers dying to harassment."""
        t = self.time
        if not self.greeted and "greet" not in self.chat_events and t > 1:
            self.say("greet", chance=1.5, delay=(1.0, 7.0))
        # early rush / proxy / cannons at home
        if t < 270 and "cheesed" not in self.chat_events:
            near = self.threats_near_bases()
            army_near = near.filter(lambda e: e.type_id not in WORKERS).amount
            proxies = self.enemy_structures.filter(lambda s: s.distance_to(self.start_location) < 45).amount
            if army_near >= 4 or (proxies and t < 240) or (near.of_type(WORKERS).amount >= 5):
                self.say("cheesed", chance=1.1, delay=(2.0, 8.0))
        # fights, from the score: value killed vs value lost over the last 25 seconds
        try:
            sc = self.state.score
            killed = sc.killed_minerals_army + sc.killed_vespene_army
            lost = sc.lost_minerals_army + sc.lost_vespene_army
        except Exception:
            killed = lost = 0
        pt, pk, pl = self.kills_prev
        if t - pt >= 25:
            dk, dl = killed - pk, lost - pl
            self.kills_prev = (t, killed, lost)
            big = 500 + 0.25 * self.cfg.get("mmr", 3000)
            if dk + dl >= big:
                if dk > 1.8 * max(dl, 150):
                    self.say("won_fight", chance=0.5, once=False)
                    self.tilt = max(0.0, self.tilt - 0.2)
                elif dl > 1.6 * max(dk, 150):
                    self.say("lost_fight", chance=0.75, once=False)
                    self.tilt = min(1.0, self.tilt + 0.25 + 0.55 * float(self.profile.get("tilt", 0.3)))
        # worker losses while enemies are in the mineral line
        wt, wn = self.workers_prev
        if t - wt >= 20:
            now_w = self.workers.amount
            if wn - now_w >= 5 and self.incident:
                self.say("harassed", chance=0.8, once=False)
                self.tilt = min(1.0, self.tilt + 0.3 * float(self.profile.get("tilt", 0.3)))
            self.workers_prev = (t, now_w)
        if t > 20 * 60:
            self.say("long_game", chance=0.5)

    def mineral_line_threats(self):
        """Enemy fighting units right in a mineral line or on top of a base."""
        ths = self.townhalls
        if not ths:
            return self.enemy_units.subgroup([])
        return self.enemy_units.filter(
            lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS and not e.is_snapshot
            and any(e.distance_to(th) < 11 for th in ths))

    def track_harassment(self):
        """Open / close a harassment incident and decide once how this player reacts to it.
        Real players notice late, and low ranks either ignore a drop or throw everything at it."""
        t = self.time
        raid = self.mineral_line_threats()
        army = self.army_units()
        if not raid:
            if self.incident and t - self.incident["last_seen"] > 6:
                self.end_incident()
            return
        att = self.base_attention
        if self.incident is None:
            if t - self.incident_end < 8:
                delay = 0.0
            else:
                # look-to-act latency; looking elsewhere is a lapse (this does not run during one)
                delay = self.cfg.get("decide", 0) * random.uniform(0.6, 1.4)
            panic = float(self.profile.get("panic", 0.4))
            roll = random.random()
            p_over = min(0.75, panic * (1.15 - att) * 1.6)              # pull everything home for a small raid
            p_ignore = max(0.0, 0.45 * (0.8 - att)) * (1 - panic)       # keeps macroing/attacking, loses workers
            reaction = "overreact" if roll < p_over else ("ignore" if roll < p_over + p_ignore else "proper")
            wroll = random.random()
            if att < 0.8:
                workers = "drill" if wroll < 0.25 + 0.4 * panic else "stay"
            else:
                workers = "flee" if wroll < 0.35 + 0.5 * att else "stay"
            self.incident = dict(start=t, last_seen=t, notice_at=t + delay, noticed=False, reaction=reaction,
                                 workers=workers, pulled=set(), pos=raid.center)
            self.log(f"{self.time_formatted} harassment in the mineral line ({raid.amount} units): "
                     f"reaction={reaction} workers={workers} notice in {delay:.1f}s")
        inc = self.incident
        inc["last_seen"] = t
        inc["pos"] = raid.center
        self.note_alarm()                   # a raid at home: no lapse until it has been quiet a while
        if not inc["noticed"]:
            if t >= inc["notice_at"] or (army and army.closest_distance_to(raid.center) < 12):
                inc["noticed"] = True
                if inc["reaction"] == "ignore":
                    inc["notice_at"] = t + random.uniform(8, 20)      # gets around to it eventually
                    inc["noticed"] = False
                    inc["reaction"] = "proper"
                    return
            else:
                return
        # workers: low ranks pull the boys, high ranks run the line to another base
        raid_supply = sum(self.calculate_supply_cost(u.type_id) for u in raid)
        ground = raid.filter(lambda e: not e.is_flying)
        if inc["workers"] == "drill" and ground and raid_supply <= 10 and t - inc["start"] < 25:
            target = ground.closest_to(inc["pos"])
            for w in self.workers.closer_than(9, inc["pos"]):
                if w.tag not in inc["pulled"] and len(inc["pulled"]) < 14:
                    inc["pulled"].add(w.tag)
                if w.tag in inc["pulled"]:
                    w.attack(target)
        elif inc["workers"] == "flee" and t - inc["start"] < 30:
            safe = self.townhalls.ready.filter(lambda th: th.distance_to(inc["pos"]) > 18)
            if safe and self.mineral_field:
                dest = self.mineral_field.closest_to(safe.closest_to(inc["pos"]))
                for w in self.workers.closer_than(9, inc["pos"]):
                    if w.tag not in inc["pulled"]:
                        inc["pulled"].add(w.tag)
                        w.gather(dest)

    def end_incident(self):
        inc, self.incident = self.incident, None
        self.incident_end = self.time
        if inc and inc["pulled"] and self.mineral_field and self.townhalls.ready:
            for w in self.workers.tags_in(inc["pulled"]):
                th = self.townhalls.ready.closest_to(w)
                w.gather(self.mineral_field.closest_to(th))

    def lapse_rate(self) -> tuple:
        """(lapses of LAPSE_MIN_S+ per second, scale of their length past LAPSE_MIN_S in s) this game."""
        mmr = self.cfg.get("mmr", 3000)
        r10 = league_num(mmr, lambda lg: LAPSES[lg][0])
        r20 = league_num(mmr, lambda lg: LAPSES[lg][1])
        scale = 10.0 / math.log(r10 / r20)
        h = getattr(self, "hands_u", 0.5)
        per_10 = r10 * math.exp((10.0 - LAPSE_MIN_S) / scale) * lapse_mult(h)
        return per_10 / 600.0, scale

    def attention_summary(self) -> str:
        """One log line for the PC runs: lapses and pokes this game, per 10 minutes (LAPSES, WAVES_PER_10)."""
        ten = max(self.time, 1.0) / 600.0
        long = [d for _, d in self.lapses if d >= 10]
        return (f"attention: {len(self.lapses)} lapses, {len(long)} of 10 s+ ({len(long) / ten:.2f} per 10 min), "
                f"{sum(d >= 20 for d in long)} of 20 s+, longest {max([d for _, d in self.lapses], default=0):.0f} s, "
                f"{self.lapse_total:.0f} s in all, {self.lapse_dropped} orders dropped; pokes {self.pokes}; "
                f"actions {getattr(self, 'action_count', 0) / max(self.time, 1.0) * 60:.0f} per real minute "
                f"(target {self.apm_real():.0f}, Blizzard's figure {self.apm_target():.0f})")

    def lapsing(self) -> bool:
        return self.time < self.lapse_until

    def alarmed_now(self) -> bool:
        """Something a player would be dealing with right now: enemies at its bases, buildings or army,
        a raid it is handling."""
        if self.threats_near_bases() or self.incident:
            return True
        foes = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS
                                       and not e.is_snapshot)
        if not foes:
            return False
        army = self.army_units()
        if army and any(f.distance_to(u) < 12 for f in foes for u in army):
            return True
        # attackers at any of its buildings (a natural whose town hall already died is still its base)
        return any(f.distance_to(s) < 12 for f in foes for s in self.structures)

    def note_alarm(self):
        """It is defending: a raid it handles, its army pulled home or sent at attackers, its own units or
        buildings hit. No lapse starts for LAPSE_CALM_S after the last of these."""
        self.last_alarm = self.time

    async def on_unit_took_damage(self, unit, amount_damage_taken: float):
        # the game's own "under attack" alert: its units and buildings being hit (its own state only)
        self.note_alarm()
        self.last_damage_at = self.time
        self.note_hidden_hit(unit, amount_damage_taken)
        if getattr(unit, "is_structure", False) or getattr(unit, "type_id", None) in WORKERS:
            self.home_hit_t = self.time      # its economy is being hit (hard_pressed)
            # A worker/building hit can pull attention back from a long lapse.
            # Draw once per lapse, never per hit. Normal notice and defense
            # rules still apply after looking back. No attacker info required.
            if not self.lapse_alerted and self.lapsing() and self.lapses:
                self.lapse_alerted = True
                refocus = (0.8 + 3.0 * (1.0 - self.base_attention)) * random.uniform(0.75, 1.25)
                resume = min(self.lapse_until, self.time + refocus)
                self.lapse_total -= self.lapse_until - resume
                self.lapse_until = resume
                started, _ = self.lapses[-1]
                self.lapses[-1] = (started, round(resume - started, 1))

    @staticmethod
    def contact(e) -> bool:
        """An enemy it can really see. is_visible alone describes vision of the tile, not detection."""
        return e.is_visible and e.can_be_attacked and (not e.is_burrowed or e.is_revealed)

    def note_hidden_hit(self, unit, amount: float):
        """Its own unit was hurt with no enemy in view. Uses its own damage only, never the undetected attacker."""
        pos, kind = getattr(unit, "position", None), getattr(unit, "type_id", None)
        if pos is None:
            return
        stim = {T.MARINE: (10, BuffId.STIMPACK), T.MARAUDER: (20, BuffId.STIMPACKMARAUDER)}.get(kind)
        if stim and amount <= stim[0] and unit.has_buff(stim[1]):
            return                      # what stim itself costs
        if getattr(unit, "is_structure", False) and amount < 5:
            return                      # a burning Terran building
        if self.seen_enemy_types & OUTRANGES:
            return
        for e in list(self.enemy_units) + list(self.enemy_structures):
            # (this runs before observe_opponent has filtered the frame)
            if e.type_id not in IGNORE_ENEMY and self.contact(e) and e.distance_to(pos) < HIDDEN_CLEAR:
                return
        now = self.time
        self.hidden_hits = [h for h in self.hidden_hits if now - h[0] <= HIDDEN_WINDOW_S] + [(now, pos)]
        if len(self.hidden_hits) >= HIDDEN_HITS and not self.cloak_suspected:
            self.cloak_suspected = True
            self.log(f"{self.time_formatted} hit by something it cannot see")

    def scan_hidden(self):
        """Terran: scan where the unseen attacker is hitting, once it has registered it (not run in a lapse)."""
        if self.race != Race.Terran or self.time - self.last_scan < SCAN_COOLDOWN_S:
            return
        self.hidden_hits = [h for h in self.hidden_hits if self.time - h[0] <= HIDDEN_WINDOW_S]
        if len(self.hidden_hits) < HIDDEN_HITS:
            self.scan_at = None
            return
        if self.scan_at is None:
            self.scan_at = self.time + self.cfg.get("decide", 0) * random.uniform(0.6, 1.4)
        if self.time < self.scan_at:
            return
        self.scan_at = None
        orbitals = self.townhalls(T.ORBITALCOMMAND).ready.filter(lambda o: o.energy >= 50)
        if orbitals:
            self.last_scan = self.time
            orbitals.first(A.SCANNERSWEEP_SCAN, self.hidden_hits[-1][1])
            self.log(f"{self.time_formatted} scanning for an unseen attacker")

    def quiet_moment(self) -> bool:
        """No fight going on, nothing attacking its bases or buildings, and LAPSE_CALM_S since it last
        defended: a lapse may start."""
        if self.alarmed_now():
            return False
        return self.time - self.last_alarm >= LAPSE_CALM_S

    def update_lapse(self) -> bool:
        """Start a lapse when one is due and the moment is quiet. True while lapsing (no orders)."""
        now = self.time
        if now < self.lapse_until:
            return True
        if self.next_lapse_at is None or now < self.next_lapse_at:
            return False
        if now - self.lapse_look < 1.0:
            return False
        self.lapse_look = now
        if not self.quiet_moment():
            return False                    # due, but not in the middle of a fight: next quiet moment
        rate, scale = self.lapse_rate()
        due = self.next_lapse_at
        dur = min(LAPSE_MAX_S, LAPSE_MIN_S + random.expovariate(1.0 / scale))
        self.lapse_until = now + dur
        self.lapse_alerted = False
        self.lapse_queue_due = LAPSE_QUEUE
        self.lapses.append((round(now, 1), round(dur, 1)))
        self.lapse_total += dur
        if dur >= 10:
            self.log(f"{self.time_formatted} attention lapse, {dur:.0f} s with no orders")
        # the next one: lapses per second of play outside lapses, so the rate per game second holds
        busy = min(0.5, rate * (LAPSE_MIN_S + scale))
        # counted from when this one fell due, not from when a quiet moment came (LAPSE_OWED_S): time spent
        # fighting or defending does not eat the game's lapses, they come in the quiet that follows
        owed_from = max(due, now - LAPSE_OWED_S)
        self.next_lapse_at = max(self.lapse_until + LAPSE_MIN_GAP_S,
                                 owed_from + dur + random.expovariate(rate / (1 - busy)))
        return True

    async def queue_before_lapse(self):
        """The step a lapse starts: one unit on each idle town hall / production building (or larva) it
        can pay for, the race's usual pick, as a player queues before looking away (LAPSE_QUEUE)."""
        self.lapse_queue_due = False
        if self.cheese or not self.townhalls:
            return
        was = getattr(self, "distracted", False)
        self.distracted = False
        held = self.hold_minerals()
        try:
            if self.race == Race.Zerg:
                if self.supply_workers + self.already_pending(T.DRONE) < self.worker_target() and self.larva:
                    if self.can_afford(T.DRONE) and self.supply_left > 0:
                        self.train(T.DRONE)
                elif self.wants_army():
                    self.zerg_units()
            else:
                self.make_workers(T.SCV if self.race == Race.Terran else T.PROBE)
                if self.wants_army():
                    if self.race == Race.Terran:
                        self.terran_units()
                    else:
                        await self.protoss_units()
        finally:
            self.release_minerals(held)
            self.distracted = was
        self.lapse_queueing = True

    def noticed_threats(self):
        """Threats near bases this player has actually noticed yet (see track_harassment)."""
        threats = self.threats_near_bases()
        if not threats:
            return threats
        if self.lapsing():
            return threats.subgroup([])     # looking elsewhere: noticed when the lapse ends
        # It takes a moment to register that the base is under attack: longer the lower the rank.
        now = self.time
        if getattr(self, "threat_first", None) is None or now - getattr(self, "threat_last", -99) > 8:
            self.threat_first = now
            self.threat_lag = self.cfg.get("decide", 0) * random.uniform(0.6, 1.4)
        self.threat_last = now
        if now - self.threat_first < self.threat_lag:
            return threats.subgroup([])
        inc = self.incident
        if inc and not inc["noticed"]:
            # only the part of the attack that isn't the unnoticed raid
            return threats.filter(lambda e: e.distance_to(inc["pos"]) > 13)
        return threats

    def take_sample(self):
        if self.time - self.sample_t < 10:
            return
        self.sample_t = self.time
        try:
            sc = self.state.score
            army = self.army_units()
            self.samples.append(dict(
                t=round(self.time), sup=int(self.supply_used), cap=int(self.supply_cap),
                wrk=int(self.supply_workers), min=int(self.minerals), gas=int(self.vespene),
                inc_m=int(sc.collection_rate_minerals), inc_g=int(sc.collection_rate_vespene),
                army=int(self.unit_value(army)),
                built=int(sc.used_minerals_army + sc.used_vespene_army + sc.lost_minerals_army + sc.lost_vespene_army),
                lost=int(sc.lost_minerals_army + sc.lost_vespene_army),
                killed=int(sc.killed_minerals_army + sc.killed_vespene_army),
                bases=int(self.townhalls.amount), tilt=round(self.tilt, 2), acts=getattr(self, "action_count", 0),
            ))
        except Exception:
            pass

    async def turtle_defense(self):
        """Turtle style: static defense at the natural, more of it as the game goes on."""
        if self.bases() < 2 or self.time < 230 or self.minerals < 150:
            return
        nat = self.townhalls.closest_to(self.natural)
        want = 2 if self.time < 480 else 4
        spot = nat.position.towards(self.game_info.map_center, 6).random_on_distance(3)
        if self.race == Race.Terran:
            if self.structures(T.BARRACKS).ready and self.structures(T.BUNKER).amount + self.already_pending(T.BUNKER) < min(2, want):
                await self.build(T.BUNKER, near=spot)
            elif self.structures(T.ENGINEERINGBAY).ready and self.structures(T.MISSILETURRET).amount < want:
                await self.build(T.MISSILETURRET, near=nat.position.random_on_distance(6))
        elif self.race == Race.Zerg:
            if self.structures(T.SPAWNINGPOOL).ready and self.structures(T.SPINECRAWLER).amount + self.already_pending(T.SPINECRAWLER) < want:
                await self.build(T.SPINECRAWLER, near=spot)
        else:
            if not self.structures(T.FORGE):
                pylons = self.structures(T.PYLON).ready
                if pylons and not self.already_pending(T.FORGE) and self.can_afford(T.FORGE):
                    await self.build(T.FORGE, near=pylons.closest_to(self.start_location).position.towards(self.game_info.map_center, 3))
            elif self.structures(T.FORGE).ready:
                if not self.structures(T.PYLON).closer_than(7, spot):
                    if not self.already_pending(T.PYLON):
                        await self.build(T.PYLON, near=spot)
                elif self.structures(T.PHOTONCANNON).amount + self.already_pending(T.PHOTONCANNON) < want:
                    await self.build(T.PHOTONCANNON, near=spot)
                elif self.structures(T.CYBERNETICSCORE).ready and self.structures(T.SHIELDBATTERY).amount < 2:
                    await self.build(T.SHIELDBATTERY, near=spot)

    # ------------------------------------------------------------------ setup
    async def on_before_start(self):
        self.game_data.abilities = KnownAbilities(self.game_data)
        # With Race.Random the API reports Random; work out the real race from the townhall.
        th = self.townhalls.first.type_id if self.townhalls else None
        if th == T.COMMANDCENTER:
            self.race = Race.Terran
        elif th == T.HATCHERY:
            self.race = Race.Zerg
        elif th == T.NEXUS:
            self.race = Race.Protoss

    async def on_start(self):
        self.client.game_step = self.cfg["game_step"]
        exps = sorted(self.expansion_locations_list, key=lambda p: p.distance_to(self.start_location))
        self.my_expansions = exps
        self.natural = exps[1] if len(exps) > 1 else self.start_location
        # In a duel the requested race is public. Burny can resolve Random from
        # the first raw enemy, including a cloaked shadow, before our first step.
        self.observed_race = next((p.race for p in self.game_info.players
                                   if p.id == 3 - self.player_id), Race.Random)
        starts = list(self.enemy_start_locations)
        self.unchecked_starts = starts if len(starts) > 1 else []
        self.enemy_start = starts[0]
        self.scout_targets = sorted(exps, key=lambda p: p.distance_to(self.enemy_start))
        self.log(f"Game start: {self.race.name} at level {self.level_name}")

    def log(self, msg: str):
        try:
            os.makedirs(self.log_path, exist_ok=True)
            with open(os.path.join(self.log_path, "kurobot_log.txt"), "a") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
        except Exception:
            pass

    async def on_end(self, game_result: Result):
        self.result = game_result
        self.take_sample_final()
        self.log(f"Game end: {game_result} as {self.race.name} ({self.level_name}) at {self.time_formatted}")
        self.log(self.attention_summary())

    # ------------------------------------------------------------------ main loop
    async def maybe_gg(self) -> bool:
        """Type gg and leave once the game is clearly lost. Before 5:00 only a rage quit can end it."""
        if getattr(self, "left_game", False):
            return False
        # (a rage quit decided just before 5:00 still happens: its leave_at can fall after 5:00)
        pending_rq = getattr(self, "rq", None) and self.rq.get("leave_at") is not None
        if (self.time < 300 or pending_rq) and await self.maybe_ragequit():
            return True
        if self.time < 240:
            return False
        army = self.army_units()
        army_supply = sum(self.calculate_supply_cost(u.type_id) for u in army)
        workers = self.workers.amount
        enemy_army = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS)
        # What it has seen of the enemy army lately (it only knows what is on its screen).
        mine = self.unit_value(army)
        seen_now = self.unit_value(enemy_army)
        self.enemy_seen = [(t, v) for t, v in getattr(self, "enemy_seen", []) if self.time - t < 90] + [(self.time, seen_now)]
        seen = max(v for _, v in self.enemy_seen)
        self.peak_workers = max(getattr(self, "peak_workers", 12), workers)
        lost = False
        if workers == 0 and (not self.townhalls or self.minerals < 50):
            lost = True
        elif hopeless(self.time, workers, self.peak_workers, self.minerals, army_supply, mine, seen):
            lost = True
        elif workers <= 3 and army_supply < 8 and self.minerals < 400:
            lost = True
        elif not self.townhalls and army_supply < 20:
            lost = True
        elif self.cfg["micro"] >= 1 and self.time > 360:
            # Plat+: down to one base, few workers, and outclassed by what it can see.
            if (self.townhalls.amount <= 1 and workers < 14 and enemy_army
                    and self.unit_value(enemy_army) > 3 * max(1, self.unit_value(army))):
                lost = True
        gg = self.profile.get("gg", "normal")
        if not lost and gg in ("early", "ragequit") and self.time > 330:
            # Gives up sooner: army gone, clearly outnumbered, and the enemy is in its base.
            in_base = self.threats_near_bases().filter(lambda e: e.type_id not in WORKERS)
            if (army_supply < 8 and in_base and self.unit_value(in_base) > 1100
                    and self.unit_value(enemy_army) > 4 * max(1, self.unit_value(army)) and self.minerals < 600):
                lost = True
        if not lost:
            self.lost_since = None
            return False
        if self.lost_since is None:
            self.lost_since = self.time
            # "never" players hang on a while and leave without a word; everyone else takes a moment to accept it
            self.leave_delay = random.uniform(20, 35) if gg == "never" else random.uniform(1.5, 6.0)
        if self.time - self.lost_since < self.leave_delay:
            return False
        self.left_game = True
        self.log(f"{self.time_formatted} gg ({gg}): workers={workers} army_supply={army_supply:.0f} bases={self.townhalls.amount}")
        text = None
        if gg == "ragequit":
            text = self.chat_line("gg_lose") if random.random() < 0.35 else None      # usually just leaves
        elif gg == "never":
            text = None
        else:
            text = self.chat_line("gg_lose") or "gg"
        if text:
            await self.chat_send(text)
        self.take_sample_final()
        await self.client.leave()
        return True

    async def maybe_ragequit(self) -> bool:
        """Real ladder variance: some people just leave early when the opener goes wrong -
        a failed cheese, a pile of dead workers, the first army thrown away. Who does it depends
        on the player (gg habit, how tilt-prone, how salty)."""
        t = self.time
        if not hasattr(self, "rq"):
            gg = self.profile.get("gg", "normal")
            base = {"ragequit": 0.55, "early": 0.30, "normal": 0.07, "never": 0.0}.get(gg, 0.07)
            base *= 0.6 + float(self.profile.get("tilt", 0.3))
            if self.profile["manner"] in ("salty", "toxic"):
                base *= 1.3
            # fewer tantrums at the top of the ladder
            base *= 1.0 if self.cfg.get("mmr", 3000) < 4400 else 0.5
            self.rq = dict(chance=min(0.85, base), seen=set(), leave_at=None, line=None, peak_workers=12,
                           oops=(random.random() < 0.007 and gg != "never"), oops_at=random.uniform(12, 50))
        rq = self.rq
        if rq["leave_at"] is not None:
            if t >= rq["leave_at"]:
                self.left_game = True
                self.ragequit = True
                self.log(f"{self.time_formatted} rage quit ({rq['why']})")
                if rq["line"]:
                    await self.chat_send(rq["line"])
                self.take_sample_final()
                await self.client.leave()
                return True
            return False
        if rq["oops"] and t >= rq["oops_at"]:
            rq.update(leave_at=t + 2.5, why="left at the start", line=self.chat_line("oops"))
            return False
        if t < 45:
            return False
        workers = self.workers.amount
        rq["peak_workers"] = max(rq["peak_workers"], workers)
        trigger = None
        if "workers" not in rq["seen"] and rq["peak_workers"] - workers >= 6 and workers < 0.65 * rq["peak_workers"]:
            trigger = "workers"
        elif "cheese" not in rq["seen"] and getattr(self, "cheese_failed", False):
            trigger = "cheese"
        elif "army" not in rq["seen"] and t > 150:
            try:
                sc = self.state.score
                lost = sc.lost_minerals_army + sc.lost_vespene_army
                killed = sc.killed_minerals_army + sc.killed_vespene_army
            except Exception:
                lost = killed = 0
            army_supply = sum(self.calculate_supply_cost(u.type_id) for u in self.army_units())
            if lost >= 450 and lost > 2.5 * max(killed, 100) and army_supply <= 3:
                trigger = "army"
        if trigger:
            rq["seen"].add(trigger)
            why = {"workers": "lost a pile of workers early", "cheese": "the cheese failed",
                   "army": "threw away the first army"}[trigger]
            if random.random() < rq["chance"]:
                line = self.chat_line("rage") if random.random() < 0.6 else None
                rq.update(leave_at=t + random.uniform(2, 9), why=why, line=line)
            else:
                self.tilt = min(1.0, self.tilt + 0.4 * float(self.profile.get("tilt", 0.3)))
        return False

    def take_sample_final(self):
        self.sample_t = -99.0
        self.take_sample()

    async def _safe(self, name, coro_or_fn):
        """Run one part of the step; an error in one part (logged once per 30s) never freezes the rest."""
        try:
            r = coro_or_fn()
            if hasattr(r, "__await__"):
                await r
        except Exception:
            last = getattr(self, "_err_times", {}).get(name, -99)
            self._err_times = getattr(self, "_err_times", {})
            if self.time - last > 30:
                self._err_times[name] = self.time
                self.log(f"Error in {name}:\n" + traceback.format_exc())

    def look_at(self, pos):
        try:
            self.cam_events.append((self.time, Point2(pos)))
            self.cam_events = self.cam_events[-12:]
        except Exception:
            pass

    async def human_camera(self):
        """Move the camera like a player would, so a replay of the bot is watchable:
        fights first, then whatever it just built/warped/injected, then a sweep of its bases."""
        lvl = self.cfg["micro"]
        interval = {0: 2.6, 1: 1.9, 2: 1.3, 3: 0.9}.get(lvl, 1.3)
        if self.time - self.last_cam < interval:
            return
        self.last_cam = self.time
        target = None
        army = self.army_units()
        if army:
            fighting = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS
                                               and e.distance_to(army.closest_to(e)) < 12)
            if fighting:
                target = fighting.center
        threats = self.threats_near_bases()
        if target is None and threats:
            target = threats.center
        if target is None:
            recent = [p for t, p in self.cam_events if self.time - t < 4]
            if recent:
                target = recent[-1]
                self.cam_events = [(t, p) for t, p in self.cam_events if p != target]
        if target is None:
            # macro sweep: main -> other bases -> army (lower ranks stare at their main more)
            spots = [self.start_location] + [th.position for th in self.townhalls if th.distance_to(self.start_location) > 10]
            if army and (self.attacking or lvl >= 2):
                spots.append(army.center)
            self.cam_cycle += 1
            target = spots[self.cam_cycle % len(spots)]
        await self.client.move_camera(target)

    async def on_unit_created(self, unit):
        if unit.type_id in (T.SCV, T.PROBE, T.DRONE):
            self.worker_born[unit.tag] = self.time

    async def on_step(self, iteration: int):
        self.last_step_wall = time.time()       # heartbeat for the match runner's freeze watchdog
        # A crash here would forfeit the game (free win for the player), so nothing may escape.
        try:
            await self._step(iteration)
        except Exception:
            self.error_count = getattr(self, "error_count", 0) + 1
            if self.error_count <= 20:
                self.log("Error in step:\n" + traceback.format_exc())

    def observe_opponent(self):
        """Separate current contacts from remembered locations before any decisions."""
        self.enemy_units = self.enemy_units.filter(self.contact)
        self.enemy_structures = self.enemy_structures.filter(self.contact)
        if self.observed_race == Race.Random:
            visible = self.enemy_units or self.enemy_structures
            if visible:
                self.observed_race = visible.first.race
        self.enemy_race = self.observed_race

        # A snapshot must never reveal new tech or refresh a mobile contact.
        # Remember scouted coordinates until we see the site empty.
        current = {s.position: s.type_id for s in self.enemy_structures if not s.is_flying}
        for pos in list(self.scouted_sites):
            if pos not in current and self.is_visible(pos):
                del self.scouted_sites[pos]
        self.scouted_sites.update(current)

        if self.unchecked_starts:
            found = next((p for p in self.unchecked_starts if current.get(p) in TOWNHALLS), None)
            if found is not None:
                self.unchecked_starts = []
            else:
                self.unchecked_starts = [p for p in self.unchecked_starts if not self.is_visible(p)]
            guess = found or (self.unchecked_starts or [self.enemy_start])[0]
            if guess != self.enemy_start:
                self.enemy_start = guess
                self.scout_targets = sorted(self.my_expansions, key=lambda p: p.distance_to(guess))

    async def _step(self, iteration: int):
        self.observe_opponent()
        try:
            if await self.maybe_gg():
                return
        except Exception:
            self.log("Error in gg check:\n" + traceback.format_exc())
        await self._safe("chat", self.run_chat)
        self.take_sample()
        await self._safe("halls", self.note_town_halls)
        lapse = LAPSES_ON and self.update_lapse()     # attention lapse: no orders of any kind (LAPSES)
        if not self.townhalls:
            # Lost every base: throw everything at the enemy.
            for u in self.units.exclude_type(NON_ARMY):
                u.attack(self.enemy_start)
            return

        await self._safe("mood", self.update_mood)
        await self._safe("events", self.watch_game_events)
        await self._safe("track", self.track_enemy)
        await self._safe("bank", self.update_bank)
        if self.opener_active():
            await self._safe("opener", self.run_opener)     # (not stopped by lapses or missed macro looks)
        if lapse:
            if self.lapse_queue_due:
                await self._safe("queue", self.queue_before_lapse)
            await self._safe("camera", self.human_camera)
            await self._safe("hands", self.invisible_actions)
            return
        await self._safe("harassment", self.track_harassment)
        await self._safe("scan", self.scan_hidden)

        if self.time - self.last_distribute > 3 + 30 * (1 - self.cfg.get("attention", 1.0)):
            self.last_distribute = self.time
            await self._safe("distribute", self.human_distribute)

        if self.cfg["scout"]:
            await self._safe("scout", self.do_scouting)

        if self.time - self.last_macro >= self.cfg["macro_interval"]:
            self.last_macro = self.time
            # Humans below masters lose track of macro while doing other things:
            # missed SCV rounds, late depots (= supply blocks), idle production.
            self.distracted = not self.cfg.get("morningstar") and (
                random.random() > self.cfg.get("attention", 1.0) or self.time < self.typing_until)
            held = self.hold_minerals()     # a base it is saving for / whose builder is on the way
            try:
                await self._macro_check()
            finally:
                self.release_minerals(held)

        # Zerg injects run every step but are skipped randomly at low levels.
        if self.race == Race.Zerg:
            await self._safe("injects", self.zerg_injects)
            await self._safe("creep", self.spread_creep_tumors)

        if self.time - self.last_army >= self.cfg["army_interval"]:
            self.last_army = self.time
            await self._safe("army", self.army_control)

        await self._safe("camera", self.human_camera)
        await self._safe("hands", self.invisible_actions)
        if os.environ.get("KUROBOT_DEBUG") and self.time - getattr(self, "_dbg_t", -99) >= 30:
            self._dbg_t = self.time
            self.log(f"DBG {self.time_formatted} sup {self.supply_used}/{self.supply_cap} target {self.supply_goal():.0f} banked {self.banked} "
                     f"wrk {self.supply_workers} min {self.minerals} gas {self.vespene} larva {self.larva.amount if self.race == Race.Zerg else '-'} "
                     f"cheese {self.cheese} attack {self.attacking} closing {self.closing} seen {self.enemy_seen_value()} distracted {getattr(self, 'distracted', None)}")

    async def _macro_check(self):
        """One macro look (every macro_interval): race macro, cheese, reactions."""
        if self.turtle and not self.cheese and not self.distracted:
            await self._safe("turtle", self.turtle_defense)
        if not self.cheese_picked:
            await self._safe("pick_cheese", self.pick_cheese)
        if self.cfg["react"]:
            await self._safe("react", self.react_to_enemy)
        if self.cheese:
            await self._safe("cheese", self.run_cheese)
        elif self.race == Race.Terran:
            await self._safe("terran_macro", self.terran_macro)
        elif self.race == Race.Zerg:
            await self._safe("zerg_macro", self.zerg_macro)
        else:
            await self._safe("protoss_macro", self.protoss_macro)

    # ------------------------------------------------------------------ cheese openers
    CHEESES = {Race.Terran: ["proxy_rax"], Race.Zerg: ["pool12"], Race.Protoss: ["proxy_gates", "cannon"]}
    CHEESE_END = {"proxy_rax": 330, "pool12": 270, "proxy_gates": 330, "cannon": 300, "dt": 560}

    def pick_cheese(self):
        self.cheese_picked = True
        if self.cfg.get("morningstar"):
            return
        forced = os.environ.get("KUROBOT_FORCE_CHEESE")      # testing only
        if forced is not None and forced and forced not in self.CHEESE_END:
            self.log(f"KUROBOT_FORCE_CHEESE={forced!r} is not an opener, ignoring it")
            forced = None                                    # (an unknown name used to leave the bot doing nothing)
        if forced and forced not in self.CHEESES[self.race] + (["dt"] if self.race == Race.Protoss else []):
            forced = ""                                      # another race's opener: this side plays normally
        never = forced == ""                                 # "" = never cheese (the opening is still drawn)
        chance = cheese_chance_for(self.cfg.get("cheese_chance", 0), self.cfg.get("mmr", 3000),
                                   self.race_letter(), self.profile["style"])
        if not forced and (never or random.random() >= chance):
            # no cheese: an off-standard opening with the league's measured share
            share = league_num(self.cfg.get("mmr", 3000), lambda lg: LEAGUE_OFFBUILD[lg][self.race_letter()])
            self.offbuild = random.random() < share
            if self.offbuild:
                if self.race != Race.Zerg and self.upgrade_plan.get("first") is not None:
                    self.upgrade_plan["first"] = min(self.upgrade_plan["first"], OFFBUILD_FIRST_UPGRADE)
                self.log({Race.Terran: "Opening: Engineering Bay before Factory", Race.Protoss: "Opening: Forge first",
                          Race.Zerg: "Opening: pool first"}.get(self.race, "Opening: off-standard"))
            return
        options = [forced] if forced else list(self.CHEESES[self.race])
        if self.race == Race.Protoss and self.cfg["micro"] >= 1 and not forced:
            options += ["dt", "dt"]   # DT rush: common from plat to diamond (Cecio's 4k series)
        self.cheese = random.choice(options)
        self.cheese_used = self.cheese
        # proxy spot: a base near the enemy but out of their natural's sight
        exps = sorted(self.expansion_locations_list, key=lambda p: p.distance_to(self.enemy_start))
        spot = exps[min(3, len(exps) - 1)]
        self.cheese_spot = spot.towards(self.game_info.map_center, 6)
        if self.cheese == "cannon":
            self.cheese_spot = self.enemy_start.towards(self.game_info.map_center, 7)
        # rushes attack with whatever they have; the DT opener keeps its stalkers home until DTs
        self.attack_threshold = 4 if self.cheese != "dt" else 999
        self.log(f"Cheese opener: {self.cheese}")

    async def human_distribute(self, resource_ratio: float = 2) -> None:
        """Library distribute_workers, made human: builders sit idle a while, bases run oversaturated before transfers."""
        if not self.mineral_field or not self.workers or not self.townhalls.ready:
            return
        att = self.cfg.get("attention", 1.0)
        now = self.time
        idle = self.workers.idle
        for w in idle:
            if w.tag not in self.idle_since:
                # how long this worker will sit before the player notices it (0 for pros, up to ~70s in bronze)
                # only workers that were off doing something (building, scouting) get forgotten;
                # freshly made workers go straight to the minerals like the real game rally
                fresh = now < 20 or now - self.worker_born.get(w.tag, -99) < 8
                delay = 0 if fresh else random.uniform(0.3, 1.0) * (1 - att) * 140
                self.idle_since[w.tag] = (now, delay)
        idle_tags = set(idle.tags)
        for tag in list(self.idle_since):
            if tag not in idle_tags:
                del self.idle_since[tag]
        worker_pool = idle.filter(lambda w: now - self.idle_since[w.tag][0] >= self.idle_since[w.tag][1])
        slack = int(round((1 - att) * 14))   # extra workers left on a mineral line before anyone transfers them
        bases = self.townhalls.ready
        gas_buildings = self.gas_buildings.ready

        # Gas first. Everyone sends workers into a finished gas building; lower ranks take a few
        # seconds to notice. (Before, gas only ever got idle or surplus workers, so a base that was
        # not over-saturated could leave its gas empty for minutes and the whole build stalled.)
        mineral_tags = {m.tag for m in self.mineral_field if any(m.distance_to(b) <= 8 for b in bases)}
        # Gas glut: thousands of gas banked and no minerals -> stop feeding gas and put most gas
        # workers back on minerals until the bank evens out. Lower ranks notice later (bigger bank).
        glut_at = GAS_GLUT_AT + (1 - att) * GAS_GLUT_SLACK
        if self.vespene > glut_at and self.vespene > 3 * self.minerals + 300:
            self.gas_glut = True
        elif self.vespene < 0.4 * glut_at or self.minerals > self.vespene:
            self.gas_glut = False
        if getattr(self, "gas_glut", False) and not mineral_tags and gas_buildings:
            # nothing to mine at home: gas workers go long-distance mining (see far_minerals)
            far = self.far_minerals(self.start_location)
            if far:
                for w in self.workers.filter(lambda u: u.order_target in set(gas_buildings.tags) and not u.is_carrying_vespene):
                    w.gather(far.first)
        if getattr(self, "gas_glut", False) and mineral_tags:
            keep_gas = gas_buildings.closest_n_units(self.start_location, 1) if gas_buildings else gas_buildings
            for g in gas_buildings:
                if g in keep_gas:
                    continue
                for w in self.workers.filter(lambda u: u.order_target == g.tag and not u.is_carrying_vespene):
                    base = bases.closest_to(w)
                    local = [m for m in self.mineral_field if m.distance_to(base) <= 8]
                    if local:
                        w.gather(max(local, key=lambda m: m.mineral_contents))
            gas_buildings = keep_gas
        for g in gas_buildings:
            if not g.vespene_contents or g.surplus_harvesters >= 0:
                self.gas_short_since.pop(g.tag, None)
                continue
            since = self.gas_short_since.setdefault(g.tag, now)
            if now - since < (1 - att) * 15:
                continue
            free = self.workers.filter(lambda w: w.order_target in mineral_tags and not w.is_carrying_resource)
            if not free:
                continue
            for w in free.closest_n_units(g, -g.surplus_harvesters):
                w.gather(g)
            self.gas_short_since[g.tag] = now + 6     # let them arrive before counting again

        # list of places that need more workers
        deficit_mining_places = []

        for mining_place in bases | gas_buildings:
            difference = mining_place.surplus_harvesters
            if not mining_place.has_vespene and 0 < difference <= slack:
                continue
            # perfect amount of workers, skip mining place
            if not difference:
                continue
            if mining_place.has_vespene:
                # get all workers that target the gas extraction site
                # or are on their way back from it
                local_workers = self.workers.filter(
                    lambda unit: unit.order_target == mining_place.tag
                    or (unit.is_carrying_vespene and unit.order_target == bases.closest_to(mining_place).tag)
                )
            else:
                # get tags of minerals around expansion
                local_minerals_tags = {
                    mineral.tag for mineral in self.mineral_field if mineral.distance_to(mining_place) <= 8
                }
                # get all target tags a worker can have
                # tags of the minerals he could mine at that base
                # get workers that work at that gather site
                local_workers = self.workers.filter(
                    lambda unit: unit.order_target in local_minerals_tags
                    or (unit.is_carrying_minerals and unit.order_target == mining_place.tag)
                )
            # too many workers
            if difference > 0:
                for worker in local_workers[:difference]:
                    worker_pool.append(worker)
            # too few workers
            # add mining place to deficit bases for every missing worker
            else:
                deficit_mining_places += [mining_place for _ in range(-difference)]

        # prepare all minerals near a base if we have too many workers
        # and need to send them to the closest patch
        all_minerals_near_base = []
        if len(worker_pool) > len(deficit_mining_places):
            all_minerals_near_base = [
                mineral
                for mineral in self.mineral_field
                if any(mineral.distance_to(base) <= 8 for base in self.townhalls.ready)
            ]
        # distribute every worker in the pool
        for worker in worker_pool:
            # as long as have workers and mining places
            if deficit_mining_places:
                # choose only mineral fields first if current mineral to gas ratio is less than target ratio
                if self.vespene and self.minerals / self.vespene < resource_ratio:
                    possible_mining_places = [place for place in deficit_mining_places if not place.vespene_contents]
                # else prefer gas
                else:
                    possible_mining_places = [place for place in deficit_mining_places if place.vespene_contents]
                # if preferred type is not available any more, get all other places
                if not possible_mining_places:
                    possible_mining_places = deficit_mining_places
                # find closest mining place
                current_place = min(deficit_mining_places, key=lambda place: place.distance_to(worker))
                # remove it from the list
                deficit_mining_places.remove(current_place)
                # if current place is a gas extraction site, go there
                if current_place.vespene_contents:
                    worker.gather(current_place)
                # if current place is a gas extraction site,
                # go to the mineral field that is near and has the most minerals left
                else:
                    local_minerals = (
                        mineral for mineral in self.mineral_field if mineral.distance_to(current_place) <= 8
                    )
                    # local_minerals can be empty if townhall is misplaced
                    target_mineral = max(local_minerals, key=lambda mineral: mineral.mineral_contents, default=None)
                    if target_mineral:
                        worker.gather(target_mineral)
            # more workers to distribute than free mining spots
            # send to closest if worker is doing nothing
            elif worker.is_idle and all_minerals_near_base:
                target_mineral = min(all_minerals_near_base, key=lambda mineral: mineral.distance_to(worker))
                worker.gather(target_mineral)
            elif worker.is_idle and not mineral_tags:
                # every mineral line at its bases is gone: long-distance mining
                far = self.far_minerals(worker.position)
                if far:
                    worker.gather(far.first)
            else:
                # there are no deficit mining places and worker is not idle
                # so dont move him
                pass

    # ---------------- human APM ----------------
    MOVE_LIKE = {A.ATTACK, A.MOVE, A.SMART, A.SCAN_MOVE, A.ATTACK_ATTACK, A.MOVE_MOVE, A.HOLDPOSITION, A.STOP}

    def apm_target(self) -> float:
        """This game's APM (APM_BANDS, measured): its MMR band's quartiles at draw h (0.5 = the median)."""
        mmr = self.cfg.get("mmr", 3000)
        h = getattr(self, "hands_u", 0.5)
        return knob([(m, knob([(0.0, p25), (0.5, med), (1.0, p75)], h)) for m, p25, med, p75 in APM_BANDS], mmr)

    def orders_target(self) -> float:
        """Commands per minute this game (ORDERS_PM by league, measured, spread by the draw)."""
        h = getattr(self, "hands_u", 0.5)
        return league_num(self.cfg.get("mmr", 3000), lambda lg: ORDERS_PM[lg]) * (1 + ORDERS_SPREAD * (2 * h - 1))

    def order_apm(self) -> float:
        """The part of the APM spent on orders: 2 per command (selection + command), at most the APM
        (ORDERS_PM are commands per real minute; 2 x them is ~1.4 x that in Blizzard's figure, about the
        band at Master and Grandmaster)."""
        return min(self.apm_target(), 2 * self.orders_target())

    def apm_real(self) -> float:
        """This game's APM in actions per real minute (the bot's clock): Blizzard's figure / BLIZZARD_APM_SCALE."""
        return self.apm_target() / BLIZZARD_APM_SCALE

    def human_filter(self, actions):
        """Drop orders a person wouldn't give: repeats of what a unit is already doing, re-orders of the
        same unit faster than the player's hands, and army orders once the player's APM is used up.
        Economy (building, training, research, abilities) always goes through."""
        now = self.time
        if LAPSES_ON and self.lapsing():
            if not self.lapse_queueing:
                self.lapse_dropped += len(actions)      # backstop: nothing goes out during a lapse
                return []
            # the step a lapse starts: only what it queued before looking away (LAPSE_QUEUE)
            self.lapse_queueing = False
            queued = [a for a in actions if a.unit.is_structure or a.unit.type_id == T.LARVA]
            self.lapse_dropped += len(actions) - len(queued)
            actions = queued
        apm = self.apm_real()
        # Allow more real command groups, still deduplicating and spacing unit orders.
        rate = 15.0 if self.cfg.get("morningstar") else self.order_apm() / 60.0
        if not hasattr(self, "apm_tokens"):
            self.apm_tokens, self.apm_t, self.last_cmd = rate * 8, now, {}
        self.apm_tokens = min(rate * 8, self.apm_tokens + (now - self.apm_t) * rate)
        self.apm_t = now
        # how soon the same army unit can be re-ordered: the hands' pace, and at least UNIT_REORDER_S by level
        gap = min(max(60.0 / apm * 2.2, knob(UNIT_REORDER_S, self.cfg.get("mmr", 3000))),
                  0.75 * knob(ARMY_WAIT, self.cfg.get("mmr", 3000)))
        near = knob(RETARGET_DIST, self.cfg.get("mmr", 3000))

        keep, army = [], []
        for a in actions:
            u = a.unit
            if not u.is_structure and not a.queue and u.orders:
                o = u.orders[0]
                if a.ability in (o.ability.id, o.ability.exact_id):
                    t, ot = a.target, o.target
                    if t is None:
                        continue
                    if isinstance(t, Unit) and ot == t.tag:
                        continue
                    if isinstance(t, Point2) and not isinstance(ot, int) and ot is not None \
                            and t.distance_to(Point2((ot.x, ot.y))) < near:
                        continue
            # army orders: moves and attacks of anything but workers, and abilities of army units (stim,
            # siege, blink, bile...: pass 5 TvT reached 970 Blizzard APM with these outside the budget)
            if (not u.is_structure and u.type_id not in WORKERS
                    and (a.ability in self.MOVE_LIKE or u.type_id not in NON_ARMY)):
                if now - self.last_cmd.get(u.tag, -99) < gap:
                    continue
                army.append(a)
            else:
                keep.append(a)

        def groups(acts):
            g = {}
            for a in acts:
                t = a.target.tag if isinstance(a.target, Unit) else (
                    (round(a.target.x), round(a.target.y)) if a.target is not None else None)
                g.setdefault((a.ability, t, a.queue), []).append(a)
            return list(g.values())

        out = []
        for grp in groups(keep):
            out += grp
            self.apm_tokens -= 2          # a selection + a command in the replay
            self.action_count = getattr(self, "action_count", 0) + 2
        # Economy orders always go through, but they may only put the hands APM_DEBT_S seconds into
        # debt. (Without this floor a burst of economy orders - e.g. warp-ins that fail - drove the
        # balance thousands below zero and every army order was dropped for the rest of the game:
        # 75 headless games, 2026-12-12.)
        floor = -rate * APM_DEBT_S
        self.apm_tokens = max(self.apm_tokens, floor)
        # The floor alone is not enough: while economy orders keep using more than the level's APM
        # the balance never gets back above zero. So the army is owed one order group (the biggest
        # one waiting: normally the whole attack wave) every ARMY_WAIT seconds whatever the balance.
        army_groups = sorted(groups(army), key=len, reverse=True)
        owed = 0
        if army_groups and self.apm_tokens < 2:
            if getattr(self, "army_wait_since", None) is None:
                self.army_wait_since = now
            if now - self.army_wait_since >= knob(ARMY_WAIT, self.cfg.get("mmr", 3000)):
                owed = 1
        for grp in army_groups:
            if self.apm_tokens < 2:
                if owed <= 0:
                    continue              # hands busy: these units keep doing what they were doing
                owed -= 1
            self.apm_tokens -= 2
            self.action_count = getattr(self, "action_count", 0) + 2
            self.army_wait_since = now    # the wait is counted from the last army order that went out
            for a in grp:
                self.last_cmd[a.unit.tag] = now
            out += grp
        self.apm_tokens = max(self.apm_tokens, floor)
        return out

    async def invisible_actions(self):
        """Spend the APM left over after orders on control-group recalls (INVISIBLE_ACTIONS): high
        ranks press many more keys than they give orders. Counted in action_count like orders."""
        if self.cfg.get("morningstar") or not INVISIBLE_ACTIONS or getattr(self, "ui_broken", False):
            return
        now = self.time
        done = getattr(self, "action_count", 0)
        if not hasattr(self, "hands_t"):
            self.hands_t, self.hands_done, self.hands_owed = now, done, 0.0
        self.hands_owed += (now - self.hands_t) * self.apm_real() / 60.0 - (done - self.hands_done)
        self.hands_owed = max(-10.0, min(self.hands_owed, 20.0))      # no saving up, no long debt
        self.hands_t = now
        n = min(INVISIBLE_MAX_PER_STEP, int(self.hands_owed))
        if n > 0:
            try:
                await self.send_ui_recall(n)
            except Exception:
                self.ui_broken = True
                self.log("control-group actions refused by the game; invisible actions off:\n" + traceback.format_exc())
                return
            self.action_count = done + n
            self.hands_owed -= n
            self.invisible_count = getattr(self, "invisible_count", 0) + n
        self.hands_done = getattr(self, "action_count", 0)

    async def send_ui_recall(self, n: int):
        from s2clientprotocol import sc2api_pb2 as sc_pb, ui_pb2 as ui_pb
        act = [sc_pb.Action(action_ui=ui_pb.ActionUI(control_group=ui_pb.ActionControlGroup(
            action=ui_pb.ActionControlGroup.Recall, control_group_index=1 + i % 3))) for i in range(n)]
        await self.client._execute(action=sc_pb.RequestAction(actions=act))

    def note_casts(self, actions):
        """Start the cooldown of each bile and blink that really goes out (human_filter may drop one)."""
        casts = self.__dict__.setdefault("ability_used", {})
        for a in actions:
            spell = {A.EFFECT_CORROSIVEBILE: "bile", A.EFFECT_BLINK_STALKER: "blink"}.get(a.ability)
            if spell:
                casts[(a.unit.tag, spell)] = self.time

    async def _after_step(self) -> int:
        try:
            if self.actions:
                self.actions = self.human_filter(self.actions)
                self.note_casts(self.actions)
        except Exception:
            self.log("Error in human_filter:\n" + traceback.format_exc())
        return await super()._after_step()

    def end_cheese(self, why: str):
        if why == "failed" or (why == "time" and self.state.score.killed_value_units + self.state.score.killed_value_structures < 300):
            self.cheese_failed = True
        self.log(f"{self.time_formatted} cheese {self.cheese} over ({why}), back to normal macro")
        self.cheese = None
        self.attacking = False
        self.closing = False
        self.attack_threshold = self.cfg["attack_supply"]
        w = self.workers.find_by_tag(self.cheese_worker) if self.cheese_worker else None
        if w and self.mineral_field:
            w.gather(self.mineral_field.closest_to(self.start_location))

    def cheese_worker_unit(self):
        w = self.workers.find_by_tag(self.cheese_worker) if self.cheese_worker else None
        if w is None and self.workers:
            w = self.workers.closest_to(self.start_location)
            self.cheese_worker = w.tag
            w.move(self.cheese_spot)
        # distribute_workers may send an idle cheese worker back to mining: walk it back out.
        if w and (w.is_idle or w.is_gathering or w.is_returning) and w.distance_to(self.cheese_spot) > 8:
            w.move(self.cheese_spot)
        return w

    async def run_cheese(self):
        c = self.cheese
        if self.time > self.CHEESE_END[c]:
            self.end_cheese("time")
            return
        if c == "proxy_rax":
            await self.cheese_proxy(T.BARRACKS, T.MARINE, T.SUPPLYDEPOT, T.SCV, 2)
        elif c == "proxy_gates":
            await self.cheese_proxy(T.GATEWAY, T.ZEALOT, T.PYLON, T.PROBE, 2)
        elif c == "pool12":
            await self.cheese_pool12()
        elif c == "cannon":
            await self.cheese_cannon()
        elif c == "dt":
            await self.cheese_dt()

    async def cheese_proxy(self, prod: T, unit: T, supply: T, worker: T, n: int):
        if self.supply_workers < 16:
            self.make_workers(worker)
        await self.build_supply(supply)
        w = self.cheese_worker_unit() if self.time > 15 else None
        prods = self.structures(prod)
        busy = w is not None and w.type_id == T.SCV and w.is_constructing_scv
        # money piling up behind two buildings: add a third, then a fourth (it used to sit on 2,000)
        n += (1 if self.minerals > 500 else 0) + (1 if self.minerals > 1100 else 0)
        if w and not busy and self.count_with_pending(prod) < n:
            if prod == T.GATEWAY and not self.structures(T.PYLON).closer_than(12, self.cheese_spot):
                if self.can_afford(T.PYLON) and not self.already_pending(T.PYLON) > (1 if self.supply_left < 3 else 0):
                    pos = await self.find_placement(T.PYLON, self.cheese_spot, max_distance=10)
                    if pos:
                        w.build(T.PYLON, pos)
            elif self.can_afford(prod) and (prod != T.BARRACKS or self.structures.of_type({T.SUPPLYDEPOT, T.SUPPLYDEPOTLOWERED})):
                near = self.cheese_spot
                if prod == T.GATEWAY:
                    near = self.structures(T.PYLON).closest_to(self.cheese_spot).position
                pos = await self.find_placement(prod, near, max_distance=12, placement_step=2)
                if pos:
                    w.build(prod, pos)
        elif (self.minerals > CHEESE_HOME_PROD_BANK and self.count_with_pending(prod) < n
              and not self.home_prod_pending(prod)):
            # The proxy worker builds one at a time while 16 workers keep mining: with money piling up
            # behind it a player adds production at home instead of floating 1,500 (seen in headless games).
            await self.cheese_home_prod(prod)
        for b in prods.ready.idle:
            if self.can_afford(unit) and self.supply_left >= 2:
                self.train_at(b, unit)
        units = self.units(unit)
        if units.amount >= 4 or (units and self.time > 200):
            self.attacking = True
        if self.time > 200 and not units and not prods:
            self.end_cheese("failed")

    def home_prod_pending(self, prod: T) -> bool:
        """A production building of this type under construction near the main (one at a time)."""
        return bool(self.structures(prod).filter(lambda s: not s.is_ready).closer_than(30, self.start_location))

    async def cheese_home_prod(self, prod: T):
        if not self.can_afford(prod):
            return
        if prod == T.GATEWAY:
            pylons = self.structures(T.PYLON).ready.closer_than(30, self.start_location)
            if not pylons:
                return
            near = pylons.closest_to(self.start_location).position
        else:
            if not self.structures.of_type({T.SUPPLYDEPOT, T.SUPPLYDEPOTLOWERED}):
                return
            near = self.start_location.towards(self.game_info.map_center, 8)
        await self.build(prod, near=near, placement_step=2)

    async def cheese_pool12(self):
        pool = self.structures(T.SPAWNINGPOOL)
        if self.supply_workers + self.already_pending(T.DRONE) < 12 and self.larva and self.can_afford(T.DRONE):
            self.train(T.DRONE)
        if not pool and not self.already_pending(T.SPAWNINGPOOL) and self.can_afford(T.SPAWNINGPOOL):
            await self.build(T.SPAWNINGPOOL, near=self.start_location.towards(self.game_info.map_center, 6))
        await self.build_supply(T.OVERLORD)
        if pool.ready:
            for h in self.townhalls.ready.idle:
                if self.units(T.QUEEN).amount + self.already_pending(T.QUEEN) < 1 and self.can_afford(T.QUEEN):
                    self.train_at(h, T.QUEEN)
            for _ in range(self.larva.amount):
                if self.can_afford(T.ZERGLING) and self.supply_left >= 1:
                    self.train(T.ZERGLING)
        lings = self.units(T.ZERGLING)
        if lings.amount >= 6:
            self.attacking = True
        if self.time > 200 and pool.ready and not lings:
            self.end_cheese("failed")

    async def cheese_cannon(self):
        if self.supply_workers < 14:
            self.make_workers(T.PROBE)
        home_pylon = self.structures(T.PYLON).closer_than(20, self.start_location)
        if not home_pylon and not self.already_pending(T.PYLON) and self.can_afford(T.PYLON):
            await self.build(T.PYLON, near=self.start_location.towards(self.game_info.map_center, 5))
        if home_pylon.ready and not self.structures(T.FORGE) and not self.already_pending(T.FORGE) and self.can_afford(T.FORGE):
            await self.build(T.FORGE, near=home_pylon.first.position.towards(self.start_location, -3))
        w = self.cheese_worker_unit() if self.time > 20 else None
        if w is None:
            return
        target = self.cheese_spot
        if not self.structures(T.FORGE):
            return
        proxy_pylons = self.structures(T.PYLON).closer_than(14, self.enemy_start)
        if not proxy_pylons and not self.already_pending(T.PYLON) and self.can_afford(T.PYLON):
            pos = await self.find_placement(T.PYLON, target, max_distance=6)
            if pos:
                w.build(T.PYLON, pos)
        elif proxy_pylons.ready and self.structures(T.FORGE).ready:
            cannons = self.structures(T.PHOTONCANNON).closer_than(16, self.enemy_start)
            if cannons.amount + self.already_pending(T.PHOTONCANNON) < 4 and self.can_afford(T.PHOTONCANNON):
                p = proxy_pylons.closest_to(self.enemy_start).position.towards(self.enemy_start, 3)
                pos = await self.find_placement(T.PHOTONCANNON, p, max_distance=5)
                if pos:
                    w.build(T.PHOTONCANNON, pos)
        done = self.structures(T.PHOTONCANNON).ready.closer_than(16, self.enemy_start)
        if done.amount >= 3 and self.time > 150:
            self.end_cheese("cannons up")      # keep the cannons, go back to macro instead of floating
        elif self.time > 240 and not self.structures(T.PHOTONCANNON).closer_than(16, self.enemy_start) and not proxy_pylons:
            self.end_cheese("failed")

    async def cheese_dt(self):
        """1-base-ish DT rush: gate, core, expand late, twilight -> dark shrine, 3 gates, warp 3-4 DTs."""
        self.make_workers(T.PROBE)
        await self.build_supply(T.PYLON)
        self.chrono()
        pylons = self.structures(T.PYLON).ready
        if not pylons:
            return
        near = pylons.closest_to(self.start_location).position.towards(self.game_info.map_center, 3).random_on_distance((1, 5))
        gates = self.structures.of_type({T.GATEWAY, T.WARPGATE})
        core = self.structures(T.CYBERNETICSCORE)
        if not gates and self.can_afford(T.GATEWAY):
            await self.build(T.GATEWAY, near=near)
        if gates:
            self.take_gas(2)
        if gates.ready and not core and self.can_afford(T.CYBERNETICSCORE):
            await self.build(T.CYBERNETICSCORE, near=near)
        if core.ready:
            self.research_list([U.WARPGATERESEARCH])
            if not self.structures(T.TWILIGHTCOUNCIL) and self.can_afford(T.TWILIGHTCOUNCIL):
                await self.build(T.TWILIGHTCOUNCIL, near=near)
            if self.time > 150 and self.bases() < 2 and self.can_afford(T.NEXUS):
                await self.expand()
        if self.structures(T.TWILIGHTCOUNCIL).ready and not self.structures(T.DARKSHRINE) and self.can_afford(T.DARKSHRINE):
            await self.build(T.DARKSHRINE, near=near)
        if self.structures(T.DARKSHRINE) and gates.amount < 3 and self.can_afford(T.GATEWAY):
            await self.build(T.GATEWAY, near=near)
        if self.already_pending_upgrade(U.WARPGATERESEARCH) == 1:
            for g in self.structures(T.GATEWAY).ready.idle:
                g(A.MORPH_WARPGATE)
        # a couple of stalkers to hold the front until DTs
        for g in self.structures(T.GATEWAY).ready.idle:
            if self.units(T.STALKER).amount < 2 and self.can_afford(T.STALKER):
                self.train_at(g, T.STALKER)
        if self.structures(T.DARKSHRINE).ready:
            wgs = self.structures(T.WARPGATE).ready
            if wgs:
                abilities = await self.get_available_abilities(wgs)
                pylon = pylons.closest_to(self.enemy_start)
                for wg, abil in zip(wgs, abilities):
                    if A.WARPGATETRAIN_DARKTEMPLAR in abil and self.can_afford(T.DARKTEMPLAR) and self.supply_left >= 2:
                        pos = await self.find_placement(A.WARPGATETRAIN_STALKER, pylon.position.random_on_distance(4), placement_step=1)
                        if pos:
                            wg.warp_in(T.DARKTEMPLAR, pos)
        # DTs cost gas and it has two geysers: minerals past the next DTs go into zealots, not a 5,000 bank
        dt_money = 250 if self.structures(T.DARKSHRINE) else 0
        if self.minerals - dt_money > DT_SPARE_MINERALS and self.supply_left >= 2:
            for g in self.structures(T.GATEWAY).ready.idle:
                if self.minerals - dt_money > DT_SPARE_MINERALS and self.can_afford(T.ZEALOT):
                    self.train_at(g, T.ZEALOT)
            wgs = self.structures(T.WARPGATE).ready
            if wgs and self.minerals - dt_money > DT_SPARE_MINERALS:
                abilities = await self.get_available_abilities(wgs)
                pylon = pylons.closest_to(self.enemy_start)
                for wg, abil in zip(wgs, abilities):
                    if (A.WARPGATETRAIN_ZEALOT in abil and self.minerals - dt_money > DT_SPARE_MINERALS
                            and self.can_afford(T.ZEALOT) and self.supply_left >= 2):
                        pos = await self.find_placement(A.WARPGATETRAIN_STALKER, pylon.position.random_on_distance(4), placement_step=1)
                        if pos:
                            wg.warp_in(T.ZEALOT, pos)
        dts = self.units(T.DARKTEMPLAR)
        if dts.amount >= 2 and self.minerals > DT_DONE_BANK:
            self.end_cheese("DTs out")      # money piles up: a normal game from here, with the DTs as its first wave
            self.attacking = True
            self.wave_tags = set(dts.tags)
            self.wave_start = max(1.0, sum(self.calculate_supply_cost(u.type_id) for u in dts))
            self.note_wave()
            return
        if dts.amount >= 2:
            self.attacking = True
            # DTs go for workers, not the front
            for dt in dts:
                workers = self.enemy_units.of_type(WORKERS).closer_than(15, dt)
                dt.attack(workers.closest_to(dt) if workers else self.enemy_start)

    # ------------------------------------------------------------------ shared macro helpers
    ONE_ONLY = {
        T.SPAWNINGPOOL, T.ROACHWARREN, T.HYDRALISKDEN, T.CYBERNETICSCORE,
        T.TWILIGHTCOUNCIL, T.ROBOTICSBAY, T.ARMORY,
    }

    def en_route(self, t: T) -> int:
        """Workers walking to place a building that doesn't exist yet."""
        ability = self.game_data.units[t.value].creation_ability
        if ability is None:
            return 0
        aid = ability.exact_id
        return sum(1 for w in self.workers for o in w.orders
                   if o.ability.exact_id == aid and isinstance(o.target, Point2))

    def count_with_pending(self, t: T) -> int:
        # already_pending() also counts buildings under construction, which self.structures()
        # already includes -> every building in progress was counted twice and the bots underbuilt.
        n = self.structures(t).amount + self.en_route(t)
        if t in LIFTABLE:
            n += self.structures(LIFTABLE[t][0]).amount
        return n

    async def build(self, building, near, *args, **kwargs):
        """Same as BotAI.build, but never double-orders a building while a worker walks to it."""
        if self.time - self.order_times.get(building, -99) < 8:
            return False
        if building in self.ONE_ONLY and self.count_with_pending(building) > 0:
            return False
        if not self.prod_room(building):
            return False
        ok = await super().build(building, near, *args, **kwargs)
        if ok:
            self.order_times[building] = self.time
            self.look_at(near.position if hasattr(near, "position") else near)
        return ok
    @property
    def production_count(self) -> int:
        prod_types = {
            T.BARRACKS, T.FACTORY, T.STARPORT, T.GATEWAY, T.WARPGATE, T.ROBOTICSFACILITY,
            T.STARGATE, T.HATCHERY, T.LAIR, T.HIVE,
        }
        return self.structures.of_type(prod_types).amount

    PROD_TYPES = {T.BARRACKS, T.FACTORY, T.STARPORT, T.GATEWAY, T.WARPGATE, T.ROBOTICSFACILITY, T.STARGATE}

    def prod_room(self, building) -> bool:
        """False once it has as many production buildings as a real player at this rank and time.
        The first building of each type is always allowed (tech path)."""
        if building not in self.PROD_TYPES or self.cheese:
            return True
        same = self.count_with_pending(building) + (self.structures(T.WARPGATE).amount if building == T.GATEWAY else 0)
        if same == 0:
            return True
        have = self.structures.of_type(self.PROD_TYPES).amount + sum(self.en_route(b) for b in (T.BARRACKS, T.GATEWAY))
        cap = self.targets()[2]
        # Banked: up to BANK_EXTRA_PROD more (about the league's 75th percentile).
        return have < round(cap + 0.4) + self.extra_prod()

    def extra_prod(self) -> int:
        """Production buildings it may add above its target because of its bank."""
        if self.cheese:
            return 0
        if self.maxed_bank():
            # the bigger the bank, the more it adds to remax faster (MAXED_EXTRA_PROD_MAX)
            return int(min(MAXED_EXTRA_PROD_MAX, MAXED_EXTRA_PROD + max(0, self.minerals - 4500) // 2000))
        if not self.banked:
            return 0
        return MAXED_EXTRA_PROD if (self.banked_big and self.trading()) else BANK_EXTRA_PROD

    def maxed_bank(self) -> bool:
        """At MAXED_SUPPLY+ with MAXED_BANK+ minerals: it cannot make units, so it spends elsewhere."""
        return self.supply_used >= MAXED_SUPPLY and self.minerals >= MAXED_BANK and not self.cheese

    def gas_banked(self) -> bool:
        """Gas piling up with little mineral to pair it with (GAS_BANK): prefer gas-heavy units."""
        return self.vespene >= GAS_BANK and self.vespene > 2 * self.minerals + 100

    def army_supply_now(self) -> float:
        return max(0.0, self.supply_used - self.supply_workers)

    def army_short(self) -> bool:
        """Less army than a player of its level and draw has now: its supply target less its workers."""
        if self.time < 180:
            return False
        want = self.supply_goal() - self.worker_target()
        return want > 0 and self.army_supply_now() < want

    def idle_production(self) -> bool:
        """A production building (or 3+ larva) with nothing to do."""
        if self.race == Race.Zerg:
            return getattr(self, "larva", None) is not None and self.larva.amount >= 3
        prod = self.structures.of_type(self.PROD_TYPES).ready
        return any(getattr(b, "is_idle", True) for b in prod)

    def bank_builds(self) -> bool:
        """Production past the normal target this look (BANK_*, MAXED_BANK)."""
        return (self.maxed_bank() or self.trading()
                or (self.banked and self.supply_used < MAXED_SUPPLY))

    def maxed_upgrades(self) -> list:
        """The race's second upgrade line (MAXED_UPGRADES), next level, while maxed on a bank."""
        if not self.maxed_bank():
            return []
        first = MAXED_UPGRADES[self.race_letter()]
        for up in (first, U(first.value + 1), U(first.value + 2)):
            if self.already_pending_upgrade(up) < 1:
                return [up]
        return []

    def army_first(self) -> bool:
        """Short of army for its level, or attackers at its bases: its units are bought before tech
        buildings and research in the same macro look (ARMY_FIRST)."""
        if not ARMY_FIRST or self.cheese:
            return False
        return self.army_short() or bool(self.noticed_threats())

    def note_town_halls(self):
        """A town hall of its own that was there last step and is gone now died (hall_lost_t)."""
        tags = set(self.townhalls.tags)
        prev = getattr(self, "hall_tags", None)
        if prev and prev - tags:
            self.hall_lost_t = self.time
        self.hall_tags = tags

    def hard_pressed(self) -> bool:
        """Attackers at its bases worth more than a fair part of its army: units before research."""
        if self.time - getattr(self, "hall_lost_t", -999.0) < HALL_LOST_HOLD_S:
            return True                     # pass 5, 3000 PvAI: lance and +1 at 6:02 as the natural died
        mine = self.unit_value(self.army_units())
        threats = self.noticed_threats()
        if threats:
            v = self.judged(self.unit_value(threats))
            if v > 300 and v > 0.7 * mine:
                return True
        # Pass 4, 3000 PvAI: charge at 7:54 and weapons 2 at 8:14 with no attacker near a town hall at that
        # moment (the natural's nexus was dead) while workers went 44 -> 21. So also: its buildings or workers
        # were hit in the last PRESSED_HIT_S and the enemy army it has seen outweighs its own, or it lost
        # PRESSED_WORKERS+ workers in the last minute.
        seen = self.judged(self.enemy_seen_value())
        if self.time - getattr(self, "home_hit_t", -99.0) < PRESSED_HIT_S and seen > 300 and seen > mine:
            return True
        old = [x for x in self.samples if self.time - 75 <= x["t"] <= self.time - 55]
        return bool(old) and old[0]["wrk"] - self.supply_workers >= PRESSED_WORKERS

    def trading(self) -> bool:
        """Maxed with money to remax: time to trade armies (MAXED_*)."""
        return self.supply_used >= MAXED_SUPPLY and self.minerals + self.vespene >= REMAX_BANK

    def fight_ratio(self) -> float:
        return self.cfg["fight_ratio"] * (TRADE_RATIO if self.trading() else 1.0)

    def race_letter(self) -> str:
        return {Race.Terran: "T", Race.Zerg: "Z", Race.Protoss: "P"}.get(self.race, "T")

    def targets(self) -> tuple:
        """(supply, workers trained, production buildings) it aims at now (see macro_targets)."""
        return macro_targets(self.cfg.get("mmr", 3000), self.race_letter(), self.time, self.macro_u)

    def supply_goal(self) -> float:
        if self.time < 180:
            return 200
        return min(200, self.targets()[0])

    def update_bank(self):
        """Banked = minerals above the league's trigger for its delay (one rule, see BANK_*)."""
        trig, delay = bank_trigger(self.cfg.get("mmr", 3000))
        if self.time < 240 or self.cheese:
            self.bank_since, self.banked, self.banked_big = None, False, False
            return
        self.bank_since, self.banked = bank_state(self.bank_since, self.time, self.minerals, trig, delay)
        self.banked_big = self.banked and self.minerals > BANK_BIG * trig

    def closing_now(self) -> bool:
        return bool(self.closing and self.attacking)

    def bases(self) -> int:
        return self.townhalls.amount

    def wants_army(self) -> bool:
        # Low ranks "forget" production sometimes, but nobody sits on thousands of minerals:
        # past the bank limit it always spends (gold ~1200, bronze ~1800, diamond ~750).
        # Above this game's supply target it slows down (ABOVE_TARGET_KEEP) instead of stopping, and
        # above BANK_CEILING x the real median unspent it always makes army.
        # A bot that is closing out a won game keeps reinforcing: holding back there is the throw.
        if self.opener_hold and self.opener_active():
            return False                    # the natural is due: its 400 minerals come before more units
        if self.cfg.get("morningstar"):
            return True
        if not self.cheese and not self.closing_now():
            mmr = self.cfg.get("mmr", 3000)
            if self.minerals + self.vespene > float_ceiling(mmr, self.time):
                return True
            limit = self.supply_goal() + (10 if self.threats_near_bases() else 0)
            # (not while its army is short for its level: then the workers are over, not the army)
            if self.supply_used >= limit and not self.army_short() and random.random() > ABOVE_TARGET_KEEP:
                return False
        bank_limit = 500 + 2400 * self.cfg["skip_prod"]
        if self.minerals > bank_limit:
            return True
        if getattr(self, "distracted", False):
            return False
        return random.random() >= self.cfg["skip_prod"]

    def mineral_slots(self) -> int:
        """Workers its mineral lines hold: 2 per field left at each town hall, 16 at most per base. Town
        halls still building count (a player makes the workers to transfer), mined-out bases do not."""
        fields = self.mineral_field
        if not fields:
            return 16 * self.townhalls.amount           # (nothing known about the lines: a full base each)
        return sum(min(16, 2 * fields.closer_than(10, th).amount) for th in self.townhalls)

    def worker_target(self) -> int:
        per_base = self.mineral_slots() + 3 * self.gas_buildings.ready.amount
        cap = self.cfg["max_workers"] + (ZERG_CAP_EXTRA if self.race == Race.Zerg else 0)
        if self.time < 180:
            opening = int(min(cap, max(22, per_base + 4), 12 + 3.6 * self.time / 60))
            if (self.time < 150 or self.race not in (Race.Terran, Race.Protoss)
                    or self.townhalls.amount < 2 or self.cheese or self.early_rush):
                return opening
            # The scripted opener trains 22, but the old curve asked for 21 at
            # 2:30, idling the main until 3:00 even with a natural underway.
            # Bridge toward this game's actual 3:00 draw, not a universal quota.
            trained = macro_targets(self.cfg.get("mmr", 3000), self.race_letter(), 180, self.macro_u)[1]
            goal = worker_goal(180, trained, per_base + 4, cap)
            bridge = OPENER_WORKERS + 1 + int((self.time - 150) // 12)
            return max(opening, min(goal, bridge))
        consumed = 0
        if self.race == Race.Zerg:
            # drones that became buildings count as trained (the data counts workers trained)
            consumed = max(0, self.structures.exclude_type({T.CREEPTUMOR, T.CREEPTUMORBURROWED, T.CREEPTUMORQUEEN}).amount - 1)
        return worker_goal(self.time, self.targets()[1], per_base + 4, cap, consumed)

    def train_at(self, building, unit: T, **kwargs):
        # Unlike BotAI.train and warp_in, Unit.train charges resources but not
        # supply. Reserve accepted orders until the next engine observation.
        before = self.supply_left
        if building.train(unit, **kwargs) and self.supply_left == before:
            used = self.calculate_supply_cost(unit)
            self.supply_left -= used
            self.supply_used += used

    def make_workers(self, worker_type: T):
        if getattr(self, "distracted", False) or self.opener_active():
            return
        committed = self.supply_workers + self.already_pending(worker_type)
        # SCVs and probes each cost one supply. Unit.train reserves minerals only.
        needed = min(self.worker_target() - committed, self.supply_left)
        if needed <= 0:
            return
        if (150 <= self.time < 180 and committed >= OPENER_WORKERS
                and self.noticed_threats()):
            return
        for th in self.townhalls.ready.idle:
            if self.can_afford(worker_type) and self.supply_left > 0:
                before = self.supply_left
                self.train_at(th, worker_type)
                # An idle hall can still reject the order.
                needed -= before - self.supply_left
                if needed <= 0:
                    break

    async def build_supply(self, supply_type: T):
        if self.supply_cap >= 200 or getattr(self, "distracted", False) or self.opener_active():
            return
        buffer = self.cfg["supply_buffer"] + self.production_count * (1.0 if self.cfg["micro"] >= 2 else 0.5)
        pending = self.already_pending(supply_type)
        # (was ">=": with a buffer of 0 a fully blocked bot never built supply -> bronze T/P stuck at 15)
        if self.supply_left > buffer or not self.can_afford(supply_type):
            return
        max_pending = 1 if self.supply_used < 40 else (2 if self.supply_used < 100 else 3)
        if pending >= max_pending:
            return
        if supply_type == T.OVERLORD:
            if self.larva:
                self.train(T.OVERLORD)
            return
        if supply_type == T.SUPPLYDEPOT:
            near = self.start_location.towards(self.game_info.map_center, -4).random_on_distance((4, 10))
        else:  # pylon
            th = self.townhalls.random if self.supply_used > 60 else self.townhalls.first
            near = th.position.towards(self.game_info.map_center, 7).random_on_distance((2, 8))
        await self.build(supply_type, near=near, placement_step=2)

    def take_gas(self, target: int):
        # gas orders target the geyser (a tag): count geysers a worker is heading to with no building yet
        aid = self.game_data.units[self.gas_type.value].creation_ability.exact_id
        heading = 0
        for w in self.workers:
            for o in w.orders:
                if o.ability.exact_id == aid and isinstance(o.target, int):
                    g = self.vespene_geyser.find_by_tag(o.target)
                    if g and not self.gas_buildings.closer_than(1, g):
                        heading += 1
        have = self.gas_buildings.amount + heading
        if have >= target:
            return
        for th in self.townhalls.ready:
            for geyser in self.vespene_geyser.closer_than(10, th):
                if self.gas_buildings.closer_than(1, geyser) or not self.can_afford(self.gas_type):
                    continue
                worker = self.select_build_worker(geyser.position)
                if worker:
                    worker.build_gas(geyser)
                    return

    def base_plan(self) -> tuple:
        """(third, fourth, fifth) base times for this game (drawn from its league on first use)."""
        if self.base_times is None:
            self.base_times = draw_base_times(self.cfg.get("mmr", 3000), self.race_letter(), self.base_q)
            self.log(f"base plan: third {self.base_times[0]:.0f}s, fourth {self.base_times[1]:.0f}s, fifth {self.base_times[2]:.0f}s")
        return self.base_times

    @property
    def third_time(self) -> float:
        return self.base_plan()[0]

    @property
    def gas_type(self) -> T:
        return {Race.Terran: T.REFINERY, Race.Zerg: T.EXTRACTOR, Race.Protoss: T.ASSIMILATOR}[self.race]

    @property
    def townhall_type(self) -> T:
        return {Race.Terran: T.COMMANDCENTER, Race.Zerg: T.HATCHERY, Race.Protoss: T.NEXUS}[self.race]

    def allin_transition(self, why: str):
        self.cfg["max_bases"] = max(3, getattr(self, "allin_bases", 3))
        self.cfg["max_workers"] = max(self.cfg["max_workers"], 50)
        self.worker_mult = 1.0
        self.log(f"{self.time_formatted} all-in over ({why}), playing a normal game from here")

    def max_bases_now(self) -> int:
        """Most live bases it takes: the level's (pass 4's +1 on a maxed bank put 4800 bots on 7-8 town
        halls; real Master players have started 5.5-6 by 15:00). An all-in holds on two bases only
        until its attack is over, or ALLIN_HOLD_S past the level's latest third at the most."""
        if (self.profile.get("style") == "allin" and self.cfg["max_bases"] <= 2 and not self.cheese
                and self.time >= base_latest(self.cfg.get("mmr", 3000), self.race_letter())[0] + ALLIN_HOLD_S):
            self.allin_transition("it has been on two bases long enough")
        return self.cfg["max_bases"]

    def hall_room(self) -> bool:
        """Room for another town hall: live bases under the level's most, and all town halls (mined-out
        ones too) under that + MAX_HALLS_EXTRA."""
        return (self.live_bases() < self.max_bases_now()
                and self.townhalls.amount < self.max_bases_now() + MAX_HALLS_EXTRA)

    async def expand(self):
        th_type = self.townhall_type
        self.check_expansion_order()
        if self.already_pending(th_type) or not self.hall_room():
            return
        # the minerals held for this base (SAVE_FOR_BASE) are for exactly this
        held, self.held_minerals = self.held_minerals, 0
        self.minerals += held
        ordered = False
        try:
            # (straight after a failed spot build() still refuses a second order: starting the new spot's clock
            # then, with its money no longer held, failed it too without a worker ever being sent)
            if self.can_afford(th_type) and self.time - self.order_times.get(th_type, -99) >= 8:
                spot = await self.pick_expansion()
                if spot is None:
                    return
                ordered = bool(await self.build(th_type, near=spot, max_distance=10, random_alternative=False,
                                                placement_step=1))
                if getattr(self, "exp_order", None) is None:
                    self.exp_order = (spot, self.time)
                    self.exp_ordered = ordered
                elif ordered:
                    self.exp_ordered = True     # (the spot keeps its first order time: EXPAND_FAIL_S)
        finally:
            if not ordered:                 # (an order took its cost off already)
                self.minerals -= held
                self.held_minerals = held

    def saving_for_base(self) -> bool:
        """From the third base on: a base is due and none is on the way, so it holds the town hall's cost
        back from everything else (SAVE_FOR_BASE)."""
        now = self.time
        if (self.cheese or self.townhalls.amount < 2 or not self.hall_room()
                or self.already_pending(self.townhall_type) or getattr(self, "exp_order", None) is not None):
            self.save_since = self.base_due_since = None
            return False
        if not self.want_next_base() or not self.expansion_candidates():
            self.save_since = self.base_due_since = None
            return False
        if getattr(self, "base_due_since", None) is None:
            self.base_due_since = now
        if self.unit_value(self.threats_near_bases()) > 300:
            return False                    # defend first
        if self.army_short() and self.idle_production() and now - self.base_due_since < ARMY_BEFORE_BASE_S:
            # pass 4, 3000 PvAI: three idle gateways for 2 minutes while saving. (Only for so long: a 5600
            # Protoss with the smaller army put its third off from 4:00 to 6:14 this way.)
            return False
        if now < self.save_pause_until:
            return False
        if self.save_since is None:
            if now - self.save_look < SAVE_RELOOK_S:
                return False
            self.save_look = now
            if random.random() >= knob(SAVE_FOR_BASE, self.cfg.get("mmr", 3000)):
                return False                # did not think of it this time
            self.save_since = now
            self.log(f"{self.time_formatted} saving for base {self.townhalls.amount + 1}")
        if now - self.save_since > SAVE_MAX_S:
            self.save_since = None
            self.save_pause_until = now + SAVE_PAUSE_S
            self.log(f"{self.time_formatted} gave up saving for a base for now")
            return False
        return True

    def base_reserve(self) -> int:
        """Minerals to hold back this macro check: the town hall's cost while its builder walks to the spot
        or while it saves for the next base; nothing otherwise."""
        if self.cheese:
            return 0
        cost = TOWNHALL_COST.get(self.race, 400)
        self.check_expansion_order()        # clears the order once the town hall is down (or failed)
        if getattr(self, "exp_order", None) is not None and self.exp_ordered:
            return cost
        if self.saving_for_base():
            return cost
        return 0

    def hold_minerals(self) -> int:
        """Take the base reserve out of what the rest of the macro check may spend (the library's
        can_afford reads self.minerals). Returns what was held; release_minerals gives it back."""
        try:
            want = self.base_reserve()
        except Exception:
            want = 0
            self.log("Error in base_reserve:\n" + traceback.format_exc())
        held = int(max(0, min(self.minerals, want)))
        self.minerals -= held
        self.held_minerals = held
        return held

    def release_minerals(self, held: int):
        self.minerals += self.held_minerals
        self.held_minerals = 0

    def check_expansion_order(self):
        """A town hall order that produced nothing within EXPAND_FAIL_S: that spot is skipped for a while."""
        order = getattr(self, "exp_order", None)
        if order is None:
            return
        spot, t = order
        if self.townhalls.closer_than(6, spot) or self.structures.of_type(TOWNHALLS).closer_than(6, spot):
            self.exp_order = None
            self.exp_ordered = False
        elif self.time - t > EXPAND_FAIL_S:
            self.exp_ordered = False
            self.__dict__.setdefault("exp_failed", {})[spot] = self.time
            self.exp_order = None
            self.log(f"{self.time_formatted} expansion at {spot.rounded} did not go down, trying elsewhere")

    def note_lost_halls(self):
        """A town hall that died before it was finished: its spot is left alone for EXPAND_RETRY_S, like
        one where the building could not be placed."""
        building = self.__dict__.setdefault("halls_building", {})
        now = {th.tag: th for th in self.townhalls}
        for tag, pos in list(building.items()):
            if tag in now and not now[tag].is_ready:
                continue
            del building[tag]
            if tag not in now:
                spot = min(self.expansion_locations_list, key=lambda s: s.distance_to(pos))
                self.__dict__.setdefault("exp_failed", {})[spot] = self.time
                self.log(f"{self.time_formatted} lost a town hall under construction at {spot.rounded}, leaving that spot for now")
        for tag, th in now.items():
            if not th.is_ready and tag not in building:
                building[tag] = th.position

    def known_enemy_sites(self):
        """Plan with remembered positions and live contacts, never stale Unit objects."""
        known = self.scouted_sites.copy()
        known.update((s.position, s.type_id) for s in self.enemy_structures)
        return known

    def expansion_candidates(self) -> list:
        """Free expansion spots: none of ours, no known enemy building near, minerals left, not failed lately."""
        self.note_lost_halls()
        failed = getattr(self, "exp_failed", {})
        army = self.enemy_units.filter(lambda u: u.type_id not in NON_ARMY) if self.enemy_units else None
        known = self.known_enemy_sites()
        out = []
        for spot in self.expansion_locations_list:
            if any(th.distance_to(spot) < self.EXPANSION_GAP_THRESHOLD for th in self.townhalls):
                continue
            if army and self.unit_value(army.closer_than(EXPAND_ARMY_CLEAR, spot)) > EXPAND_ARMY_VALUE:
                continue                # an enemy army is standing there (seen: three command centers in a
                                        # row started under one and killed in seconds)
            if any(pos.distance_to(spot) < EXPAND_ENEMY_CLEAR for pos in known):
                continue
            if self.mineral_field.closer_than(10, spot).amount < 3:
                continue
            if self.time - failed.get(spot, -999) < EXPAND_RETRY_S:
                continue
            if self.time < self.exp_shut.get(spot, -1.0):
                continue                # no way there on the ground right now
            out.append(spot)
        return out

    async def pick_expansion(self):
        """The free spot closest to its main by ground. Path lengths are kept once known; a spot no worker can
        walk to is left out and asked about again EXPAND_PATH_RECHECK_S later."""
        cache = self.__dict__.setdefault("exp_path", {})
        # ask for a worker: a path from the main's own centre starts inside the town hall
        walker = self.workers.closest_to(self.start_location) if self.workers else None
        best, best_d = None, float("inf")
        for spot in self.expansion_candidates():
            d = cache.get(spot)
            if d is None:
                try:
                    d = await self.client.query_pathing(walker or self.start_location, spot)
                    if d is None and walker:
                        self.exp_shut[spot] = self.time + EXPAND_PATH_RECHECK_S
                        continue
                except Exception:
                    d = None
                if d is None:
                    d = self.start_location.distance_to(spot) * 1.4
                cache[spot] = d
            if d < best_d:
                best, best_d = spot, d
        return best

    def far_minerals(self, near):
        """Mineral fields anywhere with no known enemy building close, nearest to `near` first."""
        fields = self.mineral_field
        known = self.known_enemy_sites()
        if known:
            fields = fields.filter(lambda m: all(m.distance_to(pos) >= EXPAND_ENEMY_CLEAR for pos in known))
        return fields.sorted_by_distance_to(near) if fields else fields

    def live_bases(self) -> int:
        """Bases that still have minerals to mine. A mined-out base must not count toward max_bases:
        otherwise a long game ends with every mineral line empty, dozens of idle workers and no
        new expansion ever taken."""
        fields = self.mineral_field
        return sum(1 for th in self.townhalls if fields.closer_than(10, th).amount >= 3)

    def want_next_base(self) -> bool:
        b = self.live_bases()
        if self.early_rush and self.time < 330 and b >= 2:
            return False
        if b < 2:
            if self.offbuild and self.race == Race.Zerg and not self.structures(T.SPAWNINGPOOL) \
                    and not self.already_pending(T.SPAWNINGPOOL):
                return False                # pool-first opener
            return self.supply_used >= (16 if self.race == Race.Zerg else 19)
        if self.banked_big:
            return True                 # BANK_BIG x the trigger: put the money into a base
        if self.time >= BASE_FLOAT_FROM_S and self.minerals + getattr(self, "held_minerals", 0) >= BASE_FLOAT:
            return True                 # sitting on two town halls' worth of minerals: one goes into a base
        # (a base's time is when its town hall should be going down: the money is put aside BASE_LEAD_S earlier)
        if b == 2:
            return self.time >= self.third_time - BASE_LEAD_S
        # 4th and 5th: this game's drawn times, or earlier when its bases are saturated.
        third, fourth, fifth = self.base_plan()
        due = (fourth if b == 3 else fifth + 150 * (b - 4)) - BASE_LEAD_S
        # saturated: its mineral lines and gases all full (pass 4 counted gas workers as mineral workers and
        # took the fourth ~2 minutes early at 4800)
        full = self.mineral_slots() + 3 * self.gas_buildings.ready.amount
        return self.supply_workers >= max(16 * b, full) or self.time >= due

    def research_list(self, upgrades):
        if upgrades and self.hard_pressed():
            return                  # its bases are being overrun: the money goes into units first
        for up in upgrades:
            if self.already_pending_upgrade(up) == 0 and self.can_afford(up):
                # One new research per look: the library picks the first idle building, so two orders
                # in one step both landed in the same engineering bay while the second one sat idle.
                if self.research(up):
                    self.log(f"{self.time_formatted} research {up.name}")
                    return

    def up_levels(self, ahead: float = 0.0) -> tuple:
        """(weapons tier, armor tier) it researches up to now (or `ahead` seconds from now), from this
        game's plan; a big bank (BANK_BIG) pulls the plan forward BANK_UPGRADE_PULL seconds."""
        if self.maxed_bank():
            return 3, 3             # maxed with money to spare: every level it can get (MAXED_BANK)
        pull = BANK_UPGRADE_PULL if getattr(self, "banked_big", False) else 0
        return plan_levels(self.upgrade_plan, self.time + ahead + pull)

    def upgrade_tiers(self, weapon1, armor1):
        """The next weapon and armor upgrade to research, if this level goes that far by this time
        (UPGRADE_TIMELINE). One tier at a time: +2 is only asked for once +1 is done."""
        w_lvl, a_lvl = self.up_levels()

        def nxt(first, lvl):
            for up in [first, U(first.value + 1), U(first.value + 2)][:lvl]:
                if self.already_pending_upgrade(up) < 1:
                    return [up]
            return []
        return nxt(weapon1, w_lvl), nxt(armor1, a_lvl)

    def upgrade_buildings(self) -> int:
        """Engineering bays / evolution chambers / forges wanted: one for weapons, two once armor is on the
        plan (UPGRADE_BUILDING_AHEAD seconds early, so the research can start on time)."""
        w_lvl, a_lvl = self.up_levels(ahead=UPGRADE_BUILDING_AHEAD)
        return 2 if a_lvl >= 1 else (1 if w_lvl >= 1 else 0)

    # ------------------------------------------------------------------ opening build order
    def opener_steps(self) -> list:
        return OPENERS.get(self.race_letter(), [])

    def opener_active(self) -> bool:
        """True while it is still on its opening build order (OPENERS)."""
        if self.opener_over:
            return False
        if not self.cheese_picked:
            return False                    # (a few seconds in: it does not know yet whether this game is a cheese)
        why = None
        if self.cheese or not self.opener_steps():
            why = ""
        elif self.opener_i >= len(self.opener_steps()):
            why = "done"
        elif self.time > OPENER_END_S:
            why = f"out of time at step {self.opener_i + 1} of {len(self.opener_steps())}"
        elif self.unit_value(self.threats_near_bases()) >= OPENER_THREAT:
            why = "attacked"
        elif not self.townhalls:
            why = "no town hall"
        if why is None:
            return True
        self.opener_over = True
        self.opener_hold = False
        if why:
            self.log(f"{self.time_formatted} opening build order over ({why}): {self.supply_workers} workers, "
                     f"{self.townhalls.amount} town halls, {self.minerals} minerals")
        return False

    def opener_count(self, what) -> int:
        """How many of this step's thing it has, on the way included."""
        if what == "hall":
            return self.townhalls.amount + self.en_route(self.townhall_type)
        if what == "gas":
            return self.gas_buildings.amount
        n = self.count_with_pending(what)
        if what == T.SUPPLYDEPOT:
            n += self.structures(T.SUPPLYDEPOTLOWERED).amount
        return n

    def opener_tech_ready(self, what) -> bool:
        if what in (T.BARRACKS,):
            return bool(self.structures.of_type({T.SUPPLYDEPOT, T.SUPPLYDEPOTLOWERED}).ready)
        if what == T.FACTORY:
            return bool(self.structures(T.BARRACKS).ready)
        if what == T.GATEWAY:
            return bool(self.structures(T.PYLON).ready)
        if what == T.CYBERNETICSCORE:
            return bool(self.structures(T.PYLON).ready and self.structures(T.GATEWAY).ready)
        if what == "gas":
            return bool(self.structures.of_type({T.BARRACKS, T.GATEWAY}))
        return True

    async def opener_order(self, what):
        """Give the order for one step. Returns True when a worker was sent (None when it cannot tell)."""
        main_spot = self.start_location.towards(self.game_info.map_center, 9)
        if what == "hall":
            await self.expand()
            return bool(self.en_route(self.townhall_type)) or None
        if what == "gas":
            self.take_gas(self.gas_buildings.amount + 1)
            return None
        self.order_times.pop(what, None)            # (build's own 8 s guard; the opener paces itself)
        if what in (T.BARRACKS, T.FACTORY):
            await self.build_production(what, main_spot)
            return bool(self.en_route(what)) or None
        if what == T.SUPPLYDEPOT:
            # inside the main, a little toward the ramp; a wide search so the first try finds room
            near = self.start_location.towards(self.game_info.map_center, 5).random_on_distance((2, 6))
            return await self.build(T.SUPPLYDEPOT, near=near, max_distance=25, placement_step=2)
        if what == T.PYLON:
            near = self.townhalls.first.position.towards(self.game_info.map_center, 7).random_on_distance((2, 8))
            return await self.build(T.PYLON, near=near, max_distance=25, placement_step=2)
        pylons = self.structures(T.PYLON).ready     # gateway, cybernetics core: by the first pylon
        if not pylons:
            return False
        p = pylons.closest_to(self.start_location)
        return await self.build(what, near=p.position.towards(self.game_info.map_center, 3).random_on_distance((1, 5)))

    async def run_opener(self):
        """One look at the opening build order: workers without a pause, never supply blocked, and the
        next step ordered as soon as its supply, its tech and its money are there (plus the league's slack)."""
        steps = self.opener_steps()
        worker = T.SCV if self.race == Race.Terran else T.PROBE
        supply_type = T.SUPPLYDEPOT if self.race == Race.Terran else T.PYLON
        # steps already standing or on the way are done
        seen = {}
        for i, (_, what) in enumerate(steps):
            seen[what] = seen.get(what, 0) + 1
            if i == self.opener_i:
                if self.opener_count(what) >= seen[what] + (1 if what == "hall" else 0):     # (it starts with one town hall)
                    self.opener_i += 1
                    self.opener_ready = None
                    self.opener_hold = False
                    continue
                break
        if self.opener_i >= len(steps):
            return
        due, what = steps[self.opener_i]
        cost = self.townhall_type if what == "hall" else (self.gas_type if what == "gas" else what)
        reached = self.supply_used >= due and self.opener_tech_ready(what)
        # the natural is due: hold units back for it (workers still go; the build assumes them)
        # A blocked natural must not silence production until the four-minute timeout.
        # Keep retrying the expansion, but let normal macro spend after the grace period.
        self.opener_hold = (what == "hall" and self.supply_used >= due - 1
                            and (self.opener_ready is None
                                 or self.time - self.opener_ready < OPENER_RESERVE_S))
        if reached and self.can_afford(cost):
            if self.opener_ready is None:
                self.opener_ready = self.time
            if (self.time - self.opener_ready >= knob(OPENER_SLACK, self.cfg.get("mmr", 3000))
                    and self.time - self.opener_tried >= 2.0):
                self.opener_tried = self.time
                ok = await self.opener_order(what)
                name = what if isinstance(what, str) else what.name.lower()
                self.log(f"{self.time_formatted} opening: {name} at {self.supply_used} supply"
                         + ("" if ok or ok is None else " (no room found, trying again)"))
        elif not reached:
            self.opener_ready = None
        # never supply blocked in the opening: a supply building outside the list if it comes to that
        if (self.supply_left <= 1 and self.supply_cap < 200 and what != supply_type
                and not self.already_pending(supply_type) and self.can_afford(supply_type)
                and self.time - self.opener_tried >= 2.0):
            self.opener_tried = self.time
            await self.opener_order(supply_type)
        # workers, one after another from every finished town hall
        target = OPENER_WORKERS + 16 * max(0, self.townhalls.ready.amount - 1)
        left = target - self.supply_workers - self.already_pending(worker)
        if left > 0:
            for th in self.townhalls.ready.idle:
                if self.can_afford(worker) and self.supply_left > 0:
                    before = self.supply_left
                    self.train_at(th, worker)
                    left -= before - self.supply_left
                    if left <= 0:
                        break

    # ------------------------------------------------------------------ TERRAN
    async def terran_macro(self):
        """HeroMarine's B2GM 3-1-1: reaper expand, factory, 3 rax, 2 ebays, 3rd CC at ~4:27,
        marine-tank timing 20s before +1, then 8 rax / 3 factories / 1 starport / armory."""
        cfg = self.cfg
        rax = self.structures(T.BARRACKS)
        depots = self.structures.of_type({T.SUPPLYDEPOT, T.SUPPLYDEPOTLOWERED})
        main_spot = self.start_location.towards(self.game_info.map_center, 9)
        await self.terran_lift_manager(main_spot)
        self.resume_abandoned_buildings()
        behind = self.start_location.towards(self.game_info.map_center, -3)

        # Depots: lowered normally, raised to wall off when enemy ground units walk up (gold+)
        for d in self.structures.of_type({T.SUPPLYDEPOT, T.SUPPLYDEPOTLOWERED}).ready:
            danger = cfg["micro"] >= 1 and self.enemy_units.closer_than(7, d).filter(
                lambda e: not e.is_flying and e.type_id not in WORKERS)
            if d.type_id == T.SUPPLYDEPOTLOWERED and danger:
                d(A.MORPH_SUPPLYDEPOT_RAISE)
            elif d.type_id == T.SUPPLYDEPOT and not danger:
                d(A.MORPH_SUPPLYDEPOT_LOWER)

        # Orbitals + MULEs (save energy for scans once the push is out)
        if rax.ready:
            for cc in self.townhalls(T.COMMANDCENTER).ready.idle:
                if self.can_afford(T.ORBITALCOMMAND):
                    cc(A.UPGRADETOORBITAL_ORBITALCOMMAND)
        mule_energy = 100 if (self.attacking and cfg["micro"] >= 2) or self.cloak_threat else 50
        for oc in self.townhalls(T.ORBITALCOMMAND).ready:
            # lower ranks forget MULEs sometimes (energy sits around like a real gold player's)
            if random.random() > cfg["inject_rate"] + 0.2:
                continue
            if oc.energy >= mule_energy and self.mineral_field:
                oc(A.CALLDOWNMULE_CALLDOWNMULE, self.mineral_field.closest_to(oc))

        self.make_workers(T.SCV)
        await self.build_supply(T.SUPPLYDEPOT)
        units_done = False
        if self.army_first() and self.wants_army():
            self.terran_units()             # short of army or attacked: units before tech (ARMY_FIRST)
            units_done = True

        # Opener: rax 0:42 -> gas -> reaper/orbital -> CC 1:39 -> factory 2:10 -> gas -> 2 more rax 2:40
        if depots and self.count_with_pending(T.BARRACKS) == 0 and self.can_afford(T.BARRACKS):
            await self.build_production(T.BARRACKS, main_spot)
        if rax:
            self.take_gas(1)
        if rax and self.want_next_base():
            await self.expand()
        if self.offbuild and self.bases() >= 2 and rax.ready and not self.count_with_pending(T.ENGINEERINGBAY) \
                and self.can_afford(T.ENGINEERINGBAY):
            await self.build(T.ENGINEERINGBAY, near=behind.random_on_distance(6))     # Engineering Bay opener
        ebay_first_done = not self.offbuild or self.count_with_pending(T.ENGINEERINGBAY) > 0
        if self.bases() >= 2 and rax.ready and ebay_first_done and self.count_with_pending(T.FACTORY) == 0 and self.can_afford(T.FACTORY):
            await self.build_production(T.FACTORY, main_spot)
        if self.structures(T.FACTORY):
            self.take_gas(2)
            if self.count_with_pending(T.BARRACKS) < 3 and self.can_afford(T.BARRACKS):
                await self.build_production(T.BARRACKS, main_spot)

        # Engineering bays at ~3:52 (+1 weapons, +1 armor)
        ebays_wanted = self.upgrade_buildings()
        if rax.ready and self.count_with_pending(T.ENGINEERINGBAY) < ebays_wanted and self.can_afford(T.ENGINEERINGBAY):
            await self.build(T.ENGINEERINGBAY, near=behind.random_on_distance(6))

        # 3rd CC (~4:27), refineries 3-4 (~4:48)
        if self.structures(T.ENGINEERINGBAY) and self.want_next_base():
            await self.expand()
        if self.bases() >= 3 or self.time > 290:
            self.take_gas({2: 4, 3: 4, 4: 6}.get(self.bases(), 6))

        # 2 missile turrets in the mineral lines (~4:50), diamond+
        if cfg["micro"] >= 2 and self.time > 290 and self.structures(T.ENGINEERINGBAY).ready:
            for th in self.townhalls.ready.take(2):
                minerals = self.mineral_field.closer_than(10, th)
                if minerals and not self.structures(T.MISSILETURRET).closer_than(9, th) and self.can_afford(T.MISSILETURRET):
                    await self.build(T.MISSILETURRET, near=th.position.towards(minerals.center, 3))
                    break

        # Follow-up once the push is out: starport + armory, then 8 rax / 3 factories
        if self.attacking or self.time > 400:
            if self.count_with_pending(T.STARPORT) == 0 and self.can_afford(T.STARPORT):
                await self.build_production(T.STARPORT, main_spot)
            # +2 infantry upgrades need an armory: build it a minute before +2/+2 is due
            if max(self.up_levels(ahead=60)) >= 2 and self.count_with_pending(T.ARMORY) == 0 and self.can_afford(T.ARMORY):
                await self.build(T.ARMORY, near=behind.random_on_distance(6))
            target_rax = self.target_rax()
            if self.count_with_pending(T.BARRACKS) < target_rax and self.can_afford(T.BARRACKS) and self.already_pending(T.BARRACKS) < 2:
                await self.build_production(T.BARRACKS, main_spot)
            target_fac = 3 if cfg["prod_mult"] >= 1 else (2 if cfg["prod_mult"] >= 0.8 else 1)
            if self.bases() >= 3 and self.count_with_pending(T.FACTORY) < target_fac and self.can_afford(T.FACTORY):
                await self.build_production(T.FACTORY, main_spot)
            if self.want_next_base():
                await self.expand()

        # Banked (BANK_*): barracks past the normal target, one at a time; prod_room caps the total.
        if (self.bank_builds() and self.count_with_pending(T.BARRACKS) < self.target_rax() + self.extra_prod()
                and self.already_pending(T.BARRACKS) < 1):
            await self.build_production(T.BARRACKS, main_spot)

        self.terran_addons()

        # Research (before units so it gets priority)
        if self.structures(T.BARRACKSTECHLAB).ready:
            self.research_list([U.STIMPACK, U.SHIELDWALL] + ([U.PUNISHERGRENADES] if cfg["micro"] >= 1 else []))
        if self.structures(T.ENGINEERINGBAY).ready:
            w, a = self.upgrade_tiers(U.TERRANINFANTRYWEAPONSLEVEL1, U.TERRANINFANTRYARMORSLEVEL1)
            self.research_list(w + a)
        if self.structures(T.ARMORY).ready:
            self.research_list(self.maxed_upgrades() or [U.TERRANVEHICLEWEAPONSLEVEL1])

        if not units_done and self.wants_army():
            self.terran_units()

    def terran_timing_ready(self) -> bool:
        """HeroMarine: move out ~20s before +1 weapons finishes, with 3+ tanks."""
        tanks = self.units.of_type({T.SIEGETANK, T.SIEGETANKSIEGED}).amount
        plus1 = self.already_pending_upgrade(U.TERRANINFANTRYWEAPONSLEVEL1)
        first = self.upgrade_plan.get("first")
        if first is None or first > 420:
            plus1 = 1.0                 # no +1 planned in time for this timing: it does not wait for one
        has_tank_factory = bool(self.structures(T.FACTORYTECHLAB))
        army_supply = sum(self.calculate_supply_cost(u.type_id) for u in self.army_units())
        if has_tank_factory:
            return tanks >= 3 and plus1 >= 0.82
        return plus1 >= 0.82 and army_supply >= 30

    def target_rax(self) -> int:
        """Barracks to aim for. Real rated games at 7:40: gold ~3 (2-5), 4800+ ~4; pros reach 8 late.
        gold 4, plat 4, diamond 5, masters 6, GM 7, pro 8."""
        pm = self.cfg["prod_mult"]
        n = int(round(5 * pm)) + (1 if pm >= 1.38 else 0)
        if self.bases() < 3:
            n = min(n, 5)
        return min(8, max(3, n))

    async def build_production(self, building: T, near: Point2):
        if self.time - self.order_times.get(building, -99) < 8:
            return
        if not self.prod_room(building):
            return
        self.order_times[building] = self.time
        pos = await self.find_placement(building, near.random_on_distance((0, 6)), max_distance=25, placement_step=2, addon_place=True)
        if pos:
            worker = self.select_build_worker(pos)
            if worker:
                worker.build(building, pos)
                self.look_at(pos)

    def resume_abandoned_buildings(self):
        """Terran buildings stop when their SCV dies or gets pulled. A half-built factory still
        counts as a factory, so without this the bot never makes tanks/starport (seen in a replay)."""
        # Merging an add-on or upgrading a Command Center needs no SCV.
        sites = self.structures.not_ready
        tags = sites.tags
        self.build_progress = {tag: progress for tag, progress in self.build_progress.items() if tag in tags}
        assigned = set(getattr(self, "unit_tags_received_action", ()))
        assigned.add(self.cheese_worker)
        if self.time < getattr(self, "scout_until", 0):
            assigned.add(self.scout_tag)
        for b in sites:
            if b.type_id not in {T.SUPPLYDEPOT, T.BARRACKS, T.FACTORY, T.STARPORT, T.COMMANDCENTER,
                                 T.REFINERY, T.REFINERYRICH, T.BUNKER, T.ENGINEERINGBAY, T.MISSILETURRET,
                                 T.ARMORY, T.SENSORTOWER, T.GHOSTACADEMY, T.FUSIONCORE}:
                continue
            prog, last_move = self.build_progress.get(b.tag, (-1.0, self.time))
            if b.build_progress > prog + 1e-4:
                self.build_progress[b.tag] = (b.build_progress, self.time)
                continue
            if self.time - last_move < 4 or not self.workers:
                continue
            # Abandoned: low ranks take a while to notice (attention), then send the closest SCV.
            if random.random() > self.cfg.get("attention", 1.0):
                continue
            # A replacement may need more than four seconds to walk over. Wait
            # for the observed order to disappear rather than piling on workers.
            if any(w.order_target == b.tag for w in self.workers):
                continue
            if (any(e.can_attack_ground for e in self.enemy_units.closer_than(10, b))
                    or any(s.type_id == T.BUNKER or s.can_attack_ground
                           for s in self.enemy_structures.closer_than(10, b) if s.is_ready)):
                continue
            free = self.workers.filter(lambda w: w.type_id == T.SCV and w.tag not in assigned
                                       and not w.is_constructing_scv and not w.is_carrying_resource
                                       and (w.is_idle or w.is_gathering) and len(w.orders) <= 1)
            if not free:
                continue                    # (its last SCV is the one building: closest_to on nothing raised)
            scv = free.closest_to(b)
            if scv and scv.smart(b):
                assigned.add(scv.tag)
                self.build_progress[b.tag] = (b.build_progress, self.time)
                self.log(f"{self.time_formatted} resuming abandoned {b.type_id.name}")

    async def terran_lift_manager(self, main_spot: Point2):
        """Lift buildings whose add-on spot is blocked and land them somewhere with room,
        and (gold+) lift burning buildings away from ground-only attackers, landing back later."""
        # 1) Escape: a dying building under ground-only attack lifts off (skipped at bronze/silver).
        if self.cfg["micro"] >= 1:
            for b in self.structures.of_type(set(LIFTABLE)).ready:
                if b.health_percentage > 0.35:
                    continue
                near = self.enemy_units.closer_than(10, b).filter(lambda u: u.type_id not in WORKERS)
                if not near or near.filter(lambda u: u.can_attack_air):
                    continue
                if b.orders:
                    continue  # don't throw away an SCV in production
                b(LIFTABLE[b.type_id][1])
                self.lift_issued_at[b.tag] = self.time
                self.lift_reason[b.tag] = "escape"
                self.lift_home[b.tag] = b.position
                self.log(f"Lifting burning {b.type_id.name} away from ground units")

        # 2) Two build requests are not evidence of a blocked pad. Check the same
        # 2x2 footprint as find_placement(addon_place=True) once per pair of tries.
        # Keep the ten-try production fallback reachable across relocations.
        for b in self.structures.of_type({T.BARRACKS, T.FACTORY, T.STARPORT}).ready.idle:
            if b.has_add_on:
                self.addon_tries.pop(b.tag, None)
                self.addon_checked.pop(b.tag, None)
                continue
            tries = self.addon_tries.get(b.tag, 0)
            if (self.lift_issued_at.get(b.tag) == self.time or tries >= 10
                    or tries - self.addon_checked.get(b.tag, 0) < 2):
                continue
            clear = await self.can_place_single(A.TERRANBUILD_SUPPLYDEPOT, b.add_on_position)
            self.addon_checked[b.tag] = tries
            if clear:
                continue
            b(LIFTABLE[b.type_id][1])
            self.lift_issued_at[b.tag] = self.time
            self.lift_reason[b.tag] = "relocate"
            self.log(f"{self.time_formatted} Lifting {b.type_id.name} to find room for an add-on "
                     f"tag={b.tag} from={b.position} tries={tries}")

        # 3) Flying buildings: move to safety / find a landing spot.
        for f in self.structures.of_type(set(FLYING_TO_GROUND)):
            ground = FLYING_TO_GROUND[f.type_id]
            land = LIFTABLE[ground][2]
            reason = self.lift_reason.get(f.tag, "relocate")
            waited = self.time - self.land_order_time.get(f.tag, -99)
            # Placement picks a random free spot each time, so asking again every 5 s sent it back and forth
            # (real game, 6:46-7:57: 25 orders for two barracks). One on its way is left alone.
            if waited < 5 or (f.orders and reason != "escape" and waited < LAND_REORDER_S):
                continue
            if reason == "escape":
                home = self.lift_home.get(f.tag, f.position)
                if self.enemy_units.closer_than(14, home).exclude_type(WORKERS):
                    f.move(self.start_location.towards(self.game_info.map_center, -6))
                    self.land_order_time[f.tag] = self.time
                    continue
                target = home
            else:
                target = main_spot
            needs_addon = ground in {T.BARRACKS, T.FACTORY, T.STARPORT}
            pos = await self.landing_spot(f, ground, target, needs_addon)
            if pos:
                f(land, pos)
                self.land_spots[f.tag] = pos
                if needs_addon:
                    self.log(f"{self.time_formatted} Land requested {ground.name} tag={f.tag} at={pos}")
                self.land_order_time[f.tag] = self.time
                if reason == "escape":
                    self.lift_reason[f.tag] = "relocate"

    async def landing_spot(self, f, ground, target, needs_addon):
        """A free spot no other lifted building is heading for (and not the one it was just refused)."""
        flying = self.structures.of_type(set(FLYING_TO_GROUND)).tags
        self.land_spots = {tag: p for tag, p in self.land_spots.items() if tag in flying}
        for i in range(5):
            near = target if i == 0 else target.offset((random.randint(-8, 8), random.randint(-8, 8)))
            pos = await self.find_placement(ground, near, max_distance=30, placement_step=2, addon_place=needs_addon)
            if pos and all(abs(pos.x - p.x) >= 5.5 or abs(pos.y - p.y) >= 3 for p in self.land_spots.values()):
                return pos
        return None

    def terran_addons(self):
        for b in self.structures.of_type({T.BARRACKS, T.FACTORY, T.STARPORT}).ready.idle:
            if b.has_add_on or self.lift_issued_at.get(b.tag) == self.time:
                continue
            tries = self.addon_tries.get(b.tag, 0)
            if tries >= 10 or self.time - self.addon_last.get(b.tag, -99) < 6:
                continue
            if b.type_id == T.BARRACKS:
                techlabs = self.structures(T.BARRACKSTECHLAB).amount
                reactors = self.structures(T.BARRACKSREACTOR).amount
                addon = T.BARRACKSTECHLAB if reactors >= 1 and techlabs < 2 else T.BARRACKSREACTOR
            elif b.type_id == T.FACTORY:
                addon = T.FACTORYTECHLAB
            else:
                addon = T.STARPORTREACTOR
            if self.can_afford(addon):
                b.build(addon)
                self.addon_tries[b.tag] = tries + 1
                self.addon_last[b.tag] = self.time

    def terran_units(self):
        marines = self.units(T.MARINE).amount
        marauders = self.units(T.MARAUDER).amount
        for b in self.structures(T.BARRACKS).ready:
            if self.lift_issued_at.get(b.tag) == self.time:
                continue
            if not b.has_add_on and self.addon_tries.get(b.tag, 0) < 10 and self.vespene >= 50:
                continue    # about to get its add-on; with no gas for one it makes marines meanwhile
            slots = 2 if b.has_reactor else 1
            if len(b.orders) >= slots:
                continue
            # Tech-lab barracks make marauders (about 1 per 3 marines; more vs armored units)
            armored = self.seen_enemy_types & {T.STALKER, T.ROACH, T.RAVAGER, T.IMMORTAL, T.SIEGETANK,
                                               T.SIEGETANKSIEGED, T.THOR, T.CYCLONE, T.ADEPT}
            ratio = 2 if armored or self.enemy_race == Race.Protoss else 3
            if self.gas_banked():
                ratio = 1                       # gas sink (GAS_BANK): marauders 1:1
            if b.has_techlab and marauders * ratio < marines and self.can_afford(T.MARAUDER):
                self.train_at(b, T.MARAUDER)
                marauders += 1
                continue
            for _ in range(slots - len(b.orders)):
                if self.can_afford(T.MARINE):
                    self.train_at(b, T.MARINE, queue=True)
                    marines += 1
        tanks = self.units.of_type({T.SIEGETANK, T.SIEGETANKSIEGED}).amount
        for f in self.structures(T.FACTORY).ready.idle:
            if self.lift_issued_at.get(f.tag) == self.time:
                continue
            if f.has_techlab and tanks < self.cfg["tank_cap"] + (2 if self.gas_banked() else 0) \
                    and self.can_afford(T.SIEGETANK):
                self.train_at(f, T.SIEGETANK)
                tanks += 1
            elif not f.has_add_on and self.addon_tries.get(f.tag, 0) >= 10 and self.can_afford(T.WIDOWMINE):
                self.train_at(f, T.WIDOWMINE)
        medivacs = self.units(T.MEDIVAC).amount
        enemy_air = self.enemy_units.filter(lambda u: u.is_flying and u.type_id not in IGNORE_ENEMY).amount
        for s in self.structures(T.STARPORT).ready:
            if self.lift_issued_at.get(s.tag) == self.time:
                continue
            slots = 2 if s.has_reactor else 1
            if len(s.orders) >= slots:
                continue
            vikings = self.units.of_type({T.VIKINGFIGHTER, T.VIKINGASSAULT}).amount
            want_vikings = enemy_air >= 3 or (self.cfg["react"] and self.air_threat and vikings < 4)
            if want_vikings and self.can_afford(T.VIKINGFIGHTER):
                self.train_at(s, T.VIKINGFIGHTER, queue=True)
            elif medivacs < max(2, (marines + marauders) // 7) and self.can_afford(T.MEDIVAC):
                self.train_at(s, T.MEDIVAC, queue=True)
                medivacs += 1

    # ------------------------------------------------------------------ ZERG
    async def zerg_macro(self):
        cfg = self.cfg
        pool = self.structures(T.SPAWNINGPOOL)
        hatch_like = self.townhalls

        await self.build_supply(T.OVERLORD)

        under_attack = bool(self.threats_near_bases())
        deficit = self.worker_target() - self.supply_workers - self.already_pending(T.DRONE)
        drones_needed = deficit > 0
        # One library batch skips larvae already spent on supply this frame.
        if drones_needed and not under_attack and not getattr(self, "distracted", False) and self.larva:
            before = self.supply_left
            batch = int(min(deficit, before, self.larva.amount, 3 if self.supply_used < 60 else 2))
            if batch > 0:
                ordered = self.train(T.DRONE, amount=batch)
                # With direct Unit commands BotAI.do receives a bool and skips supply accounting.
                missing = max(0, ordered - (before - self.supply_left))
                self.supply_left -= missing
                self.supply_used += missing

        # Opener: hatch first, gas, pool
        if self.want_next_base():
            await self.expand()
        if hatch_like.amount >= 2 or self.already_pending(T.HATCHERY) or (self.offbuild and self.supply_used >= 16):
            if not pool and not self.already_pending(T.SPAWNINGPOOL) and self.can_afford(T.SPAWNINGPOOL):
                await self.build(T.SPAWNINGPOOL, near=self.start_location.towards(self.game_info.map_center, 6).random_on_distance(3))
            if pool or self.already_pending(T.SPAWNINGPOOL):
                self.take_gas(1)

        # Queens: one per hatch, plus one extra
        if pool.ready:
            queens = self.units(T.QUEEN).amount + self.already_pending(T.QUEEN)
            for h in hatch_like.ready.idle:
                if queens < min(hatch_like.amount + 1, 7) and self.can_afford(T.QUEEN):
                    self.train_at(h, T.QUEEN)
                    queens += 1
            self.research_list([U.ZERGLINGMOVEMENTSPEED])

        # Tech
        if pool.ready and self.supply_used >= 32 and not self.structures(T.ROACHWARREN) and self.can_afford(T.ROACHWARREN):
            if self.time > (190 if cfg["micro"] >= 2 else 230):
                await self.build(T.ROACHWARREN, near=self.start_location.towards(self.game_info.map_center, 7).random_on_distance(4))
        warren = self.structures(T.ROACHWARREN)
        if warren:
            self.take_gas(3 if self.bases() >= 3 else 2)
        if (warren.ready and not self.townhalls.of_type({T.LAIR, T.HIVE}) and self.units(T.QUEEN).amount >= 2
                and self.time - self.lair_time > 90):
            for h in self.townhalls(T.HATCHERY).ready.idle:
                if self.can_afford(T.LAIR):
                    h(A.UPGRADETOLAIR_LAIR)
                    self.lair_time = self.time
                    break
        lair = self.townhalls.of_type({T.LAIR, T.HIVE})
        evos_wanted = self.upgrade_buildings()
        if pool.ready and self.count_with_pending(T.EVOLUTIONCHAMBER) < evos_wanted and self.can_afford(T.EVOLUTIONCHAMBER):
            await self.build(T.EVOLUTIONCHAMBER, near=self.start_location.towards(self.game_info.map_center, 5).random_on_distance(5))
        if lair.ready:
            self.take_gas({3: 5, 4: 7}.get(self.bases(), 7))
            self.research_list([U.GLIALRECONSTITUTION])
            hydra_time = 270 if (cfg["react"] and self.air_threat) else 330
            if (cfg["micro"] >= 1 or (cfg["react"] and self.air_threat)) and not self.structures(T.HYDRALISKDEN) and self.can_afford(T.HYDRALISKDEN) and self.time > hydra_time:
                await self.build(T.HYDRALISKDEN, near=self.start_location.towards(self.game_info.map_center, 6).random_on_distance(5))
        if self.structures(T.HYDRALISKDEN).ready:
            self.research_list([U.EVOLVEGROOVEDSPINES, U.EVOLVEMUSCULARAUGMENTS])
        if self.structures(T.EVOLUTIONCHAMBER).ready:
            w, a = self.upgrade_tiers(U.ZERGMISSILEWEAPONSLEVEL1, U.ZERGGROUNDARMORSLEVEL1)
            self.research_list(w + a + self.maxed_upgrades())

        # Macro hatch when floating larva-starved minerals
        macro_hatches = sum(1 for h in self.townhalls
                            if min(h.distance_to(e) for e in self.expansion_locations_list) > 4)
        # (banked, BANK_*: up to one more macro hatchery)
        if (self.minerals > 700 and not self.larva and not self.already_pending(T.HATCHERY)
                and macro_hatches < 2 + self.extra_prod() // 2):
            await self.build(T.HATCHERY, near=self.start_location.towards(self.game_info.map_center, 8))

        if (not drones_needed or under_attack) and self.wants_army():
            self.zerg_units()

    def zerg_units(self):
        if not self.larva:
            return

        roaches = self.units(T.ROACH).amount
        hydras = self.units(T.HYDRALISK).amount
        ravagers = self.units(T.RAVAGER).amount + self.already_pending(T.RAVAGER)
        # Morph a few ravagers from roaches (diamond+)
        rav_share = 1 / 3 if self.gas_banked() else 1 / 5          # gas sink (GAS_BANK)
        if self.cfg["micro"] >= 2 and roaches >= 6 and ravagers < roaches * rav_share and self.can_afford(T.RAVAGER):
            r = self.units(T.ROACH).idle.random_or(None)
            if r:
                r(A.MORPHTORAVAGER_RAVAGER)
        for _ in range(self.larva.amount):
            if self.supply_left < 2:
                break
            hydra_ratio = 1.5 if (self.cfg["react"] and self.air_threat) else (1.0 if self.gas_banked() else 0.5)
            if self.structures(T.HYDRALISKDEN).ready and hydras < roaches * hydra_ratio + 2 and self.can_afford(T.HYDRALISK):
                self.train(T.HYDRALISK)
                hydras += 1
            elif self.structures(T.ROACHWARREN).ready and self.can_afford(T.ROACH):
                self.train(T.ROACH)
                roaches += 1
            elif self.structures(T.SPAWNINGPOOL).ready and self.can_afford(T.ZERGLING) and (
                self.vespene < 50 or not self.structures(T.ROACHWARREN).ready
            ):
                self.train(T.ZERGLING)
            else:
                break

    def zerg_injects(self):
        # Only check injects every ~2s; lower levels also "forget" some of them.
        if self.time - getattr(self, "last_inject", -99) < 2:
            return
        self.last_inject = self.time
        self.zerg_queen_extras()
        if random.random() > self.cfg["inject_rate"]:
            return
        hatches = self.townhalls.ready
        for q in self.units(T.QUEEN).filter(lambda q: q.energy >= 25 and not q.is_using_ability(A.EFFECT_INJECTLARVA)):
            if not hatches:
                break
            h = hatches.closest_to(q)
            if h.distance_to(q) < 12 and not h.has_buff(BuffId.QUEENSPAWNLARVATIMER):
                q(A.EFFECT_INJECTLARVA, h)
                self.look_at(h.position)

    # ------------------------------------------------------------------ PROTOSS
    def zerg_queen_extras(self):
        """Transfuse, creep tumors from the spare queen, and overlord spread."""
        cfg = self.cfg
        queens = self.units(T.QUEEN)
        hatches = self.townhalls.ready
        # Transfuse (gold+)
        if cfg["micro"] >= 1:
            for q in queens.filter(lambda q: q.energy >= 50):
                hurt = self.units.filter(lambda u: u.tag != q.tag and u.health_max >= 90
                                         and u.health_percentage < 0.4 and u.distance_to(q) < 7)
                if hurt:
                    q(A.TRANSFUSION_TRANSFUSION, hurt.first)
        # Creep: queens that aren't the "inject queen" of a hatch drop tumors (gold+; more often higher up)
        if cfg["micro"] >= 1 and hatches and random.random() < cfg["inject_rate"]:
            inject_tags = set()
            for h in hatches:
                free = queens.tags_not_in(inject_tags)
                if free:
                    inject_tags.add(free.closest_to(h).tag)
            for q in queens.tags_not_in(inject_tags).filter(lambda q: q.energy >= 25 and q.is_idle):
                home = hatches.closest_to(q)
                for _ in range(6):
                    p = home.position.towards(self.game_info.map_center, random.uniform(6, 11)).random_on_distance(3)
                    if self.has_creep(p) and self.in_pathing_grid(p):
                        q(A.BUILD_CREEPTUMOR_QUEEN, p)
                        break
        # Overlord spread: send early overlords to watch the natural, third and attack paths (gold+)
        if cfg["micro"] >= 1 and self.time < 300:
            sent = getattr(self, "ovi_sent", None)
            if sent is None:
                sent = self.ovi_sent = set()
            spots = sorted(self.expansion_locations_list, key=lambda p: p.distance_to(self.enemy_start))
            for ov in self.units(T.OVERLORD).idle.tags_not_in(sent):
                i = len(sent)
                if i >= min(6, len(spots)):
                    break
                # first one toward the enemy natural, the rest on the middle of the map
                target = spots[1] if i == 0 else spots[min(len(spots) - 1, 2 + i)]
                ov.move(target.towards(self.start_location, 8 if i == 0 else 0))
                sent.add(ov.tag)

    async def spread_creep_tumors(self):
        """Burrowed tumors each spread once, toward the enemy (plat+; reliability scales with rank)."""
        if self.cfg["micro"] < 1 or self.time - getattr(self, "last_tumor", -99) < 3:
            return
        self.last_tumor = self.time
        tumors = self.structures(T.CREEPTUMORBURROWED)
        if not tumors:
            return
        abilities = await self.get_available_abilities(tumors)
        for t, abil in zip(tumors, abilities):
            if A.BUILD_CREEPTUMOR_TUMOR not in abil or random.random() > self.cfg["inject_rate"]:
                continue
            for _ in range(5):
                p = t.position.towards(self.enemy_start, random.uniform(6, 9)).random_on_distance(2)
                if self.has_creep(p) and self.in_pathing_grid(p) and not self.structures.closer_than(1.5, p):
                    t(A.BUILD_CREEPTUMOR_TUMOR, p)
                    break

    async def protoss_macro(self):
        cfg = self.cfg
        gates = self.structures.of_type({T.GATEWAY, T.WARPGATE})
        core = self.structures(T.CYBERNETICSCORE)
        pylons = self.structures(T.PYLON).ready

        self.make_workers(T.PROBE)
        await self.build_supply(T.PYLON)
        self.chrono()
        if not pylons:
            return

        main_pylon = pylons.closest_to(self.start_location) if pylons else None
        units_done = False
        if self.army_first():
            if self.wants_army():
                await self.protoss_units()  # short of army or attacked: units before tech (ARMY_FIRST)
                units_done = True
            elif self.army_short() and self.time - getattr(self, "prod_idle_log", -99.0) >= PROD_IDLE_LOG_S:
                self.prod_idle_log = self.time
                self.log(f"{self.time_formatted} no units this look, army short: "
                         + ("distracted" if getattr(self, "distracted", False) else
                            f"supply {self.supply_used} over its target {self.supply_goal():.0f}"))
        def near_pylon():
            p = pylons.random if pylons.amount > 1 else main_pylon
            return p.position.towards(self.game_info.map_center, 3).random_on_distance((1, 5))

        # Opener: gate -> gas -> nexus -> core -> gas -> warpgate -> robo
        if main_pylon and gates.amount == 0 and not self.already_pending(T.GATEWAY) and self.can_afford(T.GATEWAY):
            await self.build(T.GATEWAY, near=near_pylon())
        if gates:
            self.take_gas(1)
        if gates and self.want_next_base():
            await self.expand()
        if gates.ready and not core and self.can_afford(T.CYBERNETICSCORE):
            await self.build(T.CYBERNETICSCORE, near=near_pylon())
        if core:
            self.take_gas(2)
        if core.ready:
            self.research_list([U.WARPGATERESEARCH])
            if (cfg["micro"] >= 2 and self.bases() >= 2 and self.time > 170
                    and not self.structures(T.SHIELDBATTERY) and self.can_afford(T.SHIELDBATTERY)):
                nat = self.townhalls.closest_to(self.natural)
                nat_pylons = self.structures(T.PYLON).ready.closer_than(12, nat)
                if nat_pylons:
                    await self.build(T.SHIELDBATTERY, near=nat_pylons.first.position.towards(nat.position, 2))
                elif self.can_afford(T.PYLON):
                    await self.build(T.PYLON, near=nat.position.towards(self.game_info.map_center, 5))
            if self.offbuild and not self.count_with_pending(T.FORGE) and self.can_afford(T.FORGE):
                await self.build(T.FORGE, near=near_pylon())                          # Forge-first opener
            forge_first_done = not self.offbuild or self.count_with_pending(T.FORGE) > 0
            if forge_first_done and self.count_with_pending(T.ROBOTICSFACILITY) == 0 and self.can_afford(T.ROBOTICSFACILITY) and self.bases() >= 2:
                await self.build(T.ROBOTICSFACILITY, near=near_pylon())

        # Forges on this game's upgrade plan: one for weapons, a second once armor is due (both at once)
        if core.ready and self.count_with_pending(T.FORGE) < self.upgrade_buildings() and self.can_afford(T.FORGE):
            await self.build(T.FORGE, near=near_pylon())

        # Mid game
        if self.structures(T.ROBOTICSFACILITY):
            target_gates = int(round({2: 3, 3: 6, 4: 9, 5: 11}.get(self.bases(), 3) * cfg["prod_mult"]))
            if self.count_with_pending(T.GATEWAY) + self.structures(T.WARPGATE).amount < max(2, target_gates) and self.can_afford(T.GATEWAY) and self.already_pending(T.GATEWAY) < 2 and pylons:
                await self.build(T.GATEWAY, near=near_pylon())
            self.take_gas({2: 4, 3: 5, 4: 7}.get(self.bases(), 7))
            if self.want_next_base():
                await self.expand()
            if self.bases() >= 3 or self.time > 330:
                if not self.structures(T.TWILIGHTCOUNCIL) and self.can_afford(T.TWILIGHTCOUNCIL):
                    await self.build(T.TWILIGHTCOUNCIL, near=near_pylon())
            if self.time > 300 and not self.structures(T.ROBOTICSBAY) and self.can_afford(T.ROBOTICSBAY):
                await self.build(T.ROBOTICSBAY, near=near_pylon())
            if cfg["micro"] >= 2 and self.bases() >= 3 and self.count_with_pending(T.ROBOTICSFACILITY) < 2 and self.can_afford(T.ROBOTICSFACILITY):
                await self.build(T.ROBOTICSFACILITY, near=near_pylon())

        # Banked (BANK_*): gateways past the normal target, one at a time; prod_room caps the total.
        gate_target = max(2, int(round({2: 3, 3: 6, 4: 9, 5: 11}.get(self.bases(), 3) * cfg["prod_mult"])))
        if (self.bank_builds() and pylons
                and self.count_with_pending(T.GATEWAY) + self.structures(T.WARPGATE).amount < gate_target + self.extra_prod()
                and self.already_pending(T.GATEWAY) < 1):
            await self.build(T.GATEWAY, near=near_pylon())

        # Research
        if self.structures(T.TWILIGHTCOUNCIL).ready:
            ups = [U.CHARGE]
            if cfg["micro"] >= 3:
                ups.append(U.BLINKTECH)
            self.research_list(ups)
        if self.structures(T.ROBOTICSBAY).ready:
            self.research_list([U.EXTENDEDTHERMALLANCE])
        if self.structures(T.FORGE).ready:
            w, a = self.upgrade_tiers(U.PROTOSSGROUNDWEAPONSLEVEL1, U.PROTOSSGROUNDARMORSLEVEL1)
            self.research_list(w + a + self.maxed_upgrades())

        if not units_done and self.wants_army():
            await self.protoss_units()

    def chrono(self):
        for nexus in self.townhalls.ready:
            if nexus.energy < 50:
                continue
            # Lower ranks let chrono energy pile up; pros never do.
            if random.random() > self.cfg["inject_rate"] + 0.1:
                continue
            target = None
            for t in (T.CYBERNETICSCORE, T.ROBOTICSFACILITY, T.FORGE, T.TWILIGHTCOUNCIL):
                busy = self.structures(t).ready.filter(lambda s: not s.is_idle and not s.has_buff(BuffId.CHRONOBOOSTENERGYCOST))
                if busy:
                    target = busy.first
                    break
            if target is None and not nexus.is_idle and not nexus.has_buff(BuffId.CHRONOBOOSTENERGYCOST):
                target = nexus
            if target is None and self.cfg["micro"] >= 2:
                # Diamond+: never bank chrono; dump it on warpgates during a push
                wgs = self.structures(T.WARPGATE).ready.filter(lambda s: not s.has_buff(BuffId.CHRONOBOOSTENERGYCOST))
                if wgs and nexus.energy >= 100:
                    target = wgs.first
            if target:
                nexus(A.EFFECT_CHRONOBOOSTENERGYCOST, target)

    async def protoss_units(self):
        # Robo units
        immortals = self.units(T.IMMORTAL).amount
        colossi = self.units(T.COLOSSUS).amount
        observers = self.units(T.OBSERVER).amount + self.already_pending(T.OBSERVER)
        for robo in self.structures(T.ROBOTICSFACILITY).ready.idle:
            if observers < (1 if self.cfg["micro"] < 2 else 2) and self.can_afford(T.OBSERVER):
                self.train_at(robo, T.OBSERVER)
                observers += 1
            elif self.structures(T.ROBOTICSBAY).ready and colossi < immortals and self.can_afford(T.COLOSSUS):
                self.train_at(robo, T.COLOSSUS)
                colossi += 1
            elif self.can_afford(T.IMMORTAL):
                self.train_at(robo, T.IMMORTAL)
                immortals += 1

        def pick_gate_unit():
            zealots = self.units(T.ZEALOT).amount
            stalkers = self.units(T.STALKER).amount
            if self.cfg["react"] and self.air_threat and self.can_afford(T.STALKER):
                return T.STALKER
            if self.already_pending_upgrade(U.CHARGE) >= 1 and zealots < stalkers and self.can_afford(T.ZEALOT) \
                    and not self.gas_banked():
                return T.ZEALOT
            sentries = self.units(T.SENTRY).amount + self.already_pending(T.SENTRY)
            if self.gas_banked() and sentries < min(3, 1 + self.bases() // 2) and self.can_afford(T.SENTRY):
                return T.SENTRY                 # gas sink (GAS_BANK)
            if self.can_afford(T.STALKER):
                return T.STALKER
            if self.minerals > 300 and self.can_afford(T.ZEALOT):
                return T.ZEALOT
            return None

        # Gateways -> warpgates once the research is done (don't rely on autocast over the API)
        warpgate_done = self.already_pending_upgrade(U.WARPGATERESEARCH) == 1
        if warpgate_done:
            for g in self.structures(T.GATEWAY).ready.idle:
                g(A.MORPH_WARPGATE)
        # Gateways still morphing / before warpgate
        for g in ([] if warpgate_done else self.structures(T.GATEWAY).ready.idle):
            if not self.structures(T.CYBERNETICSCORE).ready:
                break
            u = pick_gate_unit()
            if u and self.supply_left >= 2:
                self.train_at(g, u)
            elif self.army_short() and self.time - getattr(self, "prod_idle_log", -99.0) >= PROD_IDLE_LOG_S:
                self.prod_idle_log = self.time
                self.log(f"{self.time_formatted} gateways idle, army short: "
                         + ("supply blocked" if self.supply_left < 2
                            else f"cannot pay ({int(self.minerals)} minerals, {int(self.vespene)} gas)"))

        # Warpgates: warp in at the pylon closest to the rally point
        warpgates = self.structures(T.WARPGATE).ready
        pylons = self.structures(T.PYLON).ready
        if not warpgates or not pylons:
            return
        rally = self.rally_point()
        # Warp in at one of the pylons nearest the rally (not always the same one: the army standing
        # at the rally blocks the ground around it and the warp-ins fail).
        near_pylons = pylons.closest_n_units(rally, 3)
        abilities = await self.get_available_abilities(warpgates)
        warp_tried = self.__dict__.setdefault("warp_tried", {})
        placed = []
        why = None
        for wg, abil in zip(warpgates, abilities):
            if A.WARPGATETRAIN_ZEALOT not in abil:
                continue
            # one try per warpgate every 2.5 s: a failed warp-in must not be re-ordered every tick
            if self.time - warp_tried.get(wg.tag, -99) < 2.5:
                continue
            u = pick_gate_unit()
            if not u or self.supply_left < 2:
                why = ("supply blocked" if self.supply_left < 2
                       else f"cannot pay ({int(self.minerals)} minerals, {int(self.vespene)} gas)")
                break
            pylon = random.choice(near_pylons)
            pos = await self.find_placement(A.WARPGATETRAIN_STALKER, pylon.position.random_on_distance(4), placement_step=1)
            # find_placement ignores units: skip spots where something of ours is standing or
            # where another warp-in was just ordered this tick
            if pos and not self.units.closer_than(1.2, pos) and all(pos.distance_to(q) > 1.5 for q in placed):
                wg.warp_in(u, pos)
                warp_tried[wg.tag] = self.time
                placed.append(pos)
                self.look_at(pos)
            else:
                why = "no warp-in spot near its pylons"
        if why and self.army_short() and self.time - getattr(self, "prod_idle_log", -99.0) >= PROD_IDLE_LOG_S:
            self.prod_idle_log = self.time
            self.log(f"{self.time_formatted} warpgates idle, army short: {why}")

    # ------------------------------------------------------------------ SCOUTING / REACTIONS
    def track_enemy(self):
        for u in self.enemy_units:
            self.seen_enemy_types.add(u.type_id)
        for u in self.enemy_structures:
            self.seen_enemy_types.add(u.type_id)
        self.note_enemy_army()
        self.note_fights()
        if self.time < 300 and self.cfg["react"]:
            near = self.threats_near_bases().filter(lambda e: e.type_id not in WORKERS)
            if near.amount >= 4 and not self.early_rush:
                self.early_rush = True
                self.log(f"{self.time_formatted} early aggression spotted ({near.amount} units)")

    def note_enemy_army(self):
        """Remember the enemy army units its own units can see right now. Fair information only:
        nothing here comes from outside its vision."""
        now, seen = self.time, self.enemy_army_seen
        cache = self.__dict__.setdefault("_value_cache", {})
        for e in self.enemy_units:
            if (e.type_id in IGNORE_ENEMY or e.type_id in WORKERS or e.is_snapshot
                    or getattr(e, "is_hallucination", False)):
                continue
            v = cache.get(e.type_id)
            if v is None:
                c = self.calculate_unit_value(e.type_id)
                v = cache[e.type_id] = c.minerals + c.vespene
            seen[e.tag] = (v, now)
        for tag in [k for k, (_, ts) in seen.items() if now - ts > ENEMY_MEMORY]:
            del seen[tag]

    async def on_unit_destroyed(self, unit_tag: int):
        # The library only reports enemy deaths that happened in vision; a unit it was looking at
        # a moment ago and saw die leaves its picture of the enemy army.
        rec = self.enemy_army_seen.get(unit_tag)
        if rec and self.time - rec[1] <= 3:
            del self.enemy_army_seen[unit_tag]

    def enemy_seen_value(self) -> int:
        """Value of the enemy army it has seen in the last ENEMY_MEMORY seconds and not seen die."""
        return sum(v for v, _ in self.enemy_army_seen.values())

    def note_fights(self):
        """Army value killed vs lost over the last FIGHT_WINDOW seconds, from its own score."""
        now = self.time
        if now - self.fight_t < 5:
            return
        self.fight_t = now
        try:
            sc = self.state.score
            killed = sc.killed_minerals_army + sc.killed_vespene_army
            lost = sc.lost_minerals_army + sc.lost_vespene_army
        except Exception:
            return
        self.fight_log = [x for x in self.fight_log if now - x[0] <= FIGHT_WINDOW] + [(now, killed, lost)]
        _, k0, l0 = self.fight_log[0]
        # A counterattack can wipe out the advantage while the first victory
        # still dominates the rolling totals. Compare our own score since the
        # win, not since the start of that fight. Never cancel ordinary attacks.
        if self.close_roll and now - self.won_fight_at <= WON_FIGHT_MEMORY:
            kw, lw = getattr(self, "win_score", (killed, lost))
            if (lost - lw >= DECISIVE_KILLED and killed - kw <= DECISIVE_LOSS * (lost - lw)
                    and decisive_win(lost - lw, killed - kw, self.unit_value(self.army_units()) + lost - lw)):
                self.close_roll = False
                self.won_fight_at = -999.0
                self.close_at = None
                self.fight_log = self.fight_log[-1:]  # no second roll for the same fight
                return
        dk = killed - k0
        if decisive_win(dk, lost - l0, self.enemy_seen_value() + dk):
            if now - self.won_fight_at > FIGHT_WINDOW:
                self.win_score = (killed, lost)
                # a new decisive win: decide once whether to act on it
                self.close_roll = random.random() < close_notice(self.cfg.get("mmr", 3000))
                self.log(f"{self.time_formatted} decisive fight won (killed {dk}, lost {lost - l0}); "
                         + ("going for it" if self.close_roll else "does not see it"))
            self.won_fight_at = now
            self.note_alarm()               # just fought: no lapse for LAPSE_CALM_S

    def lead_reason(self, mine: float, army_supply: float):
        """Why it thinks the game is in hand right now (see clearly_ahead), or None."""
        if not CLOSING or self.cheese or self.time < self.close_block_until:
            return None
        mmr = self.cfg.get("mmr", 3000)
        style = CLOSE_STYLE.get(self.profile["style"], 1.0)
        lead = knob(CLOSE_LEAD, mmr) * style
        won = self.close_roll and self.time - self.won_fight_at <= WON_FIGHT_MEMORY
        seen = self.judged(self.enemy_seen_value())
        min_supply = max(12, 0.5 * self.cfg["attack_supply"])
        why = clearly_ahead(mine, seen, won, lead, army_supply, min_supply, CLOSE_AFTER_FIGHT * style)
        if why == "much bigger army" and self.time >= self.big_army_ok_until:
            # without a fight: it only looks now and then, with the same chance to act on it
            if self.time < self.big_army_look:
                return None
            self.big_army_look = self.time + LEAD_RELOOK
            if random.random() >= close_notice(mmr):
                return None
            self.big_army_ok_until = self.time + 2 * LEAD_RELOOK
        return why

    def static_defense_value(self, pos: Point2, radius: float = 15) -> int:
        return sum(STATIC_VALUE.get(s.type_id.name, 0) for s in self.enemy_structures if s.distance_to(pos) < radius)

    @property
    def air_threat(self) -> bool:
        return bool(self.seen_enemy_types & AIR_THREATS)

    @property
    def cloak_threat(self) -> bool:
        return self.cloak_suspected or bool(self.seen_enemy_types & CLOAK_THREATS)

    def scout_route(self):
        # The army rotates scout_targets as it sweeps. Recover the natural
        # from map geometry instead of assuming index 1 still means natural.
        sites = sorted(self.scout_targets, key=self.enemy_start.distance_to)
        outer = [pos for pos in sites if pos.distance_to(self.enemy_start) > 6]
        front = outer[:1] + [self.enemy_start]
        defenses = [pos for pos, kind in self.scouted_sites.items()
                    if kind in (T.BUNKER, T.PHOTONCANNON, T.SPINECRAWLER)]
        def open_site(target):
            return not self.is_visible(target) and all(pos.distance_to(target) > 11 for pos in defenses)

        # Once the front is fortified or the natural has been confirmed,
        # check an expansion rather than repeating the same dive through it.
        guarded = any(pos.distance_to(target) <= 11 for target in front for pos in defenses)
        expanded = outer and any(kind in TOWNHALLS and pos.distance_to(outer[0]) < 6
                                 for pos, kind in self.scouted_sites.items())
        flanks = [pos for pos in outer[1:4] if open_site(pos)
                  and pos.distance_to(self.enemy_start) < pos.distance_to(self.start_location)]
        if guarded or (expanded and self.next_scout and flanks):
            last = getattr(self, "last_scout_site", None)
            return sorted(flanks, key=lambda pos: pos == last)[:1]
        return [pos for pos in front if open_site(pos)] + flanks[:1]

    def do_scouting(self):
        due = self.next_scout < len(self.scout_times) and self.time >= self.scout_times[self.next_scout]
        every = self.cfg["rescout_every"]
        if not due and every and self.time > 330 and self.time >= getattr(self, "last_scout_time", 0) + every:
            due = True
        if not due or self.time < getattr(self, "scout_retry", 0):
            return
        # Keep defenders home and never cancel a builder or sacrifice a
        # replacement worker just because the scheduled scout was due.
        scout = None
        if not self.noticed_threats():
            busy = getattr(self, "unit_tags_received_action", set())
            if self.time <= 240:
                pool = self.workers.filter(lambda w: w.tag != self.cheese_worker and
                                           (w.is_idle or w.is_gathering) and not w.is_carrying_resource)
            else:
                pool = self.units.of_type({T.MARINE, T.ZERGLING, T.ADEPT, T.REAPER, T.HELLION, T.ZEALOT})
                pool = pool.tags_not_in(self.harass_tags).filter(lambda u: not u.is_attacking and u.health_percentage > .5)
            pool = pool.tags_not_in(busy)
            if pool:
                scout = pool.closest_to(self.enemy_start)
        route = self.scout_route() if scout else []
        if not route:
            if getattr(self, "scout_deadline", None) is None:
                self.scout_deadline = self.time + 30
            if self.time < self.scout_deadline:
                self.scout_retry = self.time + 5
                return
        self.scout_deadline = None
        self.next_scout += 1
        self.last_scout_time = self.time
        if route:
            self.last_scout_site = route[0]
            self.scout_tag = scout.tag
            self.scout_until = self.time + 75
            for i, target in enumerate(route):
                scout.move(target, queue=i > 0)
            scout.move(self.start_location, queue=True)

    async def react_to_enemy(self):
        """Static defense, detection and composition changes based on what it has seen."""
        needs_static = self.air_threat or self.cloak_threat
        static = {Race.Terran: T.MISSILETURRET, Race.Zerg: T.SPORECRAWLER, Race.Protoss: T.PHOTONCANNON}[self.race]
        prereq = {Race.Terran: T.ENGINEERINGBAY, Race.Zerg: T.SPAWNINGPOOL, Race.Protoss: T.FORGE}[self.race]
        if needs_static:
            if not self.structures(prereq) and not self.already_pending(prereq) and self.can_afford(prereq):
                if self.race == Race.Protoss:
                    pylons = self.structures(T.PYLON).ready
                    if pylons:
                        await self.build(T.FORGE, near=pylons.closest_to(self.start_location).position.towards(self.game_info.map_center, 3))
                elif self.race == Race.Terran:
                    await self.build(T.ENGINEERINGBAY, near=self.start_location.towards(self.game_info.map_center, -3).random_on_distance(6))
            elif self.structures(prereq).ready:
                for th in self.townhalls.ready:
                    minerals = self.mineral_field.closer_than(10, th)
                    if not minerals or self.structures(static).closer_than(9, th):
                        continue
                    if self.can_afford(static):
                        spot = th.position.towards(minerals.center, 3)
                        if self.race == Race.Protoss and not self.structures(T.PYLON).closer_than(6, spot):
                            await self.build(T.PYLON, near=spot)
                        else:
                            await self.build(static, near=spot)
                        break
        # Detection with the army
        if self.cloak_threat:
            if self.race == Race.Zerg and self.townhalls.of_type({T.LAIR, T.HIVE}).ready:
                if self.units(T.OVERSEER).amount + self.already_pending(T.OVERSEER) < 2 and self.units(T.OVERLORD):
                    if self.can_afford(T.OVERSEER):
                        self.units(T.OVERLORD).closest_to(self.start_location)(A.MORPH_OVERSEER)
        # Anti-rush: one defensive structure at the natural, hold the expansion
        if self.early_rush and self.time < 360 and self.bases() <= 2:
            nat_th = self.townhalls.closest_to(self.natural) if self.townhalls else None
            if nat_th:
                spot = nat_th.position.towards(self.game_info.map_center, 5)
                if self.race == Race.Terran and self.structures(T.BARRACKS).ready and not self.structures(T.BUNKER) and self.can_afford(T.BUNKER):
                    await self.build(T.BUNKER, near=spot)
                elif self.race == Race.Zerg and self.structures(T.SPAWNINGPOOL).ready and self.structures(T.SPINECRAWLER).amount < 2 and self.can_afford(T.SPINECRAWLER):
                    await self.build(T.SPINECRAWLER, near=spot)
                elif self.race == Race.Protoss and self.structures(T.CYBERNETICSCORE).ready and not self.structures(T.SHIELDBATTERY) and self.can_afford(T.SHIELDBATTERY):
                    pylons = self.structures(T.PYLON).ready
                    if pylons:
                        await self.build(T.SHIELDBATTERY, near=pylons.closest_to(spot).position)

    # ------------------------------------------------------------------ ARMY
    def rally_point(self) -> Point2:
        if self.bases() >= 2:
            return self.natural.towards(self.game_info.map_center, 7)
        return self.main_base_ramp.top_center.towards(self.start_location, 3)

    def threats_near_bases(self):
        near = self.enemy_units.filter(
            lambda e: e.type_id not in IGNORE_ENEMY and not e.is_snapshot
            and any(e.distance_to(th) < 22 for th in self.townhalls)
        )
        # A scouting worker (or two) is not an attack; 3+ workers is a worker rush / cannon rush.
        if near and near.of_type(WORKERS).amount == near.amount and near.amount < 3:
            return near.subgroup([])
        return near

    def army_units(self):
        army = self.units.exclude_type(NON_ARMY)
        if getattr(self, "scout_tag", None) and self.time < getattr(self, "scout_until", 0):
            army = army.tags_not_in({self.scout_tag})
        return army

    def judged(self, value: float) -> float:
        """An enemy force as this player reads it: off by up to cfg["misjudge"] either way, and the
        read only changes every few seconds (so it does not average out by looking again)."""
        if self.time - getattr(self, "judge_t", -99) > 8:
            self.judge_t = self.time
            m = self.cfg.get("misjudge", 0)
            self.judge_f = 1 + random.uniform(-m, m)
        return value * self.judge_f

    def unit_value(self, units) -> int:
        total = 0
        for u in units:
            c = self.calculate_unit_value(u.type_id)
            total += c.minerals + c.vespene
        return total

    def attack_target(self, army_center: Point2) -> Point2:
        known = self.known_enemy_sites()
        if known and getattr(self, "dead_spots", None):
            known = {p: kind for p, kind in known.items() if not self.written_off(p)}
        if self.closing_now():
            bases = [p for p, kind in known.items() if kind in TOWNHALLS]
            if bases:
                return min(bases, key=army_center.distance_to)
        if known:
            return min(known, key=army_center.distance_to)
        # Nothing known: sweep expansions closest to the enemy start.
        if self.scout_targets:
            for _ in range(len(self.scout_targets)):
                target = self.scout_targets[0]
                if self.units.closer_than(6, target) or self.written_off(target):
                    self.scout_targets.append(self.scout_targets.pop(0))
                    continue
                return target
            return self.scout_targets[0]
        return self.enemy_start

    def run_harass(self, army):
        """Multi-prong / base denial: a small squad hits the enemy base furthest from the main fight."""
        squad = army.tags_in(self.harass_tags)
        self.harass_tags = set(squad.tags)
        enemy_ths = [pos for pos, kind in self.known_enemy_sites().items() if kind in TOWNHALLS]
        start_new = False
        if not squad:
            army_supply = sum(self.calculate_supply_cost(u.type_id) for u in army)
            if self.cfg["multiprong"] and self.attacking and army_supply >= 30:
                start_new = True
            if self.cfg["deny"] and len(enemy_ths) >= 3 and army_supply >= 20 and not self.threats_near_bases():
                start_new = True
            if self.harass_always and self.time > 300 and army_supply >= 16 and not self.threats_near_bases() \
                    and self.time - getattr(self, "last_harass_time", -99) > 100:
                start_new = True
        if start_new and self.time - getattr(self, "last_harass_time", -99) < 45:
            start_new = False
        if start_new and enemy_ths:
            main_target = self.attack_target(army.center)
            target = max(enemy_ths, key=lambda t: t.distance_to(main_target) + 0.01 * t.distance_to(self.enemy_start))
            pool = army.of_type(HARASS_TYPES).sorted(lambda u: u.distance_to(target))
            squad = pool.take(self.cfg["harass_size"])
            if squad.amount >= 4:
                self.harass_tags = set(squad.tags)
                self.harass_target = target
                self.last_harass_time = self.time
                med = self.units(T.MEDIVAC).idle.first if self.units(T.MEDIVAC).idle else None
                if med:
                    med.move(target)
                self.log(f"{self.time_formatted} harass squad of {squad.amount} -> base at {target.rounded}")
            else:
                squad = army.tags_in(set())
        if squad:
            done = self.harass_target is None or (
                squad.closer_than(10, self.harass_target) and self.is_visible(self.harass_target)
                and not self.enemy_structures.closer_than(8, self.harass_target)
            )
            if done:
                self.harass_tags = set()
                self.harass_target = None
            else:
                for u in squad:
                    workers = self.enemy_units.of_type(WORKERS).closer_than(10, u)
                    u.attack(workers.closest_to(u) if workers else self.harass_target)
        return army.tags_not_in(self.harass_tags)

    def wave_gap(self) -> float:
        return 600.0 / league_num(self.cfg.get("mmr", 3000), lambda lg: WAVES_PER_10[lg])

    def note_wave(self):
        """An attack wave went out: the next one (poke or main attack) is due one wave gap x WAVE_GAP later."""
        self.last_wave_t = self.time
        self.next_poke_at = self.time + self.wave_gap() * random.uniform(*WAVE_GAP)

    def wave_clock_ok(self, urgent: bool = False) -> bool:
        """May a wave go out now (WAVE_GAP)? Trading on a maxed bank never waits (TRADING_PHASE_S: its
        move-outs are one long wave). A kill push waits only KILL_PUSH_COOLDOWN_S since the last kill push.
        Maxed without a bank waits a fixed WAVE_URGENT_GAP x the gap; before the first wave a normal one
        waits for this game's first attack."""
        if self.trading():
            return True
        if urgent:
            return self.time >= getattr(self, "last_kill_push_t", -999.0) + KILL_PUSH_COOLDOWN_S
        last = getattr(self, "last_wave_t", None)
        if self.supply_used >= MAXED_SUPPLY:
            return last is None or self.time >= last + WAVE_URGENT_GAP * self.wave_gap()
        return self.next_poke_at is None or self.time >= self.next_poke_at

    def trading_phase(self) -> bool:
        """It traded on a maxed bank within the last TRADING_PHASE_S: its move-outs are one wave."""
        if self.trading():
            self.trade_seen_t = self.time
        return self.time - getattr(self, "trade_seen_t", -999.0) <= TRADING_PHASE_S

    def main_attack_ready(self, army_supply: float) -> bool:
        """The main army would move out now if the wave clock let it."""
        return (self.time >= getattr(self, "retreat_until", 0)
                and (army_supply >= self.attack_threshold or self.supply_used >= MAXED_SUPPLY))

    def run_poke(self, army):
        """First attack and attack waves (FIRST_ATTACK, WAVES_PER_10): a small squad at the enemy's natural
        or third when nothing has attacked for a while. Returns the army without the squad."""
        squad = army.tags_in(self.poke_tags)
        self.poke_tags = set(squad.tags)
        if squad:
            near = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS
                                           and e.distance_to(squad.center) < 12)
            # A small ground raid should back off from a fortified mineral line even
            # when there are no mobile defenders. Only count visible, working defenses.
            center = squad.center
            ground = any(not u.is_flying for u in squad)
            fort = sum(STATIC_VALUE[s.type_id.name] for s in self.enemy_structures
                       if s.type_id in (T.PHOTONCANNON, T.SPINECRAWLER, T.PLANETARYFORTRESS)
                       and (ground or s.type_id == T.PHOTONCANNON) and not s.is_snapshot
                       and s.is_ready and s.distance_to(center) < 10
                       and (s.type_id != T.PHOTONCANNON or s.is_powered))
            bigger = bool(near or fort) and self.judged(self.unit_value(near) + fort) > 1.5 * self.unit_value(squad)
            if bigger and fort and center.distance_to(self.poke_target) < 12:
                self.poke_rebuff = (self.poke_target, self.time + 90)
            home_hit = self.unit_value(self.noticed_threats()) > 300      # its own bases attacked: come home
            if (self.time > self.poke_until or squad.amount < 0.5 * self.poke_start or bigger or home_hit
                    or self.closing_now()):           # a closing push takes the squad along
                self.log(f"{self.time_formatted} poke over ({squad.amount} of {self.poke_start} back)")
                self.poke_tags = set()
                return army
            for u in squad:
                workers = self.enemy_units.of_type(WORKERS).closer_than(10, u)
                u.attack(workers.closest_to(u) if workers else self.poke_target)
            return army.tags_not_in(self.poke_tags)
        due = self.next_poke_at is not None and self.time >= self.next_poke_at
        if not due or self.cheese or self.attacking or self.noticed_threats():
            return army
        if self.main_attack_ready(sum(self.calculate_supply_cost(u.type_id) for u in army)):
            return army                                 # the main army goes instead (army_control)
        pool = army.of_type(HARASS_TYPES) or army.filter(lambda u: u.type_id not in SUPPORT)
        need = POKE_MIN_EARLY if self.time < 300 else POKE_MIN_LATE
        if pool.amount < need:
            self.next_poke_at = self.time + 15           # not enough units yet: look again shortly
            return army
        targets = self.scout_targets[1:3] or self.scout_targets[:1]
        # After seeing a stronghold, check the other base on the next raid.
        avoided, until = getattr(self, "poke_rebuff", (None, 0))
        if self.time < until:
            targets = [p for p in targets if p != avoided] or targets
        self.poke_target = random.choice(targets)
        squad = pool.sorted(lambda u: u.distance_to(self.poke_target)).take(int(knob(POKE_SIZE, self.cfg.get("mmr", 3000))))
        self.poke_tags, self.poke_start, self.poke_until = set(squad.tags), squad.amount, self.time + POKE_S
        self.pokes += 1
        self.note_wave()
        self.log(f"{self.time_formatted} poke with {squad.amount} units at {self.poke_target.rounded}")
        for u in squad:
            u.attack(self.poke_target)
        return army.tags_not_in(self.poke_tags)

    def chase_scout(self, threats):
        """One worker runs a lone scouting worker out of the main, then goes back to mining (every rank
        does this in PiG's build). It used to add the nearest worker on every look, and none came back."""
        chaser = self.workers.find_by_tag(self.chaser_tag) if self.chaser_tag else None
        scouts = self.enemy_units.of_type(WORKERS).filter(lambda e: e.distance_to(self.start_location) < 18)
        if self.chaser_tag:
            if (chaser and scouts and not threats and self.time < 300
                    and chaser.distance_to(self.start_location) < CHASE_LEASH):
                if not chaser.is_attacking:
                    chaser.attack(scouts.closest_to(chaser))
                return
            self.chaser_tag = None
            if chaser and self.mineral_field and self.townhalls:
                chaser.gather(self.mineral_field.closest_to(self.townhalls.closest_to(chaser)))
            return
        if threats or self.time >= 300 or not scouts or not self.workers:
            return
        chaser = self.workers.closest_to(scouts.first)
        if chaser.distance_to(scouts.first) < 15 and not chaser.is_attacking:
            self.chaser_tag = chaser.tag
            chaser.attack(scouts.first)

    def army_control(self):
        army = self.army_units()
        if (self.cfg["multiprong"] or self.cfg["deny"] or self.harass_always) and army:
            army = self.run_harass(army)
        if army:
            army = self.run_poke(army)
        support = self.units.of_type(SUPPORT)
        queens = self.units(T.QUEEN)
        threats = self.noticed_threats()
        rally = self.rally_point()

        self.chase_scout(threats)

        # Queens only defend near home
        for q in queens:
            if threats and threats.closest_to(q).distance_to(q) < 12:
                q.attack(threats.closest_to(q))

        if not army:
            for s in support:
                s.move(rally)
            return

        army_supply = sum(self.calculate_supply_cost(u.type_id) for u in army)
        center = army.center
        sup = lambda us: sum(self.calculate_supply_cost(u.type_id) for u in us)

        # ---- decide whether to launch an attack (same triggers as before) ----
        # Terran: HeroMarine timing
        if self.race == Race.Terran and not self.attacking and not getattr(self, "timing_done", False) and self.terran_timing_ready():
            self.attacking = True
            self.timing_done = True
            self.attack_threshold = max(20, army_supply * 0.6)
            self.log(f"{self.time_formatted} timing attack with {army_supply:.0f} army supply")
            self.note_wave()
        # Protoss gateway poke (~3:00, plat+): first zealot/stalkers pressure the natural, then home.
        if (LEGACY_PROTOSS_POKE and self.race == Race.Protoss and self.cfg["micro"] >= 1 and not self.cheese
                and not getattr(self, "poke_done", False) and 170 < self.time < 240
                and army.of_type({T.ZEALOT, T.STALKER, T.ADEPT}).amount >= 3):
            self.poke_done = True
            self.poke_end = self.time + 55
            self.attacking = True
            self.log(f"{self.time_formatted} gateway poke with {army.amount} units")
        if getattr(self, "poke_end", None) and self.time > self.poke_end:
            self.poke_end = None
            self.attacking = False
        # After a retreat it regroups for a while instead of walking straight back in.
        under_attack = bool(threats) and self.unit_value(threats) > 300
        # With the game in hand (just won a fight / much bigger army than it has seen) it goes now:
        # no waiting for the usual army size or the regroup timer, after the league's move-out delay.
        # An attack that is already out and wins its fight becomes a closing push the same way.
        busy = self.closing_now() or under_attack or bool(getattr(self, "poke_end", None))
        lead = None if busy else self.lead_reason(self.unit_value(army), army_supply)
        if lead:
            if self.close_at is None:
                self.close_at = self.time + closing_delay(self.cfg.get("mmr", 3000))
            out = self.attacking and bool(getattr(self, "wave_tags", None))
            if self.time >= self.close_at and (out or self.wave_clock_ok(urgent=True)):
                self.close_at = self.go_at = None
                self.attacking = self.closing = True
                self.close_peak = 0
                self.close_progress = (self.time, self.kills_total())
                if out:
                    # the wave that is already out pushes on: no new wave (WAVE_URGENT_GAP)
                    self.log(f"{self.time_formatted} the attack out becomes a kill push ({lead}): army "
                             f"{self.unit_value(army)} vs {self.enemy_seen_value()} seen")
                else:
                    self.note_wave()
                    self.last_kill_push_t = self.time
                    self.log(f"{self.time_formatted} going for the kill ({lead}): army {self.unit_value(army)} "
                             f"vs {self.enemy_seen_value()} seen, {army_supply:.0f} army supply")
        else:
            self.close_at = None
        if self.trading() and under_attack:
            # maxed on a bank: only a raid worth a real share of the army keeps it in
            under_attack = self.judged(self.unit_value(threats)) > CLOSE_HOME_FRAC * self.unit_value(army)
        if (not self.attacking and not under_attack
                and (self.time >= getattr(self, "retreat_until", 0)
                     or (self.trading() and self.time >= self.trade_hold_until))
                and (army_supply >= self.attack_threshold or self.supply_used >= 190)
                and self.wave_clock_ok()):
            # deciding to go takes a moment too (a few seconds at gold, almost none for a pro)
            if getattr(self, "go_at", None) is None:
                self.go_at = self.time + self.cfg.get("decide", 0) * random.uniform(0.5, 1.5)
            if self.time >= self.go_at:
                self.go_at = None
                self.attacking = True
                self.closing = False
                if self.trading() and getattr(self, "trade_wave_on", False) and self.trading_phase():
                    # trading: the same long wave goes back out (not a new wave, no wave clock)
                    self.log(f"{self.time_formatted} trading: back out with {army_supply:.0f} army supply")
                else:
                    self.log(f"{self.time_formatted} moving out with {army_supply:.0f} army supply")
                    self.note_wave()
                self.trade_wave_on = self.trading()
        elif not self.attacking:
            self.go_at = None

        # ---- attack in WAVES ----
        # Before: every unit, including ones that just hatched at home, was told to attack, and the
        # attack only ended when the TOTAL army was small, so it became an endless one-by-one stream.
        # Now the units that move out are the wave; new units wait at the rally and join in groups.
        wave_tags = getattr(self, "wave_tags", set())
        if not self.attacking:
            wave_tags = set()
            self.wave_watch = None
        elif not wave_tags:
            wave_tags = set(army.tags)
            self.wave_start = max(1.0, army_supply)
        wave = army.tags_in(wave_tags)
        home = army.tags_not_in(wave_tags)
        if self.attacking:
            wave_supply = sup(wave)
            end = None
            if self.closing and wave:
                self.close_peak = max(getattr(self, "close_peak", 0), self.unit_value(wave))
                t0, k0 = getattr(self, "close_progress", (self.time, self.kills_total()))
                if self.kills_total() > k0:
                    self.close_progress = (self.time, self.kills_total())
            # trading on a maxed bank the wave stays out while the remax streams in (TRADE_*)
            dead = TRADE_WAVE_END if self.trading() else 0.35
            if wave_supply < dead * self.wave_start and not getattr(self, "poke_end", None):
                end = "wave mostly dead"
            elif self.closing and wave and self.time - self.close_progress[0] > CLOSE_STALL_S:
                end = "closing push stalled, nothing killed"
            elif (self.closing and wave and not self.trading()
                  and self.unit_value(wave) < CLOSE_KEEP * self.close_peak):
                end = "closing push losing too much, pulling back"
            elif self.closing and wave:
                # closing push, every level: re-read the fight each look and turn around from a bigger army
                wc = wave.center
                near = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS
                                               and e.distance_to(wc) < 15)
                end = should_fall_back(self.unit_value(wave.closer_than(15, wc)),
                                       self.judged(self.unit_value(near) + self.static_defense_value(wc)) if near else 0,
                                       self.unit_value(wave), self.judged(self.enemy_seen_value()),
                                       self.fight_ratio())
            elif self.cfg["micro"] >= 2 and wave:
                # diamond+: pull back from fights it is clearly losing
                wc = wave.center
                near = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.type_id not in WORKERS
                                               and e.distance_to(wc) < 15)
                if near and self.judged(self.unit_value(near)) > self.fight_ratio() * self.unit_value(wave.closer_than(15, wc)):
                    end = "losing fight, retreating"
            if end is None and wave and not self.closing:     # (a kill push has its own: CLOSE_STALL_S)
                end = self.wave_progress(wave)          # WAVE_STALL_S: going nowhere, nothing hit
            if end:
                self.log(f"{self.time_formatted} attack over ({end})")
                self.attacking = False
                if self.closing:
                    # the lead was not what it looked like: no new closing push until it has regrouped
                    self.closing = False
                    self.won_fight_at = -999.0
                    self.close_roll = False
                    self.close_block_until = self.time + 45
                self.waves_failed += 1
                self.retreat_until = self.time + (12 if self.cheese else random.uniform(20, 40))
                self.trade_hold_until = self.time + random.uniform(*TRADE_REGROUP_S)
                if self.tilt > 0.5 and float(self.profile.get("tilt", 0.3)) > 0.5:
                    # tilted: goes again too early instead of rebuilding properly
                    self.attack_threshold = max(12, self.attack_threshold * 0.8)
                else:
                    self.attack_threshold = min(150, self.attack_threshold + 10)
                if self.profile["style"] == "allin" and self.cfg["max_bases"] <= 2:
                    # the all-in didn't kill: transition to a normal game, behind (was: only after two
                    # failed waves, which left all-in bots on two bases for most of every game)
                    self.allin_transition("its attack did not end the game")
                wave_tags = set()
                wave = army.tags_in(set())
                home = army
            else:
                # reinforcements leave home as a group, not one at a time
                batch = 2 if self.cheese else max(6, (TRADE_BATCH if self.trading() else 0.25) * self.wave_start)
                if home and sup(home) >= batch and not threats:
                    wave_tags |= set(home.tags)
                    wave = army.tags_in(wave_tags)
                    home = army.tags_in(set())
                    self.wave_start = max(self.wave_start, sup(wave))   # the attack ends vs its peak size
        self.wave_tags = wave_tags

        # Big counter-attack on its bases: the wave comes home (gold+); bronze/silver base-trade.
        inc = self.incident
        overreact = bool(inc and inc["noticed"] and inc["reaction"] == "overreact" and not self.cheese)
        if wave and threats and (self.cfg["micro"] >= 1 or overreact):
            raid = self.judged(self.unit_value(threats))
            # closing out: a small raid at home does not turn the whole winning army around
            # (so does trading on a maxed bank: a few units at home handle it while it remaxes)
            shrug = (self.closing or self.trading()) and raid < CLOSE_HOME_FRAC * self.unit_value(wave)
            if overreact or (raid > max(300, 1.5 * self.unit_value(home)) and not shrug):
                self.closing = False
                self.log(f"{self.time_formatted} pulling the army home to defend" + (" (panic)" if overreact else ""))
                self.note_alarm()
                self.attacking = False
                self.wave_tags = set()
                self.retreat_until = max(getattr(self, "retreat_until", 0), self.time + 10 + 2 * self.cfg.get("decide", 0))   # deal with it before going again
                home = army
                wave = army.tags_in(set())
                if overreact:
                    inc["reaction"] = "proper"      # one panic per raid
                    self.attack_threshold = max(self.attack_threshold, sup(army) + 6)

        # ---- orders ----
        def fight_group(group, target_pos, key="wave"):
            if not group:
                return
            gc = group.center
            regroup = False
            if self.cfg["regroup"] and group.amount >= 8:
                radius = 14 + 0.1 * max(0, group.amount - 20)
                spread = group.further_than(radius, gc).amount / group.amount
                enemy_close = self.enemy_units.filter(lambda e: e.type_id not in WORKERS and e.distance_to(gc) < 16)
                regroup = self.regroup_ok(key, spread > 0.3 and not enemy_close)
            for u in group:
                if regroup:
                    if u.distance_to(gc) > 6:
                        u.move(gc)
                elif not self.micro_unit(u, target_pos):
                    u.attack(target_pos)

        if wave:
            fight_group(wave, self.attack_target(wave.center))
            self.sacrifice_workers(self.attack_target(wave.center))
        if home:
            if threats:
                self.note_alarm()           # defending: no lapse until LAPSE_CALM_S after it
                fight_group(home, threats.closest_to(home.center).position, key="home")
            else:
                for u in home:
                    if u.distance_to(rally) > 6:
                        # a sieged tank or buried mine ignores a move: it stayed behind after every retreat
                        if u.type_id == T.SIEGETANKSIEGED:
                            u(A.UNSIEGE_UNSIEGE)
                        elif u.type_id == T.WIDOWMINEBURROWED:
                            u(A.BURROWUP_WIDOWMINE)
                        else:
                            u.move(rally)
                    elif u.type_id == T.SIEGETANK and self.cfg["micro"] >= 1:
                        u(A.SIEGEMODE_SIEGEMODE)
                    elif u.type_id == T.WIDOWMINE:
                        u(A.BURROWDOWN_WIDOWMINE)
        center = wave.center if wave else (home.center if home else center)

        for s in support:
            if s.type_id == T.MEDIVAC:
                s.attack(center)   # a-move = follow and heal; a move command stops healing
            else:
                s.move(center)

    def sacrifice_workers(self, target) -> int:
        """Maxed on a big bank at WORKER_SAC_MMR+: send a few extra workers in with the wave (WORKER_SAC_*),
        as real players do to make room for army. Returns how many it sent."""
        now = self.time
        if (self.cfg.get("mmr", 3000) < WORKER_SAC_MMR or not self.trading() or self.minerals < WORKER_SAC_BANK
                or now - getattr(self, "last_sac", -999.0) < WORKER_SAC_EVERY_S):
            return 0
        extra = int(self.supply_workers - WORKER_SAC_KEEP)
        if extra <= 0 or not self.workers:
            return 0
        idle = self.workers.filter(lambda w: getattr(w, "is_idle", False))
        pool = idle if idle.amount >= min(extra, WORKER_SAC_MAX) else self.workers.filter(
            lambda w: not getattr(w, "is_carrying_resource", False))
        picks = pool.sorted_by_distance_to(target).take(min(WORKER_SAC_MAX, extra))
        for w in picks:
            w.attack(target)
        self.last_sac = now
        self.log(f"{self.time_formatted} sending {picks.amount} workers in with the army (maxed, "
                 f"{int(self.minerals)} minerals, {self.supply_workers} workers)")
        return picks.amount

    def combat_total(self) -> float:
        """Damage it has dealt and taken, and value killed and lost, from its own score."""
        sc = self.state.score
        keys = ("total_damage_dealt_life", "total_damage_dealt_shields", "total_damage_taken_life",
                "total_damage_taken_shields", "killed_minerals_army", "killed_vespene_army",
                "lost_minerals_army", "lost_vespene_army")
        total = 0.0
        for k in keys:
            try:
                total += float(getattr(sc, k, 0) or 0)
            except Exception:
                pass
        return total

    def wave_progress(self, wave):
        """Pass 4: maxed armies sat in "attack" 60-75 from their target for 245-490 s with nothing killed or
        lost. A wave that has neither dealt nor taken damage nor got WAVE_APPROACH closer to its target for
        WAVE_STALL_S writes that target off for DEAD_SPOT_S and tries the next one (WAVE_RETARGETS times),
        then goes home. Returns why it ends, or None."""
        now = self.time
        tgt = self.attack_target(wave.center)
        d = wave.center.distance_to(tgt)
        c = self.combat_total()
        w = getattr(self, "wave_watch", None)
        if w is None:
            self.wave_watch = dict(t=now, combat=c, best=d, retargets=0)
            return None
        if c > w["combat"] + 1 or d < w["best"] - WAVE_APPROACH:
            w.update(t=now, combat=c, best=min(d, w["best"]))
            return None
        if now - w["t"] < WAVE_STALL_S:
            return None
        if w["retargets"] < WAVE_RETARGETS:
            self.__dict__.setdefault("dead_spots", []).append((tgt, now + DEAD_SPOT_S))
            w.update(t=now, best=float("inf"), retargets=w["retargets"] + 1)
            self.log(f"{self.time_formatted} attack going nowhere at {tgt.rounded}, trying another target")
            return None
        self.__dict__.setdefault("dead_spots", []).append((tgt, now + DEAD_SPOT_S))
        return "going nowhere, nothing hit"

    def written_off(self, pos) -> bool:
        """A target spot a wave got nowhere at lately (wave_progress)."""
        now = self.time
        spots = [(p, until) for p, until in getattr(self, "dead_spots", []) if until > now]
        self.dead_spots = spots
        return any(pos.distance_to(p) < 12 for p, _ in spots)

    def regroup_ok(self, key: str, wants: bool) -> bool:
        """Regroup at most REGROUP_MAX_S at a time, then not for REGROUP_COOLDOWN_S."""
        st = self.__dict__.setdefault("regroup_state", {})
        since, blocked = st.get(key, (None, -1.0))
        if not wants or self.time < blocked:
            st[key] = (None, blocked)
            return False
        if since is None:
            since = self.time
        if self.time - since > REGROUP_MAX_S:
            st[key] = (None, self.time + REGROUP_COOLDOWN_S)
            return False
        st[key] = (since, blocked)
        return True

    def kills_total(self) -> float:
        """Everything it has killed (army, workers, buildings), from its own score."""
        sc = self.state.score
        try:
            return sc.killed_value_units + sc.killed_value_structures
        except AttributeError:
            return getattr(sc, "killed_minerals_army", 0) + getattr(sc, "killed_vespene_army", 0)

    def micro_unit(self, u, target_pos: Point2) -> bool:
        """Return True if the unit was given a micro command."""
        lvl = self.cfg["micro"]
        enemies = self.enemy_units.filter(lambda e: e.type_id not in IGNORE_ENEMY and e.distance_to(u) < 12)

        # Widow mines: burrow when enemies get close, unburrow to follow the army (every rank does this)
        if u.type_id == T.WIDOWMINE:
            if enemies.filter(lambda e: e.distance_to(u) < 9 and e.type_id not in WORKERS) or u.distance_to(target_pos) < 4:
                u(A.BURROWDOWN_WIDOWMINE)
                return True
            return False
        if u.type_id == T.WIDOWMINEBURROWED:
            if not enemies and u.distance_to(target_pos) > 12:
                u(A.BURROWUP_WIDOWMINE)
            return True

        if lvl == 0:
            if u.type_id == T.SIEGETANK and enemies.filter(lambda e: not e.is_flying and e.distance_to(u) < 6):
                u(A.SIEGEMODE_SIEGEMODE)
                return True
            if u.type_id == T.SIEGETANKSIEGED:
                if not enemies.filter(lambda e: not e.is_flying and e.distance_to(u) < 15):
                    u(A.UNSIEGE_UNSIEGE)
                return True
            return False

        # Siege tanks
        if u.type_id == T.SIEGETANK:
            ground = enemies.filter(lambda e: not e.is_flying)
            if ground and ground.closest_to(u).distance_to(u) < 13:
                u(A.SIEGEMODE_SIEGEMODE)
                return True
            return False
        if u.type_id == T.SIEGETANKSIEGED:
            if not enemies.filter(lambda e: not e.is_flying and e.distance_to(u) < 15):
                u(A.UNSIEGE_UNSIEGE)
            return True

        # Marine split vs banelings (masters+)
        if lvl >= 3 and u.type_id in (T.MARINE, T.SCV):
            banes = enemies.filter(lambda e: e.type_id == T.BANELING and e.distance_to(u) < 5)
            if banes:
                u.move(u.position.towards(banes.closest_to(u).position, -3).random_on_distance(1))
                return True

        # Stim
        if u.type_id in (T.MARINE, T.MARAUDER) and enemies.amount >= 3 and u.health_percentage > 0.6:
            buff = BuffId.STIMPACK if u.type_id == T.MARINE else BuffId.STIMPACKMARAUDER
            if not u.has_buff(buff) and self.already_pending_upgrade(U.STIMPACK) >= 1:
                u(A.EFFECT_STIM_MARINE if u.type_id == T.MARINE else A.EFFECT_STIM_MARAUDER)
                return True

        if lvl < 2 or not enemies:
            return False

        # Ravager bile on the closest ground enemy. Only when it is off cooldown: an order the game refuses
        # left the ravager standing idle (it was told nothing else) for the whole cooldown.
        casts = self.__dict__.setdefault("ability_used", {})     # (filled by note_casts)
        if u.type_id == T.RAVAGER and self.time - casts.get((u.tag, "bile"), -99.0) >= BILE_COOLDOWN_S:
            ground = enemies.filter(lambda e: not e.is_flying and e.distance_to(u) < 9)
            if ground:
                u(A.EFFECT_CORROSIVEBILE, ground.closest_to(u).position)
                return True

        # Blink hurt stalkers back (masters); with blink on cooldown it walks back instead of standing still
        if lvl >= 3 and u.type_id == T.STALKER and u.shield == 0 and u.health_percentage < 0.5:
            if self.already_pending_upgrade(U.BLINKTECH) >= 1:
                back = u.position.towards(self.rally_point(), 8)
                if self.time - casts.get((u.tag, "blink"), -99.0) >= BLINK_COOLDOWN_S:
                    u(A.EFFECT_BLINK_STALKER, back)
                else:
                    u.move(back)
                return True

        # Kiting for ranged units (masters)
        if lvl >= 3 and u.ground_range > 3 and u.weapon_cooldown > 0:
            closest = enemies.closest_to(u)
            if closest.ground_range < u.ground_range and closest.distance_to(u) < u.ground_range:
                u.move(u.position.towards(closest.position, -2))
                return True

        # Focus fire: lowest-health enemy in range
        in_range = enemies.filter(lambda e: u.target_in_range(e))
        if in_range:
            u.attack(min(in_range, key=lambda e: e.health + e.shield))
            return True
        return False
