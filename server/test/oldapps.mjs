// Apps before 1.9.3 must never be sent the Grandmaster list. node --no-warnings server/test/oldapps.mjs
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { makeEnv, call, advance } from "./harness.mjs";
const T0 = Date.UTC(2027, 0, 2, 5) / 1000;
const env = makeEnv();
await advance(env, T0);
const tok = (await call(env, "/register", { name: "Old", race: "zerg" }, { now: T0 + 60 })).data.token;
await advance(env, T0 + 26 * 3600);
async function as(ua, path, body) {
  const realNow = Date.now; Date.now = () => (T0 + 26 * 3600 + 300) * 1000;
  try {
    const headers = { "content-type": "application/json", "user-agent": ua, authorization: "Bearer " + tok };
    const res = await worker.fetch(new Request("http://test" + path, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) }), env, { waitUntil() {} });
    return await res.json();
  } finally { Date.now = realNow; }
}
await call(env, "/ladder", undefined, { now: T0 + 26 * 3600 + 200 });
for (const ua of ["KuroLadder/1.9.2", "KuroLadder/1.9.1", "KuroLadder/1.8.1", "Python-urllib/3.12"]) {
  const w = await as(ua, "/world"); const p = await as(ua, "/ping", { status: {} });
  assert.ok(w && w.lines && !("gm_ids" in w.lines), ua + " /world");
  assert.ok(p.world && p.world.lines && !("gm_ids" in p.world.lines) && p.me, ua + " /ping");
}
for (const ua of ["KuroLadder/1.9.3", "KuroLadder/1.10.0", "KuroLadder/2.0.0"]) {
  const w = await as(ua, "/world"); const p = await as(ua, "/ping", { status: {} });
  assert.ok(Array.isArray(w.lines.gm_ids) && Array.isArray(p.world.lines.gm_ids), ua);
}
console.log("oldapps ok");
