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
        self.add(W.label(st.get("error") or "A monthly Ko-fi subscription is required to use this app.", wrap=True))
        self.add(W.label("Subscribe or renew, then enter the license key from your receipt, or claim it with the email you used on Ko-fi.", muted=True, small=True))
        kofi = W.Button("Open Ko-fi", lambda: QDesktopServices.openUrl(QUrl(st.get("kofi") or KOFI_URL)), kind="red")
        kofi.setObjectName("kofi")
        self.add(kofi)
        self.key = W.line_edit("License key", "", max_len=40)
        self.key.setObjectName("license_key")
        self.email = W.line_edit("Ko-fi email", st.get("email") or "", max_len=80)
        self.email.setObjectName("license_email")
        act = W.Button("Activate key", self._activate, kind="red")
        act.setObjectName("license_activate")
        claim = W.Button("Claim with email", self._claim)
        claim.setObjectName("license_claim")
        self.add(W.label("License key", muted=True, small=True))
        self.add(self.key)
        self.add(act)
        self.add(W.label("Or claim with the email on your Ko-fi subscription", muted=True, small=True))
        self.add(self.email)
        self.add(claim)
        if st.get("paid_until"):
            self.add(W.label("Paid until: " + str(st.get("paid_until")), muted=True, small=True))

    def _activate(self):
        key = self.key.text().strip()
        self.api.post("license_activate", {"key": key}, ok=self._ok, fail=self.fail)

    def _claim(self):
        email = self.email.text().strip()
        self.api.post("license_claim", {"email": email}, ok=self._ok, fail=self.fail)

    def _ok(self, st):
        if st and st.get("ok"):
            self.win.state = None
            self.win.go("play")
        else:
            self._draw(st or {})
