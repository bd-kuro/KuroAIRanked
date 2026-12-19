# Marketing site

## Sub-features

- Live document title `KuroAIRanked — StarCraft II AI Ranked Ladder`.
- Skip link `a.skip` to `#main`.
- Brand link `a.brand[aria-label="KuroAIRanked home"]`.
- Section nav `nav.nav-links[aria-label="Sections"]` with `#ranks`, `#opponents`, `#discord`, `#deploy`.
- Rank filters `#filters[aria-label="Filter emblems by league"]` and chips `button[data-league]`.
- Detail pane `#rank-detail`, `#rd-name`, `#rd-prev` (`aria-label="Previous emblem"`), `#rd-next` (`aria-label="Next emblem"`).
- Discord command table `[aria-label="Discord slash commands"]`.

## How to get to it (user POV)

Open `https://kuroairanked.pages.dev`. Use Ranks to inspect emblems, AI Opponents for the ladder pitch, Discord Bot for slash commands, and Deploy for the live Worker and GitHub links.

## Driving it with Playwright

Read-only. No local launch is required, but the helper still writes into the current evidence directory, so run `launch` first if you want artifacts kept with the rest of the run.

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive pages
```

The helper opens the live URL, waits for `#ranks`, clicks `#filters button[data-league="grandmaster"]`, asserts `aria-pressed="true"`, then clicks `nav.nav-links a[href="#discord"]` and asserts the Discord heading. Screenshots: `shots/pages-home.png`, `shots/pages-grandmaster.png`.

## Gotchas

- Pages source is not in `bd-kuro/KuroAIRanked`. Selectors come from the live HTML.
- The Open Ladder / Launch Live Ladder buttons go to `https://kuroairanked.bd-enryu.workers.dev`, which returns JSON (`{"name":"Kuro's AI Ranked System shared ladder","version":1}`), not the HTML app.
- Marketing copy currently says Version 2.0.2.4. This checkout's engine `GET /api/ping` reports the version in the local tree.
- Rank chips are filled by page script into `#rank-grid`. Wait for `#ranks` before clicking a filter.
