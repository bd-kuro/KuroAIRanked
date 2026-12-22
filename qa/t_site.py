"""The website (site/): its facts against the app's code, its files and links, and the menu and rank picker in a real
browser at phone, tablet and desktop widths.

    python3 qa/t_site.py [--shots DIR]        (exits 1 on a failed check)"""
import ast, functools, http.server, math, os, re, sys, threading

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(REPO, "site")
sys.path.insert(0, os.path.join(REPO, "app"))
from kuroladder import core  # noqa: E402

SHOTS = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
failed = []


def ok(cond, what):
    if not cond:
        failed.append(what)
        print("FAIL", what)


def read(name):
    with open(os.path.join(SITE, name), encoding="utf-8") as f:
        return f.read()


html, js, css = read("index.html"), read("main.js"), read("style.css")

# ---- the opponents table says what the bot is tuned to
want = {"LEAGUE_ANCHORS", "APM_BANDS", "SCOUT_CHANCE", "FIRST_ATTACK", "LAPSES"}
with open(os.path.join(REPO, "app", "bot", "kurobot.py"), encoding="utf-8") as f:
    K = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(f.read()).body
         if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in want}


def apm(mmr):
    b = K["APM_BANDS"]
    if mmr <= b[0][0]:
        return b[0][2]
    for p, q in zip(b, b[1:]):
        if mmr <= q[0]:
            return p[2] + (q[2] - p[2]) * (mmr - p[0]) / (q[0] - p[0])
    return b[-1][2]


rows = dict(re.findall(r'<tr data-league="(\w+)">(.*?)</tr>', html))
for name, mmr in K["LEAGUE_ANCHORS"]:
    if name == "Pro":
        continue
    key = "masters" if name == "Master" else name.lower()
    got = re.findall(r"(?:<td>|<span>)([^<]+)<", rows.get(key, ""))
    exp = [str(core._jsround(apm(mmr))), "%d%%" % core._jsround(K["SCOUT_CHANCE"][name] * 100), "%d:%02d" % divmod(K["FIRST_ATTACK"][name][2], 60),
           "%.1f" % (core._jsround(K["LAPSES"][name][0] * 10) / 10)]
    ok(got == exp, "%s row says %s, kurobot.py says %s" % (key, got, exp))

# ---- the rank lines are the app's
for i, (key, name, _, _) in enumerate(core.LEAGUES):
    lo, hi = core.DEFAULT_LINES[i], core.DEFAULT_LINES[i + 1]
    exp = [math.ceil(lo + (hi - lo) / 3 * t) for t in range(3)]
    m = re.search(key + r': \["%s", \[([\d, ]+)\], "([^"]+)"\]' % name, js)
    ok(m and [int(x) for x in m[1].split(",")] == exp, "%s tiers should start at %s" % (key, exp))
    ok(m and (str(lo) in m[2] or key == "bronze"), "%s note should name its line" % key)

# ---- every local file and anchor exists
refs = set(re.findall(r'(?:src|href)="([^"#:]+)"', html)) | set(re.findall(r"url\(([^)]+)\)", css))
refs |= {s.split()[0] for v in re.findall(r'srcset="([^"]+)"', html) for s in v.split(", ")}
for r in sorted(refs):
    ok(os.path.isfile(os.path.join(SITE, r)), "missing file " + r)
ids = set(re.findall(r'id="([^"]+)"', html))
for a in set(re.findall(r'href="#([^"]+)"', html)):
    ok(a in ids, "nothing to jump to for #" + a)


# ---- the page in a browser
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=SITE))
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % srv.server_port

from playwright.sync_api import sync_playwright  # noqa: E402

