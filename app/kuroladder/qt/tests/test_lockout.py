"""The subscription page must have a way out: back to the free private ladder, or on with the key this PC already has.
Driven against a real engine and the local service (qa/common.App on the shared ladder with a lapsed license)."""
import json
import os

import pytest

from .test_play import app, button, has_text, settle, texts, until          # noqa: F401  (puts qa/ on the path)


def start(tmp_path, license):
    from common import App
    from kuroladder.qt import theme
    from kuroladder.qt.api import Api
    from kuroladder.qt.shell import MainWindow
    data = tmp_path / "data"
    data.mkdir()
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("KL_DATA", str(data))
        from kuroladder.license import fingerprint
        license = dict(license, fingerprint=fingerprint())
    (data / "license.json").write_text(json.dumps(license))
    a = App("shared", data=str(data), env=dict(KL_LICENSE_KEY="")).start()
    theme.load_fonts()
    app.setStyleSheet(theme.qss())
    w = MainWindow(Api("http://127.0.0.1:%d" % a.port), data_dir=None)
    w.resize(1400, 900)
    w.show()
    w.go("play")
    return a, w


@pytest.fixture
def opened(tmp_path):
    made = []

    def go(license):
        made.append(start(tmp_path, license))
        return made[-1]
    yield go
    for a, w in made:
        w.close()
        a.stop()


def test_a_lapsed_player_can_go_back_to_the_private_ladder(opened):
    a, w = opened(dict(key="KURO-NOPE-NOPE-NOPE-NOPE", ok=False, code="subscription_expired", paid_until=1))
    until(lambda: w.route == "lockout", what="lockout")
    settle(w)
    w.go("settings")
    until(lambda: w.route == "lockout", what="lockout again")
    settle(w)
    button(w.page, name="lockout_private").click()
    until(lambda: w.route == "play" and w.state and not w.state["shared"]["on"], what="private ladder")
    settle(w)
    assert json.load(open(os.path.join(a.data, "mode.json")))["online"] is False


def test_activate_without_typing_uses_the_key_this_pc_has(opened):
    a, w = opened(dict(key="KURO-TEST-TEST-TEST-TEST", ok=False, code="device_limit_reached", session="taken-over-by-another-pc"))
    until(lambda: w.route == "lockout", what="lockout")
    settle(w)
    assert has_text(w.page, "already on this PC")
    button(w.page, name="license_activate").click()
    until(lambda: w.route == "play", what="play")
    assert w.state is None or w.state["license"]["ok"]


def test_a_wrong_key_leaves_the_form_as_it_was(opened):
    a, w = opened(dict(ok=False))
    until(lambda: w.route == "lockout", what="lockout")
    settle(w)
    w.page.key.setText("KURO-TYPO-TYPO-TYPO-TYPO")
    button(w.page, name="license_activate").click()
    until(lambda: w.api.pending() == 0, what="answer")
    assert w.route == "lockout" and w.page.key.text() == "KURO-TYPO-TYPO-TYPO-TYPO"
