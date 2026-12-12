// Run the service locally on a fake database, for testing the app against it:
//   node --no-warnings server/test/serve.mjs 8799          (KL_FAKE_AI=1 in front: see below)
// then start the app with KL_ONLINE_URL=http://127.0.0.1:8799
import http from "node:http";
import worker from "../src/index.js";
import { makeEnv, advance } from "./harness.mjs";

const port = Number(process.argv[2]) || 8799;
// KL_FAKE_AI=1 gives the service a stand-in for Workers AI (canned lines, no network), so the bots' conversations
// (src/convos.js) can be tried end to end; a few are written at once so the app has something to download.
let said = 0;
const fakeAI = { run: async () => { const n = ++said; return { response: JSON.stringify({ lines: [
  { who: "A", text: `model talk ${n}: lost three in a row tonight` }, { who: "B", text: `model talk ${n}: to what` },
  { who: "A", text: `model talk ${n}: the same build every time` }, { who: "C", text: `model talk ${n}: sounds like scouting is optional for you` },
  { who: "A", text: `model talk ${n}: it is a lifestyle` }] }) }; } };
const env = makeEnv(process.env.KL_FAKE_AI ? { AI: fakeAI } : {});
const start = Math.floor(Date.now() / 1000);
if (process.env.KL_FAKE_AI) for (let k = 8; k > 0; k--) await advance(env, start - k * 240);
await advance(env, start);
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
