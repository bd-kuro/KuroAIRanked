// 7a8205a, 9745037. A legacy poll must not strip a newer app's next response.
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
globalThis.fetch = async () => { throw Error("Unexpected network"); };
const load = name => import(pathToFileURL(resolve("server", name)));
const { makeEnv, call, advance, ensureTestLicense, licenseHeaderMap } = await load("test/harness.mjs");
const worker = (await load("src/index.js")).default;
const env = makeEnv();
const now = Date.UTC(2027,0,1,5)/1000;
await advance(env, now);
await call(env, "/ladder", undefined, { now });
const { token } = (await call(env, "/register", {name:"ClientX", race:"zerg"}, {now})).data;
assert.ok(token);
const lic = await ensureTestLicense(env, now);
const set = env.DB.raw.prepare("INSERT OR REPLACE INTO meta(key,value) VALUES ('world',?)");
const realNow = Date.now;
let count = 0;
try {
  Date.now = () => now * 1000;
  for (const n of [0,1,49,50]) {
    const shared = { t:now, lines:{gm_n:n, gm_ids:Array.from({length:n},(_,i)=>i%2?i:-i-1)} };
    const legacy = { t:now, lines:{gm_n:n} };
    set.run(JSON.stringify(shared));
    for (const major of [0,1,2]) for (const minor of [0,8,9,10,99]) for (const patch of [0,1,2,3,4,99]) {
      const modern = major>1 || major===1 && (minor>9 || minor===9 && patch>=3);
      const headers = {"user-agent":"KuroLadder/"+[major,minor,patch].join("."), authorization:"Bearer "+token, "content-type":"application/json", ...licenseHeaderMap(lic)};
      for (const ping of [true,false]) {
        const request = new Request("http://test/"+(ping?"ping":"world"),ping?{headers,method:"POST",body:"{}"}:{headers});
        const response = await worker.fetch(request,env,{waitUntil(){}});
        assert.equal(response.status,200);
        const data = await response.json();
        assert.deepEqual(ping ? data.world : data, modern ? shared : legacy);
        count++;
      }
    }
  }
} finally { Date.now = realNow; env.DB.raw.close(); }
console.log("Pass", count, "polls across old and current membership formats");
