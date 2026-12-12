"""The robot: walks every page and presses every control of the app in each of its four modes at three window
sizes, and reports console errors, unexpected failed /api calls, unhandled promise rejections, blank pages,
"Something went wrong" panels, controls pushed out of view, and HTML that got through a text field.

  python ui_robot.py [owner friend shared unregistered] [--quick]
"""
import json, os, re, sys, time
from common import App, Report, start_service
from playwright.sync_api import sync_playwright

SIZES = [(1400, 900), (1100, 650), (800, 600)]
XSS = '<img src=x onerror="window.__xss=1"><b id=qa_inj>x</b>'
TEXTS = ["", "   ", "a", "Z" * 400, XSS, "\U0001F600\U0001F525 ‮gnp.exe \u0000 中文 " + "\U0001F600" * 30, "'; DROP TABLE friends;--", "{name} {0} %s %d ${1+1}", "AAAAA-BBBBB-CCCCC", "w:abc"]
SC2_ROUTES = ["play", "ladder", "chat", "chat/general", "bfriends", "friends", "matches", "match/1", "stats", "learn", "learn/start", "learn/path", "learn/builds",
              "learn/timings", "learn/answers", "learn/climb", "events", "event/1", "orgs", "profile/0", "profile/5", "inbox", "settings"]
DOTA_ROUTES = ["dota", "dladder", "dchat", "dchat/general", "dchat/party", "dfriends", "dteams", "dteam/1", "dmatches", "dmatch/1", "dstats", "dlearn", "dcups", "dprofile", "dbot/7"]
BAD_ROUTES = ["dbot/999999", "dbot/abc", "dbot/-5", "match/abc", "match/999999", "match/-1", "profile/-5", "profile/abc", "profile/99999999", "event/999999", "event/abc",
              "dmatch/999999", "dmatch/abc", "dteam/999999", "dteam/abc", "nosuchpage", "learn/nosuchtab", "dchat/w:999999", "dchat/w:abc", "dchat/nochannel", "chat/w:abc",
              "chat/%E0%A4%A", "profile/1e99", "dbot/7/extra/parts", "match/1?x=<script>", "//", "dbot/"]
# things the robot must not press in the main walk (they end the app, leave the mode under test, or open things outside it)
SKIP_TEXT = re.compile(r"quit|close kuroladder|update now|install update|restart|shared ladder|private ladder|go online|go offline|shortcut|open .*folder|show .*replay|reload", re.I)
INIT = """
window.__errs = [];
window.addEventListener('unhandledrejection', (e) => { window.__errs.push('unhandled rejection: ' + ((e.reason && (e.reason.stack || e.reason.message)) || e.reason)); });
window.addEventListener('error', (e) => { window.__errs.push('error: ' + e.message + ' @' + e.lineno); });
window.confirm = () => true; window.alert = () => {}; window.prompt = () => 'qa';
"""
LAYOUT = """() => {
  const out = []; const W = window.innerWidth, H = window.innerHeight;
  const scrollsX = (el) => { for (let p = el.parentElement; p; p = p.parentElement) { const o = getComputedStyle(p).overflowX; if ((o === 'auto' || o === 'scroll') && p.scrollWidth > p.clientWidth) return true; } return false; };
  const lab = (el) => (el.tagName + ' "' + (el.innerText || el.value || el.placeholder || el.id || '').trim().slice(0, 40) + '"');
  for (const el of document.querySelectorAll('#page button, #page input, #page select, #page a.btn, #page textarea, #nav a, #overlay.show button, #modal.show button')) {
    const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    if (!r.width || !r.height || cs.visibility === 'hidden' || cs.display === 'none') continue;
    if ((r.right > W + 2 || r.left < -2) && !scrollsX(el)) out.push('control off the side of the window: ' + lab(el) + ' right=' + Math.round(r.right) + ' window=' + W);
    if (el.scrollWidth > el.clientWidth + 4 && cs.overflow !== 'visible' && el.tagName === 'BUTTON') out.push('button label cut off: ' + lab(el));
  }
  const main = document.getElementById('main');
  if (main && main.scrollWidth > main.clientWidth + 4) out.push('page is wider than its area (sideways scroll): ' + main.scrollWidth + ' > ' + main.clientWidth);
  if (document.documentElement.scrollWidth > W + 4) out.push('whole window scrolls sideways: ' + document.documentElement.scrollWidth + ' > ' + W);
  for (const [a, b] of [['#rail', '#main'], ['#main', '#fbar']]) { const x = document.querySelector(a), y = document.querySelector(b); if (x && y) { const rx = x.getBoundingClientRect(), ry = y.getBoundingClientRect(); if (rx.width && ry.width && rx.right > ry.left + 2) out.push(a + ' overlaps ' + b); } }
  const m = document.querySelector('#main'); if (m && m.getBoundingClientRect().width < 320) out.push('main area is only ' + Math.round(m.getBoundingClientRect().width) + 'px wide');
  const bg = getComputedStyle(document.body).backgroundColor.match(/\\d+/g).map(Number); if (bg[0] + bg[1] + bg[2] > 180) out.push('light background: ' + bg);
  return out; }"""
