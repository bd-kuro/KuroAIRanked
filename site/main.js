"use strict";
document.documentElement.classList.add("js");

// menu (small screens): opens under the header, closes on a link, Escape or a press outside it
const btn = document.querySelector(".menu-btn"), menu = document.getElementById("menu");
function setMenu(open) {
  menu.classList.toggle("open", open);
  btn.setAttribute("aria-expanded", String(open));
  btn.querySelector(".label").textContent = open ? "Close" : "Menu";
}
btn.addEventListener("click", () => setMenu(!menu.classList.contains("open")));
menu.addEventListener("click", (e) => { if (e.target.closest("a")) setMenu(false); });
document.addEventListener("click", (e) => { if (!e.target.closest(".top")) setMenu(false); });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && menu.classList.contains("open")) { setMenu(false); btn.focus(); }
});

// mark the section being read
const links = [...document.querySelectorAll(".nav-links a")];
const sections = [...document.querySelectorAll("main > section")];
function mark() {
  const line = innerHeight * 0.35;
  let now = sections.filter((s) => s.getBoundingClientRect().top <= line).pop();
  if (scrollY + innerHeight >= document.documentElement.scrollHeight - 4) now = sections[sections.length - 1];
  for (const a of links) {
    if (now && now.id && a.hash === "#" + now.id) a.setAttribute("aria-current", "true");
    else a.removeAttribute("aria-current");
  }
}
addEventListener("scroll", mark, { passive: true });
addEventListener("resize", mark);
mark();

// ranks. The MMR where tiers 3, 2 and 1 start: app/kuroladder/core.py (qa/t_site.py checks they agree)
const RANKS = {
  bronze: ["Bronze", [1323, 1576, 1828], "Below 2080 MMR"],
  silver: ["Silver", [2080, 2254, 2427], "2080 to 2599 MMR"],
  gold: ["Gold", [2600, 2720, 2840], "2600 to 2959 MMR"],
  platinum: ["Platinum", [2960, 3107, 3254], "2960 to 3399 MMR"],
  diamond: ["Diamond", [3400, 3827, 4254], "3400 to 4679 MMR"],
  masters: ["Masters", [4680, 4933, 5185], "4680 MMR and up"],
  grandmaster: ["Grandmaster", null, "The top 50 players on the ladder, once they've reached Masters"],
};
const el = (tag, text) => Object.assign(document.createElement(tag), { textContent: text });
function showRank(key) {
  const [name, tiers, note] = RANKS[key];
  for (const b of document.querySelectorAll("#filters button")) b.setAttribute("aria-pressed", String(b.dataset.league === key));
  document.getElementById("rank-detail").dataset.league = key;
  document.getElementById("rd-name").textContent = name;
  document.getElementById("rd-note").textContent = note;
  document.getElementById("rank-grid").replaceChildren(...(tiers || [0]).map((from, i) => {
    const li = document.createElement("li");
    const img = Object.assign(new Image(256, 256), { src: `img/ranks/${tiers ? key + "_" + (3 - i) : key}.webp`, alt: "" });
    li.append(img, el("b", tiers ? `${name} ${3 - i}` : name), el("span", !tiers ? "top 50" : key === "bronze" && !i ? "the start" : `from ${from}`));
    return li;
  }));
}
document.getElementById("filters").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (b) showRank(b.dataset.league);
});
showRank("diamond");
