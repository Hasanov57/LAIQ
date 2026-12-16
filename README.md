# LAIQ — demo

İşçilərin nəticələrini ölçən, kateqoriyalar üzrə reytinq quran və əməyi görünən edən AI platformasının işləyən demosu. Komanda Alt+F4.

## İşə salma (Windows)

Ən asan yol: **start.bat** faylına iki dəfə klikləyin. İlk dəfə paketləri quraşdırır, sonra brauzerdə `http://localhost:8010` açılır.

Və ya terminalda:

```
cd D:\laiq
pip install -r requirements.txt
python app.py
```

## Gemini-ni qoşmaq

1. https://aistudio.google.com/apikey ünvanından pulsuz API açarı alın.
2. `.env.example` faylının surətini çıxarıb adını `.env` edin.
3. İçinə yazın: `GEMINI_API_KEY=sizin_açarınız`
4. Serveri yenidən başladın. Yuxarı sağda «Gemini: …» yaşıl görünəcək.

Açar olmadan da demo işləyir: AI xülasə şablonla yazılır, AI köməkçi isə açar istəyir. Model adı köhnələrsə, `.env` faylında `GEMINI_MODEL=` ilə dəyişin.

## Demoda nə var

| Bölmə | Nə göstərir |
|---|---|
| Reytinq | 4 kateqoriya üzrə canlı reytinq, komanda müqayisəsi, ədalət siqnalları |
| İşçi profili | Kateqoriya balları, həftəlik nəticə və iş saatı, tapşırıqlar, təşəkkürlər, AI xülasə, işçinin şərhi |
| Ədalət mərkəzi | Tapşırıq parçalanması (Tural) və yorğunluq siqnalı (Kamran) |
| AI köməkçi | Rəhbər komanda haqqında sual verir, Gemini məlumata əsasən cavablayır |
| Məlumat əlavə et | Tapşırıq və ya təşəkkür əlavə edib reytinqin dəyişməsini canlı göstərmək |
| ƏMAS tabeli | İş vaxtı tabeli, CSV yükləmə (nümunə format) |

Yuxarıdakı **Görünüş** seçimi ilə işçi kimi baxa bilərsiniz: işçi öz nəticəsini görür, idarəetmə bölmələri gizlənir.

## Demo ssenarisi (2 dəqiqə)

1. **Reytinq → «Ən çox tamamlanan»:** Aysel 4-cü yerdədir. «Ən sürətli inkişaf»a keçin: 1-ci yerə qalxır.
2. **Aysel-ə klikləyin → «Xülasə yarat»:** AI Azərbaycan dilində xülasə yazır.
3. **Ədalət mərkəzi:** Tural bir tapşırığı 9 hissəyə bölüb, sistem bunu bir tapşırıq kimi sayır. Kamran həftədə 67 saat işləyib, sistem bunu tərif kimi yox, xəbərdarlıq kimi göstərir.
4. **Məlumat əlavə et → təşəkkür göndərin:** «Ən çox kömək edən» reytinqi dərhal dəyişir.
5. **Görünüş → İşçi: Aysel:** işçi öz məlumatını görür və şərh yazır.

Demo məlumatı uydurmadır. «Demonu sıfırla» düyməsi hər şeyi ilkin vəziyyətə qaytarır.

## Necə hesablanır

- **Ən çox tamamlanan:** keyfiyyətlə çəkilmiş tapşırıq xalı / rolun gözlənilən aylıq xalı. Dizayner və proqramçı fərqli normayla ölçülür.
- **Vaxtında:** son tarixə qədər bitən tapşırıqların payı.
- **Ən çox kömək edən:** həmkarların təşəkkür sayı.
- **Ən sürətli inkişaf:** cari ayın tempi keçən aya nisbətən.
- **Parçalanma:** eyni gün eyni adla 4+ kiçik tapşırıq bir orta tapşırıq kimi sayılır.
- **Yorğunluq:** həftədə 48 saatdan çox iş və ya 3+ gec çıxış (normal iş həftəsi 40 saat).

## Fayllar

```
app.py          server (FastAPI)
scoring.py      bal hesablama və ədalət yoxlamaları
ai.py           Gemini inteqrasiyası
db.py           SQLite və nümunə şirkət məlumatı
public/         interfeys (Vercel-də CDN-dən verilir)
tests/          testlər (python -m pytest -q tests)
```

## Vercel-də yerləşdirmə

1. https://vercel.com saytında GitHub ilə daxil olun, **Add New → Project** seçib bu repozitoriyanı import edin.
2. Framework avtomatik **FastAPI** kimi tanınır, əlavə ayar lazım deyil.
3. **Settings → Environment Variables** bölməsinə `GEMINI_API_KEY` əlavə edin, sonra yenidən deploy edin.

Vercel-də verilənlər bazası müvəqqəti qovluqda (`/tmp`) saxlanılır. Server bir müddət boş qalanda demo məlumatı ilkin vəziyyətə qayıdır. Təqdimat üçün bu kifayətdir, real istifadə üçün daimi verilənlər bazası lazım olacaq.


## Ədalət mühərriki (yeni)

- **Saxtakarlıq detektoru:** tapşırığı hissələrə bölmə, özünə təyin edib 15 dəqiqədən tez bağlama, 2+ dəfə yenidən açılan iş, qarşılıqlı təşəkkür dövrəsi.
- **Kömək birjası:** kömək sistemdə istənir, götürülür və kömək alan tərəfindən təsdiqlənir. Gemini köməyin ölçüsünü (kiçik, orta, böyük) qiymətləndirir. Yazışmalar oxunmur.
- **İzah olunan bal və etiraz:** profildə hər balın mənbəyi görünür, işçi səhv sayılan hadisəyə etiraz edir, rəhbər qəbul edəndə bal yenidən hesablanır.
- **Bonus simulyatoru:** fond və kateqoriya çəkiləri seçilir, bölgü izahla göstərilir.
- Gecə rejimi, sağ panelde bildirişlər və fəaliyyət lenti.
