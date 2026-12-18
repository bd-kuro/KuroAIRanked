// Node 24. Run from the project root with node --no-warnings server/test/rating-properties.mjs.
// Only the local Worker entry gets extra exports, in memory. No real bindings.
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
const file = name => pathToFileURL(resolve("server", name)).href;
const index = file("src/index.js");
const hooks = registerHooks({
  load(url, context, next) {
    const module = next(url, context);
    if (url !== index) return module;
    return { ...module, source: module.source + "\nexport { humanDelta, botDelta, expected, tierIndex, gmMembers, est, bump, linesFrom };" };
  },
});
const { humanDelta, botDelta, expected, tierIndex, gmMembers, est, bump, linesFrom } = await import(index);
hooks.deregister();
globalThis.fetch = async () => { throw Error("Network unavailable in offline properties"); };
const { makeEnv, advance, call, sql } = await import(file("test/harness.mjs"));
const close = (a,b) => assert.ok(Math.abs(a-b) < 1e-9, `${a} != ${b}`);
const player = (mmr, games = 200) => ({
  mmr, peak: mmr, placements_left: 0, s_wins: games, s_losses: 0, streak: 0,
});
const outcomes = [false, true];
const seasons = [0, 1, 2, 3];
const above = 7400;

// Every integral separation of a human [800,7400] and bot [600,7400].
// The underlying odds are translation-invariant. Pre-floor raw bot updates
// should cancel to roundoff for two bots with the same provisional count.
let prev = -1;
for (let gap = -6600; gap <= 6800; gap++) {
  const a = Math.max(800, 600 + gap), b = a - gap;
  const odds = expected(a,b);
  assert.ok(odds >= prev && odds <= 1);
  prev = odds;
  close(odds + expected(b,a), 1);
  for (const season of seasons) {
    for (const won of outcomes) {
      for (const games of [0,4,5,20,200]) {
        const d = botDelta(player(a, games), b, won, season);
        assert.ok(Math.abs(d) <= 455.4 + 1e-10 && (won ? d >= 0 : d <= 0));
        close(d + botDelta(player(b, games), a, !won, season), 0);
      }
      const p = { ...player(a, 0), placements_left: 5, peak: 0 };
      const full = humanDelta(p,b,won,season);
      assert.ok((won ? full : -full) >= 300 && Math.abs(full) <= 500);
      const repeat = humanDelta({ ...p, peak: 1000, streak: 12 }, b, won, season);
      close(repeat, season % 3 ? full/3 : full);
    }
  }
}
console.log("Pass: odds, raw bot reciprocity and placement bounds for 13,401 gaps");

// Every player/opponent integer pair in these ranges at a mature soft act.
// This includes both sides of all discontinuous tier boundaries.
let pairs = 0;
for (let mmr = 800; mmr <= above; mmr++) {
  const p = player(mmr);
  const tier = tierIndex(mmr);
  assert.ok(tierIndex(mmr-1) <= tier);
  for (let opp = 600; opp <= above; opp++) {
    const gap = tier - tierIndex(opp);
    const win = humanDelta(p,opp,true,1), loss = humanDelta(p,opp,false,1);
    const near = Math.abs(gap) <= 2;
    if (!(win >= (near ? 50 : 30) && win <= 50 &&
          loss <= (near ? -50 : -30) && loss >= -50)) throw Error(`Mismatch at ${mmr} vs ${opp}`);
    pairs++;
  }
}
console.log("Pass: mature minimum, maximum and sign for",pairs,"rating pairs");

// The distant-match minimum is applied before existing streak bonuses.
close(humanDelta({ ...player(4007.7,6), streak:5 },2224.8,true,1),48);
close(humanDelta({ ...player(2224.8,6), streak:-2 },4007.7,false,1),-34.5);

// All nonempty binary result sequences of length <= 12. The independent
// oracle reads the suffix of the history, rather than using prior streak.
for (let n = 1; n <= 12; n++) {
  for (let bits = 0; bits < 2**n; bits++) {
    const p = { ...player(3000,0), wins:0, losses:0 };
    const history = bits.toString(2).padStart(n,"0");
    for (const [i,v] of [...history].entries()) {
      const won = v === "1";
      const delta = humanDelta(p,3000,won,1);
      bump(p,won,i);
      const len = history.slice(0,i+1).match(/0+$|1+$/)[0].length;
      assert.equal(p.streak, won ? len : -len);
      close(delta, (won ? 50 : -50) * [0,1,1,1.15,1.3,1.45,1.6][Math.min(len,6)]);
    }
    assert.equal(p.wins, history.split("1").length - 1);
    assert.equal(p.losses, n - p.wins);
    assert.equal(p.s_wins,p.wins);
    assert.equal(p.s_losses,p.losses);
    assert.equal(p.last_played, n-1);
  }
}
console.log("Pass: streaks, records and multipliers on 8,190 histories");

// In-memory SQLite stub for the actual daily and same-day GM selection.
const T = Date.UTC(2027,0,2,5)/1000;
const env = makeEnv();
env.DB.raw.exec("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)");
const set = env.DB.raw.prepare("INSERT OR REPLACE INTO meta VALUES ('gm',?)");
for (let n = 0; n <= 101; n++) {
  const ranked = Array.from({length:n},(_,i)=>({id:i+1,mmr:4679+i}));
  const k = Math.min(50,Math.max(0,n-1));
  assert.equal(linesFrom(ranked.map(r=>r.mmr).reverse()).gm_n, k);
  set.run("{}");
  const draw = (await gmMembers(env,T,ranked)).g;
  assert.equal(Object.keys(draw.m).length,k);
  assert.ok(ranked.every(r=>Boolean(draw.m[r.id]) === (r.id > n-k)));
  set.run(JSON.stringify(draw));
  for (const r of ranked) if (r.id % 3 === 0) r.mmr = 4679.99;
  const same = (await gmMembers(env,T+1,ranked)).g;
  const seats = Object.keys(same.m);
  assert.equal(seats.length, Math.min(50,ranked.filter(r=>r.mmr>=4680).length));
  assert.ok(seats.every(id=>ranked[Number(id)-1].mmr>=4680));
  for (const id of Object.keys(draw.m)) if (id%3) assert.ok(same.m[id]);
}
env.DB.raw.close();
console.log("Pass: daily GM draw, removals and refills at 102 roster sizes");

const human = player(2600);
const both = humanDelta(human,2600,true,1)+botDelta(human,2600,false,1);
const near = humanDelta(human,2959,true,1), far = humanDelta(human,2960,true,1);
const early = est({ ...player(2600,0), id:2, skill:6500, wins:0, losses:0, tilt:0 });
console.log("Counterexample probes (report only):", {
  equalRatingWinNet:both, winAt2959: near, winAt2960: far, newBotEstimateVs2600:early,
  at800LossUnclipped:humanDelta(player(800),800,false,1),
});
