// Ko-fi subscription licenses, expiry, admin revoke, and single-device binding.
//   node --no-warnings server/test/license.mjs
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { makeEnv, call, advance } from "./harness.mjs";
import { LICENSE_DAYS } from "../src/license.js";

const T0 = Date.UTC(2027, 2, 1, 12) / 1000;
const env = makeEnv();
await advance(env, T0);

async function raw(path, { method = "POST", body, headers = {}, now = T0, form = false } = {}) {
  const real = Date.now; Date.now = () => now * 1000;
  try {
    const h = { "user-agent": "KuroLadder/9.9.9", ...headers };
    let payload;
    if (form) {
      h["content-type"] = "application/x-www-form-urlencoded";
      payload = body;
    } else if (body !== undefined) {
      h["content-type"] = "application/json";
      payload = JSON.stringify(body);
    }
    const res = await worker.fetch(new Request("http://test" + path, { method, headers: h, body: payload }), env, { waitUntil() {} });
    const data = await res.json().catch(() => null);
    return { status: res.status, data };
  } finally { Date.now = real; }
}

function kofiForm(payload) {
  return "data=" + encodeURIComponent(JSON.stringify(payload));
}

const sub = (extra = {}) => ({
  verification_token: "kofi-test-token",
  message_id: extra.message_id || "msg-" + Math.random().toString(16).slice(2),
  timestamp: "2027-03-01T12:00:00Z",
  type: "Subscription",
  from_name: "Patreonless",
  amount: "5.00",
  email: "buyer@example.com",
  currency: "USD",
  is_subscription_payment: true,
  is_first_subscription_payment: true,
  kofi_transaction_id: extra.kofi_transaction_id || "tx-1",
  ...extra,
});

// ---- public endpoints stay open
assert.equal((await raw("/health", { method: "GET" })).status, 200);
assert.equal((await raw("/", { method: "GET" })).status, 200);
assert.equal((await raw("/ladder", { method: "GET" })).status, 200);

// ---- webhook token verification
{
  const bad = await raw("/webhooks/kofi", { form: true, body: kofiForm(sub({ verification_token: "wrong" })) });
  assert.equal(bad.status, 401, JSON.stringify(bad.data));
  const missing = await raw("/webhooks/kofi", { form: true, body: "nope=1" });
  assert.equal(missing.status, 400);
  const unset = makeEnv({ KOFI_VERIFICATION_TOKEN: "" });
  const real = Date.now; Date.now = () => T0 * 1000;
  try {
    const res = await worker.fetch(new Request("http://test/webhooks/kofi", {
      method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: kofiForm(sub()),
    }), unset, { waitUntil() {} });
    assert.equal(res.status, 503);
  } finally { Date.now = real; }
}

// ---- donation does not grant a license
{
  const don = await raw("/webhooks/kofi", { form: true, body: kofiForm(sub({ type: "Donation", is_subscription_payment: false, message_id: "don-1", email: "tip@example.com" })) });
  assert.equal(don.status, 200);
  assert.equal(don.data.ignored, true);
}

// ---- subscription creates a key for 32 days
let key, paidUntil;
{
  const r = await raw("/webhooks/kofi", { form: true, body: kofiForm(sub({ message_id: "sub-1" })) });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.created, true);
  paidUntil = r.data.paid_until;
  assert.equal(paidUntil, T0 + LICENSE_DAYS * 86400);
  const inspect = await raw("/admin/license/inspect", { body: { email: "buyer@example.com" }, headers: { "x-admin-key": env.ADMIN_API_KEY } });
  assert.equal(inspect.status, 200, JSON.stringify(inspect.data));
  key = inspect.data.license.key;
  assert.ok(key.startsWith("KURO-"));
  assert.equal(inspect.data.license.active, true);
}

// ---- duplicate webhook is idempotent
{
  const again = await raw("/webhooks/kofi", { form: true, body: kofiForm(sub({ message_id: "sub-1" })) });
  assert.equal(again.status, 200);
  assert.equal(again.data.duplicate, true);
}

// ---- gated endpoints refuse without a license
{
  const denied = await call(env, "/register", { name: "Nolic", race: "zerg" }, { now: T0 + 10, license: false });
  assert.equal(denied.status, 403);
  assert.equal(denied.data.code, "subscription_required");
}

