"""Draws every card the profile README shows. Standard library only.

Rules that keep the README from breaking:
  * Each step runs on its own. One failure never stops the others.
  * Cards live in assets/ inside the repo and are only replaced when a step succeeds.
  * Numbers fall back to the last good assets/data.json, then to config.json.
  * GitHub data has two routes (GraphQL, then REST plus the public contribution page).
  * A final check confirms every required card exists and is valid SVG.
"""
import base64
import json
import math
import os
import re
import sys
import textwrap
import traceback
import urllib.parse
import urllib.request
import xml.dom.minidom
from datetime import datetime, timezone, date as _date
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as _f:
    CFG = json.load(_f)

USER = os.environ.get("GH_USER") or CFG["user"]
GH_TOKEN = os.environ.get("GH_TOKEN", "")
SP_ID = os.environ.get("SPOTIFY_CLIENT_ID", "")
SP_SECRET = os.environ.get("SPOTIFY_CLIENT_SECRET", "")
SP_REFRESH = os.environ.get("SPOTIFY_REFRESH_TOKEN", "")
OUT = os.environ.get("DIST_DIR", os.path.join(ROOT, "assets"))

PINK, HOT, SOFT, BLUSH, DEEP, MID = "E0218A", "FF69B4", "FFC1E3", "FFF0F8", "8A1F5C", "B24C85"
FONT = "'Trebuchet MS','Segoe UI',Helvetica,Arial,sans-serif"
SHADES = ["E0218A", "FF4FA3", "C2185B", "FF69B4", "FF9ACF", "FFB6DD"]
BANNERS = {"toolbox": "Technical Skills", "trophies": "Additional GitHub Metrics", "activity": "GitHub Activity",
           "wins": "Awards & Recognition", "projects": "Selected Projects", "recent": "Other Recent Repositories"}
REQUIRED = (["header.svg", "footer.svg", "about.svg", "box.svg", "toolbox.svg", "trophies.svg", "activity.svg", "graph.svg",
             "langs.svg", "wins.svg", "recent.svg", "spotify.svg"]
            + [f"h-{k}.svg" for k in BANNERS]
            + [f"tile-{l['key']}.svg" for l in CFG["links"]]
            + [f"project-{i + 1}.svg" for i in range(len(CFG["projects"]))])


# ------------------------------------------------------------------ helpers
def esc(s):
    return escape(str(s), quote=True)


def trunc(s, n):
    s = str(s)
    return s if len(s) <= n else s[: n - 1].rstrip() + "\u2026"


def write(name, content):
    os.makedirs(OUT, exist_ok=True)
    xml.dom.minidom.parseString(content.encode("utf-8"))  # never save anything that is not valid SVG
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        f.write(content)


def svg(w, h, body, defs=""):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="{FONT}">\n'
        f"<defs>{defs}</defs>\n{body}\n</svg>\n"
    )


def safe(label, fn, *args):
    try:
        return fn(*args)
    except Exception as exc:  # noqa: BLE001
        print(f"::warning::{label} failed: {exc}")
        traceback.print_exc()
        return None


def request_json(req, timeout=30):
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        return r.status, (json.loads(raw) if raw else None)


def rest(path):
    req = urllib.request.Request(
        "https://api.github.com" + path,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "profile-readme-builder"},
    )
    if GH_TOKEN:
        req.add_header("Authorization", f"Bearer {GH_TOKEN}")
    return request_json(req)[1]


def card(w, h, title, inner, defs=""):
    body = (
        f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="16" fill="#{BLUSH}" stroke="#{SOFT}" stroke-width="2"/>\n'
        + (f'<text x="24" y="38" font-size="18" font-weight="700" fill="#{PINK}">{esc(title)}</text>\n' if title else "")
        + inner
    )
    return svg(w, h, body, defs)


def plain_card(w, h, inner, defs=""):
    return card(w, h, "", inner, defs)


def pill(x, y, label, color, w=None, h=28, size=13):
    w = w or int(len(label) * (size * 0.65) + 30)
    return w, (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" fill="#{color}"/>'
        f'<text x="{x + w / 2}" y="{y + h / 2 + size * 0.36:.1f}" text-anchor="middle" font-size="{size}" '
        f'font-weight="600" fill="#fff">{esc(label)}</text>'
    )


def pretty(iso):
    return datetime.strptime(iso[:10], "%Y-%m-%d").strftime("%d %b %Y")


# ------------------------------------------------------------------ data: GitHub
def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def gql(query, variables=None):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables or {}}).encode(),
        headers={"Authorization": f"Bearer {GH_TOKEN}", "Content-Type": "application/json", "User-Agent": "profile-readme-builder"},
    )
    _, payload = request_json(req)
    if not payload or not payload.get("data"):
        raise RuntimeError(f"GraphQL returned no data: {payload}")
    return payload["data"]


Q_MAIN = """
query($login:String!){
  user(login:$login){
    followers{totalCount}
    pullRequests{totalCount}
    contributionsCollection{contributionYears contributionCalendar{totalContributions weeks{contributionDays{contributionCount date weekday}}}}
    publicRepositories:repositories(ownerAffiliations:OWNER,privacy:PUBLIC,first:1){totalCount}
    repositories(ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC,first:100){
      totalCount
      nodes{stargazerCount forkCount languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}
    }
  }
}"""


