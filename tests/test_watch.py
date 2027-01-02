import datetime as dt
import json

from collector import watch

D = dt.date


def at(y, m, d, h=7):
    return dt.datetime(y, m, d, h, tzinfo=dt.timezone.utc)


def test_easter():
    assert [watch.easter(y) for y in (2024, 2025, 2027, 2038)] == [
        D(2024, 3, 31), D(2025, 4, 20), D(2027, 3, 28), D(2038, 4, 25)]


def test_new_year_and_weekend_are_quiet():
    assert watch.missing_days({D(2026, 12, 30)}, at(2027, 1, 4, 23)) == []


def test_missing_weekday_is_reported_next_morning():
    have = {D(2026, 12, 30)}
    assert watch.missing_days(have, at(2027, 1, 5, 5)) == []
    assert watch.missing_days(have, at(2027, 1, 5, 7)) == [D(2027, 1, 4)]


def test_gap_before_the_newest_chart_is_found():
    assert watch.missing_days({D(2027, 1, 4), D(2027, 1, 6)}, at(2027, 1, 7)) == [D(2027, 1, 5)]


def test_easter_week_is_quiet():
    assert watch.missing_days({D(2027, 3, 24)}, at(2027, 3, 30)) == []


def test_one_issue_per_day_and_closed_on_arrival(monkeypatch):
    calls = []
    issues = [{"number": 7, "title": watch.title(D(2026, 12, 30)), "state": "OPEN"}]

    def gh(*a):
        calls.append(a)
        return json.dumps(issues) if a[:2] == ("issue", "list") else ""

    monkeypatch.setattr(watch, "gh", gh)
    monkeypatch.setattr(watch.sys, "argv", ["watch"])
    monkeypatch.setenv("GITHUB_REPOSITORY_OWNER", "someone")
    monkeypatch.setattr(watch, "load_index", lambda root: {"charts": [{"date": "2026-12-30"}]})
    monkeypatch.setattr(watch, "missing_days", lambda have, now: [D(2027, 1, 4)])
    watch.main()
    created = [a for a in calls if a[:2] == ("issue", "create")]
    assert len(created) == 1 and "No ice chart for Monday 4 January 2027" in created[0]
    assert [a[2] for a in calls if a[:2] == ("issue", "close")] == ["7"]
    issues.append({"number": 8, "title": watch.title(D(2027, 1, 4)), "state": "CLOSED"})
    calls.clear()
    watch.main()
    assert not [a for a in calls if a[:2] == ("issue", "create")]