// ---- claim requires email + Ko-fi transaction ID; a correct pair moves the license to the new PC
const fp1 = "device-fingerprint-aaa";
const fp2 = "device-fingerprint-bbb";
let session1;
{
  const emailOnly = await raw("/license/claim", { body: { email: "buyer@example.com", fingerprint: fp1 }, now: T0 + 18 });
  assert.ok(emailOnly.status === 400 || emailOnly.status === 403, JSON.stringify(emailOnly.data));
  assert.equal(emailOnly.data.key, undefined);
  const wrongTx = await raw("/license/claim", { body: { email: "buyer@example.com", kofi_transaction_id: "tx-wrong", fingerprint: fp1 }, now: T0 + 19 });
  assert.ok(wrongTx.status === 400 || wrongTx.status === 403, JSON.stringify(wrongTx.data));
  assert.equal(wrongTx.data.key, undefined);
  const claim = await raw("/license/claim", { body: { email: "buyer@example.com", kofi_transaction_id: "tx-1", fingerprint: fp1 }, now: T0 + 20 });
  assert.equal(claim.status, 200, JSON.stringify(claim.data));
  assert.equal(claim.data.key, key);
  session1 = claim.data.session;
  const st = await raw("/license/status", { body: { key, fingerprint: fp1, session: session1 }, now: T0 + 21 });
  assert.equal(st.status, 200);
  // a wrong email or transaction ID never moves it
  for (const bad of [{ email: "other@example.com", kofi_transaction_id: "tx-1" }, { email: "buyer@example.com", kofi_transaction_id: "tx-wrong" }]) {
    const no = await raw("/license/claim", { body: { ...bad, fingerprint: fp2 }, now: T0 + 22 });
    assert.equal(no.status, 403, JSON.stringify(no.data));
    assert.equal(no.data.key, undefined);
  }
  assert.equal((await raw("/license/status", { body: { key, fingerprint: fp1, session: session1 }, now: T0 + 23 })).status, 200, "a refused claim must not touch the PC in use");
  const move = await raw("/license/claim", { body: { email: "buyer@example.com", kofi_transaction_id: "tx-1", fingerprint: fp2 }, now: T0 + 24 });
  assert.equal(move.status, 200, "a member could not move to a new PC: " + JSON.stringify(move.data));
  assert.equal(move.data.key, key);
  const old = await raw("/license/status", { body: { key, fingerprint: fp1, session: session1 }, now: T0 + 25 });
  assert.equal(old.status, 403, "the old PC still works after the move");
  assert.equal(old.data.code, "device_limit_reached");
  assert.equal((await raw("/license/status", { body: { key, fingerprint: fp2, session: move.data.session }, now: T0 + 25 })).status, 200);
  const back = await raw("/license/claim", { body: { email: "buyer@example.com", kofi_transaction_id: "tx-1", fingerprint: fp1 }, now: T0 + 26 });
  assert.equal(back.status, 200);
  session1 = back.data.session;
}

// ---- register works with the active session
let token;
{
  const lic = { key, session: session1, fingerprint: fp1 };
  const reg = await call(env, "/register", { name: "Buyer", race: "terran" }, { now: T0 + 30, license: lic });
  assert.equal(reg.status, 200, JSON.stringify(reg.data));
  token = reg.data.token;
  const ping = await call(env, "/ping", { status: {} }, { token, now: T0 + 31, license: lic });
  assert.equal(ping.status, 200, JSON.stringify(ping.data));
}

// ---- second device takes the slot; the first session dies
{
  const act2 = await raw("/license/activate", { body: { key, fingerprint: fp2 }, now: T0 + 40 });
  assert.equal(act2.status, 200, JSON.stringify(act2.data));
  const old = await call(env, "/ping", { status: {} }, { token, now: T0 + 41, license: { key, session: session1, fingerprint: fp1 } });
  assert.equal(old.status, 403);
  assert.equal(old.data.code, "device_limit_reached");
  const ping2 = await call(env, "/ping", { status: {} }, { token, now: T0 + 42, license: { key, session: act2.data.session, fingerprint: fp2 } });
  assert.equal(ping2.status, 200, JSON.stringify(ping2.data));
  session1 = act2.data.session;
}

// ---- renewal extends paid_until to now + 32 days
{
  const later = T0 + 10 * 86400;
  const ren = await raw("/webhooks/kofi", {
    form: true, now: later,
    body: kofiForm(sub({ message_id: "sub-2", is_first_subscription_payment: false, kofi_transaction_id: "tx-2" })),
  });
  assert.equal(ren.status, 200, JSON.stringify(ren.data));
  assert.equal(ren.data.created, false);
  assert.equal(ren.data.paid_until, later + LICENSE_DAYS * 86400);
  const inspect = await raw("/admin/license/inspect", { body: { key }, headers: { "x-admin-key": env.ADMIN_API_KEY }, now: later });
  assert.equal(inspect.data.license.key, key, "renewal keeps the same key");
}

// ---- automatic expiry lockout
{
  const inspect = await raw("/admin/license/inspect", { body: { key }, headers: { "x-admin-key": env.ADMIN_API_KEY } });
  const expiredAt = inspect.data.license.paid_until + 1;
  const ping = await call(env, "/ping", { status: {} }, { token, now: expiredAt, license: { key, session: session1, fingerprint: fp2 } });
  assert.equal(ping.status, 403);
  assert.equal(ping.data.code, "subscription_expired");
  const act = await raw("/license/activate", { body: { key, fingerprint: fp2 }, now: expiredAt });
  assert.equal(act.status, 403);
  assert.equal(act.data.code, "subscription_expired");
}

