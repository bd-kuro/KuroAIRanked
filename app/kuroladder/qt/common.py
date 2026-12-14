"""Pieces several pages share: player name cells, streak text, the pager, per-page memory."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from . import widgets as W
from .theme import C


def mem(win, key, **defaults):
    """A dict that keeps a page's filters (league tab, search, page number) while the app is open."""
    store = win.__dict__.setdefault("_page_mem", {})
    d = store.setdefault(key, {})
    for k, v in defaults.items():
        d.setdefault(k, v)
    return d


def streak_cell(n):
    if n and n > 0:
        return (f"W{n}", "win")
    if n and n < 0:
        return (f"L{-n}", "loss")
    return ("–", "mute")


def player_cell(r, you=True):
    """Online dot, clan, name, pro star, and a 'you' / 'friend' / 'player' tag. A widget for Table cells."""
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(7)
    row.addWidget(W.dot("game" if r.get("in_game") else "on" if r.get("online") else ""))
    n = QLabel()
    n.setTextFormat(Qt.RichText)
    n.setText(W.name_html(r))
    row.addWidget(n)
    if r.get("is_player") and you:
        row.addWidget(W.badge("you", "red"))
    elif r.get("friend"):
        row.addWidget(W.badge("friend", "violet"))
    elif r.get("human"):
        row.addWidget(W.badge("player"))
    return w


def pager(page, pages, go_page):
    """[Previous]  Page 3 of 12  [Next], right-aligned."""
    prev = W.Button("Previous", lambda: go_page(page - 1))
    prev.setEnabled(page > 0)
    nxt = W.Button("Next", lambda: go_page(page + 1))
    nxt.setEnabled(page < pages - 1)
    return W.hbox(None, prev, W.label(f"Page {page + 1} of {pages}", muted=True, wrap=False), nxt)


def page_head(title, text=None, right=()):
    """h1 + an optional muted line under it, with buttons on the right of the heading."""
    box = QWidget()
    col = W.vbox(spacing=4)
    box.setLayout(col)
    col.addLayout(W.hbox(W.h1(title), None, *right))
    if text:
        col.addWidget(W.sub(text))
    return box
