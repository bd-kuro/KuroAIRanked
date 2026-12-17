import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { makeEnv, call, sql, advance } from "./harness.mjs";
import { challenger, eligibleSearch, chanceKey, drawChallenger, pairChallenger } from "../src/challenger.js";

const {id, name} = challenger;
const ranked = {race:"terran", mode:"ranked", elite_v1:true};
for (let misses=0; misses<=25; misses++) {
  let n = 0;
  for (let k=0; k<10000; k++) n += +drawChallenger(misses, () => k/10000);
  assert.equal(n, Math.min(misses+1,20)*500);
}
for (const mode of ["test","unranked","event",undefined])
  assert.equal(eligibleSearch({...ranked,mode}), false);
for (const flag of ["true",1,false,null,undefined])
  assert.equal(eligibleSearch({...ranked,elite_v1:flag}), false);
for (let n=1;n<=32;n++) {
  const pool = Array.from({length:n}, (_,i)=>({id:i+1,mmr:800+i*200}));
  for(let i=0;i<=n;i++) for(let k=0;k<n;k++) {
    const q = pool.slice();
    q.splice(i,0,challenger);
    const ready = Object.fromEntries(pool.map(b=>[b.id, 120]));
    const misses = Object.fromEntries(pool.map(b=>[b.id, 19]));
    pairChallenger(q, ready, misses, {}, ()=>(k+.5)/n);
    assert.deepEqual(q,[challenger,pool[k],...pool.filter(b=>b!==pool[k])]);
    assert.ok(Object.values(misses).every(x=>x===19));
  }
}
const misses = {}, rolled = {};
for (let i=0; i<20; i++) {
  const q = [challenger,{id:2}];
  pairChallenger(q,{2:i},misses,rolled,()=>.999);
  assert.equal(q.includes(challenger), i===19);
  assert.equal(misses[2],Math.min(19,i+1));
  const again = [challenger,{id:2}];
  pairChallenger(again,{2:i},misses,rolled,()=>assert.fail("tick reroll"));
  assert.equal(again.length,1);
}

const env = makeEnv();
const db = env.DB.raw;
let t = Date.UTC(2027,0,1,5)/1000;
await advance(env,t);
async function ask(path,body,token) {
  const r=await call(env,path,body,{token,now:t});
  assert.equal(r.status,200,JSON.stringify(r.data));
  return r.data;
}
await ask("/ladder");
const seed=readFileSync(new URL("../tools/challenger.sql",import.meta.url),"utf8");
db.exec(seed);
db.exec(seed);
assert.deepEqual(sql(env,"SELECT name,wins,losses FROM bots WHERE id=?",id),[{name,wins:0,losses:0}]);
const a=await ask("/register",{name:"Quartz",race:"terran"});
const b=await ask("/register",{name:"Garnet",race:"zerg"});
const queue = async (who, body=ranked, roll=.005) => {
  const original=Math.random;
  // Force only the first eligible draw, then let the game choose race and form.
  try {
    Math.random=()=>{ Math.random=original; return roll; };
    return await ask("/queue",body,who.token);
  } finally {Math.random=original;}
};
for (const body of [{mode:"ranked"}, {...ranked,mode:"unranked"}, {...ranked,exclude:[id]}])
  assert.notEqual((await queue(a,body)).bot.id,id);
const count = who => Number(sql(env,"SELECT value FROM meta WHERE key=?",chanceKey(who.me.id))[0]?.value || 0);
assert.equal(count(a),0);
for(let i=1;i<=19;i++) {
  assert.notEqual((await queue(a,{...ranked,race:i%2?"terran":"zerg"},i/20)).bot.id,id);
  await ask("/cancel",{},a.token);
  assert.equal(count(a),i);
  assert.equal(count(b),0);
}
assert.equal((await queue(a,ranked,.999)).bot.id,id);
await ask("/cancel",{},a.token);
assert.equal(count(a),19);
assert.equal((await queue(a,ranked,.999)).bot.id,id);
await ask("/result",{outcome:"void"},a.token);
assert.equal(count(a),19);
const first=await queue(a,ranked,.999);
assert.equal(first.bot.id,id);
assert.equal(first.elite_v1,true);
assert.equal(first.bot.est,6500);
assert.equal(first.level,6500);
assert.equal(first.bot.name,name);
assert.notEqual((await queue(b)).bot.id,id);
assert.equal(count(b),0);
assert.equal(sql(env,"SELECT player_id FROM holds WHERE bot_id=?",id)[0].player_id,a.me.id);
t+=600;
const game=await ask("/result",{duration:580,map:"AutomatonAIE",outcome:"loss",my_race:"terran"},a.token);
assert.ok(game.counted && game.delta<0);
assert.equal(game.bot.before,6500);
assert.equal(count(a),0);
assert.equal(sql(env,"SELECT wins FROM bots WHERE id=?",id)[0].wins,1);
assert.notEqual((await queue(a)).bot.id,id);
assert.notEqual((await queue(b,ranked,.05)).bot.id,id);
assert.equal(count(b),1);
assert.equal((await queue(b,ranked,.099)).bot.id,id);
await ask("/cancel",{},b.token);
const state=JSON.parse(sql(env,"SELECT value FROM meta WHERE key='state'")[0].value);
state.live=[{a:id,b:1}];
db.prepare("UPDATE meta SET value=? WHERE key='state'").run(JSON.stringify(state));
assert.notEqual((await queue(b)).bot.id,id);
assert.equal(count(b),1);
// A ready 800-rated opponent is eligible against a distant rating. Verify a
// real simulation tick with and without the human reservation, not just the helper.
await ask("/cancel",{},b.token);
const now = Number(sql(env,"SELECT value FROM meta WHERE key='sim_time'")[0].value);
const low = sql(env,"SELECT id FROM bots WHERE state=0 AND id<>? AND id NOT IN (SELECT bot_id FROM holds) LIMIT 1",id)[0].id;
db.prepare("UPDATE bots SET mmr=800 WHERE id=?").run(low);
const ready = {[low]: now, [id]: now};
const sessions = {[low]: now+3600, [id]: now+3600};
db.prepare("UPDATE meta SET value=? WHERE key='state'").run(JSON.stringify({sessions,ready,live:[],misses:{[low]:19}}));
db.prepare("INSERT INTO holds(bot_id,player_id,created,until,info) VALUES (?,?,?,?,?)").run(id,b.me.id,now,now+300,"{}");
const live = () => JSON.parse(sql(env,"SELECT value FROM meta WHERE key='state'")[0].value).live;
await advance(env,now+60);
assert.equal(live().length,0);
await ask("/cancel",{},b.token);
await advance(env,now+120);
assert.equal(live().length,1);
assert.deepEqual([live()[0].a,live()[0].b],[id,low]);
const readState=()=>JSON.parse(sql(env,"SELECT value FROM meta WHERE key='state'")[0].value);
assert.equal(readState().misses[low],19);
const finishing=readState();
finishing.live[0].end=now+180;
db.prepare("UPDATE meta SET value=? WHERE key='state'").run(JSON.stringify(finishing));
await advance(env,now+180);
assert.equal(readState().misses[low],undefined);
assert.equal(count(b),1);
db.close();
console.log("Passed rank-independent draws, uniform pairing, collision, legacy, hold, result and rematch checks");
