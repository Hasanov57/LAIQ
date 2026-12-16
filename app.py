"""LAIQ demo serveri.

İşə salma:  python app.py   →  http://localhost:8010
Vercel-də bu fayl avtomatik FastAPI funksiyası kimi işləyir, public/ isə CDN-dən verilir.
"""
from __future__ import annotations

import csv
import io
import sys
import threading
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

import ai
import db
from scoring import (CATEGORIES, SIZE_LABEL, all_stats, bonus_split, employee_stats, hours_of, leaderboard,
                     period_range, ring_partners, team_scores, weekly_trend)

ROOT = Path(__file__).resolve().parent
con = db.connect()
db.ensure_seeded(con)
lock = threading.Lock()
PERIODS = {"2026-12": "Dekabr 2026", "2026-11": "Noyabr 2026"}

app = FastAPI(title="LAIQ demo")


def _emp(emp_id: int):
    e = con.execute("SELECT * FROM employees WHERE id=?", (emp_id,)).fetchone()
    if not e:
        raise HTTPException(404, "İşçi tapılmadı")
    return e


def _period(p: str | None) -> str:
    p = p or "2026-12"
    if p not in PERIODS:
        raise HTTPException(400, "Naməlum dövr")
    return p


@app.get("/")
def index():
    return FileResponse(ROOT / "public" / "index.html")


@app.get("/api/meta")
def meta():
    teams = [r[0] for r in con.execute("SELECT DISTINCT team FROM employees ORDER BY team")]
    emps = [dict(r) for r in con.execute("SELECT id,name,role,team,color FROM employees ORDER BY name")]
    return {"periods": PERIODS, "categories": CATEGORIES, "teams": teams, "employees": emps,
            "ai": ai.status(), "today": db.TODAY.isoformat()}


@app.get("/api/overview")
def overview(period: str | None = None, team: str | None = None):
    p = _period(period)
    with lock:
        stats = all_stats(con, p)
        trend = weekly_trend(con, p)
        helps = con.execute("SELECT COUNT(*) FROM help_requests WHERE status='done' AND done_day BETWEEN ? AND ?",
                            [d.isoformat() for d in period_range(p)]).fetchone()[0]
    rows = [s for s in stats if not team or s["team"] == team]
    naive = sorted(rows, key=lambda s: s["kpi"]["tasks"], reverse=True)
    return {
        "boards": {c: leaderboard(stats, c, team) for c in CATEGORIES},
        "naive": [{"id": s["id"], "name": s["name"], "role": s["role"], "color": s["color"], "tasks": s["kpi"]["tasks"],
                   "rank": i + 1, "laiq_rank": next(r["rank"] for r in leaderboard(stats, "output", team) if r["id"] == s["id"])}
                  for i, s in enumerate(naive)],
        "trend": trend,
        "composite": sorted([{"id": s["id"], "name": s["name"], "color": s["color"],
                              "score": round(sum(s["scores"].values()) / 4)} for s in rows],
                            key=lambda r: r["score"], reverse=True),
        "teams": team_scores(stats),
        "flags": [{"id": s["id"], "name": s["name"], "color": s["color"], **f} for s in stats for f in s["flags"]],
        "totals": {"employees": len(stats), "tasks": sum(s["kpi"]["tasks"] for s in stats),
                   "kudos": sum(s["kpi"]["kudos"] for s in stats), "helps": helps,
                   "ontime": round(sum(s["kpi"]["ontime_pct"] for s in stats) / len(stats))},
    }


@app.get("/api/employee/{emp_id}")
def employee(emp_id: int, period: str | None = None):
    p = _period(period)
    with lock:
        s = employee_stats(con, _emp(emp_id), p)
        s["comments"] = [dict(r) for r in con.execute(
            "SELECT text, created FROM comments WHERE emp_id=? AND period=? ORDER BY id DESC", (emp_id, p))]
        s["appeals"] = [dict(r) for r in con.execute(
            "SELECT * FROM appeals WHERE emp_id=? ORDER BY id DESC", (emp_id,))]
        row = con.execute("SELECT text, source FROM summaries WHERE emp_id=? AND period=?", (emp_id, p)).fetchone()
    s["summary"] = dict(row) if row else None
    return s


