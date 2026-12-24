"""Shared helpers for the QA suite: start the app headless in any of its four modes, start the shared-ladder service locally. Nothing here touches the live service."""
import json, os, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.environ.get("QA_APP") or os.path.join(REPO, "app")          # QA_APP=/other/checkout/app runs the suite against another copy of the app
SERVICE_PORT = int(os.environ.get("QA_SERVICE_PORT", "8799"))
SERVICE = "http://127.0.0.1:%d" % SERVICE_PORT
DEAD = "http://127.0.0.1:9"          # nothing listens here: used so tests never reach the internet


TEST_LICENSE_KEY = "KURO-TEST-TEST-TEST-TEST"


def base_env(**extra):
    env = dict(os.environ, KL_NO_DISCORD="1", KL_NO_WORLD="1", KL_ONLINE_URL=SERVICE, KL_UPDATE_API=DEAD + "/version.json",
               PYTHONPATH=APP, KL_RUNNER=os.path.join(REPO, "qa", "fake_runner.py"), PYTHONDONTWRITEBYTECODE="1",
               KL_LICENSE_KEY=os.environ.get("KL_LICENSE_KEY") or TEST_LICENSE_KEY)
    env.update(extra)
    return env


def use_app_in_process(data=None):
    """For logic tests that import kuroladder directly."""
    data = data or tempfile.mkdtemp(prefix="klqa_")
    os.environ.update(KL_DATA=data, KL_NO_DISCORD="1", KL_NO_WORLD="1", KL_ONLINE_URL=SERVICE, KL_UPDATE_API=DEAD + "/version.json",
                      KL_LICENSE_KEY=os.environ.get("KL_LICENSE_KEY") or TEST_LICENSE_KEY)
    os.environ.setdefault("KL_ROOT", tempfile.mkdtemp(prefix="klqa_root_"))
    if APP not in sys.path:
        sys.path.insert(0, APP)
    return data


_HELPER_LIC = {}


def worker_license_headers():
    """License headers for a second test client talking straight to the local Worker."""
    if _HELPER_LIC.get("X-Kuro-Session"):
        return dict(_HELPER_LIC)
    start_service()
    body = json.dumps(dict(key="KURO-TEST-TEST-TEST-TWO", fingerprint="qahelperdevice0001")).encode()
    req = urllib.request.Request(SERVICE + "/license/activate", data=body, headers={"Content-Type": "application/json"})
    data = json.loads(urllib.request.urlopen(req, timeout=10).read().decode())
    _HELPER_LIC.update({"X-Kuro-License": data["key"], "X-Kuro-Device": data["fingerprint"], "X-Kuro-Session": data["session"]})
    return dict(_HELPER_LIC)


def service_up():
    try:
        urllib.request.urlopen(SERVICE + "/health", timeout=2).read()
        return True
    except Exception:
        return False


