"""End-to-end check of bots whispering you first, and smart replies on by default, in a real browser (Playwright):
SHARED ladder, a REGISTERED player.

  python3 app/kuroladder/tests/ui_botdm.py

Starts server/test/serve.mjs with its stand-in model and every event allowed to start a whisper (KL_FAKE_AI=1
DM_CHANCE=1) on port KL_SVC_PORT (default 18803), the app on a free port with its own temp save, then:
  - the chat page: the Smart replies box is ticked on a new save and the words say whispers go to the KuroLadder service;
  - two real ranked games for the app's account on the service start a whisper from the bot of the second;
  - the app's own /ping brings it: the Chat badge, the thread, the line; you answer and the bot answers (smart reply);
  - the box switched off and on again (the toast's words, the page's words, kept after a reload).
Fails on any console error. Screenshots go to KL_SHOTS (default /home/claude/team/findings/integration-1-shots)."""
import json, os, sqlite3, subprocess, sys, tempfile, time, urllib.error, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
APP = os.path.join(REPO, "app")
SHOTS = os.environ.get("KL_SHOTS", "/home/claude/team/findings/integration-1-shots")
PORT = int(os.environ.get("KL_SVC_PORT", "18803"))
SVC = "http://127.0.0.1:%d" % PORT
os.makedirs(SHOTS, exist_ok=True)
tmp = tempfile.mkdtemp(); data = os.path.join(tmp, "data"); os.makedirs(data); root = os.path.join(tmp, "root"); os.makedirs(os.path.join(root, "maps"))
procs, checks = [], []


def http(url, body=None, headers=None, timeout=30):
    h = {"Content-Type": "application/json", "User-Agent": "KuroLadder/9.9.9"}; h.update(headers or {})
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers=h, method="GET" if body is None else "POST")
    try:
        return json.load(urllib.request.urlopen(req, timeout=timeout))
    except urllib.error.HTTPError as e:
        return dict(http=e.code, **json.loads(e.read().decode("utf-8", "replace") or "{}"))


svc = lambda path, body=None: http(SVC + path, body, {"x-admin-key": "test"})
get = lambda ep: http(base + "api/" + ep)
post = lambda ep, body: http(base + "api/" + ep, body)


def check(ok, what):
    checks.append((bool(ok), what)); print(("  ok   " if ok else "  FAIL ") + what)


def wait(fn, secs=90, step=1.0):
    end = time.time() + secs
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            pass
        time.sleep(step)
    return None


