"""Stamp the site with a version so browsers never mix old and new files.

GitHub Pages lets browsers keep each file for 10 minutes. Without a version, a visitor
who came before an update can get the new index.html with the old app.js or catalog.json.
This computes one short hash of everything the page loads and writes it into index.html:
  - as ?v=<hash> on style.css and app.js
  - as <meta name="version">, which app.js appends to every data file it fetches

Run it last, after any change under site/ (build.py runs it for you):
    uv run python pipeline/stamp.py
The tests fail if the stamp is out of date.
"""
from __future__ import annotations

import hashlib
import re

from common import SITE

ASSETS = ["app.js", "style.css"]


def site_version() -> str:
    h = hashlib.sha256()
    files = [SITE / a for a in ASSETS] + sorted((SITE / "data").rglob("*.json"))
    for f in files:
        h.update(f.relative_to(SITE).as_posix().encode())
        h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:10]


def stamp() -> str:
    v = site_version()
    index = SITE / "index.html"
    html = index.read_text(encoding="utf-8")
    for a in ASSETS:
        html, n = re.subn(rf'"{re.escape(a)}(\?v=[0-9a-f]+)?"', f'"{a}?v={v}"', html)
        assert n == 1, f"{a} is not linked exactly once in index.html"
    html, n = re.subn(r'<meta name="version" content="[0-9a-f]*">', f'<meta name="version" content="{v}">', html)
    assert n == 1, 'index.html needs <meta name="version" content="">'
    index.write_bytes(html.encode("utf-8"))
    return v


if __name__ == "__main__":
    print("site version", stamp())
