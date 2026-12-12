import sys; sys.path.insert(0, "/home/claude/kl/app")
from kuroladder.dota import tune, setup
st = {}
bots = [dict(hero="npc_dota_hero_sniper", role=1, skill=700), dict(hero="npc_dota_hero_viper", role=2, skill=5800), dict(hero="npc_dota_hero_lion", role=5, skill=700)]
pl = [dict(hero="npc_dota_hero_sniper", lh10=50, lh=400), dict(hero="npc_dota_hero_viper", lh10=30, lh=150), dict(hero="npc_dota_hero_lion", lh10=5, lh=30)]
for i in range(40): st, notes = tune.learn(st, bots, pl, 40 * 60)
print(st); k = tune.knobs(st); print(k)
assert st["0"]["lh_shift"] == tune.LH_MIN and st["0"]["farm_mult"] == tune.FARM_MIN and st["6"]["lh_shift"] == tune.LH_MAX and st["6"]["farm_mult"] == tune.FARM_MAX and len(st) == 2
assert "lh_shift@0" in k and "farm_mult@6" in k
st2, _ = tune.learn({}, bots, pl, 8 * 60); assert st2 == {}
print(tune.view(st)[0]); print("ok")
