// The service on a fake database with a few days of ladder behind it (so bots are rated and clans have ratings),
// for trying the app's Clans pages:  node --no-warnings server/test/serve_clans.mjs 8821 [days]
// then start the app with KL_ONLINE_URL=http://127.0.0.1:8821 (app/kuroladder/tests/ui_clans.py does both).
import http from "node:http";
import worker from "../src/index.js";
import { makeEnv, advance, ensureTestLicense } from "./harness.mjs";

const port = Number(process.argv[2]) || 8821, days = Number(process.argv[3]) || 3;
const env = makeEnv();
const now = Math.floor(Date.now() / 1000);
for (let d = days; d >= 0; d--) await advance(env, now - d * 86400);
const testLic = await ensureTestLicense(env, now);
const { call } = await import("./harness.mjs");
await call(env, "/admin/license/grant", { email: "helper@example.com", days: 400, note: "qa helper", key: "KURO-TEST-TEST-TEST-TWO" }, { now });
setInterval(() => advance(env, Math.floor(Date.now() / 1000)).catch((e) => console.error(e)), 60000);
http.createServer(async (req, res) => {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const headers = { ...req.headers };
  delete headers["accept-encoding"];
  const r = await worker.fetch(new Request("http://local" + req.url, { method: req.method, headers,
    body: ["GET", "HEAD"].includes(req.method) ? undefined : Buffer.concat(chunks) }), env, { waitUntil() {} });
  res.writeHead(r.status, { "content-type": r.headers.get("content-type") || "application/json" });
  res.end(Buffer.from(await r.arrayBuffer()));
}).listen(port, "127.0.0.1", () => console.log("listening on", port));
