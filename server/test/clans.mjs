// Clans on the shared ladder (server/src/clans.js): node --no-warnings server/test/clans.mjs
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { makeEnv, call, sql, advance, ensureTestLicense, licenseHeaderMap } from "./harness.mjs";
import { clanTick, ensureClans, cleanClanName, cleanTag, cleanAbout, ratingOf, seedName, SEED_NAMES, CLAN_TABLES, TOP_N, MIN_ROSTER, MAX_MEMBERS } from "../src/clans.js";

const T0 = Date.UTC(2027, 0, 2, 5) / 1000;
const env = makeEnv();
const db = { key: env.DB, all: async (q, ...p) => (await env.DB.prepare(q).bind(...p).all()).results, run: (q, ...p) => env.DB.prepare(q).bind(...p),
  go: (st) => st.run(), batch: (s) => env.DB.batch(s) };
const exec = (q, ...p) => env.DB.raw.prepare(q).run(...p);
// the same database, counting queries the way Cloudflare does (a batch is one)
let queries = 0;
const counted = { ...db, all: (...a) => { queries += 1; return db.all(...a); }, go: (st) => { queries += 1; return db.go(st); }, batch: (st) => { queries += 1; return db.batch(st); } };
const yes = { rng: () => 0 }, no = { rng: () => 0.999 };
function seeded(a) { return () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
let t = T0;
const count = (table, where = "1") => sql(env, `SELECT COUNT(*) AS n FROM ${table} WHERE ${where}`)[0].n;
function invariants(label) {
  // every clan's owner is on its roster as owner; nobody is over the limit; a bot's tag is its clan's tag and nothing else
  assert.equal(sql(env, "SELECT c.id FROM clans c WHERE NOT EXISTS (SELECT 1 FROM clan_members m WHERE m.clan_id=c.id AND m.who=c.owner AND m.role='owner')").length, 0, label + ": owner on roster");
  assert.equal(sql(env, "SELECT clan_id FROM clan_members WHERE role='owner' GROUP BY clan_id HAVING COUNT(*) > 1").length, 0, label + ": one owner");
  assert.equal(sql(env, `SELECT clan_id FROM clan_members GROUP BY clan_id HAVING COUNT(*) > ${MAX_MEMBERS}`).length, 0, label + ": roster limit");
  assert.equal(sql(env, "SELECT m.who FROM clan_members m JOIN clans c ON c.id=m.clan_id JOIN bots b ON b.id=m.who WHERE m.who>0 AND b.clan != c.tag").length, 0, label + ": bot tag = clan tag");
  assert.equal(sql(env, "SELECT id FROM bots WHERE state=0 AND clan != '' AND id NOT IN (SELECT who FROM clan_members)").length, 0, label + ": no tag without a clan");
  assert.equal(sql(env, "SELECT m.who FROM clan_members m WHERE m.clan_id NOT IN (SELECT id FROM clans)").length, 0, label + ": no member of a closed clan");
  assert.equal(sql(env, "SELECT id FROM clans c WHERE size != (SELECT COUNT(*) FROM clan_members m WHERE m.clan_id=c.id)").length, 0, label + ": stored size");
}

// ---- a database from before clans: the tables appear by themselves and the bots' tags become clans
await advance(env, T0);
const tagged = count("bots", "state=0 AND clan != ''");
assert.ok(tagged > 300, "the seed gives a few hundred bots a tag: " + tagged);
const tags = sql(env, "SELECT DISTINCT clan FROM bots WHERE state=0 AND clan != ''").map((r) => r.clan);
assert.equal(count("clans"), tags.length, "one clan per tag");
assert.equal(count("clan_members"), tagged, "every tagged bot is on a roster");
for (const c of sql(env, "SELECT name, tag, about FROM clans")) {
  assert.equal(c.name, seedName(c.tag));
  assert.ok(SEED_NAMES[c.tag] || SEED_NAMES[c.tag.slice(0, -1)], "a made-up name for " + c.tag);
  assert.ok(c.about.length > 10);
}
invariants("boot");

// ---- migration: running it again changes nothing; the same on a database that lost the bookkeeping
const snap = () => JSON.stringify([sql(env, "SELECT id, name, tag, owner, size FROM clans ORDER BY id"), sql(env, "SELECT who, clan_id, role FROM clan_members ORDER BY who")]);
const before = snap();
await ensureClans({ ...db, key: null }); await ensureClans({ ...db, key: null });
exec("DELETE FROM meta WHERE key='clans_state'");
assert.equal((await clanTick(db, t)).did, "boot");
assert.equal(snap(), before, "a second first run adds nothing");
assert.equal((await clanTick(db, t + 60)).did, "tick");
// only new tables: the old ones have the columns they had
for (const [table, cols] of [["bots", 40], ["players", 27], ["games", 18]]) assert.equal(sql(env, `SELECT COUNT(*) AS n FROM pragma_table_info('${table}')`)[0].n, cols, table + " untouched");
assert.deepEqual(sql(env, "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'clan%' ORDER BY name").map((r) => r.name), [...CLAN_TABLES].sort());
assert.equal(sql(env, "SELECT value FROM meta WHERE key='schema'")[0].value, "12", "clans do not move the ladder's schema number (12 is the scene's: server/test/scene.mjs)");
// a database with the tables gone entirely (as the live one is today)
const env2 = makeEnv();
await call(env2, "/admin/tick", { now: T0, steps: 5, clans: false });
assert.equal(sql(env2, "SELECT COUNT(*) AS n FROM sqlite_master WHERE name LIKE 'clan%'")[0].n, 0, "no clan tables before the first clan tick");
const cold = await call(env2, "/clans", undefined, { now: T0 + 30 });
assert.equal(cold.status, 200); assert.equal(cold.data.clans.length, tags.length, "the first reader makes them");

// ---- what a person may type
for (const bad of ["ab", "x".repeat(25), "!!!", "1 2 3", "Fuck Squad", "F u c k", "N1gger Hunters", "fagg0ts", "Heil Macro", "Team KKK", "Admin Team", "Kuro Ladder Official"]) assert.ok(cleanClanName(bad).error, "name refused: " + bad);
for (const ok of ["Glass Hitters", "Cocktail Hour", "Grape Soda", "Crisis Mode", "The Night Shift", "Scunthorpe United", "Torpedo Bats", "O'Malley's Bar-Crew", "Analysis Paralysis", "Classic Bass"]) assert.equal(cleanClanName(ok).value, ok, "name fine: " + ok);
for (const bad of ["a", "toolong", "a b", "é", "KKK", "fag", "FUK", "N1G", "SS", "cunt", "sh1t"]) assert.ok(cleanTag(bad).error, "tag refused: " + bad);
for (const ok of ["GG", "N1ght", "K9", "abcde", "2SN"]) assert.equal(cleanTag(ok).value, ok);
assert.ok(cleanAbout("x".repeat(161)).error); assert.ok(cleanAbout("we hate f4ggots").error);
assert.equal(cleanAbout("  Drunk by nine,\n shit at the game <b>by ten</b>. ").value, "Drunk by nine, shit at the game b by ten /b .");
assert.equal(ratingOf([3000, null, 4000, 3500]), 3500); assert.equal(ratingOf([1, 2, 3, 4, 5, 6, 7].map((x) => x * 1000)), 5000); assert.equal(ratingOf([null]), null);

// ---- people (a day in, so the bots have games behind them)
await advance(env, (t = T0 + 86400));
invariants("after a day");
const people = {};
for (const name of ["Anna", "Boris", "Cleo", "Dmitri", "Eve"]) {
  const r = await call(env, "/register", { name, race: "zerg" }, { now: (t += 5) });
  people[name] = { tok: r.data.token, id: r.data.me.id, who: -r.data.me.id };
}
const as = (name, body) => call(env, "/clan", body, { token: people[name].tok, now: (t += 5) });
const ping = async (name, clans) => (await call(env, "/ping", clans ? { status: {}, clans: 1 } : { status: {} }, { token: people[name].tok, now: (t += 5) })).data;
const view = async (id) => (await call(env, "/clan?id=" + id, undefined, { now: (t += 5) })).data;
const list = async () => { exec("DELETE FROM meta WHERE key='clans_view'"); return (await call(env, "/clans", undefined, { now: (t += 5) })).data; };

assert.equal((await call(env, "/clan", { do: "mine" }, { now: t })).status, 401, "signed in only");
let r = await as("Anna", { do: "mine" });
assert.deepEqual(r.data.mine, { clan: null, invites: [], requests: [], refused: [], pending: [] });
// create: validation, duplicates (whatever the case), then the real thing
assert.equal((await as("Anna", { do: "create", name: "ab", tag: "NS" })).status, 400);
assert.equal((await as("Anna", { do: "create", name: "Night Shift", tag: "toolong" })).status, 400);
assert.equal((await as("Anna", { do: "create", name: "Shit Shift", tag: "NS" })).status, 400);
assert.equal((await as("Anna", { do: "create", name: "Night Shift", tag: "NS", about: "x".repeat(200) })).status, 400);
const seededClan = sql(env, "SELECT * FROM clans ORDER BY size DESC LIMIT 1")[0];
assert.equal((await as("Anna", { do: "create", name: "Night Shift", tag: seededClan.tag.toLowerCase() })).status, 409, "tag taken");
assert.equal((await as("Anna", { do: "create", name: seededClan.name.toUpperCase(), tag: "NS" })).status, 409, "name taken");
r = await as("Anna", { do: "create", name: "  Night   Shift ", tag: "NS", about: "Day jobs, night queues." });
assert.equal(r.status, 200, JSON.stringify(r.data));
const NS = r.data.clan;
assert.deepEqual({ ...r.data.mine.clan, since: 0 }, { id: NS, name: "Night Shift", tag: "NS", role: "owner", since: 0 });
assert.equal((await as("Anna", { do: "create", name: "Second One", tag: "S1" })).status, 400, "one clan at a time");
assert.equal((await as("Boris", { do: "create", name: "night shift", tag: "N5" })).status, 409);
let L = await list();
let row = L.clans.find((c) => c[0] === NS);
assert.deepEqual(row.slice(0, 10), [NS, "Night Shift", "NS", "Day jobs, night queues.", people.Anna.who, "Anna", 1, 0, null, null]);
assert.deepEqual(L.humans, [[people.Anna.who, "NS", NS]]);
assert.equal(L.limits.top_n, TOP_N);

// invite a person: they see it, the owner sees it waiting, only the owner can invite
assert.equal((await as("Boris", { do: "invite", who: people.Cleo.who })).status, 403);
r = await as("Anna", { do: "invite", who: people.Boris.who });
assert.equal(r.status, 200); assert.equal(r.data.invited, "Boris"); assert.equal(r.data.mine.pending.length, 1);
assert.equal((await as("Anna", { do: "invite", who: people.Boris.who })).status, 400, "already invited");
assert.equal((await as("Anna", { do: "invite", who: people.Anna.who })).status, 400);
assert.equal((await as("Anna", { do: "invite", who: -99999 })).status, 404);
let p = await ping("Boris", true);
assert.equal(p.clan.invites.length, 1); assert.equal(p.clan.invites[0].name, "Night Shift"); assert.equal(p.clan.invites[0].clan, NS);
r = await as("Boris", { do: "accept", clan: NS });
assert.equal(r.status, 200); assert.equal(r.data.mine.clan.role, "member"); assert.equal(r.data.mine.invites.length, 0);
assert.equal((await as("Boris", { do: "accept", clan: NS })).status, 404, "used up");
// decline: the owner is told, and cannot ask again straight away
await as("Anna", { do: "invite", who: people.Cleo.who });
r = await as("Cleo", { do: "decline", clan: NS });
assert.equal(r.status, 200); assert.equal(r.data.mine.invites.length, 0); assert.equal(r.data.mine.refused.length, 0, "my own no is not news to me");
assert.equal((await as("Anna", { do: "invite", who: people.Cleo.who })).status, 400, "said no recently");
assert.ok((await view(NS)).events.some((e) => e.kind === "declined" && e.name === "Cleo"));
// ask to join: the owner approves; a no blocks asking again
exec("DELETE FROM clan_invites WHERE who=?", people.Cleo.who);
r = await as("Cleo", { do: "join", clan: NS });
assert.equal(r.status, 200); assert.equal(r.data.bot_run, false); assert.equal(r.data.mine.requests.length, 1);
assert.equal((await as("Cleo", { do: "join", clan: NS })).status, 400, "asked already");
assert.equal((await as("Boris", { do: "approve", who: people.Cleo.who })).status, 403, "owner only");
p = await ping("Anna", true);
assert.deepEqual(p.clan.pending.map((x) => [x.who, x.kind, x.name]), [[people.Cleo.who, "request", "Cleo"]]);
r = await as("Anna", { do: "approve", who: people.Cleo.who });
assert.equal(r.status, 200); assert.equal(r.data.joined, "Cleo");
await as("Dmitri", { do: "join", clan: NS });
assert.equal((await as("Anna", { do: "reject", who: people.Dmitri.who })).status, 200);
r = await as("Dmitri", { do: "mine" });
assert.equal(r.data.mine.refused.length, 1); assert.equal(r.data.mine.requests.length, 0);
assert.equal((await as("Dmitri", { do: "join", clan: NS })).status, 400, "said no recently");
// an invitation to someone who has asked already is a yes
exec("DELETE FROM clan_invites WHERE who=?", people.Dmitri.who);
await as("Dmitri", { do: "join", clan: NS });
r = await as("Anna", { do: "invite", who: people.Dmitri.who });
assert.equal(r.data.joined, "Dmitri");
assert.equal((await view(NS)).members.length, 4);

// ---- bots: one says yes, one says no; the answer comes a few minutes later, not at once
const free = sql(env, "SELECT id, name FROM bots WHERE state=0 AND clan='' AND wins+losses>=5 ORDER BY mmr DESC LIMIT 6");
assert.ok(free.length === 6, "need bots without a clan that have played");
r = await as("Anna", { do: "invite", who: free[0].id });
assert.equal(r.data.bot, true);
await as("Anna", { do: "invite", who: free[1].id });
assert.equal((await as("Anna", { do: "invite", who: 99999999 })).status, 404);
assert.equal(count("clan_members", `who=${free[0].id}`), 0, "not at once");
exec("UPDATE clan_invites SET due=?1 WHERE who=?2", t + 100, free[0].id); exec("UPDATE clan_invites SET due=?1 WHERE who=?2", t + 5000, free[1].id);
let tk = await clanTick(db, t + 120, yes);
assert.deepEqual(tk.answered, { yes: 1, no: 0 });
tk = await clanTick(db, t + 5001, no);
assert.deepEqual(tk.answered, { yes: 0, no: 1 });
t += 5002;
assert.equal(sql(env, "SELECT clan FROM bots WHERE id=?", free[0].id)[0].clan, "NS", "the bot wears the tag");
assert.equal(sql(env, "SELECT clan FROM bots WHERE id=?", free[1].id)[0].clan, "");
let V = await view(NS);
assert.ok(V.members.some((m) => m.who === free[0].id && !m.human) && !V.members.some((m) => m.who === free[1].id));
assert.ok(V.events.some((e) => e.kind === "declined" && e.who === free[1].id) && V.events.some((e) => e.kind === "joined" && e.who === free[0].id));
assert.equal((await as("Anna", { do: "invite", who: free[1].id })).status, 400, "the bot said no recently");
r = await as("Anna", { do: "mine" });
assert.ok(r.data.mine.pending.some((x) => x.who === free[1].id && x.kind === "refused"));
// a bot that runs a clan never walks out on it; a bot in another clan can be poached
const boss = seededClan.owner, poach = sql(env, "SELECT who FROM clan_members WHERE clan_id=? AND role='member' LIMIT 1", seededClan.id)[0].who;
await as("Anna", { do: "invite", who: boss }); await as("Anna", { do: "invite", who: poach });
exec("UPDATE clan_invites SET due=?1 WHERE who IN (?2, ?3)", t + 1, boss, poach);
tk = await clanTick(db, (t += 10), yes);
assert.deepEqual(tk.answered, { yes: 1, no: 1 });
assert.equal(sql(env, "SELECT clan_id FROM clan_members WHERE who=?", boss)[0].clan_id, seededClan.id);
assert.equal(sql(env, "SELECT clan_id FROM clan_members WHERE who=?", poach)[0].clan_id, NS);
invariants("after invitations");
// the tag reaches every app through the roster they already download
exec("DELETE FROM meta WHERE key='roster'");
const ros = (await call(env, "/roster", undefined, { now: t })).data;
assert.equal(ros.bots.find((b) => b[0] === free[0].id)[2], "NS");
assert.ok(ros.bots.every((b) => b.length === 25) && ros.humans.every((h) => h.length === 16), "roster rows keep their shape");

// ---- rating: mean of the best five who have finished placements, three needed for a place on the ladder
exec("UPDATE players SET mmr=3000, ranked=1 WHERE id=?", people.Anna.id); exec("UPDATE players SET mmr=4000, ranked=1 WHERE id=?", people.Boris.id);
exec("UPDATE bots SET mmr=5000 WHERE id=?", free[0].id); exec("UPDATE bots SET mmr=2000 WHERE id=?", poach);
await clanTick(db, (t += 7201), no);
L = await list(); row = L.clans.find((c) => c[0] === NS);
assert.equal(row[6], 6); assert.equal(row[7], 4, "four rated: two people, two bots"); assert.equal(row[8], 3500); assert.ok(row[9] >= 1);
exec("UPDATE players SET mmr=6000, ranked=1 WHERE id IN (?, ?)", people.Cleo.id, people.Dmitri.id);
await clanTick(db, (t += 7201), no);
L = await list(); row = L.clans.find((c) => c[0] === NS);
assert.equal(row[8], Math.round((6000 + 6000 + 5000 + 4000 + 3000) / 5), "the sixth does not count");
V = await view(NS);
assert.equal(V.clan.rating, 4800); assert.equal(V.clan.rank, row[9]);
assert.deepEqual(V.members.map((m) => m.counts), [true, true, true, true, true, false]);
// the clan ladder: rated clans best first with ranks 1..n, then the ones without enough rated members
const on = L.clans.filter((c) => c[9] != null), off = L.clans.filter((c) => c[9] == null);
assert.deepEqual(on.map((c) => c[9]), on.map((_, i) => i + 1));
assert.ok(on.every((c, i) => i === 0 || on[i - 1][8] >= c[8]) && on.every((c) => c[7] >= MIN_ROSTER) && off.every((c) => c[7] < MIN_ROSTER));
assert.deepEqual(L.clans.slice(0, on.length), on, "rated first");
assert.ok(on.length > 20, "the bots' clans fill the ladder: " + on.length);
for (const c of on.slice(0, 5)) {      // a bots' clan: the stored rating is what its roster says
  const ms = sql(env, "SELECT b.mmr FROM clan_members m JOIN bots b ON b.id=m.who WHERE m.clan_id=? AND b.wins+b.losses>=5 ORDER BY b.mmr DESC LIMIT 5", c[0]);
  if (c[11] === 0) assert.ok(Math.abs(c[8] - ms.reduce((s, x) => s + x.mmr, 0) / ms.length) <= 1, "rating of " + c[1]);
}

// ---- kick, edit, transfer
assert.equal((await as("Boris", { do: "kick", who: people.Cleo.who })).status, 403);
assert.equal((await as("Anna", { do: "kick", who: people.Anna.who })).status, 400);
assert.equal((await as("Anna", { do: "kick", who: people.Eve.who })).status, 404);
r = await as("Anna", { do: "kick", who: people.Dmitri.who });
assert.equal(r.data.kicked, "Dmitri");
assert.equal((await as("Dmitri", { do: "mine" })).data.mine.clan, null);
await as("Anna", { do: "kick", who: poach });
assert.equal(sql(env, "SELECT clan FROM bots WHERE id=?", poach)[0].clan, "", "a kicked bot loses the tag");
assert.equal((await as("Boris", { do: "edit", about: "mine now" })).status, 403);
assert.equal((await as("Anna", { do: "edit", tag: seededClan.tag })).status, 409);
assert.equal((await as("Anna", { do: "edit", name: "Cunt Shift" })).status, 400);
r = await as("Anna", { do: "edit", tag: "NSH", about: "New tag, same hours." });
assert.equal(r.data.mine.clan.tag, "NSH");
assert.equal(sql(env, "SELECT clan FROM bots WHERE id=?", free[0].id)[0].clan, "NSH", "members' tags follow");
L = await list();
assert.deepEqual(L.humans.map((h) => h[1]), ["NSH", "NSH", "NSH"]);
assert.equal((await as("Anna", { do: "transfer", who: people.Eve.who })).status, 404);
r = await as("Anna", { do: "transfer", who: people.Cleo.who });
assert.equal(r.data.owner, "Cleo"); assert.equal(r.data.mine.clan.role, "member");
assert.equal((await as("Cleo", { do: "mine" })).data.mine.clan.role, "owner");
invariants("after transfer");

// ---- the owner leaves: a person takes over before a bot, whoever has been there longest; the last one out closes it
r = await as("Cleo", { do: "leave" });
assert.equal(r.data.left, "Night Shift"); assert.equal(r.data.closed, false); assert.equal(r.data.mine.clan, null);
assert.equal((await as("Anna", { do: "mine" })).data.mine.clan.role, "owner", "Anna founded it: she has been there longest");
await as("Anna", { do: "leave" });
assert.equal((await as("Boris", { do: "mine" })).data.mine.clan.role, "owner");
await as("Boris", { do: "leave" });
V = await view(NS);
assert.equal(V.clan.owner, free[0].id); assert.equal(V.clan.bot_run, true); assert.equal(V.members.length, 1);
assert.ok(V.events.filter((e) => e.kind === "owner").length >= 4);
invariants("after the owners left");
// a clan a bot runs answers by itself: asked, then in
r = await as("Eve", { do: "join", clan: NS });
assert.equal(r.data.bot_run, true);
exec("UPDATE clan_invites SET due=?1 WHERE who=?2", t + 1, people.Eve.who);
tk = await clanTick(db, (t += 10), yes);
assert.deepEqual(tk.answered, { yes: 1, no: 0 });
assert.equal((await as("Eve", { do: "mine" })).data.mine.clan.id, NS);
// and can say no
r = await as("Dmitri", { do: "join", clan: seededClan.id });
exec("UPDATE clan_invites SET due=?1 WHERE who=?2", t + 1, people.Dmitri.who);
await clanTick(db, (t += 10), no);
r = await as("Dmitri", { do: "mine" });
assert.equal(r.data.mine.clan, null); assert.equal(r.data.mine.refused[0].clan, seededClan.id);
// alone in a clan, leaving closes it; disband does the same with people in it
r = await as("Dmitri", { do: "create", name: "Solo Queue", tag: "SQ" });
const SQ = r.data.clan;
r = await as("Dmitri", { do: "leave" });
assert.equal(r.data.closed, true); assert.equal((await view(SQ)).error, "No such clan.");
r = await as("Dmitri", { do: "create", name: "Solo Queue", tag: "SQ" });
assert.equal(r.status, 200, "the name is free again");
await as("Dmitri", { do: "invite", who: free[2].id });
exec("UPDATE clan_invites SET due=?1 WHERE who=?2", t + 1, free[2].id); await clanTick(db, (t += 10), yes);
assert.equal(sql(env, "SELECT clan FROM bots WHERE id=?", free[2].id)[0].clan, "SQ");
assert.equal((await as("Eve", { do: "disband" })).status, 403);
r = await as("Dmitri", { do: "disband" });
assert.equal(r.data.closed, true);
assert.equal(sql(env, "SELECT clan FROM bots WHERE id=?", free[2].id)[0].clan, "");
assert.equal(count("clan_invites", `clan_id=${r.data.clan || 0}`), 0);
invariants("after disband");

// ---- a full clan takes nobody
r = await as("Dmitri", { do: "create", name: "Full House", tag: "FH" });
const FH = r.data.clan;
const fill = sql(env, `SELECT id FROM bots WHERE state=0 AND clan='' LIMIT ${MAX_MEMBERS - 1}`).map((b) => b.id);
for (const id of fill) { exec("INSERT INTO clan_members (who, clan_id, role, joined) VALUES (?, ?, 'member', ?)", id, FH, t); exec("UPDATE bots SET clan='FH' WHERE id=?", id); }
exec("UPDATE clans SET size=? WHERE id=?", MAX_MEMBERS, FH);
assert.equal((await as("Boris", { do: "join", clan: FH })).status, 400);
assert.equal((await as("Dmitri", { do: "invite", who: people.Boris.who })).status, 400);
exec("UPDATE clans SET size=? WHERE id=?", MAX_MEMBERS - 1, FH);      // the stored number is behind: the roster itself still says no
await as("Dmitri", { do: "invite", who: people.Boris.who });
assert.equal((await as("Boris", { do: "accept", clan: FH })).status, 400);
assert.equal(count("clan_members", `clan_id=${FH}`), MAX_MEMBERS);

// ---- old apps: the answers they get have not changed
async function raw(ua, path, body, tok) {
  const realNow = Date.now; Date.now = () => t * 1000;
  try {
    const lic = await ensureTestLicense(env, t);
    const headers = { "content-type": "application/json", "user-agent": ua, authorization: "Bearer " + tok, ...licenseHeaderMap(lic) };
    const res = await worker.fetch(new Request("http://test" + path, body === undefined ? { headers } : { method: "POST", headers, body: JSON.stringify(body) }), env, { waitUntil() {} });
    return await res.json();
  } finally { Date.now = realNow; }
}
for (const ua of ["KuroLadder/1.9.4", "KuroLadder/1.9.3", "KuroLadder/1.8.1"]) {
  const pg = await raw(ua, "/ping", { status: {} }, people.Eve.tok);
  assert.deepEqual(Object.keys(pg), ["world", "me", "friends", "hold"], ua + " /ping keys");
  assert.deepEqual(Object.keys(pg.world).sort(), ["feed", "games_day", "humans", "in_game", "lines", "live", "online", "season", "t", "version"], ua + " world keys");
  assert.ok(!("clan" in pg.me) && !("clans" in pg.world));
}
p = await raw("KuroLadder/1.9.4", "/ping", { status: {}, clans: 1 }, people.Eve.tok);
assert.deepEqual(Object.keys(p), ["world", "me", "friends", "hold", "clan"]);
assert.equal(p.clan.clan.tag, "NSH");

// ---- cost: one query on a quiet minute, a handful on the busiest (the free plan allows 50 per invocation, ladder included)
queries = 0;
let quiet = await clanTick(counted, t + 1, no);
assert.deepEqual([quiet.did, queries], ["tick", 1], "a quiet minute is one query: " + JSON.stringify(quiet));
for (const b of free.slice(3, 6)) await as("Dmitri", { do: "invite", who: b.id }).then((x) => assert.ok(x.status === 200 || x.status === 400));
exec("UPDATE clan_invites SET due=1 WHERE due > 0"); exec("DELETE FROM meta WHERE key='clans_state'");
await clanTick(db, t + 2, no);                                                   // (sets the bookkeeping up again)
exec(`UPDATE meta SET value='{"boot":1,"slow":0,"hour":0,"day":"x"}' WHERE key='clans_state'`);      // everything is due at once
queries = 0;
const busy = await clanTick(counted, t + 3, yes);
assert.ok(busy.did === "tick" && busy.daily && busy.moves, JSON.stringify(busy));
assert.ok(queries <= 5, "the busiest minute: " + queries + " queries");
invariants("after the busiest minute");
t += 5;

// ---- the bots by themselves: over a few days some join, some leave, a new clan or two appears, nothing breaks
// three clans run by people, spread over the ladder, for the bots to ask
const spread = sql(env, "SELECT mmr FROM bots WHERE state=0 AND wins+losses>=5 ORDER BY mmr");
for (const [i, name] of ["Anna", "Boris", "Cleo"].entries()) {
  exec("UPDATE players SET mmr=?, ranked=1 WHERE id=?", spread[Math.floor(spread.length * (i + 1) / 4)].mmr, people[name].id);
  assert.equal((await as(name, { do: "create", name: "Open Door " + (i + 1), tag: "OD" + (i + 1) })).status, 200);
}
const rng = seeded(7);
const start = { clans: count("clans"), members: count("clan_members", "who>0") };
const moved = { joined: 0, left: 0, founded: 0, asked: 0 };
const t1 = t;
for (let k = 0; k < 6 * 24 * 12; k++) {
  const out = await clanTick(db, (t += 600), { rng });
  assert.notEqual(out.did, "error", out.error);
  for (const key of Object.keys(moved)) moved[key] += (out.moves || {})[key] || 0;
}
assert.ok(moved.joined >= 20 && moved.left >= 10, "bots come and go: " + JSON.stringify(moved));
assert.ok(moved.founded >= 1, "somebody founds a clan: " + JSON.stringify(moved));
assert.ok(moved.asked >= 1, "a bot asks a clan a person runs: " + JSON.stringify(moved));
invariants("after twelve days of bots");
for (const c of sql(env, "SELECT name, tag FROM clans WHERE created > ? AND owner > 0", t1)) {
  assert.ok(!cleanClanName(c.name).error && !cleanTag(c.tag).error && /^[A-Z0-9]{2,5}$/.test(c.tag), "a bot's new clan passes the same rules: " + c.name + " " + c.tag);
}
// a person who runs a clan sees the bots that asked, and can take one
const asked = sql(env, "SELECT i.who, i.clan_id, c.owner FROM clan_invites i JOIN clans c ON c.id=i.clan_id WHERE i.kind='request' AND i.who>0 AND c.owner<0 LIMIT 1")[0];
if (asked) {
  const owner = Object.keys(people).find((n) => people[n].who === asked.owner);
  r = await as(owner, { do: "approve", who: asked.who });
  assert.ok(r.status === 200 || /full|joined another/.test(r.data.error), JSON.stringify(r.data));
}
// the daily pass: a bot that left the ladder leaves its clan, a new arrival with a tag joins the clan behind it
const gone = sql(env, "SELECT m.who, m.clan_id FROM clan_members m JOIN clans c ON c.id=m.clan_id WHERE m.who>0 AND m.role='owner' AND c.size>2 AND c.humans=0 LIMIT 1")[0];
exec("UPDATE bots SET state=1 WHERE id=?", gone.who);
const arrival = sql(env, "SELECT b.id, b.clan FROM bots b JOIN clans c ON c.tag=b.clan WHERE b.state=2 AND c.size < 20 LIMIT 1")[0];
if (arrival) exec("UPDATE bots SET state=0 WHERE id=?", arrival.id);
const stray = sql(env, "SELECT id FROM bots WHERE state=0 AND clan='' LIMIT 1")[0].id;
exec("UPDATE bots SET clan='ZZZZ' WHERE id=?", stray);
const out = await clanTick(db, (t = Math.floor(t / 86400) * 86400 + 86400 + 120), { rng });
assert.equal(out.daily, true);
assert.equal(count("clan_members", `who=${gone.who}`), 0);
assert.notEqual(sql(env, "SELECT owner FROM clans WHERE id=?", gone.clan_id)[0].owner, gone.who, "a new owner");
if (arrival) assert.equal(count("clan_members", `who=${arrival.id}`), 1, "the arrival is on the roster of " + arrival.clan);
assert.equal(sql(env, "SELECT clan FROM bots WHERE id=?", stray)[0].clan, "", "a tag with no clan behind it goes");
invariants("after the daily pass");
// the ladder's own tick runs the clans too, and everything the service answers is JSON
await advance(env, t + 3 * 3600);
for (const path of ["/clans", "/clan?id=" + NS, "/roster", "/ladder", "/world"]) {
  const x = await call(env, path, undefined, { now: t + 3 * 3600 });
  assert.equal(x.status, 200, path); JSON.stringify(x.data);
}
const fin = { clans: count("clans"), members: count("clan_members", "who>0") };
console.log("clans ok", JSON.stringify({ start, moved, fin, rated: on.length }));
