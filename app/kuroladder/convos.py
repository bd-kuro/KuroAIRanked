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
    "dota": [_s(x) for x in [
        "A: my carry bought two battle furies / B: why / A: he said one wasn't farming fast enough / C: honestly can't fault the logic / A: we lost in 31 minutes",
        "A: zero wards all game. zero / B: you're pos 5? / A: I'm pos 1 / B: then buy one, they're free / A: it's the principle",
        "A: which role is the hardest / B: 5, nobody thanks you and you die first / C: mid, everyone blames you / A: offlane. I don't even know what my job is / B: your job is to die slower",
        "A: one more game then bed / B: it's 2 am / A: so two more",
        "A: mid typed gg end at minute 6 / B: was it over / A: we won in 48 minutes / B: did he say sorry / A: he said ez",
        "A: nobody ever uses the smoke / B: I bought one once / A: and / B: it's still in my backpack. different game, same smoke",
        "A: lost a 70 minute game to one buyback / B: yours or theirs / A: mine. I didn't have it / B: classic / A: I had a rapier though",
        "A: roshan at 20, whole team dead after / B: who called it / A: nobody. we just sort of all walked in",
        "A: courier died three times / B: who was flying it into their jungle / A: I'm not saying / B: so you",
        "A: muted everyone at minute zero, won four in a row / B: maybe your team was good / A: I'll never know and that's the point",
        "A: bought bkb at minute 40 / B: too late / A: I know it was too late, I was there when I died five times",
        "A: we were ahead with megas and lost / B: how / C: I was in that game. he dove the fountain / A: for content / C: nobody was recording",
        "A: jungle hero farmed 30 minutes while we lost 4v5 / B: was he rich at least / A: richest guy in a lost game / B: congrats to him",
        "A: calibration went badly / B: how badly / A: I'm not putting the medal on my profile badly",
        "A: got the same guy three queues in a row / B: good guy? / A: he picks techies every game / B: so no / A: he's very polite about it",
        "A: stacked camps for 15 minutes and my carry never took them / B: the enemy did though / A: yeah they said thanks in all chat",
        "A: no tp scroll again? / B: I had boots to buy / A: the tower had 10 seconds to live / B: and it lived them fully",
        "A: five cores no support and we won / B: how / A: nobody knows. we don't talk about it / C: I warded. I was the sixth core, spiritually",
        "A: who's the rank 1 guy and does he sleep / B: I queued into him once / A: and / B: it was fast",
        "A: rampage stolen at four kills / B: by who / A: my own support. with a ward. I don't know how either",
        "A: high ground is impossible in this bracket / B: just take rosh and go / A: we took rosh. then we fought over the aegis / B: with each other? / A: with each other",
        "A: is it ok to buy midas on a support / B: no / C: yes / B: still no / A: I already bought it",
        "A: taking a break from dota / B: see you in an hour / A: yeah",
        "A: someone paused for 5 minutes / B: and someone unpaused after 5 seconds? / A: every time. same guy energy / B: there's one in every game / C: it's me. I'm the unpause guy",
    ]],
}
