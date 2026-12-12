"""Rebuilds the PROJECTS block of README.md from config.json.

Each project is a pink card image (assets/project-N.svg, drawn by build_assets.py).
Projects that have a repo link to it. Nothing here needs the network.
"""
import json
import os
import re
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README = os.path.join(ROOT, "README.md")
with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
    CFG = json.load(f)
USER = os.environ.get("GH_USER") or CFG["user"]


def build_projects():
    lines = ['<div align="center">']
    for i, p in enumerate(CFG["projects"], start=1):
        alt = escape(f'{p["name"]}. {p["blurb"]}', quote=True)
        img = f'<img src="assets/project-{i}.svg" width="49%" alt="{alt}">'
        if p.get("repo"):
            img = f'<a href="https://github.com/{USER}/{p["repo"]}">{img}</a>'
        lines.append("  " + img)
    lines.append("</div>")
    return "\n".join(lines)


def main():
    with open(README, encoding="utf-8") as f:
        text = f.read()
    pattern = re.compile(r"<!--PROJECTS_START-->.*?<!--PROJECTS_END-->", re.DOTALL)
    if not pattern.search(text):
        print("::warning::PROJECTS markers not found in README.md")
        return
    new = pattern.sub(lambda _: f"<!--PROJECTS_START-->\n{build_projects()}\n<!--PROJECTS_END-->", text)
    if new != text:
        with open(README, "w", encoding="utf-8") as f:
            f.write(new)
        print("README.md updated.")
    else:
        print("README.md already up to date.")


if __name__ == "__main__":
    main()
