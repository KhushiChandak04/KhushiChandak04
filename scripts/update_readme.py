"""Fills the marked blocks in README.md from config.json and the GitHub API.

Blocks: WINS, PROJECTS, RECENT. If the API is unreachable, the blocks are built
from config.json alone, so the README never ends up empty.
Set OFFLINE=1 to skip every network call.
"""
import json
import os
import re
import urllib.request
from datetime import datetime
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README = os.path.join(ROOT, "README.md")
with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
    CFG = json.load(f)

USER = os.environ.get("GH_USER") or CFG["user"]
TOKEN = os.environ.get("GH_TOKEN", "")
OFFLINE = os.environ.get("OFFLINE") == "1"


def api(path):
    req = urllib.request.Request(f"https://api.github.com{path}", headers={"Accept": "application/vnd.github+json"})
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def pretty_date(iso):
    return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%d %b %Y")


def repo_meta(name):
    if OFFLINE or not name:
        return None
    try:
        return api(f"/repos/{USER}/{name}")
    except Exception as exc:  # noqa: BLE001
        print(f"::warning::could not read repo {name}: {exc}")
        return None


def build_wins():
    rows = ["| Result | Event | What |", "|---|---|---|"]
    for w in CFG["wins"]:
        rows.append(f"| **{w['result']}** | {w['event']} | {w.get('detail') or ' '} |")
    return "\n".join(rows)


def project_cell(p):
    meta = repo_meta(p.get("repo"))
    name = escape(p["name"])
    if p.get("repo"):
        name = f'<a href="https://github.com/{USER}/{p["repo"]}">{name}</a>'
    award = f'<sub><b>{escape(p["award"])}</b></sub><br/>' if p.get("award") else ""
    stack = " ".join(f"<code>{escape(s)}</code>" for s in p["stack"])
    live = ""
    if meta:
        bits = [f"\u2605 {meta.get('stargazers_count', 0)}"]
        if meta.get("language"):
            bits.append(escape(meta["language"]))
        if meta.get("pushed_at"):
            bits.append("updated " + pretty_date(meta["pushed_at"]))
        live = "<br/><sub>" + " &nbsp;|&nbsp; ".join(bits) + "</sub>"
    return (
        f'<td width="50%" valign="top"><h3>{name}</h3>{award}{escape(p["blurb"])}<br/><br/>{stack}{live}</td>'
    )


def build_projects():
    cells = [project_cell(p) for p in CFG["projects"]]
    if len(cells) % 2:
        cells.append('<td width="50%"></td>')
    rows = "\n".join(f"<tr>\n{cells[i]}\n{cells[i + 1]}\n</tr>" for i in range(0, len(cells), 2))
    return f"<table>\n{rows}\n</table>"


def build_recent():
    if OFFLINE:
        return "_This table refreshes itself every few hours._"
    try:
        repos = api(f"/users/{USER}/repos?sort=pushed&per_page=30&type=owner")
    except Exception as exc:  # noqa: BLE001
        print(f"::warning::recent repos unavailable: {exc}")
        return None
    picked = [r for r in repos if not r["fork"] and not r["archived"] and r["name"].lower() != USER.lower()][:5]
    if not picked:
        return None
    rows = ["| Repo | What it is | Language | Last push |", "|---|---|---|---|"]
    for r in picked:
        desc = (r["description"] or " ").replace("|", "/")
        rows.append(f"| [{r['name']}]({r['html_url']}) | {desc} | {r['language'] or '-'} | {pretty_date(r['pushed_at'])} |")
    return "\n".join(rows)


def replace_block(text, name, content):
    if content is None:
        return text  # keep whatever is already there
    start, end = f"<!--{name}_START-->", f"<!--{name}_END-->"
    pattern = re.compile(re.escape(start) + r".*?" + re.escape(end), re.DOTALL)
    if not pattern.search(text):
        print(f"::warning::markers for {name} not found in README.md")
        return text
    return pattern.sub(lambda _: f"{start}\n{content}\n{end}", text)


def main():
    with open(README, encoding="utf-8") as f:
        text = f.read()
    new = text
    for name, builder in (("WINS", build_wins), ("PROJECTS", build_projects), ("RECENT", build_recent)):
        try:
            new = replace_block(new, name, builder())
        except Exception as exc:  # noqa: BLE001
            print(f"::warning::{name} block skipped: {exc}")
    if new != text:
        with open(README, "w", encoding="utf-8") as f:
            f.write(new)
        print("README.md updated.")
    else:
        print("README.md already up to date.")


if __name__ == "__main__":
    main()
