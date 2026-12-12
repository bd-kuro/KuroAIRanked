// Clans on the shared StarCraft II ladder.
//
// A clan is a name, a tag and a roster of up to MAX_MEMBERS people: real players and ladder bots together. Anyone on
// the shared ladder can found one, invite people, ask to join one, leave, and (as owner) kick. The bots keep the
// scene alive by themselves: the tags they have always worn are real clans now, and every few minutes somebody
// joins, leaves or founds a new one.
//
// Ids ("who") follow the games table: a bot's id, or minus the player's id for a real player.
//
// Database: four tables of its own (created here with CREATE TABLE IF NOT EXISTS, so the service's schema number
// does not move) and the bots.clan column that was already there, which is kept equal to the tag of the bot's clan:
// every app, old or new, already shows that column next to a bot's name.
//
// Cost: the once-a-minute part is two small reads. Bots change clans a few at a time (SLOW), ratings are refreshed
// once an hour and for a clan whenever its roster changes, and the housekeeping that looks at every bot runs once a day.

export const TOP_N = 5;            // a clan's rating is the mean MMR of its best TOP_N members who have finished placements
export const MIN_ROSTER = 3;       // with fewer rated members than this a clan has no place on the clan ladder
export const MAX_MEMBERS = 30;
export const MAX_CLANS = 140;      // bots stop founding new ones here (people still can)
export const INVITE_DAYS = 7;      // an unanswered invitation or request lapses
export const REFUSED_DAYS = 3;     // after a no, the same question cannot be asked again for this long
export const MAX_PENDING = 15;     // invitations a clan can have out at once
export const MAX_REQUESTS = 3;     // clans one person can be asking at once
export const BOTS_CAN_REFUSE = true;
const SLOW = 600;                  // seconds between the bots' own moves
const SAMPLE = 3;                  // bots looked at per move
const JOIN_P = 0.06, LEAVE_P = 0.10, FOUND_P = 0.004;      // per look: settles near a third of the ladder wearing a tag
const NAME_MIN = 3, NAME_MAX = 24, TAG_MIN = 2, TAG_MAX = 5, ABOUT_MAX = 160;
const PLACEMENTS = 5;

