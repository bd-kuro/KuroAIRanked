// Apps before 1.9.3 must never be sent the Grandmaster list. node --no-warnings server/test/oldapps.mjs
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { makeEnv, call, advance, ensureTestLicense, licenseHeaderMap } from "./harness.mjs";
const T0 = Date.UTC(2027, 0, 2, 5) / 1000;
const env = makeEnv();
await advance(env, T0);
const tok = (await call(env, "/register", { name: "Old", race: "zerg" }, { now: T0 + 60 })).data.token;
await advance(env, T0 + 26 * 3600);
const lic = await ensureTestLicense(env, T0);
async function as(ua, path, body) {
  const realNow = Date.now; Date.now = () => (T0 + 26 * 3600 + 300) * 1000;
  try {
    const headers = { "content-type": "application/json", "user-agent": ua, authorization: "Bearer " + tok, ...licenseHeaderMap(lic) };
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
// Bot conversations (now up to 9 lines and a cast): older apps ask without max and play only 3 to 7 lines by
// A, B or C, at least two of them (social.py _convo_clean). They must only be sent scripts that fit that.
{
  const { VERSION } = await import("../src/convos.js");
  const L = (n) => Array.from({ length: n }, (_, i) => ({ who: "AB"[i % 2], text: "line " + i }));
  env.DB.raw.prepare("INSERT OR REPLACE INTO meta (key, value) VALUES ('convos_sc2', ?)").run(JSON.stringify([
    { id: 50, ts: 1, topic: "t", kind: "story", model: "m", v: VERSION, lines: L(8), cast: { A: { id: 1, name: "x", race: "zerg", league: "Gold 1" }, B: { id: 2, name: "y", race: "terran", league: "Gold 2" } } },
    { id: 51, ts: 1, topic: "t", kind: "advice", model: "m", v: VERSION, lines: L(5), cast: { A: { id: 1, name: "x", race: "zerg", league: "Gold 1" }, B: { id: 2, name: "y", race: "terran", league: "Gold 2" } } }]));
  for (const ua of ["KuroLadder/1.9.11", "KuroLadder/1.8.1", "Python-urllib/3.12"]) {
    const c = await as(ua, "/convos?game=sc2&after=0");
    assert.deepEqual(c.convos.map((x) => x.id), [51], ua + " /convos");
    for (const x of c.convos) assert.ok(x.lines.length >= 3 && x.lines.length <= 7 && x.lines.every((l) => "ABC".includes(l.who) && typeof l.text === "string") && new Set(x.lines.map((l) => l.who)).size >= 2);
  }
  assert.deepEqual((await as("KuroLadder/1.9.12", "/convos?game=sc2&after=0&max=9")).convos.map((x) => x.id), [50, 51]);
}
console.log("oldapps ok");
