"""Open a GitHub issue for each weekday without a chart, and close it if the chart arrives later.

MET Norway publishes no charts at weekends or on Norwegian public holidays. In the
2012-2025 archive, every public holiday and 24 December were (nearly) always skipped,
and 31 December in 6 of 9 years, so none of those days raises an alert.
"""
import datetime as dt
import json
import os
import subprocess
import sys

from collector.backup import load_backups
from collector.collect import ROOT, load_index

LABEL = "missing chart"
LOOK_BACK_DAYS = 14
PAGE = "https://cryo.met.no/en/latest-ice-charts"


def easter(year):
    """Easter Sunday (anonymous Gregorian algorithm)."""
    a, (b, c) = year % 19, divmod(year, 100)
    d, e = divmod(b, 4)
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return dt.date(year, month, day + 1)


def days_off(year):
    fixed = [(1, 1), (5, 1), (5, 17), (12, 24), (12, 25), (12, 26), (12, 31)]
    # Maundy Thursday, Good Friday, Easter Monday, Ascension Day, Whit Monday
    moving = [-3, -2, 1, 39, 50]
    return {dt.date(year, m, d) for m, d in fixed} | {easter(year) + dt.timedelta(n) for n in moving}


def missing_days(have, now):
    """Weekdays that should have a chart but do not. A day counts from 06:00 UTC the next morning."""
    if not have:
        return []
    last = (now - dt.timedelta(hours=30)).date()
    day = max(min(have), last - dt.timedelta(LOOK_BACK_DAYS))
    missing = []
    while day <= last:
        if day.weekday() < 5 and day not in days_off(day.year) and day not in have:
            missing.append(day)
        day += dt.timedelta(1)
    return missing


def title(day):
    return f"No ice chart for {day:%A} {day.day} {day:%B %Y}"


def body(day, newest, backup=False):
    return (f"{day:%A} {day.day} {day:%B %Y} was a normal working day in Norway, but no chart with that date was collected. "
            f"The newest chart we have is from {newest}.\n\n"
            f"Look at [MET Norway's page]({PAGE}): if it shows that day's chart, the collector has a problem. "
            "If not, MET Norway probably skipped the day or is late.\n\n"
            + ("Until then the map shows a backup chart from Copernicus Marine, marked as a backup.\n\n" if backup else "") +
            "This issue closes by itself if the chart is added later. Closing it yourself means no more messages about this day.")


def gh(*args):
    return subprocess.run(["gh", *args], check=True, stdout=subprocess.PIPE, text=True).stdout


def open_issue(text_title, text_body):
    gh("label", "create", LABEL, "--color", "d93f0b", "--force")
    gh("issue", "create", "--title", text_title, "--body", text_body, "--label", LABEL,
       "--assignee", os.environ["GITHUB_REPOSITORY_OWNER"])


def main():
    if "--test" in sys.argv:
        open_issue("Test: this is how a missing ice chart is reported",
                   "Nothing is wrong. If GitHub sent you an email about this, the alert works.")
        return
    have = {dt.date.fromisoformat(c["date"]) for c in load_index(ROOT)["charts"]}
    backups = {c["date"] for c in load_backups(ROOT)}
    missing = missing_days(have, dt.datetime.now(dt.timezone.utc))
    issues = json.loads(gh("issue", "list", "--label", LABEL, "--state", "all", "--limit", "500",
                           "--json", "number,title,state"))
    known = {i["title"] for i in issues}
    for day in missing:
        if title(day) not in known:
            open_issue(title(day), body(day, max(have), day.isoformat() in backups))
    arrived = {title(d) for d in have}
    for i in issues:
        if i["state"] == "OPEN" and i["title"] in arrived:
            gh("issue", "close", str(i["number"]), "--comment", "The chart has been added.")
    print("missing:", ", ".join(map(str, missing)) or "none")


if __name__ == "__main__":
    main()