with sync_playwright() as pw:
    br = pw.chromium.launch()
    for w, h in ((360, 740), (390, 844), (768, 1024), (1001, 720), (1440, 900)):
        pg = br.new_page(viewport=dict(width=w, height=h), reduced_motion="reduce")
        bad = []
        pg.on("console", lambda m: bad.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: bad.append(str(e)))
        pg.on("response", lambda r: bad.append("%s %s" % (r.status, r.url)) if r.status >= 400 else None)
        pg.goto(URL, wait_until="load")
        ok(pg.evaluate("document.documentElement.scrollWidth") <= w, "%d: the page scrolls sideways" % w)
        small = w <= 1000
        ok(pg.locator(".menu-btn").is_visible() == small, "%d: menu button shown on the wrong sizes" % w)
        if small:
            ok(not pg.locator("#menu").is_visible(), "%d: menu should start closed" % w)
            pg.click(".menu-btn")
            ok(pg.locator("#menu").is_visible() and pg.get_attribute(".menu-btn", "aria-expanded") == "true", "%d: menu did not open" % w)
            if SHOTS:
                os.makedirs(SHOTS, exist_ok=True)
                pg.screenshot(path=os.path.join(SHOTS, "menu-%d.png" % w))
            pg.keyboard.press("Escape")
            ok(not pg.locator("#menu").is_visible(), "%d: Escape should close the menu" % w)
            pg.click(".menu-btn")
            pg.mouse.click(w / 2, h - 5)
            ok(not pg.locator("#menu").is_visible(), "%d: a press outside should close the menu" % w)
        for link in pg.locator(".nav-links a").all():
            if small:
                pg.click(".menu-btn")
            target = link.get_attribute("href")
            link.click()
            pg.wait_for_timeout(80)
            y = pg.evaluate("s => document.querySelector(s).getBoundingClientRect().top", target)
            bottom = pg.evaluate("Math.abs(scrollY + innerHeight - document.documentElement.scrollHeight) < 5")
            ok(abs(y - 68) < 3 or bottom, "%d: %s landed at %d px" % (w, target, y))
            ok(link.get_attribute("aria-current") == "true", "%d: %s is not marked as the current section" % (w, target))
            ok(not small or not pg.locator("#menu").is_visible(), "%d: choosing %s should close the menu" % (w, target))
        for b in pg.locator("#filters button").all():
            b.click()
            key = b.get_attribute("data-league")
            ok(b.get_attribute("aria-pressed") == "true" and pg.locator("#filters [aria-pressed=true]").count() == 1, "%d: %s not selected" % (w, key))
            ok(pg.inner_text("#rd-name") == b.inner_text().strip(), "%d: %s shows %s" % (w, key, pg.inner_text("#rd-name")))
            ok(pg.locator("#rank-grid li").count() == (1 if key == "grandmaster" else 3), "%d: %s emblems" % (w, key))
        ok(pg.evaluate("document.documentElement.scrollWidth") <= w, "%d: the page scrolls sideways after picking ranks" % w)
        pg.evaluate("document.querySelectorAll('img[loading]').forEach(i => i.loading = 'eager')")
        pg.wait_for_function("[...document.images].every(i => i.complete)")
        ok(pg.evaluate("[...document.images].every(i => i.naturalWidth > 0)"), "%d: a picture did not load" % w)
        ok(not bad, "%d: browser errors %s" % (w, bad[:3]))
        if SHOTS:
            pg.click('#filters [data-league="diamond"]')
            pg.evaluate("scrollTo(0, 0)")
            pg.wait_for_timeout(100)
            pg.screenshot(path=os.path.join(SHOTS, "page-%d.png" % w), full_page=True)
            pg.screenshot(path=os.path.join(SHOTS, "top-%d.png" % w))
        pg.close()
    # without scripts every section can still be reached
    pg = br.new_context(java_script_enabled=False, viewport=dict(width=390, height=844)).new_page()
    pg.goto(URL)
    ok(pg.locator(".nav-links a").first.is_visible(), "no scripts: the menu links are hidden")
    br.close()
srv.shutdown()
print("site: %s" % ("%d checks failed" % len(failed) if failed else "all checks passed"))
sys.exit(1 if failed else 0)
