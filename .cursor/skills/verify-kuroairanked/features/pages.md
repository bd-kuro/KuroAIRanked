# Marketing site

## Sub-features

- Live document title `KuroAIRanked — StarCraft II AI Ranked Ladder`.
- Skip link `a.skip` to `#main`.
- Brand link `a.brand[aria-label="KuroAIRanked home"]`.
- Section nav `nav.nav-links[aria-label="Sections"]` with `#opponents`, `#ranks`, `#tournaments`, `#app`, `#discord`, `#faq`. Up to 1000 px wide it sits behind `.menu-btn`.
- Rank filters `#filters[aria-label="Filter emblems by league"]` and chips `button[data-league]`.
- Detail pane `#rank-detail`, `#rd-name`, `#rd-note`, and the emblems in `#rank-grid`.
- Download band `#download`.

## How to get to it (user POV)

Open `https://kuroairanked.pages.dev`. Use the menu to jump between sections, and the rank picker to see each league's emblems and MMR lines.

## Driving it with Playwright

Read-only. No local launch is required, but the helper still writes into the current evidence directory, so run `launch` first if you want artifacts kept with the rest of the run.

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive pages
```

The helper opens the live URL, waits for `#ranks`, clicks `#filters button[data-league="grandmaster"]`, asserts `aria-pressed="true"`, then clicks `nav.nav-links a[href="#discord"]` and asserts the Discord heading. Screenshots: `shots/pages-home.png`, `shots/pages-grandmaster.png`.

## Gotchas

- The source is `site/`. Until it is deployed, the live site is the older page, which has different sections.
- `python3 qa/t_site.py` tests the local copy, including its numbers against `core.py` and `kurobot.py`.
- Rank chips are filled by page script into `#rank-grid`. Wait for `#ranks` before clicking a filter.
