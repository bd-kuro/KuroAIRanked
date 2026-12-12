"use strict";
/* StarCraft II clans: the clan ladder (#/clans) and one clan's roster (#/clan/<id>).
   Loaded before app.js and only defines functions; it uses app.js's helpers ($, esc, api, toast, go ...) when a page is drawn.
   The same pages serve the shared ladder (clans kept by the service) and the private one (kept on this PC). */

const CLAN = { q: "", form: false, edit: false };
const clanTag = (tag) => `<span class="clan">&lt;${esc(tag)}&gt;</span>`;
const clanRating = (c) => (c.rank ? `<b class="num">${fmtNum(c.rating)}</b>` : c.rating != null ? `<span class="num muted" title="Needs ${CLAN.limits ? CLAN.limits.min_roster : 3} rated members for a place on the clan ladder">${fmtNum(c.rating)}</span>` : `<span class="muted">–</span>`);
const CLAN_NEWS = { founded: "founded the clan", joined: "joined", left: "left", kicked: "was kicked", declined: "turned the invitation down", owner: "took over as owner" };
function clanNews(e) {
  const who = e.id === 0 ? `<b style="color:var(--red2)">${esc(e.name)}</b>` : e.id ? `<a href="#/profile/${e.id}"><b>${esc(e.name)}</b></a>` : `<b>${esc(e.name)}</b>`;
  const text = e.kind === "renamed" ? `The clan is now <b>${esc(e.name)}</b>` : `${who} ${CLAN_NEWS[e.kind] || esc(e.kind)}`;
  return `<div class="it"><span>${text}</span><span class="dim small">${ago(e.ts)}</span></div>`;
}
// one button = one request; afterwards the page is drawn again and the menu's counter with it
async function clanAct(body, ok, redraw) {
  try {
    const r = await api("sc2_clans", body);
    const d = r.did || {};
    toast(typeof ok === "function" ? ok(d) : ok);
    S.state = null; await refreshState();
    if (d.closed && S.route.startsWith("clan/")) return go("clans");
    await (redraw || pageClans)();
  } catch (e) { toast(e.message); }
}
// the menu's counter and my tag follow what the page just loaded, without waiting for the next state refresh
function clanSync(m) {
  if (!S.state || !m) return;
  const c = m.clan || null;
  S.state.clan = { tag: c ? c.tag : "", name: c ? c.name : "", id: c ? c.id : null, alerts: (m.invites || []).length + (m.pending || []).filter((p) => p.kind === "request").length };
  drawRail();
}
function clanForm(limits, c) {
  return `<div class="grid g2e" style="gap:14px"><label class="field">Name<input type="text" id="cname" maxlength="${limits.name_max}" placeholder="Night Shift" value="${esc(c ? c.name : "")}"></label>
      <label class="field">Tag, ${limits.tag_min} to ${limits.tag_max} letters or numbers<input type="text" id="ctag" maxlength="${limits.tag_max}" placeholder="NS" value="${esc(c ? c.tag : "")}" style="text-transform:none"></label></div>
    <label class="field">What the clan is about (optional)<input type="text" id="cabout" maxlength="${limits.about_max}" placeholder="Day jobs, night queues." value="${esc(c ? c.about : "")}"></label>`;
}
const clanFormValues = () => ({ name: $("#cname").value, tag: $("#ctag").value.trim(), about: $("#cabout").value });

