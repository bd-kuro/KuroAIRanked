// The scene: short news items about the shared ladder, written from games that were really played.
//
// Items come from three places, and every number in them is a number from the game that caused it:
//   - bots' ladder games (the once-a-minute tick): upsets near the top, win streaks reaching a milestone, long streaks
//     ended
//   - people's ranked games against bots (/result): a win over a much higher-rated bot, a win streak milestone
//   - the weekly Grandmaster Cup: the champion, the final's score, the biggest upset of the bracket
// plus, read at view time from the clans' own table when asked (?clans=1), clans founded lately (no extra writes).
//
// Table `scene` (schema 12). Cost: items are kept in memory during a tick and written with one INSERT (a json_each),
// at most PER_TICK a minute and PER_DAY a UTC day; newDay keeps the newest KEEP rows. /scene reads at most 60 rows.

export const PER_TICK = 4, PER_DAY = 240, KEEP = 600, CLAN_SCAN = 3000;
export const UPSET_GAP = 400;           // a bot win over a bot this much higher (visible MMR, before the game)
export const HUMAN_UPSET_GAP = 250;     // a person's win over a bot this much higher
export const STREAKS = [10, 15, 20, 25, 30, 40];
export const HUMAN_STREAKS = [5, 10, 15, 20];
export const ENDED_STREAK = 12;         // ending a streak this long is news

export const SCENE_SCHEMA = [
  "CREATE TABLE IF NOT EXISTS scene (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, text TEXT, ids TEXT DEFAULT '[]', data TEXT DEFAULT '{}')",
];

const n0 = (v) => Math.round(Number(v) || 0).toLocaleString("en-US");

// One bot game's news (0 to 2 items). g: winner/loser ids, names, MMR before and after, the loser's streak before the
// game, the winner's streak after it, and whether each was ranked before the game. line: the MMR a game must be near
// the top of the ladder to count (the Diamond line).
export function botGameItems(g, line, ts) {
  const out = [];
  if (!g.wRanked || !g.lRanked) return out;
  const gap = g.lBefore - g.wBefore;
  const ended = g.lStreakBefore >= ENDED_STREAK && g.lBefore >= line;
  if (gap >= UPSET_GAP && g.lBefore >= line) {
    // one line for one game: an upset that also ends a streak says so
    out.push({ ts, kind: "upset", text: `Upset: ${g.wName} (${n0(g.wBefore)}) beat ${g.lName} (${n0(g.lBefore)})` +
      (ended ? `, ending a ${g.lStreakBefore}-game win streak.` : "."),
      ids: [g.w, g.l], data: { gap: Math.round(gap), w_mmr: Math.round(g.wBefore), l_mmr: Math.round(g.lBefore), ...(ended ? { streak: g.lStreakBefore } : {}) } });
  } else if (ended) {
    out.push({ ts, kind: "streak_end", text: `${g.wName} ended ${g.lName}'s ${g.lStreakBefore}-game win streak.`,
      ids: [g.w, g.l], data: { streak: g.lStreakBefore } });
  }
  if (STREAKS.includes(g.wStreak) && g.wAfter >= line) {
    out.push({ ts, kind: "streak", text: `${g.wName} has won ${g.wStreak} in a row, now at ${n0(g.wAfter)} MMR.`,
      ids: [g.w], data: { streak: g.wStreak, mmr: Math.round(g.wAfter) } });
  }
  return out;
}

// A person's ranked game against a bot. who: minus the player's id (as in the games table).
export function humanGameItems(h, ts) {
  const out = [];
  if (h.placement) return out;
  if (h.won && h.bBefore - h.before >= HUMAN_UPSET_GAP) {
    out.push({ ts, kind: "upset", text: `Upset: ${h.name} (${n0(h.before)}) beat ${h.bName} (${n0(h.bBefore)}).`,
      ids: [h.who, h.b], data: { gap: Math.round(h.bBefore - h.before), human: 1 } });
  }
  if (h.won && HUMAN_STREAKS.includes(h.streak)) {
    out.push({ ts, kind: "streak", text: `${h.name} has won ${h.streak} ranked games in a row, now at ${n0(h.after)} MMR.`,
      ids: [h.who], data: { streak: h.streak, human: 1 } });
  }
  return out;
}

