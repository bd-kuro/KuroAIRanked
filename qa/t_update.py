"""The update a player is about to be offered (version.json and the zip in this checkout), installed by an older app the
way a player does it: the old app finds it, installs it and restarts by itself. Then the player, who joined the shared
ladder before it needed a license, must end up playing on it with the account they had.

  python t_update.py                                     from the code shipped as 2.0.1.4 (taken from git history)
  python t_update.py --installed <folder> [--python <exe>]   from a real installed copy (Windows: its own runtime)
"""
import functools, http.server, io, json, os, shutil, subprocess, sys, tempfile, threading, time, zipfile

import common
from common import App, Report, REPO, TEST_LICENSE_KEY, start_service

OLD = "18ff77e"            # the commit that shipped 2.0.1.4

def arg(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None

def main():
    R = Report("update")
    os.environ.pop("KL_LICENSE_KEY", None)
    want = json.load(open(os.path.join(REPO, "version.json"), encoding="utf-8"))["version"]
    tmp = tempfile.mkdtemp(prefix="klqa_update_")
    data = os.path.join(tmp, "data")
    start_service()

    # a player with an account and one ranked win on the shared ladder
    a = App("shared", data=data, env=dict(KL_LICENSE_KEY=TEST_LICENSE_KEY)).start()
    a.onboard("Mover")
    a.play_sc2(1)
    before = a.get("state")
    a.stop()
    os.remove(os.path.join(data, "license.json"))          # the old app never had one
    R.ok(before["player"]["wins"] == 1, "setup: the ranked win should count: %s" % before["player"]["wins"])

    root = arg("--installed")
    if not root:
        root = os.path.join(tmp, "installed")
        old = subprocess.check_output(["git", "-C", REPO, "show", OLD + ":update/KuroLadder_update.zip"])
        zipfile.ZipFile(io.BytesIO(old)).extractall(root)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=REPO))
    threading.Thread(target=web.serve_forever, daemon=True).start()

    common.APP = os.path.join(root, "app")
    if arg("--python"):
        common.sys.executable = arg("--python")
    env = dict(KL_ROOT="", KL_LICENSE_KEY="", PYTHONPATH=common.APP, KL_UPDATE_API="http://127.0.0.1:%d/version.json" % web.server_address[1])
    a = App("shared", data=data, env=env, args=["--desktop"]).start()
    try:
        was = a.get("ping")["version"]
        R.note("updating %s -> %s" % (was, want))
        R.ok(was != want, "the old copy already says %s" % want)
        u = a.post("update_check", {})
        R.ok(u.get("available") and u.get("latest") == want, "the old app should be offered %s: %s" % (want, u))
        got = a.post("update_apply", {})
        R.ok(got.get("version") == want, "update_apply: %s" % got)
        now = None
        for _ in range(240):                                # the app restarts on the same address, as the open window expects
            time.sleep(0.25)
            try:
                now = a.get("ping")["version"]
            except Exception:
                continue
            if now == want:
                break
        R.ok(now == want, "after the update the app should come back as %s on the same address, not %s" % (want, now))
        st = a.get("state")
        R.ok(st["shared"]["on"] and not st["license"]["ok"], "without a license the shared ladder should ask for one: %s" % st["license"])
        code, out, _ = a.raw("POST", "queue", dict(mode="ranked"))
        R.ok(code == 400 and "Ko-fi" in str(out), "a ranked search without a license should say why: %s %s" % (code, out))
        # the free ladder is one press away...
        st = a.post("mode", dict(online=False))
        R.ok(not st["shared"]["on"], "the private ladder should open without a license")

        # ...and with a license the old account goes on where it was
        lic = a.post("license_activate", dict(key=TEST_LICENSE_KEY))
        R.ok(lic["ok"], "activating the key: %s" % lic)
        st = a.post("mode", dict(online=True))
        for _ in range(60):
            st = a.get("state")
            if st["shared"].get("ok"):
                break
            time.sleep(0.5)
        R.ok(st["shared"].get("ok") and st["license"]["ok"], "the shared ladder should connect: %s" % st["shared"])
        R.ok(st["player"]["name"] == before["player"]["name"] and st["player"]["wins"] == 1, "the account should be the same: %s" % st["player"]["name"])
        a.play_sc2(1)
        st = a.get("state")
        R.ok(st["player"]["wins"] == 2 and not st["shared"].get("pending"), "a ranked win after the update should count: %s" % st["player"]["wins"])
    finally:
        log = a.app_log()
        a.stop()
        web.shutdown()
    R.ok("Traceback" not in log, "errors in the app's log: %s" % log[-600:])
    if not R.bad:
        shutil.rmtree(tmp, ignore_errors=True)
    return R.done()

if __name__ == "__main__":
    sys.exit(main())