DASH = "() => { const t = document.body.innerText; const i = t.indexOf('\\u2014'); return i < 0 ? '' : t.slice(Math.max(0, i - 40), i + 40); }"


class Walker:
    def __init__(self, R, app, page, mode):
        self.R, self.a, self.pg, self.mode = R, app, page, mode
        self.console, self.api_fail, self.expect_fail = [], [], False
        self.where = ""
        page.on("console", lambda m: self.console.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.console.append("pageerror: " + str(e)))
        page.on("response", self.on_response)
        page.add_init_script(INIT)

    def on_response(self, r):
        if "/api/" in r.url and r.status >= 400:
            try:
                body = r.text()[:160]
            except Exception:
                body = ""
            self.api_fail.append((r.status, r.url.split("/api/")[1][:80], body))

    def drain(self, what, allow_api=None):
        """Report anything that went wrong since the last call. allow_api: regex of api names whose refusal is fine here."""
        try:
            errs = self.pg.evaluate("() => { const e = window.__errs || []; window.__errs = []; return e; }")
        except Exception as e:
            errs = ["page crashed or navigated away: %s" % str(e)[:100]]
        cons, self.console = self.console, []
        fails, self.api_fail = self.api_fail, []
        for e in errs:
            self.R.ok(False, "[%s] %s: %s" % (self.tag, what, e[:260]))
        for e in cons:
            if "Failed to load resource" in e:          # a refused /api call: judged below with its answer
                continue
            self.R.ok(False, "[%s] %s: console error: %s" % (self.tag, what, e[:260]))
        for code, url, body in fails:
            if code == 400 and (self.expect_fail or url.startswith("dev_") or (allow_api and re.search(allow_api, url))):
                self.R.checks += 1
                continue
            self.R.ok(False, "[%s] %s: /api/%s answered %s %s" % (self.tag, what, url, code, body))
        if self.pg.evaluate("() => !!window.__xss || !!document.getElementById('qa_inj')"):
            self.R.ok(False, "[%s] %s: HTML typed into a field was run by the page" % (self.tag, what))
            self.pg.evaluate("() => { window.__xss = 0; const e = document.getElementById('qa_inj'); if (e) e.remove(); }")

    def goto(self, route, wait=450):
        self.pg.goto(self.a.base + "#/" + route)
        self.pg.wait_for_timeout(wait)

    def page_state(self):
        return self.pg.evaluate("() => ({ text: (document.getElementById('page') || {}).innerText || '', wrong: !!document.querySelector('#page .panel h2') && document.querySelector('#page .panel h2').textContent === 'Something went wrong', overlay: document.getElementById('overlay').classList.contains('show'), modal: document.getElementById('modal').classList.contains('show'), hash: location.hash })")

    def reset_state(self):
        """Put the app back to nothing in progress."""
        for ep in ("cancel", "dismiss") + (("dota_cancel", "dota_dismiss") if self.mode == "owner" else ()):
            try:
                self.a.raw("POST", ep, dict(force=True))
            except Exception:
                pass
        self.api_fail = []
        try:
            self.pg.evaluate("() => { try { endFlow(); } catch (e) {} document.getElementById('modal').classList.remove('show'); document.getElementById('overlay').classList.remove('show'); }")
        except Exception:
            pass

    def check_page(self, route, bad=False, layout=True):
        st = self.page_state()
        covered = st["overlay"] or st["modal"]
        if bad:
            ok = len(st["text"].strip()) >= 12
            self.R.ok(ok, "[%s] bad route #/%s leaves a blank page" % (self.tag, route))
            if st["wrong"]:
                msg = st["text"].replace("\n", " ")[:160]
                self.R.ok(not re.search(r"undefined|null|NaN|is not a function|Cannot read|JSON|Unexpected|invalid literal", msg), "[%s] bad route #/%s shows a raw error: %s" % (self.tag, route, msg))
        else:
            self.R.ok(len(st["text"].strip()) >= 12 or covered, "[%s] #/%s is blank" % (self.tag, route))
            self.R.ok(not st["wrong"], "[%s] #/%s shows 'Something went wrong': %s" % (self.tag, route, st["text"].replace("\n", " ")[:200]))
        txt = st["text"]
        self.R.ok(not re.search(r"\bundefined\b|\bNaN\b|\[object Object\]|\bnull\b", txt), "[%s] #/%s shows a raw value: ...%s..." % (self.tag, route, (re.search(r".{0,50}(\bundefined\b|\bNaN\b|\[object Object\]|\bnull\b).{0,30}", txt.replace("\n", " ")) or [""])[0]))
        dash = self.pg.evaluate(DASH)
        self.R.ok(not dash, "[%s] #/%s has an em dash in its text: ...%s..." % (self.tag, route, dash.replace("\n", " ")))
        if layout:
            for prob in self.pg.evaluate(LAYOUT):
                self.R.ok(False, "[%s] #/%s layout: %s" % (self.tag, route, prob))

    # ------------------------------------------------------------------ passes
    def walk(self, routes, bad=False):
        for r in routes:
            self.expect_fail = bad
            self.goto(r)
            self.drain("open #/" + r)
            self.check_page(r, bad)
            self.pg.reload(); self.pg.wait_for_timeout(500)
            self.drain("reload on #/" + r)
            self.check_page(r, bad, layout=False)
            self.expect_fail = False

    def controls(self):
        return self.pg.evaluate("""() => [...document.querySelectorAll('#page button, #page [onclick], #page a[href], #page select, #page input[type=checkbox], #page input[type=range], #page .seg button, #page tr.click, #page tr.link, #fbar button, #fbar [onclick], #fbar a')]
            .filter((el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !el.disabled; })
            .map((el, i) => { el.dataset.qa = i; return { i, tag: el.tagName, text: (el.innerText || el.value || el.title || el.id || '').trim().slice(0, 50), href: el.getAttribute('href') || '', id: el.id }; })""")

    def press_everything(self, route, limit=70):
        """Click every control on a page, one at a time, coming back to the page after each."""
        self.reset_state(); self.goto(route)
        seen, n = set(), 0
        first = self.controls()
        for k in range(min(len(first), limit)):
            if self.pg.evaluate("() => location.hash") != "#/" + route or k == 0:
                self.goto(route, 350)
            cs = self.controls()
            if k >= len(cs):
                break
            c = cs[k]
            key = (c["tag"], c["text"], c["href"])
            if key in seen and c["tag"] in ("TR", "A"):
                continue                                  # table rows and repeated links: one of each kind is enough
            seen.add(key)
            if SKIP_TEXT.search(c["text"]) or SKIP_TEXT.search(c["id"] or "") or c["href"].startswith("http"):
                continue
            what = "#/%s press %s '%s'" % (route, c["tag"].lower(), c["text"].replace("\n", " ")[:40])
            try:
                el = self.pg.query_selector('[data-qa="%d"]' % c["i"])
                if not el:
                    continue
                if c["tag"] == "SELECT":
                    opts = el.evaluate("(e) => [...e.options].map((o) => o.value)")
                    for o in opts[:6]:
                        el.select_option(o); self.pg.wait_for_timeout(120)
                        el = self.pg.query_selector('[data-qa="%d"]' % c["i"])
                        if not el:
                            break
                else:
                    el.click(timeout=1500, force=True)
                    if n % 4 == 0:                       # every few controls: a double press
                        el2 = self.pg.query_selector('[data-qa="%d"]' % c["i"])
                        if el2:
                            try:
                                el2.dblclick(timeout=800, force=True)
                            except Exception:
                                pass
            except Exception as e:
                if "Timeout" not in str(e) and "not attached" not in str(e) and "detached" not in str(e):
                    self.R.note("[%s] %s: could not press (%s)" % (self.tag, what, str(e)[:80]))
                continue
            n += 1
            self.pg.wait_for_timeout(330)
            st = self.page_state()
            if st["overlay"] or st["modal"]:
                self.press_dialog(what)
            self.drain(what, allow_api=self.allow)
            st = self.page_state()
            self.R.ok(not st["wrong"], "[%s] %s -> 'Something went wrong': %s" % (self.tag, what, st["text"].replace("\n", " ")[:160]))
            self.R.ok(len(st["text"].strip()) >= 12 or st["overlay"] or st["modal"], "[%s] %s -> blank page" % (self.tag, what))
            self.reset_state()
        return n

    def press_dialog(self, what, depth=6):
        """A dialog or the match overlay opened: check it fits, then press its buttons until it closes."""
        for _ in range(depth):
            for prob in self.pg.evaluate(LAYOUT):
                self.R.ok(False, "[%s] %s (dialog) layout: %s" % (self.tag, what, prob))
            box_ok = self.pg.evaluate("() => { const b = document.querySelector('#overlay.show .box, #modal.show .box'); if (!b) return true; const r = b.getBoundingClientRect(); return r.left >= -2 && r.right <= innerWidth + 2 && (r.height <= innerHeight + 2 || getComputedStyle(b).overflowY !== 'visible' || getComputedStyle(b.parentElement).overflowY !== 'visible'); }")
            self.R.ok(box_ok, "[%s] %s: the dialog does not fit the window and cannot scroll" % (self.tag, what))
            btns = self.pg.query_selector_all("#modal.show button, #modal.show .seg button, #overlay.show button")
            btns = [b for b in btns if b.is_visible() and not SKIP_TEXT.search(b.inner_text() or "")]
            if not btns:
                break
            try:
                btns[-1].click(timeout=1000, force=True)
            except Exception:
                break
            self.pg.wait_for_timeout(350)
            st = self.page_state()
            if not (st["overlay"] or st["modal"]):
                break

    def type_everything(self, route):
        """Every text field on a page gets empty, long, HTML and emoji text, with Enter and the button next to it."""
        self.reset_state(); self.goto(route)
        n_fields = self.pg.evaluate("() => document.querySelectorAll('#page input:not([type=checkbox]):not([type=range]):not([type=file]):not([type=color]), #page textarea').length")
        for k in range(min(n_fields, 8)):
            for t in TEXTS:
                if self.pg.evaluate("() => location.hash") != "#/" + route:
                    self.goto(route, 350)
                els = self.pg.query_selector_all("#page input:not([type=checkbox]):not([type=range]):not([type=file]):not([type=color]), #page textarea")
                if k >= len(els) or not els[k].is_visible() or els[k].is_disabled():
                    break
                el = els[k]
                what = "#/%s type %r into field %s" % (route, t[:24], el.get_attribute("id") or el.get_attribute("placeholder") or k)
                try:
                    kind = el.get_attribute("type") or "text"
                    el.fill("12" if kind == "number" and not t.strip().isdigit() else t.replace("\u0000", ""), timeout=1500, force=True)
                    if kind == "number":
                        el.evaluate("(e, v) => { e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); }", "-999999999999" if len(t) > 5 else "1e99")
                    el.press("Enter", timeout=1500)
                    self.pg.wait_for_timeout(200)
                    nxt = el.evaluate_handle("(e) => { const p = e.closest('form, .row, .field, td, div'); const b = p && p.querySelector('button'); return b && !b.disabled ? b : null; }").as_element()
                    if nxt and nxt.is_visible() and not SKIP_TEXT.search(nxt.inner_text() or ""):
                        nxt.click(timeout=1000, force=True)
                except Exception as e:
                    if "Timeout" not in str(e) and "detached" not in str(e) and "not attached" not in str(e):
                        self.R.note("[%s] %s: %s" % (self.tag, what, str(e)[:90]))
                    continue
                self.pg.wait_for_timeout(280)
                st = self.page_state()
                if st["overlay"] or st["modal"]:
                    self.press_dialog(what)
                self.drain(what, allow_api=".")              # a refusal (400) of junk text is the right answer; 500s still fail
                st = self.page_state()
                self.R.ok(not st["wrong"], "[%s] %s -> 'Something went wrong': %s" % (self.tag, what, st["text"].replace("\n", " ")[:160]))
                for prob in self.pg.evaluate(LAYOUT):
                    self.R.ok(False, "[%s] %s layout after typing: %s" % (self.tag, what, prob))
        return n_fields

    def rapid(self, routes):
        """Fast navigation: many page changes without waiting, back and forward, double presses on the menu."""
        self.reset_state(); self.goto("play")
        self.pg.evaluate("(rs) => { let i = 0; const t = setInterval(() => { location.hash = '#/' + rs[i % rs.length]; if (++i > rs.length * 2) clearInterval(t); }, 15); }", routes)
        self.pg.wait_for_timeout(15 * len(routes) * 2 + 1500)
        self.drain("rapid navigation through %d pages" % len(routes), allow_api=self.allow)
        last = routes[(len(routes) * 2) % len(routes)]
        st = self.page_state()
        self.R.ok(st["hash"] == "#/" + last, "rapid navigation ended on %s, expected #/%s" % (st["hash"], last))
        self.check_page(last, layout=False)
        # the page drawn must be the page in the address: slow answers for earlier pages must not overwrite it
        for a, b in [("ladder", "settings"), ("stats", "play"), ("matches", "inbox")] + ([("dladder", "dota"), ("dfriends", "dstats"), ("dchat", "dprofile")] if self.mode == "owner" else []):
            self.pg.evaluate("([a, b]) => { location.hash = '#/' + a; setTimeout(() => { location.hash = '#/' + b; }, 5); }", [a, b])
            self.pg.wait_for_timeout(1400)
            h1 = self.pg.evaluate("() => ({ a: (document.querySelector('#nav a.on') || {}).getAttribute ? document.querySelector('#nav a.on').getAttribute('href') : '', t: document.getElementById('page').innerText.slice(0, 60) })")
            sig = self.sig(b)
            self.R.ok(sig is None or self.sig_now() == sig, "[%s] opened #/%s then #/%s quickly: the page showing is not %s (starts: %r)" % (self.tag, a, b, b, h1["t"].replace("\n", " ")))
        for _ in range(6):
            self.pg.go_back(); self.pg.wait_for_timeout(120)
        for _ in range(6):
            self.pg.go_forward(); self.pg.wait_for_timeout(120)
        self.pg.wait_for_timeout(700)
        self.drain("back and forward", allow_api=self.allow)
        for a in self.pg.query_selector_all("#nav a")[:30]:
            try:
                a.dblclick(timeout=800)
            except Exception:
                pass
        self.pg.wait_for_timeout(900)
        self.drain("double presses on the menu", allow_api=self.allow)
        self.check_page("(after menu double presses)", layout=False)

    def sig(self, route):
        self.goto(route, 700)
        return self.sig_now()

    def sig_now(self):
        return self.pg.evaluate("() => { const p = document.getElementById('page'); const h = p.querySelector('h1, h2'); return (h ? h.textContent : '').slice(0, 30) + '|' + p.children.length; }")


