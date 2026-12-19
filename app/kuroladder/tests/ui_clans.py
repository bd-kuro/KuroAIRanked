"""End-to-end check of the Clans pages in a real browser (Playwright), against a local copy of the service.

  python3 app/kuroladder/tests/ui_clans.py shared    shared ladder, a REGISTERED player; a second person and the bots act through the service
  python3 app/kuroladder/tests/ui_clans.py private   private ladder (no service)
  python3 app/kuroladder/tests/ui_clans.py old       shared ladder on a service from before clans (KL_OLD_SERVER = a checkout without server/src/clans.js)
  python3 app/kuroladder/tests/ui_clans.py oldapp    an app from before clans (KL_OLD_APP = its app folder) on this service, with clans in use

Starts server/test/serve_clans.mjs on port 8821 (8822 for `old`), the app on a free port with its own temp save, and
drives the pages. Fails on any console error. Screenshots go to KL_SHOTS (default /home/claude/w_sc2teams_shots)."""
import json, os, subprocess, sys, tempfile, time, urllib.error, urllib.request

MODE = sys.argv[1] if len(sys.argv) > 1 else "shared"
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
APP = os.path.join(REPO, "app") if MODE != "oldapp" else os.environ["KL_OLD_APP"]
SHOTS = os.environ.get("KL_SHOTS", "/home/claude/w_sc2teams_shots")
OLD = os.environ.get("KL_OLD_SERVER", "/home/claude/kl")
PORT = 8822 if MODE == "old" else 8823 if MODE == "oldapp" else 8821
SVC = "http://127.0.0.1:%d" % PORT if MODE != "private" else "http://127.0.0.1:9"
os.makedirs(SHOTS, exist_ok=True)
tmp = tempfile.mkdtemp(); data = os.path.join(tmp, "data"); os.makedirs(data); root = os.path.join(tmp, "root"); os.makedirs(os.path.join(root, "maps"))
procs = []


def http(url, body=None, headers=None, timeout=20):
    h = {"Content-Type": "application/json", "User-Agent": "KuroLadder/9.9.9"}; h.update(headers or {})
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers=h, method="GET" if body is None else "POST")
    try:
        return json.load(urllib.request.urlopen(req, timeout=timeout))
    except urllib.error.HTTPError as e:
        return dict(http=e.code, **json.loads(e.read().decode("utf-8", "replace") or "{}"))


def _lic():
    import json as _j, urllib.request as _u
    body = _j.dumps(dict(key="KURO-TEST-TEST-TEST-TWO", fingerprint="qahelperdevice0001")).encode()
    req = _u.Request(SVC + "/license/activate", data=body, headers={"Content-Type": "application/json"})
    d = _j.loads(_u.urlopen(req, timeout=10).read().decode())
    return {"X-Kuro-License": d["key"], "X-Kuro-Device": d["fingerprint"], "X-Kuro-Session": d["session"]}
_LIC = None
def svc(path, body=None, token=None):
    global _LIC
    if _LIC is None:
        _LIC = _lic()
    h = dict(_LIC)
    h.update({"Authorization": "Bearer " + token} if token else {"x-admin-key": "test"})
    return http(SVC + path, body, h)
get = lambda ep: http(base + "api/" + ep)
post = lambda ep, body: http(base + "api/" + ep, body)
checks = []


def check(ok, what):
    checks.append((bool(ok), what)); print(("  ok   " if ok else "  FAIL ") + what)


def answer_now():
    """Make the bots answer everything that is waiting, now."""
    svc("/admin/sql", dict(sql="UPDATE clan_invites SET due=1 WHERE due > 0"))
    return svc("/admin/tick", dict(now=time.time()))


