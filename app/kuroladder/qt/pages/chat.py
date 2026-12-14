"""Chat and friends, built once and used for both games (the old SOC, pageChat, pageBotFriends).

Routes: chat, chat/<channel> and bfriends (StarCraft II bots), dchat, dchat/<channel> and dfriends (Dota 2, with the
party). Channels: general, party (Dota only) and whisper threads "w:<bot id>". Everyone in them is a bot from that
game's ladder. New lines are fetched every 2.5 s; the friends page redraws every 15 s unless the pointer is on a button."""
from PySide6.QtCore import QSize, QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (QSizePolicy, QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QTextBrowser, QVBoxLayout, QWidget)

from .. import widgets as W
from ..common import mem
from ..shell import Page
from ..theme import C
from . import page
from .social_kit import a, esc, rich, Rows, state_dot, time_str

GAMES = dict(
    dota=dict(key="dota", api="dota_social", chat="dchat", friends="dfriends", prof="dbot/", title="Dota 2", party=True),
    sc2=dict(key="sc2", api="sc2_social", chat="chat", friends="bfriends", prof="profile/", title="StarCraft II", party=False),
)
SMART_TIP = ("On: your whispers to bots, with the thread's last lines, are sent to the ladder service, where a text model "
             "writes the bot's answer. Needs a shared ladder account. Off: the bot answers with written lines, and nothing you "
             "type leaves this PC.")


def soc_medal(G, f):
    """socMedal: the medal (Dota, in its colour) or the league text (SC2); 'Placements n/5' before a Dota bot is ranked."""
    if G["key"] == "dota":
        if f.get("ranked"):
            return W.color_span(f.get("medal"), W.medal_color(f.get("medal_key")), bold=True)
        return W.color_span(f"Placements {(f.get('wins') or 0) + (f.get('losses') or 0)}/5", W.LEAGUE["unranked"])
    if f.get("ranked"):
        return esc(f.get("medal"))
    return W.color_span(f.get("medal"), W.LEAGUE["unranked"])


def invite_toast(page, v, bid):
    """What an invite did, in words: the answer comes back with the party list."""
    bid = int(bid)
    party = v.get("party") or []
    f = next((x for x in party if x.get("id") == bid), None) or next((x for x in (v.get("friends") or []) if x.get("id") == bid), None) or {}
    name = f.get("name") or "They"
    if any(x.get("id") == bid for x in party):
        page.toast(f"{name} joined your party ({len(party)} of {v.get('max_party')}).")
    else:
        page.toast(f"{name} did not join. Their answer is in your whispers.")


def text_button(text, n, on_click, kind=""):
    """A button with a red count after its text (Friends [6])."""
    btn = W.Button(text + ("        " if n else ""), on_click, kind=kind)
    if n:
        row = QHBoxLayout(btn)
        row.setContentsMargins(0, 0, 12, 0)
        row.addStretch(1)
        tag = W.badge(str(n), "red")
        tag.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        row.addWidget(tag)
    return btn


class DotaGate:
    """dotaReady(): a Dota page first checks that the Dota ladder is set up."""

    def dota_ready(self, then):
        def ok(v):
            if not (v.get("profile") or {}).get("onboarded"):
                self.clear()
                p = W.Panel("Set up your Dota 2 ladder first")
                p.add(W.label("Pick a name and how much Dota you have played.", muted=True))
                p.add(W.hbox(W.Button("Set up", lambda: self.go("dota"), kind="red"), None))
                self.add(p)
                self.finish()
                return
            then()
        self.fetch("dota", None, ok=ok)


