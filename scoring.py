"""LAIQ-in bal hesablama məntiqi: kateqoriyalar, rol normallaşdırması, ədalət mühərriki.

Prinsip: klik, ekran və klaviatura yox, yalnız nəticə ölçülür. Hər bal izah olunur.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta

from db import RING, ROLE_EXPECT, SIZE_W, TODAY, workdays

CATEGORIES = {
    "output": "Ən çox tamamlanan",
    "ontime": "Vaxtında",
    "help": "Ən çox kömək edən",
    "growth": "Ən sürətli inkişaf",
}
NORMAL_WEEK_HOURS = 40      # Əmək Məcəlləsi: normal iş vaxtı həftədə 40 saat
OVERWORK_WEEK_HOURS = 48    # bu həddən çox həftə: yorğunluq siqnalı
LATE_HOUR = 21              # bu saatdan sonra çıxış: gec iş
QUICK_MIN = 15              # özünə təyin edib bu qədər dəqiqədə bağlanan iş şübhəlidir
RING_MIN = 5                # qarşılıqlı təşəkkür dövrəsi: hər iki istiqamətdə ən az bu qədər
RING_SHARE = 0.5            # və alınan təşəkkürlərin yarısından çoxu həmin bir nəfərdən
HELP_NORM = 18               # ayda bu qədər "kömək vahidi" = 100 bal
SIZE_LABEL = {"small": "kiçik", "medium": "orta", "large": "böyük"}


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


def detect_splitting(tasks) -> list[dict]:
    """Eyni gün eyni adla ("– hissə N") bağlanmış 4+ kiçik tapşırıq: parçalanma ehtimalı."""
    groups = defaultdict(list)
    for t in tasks:
        if t["appeal_ok"]:
            continue
        base = t["title"].split("–")[0].strip() if "–" in t["title"] else None
        if base and t["points"] <= 2:
            groups[(base, t["completed"])].append(t)
    return [{"title": k[0], "day": k[1], "count": len(v), "ids": [t["id"] for t in v]}
            for k, v in groups.items() if len(v) >= 4]


def minutes_open(t) -> float | None:
    if not t["opened"] or not t["closed_at"]:
        return None
    a = datetime.strptime(t["opened"], "%Y-%m-%d %H:%M")
    b = datetime.strptime(t["closed_at"], "%Y-%m-%d %H:%M")
    return (b - a).total_seconds() / 60


def is_quick(t) -> bool:
    m = minutes_open(t)
    return bool(t["self_assigned"]) and m is not None and m < QUICK_MIN and not t["appeal_ok"]


def task_weight(t, split_ids: set) -> tuple[float, str | None]:
    """Tapşırığın effektiv xalı və (varsa) azaldılma səbəbi."""
    base = t["points"] * (0.6 + 0.1 * t["quality"])
    if t["appeal_ok"]:
        return base, None
    if t["id"] in split_ids:
        return 0.0, "split"
    if is_quick(t):
        return 0.0, "quick"
    if t["reopens"] >= 2:
        return base * 0.5, "reopen"
    return base, None


def effective_points(tasks, splits) -> float:
    split_ids = {i for s in splits for i in s["ids"]}
    return sum(task_weight(t, split_ids)[0] for t in tasks) + 3 * len(splits)


def hours_of(row) -> float:
    a = datetime.strptime(row["check_in"], "%H:%M")
    b = datetime.strptime(row["check_out"], "%H:%M")
    return max(0.0, (b - a).seconds / 3600 - 1)  # 1 saat nahar fasiləsi


def ring_partners(con: sqlite3.Connection, start: date, end: date) -> dict[int, int]:
    """Qarşılıqlı təşəkkür dövrəsi: {işçi: partnyor}."""
    rows = con.execute("SELECT from_id, to_id, COUNT(*) n FROM kudos WHERE day BETWEEN ? AND ? GROUP BY 1,2",
                       (start.isoformat(), end.isoformat())).fetchall()
    cnt = {(r["from_id"], r["to_id"]): r["n"] for r in rows}
    received = defaultdict(int)
    for (f, t), n in cnt.items():
        received[t] += n
    out = {}
    for (a, b), n in cnt.items():
        back = cnt.get((b, a), 0)
        if n >= RING_MIN and back >= RING_MIN and n / received[b] >= RING_SHARE and back / received[a] >= RING_SHARE:
            out[a], out[b] = b, a
    return out


def employee_stats(con: sqlite3.Connection, emp, period: str, rings: dict | None = None) -> dict:
    start, end = period_range(period)
    pstart, pend = period_range(prev_period(period))
    rings = ring_partners(con, start, end) if rings is None else rings
    q = "SELECT * FROM tasks WHERE emp_id=? AND completed BETWEEN ? AND ?"
    tasks = con.execute(q, (emp["id"], start.isoformat(), end.isoformat())).fetchall()
    ptasks = con.execute(q, (emp["id"], pstart.isoformat(), pend.isoformat())).fetchall()
    kudos = con.execute("SELECT k.*, e.name AS from_name FROM kudos k JOIN employees e ON e.id=k.from_id "
                        "WHERE to_id=? AND day BETWEEN ? AND ? ORDER BY day DESC",
                        (emp["id"], start.isoformat(), end.isoformat())).fetchall()
    helps = con.execute("SELECT h.*, e.name AS req_name FROM help_requests h JOIN employees e ON e.id=h.requester_id "
                        "WHERE helper_id=? AND status='done' AND done_day BETWEEN ? AND ? ORDER BY done_day DESC",
                        (emp["id"], start.isoformat(), end.isoformat())).fetchall()
    att = con.execute("SELECT * FROM attendance WHERE emp_id=? AND day BETWEEN ? AND ? ORDER BY day",
                      (emp["id"], start.isoformat(), end.isoformat())).fetchall()

    splits = detect_splitting(tasks)
    split_ids = {i for s in splits for i in s["ids"]}
    days = max(1, len(workdays(start, end)))
    pdays = max(1, len(workdays(pstart, pend)))
    months = max(1, days / 21)
    eff = effective_points(tasks, splits)
    peff = effective_points(ptasks, detect_splitting(ptasks))
    expected = ROLE_EXPECT[emp["role"]] * days / 21

    ontime = [t for t in tasks if t["completed"] <= t["due"] or t["appeal_ok"]]
    ontime_rate = len(ontime) / len(tasks) if tasks else 0
    pace, ppace = eff / days, peff / pdays
    growth = (pace - ppace) / ppace if ppace else 0

    partner = rings.get(emp["id"])
    kudos_val = sum(0.3 if k["from_id"] == partner else 1.0 for k in kudos)
    help_val = sum(SIZE_W.get(h["size"] or "small", 1) * (h["rating"] or 3) / 5 for h in helps)
    help_raw = 100 * (0.5 * kudos_val + help_val) / months / HELP_NORM

    raw = {"output": 60 * eff / expected, "ontime": 100 * ontime_rate, "help": help_raw, "growth": 50 + 60 * growth}
    scores = {c: round(clamp(v)) for c, v in raw.items()}

    # ---------- İzah: hər bal haradan gəlir ----------
    explain = {c: [] for c in CATEGORIES}
    k_out = 60 / expected
    reasons = {"split": "hissələrə bölünüb, qrup bir tapşırıq sayıldı",
               "quick": f"özünə təyin edilib {QUICK_MIN} dəqiqədən tez bağlanıb, sayılmadı",
               "reopen": "2+ dəfə yenidən açılıb, yarı xal"}
    for t in sorted(tasks, key=lambda t: t["completed"], reverse=True):
        if t["id"] in split_ids:
            continue
        w, why = task_weight(t, split_ids)
        base = t["points"] * (0.6 + 0.1 * t["quality"])
        explain["output"].append({
            "label": t["title"], "day": t["completed"], "delta": round(k_out * w, 1),
            "lost": round(k_out * (base - w), 1) if why else 0, "why": reasons.get(why), "task_id": t["id"],
            "kind": "minus" if why else "plus", "appealed": bool(t["appeal_ok"])})
    by_id = {t["id"]: t for t in tasks}
    for s in splits:
        full = sum(by_id[i]["points"] * (0.6 + 0.1 * by_id[i]["quality"]) for i in s["ids"])
        explain["output"].insert(0, {
            "label": f"«{s['title']}»: {s['count']} hissə", "day": s["day"], "delta": round(k_out * 3, 1),
            "lost": round(k_out * (full - 3), 1), "kind": "minus", "task_id": s["ids"][0], "appealed": False,
            "why": f"hissələrə bölünüb, qrup bir orta tapşırıq kimi sayıldı (+{k_out * 3:.1f})"})
    per = 100 / len(tasks) if tasks else 0
    for t in sorted(tasks, key=lambda t: t["completed"], reverse=True):
        late = not (t["completed"] <= t["due"] or t["appeal_ok"])
        explain["ontime"].append({"label": t["title"], "day": t["completed"], "delta": 0 if late else round(per, 1),
                                  "lost": round(per, 1) if late else 0,
                                  "why": f"son tarix {t['due']}, gecikdi" if late else None,
                                  "kind": "minus" if late else "plus", "task_id": t["id"],
                                  "appealed": bool(t["appeal_ok"])})
    kh = 100 / months / HELP_NORM
    for h in helps:
        sw = SIZE_W.get(h["size"] or "small", 1)
        explain["help"].append({"label": f"Kömək: {h['title']} → {h['req_name']}", "day": h["done_day"],
                                "delta": round(kh * sw * (h["rating"] or 3) / 5, 1), "lost": 0,
                                "why": f"{SIZE_LABEL.get(h['size'], 'kiçik')} kömək, qiymət {h['rating']}/5",
                                "kind": "plus", "task_id": None})
    for k in kudos:
        ring = k["from_id"] == partner
        explain["help"].append({"label": f"Təşəkkür: {k['from_name']}", "day": k["day"],
                                "delta": round(kh * 0.5 * (0.3 if ring else 1), 1),
                                "lost": round(kh * 0.5 * 0.7, 1) if ring else 0,
                                "why": "qarşılıqlı təşəkkür dövrəsi, çəki 30%" if ring else k["message"],
                                "kind": "minus" if ring else "plus", "task_id": None})
    explain["growth"] = [
        {"label": "Keçən ay gündəlik temp", "day": None, "delta": round(ppace, 2), "kind": "info", "lost": 0,
         "why": "effektiv xal / iş günü", "task_id": None},
        {"label": "Bu ay gündəlik temp", "day": None, "delta": round(pace, 2), "kind": "info", "lost": 0,
         "why": "effektiv xal / iş günü", "task_id": None},
        {"label": "Dəyişmə", "day": None, "delta": round(100 * growth), "kind": "plus" if growth >= 0 else "minus",
         "lost": 0, "why": "bal = 50 + 0.6 × dəyişmə %", "task_id": None},
    ]
    formula = {
        "output": f"60 × effektiv xal ({eff:.1f}) / rol norması ({expected:.1f})",
        "ontime": f"vaxtında bitən {len(ontime)} / {len(tasks)} tapşırıq",
        "help": f"0.5 × təşəkkür ({kudos_val:.1f}) + təsdiqlənmiş kömək ({help_val:.1f})",
        "growth": f"50 + 60 × temp dəyişməsi ({100 * growth:+.0f}%)",
    }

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

    flags = []
    for s in splits:
        flags.append({"type": "split", "level": "warn", "title": "Tapşırığın hissələrə bölünməsi",
                      "text": f"{s['day']} tarixində «{s['title']}» {s['count']} kiçik hissə kimi bağlanıb. "
                              "Reytinqdə bir orta tapşırıq kimi sayıldı. Bu, real iş bölgüsü də ola bilər: işçi etiraz edə bilər."})
    quick = [t for t in tasks if is_quick(t)]
    if len(quick) >= 3:
        flags.append({"type": "quick", "level": "warn", "title": "Özünə təyin edib tez bağlama",
                      "text": f"{len(quick)} tapşırıq özünə təyin edilib və {QUICK_MIN} dəqiqədən tez bağlanıb. "
                              "Bu tapşırıqlar reytinqdə sayılmadı."})
    reop = [t for t in tasks if t["reopens"] >= 2 and not t["appeal_ok"]]
    if len(reop) >= 3:
        flags.append({"type": "reopen", "level": "warn", "title": "Tez-tez yenidən açılan işlər",
                      "text": f"{len(reop)} tapşırıq 2+ dəfə yenidən açılıb (keyfiyyət problemi). "
                              "Bu tapşırıqlar yarı xalla sayıldı."})
    if partner:
        pn = con.execute("SELECT name FROM employees WHERE id=?", (partner,)).fetchone()["name"]
        n = sum(1 for k in kudos if k["from_id"] == partner)
        flags.append({"type": "ring", "level": "warn", "title": "Qarşılıqlı təşəkkür dövrəsi",
                      "text": f"Alınan təşəkkürlərin çoxu ({n}) {pn}-dəndir, o da əvəzində eyni qədər alır. "
                              "Bu cütlüyün bir-birinə təşəkkürləri 30% çəki ilə sayıldı."})
    heavy = [(wk, w) for wk, w in sorted(weeks.items()) if w["hours"] > OVERWORK_WEEK_HOURS or w["late"] >= 3]
    if heavy:
        wk, w = heavy[-1]
        flags.append({"type": "burnout", "level": "care", "title": "Yorğunluq siqnalı",
                      "text": f"{wk} həftəsində {w['hours']:.0f} saat iş və {w['late']} gec çıxış "
                              f"(normal: həftədə {NORMAL_WEEK_HOURS} saat). Tövsiyə: iş yükünü bölüşdürmək. "
                              "Artıq saat reytinqə bal vermir."})

    return {
        "id": emp["id"], "name": emp["name"], "role": emp["role"], "team": emp["team"],
        "level": emp["level"], "color": emp["color"],
        "scores": scores, "raw": {c: round(v, 1) for c, v in raw.items()},
        "kpi": {"tasks": len(tasks), "points": sum(t["points"] for t in tasks),
                "ontime_pct": round(100 * ontime_rate), "kudos": len(kudos), "helps": len(helps),
                "growth_pct": round(100 * growth), "hours": round(total_hours),
                "avg_quality": round(sum(t["quality"] for t in tasks) / len(tasks), 1) if tasks else 0},
        "explain": explain, "formula": formula,
        "weeks": [{"week": k, "hours": round(v["hours"], 1), "late": v["late"], "points": v["points"]}
                  for k, v in sorted(weeks.items())],
        "kudos": [{"from": k["from_name"], "day": k["day"], "message": k["message"]} for k in kudos[:8]],
        "helps": [{"title": h["title"], "to": h["req_name"], "day": h["done_day"], "size": h["size"],
                   "rating": h["rating"]} for h in helps[:8]],
        "recent": [{"title": t["title"], "points": t["points"], "completed": t["completed"],
                    "due": t["due"], "ontime": t["completed"] <= t["due"], "quality": t["quality"],
                    "source": t["source"]} for t in sorted(tasks, key=lambda t: t["completed"], reverse=True)[:10]],
        "flags": flags,
    }


def all_stats(con: sqlite3.Connection, period: str) -> list[dict]:
    start, end = period_range(period)
    rings = ring_partners(con, start, end)
    emps = con.execute("SELECT * FROM employees ORDER BY id").fetchall()
    return [employee_stats(con, e, period, rings) for e in emps]


def leaderboard(stats: list[dict], category: str, team: str | None = None) -> list[dict]:
    rows = [s for s in stats if not team or s["team"] == team]
    rows = sorted(rows, key=lambda s: s["raw"][category], reverse=True)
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


def weekly_trend(con: sqlite3.Connection, period: str) -> dict:
    """Komandanın ay ərzində yığılan (kumulyativ) xalı, gün-gün: bu ay və keçən ay."""
    def series(p, upto=None):
        start, end = period_range(p)
        daily = [0] * 31
        for r in con.execute("SELECT completed, points FROM tasks WHERE completed BETWEEN ? AND ?",
                             (start.isoformat(), end.isoformat())):
            daily[date.fromisoformat(r["completed"]).day - 1] += r["points"]
        n = upto or end.day
        out, acc = [], 0
        for v in daily[:n]:
            acc += v
            out.append(acc)
        return out
    cur = series(period)
    prev = series(prev_period(period), 30)
    return {"labels": [str(d) for d in range(1, 31)], "cur": cur, "prev": prev}


def bonus_split(stats: list[dict], fund: float, weights: dict[str, float]) -> list[dict]:
    """Bonus fondunu çəkili bala görə bölür. 40-dan aşağı bal pay almır, artıq saat bal vermir."""
    tw = sum(weights.values()) or 1
    rows = []
    for s in stats:
        comp = sum(weights[c] * s["scores"][c] for c in CATEGORIES) / tw
        best = max(CATEGORIES, key=lambda c: weights[c] * s["scores"][c])
        rows.append({"id": s["id"], "name": s["name"], "role": s["role"], "team": s["team"], "color": s["color"],
                     "composite": round(comp, 1), "best": best, "best_score": s["scores"][best],
                     "scores": s["scores"], "flags": [f["type"] for f in s["flags"]]})
    base = sum(max(0, r["composite"] - 40) for r in rows) or 1
    for r in rows:
        share = max(0, r["composite"] - 40) / base
        r["share"] = round(100 * share, 1)
        r["amount"] = int(round(fund * share / 5) * 5)
    return sorted(rows, key=lambda r: r["composite"], reverse=True)
