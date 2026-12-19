// Run the service locally on a fake database, for testing the app against it:
//   node --no-warnings server/test/serve.mjs 8799          (KL_FAKE_AI=1 in front: see below)
// then start the app with KL_ONLINE_URL=http://127.0.0.1:8799
import http from "node:http";
import worker from "../src/index.js";
import { makeEnv, advance, ensureTestLicense, call } from "./harness.mjs";
async function callGrantHelper(env, now) {
  await call(env, "/admin/license/grant", { email: "helper@example.com", days: 400, note: "qa helper", key: "KURO-TEST-TEST-TEST-TWO" }, { now });
}

const port = Number(process.argv[2]) || 8799;
// KL_FAKE_AI=1 gives the service a stand-in for Workers AI (canned lines, no network), so the bots' conversations
// (src/convos.js) can be tried end to end; a few are written at once so the app has something to download.
let said = 0;
// The service checks that a script is about its game (src/convowords.js), so the stand-in talks about the game it was asked for.
// It writes only A and B, makes no claim about anyone's league or streak (the service checks those against the ladder,
// src/convofacts.js), and answers whispers (src/whispers.js) with {"text": ...}.
const DM_LINES = ["gg, that one was sweaty", "ggs, nice hands", "gg wp, you read that well", "ok gg, i need a rematch", "gg, my macro fell apart",
  "gg, good scouting", "gg, i got greedy", "gg, fun game honestly"];
const DM_ORG = ["our scouts keep bringing you up lol", "heard your name in practice chat today", "the org's been watching your games, keep it up"];
const DM_BACK = ["yo, you around? been a while", "you alive? ladder missed you", "back on tonight?"];
const DM_GRATS = ["grats man, deserved", "ok you're climbing fast", "nice run, keep going"];
const fakeAI = { run: async (model, input) => {
  const n = ++said, all = JSON.stringify(input.messages), dota = /Dota 2/.test(all.slice(0, 400));
  // whispers a bot sends first (src/botdms.js): a short line that differs each time (the service never repeats one)
  if (/sending another player a private whisper first/.test(all.slice(0, 400))) {
    const ev = String(input.messages[1].content).split("EVENT: ")[1] || "";
    const pool = /the org/.test(ev) ? DM_ORG : /friends list/.test(ev) ? DM_BACK : /promoted|placed|in a row/.test(ev) ? DM_GRATS : DM_LINES;
    return { response: JSON.stringify({ text: pool[n % pool.length] }) };
  }
  if (/answering a private whisper/.test(all.slice(0, 400))) return { response: JSON.stringify({ text: `whisper reply ${n}: ${dota ? "need a pos 5?" : "queueing in a sec, gl"}` }) };
  if (/You check short chat logs/.test(all.slice(0, 300))) return { response: '{"follows":true,"facts":true,"people":true,"ending":true}' };
  // every line carries its number between the words, so the service's repetition check lets each script through
  const k = "t" + n, w = (t) => t.split(" ").map((x, i) => (i % 2 ? x : k + " " + x)).join(" ");
  return { response: JSON.stringify({ lines: [
    { who: "A", text: w("rough night on the ladder") }, { who: "B", text: w("what killed you") },
    { who: "A", text: w(dota ? "the same pudge every game" : "the same roach push every game") },
    { who: "B", text: w(dota ? "buy wards and a tp then" : "scout at 2 min then") },
    { who: "A", text: w("fair, queueing") }] }) };
} };
// DM_CHANCE=1 in front: every real event may start a bot's whisper (the caps still apply), for tests
const env = makeEnv({ ...(process.env.KL_FAKE_AI ? { AI: fakeAI } : {}), ...(process.env.DM_CHANCE ? { DM_CHANCE: process.env.DM_CHANCE } : {}) });
const start = Math.floor(Date.now() / 1000);
if (process.env.KL_FAKE_AI) for (let k = 8; k > 0; k--) await advance(env, start - k * 240);
await advance(env, start);
const testLic = await ensureTestLicense(env, start);
await callGrantHelper(env, start);
console.log("test license", testLic.key);
setInterval(() => advance(env, Math.floor(Date.now() / 1000)).catch((e) => console.error(e)), 60000);
http.createServer(async (req, res) => {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const body = Buffer.concat(chunks);
  const headers = { ...req.headers };
  delete headers["accept-encoding"];
  const r = await worker.fetch(new Request("http://local" + req.url, { method: req.method, headers,
    body: ["GET", "HEAD"].includes(req.method) ? undefined : body }), env, { waitUntil() {} });
  const out = Buffer.from(await r.arrayBuffer());
  res.writeHead(r.status, { "content-type": r.headers.get("content-type") || "application/json" });
  res.end(out);
}).listen(port, "127.0.0.1", () => console.log("listening on", port));
