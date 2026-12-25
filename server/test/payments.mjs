// A Ko-fi payment is applied exactly once, whatever fails on the way. Every database write is made to fail in turn.
//   node --no-warnings server/test/payments.mjs
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { makeEnv, call, advance, sql } from "./harness.mjs";
import { LICENSE_SECONDS } from "../src/license.js";

const T0 = Date.UTC(2027, 2, 1, 12) / 1000;
const DAY = 86400;
const EMAIL = "member@example.com";
const env = makeEnv();
await advance(env, T0);

async function pay(n, now, extra = {}) {
  const payload = { verification_token: env.KOFI_VERIFICATION_TOKEN, message_id: "msg-" + n, kofi_transaction_id: "fake-tx-" + n, type: "Subscription",
    is_subscription_payment: true, from_name: "Member", email: EMAIL, ...extra };
  const real = Date.now; Date.now = () => now * 1000;
  try {
    const res = await worker.fetch(new Request("http://test/webhooks/kofi", { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" },
      body: "data=" + encodeURIComponent(JSON.stringify(payload)) }), env, { waitUntil() {} });
    return { status: res.status, data: await res.json() };
  } finally { Date.now = real; }
}
const lic = (email = EMAIL) => sql(env, "SELECT * FROM licenses WHERE email_l=?", email);
const until = (email) => lic(email)[0].paid_until;
const claim = (n, now, email = EMAIL) => call(env, "/license/claim", { email, kofi_transaction_id: "fake-tx-" + n, fingerprint: "fingerprint-one" }, { now });

// Make the n-th write of the service's next requests fail, the way D1 does when it is having trouble. A write in a batch
// takes the rest of its batch down with it (a D1 batch is one transaction).
const db = env.DB;
let writes = 0, failAt = 0;
const isWrite = (q) => /^\s*(insert|update|delete)/i.test(q);
const boom = (q) => { if (isWrite(q) && ++writes === failAt) throw new Error("D1_ERROR: made to fail"); };
const wrap = (st) => ({ ...st, bind: (...p) => wrap(st.bind(...p)), run: async () => { boom(st.sql); return st.run(); } });
env.DB = { ...db, prepare: (q) => wrap(db.prepare(q)), batch: async (list) => { list.forEach((s) => boom(s.sql)); return db.batch(list); } };

// ---- every write fails once: for a new member, then for a renewal
let n = 0, now = T0;
for (const kind of ["new", "renewal"]) {
  let failures = 0;
  for (let k = 1; k <= 12; k++) {
    const email = kind === "new" ? `new${k}@example.com` : EMAIL;
    if (kind === "renewal") { await pay(++n, now); now += 31 * DAY; }
    n += 1; writes = 0; failAt = k;
    const r = await pay(n, now, { email });
    const failed = r.status !== 200;
    failAt = 0;
    if (!failed) break;
    failures += 1;
    const retry = await pay(n, now + 60, { email });
    assert.equal(retry.status, 200, JSON.stringify(retry.data));
    assert.equal(lic(email).length, 1, `${kind}: write ${k} failed and Ko-fi's retry made no license`);
    assert.ok(until(email) >= now + LICENSE_SECONDS, `${kind}: write ${k} failed, Ko-fi's retry was answered ${JSON.stringify(retry.data)}, and the member never got the month`);
    assert.equal((await claim(n, now + 61, email)).status, 200, `${kind}: write ${k} failed and the payment cannot be claimed`);
    const got = until(email);
    assert.equal((await pay(n, now + 5 * DAY, { email })).data.duplicate, true);
    assert.equal(until(email), got, `${kind}: a repeat of the payment added time`);
    now += 40 * DAY;
  }
  assert.ok(failures > 0, "nothing was made to fail");
}

// ---- a repeat never adds time: later, under a new message, or after other payments
{
  now += 100 * DAY;
  const a = ++n, b = ++n;
  await pay(a, now);
  const t = until();
  assert.equal((await pay(a, now + 3 * DAY)).data.duplicate, true);
  assert.equal((await pay(a, now + 3 * DAY, { message_id: "msg-resent" })).data.duplicate, true);
  assert.equal(until(), t);
  await pay(b, now + 31 * DAY);
  const u = until();
  assert.equal(u, now + 31 * DAY + LICENSE_SECONDS);
  assert.equal((await pay(a, now + 60 * DAY)).data.duplicate, true, "an old payment sent again added time");
  assert.equal(until(), u);
}

// ---- a repeat does not undo a revoke
{
  sql(env, "UPDATE licenses SET revoked=1 WHERE email_l=?", EMAIL);
  await pay(n, now + 32 * DAY);
  assert.equal(lic()[0].revoked, 1);
}

// ---- renewals that carry the same transaction ID as the first payment still count (Ko-fi does not say they cannot)
{
  const same = { email: "sametx@example.com", kofi_transaction_id: "fake-tx-same" };
  for (let m = 0; m < 3; m++) {
    const t = now + m * 31 * DAY;
    await pay("same" + m, t, same);
    assert.equal(until(same.email), t + LICENSE_SECONDS, "renewal " + m + " was thrown away");
    await pay("same" + m, t + 2 * DAY, same);
    assert.equal(until(same.email), t + LICENSE_SECONDS);
  }
}

// ---- what the service before this one could leave behind when it failed half way
{
  const email = "older@example.com";
  await pay("old1", now, { email });
  const t = now + 31 * DAY;
  sql(env, "INSERT INTO kofi_events (message_id, kofi_transaction_id, received, kind) VALUES ('msg-old2','fake-tx-old2',?,'subscription')", t);
  const r = await pay("old2", t + 60, { email });                    // the event is there, the time is not: the retry adds it
  assert.equal(until(email), t + 60 + LICENSE_SECONDS);
  assert.equal(r.data.duplicate, false);
  const u = t + 31 * DAY;
  sql(env, "INSERT INTO kofi_events (message_id, kofi_transaction_id, received, kind) VALUES ('msg-old3','fake-tx-old3',?,'subscription')", u);
  sql(env, "UPDATE licenses SET paid_until=?, kofi_transaction_id='fake-tx-old3' WHERE email_l=?", u + LICENSE_SECONDS, email);
  assert.equal((await pay("old3", u + DAY, { email })).data.duplicate, true);      // the time is there, the payment row is not
  assert.equal(until(email), u + LICENSE_SECONDS, "a payment was applied twice");
  assert.equal((await claim("old3", u + DAY, email)).status, 200);
}

// ---- copies that arrive together count once
{
  const email = "together@example.com";
  const all = await Promise.all([1, 2, 3].map(() => pay("tog", now, { email })));
  assert.ok(all.every((r) => r.status === 200));
  assert.equal(all.filter((r) => r.data.created).length, 1);
  assert.equal(lic(email).length, 1);
}
console.log("payments: all checks passed");
