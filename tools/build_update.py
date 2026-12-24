"""Build the in-app update (update/KuroLadder_update.zip) from a commit and describe it in version.json.

    python tools/build_update.py <git ref> "What is new, in a line or two"

Raise VERSION in app/kuroladder/core.py and commit first. Players are offered the update as soon as version.json and
the zip are on main. The same commit always gives the same zip."""
import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZIP = "update/KuroLadder_update.zip"
FILES = ("app", "README.txt", "KuroLadder.bat", "KuroLadder (show errors).bat")


def git(*a):
    return subprocess.check_output(["git", "-C", REPO, *a])


def main(ref, notes):
    names = [n for n in git("ls-tree", "-r", "-z", "--name-only", ref, *FILES).decode().split("\0")
             if n and "/tests/" not in n and n != "app/kuroladder/qt/QT_GUIDE.md"]
    with zipfile.ZipFile(os.path.join(REPO, ZIP), "w") as z:
        for n in names:
            z.writestr(zipfile.ZipInfo(n), git("show", f"{ref}:{n}"), zipfile.ZIP_DEFLATED)
    with open(os.path.join(REPO, ZIP), "rb") as f:
        data = f.read()
    version = re.search(r'^VERSION = "([^"]+)"', git("show", f"{ref}:app/kuroladder/core.py").decode(), re.M).group(1)
    with open(os.path.join(REPO, "version.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(dict(version=version, notes=notes, file=ZIP, size=len(data), sha256=hashlib.sha256(data).hexdigest()), f, indent=1)
        f.write("\n")
    print(f"{version}: {len(names)} files, {len(data)} bytes")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