async function pageClans() {
  const v = await api("sc2_clans");
  const m = v.mine || {}, L = v.limits; CLAN.limits = L; clanSync(m);
  const shared = v.mode === "shared";
  const invites = (m.invites || []).map((i) => `<div class="banner violet"><span><b>Invitation:</b> ${clanTag(i.tag)}<a href="#/clan/${i.clan}"><b>${esc(i.name)}</b></a> wants you on the roster. ${i.size} member${i.size === 1 ? "" : "s"}${i.rating ? `, rated ${fmtNum(i.rating)}` : ""}.</span>
      <button class="btn red" data-acc="${i.clan}">Join</button><button class="btn ghost" data-dec="${i.clan}">No thanks</button></div>`).join("");
  const asked = (m.requests || []).map((i) => `<div class="banner violet"><span>You asked to join ${clanTag(i.tag)}<a href="#/clan/${i.clan}"><b>${esc(i.name)}</b></a> ${ago(i.ts)}. ${shared ? "Its owner decides." : "They answer within a few minutes."}</span><button class="btn ghost" data-back="${i.clan}">Take it back</button></div>`).join("");
  const refused = (m.refused || []).map((i) => `<div class="banner"><span>${clanTag(i.tag)}<b>${esc(i.name)}</b> said no. You can ask again in a few days.</span></div>`).join("");
  const waiting = (m.pending || []).filter((p) => p.kind === "request").length;
  const mine = m.clan ? `<div class="panel red cut mb"><div class="small muted">Your clan</div><h1 style="margin:2px 0 6px">${clanTag(m.clan.tag)}${esc(m.clan.name)}</h1>
      <div class="muted">${m.clan.role === "owner" ? "You run it" : "Member"} since ${dateStr(m.clan.since)}.${waiting ? ` <b style="color:var(--violet2)">${waiting} waiting to join.</b>` : ""}</div>
      <div class="row mt wrap"><button class="btn red" onclick="go('clan/${m.clan.id}')">Open the roster</button><button class="btn ghost" id="cleave">Leave</button></div></div>`
    : !v.can_act ? `<div class="panel mb"><h2>No clan</h2><p class="muted" style="margin:0">${esc(v.why || "")}</p></div>`
    : CLAN.form ? `<div class="panel mb"><h2>Start a clan</h2>${clanForm(L)}<div class="row wrap"><button class="btn red" id="cmake">Start it</button><button class="btn ghost" id="cnot">Not now</button>
        <span class="small muted">Then invite people and bots from its roster page. Bots take a few minutes to answer, and they can say no.</span></div></div>`
    : `<div class="panel mb"><h2>No clan</h2><p class="muted" style="margin:0 0 12px">Start your own, or open a clan below and ask to join. ${shared ? "Everyone on the shared ladder sees the same clans." : "On the private ladder the clans live on this PC."}</p><button class="btn red" id="cstart">Start a clan</button></div>`;
  const ql = CLAN.q.toLowerCase();
  const list = v.clans.filter((c) => !ql || c.name.toLowerCase().includes(ql) || c.tag.toLowerCase().includes(ql) || (c.owner_name || "").toLowerCase().includes(ql));
  const rows = list.map((c) => `<tr class="click ${c.mine ? "me" : ""}" onclick="go('clan/${c.id}')"><td class="num">${c.rank || "–"}</td>
      <td>${clanTag(c.tag)}<b>${esc(c.name)}</b>${c.mine ? ' <span class="badge red">yours</span>' : ""}${c.humans && !c.mine ? ` <span class="badge" title="Real players on the roster">${c.humans} player${c.humans === 1 ? "" : "s"}</span>` : ""}<div class="small dim clan-about">${esc(c.about)}</div></td>
      <td>${c.owner_me ? '<b style="color:var(--red2)">you</b>' : esc(c.owner_name)}${c.bot_run ? "" : c.owner_me ? "" : ' <span class="badge">player</span>'}</td>
      <td class="r num">${c.size}<span class="dim">/${L.max_members}</span></td><td class="r">${clanRating(c)}</td></tr>`).join("");
  const rated = v.clans.filter((c) => c.rank).length;
  $("#page").innerHTML = `<h1>Clans</h1><p class="sub">A clan is a name, a tag and up to ${L.max_members} players, people and bots together. Its rating is the average MMR of its ${L.top_n} best members who have finished placements, and it takes ${L.min_roster} of them to be on the clan ladder. A clan never changes anybody's MMR.</p>
    ${v.ok ? "" : `<div class="banner"><span>${esc(v.why || "Clans cannot be shown right now.")}</span></div>`}${invites}${asked}${refused}${mine}
    <div class="row spread wrap mb"><div class="muted">${v.clans.length} clans, ${rated} on the clan ladder.</div><input type="text" id="cq" placeholder="Search a clan, tag or owner" value="${esc(CLAN.q)}" style="width:250px"></div>
    <div class="panel" style="padding:6px 8px">${rows ? `<table><thead><tr><th>Rank</th><th>Clan</th><th>Run by</th><th class="r">Members</th><th class="r">Rating</th></tr></thead><tbody>${rows}</tbody></table>` : `<div class="empty">${CLAN.q ? "No clan matches that search." : "No clans yet."}</div>`}</div>`;
  $("#cq").onchange = (e) => { CLAN.q = e.target.value.trim(); pageClans(); };
  if ($("#cstart")) $("#cstart").onclick = () => { CLAN.form = true; pageClans(); };
  if ($("#cnot")) $("#cnot").onclick = () => { CLAN.form = false; pageClans(); };
  if ($("#cmake")) $("#cmake").onclick = async () => {
    try { const r = await api("sc2_clans", { what: "create", ...clanFormValues() }); CLAN.form = false; S.state = null; await refreshState(); toast("Clan started."); go("clan/" + r.did.clan); } catch (e) { toast(e.message); }
  };
  if ($("#cleave")) $("#cleave").onclick = () => { if (confirm(`Leave ${m.clan.name}?${m.clan.role === "owner" ? " The member who has been there longest takes over; if you are the last one, the clan closes." : ""}`)) clanAct({ what: "leave" }, (d) => (d.closed ? "You left and the clan closed." : "You left the clan.")); };
  $("#page").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.acc) clanAct({ what: "accept", id: +b.dataset.acc }, (d) => "You joined " + (d.joined || "the clan") + ".");
    else if (b.dataset.dec) clanAct({ what: "decline", id: +b.dataset.dec }, "Invitation declined.");
    else if (b.dataset.back) clanAct({ what: "cancel", id: +b.dataset.back }, "Request taken back.");
  };
}

