"""Ko-fi monthly license: persist the key, fingerprint this PC, activate one device, lock when invalid.

The shared-ladder Worker is the authority. This module never invents a production bypass: a missing,
expired, revoked or shared key stays locked. Local tests may set KL_LICENSE_KEY to a key the local
test Worker already granted."""

import hashlib
import json
import os
import platform
import time
import urllib.error
import urllib.request
import uuid

from .core import VERSION, data_dir

KOFI_URL = "https://ko-fi.com/xkuroge"
LICENSE_FILE = "license.json"
LICENSE_CODES = ("subscription_required", "subscription_expired", "device_limit_reached", "revoked")
LOCK_MESSAGES = {
    "subscription_required": "A monthly Ko-fi subscription is required to use the shared ladder.",
    "subscription_expired": "This subscription has expired. Renew on Ko-fi to keep playing.",
    "device_limit_reached": "This license is already active on another device.",
    "revoked": "This license has been revoked.",
    "offline": "Could not reach the license server. Check your internet connection and try again.",
}


def revalidate_ttl():
    try:
        return max(30.0, float(os.environ.get("KL_LICENSE_TTL") or 300))
    except (TypeError, ValueError):
        return 300.0


def _service():
    from .online import SERVICE
    return SERVICE.rstrip("/")


def license_path():
    return os.path.join(data_dir(), LICENSE_FILE)


def load():
    try:
        with open(license_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save(data):
    path = license_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _machine_bits():
    bits = [platform.node() or "", platform.system() or "", os.name]
    if os.name == "nt":
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography")
            bits.append(str(winreg.QueryValueEx(key, "MachineGuid")[0]))
        except Exception:
            pass
    else:
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            try:
                bits.append(open(p, encoding="utf-8").read().strip())
                break
            except Exception:
                pass
    inst = os.path.join(data_dir(), "install_id")
    try:
        got = open(inst, encoding="utf-8").read().strip()
    except Exception:
        got = ""
    if len(got) < 8:
        got = uuid.uuid4().hex
        try:
            with open(inst, "w", encoding="utf-8") as f:
                f.write(got)
        except Exception:
            pass
    bits.append(got)
    return bits


def fingerprint():
    raw = "|".join(_machine_bits()).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def headers():
    data = load()
    key = (os.environ.get("KL_LICENSE_KEY") or data.get("key") or "").strip()
    session = (data.get("session") or "").strip()
    fp = data.get("fingerprint") or fingerprint()
    out = {}
    if key:
        out["X-Kuro-License"] = key
    if fp:
        out["X-Kuro-Device"] = fp
    if session:
        out["X-Kuro-Session"] = session
    return out


class LicenseError(ValueError):
    def __init__(self, message, code="subscription_required", status=403):
        super().__init__(message)
        self.code = code
        self.status = status


def _post(path, body, timeout=12):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        _service() + path, data=data,
        headers={"Content-Type": "application/json", "User-Agent": "KuroLadder/" + VERSION, **headers()},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read().decode("utf-8"))
        except Exception:
            payload = {}
        if e.code >= 500 and payload.get("code") not in LICENSE_CODES:      # the service is having trouble: that says nothing about the license
            raise LicenseError(LOCK_MESSAGES["offline"], "offline", e.code) from e
        code = payload.get("code") or "subscription_required"
        msg = payload.get("error") or LOCK_MESSAGES.get(code) or ("HTTP %s" % e.code)
        raise LicenseError(msg, code, e.code)
    except LicenseError:
        raise
    except Exception as e:
        raise LicenseError(LOCK_MESSAGES["offline"], "offline", 0) from e


def _store_activation(r, key=None):
    data = load()
    data.update(
        key=(key or r.get("key") or data.get("key") or "").strip(),
        session=r.get("session") or "",
        fingerprint=r.get("fingerprint") or fingerprint(),
        paid_until=r.get("paid_until") or 0,
        email=r.get("email") or data.get("email") or "",
        checked=time.time(),
        ok=True,
        code="",
        lockout_reason="",
    )
    save(data)
    return data