# ============================================================================ the chat
class ChanButton(QPushButton):
    def __init__(self, text, on, n=0, state=None, on_click=None):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(38)
        bg = "qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgba(224,25,62,34), stop:0.7 rgba(0,0,0,0))" if on else "transparent"
        self.setStyleSheet(f"QPushButton {{ background:{bg}; border:0; border-left:3px solid {C['red2'] if on else 'transparent'};"
                           f" padding:0; text-align:left; }} QPushButton:hover {{ background: rgba(255,255,255,6); }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 10, 0)
        row.setSpacing(7)
        if state is not None:
            d = state_dot(state)
            d.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            row.addWidget(d)
        self.lab = W.label(text, bold=True, wrap=False, color="text" if on else "mute")
        self.lab.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        row.addWidget(self.lab, 1)
        if n:
            t = W.count_tag(n)
            t.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            row.addWidget(t)
        if on_click:
            self.clicked.connect(lambda *_: on_click())


class _Resize(QObject):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Resize:
            self.fn()
        return False


class ChatPage(Page, DotaGate):
    G = GAMES["sc2"]

    def load(self):
        if self.G["key"] == "dota":
            self.dota_ready(self._load)
        else:
            self._load()

    def _load(self):
        G = self.G
        M = mem(self.win, "chat_" + G["key"], channel="general")
        if self.arg:
            M["channel"] = self.arg
        if M["channel"] == "party" and not G["party"]:
            M["channel"] = "general"
        self.channel = M["channel"]
        self.fetch(G["api"], dict(channel=self.channel), ok=self.render)

    # -------------------------------------------------- drawing
    def render(self, v):
        G, ch = self.G, self.channel
        self.v = v
        self.clear()
        sc2 = G["key"] == "sc2"
        incoming = v.get("incoming") or []
        head = W.hbox(W.h1(f"{G['title']} chat"), None,
                      text_button("Bot friends" if sc2 else "Friends", len(incoming), lambda: self.go(G["friends"])))
        self.add(head)
        smart = ("Smart replies are on: what you whisper a bot is sent to the ladder service, where a text model writes the "
                 "bot's reply (switch it off in any whisper thread). What you type in General stays on this PC") if v.get("smart") else \
            "Smart replies are off: bots answer whispers with written lines, and nothing you type leaves this PC"
        self.add(W.sub(f"Everyone here is a bot from your {G['title']} ladder. Their one-liners are scripted from their mood and "
                       "record. The short conversations they have with each other in General are written by an AI model on the "
                       f"ladder service and downloaded when you have internet. {smart}"
                       + (". Your real friends on the shared ladder don't see this chat" if sc2 else "")
                       + ". Bots sometimes whisper you first about your games."))

        box = QFrame()
        box.setObjectName("chatbox")
        box.setStyleSheet(f"QFrame#chatbox {{ background:{C['panel']}; border:1px solid {C['line']}; }}")
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.box = box

        # ---- channels
        chans = QWidget()
        chans.setObjectName("chans")
        chans.setStyleSheet(f"QWidget#chans {{ border-right:1px solid {C['line']}; }}")
        chans.setFixedWidth(210)
        ccol = QVBoxLayout(chans)
        ccol.setContentsMargins(1, 6, 1, 6)
        ccol.setSpacing(0)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        self.chan_buttons = {}

        def chan(k, label, n=0, state=None):
            bt = ChanButton(label, ch == k, n, state, lambda k=k: self.go(f"{G['chat']}/{k}"))
            self.chan_buttons[k] = bt
            col.addWidget(bt)
        chan("general", "General")
        party = v.get("party") or []
        if G["party"]:
            chan("party", "Party" + (f" ({len(party)})" if party else ""))
        wh = W.label("Whispers", bold=True, wrap=False)
        wh.setContentsMargins(12, 8, 0, 6)
        col.addWidget(wh)
        threads = v.get("threads") or []
        for t in threads:
            chan(t.get("channel"), t.get("name"), t.get("unread"), t.get("state"))
        friends = v.get("friends") or []
        whisperable = [f for f in friends if not any(t.get("id") == f.get("id") for t in threads)]
        for f in whisperable:
            chan(f"w:{f.get('id')}", f.get("name"), 0, f.get("state"))
        if not threads and not whisperable:
            l = W.label("Add a friend to whisper them.", muted=True, small=True)
            l.setContentsMargins(12, 6, 12, 6)
            col.addWidget(l)
        col.addStretch(1)
        sc.setWidget(inner)
        ccol.addWidget(sc)
        row.addWidget(chans)

        # ---- the open channel
        main = QWidget()
        mcol = QVBoxLayout(main)
        mcol.setContentsMargins(0, 0, 0, 0)
        mcol.setSpacing(0)
        chead = QWidget()
        chead.setObjectName("chead")
        chead.setStyleSheet(f"QWidget#chead {{ border-bottom:1px solid {C['line']}; }}")
        hrow = QHBoxLayout(chead)
        hrow.setContentsMargins(14, 10, 14, 10)
        friend = next((f for f in friends if f"w:{f.get('id')}" == ch), None) if ch.startswith("w:") else None
        th = next((t for t in threads if t.get("channel") == ch), None)
        if ch == "general":
            title = f'<b>General</b> <span style="color:{C["mute"]};font-size:13px;">{esc(v.get("online", 0))} online</span>'
        elif ch == "party":
            names = ", ".join(esc(p.get("name")) for p in party) if party else "nobody yet"
            title = f'<b>Party</b> <span style="color:{C["mute"]};font-size:13px;">{names}</span>'
        else:
            title = f'<b>{esc((th or friend or {}).get("name") or "Whisper")}</b>'
        if friend:
            hrow.addWidget(state_dot(friend.get("state")))
        self.title = rich(title, wrap=False)
        hrow.addWidget(self.title)
        hrow.addStretch(1)
        self.smart = None
        if ch.startswith("w:"):
            self.smart = QCheckBox(" Smart replies")
            self.smart.setChecked(bool(v.get("smart")))
            self.smart.setCursor(Qt.PointingHandCursor)
            self.smart.setToolTip(SMART_TIP)
            self.smart.setStyleSheet(f"QCheckBox {{ color:{C['mute']}; font-size:13px; }} QCheckBox::indicator {{ width:14px; height:14px; "
                                     f"background:{C['night']}; border:1px solid {C['line2']}; }} QCheckBox::indicator:checked {{ background:{C['red']}; border-color:{C['red2']}; }}")
            self.smart.toggled.connect(self._smart)
            hrow.addWidget(self.smart)
        mcol.addWidget(chead)

        self.log = QTextBrowser()
        self.log.setOpenLinks(False)
        self.log.setOpenExternalLinks(False)
        self.log.anchorClicked.connect(lambda url: self.go(url.toString()))
        self.log.setFrameShape(QFrame.NoFrame)
        self.log.setStyleSheet("QTextBrowser { background: transparent; border: 0; padding: 6px 8px; }")
        self.log.document().setDefaultStyleSheet(f"a {{ color:{C['violet2']}; text-decoration:none; font-weight:700; }}")
        msgs = v.get("messages") or []
        self.last = msgs[-1]["id"] if msgs else 0
        if msgs:
            for m in msgs:
                self.log.append(self.line(m))
        else:
            self.log.setHtml(f'<p align="center" style="color:{C["mute"]}; margin-top:40px;">Nothing here yet.</p>')
        mcol.addWidget(self.log, 1)

        form = QWidget()
        form.setObjectName("cform")
        form.setStyleSheet(f"QWidget#cform {{ border-top:1px solid {C['line']}; }}")
        frow = QHBoxLayout(form)
        frow.setContentsMargins(10, 10, 10, 10)
        frow.setSpacing(8)
        locked = ch == "party" and not party
        self.input = QLineEdit()
        self.input.setMaxLength(300)
        self.input.setPlaceholderText("Invite a friend to your party first" if locked else "Say something")
        self.input.setEnabled(not locked)
        self.input.returnPressed.connect(self.send)
        frow.addWidget(self.input, 1)
        self.send_btn = W.Button("Send", self.send, kind="red")
        self.send_btn.setEnabled(not locked)
        frow.addWidget(self.send_btn)
        mcol.addWidget(form)
        row.addWidget(main, 1)

        self.add(box)
        self.finish()
        self._fit()
        QTimer.singleShot(0, self._fit)
        QTimer.singleShot(0, self._bottom)
        if not hasattr(self, "_rs"):
            self._rs = _Resize(self._fit)
            self.win.area.viewport().installEventFilter(self._rs)
        self._bottom()
        self.input.setFocus()
        self.win.set_social(G["key"], v)
        self.post(G["api"], dict(what="seen", channel=ch), ok=self._seen, fail=lambda e: None)
        if not self.timers:
            self.every(2500, self.more)

    def _fit(self):
        """The chat fills the window below the heading (old: calc(100vh - 210px), at least 380 px)."""
        try:
            top = self.box.mapTo(self, QPoint(0, 0)).y() if self.box.y() > 0 else 230
            h = max(380, self.win.area.viewport().height() - top - 24)
            self.box.setFixedHeight(h)
        except RuntimeError:
            pass

    def _bottom(self):
        try:
            sb = self.log.verticalScrollBar()
            sb.setValue(sb.maximum())
        except RuntimeError:        # the page was closed before the timer fired
            pass

    def line(self, m):
        G = self.G
        t = f'<span style="color:{C["mute"]}; font-size:11px;">{time_str(m.get("ts"))}</span>&nbsp;'
        if m.get("sender") == 0:
            who = f'<b style="color:{C["red2"]}">{esc(m.get("name"))}</b>'
        else:
            who = f'<a href="{esc(G["prof"])}{int(m.get("sender") or 0)}">{esc(m.get("name"))}</a>'
            if m.get("tag"):
                who += f' <span style="color:{C["mute"]}; font-size:13px;">({esc(m["tag"])})</span>'
        return f'{t}{who}: {esc(m.get("text"))}'

    # -------------------------------------------------- live
    def _seen(self, v):
        if isinstance(v, dict) and "unread" in v:
            self.win.set_social(self.G["key"], v)

    def more(self, after_send=False):
        if self.win.route.split("/")[0] != self.G["chat"]:
            return
        self.fetch(self.G["api"], dict(channel=self.channel, after=self.last), ok=self._more, fail=lambda e: None)

    def _more(self, n):
        msgs = (n or {}).get("messages") or []
        if not msgs or not hasattr(self, "log"):
            return
        sb = self.log.verticalScrollBar()
        stick = sb.maximum() - sb.value() < 60
        keep = sb.value()
        if not self.last:
            self.log.clear()
        for m in msgs:
            if m.get("id", 0) > self.last:
                self.log.append(self.line(m))
        self.last = msgs[-1]["id"]
        if stick:
            self._bottom()
        else:
            sb.setValue(keep)
        self.post(self.G["api"], dict(what="seen", channel=self.channel), ok=self._seen, fail=lambda e: None)

    def send(self):
        t = self.input.text().strip()
        if not t:
            return
        self.input.setText("")
        self.post(self.G["api"], dict(what="say", channel=self.channel, text=t), ok=lambda r: self.more())

    def _smart(self, on):
        self.post(self.G["api"], dict(what="smart", text="on" if on else "off", channel=self.channel),
                  ok=lambda r: self.toast("Smart replies on: your whispers to bots are sent to the ladder service to write their replies."
                                          if on else "Smart replies off: bots answer with written lines, and nothing you type leaves this PC."))

    def closing(self):
        super().closing()
        try:
            self.win.area.viewport().removeEventFilter(self._rs)
        except Exception:
            pass


# ============================================================================ friends (and the Dota party)
class BotFriendsPage(Page, DotaGate):
    G = GAMES["sc2"]

    def load(self, quiet=False):
        if not quiet:
            self.busy()
        if self.G["key"] == "dota":
            self.dota_ready(lambda: self.fetch(self.G["api"], None, ok=self.render))
        else:
            self.fetch(self.G["api"], None, ok=self.render)

    def who(self, f):
        return rich(a(f.get("name"), f"{self.G['prof']}{f.get('id')}") + f' <span style="color:{C["mute"]};font-size:13px;">{esc(f.get("role_name"))}</span>',
                    self, wrap=False)

    def btn(self, what, bid, label, kind=""):
        bt = W.Button(label, kind=kind)
        bt.clicked.connect(lambda *_: self.act(bt, what, bid))
        bt.setProperty("what", what)
        return bt

    def act(self, bt, what, bid):
        if not bt.isEnabled():
            return
        bt.setEnabled(False)

        def ok(r):
            if what == "invite":
                invite_toast(self, r, bid)
            self.load(quiet=True)

        def fail(e):
            try:
                bt.setEnabled(True)
            except RuntimeError:
                pass
            self.toast(e)
        self.post(self.G["api"], dict(what=what, id=int(bid)), ok=ok, fail=fail)

    def dot_who(self, f, state):
        w = QWidget()
        r = QHBoxLayout(w)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(7)
        r.addWidget(state_dot(state))
        r.addWidget(self.who(f))
        return w

    def render(self, v):
        G = self.G
        y = self.win.area.verticalScrollBar().value()
        self.clear()
        self.win.set_social(G["key"], v)
        sc2 = G["key"] == "sc2"
        self.add(W.hbox(W.h1(f"{G['title']} {'bot friends' if sc2 else 'friends'}"), None, W.Button("Chat", lambda: self.go(G["chat"]))))
        self.add(W.sub("Add anyone from the ladder (open their profile and press Add friend). People you play sometimes add you."
                       + (" A party of friends is on your team in your next game." if G["party"] else
                          " These are the ladder's bots; your real friends are on the Friends page.")))
        inc = v.get("incoming") or []
        if inc:
            p = W.Panel("Friend requests")
            t = Rows(["", "", "", "r"], stretch=2)
            for f in inc:
                # (cells wrap and the buttons stack when the window is narrow, like the old table: no row wider than the page)
                t.add([self.dot_who(f, f.get("state")), rich(soc_medal(G, f), wrap=True),
                       W.label(f'"{f.get("note") or "add me"}"', muted=True, wrap=True),
                       _btn_cell([self.btn("accept", f["id"], "Accept", "red"), self.btn("decline", f["id"], "Decline", "ghost")])])
            p.add(t)
            self.add(p)
        party = v.get("party") or []
        if G["party"]:
            p = W.Panel()
            head = [W.h2("Your party", f"you and {len(party)} of {v.get('max_party')} friends"), None]
            if party:
                head += [W.Button("Party chat", lambda: self.go(f"{G['chat']}/party")), self.btn("leave", 0, "Disband", "ghost")]
            p.add(W.hbox(*head, spacing=8))
            if party:
                t = Rows(["", "", "r"], stretch=1)
                for f in party:
                    t.add([self.dot_who(f, "party"), rich(soc_medal(G, f), wrap=False), self.btn("kick", f["id"], "Remove", "ghost")])
                p.add(t)
                p.add(W.label("Press Find match on the Play page and they are on your team. The match is made on your party's average "
                              "MMR, and everyone's MMR moves with the result.", muted=True, small=True))
            else:
                p.add(W.empty("Invite an online friend. They take a seat on your team when you find a match."))
            self.add(p)
        fr = v.get("friends") or []
        online = len([f for f in fr if f.get("state") != "offline"])
        p = W.Panel("Friends", extra=f"{online} of {len(fr)} online")
        if fr:
            t = Rows(["", "", "", "", "r"], stretch=3)
            for f in fr:
                st = f.get("state")
                status = ("In a game" + (f", about {f.get('mins')} min left" if G["party"] else "")) if st == "game" else \
                    "In your party" if st == "party" else "Online" if st == "online" else "Offline"
                btns = [W.Button("Whisper", lambda fid=f["id"]: self.go(f"{G['chat']}/w:{fid}"))]
                if G["party"] and st == "online":
                    btns.append(self.btn("invite", f["id"], "Invite", "red"))
                btns.append(self.btn("remove", f["id"], "Remove", "ghost"))
                t.add([self.dot_who(f, st), W.region_tag(f.get("region")), rich(soc_medal(G, f), wrap=True),
                       W.label(status, muted=True, small=True, wrap=True), _btn_cell(btns)])
            p.add(t)
        else:
            p.add(rich(f'<p align="center" style="color:{C["mute"]}">No friends yet. Find someone on the ladder or say hi in '
                       f'<a href="{G["chat"]}/general" style="color:{C["violet2"]}">general chat</a>.</p>', self))
        out = v.get("outgoing") or []
        if out:
            p.add(W.label("Waiting for an answer from: " + ", ".join(str(f.get("name")) for f in out), muted=True, small=True))
        self.add(p)
        self.finish()
        self.win.area.verticalScrollBar().setValue(y)
        if not self.timers:
            self.every(15000, self._tick)

    def _tick(self):
        if self.win.route != self.G["friends"]:
            return
        w = QApplication.widgetAt(QCursor.pos())
        if isinstance(w, QPushButton) and self.isAncestorOf(w):
            return
        self.load(quiet=True)


class _BtnCell(QWidget):
    """Buttons side by side that stack when there is no room (the old table cell wrapped its buttons)."""

    def __init__(self, btns):
        super().__init__()
        self.btns = list(btns)
        self.fl = W.FlowLayout(self, 6)
        for b in self.btns:
            self.fl.addWidget(b)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)

    def sizeHint(self):
        hs = [b.sizeHint() for b in self.btns]
        return QSize(sum(h.width() for h in hs) + 6 * max(0, len(hs) - 1), max((h.height() for h in hs), default=0))

    def minimumSizeHint(self):
        hs = [b.sizeHint() for b in self.btns]
        return QSize(max((h.width() for h in hs), default=0), max((h.height() for h in hs), default=0))


def _btn_cell(btns):
    return _BtnCell(btns)


@page("chat")
class Sc2Chat(ChatPage):
    G = GAMES["sc2"]


@page("dchat")
class DotaChat(ChatPage):
    G = GAMES["dota"]


@page("bfriends")
class Sc2BotFriends(BotFriendsPage):
    G = GAMES["sc2"]


@page("dfriends")
class DotaFriends(BotFriendsPage):
    G = GAMES["dota"]
