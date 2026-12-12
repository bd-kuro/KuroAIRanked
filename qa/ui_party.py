"""The party flow driven through the window, the way a person does it: Friends page, invite, Play page, find a
match with the party, the lineup, party chat, remove one, disband. Checks what the screen says at each step."""
import re, sys, time
from common import App, Report, start_service
from playwright.sync_api import sync_playwright
import ui_robot

R = Report("ui party flow")
start_service()
a = App("owner").start()
try:
    a.onboard()
    v = a.get("dota_social")
    a.post("dota_social", dict(what="leave"))
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for w, h in [(1400, 900), (800, 600)]:
            a.post("dota_social", dict(what="leave")); a.raw("POST", "dota_cancel", dict(force=True))
            pg = br.new_context(viewport={"width": w, "height": h}).new_page()
            W = ui_robot.Walker(R, a, pg, "owner"); W.tag = "party %dx%d" % (w, h); W.allow = r"^dota_social"
            text = lambda: pg.evaluate("() => document.getElementById('page').innerText")
            toast = lambda: pg.evaluate("() => { const t = document.getElementById('toast'); return t.style.display === 'none' ? '' : t.textContent; }")
            W.goto("dota", 900)
            R.ok("Playing solo" in text() and pg.inner_text("#dfind").strip() == "Find match", "[%s] with no party the Play page should say you are playing solo" % W.tag)
            W.goto("dchat/party", 800)
            R.ok(pg.is_disabled("#cin") and "Invite a friend" in (pg.get_attribute("#cin", "placeholder") or ""), "[%s] party chat with no party should be switched off with a hint" % W.tag)
            W.goto("dfriends", 900)
            R.ok("Invite an online friend" in text(), "[%s] empty party should explain how to fill it" % W.tag)
            invites = pg.query_selector_all("button[data-w=invite]")
            R.ok(len(invites) >= 3, "[%s] need 3 online friends with an Invite button, have %d" % (W.tag, len(invites)))
            joined = 0
            for k in range(min(3, len(invites))):
                btn = pg.query_selector_all("button[data-w=invite]")
                if not btn:
                    break
                vis = btn[0].evaluate("(e) => { const r = e.getBoundingClientRect(); return r.right <= innerWidth && r.left >= 0; }")
                R.ok(vis, "[%s] the Invite button is off the side of the window" % W.tag)
                btn[0].click(); pg.wait_for_timeout(700)
                t = toast()
                R.ok(re.search(r"joined your party \(\d of 4\)|did not join", t), "[%s] after Invite the app should say what happened, said: %r" % (W.tag, t))
                joined += "joined" in t
            pg.wait_for_timeout(300)
            R.ok(("you and %d of 4 friends" % joined) in text(), "[%s] party header should count %d friends: %r" % (W.tag, joined, text()[:300].replace("\n", " ")))
            R.ok(len(pg.query_selector_all("button[data-w=kick]")) == joined, "[%s] each party member should have a Remove button" % W.tag)
            W.drain("inviting friends")
            for prob in pg.evaluate(ui_robot.LAYOUT):
                if "sideways" not in prob:
                    R.ok(False, "[%s] friends page with a party: %s" % (W.tag, prob))
            names = [p["name"] for p in a.get("dota_social")["party"]]
            W.goto("dota", 900)
            R.ok(pg.inner_text("#dfind").strip() == "Find match with your party" and all(n in text() for n in names), "[%s] Play page should name the party: %r" % (W.tag, text()[-400:].replace("\n", " ")))
            pg.click("#dfind"); pg.wait_for_timeout(900)
            badges = pg.evaluate("() => [...document.querySelectorAll('#page .panel')].filter((p) => p.querySelector('h2') && p.querySelector('h2').textContent.includes('Your team')).map((p) => [...p.querySelectorAll('tr')].filter((r) => r.innerText.includes('party')).map((r) => r.querySelector('b').textContent))[0] || []")
            R.ok(sorted(badges) == sorted(names), "[%s] the lineup should mark the party members %s, marked %s" % (W.tag, names, badges))
            R.ok(pg.query_selector("#dgo") and pg.query_selector("#dcancel"), "[%s] a found match should offer Start and Cancel" % W.tag)
            W.drain("finding a match with the party")
            # try to invite someone else now
            W.goto("dfriends", 800)
            more = pg.query_selector_all("button[data-w=invite]")
            if more:
                more[0].click(); pg.wait_for_timeout(600)
                R.ok("already set" in toast(), "[%s] inviting while a match is found should explain why not: %r" % (W.tag, toast()))
            W.drain("inviting during a found match", allow_api="dota_social")
            W.goto("dota", 800); pg.click("#dcancel"); pg.wait_for_timeout(700)
            R.ok(pg.query_selector("#dfind") is not None, "[%s] Cancel should bring back Find match" % W.tag)
            # party chat
            W.goto("dchat/party", 900)
            R.ok(not pg.is_disabled("#cin"), "[%s] party chat should be open with a party" % W.tag)
            pg.fill("#cin", "glhf <b>team</b>"); pg.press("#cin", "Enter"); pg.wait_for_timeout(9000)
            lines = pg.evaluate("() => [...document.querySelectorAll('#clog .cl')].map((e) => [e.classList.contains('mine'), e.innerText])")
            R.ok(any(m and "glhf <b>team</b>" in t for m, t in lines), "[%s] my party chat line should show as typed" % W.tag)
            mine_at = max(i for i, (m, t) in enumerate(lines) if m)
            R.ok(any(not m for m, t in lines[mine_at + 1:]), "[%s] a party member should answer in party chat within a few seconds" % W.tag)
            W.drain("party chat")
            # remove one, then disband
            W.goto("dfriends", 800)
            pg.click("button[data-w=kick]"); pg.wait_for_timeout(700)
            R.ok(("you and %d of 4 friends" % (joined - 1)) in text(), "[%s] Remove should take one out of the party" % W.tag)
            pg.click("button[data-w=leave]"); pg.wait_for_timeout(700)
            R.ok("Invite an online friend" in text() and not pg.query_selector("button[data-w=kick]"), "[%s] Disband should empty the party" % W.tag)
            W.goto("dota", 800)
            R.ok("Playing solo" in text(), "[%s] after Disband the Play page should say solo again" % W.tag)
            W.drain("disband")
            pg.context.close()
        br.close()
    log = a.app_log()
    R.ok("Traceback" not in log, "the app logged a crash: %s" % log[log.find("Traceback"):][:600].replace("\n", " | "))
finally:
    a.stop()
sys.exit(R.done())
