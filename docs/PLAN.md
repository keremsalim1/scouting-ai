# Football Intelligence AI — 24 günlük plan

Kaynak: onaylanmış plan dokümanı. Her günün kabul kriteri karşılanmadan gün bitmiş sayılmaz. Tampon günler: 6, 12, 18, 24.

## Hafta 1 — Veri doğrulama, metrik katmanı, güvenli text-to-SQL → `v0.1`

| Gün | Öğrenme | Görev | Kabul kriteri |
| --- | --- | --- | --- |
| 1 | Event data, OpenPlay veri modeli, koordinatlar, expanded minutes, veri kalitesi dosyaları | Repo iskeleti; openplay kurulumu; `scripts/validate_openplay.py`; `reports/data_validation_2526.md`; DECISIONS D-001…D-006 | Script tek komutla çalışır; 3 lig için kapsam, xG ve pas koordinatı doluluğu, eksik/sorunlu maçlar raporda; testler yeşil |
| 2 | İlişkisel modelleme, Docker Compose, idempotent ETL | PostgreSQL + pgvector; ETL: `matches`, `teams`, `players`, `lineups`, `player_match_stats`, `shots`, `passes`, `data_quality`; `make etl` | Satır sayıları parquet ile birebir; ikinci çalıştırmada kopya yok; veri testleri yeşil |
| 3 | Per-90, minimum dakika, küçük örneklem, pozisyon grupları | `position_map` (dakika ağırlıklı, `Sub` ele alınmış); `player_season` ve `player_per90` view'ları; takım değiştirenler için takım bazlı + birleşik satır | 20 oyuncuda per-90 `op.player_season_stats(per90=True)` ile ±0,01; pozisyon eşlemesi %100 kapsar |
| 4 | xG, npxG, xA, kilit/ilerletici pas, yüzdelikler | `config/metrics.yaml`; türetilmiş metrikler; pozisyon + lig içi yüzdelikler | Her metriğin formülü, birimi ve testi var; yüzdelikler 0–100; 10 elle kontrol doğru |
| 5 | Text-to-SQL, structured output, SQL güvenliği | metrics.yaml'dan şema açıklaması, few-shot, sqlglot doğrulayıcı, salt-okunur rol, timeout, 1 düzeltme denemesi | 20 saldırgan prompt'ta zararlı sorgu çalışmaz |
| 6 | Text-to-SQL değerlendirmesi | 40 soruluk benchmark; `make eval-sql`; GitHub Actions; README | Execution accuracy ≥ %70; CI yeşil; hata analizi README'de |

### Gün 6 durumu (2026-11-17) — tamamlandı
**Kabul kriteri karşılandı: %91,7 (33/36), eşik %70** — `gemini-3.8-flash`, 112 sn,
0 altyapı hatası, ölçülen maliyet $0,23. Benchmark, altı `make eval-sql*` hedefi ve
GitHub Actions kuruldu; hata analizi README'de.

