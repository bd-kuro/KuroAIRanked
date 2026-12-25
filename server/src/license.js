// Ko-fi monthly subscription licenses for the shared ladder.
//
// Tables are created on first use (same pattern as clans): the rest of the ladder schema does not
// have to move. Secrets stay on the Worker: KOFI_VERIFICATION_TOKEN and ADMIN_API_KEY.

export const LICENSE_DAYS = 32;                 // 31-day month + 1-day renewal grace
export const LICENSE_SECONDS = LICENSE_DAYS * 86400;
export const KOFI_URL = "https://ko-fi.com/xkuroge";

const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS licenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key_hash TEXT UNIQUE NOT NULL,
    key_plain TEXT NOT NULL,
    email TEXT,
    email_l TEXT,
    from_name TEXT,
    kofi_transaction_id TEXT,
    paid_until REAL NOT NULL,
    revoked INTEGER DEFAULT 0,
    created REAL,
    updated REAL,
    note TEXT DEFAULT '',
    device_fp TEXT,
    session_hash TEXT,
    session_issued REAL
  )`,
  "CREATE UNIQUE INDEX IF NOT EXISTS licenses_email_uq ON licenses(email_l)",
  `CREATE TABLE IF NOT EXISTS kofi_events (
    message_id TEXT PRIMARY KEY,
    kofi_transaction_id TEXT,
    received REAL,
    kind TEXT
  )`,
  `CREATE TABLE IF NOT EXISTS license_payments (
    kofi_transaction_id TEXT PRIMARY KEY,
    license_id INTEGER,
    email_l TEXT,
    message_id TEXT,
    received REAL
  )`,
];

const json = (data, status = 200) => new Response(JSON.stringify(data),
  { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" } });

const fail = (status, code, error) => json({ error, code }, status);

async function sha(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(text)));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function safeEqual(a, b) {
  const aa = new TextEncoder().encode(String(a ?? ""));
  const bb = new TextEncoder().encode(String(b ?? ""));
  const n = Math.max(aa.length, bb.length);
  let diff = aa.length === bb.length ? 0 : 1;
  for (let i = 0; i < n; i++) diff |= (aa[i] || 0) ^ (bb[i] || 0);
  return diff === 0;
}

const run = (env, sql, ...p) => env.DB.prepare(sql).bind(...p);
const all = async (env, sql, ...p) => (await run(env, sql, ...p).all()).results;
const first = async (env, sql, ...p) => (await all(env, sql, ...p))[0] ?? null;
const go = (env, sql, ...p) => run(env, sql, ...p).run();

export async function ensureLicenseTables(env) {
  await env.DB.batch(SCHEMA.map((s) => env.DB.prepare(s)));
  env.__licenseTables = true;
}

const cleanEmail = (e) => String(e || "").trim().toLowerCase().slice(0, 200);
const emailOrNull = (e) => {
  const v = cleanEmail(e);
  return v && v.includes("@") ? v : null;
};
const cleanFp = (fp) => String(fp || "").trim().slice(0, 128);
const cleanKey = (k) => String(k || "").trim().toUpperCase().replace(/[^A-Z0-9-]/g, "").slice(0, 40);
const cleanTx = (t) => String(t || "").trim().slice(0, 80);

function newLicenseKey() {
  const abc = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const chars = [...bytes].map((b) => abc[b % abc.length]);
  return "KURO-" + [0, 4, 8, 12].map((i) => chars.slice(i, i + 4).join("")).join("-");
}
const newSession = () => [...crypto.getRandomValues(new Uint8Array(24))].map((b) => b.toString(16).padStart(2, "0")).join("");

export function licenseHeaders(req) {
  return {
    key: cleanKey(req.headers.get("x-kuro-license") || ""),
    fingerprint: cleanFp(req.headers.get("x-kuro-device") || ""),
    session: String(req.headers.get("x-kuro-session") || "").trim().slice(0, 80),
  };
}

function statusOf(row, now) {
  if (!row) return { ok: false, code: "subscription_required", error: "A monthly Ko-fi subscription is required." };
  if (row.revoked) return { ok: false, code: "revoked", error: "This license has been revoked." };
  if (!(Number(row.paid_until) > now)) return { ok: false, code: "subscription_expired", error: "This subscription has expired. Renew on Ko-fi to keep playing." };
  return { ok: true };
}

async function findByKey(env, key) {
  if (!key) return null;
  return first(env, "SELECT * FROM licenses WHERE key_hash=?", await sha(key));
}
async function findByEmail(env, email) {
  const e = emailOrNull(email);
  if (!e) return null;
  return first(env, "SELECT * FROM licenses WHERE email_l=? ORDER BY paid_until DESC LIMIT 1", e);
}

async function issueSession(env, row, fingerprint, now) {
  const session = newSession();
  await go(env, "UPDATE licenses SET device_fp=?, session_hash=?, session_issued=?, updated=? WHERE id=?",
    fingerprint, await sha(session), now, now, row.id);
  return session;
}

export async function requireLicense(env, req, now) {
  await ensureLicenseTables(env);
  const h = licenseHeaders(req);
  if (!h.key) return fail(403, "subscription_required", "A monthly Ko-fi subscription is required. Enter your license key in the app.");
  if (!h.fingerprint) return fail(403, "subscription_required", "This copy of the app did not send a device fingerprint.");
  const row = await findByKey(env, h.key);
  const st = statusOf(row, now);
  if (!st.ok) return fail(403, st.code, st.error);
  if (!row.device_fp || !row.session_hash) {
    return fail(403, "subscription_required", "Activate this license key in the app first.");
  }
  if (row.device_fp !== h.fingerprint) {
    return fail(403, "device_limit_reached", "This license is already active on another device.");
  }
  if (!h.session || row.session_hash !== await sha(h.session)) {
    return fail(403, "device_limit_reached", "This license session is no longer active on this device. Another device may have taken it.");
  }
  return null;
}

export async function activateLicense(env, body, now) {
  await ensureLicenseTables(env);
  const key = cleanKey(body.key);
  const fingerprint = cleanFp(body.fingerprint);
  if (!key) return fail(403, "subscription_required", "Enter the license key from your Ko-fi subscription.");
  if (!fingerprint || fingerprint.length < 8) return fail(400, "subscription_required", "The app could not read this device's fingerprint.");
  const row = await findByKey(env, key);
  const st = statusOf(row, now);
  if (!st.ok) return fail(403, st.code, st.error);
  // One active device: a new fingerprint takes the slot and the previous session stops working.
  const session = await issueSession(env, row, fingerprint, now);
  return json({
    ok: true, key, session, fingerprint, paid_until: Number(row.paid_until),
    email: row.email || "", from_name: row.from_name || "",
  });
}

export async function claimLicense(env, body, now) {
  await ensureLicenseTables(env);
  const email = emailOrNull(body.email);
  const tx = cleanTx(body.kofi_transaction_id || body.transaction_id);
  const fingerprint = cleanFp(body.fingerprint);
  if (!email) return fail(400, "subscription_required", "Enter the email you used on Ko-fi.");
  if (!tx) return fail(400, "subscription_required", "Enter the Ko-fi transaction ID from your receipt.");
  if (!fingerprint || fingerprint.length < 8) return fail(400, "subscription_required", "The app could not read this device's fingerprint.");
  const pay = await first(env, "SELECT * FROM license_payments WHERE kofi_transaction_id=?", tx);
  let row = pay && pay.license_id ? await first(env, "SELECT * FROM licenses WHERE id=?", pay.license_id) : null;
  if (!row) {
    row = await first(env, "SELECT * FROM licenses WHERE email_l=? AND kofi_transaction_id=?", email, tx);
  }
  if (!row || cleanEmail(row.email_l || row.email) !== email) {
    return fail(403, "subscription_required", "No active subscription matched that email and Ko-fi transaction ID.");
  }
  const st = statusOf(row, now);
  if (!st.ok) return fail(403, st.code, st.error);
  // The email and the transaction ID together prove who paid, so they may move the license to a new PC. As with a key
  // activation there is one active device: the new session replaces the old one, which stops working.
  const session = await issueSession(env, row, fingerprint, now);
  return json({
    ok: true, key: row.key_plain, session, fingerprint, paid_until: Number(row.paid_until),
    email: row.email || email, from_name: row.from_name || "",
  });
}

export async function licenseStatus(env, req, body, now) {
  await ensureLicenseTables(env);
  const h = licenseHeaders(req);
  const key = cleanKey((body && body.key) || h.key);
  const fingerprint = cleanFp((body && body.fingerprint) || h.fingerprint);
  const session = String((body && body.session) || h.session || "").trim();
  if (!key) return fail(403, "subscription_required", "A monthly Ko-fi subscription is required.");
  const row = await findByKey(env, key);
  const st = statusOf(row, now);
  if (!st.ok) return fail(403, st.code, st.error);
  if (!row.device_fp || !row.session_hash) return fail(403, "subscription_required", "Activate this license key in the app first.");
  if (fingerprint && row.device_fp !== fingerprint) {
    return fail(403, "device_limit_reached", "This license is already active on another device.");
  }
  if (session && row.session_hash !== await sha(session)) {
    return fail(403, "device_limit_reached", "This license session is no longer active on this device.");
  }
  return json({ ok: true, paid_until: Number(row.paid_until), email: row.email || "", active: true });
}

function isSubscriptionPayment(payload) {
  const type = String(payload.type || "");
  const flag = payload.is_subscription_payment;
  return type === "Subscription" || flag === true || flag === "true" || flag === 1 || flag === "1";
}

// Ko-fi sends a webhook again, with the same message_id, until it gets a 200. A payment repeated under a new message_id
// but the same transaction ID counts as a repeat only this long: Ko-fi does not say that each monthly renewal gets a
// transaction ID of its own, and a renewal must never be thrown away.
const SAME_TX_SECONDS = 20 * 86400;

// Add one paid month. Everything is written in one transaction (a D1 batch), so a failure at any step leaves nothing
// behind and Ko-fi's retry starts clean. The row in license_payments says the payment has been applied; a row in
// kofi_events alone does not (services before this one wrote the event first and could fail before adding the time).
async function applySubscription(env, payload, messageId, now) {
  const email = String(payload.email || "").trim();
  const emailL = emailOrNull(email);
  const fromName = String(payload.from_name || "").trim().slice(0, 80);
  const tx = cleanTx(payload.kofi_transaction_id);
  const key = newLicenseKey();
  const keyHash = await sha(key);
  const paidUntil = now + LICENSE_SECONDS;
  const payId = tx || "msg:" + (messageId || crypto.randomUUID());
  const fresh = `NOT EXISTS (SELECT 1 FROM license_payments WHERE (message_id<>'' AND message_id=?1) OR (kofi_transaction_id=?2 AND received>?3))
    AND NOT EXISTS (SELECT 1 FROM kofi_events WHERE message_id<>'' AND message_id=?1
      AND (?4='' OR EXISTS (SELECT 1 FROM licenses WHERE kofi_transaction_id=?4)))`;
  const guard = [messageId, payId, now - SAME_TX_SECONDS, tx];
  const res = await env.DB.batch([
    // a payment never takes time away (a longer grant)
    run(env, `UPDATE licenses SET paid_until=max(paid_until, ?5), revoked=0, email=?6, from_name=COALESCE(NULLIF(?7,''), from_name), updated=?8
        WHERE email_l=?9 AND ${fresh}`,
      ...guard, paidUntil, email, fromName, now, emailL),
    run(env, `INSERT INTO licenses (key_hash, key_plain, email, email_l, from_name, kofi_transaction_id, paid_until, revoked, created, updated, note)
        SELECT ?5,?6,?7,?8,?9,'',?10,0,?11,?11,'kofi'
        WHERE NOT EXISTS (SELECT 1 FROM licenses WHERE email_l=?8) AND ${fresh}`,
      ...guard, keyHash, key, email, emailL, fromName, paidUntil, now),
    run(env, `INSERT INTO license_payments (kofi_transaction_id, license_id, email_l, message_id, received)
        SELECT ?2, (SELECT id FROM licenses WHERE key_hash=?5 OR email_l=?6), ?6, ?1, ?7 WHERE ${fresh}
        ON CONFLICT(kofi_transaction_id) DO UPDATE SET license_id=excluded.license_id, email_l=excluded.email_l,
          message_id=excluded.message_id, received=excluded.received`,
      ...guard, keyHash, emailL, now),
    // last, because the guard above reads it
    run(env, `UPDATE licenses SET kofi_transaction_id=?1 WHERE ?1<>'' AND id=(SELECT license_id FROM license_payments
        WHERE kofi_transaction_id=?1 AND message_id=?2 AND received=?3)`, tx, messageId, now),
    // an older service could add the time and then fail to note the payment: note it now, so the buyer can claim with it
    run(env, `INSERT OR IGNORE INTO license_payments (kofi_transaction_id, license_id, email_l, message_id, received)
        SELECT ?1, id, email_l, ?2, ?3 FROM licenses WHERE ?1<>'' AND kofi_transaction_id=?1 LIMIT 1`, tx, messageId, now),
    eventInsert(env, messageId, tx, now, "subscription"),
    run(env, "SELECT email, paid_until FROM licenses WHERE key_hash=?1 OR email_l=?2", keyHash, emailL),
  ]);
  const row = res[6].results[0];
  return { applied: res[2].meta.changes > 0, created: res[1].meta.changes > 0, paid_until: row ? Number(row.paid_until) : 0, email: (row && row.email) || "" };
}

const eventInsert = (env, messageId, tx, now, kind) =>
  run(env, "INSERT OR IGNORE INTO kofi_events (message_id, kofi_transaction_id, received, kind) SELECT ?1,?2,?3,?4 WHERE ?1<>''", messageId, tx, now, kind);

export async function handleKofiWebhook(env, req, now) {
  await ensureLicenseTables(env);
  const secret = env.KOFI_VERIFICATION_TOKEN;
  if (!secret) return fail(503, "subscription_required", "Ko-fi webhook is not configured.");
  const text = await req.text();
  if (text.length > 50000) return fail(413, "subscription_required", "Too large.");
  let payload;
  try {
    const params = new URLSearchParams(text);
    const raw = params.get("data");
    if (!raw) return fail(400, "subscription_required", "Missing Ko-fi data payload.");
    payload = JSON.parse(raw);
  } catch {
    return fail(400, "subscription_required", "Bad Ko-fi payload.");
  }
  if (!payload || typeof payload !== "object") return fail(400, "subscription_required", "Bad Ko-fi payload.");
  if (!safeEqual(payload.verification_token, secret)) return fail(401, "subscription_required", "Invalid verification token.");
  const messageId = String(payload.message_id || payload.kofi_transaction_id || "").trim();
  const tx = cleanTx(payload.kofi_transaction_id);
  if (!isSubscriptionPayment(payload)) {
    const seen = await eventInsert(env, messageId, tx, now, String(payload.type || "other")).run();
    if (messageId && !seen.meta.changes) return json({ ok: true, duplicate: true });
    return json({ ok: true, ignored: true, reason: "not_a_subscription" });
  }
  const r = await applySubscription(env, payload, messageId, now);
  if (!r.applied) return json({ ok: true, duplicate: true });
  return json({ ok: true, created: r.created, paid_until: r.paid_until, email: r.email, duplicate: false });
}

export function adminKeyOk(env, req) {
  const given = req.headers.get("x-admin-key") || req.headers.get("x-admin-api-key") || "";
  if (env.ADMIN_API_KEY && given && safeEqual(given, env.ADMIN_API_KEY)) return true;
  if (env.ADMIN_KEY && given && safeEqual(given, env.ADMIN_KEY)) return true;
  return false;
}

function publicLicense(row, now) {
  if (!row) return null;
  const st = statusOf(row, now);
  return {
    id: row.id, key: row.key_plain, email: row.email || "", from_name: row.from_name || "",
    paid_until: Number(row.paid_until), revoked: !!row.revoked, active: st.ok,
    device_fp: row.device_fp || "", note: row.note || "", created: row.created, updated: row.updated,
    kofi_transaction_id: row.kofi_transaction_id || "",
  };
}

export async function adminLicenses(env, req, path, body, now) {
  if (!adminKeyOk(env, req)) return fail(403, "revoked", "Not allowed.");
  await ensureLicenseTables(env);
  const key = cleanKey(body.key);
  const email = cleanEmail(body.email);
  const row = key ? await findByKey(env, key) : (email ? await findByEmail(env, email) : null);

  if (path === "/admin/license/inspect" || path === "/admin/licenses") {
    if (row) return json({ ok: true, license: publicLicense(row, now) });
    if (path === "/admin/licenses" || body.list) {
      const rows = await all(env, "SELECT * FROM licenses ORDER BY updated DESC LIMIT 200");
      return json({ ok: true, licenses: rows.map((r) => publicLicense(r, now)) });
    }
    return fail(404, "subscription_required", "No license matched that key or email.");
  }

  if (path === "/admin/license/grant") {
    const days = Math.max(1, Math.min(3660, Number(body.days) || LICENSE_DAYS));
    const paidUntil = now + days * 86400;
    const note = String(body.note || "admin grant").slice(0, 200);
    if (row) {
      await go(env, "UPDATE licenses SET paid_until=?, revoked=0, note=?, updated=?, email=COALESCE(NULLIF(?, ''), email), email_l=COALESCE(NULLIF(?, ''), email_l) WHERE id=?",
        Math.max(Number(row.paid_until) || 0, paidUntil), note, now, body.email || "", emailOrNull(email), row.id);
      const fresh = await first(env, "SELECT * FROM licenses WHERE id=?", row.id);
      return json({ ok: true, license: publicLicense(fresh, now) });
    }
    const want = cleanKey(body.key);
    const newKey = want && want.startsWith("KURO-") && want.length >= 14 ? want : newLicenseKey();
    const emailL = emailOrNull(body.email);
    await go(env, `INSERT INTO licenses (key_hash, key_plain, email, email_l, from_name, paid_until, revoked, created, updated, note)
        VALUES (?,?,?,?,?,?,0,?,?,?)`,
      await sha(newKey), newKey, body.email || "", emailL, String(body.from_name || body.name || "").slice(0, 80),
      paidUntil, now, now, note);
    const fresh = await findByKey(env, newKey);
    return json({ ok: true, license: publicLicense(fresh, now) });
  }

  if (path === "/admin/license/revoke") {
    if (!row) return fail(404, "subscription_required", "No license matched that key or email.");
    await go(env, "UPDATE licenses SET revoked=1, session_hash=NULL, updated=? WHERE id=?", now, row.id);
    const fresh = await first(env, "SELECT * FROM licenses WHERE id=?", row.id);
    return json({ ok: true, license: publicLicense(fresh, now) });
  }

  if (path === "/admin/license/unbind") {
    if (!row) return fail(404, "subscription_required", "No license matched that key or email.");
    await go(env, "UPDATE licenses SET device_fp=NULL, session_hash=NULL, session_issued=NULL, updated=? WHERE id=?", now, row.id);
    const fresh = await first(env, "SELECT * FROM licenses WHERE id=?", row.id);
    return json({ ok: true, license: publicLicense(fresh, now) });
  }

  return fail(404, "subscription_required", "Not found.");
}

export function isPublicPath(method, path) {
  if (method === "GET") return true;
  if (path === "/webhooks/kofi") return true;
  if (path === "/license/activate" || path === "/license/claim" || path === "/license/status") return true;
  if (path.startsWith("/admin/")) return true;
  return false;
}