def fetch_github_graphql():
    u = gql(Q_MAIN, {"login": USER})["user"]
    repos = u["repositories"]["nodes"]
    langs = {}
    for r in repos:
        for e in r["languages"]["edges"]:
            langs[e["node"]["name"]] = langs.get(e["node"]["name"], 0) + e["size"]
    top = sorted(langs.items(), key=lambda kv: kv[1], reverse=True)
    out = {
        "followers": u["followers"]["totalCount"],
        "prs": u["pullRequests"]["totalCount"],
        "contributions_year": u["contributionsCollection"]["contributionCalendar"]["totalContributions"],
        "repos": u["publicRepositories"]["totalCount"],
        "stars": sum(r["stargazerCount"] for r in repos),
        "forks": sum(r["forkCount"] for r in repos),
        "languages": [list(kv) for kv in top[:8]],
        "lang_count": len(langs),
        "calendar": [
            [day["date"], day["contributionCount"], day["weekday"]]
            for week in u["contributionsCollection"]["contributionCalendar"]["weeks"]
            for day in week["contributionDays"]
        ],
    }
    years = sorted(u["contributionsCollection"].get("contributionYears") or [])[-8:]
    if years:
        parts = []
        for y in years:
            start = f"{y}-01-01T00:00:00Z"
            arg = f'from:"{start}"' if y == years[-1] else f'from:"{start}", to:"{y}-12-31T23:59:59Z"'
            parts.append(f"y{y}: contributionsCollection({arg}){{totalCommitContributions}}")
        res = safe("commit totals", lambda: gql("query($login:String!){user(login:$login){" + " ".join(parts) + "}}", {"login": USER})["user"])
        if res:
            out["commits"] = sum(v["totalCommitContributions"] for v in res.values())
    return out


