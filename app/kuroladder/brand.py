"""The app's name, in one place. Everything a person sees takes the name from here.

The old name (KuroLadder) is still used where changing it would cut off existing copies: the save folder is
moved once by core.data_dir(), and the update and service addresses change only when the GitHub repo and the
Cloudflare service are renamed (see RENAME.md in the repo root)."""

NAME = "Kuro's AI Ranked System"        # window titles, installer, shortcuts, Discord, messages
SHORT = "Kuro AI Ranked"                # where space is tight (tray tooltips, the taskbar group)
LOGO = ("KURO'S", "AI RANKED", "SYSTEM")   # the three lines of the logo in the sidebar
APP_ID = "Kuro.AIRanked"                # Windows taskbar identity (AppUserModelID)
SLUG = "KuroAIRanked"                   # folder and file names (no spaces or apostrophes)
OLD_SLUG = "KuroLadder"                 # what the save folder and installs were called before
