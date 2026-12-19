# KuroAIRanked verification features

Primary surface: the local engine window (`python -m kuroladder --no-window`) serving `app/kuroladder/web/` on `127.0.0.1`. Shipping Windows starts Qt (`KuroLadder.bat` → `pythonw -m kuroladder.qt`); the HTML pages are the spec (`app/kuroladder/qt/QT_GUIDE.md`).

Public live surfaces:

- Marketing site: `https://kuroairanked.pages.dev`
- Shared ladder Worker: `https://kuroairanked.bd-enryu.workers.dev`

Local shared ladder for writes: `node --no-warnings server/test/serve.mjs <port>` with `KL_ONLINE_URL` pointed at that port. Never send verification writes to the live Worker.

| File | User-facing feature |
| --- | --- |
| [play.md](play.md) | Onboard, Find match, placement result |
| [ladder.md](ladder.md) | Ladder standings and name search |
| [clans.md](clans.md) | Clan list and starting a clan |
| [pages.md](pages.md) | Live marketing site ranks and Discord section |
| [worker.md](worker.md) | Live Worker health, ladder, Lucifer Morningstar, clans |

Drive with:

```bash
python3 .cursor/skills/verify-kuroairanked/helpers/verify.py drive play
```
