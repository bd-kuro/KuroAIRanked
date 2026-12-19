# Ladder

## Sub-features

- Nav link `#nav a[href="#/ladder"]` opens `#/ladder`.
- Heading `Ladder` and league tabs `#tabs button[data-l]`.
- Region segment `#regs button[data-r]`.
- Search `#q` with placeholder `Search a name or clan`.
- `#findme`, `#prev`, `#next`.
- Engine view `GET /api/ladder?league=&q=&page=&region=`.

## How to get to it (user POV)

Finish onboarding, then press Ladder in the left rail. Filter by league or server, or type a name or clan in the search box. Click a row to open that profile.

## Driving it with Playwright

Onboard first (`drive play` or the onboarding steps in `drive ladder`). Then:

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive ladder
```

The helper clicks `#nav a[href="#/ladder"]`, waits for `#q`, asserts the heading is `Ladder`, fills `#q` with `Verifier`, and fires `change` on `#q` (the page listens to `onchange`). Screenshots: `shots/ladder-page.png`, `shots/ladder-search.png`.

## Gotchas

- A new private ladder starts everyone unranked. After one placement, `GET /api/ladder` can report `size` 0 because ranked rows need five finished placements.
- Search runs on `change`, not on every keystroke. Fill the box, then dispatch `change`.
- Shared-ladder standings refresh every minute. Local private-ladder rows come from the save in `KL_DATA`.
