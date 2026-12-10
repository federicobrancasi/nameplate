"""A person's GitHub contribution calendar for the last year, read from their public profile (no token).

    from contributions import calendar
    cal = calendar("octocat", cache_dir)    # {"user", "fetched", "days": [{"date", "count", "week", "weekday"}], ...}

GitHub serves the calendar at https://github.com/users/<user>/contributions: one <td data-date="YYYY-MM-DD"
id="…"> per day, and a <tool-tip for="…"> per day that reads "N contributions on …" or "No contributions on …".
The parsed calendar is cached in the cache folder for the day (UTC), so rebuilds on the same day don't fetch again.
Standard library only.
"""
import datetime as dt
import glob
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

URL = "https://github.com/users/{user}/contributions"
USER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")
ATTR_RE = re.compile(r'([\w:-]+)\s*=\s*"([^"]*)"')


class CalendarError(SystemExit):
    pass


def username(raw):
    """'@octocat', 'github.com/octocat' or 'octocat' -> 'octocat'."""
    u = raw.strip().rstrip("/")
    u = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", u)
    u = u.lstrip("@")
    if not USER_RE.match(u):
        raise CalendarError(f"skyline: '{raw}' is not a GitHub username")
    return u


def fetch(user, tries=4):
    url = URL.format(user=urllib.parse.quote(user))
    req = urllib.request.Request(url, headers={"User-Agent": "nameplate-skyline", "Accept": "text/html"})
    for n in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise CalendarError(f"skyline: GitHub has no user '{user}' ({url} returned 404)")
            if e.code not in (429, 500, 502, 503, 504) or n == tries - 1:
                raise CalendarError(f"skyline: could not fetch {url}: HTTP {e.code}")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if n == tries - 1:
                raise CalendarError(f"skyline: could not fetch {url}: {e}")
        time.sleep(2 * 2 ** n)


def parse(page, user):
    """[(date, count)] in date order, from the HTML of the contributions page."""
    cells = {}
    for m in re.finditer(r"<td\b[^>]*\bdata-date=[^>]*>", page):
        a = dict(ATTR_RE.findall(m.group(0)))
        if re.match(r"^\d{4}-\d\d-\d\d$", a.get("data-date", "")):
            cells[a.get("id") or a["data-date"]] = a
    if not cells:
        raise CalendarError(f"skyline: no contribution days on {URL.format(user=user)} "
                            "(is the username right, or has GitHub changed the page?)")
    tips = {}
    for m in re.finditer(r"<tool-tip\b([^>]*)>(.*?)</tool-tip>", page, re.S):
        a = dict(ATTR_RE.findall(m.group(1)))
        if a.get("for"):
            tips[a["for"]] = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
    days, unread = {}, []
    for cid, a in cells.items():
        text = tips.get(cid, "")
        if text.startswith("No contributions"):
            n = 0
        elif re.match(r"^[\d,]+ contributions? ", text):
            n = int(text.split()[0].replace(",", ""))
        elif a.get("data-count", "").isdigit():
            n = int(a["data-count"])
        else:
            unread.append(a["data-date"])
            continue
        days[a["data-date"]] = n
    if unread:
        raise CalendarError(f"skyline: could not read the contribution count of {len(unread)} days on "
                            f"{URL.format(user=user)} (e.g. {unread[0]}); has GitHub changed the page?")
    return sorted(days.items())


def shape(user, pairs, fetched):
    """Days with their column (week) and row (weekday, Sunday = 0), as on the profile graph."""
    first = dt.date.fromisoformat(pairs[0][0])
    sunday = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    days = []
    for date, count in pairs:
        d = dt.date.fromisoformat(date)
        days.append({"date": date, "count": count, "week": (d - sunday).days // 7, "weekday": (d.weekday() + 1) % 7})
    counts = [d["count"] for d in days]
    busiest = max(days, key=lambda d: d["count"]) if max(counts) > 0 else None
    return {
        "user": user,
        "fetched": fetched,
        "total": sum(counts),
        "max": max(counts),
        "activeDays": sum(1 for c in counts if c),
        "first": days[0]["date"],
        "last": days[-1]["date"],
        "weeks": days[-1]["week"] + 1,
        "busiest": busiest,
        "days": days,
    }


def calendar(raw_user, cache):
    user = username(raw_user)
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    path = os.path.join(cache, f"contributions-{user.lower()}-{today}.json")
    if os.path.exists(path):
        with open(path, encoding="utf8") as f:
            return json.load(f)
    cal = shape(user, parse(fetch(user), user), today)
    for old in glob.glob(os.path.join(cache, "contributions-*.json")):
        os.remove(old)
    with open(path, "w", encoding="utf8") as f:
        json.dump(cal, f)
    return cal


if __name__ == "__main__":
    import sys

    c = calendar(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ".")
    print(f"{c['user']}: {c['total']} contributions, {len(c['days'])} days in {c['weeks']} weeks, "
          f"{c['first']} to {c['last']}, busiest {c['busiest']}")
