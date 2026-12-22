"""Settings (old pageSettings): the version and update check, the shared ladder switch, you (name, race, server), the
map pool, how games open (display mode, window size, gamma, the toggles), the desktop shortcut, the Discord channel,
the StarCraft II folder, the 45-second test game and the folders.

The old 'Open the app window with' browser choice is gone: the app is a native window now, it uses no browser."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QSlider

from ... import brand
from .. import widgets as W
from ..flow import queue, update_banner
from ..shell import Page
from ..theme import C
from . import page

RACES = ("terran", "zerg", "protoss", "random")
DISPLAY = [("fullscreen", "Fullscreen (true fullscreen)"), ("borderless", "Windowed fullscreen (borderless)"), ("windowed", "Windowed")]
SIZES = ["1280x720", "1600x900", "1920x1080", "2560x1440"]
SMALL_BOX = (f"QCheckBox {{ spacing: 8px; font-size: 13px; }} QCheckBox::indicator {{ width: 14px; height: 14px; background: {C['night']};"
             f" border: 1px solid {C['line2']}; }} QCheckBox::indicator:checked {{ background: {C['red']}; border-color: {C['red2']}; }}"
             f" QCheckBox::indicator:disabled {{ background: {C['line']}; }}")
SLIDER = (f"QSlider::groove:horizontal {{ height: 6px; background: {C['line2']}; }}"
          f" QSlider::sub-page:horizontal {{ background: {C['red']}; }}"
          f" QSlider::handle:horizontal {{ background: {C['red2']}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}")


def small(text, **kw):
    return W.label(text, muted=True, small=True, **kw)


@page("settings")
class SettingsPage(Page):
    def alive(self):
        """refresh_state's callback is not tied to the page: skip it when the person already moved on."""
        import shiboken6
        return shiboken6.isValid(self) and self.win.page is self

    def load(self):
        if not self.win.state:
            self.busy()
        self.win.refresh_state(then=lambda: self.alive() and self._maps())

    def _maps(self):
        if self.win.maps:
            self.render()
            return

        def got(d):
            self.win.maps = d.get("maps") or []
            self.render()
        self.fetch("maps", ok=got)

    def render(self):
        win, st = self.win, self.win.state or {}
        s, p, sc2, sh = st.get("settings") or {}, st.get("player") or {}, st.get("sc2") or {}, st.get("shared") or {}
        maps = win.maps or []
        u = win.update_info or {}
        self.clear()
        self.add(W.h1("Settings"))
        lic = st.get("license") or {}
        licp = W.Panel(kind="violet")
        lcol = W.vbox(spacing=8)
        if lic.get("ok"):
            until = lic.get("paid_until")
            lcol.addWidget(W.h2("Shared ladder subscription active"))
            lcol.addWidget(small("This PC holds the active license for the shared ladder." + ((" Paid until " + W.strftime(until, "%b %-d, %Y") + ".") if until else "")))
        else:
            lcol.addWidget(W.h2("Shared ladder subscription"))
            lcol.addWidget(small(lic.get("lockout_reason") or lic.get("message") or "The private ladder is free. Enter a license key to use the shared ladder, or claim it with your Ko-fi email and transaction ID."))
        kofi = W.Button("Ko-fi", lambda: __import__("webbrowser").open(lic.get("kofi") or "https://ko-fi.com/xkuroge"))
        manage = W.Button("Enter license", lambda: self.go("lockout"), kind="" if lic.get("ok") else "red")
        lcol.addLayout(W.hbox(kofi, manage, None, spacing=8))
        licp.add(lcol)
        self.add(licp)
        state_t = "" if u.get("available") else "You have the newest version." if u.get("latest") else "Could not check for updates (offline?)."
        chk = W.link_button("Check for updates", self._check)
        chk.setObjectName("chk")
        self.add(W.hbox(W.label(f"{brand.NAME} {u.get('current') or st.get('version')}. {state_t}", muted=True, wrap=False), chk, None, spacing=6))
        ub = update_banner(win)
        if ub:
            self.add(ub)

        # ---- the shared ladder
        shp = W.Panel(kind="violet")
        col = W.vbox(spacing=8)
        if sh.get("on"):
            col.addWidget(W.h2("You are on the shared ladder"))
            hum = sh.get("humans") or 0
            t = "Bots, standings and friends come from the online ladder"
            if sh.get("code"):
                t += (f'. Your friend code is <b style="color:{C["violet2"]};letter-spacing:2px">{W.esc(sh["code"])}</b>')
            t += f". {hum} real player{'' if hum == 1 else 's'} so far. Your private ladder is saved separately and waits for you."
            col.addWidget(W.label(t, muted=True, small=True, rich=True))
        else:
            col.addWidget(W.h2("Shared ladder (play on one ladder with friends)"))
            col.addWidget(small("Everyone who turns this on plays the same 1,500 bots on one ladder, sees the same standings, and can add each "
                                "other with friend codes to see rank, live games and profiles. Needs internet. Your private ladder keeps its own "
                                "save, so you can switch back any time."))
        ms = W.Button("Switch to my private ladder" if sh.get("on") else "Switch to the shared ladder", self._switch,
                      kind="" if sh.get("on") else "red")
        ms.setObjectName("modeswitch")
        self.modeswitch = ms
        shp.add(W.hbox((col, 1), ms, spacing=18))
        self.add(shp)

        # ---- you + games
        g1 = W.Columns((1, 1), breakpoint=1000)
        you = W.Panel("You")
        self.name = W.line_edit("", p.get("name"), max_len=16)
        if sh.get("on"):
            self.name.setEnabled(False)
            self.name.setToolTip("Names are fixed on the shared ladder")
        self.name.setMaximumWidth(260)
        self.race = W.combo([(r, W.cap(r)) for r in RACES], p.get("race"))
        self.region = W.combo([(k, f"{n} ({k})") for k, n in W.RNAME.items()], p.get("region") or "NA")
        for t, w in (("Name shown in games", self.name), ("Race you play as", self.race), ("Your server", self.region)):
            you.add(W.field(t, W.wrap(W.hbox(w, None))))
        save = W.Button("Save", self._save, kind="red")
        save.setObjectName("save")
        you.add(W.hbox(save, None))
        mp = W.h2("Map pool")
        mp.setContentsMargins(0, 16, 0, 0)
        you.add(mp)
        you.add(small(f"{sum(1 for m in maps if m.get('on'))} of {len(maps)} maps on. Untick the ones you never want. Drop more .SC2Map "
                      "files into the app's maps folder to add them."))
        self.map_boxes = []
        boxes = []
        for m in maps:
            b = QCheckBox(m.get("name") or m.get("key"))
            b.setStyleSheet(SMALL_BOX)
            b.setChecked(bool(m.get("on")))
            b.setEnabled(not m.get("bad"))
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumWidth(150)
            b.key = m.get("key")
            b.toggled.connect(lambda *_: self._maps_changed())
            self.map_boxes.append(b)
            if m.get("bad"):
                holder = W.wrap(W.hbox(b, W.label("(would not load)", color="loss", small=True, wrap=False), spacing=4))
                boxes.append(holder)
            else:
                boxes.append(b)
        pool = W.flow(boxes, spacing=10)
        pool.setObjectName("mappool")
        you.add(pool)
        you.body.addStretch(1)
        g1.cols[0].addWidget(you)

        games = W.Panel("Games")
        self.dmode = W.combo(DISPLAY, s.get("display_mode"), self._dmode)
        games.add(W.field("Play matches in", W.wrap(W.hbox(self.dmode, None))))
        self.wsize = W.combo([(k, k.replace("x", " x ")) for k in SIZES], s.get("window_size"), self._wsize)
        self.wsizebox = W.field("Window size", W.wrap(W.hbox(self.wsize, None)))
        self.wsizebox.setVisible(s.get("display_mode") == "windowed")
        games.add(self.wsizebox)
        g0 = s.get("gamma") if (s.get("gamma") or 0) > 0 else (sc2.get("gamma") or 1)
        self.gamma = QSlider(Qt.Horizontal)
        self.gamma.setRange(10, 56)           # 0.5 to 2.8 in steps of 0.05
        self.gamma.setValue(round(float(g0) * 20))
        self.gamma.setStyleSheet(SLIDER)
        self.gamma.setCursor(Qt.PointingHandCursor)
        self.gamma.valueChanged.connect(lambda *_: self._gnote())
        self.gval = W.label("", bold=True, small=True, color="mute")
        games.add(self.gval)
        games.add(self.gamma)
        gs = W.Button("Save gamma", self._gsave)
        gs.setObjectName("gsave")
        gr = W.Button("Use my StarCraft II gamma" + (f" ({sc2['gamma']})" if sc2.get("gamma") else ""), self._greset)
        gr.setObjectName("greset")
        games.add(W.wrap(W.hbox(gs, gr, None, spacing=6)))
        self.gnote = small("")
        games.add(self.gnote)
        self.toggles = {}
        for k, title, text in (("mute_bot", "Mute the opponent's hidden game window", "The bot runs in a second, small StarCraft II window behind yours."),
                               ("confine_cursor", "Keep the mouse inside the game", "Fullscreen and windowed fullscreen only. The mouse is held in your game "
                                "while it has focus, and let go the moment you alt-tab out."),
                               ("search_feel", "Short search before a match", "A few seconds of searching, like a real queue."),
                               ("discord", f"Show {brand.NAME} on Discord", "Rich Presence: your league and who you are playing.")):
            tg = W.Toggle(title, text, s.get(k), lambda v, k=k: self._toggle(k, v))
            tg.setObjectName("tg_" + k)
            self.toggles[k] = tg
            games.add(tg)
        games.body.addStretch(1)
        g1.cols[1].addWidget(games)
        self.add(g1)
        self._s, self._sc2 = s, sc2
        self._gnote()

        # ---- app window + discord channel
        g2 = W.Columns((1, 1), breakpoint=1000)
        aw = W.Panel("App window")
        sc = W.Button(f"Put a {brand.NAME} shortcut on the desktop", self._shortcut)
        sc.setObjectName("shortcut")
        aw.add(W.hbox(sc, None))
        aw.add(small(f"The shortcut has the {brand.NAME} icon. Pin that shortcut (right-click it, Pin to taskbar or Pin to Start) instead of "
                     "pinning the open window."))
        aw.body.addStretch(1)
        g2.cols[0].addWidget(aw)
        dc = W.Panel("Discord channel")
        self.webhook = W.line_edit("https://discord.com/api/webhooks/...", s.get("discord_webhook") or "")
        dc.add(W.field("Webhook link for the channel your results should post to", self.webhook))
        dc.add(small("On the shared ladder your friends' ranked results post here too, with a short summary of each game."))
        self.sharer = QCheckBox("Post my results in my friends' channels as well")
        self.sharer.setStyleSheet(SMALL_BOX)
        self.sharer.setCursor(Qt.PointingHandCursor)
        self.sharer.setChecked(s.get("share_results") is not False)
        self.sharer.toggled.connect(lambda v: self.post("settings", dict(share_results=bool(v)), ok=self._took))
        dc.add(self.sharer)
        dc.add(small("In Discord: channel settings, Integrations, Webhooks, New Webhook, Copy Webhook URL. Every ranked and tournament result "
                     "posts one line there. Friends who paste the same link post to the same channel. Leave it empty to stay fully offline."))
        sh_ = W.Button("Save link", self._savehook)
        sh_.setObjectName("savehook")
        th = W.Button("Send a test message", self._testhook)
        th.setObjectName("testhook")
        dc.add(W.hbox(sh_, th, None))
        g2.cols[1].addWidget(dc)
        self.add(g2)

        # ---- StarCraft II
        sp = W.Panel("StarCraft II")
        sp.add(W.label("Found at " + (sc2.get("path") or "") if sc2.get("found") else
                       "Not found. Type the folder StarCraft II is installed in (the one that contains the Versions folder).",
                       muted=bool(sc2.get("found")), color=None if sc2.get("found") else "loss"))
        self.sc2path = W.line_edit("C:\\Program Files (x86)\\StarCraft II", s.get("sc2_path") or "")
        spb = W.Button("Save folder", self._savepath)
        spb.setObjectName("savepath")
        sp.add(W.hbox((self.sc2path, 1), spb))
        sp.add(small(f"Display: {sc2.get('display') or 'unknown'}. Hotkey profile: {sc2.get('hotkeys') or 'default'}. Maps in the app: "
                     f"{sc2.get('maps', 0)}. Your StarCraft II settings and hotkeys are only read, never changed, apart from putting the "
                     "display lines back after each game and a gamma value if you save one for fullscreen."))
        tgm = W.Button("Run a 45-second test game", lambda: queue(win, "test", {}), kind="red")
        tgm.setObjectName("testgame")
        sp.add(W.hbox(tgm, (small("Checks that both game windows start, yours opens in the display mode and gamma you picked, and your hotkeys "
                                  "and sound are right. Nothing is recorded."), 1), spacing=14, margins=(0, 8, 0, 0)))
        fb = []
        for which, t in (("replays", "Replays folder"), ("logs", "Logs folder"), ("data", "Save data folder")):
            b = W.Button(t, lambda w=which: self.post("open_folder", dict(which=w)))
            b.setObjectName("open_" + which)
            fb.append(b)
        sp.add(W.hbox(*fb, None, margins=(0, 8, 0, 0)))
        self.add(sp)
        self.finish()

    # -------------------------------------------------- controls
    def _took(self, state=None):
        if isinstance(state, dict) and state.get("player"):
            self.win.state = state

    def _check(self):
        def ok(u):
            self.win.update_info = u
            self.toast("Update found." if u and u.get("available") else "You have the newest version." if u and u.get("latest") else "Could not reach GitHub.")
            self.render()

        def fail(_e):
            u = self.win.update_info
            self.toast("Update found." if u and u.get("available") else "You have the newest version." if u and u.get("latest") else "Could not reach GitHub.")
            self.render()
        self.post("update_check", {}, ok=ok, fail=fail)

    def _switch(self):
        on = bool((self.state.get("shared") or {}).get("on"))
        self.modeswitch.setEnabled(False)
        win = self.win

        def ok(state):
            win.state = None
            win.__dict__.pop("_page_mem", None)       # filters belong to the ladder that was open
            win.refresh_state(then=lambda: win.go("play"))

        def fail(e):
            self.toast(e)
            try:
                self.modeswitch.setEnabled(True)
            except RuntimeError:
                pass
        self.post("mode", dict(online=not on), ok=ok, fail=fail)

    def _save(self):
        race = self.race.currentData()

        def ok(state):
            self.win.state = state
            self.win.sc2_race = race
            self.toast("Saved.")
            self.load()
        self.post("me", dict(name=self.name.text(), race=race, region=self.region.currentData()), ok=ok)

    def _maps_changed(self):
        off = [b.key for b in self.map_boxes if not b.isChecked() and b.isEnabled()]
        if len(off) >= len(self.map_boxes):
            self.toast("Keep at least one map on.")
            self.win.maps = None
            self.load()
            return

        def ok(state):
            self._took(state)
            self.win.maps = None

            def got(d):
                self.win.maps = d.get("maps") or []
            self.fetch("maps", ok=got, fail=lambda e: None)
        self.post("settings", dict(maps_off=",".join(off), veto_map=""), ok=ok)

    def _gnote(self):
        mode = self.dmode.currentData()
        g = self.gamma.value() / 20
        own = self._sc2.get("gamma") or 0
        mine = (self._s.get("gamma") or 0) > 0 or abs(g - (own or 1)) > 0.001
        self.gval.setText("In-game gamma " + (f"{g:.2f}" if mine else f"{g:.2f} (your StarCraft II value)"))
        self.wsizebox.setVisible(mode == "windowed")
        self.gnote.setText("Higher is brighter. In true fullscreen the game applies gamma itself, so a value you save here is written into your "
                           "StarCraft II settings and stays for normal games too." if mode == "fullscreen" else
                           f"Higher is brighter. StarCraft II ignores its own gamma in this mode, so {brand.NAME} brightens the monitor the game "
                           "is on while the game is open and puts it back when the game closes. Other windows on that monitor look brighter "
                           "too during the game.")

    def _dmode(self, v):
        self._gnote()
        self.post("settings", dict(display_mode=v), ok=lambda st: (self._took(st), self.toast("Display mode saved.")))

    def _wsize(self, v):
        self.post("settings", dict(window_size=v), ok=lambda st: (self._took(st), self.toast("Window size saved.")))

    def _gsave(self):
        self.post("settings", dict(gamma=self.gamma.value() / 20),
                  ok=lambda st: (self._took(st), self.toast("Gamma saved. It applies from your next game."), self.load()))

    def _greset(self):
        self.post("settings", dict(gamma=0), ok=lambda st: (self._took(st), self.toast("Using your StarCraft II gamma."), self.load()))

    def _toggle(self, k, v):
        self.post("settings", {k: bool(v)}, ok=self._took)

    def _shortcut(self):
        self.post("shortcut", dict(where="desktop"), ok=lambda r: self.toast("Shortcut created: " + str(r.get("path"))))

    def _savehook(self):
        self.post("settings", dict(discord_webhook=self.webhook.text().strip(), share_results=self.sharer.isChecked()),
                  ok=lambda st: (self._took(st), self.toast("Saved.")))

    def _testhook(self):
        self.post("settings", dict(discord_webhook=self.webhook.text().strip()),
                  ok=lambda st: (self._took(st), self.post("webhook_test", {}, ok=lambda _r: self.toast("Sent. Check the channel."))))

    def _savepath(self):
        self.post("settings", dict(sc2_path=self.sc2path.text().strip()), ok=lambda st: (self._took(st), self.load()))
