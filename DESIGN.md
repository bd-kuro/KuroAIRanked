# Website design rules

These cover `site/`. The spacing, type steps and breakpoints follow one system, [IBM Carbon](https://www.carbondesignsystem.com/building-blocks/foundations/spacing/overview). The colours, typefaces and slanted main button come from the app (`app/kuroladder/qt/theme.py`) and stay ours. Don't mix in another system's values.

Carbon fits because it has sizes for reading pages as well as app screens, and because it is only numbers here: no framework and no build step.

## Tokens

They live in `:root` at the top of `site/style.css`. Every rule below that block uses a token. The only raw sizes allowed are 1 to 3px lines.

| What | Values |
|---|---|
| Spacing `--sp-02` to `--sp-12` | 4, 8, 12, 16, 24, 32, 40, 48, 64, 80, 96 |
| Text | small 14/20, body 16/24, h3 20/28 |
| h2 | 28 phone, 32 tablet, 36 desktop |
| h1 | 32 phone, 42 tablet, 54 desktop |
| Section padding | 64 phone, 80 tablet, 96 desktop |
| Page | 1200 at most, side margin 16 phone, 32 from tablet up |
| Press height `--tap` | 48 at least for buttons and standalone links (desktop menu links fill the 64 header) |
| Corners | square |

Sizes are px. If a size you need isn't there, use the nearest one.

## Layout

- Tablet starts at 672, desktop at 1056. The menu becomes a button below 1056.
- Blocks start on a 12-column grid with a 32 gutter, so halves, thirds and quarters share the same lines. Carbon uses 16 columns; we use 12 because most of our content comes in threes. For a one-third and two-thirds split use `var(--third)`, not `1fr 2fr`, which misses the lines.
- The tournament steps and the seven league tabs are the two exceptions. They run edge to edge as one strip.
- Space inside a group is 8 to 24. Space between groups is 48 or 64.
- Dela Gothic is for h1, h2, the logo and the main button only. Crimson marks actions and the current item. League colours only mean leagues.

## Before you finish a change

1. Run `python3 qa/t_site.py --shots /tmp/site`. It fails on a value outside the tokens, a block off the grid, a button that's too short, or a page that scrolls sideways.
2. Open the pictures at 390, 768 and 1440 and look at each section: is the main thing the first thing you see, does anything wrap badly, is any gap much bigger than its neighbours? The test can't judge that.
3. Fix it and run it again.

Sources: Carbon's [spacing](https://www.carbondesignsystem.com/building-blocks/foundations/spacing/overview), [2x grid](https://www.carbondesignsystem.com/building-blocks/foundations/2x-grid/overview) and [type scale](https://v10.carbondesignsystem.com/guidelines/typography/overview/) (the type page is from version 10).
