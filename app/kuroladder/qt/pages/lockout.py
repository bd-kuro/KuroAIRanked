"""Lockout screen when the Ko-fi license is missing, expired, revoked, or bound to another device."""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from ...license import KOFI_URL
from .. import widgets as W
from ..shell import Page
from . import page


@page("lockout")
class LockoutPage(Page):
    def load(self):
        self.api.get("license", ok=self._draw, fail=lambda e: self._draw({"ok": False, "error": e, "kofi": KOFI_URL}))

    def _draw(self, st):
        st = st or {}
        self.clear()
        self.add(W.h1("Subscription required"))
        self.add(W.label(st.get("lockout_reason") or st.get("message") or "A monthly Ko-fi subscription is required to use the shared ladder.", wrap=True))
        self.add(W.label("Subscribe or renew, then enter the license key, or claim with the email and Ko-fi transaction ID from your receipt. Changed PCs? Either one moves your membership to this PC and signs the old one out.", muted=True, small=True))
        kofi = W.Button("Open Ko-fi", lambda: QDesktopServices.openUrl(QUrl(st.get("kofi") or KOFI_URL)), kind="red")
        kofi.setObjectName("kofi")
        row = [kofi]
        if ((self.state.get("shared") or {}).get("on")):
            private = W.Button("Play on my private ladder (free)", self._private)
            private.setObjectName("lockout_private")
            row.append(private)
        self.add(W.hbox(*row, None, spacing=8))
        self.key = W.line_edit("License key", "", max_len=40)
        self.key.setObjectName("license_key")
        self.email = W.line_edit("Ko-fi email", st.get("email") or "", max_len=80)
        self.email.setObjectName("license_email")
        self.txid = W.line_edit("Ko-fi transaction ID", "", max_len=80)
        self.txid.setObjectName("license_txid")
        act = W.Button("Activate key", self._activate, kind="red")
        act.setObjectName("license_activate")
        claim = W.Button("Claim with email and transaction ID", self._claim)
        claim.setObjectName("license_claim")
        self.add(W.label("License key" + (" (a key is already on this PC: leave this empty to use it here)" if st.get("has_key") else ""), muted=True, small=True))
        self.add(self.key)
        self.add(act)
        self.add(W.label("Or claim with the email and transaction ID from your Ko-fi receipt", muted=True, small=True))
        self.add(self.email)
        self.add(self.txid)
        self.add(claim)
        if st.get("paid_until"):
            self.add(W.label("Paid until " + W.strftime(st["paid_until"], "%b %-d, %Y"), muted=True, small=True))

    def _private(self):
        win = self.win

        def ok(_):
            win.state = None
            win.__dict__.pop("_page_mem", None)       # filters belong to the ladder that was open
            win.refresh_state(then=lambda: win.go("play"))
        self.post("mode", dict(online=False), ok=ok)

    def _activate(self):
        key = self.key.text().strip()
        self.post("license_activate", {"key": key}, ok=self._ok)

    def _claim(self):
        email = self.email.text().strip()
        tx = self.txid.text().strip()
        self.post("license_claim", {"email": email, "kofi_transaction_id": tx}, ok=self._ok)

    def _ok(self, st):
        if st and st.get("ok"):
            self.win.state = None
            self.win.go("play")
        else:
            self._draw(st or {})