try:
    env = dict(os.environ, KL_FAKE_AI="1", DM_CHANCE="1")
    procs.append(subprocess.Popen(["node", "--no-warnings", os.path.join(REPO, "server", "test", "serve.mjs"), str(PORT)], env=env,
                                  stdout=open(os.path.join(tmp, "svc.log"), "w"), stderr=subprocess.STDOUT))
    if not wait(lambda: "ok" in http(SVC + "/health", timeout=3), 120, 0.5):
        raise SystemExit("the service did not start: " + open(os.path.join(tmp, "svc.log")).read()[-600:])
    open(os.path.join(data, "mode.json"), "w").write(json.dumps({"online": True}))
    env = dict(os.environ, KL_ONLINE_URL=SVC, KL_DATA=data, KL_NO_DISCORD="1", PYTHONPATH=APP, KL_ROOT=root, KL_NO_CONVOS="1",
               KL_LICENSE_KEY=os.environ.get("KL_LICENSE_KEY") or "KURO-TEST-TEST-TEST-TEST")
    env.pop("KL_NO_WORLD", None)
    procs.append(subprocess.Popen([sys.executable, "-m", "kuroladder", "--no-window"], env=env, cwd=APP, stdout=open(os.path.join(tmp, "app.log"), "a"), stderr=subprocess.STDOUT))
    port = wait(lambda: int(open(os.path.join(data, "app.port")).read().strip()) if urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % int(open(os.path.join(data, "app.port")).read().strip())) else None, 60, 0.25)
    base = "http://127.0.0.1:%d/" % port
    name = "Kuro" + str(int(time.time()) % 10000)
    r = post("onboard", dict(name=name, league="gold", race="zerg", region="NA"))
    assert "player" in r, r
    st = wait(lambda: (lambda s: s if s["shared"]["ok"] and s["shared"]["registered"] else None)(get("state")), 60)
    check(st and st["shared"]["on"] and st["shared"]["registered"], "shared ladder, registered player")
    con = sqlite3.connect(os.path.join(data, "ladder_online.db"), timeout=10)
    token = json.loads(con.execute("SELECT value FROM meta WHERE key='net'").fetchone()[0])["token"]
    con.close()
    pid = int(token.split(".")[0])
    v = get("sc2_social")
    check(v.get("smart") is True, "smart replies on by default (a new save)")
    json.dumps(v, allow_nan=False)

    # two real ranked games for this account on the service
    me = lambda path, body: http(SVC + path, body, {"authorization": "Bearer " + token})
    bot = None
    for outcome in ("win", "loss"):
        q = wait(lambda: (lambda q: q if q.get("bot") else None)(me("/queue", dict(mode="ranked", race="zerg"))), 60, 2)
        bot = q["bot"]
        res = me("/result", dict(outcome=outcome, duration=420, map="AbyssalReef", my_race="zerg"))
        check(res.get("counted"), "ranked game %s against %s counted" % (outcome, bot["name"]))
    rows = svc("/admin/sql", dict(sql="SELECT id, bot, kind FROM bot_dms WHERE pid=%d" % pid))
    check(len(rows) == 1 and rows[0]["bot"] == bot["id"], "the second game started a whisper from %s (%s)" % (bot["name"], rows[0]["kind"] if rows else None))
    svc("/admin/sql", dict(sql="UPDATE bot_dms SET due=0 WHERE pid=%d RETURNING id" % pid))
    svc("/admin/tick", dict(steps=1, clans=False))
    text = svc("/admin/sql", dict(sql="SELECT text FROM bot_dms WHERE pid=%d" % pid))[0]["text"]
    check(text, "the service wrote it: %r" % text)
    ch = "w:%d" % bot["id"]
    got = wait(lambda: (lambda v: v if any(t["channel"] == ch for t in v["threads"]) else None)(get("sc2_social")), 90, 2)
    check(got, "the app's own /ping brought it into a whisper thread")

    from playwright.sync_api import sync_playwright
    errs, toasts = [], []
    with sync_playwright() as pw:
        br = pw.chromium.launch(); pg = br.new_page(viewport={"width": 1400, "height": 950})
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None); pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: d.accept())
        shot = lambda n: pg.screenshot(path=os.path.join(SHOTS, f"{n}.png"), full_page=True)
        pg.goto(base + "#/play"); pg.wait_for_timeout(6000)
        pg.add_style_tag(content="#modal,#overlay{display:none!important}")
        badge = pg.evaluate("(() => { const a = [...document.querySelectorAll('#nav a')].find(e => /Chat/.test(e.textContent)); return a ? a.textContent : '' })()")
        check(any(c.isdigit() for c in badge), "the Chat link carries an unread count: %r" % badge.strip())
        pg.goto(base + "#/chat/" + ch); pg.wait_for_timeout(2500)
        txt = pg.inner_text("#page")
        check(text in txt and bot["name"] in txt, "the thread shows %s's whisper" % bot["name"])
        check("sent to the KuroLadder service, where a text model writes the bot's reply" in txt and "Nothing you type leaves this PC" not in txt,
              "the page says whispers go to the KuroLadder service")
        check(pg.is_checked("#csmart"), "the Smart replies box is ticked")
        tip = pg.get_attribute("#csmart >> xpath=..", "title")
        check(tip and tip.startswith("On (the default)"), "its tooltip says it is on by default")
        bg = pg.evaluate("getComputedStyle(document.body).backgroundColor")
        check(sum(int(x) for x in bg[bg.index("(") + 1:bg.index(")")].split(",")[:3]) < 120, "dark page: " + bg)
        shot("whisper_arrived")
        pg.fill("#cin", "gg, rematch later?"); pg.press("#cin", "Enter")
        reply = wait(lambda: (lambda m: m if m else None)([x for x in get("sc2_social?channel=" + ch)["messages"] if x["sender"] == bot["id"] and x["text"].startswith("whisper reply")]), 40, 1)
        check(reply, "he answered and the bot replied through the service: %r" % (reply[-1]["text"] if reply else None))
        pg.wait_for_timeout(3000)
        check(reply and reply[-1]["text"] in pg.inner_text("#clog"), "the reply shows in the thread")
        shot("whisper_reply")
        pg.click("#csmart"); pg.wait_for_timeout(600)
        t = pg.evaluate("(() => { const e = document.querySelector('#toast, .toast'); return e ? e.textContent : '' })()")
        check("Smart replies off" in t and "nothing you type leaves this PC" in t, "switching off says so: %r" % t)
        check(get("sc2_social").get("smart") is False, "off is kept")
        pg.reload(); pg.wait_for_timeout(2500)
        txt = pg.inner_text("#page")
        check(not pg.is_checked("#csmart") and "Smart replies are off" in txt, "after a reload: unticked, and the page says nothing leaves this PC")
        shot("smart_off")
        pg.click("#csmart"); pg.wait_for_timeout(600)
        t = pg.evaluate("(() => { const e = document.querySelector('#toast, .toast'); return e ? e.textContent : '' })()")
        check("sent to the KuroLadder service" in t, "switching on says where they go: %r" % t)
        check(get("sc2_social").get("smart") is True, "on again")
        pg.goto(base + "#/chat/general"); pg.wait_for_timeout(1500); shot("chat_general")
        br.close()
    check(not errs, "no console errors" + (": " + "; ".join(errs[:4]) if errs else ""))
finally:
    for p in procs:
        p.terminate()
    for p in procs:
        try: p.wait(10)
        except Exception: p.kill()
bad = [w for ok, w in checks if not ok]
print("\n%d checks, %d failed" % (len(checks), len(bad)))
if bad:
    print("app log tail:", open(os.path.join(tmp, "app.log")).read()[-1500:])
    sys.exit(1)
