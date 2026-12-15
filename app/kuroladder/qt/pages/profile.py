"""SC2 Profile, the same page for you (profile/0) and any bot or player (profile/N): picture (yours can be changed),
rank, tiles, trophy shelf, races, levels / title / achievements, MMR graph with the league lines, rivals or story,
scouting report, records, match history pages, and the friend / whisper / clan-invite buttons."""
import base64
import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt
from PySide6.QtGui import QFontMetrics, QImage, QImageWriter
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QHeaderView, QVBoxLayout, QWidget

from .. import sc2common as S
from .. import widgets as W
from ..shell import Page
from ..theme import C, font
from . import page

RACE_OF = dict(T="terran", Z="zerg", P="protoss")
RACE_NAME = dict(T="Terran", Z="Zerg", P="Protoss")
PIC_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}


def polished(w):
    """A styled label inside a table cell keeps the width its style sheet gives it."""
    w.ensurePolished()
    w.setMinimumWidth(w.sizeHint().width())
    return w


class PictureError(Exception):
    pass


def read_picture(path):
    """Pictures: a still image is cropped square and shrunk to 256 pixels; a GIF is sent as it is so it keeps moving.
    Returns {mime, data} (base64), like the old readPicture."""
    mime = PIC_TYPES.get(os.path.splitext(path)[1].lower())
    if not mime:
        raise PictureError("Use a PNG, JPEG, WebP or GIF picture.")
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        raise PictureError("That file could not be read.")
    if mime == "image/gif":
        if len(raw) > 1000000:
            raise PictureError("That GIF is over 1 MB. Pick a smaller one.")
        return dict(mime="image/gif", data=base64.b64encode(raw).decode("ascii"))
    img = QImage.fromData(raw)
    if img.isNull():
        raise PictureError("That picture could not be opened.")
    side = min(img.width(), img.height())
    sq = img.copy(QRect((img.width() - side) // 2, (img.height() - side) // 2, side, side))
    sq = sq.scaled(256, 256, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    for fmt, q, mt in (("WEBP", 86, "image/webp"), ("JPEG", 88, "image/jpeg")):
        if fmt.encode().lower() not in [bytes(x).lower() for x in QImageWriter.supportedImageFormats()]:
            continue
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        if sq.save(buf, fmt, q):
            return dict(mime=mt, data=base64.b64encode(bytes(ba)).decode("ascii"))
    raise PictureError("That picture could not be opened.")


@page("profile")
class ProfilePage(Page):
    def load(self, page_no=None):
        self._rating_epoch = object()
        self.pid = int(self.arg.split("/")[0] or 0) if self.arg.split("/")[0].isdigit() else 0
        if page_no is None:
            page_no = getattr(self, "page_no", 0)
        self.page_no = page_no
        if not hasattr(self, "p"):
            self.busy()

        def got(p):
            S.get_catalog(self.win, lambda cat: self.render(p, cat))
        self.fetch("profile", {"id": self.pid, "page": page_no}, ok=got)

    def render(self, p, cat):
        self.p = p
        self._rating_catalog = cat
        S.watch_ratings(self, "profile")
        self.clear()
        st = self.state
        self.friendbar = QWidget()
        fb = QHBoxLayout(self.friendbar)
        fb.setContentsMargins(0, 0, 0, 0)
        fb.setSpacing(12)
        self.friendbar.hide()
        self.add(self.friendbar)
        if self.pid > 0:
            self.fetch("sc2_social", {"bot": self.pid}, ok=self.draw_friendbar, fail=lambda e: None)

        # ---- head: picture, emblem, name, title, rank line
        head = QHBoxLayout()
        head.setSpacing(22)
        head.addWidget(W.Face(p, 96), 0, Qt.AlignTop)
        head.addWidget(W.emblem(p.get("league") or "unranked", p.get("tier"), 96), 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(6)
        nrow = QHBoxLayout()
        nrow.setSpacing(10)
        nm = (W.color_span(f"<{p['clan']}>", C["dim"]) + " " if p.get("clan") else "") + f'<span style="color:{C["text"]}">{W.esc(p.get("name"))}</span>'
        h1 = W.label(nm, rich=True, display=True, size=34, wrap=True)
        nrow.addWidget(h1)
        if not p.get("is_player") and p.get("friend"):
            nrow.addWidget(W.badge("friend", "violet2"), 0, Qt.AlignVCenter)
        elif not p.get("is_player") and p.get("human"):
            nrow.addWidget(W.badge("player"), 0, Qt.AlignVCenter)
        if p.get("pro"):
            nrow.addWidget(S.pro_mark(15), 0, Qt.AlignVCenter)
        if (p.get("rivalry") or {}).get("rival"):
            nrow.addWidget(W.badge("rival", "violet2"), 0, Qt.AlignVCenter)
        nrow.addStretch(1)
        col.addLayout(nrow)
        wears = S.title_of(st, cat, p.get("progress"))
        if wears:
            tr = QHBoxLayout()
            tr.setSpacing(6)
            if S.pro_title(p["progress"].get("title")):
                tr.addWidget(S.pro_mark())
            tl = W.label(wears, wrap=False)
            tl.setStyleSheet(f"color:{C['violet2']}; font-weight:700; font-size:13.5px;")
            tl.setObjectName("ptitle")
            tr.addWidget(tl)
            tr.addStretch(1)
            col.addLayout(tr)
        line = [W.region_tag(p.get("region")), W.race_chip(p.get("race")),
                W.label(W.color_span(p.get("league_name") or "", W.league_color(p.get("league")), True), rich=True, wrap=False)]
        if p.get("ranked"):
            line.append(W.label(f"{p.get('mmr')} MMR, rank {p.get('rank')} of {p.get('total')}", muted=True, wrap=False))
        else:
            line.append(W.label(f"placement {p.get('placements')} of 5", muted=True, wrap=False))
        if not p.get("is_player"):
            if p.get("retired"):
                line.append(W.badge("left the ladder"))
            elif p.get("live"):
                line.append(W.badge(f"in a game vs {p['live'].get('opp')}, {W.fmt_dur(p['live'].get('elapsed'))}", "red2"))
            elif p.get("online"):
                line.append(W.badge("online", "win"))
            else:
                line.append(W.badge("offline"))
        ci = p.get("clan_info")
        if ci:
            cl = W.link_button(ci.get("name", ""), lambda: self.go(f"clan/{ci.get('id')}"))
            cl.setToolTip("Open the clan")
            cl.setStyleSheet(f"border:1px solid {C['line2']}; padding:1px 7px; font-size:12px; font-weight:700; color:{C['violet2']};")
            line.append(cl)
        self.claninvite = None
        if p.get("clan_invite"):
            self.claninvite = W.Button("Invite to your clan", self._clan_invite)
            line.append(self.claninvite)
        col.addLayout(W.hbox(*line, None, spacing=6))
        bits = (p.get("background") or "") + (". " + p["activity"] if p.get("activity") else "")
        bits += ". On the rise lately" if p.get("arc") == "rising" else ". Has been slipping lately" if p.get("arc") == "falling" else ""
        bits += (". " + p["country"]) if p.get("country") else ""
        col.addWidget(W.label(bits, muted=True, small=True))
        self.picbtn = self.picdel = None
        if p.get("is_player") and p.get("progress"):
            self.picbtn = W.Button("Change picture" if p.get("avatar_url") else "Add a picture", self._pick_picture)
            tools = [self.picbtn]
            if p.get("avatar_url"):
                self.picdel = W.Button("Remove", self._remove_picture, kind="ghost")
                tools.append(self.picdel)
            col.addLayout(W.hbox(*tools, None, spacing=6))
        head.addLayout(col, 1)
        self.add(head)

        # ---- tiles
        items = []
        if p.get("progress"):
            items.append((str((p["progress"].get("account") or {}).get("level", 1)), "account level"))
        sk = p.get("streak") or 0
        items += [(f"{p.get('wins', 0)}–{p.get('losses', 0)}", "this act"), (W.pct(p.get("wins", 0), p.get("losses", 0)), "act win rate"),
                  (f"{p.get('career_wins', 0)}–{p.get('career_losses', 0)}", "all time"), (str(p.get("peak") or "–"), "peak MMR"),
                  (f"W{sk}" if sk > 0 else f"L{-sk}" if sk < 0 else "–", "streak", "win" if sk > 0 else "loss" if sk < 0 else None)]
        self.add(W.tiles(items, min_w=120))

        for w in (S.trophy_shelf(p), S.races_panel(p), S.progress_panels(self, p, cat, p.get("is_player"), on_title=self._set_title)):
            if w is not None:
                self.add(w)

        # ---- graph | story, scouting, records
        cols = W.Columns((1.45, 1))
        if p.get("is_player"):
            gp = S.history_panel(st, p, self)
        else:
            gp = W.Panel("MMR over time")
            gp.add(S.mmr_chart(st, p.get("graph"), "Not enough games yet." if p.get("ranked") else "Hidden until placements are finished."))
        cols.cols[0].addWidget(gp)
        sp = self.story_panel(p)
        if sp:
            cols.cols[1].addWidget(sp)
        sc = self.scout_panel(p)
        if sc:
            cols.cols[1].addWidget(sc)
        rp = W.Panel("Records")
        rt = S.GridTable([("", ""), ("", "r"), ("", "r")], stretch=0, header=False)
        for obj in (p.get("vs"), p.get("maps")):
            if not obj:
                rt.row([("No games yet", "mute")])
            for k, v in (obj or {}).items():
                if len(k) == 1 and k in RACE_OF:
                    lab = QWidget()
                    h = QHBoxLayout(lab)
                    h.setContentsMargins(0, 0, 0, 0)
                    h.setSpacing(6)
                    h.addWidget(W.race_chip(RACE_OF[k]))
                    h.addWidget(W.label("vs " + RACE_NAME[k], wrap=False))
                else:
                    lab = k
                rt.row([lab, f"{v[0]}–{v[1]}", W.pct(v[0], v[1])])
        rp.add(rt)
        cols.cols[1].addWidget(rp)
        self.add(cols.finish())

        # ---- match history
        hp = W.Panel(pad=(8, 14, 8, 6))
        ht = W.h2("Match history", extra=f"{p.get('history_total', 0)} games")
        ht.setContentsMargins(12, 0, 12, 0)
        hp.add(ht)
        hist = p.get("history") or []
        if hist:
            t = W.Table([("Result", ""), ("Matchup", "", 1), ("Map", ""), ("Length", ""), ("", ""), ("MMR", "r"), ("When", "r")])
            for h in hist:
                extra_w = [W.badge("you", "red")] if h.get("opp_id") == 0 and not p.get("is_player") else []
                d = h.get("delta")
                dtxt = "–" if d is None or not p.get("ranked") else W.signed(d)
                dcol = "win" if (d or 0) > 0 else "loss" if (d or 0) < 0 else "mute"
                target = f"match/{h['match_id']}" if h.get("match_id") else f"profile/{h.get('opp_id')}"
                t.add([W.color_span("WIN", C["win"], True) if h.get("won") else W.color_span("LOSS", C["loss"], True),
                       S.matchup(h.get("my_race"), h.get("opp_race"), h.get("opp"), extra_w), (h.get("map"), "mute"),
                       (W.fmt_dur(h.get("dur")), "mute"), polished(W.badge(h["note"])) if h.get("note") else "", (dtxt, dcol), (W.ago(h.get("ts")), "dim")],
                      on_click=lambda r=target: self.go(r), rich={0})
            notes = [QFontMetrics(font(12, 700)).horizontalAdvance(h["note"]) for h in hist if h.get("note")]
            if notes:
                t.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
                t.horizontalHeader().resizeSection(4, max(notes) + 44)
            hp.add(t)
            self.history_table = t
        else:
            hp.add(W.empty("No games played yet."))
        self.add(hp)
        pages = max(1, -(-(p.get("history_total") or 0) // 25))
        pg = p.get("page") or 0
        self.prev = W.Button("Newer", lambda: self.load(pg - 1))
        self.prev.setEnabled(pg > 0)
        self.next = W.Button("Older", lambda: self.load(pg + 1))
        self.next.setEnabled(pg < pages - 1)
        self.add(W.hbox(None, self.prev, W.label(f"Page {pg + 1} of {pages}", muted=True, wrap=False), self.next))
        self.finish()

    # -------------------------------------------------- panels
    def story_panel(self, p):
        if p.get("is_player"):
            panel = W.Panel("Your rivals")
            rv = p.get("rivals") or []
            for r in rv:
                left = QWidget()
                h = QHBoxLayout(left)
                h.setContentsMargins(0, 0, 0, 0)
                h.setSpacing(6)
                h.addWidget(W.race_chip(r.get("race")))
                h.addWidget(S.ClickLabel(r.get("name", ""), lambda rid=r.get("id"): self.go(f"profile/{rid}"), wrap=False))
                w, l = r.get("wins", 0), r.get("losses", 0)
                panel.add(W.hbox(left, None, W.label(f"{w}–{l}", color="win" if w > l else "loss" if w < l else "mute", wrap=False)))
            if not rv:
                panel.add(W.label("Play the same opponent a few times and they become your rival. You hear about it when they pass you on the ladder.", muted=True))
            return panel
        lines, rv = p.get("story") or [], p.get("rivalry") or {}
        n = (rv.get("wins") or 0) + (rv.get("losses") or 0)
        if not lines and not n:
            return None
        panel = W.Panel("Lately")
        if n:
            panel.add(W.label(("Your rival. " if rv.get("rival") else "") + f"You are <b>{rv.get('wins')}–{rv.get('losses')}</b> against {W.esc(p.get('name'))}.",
                              rich=True))
        for l in lines:
            panel.add(W.label(l, muted=True, small=True))
        return panel

    def scout_panel(self, p):
        self.challenge = None
        if p.get("is_player"):
            if not p.get("code"):
                return None
            panel = W.Panel("Your friend code")
            code = W.label(p["code"], wrap=False, selectable=True)
            code.setStyleSheet(f"font-size:26px; letter-spacing:4px; color:{C['violet2']};")
            panel.add(code)
            panel.add(W.label("Give this to a friend. When either of you adds the other's code on the Friends page, you both show up for each other.",
                              muted=True, small=True))
            return panel
        if p.get("human"):
            panel = W.Panel("Your friend" if p.get("friend") else "A real player")
            panel.add(W.label(f"{p.get('name')} plays on the shared ladder like you do. Their rank moves with their own games against the same bots."
                              + ("" if p.get("friend") else " Swap friend codes to see what they are doing from your Play page."), muted=True))
            return panel
        panel = W.Panel("Scouting report")
        if p.get("met"):
            panel.add(W.label(f"<b>{W.esc(p.get('style_name'))}.</b> {W.esc(p.get('style_blurb'))}", rich=True))
            panel.add(W.label(f"{p.get('manner')}. {p.get('quits')}. Favourite map: {p.get('fav_map')}.", muted=True, small=True))
        else:
            panel.add(W.label(f"You have not played {p.get('name')} yet. Their playstyle shows up here after your first game against them.", muted=True))
        if (p.get("h2h_wins") or 0) + (p.get("h2h_losses") or 0):
            panel.add(W.h3(f"You against them: {p.get('h2h_wins')}–{p.get('h2h_losses')}"))
            for m in (p.get("h2h") or [])[:6]:
                o = m.get("outcome")
                res = W.color_span("WIN", C["win"], True) if o == "win" else W.color_span("LOSS", C["loss"], True) if o == "loss" else W.esc(o)
                lk = S.ClickLabel(f"{res} on {W.esc(m.get('map_name'))}", lambda mid=m.get("id"): self.go(f"match/{mid}"), rich=True, wrap=False)
                lk.setStyleSheet(lk.styleSheet() + "font-size:13px;")
                panel.add(W.hbox(lk, None, W.label(W.ago(m.get("ts")), dim=True, small=True, wrap=False)))
        if not p.get("retired"):
            self.challenge = W.Button("Play an unranked game against them", lambda: S.queue_game(self, "unranked", {"bot_id": p.get("id")}))
            panel.add(W.hbox(self.challenge, None, margins=(0, 6, 0, 0)))
        return panel

    # -------------------------------------------------- friend buttons (a bot's StarCraft II profile)
    def draw_friendbar(self, stt):
        if not stt or not stt.get("bot"):
            return
        lay = self.friendbar.layout()
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        f = stt.get("friend")
        self.sfadd = self.sfremove = self.whisper = None
        if f == "friend":
            self.whisper = W.Button("Whisper", lambda: self.go(f"chat/w:{self.pid}"), kind="red")
            self.sfremove = W.Button("Remove friend", lambda: self._social("remove", None), kind="ghost")
            lay.addWidget(self.whisper)
            lay.addWidget(self.sfremove)
        elif f == "outgoing":
            lay.addWidget(W.label("Friend request sent", muted=True, wrap=False))
        else:
            self.sfadd = W.Button("Accept friend request" if f == "incoming" else "Add friend", lambda: self._social("request", "Friend request sent."), kind="red")
            lay.addWidget(self.sfadd)
        lay.addStretch(1)
        self.friendbar.show()

    def _social(self, what, msg):
        def ok(_r):
            if msg:
                self.toast(msg)
            self.fetch("sc2_social", {"bot": self.pid}, ok=self.draw_friendbar, fail=lambda e: None)
        self.post("sc2_social", {"what": what, "id": self.pid}, ok=ok)

    # -------------------------------------------------- actions
    def _clan_invite(self):
        p = self.p

        def ok(r):
            d = (r or {}).get("did") or {}
            self.toast(f"{d['joined']} had asked already and is in." if d.get("joined")
                       else f"{d.get('invited') or p.get('name')} is invited." + (" The answer takes a few minutes." if d.get("bot") else ""))
            if self.claninvite is not None:
                self.claninvite.setEnabled(False)
        self.post("sc2_clans", {"what": "invite", "who": p.get("id")}, ok=ok)

    def _set_title(self, tid):
        tid = tid or ""
        self.post("title", {"id": tid}, ok=lambda _r: (self.toast("Title set." if tid else "Title removed."), self.load(self.page_no)))

    def _pick_picture(self, path=None):
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Pick a picture", "", "Pictures (*.png *.jpg *.jpeg *.webp *.gif)")
        if not path:
            return
        try:
            pic = read_picture(path)
        except PictureError as e:
            self.toast(str(e))
            return
        self.post("avatar", pic, ok=lambda _r: (self.toast("Picture saved."), self._repaint_state()))

    def _remove_picture(self):
        self.post("avatar", {"clear": True}, ok=lambda _r: (self.toast("Picture removed."), self._repaint_state()))

    def _repaint_state(self):
        self.load(self.page_no)
