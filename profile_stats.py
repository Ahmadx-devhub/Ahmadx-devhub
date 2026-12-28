"""Refresh the two GitHub profile cards with the standard library only."""

import calendar
import json
import os
from collections import Counter
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree

REPOS = """
query($login: String!, $after: String) {
  user(login: $login) {
    repositories(first: 100, after: $after, privacy: PUBLIC,
                 ownerAffiliations: [OWNER], orderBy: {field: NAME, direction: ASC}) {
      totalCount
      nodes { id primaryLanguage { name } }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""

CALENDAR = """
query($login: String!, $start: DateTime!, $end: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $start, to: $end) {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def github(query, **variables):
    payload = {"query": query, "variables": dict(variables, login=os.environ["GITHUB_REPOSITORY_OWNER"])}
    request = Request(
        "https://api.github.com/graphql",
        data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
                 "Content-Type": "application/json", "User-Agent": "profile-stats"},
    )
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result.get("errors"):
        raise RuntimeError([e["message"] for e in result["errors"]])
    return result["data"]["user"]


def languages():
    """Count each public repository once, including those without a primary language."""
    cursor = None
    repos = {}
    while True:
        page = github(REPOS, after=cursor)["repositories"]
        for repo in page["nodes"]:
            language = repo["primaryLanguage"]
            repos[repo["id"]] = language["name"] if language else "Unclassified"
        info = page["pageInfo"]
        if not info["hasNextPage"]:
            break
        cursor = info["endCursor"]
    if not repos or len(repos) != page["totalCount"]:
        raise ValueError("Incomplete repository list")
    return Counter(repos.values())


def monthly_totals(now):
    """Include the current month so the card does not reset each January."""
    months = []
    for delta in reversed(range(12)):
        year, month = divmod(now.year * 12 + now.month - 1 - delta, 12)
        months.append(date(year, month + 1, 1))
    start = months[0]
    user = github(CALENDAR, start=f"{start}T00:00:00Z", end=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = {}
    for week in weeks:
        for entry in week["contributionDays"]:
            day = date.fromisoformat(entry["date"])
            if start <= day <= now.date():
                days[day] = entry["contributionCount"]
    # The API can omit today's cell while it is still being calculated.
    if len(days) - int(now.date() in days) != (now.date() - start).days:
        raise ValueError("Incomplete contribution calendar")
    totals = Counter()
    for day, count in days.items():
        totals[day.replace(day=1)] += count
    return [(month, totals[month]) for month in months]


MINT, IRIS, WHITE = "#5ce8cf", "#aca1ff", "#f5f9ff"
MUTED = "#adc0d7"


def text(x, y, value, size, color=WHITE, anchor="start", weight=400):
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
            f'font-weight="{weight}" fill="{color}">{escape(str(value))}</text>')


def rect(x, y, width, height, color, radius=6):
    return (f'<rect x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" height="{height:.2f}" '
            f'rx="{radius}" fill="{color}"/>')


def header(count, title, subtitle, accent, description):
    size = min(86, 245 // len(str(count)))
    return [
        '<svg xmlns="http://www.w3.org/2000/svg" width="820" height="448" '
        'viewBox="0 0 820 448" role="img" font-family="Arial, Helvetica, sans-serif">',
        f'<title>{escape(description)}</title>',
        '<defs><linearGradient id="bg" x2="100%" y2="80%">'
        '<stop stop-color="#101b30"/><stop offset="1" stop-color="#0d1628"/></linearGradient>'
        '<linearGradient id="bar" x2="0%" y2="100%">'
        '<stop stop-color="#bab0ff"/><stop offset="1" stop-color="#7c80f5"/></linearGradient></defs>',
        '<rect x="1" y="1" width="818" height="446" rx="28" fill="url(#bg)" stroke="#253651" stroke-width="2"/>',
        text(36, 72 + size * .34, count, size, accent, weight=700),
        text(212, 65, title, 34, weight=700),
        text(214, 105, subtitle, 24, MUTED),
        rect(40, 139, 740, 2, "#293d57", 0),
    ]


def repositories_card(counts):
    total = sum(counts.values())
    rows = sorted(counts.items(), key=lambda pair: (pair[0] == "Unclassified", -pair[1], pair[0]))
    detail = ", ".join(f"{k} {v}" for k, v in rows)
    if len(rows) > 6:
        rows = rows[:5] + [("Other", sum(n for _, n in rows[5:]))]
    card = header(total, "Public repositories", "By primary language", MINT,
                  f"{total} public repositories by primary language. {detail}.")
    colors = [MINT, "#f3cf73", "#719aff", "#f99776", IRIS, "#697f9f"]
    x = 40
    for index, (name, count) in enumerate(rows):
        color = colors[index]
        width = (740 - 6 * (len(rows) - 1)) * count / total
        card.append(rect(x, 184, width, 34, color))
        x += width + 6
        left = 40 + 400 * (index // 3)
        y = 282 + (index % 3) * 57
        if len(name) > 16:
            name = name[:15] + "…"
        card.extend([
            f'<circle cx="{left + 11}" cy="{y - 10}" r="9" fill="{color}"/>',
            text(left + 38, y, name, 26 if len(name) < 14 else 22, "#d5e1f4"),
            text(left + 334, y, count, 29, anchor="end", weight=700),
        ])
    return "\n".join(card + ["</svg>", ""])


def contributions_card(months):
    total = sum(n for _, n in months)
    peak = max(n for _, n in months)
    period = f"{months[0][0]:%b %Y} – {months[-1][0]:%b %Y}"
    detail = ", ".join(f"{month:%b} {n}" for month, n in months)
    card = header(total, "GitHub contributions", period + "  ·  Monthly totals", IRIS,
                  f"{total} contributions, {period}. {detail}.")
    for y in (210, 264, 318, 372):
        card.append(f'<path d="M40 {y}h740" stroke="#30425a" stroke-width="2" stroke-dasharray="5 7"/>')
    for index, (month, count) in enumerate(months):
        center = 71 + index * 61.5
        height = max(4, 164 * count / max(peak, 1))
        high = count > 0 and count == peak
        color = MINT if high else ("url(#bar)" if count else "#56617e")
        card.extend([
            rect(center - 18, 372 - height, 36, height, color),
            text(center, round(354 - height, 2), count, min(24, 82 // len(str(count))),
                 MINT if high else WHITE, "middle", 700),
            text(center, 414, calendar.month_abbr[month.month], 21, MUTED, "middle"),
        ])
    return "\n".join(card + ["</svg>", ""])


def main():
    cards = {
        "repositories.svg": repositories_card(languages()),
        "contributions.svg": contributions_card(monthly_totals(datetime.now(timezone.utc))),
    }
    # Validate the entire update before replacing either card.
    for svg in cards.values():
        ElementTree.fromstring(svg)
    for name, svg in cards.items():
        Path(name).write_text(svg, encoding="utf-8")
        print(name, ElementTree.fromstring(svg)[0].text)


if __name__ == "__main__":
    main()