def run(mode, quick=False):
    R = Report("ui robot (%s)" % mode)
    a = App(mode).start()
    buddy = None
    try:
        if mode != "unregistered":
            a.onboard()
            a.post("settings", dict(search_feel=False))
            a.play_sc2(3)
            a.play_sc2(1, outcome="loss")
            try:
                a.post("friend_add", dict(name="OldPal", league="gold"))
            except Exception as e:
                R.note("friend_add: %s" % e)
        if mode == "shared":
            buddy = App("shared").start()
            buddy.onboard(name="Buddy")
            code = buddy.get("net_friends").get("code")
            R.ok(bool(code), "a registered player should have a friend code")
            if code:
                a.post("net_friend", dict(code=code))
                R.ok(any(f.get("name") == buddy.name for f in a.get("net_friends")["friends"]), "adding a friend by code should list them")
        routes = SC2_ROUTES + (DOTA_ROUTES + ["dev"] if mode == "owner" else [])
        if mode != "unregistered":
            try:
                ev = a.post("event_start", dict(kind="cup"))["event"]
                routes = [("event/%d" % ev["id"]) if r == "event/1" else r for r in routes]
            except Exception as e:
                R.note("could not start a cup: %s" % str(e)[:120])
                routes.remove("event/1")
        if mode == "owner":
            v = a.get("dota_social")
            if v["friends"]:
                routes += ["dchat/w:%d" % v["friends"][0]["id"], "dbot/%d" % v["friends"][0]["id"]]
            if v["party"]:
                routes += ["dbot/%d" % v["party"][0]["id"]]
        only = [x[9:].split(",") for x in sys.argv if x.startswith("--routes=")]
        if only:
            routes = [r for r in routes if r in only[0]]
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            for wi, (w, h) in enumerate(SIZES):
                ctx = br.new_context(viewport={"width": w, "height": h})
                pg = ctx.new_page()
                W = Walker(R, a, pg, mode)
                W.tag = "%s %dx%d" % (mode, w, h)
                W.allow = r"^(dev_|dota_find|dota_launch|launch|friend_|net_friend|event_|webhook|title|avatar|update|sc2_orgs|dota_teams|dota_cup|dota_social|sc2_social|queue|learn_pick|show_replay|shortcut|open_folder|me$|onboard)"
                t0 = time.time()
                pg.goto(a.base); pg.wait_for_timeout(900)
                if mode == "unregistered":
                    st = W.page_state()
                    R.ok(st["modal"] or st["overlay"] or "set up" in st["text"].lower() or "name" in st["text"].lower(), "[%s] a new copy should ask you to set up" % W.tag)
                    for prob in pg.evaluate(LAYOUT):
                        R.ok(False, "[%s] first-run dialog layout: %s" % (W.tag, prob))
                    W.drain("first open")
                    W.walk([r for r in (SC2_ROUTES[:8] if quick else SC2_ROUTES) if r not in ("event/1", "match/1")])
                    W.walk(["dota", "dladder", "dev"], bad=True)          # not in this copy: must fall back, not break
                else:
                    W.drain("first open")
                    W.walk(routes)
                    if mode != "owner":
                        W.walk(["dota", "dladder", "dfriends", "dchat", "dev"], bad=True)
                    W.walk(BAD_ROUTES if mode == "owner" else [r for r in BAD_ROUTES if not r.startswith("d")], bad=True)
                    if not quick or wi == 0:
                        W.rapid(routes)
                    if wi in ((0,) if quick else (0, 2)):
                        clicks = fields = 0
                        for r in routes:
                            clicks += W.press_everything(r)
                            fields += W.type_everything(r)
                        R.note("[%s] pressed %d controls, typed into %d fields" % (W.tag, clicks, fields))
                R.note("[%s] done in %ds" % (W.tag, time.time() - t0))
                ctx.close()
            # the first-run flow itself, typed through like a person would, with awkward names
            if mode == "unregistered":
                ctx = br.new_context(viewport={"width": 800, "height": 600}); pg = ctx.new_page()
                W = Walker(R, a, pg, mode); W.tag = "unregistered first run"; W.allow = "."
                pg.goto(a.base); pg.wait_for_timeout(900)
                for t in TEXTS:
                    inp = pg.query_selector("#modal.show input, #overlay.show input, #page input")
                    if not inp:
                        break
                    inp.fill(t.replace("\u0000", "")); pg.wait_for_timeout(80)
                    for b in pg.query_selector_all("#modal.show button, #overlay.show button"):
                        if b.is_visible() and re.search(r"start|create|join|continue|done|play|save|ok", b.inner_text() or "", re.I):
                            try:
                                b.click(timeout=800)
                            except Exception:
                                pass
                            break
                    pg.wait_for_timeout(700)
                    W.drain("first run with name %r" % t[:20], allow_api=".")
                    if len(t.strip()) < 2:
                        sh = a.get("state")["shared"]
                        R.ok(not sh.get("registered"), "joining the shared ladder with the name box left as %r registered an account named %r (the name is for good)" % (t, sh.get("name")))
                    if not pg.evaluate("() => document.getElementById('modal').classList.contains('show') || document.getElementById('overlay').classList.contains('show')"):
                        break
                st = a.get("state")
                R.note("after first run: onboarded=%s name=%r shared=%s" % (st["player"].get("onboarded"), st["player"].get("name"), st.get("shared")))
                ctx.close()
            br.close()
        log = a.app_log()
        R.ok("Traceback" not in log, "[%s] the app logged a crash: %s" % (mode, log[log.find("Traceback"):][:700].replace("\n", " | ")))
    finally:
        a.stop()
        if buddy:
            buddy.stop()
    return R.done()


if __name__ == "__main__":
    start_service()
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    sys.exit(max(run(m, "--quick" in sys.argv) for m in (args or ["owner", "friend", "shared", "unregistered"])))