try:
    if MODE != "private":
        script = os.path.join(REPO, "server", "test", "serve_clans.mjs") if MODE != "old" else os.path.join(OLD, "server", "test", "serve.mjs")
        if MODE == "old":
            assert not os.path.exists(os.path.join(OLD, "server", "src", "clans.js")), "KL_OLD_SERVER must be a checkout without clans"
        procs.append(subprocess.Popen(["node", "--no-warnings", script, str(PORT)], stdout=open(os.path.join(tmp, "svc.log"), "w"), stderr=subprocess.STDOUT))
        for _ in range(240):
            time.sleep(0.5)
            try:
                if "ok" in http(SVC + "/health", timeout=3): break
            except Exception: pass
        else:
            raise SystemExit("the service did not start: " + open(os.path.join(tmp, "svc.log")).read()[-600:])
        open(os.path.join(data, "mode.json"), "w").write(json.dumps({"online": True}))
    env = dict(os.environ, KL_ONLINE_URL=SVC, KL_DATA=data, KL_NO_DISCORD="1", PYTHONPATH=APP, KL_ROOT=root, KL_NO_CONVOS="1",
               KL_LICENSE_KEY=os.environ.get("KL_LICENSE_KEY") or "KURO-TEST-TEST-TEST-TEST")
    env.pop("KL_NO_WORLD", None)

    def start_app():
        global base
        try: os.remove(os.path.join(data, "app.port"))
        except OSError: pass
        procs.append(subprocess.Popen([sys.executable, "-m", "kuroladder", "--no-window"], env=env, cwd=APP, stdout=open(os.path.join(tmp, "app.log"), "a"), stderr=subprocess.STDOUT))
        for _ in range(160):
            time.sleep(0.25)
            try:
                port = int(open(os.path.join(data, "app.port")).read().strip()); urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port); break
            except Exception: pass
        base = "http://127.0.0.1:%d/" % port

    start_app()
    r = post("onboard", dict(name="Tester", league="gold", race="zerg", region="NA"))
    assert "player" in r, r
    if MODE == "private":           # a ladder that has been open for a while, so the bots have games behind them
        post("quit", {}); time.sleep(1.5)
        import sqlite3
        con = sqlite3.connect(os.path.join(data, "ladder.db"))
        con.execute("UPDATE meta SET value=? WHERE key='sim_time'", (json.dumps(time.time() - 30 * 3600),)); con.commit(); con.close()
        start_app()
    st = get("state")
    print("mode:", MODE, "| shared:", {k: st.get("shared", {}).get(k) for k in ("on", "ok", "registered")} if st.get("shared") else None, "| version", st["version"])
    if MODE != "private":
        for _ in range(60):
            st = get("state")
            if st["shared"]["ok"] and st["shared"]["registered"]: break
            time.sleep(0.5)
        check(st["shared"]["on"] and st["shared"]["registered"], "shared ladder, registered player")
    else:
        check(not st["shared"].get("on"), "private ladder")
    if MODE == "oldapp":
        check("clan" not in st and not os.path.exists(os.path.join(APP, "kuroladder", "clans.py")), "this app is from before clans (version %s)" % st["version"])
        # clans in use on the service: another person founds one, a bot and this app's player are on its roster
        v2 = svc("/register", dict(name="Vesper", race="protoss")); tok2 = v2["token"]
        cid = svc("/clan", dict(do="create", name="Night Shift", tag="NS", about="Day jobs, night queues."), tok2)["clan"]
        bot = svc("/admin/sql", dict(sql="SELECT id FROM bots WHERE state=0 AND clan='' AND wins+losses>=5 ORDER BY mmr DESC LIMIT 1"))[0]["id"]
        me = svc("/admin/sql", dict(sql="SELECT id FROM players WHERE name='Tester'"))[0]["id"]
        svc("/admin/sql", dict(sql="INSERT INTO clan_members (who, clan_id, role, joined) VALUES (%d, %d, 'member', 1), (%d, %d, 'member', 1)" % (bot, cid, -me, cid)))
        svc("/admin/sql", dict(sql="UPDATE bots SET clan='NS' WHERE id=%d" % bot)); svc("/admin/sql", dict(sql="DELETE FROM meta WHERE key IN ('roster','ladder','clans_view')"))
        svc("/clan", dict(do="invite", who=-me), tok2); svc("/admin/tick", dict(now=time.time()))
        check(len(svc("/clan?id=%d" % cid)["members"]) == 3, "the service has a clan with this player, another person and a bot in it")
    else:
        check(st.get("clan") == dict(tag="", name="", id=None, alerts=0), "state carries the clan brief: %s" % st.get("clan"))
    check(not st.get("dev"), "Dev tools are off without dev.json")

    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as pw:
        br = pw.chromium.launch(); pg = br.new_page(viewport={"width": 1400, "height": 900})
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None); pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: d.accept())
        shot = lambda name: pg.screenshot(path=os.path.join(SHOTS, f"{MODE}_{name}.png"))
        def goto(route, wait=900):
            if pg.url == base + "#/" + route: pg.evaluate("render()")          # same address: draw it again
            else: pg.goto(base + "#/" + route)
            pg.wait_for_timeout(wait)
        def toast():
            return pg.inner_text("#toast") if pg.is_visible("#toast") else ""
        def click(sel, wait=900):
            pg.click(sel); pg.wait_for_timeout(wait)
        page_text = lambda: pg.inner_text("#page")
        refusals = []
        def refused(sel, wait=900):
            """Press something the app must refuse. The browser itself logs the 400 answer as a console line; that one
            line is expected here and taken out, anything else stays in errs and fails the run."""
            n = len(errs); click(sel, wait)
            new = errs[n:]; del errs[n:]
            refusals.append(new)
            errs.extend(e for e in new if "status of 400" not in e)

        goto("play", 1500)
        if pg.query_selector("#overlay.show button.btn.red"): click("#overlay.show button.btn.red", 1000)
        pg.add_style_tag(content="#modal,#overlay{display:none!important}")
        nav = pg.evaluate("[...document.querySelectorAll('#nav .navh, #nav a')].map(e=>e.textContent.trim())")
        check(("Clans" in nav) == (MODE != "oldapp") and "Dev tools" not in nav, "menu has %s, no Dev tools: %s" % ("Clans" if MODE != "oldapp" else "no Clans", nav))
        check(pg.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(6, 5, 8)", "dark page")

        goto("clans", 1500)
        if MODE == "oldapp":
            for _ in range(110):                            # until its next roster download (every minute and a half), a /ping or three on the way
                if get("profile?id=%d" % bot).get("clan") == "NS": break
                time.sleep(1)
            for r in ["play", "ladder", "chat", "friends", "matches", "stats", "learn", "events", "orgs", "profile/0", "profile/%d" % bot, "inbox", "settings"]: goto(r, 900)
            shot("1_ladder")
            for ep in ["state", "ladder", "ladder?q=NS", "profile?id=0", "profile?id=%d" % bot, "net_friends", "matches", "sc2_orgs"]:
                d = get(ep); check("http" not in d and "error" not in d, "GET %s answers JSON" % ep)
            st = get("state")
            check(st["shared"]["ok"] and st["shared"]["registered"] and st["ladder_size"] > 1500, "the old app is still on the shared ladder: %s bots" % st["ladder_size"])
            check(get("profile?id=%d" % bot)["clan"] == "NS", "it shows the bot's new tag (a column it always read)")
        elif MODE == "old":
            check("does not have clans yet" in page_text(), "old service: the page says clans are not there yet")
            check(not pg.query_selector("#cstart"), "old service: nothing to press")
            shot("1_clans")
            for r in ["ladder", "profile/0", "play", "clans"]: goto(r)
            v = get("sc2_clans"); check(v["ok"] is False and v["clans"] == [], "old service: an empty, valid answer")
        else:
            v = get("sc2_clans"); json.dumps(v)
            n_clans = len(v["clans"])
            check(n_clans >= 30 and len(pg.query_selector_all("#page tbody tr")) == n_clans, "clan ladder lists the bots' clans: %d" % n_clans)
            check(sum(1 for c in v["clans"] if c["rank"]) >= (20 if MODE == "shared" else 8), "many of them are rated: %d" % sum(1 for c in v["clans"] if c["rank"]))
            shot("1_clan_ladder")
            pg.fill("#cq", v["clans"][3]["tag"]); pg.press("#cq", "Enter"); pg.wait_for_timeout(700)
            check(1 <= len(pg.query_selector_all("#page tbody tr")) < n_clans, "search narrows the list")
            pg.fill("#cq", ""); pg.press("#cq", "Enter"); pg.wait_for_timeout(600)

            # start a clan: a refused name first, then a real one
            click("#cstart", 500)
            pg.fill("#cname", "ab"); pg.fill("#ctag", "NS"); refused("#cmake")
            check("at least 3" in toast(), "a short name is refused in plain words: %r" % toast())
            pg.fill("#cname", v["clans"][0]["name"]); refused("#cmake")
            check("has that name" in toast(), "a taken name is refused: %r" % toast())
            if MODE == "shared":
                pg.fill("#cname", "Fuck Shift"); refused("#cmake")
                check("not allowed" in toast(), "the service's word filter answers: %r" % toast())
            pg.fill("#cname", "Night Shift"); pg.fill("#cabout", "Day jobs, night queues, questionable sleep."); click("#cmake", 1800)
            check(pg.url.split("#/")[1].startswith("clan/") and "Night Shift" in page_text() and "yours" in page_text(), "the clan is made and its roster opens")
            cid = int(pg.url.split("clan/")[1])
            st = get("state"); check(st["clan"]["tag"] == "NS" and st["player"] is not None, "state has my tag")
            shot("2_new_clan")

            # invite bots by name; a wrong name says so
            lad = get("ladder?page=1")
            free = [r for r in lad["rows"] if not r["clan"] and not r["is_player"] and not r.get("human")][:4]
            pg.fill("#cinv", "nobody by this name"); refused("#cinvgo")
            check("Nobody on the ladder" in toast(), "inviting an unknown name: %r" % toast())
            for b in free[:3]:
                pg.fill("#cinv", b["name"]); click("#cinvgo", 1000)
            check(page_text().count("invited, no answer yet") == 3, "three invitations wait for an answer")
            click("button[data-unask]", 1000)
            check(page_text().count("invited, no answer yet") == 2, "one taken back")
            # from a profile
            goto("profile/%d" % free[3]["id"], 1200)
            check(pg.query_selector("#claninvite") is not None, "a profile has the invite button for an owner")
            click("#claninvite", 900)
            check("is invited" in toast(), "invited from the profile: %r" % toast())
            goto("profile/0", 1200)
            check(pg.query_selector("a.clanlink") is not None and "<NS>" in pg.inner_text("#page h1"), "my profile shows the tag and links the clan")
            shot("3_profile")
            goto("ladder", 1200); click("#findme", 1200)
            me_row = pg.inner_text("tr.me") if pg.query_selector("tr.me") else page_text()
            lv = get("ladder?league=unranked")
            check(any(r["is_player"] and r["clan"] == "NS" for r in lv["rows"]) or "<NS>" in me_row, "my ladder row carries the tag")

            if MODE == "shared":
                # the bots answer (a few minutes later in real life; now, for the test)
                tk = answer_now()
                goto("clan/%d" % cid, 1500)
                d = get("sc2_clan?id=%d" % cid)
                joined = [m for m in d["members"] if not m["me"]]
                said_no = page_text().count("said no")
                check(len(joined) + said_no == 3 and not page_text().count("no answer yet"), "every invited bot answered: %d joined, %d said no (%s)" % (len(joined), said_no, tk.get("clans")))
                # a second person registers, asks to join; I let them in
                v2 = svc("/register", dict(name="Vesper", race="protoss"))
                tok2, id2 = v2["token"], v2["me"]["id"]
                r = svc("/clan", dict(do="join", clan=cid), tok2)
                check(r.get("ok") and r.get("bot_run") is False, "another person asks to join through the service")
                post("sc2_clans", dict(what="mine"))            # ask the service where I stand now (otherwise it comes with the next /ping)
                st = get("state"); check(st["clan"]["alerts"] == 1, "the menu counts the request: %s" % st["clan"])
                goto("clan/%d" % cid, 1500)
                check(pg.inner_text("#nav").count("Clans") == 1 and pg.evaluate("[...document.querySelectorAll('#nav a')].find(a=>a.textContent.startsWith('Clans')).querySelector('.tag')?.textContent") == "1", "the Clans entry shows 1")
                check("asked to join" in page_text() and "Vesper" in page_text(), "the request is on the roster page")
                shot("4_owner_tools")
                click("button[data-ok='%d']" % -id2, 1500)
                d = get("sc2_clan?id=%d" % cid)
                check(any(m["name"] == "Vesper" and m["human"] and m["id"] == -id2 for m in d["members"]) and "joined" in toast() and "asked to join" not in page_text(), "Vesper is let in: %r" % toast())
                # a person who registered a minute ago reaches this app with its next roster download (every minute and a half)
                svc("/admin/sql", dict(sql="DELETE FROM meta WHERE key='roster'"))
                for _ in range(120):
                    rows = get("ladder?q=NS")["rows"] + get("ladder?league=unranked&q=NS")["rows"]
                    if any(r["name"] == "Vesper" for r in rows): break
                    time.sleep(1)
                goto("ladder", 800); pg.fill("#q", "NS"); pg.press("#q", "Enter"); pg.wait_for_timeout(1000)
                check(any(r["name"] == "Vesper" and r["clan"] == "NS" for r in rows), "another person's tag is on the ladder: %s" % [(r["name"], r["clan"]) for r in rows if r["clan"] == "NS"])
                goto("profile/%d" % -id2, 1300)
                check("<NS>" in pg.inner_text("#page h1") and pg.query_selector("a.clanlink") is not None and not pg.query_selector("#claninvite"), "their profile shows the tag, and no invite button for a clanmate")
                # edit, kick a bot, hand the clan over, leave
                goto("clan/%d" % cid, 1200)
                click("#cedit", 600); pg.fill("#ctag", "NSH"); pg.fill("#cabout", "New tag, same hours."); click("#csave", 1500)
                check("<NSH>" in pg.inner_text("#page h1") and "New tag, same hours." in page_text(), "renamed")
                if joined:
                    click("button[data-kick='%d']" % joined[0]["id"], 1500)
                    check(joined[0]["name"] not in pg.inner_text("#page table:last-of-type") and "was kicked" in page_text(), "a bot is kicked")
                shot("5_roster")
                click("button[data-give='%d']" % -id2, 1500)
                check("runs the clan now" in toast() and not pg.query_selector("#cinv") and pg.query_selector("#cleave"), "ownership handed to Vesper; I am a member")
                click("#cleave", 1800)
                check(pg.url.endswith("#/clans") and get("state")["clan"]["tag"] == "", "I left; back on the clan ladder")
                # Vesper invites me back; I see it and accept
                my_who = -svc("/admin/sql", dict(sql="SELECT id FROM players WHERE name='Tester'"))[0]["id"]
                r = svc("/clan", dict(do="invite", who=my_who), tok2)
                check(r.get("invited") == "Tester", "Vesper invites me: %s" % r)
                for _ in range(45):                     # the invitation arrives with the next /ping (twice a minute)
                    if get("state")["clan"]["alerts"]: break
                    time.sleep(1)
                goto("clans", 1500)
                check("Invitation:" in page_text() and "Night Shift" in page_text(), "the invitation is on my Clans page")
                shot("6_invitation")
                click("button[data-acc='%d']" % cid, 1800)
                check(get("state")["clan"]["tag"] == "NSH" and "Your clan" in page_text(), "accepted: I am back in")
                click("#cleave", 1500)
                # ask a bots' clan; it answers
                target = next(c for c in get("sc2_clans")["clans"] if c["bot_run"] and c["size"] < 25 and c["rank"])
                goto("clan/%d" % target["id"], 1200)
                check(pg.query_selector("#cask") is not None and "A bot runs this clan" in page_text(), "a bots' clan can be asked")
                click("#cask", 1200)
                check("You asked to join" in page_text(), "asked: %r" % toast())
                shot("7_asked")
                answer_now(); post("sc2_clans", dict(what="mine"))
                goto("clans", 1500)
                st = get("state")["clan"]; t = page_text()
                check(st["id"] == target["id"] or "said no" in t, "the bots' clan answered: %s" % ("let me in" if st["id"] else "said no"))
                shot("8_after_answer")
                if st["id"]: click("#cleave", 1200)
            else:
                goto("clan/%d" % cid, 1200)
                check(page_text().count("invited, no answer yet") == 3, "the invitations wait (bots answer within ten minutes; answers are covered by test_clans.py)")
                click("#cedit", 600); pg.fill("#ctag", "NSH"); pg.fill("#cabout", "New tag, same hours."); click("#csave", 1500)
                check("<NSH>" in pg.inner_text("#page h1") and "New tag, same hours." in page_text(), "renamed")
                shot("4_owner_tools")
                click("#cdisband", 1500)
                check(pg.url.endswith("#/clans") and get("state")["clan"]["tag"] == "" and "Start a clan" in page_text(), "disbanded; back on the clan ladder")
                target = next(c for c in get("sc2_clans")["clans"] if c["bot_run"] and c["size"] < 25)
                goto("clan/%d" % target["id"], 1200)
                check(len(pg.query_selector_all("#page table tbody tr")) == target["size"], "a bots' roster lists its members: %d" % target["size"])
                shot("5_roster")
                click("#cask", 1200)
                check("You asked to join" in page_text(), "asked a bots' clan: %r" % toast())
                goto("clans", 1000)
                check("You asked to join" in page_text(), "the request shows on the Clans page")
                shot("6_asked")
                click("button[data-back]", 1200)
                check("You asked to join" not in page_text(), "taken back")
            # everything the pages read is JSON, and every other page still draws
            for ep in ["state", "sc2_clans", "sc2_clan?id=%d" % get("sc2_clans")["clans"][0]["id"], "ladder", "profile?id=0", "sc2_orgs"]:
                d = get(ep); check("http" not in d and "error" not in d, "GET %s answers JSON" % ep)
            check(get("sc2_clan?id=99999999").get("http") == 400 and get("sc2_clan?id=abc").get("http") == 400, "a missing or malformed clan id is a plain 400")
            check(post("sc2_clans", dict(what=["x"])).get("http") == 400 and post("sc2_clans", dict(what="kick", who={"a": 1})).get("http") == 400, "malformed requests are plain 400s")
            for r in ["play", "ladder", "chat", "matches", "stats", "learn", "events", "orgs", "clans", "profile/0", "inbox", "settings"]: goto(r, 700)
        pg.wait_for_timeout(800)
        check(not errs, "no console errors: %s" % errs[:5])
        if refusals:
            check(all(len(r) == 1 and "status of 400" in r[0] for r in refusals), "each of the %d refused requests logged exactly the browser's own 400 line and nothing else" % len(refusals))
        br.close()
    log = open(os.path.join(tmp, "app.log")).read()
    check("Traceback" not in log, "no tracebacks in the app's log" + ("" if "Traceback" not in log else ": " + log[log.index("Traceback"):][:900]))
finally:
    try: post("quit", {})
    except Exception: pass
    time.sleep(0.8)
    for p in procs:
        try: p.kill()
        except Exception: pass
bad = [w for ok, w in checks if not ok]
print(f"{MODE}: {len(checks) - len(bad)} of {len(checks)} checks passed" + ("" if not bad else "\nFAILED:\n  " + "\n  ".join(bad)))
sys.exit(1 if bad else 0)
