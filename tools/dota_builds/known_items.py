"""Item names the upstream Open Hyper AI script knows how to buy.
 composite: has an Item['item_x'] component table in FunLib/aba_item.lua
 basic:     listed in Item['sBasicItems']
 used:      appears in some hero's buy list under BotLib/ (uncommented)"""
import os as _os
DATA = _os.environ.get("KL_BUILDS_DATA", "/home/claude/builds_data") + "/"          # raw downloads and what is worked out from them
CRAWL = _os.environ.get("KL_CRAWL", "/home/claude/crawl") + "/"                     # the earlier replay crawl (by medal)
REPO = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
DOTA = _os.path.join(REPO, "app", "kuroladder", "dota")
import re, os, glob, json, sys
def known(bots):
    src = open(os.path.join(bots, "FunLib", "aba_item.lua"), encoding="utf-8").read()
    nocom = "\n".join(l for l in src.split("\n") if not l.strip().startswith("--"))
    composite = set(re.findall(r"^Item\[\s*['\"](item_[a-z0-9_]+)['\"]\s*\]\s*=", nocom, flags=re.M))
    m = re.search(r"Item\['sBasicItems'\]\s*=\s*\{(.*?)\n\}", nocom, flags=re.S)
    basic = set(re.findall(r"['\"](item_[a-z0-9_]+)['\"]", "\n".join(l.split("--")[0] for l in m.group(1).split("\n"))))
    used = {}
    for f in glob.glob(os.path.join(bots, "BotLib", "hero_*.lua")):
        for l in open(f, encoding="utf-8", errors="replace"):
            l = l.split("--")[0]
            for n in re.findall(r"['\"](item_[a-z0-9_]+)['\"]", l):
                used[n] = used.get(n, 0) + 1
    return composite, basic, used
if __name__ == "__main__":
    c, b, u = known(sys.argv[1] if len(sys.argv) > 1 else _os.path.join(DOTA, "upstream", "bots"))
    print(len(c), "composite", len(b), "basic", len(u), "used in hero files")
    print("used but neither composite nor basic:", sorted((n, k) for n, k in u.items() if n not in c and n not in b))
    print("basic:", sorted(b))
    print("composite not used by any hero:", sorted(c - set(u)))
