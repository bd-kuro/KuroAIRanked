export const challenger = Object.freeze({ id: 6666, name: "Lucifer Morningstar" });
export const isChallenger = b => b.id === challenger.id && b.name === challenger.name;
export const chanceKey = id => "ranked_misses:" + id;
export const eligibleSearch = body => body.mode === "ranked" && body.elite_v1 === true;
export const maxMisses = 19;

export function drawChallenger(misses, random = Math.random) {
  return random() < (1 + Math.min(misses, maxMisses)) / 20;
}

// A queue may survive several ticks. Its ready timestamp identifies one search.
// The challenger cannot enter normal pairing even if nobody passes the draw.
export function pairChallenger(queue, ready, misses, rolled, random = Math.random) {
  const index = queue.findIndex(isChallenger);
  if (index < 0 || queue.length < 2) return;
  const [guest] = queue.splice(index, 1);
  const winners = [], entries = [];
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i].id;
    if (rolled[id] === ready[id]) continue;
    rolled[id] = ready[id];
    if (drawChallenger(misses[id] || 0, random)) winners.push(i);
    entries.push(i);
  }
  const winner = winners.length ? winners[Math.floor(random() * winners.length)] : -1;
  for (const i of entries) {
    if (i === winner) continue;
    const id = queue[i].id;
    misses[id] = Math.min(maxMisses, (misses[id] || 0) + 1);
  }
  if (winner < 0) return;
  const [opponent] = queue.splice(winner, 1);
  queue.unshift(guest, opponent);
}
