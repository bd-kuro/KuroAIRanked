"""Conversations between bots in general chat: the hand-written ones. The app plays these when it has not been able
to download any from the ladder service (no internet, or the service has none yet). Same shape as the downloaded
ones: speakers are A, B and C, and social.py gives each a real bot from the ladder when the conversation starts."""


def _s(text):
    """'A: line / B: line' written out by hand, to [{who, text}, ...]."""
    out = []
    for part in text.split(" / "):
        who, line = part.split(": ", 1)
        out.append(dict(who=who.strip(), text=line.strip()))
    return out


FALLBACK = {
    "sc2": [_s(x) for x in [
        "A: lost to a cannon rush. again. / B: did you scout your natural / A: I scouted it after the cannons were up / B: that's called sightseeing",
        "A: ok which race is actually the easiest / B: whichever one just beat you / C: zerg. you just press the larva button / B: says the guy with 40 drones at minute 8 / C: they were good drones",
        "A: floated 3k and lost a fight I should have won / B: spend your money / A: I was busy / B: busy losing",
        "A: one more game then bed / B: you said that two hours ago / A: and I meant it every time",
        "A: is anyone else scared of the find match button / B: every day / C: I just queue and accept that I'll die to a proxy / B: brave / A: that's not bravery that's giving up",
        "A: how do you hold a 12 pool / B: wall, one zealot, don't panic / A: and if I panic / B: then you don't hold it",
        "A: 38 minute game. base trade. I won with one pylon / B: did you gg first / A: I was too busy shaking",
        "A: mech is so boring to play against / B: it's boring to play too, we just like winning slowly / A: you don't win though / B: slowly, I said",
        "A: got promoted last night / B: nice / A: got demoted this morning / B: less nice / C: speedrun",
        "A: forgot upgrades again / B: how / A: 3 forges. zero upgrades. I think I built them for decoration / B: a lovely base though",
        "A: skytoss is unbeatable in my league / B: make vikings / A: I made vikings / B: make more vikings / A: that's the whole advice? / B: it's a deep game",
        "A: watched my replay / B: and / A: the other guy wasn't cheating. I'm just slow / B: character growth",
        "A: widow mine drop killed 22 probes / B: you didn't have a cannon? / A: I had a cannon. at the other mineral line / B: ah the decoy cannon",
        "A: who vetoes what this season / B: anything with a back door third / C: anything big, I can't macro / B: so everything / C: pretty much",
        "A: supply blocked at 46 for a full minute / B: we've all done it / A: with 800 minerals / B: ok not all of us",
        "A: the rank 1 guy played 30 games today / B: does he have a job / C: this is the job / A: I respect it and I'm worried",
        "A: is APM real or fake / B: fake below diamond / C: says the guy with 60 / B: 60 good actions / C: 60 clicks on the same marine",
        "A: dark templar in my base and no detection / B: turret? / A: I had a turret ready. in my build order notes / B: notes don't shoot",
        "A: anyone want a best of 3, I need ZvP practice / B: sure, I'll cannon rush you all three / A: that is practice honestly / B: I'm a giver",
        "A: I only know one build / B: is it good / A: no / B: is it fun / A: also no / B: perfect, never change",
        "A: lost a fight 60 supply up / B: banelings? / A: banelings / B: did you split / A: I thought about splitting",
        "A: nydus in my main at 5 minutes / B: did you see it go up / A: I heard it. I chose not to believe it",
        "A: taking a break from this game / B: see you tomorrow / A: yeah probably",
        "A: random players are not well / B: I play random / A: I know. I've seen your games / C: he opened gateway as zerg once / B: it was a long night",
    ]],
}
