"""LAIQ-in bal hesablama məntiqi: kateqoriyalar, rol normallaşdırması, ədalət yoxlamaları.

Prinsip: klik, ekran və klaviatura yox, yalnız nəticə ölçülür.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta

from db import ROLE_EXPECT, TODAY, workdays

CATEGORIES = {
    "output": "Ən çox tamamlanan",
    "ontime": "Vaxtında",
    "help": "Ən çox kömək edən",
    "growth": "Ən sürətli inkişaf",
}
NORMAL_WEEK_HOURS = 40      # Əmək Məcəlləsi: normal iş vaxtı həftədə 40 saat
OVERWORK_WEEK_HOURS = 48    # bu həddən çox həftə: yorğunluq siqnalı
LATE_HOUR = 21              # bu saatdan sonra çıxış: gec iş


def period_range(period: str) -> tuple[date, date]:
    y, m = map(int, period.split("-"))
    start = date(y, m, 1)
    end = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
    return start, min(end, TODAY)


def prev_period(period: str) -> str:
    y, m = map(int, period.split("-"))
    return f"{y - (m == 1)}-{(m - 2) % 12 + 1:02d}"


def clamp(v: float, lo: float = 0, hi: float = 100) -> float:
    return max(lo, min(hi, v))


def detect_splitting(tasks: list[sqlite3.Row]) -> list[dict]:
    """Eyni gün eyni adla (\"– hissə N\") bağlanmış 4+ kiçik tapşırıq: parçalanma ehtimalı."""
    groups = defaultdict(list)
    for t in tasks:
        base = t["title"].split("–")[0].strip() if "–" in t["title"] else None
        if base and t["points"] <= 2:
            groups[(base, t["completed"])].append(t)
    return [{"title": k[0], "day": k[1], "count": len(v), "ids": [t["id"] for t in v]}
            for k, v in groups.items() if len(v) >= 4]


def effective_points(tasks: list[sqlite3.Row], splits: list[dict]) -> float:
    """Keyfiyyətlə çəkilmiş xal. Parçalanmış qrup bir orta tapşırıq kimi sayılır (maks. 3 xal)."""
    split_ids = {i for s in splits for i in s["ids"]}
    pts = sum(t["points"] * (0.6 + 0.1 * t["quality"]) for t in tasks if t["id"] not in split_ids)
    return pts + 3 * len(splits)


def hours_of(row: sqlite3.Row) -> float:
    a = datetime.strptime(row["check_in"], "%H:%M")
    b = datetime.strptime(row["check_out"], "%H:%M")
    return max(0.0, (b - a).seconds / 3600 - 1)  # 1 saat nahar fasiləsi


def employee_stats(con: sqlite3.Connection, emp: sqlite3.Row, period: str) -> dict:
    start, end = period_range(period)
    pstart, pend = period_range(prev_period(period))
    q = "SELECT * FROM tasks WHERE emp_id=? AND completed BETWEEN ? AND ?"
    tasks = con.execute(q, (emp["id"], start.isoformat(), end.isoformat())).fetchall()
    ptasks = con.execute(q, (emp["id"], pstart.isoformat(), pend.isoformat())).fetchall()
    kudos = con.execute("SELECT k.*, e.name AS from_name FROM kudos k JOIN employees e ON e.id=k.from_id "
                        "WHERE to_id=? AND day BETWEEN ? AND ? ORDER BY day DESC",
                        (emp["id"], start.isoformat(), end.isoformat())).fetchall()
    att = con.execute("SELECT * FROM attendance WHERE emp_id=? AND day BETWEEN ? AND ? ORDER BY day",
                      (emp["id"], start.isoformat(), end.isoformat())).fetchall()

    splits = detect_splitting(tasks)
    days = max(1, len(workdays(start, end)))
    pdays = max(1, len(workdays(pstart, pend)))
    eff = effective_points(tasks, splits)
    peff = effective_points(ptasks, detect_splitting(ptasks))
    expected = ROLE_EXPECT[emp["role"]] * days / 21

    ontime_n = sum(1 for t in tasks if t["completed"] <= t["due"])
    ontime_rate = ontime_n / len(tasks) if tasks else 0
    pace, ppace = eff / days, peff / pdays
    growth = (pace - ppace) / ppace if ppace else 0

    # Həftəlik saatlar və gec çıxışlar
    weeks = defaultdict(lambda: {"hours": 0.0, "late": 0, "points": 0})
    for a in att:
        d = date.fromisoformat(a["day"])
        wk = (d - timedelta(days=d.weekday())).isoformat()
        weeks[wk]["hours"] += hours_of(a)
        if int(a["check_out"][:2]) >= LATE_HOUR:
            weeks[wk]["late"] += 1
    for t in tasks:
        d = date.fromisoformat(t["completed"])
        wk = (d - timedelta(days=d.weekday())).isoformat()
        weeks[wk]["points"] += t["points"]
    total_hours = sum(w["hours"] for w in weeks.values())

    scores = {
        "output": round(clamp(60 * eff / expected)),
        "ontime": round(clamp(100 * ontime_rate)),
        "help": round(clamp(100 * len(kudos) / max(1, days / 21) / 10)),
        "growth": round(clamp(50 + 60 * growth)),
    }

    flags = []
    for s in splits:
        flags.append({"type": "split", "level": "warn",
                      "title": "Tapşırıqların parçalanması ehtimalı",
                      "text": f"{s['day']} tarixində «{s['title']}» {s['count']} kiçik hissə kimi bağlanıb. "
                              f"Reytinqdə bir orta tapşırıq kimi sayıldı. Rəhbər yoxlamalıdır: bu, real iş bölgüsü də ola bilər."})
    heavy = [(wk, w) for wk, w in sorted(weeks.items()) if w["hours"] > OVERWORK_WEEK_HOURS or w["late"] >= 3]
    if heavy:
        wk, w = heavy[-1]
        flags.append({"type": "burnout", "level": "care",
                      "title": "Yorğunluq siqnalı",
                      "text": f"{wk} həftəsində {w['hours']:.0f} saat iş və {w['late']} gec çıxış "
                              f"(normal: həftədə {NORMAL_WEEK_HOURS} saat). Tövsiyə: iş yükünü bölüşdürmək. "
                              f"Bu siqnal reytinqə müsbət təsir etmir."})

    return {
        "id": emp["id"], "name": emp["name"], "role": emp["role"], "team": emp["team"],
        "level": emp["level"], "color": emp["color"],
        "scores": scores,
        "kpi": {"tasks": len(tasks), "points": sum(t["points"] for t in tasks),
                "ontime_pct": round(100 * ontime_rate), "kudos": len(kudos),
                "growth_pct": round(100 * growth), "hours": round(total_hours),
                "avg_quality": round(sum(t["quality"] for t in tasks) / len(tasks), 1) if tasks else 0},
        "weeks": [{"week": k, "hours": round(v["hours"], 1), "late": v["late"], "points": v["points"]}
                  for k, v in sorted(weeks.items())],
        "kudos": [{"from": k["from_name"], "day": k["day"], "message": k["message"]} for k in kudos[:8]],
        "recent": [{"title": t["title"], "points": t["points"], "completed": t["completed"],
                    "due": t["due"], "ontime": t["completed"] <= t["due"], "quality": t["quality"],
                    "source": t["source"]} for t in sorted(tasks, key=lambda t: t["completed"], reverse=True)[:10]],
        "flags": flags,
    }


def all_stats(con: sqlite3.Connection, period: str) -> list[dict]:
    emps = con.execute("SELECT * FROM employees ORDER BY id").fetchall()
    return [employee_stats(con, e, period) for e in emps]


def leaderboard(stats: list[dict], category: str, team: str | None = None) -> list[dict]:
    rows = [s for s in stats if not team or s["team"] == team]
    rows = sorted(rows, key=lambda s: s["scores"][category], reverse=True)
    return [{**{k: r[k] for k in ("id", "name", "role", "team", "level", "color")},
             "score": r["scores"][category], "rank": i + 1, "flags": [f["type"] for f in r["flags"]]}
            for i, r in enumerate(rows)]


def team_scores(stats: list[dict]) -> list[dict]:
    teams = defaultdict(list)
    for s in stats:
        teams[s["team"]].append(s)
    out = []
    for name, members in teams.items():
        avg = {c: round(sum(m["scores"][c] for m in members) / len(members)) for c in CATEGORIES}
        out.append({"team": name, "members": len(members), "scores": avg,
                    "total": round(sum(avg.values()) / len(avg))})
    return sorted(out, key=lambda t: t["total"], reverse=True)
