"""Real-runtime pack loader and open-core startup contracts.

These tests write actual pack folders, import real entrypoints, start the local
engine, and talk to its HTTP API. They do not stub the loader.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
APP = os.path.join(ROOT, "app")
if APP not in sys.path:
    sys.path.insert(0, APP)

from kuroladder import packs  # noqa: E402


PACK_BOT = '''
class PackBot:
    def __init__(self, mmr, profile):
        self.mmr = int(mmr)
        self.profile = dict(profile or {})
        self.kind = "pack-bot"

def create_bot(mmr, profile=None):
    return PackBot(mmr, profile)
'''


def write_pack(root, folder, manifest, bot_src=PACK_BOT, bot_name="bot.py"):
    path = os.path.join(root, folder)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, "manifest.json"), "w", encoding="utf-8") as f:
        if isinstance(manifest, str):
            f.write(manifest)
        else:
            json.dump(manifest, f)
    if bot_src is not None:
        with open(os.path.join(path, bot_name), "w", encoding="utf-8") as f:
            f.write(bot_src)
    return path


def valid_manifest(**overrides):
    data = dict(
        schema=1,
        id="supporter-pro",
        name="Supporter early-access bots",
        version="1.0.0",
        bots=[dict(id="early-gm", name="Early GM", entrypoint="bot.py:create_bot",
                   races=["terran", "zerg", "protoss"])],
        tiers=[dict(id="early-gm-tier", name="Early-access GM", bot_id="early-gm",
                    mmr_min=5000, mmr_max=6500)],
        matchups=[dict(id="tvz-pressure", name="TvZ pressure", human_race="terran",
                       bot_race="zerg", bot_id="early-gm")],
    )
    data.update(overrides)
    return data


@pytest.fixture(autouse=True)
def _reset_registry():
    packs.reset()
    yield
    packs.reset()


def test_missing_packs_dir_is_noop():
    missing = os.path.join(tempfile.mkdtemp(prefix="klpacks_"), "does-not-exist")
    registry = packs.load_registry(path=missing, strict=True)
    assert registry["packs"] == []
    assert registry["errors"] == []
    assert "kurobot" in registry["bots"]
    assert registry["bots"]["kurobot"]["core"] is True
    assert "diamond" in registry["tiers"]
    assert registry["matchups"] == {}


def test_empty_packs_dir_is_noop():
    empty = tempfile.mkdtemp(prefix="klpacks_empty_")
    with open(os.path.join(empty, "README.md"), "w", encoding="utf-8") as f:
        f.write("loose files are ignored\n")
    registry = packs.load_registry(path=empty, strict=True)
    assert registry["packs"] == []
    assert list(registry["bots"]) == ["kurobot"]
    assert "grandmaster" in registry["tiers"]


def test_valid_pack_registers_bot_tier_and_matchup():
    root = tempfile.mkdtemp(prefix="klpacks_ok_")
    write_pack(root, "supporter-pro", valid_manifest())
    registry = packs.load_registry(path=root, strict=True)
    assert [p["id"] for p in registry["packs"]] == ["supporter-pro"]
    assert "early-gm" in registry["bots"]
    assert registry["bots"]["early-gm"]["pack"] == "supporter-pro"
    assert "early-gm-tier" in registry["tiers"]
    assert registry["tiers"]["early-gm-tier"]["bot_id"] == "early-gm"
    assert "tvz-pressure" in registry["matchups"]
    bot = packs.create_bot("early-gm", 6100, {"name": "Probe"}, registry=registry)
    assert bot.kind == "pack-bot"
    assert bot.mmr == 6100
    assert bot.profile["name"] == "Probe"
    core = packs.create_bot("kurobot", 3200, {"name": "Core"}, registry=registry)
    assert core.__class__.__name__ == "KuroBot"
    view = packs.public_view(registry)
    assert view["core_bot"] == "kurobot"
    assert any(b["id"] == "early-gm" and b["core"] is False for b in view["bots"])
    match_bot = packs.create_match_bot(dict(engine="early-gm", mmr=5800, name="Early GM",
                                            profile={"style": "timing"}), registry=registry)
    assert match_bot.kind == "pack-bot"
    assert match_bot.mmr == 5800


def test_malformed_manifest_json_is_rejected():
    root = tempfile.mkdtemp(prefix="klpacks_badjson_")
    path = write_pack(root, "broken", "{not json", bot_src=None)
    with pytest.raises(packs.PackError, match="not valid JSON"):
        packs.load_pack(path)
    registry = packs.load_registry(path=root, strict=False)
    assert registry["packs"] == []
    assert registry["errors"]
    assert "kurobot" in registry["bots"]
    with pytest.raises(packs.PackError):
        packs.load_registry(path=root, strict=True)


def test_wrong_schema_and_types_are_rejected():
    root = tempfile.mkdtemp(prefix="klpacks_schema_")
    path = write_pack(root, "bad-schema", valid_manifest(schema=2))
    with pytest.raises(packs.PackError, match="schema must be 1"):
        packs.load_pack(path)
    path = write_pack(root, "bad-id", valid_manifest(id="Not A Slug"))
    with pytest.raises(packs.PackError, match="lowercase id"):
        packs.load_pack(path)
    path = write_pack(root, "bad-bots-type", valid_manifest(bots={"id": "x"}))
    with pytest.raises(packs.PackError, match="bots must be a list"):
        packs.load_pack(path)
    path = write_pack(root, "bad-race", valid_manifest(
        bots=[dict(id="early-gm", name="Early GM", entrypoint="bot.py:create_bot", races=["protoss", "orca"])]
    ))
    with pytest.raises(packs.PackError, match="races entries"):
        packs.load_pack(path)


def test_missing_entrypoint_is_rejected():
    root = tempfile.mkdtemp(prefix="klpacks_noentry_")
    path = write_pack(root, "missing-file", valid_manifest(), bot_src=None)
    with pytest.raises(packs.PackError, match="entrypoint file is missing"):
        packs.load_pack(path)
    path = write_pack(root, "missing-callable", valid_manifest(
        bots=[dict(id="early-gm", name="Early GM", entrypoint="bot.py:no_such_factory")]
    ))
    with pytest.raises(packs.PackError, match="missing callable"):
        packs.load_pack(path)
    path = write_pack(root, "bad-entrypoint", valid_manifest(
        bots=[dict(id="early-gm", name="Early GM", entrypoint="bot.py")]
    ))
    with pytest.raises(packs.PackError, match="entrypoint must look like"):
        packs.load_pack(path)


def test_duplicate_ids_are_rejected():
    root = tempfile.mkdtemp(prefix="klpacks_dup_")
    write_pack(root, "pack-a", valid_manifest())
    write_pack(root, "pack-b", valid_manifest(id="supporter-pro-b"))
    with pytest.raises(packs.PackError, match="duplicate bot id"):
        packs.load_registry(path=root, strict=True)

    root = tempfile.mkdtemp(prefix="klpacks_dupcore_")
    write_pack(root, "steal-core", valid_manifest(
        id="steal-core",
        bots=[dict(id="kurobot", name="Fake core", entrypoint="bot.py:create_bot")],
        tiers=[],
        matchups=[],
    ))
    with pytest.raises(packs.PackError, match="duplicate bot id kurobot"):
        packs.load_registry(path=root, strict=True)

    root = tempfile.mkdtemp(prefix="klpacks_duptier_")
    write_pack(root, "tier-a", valid_manifest())
    write_pack(root, "tier-b", valid_manifest(
        id="other-pack",
        bots=[dict(id="other-bot", name="Other", entrypoint="bot.py:create_bot")],
        tiers=[dict(id="early-gm-tier", name="Clone", bot_id="other-bot")],
        matchups=[],
    ))
    with pytest.raises(packs.PackError, match="duplicate tier id"):
        packs.load_registry(path=root, strict=True)

    path = write_pack(tempfile.mkdtemp(prefix="klpacks_dupin_"), "same", valid_manifest(
        bots=[
            dict(id="early-gm", name="A", entrypoint="bot.py:create_bot"),
            dict(id="early-gm", name="B", entrypoint="bot.py:create_bot"),
        ]
    ))
    with pytest.raises(packs.PackError, match="duplicate bot id early-gm"):
        packs.load_pack(path)


def test_unknown_bot_reference_and_path_escape_are_rejected():
    root = tempfile.mkdtemp(prefix="klpacks_ref_")
    path = write_pack(root, "bad-ref", valid_manifest(
        tiers=[dict(id="ghost-tier", name="Ghost", bot_id="no-such-bot")],
        matchups=[],
    ))
    with pytest.raises(packs.PackError, match="unknown bot_id"):
        packs.load_registry(path=root, strict=True)
    path = write_pack(root, "escape", valid_manifest(
        bots=[dict(id="early-gm", name="Early GM", entrypoint="../bot.py:create_bot")],
        tiers=[],
        matchups=[],
    ))
    with pytest.raises(packs.PackError, match="entrypoint"):
        packs.load_pack(path)


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _api(base, name, body=None, timeout=30):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(base + "/api/" + name, data=data,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        payload = json.loads(e.read().decode("utf-8") or "{}")
        return e.code, payload


def _start_engine(data, root, packs_path, extra_env=None):
    env = dict(os.environ)
    env.update(
        PYTHONPATH=APP,
        KL_DATA=data,
        KL_ROOT=root,
        KL_PACKS=packs_path,
        KL_NO_DISCORD="1",
        KL_NO_WORLD="1",
        KL_UPDATE_API="http://127.0.0.1:9/version.json",
        KL_ONLINE_URL="http://127.0.0.1:9",
        PYTHONDONTWRITEBYTECODE="1",
    )
    env.pop("KL_LICENSE_KEY", None)
    if extra_env:
        env.update(extra_env)
    log_path = os.path.join(data, "engine.log")
    log = open(log_path, "wb")
    proc = subprocess.Popen([sys.executable, "-m", "kuroladder", "--no-window"],
                            cwd=APP, env=env, stdout=log, stderr=subprocess.STDOUT)
    port_file = os.path.join(data, "app.port")
    deadline = time.time() + 60
    port = None
    while time.time() < deadline:
        if proc.poll() is not None:
            log.close()
            raise AssertionError("engine exited during startup: " + open(log_path, errors="replace").read()[-1200:])
        try:
            port = int(open(port_file, encoding="utf-8").read().strip())
            status, ping = _api("http://127.0.0.1:%d" % port, "ping", timeout=2)
            if status == 200 and ping.get("ok"):
                return proc, port, log
        except Exception:
            time.sleep(0.2)
    proc.kill()
    log.close()
    raise AssertionError("engine did not start: " + open(log_path, errors="replace").read()[-1200:])


def _stop_engine(proc, port, log):
    try:
        _api("http://127.0.0.1:%d" % port, "quit", {}, timeout=5)
    except Exception:
        pass
    try:
        proc.wait(timeout=8)
    except Exception:
        proc.kill()
        proc.wait(timeout=5)
    log.close()


def test_open_core_startup_missing_packs_keeps_ladder_and_base_bot():
    tmp = tempfile.mkdtemp(prefix="klcore_")
    data = os.path.join(tmp, "data")
    root = os.path.join(tmp, "root")
    os.makedirs(data)
    os.makedirs(root)
    missing = os.path.join(tmp, "no-packs-here")
    proc, port, log = _start_engine(data, root, missing)
    base = "http://127.0.0.1:%d" % port
    try:
        status, state = _api(base, "state")
        assert status == 200, state
        assert state["player"]
        assert state["ladder_size"] >= 1000
        assert state["shared"]["on"] is False
        packs_view = state["packs"]
        assert packs_view["packs"] == []
        assert packs_view["errors"] == []
        assert any(b["id"] == "kurobot" and b["core"] for b in packs_view["bots"])
        status, ladder = _api(base, "ladder")
        assert status == 200
        assert isinstance(ladder.get("rows"), list)
        assert ladder.get("size", 0) >= 1000 or state["ladder_size"] >= 1000
        status, listed = _api(base, "packs")
        assert status == 200
        assert listed["core_bot"] == "kurobot"
        status, onboard = _api(base, "onboard", dict(name="OpenCore", league="gold", race="terran", region="NA"))
        assert status == 200, onboard
        status, queued = _api(base, "queue", dict(mode="ranked", race="terran"))
        assert status == 200, queued
        assert queued["current"]["phase"] == "found"
        assert queued["current"].get("engine", "kurobot") == "kurobot"
    finally:
        _stop_engine(proc, port, log)


def test_engine_loads_valid_pack_from_temp_dir():
    tmp = tempfile.mkdtemp(prefix="klpackrun_")
    data = os.path.join(tmp, "data")
    root = os.path.join(tmp, "root")
    pack_root = os.path.join(tmp, "packs")
    os.makedirs(data)
    os.makedirs(root)
    os.makedirs(pack_root)
    write_pack(pack_root, "supporter-pro", valid_manifest())
    proc, port, log = _start_engine(data, root, pack_root)
    base = "http://127.0.0.1:%d" % port
    try:
        status, view = _api(base, "packs")
        assert status == 200, view
        assert [p["id"] for p in view["packs"]] == ["supporter-pro"]
        assert any(b["id"] == "early-gm" for b in view["bots"])
        assert any(t["id"] == "early-gm-tier" for t in view["tiers"])
        assert any(m["id"] == "tvz-pressure" for m in view["matchups"])
        assert view["errors"] == []
        status, state = _api(base, "state")
        assert status == 200
        assert state["ladder_size"] >= 1000
        status, onboard = _api(base, "onboard", dict(name="PackUser", league="gold", race="zerg", region="EU"))
        assert status == 200, onboard
        status, queued = _api(base, "queue", dict(mode="unranked", race="zerg",
                                                 opts=dict(engine="early-gm", mmr=6000)))
        assert status == 200, queued
        assert queued["current"]["engine"] == "early-gm"
        status, cancelled = _api(base, "cancel", {})
        assert status == 200, cancelled
        status, refused = _api(base, "queue", dict(mode="unranked", race="zerg",
                                                  opts=dict(engine="no-such-bot")))
        assert status == 400
        assert "Unknown bot pack engine" in (refused.get("error") or "")
    finally:
        _stop_engine(proc, port, log)


def test_engine_records_invalid_pack_and_keeps_core():
    tmp = tempfile.mkdtemp(prefix="klpackbad_")
    data = os.path.join(tmp, "data")
    root = os.path.join(tmp, "root")
    pack_root = os.path.join(tmp, "packs")
    os.makedirs(data)
    os.makedirs(root)
    os.makedirs(pack_root)
    write_pack(pack_root, "broken", "{bad", bot_src=None)
    proc, port, log = _start_engine(data, root, pack_root)
    base = "http://127.0.0.1:%d" % port
    try:
        status, view = _api(base, "packs")
        assert status == 200, view
        assert view["packs"] == []
        assert view["errors"]
        assert "not valid JSON" in view["errors"][0]["error"]
        assert any(b["id"] == "kurobot" for b in view["bots"])
        status, state = _api(base, "state")
        assert status == 200
        assert state["ladder_size"] >= 1000
    finally:
        _stop_engine(proc, port, log)