def start_service():
    """The shared-ladder Worker on a fake database. Returns the process (None if one is already running)."""
    if service_up():
        return None
    p = subprocess.Popen(["node", "--no-warnings", os.path.join(REPO, "server", "test", "serve.mjs"), str(SERVICE_PORT)],
                         cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(240):
        if service_up():
            return p
        time.sleep(0.5)
    p.kill()
    raise RuntimeError("local service did not start")


class App:
    """One running copy of the app. mode: owner | friend | shared | unregistered"""

    def __init__(self, mode="owner", data=None, root=None, env=None, args=()):
        self.args = list(args)
        self.mode = mode
        self.tmp = tempfile.mkdtemp(prefix="klqa_%s_" % mode)
        self.data = data or os.path.join(self.tmp, "data")
        self.root = root or os.path.join(self.tmp, "root")
        os.makedirs(self.data, exist_ok=True)
        os.makedirs(self.root, exist_ok=True)
        self.extra_env = env or {}
        if mode == "owner":
            with open(os.path.join(self.root, "dev.json"), "w") as f:
                json.dump({"admin_key": "qa-local-key-not-a-real-one-0123456789"}, f)
        if mode in ("shared", "unregistered"):
            with open(os.path.join(self.data, "mode.json"), "w") as f:
                json.dump({"online": True}, f)
        self.proc, self.port = None, None

    def play_sc2(self, n=1, mode="ranked", outcome="win"):
        """Queue, start and finish SC2 games through the app's own routes (the fake runner stands in for the game)."""
        ids = []
        for _ in range(n):
            self.post("queue", dict(mode=mode))
            self.post("launch", {})
            for _ in range(100):
                c = self.get("current")["current"]
                if c and c["phase"] in ("review", "done"):
                    break
                time.sleep(0.1)
            ids.append((c or {}).get("result_id"))
            self.post("dismiss", {})
        return ids

    def start(self):
        start_service()
        env = base_env(**dict(dict(KL_DATA=self.data, KL_ROOT=self.root), **self.extra_env))
        try:
            os.remove(os.path.join(self.data, "app.port"))
        except OSError:
            pass
        self.log = open(os.path.join(self.tmp, "out.log"), "ab")
        self.proc = subprocess.Popen([sys.executable, "-m", "kuroladder", "--no-window"] + self.args, env=env, cwd=APP, stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(240):
            time.sleep(0.25)
            try:
                self.port = int(open(os.path.join(self.data, "app.port")).read().strip())
                urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % self.port, timeout=2)
                break
            except Exception:
                self.port = None
        if not self.port:
            raise RuntimeError("app did not start: " + open(os.path.join(self.tmp, "out.log"), errors="replace").read()[-800:])
        self.base = "http://127.0.0.1:%d/" % self.port
        return self

    def stop(self):
        if self.proc:
            try:
                self.post("quit", {})
            except Exception:
                pass
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
            self.proc = None

    def raw(self, method, ep, body=None, timeout=30, raw_body=None):
        """-> (status, parsed json or text, seconds)"""
        t = time.time()
        data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + "api/" + ep, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                code, txt = r.status, r.read()
        except urllib.error.HTTPError as e:
            code, txt = e.code, e.read()
        try:
            out = json.loads(txt.decode("utf-8"))
        except Exception:
            out = txt[:400]
        return code, out, time.time() - t

    def get(self, ep):
        code, out, _ = self.raw("GET", ep)
        if code != 200:
            raise RuntimeError("GET %s -> %s %s" % (ep, code, str(out)[:300]))
        return out

    def post(self, ep, body):
        code, out, _ = self.raw("POST", ep, body)
        if code != 200:
            raise RuntimeError("POST %s -> %s %s" % (ep, code, str(out)[:300]))
        return out

    def app_log(self):
        try:
            return open(os.path.join(self.data, "logs", "app.log"), errors="replace").read()
        except OSError:
            return ""

    def onboard(self, name="Tester", league="gold", race="zerg", region="NA"):
        if self.mode == "shared":                          # names are unique on the (possibly long-running) local service
            name = name[:10] + "%05d" % __import__("random").randrange(100000)
        self.name = name
        return self.post("onboard", dict(name=name, league=league, race=race, region=region))


class Report:
    """Collects findings; prints them and sets the exit code."""

    def __init__(self, name):
        self.name, self.bad, self.notes, self.checks = name, [], [], 0

    def ok(self, cond, msg):
        self.checks += 1
        if not cond:
            msg = __import__("re").sub(r"(.)\1{30,}", lambda m: m.group(1) * 5 + "...", str(msg))[:400]
            self.bad.append(msg)
            print("  FAIL:", msg, flush=True)
        return bool(cond)

    def note(self, msg):
        self.notes.append(msg)
        print("  note:", msg, flush=True)

    def done(self):
        print("%s: %d checks, %d failed" % (self.name, self.checks, len(self.bad)), flush=True)
        for b in self.bad:
            print("  -", b)
        return 1 if self.bad else 0
