// Drive the service in tests: env with a fake D1, and helpers to call it with a chosen clock.
import worker from "../src/index.js";
import { makeDB } from "./d1shim.mjs";

export const TEST_FP = "testdevicefingerprint01";
export const TEST_ADMIN = "test";

export function makeEnv(extra = {}) {
  return {
    DB: makeDB(), ADMIN_KEY: "test", ADMIN_API_KEY: "test-admin-api-key",
    KOFI_VERIFICATION_TOKEN: "kofi-test-token", ALLOW_SQL: "1", MIN_GAME_S: "0", ...extra,
  };
}

const GATED = (path) => {
  const p = String(path || "").split("?")[0];
  if (p.startsWith("/admin")) return false;
  if (p.startsWith("/license/")) return false;
  if (p === "/webhooks/kofi") return false;
  return true;
};

export async function ensureTestLicense(env, now) {
  if (env.__testLicense) return env.__testLicense;
  const t = now || Date.now() / 1000;
  const grant = await rawCall(env, "/admin/license/grant", { email: "tester@example.com", days: 400, note: "test harness", key: "KURO-TEST-TEST-TEST-TEST" }, { now: t, admin: env.ADMIN_API_KEY || env.ADMIN_KEY });
  if (grant.status !== 200) throw new Error("grant failed: " + JSON.stringify(grant.data));
  const key = grant.data.license.key;
  const act = await rawCall(env, "/license/activate", { key, fingerprint: TEST_FP }, { now: t });
  if (act.status !== 200) throw new Error("activate failed: " + JSON.stringify(act.data));
  env.__testLicense = { key, session: act.data.session, fingerprint: TEST_FP };
  return env.__testLicense;
}

export function licenseHeaderMap(lic) {
  return {
    "x-kuro-license": lic.key,
    "x-kuro-device": lic.fingerprint,
    "x-kuro-session": lic.session,
  };
}

async function rawCall(env, path, body, { token, now, admin, headers: extra } = {}) {
  const realNow = Date.now;
  if (now) Date.now = () => now * 1000;
  try {
    const headers = { "content-type": "application/json", "x-admin-key": admin || "test", "user-agent": "KuroLadder/9.9.9", ...(extra || {}) };
    if (token) headers.authorization = "Bearer " + token;
    const req = new Request("http://test" + path, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) });
    const res = await worker.fetch(req, env, { waitUntil() {} });
    const ct = res.headers.get("content-type") || "";
    const data = ct.includes("json") ? await res.json() : await res.arrayBuffer();
    return { status: res.status, data };
  } finally { Date.now = realNow; }
}

export async function call(env, path, body, { token, now, license } = {}) {
  const realNow = Date.now;
  if (now) Date.now = () => now * 1000;
  try {
    const headers = { "content-type": "application/json", "x-admin-key": "test", "user-agent": "KuroLadder/9.9.9" };
    if (token) headers.authorization = "Bearer " + token;
    const methodPost = body !== undefined;
    if (methodPost && GATED(path) && license !== false) {
      const lic = license || await ensureTestLicense(env, now);
      Object.assign(headers, licenseHeaderMap(lic));
    }
    const req = new Request("http://test" + path, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) });
    const res = await worker.fetch(req, env, { waitUntil() {} });
    const ct = res.headers.get("content-type") || "";
    const data = ct.includes("json") ? await res.json() : await res.arrayBuffer();
    return { status: res.status, data };
  } finally { Date.now = realNow; }
}
export const sql = (env, q, ...p) => env.DB.raw.prepare(q).all(...p).map((r) => ({ ...r }));
// Run the ladder forward to `until` (unix seconds), a day at a time.
export async function advance(env, until, stepsPerCall = 1440) {
  for (;;) {
    const r = await call(env, "/admin/tick", { now: until, steps: stepsPerCall });
    if (r.status !== 200) throw new Error(JSON.stringify(r.data));
    if (r.data.steps === 0 || r.data.behind === 0) return r.data;
  }
}
