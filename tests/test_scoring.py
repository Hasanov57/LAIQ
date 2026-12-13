import sqlite3
import db, scoring


def mem():
    db.DB_PATH = db.DB_PATH.parent / "test.db"
    con = db.connect()
    db.seed(con)
    return con


def test_seed_and_categories():
    con = mem()
    st = scoring.all_stats(con, "2026-12")
    assert len(st) == 12
    for s in st:
        assert set(s["scores"]) == set(scoring.CATEGORIES)
        assert all(0 <= v <= 100 for v in s["scores"].values())


def test_split_detected_and_capped():
    con = mem()
    tural = next(s for s in scoring.all_stats(con, "2026-12") if s["name"].startswith("Tural"))
    assert any(f["type"] == "split" for f in tural["flags"])


def test_burnout_flag():
    con = mem()
    kamran = next(s for s in scoring.all_stats(con, "2026-12") if s["name"].startswith("Kamran"))
    assert any(f["type"] == "burnout" for f in kamran["flags"])


def test_split_does_not_inflate():
    rows = [{"id": i, "title": "X – hissə %d" % i, "points": 1, "completed": "2026-12-09", "quality": 3} for i in range(9)]
    splits = scoring.detect_splitting(rows)
    assert len(splits) == 1
    assert scoring.effective_points(rows, splits) == 3


def test_leaderboard_sorted():
    con = mem()
    b = scoring.leaderboard(scoring.all_stats(con, "2026-12"), "growth")
    assert [r["rank"] for r in b] == list(range(1, 13))
    assert b[0]["score"] >= b[-1]["score"]


def test_template_summary_without_key(monkeypatch):
    import ai
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    con = mem()
    s = scoring.all_stats(con, "2026-12")[0]
    text, src = ai.employee_summary(s, "Dekabr 2026")
    assert src == "şablon" and s["name"].split()[0] in text