def fetch_calendar_html():
    """Public contribution page, no login needed. Used when GraphQL is unavailable."""
    req = urllib.request.Request(f"https://github.com/users/{USER}/contributions", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        page = r.read().decode("utf-8", "replace")
    tips = dict(re.findall(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>\s*(No|\d+)\s+contribution', page))
    days = []
    for tag in re.findall(r"<td[^>]*data-date=\"[^\"]+\"[^>]*>", page):
        d = re.search(r'data-date="([^"]+)"', tag).group(1)
        ident = (re.search(r'\bid="([^"]+)"', tag) or [None, ""])[1]
        level = int((re.search(r'data-level="(\d)"', tag) or [None, "0"])[1])
        raw = tips.get(ident)
        count = (0 if raw == "No" else int(raw)) if raw is not None else level
        weekday = (_date.fromisoformat(d).weekday() + 1) % 7
        days.append([d, count, weekday])
    days.sort()
    if not days:
        raise RuntimeError("no contribution days found on the public page")
    return days[-371:]


def fetch_github_rest():
    u = rest(f"/users/{USER}")
    repos = rest(f"/users/{USER}/repos?per_page=100&type=owner")
    own = [r for r in repos if not r["fork"]]
    langs = {}
    for r in own[:40]:
        try:
            for k, v in rest(f"/repos/{USER}/{r['name']}/languages").items():
                langs[k] = langs.get(k, 0) + v
        except Exception:  # noqa: BLE001
            pass
    top = sorted(langs.items(), key=lambda kv: kv[1], reverse=True)
    out = {
        "followers": u["followers"], "repos": u["public_repos"],
        "stars": sum(r["stargazers_count"] for r in own),
        "forks": sum(r["forks_count"] for r in own),
        "languages": [list(kv) for kv in top[:8]], "lang_count": len(langs),
    }
    prs = safe("pull request count", lambda: rest(f"/search/issues?q=author:{USER}+type:pr&per_page=1")["total_count"])
    if prs is not None:
        out["prs"] = prs
    commits = safe("commit count", lambda: rest(f"/search/commits?q=author:{USER}&per_page=1")["total_count"])
    if commits is not None:
        out["commits"] = commits
    cal = safe("public contribution page", fetch_calendar_html)
    if cal:
        out["calendar"] = cal
        out["contributions_year"] = sum(c for _, c, _ in cal[-365:])
    return out


def fetch_github():
    try:
        return fetch_github_graphql()
    except Exception as exc:  # noqa: BLE001
        print(f"::warning::GraphQL route failed ({exc}). Trying the REST route.")
        return fetch_github_rest()


def fetch_recent():
    repos = rest(f"/users/{USER}/repos?sort=pushed&per_page=30&type=owner")
    selected = {p["repo"].casefold() for p in CFG["projects"] if p.get("repo")}
    picked = [
        r for r in repos
        if not r["fork"] and not r["archived"] and r["name"].lower() != USER.lower()
        and r["name"].casefold() not in selected
    ][:5]
    return {"recent": [{"name": r["name"], "desc": r["description"] or "", "lang": r["language"] or "", "pushed": r["pushed_at"][:10]} for r in picked]}


def fetch_projects_meta():
    out = {}
    for p in CFG["projects"]:
        if not p.get("repo"):
            continue
        try:
            m = rest(f"/repos/{USER}/{p['repo']}")
            out[p["repo"]] = {
                "stars": m["stargazers_count"],
                "forks": m["forks_count"],
                "lang": m.get("language") or "",
                "pushed": m["pushed_at"][:10],
            }
        except Exception as exc:  # noqa: BLE001
            print(f"::warning::repo {p['repo']} not readable: {exc}")
    return {"project_meta": out}


# ------------------------------------------------------------------ data: LeetCode
def leetcode_profile(name):
    body = json.dumps({
        "query": "query($u:String!){matchedUser(username:$u){submitStatsGlobal{acSubmissionNum{difficulty count}}}}",
        "variables": {"u": name},
    }).encode()
    req = urllib.request.Request(
        "https://leetcode.com/graphql", data=body,
        headers={"Content-Type": "application/json", "Referer": f"https://leetcode.com/u/{name}/", "Origin": "https://leetcode.com",
                 "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"},
    )
    _, payload = request_json(req)
    for item in payload["data"]["matchedUser"]["submitStatsGlobal"]["acSubmissionNum"]:
        if item["difficulty"] == "All":
            return int(item["count"])
    raise RuntimeError("no 'All' total in the LeetCode response")


def leetcode_repo_count(repo):
    tree = rest(f"/repos/{USER}/{repo}/git/trees/HEAD?recursive=1")["tree"]
    exts = (".py", ".cpp", ".c", ".java", ".js", ".ts", ".go", ".rs", ".kt", ".cs", ".swift", ".rb", ".sql")
    stems = set()
    for node in tree:
        path = node["path"].lower()
        if node["type"] == "blob" and path.endswith(exts) and "node_modules" not in path:
            stem = re.sub(r"[^a-z0-9]", "", os.path.splitext(os.path.basename(path))[0])
            if stem:
                stems.add(stem)
    return len(stems)


def fetch_leetcode():
    name, repo = CFG.get("leetcode"), CFG.get("leetcode_repo")
    if name:
        try:
            return {"leetcode": leetcode_profile(name)}
        except Exception as exc:  # noqa: BLE001
            print(f"::warning::LeetCode profile unreachable ({exc})")
    if repo:
        return {"leetcode": leetcode_repo_count(repo)}
    return {}


# ------------------------------------------------------------------ header, footer, banners, tiles, about
def wave(y, amp, dur, opacity, reverse=False, bottom=260):
    d = f"M-300 {y} q75 -{amp} 150 0" + " t150 0" * 9 + f" V{bottom} H-300 Z"
    frm, to = ("300", "0") if reverse else ("0", "300")
    return (
        f'<path d="{d}" fill="#fff" fill-opacity="{opacity}"><animateTransform attributeName="transform" '
        f'type="translate" from="{frm} 0" to="{to} 0" dur="{dur}s" repeatCount="indefinite"/></path>'
    )


def build_header():
    lines = ["AI systems, built to ship.", "Full stack, pink by default.", "Web3, ML and everything between."]
    texts = "".join(
        f'<text x="450" y="160" text-anchor="middle" font-size="24" fill="#fff" opacity="0">{esc(line)}'
        f'<animate attributeName="opacity" values="0;1;1;0;0" keyTimes="0;0.05;0.3;0.35;1" dur="9s" '
        f'begin="{i * 3}s" repeatCount="indefinite"/></text>\n'
        for i, line in enumerate(lines)
    )
    body = (
        '<rect width="900" height="260" fill="url(#g)"/>\n' + wave(205, 40, 9, 0.22) + wave(225, 30, 6, 0.30, True)
        + f'\n<text x="450" y="105" text-anchor="middle" font-size="58" font-weight="700" fill="#fff" letter-spacing="1">{esc(CFG["name"])}</text>\n' + texts
    )
    defs = f'<linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FF9ACF"/><stop offset="1" stop-color="#{PINK}"/></linearGradient>'
    write("header.svg", svg(900, 260, body, defs))


def build_footer():
    body = '<rect width="900" height="90" fill="url(#g)"/>\n' + wave(40, 22, 8, 0.25, bottom=90) + wave(58, 18, 5, 0.30, True, bottom=90)
    defs = f'<linearGradient id="g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#FF9ACF"/><stop offset="1" stop-color="#{PINK}"/></linearGradient>'
    write("footer.svg", svg(900, 90, body, defs))


def build_banners():
    for key, title in BANNERS.items():
        body = (
            '<rect width="900" height="58" rx="29" fill="url(#b)"/>'
            '<rect x="4" y="4" width="892" height="50" rx="25" fill="none" stroke="#fff" stroke-opacity=".5" stroke-dasharray="2 7"/>'
            f'<text x="38" y="38" font-size="24" font-weight="700" fill="#fff" letter-spacing="1">{esc(title)}</text>'
            '<circle cx="852" cy="29" r="5" fill="#fff" opacity=".9"/><circle cx="834" cy="29" r="3.5" fill="#fff" opacity=".65"/>'
            '<circle cx="819" cy="29" r="2.5" fill="#fff" opacity=".4"/>'
        )
        defs = f'<linearGradient id="b" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#{PINK}"/><stop offset="1" stop-color="#FF9ACF"/></linearGradient>'
        write(f"h-{key}.svg", svg(900, 58, body, defs))


def build_tiles():
    for i, link in enumerate(CFG["links"]):
        x1, x2 = ("0", "1") if i % 2 == 0 else ("1", "0")
        body = (
            '<rect width="220" height="86" rx="43" fill="url(#t)"/>'
            '<rect x="3" y="3" width="214" height="80" rx="40" fill="none" stroke="#fff" stroke-opacity=".5" stroke-dasharray="2 6"/>'
            f'<text x="110" y="40" text-anchor="middle" font-size="19" font-weight="700" fill="#fff">{esc(link["label"])}</text>'
            f'<text x="110" y="62" text-anchor="middle" font-size="11" fill="#fff" opacity=".92">{esc(trunc(link["sub"], 30))}</text>'
        )
        defs = f'<linearGradient id="t" x1="{x1}" y1="0" x2="{x2}" y2="1"><stop offset="0" stop-color="#FF69B4"/><stop offset="1" stop-color="#{PINK}"/></linearGradient>'
        write(f"tile-{link['key']}.svg", svg(220, 86, body, defs))


def build_about():
    a = CFG["about"]
    inner = (
        '<style>@keyframes quote-rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:translateY(0)}}'
        '.quote-line{animation:quote-rise .9s cubic-bezier(.2,.8,.2,1) both}'
        '@media(prefers-reduced-motion:reduce){.quote-line{animation:none}}</style>'
        f'<text class="quote-line" x="450" y="58" text-anchor="middle" font-size="19" font-style="italic" font-weight="700" fill="#{PINK}">&quot;{esc(a["tagline"])}&quot;</text>'
    )
    write("about.svg", plain_card(900, 100, inner))


# ------------------------------------------------------------------ collector's box
def build_box(d):
    names = [n for n, _ in d["languages"][:6]] or ["Python", "TypeScript"]
    pills, x, y = "", 354, 76
    for i, n in enumerate(names):
        w = int(len(n) * 8.4 + 30)
        if x + w > 860:
            x, y = 354, y + 36
        _, p = pill(x, y, n, SHADES[i % 4], w)
        pills += p
        x += w + 8
    commits = (d["commits"], "commits") if d.get("commits") else (
        d["contributions_year"], "contributions, past year"
    )
    stats = [
        commits,
        (d["repos"], "public repos"),
        (d["stars"], "stars earned"),
    ]
    if d.get("forks") is not None:
        stats.append((d["forks"], "forks received"))
    stats.extend([(d["prs"], "pull requests"), (d["followers"], "followers"), (d["leetcode"], "LeetCode solved")])
    stat_step, sx = 124.5, ""
    for i, (value, label) in enumerate(stats):
        row, col = divmod(i, 4)
        row_count = min(4, len(stats) - row * 4)
        center = 354 + (498 - row_count * stat_step) / 2 + (col + 0.5) * stat_step
        value_y, label_y = (207, 225) if row == 0 else (255, 273)
        sx += (
            f'<text x="{center:.1f}" y="{value_y}" text-anchor="middle" font-size="26" font-weight="700" fill="#{PINK}">{int(value):,}</text>'
            f'<text x="{center:.1f}" y="{label_y}" text-anchor="middle" font-size="10" fill="#{MID}">{esc(label)}</text>'
        )
    pts = " ".join(
        f"{(50 if i % 2 == 0 else 42) * math.cos(math.pi * i / 8):.1f},{(50 if i % 2 == 0 else 42) * math.sin(math.pi * i / 8):.1f}"
        for i in range(16)
    )
    body = f"""<style>
@keyframes star-clockwise {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
.badge-star {{ transform-box: fill-box; transform-origin: center; animation: star-clockwise 9s linear infinite; }}
@media (prefers-reduced-motion: reduce) {{ .badge-star {{ animation: none; }} }}
</style>
<rect width="900" height="330" rx="24" fill="url(#bg)"/>
<rect x="10" y="10" width="880" height="310" rx="18" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="2" stroke-dasharray="3 7"/>
<text x="44" y="104" font-family="'Segoe Script','Brush Script MT','URW Chancery L',cursive" font-size="62" font-weight="700" fill="#fff">Khushi</text>
<text x="46" y="148" font-size="30" fill="#fff" letter-spacing="9">CHANDAK</text>
<text x="46" y="176" font-size="15" fill="#fff" opacity=".92">Computer Engineering Student | AI/ML</text>
<text x="46" y="276" font-size="12" fill="#fff" opacity=".9">Full-stack | Web3</text>
<text x="46" y="300" font-size="12" fill="#fff" opacity=".9">Open to software engineering roles</text>
<g transform="translate(262 238)"><polygon class="badge-star" points="{pts}" fill="#fff" stroke="#{SOFT}" stroke-width="2"/>
<text y="-7" text-anchor="middle" font-size="9" font-weight="700" fill="#{PINK}">OPEN TO</text>
<text y="9" text-anchor="middle" font-size="8.5" font-weight="700" fill="#{PINK}">SOFTWARE + AI/ML</text></g>
<rect x="330" y="24" width="546" height="282" rx="16" fill="#{BLUSH}" stroke="#{SOFT}" stroke-width="2"/>
<text x="354" y="58" font-size="12" font-weight="700" letter-spacing="3" fill="#{PINK}">CORE TECHNOLOGIES</text>
{pills}
<line x1="354" y1="176" x2="852" y2="176" stroke="#{SOFT}" stroke-width="2" stroke-dasharray="2 6"/>
{sx}
"""
    defs = f'<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FF69B4"/><stop offset="1" stop-color="#{PINK}"/></linearGradient>'
    write("box.svg", svg(900, 330, body, defs))


# ------------------------------------------------------------------ toolbox
def build_toolbox():
    parts, y = [], 26
    for gi, (label, items) in enumerate(CFG["toolbox"].items()):
        x, row_y = 200, y
        parts.append(f'<text x="26" y="{row_y + 19}" font-size="14" font-weight="700" fill="#{DEEP}">{esc(label)}</text>')
        for i, name in enumerate(items):
            w = int(len(name) * 8.0 + 28)
            if x + w > 876:
                x, row_y = 200, row_y + 36
            _, p = pill(x, row_y, name, SHADES[(gi + i) % 4], w, h=28, size=13)
            parts.append(p)
            x += w + 8
        y = row_y + 28 + 18
        if gi < len(CFG["toolbox"]) - 1:
            parts.append(f'<line x1="26" y1="{y - 9}" x2="874" y2="{y - 9}" stroke="#{SOFT}" stroke-width="1.5" stroke-dasharray="2 6"/>')
    write("toolbox.svg", plain_card(900, y + 8, "\n".join(parts)))


# ------------------------------------------------------------------ trophies
TROPHIES = [
    ("Commits", "commits", [50, 200, 500, 1500]),
    ("Stars earned", "stars", [1, 10, 50, 200]),
    ("Repositories", "repos", [5, 15, 30, 60]),
    ("Pull requests", "prs", [1, 10, 30, 100]),
    ("Followers", "followers", [1, 10, 50, 200]),
    ("LeetCode solved", "leetcode", [50, 150, 300, 500]),
    ("Languages", "lang_count", [2, 4, 6, 8]),
    ("Hackathon podiums", "podiums", [1, 2, 4, 6]),
]
TIERS = [("Getting Started", "FFD6EC"), ("Growing", "FFB6DD"), ("Established", "FF69B4"), ("Advanced", "E0218A"), ("Distinguished", "C2185B")]


def cup(x, y, color):
    return (
        f'<g transform="translate({x} {y}) scale(1.25)" fill="#{color}" stroke="#{MID}" stroke-opacity=".55" stroke-width="1.2">'
        '<path d="M12 6 h16 v10 a8 8 0 0 1 -16 0 z"/><path d="M12 9 h-5 v3 a5 5 0 0 0 5 5" fill="none"/>'
        '<path d="M28 9 h5 v3 a5 5 0 0 1 -5 5" fill="none"/><rect x="18" y="24" width="4" height="7"/>'
        '<rect x="13" y="31" width="14" height="4" rx="2"/></g>'
    )


def build_trophies(d):
    tiles = ""
    for i, (title, key, th) in enumerate(TROPHIES):
        v = int(d.get(key) or 0)
        level = sum(1 for t in th if v >= t)
        tier, color = TIERS[level]
        tx, ty = (i % 4) * 230, (i // 4) * 150
        if level < 4:
            lo, hi = (th[level - 1] if level else 0), th[level]
            frac, note = max(0.0, min(1.0, (v - lo) / (hi - lo))), f"next tier at {hi:,}"
        else:
            frac, note = 1.0, "top tier reached"
        tiles += (
            f'<g transform="translate({tx} {ty})"><rect x="1" y="1" width="208" height="136" rx="16" fill="#{BLUSH}" stroke="#{SOFT}" stroke-width="2"/>'
            f'{cup(16, 18, color)}<text x="82" y="36" font-size="13" fill="#{DEEP}">{esc(title)}</text>'
            f'<text x="82" y="70" font-size="28" font-weight="700" fill="#{PINK}">{v:,}</text>'
            f'<text x="18" y="102" font-size="12" font-weight="700" fill="#{DEEP}">{esc(tier)}</text>'
            f'<text x="192" y="102" text-anchor="end" font-size="11" fill="#{MID}">{esc(note)}</text>'
            f'<rect x="18" y="112" width="174" height="8" rx="4" fill="#{SOFT}"/>'
            f'<rect x="18" y="112" width="{174 * frac:.1f}" height="8" rx="4" fill="#{PINK}"/></g>\n'
        )
    write("trophies.svg", svg(900, 296, tiles))


# ------------------------------------------------------------------ activity, graph, languages
def streaks(cal):
    days = sorted(cal)
    longest = run = 0
    for _, count, _ in days:
        run = run + 1 if count > 0 else 0
        longest = max(longest, run)
    i = len(days) - 1
    if i >= 0 and days[i][1] == 0:
        i -= 1
    current = 0
    while i >= 0 and days[i][1] > 0:
        current += 1
        i -= 1
    return current, longest


def build_activity(d):
    cal = d.get("calendar") or []
    cur, longest = streaks(cal) if cal else (0, 0)
    stats = [(d["contributions_year"], "contributions, past year"), (cur, "day streak, current"), (longest, "day streak, longest this year")]
    top = "".join(
        f'<text x="{28 + i * 290}" y="62" font-size="38" font-weight="700" fill="#{PINK}">{int(v):,}</text>'
        f'<text x="{28 + i * 290}" y="84" font-size="13" fill="#{MID}">{esc(label)}</text>'
        for i, (v, label) in enumerate(stats)
    )
    months = {}
    for day, count, _ in cal:
        months[day[:7]] = months.get(day[:7], 0) + count
    keys = sorted(months)[-12:]
    peak = max([months[k] for k in keys] + [1])
    bars = ""
    for i, k in enumerate(keys):
        h = 6 + 70 * months[k] / peak
        x = 34 + i * 70
        name = datetime.strptime(k + "-01", "%Y-%m-%d").strftime("%b")
        bars += (
            f'<rect x="{x}" y="{196 - h:.1f}" width="42" height="{h:.1f}" rx="9" fill="#{PINK if months[k] == peak else HOT}" opacity="{0.55 + 0.45 * months[k] / peak:.2f}"/>'
            f'<text x="{x + 21}" y="{188 - h:.1f}" text-anchor="middle" font-size="11" fill="#{DEEP}">{months[k]}</text>'
            f'<text x="{x + 21}" y="216" text-anchor="middle" font-size="12" fill="#{MID}">{name}</text>'
        )
    if not keys:
        bars = f'<text x="450" y="160" text-anchor="middle" font-size="14" fill="#{MID}">Waiting for the first sync with GitHub.</text>'
    write("activity.svg", plain_card(900, 234, top + "\n" + bars))


def build_graph(d):
    cal = sorted((day, max(0, int(count))) for day, count, _ in (d.get("calendar") or []))[-90:]
    left, right, top, bottom = 62, 872, 54, 236
    width, height = right - left, bottom - top
    peak = max([count for _, count in cal] + [1])
    points = [
        (left + i * width / max(len(cal) - 1, 1), bottom - count * height / peak)
        for i, (_, count) in enumerate(cal)
    ]

    grid = ""
    for i in range(5):
        y = top + height * i / 4
        value = round(peak * (4 - i) / 4)
        grid += (
            f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="#{SOFT}" stroke-dasharray="3 7"/>'
            f'<text x="52" y="{y + 4:.1f}" text-anchor="end" font-size="10" fill="#{MID}">{value:,}</text>'
        )

    if points:
        line = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in points)
        area = f"{line} L {points[-1][0]:.1f} {bottom} L {points[0][0]:.1f} {bottom} Z"
        line_svg = (
            f'<path class="trend-area" d="{area}" fill="url(#trend-fill)"/>'
            f'<path class="trend-line" pathLength="1000" d="{line}" fill="none" stroke="#{PINK}" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<circle class="trend-point" cx="{points[-1][0]:.1f}" cy="{points[-1][1]:.1f}" r="5" fill="#{PINK}" stroke="#fff" stroke-width="2"/>'
        )
        ticks = sorted(set(round(i * (len(cal) - 1) / min(6, len(cal) - 1)) for i in range(min(7, len(cal))))) if len(cal) > 1 else [0]
        x_labels = "".join(
            f'<text x="{points[i][0]:.1f}" y="260" text-anchor="middle" font-size="10" fill="#{MID}">{datetime.strptime(cal[i][0], "%Y-%m-%d").strftime("%b")} {int(cal[i][0][8:10])}</text>'
            for i in ticks
        )
    else:
        line_svg = f'<text x="450" y="150" text-anchor="middle" font-size="14" fill="#{MID}">Waiting for the first sync with GitHub.</text>'
        x_labels = ""

    style = f"""<style>
@keyframes draw-trend {{ to {{ stroke-dashoffset: 0; }} }}
@keyframes reveal-trend {{ to {{ opacity: .22; }} }}
@keyframes reveal-point {{ to {{ opacity: 1; }} }}
.trend-line {{ stroke-dasharray: 1000; stroke-dashoffset: 1000; animation: draw-trend 3.2s cubic-bezier(.3,.7,.2,1) .2s forwards; }}
.trend-area {{ opacity: 0; animation: reveal-trend .7s ease-out 2.5s forwards; }}
.trend-point {{ opacity: 0; animation: reveal-point .25s ease-out 3.2s forwards; }}
@media (prefers-reduced-motion: reduce) {{ .trend-line, .trend-area, .trend-point {{ animation: none; stroke-dashoffset: 0; opacity: .22; }} }}
</style>"""
    inner = (
        f'{style}<text x="28" y="32" font-size="18" font-weight="700" fill="#{PINK}">Daily contributions</text>'
        f'<text x="872" y="32" text-anchor="end" font-size="11" fill="#{MID}">Past 90 days</text>'
        f'{grid}{x_labels}{line_svg}'
    )
    defs = '<linearGradient id="trend-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FF69B4"/><stop offset="1" stop-color="#FFF0F8"/></linearGradient>'
    write("graph.svg", plain_card(900, 282, inner, defs))


def build_langs(d):
    top = [(n, s) for n, s in d["languages"][:6]] or [("Python", 1)]
    whole = sum(s for _, s in top) or 1
    bars, x = "", 26.0
    for i, (_, size) in enumerate(top):
        w = 848 * size / whole
        bars += f'<rect x="{x:.1f}" y="52" width="{w:.1f}" height="14" fill="#{SHADES[i % 6]}"/>'
        x += w
    inner = f'<text x="26" y="34" font-size="14" font-weight="700" fill="#{DEEP}">Most used languages on GitHub</text><g clip-path="url(#c)">{bars}</g>'
    for i, (name, size) in enumerate(top):
        lx, ly = 26 + (i % 3) * 285, 98 + (i // 3) * 28
        inner += (
            f'<circle cx="{lx + 5}" cy="{ly - 5}" r="5" fill="#{SHADES[i % 6]}"/>'
            f'<text x="{lx + 18}" y="{ly}" font-size="13" fill="#{DEEP}">{esc(trunc(name, 16))} <tspan fill="#{MID}">{100 * size / whole:.1f}%</tspan></text>'
        )
    defs = '<clipPath id="c"><rect x="26" y="52" width="848" height="14" rx="7"/></clipPath>'
    write("langs.svg", plain_card(900, 156, inner, defs))


# ------------------------------------------------------------------ wins, projects, recent
def build_wins():
    badge_widths = [
        pill(24, 0, w["result"], PINK if w.get("podium") else HOT, h=30, size=13)[0]
        for w in CFG["wins"]
    ]
    event_x = max(200, 24 + max(badge_widths, default=0) + 28)
    rows, y = "", 24
    for i, w in enumerate(CFG["wins"]):
        _, p = pill(24, y, w["result"], PINK if w.get("podium") else HOT, h=30, size=13)
        rows += (
            p + f'<text x="{event_x}" y="{y + 14}" font-size="15" font-weight="700" fill="#{DEEP}">{esc(w["event"])}</text>'
            + (f'<text x="{event_x}" y="{y + 32}" font-size="12" fill="#{MID}">{esc(trunc(w["detail"], 90))}</text>' if w.get("detail") else "")
        )
        y += 54
        if i < len(CFG["wins"]) - 1:
            rows += f'<line x1="24" y1="{y - 10}" x2="876" y2="{y - 10}" stroke="#{SOFT}" stroke-width="1.5" stroke-dasharray="2 6"/>'
    write("wins.svg", plain_card(900, y + 6, rows))


def build_projects(d):
    meta = d.get("project_meta") or {}
    for i, p in enumerate(CFG["projects"]):
        lines = textwrap.wrap(p["blurb"], 56, break_long_words=False)
        if len(lines) > 4:
            lines = lines[:4]
            lines[-1] = trunc(lines[-1] + " ...", 56)
        inner = f'<text x="24" y="40" font-size="19" font-weight="700" fill="#{PINK}">{esc(trunc(p["name"], 36))}</text>'
        award = p.get("award", "")
        normalized_award = re.sub(r"[^a-z0-9]+", " ", award.lower()).strip()
        award_tokens = set(normalized_award.split())
        award_already_listed = bool(award_tokens) and any(
            award_tokens.issubset(
                set(re.sub(r"[^a-z0-9]+", " ", f'{w["result"]} {w["event"]}'.lower()).split())
            )
            for w in CFG["wins"]
        )
        show_award = bool(award and not award_already_listed)
        if show_award:
            _, ap = pill(24, 54, trunc(award, 46), HOT, h=22, size=11)
            inner += ap
        text_y = 108 if show_award else 78
        inner += "".join(f'<text x="24" y="{text_y + j * 18}" font-size="13" fill="#{DEEP}">{esc(t)}</text>' for j, t in enumerate(lines))
        x, y = 24, 188 if show_award else 158
        for k, tag in enumerate(p["stack"]):
            w = int(len(tag) * 7.0 + 20)
            if x + w > 416:
                x, y = 24, y + 28
            if y > 216:
                break
            _, tp = pill(x, y, tag, SHADES[k % 4], w, h=22, size=11)
            inner += tp
            x += w + 6
        m = meta.get(p.get("repo") or "")
        if m:
            bits = [f"{m['stars']} stars"]
            if m.get("forks") is not None:
                bits.append(f"{m['forks']} forks")
            if m.get("lang"):
                bits.append(m["lang"])
            bits.append("updated " + pretty(m["pushed"]))
            inner += f'<text x="24" y="250" font-size="11" fill="#{MID}">{esc("   |   ".join(bits))}</text>'
        elif not p.get("repo"):
            inner += f'<text x="24" y="250" font-size="11" fill="#{MID}">Repo link coming soon</text>'
        write(f"project-{i + 1}.svg", plain_card(440, 262, inner))


def build_recent(d):
    selected = {p["repo"].casefold() for p in CFG["projects"] if p.get("repo")}
    rows = [r for r in d.get("recent", []) if r.get("name", "").casefold() not in selected]
    if not rows:
        inner = f'<text x="450" y="60" text-anchor="middle" font-size="14" fill="#{MID}">No other recent repositories found.</text>'
        write("recent.svg", plain_card(900, 100, inner))
        return
    inner, y = "", 24
    for i, r in enumerate(rows):
        inner += f'<text x="24" y="{y + 16}" font-size="15" font-weight="700" fill="#{PINK}">{esc(trunc(r["name"], 40))}</text>'
        inner += f'<text x="24" y="{y + 36}" font-size="12" fill="#{DEEP}">{esc(trunc(r["desc"] or "No description yet", 84))}</text>'
        inner += f'<text x="876" y="{y + 16}" text-anchor="end" font-size="12" fill="#{MID}">{esc(pretty(r["pushed"]))}</text>'
        if r.get("lang"):
            w = int(len(r["lang"]) * 7.4 + 24)
            _, p = pill(876 - w, y + 24, r["lang"], SHADES[i % 4], w, h=22, size=11)
            inner += p
        y += 58
        if i < len(rows) - 1:
            inner += f'<line x1="24" y1="{y - 8}" x2="876" y2="{y - 8}" stroke="#{SOFT}" stroke-width="1.5" stroke-dasharray="2 6"/>'
    write("recent.svg", plain_card(900, y + 4, inner))


# ------------------------------------------------------------------ Spotify
def sp_token():
    basic = base64.b64encode(f"{SP_ID}:{SP_SECRET}".encode()).decode()
    req = urllib.request.Request(
        "https://accounts.spotify.com/api/token",
        data=urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": SP_REFRESH}).encode(),
        headers={"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
    )
    return request_json(req)[1]["access_token"]


def sp_get(token, path):
    return request_json(urllib.request.Request(f"https://api.spotify.com/v1{path}", headers={"Authorization": f"Bearer {token}"}))


def ago(iso):
    then = datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    mins = int((datetime.now(timezone.utc) - then).total_seconds() // 60)
    if mins < 60:
        return f"{max(mins, 1)} min ago"
    return f"{mins // 60} h ago" if mins < 1440 else f"{mins // 1440} d ago"


def spotify_card(label, title, artist, foot, cover="", playing=False):
    art = (
        f'<image x="16" y="17" width="96" height="96" href="{cover}" clip-path="url(#r)" preserveAspectRatio="xMidYMid slice"/>'
        if cover else
        f'<rect x="16" y="17" width="96" height="96" rx="12" fill="#{SOFT}"/><ellipse cx="55" cy="80" rx="9" ry="7" fill="#{PINK}"/>'
        f'<rect x="62" y="48" width="4" height="32" fill="#{PINK}"/><path d="M66 48 q14 4 12 18 q-4 -8 -12 -9 z" fill="#{PINK}"/>'
    )
    bars = (
        "".join(f'<rect class="b" x="{130 + i * 9}" y="98" width="5" height="16" rx="2" fill="#{PINK}" style="animation-delay:{i * 0.18}s"/>' for i in range(5))
        if playing else f'<text x="130" y="110" font-size="12" fill="#{MID}">{esc(foot)}</text>'
    )
    style = "<style>.b{transform-box:fill-box;transform-origin:bottom;animation:eq 1s ease-in-out infinite}@keyframes eq{0%,100%{transform:scaleY(.25)}50%{transform:scaleY(1)}}</style>"
    body = (
        f'{style}<rect x="1" y="1" width="418" height="128" rx="16" fill="#{BLUSH}" stroke="#{SOFT}" stroke-width="2"/>\n{art}\n'
        f'<text x="130" y="36" font-size="11" font-weight="700" letter-spacing="2" fill="#{PINK}">{esc(label)}</text>\n'
        f'<text x="130" y="64" font-size="18" font-weight="700" fill="#{DEEP}">{esc(trunc(title, 28))}</text>\n'
        f'<text x="130" y="86" font-size="14" fill="#{MID}">{esc(trunc(artist, 36))}</text>\n{bars}'
    )
    write("spotify.svg", svg(420, 130, body, '<clipPath id="r"><rect x="16" y="17" width="96" height="96" rx="12"/></clipPath>'))


def build_spotify():
    if not (SP_ID and SP_SECRET and SP_REFRESH):
        spotify_card("SPOTIFY", "Not connected yet", "Add the three Spotify secrets", "")
        return True
    token = sp_token()
    status, now = sp_get(token, "/me/player/currently-playing")
    if status == 200 and now and now.get("is_playing") and now.get("item"):
        track, playing, when = now["item"], True, ""
    else:
        _, recent = sp_get(token, "/me/player/recently-played?limit=1")
        item = recent["items"][0]
        track, playing, when = item["track"], False, ago(item["played_at"])
    cover, imgs = "", track["album"]["images"]
    if imgs:
        url = sorted(imgs, key=lambda i: abs((i.get("width") or 300) - 300))[0]["url"]
        with urllib.request.urlopen(url, timeout=30) as r:
            cover = "data:image/jpeg;base64," + base64.b64encode(r.read()).decode()
    spotify_card("NOW PLAYING" if playing else "LAST PLAYED", track["name"], ", ".join(a["name"] for a in track["artists"]), when, cover, playing)
    return True


# ------------------------------------------------------------------ main
def main():
    os.makedirs(OUT, exist_ok=True)
    data = dict(CFG["fallback"])
    data.update(load_json(os.path.join(OUT, "data.json")))
    for label, fn in (("GitHub data", fetch_github), ("LeetCode data", fetch_leetcode),
                      ("recent repos", fetch_recent), ("project details", fetch_projects_meta)):
        fresh = safe(label, fn)
        if fresh:
            if "project_meta" in fresh:
                fresh["project_meta"] = {**(data.get("project_meta") or {}), **fresh["project_meta"]}
            data.update(fresh)
            print(f"{label}: ok")
        else:
            print(f"{label}: using last saved values")
    data["commits"] = data.get("commits") or 0
    data["podiums"] = sum(1 for w in CFG["wins"] if w.get("podium"))
    data["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    with open(os.path.join(OUT, "data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    print("Numbers used:", {k: data.get(k) for k in ("commits", "contributions_year", "repos", "stars", "forks", "prs", "followers", "leetcode", "lang_count")})

    for label, fn, arg in [
        ("header", build_header, None), ("footer", build_footer, None), ("banners", build_banners, None),
        ("tiles", build_tiles, None), ("about", build_about, None), ("toolbox", build_toolbox, None),
        ("wins", build_wins, None), ("box", build_box, data), ("trophies", build_trophies, data),
        ("activity", build_activity, data), ("graph", build_graph, data), ("langs", build_langs, data),
        ("projects", build_projects, data), ("recent", build_recent, data),
    ]:
        safe(label, fn, *([] if arg is None else [arg]))

    ok = safe("spotify", build_spotify)
    if ok is None and not os.path.exists(os.path.join(OUT, "spotify.svg")):
        safe("spotify fallback", spotify_card, "SPOTIFY", "Taking a quick break", "Back on the next refresh", "")
    elif ok is None:
        print("Spotify failed, keeping the previous card.")

    missing = []
    for name in REQUIRED:
        try:
            xml.dom.minidom.parse(os.path.join(OUT, name))
        except Exception:  # noqa: BLE001
            missing.append(name)
    if missing:
        print(f"::error::Missing or invalid images: {missing}")
        sys.exit(1)
    print("All cards ready.")


if __name__ == "__main__":
    main()
