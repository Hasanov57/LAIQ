"""SQLite verilənlər bazası və nümunə şirkət məlumatı (demo üçün)."""
from __future__ import annotations

import os
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

# Vercel-də yalnız /tmp yazıla biləndir: demo məlumatı hər soyuq başlanğıcda yenidən yaradılır.
DB_PATH = Path("/tmp/laiq2.db") if os.environ.get("VERCEL") else Path(__file__).resolve().parent / "data" / "laiq2.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS employees(
  id INTEGER PRIMARY KEY, name TEXT, role TEXT, team TEXT, level TEXT, color TEXT);
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY, emp_id INTEGER, title TEXT, points INTEGER,
  due TEXT, completed TEXT, quality INTEGER, source TEXT,
  opened TEXT, closed_at TEXT, reopens INTEGER DEFAULT 0, self_assigned INTEGER DEFAULT 0,
  appeal_ok INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS kudos(
  id INTEGER PRIMARY KEY, from_id INTEGER, to_id INTEGER, day TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS attendance(
  emp_id INTEGER, day TEXT, check_in TEXT, check_out TEXT);
CREATE TABLE IF NOT EXISTS comments(
  id INTEGER PRIMARY KEY, emp_id INTEGER, period TEXT, text TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS help_requests(
  id INTEGER PRIMARY KEY, requester_id INTEGER, helper_id INTEGER, title TEXT, details TEXT,
  created TEXT, status TEXT, rating INTEGER, size TEXT, size_reason TEXT, size_source TEXT, done_day TEXT);
CREATE TABLE IF NOT EXISTS appeals(
  id INTEGER PRIMARY KEY, emp_id INTEGER, task_id INTEGER, label TEXT, reason TEXT,
  status TEXT, created TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS summaries(
  emp_id INTEGER, period TEXT, text TEXT, source TEXT, PRIMARY KEY(emp_id, period));
"""

# Hər rolun ayda gözlənilən tapşırıq xalı (story point). Rollar arası ədalət üçün.
ROLE_EXPECT = {
    "Frontend": 30, "Backend": 32, "Dizayn": 22, "QA": 26, "Analitika": 22,
    "Satış meneceri": 28, "Müştəri dəstəyi": 40, "Marketinq": 24,
}

EMPLOYEES = [
    # id, ad, rol, komanda, səviyyə, rəng, profil
    (1, "Aysel Məmmədova", "Frontend", "Məhsul", "Junior", "#FF5B2E", "grower"),
    (2, "Rəşad Quliyev", "Backend", "Məhsul", "Senior", "#145C46", "star"),
    (3, "Nigar Həsənli", "Dizayn", "Məhsul", "Mid", "#7C6A4E", "helper"),
    (4, "Elvin Səfərov", "QA", "Məhsul", "Mid", "#3D5A80", "punctual"),
    (5, "Leyla Abbasova", "Analitika", "Məhsul", "Mid", "#8E4E6B", "steady"),
    (6, "Tural Rzayev", "Backend", "Məhsul", "Junior", "#5C7457", "gamer"),
    (7, "Kamran Əliyev", "Satış meneceri", "Satış", "Senior", "#B5651D", "overwork"),
    (8, "Günel İsmayılova", "Satış meneceri", "Satış", "Mid", "#2E6F95", "steady"),
    (9, "Orxan Novruzov", "Müştəri dəstəyi", "Satış", "Junior", "#6B4E9B", "helper"),
    (10, "Səbinə Kərimova", "Marketinq", "Satış", "Mid", "#A23E48", "star"),
    (11, "Murad Hüseynov", "Müştəri dəstəyi", "Satış", "Mid", "#4F6D7A", "slow"),
    (12, "Lalə Cəfərova", "Satış meneceri", "Satış", "Junior", "#C08B2C", "grower"),
]

TITLES = {
    "Frontend": ["Səbət səhifəsi", "Profil formu", "Mobil menyu", "Ödəniş ekranı", "Bildiriş paneli", "Axtarış filtri"],
    "Backend": ["API: sifarişlər", "Ödəniş inteqrasiyası", "Keş qatı", "Hesabat endpointi", "Auth yeniləməsi", "Növbə xidməti"],
    "Dizayn": ["Onboarding ekranları", "İkon dəsti", "Landing səhifə", "Dizayn sistemi: düymələr", "Banner seriyası"],
    "QA": ["Regressiya testi", "Ödəniş test ssenariləri", "Mobil test", "Avtomat testlər", "Bug triage"],
    "Analitika": ["Satış hesabatı", "Kohort analizi", "KPI paneli", "A/B test nəticəsi", "Churn modeli"],
    "Satış meneceri": ["Müştəri görüşü", "Təklif hazırlığı", "Müqavilə bağlanışı", "Yeni lead emalı", "Tender sənədi"],
    "Müştəri dəstəyi": ["Müraciət emalı", "Şikayət həlli", "Bilik bazası məqaləsi", "Zəng növbəsi", "VIP müştəri sorğusu"],
    "Marketinq": ["Kampaniya planı", "Sosial media seriyası", "E-poçt kampaniyası", "Bazar araşdırması", "Tədbir hazırlığı"],
}

KUDOS_MSG = [
    "Deploy zamanı köməyin üçün təşəkkür!", "Dizayn rəyin çox faydalı oldu.",
    "Gecikən hesabatı birlikdə bitirdik, sağ ol.", "Yeni işçiyə sistemi öyrətdiyin üçün təşəkkür.",
    "Müştəri ilə çətin görüşdə dəstək oldun.", "Testlər sayəsində böyük səhvdən qorunduq.",
]

PROFILES = {
    # (əvvəlki ay tempi, cari ay tempi, vaxtında ehtimalı, keyfiyyət, təşəkkür çəkisi, iş saatı)
    "grower":   (0.65, 1.15, 0.75, 4, 1.0, (9, 18)),
    "star":     (1.25, 1.30, 0.88, 5, 1.0, (9, 18)),
    "helper":   (0.95, 1.00, 0.80, 5, 3.0, (9, 18)),
    "punctual": (0.95, 1.00, 0.99, 4, 1.0, (9, 18)),
    "steady":   (1.00, 1.00, 0.82, 4, 1.0, (9, 18)),
    "gamer":    (0.80, 0.85, 0.70, 3, 0.5, (9, 18)),
    "overwork": (1.20, 1.35, 0.78, 4, 1.0, (8, 22)),
    "slow":     (0.80, 0.70, 0.60, 3, 0.7, (10, 18)),
}

TODAY = date(2026, 12, 12)  # demo üçün sabit "bu gün"


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def workdays(start: date, end: date) -> list[date]:
    d, out = start, []
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def seed(con: sqlite3.Connection) -> None:
    rng = random.Random(42)
    for t in ("employees", "tasks", "kudos", "attendance", "comments", "summaries", "help_requests", "appeals"):
        con.execute(f"DELETE FROM {t}")
    for e in EMPLOYEES:
        con.execute("INSERT INTO employees VALUES (?,?,?,?,?,?)", e[:6])

    periods = [(date(2026, 11, 1), date(2026, 11, 30), 0), (date(2026, 12, 1), TODAY, 1)]
    for eid, name, role, team, level, color, prof in EMPLOYEES:
        pace_prev, pace_cur, ontime, qual, kud_w, hours = PROFILES[prof]
        for start, end, idx in periods:
            days = workdays(start, end)
            target = ROLE_EXPECT[role] * (pace_cur if idx else pace_prev) * len(days) / 21
            got = 0
            while got < target:
                day = rng.choice(days)
                pts = rng.choice([1, 1, 2, 2, 2, 3, 3, 5])
                late = rng.random() > ontime
                due = day + timedelta(days=-rng.randint(1, 3) if late else rng.randint(0, 3))
                q = max(1, min(5, qual + rng.choice([-1, 0, 0, 0, 1])))
                opened = day - timedelta(days=rng.randint(1, 4))
                reop = 0
                if prof == "slow" and idx == 1 and rng.random() < 0.6:
                    reop = rng.choice([2, 3])
                elif rng.random() < 0.04:
                    reop = 1
                add_task(con, eid, rng.choice(TITLES[role]), pts, due, day, q,
                         rng.choice(["Jira", "Jira", "Trello", "Bitrix24"]),
                         f"{opened.isoformat()} 10:{rng.randint(0, 59):02d}",
                         f"{day.isoformat()} {rng.randint(11, 17)}:{rng.randint(0, 59):02d}",
                         reop, int(rng.random() < 0.3))
                got += pts
            if prof == "slow" and idx == 1:
                # Keyfiyyət problemi: bir neçə iş dəfələrlə geri qaytarılıb
                con.execute("UPDATE tasks SET reopens=3 WHERE id IN (SELECT id FROM tasks WHERE emp_id=? AND completed>=? "
                            "ORDER BY id LIMIT 4)", (eid, start.isoformat()))
            if prof == "gamer" and idx == 1:
                # Bir böyük tapşırıq 9 kiçik hissəyə bölünüb eyni gün bağlanıb
                gd = days[-3]
                for k in range(1, 10):
                    add_task(con, eid, f"Hesabat endpointi – hissə {k}", 1, gd, gd, 3, "Jira",
                             f"{gd.isoformat()} 15:{k:02d}", f"{gd.isoformat()} 15:{k + 20:02d}", 0, 1)
                # Özünə təyin edib bir neçə dəqiqəyə bağlanan "tez" tapşırıqlar
                for k, qd in enumerate(days[-8:-2], 1):
                    add_task(con, eid, f"Kiçik düzəliş #{k}", 2, qd, qd, 3, "Jira",
                             f"{qd.isoformat()} 14:0{k}", f"{qd.isoformat()} 14:{k + 5:02d}", 0, 1)
            for d in days:
                cin, cout = hours
                if prof == "overwork" and d.weekday() < 5 and rng.random() < 0.8:
                    cout = rng.choice([21, 22, 23])
                ci = f"{cin:02d}:{rng.randint(0, 20):02d}"
                co = f"{cout:02d}:{rng.randint(0, 45):02d}"
                con.execute("INSERT INTO attendance VALUES (?,?,?,?)", (eid, d.isoformat(), ci, co))
            n_kudos = round(rng.randint(4, 9) * kud_w * (len(days) / 21))
            for _ in range(n_kudos):
                frm = rng.choice([x[0] for x in EMPLOYEES if x[0] != eid and x[3] == team and {x[0], eid} != RING])
                con.execute("INSERT INTO kudos(from_id,to_id,day,message) VALUES (?,?,?,?)",
                            (frm, eid, rng.choice(days).isoformat(), rng.choice(KUDOS_MSG)))
            if eid in RING and idx == 1:
                # Qarşılıqlı təşəkkür dövrəsi: iki nəfər bir-birinə tez-tez təşəkkür yazır
                other = (RING - {eid}).pop()
                for _ in range(6):
                    con.execute("INSERT INTO kudos(from_id,to_id,day,message) VALUES (?,?,?,?)",
                                (other, eid, rng.choice(days).isoformat(), rng.choice(["Təşəkkürlər!", "Super iş!", "Sağ ol!"])))
    seed_help(con, rng)
    con.commit()


def add_task(con, eid, title, pts, due, day, q, source, opened, closed_at, reopens, self_assigned):
    con.execute("INSERT INTO tasks(emp_id,title,points,due,completed,quality,source,opened,closed_at,reopens,"
                "self_assigned) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (eid, title, pts, due.isoformat(), day.isoformat(), q, source, opened, closed_at, reopens, self_assigned))


HELP_TOPICS = [
    ("Ödəniş API-də 500 xətası", "Prod-da ödəniş zamanı 500 qayıdır, loglara birlikdə baxmaq lazımdır.", "large"),
    ("Figma komponentlərinin quruluşu", "Yeni ekran üçün komponentləri necə qurmaq olar, qısa məsləhət.", "small"),
    ("Mürəkkəb müştəri şikayəti", "VIP müştəri iki həftədir problemi həll olunmadığını deyir, birlikdə zəng edək.", "medium"),
    ("SQL sorğusu çox yavaşdır", "Hesabat sorğusu 40 saniyə çəkir, indekslərə baxmaq lazımdır.", "medium"),
    ("Tender sənədinin yoxlanması", "Sabah təhvil verilməli tender sənədini oxuyub səhvləri göstərmək.", "medium"),
    ("Yeni işçiyə CRM öyrətmək", "Yeni gələn həmkara CRM-də lead emalını göstərmək.", "medium"),
    ("Git konflikti", "Merge zamanı konflikt yarandı, həllinə kömək.", "small"),
    ("Kampaniya mətninə rəy", "Sosial media mətninə qısa rəy lazımdır.", "small"),
    ("Deploy gecəsi dəstək", "Gecə buraxılışında test və geri qaytarma planı ilə kömək.", "large"),
    ("Excel modelində formula xətası", "Satış proqnozu cədvəlində formula səhv hesablayır.", "small"),
    ("Mobil versiyada dizayn sınır", "Kiçik ekranlarda kartlar üst-üstə düşür.", "medium"),
    ("Müştəri üçün demo hazırlığı", "Sabahkı müştəri görüşü üçün demo ssenarisi və təqdimat.", "large"),
]
# Kömək edənlər (çəki): Nigar və Orxan komandanın "yapışqanı"dır
HELPERS = {3: 6, 9: 5, 2: 3, 5: 2, 4: 2, 1: 1, 10: 1, 8: 1, 7: 1}
RING = {8, 12}
SIZE_W = {"small": 1, "medium": 2, "large": 4}


def seed_help(con, rng) -> None:
    team = {e[0]: e[3] for e in EMPLOYEES}
    dec = workdays(date(2026, 12, 1), TODAY)
    nov = workdays(date(2026, 11, 1), date(2026, 11, 30))
    for days, scale in ((nov, 0.6), (dec, 1.0)):
        for helper, w in HELPERS.items():
            for _ in range(max(1, round(w * scale))):
                req = rng.choice([e[0] for e in EMPLOYEES if e[0] != helper and team[e[0]] == team[helper]])
                title, details, size = rng.choice(HELP_TOPICS)
                d = rng.choice(days)
                con.execute("INSERT INTO help_requests(requester_id,helper_id,title,details,created,status,rating,size,"
                            "size_reason,size_source,done_day) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (req, helper, title, details, f"{d.isoformat()} 10:00", "done",
                             rng.choice([4, 5, 5]) if helper in (3, 9) else rng.choice([3, 4, 5]), size,
                             "Nümunə məlumat", "nümunə", d.isoformat()))
    # Açıq və icrada olan sorğular (demo üçün)
    for req, helper, (title, details, _) in ((1, None, HELP_TOPICS[0]), (11, None, HELP_TOPICS[2]),
                                             (6, None, HELP_TOPICS[3]), (12, 8, HELP_TOPICS[4])):
        con.execute("INSERT INTO help_requests(requester_id,helper_id,title,details,created,status) VALUES (?,?,?,?,?,?)",
                    (req, helper, title, details, f"{TODAY.isoformat()} 09:30", "taken" if helper else "open"))


def ensure_seeded(con: sqlite3.Connection) -> None:
    if con.execute("SELECT COUNT(*) FROM employees").fetchone()[0] == 0:
        seed(con)