const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS clans (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, name_l TEXT UNIQUE, tag TEXT, tag_l TEXT UNIQUE,
    about TEXT DEFAULT '', owner INTEGER DEFAULT 0, created REAL, size INTEGER DEFAULT 0, humans INTEGER DEFAULT 0,
    rating REAL, ranked INTEGER DEFAULT 0)`,
  "CREATE TABLE IF NOT EXISTS clan_members (who INTEGER PRIMARY KEY, clan_id INTEGER, role TEXT DEFAULT 'member', joined REAL)",
  "CREATE INDEX IF NOT EXISTS clan_members_clan ON clan_members(clan_id)",
  // kind: 'invite' (the clan asked who), 'request' (who asked the clan), 'refused' (the answer was no; blocks asking again until `until`).
  // due: when a bot answers (0 = a person has to).
  `CREATE TABLE IF NOT EXISTS clan_invites (clan_id INTEGER, who INTEGER, kind TEXT, sender INTEGER, name TEXT, created REAL,
    due REAL DEFAULT 0, until REAL, PRIMARY KEY (clan_id, who))`,
  "CREATE INDEX IF NOT EXISTS clan_invites_who ON clan_invites(who)",
  "CREATE INDEX IF NOT EXISTS clan_invites_due ON clan_invites(due)",
  "CREATE TABLE IF NOT EXISTS clan_events (id INTEGER PRIMARY KEY AUTOINCREMENT, clan_id INTEGER, ts REAL, kind TEXT, who INTEGER, name TEXT)",
  "CREATE INDEX IF NOT EXISTS clan_events_clan ON clan_events(clan_id, id)",
];
export const CLAN_TABLES = ["clans", "clan_members", "clan_invites", "clan_events"];

// ------------------------------------------------------------------ names (all invented)
// The forty tags the ladder's bots were made with, and the clans behind them. A tag with a trailing x, z or s is a
// second squad of the same clan. app/kuroladder/clan_names.py holds the same table for the private ladder.
export const SEED_NAMES = {
  KR: "Kill Ratio", VX: "Vox Nihil", NOX: "Nox Arcade", ZEN: "Zen Garden Arson", ASH: "Ashfall", ION: "Ion Drift", RVN: "Ravenous Few",
  ODN: "Odd Ones", SOL: "Solstice Shift", LUX: "Luxury Problems", FEN: "Fenlight", TAO: "Tao of Cheese", ARK: "Arkade", HEX: "Hexed Out",
  MYR: "Myriad Hands", ONI: "Oni Hours", PAX: "Pax Macro", QRT: "Quarter Past Late", RIFT: "Riftwalkers", SKY: "Skyhook Union",
  TIDE: "Tidebreak", UMB: "Umbra Division", VOID: "Void Hours", WREN: "Wrens", YRS: "Years Late", ZRK: "Zerk", BLD: "Bloodwork",
  CRW: "Crowbar Diplomacy", DSK: "Dusk Shift", EMB: "Embargo", FRST: "Frostbitten", GLM: "Gloom Standard", HVN: "Havenless",
  IRN: "Ironlung", JNX: "Jinxed Again", KLN: "Kiln", LNR: "Lunar Debt", MRK: "Murk", NTH: "Nth Degree", ORB: "Orbital Decay",
};
const SQUAD = { x: " X", z: " Zero", s: " Reserve" };
const ADJ = ["Sleepless", "Tilted", "Floating", "Unscouted", "Salty", "Feral", "Hollow", "Borrowed", "Loud", "Burnt", "Idle", "Overdue",
  "Midnight", "Hungover", "Reckless", "Petty", "Crooked", "Last Call", "Cold", "Broke", "Stubborn", "Shameless", "Rented", "Bitter"];
const NOUN = ["Overlords", "Pylons", "Depots", "Drones", "Larvae", "Macro Club", "Creep Tumors", "Gateways", "Reapers", "Rally Points",
  "Supply Block", "Third Base", "Proxy", "Scouts", "Hotkeys", "Workers", "Build Order", "Ramp", "Hatchery", "Barcode", "Nydus", "Rematch"];
const ABOUTS = [
  "Ladder at night, regrets by morning.", "We scout. We just don't react.", "Beer league macro. Bring your own excuses.",
  "Founded after a 2 am losing streak. Nobody has slept since.", "Practice partners, drinking partners, in that order on a good week.",
  "No coaches, no schedule, no mercy for people who cannon rush us.", "We split the rent on a house once. The clan outlived the lease.",
  "Half of us are washed. The other half never got clean.", "Serious about the game. Unserious about everything else.",
  "If you tilt, you buy the next round.", "Open to anyone who can lose a game without typing a paragraph.",
  "Replays reviewed on Sundays. Hangovers reviewed never.", "We were going to quit after one more game. That was years ago.",
  "Cheese welcome. Bad manners are not. Fine, some bad manners.", "Mostly adults with jobs and a ladder problem.",
  "Built on spite, held together by group chat.", "One of us made Masters once and will not shut up about it.",
  "We keep each other honest and each other's builds stolen.", "Day jobs, night queues, questionable sleep.",
  "Recruiting anyone who still says gg and means it.", "Grudges kept on a spreadsheet.", "Smoke breaks between games, tactics during.",
];
const hash = (t) => { let h = 2166136261; for (const c of String(t)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619) >>> 0; } return h; };
// The clan behind a tag the bots were seeded with (or any tag: an unknown one gets a made-up name that starts with it).
export function seedName(tag) {
  const t = String(tag || "");
  if (SEED_NAMES[t]) return SEED_NAMES[t];
  const base = t.slice(0, -1), suf = t.slice(-1);
  if (SEED_NAMES[base] && SQUAD[suf]) return SEED_NAMES[base] + SQUAD[suf];
  return t.toUpperCase() + " " + NOUN[hash(t) % NOUN.length];
}
export const seedAbout = (tag) => ABOUTS[hash("about" + tag) % ABOUTS.length];
function tagFrom(name, n) {
  const words = name.toUpperCase().replace(/[^A-Z0-9 ]/g, "").split(/\s+/).filter(Boolean);
  const cons = (w) => w[0] + w.slice(1).replace(/[AEIOU]/g, "");
  const a = cons(words[0] || "X"), b = cons(words[words.length - 1] || "X");
  const shapes = [a.slice(0, 2) + b.slice(0, 1), a.slice(0, 1) + b.slice(0, 2), a.slice(0, 2) + b.slice(0, 2), a.slice(0, 3) + b.slice(0, 1),
    a.slice(0, 1) + b.slice(0, 3), a.slice(0, 3)];
  return shapes[n % shapes.length].slice(0, TAG_MAX);
}

// ------------------------------------------------------------------ what a person may type
// Names and tags: no slurs, no hate symbols, none of the two or three words that get a tag reported. A clan's
// description is checked for slurs only: the ladder is for adults and people swear.
const SLURS = ["nigger", "nigga", "niggr", "faggot", "fagot", "kike", "chink", "wetback", "tranny", "retard", "gook", "raghead", "towelhead", "beaner", "dyke"];
const HATE = ["nazi", "hitler", "heil", "holocaust", "genocide", "rapist", "rape", "pedo", "paedo", "molest", "jihad", "1488"];
const STRONG = ["fuck", "cunt", "cock", "pussy", "whore", "slut", "bitch", "shit", "wank", "jizz", "dildo", "penis", "vagina"];
// refused only as a whole word (they sit inside too many innocent ones), and as a tag
const WHOLE = ["isis", "anal", "coon", "paki", "spic", "negro", "kkk", "fag", "nig"];
const TAG_BAD = ["fag", "fgt", "kkk", "ss", "nig", "ngr", "cum", "fuk", "fck", "cnt", "sex", "xxx", "wtf", "kys", "tit", "ass", "jew", "gay", "homo", "nzi", ...WHOLE];
const RESERVED = ["admin", "moderator", "official", "kuroladder", "blizzard", "staff"];
// innocent words that contain one of the above
const FINE = ["scunthorpe", "cockpit", "cocktail", "peacock", "hancock", "cockroach", "cockatoo", "shiitake", "shitake", "grape", "drape", "scrape", "trapeze",
  "therapist", "torpedo", "pedometer", "vandyke", "skike", "pussycat", "pussywillow"];
const LEET = { 0: "o", 1: "i", 3: "e", 4: "a", 5: "s", 7: "t", 8: "b", "@": "a", $: "s", "!": "i" };
const flat = (s) => String(s || "").toLowerCase().replace(/[0134578@$!]/g, (c) => LEET[c]).replace(/[^a-z]/g, "").replace(/(.)\1{2,}/g, "$1$1");
const fine = (t) => { for (const f of FINE) t = t.split(f).join(" "); return t; };
function has(text, words) {
  const toks = String(text || "").toLowerCase().split(/[^a-z0-9@$!]+/).filter(Boolean);
  const joined = fine(flat(text));
  // each word by itself, and the whole thing when it is spelled out a letter or two at a time ("f u c k")
  const cands = toks.map((t) => fine(flat(t))).filter(Boolean);
  if (toks.length > 2 && toks.every((t) => t.length <= 2)) cands.push(joined);
  const digits = String(text || "").toLowerCase().replace(/[^a-z0-9]/g, "");
  return words.some((w) => {
    if (/\d/.test(w)) return digits.includes(w);
    const single = !/(.)\1/.test(w);
    if (cands.some((t) => t.includes(w) || (single && t.replace(/(.)\1+/g, "$1").includes(w)))) return true;
    return w.length >= 6 && joined.includes(w);      // a long one is unmistakable even across a space
  });
}
const whole = (text) => String(text || "").toLowerCase().split(/[^a-z0-9@$!]+/).some((t) => WHOLE.includes(flat(t)) || WHOLE.includes(t));
export function cleanClanName(s) {
  const name = String(s || "").replace(/[^A-Za-z0-9 '\-.]/g, "").replace(/\s+/g, " ").trim().slice(0, NAME_MAX + 8);
  if (name.length < NAME_MIN) return { error: `A clan name needs at least ${NAME_MIN} letters or numbers.` };
  if (name.length > NAME_MAX) return { error: `Keep the clan name to ${NAME_MAX} characters.` };
  if ((name.match(/[A-Za-z]/g) || []).length < 2) return { error: "A clan name needs at least two letters." };
  if (has(name, SLURS) || has(name, HATE) || has(name, STRONG) || whole(name)) return { error: "That name is not allowed. Pick another." };
  if (RESERVED.some((w) => flat(name).includes(w))) return { error: "That name is reserved. Pick another." };
  return { value: name };
}
export function cleanTag(s) {
  const raw = String(s || "").trim();
  if (/[^A-Za-z0-9]/.test(raw)) return { error: "A tag is letters and numbers only." };
  if (raw.length < TAG_MIN || raw.length > TAG_MAX) return { error: `A tag is ${TAG_MIN} to ${TAG_MAX} letters or numbers.` };
  const low = raw.toLowerCase();
  if (TAG_BAD.includes(low) || TAG_BAD.includes(flat(raw)) || has(raw, SLURS) || has(raw, HATE) || has(raw, STRONG)) return { error: "That tag is not allowed. Pick another." };
  return { value: raw };
}
export function cleanAbout(s) {
  // eslint-disable-next-line no-control-regex
  const about = String(s || "").replace(/[\u0000-\u001f\u007f<>]/g, " ").replace(/\s+/g, " ").trim();
  if (about.length > ABOUT_MAX) return { error: `Keep the description to ${ABOUT_MAX} characters.` };
  if (has(about, SLURS) || has(about, ["nazi", "hitler", "heil", "1488"])) return { error: "That description is not allowed." };
  return { value: about };
}

// ------------------------------------------------------------------ database helpers
// The free plan allows 50 database queries per invocation (a batch counts as one), and the once-a-minute invocation
// also runs the ladder and the bot conversations. So everything here is built as statements and sent in as few
// batches as possible: a quiet minute costs one query, the busiest one five.
const parse = (s, d) => { try { const v = JSON.parse(s); return v == null ? d : v; } catch { return d; } };
const SET = "INSERT INTO meta (key, value) VALUES (?1, ?2) ON CONFLICT(key) DO UPDATE SET value=?2";
const one = async (db, sql, ...p) => (await db.all(sql, ...p))[0] ?? null;
const stale = (db) => db.run("DELETE FROM meta WHERE key='clans_view'");
const err = (error, status = 400) => ({ error, status });
const int = (v) => Math.trunc(Number(v) || 0);
const changed = (res) => !!(res && res.meta && res.meta.changes);

// Creates the tables when they are not there. Safe to run any number of times; it only runs while the bookkeeping
// says the clans have not been set up (a new database, or the first minute after this code is deployed).
export const ensureClans = (db) => db.batch(SCHEMA.map((s) => db.run(s)));
const STATE = "SELECT value FROM meta WHERE key='clans_state'";
const saveState = (db, st) => db.run(SET, "clans_state", JSON.stringify(st));
const dayOf = (now) => new Date(now * 1000).toISOString().slice(0, 10);

// The rating that counts for a member: their MMR once they have ever finished placements (it carries over between acts).
const BOT_MMR = `CASE WHEN b.state=0 AND b.wins+b.losses>=${PLACEMENTS} THEN b.mmr END`;
const HUMAN_MMR = `CASE WHEN p.banned=0 AND (p.ranked=1 OR p.wins+p.losses>=${PLACEMENTS}) THEN p.mmr END`;
const MEMBER_MMR = `(SELECT CASE WHEN cm.who>0 THEN (SELECT ${BOT_MMR} FROM bots b WHERE b.id=cm.who) ELSE (SELECT ${HUMAN_MMR} FROM players p WHERE p.id=-cm.who) END AS x
    FROM clan_members cm WHERE cm.clan_id=clans.id)`;
const NAME_OF = (col) => `CASE WHEN ${col}>0 THEN (SELECT name FROM bots WHERE id=${col}) ELSE (SELECT name FROM players WHERE id=-${col}) END`;
// the same sum in JavaScript, for the tests and for anyone reading: the mean of the best TOP_N
export function ratingOf(mmrs) {
  const top = mmrs.filter((v) => v != null).sort((a, b) => b - a).slice(0, TOP_N);
  return top.length ? Math.round((top.reduce((s, v) => s + v, 0) / top.length) * 10) / 10 : null;
}
// Rating, rated members, size and people of some clans (or all of them), worked out inside the database in one statement.
const RERATE = `UPDATE clans SET
    rating=(SELECT round(AVG(x), 1) FROM (SELECT x FROM ${MEMBER_MMR} WHERE x IS NOT NULL ORDER BY x DESC LIMIT ${TOP_N})),
    ranked=(SELECT COUNT(*) FROM ${MEMBER_MMR} WHERE x IS NOT NULL),
    size=(SELECT COUNT(*) FROM clan_members cm WHERE cm.clan_id=clans.id),
    humans=(SELECT COUNT(*) FROM clan_members cm WHERE cm.clan_id=clans.id AND cm.who<0)`;
const rerate = (db, ids) => (ids ? db.run(RERATE + " WHERE id IN (SELECT value FROM json_each(?1))", JSON.stringify(ids.map(int))) : db.run(RERATE));
// a bot's tag is whatever clan it is in now
const tagSync = (db, who) => db.run("UPDATE bots SET clan=coalesce((SELECT c.tag FROM clan_members m JOIN clans c ON c.id=m.clan_id WHERE m.who=?1), '') WHERE id=?1", who);
const event = (db, clan, kind, who, name, now) => db.run("INSERT INTO clan_events (clan_id, ts, kind, who, name) VALUES (?1, ?2, ?3, ?4, ?5)", clan, now, kind, who, name || "");

async function whoIs(db, who) {
  who = int(who);
  if (who > 0) {
    const b = await one(db, "SELECT id, name, mmr, wins, losses, state FROM bots WHERE id=?1", who);
    return b && b.state === 0 ? { who, name: b.name, mmr: b.wins + b.losses >= PLACEMENTS ? b.mmr : null, bot: true } : null;
  }
  if (who < 0) {
    const p = await one(db, "SELECT id, name, mmr, ranked, wins, losses, banned FROM players WHERE id=?1", -who);
    return p && !p.banned ? { who, name: p.name, mmr: p.ranked || p.wins + p.losses >= PLACEMENTS ? p.mmr : null, bot: false } : null;
  }
  return null;
}
const memberOf = (db, who) => one(db, "SELECT cm.clan_id, cm.role, cm.joined, c.name, c.tag, c.owner, c.size FROM clan_members cm JOIN clans c ON c.id=cm.clan_id WHERE cm.who=?1", who);
const clanRow = (db, id) => one(db, "SELECT * FROM clans WHERE id=?1", int(id));

// Put somebody on a roster: the statements. The first one does it, and does nothing if they are in a clan already or
// this one is full; the rest only take effect when it did.
function joinStmts(db, clanId, who, name, now, role = "member") {
  const stmts = [
    db.run(`INSERT OR IGNORE INTO clan_members (who, clan_id, role, joined) SELECT ?1, ?2, ?3, ?4
        WHERE (SELECT COUNT(*) FROM clan_members WHERE clan_id=?2) < ${MAX_MEMBERS} AND EXISTS (SELECT 1 FROM clans WHERE id=?2)`, who, clanId, role, now),
    db.run("DELETE FROM clan_invites WHERE who=?1 AND EXISTS (SELECT 1 FROM clan_members WHERE who=?1 AND clan_id=?2)", who, clanId),
    db.run(`INSERT INTO clan_events (clan_id, ts, kind, who, name) SELECT ?1, ?2, ?3, ?4, ?5
        WHERE EXISTS (SELECT 1 FROM clan_members WHERE who=?4 AND clan_id=?1 AND joined=?2)`, clanId, now, role === "owner" ? "founded" : "joined", who, name || ""),
  ];
  if (who > 0) stmts.push(tagSync(db, who));
  stmts.push(rerate(db, [clanId]), stale(db));
  return stmts;
}
// Take somebody off a roster: the statements. When the owner goes, the clan passes to the member who has been there
// longest (a real player before a bot); a clan nobody is left in is closed.
const HEIR = "ORDER BY (who<0) DESC, joined ASC, who ASC LIMIT 1";
function partStmts(db, clanId, who, name, now, kind = "left") {
  const stmts = [
    db.run("DELETE FROM clan_members WHERE who=?1 AND clan_id=?2", who, clanId),
    event(db, clanId, kind, who, name, now),
    // the next owner (only when the one who left was the owner): the news first, while the clan still names the old one
    db.run(`INSERT INTO clan_events (clan_id, ts, kind, who, name) SELECT ?2, ?3, 'owner', who, ${NAME_OF("who")} FROM clan_members
        WHERE clan_id=?2 AND EXISTS (SELECT 1 FROM clans WHERE id=?2 AND owner=?1) ${HEIR}`, who, clanId, now),
    db.run(`UPDATE clans SET owner=coalesce((SELECT who FROM clan_members WHERE clan_id=?2 ${HEIR}), 0) WHERE id=?2 AND owner=?1`, who, clanId),
    db.run("UPDATE clan_members SET role='owner' WHERE clan_id=?1 AND role != 'owner' AND who=(SELECT owner FROM clans WHERE id=?1)", clanId),
    // a bot that takes over answers the waiting requests itself
    db.run("UPDATE clan_invites SET due=?2 WHERE clan_id=?1 AND kind='request' AND due=0 AND (SELECT owner FROM clans WHERE id=?1) > 0", clanId, now + 120),
    db.run("DELETE FROM clans WHERE id=?1 AND NOT EXISTS (SELECT 1 FROM clan_members WHERE clan_id=?1)", clanId),
    db.run("DELETE FROM clan_invites WHERE clan_id=?1 AND NOT EXISTS (SELECT 1 FROM clans WHERE id=?1)", clanId),
    db.run("DELETE FROM clan_events WHERE clan_id=?1 AND NOT EXISTS (SELECT 1 FROM clans WHERE id=?1)", clanId),
  ];
  if (who > 0) stmts.push(tagSync(db, who));
  stmts.push(rerate(db, [clanId]), stale(db));
  return stmts;
}
const closeStmts = (db, clanId) => [
  db.run("UPDATE bots SET clan='' WHERE id IN (SELECT who FROM clan_members WHERE clan_id=?1 AND who>0)", clanId),
  db.run("DELETE FROM clan_members WHERE clan_id=?1", clanId), db.run("DELETE FROM clan_invites WHERE clan_id=?1", clanId),
  db.run("DELETE FROM clan_events WHERE clan_id=?1", clanId), db.run("DELETE FROM clans WHERE id=?1", clanId), stale(db)];
// the same, done at once (what a player's action uses)
async function join(db, clan, w, now, role = "member") { return changed((await db.batch(joinStmts(db, clan.id, w.who, w.name, now, role)))[0]); }
async function part(db, clan, w, now, kind = "left") {
  const res = await db.batch([...partStmts(db, clan.id, w.who, w.name, now, kind), db.run("SELECT owner FROM clans WHERE id=?1", clan.id)]);
  const left = res[res.length - 1].results[0];
  return { closed: !left, owner: left ? left.owner : 0 };
}
const close = (db, clan) => db.batch(closeStmts(db, clan.id));

// ------------------------------------------------------------------ first run: the bots' tags become clans
async function boot(db, now) {
  await ensureClans(db);
  const [tags, made] = await db.batch([
    db.run("SELECT clan AS tag, COUNT(*) AS n FROM bots WHERE state=0 AND clan IS NOT NULL AND clan != '' GROUP BY clan"),
    db.run("SELECT value FROM meta WHERE key='created'")]);
  const t0 = Math.min(now, Number(made.results[0] && made.results[0].value) || now);
  const used = new Set();
  const rows = [];
  for (const { tag } of tags.results) {
    let name = seedName(tag);
    if (used.has(name.toLowerCase())) name = name + " " + tag;
    used.add(name.toLowerCase());
    rows.push([name, name.toLowerCase(), tag, String(tag).toLowerCase(), seedAbout(tag), t0]);
  }
  await db.batch([
    db.run(`INSERT OR IGNORE INTO clans (name, name_l, tag, tag_l, about, created) SELECT json_extract(value,'$[0]'), json_extract(value,'$[1]'),
        json_extract(value,'$[2]'), json_extract(value,'$[3]'), json_extract(value,'$[4]'), json_extract(value,'$[5]') FROM json_each(?1)`, JSON.stringify(rows)),
    db.run(`INSERT OR IGNORE INTO clan_members (who, clan_id, role, joined) SELECT b.id, c.id, 'member', ?1 FROM bots b JOIN clans c ON c.tag=b.clan
        WHERE b.state=0 AND b.clan != '' AND c.owner=0`, t0),
    // the member with the most games behind them runs it
    db.run(`UPDATE clans SET owner=coalesce((SELECT cm.who FROM clan_members cm JOIN bots b ON b.id=cm.who WHERE cm.clan_id=clans.id
        ORDER BY b.wins+b.losses DESC, b.id LIMIT 1), 0) WHERE owner=0`),
    db.run("UPDATE clan_members SET role='owner' WHERE role != 'owner' AND who IN (SELECT owner FROM clans)"),
    db.run("DELETE FROM clans WHERE owner=0"),
    rerate(db, null), stale(db),
    saveState(db, { boot: 1, slow: now, hour: now, day: dayOf(now) }),
  ]);
  return rows.length;
}

// ------------------------------------------------------------------ the bots' side
const clampP = (p) => Math.max(0, Math.min(0.92, p));
// Does a bot take an invitation? More likely into a clan around its own level or above; rarely away from a clan it
// is already in, and never away from one it runs.
function botJoins(bot, clan, cur, rng) {
  if (cur && cur.role === "owner") return false;
  if (!BOTS_CAN_REFUSE) return true;
  let p = 0.6;
  if (bot.mmr != null && clan.rating != null) {
    const d = bot.mmr - clan.rating;
    p *= d > 600 ? 0.35 : d > 300 ? 0.7 : d < -300 ? 1.25 : 1;
  }
  if (clan.size <= 2) p *= 0.85;
  if (cur) p *= 0.3;
  return rng() < clampP(p);
}
// Does a clan run by a bot take somebody who asked? Mostly yes; less so for someone far below its level.
function botAdmits(w, clan, rng) {
  if (clan.size >= MAX_MEMBERS) return false;
  let p = 0.8;
  if (w.mmr == null) p = 0.6;
  else if (clan.rating != null) { const d = w.mmr - clan.rating; p = d < -800 ? 0.25 : d < -400 ? 0.5 : d < 0 ? 0.8 : 0.92; }
  return rng() < clampP(p);
}
const refuse = (db, clanId, who, kind, now) => db.run("UPDATE clan_invites SET kind='refused', due=0, until=?3, sender=?4 WHERE clan_id=?1 AND who=?2",
  clanId, who, now + REFUSED_DAYS * 86400, kind === "invite" ? who : 0);

// Everything a bot has to answer that is due, with what is needed to decide, in one read.
const DUE = `SELECT i.clan_id, i.who, i.kind, c.owner, c.size, c.rating,
    b.name AS b_name, b.state AS b_state, CASE WHEN b.wins+b.losses>=${PLACEMENTS} THEN b.mmr END AS b_mmr,
    p.name AS p_name, p.banned AS p_banned, CASE WHEN p.ranked=1 OR p.wins+p.losses>=${PLACEMENTS} THEN p.mmr END AS p_mmr,
    m.clan_id AS cur_clan, m.role AS cur_role
    FROM clan_invites i JOIN clans c ON c.id=i.clan_id LEFT JOIN bots b ON i.who > 0 AND b.id=i.who LEFT JOIN players p ON i.who < 0 AND p.id=-i.who
    LEFT JOIN clan_members m ON m.who=i.who WHERE i.due > 0 AND i.due <= ?1 AND i.kind IN ('invite','request') ORDER BY i.due LIMIT 4`;
function answerStmts(db, due, now, rng) {
  const stmts = [], joins = [];
  let no = 0;
  for (const i of due) {
    const gone = i.who > 0 ? i.b_state !== 0 : i.p_name == null || i.p_banned;
    if (gone) { stmts.push(db.run("DELETE FROM clan_invites WHERE clan_id=?1 AND who=?2", i.clan_id, i.who)); continue; }
    const name = i.who > 0 ? i.b_name : i.p_name;
    const w = { who: i.who, name, mmr: i.who > 0 ? i.b_mmr : i.p_mmr }, cur = i.cur_clan ? { clan_id: i.cur_clan, role: i.cur_role } : null;
    if (i.kind === "request" && i.owner < 0) { stmts.push(db.run("UPDATE clan_invites SET due=0 WHERE clan_id=?1 AND who=?2", i.clan_id, i.who)); continue; }   // a person runs it now
    const ok = i.kind === "invite" ? i.who > 0 && i.size < MAX_MEMBERS && botJoins(w, i, cur, rng) : !cur && botAdmits(w, i, rng);
    if (ok) {
      if (cur) stmts.push(...partStmts(db, cur.clan_id, i.who, name, now));      // never the owner: botJoins said no for one
      joins.push(stmts.length);
      stmts.push(...joinStmts(db, i.clan_id, i.who, name, now));
    } else no += 1;
    // still there (a no, or the roster filled up meanwhile): it becomes a no
    stmts.push(refuse(db, i.clan_id, i.who, i.kind, now));
    if (!ok && i.kind === "invite") stmts.push(event(db, i.clan_id, "declined", i.who, name, now));
  }
  return { stmts, joins, no };
}

// A few bots at a time make up their minds: join a clan near their level, leave the one they are in, or start one.
const PICK = `SELECT b.id, b.name, b.mmr, b.wins, b.losses, m.clan_id, m.role FROM bots b LEFT JOIN clan_members m ON m.who=b.id
    WHERE b.id >= ?1 AND b.state=0 ORDER BY b.id LIMIT 1`;
function churnStmts(db, bots, clans, now, rng) {
  const stmts = [], marks = [];
  const names = new Set(clans.map((c) => c.name_l)), tags = new Set(clans.map((c) => c.tag_l));
  const seen = new Set();
  let total = clans.length;
  for (const b of bots) {
    if (!b || seen.has(b.id)) continue;
    seen.add(b.id);
    const roll = rng();
    if (b.clan_id) {
      if (b.role !== "owner" && roll < LEAVE_P) { marks.push(["left", stmts.length]); stmts.push(...partStmts(db, b.clan_id, b.id, b.name, now)); }
      continue;
    }
    if (roll < JOIN_P) {
      // nearest in level, give or take 200 MMR (so equal clans share the newcomers, as after a reset)
      const near = clans.filter((c) => c.size < MAX_MEMBERS).map((c) => [Math.abs((c.rating == null ? 2600 : c.rating) - b.mmr) + rng() * 200, c])
        .sort((x, y) => x[0] - y[0]).slice(0, 5).map((x) => x[1]);
      const clan = near[Math.floor(rng() * rng() * near.length)];      // the nearest ones most often
      if (!clan) continue;
      if (clan.owner > 0) { marks.push(["joined", stmts.length]); stmts.push(...joinStmts(db, clan.id, b.id, b.name, now)); continue; }
      // a clan a person runs: the bot asks, the owner decides (six waiting at most)
      marks.push(["asked", stmts.length]);
      stmts.push(db.run(`INSERT OR IGNORE INTO clan_invites (clan_id, who, kind, sender, name, created, due, until) SELECT ?1, ?2, 'request', ?2, ?3, ?4, 0, ?5
          WHERE (SELECT COUNT(*) FROM clan_invites WHERE clan_id=?1) < 6`, clan.id, b.id, b.name, now, now + INVITE_DAYS * 86400), stale(db));
    } else if (roll < JOIN_P + FOUND_P && total < MAX_CLANS) {
      for (let k = 0; k < 6; k++) {
        const name = ADJ[Math.floor(rng() * ADJ.length)] + " " + NOUN[Math.floor(rng() * NOUN.length)];
        const tag = tagFrom(name, k + Math.floor(rng() * 3));
        if (cleanClanName(name).error || cleanTag(tag).error || names.has(name.toLowerCase()) || tags.has(tag.toLowerCase())) continue;
        names.add(name.toLowerCase()); tags.add(tag.toLowerCase()); total += 1;
        marks.push(["founded", stmts.length]);
        stmts.push(
          db.run("INSERT OR IGNORE INTO clans (name, name_l, tag, tag_l, about, owner, created) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
            name, name.toLowerCase(), tag, tag.toLowerCase(), ABOUTS[Math.floor(rng() * ABOUTS.length)], b.id, now),
          db.run("INSERT OR IGNORE INTO clan_members (who, clan_id, role, joined) SELECT ?1, id, 'owner', ?2 FROM clans WHERE tag_l=?3 AND owner=?1 AND created=?2", b.id, now, tag.toLowerCase()),
          db.run("INSERT INTO clan_events (clan_id, ts, kind, who, name) SELECT clan_id, ?2, 'founded', ?1, ?3 FROM clan_members WHERE who=?1 AND role='owner' AND joined=?2", b.id, now, b.name),
          db.run("DELETE FROM clans WHERE tag_l=?1 AND NOT EXISTS (SELECT 1 FROM clan_members WHERE clan_id=clans.id)", tag.toLowerCase()),
          tagSync(db, b.id), db.run(RERATE + " WHERE tag_l=?1", tag.toLowerCase()), stale(db));
        break;
      }
    }
  }
  return { stmts, marks };
}

// Once a day: people who left the ladder leave their clans, new arrivals who came with a tag join the clan behind it,
// every clan has an owner who is in it, empty clans close, old invitations and news go.
const dailyStmts = (db, now) => [
  db.run("DELETE FROM clan_members WHERE who > 0 AND who NOT IN (SELECT id FROM bots WHERE state=0)"),
  db.run("DELETE FROM clan_members WHERE who < 0 AND -who NOT IN (SELECT id FROM players)"),
  db.run(`INSERT OR IGNORE INTO clan_members (who, clan_id, role, joined) SELECT b.id, c.id, 'member', ?1 FROM bots b JOIN clans c ON c.tag=b.clan
      WHERE b.state=0 AND b.clan != '' AND c.size < ${MAX_MEMBERS} AND b.id NOT IN (SELECT who FROM clan_members)`, now),
  db.run("UPDATE bots SET clan='' WHERE state=0 AND clan != '' AND id NOT IN (SELECT who FROM clan_members)"),
  db.run("DELETE FROM clans WHERE NOT EXISTS (SELECT 1 FROM clan_members cm WHERE cm.clan_id=clans.id)"),
  db.run(`UPDATE clans SET owner=(SELECT who FROM clan_members cm WHERE cm.clan_id=clans.id ${HEIR})
      WHERE NOT EXISTS (SELECT 1 FROM clan_members cm WHERE cm.clan_id=clans.id AND cm.who=clans.owner)`),
  db.run("UPDATE clan_members SET role='owner' WHERE role != 'owner' AND who=(SELECT owner FROM clans c WHERE c.id=clan_members.clan_id)"),
  db.run("UPDATE clan_members SET role='member' WHERE role='owner' AND who != (SELECT owner FROM clans c WHERE c.id=clan_members.clan_id)"),
  db.run("DELETE FROM clan_invites WHERE until < ?1 OR clan_id NOT IN (SELECT id FROM clans)", now),
  db.run("DELETE FROM clan_events WHERE ts < ?1 OR clan_id NOT IN (SELECT id FROM clans)", now - 30 * 86400),
  rerate(db, null), stale(db),
];

// Called once a minute after the ladder's own tick. Never throws: the ladder does not depend on it.
// Queries used: 1 on a quiet minute; +1 when bots have answers due; +2 every SLOW seconds; +1 for the two-hourly
// ratings and the daily housekeeping (both go in the same batch as whatever else is written).
export async function clanTick(db, now, opts = {}) {
  const rng = opts.rng || Math.random;
  try {
    let first;
    try { first = await db.batch([db.run(STATE), db.run(DUE, now), db.run("SELECT MAX(id) AS m FROM bots")]); } catch (e) {
      if (!/no such table/.test(String(e && e.message))) throw e;
      first = null;                                    // the clan tables are not there yet
    }
    const st = first ? parse(first[0].results[0] && first[0].results[0].value, {}) : {};
    if (!st.boot) return { did: "boot", clans: await boot(db, now) };
    const out = { did: "tick" };
    const write = [];
    let dirty = false;
    if (first[1].results.length) {
      const a = answerStmts(db, first[1].results, now, rng);
      const res = await db.batch(a.stmts);
      out.answered = { yes: a.joins.filter((k) => changed(res[k])).length, no: a.no };
    }
    const top = (first[2].results[0] || {}).m || 0;
    if ((now - (st.slow || 0) >= SLOW || now < (st.slow || 0)) && top) {
      st.slow = now; dirty = true;
      const picks = [];
      for (let k = 0; k < SAMPLE; k++) picks.push(db.run(PICK, 1 + Math.floor(rng() * top)));
      const res = await db.batch([...picks, db.run("SELECT id, name_l, tag_l, owner, size, rating FROM clans")]);
      const c = churnStmts(db, res.slice(0, SAMPLE).map((r) => r.results[0]), res[SAMPLE].results, now, rng);
      out.moves = { marks: c.marks, at: write.length };
      write.push(...c.stmts);
    }
    if (now - (st.hour || 0) >= 7200 || now < (st.hour || 0)) { st.hour = now; dirty = true; write.push(rerate(db, null), stale(db)); }
    if (st.day !== dayOf(now)) { st.day = dayOf(now); dirty = true; out.daily = true; write.push(...dailyStmts(db, now)); }
    if (dirty) {
      const res = await db.batch([...write, saveState(db, st)]);
      if (out.moves) {
        const moves = { joined: 0, left: 0, founded: 0, asked: 0 };
        for (const [kind, k] of out.moves.marks) if (changed(res[out.moves.at + k])) moves[kind] += 1;
        out.moves = moves;
      }
    }
    return out;
  } catch (e) {
    const error = String(e && e.message).slice(0, 200);
    console.warn("clans:", error);
    return { did: "error", error };
  }
}
// Before anything a person does or reads: make sure the clans are set up (one small read when they are).
async function ready(db, now) {
  let st = {};
  try { st = parse(((await one(db, STATE)) || {}).value, {}); } catch (e) { if (!/no such table/.test(String(e && e.message))) throw e; }
  if (!st.boot) await boot(db, now);
}

// ------------------------------------------------------------------ what the apps read
const LIMITS = { top_n: TOP_N, min_roster: MIN_ROSTER, max_members: MAX_MEMBERS, name_min: NAME_MIN, name_max: NAME_MAX, tag_min: TAG_MIN, tag_max: TAG_MAX,
  about_max: ABOUT_MAX, invite_days: INVITE_DAYS };
// Every clan, best first, and every real player's tag. One blob, rebuilt at most once a minute.
// clans rows: [id, name, tag, about, owner, owner_name, size, rated members, rating (null = none yet), rank (null = not enough rated members), created, humans]
// humans rows: [id (negative), tag, clan id]
export async function clansView(db, now) {
  await ready(db, now);
  const cached = await one(db, "SELECT value FROM meta WHERE key='clans_view'");
  if (cached && cached.value) {
    const at = Number(cached.value.slice(6, cached.value.indexOf(",")));
    if (now - at < 60) return cached.value;
  }
  const [clans, humans] = await db.batch([
    db.run(`SELECT c.id, c.name, c.tag, c.about, c.owner, CASE WHEN c.owner>0 THEN (SELECT name FROM bots WHERE id=c.owner)
        ELSE (SELECT name FROM players WHERE id=-c.owner) END AS owner_name, c.size, c.ranked, c.rating, c.created, c.humans FROM clans c`),
    db.run("SELECT cm.who, c.tag, c.id FROM clan_members cm JOIN clans c ON c.id=cm.clan_id WHERE cm.who < 0"),
  ]);
  const list = clans.results.map((c) => ({ ...c, on: c.ranked >= MIN_ROSTER && c.rating != null }));
  list.sort((a, b) => (b.on - a.on) || ((b.rating || 0) - (a.rating || 0)) || (b.size - a.size) || (a.id - b.id));
  let rank = 0;
  const rows = list.map((c) => [c.id, c.name, c.tag, c.about || "", c.owner, c.owner_name || "", c.size, c.ranked, c.rating == null ? null : Math.round(c.rating),
    c.on ? ++rank : null, Math.floor(c.created || 0), c.humans]);
  const body = `{"at":${Math.floor(now)},"limits":${JSON.stringify(LIMITS)},"clans":${JSON.stringify(rows)},"humans":${JSON.stringify(humans.results.map((h) => [h.who, h.tag, h.id]))}}`;
  await db.go(db.run(SET, "clans_view", body));
  return body;
}

// One clan: its roster (best first) and its recent news.
export async function clanView(db, id, now) {
  await ready(db, now);
  const c = await clanRow(db, id);
  if (!c) return err("No such clan.", 404);
  const [bots, humans, events, above] = await db.batch([
    db.run(`SELECT cm.who, cm.role, cm.joined, b.name, b.race, b.country, b.mmr, b.s_wins, b.s_losses, b.wins, b.losses, b.streak,
        CASE WHEN b.tz <= -3 THEN 'NA' WHEN b.tz <= 4 THEN 'EU' WHEN b.tz <= 8 THEN 'CN' ELSE 'KR' END AS region
        FROM clan_members cm JOIN bots b ON b.id=cm.who WHERE cm.clan_id=?1 AND cm.who > 0`, c.id),
    db.run(`SELECT cm.who, cm.role, cm.joined, p.name, p.race, p.country, p.mmr, p.ranked, p.s_wins, p.s_losses, p.wins, p.losses, p.streak, p.region,
        p.last_seen, p.avatar FROM clan_members cm JOIN players p ON p.id=-cm.who WHERE cm.clan_id=?1 AND cm.who < 0 AND p.banned=0`, c.id),
    db.run("SELECT ts, kind, who, name FROM clan_events WHERE clan_id=?1 ORDER BY id DESC LIMIT 25", c.id),
    db.run(`SELECT COUNT(*) AS n FROM clans WHERE ranked >= ${MIN_ROSTER} AND rating > ?1`, c.rating == null ? 1e9 : c.rating),
  ]);
  const members = [
    ...bots.results.map((b) => ({ who: b.who, human: false, name: b.name, race: b.race, country: b.country, region: b.region, role: b.role, joined: b.joined,
      ranked: b.s_wins + b.s_losses >= PLACEMENTS, rated: b.wins + b.losses >= PLACEMENTS, mmr: Math.round(b.mmr), wins: b.s_wins, losses: b.s_losses, streak: b.streak })),
    ...humans.results.map((p) => ({ who: p.who, human: true, name: p.name, race: p.race, country: p.country, region: p.region, role: p.role, joined: p.joined,
      ranked: !!p.ranked, rated: !!p.ranked || p.wins + p.losses >= PLACEMENTS, mmr: Math.round(p.mmr), wins: p.s_wins, losses: p.s_losses, streak: p.streak,
      online: now - p.last_seen < 150, avatar: p.avatar || 0 })),
  ];
  members.sort((a, b) => (b.rated - a.rated) || (b.mmr - a.mmr) || (a.who - b.who));
  let n = 0;
  for (const m of members) { m.counts = m.rated && n < TOP_N; if (m.counts) n += 1; if (!m.ranked) m.mmr = m.rated ? m.mmr : null; }
  const on = c.ranked >= MIN_ROSTER && c.rating != null;
  return { clan: { id: c.id, name: c.name, tag: c.tag, about: c.about || "", owner: c.owner, created: Math.floor(c.created || 0), size: members.length,
    ranked: c.ranked, rating: c.rating == null ? null : Math.round(c.rating), rank: on ? above.results[0].n + 1 : null, bot_run: c.owner > 0 },
  members, events: events.results, limits: LIMITS };
}

// Where one person stands: their clan, invitations to them, requests they made, answers that were no, and (for an
// owner) who is waiting on them.
export async function clanMine(db, who, now) {
  const [m, inv, pend] = await db.batch([
    db.run("SELECT cm.clan_id, cm.role, cm.joined, c.name, c.tag, c.owner FROM clan_members cm JOIN clans c ON c.id=cm.clan_id WHERE cm.who=?1", who),
    db.run(`SELECT i.clan_id, i.kind, i.created, i.until, i.sender, c.name, c.tag, c.size, c.rating, c.ranked FROM clan_invites i JOIN clans c ON c.id=i.clan_id
        WHERE i.who=?1 AND i.until > ?2 ORDER BY i.created DESC`, who, now),
    db.run(`SELECT who, kind, name, created, until FROM clan_invites WHERE clan_id=(SELECT clan_id FROM clan_members WHERE who=?1 AND role='owner')
        AND until > ?2 ORDER BY created DESC LIMIT 60`, who, now),
  ]);
  const mine = m.results[0] || null;
  const row = (i) => ({ clan: i.clan_id, name: i.name, tag: i.tag, size: i.size, rating: i.rating == null || i.ranked < MIN_ROSTER ? null : Math.round(i.rating),
    ts: Math.floor(i.created), until: Math.floor(i.until) });
  return { clan: mine ? { id: mine.clan_id, name: mine.name, tag: mine.tag, role: mine.role, since: Math.floor(mine.joined) } : null,
    invites: inv.results.filter((i) => i.kind === "invite").map(row), requests: inv.results.filter((i) => i.kind === "request").map(row),
    // only the clans that said no to me (a no I gave myself is not news)
    refused: inv.results.filter((i) => i.kind === "refused" && i.sender !== who).map(row),
    // for an owner: who is waiting on the clan, and who said no
    pending: pend.results.map((i) => ({ who: i.who, kind: i.kind, name: i.name, ts: Math.floor(i.created), until: Math.floor(i.until), human: i.who < 0 })) };
}

// ------------------------------------------------------------------ what a player can do (POST /clan)
// p is the signed-in player's row. Every answer carries `mine` (see clanMine); a refusal is { error, status }.
export async function clanDo(db, p, body, now, opts = {}) {
  const rng = opts.rng || Math.random;
  await ready(db, now);
  const me = { who: -p.id, name: p.name, mmr: p.ranked || p.wins + p.losses >= PLACEMENTS ? p.mmr : null, bot: false };
  const what = String(body.do || "mine");
  const cur = await memberOf(db, me.who);
  const done = async (extra = {}) => ({ ok: true, ...extra, mine: await clanMine(db, me.who, now) });
  const mustOwn = () => (!cur ? "You are not in a clan." : cur.role !== "owner" ? "Only the clan's owner can do that." : null);
  if (what === "mine") return done();

  if (what === "create") {
    if (cur) return err("Leave your clan before you start another.");
    const name = cleanClanName(body.name), tag = cleanTag(body.tag), about = cleanAbout(body.about);
    for (const x of [name, tag, about]) if (x.error) return err(x.error);
    const taken = await db.all("SELECT name_l, tag_l FROM clans WHERE name_l=?1 OR tag_l=?2", name.value.toLowerCase(), tag.value.toLowerCase());
    if (taken.some((t) => t.tag_l === tag.value.toLowerCase())) return err("Another clan has that tag. Pick another.", 409);
    if (taken.length) return err("Another clan has that name. Pick another.", 409);
    const r = await db.go(db.run("INSERT OR IGNORE INTO clans (name, name_l, tag, tag_l, about, owner, created) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
      name.value, name.value.toLowerCase(), tag.value, tag.value.toLowerCase(), about.value, me.who, now));
    if (!r.meta || !r.meta.changes) return err("Another clan has that name or tag. Pick another.", 409);
    const clan = await one(db, "SELECT * FROM clans WHERE tag_l=?1", tag.value.toLowerCase());
    if (!(await join(db, clan, me, now, "owner"))) { await close(db, clan); return err("You are in a clan already."); }
    return done({ clan: clan.id });
  }

  if (what === "edit") {
    const no = mustOwn(); if (no) return err(no, 403);
    const clan = await clanRow(db, cur.clan_id);
    const name = body.name === undefined ? { value: clan.name } : cleanClanName(body.name);
    const tag = body.tag === undefined ? { value: clan.tag } : cleanTag(body.tag);
    const about = body.about === undefined ? { value: clan.about } : cleanAbout(body.about);
    for (const x of [name, tag, about]) if (x.error) return err(x.error);
    const taken = await db.all("SELECT name_l, tag_l FROM clans WHERE id != ?3 AND (name_l=?1 OR tag_l=?2)", name.value.toLowerCase(), tag.value.toLowerCase(), clan.id);
    if (taken.some((t) => t.tag_l === tag.value.toLowerCase())) return err("Another clan has that tag. Pick another.", 409);
    if (taken.length) return err("Another clan has that name. Pick another.", 409);
    const stmts = [db.run("UPDATE clans SET name=?1, name_l=?2, tag=?3, tag_l=?4, about=?5 WHERE id=?6", name.value, name.value.toLowerCase(), tag.value,
      tag.value.toLowerCase(), about.value, clan.id), stale(db)];
    if (tag.value !== clan.tag) stmts.push(db.run("UPDATE bots SET clan=?1 WHERE id IN (SELECT who FROM clan_members WHERE clan_id=?2 AND who > 0)", tag.value, clan.id));
    if (name.value !== clan.name || tag.value !== clan.tag) stmts.push(event(db, clan.id, "renamed", me.who, `${name.value} <${tag.value}>`, now));
    await db.batch(stmts);
    return done();
  }

  if (what === "invite") {
    const no = mustOwn(); if (no) return err(no, 403);
    const w = await whoIs(db, body.who);
    if (!w) return err("That player is not on the ladder.", 404);
    if (w.who === me.who) return err("You are in the clan already.");
    const clan = await clanRow(db, cur.clan_id);
    if (clan.size >= MAX_MEMBERS) return err(`The clan is full (${MAX_MEMBERS} members).`);
    const theirs = await memberOf(db, w.who);
    if (theirs && theirs.clan_id === clan.id) return err(`${w.name} is in the clan already.`);
    const was = await one(db, "SELECT kind, until FROM clan_invites WHERE clan_id=?1 AND who=?2", clan.id, w.who);
    if (was && was.until > now) {
      if (was.kind === "invite") return err(`${w.name} has an invitation from you already.`);
      if (was.kind === "refused") return err(`${w.name} said no a little while ago. Ask again in a few days.`);
      if (was.kind === "request") {      // they asked first: this is a yes
        if (theirs) return err(`${w.name} has joined another clan since asking.`);
        if (!(await join(db, clan, w, now))) return err("The clan is full.");
        return done({ joined: w.name });
      }
    }
    const out = await one(db, "SELECT COUNT(*) AS n FROM clan_invites WHERE clan_id=?1 AND kind='invite' AND until > ?2", clan.id, now);
    if (out.n >= MAX_PENDING) return err(`You have ${MAX_PENDING} invitations out already. Wait for some answers or take one back.`);
    await db.batch([db.run(`INSERT INTO clan_invites (clan_id, who, kind, sender, name, created, due, until) VALUES (?1, ?2, 'invite', ?3, ?4, ?5, ?6, ?7)
        ON CONFLICT(clan_id, who) DO UPDATE SET kind='invite', sender=?3, name=?4, created=?5, due=?6, until=?7`,
      clan.id, w.who, me.who, w.name, now, w.bot ? now + 60 + Math.floor(rng() * 540) : 0, now + INVITE_DAYS * 86400)]);
    return done({ invited: w.name, bot: w.bot });
  }

  if (what === "cancel") {      // take back an invitation I sent (owner), or a request I made (clan given)
    if (body.clan !== undefined) await db.go(db.run("DELETE FROM clan_invites WHERE clan_id=?1 AND who=?2 AND kind='request'", Math.trunc(Number(body.clan) || 0), me.who));
    else {
      const no = mustOwn(); if (no) return err(no, 403);
      await db.go(db.run("DELETE FROM clan_invites WHERE clan_id=?1 AND who=?2 AND kind='invite'", cur.clan_id, Math.trunc(Number(body.who) || 0)));
    }
    return done();
  }

  if (what === "accept" || what === "decline") {      // an invitation to me
    const clan = await clanRow(db, body.clan);
    const inv = clan && (await one(db, "SELECT kind, until FROM clan_invites WHERE clan_id=?1 AND who=?2", clan.id, me.who));
    if (!inv || inv.kind !== "invite" || inv.until <= now) return err("That invitation is no longer open.", 404);
    if (what === "decline") {
      await db.batch([refuse(db, clan.id, me.who, "invite", now), event(db, clan.id, "declined", me.who, me.name, now)]);
      return done();
    }
    if (cur) return err(`Leave ${cur.name} first.`);
    if (!(await join(db, clan, me, now))) return err(`${clan.name} is full.`);
    return done({ joined: clan.name });
  }

  if (what === "join") {      // ask to join
    if (cur) return err(`Leave ${cur.name} first.`);
    const clan = await clanRow(db, body.clan);
    if (!clan) return err("No such clan.", 404);
    if (clan.size >= MAX_MEMBERS) return err(`${clan.name} is full.`);
    const was = await one(db, "SELECT kind, until FROM clan_invites WHERE clan_id=?1 AND who=?2", clan.id, me.who);
    if (was && was.until > now) {
      if (was.kind === "invite") { if (!(await join(db, clan, me, now))) return err(`${clan.name} is full.`); return done({ joined: clan.name }); }
      if (was.kind === "request") return err(`You have asked ${clan.name} already.`);
      if (was.kind === "refused") return err(`${clan.name} said no a little while ago. Ask again in a few days.`);
    }
    const mineOut = await one(db, "SELECT COUNT(*) AS n FROM clan_invites WHERE who=?1 AND kind='request' AND until > ?2", me.who, now);
    if (mineOut.n >= MAX_REQUESTS) return err(`You are waiting on ${MAX_REQUESTS} clans already. Take a request back first.`);
    await db.batch([db.run(`INSERT INTO clan_invites (clan_id, who, kind, sender, name, created, due, until) VALUES (?1, ?2, 'request', ?2, ?3, ?4, ?5, ?6)
        ON CONFLICT(clan_id, who) DO UPDATE SET kind='request', sender=?2, name=?3, created=?4, due=?5, until=?6`,
      clan.id, me.who, me.name, now, clan.owner > 0 ? now + 60 + Math.floor(rng() * 540) : 0, now + INVITE_DAYS * 86400)]);
    return done({ asked: clan.name, bot_run: clan.owner > 0 });
  }

  if (what === "approve" || what === "reject") {      // a request to my clan
    const no = mustOwn(); if (no) return err(no, 403);
    const who = Math.trunc(Number(body.who) || 0);
    const inv = await one(db, "SELECT kind, until, name FROM clan_invites WHERE clan_id=?1 AND who=?2", cur.clan_id, who);
    if (!inv || inv.kind !== "request" || inv.until <= now) return err("That request is no longer open.", 404);
    if (what === "reject") { await db.go(refuse(db, cur.clan_id, who, "request", now)); return done(); }
    const w = await whoIs(db, who);
    if (!w) { await db.go(db.run("DELETE FROM clan_invites WHERE clan_id=?1 AND who=?2", cur.clan_id, who)); return err("That player has left the ladder.", 404); }
    if (await memberOf(db, who)) { await db.go(db.run("DELETE FROM clan_invites WHERE clan_id=?1 AND who=?2", cur.clan_id, who)); return err(`${w.name} has joined another clan since asking.`); }
    if (!(await join(db, await clanRow(db, cur.clan_id), w, now))) return err(`The clan is full (${MAX_MEMBERS} members).`);
    return done({ joined: w.name });
  }

  if (what === "leave") {
    if (!cur) return err("You are not in a clan.");
    const r = await part(db, await clanRow(db, cur.clan_id), me, now);
    return done({ left: cur.name, closed: r.closed });
  }

  if (what === "kick") {
    const no = mustOwn(); if (no) return err(no, 403);
    const who = Math.trunc(Number(body.who) || 0);
    if (who === me.who) return err("You cannot kick yourself. Leave the clan instead.");
    const theirs = await memberOf(db, who);
    if (!theirs || theirs.clan_id !== cur.clan_id) return err("That player is not in your clan.", 404);
    const w = (await whoIs(db, who)) || { who, name: "", bot: who > 0 };
    await part(db, await clanRow(db, cur.clan_id), w, now, "kicked");
    return done({ kicked: w.name });
  }

  if (what === "transfer") {
    const no = mustOwn(); if (no) return err(no, 403);
    const who = Math.trunc(Number(body.who) || 0);
    const theirs = await memberOf(db, who);
    if (who === me.who || !theirs || theirs.clan_id !== cur.clan_id) return err("Pick another member of your clan.", 404);
    const w = await whoIs(db, who);
    await db.batch([db.run("UPDATE clans SET owner=?1 WHERE id=?2", who, cur.clan_id), db.run("UPDATE clan_members SET role='member' WHERE who=?1", me.who),
      db.run("UPDATE clan_members SET role='owner' WHERE who=?1", who), event(db, cur.clan_id, "owner", who, w ? w.name : "", now),
      // a bot answers the requests itself from here on
      db.run("UPDATE clan_invites SET due=?2 WHERE clan_id=?1 AND kind='request' AND ?3 > 0", cur.clan_id, now + 120, who), stale(db)]);
    return done({ owner: w ? w.name : "" });
  }

  if (what === "disband") {
    const no = mustOwn(); if (no) return err(no, 403);
    await close(db, await clanRow(db, cur.clan_id));
    return done({ closed: true });
  }
  return err("Unknown clan action.", 404);
}
