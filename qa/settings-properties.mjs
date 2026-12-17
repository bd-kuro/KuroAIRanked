// 985fb8d. Run from repository root with node qa/settings-properties.mjs.
// Exercise the actual legacy settings handlers with a synthetic document.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Script } from "node:vm";

const source = readFileSync("app/kuroladder/web/app.js", "utf8");
const start = source.indexOf('$("#page").onchange', source.indexOf("function pageSettings("));
const end = source.indexOf('$("#modeswitch").onclick', start);
assert.ok(start >= 0 && end > start);
const handlers = new Script(source.slice(start, end));
let cases = 0;
for (let n = 1; n <= 6; n++) {
  const boxes = Array.from({length:n}, (_, i) => ({dataset: {map: "M"+i}, checked:true}));
  const ui = {}, messages = [], writes = [];
  const $ = selector => ui[selector] ??= {};
  const S = {maps: boxes.slice()};
  let fail = false;
  let finish, markStarted;
  const started = new Promise(resolve => { markStarted = resolve; });
  const pending = new Promise(resolve => { finish = resolve; });
  handlers.runInNewContext({
    $, S, document: {querySelectorAll: () => boxes},
    pageSettings: () => {}, refreshState: () => { markStarted(); return pending; },
    toast: msg => messages.push(msg),
    api: async (route, body) => {
      if (fail) throw Error("Save failed");
      writes.push([route, body.maps_off, body.veto_map]);
    },
  });
  const change = $("#mappool").onchange;
  const first = change();
  await started;
  assert.equal(S.maps, null);
  const jobs = [first];
  for (let mask = 0; mask < (1 << n); mask++) {
    const off = [];
    boxes.forEach((b,i) => {
      b.checked = !(mask & (1 << i));
      if (!b.checked) off.push(b.dataset.map);
    });
    const count = writes.length;
    jobs.push(change());
    if (off.length === n) {
      assert.equal(writes.length, count);
      assert.equal(messages.pop(), "Keep at least one map on.");
    } else {
      assert.equal(writes.length, count+1);
      assert.deepEqual(writes.at(-1), ["settings", off.join(","), ""]);
    }
    cases++;
  }
  finish();
  await Promise.all(jobs);
  fail = true;
  boxes[0].checked = true;
  await change();
  await $("#page").onchange({target:{dataset:{k:"mute_bot"},checked:true}});
  await $("#save").onclick();
  assert.deepEqual(messages, Array(3).fill("Save failed"));
}
console.log("Passed", cases, "map subsets during refresh and 18 save failures");
