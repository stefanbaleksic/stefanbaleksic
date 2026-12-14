#!/usr/bin/env python3
"""Build the profile stat cards (SVG, light and dark) in assets/stats/.

Live mode (default): reads public data from the GitHub GraphQL API, needs GITHUB_TOKEN.
Offline mode: python3 scripts/build_stats.py --data file.json
"""
import datetime as dt
import json
import os
import sys
import urllib.request
from xml.sax.saxutils import escape

USER = os.environ.get("PROFILE_USER", "stefanbaleksic")
OUT = os.path.join(os.path.dirname(__file__), "..", "assets", "stats")
FONT = "Inter, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
W = 880
THEMES = {
    "light": dict(bg="#FFFFFF", border="#E9EAEB", text="#181D27", muted="#535862", track="#F5F5F5", accent="#7F56D9"),
    "dark": dict(bg="#0C0E12", border="#22262F", text="#F7F7F7", muted="#94979C", track="#22262F", accent="#9E77ED"),
}


def gql(query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": "bearer " + os.environ["GITHUB_TOKEN"], "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.load(r)
    if body.get("errors"):
        raise SystemExit("GraphQL error: %s" % body["errors"])
    return body["data"]


def fmt(d):
    return d.strftime("%b %-d, %Y")


def fmt_short(d):
    return d.strftime("%b %-d")


def fetch():
    user = gql("query($u:String!){user(login:$u){createdAt}}", {"u": USER})["user"]
    created = dt.datetime.fromisoformat(user["createdAt"].replace("Z", "+00:00")).date()
    today = dt.datetime.now(dt.timezone.utc).date()
    days = {}
    q = """query($u:String!,$f:DateTime!,$t:DateTime!){user(login:$u){contributionsCollection(from:$f,to:$t){
      contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}"""
    for year in range(created.year, today.year + 1):
        data = gql(q, {"u": USER, "f": "%d-01-01T00:00:00Z" % year, "t": "%d-12-31T23:59:59Z" % year})
        for week in data["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                d = dt.date.fromisoformat(day["date"])
                if created <= d <= today:
                    days[d] = day["contributionCount"]
    ordered = sorted(days)
    total = sum(days.values())
    longest, longest_range, run, start = 0, None, 0, None
    for d in ordered:
        if days[d] > 0:
            if run == 0:
                start = d
            run += 1
            if run > longest:
                longest, longest_range = run, (start, d)
        else:
            run = 0
    end = today if days.get(today, 0) > 0 else today - dt.timedelta(days=1)
    current, d = 0, end
    while days.get(d, 0) > 0:
        current += 1
        d -= dt.timedelta(days=1)
    current_range = (end - dt.timedelta(days=current - 1), end) if current else None

    sizes, cursor = {}, None
    q = """query($u:String!,$c:String){user(login:$u){repositories(first:100,after:$c,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC){
      pageInfo{hasNextPage endCursor} nodes{languages(first:20,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}}}}}"""
    while True:
        repos = gql(q, {"u": USER, "c": cursor})["user"]["repositories"]
        for repo in repos["nodes"]:
            for edge in repo["languages"]["edges"]:
                sizes[edge["node"]["name"]] = sizes.get(edge["node"]["name"], 0) + edge["size"]
        if not repos["pageInfo"]["hasNextPage"]:
            break
        cursor = repos["pageInfo"]["endCursor"]
    all_bytes = sum(sizes.values()) or 1
    top = sorted(sizes.items(), key=lambda kv: -kv[1])[:6]
    rng = lambda r: "%s – %s" % (fmt_short(r[0]), fmt_short(r[1])) if r else "No streak yet"
    return {
        "contributions": [
            {"label": "Total contributions", "value": "{:,}".format(total), "note": "%s – Present" % fmt(created)},
            {"label": "Current streak", "value": "%d %s" % (current, "day" if current == 1 else "days"), "note": rng(current_range)},
            {"label": "Longest streak", "value": "%d %s" % (longest, "day" if longest == 1 else "days"), "note": rng(longest_range)},
        ],
        "languages": [{"name": n, "percent": 100.0 * s / all_bytes} for n, s in top],
    }


def card(height, body, c, label):
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" role="img" aria-label="%s" font-family="%s">'
        '<rect x="0.5" y="0.5" width="%d" height="%d" rx="12" fill="%s" stroke="%s"/>%s</svg>\n'
        % (W, height, escape(label), FONT, W - 1, height - 1, c["bg"], c["border"], body)
    )


def contributions_svg(items, c):
    h, col = 136, (W - 2) / 3.0
    parts = []
    for i, item in enumerate(items):
        x = 1 + i * col + 32
        if i:
            parts.append('<line x1="%.1f" y1="24" x2="%.1f" y2="%d" stroke="%s"/>' % (1 + i * col, 1 + i * col, h - 24, c["border"]))
        parts.append('<text x="%.1f" y="46" font-size="14" font-weight="500" fill="%s">%s</text>' % (x, c["muted"], escape(item["label"])))
        parts.append('<text x="%.1f" y="86" font-size="30" font-weight="600" fill="%s">%s</text>' % (x, c["text"], escape(item["value"])))
        parts.append('<text x="%.1f" y="112" font-size="14" fill="%s">%s</text>' % (x, c["muted"], escape(item["note"])))
    return card(h, "".join(parts), c, "GitHub contributions")


def languages_svg(items, c):
    row, top = 36, 100
    h = top + row * len(items) + 8
    x0, x1 = 176, 776
    parts = [
        '<text x="32" y="46" font-size="18" font-weight="600" fill="%s">Top languages</text>' % c["text"],
        '<text x="32" y="70" font-size="14" fill="%s">Share of code in public repositories</text>' % c["muted"],
    ]
    for i, item in enumerate(items):
        y = top + i * row
        p = item["percent"]
        fill = max(8.0, (x1 - x0) * p / 100.0) if p > 0 else 0
        parts.append('<text x="32" y="%d" font-size="14" font-weight="500" fill="%s">%s</text>' % (y + 5, c["text"], escape(item["name"])))
        parts.append('<rect x="%d" y="%d" width="%d" height="8" rx="4" fill="%s"/>' % (x0, y - 4, x1 - x0, c["track"]))
        if fill:
            parts.append('<rect x="%d" y="%d" width="%.1f" height="8" rx="4" fill="%s"/>' % (x0, y - 4, fill, c["accent"]))
        label = "%.1f%%" % p if p >= 0.1 else "<0.1%"
        parts.append('<text x="%d" y="%d" font-size="14" font-weight="500" text-anchor="end" fill="%s">%s</text>' % (W - 32, y + 5, c["muted"], escape(label)))
    return card(h, "".join(parts), c, "Top languages")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--data":
        data = json.load(open(sys.argv[2], encoding="utf-8"))
    else:
        data = fetch()
    os.makedirs(OUT, exist_ok=True)
    for theme, c in THEMES.items():
        open(os.path.join(OUT, "contributions-%s.svg" % theme), "w", encoding="utf-8").write(contributions_svg(data["contributions"], c))
        open(os.path.join(OUT, "languages-%s.svg" % theme), "w", encoding="utf-8").write(languages_svg(data["languages"], c))


if __name__ == "__main__":
    main()
