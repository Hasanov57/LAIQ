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
from scoring import CATEGORIES, all_stats, employee_stats, hours_of, leaderboard, period_range, team_scores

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
    return {
        "boards": {c: leaderboard(stats, c, team) for c in CATEGORIES},
        "teams": team_scores(stats),
        "flags": [{"id": s["id"], "name": s["name"], "color": s["color"], **f} for s in stats for f in s["flags"]],
        "totals": {"employees": len(stats), "tasks": sum(s["kpi"]["tasks"] for s in stats),
                   "kudos": sum(s["kpi"]["kudos"] for s in stats),
                   "ontime": round(sum(s["kpi"]["ontime_pct"] for s in stats) / len(stats))},
    }


@app.get("/api/employee/{emp_id}")
def employee(emp_id: int, period: str | None = None):
    p = _period(period)
    with lock:
        s = employee_stats(con, _emp(emp_id), p)
        s["comments"] = [dict(r) for r in con.execute(
            "SELECT text, created FROM comments WHERE emp_id=? AND period=? ORDER BY id DESC", (emp_id, p))]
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