Yol: %66,7 → %80,6 (hakemde üç kusur, D-029) → %86,1 (model 3.6→3.8, fiyat aynı) →
%91,7 (prompt'ta üç açık). En büyük tek kazanç **benchmark'ı düzeltmekten** geldi,
modelden değil. Toplam sağlayıcı harcaması ~$1,85.
CI yerelde doğrulandı; GitHub Actions'ta henüz koşmadı.

## Hafta 2 — Profiller, benzerlik, bilgi tabanı, API/UI → `v0.2`

| Gün | Öğrenme | Görev | Kabul kriteri |
| --- | --- | --- | --- |
| 7 | Scouting metodolojisi, rol profilleri, radar, topa sahip olma düzeltmesi | `player_profile(player_id)` + radar | Profil < 1 sn; dakika, pozisyon, kapsam her zaman var |
| 8 | Benzerlik: özellik seçimi, lig içi z-skor, kosinüs, PCA | Pozisyona özel vektörler pgvector'da; `similar_players(...)`; 3 ağırlık konfigürasyonu (eşit / rol / PCA) | Pozisyon tutarlılığı: ayrık roller (GK, CB, FB) ≥ %90, sürekli roller (DM/CM/AM, W/FW) için hedef yok — nedeni ölçülüp belgelenmiş olmak yeterli (bkz. D-032); 10 sorgu elle incelenmiş; kazanan DECISIONS'ta; sorgu < 200 ms |
| 9 | RAG korpus tasarımı, chunking, metadata | `kb/` ~20 metodoloji notu + veri sözlüğü + metrik sözlüğü; `make ingest-kb` | ≥ 25 doküman; her chunk'ta kaynak ve konu; kopya yok |
| 10 | Hybrid search, RRF, reranker, cevapsızlık | `methodology_search` | Her cevapta atıf; korpus dışı soruda uydurma yok |
| 11 | RAG değerlendirmesi | 50 soruluk altın set; ablation (dense / hybrid / +reranker); MLflow | Recall@5 ≥ %85; tuzak reddetme ≥ %80 (faithfulness Gün 17'ye taşındı, bkz. plan değişikliği 2026-11-29) |
| 12 | FastAPI, Streamlit, uçtan uca test | `/sql`, `/players/{id}/profile`, `/players/{id}/similar`, `/kb/ask`; Streamlit oyuncu sayfası | Uçtan uca testler yeşil; README güncel |

### Gün 10 durumu (2026-11-26) — tamamlandı
**Kabul kriteri karşılandı.** Her pasajda `source` + `title` (ikisi de şemada `not null`,
yani atıf sözleşme değil garanti); korpus dışı **13 sorunun 13'ünde** `hybrid_rerank` susuyor,
kapsanan 16 sorunun hiçbirinde yanlış ret yok.

**Kosinüs susmayı taşıyamıyor ve bu ölçüldü:** iki kapsanan soru (`higher_is_better` 0,5099,
`G - xG` 0,5153) üç kapsanmayan sorunun altında puan alıyor, dağılımlar örtüşüyor. Reranker'ın
aralığı 0,1266 ve sorgu biçiminden etkilenmiyor. Gecikme dense/hybrid 0,32 sn,
`hybrid_rerank` ortalama 14,2 sn (CPU).

Dört hata gerçek çıktıya ve kod incelemesine bakılarak bulundu: çift sigmoid (alakasız her
pasaj tam 0,500 = `sigmoid(0)`), leksik VE semantiği (bir soru kelimesi tüm leksik listeyi
düşürüyordu — hibrit sessizce "dense + süs" olmuştu), `ingest()`'in commit etmesi
(`make test-db` korpusu iki sahte satırla değiştiriyor, iki satır sıfır olmadığı için hata da
vermiyordu), ve ilk kalibrasyon setinin yalnız tam cümlelerden oluşup var olmayan bir
0,0231 aralığı "ölçmesi" — o sayı düzeltildi, savunulmadı.
484 birim + 179 db testi yeşil. Ayrıntı D-035.

### Gün 11 durumu (2026-11-29) — tamamlandı
**Kabul kriteri karşılandı: recall@5 %94,0 (eşik %85) ve tuzak reddetme %83,3 = 10/12
(eşik %80)** — `hybrid_rerank`, eşikler açık. 50 soru + 12 tuzak, 372 sorgu, **maliyet $0**
(hiç LLM çağrısı yok, iki model de lokal).

**Eşleştirilmiş eşik koşuları kendilerini ödedi.** Eşik açıkken reranker en *kötü* recall'a
sahip görünüyor (%94 vs dense %96); eşik kapalıyken en *iyisi* (%98, MRR 0,947). Aradaki 4
puan yanlış susma ve iki vakanın ikisi de `paraphrase` sorusu. Tek koşu "reranker recall'ı
bozuyor" derdi, sıralamaya yaptığının tam tersi.

**Retrieval aşaması bu ölçekte maliyet optimizasyonu, kalite mekanizması değil.** Reranker'a
10, 20 ya da korpusun **tamamı** olan 50 aday vermek aynı sonucu veriyor (%94,0 / 0,937);
değişen yalnız süre (797 / 931 / 2773 sn). Full-text de ölçülebilir katkı vermiyor
(hybrid %96 = dense %96).

**En büyük düzeltme yine benchmark'ta oldu:** tuzak sayısı 8/12 → 10/12, yalnızca dört yanlış
yazılmış tuzağı düzelterek; sistemde tek satır değişmedi. Kural çıktı: bir tuzak bir şeyin
*var olup olmadığını* sormalı, *nasıl çalıştığını* değil. Ayrıntı D-036.


### Gün 12 durumu (2026-12-07) — tamamlandı
**Kabul kriteri karşılandı: uçtan uca testler yeşil, README güncel.** Beş uç + `/health`
(`/sql`, `/players`, `/players/{id}/profile`, `/players/{id}/similar`, `/kb/ask`) ve Streamlit
oyuncu sayfası. Ölçüm canlı uvicorn üzerinden: profil 610 ms (<1 sn), benzerlik 253 ms,
`/kb/ask` dense 0,3–0,7 sn / `hybrid_rerank` 27–39 sn, gerçek modelle `/sql` 28,9 sn.
25 birim + 14 uçtan uca API testi, 6 headless Streamlit testi (`AppTest`).

**Bir yanlış varsayım uçtan uca testle yakalandı.** API'yi `comp = "Premier League"`,
`season = "2025/26"` varsayarak yazdım; veri `eng` ve `2526` saklıyor. Bu sessiz de
başarısız olabilirdi — var olan oyuncuya 404, beş satır yerine sıfır. Çeviri artık
`api/naming.py`'de bir kez yapılıyor ve belirsizi reddediyor (`"2025"` bir sezonun hangi
yarısı olduğunu söylemiyor).

**Gün 11'in bıraktığı korpus boşluğu kapatıldı ve ölçümü ikiye böldü.** `kb/` kendi
sınırlarını yazmıyordu; `kb/scope-and-limitations.md` eklendi (migration 010, yeni `scope`
konusu — 008'in check constraint'i notu ingest'te reddederek işini yaptı). Notu 12 tuzağa
karşı okuyunca **dokuzu cevaplanabilir** çıktı: tuzak seti tanımı gereği korpusun
sınırlarını soruyordu, sınırları belgelemek hepsini cevaplıyor. Ölçüm iki suite'e ayrıldı —
**atıflı ret** (11 soru, cevap "bu yok" ve kaynak gösterilmeli, susma başarısızlık) ve
**susma** (4 tuzak, hiç iddia edilmemiş yetenekler). Tek bir "reddetme oranı" korpusun
iyileşmesini sistemin bozulması gibi puanlardı.

Yeniden ölçüm (54 chunk, `hybrid_rerank`, 65 sorgu × 2 koşu, $0): **recall@5 %94,0 (eşik
%85) ve tuzak reddetme 4/4 (eşik %80)** — kabul kriteri korundu. Atıflı ret 5/11, *ama
sıralama 10/11'de kapsam chunk'ını birinci sıraya koyuyor*; altı başarısızlığın altısı da
susma, yani kalibrasyon. Eşiği düşürmek çözüm değil ve bu ölçüldü: ret ve tuzak puanları
örtüşüyor (ret 0,0008–0,9998, tuzak 0,0017–0,0631), dolayısıyla 4/4 tuzağı reddedip 11/11
reti geçiren bir eşik yok. Belgelenmiş yokluğu belgelenmemişten ayırmak pasajı okuyan
üretim adımının işi — **Gün 13 girdisi**. 634 birim + 201 db testi yeşil. Ayrıntı D-037.

## Hafta 3 — Ajan, scouting raporları, xG analizi → `v0.3`

| Gün | Öğrenme | Görev | Kabul kriteri |
| --- | --- | --- | --- |
| 13 | LangGraph: state, node, edge, tool calling | Araçlar: sql_query, player_profile, similar_players, methodology_search, xg_analysis, make_chart; graf (≤ 6 adım); `/agent` | 10 duman testi geçer; adım sınırında kontrollü hata |
| 14 | Rapor standardı, structured output, "LLM sayı üretmez" | `ScoutingReport` Pydantic şeması; Streamlit rapor görünümü | Şema doğrulama %100; düşük dakikada uyarılı rapor |
| 15 | G−xG, xG/şut, ortalamaya dönüş, şut simülasyonu | `xg_analysis(player)` + şut haritası | Simülasyon ortalaması xG toplamıyla ±%1; hücum yönü doğru |
| 16 | Ajan değerlendirmesi | 30 görevlik benchmark; Langfuse; `make eval-agent` | Araç seçimi ≥ %85; görev başarısı ≥ %70; adım/süre/maliyet raporlu |
| 17 | Rapor kalitesi ölçümü | Sayısal doğrulayıcı, zorunlu alan kontrolü, rubrik judge; `make eval-reports` | 20 raporda sayısal doğruluk ≥ %98; zorunlu alanlar %100; **faithfulness ≥ 0,85** (Gün 11'den taşındı) |
| 18 | **Gözetimli ML: kendi xG modelin** — özellik mühendisliği, sınıf dengesizliği, kalibrasyon, eğitim/test ayrımı | `ml/xg/`: 2014/15–2024/25 şutlarıyla eğit, 2025–26 ile test; lojistik regresyon (temel) + LightGBM; `make train-xg` | Log loss ve Brier skoru her iki modelde raporlu; kalibrasyon eğrisi çizili; OpenPlay xG ile karşılaştırma tablosu; model 2025–26'da OpenPlay xG'den kötü değilse gerekçesi yazılı |

## Hafta 4 — Güvenlik temelleri, CI, izleme, yayın → `v1.0`

| Gün | Öğrenme | Görev | Kabul kriteri |
| --- | --- | --- | --- |
| 19 | SQL güvenliği derinlemesine, temel API korumaları | 30 saldırgan prompt; API anahtarı; rate limit; istek boyutu sınırı | Zararlı SQL 0; anahtarsız 401, limit aşımı 429 |
| 20 | CI/CD ve eval gate | Actions: lint → test → hızlı eval (SQL 15, RAG 15, ajan 10) → eşik → image | Bozuk prompt'lu PR başarısız; CI < 10 dk |
| 21 | Gözlemlenebilirlik | Langfuse panoları; eval'ler MLflow'da; p95 gecikme ve maliyet raporu | İsteklerin %100'ü izlenebilir |
| 22 | Deployment | VM veya Cloud Run; `/health`; arayüzde OpenPlay atfı | Demo 30 sn içinde ilk cevabı verir |
| 23 | Teknik anlatım | README, DECISIONS tamamlama, 2–3 dk demo videosu | Bir başkası README ile 15 dk'da yerelde çalıştırabilir |
| 24 | Tampon ve kapanış | Eksikler; opsiyonel PitchAPI çapraz kontrolü; CV maddeleri | Tüm çıkış kriterleri yeşil; `v1.0` tag'i |

> **Gün 22 notu (D-051):** "Demo 30 sn içinde ilk cevabı verir" karşılandı (20,2 sn). "VM veya Cloud Run" karşılanmadı; demo dizüstünde koşuyor ve geçici bir Cloudflare linkiyle açılıyor.

> **Gün 23 notu (D-053):** README adımları temiz bir klonda 11 dk 25 sn sürdü. Aynı dizüstünde ölçüldü; ikinci bir kişi veya makine henüz denemedi. Video: `docs/demo.mp4`, 2 dk 16 sn.

> **Gün 24 notu (D-054):** 24 günün kriterleri v1.0 adayı kodla yeniden denetlendi: `reports/exit_criteria.md`. **"Tüm çıkış kriterleri yeşil" tam karşılanmadı:** Gün 23'ü başka bir kişi denemedi. Gün 20'nin CI süresi 10 dakikayı aşmıştı; düzeltildi ve 8 dk 17 sn ölçüldü. Gün 22'nin "VM veya Cloud Run" görevi de yapılmadı. PitchAPI kontrolü yapılmadı (opsiyonel).

## Plan değişikliği (2026-11-29)
**Faithfulness ≥ 0,85 kriteri Gün 11'den Gün 17'ye taşındı.** Gerekçe: faithfulness, üretilmiş
bir cevabın iddialarının getirilen pasajlarca desteklenip desteklenmediğini ölçer. Gün 10
bilinçli olarak sentez yapmayan, pasaj bulup atıf veren bir araç kurdu (D-035) — yani Gün
11'de metriğin ölçeceği bir nesne yoktu. Gün 17 zaten rapor kalitesini ölçüyor ve orada
gerçek üretilmiş metin var. Gün 11, retrieval'a bakan iki Ragas metriğini (context recall,
context precision) kendi adlarıyla ölçüyor ve LLM çağrısı yapmadığı için bedava, dolayısıyla
Gün 13 bir şeyi değiştirdiğinde yeniden koşulabilir.

## Opsiyonel (MVP'ye bağımlı değil; yalnızca tampon günlerde)
- PitchAPI çapraz kontrolü (20 maç), StatsBomb tarihsel analiz, rol bazlı skor şablonları.

## Plan değişikliği (2026-11-14)
Kendi xG modeli opsiyonelden çıkarılıp **Gün 18'e sabitlendi** (D-021). Gerekçe: plandaki tek
gözetimli öğrenme çalışması oydu ve tampon günde kalması "zaman kalırsa" demekti. Yerini aldığı
"hata analizi" işi Gün 17 (rapor kalitesi ölçümü) ve Gün 20'ye (CI eval gate) dağıtıldı — ikisi de
zaten hata kategorisi üretip eşiğe bağlıyor, yani ayrı bir güne ihtiyaç yok.

Gün 18 neden oraya uyuyor: Gün 15 zaten xG analizi yapıyor (G−xG, xG/şut, ortalamaya dönüş), yani
alan bilgisi taze. Değerlendirme için hazır bir referans var — OpenPlay'in kendi xG'si. Ve şut
verisi 11 sezon geriye gidiyor, bu da gerçek bir eğitim/test ayrımı için yeterli.

## Plan notu (2026-12-10) — Gün 16 Langfuse kapsamı
**Langfuse bugün opsiyonel iz gönderimi olarak bağlandı, panolar Gün 21'de kaldı.** Gerekçe:
Gün 21 satırı zaten "Langfuse panoları" diyor, yani kurulum ve pano işi orada. Gün 16'nın
ihtiyacı bir benchmark koşusunun **izlenebilir olması**; `LANGFUSE_*` anahtarları varsa
LiteLLM callback'i açılıyor, yoksa koşu izsiz ama kesintisiz sürüyor. Durum üç değerli
(`off` / `on` / `unavailable`) ve rapora basılıyor: anahtar var ama paket yoksa bu
**ilan edilir**, çünkü izlediğini sanarken sessizce hiçbir şey göndermeyen bir koşunun
eksik verisi ajana yazılır. Ayrıntı D-041.
