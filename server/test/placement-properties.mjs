// Exercise all short placement outcome histories against a fresh in-memory Worker.
// No scheduled processes, real account, local save or Cloudflare bindings are used.
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
globalThis.fetch = async () => { throw Error("Unexpected network"); };
const { makeEnv, call, sql, advance } = await import(pathToFileURL(resolve("server/test/harness.mjs")));
let seed = 20261216;
Math.random = () => (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 2**32;
const env = makeEnv({MIN_GAME_S:"45"});
let t = Date.UTC(2027,0,1,5)/1000;
await advance(env,t);
async function ask(path,body,token,status=200) {
  const res = await call(env,path,body,{token,now:t});
  assert.equal(res.status,status,path);
  return res.data;
}
await ask("/ladder");

const races = ["terran","protoss","zerg","random"];
const entries = id => sql(env,"SELECT race,mmr,ranked,placements_left,wins,losses FROM player_races WHERE player_id=? ORDER BY race",id);
for (let bits=0;bits<32;bits++) {
  t+=60;
  const { token, me } = await ask("/register",{name:"Contestant"+bits,race:"terran"});
  for (const race of races) {
    const others = () => entries(me.id).filter(x=>x.race!==race);
    const before = others();
    let wins=0;
    for (let game=0;game<5;game++) {
      const win = Boolean(bits & (1<<game));
      const my_race = race==="random" ? races[game%3] : race;
      const q = await ask("/queue",{race,mode:"ranked"},token);
      assert.equal(q.race,race);
      t+=600;
      const body = {outcome:win?"win":"loss",my_race,map:"Test",duration:590};
      const r = await ask("/result",body,token);
      assert.ok(r.counted && r.placement);
      assert.equal(r.race,race);
      assert.equal(r.placements_left,4-game);
      assert.equal(r.ranked,game===4);
      assert.ok(r.after>=800 && (win?r.after>=r.before:r.after<=r.before));
      assert.ok(r.bot.after>=600 && r.bot.after<=7400);
      assert.ok(win?r.bot.after<=r.bot.before:r.bot.after>=r.bot.before);
      assert.ok(Math.abs(r.after-r.before-r.delta)<1e-6, "report only the applied change");
      wins+=Number(win);
      const e = entries(me.id).find(x=>x.race===race);
      assert.deepEqual(e,{race,mmr:r.after,ranked:Number(game===4),placements_left:4-game,wins,losses:game+1-wins});
      assert.deepEqual(others(),before);
      const again = await ask("/result",body,token);       // the same result again: the same answer, and nothing counted
      assert.deepEqual([again.before,again.after,again.delta,again.placements_left],[r.before,r.after,r.delta,r.placements_left]);
      assert.deepEqual(entries(me.id).find(x=>x.race===race),e);
      assert.deepEqual(others(),before);
    }
  }
}
env.DB.raw.close();
console.log("Pass: 32 placement histories x four races, 640 ranked results, each sent twice and counted once");
