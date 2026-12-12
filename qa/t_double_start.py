"""The app is opened twice in a row while the first copy is still starting (after 40 days away it takes a while to
work out what the ladder did, and it has no window yet). There must be one copy on the save, not two."""
import os, subprocess, sys, time
from common import App, Report, base_env, start_service, APP

R = Report("double start")
start_service()
a = App("friend").start(); a.onboard(); a.play_sc2(1); a.stop()
code = ("import time, os\nfrom kuroladder.game import Ladder\nL = Ladder()\nL.store.set('sim_time', time.time() - 40 * 86400)\nL.sim.save()\nos._exit(0)")
subprocess.run([sys.executable, "-c", code], env=base_env(KL_DATA=a.data, KL_ROOT=a.root), cwd=APP, check=True)
port_file = os.path.join(a.data, "app.port")
if os.path.exists(port_file):
    os.remove(port_file)
env = base_env(KL_DATA=a.data, KL_ROOT=a.root)
go = lambda: subprocess.Popen([sys.executable, "-m", "kuroladder", "--no-window"], env=env, cwd=APP, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
p1 = go(); time.sleep(1.5); p2 = go(); time.sleep(0.3); p3 = go()
t = time.time()
while time.time() - t < 150 and (p2.poll() is None or p3.poll() is None or not os.path.exists(port_file)):
    time.sleep(0.5)
time.sleep(2)
alive = [p.poll() is None for p in (p1, p2, p3)]
R.ok(alive.count(True) == 1, "%d copies of the app are running on one save after opening it three times" % alive.count(True))
R.ok(all(p.returncode == 0 for p in (p1, p2, p3) if p.poll() is not None), "the extra copies should end quietly")
log = open(os.path.join(a.data, "logs", "app.log")).read()
R.ok(log.count("listening on") == 2, "the ladder was started %d times (once before, once now expected)" % log.count("listening on"))
R.ok(not os.path.exists(os.path.join(a.data, "app.starting")), "the 'starting' marker should be gone once the app is up")
# a marker left behind by a copy that died while starting must not hold anything up
for p in (p1, p2, p3):
    if p.poll() is None:
        a.proc, a.port = p, int(open(port_file).read()); a.base = "http://127.0.0.1:%d/" % a.port
        a.stop()
dead = subprocess.Popen([sys.executable, "-c", "pass"]); dead.wait()
open(os.path.join(a.data, "app.starting"), "w").write("%d %f" % (dead.pid, time.time()))
t = time.time(); a.start(); dt = time.time() - t
R.ok(dt < 30, "a stale 'starting' marker held the next start up for %.0fs" % dt)
R.ok(a.get("state")["player"]["onboarded"], "the app should come up as usual after a stale marker")
a.stop()
sys.exit(R.done())