@app.post("/api/employee/{emp_id}/summary")
def summary(emp_id: int, period: str | None = None):
    p = _period(period)
    with lock:
        s = employee_stats(con, _emp(emp_id), p)
    text, source = ai.employee_summary(s, PERIODS[p])
    with lock:
        con.execute("INSERT OR REPLACE INTO summaries VALUES (?,?,?,?)", (emp_id, p, text, source))
        con.commit()
    return {"text": text, "source": source}


class Comment(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    period: str | None = None


@app.post("/api/employee/{emp_id}/comment")
def comment(emp_id: int, body: Comment):
    _emp(emp_id)
    with lock:
        con.execute("INSERT INTO comments(emp_id,period,text,created) VALUES (?,?,?,?)",
                    (emp_id, _period(body.period), body.text.strip(), datetime.now().isoformat(timespec="minutes")))
        con.commit()
    return {"ok": True}


class NewTask(BaseModel):
    emp_id: int
    title: str = Field(min_length=1, max_length=120)
    points: int = Field(ge=1, le=13)
    quality: int = Field(ge=1, le=5, default=4)
    ontime: bool = True


@app.post("/api/tasks")
def add_task(t: NewTask):
    _emp(t.emp_id)
    day = db.TODAY.isoformat()
    due = day if t.ontime else date.fromordinal(db.TODAY.toordinal() - 2).isoformat()
    with lock:
        con.execute("INSERT INTO tasks(emp_id,title,points,due,completed,quality,source) VALUES (?,?,?,?,?,?,?)",
                    (t.emp_id, t.title.strip(), t.points, due, day, t.quality, "Əl ilə"))
        con.execute("DELETE FROM summaries WHERE emp_id=?", (t.emp_id,))
        con.commit()
    return {"ok": True}


class Kudos(BaseModel):
    from_id: int
    to_id: int
    message: str = Field(min_length=1, max_length=300)


@app.post("/api/kudos")
def add_kudos(k: Kudos):
    if k.from_id == k.to_id:
        raise HTTPException(400, "Özünə təşəkkür yazmaq olmaz")
    _emp(k.from_id), _emp(k.to_id)
    with lock:
        con.execute("INSERT INTO kudos(from_id,to_id,day,message) VALUES (?,?,?,?)",
                    (k.from_id, k.to_id, db.TODAY.isoformat(), k.message.strip()))
        con.execute("DELETE FROM summaries WHERE emp_id=?", (k.to_id,))
        con.commit()
    return {"ok": True}


class Ask(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    period: str | None = None


@app.post("/api/ask")
def ask_ai(q: Ask):
    p = _period(q.period)
    with lock:
        stats = all_stats(con, p)
    text, source = ai.ask(q.question, stats, PERIODS[p])
    return {"text": text, "source": source}


# ---------------- Kömək birjası ----------------
HELP_Q = ("SELECT h.*, r.name AS req_name, r.color AS req_color, r.team AS team, hp.name AS helper_name, "
          "hp.color AS helper_color FROM help_requests h JOIN employees r ON r.id=h.requester_id "
          "LEFT JOIN employees hp ON hp.id=h.helper_id ")


@app.get("/api/help")
def help_list():
    with lock:
        active = [dict(r) for r in con.execute(HELP_Q + "WHERE status!='done' ORDER BY h.id DESC")]
        done = [dict(r) for r in con.execute(HELP_Q + "WHERE status='done' ORDER BY done_day DESC, h.id DESC LIMIT 12")]
        top = [dict(r) for r in con.execute(
            "SELECT e.id, e.name, e.color, COUNT(*) n FROM help_requests h JOIN employees e ON e.id=h.helper_id "
            "WHERE status='done' AND done_day>='2026-12-01' GROUP BY e.id ORDER BY n DESC LIMIT 5")]
    return {"active": active, "done": done, "top": top, "sizes": SIZE_LABEL}


class HelpNew(BaseModel):
    requester_id: int
    title: str = Field(min_length=3, max_length=120)
    details: str = Field(default="", max_length=600)


@app.post("/api/help")
def help_new(h: HelpNew):
    _emp(h.requester_id)
    with lock:
        cur = con.execute("INSERT INTO help_requests(requester_id,title,details,created,status) VALUES (?,?,?,?,?)",
                          (h.requester_id, h.title.strip(), h.details.strip(),
                           f"{db.TODAY.isoformat()} {datetime.now():%H:%M}", "open"))
        con.commit()
    return {"id": cur.lastrowid}


class HelpTake(BaseModel):
    helper_id: int


@app.post("/api/help/{hid}/take")
def help_take(hid: int, b: HelpTake):
    _emp(b.helper_id)
    with lock:
        r = con.execute("SELECT * FROM help_requests WHERE id=?", (hid,)).fetchone()
        if not r or r["status"] != "open":
            raise HTTPException(400, "Bu sorğu artıq götürülüb")
        if r["requester_id"] == b.helper_id:
            raise HTTPException(400, "Öz sorğunu özün götürə bilməzsən")
        con.execute("UPDATE help_requests SET helper_id=?, status='taken' WHERE id=?", (b.helper_id, hid))
        con.commit()
    return {"ok": True}


class HelpConfirm(BaseModel):
    rating: int = Field(ge=1, le=5)


@app.post("/api/help/{hid}/confirm")
def help_confirm(hid: int, b: HelpConfirm):
    with lock:
        r = con.execute("SELECT * FROM help_requests WHERE id=?", (hid,)).fetchone()
    if not r or r["status"] != "taken":
        raise HTTPException(400, "Təsdiq üçün kimsə əvvəlcə sorğunu götürməlidir")
    size, reason, source = ai.classify_help(r["title"], r["details"] or "")
    with lock:
        con.execute("UPDATE help_requests SET status='done', rating=?, size=?, size_reason=?, size_source=?, done_day=? "
                    "WHERE id=?", (b.rating, size, reason, source, db.TODAY.isoformat(), hid))
        con.execute("DELETE FROM summaries WHERE emp_id=?", (r["helper_id"],))
        con.commit()
    return {"size": size, "size_label": SIZE_LABEL[size], "reason": reason, "source": source}


# ---------------- Etirazlar ----------------
class AppealNew(BaseModel):
    emp_id: int
    task_id: int
    reason: str = Field(min_length=3, max_length=500)


@app.post("/api/appeals")
def appeal_new(a: AppealNew):
    _emp(a.emp_id)
    with lock:
        t = con.execute("SELECT * FROM tasks WHERE id=? AND emp_id=?", (a.task_id, a.emp_id)).fetchone()
        if not t:
            raise HTTPException(404, "Tapşırıq tapılmadı")
        if con.execute("SELECT 1 FROM appeals WHERE task_id=? AND status='open'", (a.task_id,)).fetchone():
            raise HTTPException(400, "Bu tapşırıq üzrə açıq etiraz artıq var")
        cur = con.execute("INSERT INTO appeals(emp_id,task_id,label,reason,status,created) VALUES (?,?,?,?,?,?)",
                          (a.emp_id, a.task_id, t["title"], a.reason.strip(), "open",
                           f"{db.TODAY.isoformat()} {datetime.now():%H:%M}"))
        con.commit()
    return {"id": cur.lastrowid}


@app.get("/api/appeals")
def appeals():
    with lock:
        rows = [dict(r) for r in con.execute(
            "SELECT a.*, e.name, e.color, e.role FROM appeals a JOIN employees e ON e.id=a.emp_id ORDER BY a.id DESC")]
    return {"appeals": rows}


class AppealDecision(BaseModel):
    accept: bool
    note: str = Field(default="", max_length=300)


@app.post("/api/appeals/{aid}")
def appeal_decide(aid: int, d: AppealDecision):
    with lock:
        a = con.execute("SELECT * FROM appeals WHERE id=?", (aid,)).fetchone()
        if not a or a["status"] != "open":
            raise HTTPException(400, "Etiraz artıq həll olunub")
        con.execute("UPDATE appeals SET status=?, note=? WHERE id=?",
                    ("accepted" if d.accept else "rejected", d.note.strip(), aid))
        if d.accept:
            t = con.execute("SELECT * FROM tasks WHERE id=?", (a["task_id"],)).fetchone()
            if "–" in t["title"]:  # parçalanmış qrup: bütün hissələr birlikdə bərpa olunur
                base = t["title"].split("–")[0].strip()
                con.execute("UPDATE tasks SET appeal_ok=1 WHERE emp_id=? AND completed=? AND title LIKE ?",
                            (t["emp_id"], t["completed"], base + " –%"))
            else:
                con.execute("UPDATE tasks SET appeal_ok=1 WHERE id=?", (a["task_id"],))
            con.execute("DELETE FROM summaries WHERE emp_id=?", (a["emp_id"],))
        con.commit()
    return {"ok": True}


# ---------------- Bonus simulyatoru ----------------
@app.get("/api/bonus")
def bonus(fund: float = 5000, output: float = 35, ontime: float = 25, help: float = 25, growth: float = 15,
          period: str | None = None, team: str | None = None):
    p = _period(period)
    if not 0 < fund <= 10_000_000:
        raise HTTPException(400, "Fond məbləği düzgün deyil")
    with lock:
        stats = [s for s in all_stats(con, p) if not team or s["team"] == team]
    w = {"output": output, "ontime": ontime, "help": help, "growth": growth}
    return {"rows": bonus_split(stats, fund, w), "fund": fund, "weights": w}


# ---------------- Fəaliyyət lenti (sağ panel) ----------------
@app.get("/api/feed")
def feed(period: str | None = None):
    p = _period(period)
    with lock:
        stats = all_stats(con, p)
        helps = [dict(r) for r in con.execute(HELP_Q + "WHERE status='done' ORDER BY done_day DESC, h.id DESC LIMIT 4")]
        opens = [dict(r) for r in con.execute(HELP_Q + "WHERE status!='done' ORDER BY h.id DESC LIMIT 3")]
        apps = [dict(r) for r in con.execute(
            "SELECT a.*, e.name, e.color FROM appeals a JOIN employees e ON e.id=a.emp_id ORDER BY a.id DESC LIMIT 3")]
    notes = [{"kind": f["type"], "title": f["title"], "who": s["name"], "color": s["color"], "id": s["id"]}
             for s in stats for f in s["flags"]]
    return {"notes": notes, "helps": helps, "opens": opens, "appeals": apps}


@app.get("/api/emas.csv")
def emas(period: str | None = None):
    """İş vaxtının uçot tabeli (nümunə format, ƏMAS-a yükləmək üçün uyğunlaşdırıla bilər)."""
    p = _period(period)
    start, end = period_range(p)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Işçi", "Vəzifə", "Komanda", "İş günləri", "Cəmi saat", "Normadan artıq saat", "Gec çıxış (21:00+)"])
    with lock:
        for e in con.execute("SELECT * FROM employees ORDER BY name"):
            rows = con.execute("SELECT * FROM attendance WHERE emp_id=? AND day BETWEEN ? AND ?",
                               (e["id"], start.isoformat(), end.isoformat())).fetchall()
            hrs = sum(hours_of(r) for r in rows)
            w.writerow([e["name"], e["role"], e["team"], len(rows), round(hrs, 1),
                        round(max(0, hrs - 8 * len(rows)), 1), sum(int(r["check_out"][:2]) >= 21 for r in rows)])
    data = "﻿" + out.getvalue()  # Excel Azərbaycan hərflərini düzgün göstərsin
    return StreamingResponse(iter([data]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="LAIQ_tabel_{p}.csv"'})


@app.post("/api/reset")
def reset():
    with lock:
        db.seed(con)
    return {"ok": True}


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    import uvicorn
    st = ai.status()
    print("\n  LAIQ demo işləyir:  http://localhost:8010")
    print(f"  Gemini: {'qoşulub (' + st['model'] + ')' if st['enabled'] else 'açar yoxdur, şablon rejimi (.env faylına GEMINI_API_KEY yazın)'}\n")
    uvicorn.run(app, host="127.0.0.1", port=8010, log_level="warning")
