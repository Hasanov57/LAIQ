"""Gemini ilə AI funksiyaları. Açar yoxdursa, şablon əsaslı xülasə işləyir ki, demo dayanmasın."""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load_env() -> None:
    """.env faylını oxuyur (əlavə paket lazım deyil)."""
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()

SYSTEM = (
    "Sən LAIQ platformasının AI köməkçisisən. LAIQ işçilərin nəticələrini ölçür, ekran, klaviatura, kamera və "
    "şəxsi mesajları izləmir. Həmişə Azərbaycan dilində, səmimi və konstruktiv yaz. Yalnız verilən məlumatdakı "
    "rəqəmlərdən istifadə et, uydurma. İşçini başqaları ilə alçaldıcı şəkildə müqayisə etmə. Yorğunluq siqnalı varsa, "
    "onu tərif kimi yox, qayğı kimi təqdim et."
)


def _key() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


def models() -> list[str]:
    first = os.environ.get("GEMINI_MODEL", "").strip()
    chain = [first] if first else []
    fallback = ("gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-flash-latest", "gemini-3.5-flash")
    return chain + [m for m in fallback if m != first]


def status() -> dict:
    return {"enabled": bool(_key()), "model": models()[0]}


def _generate(prompt: str) -> tuple[str, str]:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=_key())
    errors = []
    for m in models():
        try:
            r = client.models.generate_content(
                model=m, contents=prompt,
                config=types.GenerateContentConfig(system_instruction=SYSTEM, temperature=0.5))
            if r.text:
                return r.text.strip(), m
        except Exception as e:  # model adı köhnəlib və ya limit: növbətini sına
            errors.append(f"{m}: {str(e)[:160]}")
    raise RuntimeError("Gemini cavab vermədi — " + " | ".join(errors))


def _brief(s: dict) -> dict:
    return {k: s[k] for k in ("name", "role", "team", "level", "scores", "kpi", "flags")} | {
        "kudos_examples": [k["message"] for k in s["kudos"][:3]],
        "weeks": s["weeks"],
    }


def employee_summary(s: dict, period: str) -> tuple[str, str]:
    """(mətn, mənbə). Mənbə: model adı və ya 'şablon'."""
    if _key():
        prompt = (
            f"Aşağıdakı məlumat {s['name']} adlı işçinin {period} dövrü üzrə LAIQ nəticələridir.\n"
            "Ona birbaşa müraciət edərək (sən) 5–6 cümləlik həftəlik xülasə yaz: 1) ən güclü tərəfi, "
            "2) rəqəmlərlə nəticəsi, 3) həmkarlarının təşəkkürü, 4) bir konkret növbəti addım. "
            "Ədalət siqnalı varsa, nəzakətlə qeyd et. Kateqoriya balları 0–100 arasıdır.\n\n"
            + json.dumps(_brief(s), ensure_ascii=False))
        try:
            return _generate(prompt)
        except Exception as e:
            return template_summary(s) + f"\n\n(Qeyd: Gemini əlçatan olmadı, şablon xülasə göstərilir. {e})", "şablon"
    return template_summary(s), "şablon"


def template_summary(s: dict) -> str:
    k, sc = s["kpi"], s["scores"]
    names = {"output": "tamamlanan iş", "ontime": "vaxtında bitirmə", "help": "komandaya kömək", "growth": "inkişaf"}
    best = max(sc, key=sc.get)
    first = s["name"].split()[0]
    parts = [f"{first}, bu dövrdə ən güclü tərəfin {names[best]} oldu ({sc[best]}/100)."]
    parts.append(f"{k['tasks']} tapşırıq tamamladın, onların {k['ontime_pct']}%-i vaxtında bitdi.")
    if k["growth_pct"] > 5:
        parts.append(f"Keçən aya nisbətən tempin {k['growth_pct']}% artıb.")
    elif k["growth_pct"] < -5:
        parts.append(f"Keçən aya nisbətən tempin {abs(k['growth_pct'])}% azalıb, bunun səbəbini rəhbərinlə müzakirə et.")
    if k["kudos"]:
        parts.append(f"Həmkarların sənə {k['kudos']} dəfə təşəkkür yazıb.")
    if any(f["type"] == "burnout" for f in s["flags"]):
        parts.append("Son həftələrdə iş saatın normadan çoxdur. İstirahət də nəticənin bir hissəsidir.")
    weakest = min(sc, key=sc.get)
    parts.append(f"Növbəti addım: «{names[weakest]}» sahəsinə diqqət et.")
    return " ".join(parts)


def ask(question: str, stats: list[dict], period: str) -> tuple[str, str]:
    if not _key():
        return ("AI köməkçi üçün Gemini API açarı lazımdır. Qovluqdakı .env faylına GEMINI_API_KEY=... yazın "
                "və serveri yenidən başladın."), "şablon"
    data = [_brief(s) for s in stats]
    prompt = (f"Sən rəhbərə kömək edən analitiksən. Dövr: {period}. Komanda məlumatı JSON-dadır. "
              "Sualı qısa, rəqəmlərlə və ədalətli cavabla. İşçi haqqında qərar verməyi rəhbərə burax, "
              "sən yalnız məlumatı izah et.\n\nMƏLUMAT:\n" + json.dumps(data, ensure_ascii=False) +
              f"\n\nSUAL: {question}")
    try:
        return _generate(prompt)
    except Exception as e:
        return f"Gemini cavab vermədi: {e}", "xəta"


HELP_KEYWORDS_LARGE = ("prod", "gecə", "deploy", "bütün gün", "təcili", "server", "demo", "müştəri görüşü", "500")
HELP_KEYWORDS_SMALL = ("qısa", "sual", "rəy", "konflikt", "məsləhət", "formula", "baxış")


def classify_help(title: str, details: str) -> tuple[str, str, str]:
    """Köməyin ölçüsü: (small|medium|large, səbəb, mənbə). Yalnız işçinin özünün yazdığı mətn oxunur."""
    if _key():
        prompt = ("Aşağıda bir işçinin həmkarından istədiyi və aldığı kömək təsvir olunub. Köməyin ölçüsünü qiymətləndir: "
                  "small (15–30 dəqiqə, sual və ya qısa rəy), medium (1–3 saat), large (yarım gün və ya daha çox, "
                  "kritik problem). Yalnız JSON qaytar: {\"size\": \"small|medium|large\", \"reason\": \"bir qısa cümlə\"}.\n\n"
                  f"Başlıq: {title}\nTəsvir: {details}")
        try:
            text, model = _generate(prompt)
            text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            data = json.loads(text[text.find("{"): text.rfind("}") + 1])
            if data.get("size") in ("small", "medium", "large"):
                return data["size"], str(data.get("reason", ""))[:200], model
        except Exception:
            pass
    low = f"{title} {details}".lower()
    if any(k in low for k in HELP_KEYWORDS_LARGE):
        return "large", "Kritik və ya uzun iş əlamətləri var (şablon qiymətləndirmə).", "şablon"
    if any(k in low for k in HELP_KEYWORDS_SMALL) or len(low) < 60:
        return "small", "Qısa sual və ya rəy kimi görünür (şablon qiymətləndirmə).", "şablon"
    return "medium", "Orta həcmli kömək kimi görünür (şablon qiymətləndirmə).", "şablon"