def activate(key=""):
    """Take the license's device slot for this PC. No key typed: the one this PC already has."""
    key = str(key or "").strip() or str(load().get("key") or "").strip()
    if not key:
        raise LicenseError(LOCK_MESSAGES["subscription_required"], "subscription_required")
    r = _post("/license/activate", {"key": key, "fingerprint": fingerprint()})
    return _store_activation(r, key)


def claim(email, kofi_transaction_id):
    email = str(email or "").strip()
    tx = str(kofi_transaction_id or "").strip()
    if "@" not in email:
        raise LicenseError("Enter the email you used on Ko-fi.", "subscription_required", 400)
    if not tx:
        raise LicenseError("Enter the Ko-fi transaction ID from your receipt.", "subscription_required", 400)
    r = _post("/license/claim", {"email": email, "kofi_transaction_id": tx, "fingerprint": fingerprint()})
    return _store_activation(r, r.get("key"))


def note_denied(code, message=None):
    """Persist a license failure reported by a gated Worker call."""
    code = code if code in LICENSE_CODES else "subscription_required"
    data = load()
    data.update(ok=False, code=code, lockout_reason=message or LOCK_MESSAGES.get(code, LOCK_MESSAGES["subscription_required"]),
                checked=time.time(), kofi=KOFI_URL)
    save(data)
    return data


def _expire_locally(data):
    paid = float(data.get("paid_until") or 0)
    if data.get("ok") and paid and time.time() > paid:
        data.update(ok=False, code="subscription_expired", lockout_reason=LOCK_MESSAGES["subscription_expired"], checked=time.time())
        save(data)
    return data


def check(force=False):
    """Ask the Worker whether this PC still holds an active license. Returns the saved record.

    Only a first activation, a new key or force takes the license's one device slot. A plain recheck asks for the
    status, so a PC left open does not take the slot back from the one being played on."""
    env_key = (os.environ.get("KL_LICENSE_KEY") or "").strip()
    data = _expire_locally(load())
    key = env_key or (data.get("key") or "").strip()
    if env_key and env_key != data.get("key"):
        data["key"] = env_key
        save(data)
    if not key:
        out = dict(ok=False, code="subscription_required", lockout_reason=LOCK_MESSAGES["subscription_required"], kofi=KOFI_URL)
        save({**data, **out, "checked": time.time()})
        return out
    try:
        if not data.get("session") or data.get("fingerprint") != fingerprint() or force or env_key:
            r = activate(key)
            r.update(ok=True, kofi=KOFI_URL)
            return r
        r = _post("/license/status", {"key": key, "fingerprint": fingerprint(), "session": data.get("session")})
        data.update(ok=True, paid_until=r.get("paid_until") or data.get("paid_until"), checked=time.time(),
                    code="", lockout_reason="", kofi=KOFI_URL)
        save(data)
        return data
    except LicenseError as e:
        if e.code == "offline" and data.get("code") in ("", *LICENSE_CODES) and "ok" in data:
            data.update(checked=time.time(), kofi=KOFI_URL)         # no answer: what the service last said still stands (paid_until ends it)
        else:
            data.update(ok=False, code=e.code, lockout_reason=str(e), checked=time.time(), kofi=KOFI_URL)
        save(data)
        return data


def view():
    """Structured license state for the UI. Inactive licenses are data, never an API error field."""
    data = _expire_locally(load())
    checked = float(data.get("checked") or 0)
    if not checked or (time.time() - checked) >= revalidate_ttl():
        data = check()
        data = _expire_locally(data if isinstance(data, dict) else load())
    ok = bool(data.get("ok"))
    code = data.get("code") or ("" if ok else "subscription_required")
    reason = "" if ok else (data.get("lockout_reason") or data.get("error") or LOCK_MESSAGES.get(code, LOCK_MESSAGES["subscription_required"]))
    return dict(
        ok=ok, code=code, lockout_reason=reason, message=reason,
        paid_until=data.get("paid_until") or 0, email=data.get("email") or "",
        has_key=bool(data.get("key") or os.environ.get("KL_LICENSE_KEY")),
        kofi=KOFI_URL, fingerprint=fingerprint(),
    )


def require():
    st = check()
    if not st.get("ok"):
        raise LicenseError(st.get("lockout_reason") or st.get("error") or LOCK_MESSAGES["subscription_required"],
                           st.get("code") or "subscription_required")
    return st