// The Grandmaster Cup's news: champion and final, and the biggest seed upset (a seed at least 8 places lower winning).
export function cupItems(name, st, ts) {
  const out = [];
  if (st.champion == null) return out;
  const final = st.bracket[st.bracket.length - 1][0];
  const champ = st.entrants[st.champion], other = st.entrants[final.a === st.champion ? final.b : final.a];
  const cw = final.wins[final.a === st.champion ? 0 : 1], ow = final.wins[final.a === st.champion ? 1 : 0];
  out.push({ ts, kind: "cup", text: `${champ.name} won the ${name}, beating ${other.name} ${cw}–${ow} in the final.`,
    ids: [champ.pid, other.pid], data: { seed: champ.seed } });
  let best = null;
  st.bracket.forEach((rnd, r) => rnd.forEach((m) => {
    if (m.winner == null) return;
    const loser = m.winner === m.a ? m.b : m.a, W = st.entrants[m.winner], Lo = st.entrants[loser];
    const gap = W.seed - Lo.seed;
    if (gap >= 8 && (!best || gap > best.gap)) best = { gap, W, Lo, r, score: [m.wins[m.winner === m.a ? 0 : 1], m.wins[m.winner === m.a ? 1 : 0]] };
  }));
  if (best) {
    out.push({ ts, kind: "upset", text: `${name}: ${best.W.name} (seed ${best.W.seed}) knocked out ${best.Lo.name} (seed ${best.Lo.seed}) ${best.score[0]}–${best.score[1]} in the ${st.rounds[best.r]}.`,
      ids: [best.W.pid, best.Lo.pid], data: { gap: best.gap } });
  }
  return out;
}

// Rows for one INSERT ... SELECT FROM json_each(?1).
export const sceneInsertSql = "INSERT INTO scene (ts, kind, text, ids, data) SELECT json_extract(value,'$[0]'), json_extract(value,'$[1]'), " +
  "json_extract(value,'$[2]'), json_extract(value,'$[3]'), json_extract(value,'$[4]') FROM json_each(?1)";
export const sceneRows = (items) => JSON.stringify(items.map((x) => [x.ts, x.kind, x.text, JSON.stringify(x.ids || []), JSON.stringify(x.data || {})]));

// Keep a day's count: returns how many more may be written today.
export function sceneRoom(st, ts) {
  const day = new Date(ts * 1000).toISOString().slice(0, 10);
  if (!st.scene || st.scene.day !== day) st.scene = { day, n: 0 };
  return Math.max(0, PER_DAY - st.scene.n);
}

// GET /scene: the newest items (after an id, if given), and clans founded lately.
export async function sceneView(db, url) {
  const after = Math.max(0, Number(url.searchParams.get("after")) || 0);
  const limit = Math.min(60, Math.max(1, Number(url.searchParams.get("limit")) || 40));
  let rows = [];
  try {
    rows = await db.all("SELECT id, ts, kind, text, ids FROM scene WHERE id > ?1 ORDER BY id DESC LIMIT ?2", after, limit);
  } catch (e) { rows = []; }
  const items = rows.map((r) => ({ id: r.id, ts: r.ts, kind: r.kind, text: r.text, ids: safe(r.ids) }));
  let clans = [];
  // clans founded lately: only when asked (the app asks every half hour), and never scanning more than the newest
  // CLAN_SCAN clan events (the table has no index on kind, and it is the clans' own)
  if (url.searchParams.get("clans") === "1") try {
    clans = (await db.all(`SELECT e.id, e.ts, e.who, e.name, c.name AS clan, c.tag FROM clan_events e JOIN clans c ON c.id=e.clan_id
        WHERE e.kind='founded' AND e.id > (SELECT MAX(id) FROM clan_events) - ${CLAN_SCAN} ORDER BY e.id DESC LIMIT 5`)).map((r) => ({ id: "c" + r.id, ts: r.ts, kind: "clan",
      text: `${r.name} founded the clan ${r.clan} [${r.tag}].`, ids: [r.who] }));
  } catch (e) { clans = []; }       // no clan tables yet
  return { items, clans, last: items.length ? items[0].id : after };
}
const safe = (s) => { try { return JSON.parse(s || "[]"); } catch (e) { return []; } };
