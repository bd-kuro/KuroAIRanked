import sys, gem, collections
R="$HOME"
def cls(name,team,tteam):
    if 'tower' in name: return 'tower'
    if 'hero' in name: return 'hero_deny' if team==tteam else 'hero_lh'
    if 'creep' in name or 'siege' in name: return 'creep'
    return 'other:'+name[:30]
tot=collections.Counter()
for dem in sys.argv[1:]:
    m=gem.parse(dem); c=collections.Counter()
    for e in m.combat_log:
        if str(e.log_type).split('.')[-1].upper()!='DEATH': continue
        t=e.target_name or ''
        if 'creep_goodguys' not in t and 'creep_badguys' not in t: continue
        if e.game_time_s is None or e.game_time_s>600 or e.game_time_s<0: continue
        k=cls(e.attacker_name or '', e.attacker_team, e.target_team); c[k]+=1
    tot.update(c); n=sum(c.values())
    print(dem.split('/')[-1][:30], n, {k:f"{v/n:.0%}" for k,v in c.most_common()})
n=sum(tot.values()); print('ALL',n,{k:f"{v/n:.0%}" for k,v in tot.most_common()})