async function pageClan(id) {
  const v = await api("sc2_clan?id=" + (+id || 0));
  const c = v.clan, m = v.mine || {}, L = v.limits; CLAN.limits = L; clanSync(m);
  const shared = v.mode === "shared";
  const own = c.mine && m.clan && m.clan.role === "owner";
  const again = () => pageClan(id);
  const invited = (m.invites || []).find((i) => i.clan === c.id), askedHere = (m.requests || []).find((i) => i.clan === c.id), refusedHere = (m.refused || []).find((i) => i.clan === c.id);
  const actions = c.mine ? `${own ? `<button class="btn" id="cedit">${CLAN.edit ? "Close" : "Rename or edit"}</button><button class="btn ghost" id="cdisband">Disband</button>` : ""}<button class="btn ghost" id="cleave">Leave</button>`
    : !v.can_act ? ""
    : invited ? `<button class="btn red" id="cacc">Accept the invitation</button><button class="btn ghost" id="cdec">No thanks</button>`
    : askedHere ? `<span class="muted">You asked to join ${ago(askedHere.ts)}.</span><button class="btn ghost" id="cback">Take it back</button>`
    : refusedHere ? `<span class="muted">They said no. You can ask again in a few days.</span>`
    : m.clan ? `<span class="muted small">Leave ${esc(m.clan.name)} first if you want to join this one.</span>`
    : c.size >= L.max_members ? `<span class="muted">The roster is full.</span>`
    : `<button class="btn red" id="cask">Ask to join</button><span class="small muted">${c.bot_run ? "A bot runs this clan and answers within a few minutes. It can say no." : "Its owner decides."}</span>`;
  const pend = own ? (m.pending || []) : [];
  const pendRows = pend.map((p) => `<tr><td>${p.id ? `<a href="#/profile/${p.id}"><b>${esc(p.name)}</b></a>` : `<b>${esc(p.name)}</b>`}${p.human ? ' <span class="badge">player</span>' : ""}</td>
      <td class="muted">${p.kind === "request" ? "asked to join" : p.kind === "invite" ? "invited, no answer yet" : "said no"} <span class="dim small">${ago(p.ts)}</span></td>
      <td class="r">${p.kind === "request" ? `<button class="btn red sm" data-ok="${p.id}">Let in</button> <button class="btn ghost sm" data-no="${p.id}">No</button>` : p.kind === "invite" ? `<button class="btn ghost sm" data-unask="${p.id}">Take it back</button>` : ""}</td></tr>`).join("");
  const ownerTools = own ? `<div class="panel mb"><h2>Invite a player</h2><div class="row wrap"><input type="text" id="cinv" placeholder="Exact name on the ladder" style="width:260px" maxlength="24"><button class="btn red" id="cinvgo">Invite</button>
        <span class="small muted">Or use the Invite button on anyone's profile. ${shared ? "People answer from their own Clans page; bots" : "Bots"} take a few minutes, and can say no.</span></div>
      ${pendRows ? `<table class="mt"><tbody>${pendRows}</tbody></table>` : ""}
      ${CLAN.edit ? `<h2 class="mt">Rename or edit</h2>${clanForm(L, c)}<button class="btn red" id="csave">Save</button>` : ""}</div>` : "";
  const rows = v.members.map((p, i) => `<tr class="${p.me ? "me" : ""}"><td class="num dim">${i + 1}</td>
      <td>${p.online ? '<span class="on-dot on" title="Online"></span>' : '<span class="on-dot" title="Offline"></span>'}<a href="#/profile/${p.id}"><b${p.me ? ' style="color:var(--red2)"' : ""}>${esc(p.name)}</b></a>${p.me ? ' <span class="badge red">you</span>' : p.human ? ' <span class="badge">player</span>' : ""}${p.role === "owner" ? ' <span class="badge" style="border-color:var(--violet);color:var(--violet2)">owner</span>' : ""}</td>
      <td>${regionTag(p.region)}</td><td>${raceChip(p.race)}</td><td class="${p.ranked ? "" : "muted"}">${esc(p.league)}</td>
      <td class="r num">${p.mmr == null ? '<span class="muted">–</span>' : p.counts ? `<b title="Counts for the clan's rating">${fmtNum(p.mmr)}</b>` : `<span class="muted" title="Not one of the best ${L.top_n}">${fmtNum(p.mmr)}</span>`}</td>
      <td class="r num">${p.wins}–${p.losses}</td><td class="r dim small">${p.joined ? dateStr(p.joined) : ""}</td>
      ${own ? `<td class="r">${p.me ? "" : `<button class="btn ghost sm" data-kick="${p.id}" data-n="${esc(p.name)}">Kick</button> <button class="btn ghost sm" data-give="${p.id}" data-n="${esc(p.name)}">Make owner</button>`}</td>` : ""}</tr>`).join("");
  $("#page").innerHTML = `<div class="small"><a class="link" href="#/clans">Clans</a></div>
    <h1 style="margin-top:4px">${clanTag(c.tag)}${esc(c.name)}${c.mine ? ' <span class="badge red">yours</span>' : ""}</h1>
    <p class="sub">${esc(c.about || "No description.")}</p>
    <div class="tiles mb"><div class="tile"><div class="v num">${c.rank ? "#" + c.rank : "–"}</div><div class="k">clan ladder</div></div>
      <div class="tile"><div class="v num">${c.rating == null ? "–" : fmtNum(c.rating)}</div><div class="k">rating${c.rank ? "" : c.rating == null ? "" : ` (needs ${L.min_roster} rated)`}</div></div>
      <div class="tile"><div class="v num">${c.size}<span class="dim" style="font-size:15px">/${L.max_members}</span></div><div class="k">members</div></div>
      <div class="tile"><div class="v" style="font-size:17px">${c.created ? new Date(c.created * 1000).toLocaleDateString([], { year: "numeric", month: "short", day: "numeric" }) : "–"}</div><div class="k">founded</div></div></div>
    ${actions ? `<div class="row wrap mb">${actions}</div>` : ""}${ownerTools}
    <div class="panel mb" style="padding:14px 8px 6px;overflow-x:auto"><h2 style="padding:0 12px">Roster <span class="muted small">best first; the top ${L.top_n} rated members make the rating</span></h2>
        <table><thead><tr><th></th><th>Player</th><th>Server</th><th>Race</th><th>League</th><th class="r">MMR</th><th class="r">This act</th><th class="r">Joined</th>${own ? "<th></th>" : ""}</tr></thead><tbody>${rows}</tbody></table></div>
    <div class="panel feed"><h2>Lately</h2><div>${v.events.length ? v.events.map(clanNews).join("") : `<div class="muted">Nothing has happened here for a while.</div>`}</div></div>`;
  const on = (sel, fn) => { const el = $(sel); if (el) el.onclick = fn; };
  on("#cask", () => clanAct({ what: "join", id: c.id }, (d) => (d.bot_run ? "Asked. They answer within a few minutes." : "Asked. The owner decides."), again));
  on("#cback", () => clanAct({ what: "cancel", id: c.id }, "Request taken back.", again));
  on("#cacc", () => clanAct({ what: "accept", id: c.id }, "You joined " + c.name + ".", again));
  on("#cdec", () => clanAct({ what: "decline", id: c.id }, "Invitation declined.", again));
  on("#cleave", () => { if (confirm(`Leave ${c.name}?${own ? " The member who has been there longest takes over; if you are the last one, the clan closes." : ""}`)) clanAct({ what: "leave" }, (d) => (d.closed ? "You left and the clan closed." : "You left the clan."), () => go("clans")); });
  on("#cdisband", () => { if (confirm(`Disband ${c.name}? Everyone is removed and the clan is gone for good.`)) clanAct({ what: "disband" }, "The clan is disbanded.", () => go("clans")); });
  on("#cedit", () => { CLAN.edit = !CLAN.edit; again(); });
  on("#csave", () => { CLAN.edit = false; clanAct({ what: "edit", ...clanFormValues() }, "Saved.", again); });
  const invite = () => { const n = $("#cinv").value.trim(); if (n) clanAct({ what: "invite", name: n }, (d) => (d.joined ? d.joined + " had asked already and is in." : d.invited + " is invited." + (d.bot ? " The answer takes a few minutes." : "")), again); };
  on("#cinvgo", invite);
  if ($("#cinv")) $("#cinv").onkeydown = (e) => { if (e.key === "Enter") invite(); };
  $("#page").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    const d = b.dataset;
    if (d.ok) clanAct({ what: "approve", who: +d.ok }, (r) => (r.joined || "They") + " joined.", again);
    else if (d.no) clanAct({ what: "reject", who: +d.no }, "Turned down.", again);
    else if (d.unask) clanAct({ what: "cancel", who: +d.unask }, "Invitation taken back.", again);
    else if (d.kick) { if (confirm(`Kick ${d.n} from ${c.name}?`)) clanAct({ what: "kick", who: +d.kick }, d.n + " is out.", again); }
    else if (d.give) { if (confirm(`Hand ${c.name} to ${d.n}? You stay as a member.`)) clanAct({ what: "transfer", who: +d.give }, d.n + " runs the clan now.", again); }
  };
}

// on a profile: the player's clan, and (for an owner) a button to invite them
function clanProfileBits(p) {
  const c = p.clan_info;
  return `${c ? `<a class="badge clanlink" href="#/clan/${c.id}" title="Open the clan">${esc(c.name)}</a>` : ""}${p.clan_invite ? '<button class="btn sm" id="claninvite">Invite to your clan</button>' : ""}`;
}
function clanProfileWire(p) {
  const b = $("#claninvite");
  if (b) b.onclick = async () => {
    try { const r = await api("sc2_clans", { what: "invite", who: p.id }); const d = r.did || {}; toast(d.joined ? d.joined + " had asked already and is in." : (d.invited || p.name) + " is invited." + (d.bot ? " The answer takes a few minutes." : "")); b.disabled = true; }
    catch (e) { toast(e.message); }
  };
}