// ---- a new payment after expiry restores access
{
  const inspect = await raw("/admin/license/inspect", { body: { key }, headers: { "x-admin-key": env.ADMIN_API_KEY } });
  const t = inspect.data.license.paid_until + 100;
  const pay = await raw("/webhooks/kofi", { form: true, now: t, body: kofiForm(sub({ message_id: "sub-3", kofi_transaction_id: "tx-3" })) });
  assert.equal(pay.status, 200);
  const act = await raw("/license/activate", { body: { key, fingerprint: fp2 }, now: t + 1 });
  assert.equal(act.status, 200, JSON.stringify(act.data));
  session1 = act.data.session;
  const ping = await call(env, "/ping", { status: {} }, { token, now: t + 2, license: { key, session: session1, fingerprint: fp2 } });
  assert.equal(ping.status, 200, JSON.stringify(ping.data));
}

// ---- admin grant / inspect / revoke
{
  const no = await raw("/admin/license/grant", { body: { email: "beta@example.com", days: 7 }, headers: { "x-admin-key": "nope" } });
  assert.equal(no.status, 403);
  const grant = await raw("/admin/license/grant", { body: { email: "beta@example.com", days: 7, note: "beta" }, headers: { "x-admin-key": env.ADMIN_API_KEY }, now: T0 + 50 });
  assert.equal(grant.status, 200, JSON.stringify(grant.data));
  const beta = grant.data.license.key;
  const act = await raw("/license/activate", { body: { key: beta, fingerprint: fp1 }, now: T0 + 51 });
  assert.equal(act.status, 200);
  const rev = await raw("/admin/license/revoke", { body: { key: beta }, headers: { "x-admin-key": env.ADMIN_API_KEY }, now: T0 + 52 });
  assert.equal(rev.status, 200);
  assert.equal(rev.data.license.revoked, true);
  const denied = await raw("/license/activate", { body: { key: beta, fingerprint: fp1 }, now: T0 + 53 });
  assert.equal(denied.status, 403);
  assert.equal(denied.data.code, "revoked");
}

// ---- is_subscription_payment true even if type is Donation
{
  const r = await raw("/webhooks/kofi", {
    form: true, now: T0 + 60,
    body: kofiForm(sub({ type: "Donation", is_subscription_payment: true, message_id: "sub-flag", email: "flag@example.com", kofi_transaction_id: "tx-flag" })),
  });
  assert.equal(r.status, 200);
  assert.equal(r.data.created, true);
}

// ---- concurrent identical webhooks create exactly one license row
{
  const env2 = makeEnv();
  await advance(env2, T0);
  const body = kofiForm(sub({ message_id: "race-1", email: "race@example.com", kofi_transaction_id: "tx-race" }));
  const post = () => worker.fetch(new Request("http://test/webhooks/kofi", {
    method: "POST", headers: { "content-type": "application/x-www-form-urlencoded", "user-agent": "KuroLadder/9.9.9" }, body,
  }), env2, { waitUntil() {} });
  const [a, b] = await Promise.all([post(), post()]);
  assert.equal(a.status, 200);
  assert.equal(b.status, 200);
  const rows = env2.DB.raw.prepare("SELECT id, email_l FROM licenses WHERE email_l=?").all("race@example.com");
  assert.equal(rows.length, 1, "concurrent webhook deliveries must not create two licenses");
}

// ---- a Ko-fi payment never shortens time the license already has (a long admin grant, then a monthly payment)
{
  const admin = { "x-admin-key": env.ADMIN_API_KEY };
  const grant = await raw("/admin/license/grant", { body: { email: "longterm@example.com", days: 365 }, headers: admin, now: T0 + 70 });
  const until = grant.data.license.paid_until;
  await raw("/webhooks/kofi", { form: true, now: T0 + 80, body: kofiForm(sub({ message_id: "long-1", email: "longterm@example.com", kofi_transaction_id: "tx-long" })) });
  const after = await raw("/admin/license/inspect", { body: { key: grant.data.license.key }, headers: admin, now: T0 + 81 });
  assert.equal(after.data.license.paid_until, until, "a monthly payment cut a year's grant short");
}

// ---- after the owner unbinds a license, its status is not "active" on a PC every gated call would refuse
{
  const admin = { "x-admin-key": env.ADMIN_API_KEY };
  const key = (await raw("/admin/license/grant", { body: { email: "mover@example.com", days: 30 }, headers: admin, now: T0 + 90 })).data.license.key;
  const act = (await raw("/license/activate", { body: { key, fingerprint: fp1 }, now: T0 + 91 })).data;
  const status = () => raw("/license/status", { body: { key, fingerprint: fp1, session: act.session }, now: T0 + 93 });
  assert.equal((await status()).status, 200);
  await raw("/admin/license/unbind", { body: { key }, headers: admin, now: T0 + 92 });
  const st = await status();
  assert.equal(st.status, 403, "status said active for a license bound to no PC");
  assert.equal(st.data.code, "subscription_required");
}

console.log("license: all checks passed");
