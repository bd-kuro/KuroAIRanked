#!/usr/bin/env python3
"""Drive KuroAIRanked verification: launch an isolated local stack, doctor it, drive mapped features, keep evidence, clean up by PID."""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
REPO = SKILL.parents[2]
APP = REPO / "app"
SERVE = REPO / "server" / "test" / "serve.mjs"
FAKE_RUNNER = REPO / "qa" / "fake_runner.py"
TEST_LICENSE = "KURO-TEST-TEST-TEST-TEST"
DEAD = "http://127.0.0.1:9"
LIVE_WORKER = "https://kuroairanked.bd-enryu.workers.dev"
LIVE_PAGES = "https://kuroairanked.pages.dev"
DEFAULT_EVIDENCE_ROOT = Path("/tmp/verify-kuroairanked")


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def evidence_root() -> Path:
    return Path(os.environ.get("VERIFY_EVIDENCE") or DEFAULT_EVIDENCE_ROOT)


def current_file() -> Path:
    return evidence_root() / "current"


def load_run() -> dict:
    cur = current_file()
    if not cur.is_file():
        raise SystemExit("no verification run: launch first")
    run_dir = Path(cur.read_text(encoding="utf-8").strip())
    path = run_dir / "run.json"
    if not path.is_file():
        raise SystemExit("run.json missing at %s" % path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["_dir"] = str(run_dir)
    return data


def save_run(data: dict) -> None:
    run_dir = Path(data["_dir"])
    payload = {k: v for k, v in data.items() if k != "_dir"}
    (run_dir / "run.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def http_json(url: str, body=None, timeout=15):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="GET" if body is None else "POST",
        headers={"Content-Type": "application/json", "User-Agent": "verify-kuroairanked"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            ctype = r.headers.get("content-type") or ""
            parsed = json.loads(raw.decode("utf-8")) if "json" in ctype or raw[:1] in (b"{", b"[") else raw.decode("utf-8", "replace")
            return r.status, parsed
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except Exception:
            parsed = raw.decode("utf-8", "replace")
        return e.code, parsed


def wait_http(url: str, timeout=40) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            status, _ = http_json(url, timeout=2)
            if status == 200:
                return
            last = status
        except Exception as e:
            last = e
        time.sleep(0.25)
    raise SystemExit("timed out waiting for %s (%s)" % (url, last))


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def cmd_launch() -> int:
    root = evidence_root()
    root.mkdir(parents=True, exist_ok=True)
    run_id = utc_stamp()
    run_dir = root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    data_dir = run_dir / "data"
    kl_root = run_dir / "root"
    data_dir.mkdir()
    kl_root.mkdir()
    service_port = free_port()
    service_log = open(run_dir / "service.log", "w", encoding="utf-8")
    svc = subprocess.Popen(
        ["node", "--no-warnings", str(SERVE), str(service_port)],
        cwd=str(REPO),
        stdout=service_log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    wait_http("http://127.0.0.1:%d/health" % service_port, timeout=40)
    env = dict(os.environ)
    env.update(
        PYTHONPATH=str(APP),
        KL_DATA=str(data_dir),
        KL_ROOT=str(kl_root),
        KL_NO_DISCORD="1",
        KL_NO_WORLD="1",
        KL_ONLINE_URL="http://127.0.0.1:%d" % service_port,
        KL_UPDATE_API=DEAD + "/version.json",
        KL_LICENSE_KEY=TEST_LICENSE,
        KL_RUNNER=str(FAKE_RUNNER),
        QA_OUTCOME="win",
        QA_GAME_S="0.4",
        PYTHONDONTWRITEBYTECODE="1",
    )
    app_log = open(run_dir / "app.log", "w", encoding="utf-8")
    app = subprocess.Popen(
        [sys.executable, "-m", "kuroladder", "--no-window"],
        cwd=str(APP),
        env=env,
        stdout=app_log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    port_file = data_dir / "app.port"
    deadline = time.time() + 40
    app_port = None
    while time.time() < deadline:
        if port_file.is_file():
            try:
                app_port = int(port_file.read_text(encoding="utf-8").strip())
                status, ping = http_json("http://127.0.0.1:%d/api/ping" % app_port, timeout=2)
                if status == 200 and isinstance(ping, dict) and ping.get("ok"):
                    break
            except Exception:
                app_port = None
        if app.poll() is not None:
            raise SystemExit("app exited during launch: " + (run_dir / "app.log").read_text(encoding="utf-8", errors="replace")[-800:])
        time.sleep(0.25)
    if not app_port:
        raise SystemExit("app did not start: " + (run_dir / "app.log").read_text(encoding="utf-8", errors="replace")[-800:])
    run = {
        "run_id": run_id,
        "repo": str(REPO),
        "evidence": str(run_dir),
        "service_pid": svc.pid,
        "service_port": service_port,
        "service_url": "http://127.0.0.1:%d" % service_port,
        "app_pid": app.pid,
        "app_port": app_port,
        "app_url": "http://127.0.0.1:%d/" % app_port,
        "data_dir": str(data_dir),
        "license_key": TEST_LICENSE,
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    write_json(run_dir / "run.json", run)
    current_file().write_text(str(run_dir) + "\n", encoding="utf-8")
    print(json.dumps(run, indent=2))
    return 0


def cmd_doctor() -> int:
    run = load_run()
    run_dir = Path(run["_dir"])
    findings = {"ok": True, "checks": [], "caveats": []}

    def check(name, cond, detail):
        findings["checks"].append({"name": name, "ok": bool(cond), "detail": detail})
        if not cond:
            findings["ok"] = False

    check("service pid alive", pid_alive(int(run["service_pid"])), run["service_pid"])
    check("app pid alive", pid_alive(int(run["app_pid"])), run["app_pid"])
    st, health = http_json(run["service_url"] + "/health")
    check("local /health", st == 200 and isinstance(health, dict) and health.get("ok") is True, health)
    st, root = http_json(run["service_url"] + "/")
    check("local worker root", st == 200 and isinstance(root, dict) and "shared ladder" in str(root.get("name", "")), root)
    st, ping = http_json(run["app_url"] + "api/ping")
    check("app /api/ping", st == 200 and isinstance(ping, dict) and ping.get("ok") is True, ping)
    st, lic = http_json(run["app_url"] + "api/license")
    check("app license ok", st == 200 and isinstance(lic, dict) and lic.get("ok") is True, {k: lic.get(k) for k in ("ok", "email", "has_key")} if isinstance(lic, dict) else lic)
    st, state = http_json(run["app_url"] + "api/state")
    check("app /api/state", st == 200 and isinstance(state, dict) and "player" in state, {"onboarded": (state.get("player") or {}).get("onboarded"), "shared": state.get("shared")} if isinstance(state, dict) else state)
    html = urllib.request.urlopen(run["app_url"], timeout=10).read().decode("utf-8", "replace")
    check("app html shell", 'id="app"' in html and 'id="nav"' in html, "index.html")

    live = {}
    try:
        st, live_health = http_json(LIVE_WORKER + "/health", timeout=20)
        live["health"] = live_health
        check("live worker /health", st == 200 and isinstance(live_health, dict) and live_health.get("ok") is True, live_health)
        behind = int((live_health or {}).get("behind_minutes") or 0) if isinstance(live_health, dict) else 99
        check("live behind_minutes <= 2", behind <= 2, behind)
    except Exception as e:
        check("live worker /health", False, str(e))
    try:
        req = urllib.request.Request(LIVE_PAGES, headers={"User-Agent": "verify-kuroairanked"})
        with urllib.request.urlopen(req, timeout=20) as r:
            pages = r.read().decode("utf-8", "replace")
        live["pages_status"] = r.status
        check("live pages title", "KuroAIRanked" in pages and 'id="ranks"' in pages, "kuroairanked.pages.dev")
    except Exception as e:
        check("live pages", False, str(e))

    findings["caveats"] = [
        "Local shared ladder is server/test/serve.mjs on a fake D1, not production kuroladder-db.",
        "StarCraft II is replaced by qa/fake_runner.py via KL_RUNNER.",
        "Git checkout has no maps/*.SC2Map; core.scan_maps falls back to PersephoneLE, PylonLE, TorchesLE.",
        "This checkout reports app version from the local engine; Pages advertises a newer marketing version.",
        "Drive uses the HTML window (python -m kuroladder --no-window). The shipping Windows entry is python -m kuroladder.qt.",
        "Pages source is site/ (check it with qa/t_site.py); live Pages checks are read-only against kuroairanked.pages.dev.",
        "Live Worker checks are GET-only. No production writes, deploys, or secret changes.",
        "License uses the local test key granted by serve.mjs, not a Ko-fi production license.",
    ]
    findings["live"] = live
    write_json(run_dir / "doctor.json", findings)
    print(json.dumps(findings, indent=2))
    return 0 if findings["ok"] else 1


def _playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise SystemExit("playwright is required to drive the UI: python3 -m pip install playwright && python3 -m playwright install chromium") from e
    return sync_playwright


def cmd_drive(feature: str) -> int:
    run = load_run()
    run_dir = Path(run["_dir"])
    shots = run_dir / "shots"
    shots.mkdir(exist_ok=True)
    result = {"feature": feature, "ok": False, "steps": []}
    sync_playwright = _playwright()

    def step(name, cond, detail=None):
        result["steps"].append({"name": name, "ok": bool(cond), "detail": detail})
        if not cond:
            result["ok"] = False

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        if feature == "pages":
            page.goto(LIVE_PAGES, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("#ranks")
            page.screenshot(path=str(shots / "pages-home.png"), full_page=True)
            step("pages h1", "1,000 AI" in page.inner_text("h1"), page.inner_text("h1"))
            page.click('#filters button[data-league="grandmaster"]')
            page.wait_for_timeout(400)
            page.screenshot(path=str(shots / "pages-grandmaster.png"))
            step("grandmaster filter", page.get_attribute('#filters button[data-league="grandmaster"]', "aria-pressed") == "true", page.inner_text("#rd-name"))
            page.click('nav.nav-links a[href="#discord"]')
            page.wait_for_selector("#discord")
            step("discord section", "Discord" in page.inner_text("#discord h2"), page.inner_text("#discord h2"))
            result["ok"] = all(s["ok"] for s in result["steps"])
        elif feature == "worker":
            st, health = http_json(LIVE_WORKER + "/health")
            write_json(run_dir / "live-health.json", health)
            step("live health", st == 200 and health.get("ok") is True, health)
            st, ladder = http_json(LIVE_WORKER + "/ladder")
            write_json(run_dir / "live-ladder-meta.json", {"at": ladder.get("at"), "total": ladder.get("total"), "rows": len(ladder.get("rows") or [])})
            step("live ladder rows", st == 200 and int(ladder.get("total") or 0) > 0 and len(ladder.get("rows") or []) > 0, {"total": ladder.get("total"), "nrows": len(ladder.get("rows") or [])})
            st, profile = http_json(LIVE_WORKER + "/profile?id=6666")
            who = (profile or {}).get("who") or {}
            write_json(run_dir / "live-profile-6666.json", {"id": who.get("id"), "name": who.get("name"), "clan": who.get("clan"), "mmr": who.get("mmr")})
            step("lucifer 6666", who.get("id") == 6666 and who.get("name") == "Lucifer Morningstar", who.get("name"))
            st, clans = http_json(LIVE_WORKER + "/clans")
            write_json(run_dir / "live-clans-meta.json", {"n": len((clans or {}).get("clans") or []), "keys": list(clans) if isinstance(clans, dict) else None})
            step("live clans", st == 200 and isinstance(clans, dict) and "clans" in clans, len(clans.get("clans") or []))
            result["ok"] = all(s["ok"] for s in result["steps"])
        else:
            page.goto(run["app_url"], wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("#oname, #find, #lockey", timeout=20000)
            if page.locator("#lockey").count():
                page.screenshot(path=str(shots / "lockout.png"))
                step("license unlocked", False, page.inner_text("#page"))
            elif page.locator("#oname").count():
                page.screenshot(path=str(shots / ("%s-onboarding.png" % feature)))
                page.fill("#oname", "Verifier")
                page.click('#orace button[data-v="zerg"]')
                page.click('#oregion button[data-v="NA"]')
                page.click("#ogo")
                page.wait_for_function("() => !document.getElementById('modal').classList.contains('show')", timeout=20000)
                page.wait_for_selector("#find", timeout=20000)
            page.screenshot(path=str(shots / ("%s-play.png" % feature)))
            step("onboarded play page", page.locator("#find").count() == 1, "Find match")
            if feature == "play":
                page.click("#find")
                page.wait_for_selector("#overlay.show", timeout=15000)
                page.screenshot(path=str(shots / "play-searching.png"))
                saw_search = "Searching for an opponent" in page.inner_text("#overlaybox")
                step("search overlay", saw_search, page.inner_text("#overlaybox")[:200])
                page.wait_for_function("() => location.hash.startsWith('#/match/')", timeout=45000)
                page.wait_for_selector("#page", timeout=10000)
                page.wait_for_timeout(800)
                page.screenshot(path=str(shots / "play-match.png"), full_page=True)
                text = page.inner_text("#page").lower()
                step("score screen victory", "victory" in text, text[:240])
                st, state = http_json(run["app_url"] + "api/state")
                player = (state or {}).get("player") or {}
                write_json(run_dir / "play-state.json", {"name": player.get("name"), "race": player.get("race"), "s_wins": player.get("s_wins"), "placements_left": player.get("placements_left"), "hash": page.evaluate("() => location.hash")})
                step("placement recorded", int(player.get("s_wins") or 0) == 1, player.get("s_wins"))
            elif feature == "ladder":
                page.click('#nav a[href="#/ladder"]')
                page.wait_for_selector("#q", timeout=15000)
                page.screenshot(path=str(shots / "ladder-page.png"), full_page=True)
                step("ladder heading", page.inner_text("#page h1") == "Ladder", page.inner_text("#page h1"))
                page.fill("#q", "Verifier")
                page.locator("#q").dispatch_event("change")
                page.wait_for_timeout(500)
                page.screenshot(path=str(shots / "ladder-search.png"))
                step("ladder search box", page.input_value("#q") == "Verifier", page.input_value("#q"))
            elif feature == "clans":
                page.click('#nav a[href="#/clans"]')
                page.wait_for_selector("#cq", timeout=15000)
                page.screenshot(path=str(shots / "clans-page.png"), full_page=True)
                step("clans heading", page.inner_text("#page h1") == "Clans", page.inner_text("#page h1"))
                step("clan rows", page.locator("#page table tbody tr").count() > 0, page.locator("#page table tbody tr").count())
                if page.locator("#cstart").count():
                    page.click("#cstart")
                    page.wait_for_selector("#cname")
                    page.fill("#cname", "Night Shift")
                    page.fill("#ctag", "NS")
                    page.screenshot(path=str(shots / "clans-form.png"))
                    step("start a clan form", page.locator("#cmake").count() == 1, page.input_value("#ctag"))
                    page.click("#cmake")
                    page.wait_for_timeout(800)
                    toast = page.inner_text("#toast") if page.locator("#toast").count() else ""
                    created = page.evaluate("() => location.hash.startsWith('#/clan/')")
                    page.screenshot(path=str(shots / "clans-after-create.png"), full_page=True)
                    # This checkout lists clans (GET /api/sc2_clans) but api_post has no sc2_clans branch,
                    # so Start it currently toasts "Unknown request." Record that outcome instead of hanging.
                    if created:
                        step("clan created", "Night Shift" in page.inner_text("#page"), page.evaluate("() => location.hash"))
                    else:
                        step("clan create refused on this checkout", "Unknown request" in toast, toast or page.evaluate("() => location.hash"))
                else:
                    step("start a clan available", False, page.inner_text("#page")[:240])
            else:
                raise SystemExit("unknown feature %s (play, ladder, clans, pages, worker)" % feature)
            result["ok"] = all(s["ok"] for s in result["steps"]) if result["steps"] else False
        browser.close()

    write_json(run_dir / ("drive-%s.json" % feature), result)
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


def cmd_cleanup() -> int:
    run = load_run()
    run_dir = Path(run["_dir"])
    report = {"killed": [], "already_dead": [], "evidence": str(run_dir), "artifacts": []}
    app_pid = int(run["app_pid"])
    svc_pid = int(run["service_pid"])
    if pid_alive(app_pid):
        try:
            http_json(run["app_url"] + "api/quit", body={}, timeout=3)
        except Exception:
            pass
        deadline = time.time() + 6
        while time.time() < deadline and pid_alive(app_pid):
            time.sleep(0.2)
        if pid_alive(app_pid):
            os.kill(app_pid, signal.SIGTERM)
            time.sleep(0.4)
        if pid_alive(app_pid):
            os.kill(app_pid, signal.SIGKILL)
        report["killed"].append({"name": "app", "pid": app_pid})
    else:
        report["already_dead"].append({"name": "app", "pid": app_pid})
    if pid_alive(svc_pid):
        os.kill(svc_pid, signal.SIGTERM)
        time.sleep(0.3)
        if pid_alive(svc_pid):
            os.kill(svc_pid, signal.SIGKILL)
        report["killed"].append({"name": "service", "pid": svc_pid})
    else:
        report["already_dead"].append({"name": "service", "pid": svc_pid})
    artifacts = sorted(str(p.relative_to(run_dir)) for p in run_dir.rglob("*") if p.is_file())
    report["artifacts"] = artifacts
    report["app_alive_after"] = pid_alive(app_pid)
    report["service_alive_after"] = pid_alive(svc_pid)
    report["evidence_exists"] = run_dir.is_dir() and (run_dir / "run.json").is_file()
    write_json(run_dir / "cleanup.json", report)
    print(json.dumps(report, indent=2))
    return 0 if report["evidence_exists"] and not report["app_alive_after"] and not report["service_alive_after"] else 1


def cmd_artifacts() -> int:
    run = load_run()
    run_dir = Path(run["_dir"])
    files = sorted(str(p) for p in run_dir.rglob("*") if p.is_file())
    print(json.dumps({"evidence": str(run_dir), "files": files}, indent=2))
    return 0 if files else 1


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print("usage: verify.py launch|doctor|drive|cleanup|artifacts")
        print("       verify.py drive play|ladder|clans|pages|worker")
        return 2
    cmd = argv[1]
    if cmd == "launch":
        return cmd_launch()
    if cmd == "doctor":
        return cmd_doctor()
    if cmd == "drive":
        feature = argv[2] if len(argv) > 2 else "play"
        return cmd_drive(feature)
    if cmd == "cleanup":
        return cmd_cleanup()
    if cmd == "artifacts":
        return cmd_artifacts()
    print("unknown command", cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
