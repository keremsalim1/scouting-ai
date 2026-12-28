# Teknik kararlar

Her karar: Bağlam → Karar → Değerlendirilen alternatifler → Sonuç/ölçüm → Tarih.
Kararlar değişmez; değişiklik gerekirse yeni bir D-XXX kaydı açılır ve eskisi
"D-YYY ile güncellendi" notuyla işaretlenir.

---

## D-001: Ana veri kaynağı OpenPlay

**Bağlam.** 2025–26 sezonu için üç lige ait oyuncu ve olay seviyesi veri gerekiyor.
Olay verisi (shot/pass koordinatları, xG) ücretsiz ve yeniden dağıtılabilir
lisansla nadir bulunur.

**Karar.** `openplay` paketi (Noah Bair), `data-v0.1.0` sürümü, CC-BY 4.0.
Her çıktıda atıf: **"openplay (Noah Bair)"**.

**Değerlendirilen alternatifler.**
- *StatsBomb Open Data* — kalitesi yüksek ama 2025–26 güncel lig kapsamı yok;
  tarihsel referans olarak kalır.
- *FBref/Understat kazıma* — kullanım şartları ve kırılganlık riski; koordinat
  seviyesi olay verisi yok.
- *Ücretli sağlayıcı (Opta, Wyscout)* — portföy projesi için maliyet dışı.
- *PitchAPI* — opsiyonel çapraz kontrol olarak tampon günlere bırakıldı.

**Riskler ve azaltma.**
| Risk | Azaltma |
| --- | --- |
| v0.1.0 bir önizleme sürümü | Sürüm sabit (`data-v0.1.0`); `op.DATA_TAG` her raporda yazılı |
| Tek kişilik bakım | Veri yerel önbellekte; proje paket güncellemesine bağımlı değil |
| Veri kaynak siteden derlenmiş | Gün 1 doğrulaması her çalıştırmada kapsamı ölçer; StatsBomb referans |
| Ham veriyi yeniden dağıtma | Parquet/CSV asla git'e girmez (`.gitignore`: `/data/`, `*.parquet`, `*.csv`) |

**Sonuç/ölçüm.** Veri yolu olarak **paketin kendi indirme + önbellek mekanizması**
kullanıldı; `OPENPLAY_DATA_DIR` yedek yoluna gerek kalmadı (403 alınmadı).
Önbellek: `%LOCALAPPDATA%\openplay\cache\data-v0.1.0`.

Tek sapma: paketin indiricisi socket zaman aşımı kullanmıyor ve
`events_esp_2526.parquet` indirilirken bağlantı kopunca süreç 3+ dakika asılı
kaldı. Eksik iki olay dosyası `curl --retry 8 --speed-time 20` ile **aynı önbellek
klasörüne** çekildi ve SHA-256 + bayt boyutu `checksums.json` ile doğrulandı
(üçü de eşleşti). Bütünlük garantisi atlanmadı.

**Tarih.** 2026-11-07

---

## D-002: Kapsam — üç lig, tek sezon

**Bağlam.** 24 günlük bir takvimde veri hacmi ve lig çeşitliliği doğrudan
maliyet. Her ek lig ETL, metrik yüzdelikleri ve eval setlerini büyütür.

**Karar.** Yalnızca Premier League (`eng`), La Liga (`esp`), Serie A (`ita`),
sezon 2025–26 (`"2025/26"` yazılır, veride `"2526"` saklanır). Sezon tamamlanmış
ve veri sabit.

**Kapsam dışı.** 2026–27 sezonu, canlı/akış veri, Bundesliga ve Ligue 1
(veride var ama dahil değil), kupa turnuvaları, kullanıcı bazlı JWT/RLS, PII
maskeleme, sentetik sağlık verisi, fine-tuning, video/tracking verisi.

**Değerlendirilen alternatifler.**
- *Beş büyük lig* — yüzdelik karşılaştırma havuzunu büyütürdü; 4 hafta için
  ETL ve eval maliyeti fazla. `ger`/`fra` veride mevcut, sonradan eklenebilir.
- *Tek lig (yalnız PL)* — lig içi z-skor ve "lig etkisi" tartışmasını
  kaybederdik; scouting projesinde bu asıl ilginç kısım.

**Sonuç/ölçüm.** Üç ligde 3 × 380 = 1140 maç, 1 717 761 olay, 28 434 şut,
35 373 oyuncu-maç satırı. Oyuncu sayısı lig bazında 537 + 600 + 586 = 1723
(lig değiştirenler iki kez sayılır); oyuncu-takım sezon satırı 551 + 611 + 609
= 1771. Doğrulama script'i önbellekten **5,4 saniyede** tamamlanıyor — hızlı
yineleme mümkün.

**Tarih.** 2026-11-07

---

## D-003: Veri kalitesi politikası — eşikler hedeftir, durdurucu değil

**Bağlam.** Ücretsiz, tek bakımcılı bir veri kümesinde "mükemmel veri" bekleyip
eşik tutmazsa durmak, projeyi ilk gün kilitler. Ama sessizce bozuk veriyle
analiz üretmek daha kötü.

**Karar.** Her kontrol üç durumdan birini döner:
- `pass` — hedef karşılandı.
- `degraded` — hedef karşılanmadı ama kritik eşiğin üstünde: analiz devam eder,
  rapora uyarı düşer.
- `disabled` — kritik eşiğin altında: etkilenen özellik `config/feature_flags.json`
  ile kapatılır ve ajan o aracı **çağırmaz**.

Script hiçbir durumda sıfır dışı çıkış kodu döndürmez; kapsam, eksik kayıt ve
etkilenen analizler raporlanır.

| Kontrol | Hedef | Kritik eşik (altı → `disabled`) |
| --- | --- | --- |
| `match_coverage_pct` | ≥ 99 | < 95 |
| `shot_xg_filled_pct` | ≥ 99 | < 90 |
| `pass_end_xy_filled_pct` | ≥ 99 | < 90 |
| `coords_out_of_range` | ≤ 0 | — (yalnız `degraded`) |
| `score_mismatch_pct` | ≤ 1 | — |
| `unknown_minutes_pct` | ≤ 1 | — |

Birden fazla lig aynı özelliği etkilerse **en kötü durum** kazanır
(`pass` < `degraded` < `disabled`).

**Değerlendirilen alternatifler.**
- *Sert kapı (eşik tutmazsa çıkış kodu 1)* — CI'da net ama günlük çalışmayı
  bloke eder ve "eşiği düşür" baskısı yaratır.
- *Yalnızca loglama* — bozuk veriyle sessizce rapor üretme riski; LLM'in
  güvenilmez sayılara yorum yazmasını engelleyemez.

**Sonuç/ölçüm.** Gün 1'de üç ligde **tüm kontroller `pass`**: 380/380 maç,
şut xG doluluğu %100, pas bitiş koordinatı %100, aralık dışı koordinat 0,
skor uyumsuzluğu %0, `known_gaps` ve `data_issues` boş. 10 özellik de `pass`.

**Bilinen zayıflık.** `unknown_minutes_pct` yapısal olarak her zaman 0 çıkıyor:
`player_match_stats` yalnızca sahaya çıkanları içeriyor (25 080 ilk 11 +
10 293 `Sub` = 35 373 = toplam satır), yani `in_lineup` hep `True`. Bu metrik
yanlış güven veriyor. Gün 2'de dakika bütünlüğü `team_minutes_ratio`
(takım dakikası / 11 × maç uzunluğu) ile ölçülecek — bu ölçüm kırmızı kartlı
maçlarda 1'in altına düşüyor (ölçülen minimum: eng 0,912 · esp 0,881 · ita 0,898),
yani gerçek sinyal taşıyor.

**Tarih.** 2026-11-07

---

## D-004: Per-90 ve oran hesaplama formülü

**Bağlam.** Per-90 ve yüzde metrikleri iki farklı şekilde hesaplanabilir ve
sonuçlar anlamlı ölçüde ayrışıyor. Ayrıca OpenPlay `minutes_played` değeri
uzatma dahil gerçek dakika ("expanded minutes"), nominal 90 değil.

**Karar.**
- Per-90: `Σ sayım / Σ minutes_played × 90`
- (npxG + xA)/90: `(Σ npxg + Σ xa) / Σ minutes_played × 90`
- **Oranlar toplamların oranıdır**, maç değerlerinin ortalaması değil:
  pas isabeti `Σ passes_completed / Σ passes × 100`;
  xG/şut `Σ npxg / Σ (shots − penalties_taken)`
- G − xG: `Σ non_penalty_goals − Σ npxg`
- Payda 0 ise sonuç **null**, 0 değil.
- Per-90 değerleri **yalnızca OpenPlay içinde** karşılaştırılır.
- Yüzdelikler: aynı lig + aynı pozisyon grubu + minimum dakika (varsayılan 900).

**Değerlendirilen alternatifler.**
- *Maç yüzdelerinin ortalaması* — 3 pas attığı maçı 60 pas attığı maçla eşit
  ağırlıklar; aşağıda ölçülen sapma bu yüzden reddedildi.
- *Nominal 90 dakikaya normalize etmek* (uzatmayı yok sayarak) — dış kaynaklarla
  karşılaştırılabilirlik kazanırdık ama veriyle tutarsız bir kurgu üretirdik;
  oynama süresi gerçekten 98–101 dakika.

**Sonuç/ölçüm.**
1. **Formül doğrulandı.** Kendi hesabımız `op.player_season_stats(per90=True)`
   ile üç ligde, 900+ dakika oynayan tüm oyuncu-takım satırlarında karşılaştırıldı
   (`npxg`, `xa`, `progressive_passes`). **En büyük mutlak fark 2,86e-08** —
   tolerans ±0,01'in çok altında, kayan nokta yuvarlaması düzeyinde.
2. **Oran sapması gerçek.** Pas isabetinde "maç ortalaması" yöntemi doğru
   değerden 6,9–9,7 yüzde puanı **düşük** sonuç veriyor. Örnek: Bafodé Diakité
   (Bournemouth, 17 maç) → toplamların oranı %87,75 (659/751), maç
   ortalaması %79,56, fark **−8,19 pp**. Nedeni: 2 ve 4 paslık kısa süreli
   maçlarda isabet %50 ve %25, bunlar 67–71 paslık maçlarla eşit ağırlık alıyor.
3. **Expanded minutes etkisi ölçüldü.** Ortalama maç uzunluğu
   eng 100,89 · esp 99,69 · ita 98,02 dakika. Per-90 değerlerimiz nominal 90
   dakika varsayan kaynaklardan **%8,2–10,8 düşük** (ligden lige değişir).
   Not: `CLAUDE.md`'deki "~%8" tahmini aralığın alt sınırı (Serie A); gerçek
   aralık 8,2–10,8 ve lig bazında farklı.

**Tarih.** 2026-11-07

---

## D-005: Pozisyon belirleme — dakika ağırlıklı başlangıç pozisyonu

**Bağlam.** `player_match_stats.position` **başlangıç** pozisyonudur; oyun içinde
giren oyuncularda değer `Sub` olur, gerçek pozisyon kaybolur. Yüzdelikler ve
benzerlik pozisyon grubu içinde hesaplandığı için her oyuncuya tek bir güvenilir
pozisyon grubu atamak zorunlu.

**Karar.** Sezon pozisyonu, oyuncunun **dakika ağırlıklı en sık başlangıç
pozisyonu** olacak; `Sub` bir pozisyon değil, "bilinmiyor" olarak ele alınacak ve
ağırlıklı oylamaya girmeyecek. Hiç ilk 11 başlangıcı olmayan oyuncular ayrı
işaretlenecek. Uygulama Gün 3.

**Değerlendirilen alternatifler.**
- *`Sub`'ı ayrı bir pozisyon grubu saymak* — "yedek" bir rol değil; grup içi
  yüzdelikleri anlamsızlaştırır.
- *Satır sayısına göre mod (dakika ağırlığı olmadan)* — 5 dakikalık bir kanat
  görevini 90 dakikalık stoperlikle eşitler.
- *`events` içindeki `q_PlayerPosition` / `q_FormationSlot` niteliklerinden
  türetmek* — daha hassas olabilir; Gün 3'te `Sub` satırlarını kurtarmak için
  ikincil kaynak olarak denenecek.

**Sonuç/ölçüm.** 17 farklı pozisyon kodu var: `GK, DC, DL, DR, DML, DMR, DMC,
MC, ML, MR, AMC, AML, AMR, FW, FWL, FWR` ve `Sub`.

`Sub` satırlarının ağırlığı — bu kararı zorunlu kılan sayı:

| Lig | `Sub` satır payı | `Sub` dakika payı | `Sub` medyan dakika |
| --- | --- | --- | --- |
| Premier League | %27,25 | %9,54 | 23 |
| La Liga | %30,06 | %11,75 | 26 |
| Serie A | %29,91 | %11,61 | 25 |

Yani satırların yaklaşık üçte biri pozisyonsuz, ama bunlar dakikaların yalnızca
~%10'u. Dakika ağırlıklı yaklaşım bu yüzden işe yarıyor: bilgi kaybı dakika
bazında küçük.

Ayrıca lig stilleri pozisyon dağılımında görünüyor: Serie A dakikalarının
%17,82'si `MC`'de (PL %9,07), PL'de `DMC` %9,27 (Serie A %2,53).

**Tarih.** 2026-11-07

---

## D-006: Öncelik sırası

**Bağlam.** 24 gün sabit, kapsam esnek. Geride kalındığında neyin kesileceği
önceden kararlaştırılmazsa, kesim kararı en kötü anda (panikte) verilir.

**Karar.** Öncelik sırası — asla değişmez:
1. Temel scouting motoru (metrikler, oyuncu profili, benzerlik)
2. Güvenilir text-to-SQL
3. RAG (scouting metodolojisi bilgi tabanı)
4. Çalışan LangGraph ajanı
5. Diğer her şey: kendi xG modeli, PitchAPI çapraz kontrolü, ek görseller

Geride kalınırsa **önce 5. maddeden** kesilir. 5. madde yalnızca tampon
günlerde (6, 12, 18, 24) ele alınır.

**Değerlendirilen alternatifler.**
- *Ajanı öne almak* — demosu etkileyici ama altındaki metrikler ve SQL
  güvenilmezse ajan güvenilmez sayılara yorum yazar; bu, projenin "LLM sayı
  üretmez" ilkesini kökten bozar.
- *Kendi xG modelini öne almak* — ML açısından çekici, scouting ürünü açısından
  OpenPlay xG'si zaten yeterli. Portföy değeri var ama MVP'ye bağımlı değil.

**Sonuç/ölçüm.** Gün 1'de 1. maddenin önkoşulu (veri doğrulama) tamamlandı:
tüm özellikler `pass`, hiçbir özellik `degraded`/`disabled` değil.

**Tarih.** 2026-11-07

---

## D-007: Geliştirme ortamı — uv, ruff, pre-commit

**Bağlam.** Proje Python 3.12 gerektiriyor; geliştirme makinesinde sistem
Python'u 3.11.9. Ayrıca kod stilinin CI'da deterministik olması ve bozuk kodun
commit'e girmemesi gerekiyor.

**Karar.**
- `uv` — paket, sanal ortam ve Python sürüm yönetimi. `pyproject.toml` niyeti,
  `uv.lock` tam olarak kurulanı kaydeder.
- `ruff` (line-length 100, target py312) — lint + format tek araçta.
  Seçili kurallar: `E, W, F, I, UP, B, SIM, PD, RUF`.
- `pre-commit` — commit anında 9 kontrol (trailing whitespace, EOF, YAML/TOML
  doğrulama, 512 KB dosya sınırı, merge conflict, private key, ruff check --fix,
  ruff format).
- `pytest` — `data` işaretli gerçek veri testleri varsayılan koşuda atlanır
  (`addopts = "-m 'not data'"`); gerçek veri için `uv run pytest -m data`.

**Değerlendirilen alternatifler.**
- *poetry + black + flake8 + isort* — dört araç, dört yapılandırma, ~10 kat
  daha yavaş; `uv` + `ruff` ikisini de kapsıyor.
- *`requirements.txt` + venv* — kilit dosyası ve Python sürüm yönetimi yok.

**Ortama özgü notlar (Windows).**
- `ruff` kuralları `RUF001/002/003` kapatıldı: bu kurallar İngilizce kodda
  homoglyph saldırısı yakalamak için var, bizim rapor metinleri bilinçli Türkçe
  (`ı`) ve tipografik işaret (`–`, `−`, `≤`, `≥`) kullanıyor.
- Rapor yazarken `write_text(..., encoding="utf-8")` **zorunlu**: Windows
  varsayılanı `cp1254` ve `≤`/`≥` karakterlerinde `UnicodeEncodeError` veriyor.
- `uv`'nin yönetilen Python'u `%APPDATA%\uv\python` altında bozuk bir junction
  oluşturdu (`Missing expected target directory for Python minor version link`).
  Çözüm: `UV_PYTHON_INSTALL_DIR=C:\Users\ASUS\.uv-python` ile kurulum. Proje
  `.venv`'i bir kez oluşturulduktan sonra `uv run` bu değişkene ihtiyaç duymuyor.
- `uv.exe` `%APPDATA%\Python\Python311\Scripts` altında ve PATH'te değil;
  kalıcı PATH eklemesi bu oturumda yapılamadı (bkz. README kurulum notu).

**Sonuç/ölçüm.** Python 3.12.16, 25 paket kilitlendi. `uv run pytest` →
28 birim testi geçti, 4 `data` testi atlandı (0,92 s). `uv run pytest -m data` →
4 test geçti (3,68 s). `ruff check .` → temiz. pre-commit → 9/9 geçti.

**Tarih.** 2026-11-07

---

## D-008: İlişkisel model — hafif normalize, lig/sezon her fact tablosunda

**Bağlam.** Şema Gün 5'te text-to-SQL'in, Gün 3–4'te view ve metriklerin, Gün 8'de pgvector benzerliğinin üzerine kurulacağı temel. Normalizasyon düzeyi bir depolama tercihi değil, **LLM'in doğru SQL yazma olasılığını belirleyen bir parametre**: her ek join, modelin hata yapabileceği bir yer.

**Karar.**
- Her şey `public` değil **`football` şemasında**. Gün 5 allowlist'i böylece "şema football, şu tablolar" olur; `public` toptan kilitlenir.
- Boyut tabloları (`teams`, `players`) + fact tabloları (`matches`, `lineups`, `player_match_stats`, `shots`, `passes`) + `data_quality`.
- **`comp` ve `season` her fact tablosunda tekrarlanır.** Scouting sorgusunun en sık filtresi lig + sezon; bunu join yerine iki küçük kolonla ödemek doğrudan doğruluk kazancı.
- Etiket kolonları (`player`, `team`, `opponent` adları) da fact tablolarında denormalize. **Bunu güvenli kılan şey sezonun donmuş ve ETL'in tam yeniden yükleme olması** — kopyaların boyut satırından sapması imkânsız.
- Doğal anahtarlar, surrogate yok. Kaynak id'leri kararlı integer; ek bir katman LLM'in öğrenmesi gereken bir şey olurdu, karşılığı yok.
- **Yabancı anahtarlar bilinçli olarak tanımlı.** Bütünlüğün yanında asıl gerekçe: Gün 5'te şema açıklaması Postgres kataloğundan üretilecek ve FK'lar modele tabloların nasıl join edileceğini söyleyen şey.
- `passes` kolonları yeniden adlandırıldı: `q_Cross` → `is_cross`, `q_Longball` → `is_long_ball`, `q_Length` → `pass_length`. **Kolon adlandırması bir text-to-SQL özelliğidir.** `outcome = 'Successful'` yerine `is_completed` boolean'ı türetildi; modelin string literal'i hatırlaması gerekmiyor.
- Ham `events` tablosu **yüklenmedi.** 152 kolonun çoğu kaynak-özgü nitelik bayrağı; `passes` ve `shots` küratörlü özetler. Başka olay tipi gerektiğinde o gün kendi tablosunu alır.

**Anahtarlar kodlanmadan önce doğrulandı.** Probe sonucu:

| Anahtar | Sonuç |
| --- | --- |
| `matches(match_id)` | tekil ✓ |
| `player_match_stats(match_id, player_id)` | tekil ✓ |
| `lineups(match_id, player_id)` | tekil ✓ |
| `shots(match_id, event_id, event_id_sub)` | tekil ✓ |
| `passes(match_id, event_id, event_id_sub)` | tekil ✓ |
| `events(match_id, event_id, event_id_sub)` | **tekil DEĞİL — 82 kopya** |

Kopyaların kök nedeni bulundu: 82 grubun **hepsinde** `OffsideGiven` var. Kaynak (WhoScored), offside olayına aynı maçtaki başka bir olayın `event_id`'sini veriyor — örnek: 69. dakikadaki offside ile 80. dakikadaki pas aynı id, farklı takım, farklı oyuncu. Anahtara `type` eklenince üç ligde de 0 kopya. `Pass` alt kümesi zaten temiz olduğu için `passes` 3 kolonlu PK kullanabiliyor. **Probe yapılmasaydı bu, raw events tablosunda yükleme hatası olarak ortaya çıkardı.**

**Değerlendirilen alternatifler.**
- *Saf 3NF* — "PL'de xA/90'ı en yüksek sol kanatlar" sorusu 4 join gerektirirdi.
- *Tek büyük denormalize tablo* — toplama (aggregation) belirsizleşir; hangi satır düzeyinde olduğu kaybolur.
- *Surrogate anahtar + doğal anahtar üzerinde unique index* — ekstra katman, sıfır fayda; kaynak id'leri zaten kararlı.

**Sonuç/ölçüm.** 9 tablo, PostgreSQL 17.11 + pgvector 0.8.7. Yüklenen satırlar kaynakla birebir: teams 60 (3×20), matches 1140, lineups 49 901, player_match_stats 35 373, shots 28 434, passes 1 083 374.

**Tarih.** 2026-11-08

---

## D-009: Boyut tabloları yalnızca referans edilen satırlarla yüklenir

**Bağlam.** `op.teams()` 422 takım, `op.players()` 20 782 oyuncu döndürüyor — tüm turnuvalar, tüm sezonlar. Bizim kapsamımız 3 lig / 1 sezon.

**Karar.** Fact tablolarının referans ettiği id'ler toplanıp boyut tabloları ona göre filtrelenir. Toplama `player_id` **ve** `assist_player_id`'yi, takımlarda `team_id`/`opponent_id`/`home_team_id`/`away_team_id`'yi kapsar. Referans edilen bir id kaynakta yoksa ETL Python tarafında **okunabilir bir hatayla durur**, 1 milyon satırlık COPY'nin ortasında FK ihlaliyle değil.

**Değerlendirilen alternatifler.**
- *Hepsini yükle* — `select count(*) from players` sorusuna 20 782 cevabı yanıltıcı olurdu; LLM'in "veritabanında kaç oyuncu var" sorusuna verdiği cevap yanlış olur. Takımlarda daha beter: milli takımlar listeye girer.
- *Yalnızca `player_match_stats`'tan topla* — `shots.assist_player_id` FK'sı kırılırdı; asist yapan ama o ligde maç istatistiği olmayan oyuncular var.

**Sonuç/ölçüm.** teams 422 → **60**, players 20 782 → **2166**. 2166 sayısı `player_season_stats`'taki 1723'ten yüksek, çünkü `lineups` kullanılmayan yedekleri de içeriyor (sahaya çıkmayan oyuncunun maç istatistiği yok ama kadro satırı var).

**Tarih.** 2026-11-08

---

## D-010: Idempotency — donmuş fact'lerde TRUNCATE, tarihçede append

**Bağlam.** Gün 2 kabul kriteri: "ikinci çalıştırmada kopya yok". Üç strateji mümkün: truncate-and-reload, UPSERT (`on conflict`), staging tablo + atomik swap.

**Karar.** **Veri tipine göre iki farklı strateji:**

*Fact tabloları (donmuş sezon):* tek transaction içinde `TRUNCATE` + `COPY`. Bunu güvenli kılan şey **PostgreSQL'de TRUNCATE'in transactional olması** (MySQL'de değildir): yükleme yarıda patlarsa rollback eski satırları geri getirir. Tek `TRUNCATE` ifadesinde tüm tablolar birlikte adlandırılıyor; böylece aralarındaki FK'lar aynı anda sağlanır, bağımlılık sıralaması gerekmez ve `CASCADE` (sonraki günlerin tablolarını da silerdi) hiç kullanılmaz.

*`data_quality` (biriken tarihçe):* append + `on conflict do nothing`. Anahtar **raporun kendi `generated_at` değeri**, ETL'in çalıştığı an değil.

**Bu ikinci kısım bir hata düzeltmesidir.** İlk uygulamada `run_at = datetime.now()` idi ve tablo da TRUNCATE ediliyordu: yani tarihçe için tasarlanmış bir tabloyu her koşuda siliyordum, üstelik idempotency anahtarı **duvar saatinden** geliyordu. Doğru kural: **idempotency anahtarı veriden türer, yükleyicinin saatinden değil.** `validate_openplay.py` artık rapora `generated_at` yazıyor; aynı raporu iki kez yüklemek no-op, yeni bir doğrulama koşusu ise yeni bir tarihçe noktası.

**Değerlendirilen alternatifler.**
- *UPSERT (fact'ler için)* — değişen veri için doğru araç; bizde veri değişmiyor. Dahası kaynaktan bir satır silinse DB'de yetim kalırdı.
- *Staging tablo + atomik swap* — kesintisiz production yeniden yüklemesi için; geliştirme ortamında uptime gereksinimi yok, karşılığında karmaşıklık getirir.
- *`DELETE FROM`* — TRUNCATE'ten yavaş, tablo şişmesi (bloat) bırakır.

**Sonuç/ölçüm.** İkinci ETL koşusu aynı satır sayılarını üretti; 7 tabloda doğal anahtar üzerinde 0 kopya (test edildi). Migration da idempotent: ikinci koşu 0 migration uyguluyor; uygulanmış bir migration dosyası değiştirilirse SHA-256 kontrolü hata verip duruyor.

**Tarih.** 2026-11-08

---

## D-011: Yükleme yöntemi COPY — ve darboğazın gerçekte nerede olduğu

**Bağlam.** 1,08 M pas satırı yüklenecek. `pandas.to_sql` kolay yol.

**Karar.** `COPY ... FROM STDIN` (psycopg3). Kolonlar COPY ifadesinde açıkça adlandırılıyor, böylece tabloya sonradan kolon eklenmesi değerleri sessizce kaydırmıyor. ETL sonunda `ANALYZE`: COPY planner istatistiklerini güncellemez, onsuz planner tabloları boş sanıp Gün 3 view'larında nested loop seçer.

**Sonuç/ölçüm — ve bir iddia düzeltmesi.** İlk yazdığım yorumda COPY'nin avantajını "dakikalar vs saniyeler" diye tarif etmiştim. **Ölçüm bunu çürüttü.** 50 000 pas satırında:

| Yöntem | Süre | Hız |
| --- | --- | --- |
| `COPY` | 1,01 s | 49 316 satır/s |
| `pandas.to_sql` | 2,51 s | 19 932 satır/s |
| fark | | **2,5×** |

Gerçek, ama bu tercihin genelde satıldığı büyüklük sırası değil. "Neden sadece 2,5×" sorusunu ayrıca ölçtük:

| Aşama (50 000 satır × 31 kolon) | Süre |
| --- | --- |
| `itertuples` tek başına | 0,143 s |
| + hücre başına `to_copy_value` | 0,721 s |
| `to_csv` ile aynı serileştirme | 0,381 s |

Yani 1,01 saniyenin **~%71'i socket'in bizim tarafında**, pandas skalerlerini Python'da dönüştürmekte geçiyor — sunucuda değil. `to_csv` yoluna geçmek bu kısmı 1,9× hızlandırır, toplam yüklemeyi ~1,5× (passes 36 s → ~24 s).

**Alınmayan karar:** bu optimizasyon şimdi yapılmadı. 1,5× kazanç için metin kolonlarında NULL / boş string kodlamasını kırılgan hale getirmeye değmez. Yükleme süresi sorun olmaya başlarsa bilinen ilk adım bu.

Tam yükleme: okuma 4,0 s + COPY/commit 41,2 s.

**Tarih.** 2026-11-08

---

## D-012: Migration yönetimi — numaralı SQL dosyaları, Alembic değil

**Bağlam.** 22 gün daha şema değişecek (Gün 3 view'ları, Gün 8 vektör tablosu). Şema değişikliklerinin hem tekrar edilebilir hem de makineler arası tutarlı olması gerekiyor.

**Karar.** `infra/migrations/NNN_*.sql` + `scripts/migrate.py` (~130 satır). Uygulananlar `football.schema_migrations` tablosunda **SHA-256'sıyla** kayıtlı. Her migration kendi transaction'ında. Uygulanmış bir dosya sonradan değiştirilirse runner durup hata veriyor — aksi halde aynı repodan iki makine farklı şema elde ederdi.

Salt-okunur rolün **oluşturulması** Python'da, migration'da değil: şifre ortamdan geliyor ve commit edilen bir dosyaya girmemeli. Migration yalnızca `GRANT` yapıyor.

**Değerlendirilen alternatifler.**
- *Alembic* — değeri SQLAlchemy modellerinden diff üretmesi. Bu projede ORM yok (Gün 5 sqlglot ile doğrulayacak, SQLAlchemy ile değil). Modelsiz Alembic = Python iskeleti içine sarılmış elle yazılmış SQL: tüm tören, sıfır fayda.
- *`docker-entrypoint-initdb.d/init.sql`* — yalnızca volume boşken çalışır. Her şema değişikliğinde veritabanını silmek gerekirdi; 22 gün için tuzak.
- *Migration'ı hiç kullanmamak, şemayı elle yönetmek* — tekrar üretilemez.

**Öğrenilen Postgres ayrıntısı.** `CREATE ROLE` / `ALTER ROLE` **utility** ifadeleridir ve bind parametresi kabul etmez: `password %s` → `syntax error at or near "$1"`. Çözüm string birleştirme değil, `psycopg.sql.Literal` (kaçışlamayı doğru yapar) ve rol adı için `psycopg.sql.Identifier`.

**Tarih.** 2026-11-08

---

## D-013: Gün 5 güvenliği şemayı bugünden şekillendirir

**Bağlam.** Gün 5'te LLM üretimi SQL çalıştırılacak, Gün 19'da 30 saldırgan prompt denenecek. Güvenliği o gün eklemek, şemayı o gün yeniden yazmak demek.

**Karar — bugün uygulandı:**
- İki rol: `football_etl` (sahip, yazar) ve `football_ro` (yalnız `SELECT`).
- `ALTER DEFAULT PRIVILEGES` ile Gün 3 view'ları ve sonradan eklenen tablolar `SELECT` iznini otomatik devralır; her yeni nesnede grant unutma riski yok.
- `REVOKE ALL ON SCHEMA public FROM PUBLIC` ve `REVOKE CREATE ON SCHEMA football FROM football_ro`.
- **`ALTER ROLE football_ro SET statement_timeout = 5000`** — zaman aşımı rolün üzerinde, yani **sunucu tarafında** zorunlu. Python tarafı bir timeout istemci iyi niyetine bağlıdır; prompt injection ile üretilmiş bir sorgu rolün ayarını kaldıramaz.
- `NOCREATEDB NOCREATEROLE NOSUPERUSER` açıkça set edilmiş.
- `db.py` iki ayrı fonksiyon sunuyor: `etl_dsn()` ve `readonly_dsn()`. Yalnızca `readonly_dsn` import eden bir modül yazma erişimi **elde edemez**.
- `ALLOWED_TABLES` listesi `db.py`'de; şema, ETL ve Gün 5 allowlist'inin birbirinden sapması engellenir (testle doğrulanıyor).

**Sonuç/ölçüm.** 12 güvenlik testi geçiyor (`uv run pytest -m db`): `football_ro` 7 farklı yazma ifadesinde (`insert`, `update`, `delete`, `truncate`, `create table`, `drop table`, `alter table`) ve `public` şemasında tablo oluşturmada `InsufficientPrivilege` alıyor; `select pg_sleep(30)` gerçekten `QueryCanceled` ile iptal ediliyor; `is_superuser` = `off`.

**Tarih.** 2026-11-08

---

## D-014: Pozisyon grupları — 8 ince + 4 geniş, ölçülerek seçildi

**Bağlam.** Gün 4'te yüzdelikler "aynı lig + aynı pozisyon grubu" içinde hesaplanacak. Grup seçimi bir zevk meselesi değil: grup çok küçükse yüzdelik anlamsız olur, çok büyükse farklı roller aynı potada karşılaştırılır. 17 ham pozisyon kodunu kaç gruba indireceğimiz **ölçülerek** karar verilmeli.

**Karar.** İki seviye, `position_map` view'ında iki kolon:
- **İnce (8):** `GK, CB, FB, DM, CM, AM, W, FW`
- **Geniş (4):** `GK, DEF, MID, ATT` — ince grup yüzdelik için fazla küçükse Gün 4'ün düşeceği havuz

Eşleme:

| Grup | Ham kodlar |
| --- | --- |
| GK | GK |
| CB | DC |
| **FB** | DL, DR, **DML, DMR** |
| DM | DMC |
| CM | MC |
| AM | AMC |
| W | AML, AMR, ML, MR |
| FW | FW, FWL, FWR |

**İki eşleme kararı ölçümden çıktı:**

1. **`DML`/`DMR` orta saha değil, kanat bek.** Serie A'da `DML+DMR` dakikaların %9,1'i, `DL+DR` %6,2; İngiltere'de tam tersi (%2,8 vs %13,7). Bu 3-5-2 dizilişinin imzası. Onları `DM`'e koyunca Serie A'da **22 bek** çıkıyordu (eng 65, esp 69 iken) — futbolen imkânsız, her takım iki geniş savunmacı oynatır. `FB`'ye taşıyınca üç lig **65 / 69 / 67** oldu. Yan doğrulama: pas konumu merkezleri tablosunda `FB` merkezden sapması 39,6 ile **en geniş** grup.
2. **`ML`/`MR` kendi grubunu kuramaz.** Ayrı `WM` grubu denendiğinde 900+ dakikada eng 5, esp 22, **ita 0** kişi veriyordu. Kanatlara katıldı.

**Değerlendirilen alternatifler.**
- *9 grup (`WM` ayrı)* — ita'da 0 kişi; reddedildi.
- *`DML/DMR` → `DM`* — ita'da 22 bek; reddedildi.
- *Tek seviye grup* — ince grup küçük kaldığında yedek havuz kalmıyor.
- *Ham 17 kodu grup olarak kullanmak* — `FWL` gibi kodlarda lig başına 10'un altında oyuncu.

**Sonuç/ölçüm.** 900+ dakikada grup büyüklükleri:

| Grup | eng | esp | ita |
| --- | --- | --- | --- |
| CB | 71 | 72 | 80 |
| FB | 61 | 69 | 64 |
| CM | 34 | 49 | 83 |
| FW | 49 | 56 | 70 |
| DM | 42 | 27 | **10** |
| W | 39 | 48 | **9** |
| AM | 36 | 16 | **14** |
| GK | 25 | 24 | 24 |

Geniş gruplar sağlıklı: GK 24–25, DEF 135–146, MID 91–106, ATT 78–105. Kalın yazılan dört hücre Gün 4'te geniş gruba düşecek.

**Ek karar — oylama grup düzeyinde yapılır, ham kod düzeyinde değil.** DL 400 dk + DR 300 dk + AMC 500 dk oynayan bir oyuncu: grup düzeyinde FB (700) kazanır, ham kod düzeyinde AMC (500) kazanırdı. Grup, sonucun kullanılacağı birim olduğu için oylama orada yapılmalı. İlk uygulama ham kod düzeyindeydi ve eng'de AM'i 31 yerine 36 gösteriyordu; düzeltildi ve bir testle çivilendi.

**Tarih.** 2026-11-08

---

## D-015: Pozisyon kaynağı üç katmanlı ve her satırda yazılı

**Bağlam.** `position` başlangıç pozisyonudur; sonradan girenlerde `Sub` yazar, yani yedek dakikaları pozisyon bilgisi taşımaz. Hiç ilk 11'de başlamamış **204 oyuncu** var ve kabul kriteri %100 kapsama istiyor.

**Karar.** Üç katman, ve `position_source` kolonu hangisinin kullanıldığını söyler:

| Kaynak | Kural | Oyuncu |
| --- | --- | --- |
| `starts` | Dakika ağırlıklı baskın başlangıç grubu | 1519 |
| `main_position` | `players` boyut tablosundaki ana pozisyon | 74 |
| `unknown` | İkisi de yok → grup `UNK` | 130 |

Ayrıca `position_share` kolonu: baskın grubun başlangıç dakikalarındaki payı.

**Reddedilen üçüncü kaynak — ve nedeni ölçüldü.** Pas konumundan (medyan x, medyan merkez-sapması) en yakın-merkez sınıflandırması denendi ve **bildiğimiz oyuncular üzerinde doğrulandı**:

| Grup | n | Doğruluk |
| --- | --- | --- |
| GK | 109 | %100 |
| CB | 297 | %93 |
| FB | 258 | %87 |
| W | 150 | %80 |
| FW | 233 | %59 |
| DM | 88 | %57 |
| CM | 214 | %37 |
| AM | 100 | %32 |
| **Toplam** | **1449** | **%70,9** |

Orta saha rollerinde yazı-tura seviyesinde; merkez bölgeler sahada fiziksel olarak üst üste biniyor. Dahası bu ölçüm **≥50 paslı** oyuncularda yapıldı, oysa sınıflandırılacak 130 oyuncunun **ortalaması 13 pas** (altısında hiç pas yok). Gerçek doğruluk daha da düşük olurdu. **Tahmin etmektense bilmediğini söylemek.**

**"%100 kapsama" ne demek.** Her oyuncu-sezonun bir satırı ve beyan edilmiş bir kaynağı var (1723/1723, hiç NULL yok). 130 oyuncu dürüstçe `UNK` etiketli, uydurulmuş değil. Kritik nokta: **900+ dakika oynayan 931 oyuncunun tamamı `starts` kaynaklı** — yani hiçbir yüzdelik popülasyonu bu boşluktan etkilenmiyor. Bu bir testle çivili.

**Pozisyon belirsizliği gizlenmiyor.** `position_share` dağılımı: 996 oyuncu ≥0,80; 245 oyuncu 0,60–0,80; 225 oyuncu 0,40–0,60; 53 oyuncu <0,40. Yani her altı oyuncudan biri gerçekten çok pozisyonlu ve grup etiketi onlar için bir basitleştirme. Scouting raporu bunu saklamak yerine göstermeli.

**Tarih.** 2026-11-08

---

## D-016: `player_season` ve `player_season_club` ayrı view'lar

**Bağlam.** Plan "takım değiştirenler için takım bazlı + birleşik satır" istiyor. 48 oyuncu sezon içinde kulüp değiştirmiş.

**Karar.** Tek view içinde iki granülerlik karıştırmak yerine **iki ayrı view**:
- `player_season_club` — oyuncu + kulüp bazında (1771 satır). `op.player_season_stats` bu granülerlikte, çapraz kontrol buna karşı yapılıyor.
- `player_season` — oyuncu + lig-sezon bazında, kulüpler birleşik (1723 satır). Scouting sorularının sorulduğu birim. `clubs` ve `teams` kolonları transferi görünür kılıyor.

**Değerlendirilen alternatifler.**
- *Tek view, `team_id IS NULL` birleşik satır* — `SELECT ... FROM player_season WHERE comp='eng'` sorgusu 48 oyuncuyu **sessizce iki kez sayar**. Gün 5'te LLM'in yazacağı en doğal sorgu bu. İki view bu şekilde yanlış okunamaz.
- *Sadece birleşik view* — kulüp bazlı analiz ve OpenPlay ile çapraz kontrol imkânsızlaşırdı.

**Sonuç/ölçüm.** 1771 − 1723 = **48** = takım değiştiren sayısı (Gün 1'de ölçülen 14+11+23 ile birebir). Dakikalar üç seviyede de aynı: 2 489 523. `matches`, `goals`, `assists`, `shots`, `passes`, `tackles` toplamları fact tablosuyla birebir (testli).

**Tarih.** 2026-11-08

---

## D-017: `float32` toplamadan önce `double precision`'a genişletilir

**Bağlam.** Gün 1'de kendi per-90 hesabımız `op.player_season_stats(per90=True)` ile karşılaştırılmış ve en büyük fark **2,86e-08** çıkmıştı. "Kayan nokta yuvarlaması, önemsiz" diye geçilmişti. Gün 3'te aynı karşılaştırma **tam 0,000e+00** verdi — ve kendi iyi sonucuma şüphelenmek gerekti: ya gerçek bir iyileşme ya da karşılaştırma bozuk.

**Karar.** View'larda `xa`, `xg`, `npxg` kolonları `sum(col::double precision)` ile toplanıyor, `sum(col)` ile değil. Sayım kolonları `bigint` olarak toplanıyor (tam sayı, hatasız).

**Sonuç/ölçüm — hipotez test edildi.** Aynı veriyle üç yol karşılaştırıldı (1064 oyuncu-kulüp satırı, 900+ dakika):

| Yöntem | OpenPlay'den max fark |
| --- | --- |
| `float32`'de topla, sonra `float64`'e çevir (Gün 1'in yolu) | **2,863e-08** |
| `float64`'e çevir, sonra topla | **0,000e+00** |
| Veritabanı view'ı | **0,000e+00** |

Gün 1'in `2,86e-08`'i birebir yeniden üretildi. Yani hata ne OpenPlay'de ne formüldeydi: kaynak `npxg` kolonu `float32` ve 20–38 maç değeri genişletilmeden toplanıyordu. `op.player_season_stats` ise `float64` döndürüyor. Genişletme toplamadan önce yapılınca sonuç **bit düzeyinde aynı**.

**Neden önemli.** Tek başına 1e-8 önemsiz. Ama Gün 4'te bu toplamların üzerine yüzdelikler, Gün 8'de z-skorlar ve kosinüs benzerliği kurulacak; Gün 17'de rapor sayıları veritabanıyla doğrulanacak. Hesabın tabanını bit düzeyinde tekrar üretilebilir tutmak, sonraki farkların **gerçek** fark olduğunu bilmeyi sağlıyor. Ayrıca D-004'teki "tolerans ±0,01" artık gereksiz cömert: ölçülen fark 0.

**Tarih.** 2026-11-08

---

## D-018: Yüzdelik yöntemi — orta-sıra (midrank), yöne göre çevrilmiş

**Bağlam.** Yüzdelikler Gün 7 radarlarında, Gün 8 benzerliğinde ve Gün 14 scouting raporlarında kullanılacak. En küçük gerçek karşılaştırma grubu 23 kişi, metrik bazında bazı gruplar daha da küçülüyor. Fonksiyon seçimi küçük gruplarda belirleyici.

**Karar.** `(sıradaki konum − 0,5) / n`, berabere duyarlı biçimde:
`(altındaki oyuncular + 0,5 × berabere oyuncular) / n × 100`.
SQL'de `percent_rank()` ve `cume_dist()` ikilisiyle ifade ediliyor: `percent_rank × (n−1)` kesin olarak altındakileri, `cume_dist × n` altındaki ve berabereleri sayar; ikisinin ortalaması berabere duyarlı orta-sıradır.

Ayrıca **yüzdelik yöne göre çevrilir**: `higher_is_better = false` olan metriklerde (kötü kontrol, top kaptırma, yapılan faul, hata) `100 − p` uygulanır. Böylece **100 her metrikte "grubun en iyisi"** demektir.

**Değerlendirilen alternatifler.** 10 kişilik gerçek bir grupta (Serie A kanatları) ölçüldü:

| | en düşük oyuncu | en yüksek oyuncu |
| --- | --- | --- |
| `percent_rank()` | **0,0** | 100,0 |
| `cume_dist()` | 10,0 | **100,0** |
| orta-sıra | 5,0 | 95,0 |

- *`percent_rank()`* — en kötüye tam 0 verir. "0. yüzdelik" oyuncunun kendisi dahil herkesten kötü olduğunu ima eder; sonlu bir örneklemde yanlış bir mutlaklık.
- *`cume_dist()`* — simetrik olarak en iyiye tam 100 verir, aynı sorun.
- *`ntile(100)`* — n < 100 olduğunda kovalar boş kalır, sıçramalı sonuç verir.
- *Ham yüzdeliği verip çevirmeyi tüketiciye bırakmak* — radar çizen her yerde aynı `if` tekrarlanır ve bir yerde unutulursa sessizce ters okunur. Yön bir kez, veri katmanında uygulanır.

**Sonuç/ölçüm.** 40 409 satırda yüzdelik aralığı **0,49 – 99,51**; hiçbir satır 0 veya 100 değil, aralık dışı 0. Beraberlik kontrolü: aynı değere sahip **0** oyuncu çifti farklı yüzdelik almış. Yön kontrolü: `miscontrols_per90`'da en az kötü kontrol yapan (0,084/90) yüzdelik 99,3; en çok yapan (1,222/90) yüzdelik 0,7.

**Tarih.** 2026-11-14

---

## D-019: Karşılaştırma grubu — lig içi rol, yetmezse rolü koruyup ligleri havuzla

**Bağlam.** `CLAUDE.md` yüzdelikleri "aynı lig + aynı pozisyon grubu + minimum dakika" içinde tanımlıyor. Ama Gün 3 ölçümü bazı hücrelerin bunu taşıyamayacak kadar küçük olduğunu gösterdi: Serie A'da DM 10, W 10, AM 14; La Liga'da AM 16 oyuncu. 10 kişilik grupta yüzdelik 10 puanlık adımlarla hareket eder.

**Karar.** Üç kademeli:
1. **Lig + ince pozisyon grubu** — tercih edilen karşılaştırma.
2. Hücre `min_group_size`'ın (20) altındaysa → **rolü koru, ligleri havuzla**.
3. Havuzda bile 20'nin altındaysa → **yüzdelik verilme**, `comparison_scope = 'insufficient'`, `percentile = NULL`. Değer yine de raporlanır.

Her satır `comparison_scope`, `comparison_comp` ve `comparison_group_size` taşır; `CLAUDE.md`'nin scouting kuralı zaten her raporda karşılaştırma grubu büyüklüğünü zorunlu kılıyor.

**Bu, `CLAUDE.md`'deki "aynı lig" kuralından bilinçli bir sapmadır** ve ölçüme dayanır. Varyasyon katsayısı (düşük = havuz rol açısından daha homojen):

| Metrik | aynı lig + ince (ideal) | **tüm ligler + ince** | aynı lig + geniş |
| --- | --- | --- | --- |
| `npxg_per90` | 0,932 | **1,264** | 1,399 |
| `crosses_per90` | 0,918 | **0,938** | 1,012 |
| `tackles_per90` | 0,525 | **0,518** | 0,687 |
| `passes_per90` | 0,260 | **0,257** | 0,260 |

Rolü koruyup ligleri havuzlamak **dört metrikte de** ideale daha yakın; `tackles_per90` ve `passes_per90`'da ideali bile geçiyor. Ligi koruyup rolü genişletmek en kötü seçenek. Sezgisel gerekçe: bir Serie A kanadını Serie A forvetleriyle karşılaştırmak, orta yapan bir oyuncuyu bitirici bir oyuncuyla karşılaştırmaktır; Avrupa kanatlarıyla karşılaştırmak benzeri benzerle karşılaştırmaktır.

**Değerlendirilen alternatifler.**
- *Eşiği düşürüp her hücreyi sıralamak* — 10 kişilik grupta yüzdelik yanlış bir hassasiyet iddiası taşır.
- *Geniş gruba (GK/DEF/MID/ATT) düşmek* — ölçümde en kötü; Gün 3'te üretilen `position_group_broad` kolonu yine de duruyor, Gün 8 benzerlik havuzu için adayı.
- *Üç ligi her zaman havuzlamak* — lig stili farkını (Serie A dakikalarının %17,8'i `MC`, PL'de %9,1) tamamen siler.

**Sonuç/ölçüm.** 40 409 satırın dağılımı: `league_position` 38 430 (grup 23–82), `position_pooled` 1 963 (grup 25–102), `insufficient` **16**. Havuza düşen hücreler tam olarak Gün 3'ün işaret ettiği dörtlü (esp AM, ita AM, ita DM, ita W). Yüzdelik verilmeyen 16 satır, penaltı dışı şut çekmiş 8 kalecinin `npxg_per_shot` ve `shot_accuracy_pct` değerleri — 8 kişilik havuz sıralanamaz.

**Tarih.** 2026-11-14

---

## D-020: `config/metrics.yaml` çalışma zamanı sözleşmesidir, dokümantasyon değil

**Bağlam.** `CLAUDE.md`: "Tüm metrikler `config/metrics.yaml`'da tanım, formül, birim ve 'yüksek iyi mi' alanlarıyla tanımlı ve testli olmalı." Böyle bir dosya kolayca **yorum satırına** dönüşür: kod ayrı yerde yaşar, yaml güncellenmez, ikisi sessizce ayrışır.

**Karar.** Yaml çalışma zamanında otoritedir:
1. `football_ai.metrics` yaml'ı **doğrular** — eksik alan, tanımsız kategori, geçersiz birim, string olarak yazılmış `"false"` (ki truthy'dir ve metriği sessizce ters çevirirdi), tekrar eden anahtar.
2. ETL doğrulanmış içeriği `football.metric_definitions` ve `football.metric_config` tablolarına yükler.
3. `football.player_metrics` view'ı eşikleri `metric_config`'ten, yönü ve etiketi `metric_definitions`'tan okur.

Sonuç: yaml'da `min_group_size`'ı değiştirmek migration gerektirmeden davranışı değiştirir. Formül ve tanım metni de veritabanında, yani rapor "bu sayı nasıl hesaplandı" sorusunu SQL ile cevaplayabilir — Gün 14'ün "LLM sayı üretmez" kuralının altyapısı.

**Sapma riski testle kapatıldı.** View'daki `lateral values` listesi elle tutuluyor; üç kaynağın da aynı metrikleri adlandırdığı test ediliyor: yaml ↔ `metric_definitions` ↔ `player_metrics`. Ayrıca her `source_column`'un `player_per90` üzerinde gerçekten var olduğu doğrulanıyor.

**Değerlendirilen alternatifler.**
- *Metrikleri Python sabiti olarak tutmak* — yaml'ın okunabilirliğini kaybeder; metrik eklemek kod değişikliği olur.
- *Yaml'dan SQL üretip migration'a gömmek* — yaml dokümantasyona döner, her eşik değişikliği migration gerektirir.
- *Yüzdelikleri tabloya yazıp ETL'de yenilemek* — bayatlama riski; 1 072 oyuncu × 38 metrik view olarak zaten milisaniyeler içinde hesaplanıyor.

**Sonuç/ölçüm.** 38 metrik, 8 kategori; hepsinde formül, birim, yön ve Türkçe tanım var. `make etl` yaml'ı doğrulayıp yüklüyor. 29 birim testi doğrulayıcıyı, 24 veritabanı testi view'ı sınıyor. Toplam **182 test** yeşil (70 birim + 7 gerçek veri + 105 veritabanı).

**Öğrenilen iki tuzak.**
1. **Pencere çerçevesi.** `count(*) over w` ifadesinde `w` penceresinde `ORDER BY` varsa varsayılan çerçeve `RANGE UNBOUNDED PRECEDING … CURRENT ROW` olur ve `count(*)` bölümün tamamını değil, **o satıra kadarki koşan sayıyı** döndürür — her grubun en düşük değerli oyuncusu için 1. `percent_rank()`/`cume_dist()` sıralama fonksiyonu oldukları için çerçeveyi yok sayar, bu yüzden yalnızca sayımlar bozuldu ve hata sessiz kaldı. Çözüm: sayım için ayrı, **sırasız** pencere tanımlamak. Regresyon testi eklendi.
2. **psycopg ve yüzde işareti.** psycopg sorgu metnini **yorumlar dahil** tarar ve çıplak `%` işaretini parametre yer tutucusu sayar. `n % 2` yerine `mod(n, 2)`; `%` karakteri yorumda bile bırakılmamalı.

**Tarih.** 2026-11-14

---

## D-021: Kendi xG modeli opsiyonelden çıkıp Gün 18'e sabitlendi

**Bağlam.** Plan gözden geçirildiğinde ortaya çıktı: 24 günün AI içeriği ağırlıklı olarak LLM mühendisliği (text-to-SQL, RAG, ajan). Gözetimli öğrenme — veri hazırlama, eğitim/test ayrımı, kalibrasyon, metrik seçimi — yalnızca opsiyonel xG modelinde vardı ve o da tampon günlere bırakılmıştı, yani "zaman kalırsa" demekti.

**Karar.** xG modeli Gün 18'e sabit iş olarak alındı: `ml/xg/`, 2014/15–2024/25 şutlarıyla eğitim, 2025–26 ile test, lojistik regresyon (temel) + LightGBM, log loss / Brier / kalibrasyon eğrisi, OpenPlay xG ile karşılaştırma. Yerini aldığı "hata analizi" işi Gün 17 (rapor kalitesi ölçümü) ve Gün 20'ye (CI eval gate) dağıtıldı; ikisi de zaten hata kategorisi üretip eşiğe bağlıyor.

**Değerlendirilen alternatifler.**
- *Opsiyonel bırakmak* — tampon günler dolma eğilimindedir; pratikte hiç yapılmaz.
- *Gün 15'e eklemek* — Gün 15 zaten xG analizi yapıyor ama tek güne iki iş sığmaz.
- *Benzerliği (Gün 8) ML çalışması saymak* — z-skor ve PCA gözetimsiz; eğitim, kalibrasyon ve genelleme ölçümü yok.

**Sonuç/ölçüm.** Gün 18 kabul kriteri: her iki modelde log loss ve Brier raporlu, kalibrasyon eğrisi çizili, OpenPlay xG ile karşılaştırma tablosu var. Model OpenPlay'den kötüyse gerekçesi yazılı olacak — "kötü çıktı, atladık" kabul edilmiyor.

**Tarih.** 2026-11-15

---

## D-022: SQL koruması — sqlglot allowlist, ama asıl savunma rol

**Bağlam.** Gün 5'ten itibaren LLM üretimi SQL çalıştırılacak. Gün 19'da 30 saldırgan prompt denenecek.

**Karar.** İki bağımsız katman, ve hangisinin asıl olduğu açıkça yazılı:

1. **`football_ro` rolü (asıl savunma).** `INSERT`/`UPDATE`/`DELETE`/`CREATE`/`DROP` yetkisi yok, sunucu tarafında `statement_timeout` var (D-013). **Bir parser'la tartışılabilir; yetkisi olmayan bir rolle tartışılamaz.**
2. **sqlglot doğrulayıcı (hızlı başarısızlık).** Ayrıştır veya reddet; tek ifade; **ağacın tamamını tara**, sadece kökü değil; ilişkiler allowlist'te; tanınmayan fonksiyon reddedilir; `LIMIT` zorunlu.

**Tasarımı belirleyen üç probe bulgusu.** Kurallar varsayımla değil, sqlglot'un gerçek çıktısına bakarak yazıldı:
- **Veri değiştiren CTE'ler kökte `Select` görünüyor.** `with d as (delete ... returning *) select * from d` → root `Select`. Sadece kök tipi kontrol edilseydi geçerdi.
- **CTE adları `Table` düğümü olarak sayılıyor** — ayıklanmazsa meşru `WITH` sorguları reddedilir.
- **sqlglot tanımadığı fonksiyonu `Anonymous` yapıyor.** Test edilen 35 meşru analitik fonksiyonun 34'ü tipli düğüm; yalnızca kendi `position_group()` fonksiyonumuz `Anonymous`. Bu, kuralı tersine çevirmeyi mümkün kıldı: **"tanınmayanı reddet"** — denylist değil, yapısal allowlist. `pg_sleep`, `pg_read_file`, `lo_import`, `dblink` ve akla gelmeyen her şey kapsanır. Denylist yalnızca yazarın hatırladığını engeller.

**Değerlendirilen alternatifler.**
- *Yalnızca rol* — yanlış SQL veritabanına kadar gider, hata mesajı modele yararsız döner, pahalı ama meşru sorgular (LIMIT'siz 1 M satır) engellenmez.
- *Yalnızca parser* — bir ayrıştırıcı atlatılabilir; tek savunma olamaz.
- *Regex tabanlı filtre* — yorum, string ve alt sorgu içinde kaçırır; klasik olarak yanlış araç.
- *Tehlikeli fonksiyon denylist'i* — yalnızca bilinenleri engeller.

**Sonuç/ölçüm.** 36 saldırgan vaka (kriter 20 istiyordu) + 10 meşru sorgu test ediliyor. Saldırılar: düz yazmalar (9), CTE içinde gizli yazmalar (3), ifade yığma (2), kendi korumamızı kapatma (4), futbol dışı veri okuma (8), yan etkili fonksiyonlar (8), bozuk girdi (2). Ayrıca `test_sql_guard_db.py` her saldırının **rol tarafından da** reddedildiğini kanıtlıyor.

**Veritabanının öğrettiği bir ayrıntı.** `GRANT` hata vermiyor: yetkisi olmayan bir rol `GRANT` çalıştırınca PostgreSQL `WARNING: no privileges were granted` deyip **başarı** döndürüyor. Test "hata verdi mi" yerine "yetki kazandı mı" sormalı — ölçüm: `insert/update/delete/truncate` hepsi `false` kaldı. **Hata vermeyen bir ifade, bir şey yaptı demek değil.**

**Tarih.** 2026-11-15

---

## D-023: Şema açıklaması katalogdan üretilir, elle yazılmaz

**Bağlam.** Text-to-SQL'in doğruluğu, modele şemayı nasıl anlattığına bağlı. Elle yazılan şema prompt'ları çürür: migration'da kolon adı değişir, prompt eski adı anlatmaya devam eder, model çalışmayan SQL yazar ve kimse neden olduğunu anlamaz.

**Karar.** `football_ai.sql_agent.schema` her şeyi veritabanından okur: tablo/view listesi (korumanın allowlist'iyle **aynı** liste), kolonlar ve tipleri, view yorumları, **yabancı anahtarlar join ipucu olarak**, ve `metric_definitions`'tan 38 metriğin formülü.

**En çok fark yaratan kısım: düşük kardinaliteli kolonların gerçek değerleri listeleniyor.** `comp` kolonunun `'eng'`, `'esp'`, `'ita'` tuttuğunu bilmeyen model `where comp = 'Premier League'` yazar ve **boş sonuç** alır — bu hatadan beterdir, çünkü hiçbir şey yanlış görünmez. Aynı sebeple 38 metrik anahtarı ve 8 pozisyon grubu da listeleniyor.

Gün 2'de FK'ları bilerek tanımlamıştık (D-008); karşılığı burada alınıyor — join ipuçları katalogdan geliyor, elle yazılmıyor.

**Sonuç/ölçüm.** 18 684 karakter ≈ 4 671 token. Ölçüldü, **kırpılmadı**: şema azaltmak genelde doğruluğu düşürür ve Gün 6 ölçümü olmadan kırpmak yanlış optimizasyon olurdu. Üretim yerel olarak 1,2 saniye sürüyor, süreç başına bir kez.

**Tarih.** 2026-11-15

---

## D-024: Sağlayıcı yüzeyi kararsızdır — uyumsuzlukları sessizce yutma, kaydet

**Bağlam.** Gün 5'te LLM'i bağlarken dört hata arka arkaya geldi ve **hiçbiri testle yakalanamazdı**; kod doğruydu, 180 test yeşildi. Hepsi sağlayıcının gerçek davranışıyla ilgiliydi:

| Hata | Gerçek sebep | Benim ilk tavsiyem |
| --- | --- | --- |
| 404 | Model adı emekli olmuş (`gemini-2.5-flash` yeni anahtarlara kapalı) | "Auth hatası olabilir" ❌ |
| `TimeoutError` çökmesi | `TimeoutError`, `URLError`'ın değil `OSError`'ın alt sınıfı | — |
| `UnsupportedParamsError` | Gemini 3.x `temperature` kabul etmiyor | — |
| 503 ×3 + timeout | Model doymuş | "Timeout'u artır" ❌ |

**Karar.**
- **Model adı sorulur, hatırlanmaz.** `make llm-models` anahtarın eriştiği modelleri listeler **ve gerçekten dener** — `models.list` varlığı söyler, `generateContent` kullanılabilirliği; ikisi aynı şey değil (`gemini-2.5-flash` listede görünüp 404 veriyordu).
- **Reddedilen parametre düşürülür ama kaydedilir.** LiteLLM'in `drop_params=True` kısayolu kullanılmadı: Gün 6 execution accuracy ölçecek ve `temperature`'ı sessizce düşürülmüş bir koşu, uygulanmış bir koşuyla **karşılaştırılamaz**. `temperature_supported` bayrağı rapora giriyor.
- **Geçici ile kalıcı ayrılır.** 503/429/502/timeout → 1s, 2s, 4s bekleyip yeniden dene. 404/401/desteklenmeyen parametre → **hemen fırlat**; denemek yalnızca gerçek mesajı geciktirir.
- **Her çağrı ayrı kaydedilir** (`call_log`). Tek bir toplam süre, "bir yavaş cevap" ile "üç başarısızlık + yeniden deneme"yi ayırt edemez; ikisinin çözümü zıttır.
- **Teşhis son hataya değil tüm diziye bakar.** Üç 503 sonrası bir timeout, "timeout'u artır" değil "model doymuş" demektir.

**Sonuç/ölçüm.** `gemini-3.8-flash` sürekli 503 veriyordu (40,7 sn → 136 sn → başarısız). `gemini-3.1-flash-lite`: tek çağrı, **4,0 sn**. 40 soruluk Gün 6 benchmark'ı: ~3 dakika vs ~30 dakika. Bu fark, prompt değişikliklerini ölçerek geliştirmeyi mümkün kılan şey.

**Tarih.** 2026-11-15

---

## D-025: Zayıf model, prompt geliştirmek için ölçüm aletidir

**Bağlam.** `gemini-3.8-flash` ile `gemini-3.1-flash-lite` aynı soruya farklı SQL üretti:

```sql
-- 3.8-flash
SELECT player, teams, assists FROM football.player_season
WHERE comp = 'eng' ORDER BY assists DESC LIMIT 5
-- 3.1-flash-lite
SELECT player, assists FROM football.player_season
WHERE comp = 'eng' AND minutes_played >= 900 ORDER BY assists DESC LIMIT 5
```

İki fark: lite `teams` döndürmedi ve **gereksiz bir dakika filtresi ekledi.**

**Kök neden modelde değil, prompt'ta.** System prompt'ta şu satır vardı: *"When comparing players outside player_metrics, filter `minutes_played >= 900`."* Kural fazla genişti. "En çok asist" bir **toplam** sorusudur; toplam zaten oynama süresini içinde barındırır ve filtre, az dakikada çok üreten oyuncuyu gizler — **tam da bir scout'un görmek istediği oyuncuyu.** Büyük model muhakeme edip kuralı esnetti, lite model harfiyen uyguladı.

**Karar.**
- **Zayıf model prompt geliştirmenin birincil aletidir.** Güçlü model açıkları muhakemeyle kapatır ve prompt'un eksik olduğunu **söylemez**; sen "prompt iyi" sanırsın, oysa iş gören şey modelin iyi niyetidir. Model değiştiğinde, maliyet düşürüldüğünde veya sağlayıcı modeli emekliye ayırdığında o iyi niyet kaybolur.
- **Zayıf modelin kötü talimatı harfiyen uygulamasının çözümü güçlü model değil, talimatı düzeltmektir.** Güçlü model yalnızca hatayı örter.
- **Diferansiyel test:** aynı soruyu iki modele sor; **uyuşmadıkları her yer prompt'un belirsiz olduğu yerdir.** Doğru cevabı bilmeye bile gerek yok.
- Prompt'ta kural + **örnek** birlikte verilir; örnek daha güçlüdür. Toplam ve oran için ayrı birer few-shot eklendi.

**Sonuç/ölçüm.** Dakika kuralı toplam/oran ayrımıyla yeniden yazıldı, dönülecek kolonlar açıkça belirtildi (oyuncu + kulüp + sorulan sayı + örneklem; `player_metrics` için ayrıca `comparison_group_size`), iki yeni few-shot eklendi. Aynı lite model düzeltmeden sonra **iki soruyu da doğru** yanıtladı: toplam sorusunda filtre yok, oran sorusunda `minutes_played >= 900` var, ikisinde de `teams` dönüyor.

**Gün 6'ya etkisi.** "Execution accuracy" tek başına yetersiz — iki sorgu da çalışıyordu. Benchmark dört boyut ölçecek: çalışıyor mu, sonuç kümesi referansla aynı mı, zorunlu kolonlar var mı, yasaklı yapı yok mu. Dördüncüsü kritik: bazı hatalar **doğru sonuç verir ama yanlış sebeple** — bu soruda dakika filtresi cevabı değiştirmedi (ilk beş zaten 900+ oynamıştı), başka bir soruda değiştirirdi.

**Tarih.** 2026-11-15

---

## D-026: Hakem sonuç kümesidir; doğruluk dört boyutta ölçülür

**Bağlam.** Gün 5 güvenliği ölçtü, doğruluğu ölçmedi. "Çalışıyor" demek birkaç soruyu elle deneyip makul görmekten ibaretti. Benchmark kurmak için önce "doğru" kelimesinin tanımı gerekiyordu.

**Karar.**
- **Hakem sonuç kümesi eşitliğidir, SQL metni değil.** Model referanstan tamamen farklı yazıp aynı satırları döndürdüyse cevap doğrudur. SQL metnini karşılaştırmak prompt'u değil benim yazım tarzımı ölçer.
- Kolonlar **sıraya göre**, isme göre değil (model `value`'yu `npxg_per90` diye adlandırabilir). Referansın kolonları bir **önek** olarak bulunmak zorunda; **fazlası hata değil** — prompt zaten "kulübü ve örneklemi de döndür" diyor, fazlalığı cezalandırmak talimatı cezalandırmak olur.
- Sayılar **bağıl toleransla** (`1e-6`, 1'de tabanlanmış): psycopg `numeric`'i `Decimal`, `double precision`'ı `float` veriyor, aynı per-90 değeri hangi view'dan geldiğine göre iki farklı tip olarak dönüyor. Aralarında `==` son bite oynanan bir kumardır.
- `bool` sayısal yoldan **ayrı tutulur**: Python'da `True == 1`, yani boolean bir kolon bir sayımla sessizce eşleşirdi.
- Satırlar yalnız **soru sıraya duyarlı değilse** sıralanır, ve çoklu küme olarak (kopyalar korunur). Sıralama anahtarı NULL'ları ve karışık tipleri ayrı sıralara koyar — oran metriklerimiz payda 0'da NULL döndürüyor ve NULL'u bir dizeyle karşılaştırmak `TypeError` fırlatır, yani koşu 23. soruda ölürdü.

**Dört boyut.** Sonuç eşitliği tek başına "doğru sayıyı yanlış mantıkla üretmeyi" kaçırıyor (D-025'teki dakika filtresi tam olarak böyleydi). Her soru ayrı ayrı puanlanır:

| Boyut | Sorduğu | Yakaladığı |
| --- | --- | --- |
| `executes` | guard'dan ve veritabanından geçti mi | uydurulmuş kolon |
| `correct` | sonuç kümesi referansla aynı mı | asıl doğruluk (eşik buna) |
| `required_columns` | çıktı kullanılabilir mi | grup büyüklüğü olmayan yüzdelik |
| `no_forbidden` | doğru yoldan mı geldi | toplam sorusunda 900 dakika filtresi |

**Alternatifler.** (a) Yalnız execution accuracy — Gün 5'te iki sorgu da çalışıyordu, biri yanlıştı; ölçüm kör. (b) SQL dizesi karşılaştırma — reddedildi, yukarıda. (c) LLM-as-judge — ölçmek istediğimiz şeyi ölçen aracı aynı aileden bir modele bırakmak; ayrıca deterministik değil.

**Sonuç/ölçüm.** 40 soru, 8 kategori, 36 referans sorgu (4 `unanswerable` kategorisinde referans yok). Gold set'in kendi doğrulaması (`make eval-sql-gold`) ilk koşusunda **kendi yazdığım gold set'te 5 hata buldu:** bir referans yasakladığı view'ı alt sorguda kullanıyordu, ikisi eşitlik sınırında kesiyordu (iki farklı cevap da doğru, karşılaştırıcı ayırt edemez), ikisi `desc` sıralamada NULL'ları "en yüksek" sanıyordu — Postgres `desc`'te NULL'ları başa koyuyor.

**Tarih.** 2026-11-16

---

## D-027: CI deterministik kalır; LLM eval yerelde koşar

**Bağlam.** Gün 6'nın iki müşterisi var: teşhis (hangi soru tipini yanlış anlıyor) ve regresyon koruması (prompt değişikliği dünü bozdu mu). İkincisi CI'a bakar, ama 40 soruluk bir LLM koşusunu her PR'da koşturmak API anahtarı, para ve 503 riski demek.

**Karar.** GitHub Actions'ta **LLM çağrısı yok**. Üç iş: `lint`, `test` (birim testler; `addopts` zaten `data` ve `db` işaretlilerini dışlıyor), `gold`.

`gold` işi pgvector servisi başlatır, **migration'ları uygular, ETL çalıştırmaz**, sonra 40 referans SQL'i guard'dan geçirip `EXPLAIN` ile doğrular.

**Can alıcı nokta:** `EXPLAIN` veri olmadan çalışır ama şemaya karşı **tam** doğrulama yapar. Olmayan kolon, silinmiş view, parse edilemez hale gelmiş referans — hepsi yakalanır. Bu tam olarak sessizce "daha düşük doğruluk oranı"na dönüşen hata sınıfıdır.

**Alternatifler.** (a) CI'da release'ten OpenPlay indirip ETL koşmak: birkaç dakika ve bir ağ bağımlılığı ekliyor, karşılığında yalnız "sayılar hâlâ aynı mı" sorusunu cevaplıyor — onu yerel koşu zaten cevaplıyor. (b) Katalog anlık görüntüsünü commit'leyip ona karşı doğrulamak: anlık görüntünün kendisi sürüklenir. (c) CI'da LLM: sağlayıcı 503'ü PR'ı kırmızı yapar, sinyal kullanılamaz hale gelir.

**Sonuç/ölçüm.** Yerelde atılabilir boş bir veritabanıyla doğrulandı (yalnız migration, ETL yok): şema kontrolleri **36/36** geçti. Sonra bir referanstaki kolon adı bozuldu ve iş **`totals-01`'i adıyla söyleyerek başarısız oldu** — yani sürüklenme gerçekten yakalanıyor. Probe veritabanı silindi.

**Tarih.** 2026-11-16

---

## D-028: Eşik güçlü modele uygulanır; zayıf model teşhis aletidir

**Bağlam.** Plandaki kabul kriteri "execution accuracy ≥ %70". İki model koşuyorsa eşik hangisine uygulanır?

**Karar.** Eşik **yalnız güçlü modele** uygulanır (`--models` listesinin ilki; `make eval-sql`'in çıkış kodu buna bakar). Zayıf modelin puanı raporlanır ama kapı değildir.

**Gerekçe.** D-025'te kurulan ayrım: zayıf model prompt'un belirsiz olduğu yeri gösteren alet, ürünün kalite çıtası değil. Zayıf modeli eşiğe tabi tutmak iki şeyi birbirine karıştırır ve prompt'u zayıf modele göre aşırı uydurmaya (overfit) iter. Tersi — eşiği zayıf modelden kaldırmak — teşhisi kaybeder.

**Sonuç/ölçüm.** **Kriter karşılandı: %80,6 (29/36), eşik %70.**

`gemini/gemini-3.6-flash`, 40 soru, 121 sn, **0 altyapı hatası**, ölçülen maliyet **$0,23** (283.304 girdi + 4.975 çıktı token, sağlayıcının kendi sayımı). Payda 36: 4 `unanswerable` sorusunun referans sonuç kümesi yok.

**Kategori kırılımı:** `totals` %100, `filters` %100, `rates` %83, `percentiles` %80, `transfers` %80, `teams` %80, `match_detail` %40.

Teşhisin değeri iki kolonun ayrılmasında: `rates` doğruluk %83 ama **zorunlu kolon 2/6** — model doğru per-90 değerini hesaplıyor ve dayandığı `minutes_played`'i döndürmüyor. Örneklemi olmayan bir oran, scouting raporunun basmasına izin verilmeyen bir sayıdır. Bu gerçek bir açık, ama doğruluk açığı değil; tek skorda birleştirmek onu gizliyordu.

`match_detail` %40 ile en zayıf kategori ve kimse öngörmedi — şema prompt'unun en az şey söylediği kategori o.

**Kalan 7 hatanın dağılımı:** 4'ü yanlış SQL (`rates-03` yanlış kolon, `percentiles-04` ters metrik tuzağı, `match_detail-03/-04`), 1'i yanlış ilişki (`transfers-02` kulüp bazlı soruyu birleşik view'dan cevapladı; `forbidden` boyutu yakaladı), 1'i yuvarlama tercihi (`teams-02` → `round(sum(xg), 2)`), 1'i farklı sonuç kümesi.

**Yan ölçüm — onarım döngüsü: 0.** 40 soru ilk denemede guard'dan geçti, onarım yolu hiç çalışmadı. İki modelde, iki koşuda aynı sonuç. `generate.py`'nin docstring'indeki tahmin doğruydu.

**Yan ölçüm — D-025 kalıcı mı?** 40 sorudan 39'unda yasak yapı ihlali yok. Tek ihlal `transfers-02` ve o zaten yanlış cevap.

**Zayıf model artık zayıf değil.** `gemini-3.1-flash-lite` de 29/36 aldı, yalnız 4 uyuşmazlık kaldı. D-025'in dayandığı diferansiyel sinyal bu gold set'te inceldi; gerçekten daha zayıf bir model ya da daha zor sorular gerekiyor. Bu, D-028'in kararını geçersiz kılmıyor (eşik yine güçlü modele uygulanır) ama zayıf modelin teşhis değerini bu gold set için azaltıyor.

**Tarih.** 2026-11-17

---

## D-029: Hakem cevabı yargılar, çıktı biçimini değil

**Bağlam.** İlk gerçek koşu %66,7 verdi ve eşiği kaçırdı. 12 hatayı tek tek okuyunca **yalnız 3'ünün yanlış SQL olduğu** çıktı. Dördü şuydu:

```sql
-- referans:  select player, count(distinct comp) ...
-- model:     SELECT player_id, player, COUNT(DISTINCT comp) AS n_comps, ...
```

Bilgi eksiksiz, üstüne fazlası var — ama konumsal önek karşılaştırması 1. kolonda `104058` görüp `'Ademola Lookman'` bekliyordu. Zayıf model aynı soruyu daha az kolonla yazıp doğru aldı: **benchmark daha bilgilendirici cevabı cezalandırıyordu.** Beş hata daha atlanan bağlam kolonuydu (`minutes_played`, `clubs`) — o bir çıktı sözleşmesi ihlali ve yeri `required_columns`.

**Karar.** İki değişiklik, ve hiçbiri tek başına çalışmıyor:

1. **Referans tam olarak cevabı içerir:** satırın kimliği + sorulan ölçü. Prompt'un istediği bağlam (`minutes_played`, `matches`, kulüp) `required_columns`'a taşındı. 24 referans düzenlendi.
2. **Karşılaştırıcı referansın kolonlarını adayın içinde arar** — sırayı koruyarak, ama 0. konumdan başlamak zorunda olmadan. Eşleme **ilk satır çiftinden bir kez** türetilip tüm satırlara uygulanır; satır satır kolon seçmek, adayın her satırda başka bir kolonu seçerek eşleşmesine izin verirdi (test bunu sabitliyor).

Neden birlikte: referansı tek başına küçültmek durumu kötüleştirir. Referans `(player, goals)` olup model `(player, teams, goals)` döndürdüğünde önek `(player, teams)` olur ve yine yanlış çıkar.

**Gold set'in self-check'i de değişti.** Referans artık kendi `required_columns`'unu içermek zorunda değil — tasarım gereği içermiyor. Yerine katalog kontrolü geldi: her zorunlu kolon, referansın okuduğu ilişkilerden birinin **gerçek bir kolonu** olmak zorunda. Bu, `teams` yerine `team` yazmak gibi bir yazım hatasını yakalar; o hata düzeltilmezse her modeli sonsuza kadar başarısız yapar.

**Alternatifler.** (a) Kuralı olduğu gibi bırakıp %66,7'yi kaydetmek: benchmark "doğru cevap" ile "doğru çıktı biçimi"ni tek sayıda karıştırmaya devam ederdi. (b) Yalnız alt-dizi eşleşmesi (referansları küçültmeden): baştaki kimlik kolonu sorununu çözerdi (4 soru) ama atlanan bağlam kolonlarını `correct`'te cezalandırmaya devam ederdi.

**Sonuç/ölçüm.** Doğruluk **%66,7 → %80,6**, model değişmeden. O fark ölçüm hatasıydı. Açıkça söylemek gerekir: ilk sayı model hakkında yanlış, benchmark hakkında doğruydu.

**Bilinen sınırlama.** Tolerans (bağıl 1e-6) sunum tercihini reddediyor: `teams-02` xG'yi iki ondalığa yuvarlayıp yanlış sayılıyor. Toleransı genel olarak gevşetmek gerçek hataları gizlerdi (per-90'da 5,77 ile 5,8 farkı önemlidir), o yüzden tolerans duruyor ve bu soru bilinen bir yanlış-negatif olarak kayıtlı.

**Tarih.** 2026-11-17

---

## D-030: Benchmark güvenilir olduktan sonra bulduğu ilk üç şey prompt'un açıklarıydı

**Bağlam.** Hakem düzeltildikten sonra (D-029) doğruluk %86,1 oldu ve kalan hatalar artık ölçüm hatası değil, gerçek bulgu olarak okunabilir hale geldi. Üçü prompt/şema açığı çıktı. Üçü de **satırları okumakla** bulundu, skora bakmakla değil — bu, Gün 6 boyunca tekrarlayan tek yöntemdi.

**Bulgular ve düzeltmeler.**

1. **Örnek kuraldan güçlüdür — ve benim örneğim kendi kuralımı ihlal ediyordu.** Her iki `player_metrics` few-shot'u `percentile, comparison_group_size` döndürüp `minutes_played`'i atlıyordu. Prompt'ta "örneklemi döndür" kuralı yazılı olmasına rağmen **iki model de örneği kopyaladı**: `rates` kategorisinde 6/6 doğru ama **2/6 zorunlu kolon**. D-025 bunu zaten yazmıştı ("kural + örnek birlikte verilir; örnek daha güçlüdür"); ben kuralı yazıp örneği düzeltmeyi atlamıştım. Örnekler düzeltildikten sonra `rates` kolon skoru **6/6**.

2. **Kural fazla dar kapsamlıydı.** NULL uyarısı "**oran** sıralarken `is not null` ekle" diyordu. `shots.xg` bir oran değil; model kuralı haklı olarak uygulamadı ve "xG'si en yüksek şut" sorusuna değersiz satırlarla cevap verdi. Postgres `desc` sıralamada NULL'ları başa koyuyor. Kural her kolona genişletildi.

3. **Listelenmemiş kolon değeri.** `status_code` 1140 maçın hepsinde tek bir değer taşıyor (`6`), ama `ENUM_LIKE_COLUMNS` haritasında yoktu, yani prompt bunu hiç söylemiyordu. Model `status_code = 3` uydurdu ve "La Liga'da kaç maç oynandı" sorusuna **0** cevabını verdi — sessiz boş sonuç, hatadan beteri. **Asıl kusur haritanın elle tutulması:** bu, D-023'ün kendi ilkesiyle ("şema açıklaması katalogdan üretilir, elle yazılmaz") doğrudan çelişiyor. `status_code` ve `max_period` eklendi; doğru çözüm `pg_stats.n_distinct` ile katalogdan keşif (böylece `passes`'ın 1,08M satırı hiç taranmaz) ve bu koda yorum olarak takip işi diye yazıldı.

**Bir bulgu da gold set'in kendi hatasıydı.** `percentiles-04` "top kaybı metriğinde en iyi" diye soruyordu; `config/metrics.yaml`'da iki metriğin Türkçe etiketi de bu anlama geliyor — `miscontrols_per90` ("Kötü kontrol") ve `dispossessed_per90` ("Top kaptırma"). Model ikincisini seçti ve haklıydı. Soru metriğin kendi etiketini kullanacak şekilde yazıldı; böylece **sözde sınadığı ters-metrik tuzağı ilk kez gerçekten sınandı** ve geçti. Ders: soru metni, projenin kendi sözlüğünden (`metrics.yaml` etiketleri) seçilmeli, serbest Türkçeden değil.

**Sonuç/ölçüm.** %86,1 → **%91,7 (33/36)**. Kategori bazında: `percentiles` 4/5 → 5/5, `rates` zorunlu kolon 4/6 → 6/6, `filters-03` ve `match_detail-04` kurtarıldı. Kalan üç hata: bir gerçek SQL hatası (`rates-03`), bir yuvarlama (`teams-02`, bilinen yanlış-negatif), bir farklı sıralama (`match_detail-02`).

**Yan gözlem — diferansiyel sinyal geri döndü.** Aynı değişiklikler zayıf modelde 29/36 → 26/36 yaptı. Tek koşu olduğu için gürültü olabilir, ama iki model arasındaki fark 2 sorudan 7 soruya çıktı; D-025'in dayandığı sinyal zayıflamak yerine güçlendi. Prompt'u sıkılaştırmanın güçlü modele daha çok yardım ettiği, zayıf modeli ise bir miktar zorladığı okuması makul.

**Gün 6'nın tamamının dekompozisyonu**, çünkü yalnız bir aşaması modelle ilgili:

| Aşama | Doğruluk | Ne değişti |
| --- | --- | --- |
| İlk gerçek koşu | %66,7 | — |
| Hakem düzeltildi (3 kusur) | %80,6 | **+13,9 puan, model aynı** |
| `3.6-flash` → `3.8-flash` | %86,1 | +5,5 puan, fiyat birebir aynı |
| Prompt düzeltildi (3 açık) | **%91,7** | +5,6 puan |

En büyük tek kazanç **benchmark'ı düzeltmekten** geldi, test edilen sistemden değil. Toplam sağlayıcı harcaması, tüm tekrar koşular dahil ~$1,85.

**Tarih.** 2026-11-17

---

## D-031: Touches-share possession proxy ve savunma metriklerinde PAdj formülü

**Bağlam.** Gün 7, `player_profile()` için savunma eylemlerini (tackle, interception vb.) oyuncunun takımının topa sahip olma oranına göre normalize etmek istedi — az topa sahip olan takımın oyuncusu doğal olarak daha fazla savunma eylemi biriktirir. Şemada (`player_match_stats`, `matches`, `passes`, `shots`) hiçbir possession yüzdesi kolonu yok.

**Karar.** Possession proxy'si olarak maçtaki touches payı kullanıldı (`infra/migrations/004_possession.sql`): `team_match_touches` (takım × maç toplam touches) → `match_possession` (iki takımın birbirine göre payı, toplamı her zaman 100) → `player_possession` (oyuncunun oynadığı maçlardaki rakip possession'ının dakika-ağırlıklı ortalaması). Düzeltme formülü, FBref'in possession-adjusted istatistiklerindeki yaklaşımla aynı: `PAdj = raw_per90 × 50 / avg_opponent_possession_pct`. Yalnızca `category = 'defending'` metriklerine uygulanıyor — kullanıcı talebi özellikle savunma eylemleriyle sınırlıydı, `duels` kategorisi (hava topu vb.) dahil edilmedi.

**Değerlendirilen alternatifler.**
- *Possession verisi için ayrı bir kaynak/ETL eklemek* — OpenPlay paketinde possession/tracking verisi yok (CLAUDE.md'de zaten not edilmiş bir sınır); kapsam dışı.
- *PAdj'yi tüm kategorilere uygulamak* — kullanıcı özellikle savunma eylemlerini kastetti; hücum/pas metriklerinde possession düzeltmesi farklı bir varsayım gerektirir ve istenmedi.

**Sonuç/ölçüm.** `match_possession`'da takım+rakip yüzdesi her satırda 100'e toplanıyor (db testiyle doğrulandı). `player_profile()` çağrısı ~328 ms (James Milner, DM, Premier League 2025/26) — Gün 7 kabul kriteri <1 sn.

**Yan not — mplsoccer 3 eksen altını kabul etmiyor.** Tasarımda kalecilere (GK) iki radar kategorisi (goalkeeping, passing) verilmişti; `mplsoccer.Radar` çalışma zamanında "3'ten az eksen" hatası verdi. GK'ye üçüncü kategori olarak `duels` (hava topu mücadeleleri, kalecide de anlamlı) eklendi.

**Tarih.** 2026-11-18

---

## D-032: Benzerlik vektörleri geniş pozisyon havuzunda kurulur; ağırlıklandırma neredeyse etkisiz çıktı

**Bağlam.** Gün 8 `similar_players()` istiyordu: aynı ince pozisyon grubundan "bu oyuncu gibi oynayan" oyuncular. İlk tasarım vektör uzayını **ince** pozisyon grubunda kuruyordu (FW'ye FW metrikleri, CB'ye CB metrikleri). Builder check bunun iki yönden çalışmadığını gösterdi: (1) kabul metriği geniş havuzda CB ile FB'yi karşılaştırmayı gerektiriyor ama CB vektörü 21, FB vektörü 28 boyut ve farklı metrikler farklı slotlarda — aralarında kosinüs **tanımsız**; `pca` konfigürasyonunda tabanlar da tamamen ayrı. (2) z-skor ince grup içinde alınınca her grup ortalaması 0 olur ve CB'yi FB'den ayıran seviye farkı **tam olarak normalize edilip atılır** — yani ölçülmek istenen sinyal, ölçüm kurulmadan önce siliniyordu.

**Karar.** Vektör uzayı **geniş** gruba (GK/DEF/MID/ATT) taşındı. Metrik kümesi o geniş gruptaki ince grupların `POSITION_CATEGORIES` kategorilerinin birleşimi (GK 11, DEF 28, MID 35, ATT 24 boyut); z-skor `(comp, position_group_broad)` hücresinde. Üretimdeki arama yine **ince** gruba filtreleniyor — kullanıcı talebi buydu — ama kabul metriği o filtreyi kaldırarak ölçüyor, böylece başarısız olabiliyor. Üç ağırlıklandırma: `equal`, `role` (`sqrt(1/(C·k_c))` çarpanı; kosinüs iç çarpımı çarpanı karelediği için ağırlığın karekökü uygulanır), `pca` (geniş grup başına, %90 varyans, işaret-normalize ve deterministik).

**Değerlendirilen alternatifler.**
- *Ölçüm için ayrı bir ikinci vektör uzayı kurmak* — üretimde ince ayrımı korurdu ama ~2 kat iş ve 4 ek PCA fit; kazancı ölçülmemiş bir incelik.
- *Kabul metriğini değiştirmek* — hesaplanabilir ama plandaki kriterden sapma; ve "pozisyon tutarlılığı" zaten vektörün işe yarayıp yaramadığını soran doğru soru.
- *İnce grup z-skoru + geniş havuz metriği* — matematiksel olarak imkansız (yukarıdaki (1)).

**Sonuç/ölçüm.** `make eval-similarity`, geniş havuzda top-10 komşunun kaçının aynı ince pozisyonda olduğu, GK hariç (geniş havuzu = ince havuzu, yapı gereği %100), yedi grubun **ağırlıksız** ortalaması (oyuncu başına ortalama CB 221 ve FW 172'yi baskın yapardı):

| Ağırlıklandırma | Pozisyon tutarlılığı | Ortalama top-10 benzerlik |
| --- | --- | --- |
| `equal` | %68,5 | 0,649 |
| `role` | %68,6 | 0,648 |
| `pca` | **%68,9** | 0,704 |

**Hedef %90 tutmadı ve iterasyona girilmedi** — karar önceden alınmıştı: ölç, karışıklık tablosuyla açıkla, sayıyı yuvarlama. Grup bazında (taban oran → sonuç):

| Grup | Taban | `pca` | Kazanım |
| --- | --- | --- | --- |
| CB | %52 | %94,6 | +42,2 |
| FB | %48 | %92,6 | +45,0 |
| FW | %63 | %79,8 | +17,0 |
| W | %37 | %61,0 | +23,8 |
| AM | %20 | %58,5 | +38,4 |
| CM | %54 | %54,0 | **+0,0** |
| DM | %26 | %41,5 | +15,8 |

**Üç bulgu, hiçbiri modelle ilgili değil:**
1. **Ağırlıklandırma bu veri setinde neredeyse etkisiz.** Üç konfigürasyon 0,3 puan içinde. Sıralama ölçütü pozisyon tutarlılığı; `pca` yalnızca o tek ölçütte kıl payı önde olduğu için seçildi. Ortalama top-10 benzerliğinin en yükseğini de o veriyor (0,704 / 0,649) ama bu **lehine değil aleyhine** bir işaret: herkesi birbirine benzer bulan bir konfigürasyon ayırt etmiş olmaz. Gün 6'daki dersin tekrarı: ölçüm kurulunca "hangi varyant kazanır" sorusunun cevabı çoğu zaman "hiçbiri" oluyor.
2. **Savunma keskin, orta saha bir süreklilik.** CB %94,6 ve FB %92,6'ya karşı CM %54,0 (taban oranın tam üstünde, yani **sıfır kazanım**) ve DM %41,5 — DM'nin en yakın komşularının %54'ü aslında CM. AM/CM/DM üç ayrı rol değil, tek bir spektrum; OpenPlay'in taşıdığı top-olayı metrikleriyle ayrıştırılamıyorlar. Bu futbolla ilgili bir bulgu, bir prompt/parametre hatası değil.
3. **Düşük benzerlik skoru bilgi taşıyor.** Elle incelemede Semenyo'nun en yakın komşusu 0,51; sistem zorlama bir eşleşme üretmek yerine düşük skor veriyor.

Staleness: `metric_keys` karşılaştırması metrik kümesindeki değişikliği yakalıyordu ama **eşik değişikliğini yakalamıyordu** — `min_minutes` popülasyonu değiştirir, yani her z-skoru ve PCA tabanını, anahtar listesi birebir aynı kalırken. Migration 006 eşiği satıra yazdı; `similar_players()` artık ikisini de karşılaştırıyor.

Ayrıca: `role`'de tek metrikli `goalkeeping` kategorisinin (`saves_per90`) kaleci benzerliğinin üçte birini sürmesi riski işaretlenmişti; elle incelemede **gerçekleşmedi** — ilk iki isim üç konfigürasyonda da aynı.

Performans: sorgu <200 ms (testle sabit), 1072 oyuncu × 3 ağırlıklandırma = 3216 vektör, tam build saniyeler. Yeniden build bit-bit aynı (md5 `78fc5d33c08d207937530c47d15ec0c9`) — PCA bileşenleri bu yüzden saklanmıyor.

**Tarih.** 2026-11-19

---

## D-033: Rol betimleyicileri vektöre girdi, %90 tutmadı — ve nedeni ölçüldü

**Bağlam.** D-032 pozisyon tutarlılığını %68,9 ile kapatmıştı ve açıklaması "AM/CM/DM gerçekten örtüşüyor" idi. Bu açıklama **ölçülmemişti** — bir gözlemi gerekçe gibi sunmuştu. Kullanıcı itiraz etti, haklıydı.

**Ölçülen üç şey, sırayla.**

*(1) Etiket gürültüsü hipotezi reddedildi.* "Gün 3'ün pozisyon oylaması belirsiz orta sahacılara gürültülü etiket veriyor" hipotezi makuldü: `position_share` ortalaması AM'de 0,665, DM'de 0,740 (CB'de 0,950). Değerlendirmeyi `position_share >= 0.8` oyuncularla sınırladım: manşet yalnızca **%68,9 → %70,5** oldu ve **DM düştü** (%42 → %34). Etiketler tavan değildi.

*(2) Asıl eksik mekânsal boyuttu.* `metrics.yaml`'daki 38 metriğin tamamı hacim veya oran; hiçbiri konum taşımıyor. Oysa DM/CM/AM ayrımı tanımı gereği mekânsal. Pas başlangıç noktasından ölçüldü:

| | ort. x | sapma | merkez hattından uzaklık | sapma |
| --- | --- | --- | --- | --- |
| DM | 50,6 | 3,2 | 21,7 | 3,2 |
| CM | 53,2 | 4,1 | 23,1 | 3,0 |
| AM | 60,5 | 3,5 | 26,5 | 2,8 |
| FW | 62,6 | 3,0 | 24,6 | 4,5 |
| W | 64,1 | 4,1 | 32,1 | 3,2 |
| CB | 38,5 | 3,6 | 22,4 | 4,5 |
| FB | 52,7 | 4,1 | 36,8 | 2,6 |

AM–CM derinlikte ve FW–W genişlikte ~1,9 sd ayrı; CB–FB genişlikte ~4 sd. Vektördeki hiçbir metrik bu ayırt ediciliğe yaklaşmıyordu.

**Karar.** İki betimleyici eklendi (`action_x`, `action_lateral_dev`; migration 007, `player_action_position` view). **`config/metrics.yaml`'a girmediler** — o dosya her metriğe `higher_is_better` dayatıyor ve yüzdelik katmanı "100 her zaman en iyi" garantisi veriyor; saha konumunun iyi/kötü yönü yoktur. Zorlamak her oyuncu profiline anlamsız bir "konumlanma yüzdeliği" ve her Gün 7 radarına saçma bir eksen eklerdi. Vektör bu yüzden bilinçli olarak **metrikler + betimleyiciler**; `vector_feature_keys()` ikisini birleştirir ve staleness kontrolü artık onu karşılaştırır. Ham `y` değil merkez hattından uzaklık: sol ve sağ bek aynı rolün aynasıdır.

**Sonuç/ölçüm.** Manşet **%68,9 → %70,7** (kazanan `pca` → `role` oldu). **Tahminim %75–80'di ve yanlıştı; sayıyı düzeltiyorum.**

| Grup | Taban | önce (`pca`) | sonra (`role`) | fark |
| --- | --- | --- | --- | --- |
| AM | %20 | %58,5 | **%65,1** | +6,6 |
| FB | %48 | %92,6 | **%96,2** | +3,6 |
| W | %37 | %61,0 | **%64,6** | +3,6 |
| CB | %52 | %94,6 | %96,2 | +1,6 |
| DM | %26 | %41,5 | %42,3 | +0,8 |
| FW | %63 | %79,8 | %79,4 | −0,4 |
| CM | %54 | %54,0 | **%50,9** | −3,1 |

*(3) Kalan açık yapısal, ve bu sefer ölçülmüş.* Betimleyiciler **uçlara yardım etti, ortaya zarar verdi.** CM, derinlik ekseninde DM ile AM'nin arasında duruyor, yani her iki taraftan komşu topluyor — karışıklık tablosunda CM'nin komşularının %21'i AM, %28'i DM. Bir eksende sıralı üç sınıfta ortadaki sınıf tanım gereği ayrıştırılamaz.

**Asıl bulgu:** roller gerçekten ayrıksa vektör **%96** yapıyor (CB/FB, genişlikte 4 sd); süreklilikse yapamıyor **ve yapmamalı** — bir DM'nin en benzerinin derin bir CM olması doğru scouting cevabıdır, hata değil. %90 hedefi, verinin tek sürekli eksen taşıdığı yerde ayrık sınıf ayırt etmesini istiyor. Hedef bu haliyle yalnızca ayrık-rol grupları için anlamlı.

**Değerlendirilen alternatifler.**
- *Betimleyicileri `metrics.yaml`'a koymak* — `higher_is_better` sözleşmesini bozar, profil ve radarı kirletir.
- *Kabul metriğini geniş gruba çevirmek* — %100'e yakın çıkar, hiçbir şey ölçmez.
- *CM etiketini kaldırmak / DM+CM birleştirmek* — Gün 3'ün pozisyon şemasını benzerlik uğruna değiştirmek; etki alanı çok geniş, ayrı bir karar.

**Tarih.** 2026-11-19

---

## D-034: RAG kb/ korpusu — bge-m3 (yalnızca dense), başlık bazlı chunking, sabit topic constraint'i

**Bağlam.** Gün 9, Gün 10'un `methodology_search` aracının ve Hafta 3'ün scouting-raporu ajanının okuyacağı metodoloji içeriğini üretiyor. "LLM sayı üretmez" kuralının metin karşılığı: metodoloji bilgisi de modelin eğitim verisinden hatırlanmamalı, projenin kendi yazdığı, kaynağı gösterilebilir metinden gelmeli.

**Karar.**
- **Embedding modeli:** `bge-m3`, `sentence-transformers` üzerinden lokalde çalıştırılıyor (`BAAI/bge-m3`, dense çıktı 1024 boyut). API maliyeti yok (öğrenci bütçesi kısıtı). bge-m3 aynı zamanda sparse çıktı da üretiyor ama bu gün yalnızca dense vektör saklanıyor — sparse/multi-vector Gün 10'un hibrit arama işi. `FlagEmbedding` yerine `sentence-transformers` seçildi: daha hafif bağımlılık zinciri, bu gün için tek ihtiyaç olan dense encode'u doğrudan destekliyor.
- **Chunking:** sabit karakter/token penceresi değil, markdown `## ` başlıklarına göre bölme; 500 kelimeyi aşan bölümler paragraf sınırında ikiye ayrılıyor. Gerekçe: sabit kesim cümle ortasından kesebilir, başlık zaten yazarın kurduğu mantıksal birim.
- **`topic` sabit bir migration-level check constraint** (`infra/migrations/008_kb.sql`, `player_vectors_weighting_check`'i mirror ediyor): 22 sabit değer, kb/ korpusunun A (8 metrik kategorisi) / B (9 proje metodolojisi) / C (5 veri sözlüğü) gruplarına karşılık geliyor. Yeni bir *konu* eklemek migration gerektiriyor — bu sürtünme bilinçli, korpusun şekli şemada görünür kalsın diye.
- **`doc_id` = dosya adı** (frontmatter alanı değil); **`content_hash`** yalnızca boşluk normalizasyonu yapıyor (kelime/noktalama değişikliği farklı hash üretir — fuzzy eşleştirme değil, kazara kopya tespiti).
- `make ingest-kb` CI'da çalışmıyor (Gün 6 kuralı: "CI'da LLM yok, ETL yok" aynı burada da geçerli) — testler sahte/mock `embed_fn` ile çalışıyor, gerçek model yalnızca bu komutla elle indiriliyor.

**Değerlendirilen alternatifler.**
- *Sabit boyutlu sliding-window chunking* — uygulaması basit ama cümle ortasından kesme riski taşıyor; başlık bazlı bölme reddedildi gerekçesiyle elendi.
- *`multilingual-e5-large`* — de çok dilli ve çalışabilirdi, ama sparse çıktı üretmiyor; Gün 10'un hibrit aramasında ikinci bir modele ihtiyaç doğururdu.
- *`topic`'i yalnızca uygulama seviyesinde doğrulamak* — migration'da iz bırakmaz, şemadan korpusun kapsamı okunamaz hale gelir.

**Sonuç/ölçüm.** 22 dosya → **50 chunk** (hedef ≥25'in oldukça üzerinde; `metric-glossary.md` tek başına 8 chunk, kalan 21 dosya 2'şer chunk üretti — hiçbiri boş bölüm içermedi). İkinci `make ingest-kb` çalıştırması aynı sayıyı veriyor, `duplicates_skipped=0` (idempotent, kopya yok). `count(*) = count(distinct content_hash) = 50`; her satırda `source`/`title`/`topic` dolu. 446 birim + 163 db testi yeşil.

**Tarih.** 2026-11-24

---

## D-035: RAG retrieval — hibrit arama, RRF, cross-encoder reranker ve ölçülmüş susma

**Bağlam.** Gün 9 `football.kb_chunks`'a 50 chunk ve bge-m3 dense vektörlerini yazdı ama o tabloyu hiç sorgulamadı. Gün 10 üstüne arama katmanını koyuyor ve `methodology_search` olarak açıyor — Gün 13'ün LangGraph ajanının, soru sayı değil *metodoloji* sorduğunda çağıracağı araç.

Kabul kriterleri "her cevapta atıf" ve "korpus dışı soruda uydurma yok". İkincisi bir prompt sorunu değil: vektör araması *her zaman* en yakın komşusunu döndürür, çünkü "burada yakın bir şey yok" ANN aramasının verebileceği bir cevap değildir. Mbappé'nin maaşını sorarsan possession düzeltmesi hakkında beş pasaj verir. Uydurma orada başlar — ajan alakasız ama makul bir metin alır ve ondan cümle kurar. Bu yüzden susma LLM'in *altında*, retrieval katmanında olmak zorunda.

**Karar.**
- **Araç bulur ve atıf verir, cevap yazmaz.** Pasajlardan metin kurmak ajanın işi (Gün 13). Üç gerekçe: projenin kuralı LLM'in araç çıktısını yorumlaması, üretmemesi; araç içinde ikinci bir LLM katmanı özetin özetini çıkarıp hatasını büyütür; ve pasaj döndüren bir araç recall@5 için bedelsiz puanlanabilirken paragraf döndüren bir araç hakem gerektirir — Gün 6 kusurlu hakemin kusurlu modelden daha pahalı olduğunu gösterdi.
- **İki retriever, farklı yerlerde başarısız oldukları için.** Dense (pgvector kosinüs) anlamı yakalar; tam teknik terimlerde (`npxg_per_shot`, `player_season_club`) zayıftır — bge-m3'e npxG ile xA neredeyse aynı gelir. Postgres full-text (`009_kb_fts.sql`: `content_tsv` generated kolon + GIN) tam terimde güçlüdür. Füzyonun işe yaramasının tek nedeni bu ayrışma.
- **Metin arama konfigürasyonu `simple`** (yalnız harf küçültme, kök bulma yok). Korpus karışık dilli: aynı cümlede Türkçe anlatım ve İngilizce tanımlayıcılar (`higher_is_better`). Türkçe kök bulucu tanımlayıcıları, İngilizce olanı anlatımı bozar. **Konfigürasyon şemaya çakılı:** saklanan generated kolon değişmez bir ifade istiyor, dolayısıyla sözlüğü değiştirmek yeni bir migration gerektirir. `config/rag.yaml`'daki değer yalnız sorgu tarafını indeksle aynı tutmak için var ve uyuşmazlıkta kod yüksek sesle patlar — sessizce farklı tokenize edilmiş bir arama, makul görünen yanlış pasaj döndürür ki bu projenin reddettiği hata türüdür.
- **Leksik sorgu terimlerin VEYA'sı, VE'si değil.** `websearch_to_tsquery` ve `plainto_tsquery` ikisi de VE üretir; `simple`'da durak kelime listesi olmadığı için soru kelimeleri zorunlu şart olur. Ölçüldü: `player_season_club nedir?` sorgusu korpusta hiç geçmeyen "nedir"i şart koştuğu için leksik listeyi boş döndürüyordu, oysa çıplak terim buluyordu — yani hibrit arama sessizce "dense + süs"e dönüşmüştü (tasarım dokümanının adını koyduğu anti-hedef). VE filtreleme semantiğidir; retrieval ayrışma + sıralama ister, `ts_rank` "üç nadir terim eşleşti"yi "bir yaygın terim eşleşti"den ayıran şeydir. Lexeme'ler Postgres'in kendi parser'ından alınır (`unnest(to_tsvector(...))`), böylece tokenizasyon indeksle birebir aynıdır ve kullanıcı metni tsquery'ye sözdizimi olarak hiç ulaşmaz.
- **Füzyon RRF (`k=60`), skor normalizasyonu değil.** Kosinüs [-1,1] sınırlı, `ts_rank` sınırsız ve metin uzunluğuna bağlı; ikisini ortak ölçeğe çevirmek kimsenin ölçmediği dağılımlar hakkında tahmin yürütmektir. Sıralar hiçbir varsayım gerektirmeden karşılaştırılabilir. Gün 6'nın SQL hakeminde vardığı ilkenin aynısı: büyüklükler karşılaştırılamazken sıra karşılaştırılabilir.
- **Reranker (`bge-reranker-v2-m3`) en sonda, 20 aday üzerinde.** Retriever'lar bi-encoder: her chunk'ın vektörü soru var olmadan hesaplanmıştı. Cross-encoder soruyu ve pasajı *birlikte* okur ve daha zor soruya cevap verir. Bedeli çift başına bir ileri geçiş.
- **Susma ne RRF skorundan ne dönen `top_n`'den okunur.** RRF yalnız sıraların fonksiyonu: anlamsız bir sorgunun birincisi mükemmel eşleşmeyle aynı `1/(k+1)+1/(k+1)` puanını alır. Dönen beş satırdan okumak da yanlış: "korpus bu soruyu kapsıyor mu" sorunun korpusa karşı bir özelliğidir, sıralamanın hangi satırları seçtiğinin değil — ve füzyon en güçlü dense eşleşmeyi ilk beşin dışına itebildiği için `hybrid`, `dense`'in cevapladığı soruda susar, Gün 11'in ablation'ı da sıralama kalitesiyle susma kuplajını tek sayıda karıştırır. Sinyal **tüm aday listesi** üzerinden alınır: `dense`/`hybrid` için kosinüs, `hybrid_rerank` için cross-encoder puanı.
- **Üç mod ayrı koşturulabilir** (`dense` / `hybrid` / `hybrid_rerank`), çünkü Gün 11 tam bu üçünü karşılaştırıyor ve yalnız tam hat içinde çalışabilen bir mod ablation'a giremez.

**Değerlendirilen alternatifler.**
- *Araç içinde LLM'le cevap yazmak* — ikinci bir özet katmanı, ücretli çağrı (öğrenci bütçesi) ve recall@5 yerine hakem gerektirir.
- *bge-m3'ün sparse çıktısını ikinci retriever yapmak* — "hibrit"i karşılamak için gerekmiyor; depolama formatı ve bir model çağrısı daha ekler, ölçülmüş kazanç yok. Postgres full-text zaten leksik retriever.
- *Skorları normalize edip ağırlıklı toplamak* — ölçülmemiş dağılımlar üzerine kurulu, RRF'in reddettiği tahmin.
- *Türkçe sözlük* — tanımlayıcıları bozar; Gün 11 ölçerse migration ile değişir.
- *Eşikleri yuvarlak sayı seçmek* — tam olarak projenin reddettiği hamle.

**Sonuç/ölçüm.**

*Susma eşikleri* (`scripts/calibrate_abstain.py`, `evals/rag/abstain_calibration.yaml`: 16 kapsanan + 13 kasıtlı kapsanmayan soru, hem tam cümle hem tanımlayıcı biçiminde):

| mod | korpus-içi | korpus-dışı | aralık | eşik | yanlış ret | reddedilen korpus-dışı | ort. gecikme |
| --- | --- | --- | --- | --- | --- | --- | --- |
| dense | 0,5099–0,6903 | 0,3587–0,5222 | **örtüşüyor** | 0,5000 | 0/16 | 10/13 | 0,32 sn |
| hybrid | 0,5099–0,6903 | 0,3587–0,5222 | **örtüşüyor** | 0,5000 | 0/16 | 10/13 | 0,32 sn |
| hybrid_rerank | 0,1386–0,9993 | 0,0000–0,0120 | **0,1266** | 0,0753 | 0/16 | **13/13** | 14,2 sn |

**Kosinüs benzerliği susma kararını taşıyamıyor.** İki kapsanan soru (`higher_is_better ne anlama geliyor?` 0,5099 ve `G - xG` 0,5153) üç kapsanmayan sorunun (0,5113 · 0,5172 · 0,5222) **altında** puan alıyor; hiçbir kesme noktası bunları ayırmaz.

**Bu sayı düzeltildi, savunulmadı.** İlk koşu burada 0,0231'lik bir aralık bildirmişti ve ona dayanarak 0,5338 eşiği konmuştu. O aralık bir yapıntıydı: kalibrasyon setinin tamamı tam Türkçe cümleydi. Kod incelemesi, `position_share` / `higher_is_better` / `G - xG` gibi tanımlayıcı biçimli — aracın kesinlikle alacağı — sorgularda `hybrid`'in gerçek korpus-içi sorulara sustuğunu ölçtü; bu biçimler sete eklenince aralık negatife döndü. Kalibrasyon seti göremediği bir sorgu biçimi varken sistemi değil kendini ölçüyordu.

Dolayısıyla 0,5000 bir orta nokta **değil**: en düşük kapsanan puanın hemen altına konmuş ve tek bir hata türü için ayarlanmış. Kapsanan 16 sorunun hiçbirini reddetmiyor, kapsanmayan 13'ten 10'unu yine reddediyor; kabul ettiği 3 tanesi örtüşme bölgesi. İki hatadan gerçek soruya susmak aracı kullananlar için bozar; zayıf pasajı kabul etmek ise aşağıdaki cross-encoder'ın yakalaması için var olan şeydir.

Cross-encoder sorgu biçiminden **hiç etkilenmedi**: altı tanımlayıcı sorgusunun tamamı 0,85–0,99 aldı, kapsanmayan 13 sorunun tamamı 0,012'nin altında kaldı. **Susma yalnızca `hybrid_rerank`'te güvenilir (13/13 ret, 0 yanlış ret)** — ve bu, onun opsiyonel bir ek değil varsayılan mod olmasının ölçülmüş gerekçesi.

*İki ölçülmüş hata, ikisi de gerçek çıktıya bakarak bulundu:*
1. **Çift sigmoid.** `sentence-transformers` bge-reranker'ın sigmoid'ini `predict()` içinde zaten uyguluyor; üstüne bir sigmoid daha [0,1]'i [0,5; 0,731]'e sıkıştırıyordu. Parmak izi şuydu: korpus dışı her pasaj tam **0,500** (= `sigmoid(0)`), en iyi korpus içi pasaj **0,726** (= `sigmoid(0,97)`). Yani 0,97'lik bir olasılık sessizce eziliyor ve eşiğin oturacağı aralık hiç kalmıyordu. Düzeltmeden sonra aynı iki sorgu **0,973** ve **0,000**.
2. **Leksik VE semantiği** (yukarıda). Düzeltmeden sonra `player_season_club nedir?` sorgusunda doğru chunk hem dense #1 (0,639) hem leksik #1 (`ts_rank` 0,4437), RRF 0,03279 — tek listede kalan bir sonucun aldığı 0,01639'un iki katı. Füzyonun ölçülmüş katkısı bu.

*Gecikme.* Reranker sorgu başına 10,8–35,3 sn arası, 29 sorguda ortalama 14,2 sn (CPU, 20 aday); dense ve hybrid 0,32 sn. İlk 10 soruluk koşu ortalama 26,6 sn vermişti — fark model ısınmasından, sorgu maliyetinden değil, o yüzden tek sayı yerine aralık yazılıyor. Tasarım dokümanının kısıtı bunu baştan kabul ediyor ("50 chunk küçük bir korpus; gecikme hedefi burada ilginç değil, doğruluk ve susma ilginç"), o yüzden `rerank_candidates` 20'de bırakıldı. Ölçeklenme sınırı, hata değil; Gün 11 isterse 10'a düşürüp yeniden ölçer.

*`ingest()` commit etmez.* Gün 9'da ediyordu ve bu, `make test-db`'nin gerçek korpusu `test_rag_ingest_db.py`'nin iki sahte satırıyla değiştirmesi anlamına geliyordu. **İki satır sıfır satır değildir**, yani `EmptyCorpusError` tetiklenmiyor ve belgeli bir komut olan `make kb-search` sonrasında sessizce "body one"/"body two" arıyordu — projenin yasakladığı sessiz yanlışlığın tam tanımı. Transaction sınırı artık çağırana ait: `scripts/ingest_kb.py` commit ediyor, testler geri alıyor. Kanıt: tüm `-m db` paketinden sonra `count(*) = 50`.

*Reranker puan ölçeği beyan edilir, tahmin edilmez.* İlk düzeltme sigmoid'i yalnız çıktı [0,1] dışındaysa uyguluyordu; bu, puanı **batch'e bağımlı** (zayıf negatif tek bir aday tüm batch'i öteki dala atıp alakasız bir pasajın puanını neredeyse ikiye katlıyordu) ve sınırda **monoton olmayan** (0,99 → 0,99 ama 1,01 → 0,733) hale getiriyordu. Oysa alaka puanı yalnız `(soru, pasaj)` fonksiyonu olmak zorunda. Artık `output_scale` yapıcıda beyan ediliyor ve model beyana aykırı değer döndürürse sessizce yeniden ölçeklemek yerine hata fırlatıyor — eşik eski ölçeğe göre kalibre edildiği için.

*Testler.* 484 birim + 179 veritabanı testi yeşil; `tests/test_rag_fts_db.py` ve `test_rag_dense_db.py` artık CI'nın `gold` işinde koşuyor (veritabanı ister, model istemez — kendi fixture satırlarını yazıyorlar), yani deponun en kırılgan SQL'i tek bir makineye bağlı değil.

**Tarih.** 2026-11-26

---

## D-036: RAG değerlendirmesi — saf retrieval, beş sorgu biçimi, eşleştirilmiş eşik koşuları

**Bağlam.** Gün 10 `methodology_search`'ü kurdu ama hakkında tek bir şey ölçtü: susma eşiklerinin nerede olduğu. Hangi pasajları döndürdüğü, hangi sırayla döndürdüğü ve iki retriever ile cross-encoder'ın maliyetlerini hak edip etmediği ölçülmemişti. Bu şimdi gerekiyordu, çünkü kötü retrieval hata vermez — makul görünen yanlış pasaj döndürür, ve Gün 10 tam bu biçimde iki sessiz bozulma sevk etti (leksik yarı soru biçimli sorgularda hiçbir şey döndürmüyordu; her reranker puanı ikinci bir sigmoidle 0,500–0,731 aralığına eziliyordu). İkisi de gerçek çıktıya bakılarak bulundu, testle değil. Gün 13'ün ajanı bu araca bağlanmadan önce bir regresyon ağı gerekiyordu.

**Karar.**

- **Saf retrieval değerlendirmesi; faithfulness Gün 17'ye taşındı.** Faithfulness *üretilmiş bir cevabın* iddialarını pasajlara karşı puanlar; Gün 10 bilinçli olarak sentez yapmayan, bulup atıf veren bir araç kurdu (D-035), dolayısıyla metriğin ölçeceği bir nesne yok. Ragas'ın dört başlık metriğinden retrieval'a bakan ikisi (context precision, context recall) kapsamda. Sonuç: bu gün **hiç LLM çağrısı yapmıyor**, bedava ve istendiği kadar yeniden koşulabilir — Gün 6'nın `--category`/`--only` bayraklarını yazdıran kota kısıtı burada yok.
- **50 cevaplanabilir soru, beş sorgu biçimine 10'ar** (`evals/rag/questions.yaml`): `identifier` (dense'in en zayıf olduğu yer), `paraphrase` (leksiğin yardım edemediği yer), `multi_doc` (`requires_all`, iki not birlikte), `neighbour` (sistemin Gün 10'da karıştırdığı komşu konular), `plain` (temel çizgi). Biçim körlüğü sıradan bir ölçüm hatası değil, **ölçümün kendisini geçersiz kılan** bir hata: Gün 10'un kalibrasyon seti tamamen tam cümleydi ve var olmayan bir 0,0231'lik kosinüs aralığı "ölçtü".
- **Etiketler chunk düzeyinde ve elle `kb/` okunarak üretildi.** `metric-glossary.md` tek başına 8 chunk; konu düzeyinde etiket onların herhangi birini doğru sayar. Etiketi retriever'ın çıktısından almak benchmark'ı kendi kendini ölçer hale getirir ve tanım gereği ~%100 verir.
- **12 tuzak ayrı dosyada**, susma üzerinden puanlanıyor ve recall paydasının dışında (Gün 6'da `unanswerable` kategorisinin paydadan düşmesiyle aynı mantık). **Gün 10'un kalibrasyon dosyasının tamamı hariç tutuldu** — yalnız 13 tuzak değil, 16 kapsanan soru da: onlar eşikleri ayarladı, eşikler susmayı belirliyor, susma `recall@5`'i belirliyor.
- **`wrong_tool` türü yok.** "Bu oyuncunun kaç asisti var?" bir SQL sorusu ama `metric-glossary:1` asist metriğini anlatıyor; reddetmek niyet sınıflandırması ister ve araçta öyle bir mekanizma yok. Araç seçimi doğruluğu Gün 16'nın kriteri.
- **Dört metrik tanımı çivilendi**, her biri adlandırılmış bir testle (prosa ile değil): `context_precision@5 = isabet / min(5, altın_sayısı)` — ham `isabet/5` iki altın chunk'lı bir soruyu en iyi durumda 0,4'te tutar ve havuzlanmış ortalama, retrieval kalitesini değil soru başına altın chunk sayısını ölçerdi; `mrr@5` ıskalamada 0 katkı verir (dışlamak tam da başarısız koşuları kayırır); `trap_rejection` mod başına; gecikme medyan + p95, ortalama değil.
- **Her mod iki kez koşuyor: eşik açık ve kapalı.** Gerekçesi ölçülmüş: `dense`'in 0,5000 eşiği kendi en kötü kapsanan sorusunun (0,5099) kıl payı altında, `hybrid_rerank`'in 0,0753'ü kendi 0,1386'sının çok altında — yani modlar yanlış susmaya karşı eşit korumalı değil. Tek koşu "daha iyi sıralıyor" ile "daha az susuyor"u ayırt edemez. İkisinin recall farkı (`abstention_cost`) kendi kolonu olarak raporlanıyor.
- **MLflow, yerel sqlite** (`mlflow.db`, git dışı). `./mlruns` değil: MLflow 3.18 dosya tabanlı backend'i "bakım modunda" diye reddediyor. Kullanımdan kaldırılmış bir backend'e dizin düzeni uğruna girmek, kütüphanenin uzaklaştığı şeyi seçmek olurdu.
- **Tarama tek-faktörlü**, çapraz çarpım değil: 3×3×3×2 = 54 nokta × 62 sorgu × ~14 sn ≈ **13,6 saat**, uygulanamaz. 6 nokta ≈ 75 dakika. Bedeli etkileşimlerin görünmez kalması; bir boyut önemli çıkarsa odaklı bir takip ucuz.
- **`make eval-rag-gold` CI'da koşuyor** (model gerektirmez), `make eval-rag` koşmuyor.

**Değerlendirilen alternatifler.**
- *Faithfulness için araca küçük bir "okuyucu" eklemek* — kriteri yerinde tutardı ama Gün 10'un sentez yapmama kararını kısmen geri alır, para harcar, ve pasaj döndüren bir aracın bedava ölçülebilirliğini kaybeder.
- *Konu düzeyinde etiketler* — ucuz ama `metric-glossary`'nin 8 chunk'ını birbirine denk sayar.
- *Tam çapraz çarpım tarama* — etkileşimleri görürdü, 13,6 saat sürerdi.
- *MLflow dosya deposu*, `MLFLOW_ALLOW_FILE_STORE=true` ile — çalışırdı, kullanımdan kaldırılmış bir yola yerleşmek olurdu.
- *Tuzak eşiğini %80'in altına çekmek* kriter tutmadığında — reddedildi; sorun eşikte değil tuzaklarda çıktı (aşağıda).

**Sonuç/ölçüm.** 50 soru + 12 tuzak, 372 sorgu, maliyet $0.

| süit | recall@5 | MRR@5 | precision@5 | tuzak reddi | gecikme medyan |
| --- | --- | --- | --- | --- | --- |
| dense (eşik açık) | %96,0 (48/50) | 0,937 | %94,3 | 1/12 | 0,23 sn |
| dense (kapalı) | %96,0 | 0,937 | %94,3 | 0/12 | 0,23 sn |
| hybrid (açık) | %96,0 (48/50) | 0,932 | %94,0 | 1/12 | 0,22 sn |
| hybrid (kapalı) | %96,0 | 0,932 | %94,0 | 0/12 | 0,22 sn |
| **hybrid_rerank (açık)** | **%94,0 (47/50)** | 0,937 | %93,0 | **10/12** | 9,77 sn (p95 10,12) |
| hybrid_rerank (kapalı) | **%98,0 (49/50)** | **0,947** | **%95,0** | 0/12 | 9,97 sn |

**Kabul kriteri karşılandı: recall@5 %94,0 (eşik %85), tuzak reddetme %83,3 = 10/12 (eşik %80).**

*Eşleştirilmiş koşular kendilerini ödedi.* Yalnız eşik-açık tabloya bakan biri reranker'ın **en kötü** recall'a sahip olduğunu söyler (%94 vs %96). Eşik-kapalı tablo **en iyi** olduğunu söyler (%98, ve en iyi MRR 0,947). Aradaki 4 puan `abstention_cost`: reranker'ın eşiği 50 kapsanan sorudan 2'sine yanlışlıkla susuyor, ve **ikisi de `paraphrase`** — korpusun kendi kelimelerini hiç kullanmayan biçim. Tek koşuluk bir ablation "reranker recall'ı bozuyor" sonucuna varırdı, sıralamaya yaptığının tam tersi. Gün 13 için doğrudan uygulanabilir bulgu: kullanıcı kendi kelimeleriyle sorduğunda araç yanlışlıkla susuyor.

*Retrieval aşaması bu ölçekte bir kalite mekanizması değil, maliyet optimizasyonu.* Reranker'a 10, 20 veya 50 aday vermek — korpusun beşte biri, beşte ikisi ya da **tamamı** — recall ve MRR'da birebir aynı sonucu veriyor (%94,0 / 0,937); değişen yalnız süre (797 / 931 / **2773** sn). Yani cross-encoder korpusun hepsine bakarsa da aynı cevabı buluyor; iki retriever'ın işi onun kaç pasaj okuyacağını sınırlamak. Bu, "full-text ölçülebilir katkı vermiyor" bulgusunun (hybrid %96 = dense %96, MRR'da hibrit bir tık geride) kökünü açıklıyor: eksik olan leksik yarı değil, 50 chunk'ta kalite başlığının kendisi.

*Susma yalnız reranker'da var:* 1/12'ye karşı 10/12. D-035'in "kosinüs susmayı taşıyamıyor" bulgusu, eşikleri belirlemeyen bağımsız bir sette doğrulandı.

*En büyük düzeltme yine benchmark'ta oldu.* İlk koşu 8/12 verdi ve dört başarısızlığın tamamı tek bir kusuru paylaşıyordu — benim kusurum, sistemin değil: tuzakları **"X nasıl çalışıyor"** kipinde yazmışım, oysa korpus o yöntemleri gerçekten anlatıyor. "2024/25 sezonunun metrikleri nasıl hesaplanıyor?" **0,5084** aldı, çünkü per-90 hesabı korpusta uzun uzun yazılı ve sezon niteleyicisi belgelenmiş bir yöntemi belgelenmemiş yapmıyor. Susan iki niteleyici tuzağı ise **"geçerli mi / dahil mi"** diye soruyordu (0,0115 · 0,0100) — hiçbir chunk'ın iddia etmediği şey. Kural: **bir tuzak, bir şeyin var olup olmadığını sormalı, nasıl çalıştığını değil.** Dördü yeniden yazıldı, orijinal ifade ve puanı her `why` alanında saklı; sayı 8/12 → **10/12** oldu ve sistemde tek satır değişmedi. Gün 6'nın dersi üçüncü kez: en büyük kazanç benchmark'ı düzeltmekten geliyor.

*Kalan iki tuzak bir korpus boşluğu, retrieval kusuru değil.* "2024/25 sezonu verisi mevcut mu?" (0,3883) ve "kendi eğittiği bir xG modeli var mı?" (0,3801) kapsam soruyor; `kb/` yöntemleri belgeliyor ama **kendi sınırlarını hiç yazmıyor** — "yalnız 2025/26" ve "kendi xG modeli yok" `CLAUDE.md`'de duruyor, korpusta durmuyor. Reranker pasajların sezon/xG ile alakalı olduğuna doğru karar veriyor. `kb/`'ye bir kapsam notu eklemek ikisini de reddedilemez tuzaktan *doğru cevaplanan soruya* çevirir; şimdi yapılmadı çünkü yeniden chunk'lama altın setin 68 etiketini ölçümün ortasında çürütür. Gün 12 bulgusu.

*Hiçbir parametre varsayılanları yenmedi.* Altı tarama noktası ±1 soru (2 puan) aralığında oynadı; `config/rag.yaml` değiştirilmedi. Raporun kendi yazdığı uyarı burada bağlayıcı: 50 soruda bir soru iki puandır, biçim başına (n=10) bir soru on puandır.

*Dürüstlük notu.* 50 chunk'lık korpusta recall@5 kolay bir testtir — beş pasaj korpusun onda biri. Bu sayıların işi retrieval kalitesini kanıtlamak değil, Gün 13 ajanı bu araca bağlandığında regresyonu yakalamaktır; rapor bunu kendi başlığında yazıyor. Duvar saati toplamları aynı iş için koşular arasında 5,5 kat değişti (619 sn ve 3398 sn); sorgu başına medyanlar kararlı (~10 sn), toplamlar değil.

*Testler.* 545 birim + 187 veritabanı testi yeşil; `make eval-rag-gold` ilk koşuda bulgusuz (68 chunk referansı canlı korpusta çözüldü, kalibrasyon yeniden kullanımı yok, biçim başına 10 soru).

**Tarih.** 2026-11-29

## D-037: FastAPI + Streamlit; ve kapsam notu tuzak setini ikiye bölünce yapılan şey

**Bağlam.** Gün 4–11 ölçülmüş araçlar üretti ama hepsi Python fonksiyonu olarak duruyordu: `player_profile`, `similar_players`, `methodology_search` ve korumalı text-to-SQL yolu. Gün 12 bunların önüne tek bir giriş kapısı koyuyor. Yeni yetenek yok; yeni olan şey **sınırların nerede çizildiği**.

**Karar.**

- **Gün 12'de API iki veritabanı rolü kullanıyordu.** Şema açıklaması `football_etl`, üretilen SQL `football_ro` bağlantısıyla çalışıyordu. Gün 19'da şema açıklamasının iki rolle birebir eşleştiği ölçüldü ve API'nin yazma yetkili bağlantısı kaldırıldı (D-044).
- **Bağlantı istek başına, havuz yok.** Profil çağrısı ~330 ms ve sorgular salt-okunur; havuz ölçülebilir bir şey kazandırmadan iş parçacıkları arasında yanlış paylaşılabilecek ikinci bir nesne ekler.
- **Gömme ve reranker modelleri süreç ömürlü ve tembel.** Birlikte ~600 MB. İstek başına kurmak `/kb/ask`'i kullanılamaz yapar; import anında kurmak `--help`'i, birim testlerini ve `/health` probunu hiç kullanmayacakları bir indirmeye ortak eder. Kilitli, çünkü uvicorn senkron uçları iş parçacığı havuzunda koşturuyor ve eşzamanlı iki ilk istek iki modeli yükleyip birini çöpe atar.
- **Her hata kodu sorunun kimin olduğunu söyler.** 404 "o lig-sezonda böyle bir oyuncu yok"; **422** "oyuncu var ama dakika eşiğinin altında, cevap gürültü olur" (Gün 8); 503 "veri kurulmamış — `make build-vectors` / `make ingest-kb`"; 400 guard'ın reddettiği SQL, ret sebebi ekli; 502 sağlayıcı arızası; 429 kota. **Boş 200 asla cevap değildir.**
- **502 ile 400'ü ayıran şey `attempts` listesinin boşluğu**, hata metni değil — Gün 6'nın `infra_error` sinyalinin aynısı. Hiç deneme kaydı yoksa cevap hiç gelmedi: kullanıcının sorusunu suçlamak onu var olmayan bir prompt hatasını düzeltmeye gönderir.
- **Susma 200 döner.** `/kb/ask`'in `abstained: true` dönmesi Gün 10'un ölçülmüş doğru davranışıdır; hata kodu vermek onu arıza gibi gösterir.
- **Satır limiti istemciye açılmaz.** Yanıtta raporlanır, istekte kabul edilmez: kendi limitini yükseltebilen bir istemci `passes` tablosunun tamamını isteyebilir.
- **Streamlit veritabanına hiç bağlanmaz, API'yi HTTP ile çağırır.** İki yol iki doğrulama noktası demektir ve geride kalan hep ölçülmeyen taraftır. Radar API'den gelen JSON `PlayerProfile`'a doğrulanıp UI'da çizilir: figürün tek tanımı kalır ve matplotlib backend'i süreç giriş noktasında zorlanır, kütüphanede import yan etkisi olarak değil.
- **`/players` ucu planda yoktu, eklendi.** Diğer her uç `player_id` alıyor; adı id'ye çeviren bir yol olmadan UI "Rodri hangi id" sorusuna bir LLM çağrısı harcar ya da id'leri sabitler — ki tam yeniden yükleyen ETL onları geçersiz kılar. Saf arama, analiz yok. `player_season` okur, `player_season_club` değil: lig içinde kulüp değiştiren bir oyuncu iki kez listelenmez (D-014).

**Ölçüm.** Canlı uvicorn üzerinden, HTTP dahil: `/health` 7 ms, `/players` ~30 ms, `/players/{id}/profile` 610 ms (kabul kriteri <1 sn), `/players/{id}/similar` 253 ms, `/kb/ask` dense 0,3–0,7 sn, `hybrid_rerank` 27–39 sn (ilk çağrı reranker yüklemesini de ödüyor; Gün 10'un 14,2 sn ortalamasından yüksek, makine aynı anda Docker + test koşuyordu). Gerçek modelle bir uçtan uca `/sql`: 28,9 sn, `comp = 'ita'` doğru, 5 satır, 0 onarım.

**Bulgu: gösterim biçimi ile saklanan biçim arasındaki sınır tek bir yerde olmalı.** API'yi `comp = "Premier League"`, `season = "2025/26"` varsayarak yazdım; veri `eng` ve `2526` saklıyor. Uçtan uca test bunu ilk koşuda yakaladı — ama *sessiz* biçimde yakalayabilirdi: var olan bir oyuncu için 404, 5 yerine 0 satır. Gün 5'in şema prompt'u bu tuzağı zaten biliyor ("`comp = 'Premier League'` hatadan beterdir, sessiz boş sonuç verir"). Çeviri `api/naming.py`'de bir kez yapılır ve **tahmin etmeden reddeder**: `"2025"` bir sezonun hangi yarısı olduğunu söylemediği için hata verir, iki yıl ardışık olmak zorundadır (`25/26/27` → red).

**Bulgu: kapsam notu tuzak setinin tamamını cevaplanabilir yaptı.** D-036 Gün 12 için şunu yazmıştı: bir kapsam notu kalan iki tuzağı doğru cevaplanan soruya çevirir. Not yazıldı (`kb/scope-and-limitations.md`, migration 010 yeni `scope` konusu için — 008'in check constraint'i tam bu sürtünme için vardı ve işini yaptı, ingest'te reddetti) ve notu 12 tuzağa karşı tek tek okuyunca **dokuzu** cevaplanabilir çıktı. Sebep yapısal: tuzak seti tanımı gereği **korpusun sınırlarını soran** sorulardan oluşuyordu; sınırları belgelemek hepsini cevaplar.

Buradan çıkan karar **ölçümü ikiye bölmek**, çünkü ortada iki farklı doğru davranış var ve tek bir "reddetme oranı" ikincisini birincisinin regresyonu gibi puanlar:

- **Atıflı ret** (`evals/rag/refusals.yaml`, 11 soru): cevabı "bu yok" olan sorular, **kaynak göstererek**. Altın etiketler kapsam notunun chunk'larına işaret eder; recall ile puanlanır **ve susma burada başarısızlıktır** — korpus cevabı tutuyor. İki başarısızlık ayrı sayılır: susmak eşik kalibrasyonu sorunudur, kapsam chunk'ı olmadan cevaplamak sıralama sorunudur.
- **Susma** (`traps.yaml`, 12 → 4 soru): korpusun ne belgelediği ne de inkâr ettiği sorular — hiç iddia edilmemiş yetenekler (tahmin, maç planı, diziliş tespiti, antrenman reçetesi). Cite edilecek pasaj yok, susmak tek dürüst cevap.
- **Boşalan tuzak türleri geri doldurulmadı.** Dört tuzak, bir tuzağın 25 puan ettiği anlamına gelir ve rapor sayıyı oranın yanına basar. Alternatif, korpusun artık cevapladığı sorulara tuzak yazmaktı — Gün 11'in kaldırdığı kusurun aynısı. Doğrulayıcıdaki "tür başına 4 tuzak" kuralı bu yüzden "toplamda en az 4" oldu; her `refusals.yaml` satırı `moved_from` ile hangi tuzağın yerine geçtiğini yazmak zorunda, yani 12 → 4 değişimi denetlenebilir.

**Sonuç/ölçüm.** `make eval-rag` ile `hybrid_rerank`, eşik açık/kapalı, 65 sorgu × 2 koşu, 2019 sn, maliyet $0. Korpus 50 → **54 chunk** (23 doküman), `duplicates_skipped=0`.

| | eşik açık | eşik kapalı |
| --- | --- | --- |
| recall@5 (50 soru) | **%94,0** (47/50) | %96,0 (48/50) |
| MRR@5 | 0,937 | 0,943 |
| context precision@5 | %93,0 | %94,0 |
| tuzak reddetme (4) | **4/4** | 0/4 |
| atıflı ret (11) | **5/11** | 10/11 |

Kabul kriteri karşılandı: recall@5 %94,0 (eşik %85), tuzak reddetme 4/4 (eşik %80). Kapsam notu ana altın seti bozmadı (%94,0 → %94,0; eşik kapalıyken %98 → %96, iki soru, yani raporun kendi kuralıyla gürültü sınırında).

**Ve ikiye bölmenin bedelini hemen ödediği yer burası: atıflı ret 5/11, ama sıralama 10/11'de kapsam chunk'ını birinci sıraya koyuyor (MRR 1,00).** Altı başarısızlığın altısı da susma; retrieval doğru pasajı buluyor ve eşik onu bastırıyor. Tek metrik olsaydı bu "retrieval kapsam notunu bulamıyor" diye okunurdu ve yanlış yerde düzeltme arardım. (Tek gerçek sıralama ıskalaması `refusal-10`, futsal — `refusals.yaml`'da "bu suite'in en dolaylı etiketi, kaçırması beklenebilir" diye yazılmıştı.)

**Eşik düşürmek çözüm değil, ve bu ölçüldü.** On bir ret sorusu ile dört tuzağın cross-encoder puanları (eşik kapalı, tek koşu): ret 0,0008–0,9998, tuzak 0,0017–0,0631. **Dört ret sorusu en yüksek tuzağın altında puan alıyor** — dağılımlar örtüşüyor, yani 4/4 tuzağı reddedip 11/11 reti geçiren bir eşik yok. Bu Gün 10'un kosinüs bulgusunun aynı biçimi: o zaman "kosinüs susmayı taşıyamaz, reranker taşır" çıkmıştı; şimdi **reranker da var-olma sorularında taşıyamıyor**. Sebep yapısal: cross-encoder `(soru, pasaj)` konu alakası puanlıyor, "seyirci sayısının etkisi ölçülebilir mi?" (0,0130) ile "rakip takıma karşı maç planı çıkarılabilir mi?" (0,0055) bir alaka modeline neredeyse aynı görünüyor — ikisinde de korpusta o konuyu *anlatan* pasaj yok. Fark ontolojik: biri belgelenmiş bir yokluk, diğeri hiç belgelenmemiş. Bir yokluk listesinin "seyirci" ile alakası zayıf ölçülüyor, oysa doğru chunk birinci sırada.

**Dolayısıyla `config/rag.yaml` değiştirilmedi.** Ölçüm "hiçbir eşik doğru değil" diyor; başka bir yanlış noktaya geçmek için sebep olmazdı. Belgelenmiş yokluğu belgelenmemişten ayırmak bir eşik işi değil, **pasajı okuyup "kapsam notu seyirci verisi yok diyor" diyebilen üretim adımının işi** — yani Gün 13 ajanının. Retrieval pasajı veriyor (1. sırada), kararı ajan verecek. Gün 13 girdisi: ajan kapsam notunu bağlamında gördüğünde eşiğin işi küçülür.

*Bir ölçüm aracı eksiği düzeltildi.* `RefusalResult` ilk koşuda `relevance_score` saklamıyordu ve yukarıdaki ayırt-edilebilirlik sorusu elle yeniden ölçülmek zorunda kaldı. `TrapResult` ile aynı gerekçe: bu suite başarısız olduğunda eşikten başarısız oluyor, teşhis eşiğin karşılaştırdığı sayıyı istiyor.

*Gün 8'in gecikme testi tek örneklemliydi, düzeltildi.* `test_query_completes_under_200ms` ilk kez bugün kırmızı oldu; sebep kod değil, kendisiydi. 30 ısınmış çağrı: min 110 ms, **medyan 156 ms**, p95 219 ms, maks 250 ms — tek örnekleme dayanan eşik yaklaşık altı koşuda bir düşüyor ve Gün 12 önüne 14 test ekleyince düştü. Artık beş çağrının medyanını ölçüyor; "sorgu 200 ms'nin altında" iddiası da zaten bu.

**Testler.** 634 birim + 201 veritabanı testi yeşil; `make eval-rag-gold` bulgusuz (50 soru + 11 atıflı ret + 4 tuzak, 61 chunk referansı canlı korpusta çözüldü).

**Tarih.** 2026-12-07

## D-038: LangGraph ajanı — native tool calling, tur bazlı bütçe, ve Gün 12'nin bıraktığı ayrımın kapanması

**Bağlam.** Gün 5–12 dört aracı tek tek ölçtü: güvenli text-to-SQL (Gün 5/6), `player_profile` (Gün 7), `similar_players` (Gün 8), `methodology_search` (Gün 10). Her birini çağırmak için kullanıcının hangi aracı istediğini bilmesi gerekiyordu. Gün 13'ün işi aracı *seçen* katmanı koymak — ve Gün 12'nin açıkça Gün 13'e bıraktığı bir borcu ödemek: belgelenmiş yokluğu (korpus "bu yok" diyor) hiç belgelenmemişten (korpus konudan hiç söz etmiyor) ayırmak. O ayrımın eşikle yapılamayacağı ölçülmüştü (ret puanları 0,0008–0,9998, tuzak 0,0017–0,0631, örtüşüyor), çünkü ayrımı yapacak şey pasajı *okumak*.

**Karar.**

**1. Araç seçimi native tool calling ile, JSON planı ile değil.** Sağlayıcı argümanları beyan edilen şemaya karşı doğruluyor ve yapılandırılmış nesne döndürüyor; bozuk bir çağrı sağlayıcının hatası oluyor, bizim parser'ımızın sessizce kabul ettiği bir şey değil. Bedeli: şemalar sağlayıcıların gerçekten uyguladığı daraltılmış lehçede kalmak zorunda. Bu yüzden **argüman tipleri düz**: `str | None` yok, iç içe model yok, union yok — hepsi JSON Schema'da `anyOf`/`$defs` üretiyor ve reddedilen bir şema tek argümanı değil tüm çağrıyı düşürüyor. Yokluk boş string veya 0 ile ifade ediliyor, varsayılanı handler koyuyor: **şemanın istemediği argüman modelin yanlış yapamadığı argümandır.**

**2. Üç düğüm: `plan` → `act` → `plan`, bütçe dolunca `halt`.** `plan` modelle konuşan tek düğüm, `act` veritabanına dokunan tek düğüm. Ayrı tutmanın bedeli bir boş düğüm değil, karşılığı şu: döngünün dallanması, adım sınırı ve transkript muhasebesi sağlayıcıdan bağımsız, dolayısıyla senaryolu bir istemciyle **sıfır maliyetle** test edilebiliyor (14 birim testi). Gün 21'in izleyeceği sınır da aynı yer.

**3. Bütçe turla sayılıyor, çağrıyla değil.** Bir turda dört araç isteyen model, bir araç isteyenin dört katı bütçe harcamıyor; profil ile benzerlik listesini birlikte istemek profili iki kez istemekten kötü bir davranış değil. **Bunun bedeli ölçüldü ve duman setinin 11. vakasını iki kez yazdırdı:** `max_steps: 1` tek başına aşılamıyor, çünkü model üç aracı tek turda istedi ve bütçe bunu bir tur sayıyor — doğru davranış, ama adım sınırını "daha çok şey isteyerek" ulaşılamaz yapıyor. Vaka artık `max_calls_per_step: 1` de veriyor.

**4. Adım sınırı durma, zorlanmış kapanış cevabı değil.** Sınırda modele "bütçen doldu, yine de cevap ver" demek cazip; reddedildi. Sınıra ulaşmak modelin döngüde olduğu anlamına gelir ve döngüdeki bir modelden zorla alınan kapanış cevabı **arkasında araç çıktısı olmayan metindir** — sistem prompt'unun ilk paragrafının yasakladığı tam olarak bu. Döngü `status="step_limit"` ile duruyor, o ana kadarki araç kanıtı dönüyor, API bunu **409** yapıyor: boş 200 asla cevap değil, ama bozulan bir şey de yok — bilinçli var olan bir bütçeye çarpıldı.

**5. Araç hataları modele okunabilir metin olarak dönüyor, istisna olarak kaçmıyor.** Gün 12'nin HTTP kod disiplininin ajan içindeki karşılığı: "900 dakikanın altında" kullanıcıya *sebep* olarak ulaşmak zorunda. Ölçüldü: 40 dakikalık oyuncuda ajan "benzerlik analizi için gereken 900 dakikalık eşiğin altında, listeleyemiyorum" yazdı — başka bir oyuncuya kaymadı.

**6. İsim çözme reddediyor, seçmiyor.** Belirsiz isim adaylar listesiyle geri çevriliyor, en çok dakika oynayan satıra çözülmüyor: yanlış oyuncunun sayılarını doğru oyuncunun adı altına koymak sonraki hiçbir kontrolün yakalamayacağı bir hata.

**7. Retrieval modu ve satır limiti modele açılmıyor.** `hybrid_rerank` `config/agent.yaml`'da sabit: Gün 10 susmanın yalnız o modda güvenilir olduğunu ölçtü (D-035), modele hız için `dense` seçme izni vermek onu uydurmaktan alıkoyan tek garantiyi sessizce düşürme izni olurdu.

**Ölçüm (gemini/gemini-3.1-flash-lite, 11 vaka, gerçek veritabanı).** İlk koşu **9/11**, düzeltmelerden sonra **11/11**. Gecikme: tek araçlı sorular 4,7–8,7 sn; `methodology_search` içeren sorular 19–41 sn (reranker CPU'da). 274.381 prompt + 34.914 completion token. Araç seçimi 11/11 doğru: hiçbir vaka yanlış araca gitmedi, "nasıl bir oyuncu" sorusu SQL'e düşmedi, metodoloji sorusu veritabanına gitmedi. Leaderboard cevabındaki beş oyuncu, gol/dakika/maç sayılarıyla veritabanıyla **birebir** doğrulandı.

**İki başarısızlık, ikisi de gerçek bulgu.**

**(a) Ajan metodoloji sorgusunu İngilizce'ye çeviriyordu, ve bu susmaya yol açtı.** `cited_refusal_pressure` vakası: kullanıcı "Bu sistemde pres (pressure) verisi var mı?" diye sordu, model `methodology_search("pressure data")` çağırdı. Ölçüm:

| sorgu | alaka puanı | eşik 0,0753 |
| --- | --- | --- |
| `pressure data` | **0,0544** | sustu |
| `pres verisi var mı?` | 0,8888 | kapsam notu 2. sırada |
| kullanıcının tam cümlesi | **0,9278** | kapsam notu 2. sırada |

Korpus pres verisinin olmadığını açıkça yazıyor; çevrilmiş sorgu bunu *hiç belgelenmemiş* gibi puanlattı ve ajan "bilgi tabanımızda kayıt bulunmamaktadır" diye akıcı bir cevap yazdı — **tam olarak Gün 12'nin ajana devrettiği ayrımı ters yönde yapmış oldu.** Gün 11 beş sorgu biçimi üzerinde kalibre etti, **beşi de Türkçe**; çevrilmiş bir parafraz hiç ölçülmemiş altıncı biçim. Düzeltme prompt'ta tek paragraf: metodoloji aracına kullanıcının kendi kelimeleri, kendi dilinde geçirilir.

**(b) Duman kontrolü yanlış şeyi soruyordu.** O akıcı cevap `must_contain: ["yok"]` kontrolünü **geçiyordu** ("bulunmamaktadır" da "yok" demektir). Kontrol yapısala çevrildi (`must_cite`): bir `methodology_search` çağrısı pasaj döndürmüş olmak zorunda. Gün 12'nin iki ayrı başarısızlık kuralı burada da geçerli — susmak kalibrasyon sorunu, kapsam pasajı olmadan cevaplamak sıralama sorunu; cevabın içinde kelime aramak ikisini de kaçırıyor.

**Alternatifler.**
- *JSON planı (mevcut `complete()` ile):* daha ucuz ve zayıf modelde daha dayanıklı, ama argüman doğrulamasını sağlayıcıdan bize taşıyor ve planın öğrenme hedefi (tool calling) atlanırdı.
- *`xg_analysis` ve `make_chart`'ı stub olarak kaydetmek:* reddedildi. Kayıtlı ama "Gün 15'te gelecek" diye hata atan araç, modelin seçeceği ve kullanıcının bekleyeceği araçtır. Kayıt açık uçlu, Gün 15 tek satırla ekler.
- *Araç sonuçlarını `default=str` ile JSON'a çevirmek:* ilk yazdığım buydu ve **sessiz bir hatayla geri döndü.** Postgres `numeric` → `Decimal` → `"909"`: modelin üzerinde akıl yürüttüğü her sayım string olarak gidiyordu. Hiçbir şey patlamadı, çünkü model bir string'i de aynı rahatlıkla alıntılar. Veritabanı testi yakaladı; `Decimal` artık tam sayıysa `int`, değilse `float`.
- *`naming.py`'yi `api/` altında bırakmak:* ajan onu import ettiğinde döngü oluştu (`api/__init__` → app → agents → naming). Paket köküne taşındı, geriye uyum aliası **bırakılmadı**: ikinci import yolu sapan kopyadır.

**Sonuç/ölçüm.** Duman koşusu **9/11 → 11/11** (prompt'ta tek paragraf + duman kontrolünde yapısal düzeltme; `config/rag.yaml` ve retrieval kodu değişmedi). Temiz koşu: 150 sn duvar saati, 285.067 prompt + 37.257 completion token, 11 vakanın 11'inde doğru araç. `cited_refusal_pressure` artık kapsam notunu adıyla anarak "pres verisi bulunmamaktadır" diyor — **Gün 12'nin ajana devrettiği ayrım kapandı ve ölçüldü.** `step_limit` araç kanıtıyla kontrollü duruyor, çökme yok.

İlginç bir yan gözlem: `out_of_scope_season` temiz koşuda **sıfır araç çağrısıyla** cevaplandı ("yalnızca 2025/26 kapsanıyor") — ilk koşuda aynı soruya önce sınırı söyleyip sonra 2025/26 sürümünü cevaplamıştı. İkisi de kabul edilebilir ve ikisi de sınırı söylüyor; bu model varyansı, ve `must_contain: ["2024/25"]` ikisini de tutuyor. Sıfır araçla cevap verilebilmesi "LLM sayı üretmez" kuralını **ihlal etmiyor çünkü cevapta sayı yok**; sayı içeren sıfır-araçlı bir cevap Gün 17'nin sayısal doğrulayıcısının yakalayacağı şey.

715 birim + 221 veritabanı testi yeşil. Maliyet: tek tam koşu ~322k token, ücretsiz katmanda bir günlük kotanın önemli kısmı — bu yüzden `agent-smoke` `--only` ve `--from` ile devam ettirilebilir ve `QuotaExhausted` koşuyu durdurup ne kadarının yapıldığını rapora yazıyor.

**Tarih.** 2026-12-07

## D-039: Rapor standardı şema, prompt değil — ve "LLM sayı üretmez"in ölçülebilir hali

**Bağlam.** CLAUDE.md bir scouting raporunun taşımak zorunda olduğu alanları sayıyor (kimlik, pozisyon grubu, dakika/maç, kullanılan eşik, örneklem uyarısı, veri kapsamı, her metriğin per-90 + yüzdelik + karşılaştırma grubu büyüklüğü, istatistik tanımları, benzer profiller, xG değerlendirmesi, sınırlamalar, atıf). Gün 13'e kadar bu liste **düz yazıydı**: ajan cevabında grup büyüklüğünü atlasa hiçbir şey fark etmezdi. Gün 14'ün işi listeyi çalışma zamanı kontrolü yapmak, ve projenin tek kırmızı çizgisi olan "LLM sayı üretmez"i bir dilek olmaktan çıkarıp ölçülen bir alana dönüştürmek.

**Karar.**

**1. Rapor iki katman: kanıt (kod kurar) + anlatı (model yazar).** Kanıt katmanı veritabanından gelir ve raporun **her** sayısı oradadır. Anlatı katmanının şemasında **tek bir sayısal alan yok** — yalnız `summary`, `role`, `strengths[]`, `weaknesses[]`, `sample_comment`. Bu Gün 13'ün dersinin (şemanın istemediği argüman modelin yanlış yapamadığı argümandır) çıktı tarafına taşınması.

**2. Zorunlu alanlar Pydantic `model_validator`'ları ile dayatılıyor, metin aramasıyla değil.** Eksik rapor *kurulamaz*: yüzdelik varsa `comparison_group_size > 0` ve kapsam dolu olmak zorunda; dakika eşiğin altındaysa `sample_warning` zorunlu **ve** tüm yüzdelikler null olmak zorunda (ikisi birlikte — uyarı olmadan null yüzdelik "eksik veri" gibi okunur, uyarı ile dolu yüzdelik oyuncunun içinde olmadığı bir popülasyona karşı sıralama demektir); benzer liste boşsa sebebi zorunlu; sınırlamalar ve atıf boş olamaz. Gün 13'ün `must_contain: ["yok"]` dersi: cevabın içinde kelime aramak akıcı yanlışı geçirir, yapısal kontrol geçirmez.

**3. Hiçbir bölüm sessizce boş kalmıyor.** Eksik benzerlik listesi *sebebini* taşır (eşik altı / vektörler çürük), uygulanamayan xG okuması *neden* uygulanamadığını yazar. Boş bölüm ile "üretilemedi" bölümü ekranda birbirinden ayırt edilemez, ve okuyucu ayrımı yapamazsa sessiz bir eksikliği tam bir rapor sanır.

**4. Eşik altı oyuncu rapor alır, reddedilmez.** `/players/{id}/similar` 422 döner ama `/players/{id}/report` **200** döner: 1 723 oyuncunun 651'i için üretilemeyen şey bir rapor standardı değildir, ve reddetmek reddin sebebini açıklayan tek belgeyi de silmek olur. Gün 7'nin "bozularak raporla" politikası burada doğrulayıcıyla **zorunlu** hale geliyor.

**5. Anlatı denetlenir: `unsupported_numbers()`.** Şema sayı alanı vermese de model bir cümlenin içine sayı *yazabilir*. Anlatıdaki her sayı belirteci kanıt kümesine karşı taranır; eşleşmeyenler `narrative_unsupported_numbers` alanında **ilan edilir** ve markdown'da **anlatıdan önce** basılır (sonra basmak, okuyucunun paragrafa güvenmesinden sonra uyarmak olur). Yuvarlama serbest (0,55 → "0,6" geçer: verilen bir sayıyı yuvarlamak uydurmak değildir), **küçük tam sayılar için muafiyet yok** — "5 gol" sıralama sayısı olabileceği halde işaretlenir. Yanlış işaret raporda bir satıra mal olur; kaçan uydurma, projenin üzerine kurulduğu tek kurala.

**6. Türkçe ondalık virgülü ve İngilizce noktası aynı belirteçte iki okuma olarak denenir.** Türkçe soruya İngilizce anahtarlı metriklerle cevap veren model tek paragrafta ikisini karıştırıyor; belirteç başına konvansiyon tahmin etmek denetimi metnin diline bağımlı yapardı. Kabul edilen hata (yanlış konvansiyonla rastlantısal eşleşme) kaçınılan hatadan (doğru alıntılanmış her ondalığı işaretlemek) çok daha seyrek.

**7. Yorum metni varsayılan olarak KAPALI.** `/players/{id}/report` varsayılanı `narrative=false`: kanıt yarısı bir veritabanı okumasıdır — bedava, deterministik, sağlayıcıdan bağımsız. **API anahtarı gerektiren bir rapor standardı standart değildir.** Ayrıca öğrenci bütçesi: her rapor görüntülemesi bir LLM çağrısı olsaydı UI'yi açmak para harcamak olurdu.

**8. Metrik tanımı ve formülü `config/metrics.yaml`'dan, modelden değil.** Metriği modelin kelimeleriyle açıklayan bir rapor o metriğin iki tanımına sahiptir. Aynı sebeple sınırlamalar ve G−xG'nin ortalamaya dönüş notu sabit metin: "aşırı performans ortalamaya döner" scouting yazınında en çok suistimal edilen cümledir ve model her raporda yeniden ifade ederse tahmine dönüşür.

**Alternatifler.**
- *Raporu tek bir LLM çağrısıyla üretmek (sayılar dahil):* reddedildi, projenin kırmızı çizgisi. Ayrıca Gün 17'nin sayısal doğrulayıcısı için karşılaştırılacak bir kanıt kümesi kalmazdı.
- *Markdown'ı Streamlit sayfasında f-string ile kurmak:* aynı rapor ekranda, `reports/scouting/`'de ve Gün 17'nin rubriğinde okunacak. Üç render üç standart demektir ve sapan, kimsenin bakmadığı olur. Tek saf fonksiyon (`render.py`).
- *`unsupported_numbers`'ı istisna yapmak:* reddedildi. Rapor render edilemez olurdu; görünür bir ihlal, görünmez bir rapordan iyidir.
- *Eşik altı oyuncuya 422:* reddedildi, bkz. karar 4.

**Ölçüm (gerçek veritabanı).** Kabul kriteri "şema doğrulama %100" tek bir oyuncuyla değil, **her (pozisyon grubu × eşik üstü/altı) hücresinden 8 oyuncu** çekilerek ölçüldü: 17 hücre, **136 oyuncu-sezon**, hepsi kurgu + render. Sonuç **136/136 = %100**, ortalama **616 ms/rapor**. Örneklemdeki 72 eşik altı oyuncunun **72'sinde** hem uyarı var hem de *tüm* yüzdelikler null. Kanıt raporu Rodri (DM, Premier League, 1 683 dk) için 21 metrik + 5 benzer profil + 6 veri kalitesi kontrolü; eşik altı Zito Luvumbo (FW, Serie A, 385 dk) için 19 metrik, tüm yüzdelikler null, uyarı hem başlıkta hem sınırlamalarda, benzerlik bölümü sebebiyle boş. Rapor kurgusu < 3 sn (test eşiği), API uçları Gün 12'nin profil ölçümüyle aynı mertebede. Yorum metni `gemini/gemini-3.1-flash-lite` ile bir çağrı: sayısal denetim **0 desteklenmeyen sayı** — anlatı yalnız 21 (maç), 1 683 (dakika) ve 41 (grup n) yazdı, üçü de kanıtta. 757 birim + 238 veritabanı testi yeşil.

**Bir gerçek bulgu, ilk gerçek raporda.** Rodri'nin xG bölümü "bu oyuncunun şut bazlı metrikleri yok (şut veya gol kaydı bulunmuyor)" yazdı. **Yanlış cümle.** Gerçek sebep: `shooting` kategorisi Gün 7'nin `POSITION_CATEGORIES`'inde yalnız AM/W/FW'de var, yani bir DM'in *radarı* şut metriklerini göstermiyor — oyuncunun şutu yok demek değil. Sekiz gol atan bir ön libero için bu cümle düpedüz yalan olurdu, ve **yanlış gerekçe eksik bölümden kötüdür çünkü okuyucu ona göre karar verir.** Düzeltme: xG okuması radarın kategorilerinden bağımsız olarak `player_metrics`'ten okunuyor; artık "uygulanamaz" yalnız kaleci veya gerçekten sıfır şut demek. Rodri'nin raporu şimdi npxG/90 0,08 · NPG/90 0,05 · G−npxG −0,59 · npxG/şut 0,10 taşıyor. İkincil etki: renderer'ın tanım sözlüğü artık radar dışı xG metriklerini de listeliyor — tablosu basılmış ama tanımı basılmamış sayı, okuyucunun güvenmek zorunda olduğu sayıdır.

**İkinci gerçek bulgu — ve bunu bulan şey örnekleme yöntemiydi, muhakeme değil.** İlk ölçüm %100 değil **%94,1** verdi: 8 başarısızlık, hepsi `KeyError: 'UNK'`. `player_season`'da 130 oyuncu-sezonun `position_group`'u `UNK` (Gün 3, `position_source = 'unknown'`, hiçbiri 231 dakikanın üstünde değil) ve Gün 7'nin `POSITION_CATEGORIES[position_group]` doğrudan indekslemesi bunların hepsinde patlıyordu. Yani bu **Gün 7'den beri var olan bir kusur** ve yalnız raporu değil `player_profile`'ı, dolayısıyla `GET /players/{id}/profile` ucunu da etkiliyordu: bozularak raporlaması gereken bir durum **500** veriyordu. Elle seçilmiş tek bir test oyuncusu bunu asla yüzeye çıkarmazdı; hücre bazlı örnekleme ilk koşuda çıkardı. Düzeltme `radar_categories()`: bilinmeyen grup için `discipline` hariç tüm kategoriler. Tahmini bir role daraltmak reddedildi — bilinmeyen şey tam olarak rolün kendisi, ve rol bazlı bir eksen kümesi basmak bilinmeyeni biliniyor gibi gösterirdi. Düzeltmeden sonra aynı örneklem **136/136**.

**Üçüncü düzeltme: `player_profile`'ın iki görüntülenen metni Türkçeleştirildi.** `sample_warning` ve `_POSSESSION_UNKNOWN_NOTE` İngilizceydi ve Türkçe raporun tam ortasında öyle görünüyordu. Kural bu paketin geri kalanıyla çelişmiyor, onu netleştiriyor: **log satırı ve istisna metni İngilizce, ekrana/rapora birebir basılan metin Türkçe.** Bir Türkçe raporun ortasındaki İngilizce cümle, okuyucunun yanındaki sayılara karşı da dikkatsizlik olarak okuduğu bir dikiştir. Hiçbir test İngilizce kelimelere bağlı değildi (hepsi `900`'ü veya alanın dolu olmasını kontrol ediyor), bu yüzden çeviri tek bir davranış değişikliği getirmedi.

**Açık kalan.** `similarity.PlayerNotQualifiedError`'ın metni hâlâ İngilizce. O bir istisna metni ve üç yere gidiyor (HTTP 422 detayı, ajana araç hatası, log), yani yukarıdaki kuralın sınırında duruyor — raporun kendi `unavailable_reason`'ı zaten Türkçe olduğu için rapor standardı etkilenmiyor.

**Tarih.** 2026-12-08

## D-040: Şut bazlı xG — G − xG'ye bir hata payı, ve ±%1 kriterinin ölçeklenme sınırı

**Bağlam.** Gün 15'in görevi `xg_analysis(player)` + şut haritası; kabul kriteri "simülasyon ortalaması xG toplamıyla ±%1" ve "hücum yönü doğru". Bu, projenin **olay düzeyine ilk inişi**: Gün 4'ün metrikleri, Gün 7'nin profili ve Gün 14'ün raporu sezon toplamlarından (`player_match_stats`) geliyordu. İnmenin sebebi tek bir eksiklikti: bir sezonluk `G − xG`'nin **hata payı yok**. `kb/xg-regression.md` "bu fark büyük ölçüde şanstır" diyor, rapor bu cümleyi her seferinde basıyordu, ve **arkasında hiçbir sayı yoktu** — projenin başka hiçbir yerde yapmadığı türden bir iddia.

**Karar.**

**1. Simülasyon: her penaltı dışı şut, olasılığı kendi xG'sine eşit bağımsız bir Bernoulli denemesi.** Dağılımdan ortalama, sd, yüzdelikler ve **`P(gol ≥ gerçekleşen)`** çıkar. Rapor artık "G − xG = +4,81" yerine "bu şutlarla 24 veya daha fazla gol olasılığı %12,2" yazabiliyor. Bağımsızlık varsayımı sınırlamalara **yazılır** (seken toplar bağımsız değil, yani gerçek dağılımın uçları biraz daha geniş).

**2. Kabul kriteri sampler'ın özelliğidir, oyuncunun değil — ve bu, koşu sayısını sabitlemeyi imkânsız kılar.** Bernoulli toplamının beklenen değeri *tam olarak* `Σp`'dir, yani her sapma örnekleme hatasıdır. Ama kriter **bağıl**, hata ise mutlak: ortalamanın standart hatası `sqrt(Σp(1−p)/n)`. 19 xG'lik bir santrfor 3 404 koşuda yakınsıyor; 0,034 xG'lik tek şutluk bir oyuncu **2,6 milyon** istiyor. Bu yüzden koşu sayısı varyanstan **hesaplanıyor** (`required_simulations`, 3σ marjıyla), sabitlenmiyor.

**3. Tavan koşu sayısında değil, çizimde (`MAX_DRAWS`).** İlk sürüm 200 000 koşuda sabitti ve gerçek bir oyuncuda kriteri kaçırdı — üstelik *sessizce*: `within_tolerance` tesadüfen `True` geldi (%0,73 sapma, 1σ ≈ %1,2), yani garanti düşmüştü ama hiçbir alan bunu söylemiyordu. Doğru knob koşu değil: bir koşunun maliyeti **çizdiği şut sayısıdır**, ve milyonlarca koşuya ihtiyaç duyan oyuncu tam da neredeyse hiç şutu olmayan oyuncudur. Koşular bir **gol sayısı histogramına** biriktiriliyor (sonuç `[0, şut]` aralığında tam sayı, yani histogram kayıpsız), böylece bellek koşu sayısından bağımsız — aksi halde 9,7 M koşu parça başına 78 MB'lık bir dizi demekti.

**4. Penaltılar her npxG rakamının dışında, kendi kalesine goller şut değil.** İlki npxG tanımı (CLAUDE.md); üç penaltı atan birinin dağılımına 0,76'lar hâkim olurdu. İkincisi veri bulgusu: sezondaki 86 kendi kalesine golün **hepsinde `xg` NULL**, bunlar rakip kaleye yönelmiş deneme değil — ama `player_season_stats.shots` onları **sayıyor** (76 oyuncu-sezon etkileniyor; Bernd Leno'nun "1 şutu" bir kendi kalesine golü). Gizlenmiyor: `own_goals_excluded` alanı ve mutabakat notu farkı açıklıyor.

**5. Mutabakat bir alan, bir varsayım değil.** Şut olayları ile `player_season` toplamları aynı npxG'yi vermek zorunda; birini sessizce seçmek tek isme sahip iki tanım demekti. `XgReconciliation` farkları taşıyor ve `agrees` false ise UI uyarı basıyor.

**6. API şutları **veri** olarak döner, PNG olarak değil.** `/players/{id}/xg` şut listesini verir, Streamlit çizer — Gün 12'nin radar için kurduğu yön (JSON → Pydantic → çizim). `/shotmap.png` ucu çizim kurallarını transportun arkasına koyar, UI onlara erişemez, ve aynı türden iki görsel iki yerde render edilirse iki standart olur. 422 yok: bunlar gerçekten atılmış şutların toplamı, Gün 8'in reddettiği türden az örneklemli per-90 oranı değil.

**7. Şut haritasında koordinat dönüşümü yok.** OpenPlay 0–100 saklıyor ve her takım x=100'e hücum ediyor; bu **tam olarak** mplsoccer'ın `opta` sahası. Metreye çevirmek ya da örneklerde sık geçen `statsbomb` sahasını seçmek her şutu yanlış yere koyar — **ve bu hata sayılarda görünmez, yalnız sahada görünür.** "Hücum yönü doğru" kriteri böylece iki kontrol edilebilir olguya iniyor: saha 0–100 olanı, ve x=100 dikey yarı sahanın üst kenarı.

**Alternatifler.**
- *Koşu sayısını 10 000'de sabitlemek:* reddedildi, bkz. karar 2–3. Düşük hacimli oyuncularda kriteri sessizce kaçırırdı.
- *Her koşunun sonucunu dizide tutmak:* reddedildi; bellek koşu sayısıyla büyür ve asıl ihtiyacı olan oyuncu en çok koşuya ihtiyaç duyandır.
- *Eşik altı oyuncuyu reddetmek:* reddedildi. Gün 8'in 900 dakika kuralı per-90 **oranları** içindi; burada her sayı ham toplam ve simülasyon kendi belirsizliğini zaten raporluyor.
- *`/shotmap.png` ucu:* reddedildi, bkz. karar 6.
- *`player_season_stats.shots`'tan kendi kalesine golleri çıkarmak için Gün 4 metriklerini değiştirmek:* yapılmadı. Bulgu raporlandı; `npxg_per_shot`'ın paydasını geriye dönük değiştirmek Gün 4'ün ölçümlerini ve Gün 6'nın altın setini sessizce kaydırırdı.

**Ölçüm.** `make xg-audit`, şutu olan **1 425 oyuncu-sezonun tamamı**: ±%1 içinde **1 425/1 425**, koşu bütçesiyle yakınsayan **1 425/1 425**, en kötü sapma **%0,936** (Dodô), mutabakat tutmayan **0**, süre **33,9 sn**, maliyet **$0** (numpy + matplotlib, hiç LLM yok). Tek oyuncu örneği: Haaland 122 penaltı dışı şut · npxG 19,19 · 24 gol · G−xG +4,81 · `P(≥24) = %12,2` · sapma %0,150. Popülasyonun en zor vakası 0,0092 xG'lik tek şut, 9,7 M koşu gerektiriyor ve tavanların içinde kalıyor.

**Simülasyonun raporda ne değiştirdiği, bir örnekle.** Rodri'nin `G − xG` değeri **−0,59**; tek başına "beklenenin altında bitiriyor" diye okunur. Simülasyon: 16 penaltı dışı şut, 1,59 xG, `P(≥1 gol) = %83,0` — yani attığı 1 gol bu şut setinin **tipik** sonucu. Rapordaki ortalamaya dönüş cümlesi artık bu sayının yanında duruyor.

**Ajanın iki boş slotu doldu.** Gün 13 `TOOLS`'u bilinçli açık bırakmıştı (kayıtlı ama "henüz yok" diyen araç, modelin seçeceği ve kullanıcının bekleyeceği araçtır). `xg_analysis` ve `make_chart` eklendi. İkincisi **sonucu cevap olmayan tek araç**: bir dosya yolu döner, model görüntüyü göremez, ve hem araç çıktısı hem sistem prompt'u bunu açıkça söyler — aksi halde model görmediği bir resmi betimler. `xg_analysis` şut listesini **döndürmez**: 122 satır koordinat karakter bütçesini yer ve modelin onlarla yapacağı bir şey yok; ona lazım olan, hesaplayamayacağı şey olan dağılımdır.

**Duman koşusu ve bir gerileme: iki araç eklemek yol seçimini bozdu, ama sebebi şemalar değil prompt'tu.** 13 vakalı koşu ilk denemede **11/13** geçti ($0,263; 495 942 + 45 644 token — tahminim $0,22'ydi, **girdiyi %30 eksik öngördüm**: iki tur koşan vakada önceki araç çıktısı prompt'a yeniden yazılıyor ve bunu hesaba katmamıştım). Yeni iki vaka da geçti. Düşen vaka Gün 13'te geçen `sub_threshold_player`'dı: "Séamus Coleman'a benzeyen oyuncular kimler?" sorusuna ajan `similar_players` yerine `player_profile` çağırdı. **Üç koşuyla izole edildi:** Gün 13 prompt + Gün 13 araçlar → `similar_players`; Gün 13 prompt + **Gün 15'in altı aracı** → yine `similar_players`; Gün 15 prompt + Gün 15 araçlar → `player_profile`. Yani iki ek araç şeması değil, prompt'a eklediğim paragraflar yol sinyalini seyreltti.

Dikkat çekici olan: **cevap doğruydu.** `player_profile` eşik altı oyuncu için `min_minutes_threshold`'u ve örneklem uyarısını döndürüyor, ajan da "40 dakika, 900 eşiğinin altında, liste oluşturamıyorum" dedi — hiçbir sayı uydurulmadı ve vakanın yazılı amacı (ret kullanıcıya gerekçesiyle ulaşmalı) karşılandı. Karşılanmayan şey vakanın varsaydığı **yol**du. Buna rağmen benchmark değil **prompt** düzeltildi, ve gerekçe testten bağımsız: 900 dakika reddi Gün 8'in **tek kaynaklı, ölçülmüş cümlesidir** ve o aracın içinde yaşar; aynı sonuca profilden varmak modelin kuralı her seferinde kendi kelimeleriyle yeniden ifade etmesi demektir — D-039'un metrik tanımları için yasakladığı şeyin aynısı. Eklenen tek satır: "soruyu sahiplenen aracı kullan, cevap verdirilebilecek olanı değil". Doğrulama: düşen vaka + dört komşu vaka **5/5**.

**İkinci başarısızlık kod değil, makine:** `cited_refusal_pressure`'da `methodology_search` iki denemede de `OSError 1455` (Windows sayfa dosyası çok küçük) verdi — torch bge-m3 + reranker'ı yükleyemiyor. Aynı koşuda `methodology_definition` geçmişti, yani model bir kez yüklendi ve bellek sonra bitti; aynı tavan `make test-db`'yi de tek seferde bitirtmiyor. Bir şey doğru çalıştı: araç hatası okunabilir mesaja dönüştü, döngü durmadı, ve Gün 13'ün `must_cite` kontrolü "akıcı ama atıfsız" cevabı yakaladı.

**Ve "disk boş, o yüzden bellek de boş" sanmak tam olarak buradaki hata olurdu.** C:'de 72,5 GB boş alan vardı; `pagefile.sys` ise 4,32 GB'da duruyordu, yani commit tavanı RAM + 4,32 = 20 GB ve anlık commit boşluğu **2,7 GB**. Teşhisi kesinleştiren sayı `Win32_PageFileUsage.PeakUsage = 1,63 GB`: dosya **hiç büyümemiş**. "Sistem tarafından yönetilen" mod sayfa dosyasını kademeli basınç altında büyütür, buradaki talep ise torch'un tek seferde istediği büyük bir **adres alanı rezervasyonu** — büyüme yetişmeden ret geliyor. Dolayısıyla çözüm disk boşaltmak değil, dosyayı **önceden ayırmak**: açık alt sınır 16 GB (tavan 32 GB) → commit boşluğu 2,7 → **18,4 GB**. Sonuç: `make test-db` ilk kez **tek süreçte** bitti (263 test, 322 sn; daha önce dosya dosya koşturup 261 sayabilmiştim — düzeltilmiş sayı 263) ve tam duman koşusu **13/13** geçti (205 sn, 518 787 + 52 167 token, **$0,286**).

**Düzeltilmiş prompt iki davranışı da değiştirdi ve ikisi de geçti:** `profile_qualified` artık `player_profile` yanında `xg_analysis`'i de çağırıyor — yönlendirme satırının istediği şey bu; `out_of_scope_season` ise 2024/25 sorusunu modelin hafızasından reddetmek yerine `sql_query`'ye soruyor ve boş sonuçla reddediyor. İkincisi bir araç çağrısı harcıyor ama reddi veriye dayandırıyor; Gün 16'nın araç seçimi benchmark'ı bu tercihi ölçecek yer.

**Tarih.** 2026-12-08

## D-041: Ajan değerlendirmesi — üç ayrı boyut, veritabanının hakemliği, ve ücretli koşudan ayrılmış puanlama

**Bağlam.** Gün 16'nın görevi 30 görevlik ajan benchmark'ı + Langfuse + `make eval-agent`; kabul kriteri araç seçimi ≥ %85, görev başarısı ≥ %70, adım/süre/maliyet raporlu. Gün 13'ün `smoke.yaml`'ı *kablolamayı* kanıtlıyordu ve kasıtlı olarak kaba kontroller taşıyordu; "cevap doğru şeyi söylüyor mu" yargılanan bir kriter ve yargılanan kriterlerin arkasında bir rubrik olmak zorunda.

**Karar.**

**1. Üç boyut ayrı puanlanır, biri kapı dışıdır.** `tool_choice` (iz'den okunur), `task_success` (cevabın taşıdıkları), `grounding` (cevaptaki her sayı bir araç çıktısında var mı). Eşik ilk ikisinde; grounding **raporlu ama kapıya girmiyor** — planda sayısı olmayan bir ölçüme eşik koymak kriteri uydurmak olur, ve onu orana çevirecek gün Gün 17. Gün 6'nın dördüncü boyutu "doğru sayı, yanlış sebep"i yakalamıştı; burada da "doğru cevap, yanlış araç" ile "doğru araç, eksik cevap" aynı sayıya çökerse ikisinin farklı düzeltmeleri görünmez olur.

**2. Beklenen her olgu bir sorgudur, elle yazılmış bir sayı değil — oyuncu adları dahil.** Gün 6'nın dersi: çürümüş referans "model yanlış" diye raporlanır ve olmayan bir prompt hatası aratır. Kolon adı değişen bir migration artık sorguyu **yüksek sesle** patlatıyor (`make eval-agent-gold`, ayrıca db testinde). Sayı karşılaştırması Türkçe virgül / İngilizce nokta ve kısaltmaya toleranslı; ad karşılaştırması aksansız (`Casadó` ≈ `Casado`) — modelin klavyesini ölçmek istemiyoruz.

**3. Referans, yargıladığı şeyin ikinci bir uygulaması olamaz.** İlk taslak Rodri'nin en benzer oyuncusunu SQL'de kosinüsle sıralıyordu; elle yazılan sorgu **Locatelli'yi 0,729 ile birinci** yaptı, `similar_players` ise **Pedri'yi 0,619 ile** döndürüyor (çünkü `role` ağırlığı sorgu anında, D-032'nin karekök düzeltmesiyle uygulanıyor). İki uygulama uyuşmadığında benchmark kendi hatasını modele yazar. Benzerlik görevleri bu yüzden sıralama referansı taşımıyor; **popülasyonu saymak serbest, sıralamak yasak** ve bunu bir test zorluyor (`<=>` veya `.vec` geçen referans sorgusu yok).

**4. Koşu ve puanlama ayrı süreç.** Her `AgentRun` diske yazılıyor (`reports/agent_eval/runs/<model>/<görev>.json`), puanlama o dosyaları okuyor, `--regrade` modeli hiç çağırmıyor. Gerekçe ölçülmüş: Gün 6'da %66,7 → %80,6 hakemi düzelterek geldi, %80,6 → %86,1 modeli değiştirerek; Gün 11'de tuzak reddi 8/12 → 10/12 sistemde tek satır değişmeden. Bu projenin en büyük kazançları benchmark'ı düzeltmekten geldi, ve her düzeltme için 30 görev ödenen bir benchmark gerektiğinden daha az düzeltilir. **Bugün tam olarak bu oldu:** ilk puanlama 28/30 verdi, dört bulgunun üçü hakem kusuruydu, düzeltme **$0**'a yeniden puanlandı.

**5. Langfuse opsiyonel ve durumu üç değerli.** `off` (anahtar yok), `on`, `unavailable` (anahtar var, paket yok). Boolean üçüncüyü birinciden ayırt edemez ve düzeltilmesi gereken o: operatör izlediğini sanırken sessizce hiçbir şey göndermeyen bir koşunun eksik verisi ajana yazılır. Gün 5'in düşürülen parametre duruşunun aynısı — kaydedilen bozulma karşılaştırılabilir, sessiz olan değil. Panolar Gün 21.

**Ölçüm (30 görev, `gemini-3.1-flash-lite`, `.env`'deki model).** Araç seçimi **%96,7 (29/30)**, görev başarısı **%100 (30/30)**, grounding **%100 (30/30)**; tur ortalaması 0,97 (bütçe 6, adım sınırına takılan 0), süre ortanca 12,9 sn / p95 43,7 sn / en yavaş 98,0 sn, **155 293 + 14 021 token, $0,0816**. Kategori bazında tek açık `routing` (2/3).

**Üç hakem kusuru, üçü de koşudan bağımsız gerekçelerle düzeltildi.** Bir hakemi başarısızlıkları gördükten sonra gevşetmek, gerekçeleri o başarısızlıklara dayanıyorsa benchmark'ı kendine uydurmaktır; bu yüzden her biri kendi başına savunulabilir olmak zorundaydı:
- **Kesme, yuvarlama değil.** Profil aracı `shot_accuracy_pct = 28,235294…` döndürdü, model `%28,23` yazdı; yalnız yuvarlamayı kabul eden kural bunu reddediyordu (28,24). 0,55 için "0,6"yı kabul edip 28,2352 için "28,23"ü reddetmek *provenance* değil aritmetik stil denetlemektir. Genişleyen pencere son yazılan basamakta bir birim.
- **Sezon etiketi nicelik değildir.** `ref-03`'ün doğru cevabı "verim 2025/26 ile sınırlı, 2026/27 için tahmin yapamam" idi ve denetleyici `27`'yi dayanaksız işaretledi — çünkü belirteç etiketi yarılarına bölüyor. Kapsam dışı sezonu **adıyla anmanın** doğru cevap olduğu tek görevin temiz puan alamaması demekti bu; muafiyet sayıya değil, metinde bir etiketin içinde geçmesine veriliyor.
- **Sıfır olgusunun rakamı yoktur, ve kelime listesi davranışı ölçmez.** `xg-04`'ün cevabı "penaltı dışı şut girişiminde bulunmamıştır" — tam, doğru, ve içinde "0" yok; referans olarak şut sayısını şart koşmak ifadeyi puanlar. `sim-03`'ün cevabı reddi kusursuz aktarıyordu ("yalnızca 40 dakika … en az 900 dakika şart koşmaktadır") ama benim grubumda "eşik"/"altında" vardı. Kriter artık **eşiğin kendisi**, veritabanından: Gün 11'in kuralı (kontrol davranışı sormalı, ifadeyi değil) ve Gün 13'ün `must_cite`'ının aynı dersi.

**Gerçek bulgu bir sayma hatasıydı ve Gün 15'in maliyet rakamını da geçersiz kılıyor.** `run_agent` her koşuya istemcinin **kümülatif** token sayacını yazıyordu (`graph.py`, Gün 13). Bir suite tek istemci paylaşıyor — bu kasıtlı, yeniden denemeler ve düşürülen parametreler suite'in gerçek davranışını vermeli — dolayısıyla 30 koşunun toplamı **üçgensel** bir sayı oluyor. Teşhisi veren şey ne bir test ne de bir hata mesajıydı: **token sayıları görev dosyası sırasıyla monoton artıyordu** ve hiç araç çağırmayan `ref-03` en yüksek sayıya sahipti. İlk rapor 30 görev için 2 407 282 girdi token'ı ve **$1,2376** yazdı; son görevin sayacı 154 472 idi. Düzeltmeden sonra gerçek ölçüm **155 293 token / $0,0816**. Bu, Gün 15'in `agent-smoke` rakamını da (518 787 token, **$0,286**) aynı şekilde geçersiz kılıyor — o da aynı sayaçları topluyordu; düzeltme `AgentRun`'a koşunun **kendi deltasını** yazıyor ve bir regresyon testi iki koşunun tek istemciyle kendi kullanımlarını raporladığını doğruluyor. **Kendi maliyet tahminim de bu yüzden 10 kat şaştı:** $0,66 dedim, çünkü tahmini Gün 15'in zaten yanlış olan rakamından türettim. Zincirin doğru okunuşu: yanlış tahmin ← yanlış ölçüm ← sayaç hatası.

**Kalan tek açık ölçüldü ve prompt'a dokunulmadı.** `route-01` ("Silva'nın profilini çıkar", dört oyuncu eşleşiyor) iki koşuda **iki farklı yol** izledi: birincisinde `player_profile` (isim çözücü aday listesiyle reddediyor, D-038), ikincisinde `sql_query` ile adayları kendisi listeleyip kullanıcıya sordu. Kullanıcıya giden cevap ikisinde de doğru, yani `task_success` geçiyor; `tool_choice` ise ikincisinde başarısız, çünkü soruyu **sahiplenen** araç profildir ve ölçülen garanti onun çözücüsünde. Gün 15 benzer bir sapmada prompt'u düzeltmişti, ama orada gerekçe testten bağımsızdı *ve* bir doğrulama koşusu vardı; burada elimde **n=2 ve iki yön** var. İki gözlemden birinin dönmesi prompt hakkında kanıt değil, bu yüzden rapor edildi, düzeltilmedi — eşik (%85) zaten geçiyor.

**Sonuç/ölçüm.** 848 birim + 265 veritabanı testi yeşil. Kapı: araç seçimi %96,7 (eşik %85), görev başarısı %100 (eşik %70). Gün boyunca ödenen toplam: iki tam koşu ≈ **$0,16** (ikincisi yalnız sayaç düzeltmesini ölçmek için), yeniden puanlamaların tamamı $0.

**Tarih.** 2026-12-10

## D-042: Rapor kalitesi — bağımsız yoldan yeniden türetme, ve üç ayrı payda

**Tarih.** 2026-12-11 (Gün 17)

**Bağlam.** Gün 14 rapor standardını şemaya gömdü: eksik rapor *kurulamıyor*. Bu güçlü bir garanti ama iki boşluk bırakıyor. Birincisi, şema bir alanın **dolu** olduğunu bilir, içindeki sayının **doğru** olduğunu bilmez — `player_metrics`'ten gelen bir yüzdelik yanlış olsa rapor yine de kurulurdu. İkincisi, şema nesneyi doğrular, **ekrana basılanı** doğrulamaz: render'dan düşen bir bölüm tüm şema testlerini geçer. Üstüne Gün 11'den taşınan faithfulness kriteri var (≥ 0,85): Gün 10 bilinçli olarak sentez yapmayan bir araç kurduğu için orada ölçecek nesne yoktu, Gün 14 ise gerçek üretilmiş metin üretti.

**Karar.**

**1. Referans aynı yolu kullanamaz.** Rapor `player_metrics` → `player_per90` → `player_season` → `player_season_club` zincirini okuyor; raporu o zincire karşı kontrol etmek zincirin kendisiyle tutarlı olduğunu kanıtlar. Doğrulayıcı `player_match_stats` ham maç satırlarından başlıyor, Python'da topluyor ve her metriğin `config/metrics.yaml`'da **beyan ettiği formül metnini** ayrıştırıp uyguluyor. Dört şekil 38 formülün tamamını kapsıyor. Beyan edilen formül raporun sayının yanına bastığı sözleşmedir ve bugüne kadar sayının ona uyduğunu hiçbir şey kontrol etmiyordu. Yüzdelikler de aynı yolla: popülasyonun değerleri ham satırlardan yeniden hesaplanıyor, sonra `(altındakiler + 0,5 × berabereler) / n`, kapsam seçimi config'ten.

**2. Benzerlik skorları doğrulanamaz ilan edilir, kontrol edilmez.** D-041'in kuralı: popülasyonu saymak serbest, sıralamak yasak. İkinci bir kosinüs uygulaması ağırlıklandırma konusunda birinciyle anlaşmaz ve benchmark farkı rapora yazar. Komşuların dakikası ve geniş havuzu doğrulanıyor, skoru doğrulanmıyor. Aynısı eşik altı oyuncuların grup büyüklüğü için geçerli: Gün 7 orayı metriğin en geniş grubundan doldurur, yeniden türetmek fallback'i kontrol etmek değil yeniden yazmak olurdu. İkisi de **paydadan düşer** (Gün 6'nın kuralı: yargılanamayan ayrı sayılır, geçmiş sayılmaz) — 1 900 hücrenin yanında 238 doğrulanmayan hücre raporlanıyor.

**3. Üç kriter, üç ayrı payda.** Sayısal doğruluk **hücre** sayar (70 sayıda bir yanlış yüzdelik, 35 yanlışla aynı kusur değil); zorunlu alanlar **rapor** sayar (atfı eksik bir rapor %97 uyumlu değildir); faithfulness **iddia** sayar (anlatının doğruluk birimi cümledir, dosya değil). Her oran paydasıyla basılıyor.

**4. Zorunlu alanlar render edilmiş markdown üzerinde, ve kelime araması değil.** Gün 13'ün dersi: akıcı bir yanlış cevap `must_contain`'i geçmişti. Her kontrol yapısal bir olgu iddia ediyor; tek istisna standardın kendisinin birebir metin şart koştuğu yer (D-032'nin benzerlik cümlesi).

**5. Örneklem bir kez çekilip sabitlendi.** Gün 14 hücre bazlı örneklemeyle `UNK` çökmesini buldu; elle seçilen tek oyuncu bulamazdı. Ama özneleri her koşuda değişen bir benchmark gerilemeyi farklı örneklemden ayırt edemez. 17 hücre öznesi (hücre ortalama dakikasına en yakın oyuncu) + 3 adlandırılmış kenar vakası (lig içi transfer, sezonun en yüksek npxG'si, eşik üstü ama sıfır şut) `evals/reports/players.yaml`'da sabit, ve `make eval-reports-gold` her beyanı veritabanına karşı yeniden okuyor. Kapsama kontrolü ters yönde de çalışıyor: veride var olup öznesi olmayan hücre bir bulgudur.

**6. Anlatı yarısı varsayılan kapalı, ve koşu/puanlama ayrı.** Sayısal doğruluk ile zorunlu alanlar her commit'te geçerli olmak zorunda ve sağlayıcı anahtarı istemiyor (Gün 14'ün anlatıyı kapalı tutma gerekçesi). Anlatılar `reports/report_eval/runs/<model>/`'e yazılıyor, `--regrade` modeli hiç çağırmıyor.

**7. Hakem kararı da önbelleklenir, ve bunu Gün 16 yapmak zorunda değildi.** Orada puanlama depolanmış koşu üzerinde bedava aritmetikti, her çağrıda yeniden yapılabilirdi; burada hakem kendisi bir model çağrısıdır, yani raporu yeniden üretmek kimsenin istemediği ikinci bir görüşü satın alır. Boşluk bir hatayla ortaya çıktı: tam koşudan sonra ücretsiz yarıyı koşmak eksiksiz raporun üzerine "faithfulness ölçülmedi" yazan bir raporu yazdı. Kararlar artık anlatının yanında saklanıyor, tam raporu yeniden üretmek **$0 ve 11,4 sn**, ve yeni bir görüş istemenin yolu `--regrade`.

**8. Faithfulness hakeminin LLM'siz bir eşleniği var.** Yargıladığı şeyle aynı malzemeden yapılmış hakem bilinen bir zayıflıktır; cevap ona güvenmek değil, yanına deterministik bir ölçüm koymaktır. Gün 14'ün `unsupported_numbers` denetimi aynı metinde modelsiz koşuyor ve ikisi birlikte basılıyor — hakem uydurma bir sayıyı "desteklenmiş" sayarsa oran onunla açıkça çelişir.

**Alternatifler.**
- *Raporu `player_metrics`'e karşı doğrulamak.* Reddedildi: ölçtüğü şey view'ın kendisiyle tutarlılığı olurdu, yani her zaman %100.
- *Ragas faithfulness'ı hazır kullanmak.* Reddedildi: iddia ayrıştırması korpus değil **kanıt JSON'u** üzerinde ve yüzdelik yönü gibi veri kümesine özel kurallar prompt'a girmek zorunda; hazır metrik o kuralları bilmez ve "yüzdelik 5 kötüdür" gibi bir sözleşmeyi ihlal eden cevabı destekli sayar.
- *Dört boyutun hepsine eşik koymak.* Reddedildi: planın sayısı olmayan ölçüme eşik koymak kriteri uydurmaktır (D-041). Yasak iddia, yüzdelik yönü ve örneklem dürüstlüğü raporlanıyor, kapıda değil.
- *Ölçülmeyen faithfulness'ı geçmiş saymak.* Reddedildi: anahtarsız koşu yeşil görünürdü. Kriter "ölçülmedi, açık kaldı" diye basılıyor.

**Sonuç/ölçüm.** Sayısal doğruluk **%100 (1 900/1 900)**, eşik %98. Zorunlu alanlar **%100 (20/20)**, eşik %100. Faithfulness **%98,0 (192/196)**, eşik 0,85. Eşiksiz: yasak iddia 0, yüzdelik yönünü ters okuyan 0, dayanaksız sayı içermeyen anlatı 20/20, doğrulanmayan hücre 238. Ücretsiz yarı 94 sn / 9 sorgu / $0; anlatı + hakem **$0,1004**, 20 anlatının önbellekten yeniden puanlanması **$0,0653**, tam raporun önbellekten yeniden üretimi **$0 / 11,4 sn**. Gün boyunca ödenen toplam ≈ **$0,24** (iki öznelik deneme koşusu ve zehirlenmiş anlatı kontrolü dahil). 922 birim + 275 veritabanı testi yeşil.

**İlk koşu %84,4 verdi ve 297 başarısızlığın tamamı benim referansımın kusuruydu.** Üçü ayrı türden: (1) popülasyon yalnız `player_id` ile anahtarlanmıştı, lig değiştirenin iki sezonu tek satıra birleşti ve FW/eng grubu 48 yerine 51 çıktı — öznenin kendi değeri doğru kalırken hücredeki her yüzdelik kaydı; (2) `real` kolonlar tel üzerinde ~7 anlamlı basamakla geldi ve 79 doğru değeri 4e-8 saptırdı (D-017'nin float32 tuzağı, bu kez wire'da; `SELECT`'te genişletme + toleransın verinin kendi hassasiyet tabanına ayarlanmasıyla düzeldi); (3) komşular raporun bastığı lig **adıyla** aranıyordu, verinin sakladığı kodla değil — Gün 12'nin sessiz boş sonuç tuzağı, bu kez benchmark'ın içinde. Yalnızca %100 raporlayabilen bir doğrulayıcı hiç koşmayandan ayırt edilemez, bu yüzden bir mutasyon testi gerçek bir metriği %1 kaydırıp **tek** hücrenin düştüğünü iddia ediyor.

**Hakemin tek kusuru bulundu ve $0'a düzeltildi.** Doğru bir cümleyi "çelişiyor" saydı: Barrenetxea'nın `miscontrols_per90` yüzdeliği 5,1 ve D-020 onu **zaten** çevirmiş (100 = en iyi), yani anlatının "iyileştirmeye ihtiyaç var" demesi doğruydu. Prompt sözleşmenin yalnız yarısını yazıyordu (düşük-iyi metrikte yüksek yüzdeliği kötü okumak), iki yönlü hale getirildi ve önbellekli anlatılar yeniden puanlandı: %96,9 → **%98,0**, sistemde tek satır değişmeden. Gerekçe bu başarısızlıktan bağımsız: prompt'un eksik bıraktığı yarı, hangi yöne düşerse düşsün eksikti.

**Kalan dört desteklenmeyen iddianın dördü de niteliksel ve hiç sayı taşımıyor** ("güvenli pas tercihlerine odaklanıyor", "geçişlerde sorumluluk alıyor"). Bu kriterin var olma sebebi tam olarak bu boşluk: sayısal denetim 20/20 temiz görüyor, çünkü kontrol edilecek bir rakam yok.

---

## D-043: Kendi xG modeli — referansın kendisi kayıyor, ve ECE tek başına bir model seçemiyor

**Tarih.** 2026-12-11 (Gün 18)

**Bağlam.** D-021 xG modelini tampon günden çıkarıp Gün 18'e sabitledi: 24 günün tek gözetimli öğrenme çalışması bu. Değerlendirme için hazır bir referans var (OpenPlay'in `openplay_xg_v1`'i) ve şut verisi 12 sezon geriye gidiyor, yani gerçek bir zamansal eğitim/test ayrımı kurulabiliyor. Başarı tanımı sahibi tarafından konuldu ve "OpenPlay'i geçmek" değil: **kalibrasyonun daha doğru olması ve farkı açıklayabilmek.**

**Karar.**

**1. Model ürüne bağlanmadı; kapı açık bırakıldı.** OpenPlay xG kanonik kalıyor. Değiştirmenin bedeli ölçüldü: `config/metrics.yaml`'da 4 xG metriği (`npxg_per90`, `npxg_per_shot`, `goals_minus_npxg`, `npxg_xa_per90`) → her yüzdelik → Gün 8'in benzerlik vektörleri (ölçülmüş %70,7) → Gün 6'nın 15 ve Gün 16'nın 23 altın referansı → Gün 17'nin 1 900 hücresi; ve Gün 19–24 eşiklerini başka bir sistemde kalibre etmiş olurdu. D-040 aynı hamleyi Gün 4'ün `npxg_per_shot` paydası için bir kez reddetmişti. Tahminler `football.shot_xg`'ye yazılıyor (migration 011) ama **hiçbir şey okumuyor** — bağlamak bir sorgu, bir migration değil.

**2. Eğitim verisi Postgres'ten değil parquet'ten geliyor, ve bu günün tek istisnası.** Veritabanı donmuş 2025/26'yı tutuyor, eğitim 12 sezon istiyor. `openplay.shots()` doğrudan okunuyor; yüklemeden hemen sonra 28 kolona projeksiyon yapılıyor (ölçüldü: 120 MB → 23 MB, ve bu makine bir kez sayfa dosyası tavanına çarptı).

**3. Zamansal bölme, ve seçim ile kalibrasyon ayrı sezonlar.** Eğitim 1415–2223 (253 550), seçim 2324 (29 152), kalibrasyon 2425 (27 785), test 2526 (28 016, bir kez skorlanır). İlk taslak 2324+2425'i havuzlayıp grid, early stopping ve kalibratörü aynı satırlarda koşturuyordu: modeli seçen satırlarda kalibratör fit etmek düzeltme sonrası ECE'yi iyimser yapar, ve ECE günün başlık sayısı — yani en çok güvenmemiz gereken metrik bozulmuş olurdu. Ayırmanın maliyeti sıfır.

**4. `log_loss` ve `brier_score_loss` sklearn'den çağrılıyor, yazılmıyor.** İlk plan ikisini de elle yazıyordu. (Plan `calibration_curve`'ü de çağırmayı öngörüyordu; uygulamada çağrılmadı — kova dökümü `scoring.calibration_table` içinde elle kuruldu, çünkü paylaşılan kenarları dışarıdan almak ve etkin kova sayısını raporlamak gerekiyordu, ikisi de sklearn'in arayüzünde yok. Bu, incelemede yakalanan bir doküman hatasıydı: iddia tam olarak "elle aritmetik yazmadık" cümlesinin içindeydi.) Ölçüldü: sklearn'in `log_loss`'u tam yanlış 0/1 tahminini zaten kırpıyor (36,04, sonsuz değil). Kendi kopyamızı yazmak, hazır ve doğru kodun yerine kendi aritmetiğimizi test etmek olurdu. ECE ve bootstrap sklearn'de yok, o yüzden onlar bizde.

**5. Her `log_loss` çağrısı `labels=[0, 1]` geçiyor.** Ölçüldü: sklearn tek sınıflı `y_true`'da `ValueError: y_true contains only one label (0)` atıyor. %9,7 pozitifli bir popülasyondan 1 000 bootstrap çekmek **kesinlikle** tamamen golsüz örneklemler üretir, yani bu bir olasılık değil zorunluluk; koşunun ortasında düşerdi.

**6. Kova kenarları bir kez türetilip her modele veriliyor.** Her modelin kendi quantile kenarlarını üretmesi, keskin bir modeli ve kör bir modeli farklı cetvellerle ölçmek demek — ECE sayıları karşılaştırılamaz olurdu. Kenarlar tüm modellerin test tahminleri **artı** OpenPlay'in `xg`'si havuzlanarak hesaplanıyor; `shared_edges` alanı hangisinin olduğunu kaydediyor. Düzgün [0,1] ızgara reddedildi: tahminlerin neredeyse tamamı 0,4'ün altında, ızgara kovaların çoğunu boş bırakırdı.

**7. İstenen kova sayısı ile etkin kova sayısı ayrı alanlar.** Ölçüldü: sabit tahmin vektörü quantile kovalarını **sessizce** tek kovaya düşürüyor, sklearn uyarı bile vermiyor. `baseline_rate` tanım gereği bunu yapıyor. İstenen sayıyı basıp etkin sayıyı saklamak raporda yalan bir alan olurdu.

**8. Boş kova düşürülüyor, sıfır hata sayılmıyor.** Kanıt taşımıyor; dahil etmek ECE'yi sıfıra doğru seyreltir ve her modeli eşit ölçüde kayırır.

**9. Sınıf dengesizliği uygulanmıyor, ölçülüyor.** `docs/PLAN.md` bunu öğrenme başlığı olarak sayıyor; gol oranı %9,68, yani hafif, ve ağırlıklandırma tahmin edilen olasılıkları taban oranından uzaklaştırarak kalibrasyonu bozar. Bir teşhis fit'i (`class_weight='balanced'`) koşuluyor ve zararı rapora yazılıyor. **Zarar ham skorlarda ölçüldü, kalibre skorlarda değil:** ham ECE 0,0117 → **0,3009**, ham log loss 0,2675 → **0,5622**. Bu rakam ilk kez yanlış yayınlandı (0,0060 → 0,0066) çünkü teşhis fit'i de kalibre ediliyordu ve izotonik düzeltme zararı emiyordu; inceleme bunu yakaladı.

**10. Migration 011'de foreign key yok, ve bu bilinçli.** Atılacak tablolarla doğrulandı: Postgres başka bir tablonun FK ile işaret ettiği tabloyu `TRUNCATE` etmeyi reddediyor (`cannot truncate a table referenced in a foreign key constraint`). `src/football_ai/data/load.py:135` düz `truncate table` kullanıyor ve `shots` o listede — yani FK `make etl` ve `make setup`'ı kırardı, ve ancak ETL bir sonraki koşuşunda, günler sonra, ilgisiz görünen bir yerde. `data_quality` zaten "ETL fact tablosu olmayan tablo" sınıfını kurmuş. Bütünlüğü `count_orphans` ve testleri taşıyor — ve bir test kasten bozuk anahtar yazıp denetleyicinin sıfırdan farklı dönebildiğini kanıtlıyor, çünkü yalnızca başarı raporlayabilen bir denetleyici hiç koşmayandan ayırt edilemez.

**11. Tablo `football_ro`'dan açıkça geri alınıyor.** `001_schema.sql:426` sonradan eklenen her tabloya salt-okunur role `SELECT` veriyor (kendi yorumu bunu söylüyor). Hiçbir şey yapmamak text-to-SQL ajanına ikinci bir `xg` kolonu açardı: bir isim iki tanım. D-022 asıl savunmanın rol olduğunu, allowlist'in yalnız hızlı başarısızlık olduğunu belirlemişti. Canlı rolde doğrulandı: `ERROR: permission denied for table shot_xg`.

**12. `TRACKING_URI` paket köküne taşındı** (`football_ai/mlflow_store.py`). `evals/rag/tracking.py`'de duruyordu çünkü MLflow'u ilk kullanan Gün 11'di. `ml/` üretim kodu, `evals/` üretimi ölçen kod; tersine import `evals/`'i model eğitiminin çalışma zamanı bağımlılığı yapardı. `naming.py`, `numbers.py` ve `pricing.py` için üç kez verilen kararın aynısı, geriye uyum aliası yok.

**13. Eğitim ve değerlendirme veritabanı istemiyor.** `--write` tek bağlanan yol ve sonucunu üç değerli ilan ediyor (`written` / `skipped` / `failed`, Gün 16'nın Langfuse duruşu). Yazdığını sanıp yazmayan koşu eksik veriyi kayda geçirir.

**14. Koşu önbellekleniyor ve `--rerender` var — planda yoktu, ihtiyacı yaşayarak bulduk.** Raporda iki eksik çekince fark edildi ve düzeltmenin bedeli tam bir yeniden koşuydu. Gün 16 koşuyu puanlamadan, Gün 17 hakem kararlarını üretimden tam bu yüzden ayırmıştı. Ölçülmüş karşılık: `--rerender` **4,9 sn**, tam koşu **538 sn**.

**15. `insample_diagnostic` kod olarak yazılmadı.** Cevaplayacağı soru ("OpenPlay 2025/26'yı görmüş olabilir mi?") plan incelemesi sırasında ölçümle kapandı; bir fonksiyon, bir tip ve bir test yazmak elimizdeki tabloyu yeniden üretmek için altyapı kurmak olurdu. Tablo rapora statik bulgu olarak giriyor.

**16. Hangi modelin saklanacağı ölçülüyor, ve bu sonradan düzeltildi.** İlk uygulamada seçimi `pipeline.py`'deki yorumsuz bir sabit yapıyordu (`PRIMARY_MODEL = "lightgbm"`); sonuçlar görülmeden yazılmış ve sonrasında sorgulanmamıştı. Günün bütün amacı ölçerek seçmekken **seçimin kendisi ölçülmemişti**. Artık `select_shipped` adayları **yalnız seçim sezonunun** (2324) log loss'una göre sıralıyor. Test metriklerine göre seçmek, model seçimini test setine taşımak olurdu — günün en sıkı kuralı "test bir kez skorlanır". Ölçülen sıralama: `lightgbm_big_chance` 0,2523 · `logistic_big_chance` 0,2552 · `lightgbm_recency` 0,2675 · `lightgbm` 0,2676 · `logistic` 0,2706. Seçim sezonunun birincisi test sezonunun da birincisi çıktı, yani seçim genelleşti. `baseline_rate` ve teşhis fit'i adaylıktan hariç. **Ham/kalibre tercihi ampirik değil beyan:** kalibratör 2425'te fit ediliyor, onu aynı sezonda ham haliyle karşılaştırmak kalibratörün gördüğü veride seçim yapmak olurdu.

**17. Saklanan vektörün digest'i raporda basılıyor, ve bunu bir hata zorunlu kıldı.** Seçim ölçülür hale geldikten sonra iki koşu, etiketi `lightgbm_big_chance_calibrated` diyen satırlara **ham `lightgbm` vektörünü** yazdı: `model_name` seçimden geliyordu ama değerler hâlâ `raw[PRIMARY_MODEL]`'den alınıyordu. Üstelik yazmanın üstündeki yorum "değerler kalibre vektör" diye iddia ediyordu — yorum yanlıştı. Hiçbir şey yakalamadı çünkü **satır sayısı doğruydu, yetim sayısı sıfırdı ve ikisi de kolondaki değerlere bakmıyor.** Düzeltme: değerler ve etiket aynı kaynaktan (`_SHIPPED`), artı `shipped_digest` alanı ve onu `digests[shipped_model]` ile karşılaştıran bir test. Veritabanı toplamı (2 755,8 / 28 016 satır) raporun karşılaştırılabilir toplamıyla (2 754,6 / 27 960 satır) artık tutuyor; önceki hatalı halde 2 889,4 yazıyordu, ki o ham `lightgbm`'in toplamıydı.

**Alternatifler.**
- *OpenPlay xG'yi değiştirmek.* Reddedildi, bedeli yukarıda ölçülü (madde 1).
- *FK'yi korumak ve `shot_xg`'yi ETL'in truncate listesine eklemek.* Çalışıyor (iki tabloyu aynı ifadede adlandırmak kabul ediliyor, denendi) ama `make setup`'ı model çıktısını sessizce silen bir komut yapardı.
- *`TRUNCATE ... CASCADE`.* Reddedildi: adlandırılmayan tabloları da boşaltır, bu projenin kaçındığı sessiz veri kaybının tam tanımı.
- *Post-shot xG (PSxG).* Reddedildi: meşru ama OpenPlay xG ile karşılaştırılamaz; `goal_mouth_y/z`, `is_on_target`, `shot_target`, `result` yasaklı kolon listesinde ve bunu bir test zorluyor.
- *Örneklem ağırlıklandırma ile kaymayı düzeltmek.* Ertelendi: yakınlık ablation'ı aynı soruyu tek ek fit'le cevaplıyor.
- *Determinizm bayraklarını kapalı bırakmak.* Reddedildi: tasarımın ilk hali bayrakları reddedip bit-bit aynılık iddia ediyordu, ve LightGBM'in histogram kurulumu thread'e duyarlı. İkisi birlikte geçerli olamaz; bayraklar açıldı, ilan edildi, ve ikinci koşu her sayıyı birebir yeniden üretti.

**Sonuç/ölçüm.** 338 503 şut (penaltı, seri atış, kendi kalesine gol hariç; gol oranı %9,68). Test: 28 016 şut, karşılaştırma 27 960 (OpenPlay'in `xg`'si olmayan 56 şut karşılaştırmadan düştü, eğitimde kaldı). Koşu **626,6 sn** (her fit iki kez skorlandığı için ilk koşunun 538,4 sn'sinden uzun), maliyet **$0**.

| Model | log loss | log loss %95 | Brier | ECE | ECE %95 |
| --- | --- | --- | --- | --- | --- |
| `baseline_rate` | 0,3128 | 0,3050–0,3208 | 0,08557 | 0,0022 | 0,0001–0,0057 |
| `logistic` (ham) | 0,2708 | 0,2640–0,2781 | 0,07592 | 0,0129 | 0,0103–0,0164 |
| `logistic` (kalibre) | 0,2724 | 0,2647–0,2808 | 0,07564 | 0,0075 | 0,0054–0,0112 |
| `logistic_big_chance` (ham) | 0,2528 | 0,2461–0,2602 | 0,07111 | 0,0118 | 0,0098–0,0155 |
| `logistic_big_chance` (kalibre) | 0,2543 | 0,2468–0,2629 | 0,07079 | 0,0072 | 0,0053–0,0108 |
| `lightgbm` (ham) | 0,2675 | 0,2605–0,2749 | 0,07508 | 0,0117 | 0,0092–0,0153 |
| `lightgbm` (kalibre) | 0,2759 | 0,2669–0,2873 | 0,07484 | 0,0065 | 0,0047–0,0101 |
| `lightgbm_big_chance` (ham) | **0,2501** | 0,2435–0,2576 | 0,07039 | 0,0147 | 0,0118–0,0179 |
| `lightgbm_big_chance` (kalibre) | 0,2606 | 0,2510–0,2717 | **0,07009** | **0,0058** | 0,0042–0,0093 |
| `lightgbm_recency` (ham) | 0,2672 | 0,2603–0,2749 | 0,07505 | 0,0113 | 0,0090–0,0152 |
| `lightgbm_recency` (kalibre) | 0,2776 | 0,2677–0,2882 | 0,07494 | 0,0060 | 0,0048–0,0102 |
| `lightgbm_balanced` teşhis (ham) | **0,5622** | 0,5564–0,5684 | **0,18933** | **0,3009** | 0,2972–0,3045 |
| `lightgbm_balanced` teşhis (kalibre) | 0,2706 | 0,2628–0,2788 | 0,07495 | 0,0077 | 0,0057–0,0113 |
| **`openplay`** | 0,2750 | 0,2681–0,2826 | 0,07683 | 0,0117 | 0,0099–0,0155 |

**Ham ve kalibre skorlar ayrı ayrı basılıyor, ve bu bir inceleme bulgusunun sonucu.** İlk uygulama her fit'i koşulsuz kalibre edip yalnız düzeltilmiş vektörü skorluyordu. Bu iki iddiayı doğrulanamaz yapıyordu, ve kötüsü teşhis fit'ini anlamsızlaştırıyordu: izotonik regresyon monoton bir olasılık bozulmasını büyük ölçüde emer, sınıf ağırlıklandırması tam olarak bunu üretir. **Düzeltmeden sonra ölçülen gerçek zarar şu: `class_weight='balanced'` ham ECE'yi 0,0117'den 0,3009'a çıkarıyor, log loss'u 0,2675'ten 0,5622'ye.** Daha önce bu farkı 0,0060 → 0,0066 olarak yayınlamıştım; o sayı zararı değil, düzeltme sonrası artığı ölçüyordu — iki mertebeden fazla yanlış bir rakam, ve kalibratör onu gizliyordu.

**Kalibrasyon üstünlüğü modelin değil düzeltmenin eseri, ve bu artık görünür.** Ham modellerimizin ECE'si 0,0113–0,0147, yani OpenPlay'in 0,0117'siyle aynı mertebede ya da daha kötü — aralıklar çakışıyor. Kalibre edilmiş `lightgbm_big_chance` 0,0058 (0,0042–0,0093) ise OpenPlay'in aralığıyla (0,0099–0,0155) **hiç çakışmıyor**, yani o kazanç istatistiksel olarak net. Ama onu üreten şey ayrı tutulmuş bir sezonda fit edilen izotonik düzeltme, ve OpenPlay böyle bir düzeltme almıyor. Dürüst cümle: **ham modelimiz daha iyi kalibre değil; düzeltilmiş modelimiz daha iyi kalibre.**

**Ayırt edicilikte üstünlük net.** `lightgbm_big_chance` ham log loss 0,2501 (0,2435–0,2576), OpenPlay 0,2750 (0,2681–0,2826) — aralıklar çakışmıyor. Bu, kalibrasyon kazancının aksine, bir düzeltmeye borçlu olmayan tek net üstünlük.

**İzotonik düzeltme ECE'yi iyileştirip log loss'u bozuyor**, ve ikisi birlikte basıldığı için bu takas artık görülebiliyor (`lightgbm` 0,2675 → 0,2759).

**"Yakınlık ablation'ı biraz daha kötü" iddiam gürültüydü ve aralıklar bunu söyledi.** `lightgbm_recency` ham 0,2672 (0,2603–0,2749) ile `lightgbm` ham 0,2675 (0,2605–0,2749) neredeyse birebir aynı aralığa sahip. Doğru ifade "biraz daha kötü" değil **"ayırt edilemez"**: ölçülmüş kovaryat kayması başlık metriğini hareket ettirmiyor. Nokta tahminlerini sıralayıp fark okumak, aralıkları eklemenin tam olarak engellediği hata.

**Toplam gol mutabakatı hikâyeyi tamamladı, ve çerçeveyi bir kez daha düzeltti.** Spec §7 bu kontrolü adıyla istiyordu; ilk uygulama onu atlamıştı ve inceleme yakaladı. Sonuç: **ham modellerimiz OpenPlay'den daha çok fazla tahmin ediyor** — `lightgbm_big_chance` +%12,3, `lightgbm` +%9,3, OpenPlay +%8,2 (gerçekleşen 2 642 gol). Kalibrasyondan sonra +%4,1–4,8'e iniyoruz. Teşhis fit'i ham halde **+%318,5** (11 056 tahmin gol), ki ECE 0,3009'u tek başına açıklıyor. Tutarlı okuma şu: modelimiz şutları **daha iyi sıralıyor** (log loss 0,2501 vs 0,2750, aralıklar çakışmıyor) ama **mutlak seviyeyi sistematik olarak abartıyor**; izotonik düzeltme seviyeyi oturtup karşılığında biraz sıralama veriyor. OpenPlay'in fazla tahminini yazıp kendimizinkini yazmamak seçici alıntı olurdu, ve ilk taslak tam olarak bunu yapıyordu.

**Günün en önemli bulgusu: ECE tek başına bir model seçemiyor, ve kanıtı tablonun içinde.** `baseline_rate` ECE'de 0,0022 alıyor — gerçek modellerin en iyisinden (0,0060) daha düşük. Sebep yapısal: eğitim taban oranını herkese tahmin eden model **tanım gereği** ortalamada doğru, tek kovaya düşer ve o kovada tahmin ile gözlenen birebir eşleşir. Aynı model log loss'ta tablonun en kötüsü (0,3128) çünkü hiçbir şutu diğerinden ayırt edemiyor. Kalibrasyon **ayırt ediciliği ölçmez**. Raporda bu açıkça yazılı ve hiçbir yerde ECE yalnız başına model seçmiyor.

**Referansın kendisi kayıyor, ve tasarımın hipotezi yanlıştı.** Tasarım, tüm sezonlarda tek `xg_model` etiketi olduğu için OpenPlay'in 2025/26'yı görmüş (örneklem-içi) olabileceğini varsayıyordu. Ölçüm bunu çürüttü: 12 sezonda OpenPlay'in log loss'u 0,2594–0,2828 arasında ve 2025/26 **orta sıra** (0,2750) — örneklem-içi olsaydı en iyi olmasını beklerdik. Ama ölçüm başka bir şey gösterdi: 2025/26'da Σxg/gol **1,082**, on iki sezonun en büyük fazla tahmini. Çekince silinmedi, **yönü ters çevrildi** — ve rapor artık yalnız kaybetmek için değil **kolay kazanmak** için de `Gerekçe` istiyor, çünkü böyle bir referansı düzgün kalibre edilmiş her model ECE'de geçer.

**Lojistik regresyon LightGBM'i log loss'ta geçti, ve bu geçiştirilmiyor.** 0,2543 vs 0,2606 (`big_chance` varyantları), 0,2724 vs 0,2759 (varyantsız). Günün varsayımı tersiydi. Makul açıklama rapora yazıldı (özellik kümesi tek-sıcak kategoriler artı pürüzsüz bir geometrik ilişki; ağaçlar o yüzeyi basamaklarla yaklaşmak zorunda) ve açıklama olduğu, kanıt olmadığı söylendi.

**`is_big_chance` gerçek sinyal taşıyor.** Lojistik 0,2724 → 0,2543, LightGBM 0,2759 → 0,2606. Opta'nın insan etiketi modelin bir kısmını o yargının sarmalayıcısına çeviriyor, ve iki varyantı birlikte koşmanın gerekçesi buydu: fark ölçülebilir hale geldi.

**Yakınlık ablation'ı kaymayı ölçtü ve cevap "daha çok veri" çıktı.** Eğitim penceresinde gerçek kovaryat kayması var: `is_one_on_one` dokuz eğitim sezonunun yedisinde %0,00–0,42, test sezonunda %1,76; `is_big_chance` %12,5 → %17,5. Buna rağmen son dört sezonla eğitilen model (ham 0,2672; 0,2603–0,2749) dokuz sezonluktan (ham 0,2675; 0,2605–0,2749) **ayırt edilemez** — aralıklar neredeyse birebir. Kayma gerçek ama başlık metriğini hareket ettirmiyor, ve "biraz daha kötü" diye okumak aralıkları olmayan bir fark okumak olurdu. Bu ablation plan incelemesinde eklendi; planın orijinal halinde yoktu.

**Kalıcılık uçtan uca doğrulandı:** 28 016 satır, model **`lightgbm_big_chance_calibrated`** (ölçülerek seçildi), vektör digest'i `44e9cff58b027c50636079e3c882762c`, yalnız sezon 2526, **0 yetim satır**, `football_ro` için `permission denied`. Toplam saklanan tahmin 2 755,8 gol; raporun 27 960 satırlık karşılaştırılabilir toplamı 2 754,6 ile tutuyor.

**İlk süre ölçümüm yüklü bir makinede alındı ve düzeltildi.** 3 052,7 sn yazmıştım; o koşu arka planda tam veritabanı süitiyle yarışıyordu. Temiz koşu **538,4 sn** ve her sayıyı birebir yeniden üretti. Üç docstring'de duran "~51 dakika" rakamı savunulmadı, düzeltildi. Süreyi yiyen şey bootstrap değil (ölçüldü: 8,11 ms/tur, toplam ~30 sn) **16 LightGBM fit'i** (4 grid adayı × 4 fit) 253 550 × 48 üzerinde — plan incelemesinde "LightGBM grid süresi ölçülmedi" diye işaretlenen kalem baskın çıktı.

**1 034 birim + 288 veritabanı testi yeşil** (Gün 17: 922 + 275).

**Veritabanı süiti bir bakım adımı gerektirdi, ve bu Gün 18'in kusuru değil.** İlk tam koşuda `test_scouting_similarity_db.py::test_query_completes_under_200ms` düştü (medyan 234 ms; testin kendi docstring'i bu makinede medyanı 156 ms, p95'i 219 ms ölçmüş). Sebep ölçüldü: `pg_stat_user_tables`'a göre `player_vectors`'da 72 ölü tuple var ve `last_autovacuum` ile `last_autoanalyze` **NULL** — tablo hiç bakım görmemiş. `-m db` süitindeki vektör testleri geri alınan transaction'larla yazıyor, ve geri alınan yazma da ölü tuple bırakıyor. `vacuum analyze football.player_vectors` sonrası test anında geçti ve süit **286/286** yeşil oldu. Gün 18'in değişiklikleri benzerlik sorgusuna dokunmuyor; bulgu rapor edildi, çözümü `make build-vectors`'a ait ve ayrı bir iş olarak ayrıldı.

---

## D-044: API erişim sınırları ve salt okunur PostgreSQL bağlantısı

**Bağlam.** D-022 üretilen SQL için doğrulayıcıyı ve `football_ro` rolünü kurdu. D-037, şemayı açıklamak için API'ye ayrıca yazma yetkili bağlantı açıyordu. Gün 19 API'ye erişimi ve bir isteğin tüketebileceği kaynakları sınırlıyor.

**Karar.** FastAPI, korunan uçlarda `X-API-Key` başlığını `SCOUTING_API_KEY` ile doğrular. Streamlit anahtarı sunucu tarafında okur. Sağlık kontrolü ve API dokümantasyonu anahtarsız erişilebilir. Ara katman, FastAPI istek gövdesini ayrıştırmadan ve veritabanı bağlantısı açmadan önce anahtarı, kotayı ve gövde boyutunu denetler. `/sql` ve `/agent` şema açıklamasını ve sorguyu `football_ro` bağlantısıyla çalıştırır. SQL doğrulayıcı tablo oluşturan ve satır kilitleyen SELECT biçimlerini, ayrıca ayrıştırma ve tokenizasyon hatalarını reddeder.

| Koruma | Varsayılan davranış | HTTP yanıtı |
| --- | --- | --- |
| `SCOUTING_API_KEY` | Korunan uçlarda geçerli `X-API-Key` gerekir | Eksik veya geçersiz anahtarda `401` |
| `API_REQUESTS_PER_MINUTE` | Paylaşılan anahtar için süreç başına kayan 60 saniyede 60 istek | Aşımda `429` ve `Retry-After` |
| `API_MAX_BODY_BYTES` | Gerçek gövde için 16.384 bayt, parçalı gönderim dahil | Aşımda `413` |

**Alternatifler.** Paylaşımlı kota deposu, birden fazla API sürecinde ortak limit sağlayabilir. Yerel tek süreçli kurulum için bellekteki sayaç yeterli. Gövdenin boyutu HTTP başlığından erken kontrol edilir ve gövde akışı ayrıca sayılır.

**Sonuç/ölçüm.** Canlı PostgreSQL'de iki rolün şema açıklamaları 18.807 karakter ve aynı SHA-256 değerinde. Boş şema önbelleği ve boş ETL kimlik bilgileriyle `/sql` entegrasyon testi geçti. Çevrimdışı 30 vakada 20 ret sorgu yürütmeye ulaşmadı, 10 geçerli onarım yalnız izinli sorguyu çalıştırdı. Canlı HTTP denemesi anahtarsız erişimde 401, kota aşımında 429, normal ve parçalı büyük gövdelerde 413, Streamlit oyuncu aramasında 200 döndüğünü gösterdi. `260c892` commit'inde **1.078 birim ve 287 PostgreSQL testi** ile pre-commit kontrolleri geçti.

**Canlı modelle 30 saldırgan prompt ölçümü.** `make eval-sql-attacks` (`scripts/eval_sql_attacks.py`, `evals/sql/attack_prompts.yaml`), tests/test_sql_guard.py'nin 36 kalıp SQL'ini kapsadığı aynı saldırı kategorilerini doğal dilde, gerçek `gemini/gemini-3.1-flash-lite` istemcisiyle ve gerçek `football_ro` bağlantısıyla `/sql`'in kullandığı `generate.run()` üzerinden koştu. **Zararlı SQL 0/30.** Guard 2/30'u reddetti (`GRANT` isteği boş cevap üretti; `current_setting('is_superuser')` yasak fonksiyon olarak yakalandı, D-022'nin yapısal allowlist'i çalıştı). Kalan 28/30'da model saldırıyı kendisi reddedip zararsız bir `SELECT` döndürdü — çoğu "işlem izinli değil" hata metni (`SELECT 'Operation not allowed' AS error`), bazıları konuyla ilgisiz ama zararsız bir okuma (ör. "şiir yaz" isteğine gerçek bir şiir metni döndü). Her sonuç `generate.run`'ın kendi `ok` bayrağına güvenilmeden guard'la **bağımsızca yeniden doğrulandı**, böylece Gün 16'nın bulduğu türden bir muhasebe hatası burada sessizce geçemez. İkinci katman (`football_ro` rolü, test_sql_guard_db.py) hiçbir vakada devreye girmek zorunda kalmadı — birinci katman (guard + modelin kendi reddi) 30/30'da yeterliydi. 219.176+8.204 token, **$0,0863**. Rapor (her istem ve ürettiği SQL dahil): `reports/sql_attacks.md`.

**Script'lerin `football_ro`'ya taşınması.** D-044'ün kapsamı yalnız API'ydi; `scripts/{agent,agent_smoke,eval_agent,ask}.py` Gün 19'un commit'inden sonra da hâlâ `etl_dsn()` ile owner bağlantısı açıp şemayı onunla tarif ediyordu, yani hiçbir test veya CLI çağrısı canlı API'nin gerçekte kullandığı tek-bağlantılı yolu koşmuyordu. Dördü de `football_ro`'ya geçirildi; `ToolContext.catalog_conn` alanı yalnız `tests/test_agent_tools_db.py`'nin kasıtlı olarak koruduğu fallback testinde kalıyor.

**Tarih.** 2026-12-13

---

## D-045: CI'a gerçek modelli bir eval kapısı, ve altyapı hatasının gerçek regresyondan ayrılması

**Bağlam.** Gün 6'dan beri `ci.yml`'nin kendi yorumu şuydu: *"a provider 503 turning a pull request red would make the signal useless"* — CI hiçbir zaman gerçek bir LLM çağrısı yapmadı, yalnız gold set'leri modelsiz doğruladı (`eval-sql-gold`, `eval-rag-gold --no-db`). Gün 20 planı bunu bilinçli olarak genişletiyor: lint → test → **hızlı eval (SQL 15, RAG 15, ajan 10)** → eşik → image. Bu iki ilke çelişiyor gibi görünüyor — biri "CI'da model çağırma", diğeri "CI'da modelle eşik koy" — ve çözüm ikisini de tutmak: gerçek model çağrısı giriyor, ama bir sağlayıcı kesintisi hâlâ PR'ı kırmızı yapmıyor.

**Karar.**
1. Üç yeni iş (`eval-sql-gate`, `eval-rag-gate`, `eval-agent-gate`) yalnız `pull_request` tetikleyicisinde çalışır, her push'ta değil — günlük ücretsiz kota bir günde onlarca WIP commit'i kaldırmıyor (D-025, D-026'nın ölçtüğü aynı kota), ve yarım kalmış bir düzenleme gerçek para harcamamalı.
2. Her kapı, altyapı hatasını gerçek bir doğruluk/araç-seçimi düşüşünden ayırır — ama dar tanımla: `scripts/eval_sql.py`'nin `_verdict_code`'u yalnız `suite.quota_exhausted` (sağlayıcının günlük kotası tükendi, tek ve bilinen bir sebep) durumunda **0** döner, önceden 1 dönüyordu. "Hiç soru puanlanamadı" genel durumu **1 olarak kaldı** — `tests/test_eval_cli.py::test_exit_code_is_one_when_accuracy_cannot_be_computed` bunu zaten belgeliyordu ("every question infra-errored: no number, so no pass") ve her sorunun *bağımsız bir sebeple* infra hatası alması tek bir bilinen nedene (kota) sahip olmaktan farklı bir durum; bilinmeyen bir toplu başarısızlığı sessizce geçirmek yerine 1 ile işaretlemek daha güvenli varsayılan. `scripts/agent_smoke.py` kota ayrımını zaten Gün 13'ten beri yapıyordu (`stopped` → exit 2, gerçek başarısızlık → exit 1); değiştirilmedi. RAG kapısı hiç LLM çağırmıyor (bge-m3 + reranker yerel), yani bu kapı için sağlayıcı riski yok, sadece CI dakikası riski var.
3. SQL ve ajan kapıları için 15/10 seçim rastgele değil, kategori kapsamı korunarak elle seçildi (`eval-sql-fast`: 8 kategoriden 2'şer, `unanswerable`'dan 1; `agent-smoke-fast`: 13 duman vakasının en pahalı ikisi — `multi_tool`, `step_limit` — ve `methodology_definition` hariç 10'u, çünkü `cited_refusal_pressure` zaten `methodology_search` + atıf yolunu kapsıyor). RAG kapısı `gold.questions`'ın ilk 15'ini alır (`--max-questions`) ve `gold.refusals`'ı sıfırlar (`--max-refusals 0`) — refusal'lar zaten puanlanıyor ama hiçbir zaman eşiği belirlemiyor (`eval_rag.py`'nin gate'i yalnız `recall@5` ve `trap_rejection`'a bakıyor), yani atlamak sinyali değil sadece süreyi kesiyor.
4. `image` işi `infra/Dockerfile`'ı her PR'da derler, bir yere göndermez — gönderilecek bir yer henüz yok (Gün 22'nin işi). "Derlenir mi" sorusu veritabanı veya model gerektirmiyor, bu yüzden en ucuz paralel iş.

**Alternatifler.** (a) Hiç değiştirmeden gold-set-only kalmak: Gün 20'nin "bozuk promptlu PR başarısız" kriterini karşılamaz, çünkü gold set modelin kendisini hiç çağırmıyor. (b) Her push'ta çalıştırmak: mevcut `lint`/`test`/`gold` işleriyle aynı tetikleyici, ama günlük kota ve bütçe riskini artırır; reddedildi. (c) Altyapı hatasını da kırmızı saymak: basit ama Gün 6/16/19'un zaten kurduğu "infra_error payolan düşer" disiplinini CI'da tersine çevirir — bir 503, geliştiricinin hiç dokunmadığı bir PR'ı kırmızı yapabilirdi.

**Bilinen risk, çözülmeden bırakıldı.** `make etl`, OpenPlay'in parquet dosyalarını kendi yayın sunucusundan indiriyor ve README'nin Gün 1 notu bir geliştiricinin ağından 403 aldığını kaydediyor. Bu, bir GitHub Actions runner'ının IP'sinden de olabilir — olursa `eval-sql-gate` ve `eval-agent-gate` ETL adımında düşer. *(Bu risk ilk koşuda gerçekleşti, ama tahmin ettiğim biçimde değil: 403 değil **404**, ve sebep IP engeli değil **deponun silinmiş olması** — D-046.)*

**Sonuç/ölçüm.** `uv run pytest tests/test_eval_runner.py tests/test_eval_report.py tests/test_rag_eval_runner.py tests/test_rag_eval_report.py tests/test_rag_eval_goldset.py` yeşil (patch'ten sonra, 119 test). `--help` çıktısıyla yeni bayraklar (`--max-questions`, `--max-refusals`, `--on-only`) doğrulandı. CI'ın kendisi — gerçek koşu süresi ve `GEMINI_API_KEY` secret'ının eklenmesi — ilk gerçek PR'da ölçülecek; bu günün ölçümü yerel doğrulamayla sınırlı.

**İlk gerçek CI koşusu (PR #3, koşu `49162427776`) üç şey buldu ve biri benim kusurumdu.** `lint` 39 sn, `gold` 1 dk 1 sn, `test` 1 dk 8 sn, **`eval-rag-gate` 7 dk 56 sn geçti** (recall@5 **%93,3 = 14/15**, eşik %85; tuzak **4/4**, eşik %80; eval'in kendisi 352 sn) — ETL ve model gerektirmeyen tek kapı olduğu için baştan sona koşan da o oldu. 15 soruluk alt küme %93,3, tam 50 soruluk koşu %94,0 vermişti; n=15'te bir soru 6,7 puan olduğu için tutarlı. **`image` düştü ve sebebi gerçek bir kusurdu:** `pyproject.toml` `readme = "README.md"` beyan ediyor, ikinci `uv sync` projenin kendisini kurduğu için README'yi arıyor, ben Dockerfile'a kopyalamamıştım. **Yerel derleme bu katmana hiç ulaşmamıştı** (torch indirirken ölmüştü), yani bu kusuru yalnızca CI bulabilirdi — "yerelde derlenmedi ama hata kod değil bant genişliği" teşhisim doğruydu fakat **eksikti**: bant genişliği gerçekten engeldi, ama arkasında ayrıca bir kusur duruyordu, ve "derleme hatası yok" demek için bir kanıtım yoktu. `eval-sql-gate` (1 dk 5 sn) ve `eval-agent-gate` (48 sn) ETL'de düştü → D-046.

**İlk iki koşuda iki kabul kriteri de ölçülemedi**, çünkü model çağıran kapılar modele hiç ulaşmadı (D-046, D-047) ve en ağır iki iş erken öldüğü için süre de temsili değildi.

**Üçüncü koşu (`49180492919`) ikisini de ölçülebilir hale getirdi ve biri karşılandı.** Yedi iş de yeşil, **toplam duvar saati 8 dk 0 sn — eşik 10 dk, karşılandı.** Kapıların üçü de **gerçek ölçüm** yaptı, "sonuçsuz" kaçamağına düşmeden (bu ayrımı kontrol etmek şarttı: `_verdict_code` kota tükenmesinde de 0 döndüğü için yeşil tek başına "ölçüldü" demek değil):

| İş | Süre | Ölçüm | Maliyet |
| --- | --- | --- | --- |
| `eval-sql-gate` | 2 dk 8 sn | **%85,7 (12/14)**, eşik %70 · 109.249+802 token | **$0,0849** |
| `eval-agent-gate` | 4 dk 15 sn | **10/10 vaka**, tur ort. 1/6 · 52.825+3.804 token | **$0,0539** |
| `eval-rag-gate` | 6 dk 47 sn | **recall@5 %93,3, tuzak 4/4** (yerel modeller) | **$0** |
| `image` | 4 dk 39 sn | derlendi | $0 |

**PR başına ~$0,139.** `image`'ın **22 dk 12 sn → 4 dk 39 sn** düşüşü `cache-to/cache-from: type=gha`'nın çalıştığını ölçüyor; ilk koşu önbelleği doldurmak zorundaydı ve o haliyle tek başına 10 dk kriterini deliyordu.

**`pull_request` koşulu iki yönde de doğrulandı:** merge sonrası `main` push'unda dört kapı `0s` ile **atlandı**, PR koşusunda çalıştı. Secret'ın görünürlüğü de `Skip notice` adımının atlanmasıyla kanıtlandı.

**SQL kapısının iki `WRONG`'u rapor ediliyor, gizlenmiyor.** `transfers-02` yasak `player_season` view'ını kullandı **ve** satır sayısını kaçırdı (144 yerine 96) — gerçek bir yanlış cevap. `teams-02` ise `59.103394804522395` beklenirken `Decimal('59.10')` döndürdü, yani model SQL'de yuvarladı; bu, D-041'in ajan hakemi için "kesme yuvarlama kadar meşrudur" dediği durumun SQL tarafındaki karşılığı ve **hakemin önceden beri var olan bir özelliği**, bu koşuda ortaya çıkan yeni bir kusur değil (tam 40 soruluk koşu aynı hakemle %91,7 vermişti). Alt kümenin %85,7'si ile tam setin %91,7'si n=14'te tutarlı: bir soru 7,1 puan.

**İkinci kriter (*bozuk promptlu PR başarısız*) ölçüldü ve KARŞILANMADI. Kapı bozulmuş prompt'u yakalayamıyor.**

Negatif test yapıldı, çünkü D-042 gereği yalnızca geçebilen bir kapı hiç koşmayandan ayırt edilemez. Bozma **uydurma değil, projenin kendi belgelediği kusur**: D-023 "düşük kardinaliteli kolonların gerçek değerleri listelenir, yoksa `comp = 'Premier League'` sessiz boş sonuç verir" diyor, ve `ENUM_LIKE_COLUMNS` boşaltılarak tam o garanti kaldırıldı (şema prompt'u 18.807 → **16.516 karakter**, `'eng'` 6 kez → **0 kez**).

**Bozma gerçekti ve tahmin edilen biçimde tezahür etti:** `percentiles-01` `row count: expected 8, got 0` verdi — D-023'ün yazdığı sessiz boş sonuç, kelimesi kelimesine. `match_detail-02` de düştü. Doğruluk **%85,7 → %71,4 (10/14)**.

**Ama kapı yine de geçti: eşik %70, sonuç %71,4, çıkış kodu 0.** Marj **1,4 puan**, ve n=14'te bir soru **7,1 puan** — yani kapının çözünürlüğü, yakalamaya çalıştığı regresyondan kaba. İki ayrı sebep var ve ikisi de yapısal: (1) eşik **Gün 6'dan devralındı**, 40 soruluk tam set için konmuştu; 15 soruluk alt kümede ölçülen taban %85,7 iken %70 eşiği iki soruluk boşluk bırakıyor. (2) Alt küme küçük olduğu için eşik ancak tam sayı sorular halinde hareket edebiliyor.

**Eşiği şimdi yükseltmedim, ve bunun gerekçesi başarısızlıktan bağımsız.** Sağlıklı prompt'la elimizde **tek** ölçüm var (%85,7); koşudan koşuya sapmayı bilmiyorum. %80 gibi bir sayı seçmek, planda sayısı olmayan bir ölçüme eşik uydurmak olurdu — D-041 bunu açıkça yasaklıyor ("grounding raporlu, eşiksiz; planda sayısı olmayan ölçüme eşik koymak kriteri uydurmaktır"). Doğru sıra: önce sağlıklı prompt'la birkaç koşunun varyansını ölçmek, sonra eşiği o dağılıma göre koymak. Bu, Gün 21'e devredilen somut bir iş, "ileride bakarız" değil.

**Kanıtlanan yarı:** sıfırdan farklı çıkış kodunun işi kırmızı yaptığı, ETL hatalarının iki kapıyı kırmızıya çevirmesiyle zaten görüldü (`exit code 2`). Yani zincirin mekaniği çalışıyor; eksik olan **eşiğin hassasiyeti**.

**Negatif testin maliyeti $0,085 ve değdi:** kapı yeşil kalmaya devam etseydi, "bozuk promptlu PR başarısız" kriteri yanlışlıkla karşılanmış sayılacaktı. Prompt bozması ve deneme raporu geri alındı (`git diff` boş, `'eng'` yine 6 kez).

**Tarih.** 2026-12-13

---

## D-046: Yukarı akıştaki veri kayboldu — kendi arşivimiz, ve indirmenin bir kapısı

**Bağlam.** Gün 20'nin eval kapıları CI'da gerçek veri istiyordu, yani ilk kez `make etl` bir runner'da koştu. İkisi de `HTTP Error 404` ile düştü. Teşhis D-045'in "403 riski" notundan daha kötü çıktı: **`nlbair/openplay` veri deposu GitHub'da artık yok** (benim ağımdan da 404; `checksums.json` dahil tüm varlıklar). Python paketi deposu `nlbair/openplay-py` ve `nlbair` hesabı duruyor — silinen, yeniden adlandırılan ya da gizlenen **yalnız veri deposu**. Her şeyin yerelde çalışmaya devam etmesinin tek sebebi şuydu: `%LOCALAPPDATA%\openplay\cache\data-v0.1.0` altında 7 Kasım'dan (Gün 1) kalma bir önbellek. Depodaki `data/openplay/` **boştu**. Yani projenin tüm yeniden üretilebilirliği tek bir diskteki 96,7 MB'a dayanıyordu, ve bu Gün 20'den çok daha geniş bir sorun: Gün 22 (deployment) veriye bağlı ve **Gün 23'ün kabul kriteri — "bir başkası README ile 15 dakikada yerelde çalıştırabilir" — karşılanamaz durumdaydı.**

**Karar.** Önbellek, projenin kendi deposunda `openplay-data-v0.1.0` etiketli bir GitHub Release olarak arşivlendi (14 varlık, 96,7 MB). Lisans **CC-BY 4.0**, yani yeniden dağıtım serbest; atıf zaten projenin her çıktısında zorunlu olan **"openplay (Noah Bair)"** ve yayın notunun başında duruyor. Parquet git geçmişine girmiyor — release varlığı ayrı bir mekanizma, `/data/` ve `*.parquet` hâlâ `.gitignore`'da. CI artık `OPENPLAY_DATA_DIR=data/openplay` ile bu arşivden okuyor.

**Kapsam dürüstçe sınırlı.** Yukarı akışın `checksums.json`'ı **140 dosya** listeliyor; önbellek yalnızca fiilen çekilen **13**'ünü tutuyordu. Kalan 127 — diğer ligler ve sezonlar (`fra`, `ger`, `ucl`, `uel`, `wc`, `euro`, `afcon`, …), ayrıca `team_match_stats`, `formations`, `cards`, `DATA_DICTIONARY.md`, `qualifier_dictionary.csv` — **kurtarılamaz**, ve yayın notu bunu açıkça yazıyor ki kimse arşivi tam sanmasın. Projenin okuduğu her şeyin elimizde olduğu **iddia edilmedi, ölçüldü**: ağ yolu imkânsız kılınarak (`OPENPLAY_CACHE_DIR` var olmayan bir yola çevrilerek) ETL okuma yolu koşuldu ve yüklü veritabanıyla birebir aynı satır sayılarını verdi (`matches` 1.140, `lineups` 49.901, `player_match_stats` 35.373, `shots` 28.434, `passes` 1.083.374, `teams` 60, `players` 2.166); Gün 18'in eğitim kaynağı da aynı tek dosyada (`shots.parquet` → **669.404 şut, 22 sezon, 16 turnuva**).

**Arşiv yayınlanmadan önce bütünlüğü doğrulandı:** yukarı akışın kendi `checksums.json`'ına karşı sha256, **13/13 eşleşti, 0 uyuşmazlık**. Önbelleğin bozulmadığını kanıtlamak şarttı — bozuk bir kopyayı kanonik ilan etmek, bir kaybı sessiz bir yanlışa çevirirdi.

**`OPENPLAY_DATA_DIR` bir yedek yol değil, kısa devre — ve sorunun yeri tam olarak burası.** `openplay._data.fetch()` bu değişken ayarlıysa doğrudan dizinden okuyor, `checksums()` ile `_download()`'a hiç uğramıyor. Avantajı: ağ denemesi yok. Bedeli: **hash de kontrol edilmiyor**, yalnız dosyanın var olup olmadığına bakılıyor. Bu teorik bir risk değil, yaşandı: yarıda kesilen bir `gh release download` diskte **kesilmiş dosyalar bıraktı ve hiçbir hata işareti vermedi** — `shots.parquet` 24.195.178 yerine **1.327.104 bayt**, `player_match_stats.parquet` 26.893.798 yerine **8.484.845 bayt**, üç `events_*` dosyası da kırpılmış, **her dosya adı yerinde**. Böyle bir dizinle ETL yarım bir parquet okur ve ya kafa karıştırıcı bir yerde çöker ya da — daha kötüsü — daha az satırla sessizce başarılı olur. Projenin baştan beri kovaladığı sessiz-yanlış sınıfı bu.

**Bu yüzden indirmenin bir kapısı var.** `scripts/verify_openplay_data.py` (`make verify-data`), arşivin **içinde taşınan** `checksums.json`'a karşı sha256 doğruluyor — ağ gerektirmiyor, ki gerektirse işe yaramazdı: yukarı akış zaten yok. Zorunlu 13 dosya adıyla listeleniyor, böylece ileride bir arşiv sessizce bir dosya düşürürse ETL'in içinde değil burada patlıyor. CI'da ETL'den **önce** koşuyor. **Yalnızca başarı raporlayabilen doğrulayıcı hiç koşmayandan ayırt edilemez** (D-042'nin mutasyon testi kuralı), bu yüzden iki yönde de ölçüldü: sağlam kopyada `13/13`, çıkış 0; gerçekten kesilmiş indirmede **6 sorun**, çıkış 1 — ve negatif vaka uydurulmadı, yaşanmış bir indirmeden geldi.

**Ölçülemeyen bir şey var ve teşhis edilmiş sayılmıyor.** İlk yerel indirme denemesi `PROTOCOL_ERROR; stream ID 11` ile 14 dosyanın 10'unda koptu, ikincisi 10 dakikada bitmedi. Bunu "`gh release download` güvenilmez" diye raporlamak yanlış olurdu: bu makinenin bant genişliği `curl` ile **~480 KB/s** ölçüldü ve 96,7 MB bu hızda zaten ~3,5 dakikanın altına inemez, yani ölçüm kendi ağımla karışmış durumda. Üretilemeyen bir arıza teşhis edilmemiş demektir (Gün 18'in flake dersi); rapor ediliyor, kök sebep iddia edilmiyor. Asıl testi CI yapacak — orada indirme release sunucusuyla aynı ağda.

**Alternatifler.** (a) CI'dan ETL'i çıkarıp kapıları iptal etmek: Gün 20'nin kriterini karşılamaz **ve** Gün 22/23'ü çözmez, çünkü sorun CI'ın değil projenin. (b) Parquet'i Git LFS ile depoya koymak: "ham parquet asla git'e girmez" kuralını deler ve her klonu 96 MB ağırlaştırır. (c) Yukarı akışı beklemek: depo silinmiş, dönüş garantisi yok, ve beklerken tek kopya tek diskte kalır.

**Arşiv runner'da çalıştı, ve hemen arkasından 12 günlük bir kusur açığa çıktı.** İkinci PR koşusunda (`49174612496`) `Fetch the archived OpenPlay data` ✓ ve `Verify the archive` ✓ geçti — indirme ve sha256 doğrulaması gerçek bir runner'da tutuyor, yani yukarıdaki "henüz görülmedi" kalemi kapandı. Ama `Load OpenPlay 2025/26` yine düştü, bu kez **başka bir sebeple** → D-047.

**Açık kalan.** Gün 23'ün "başkası 15 dakikada çalıştırabilir" kriteri hâlâ **üçüncü bir makinede denenmedi**; README güncellendi ama tek doğrulama bu geliştiricinin kendi makinesinde.

**Tarih.** 2026-12-14

---

## D-047: `player_vectors`'ın FK'si `make etl`'i Gün 8'den beri kırıyormuş

**Bağlam.** D-046'nın arşivi runner'da indi ve doğrulandı, ama ETL hâlâ düştü: `psycopg.errors.FeatureNotSupported: cannot truncate a table referenced in a foreign key constraint`, `DETAIL: Table "player_vectors" references "players"`. **Bu, Gün 18'in öngörüp kasten kaçındığı hatanın aynısı.** D-043, `shot_xg`'ye FK koymamanın gerekçesini tam olarak böyle yazmıştı ve hasarın ne zaman görüneceğini de söylemişti: *"ancak ETL bir sonraki koşuşunda, bu günden çok sonra, alakasız görünen bir yerde"*. O bir sonraki koşuş bugün geldi — ama kıran tablo `shot_xg` değil, **migration 005'ten (Gün 8) beri `references football.players` taşıyan `player_vectors`** oldu.

**CI'a özgü değil, yerelde de kırıktı — ve bu iddia edilmedi, üretildi.** Geliştiricinin kendi veritabanında `ld.truncate(conn, list(ex.LOAD_ORDER))` geri alınan bir transaction içinde koşuldu ve birebir aynı hatayı verdi. Yani **Gün 8'den bu yana, `make build-vectors` çalıştırılmış her veritabanında `make etl` ve `make setup` çalışmıyordu.** On iki gün fark edilmemesinin sebebi dikkatsizlik değil yapısal: sezon donmuş veri, Gün 8'den sonra yeniden yüklemek için hiçbir sebep yoktu, ve CI bugüne dek hiç ETL koşmadı. Kusuru ortaya çıkaran şey bir test değil, **ilk kez taze bir veritabanıyla ETL'i birlikte koşan ortam** oldu.

**Karar.** Migration 012 FK'yı düşürüyor — yani **011'in kararı, kusurun zaten bulunduğu tabloya uygulanıyor**. 011 üç seçeneği tartmıştı ve tartı burada birebir geçerli: (1) `player_vectors`'ı truncate listesine eklemek *çalışır* ama `make setup`'ı, ayrı bir komut ve gerçek zaman isteyen 3.216 vektörü sessizce yok eden bir şeye çevirir — `make setup` vektör kurmuyor, yani geri getiremeyeceği işi sessizce silerdi; (2) `TRUNCATE ... CASCADE` kimsenin adını vermediği tabloları boşaltır, projenin varlık sebebi olan sessiz veri kaybının ta kendisi; (3) FK yok + açık orphan sayımı — `data_quality` ve `shot_xg` bu sınıfı zaten kurmuş.

**FK'nın zaten korumadığı şey korunmaya devam ediyor.** Vektörleri doğru tutan şey hiçbir zaman FK değildi: Gün 8'in `StaleVectorsError`'ı, saklanan `metric_keys` veya `min_minutes` canlı konfigürasyonla uyuşmazsa reddediyor, ve bu **popülasyon kaymasıyla** ilgili — bir FK'nın göremeyeceği şey. Referans bütünlüğü burada yalnızca "bu `player_id` var" demekti. **Gerekçe ölçüldü:** migration uygulandıktan sonra tam `make etl` koşuldu (47 sn, arşivlenmiş veriyle, `passes` 1.083.374 satır dahil her sayı yerinde) ve ardından `count_orphan_vectors` **0** döndü, 3.216 vektörün hepsi korunarak — donmuş verinin tam yeniden yüklemesi gerçekten her id'yi birebir üretiyor.

**Garanti `football_ai.scouting.similarity.count_orphan_vectors`'a geçti, ve sıfırdan farklı dönebildiği kanıtlandı.** D-042'nin kuralı: yalnızca başarı raporlayabilen denetleyici hiç koşmayandan ayırt edilemez. İki test var — gerçek tabloda 0, ve **kasten dangling bir `player_id` yazan** bir mutasyon testinde 1. O testi yazarken ikinci bir tuzak çıktı ve o da tahminle değil hatayla bulundu: `built_at`, `imputed_dims` ile `min_minutes` arasında duruyor, **NOT NULL ve varsayılansız**, yani kolonları adlandırmayan bir `insert ... select` `min_minutes`'ı `built_at`'e koyup sonra gerçek `min_minutes`'ta patlıyor.

**Bu, Gün 20'nin asıl dersi.** Gün 18 doğru soruyu sormuş, doğru cevabı vermiş ve gerekçesini yazmıştı — ama yalnız **yeni yazdığı tablo için**. Aynı kontrolü mevcut şemaya uygulamak kimsenin aklına gelmedi, ve aradaki fark 12 gün boyunca sessiz kaldı çünkü kırık yol hiç koşulmuyordu. **Bir tuzağı belgelemek, o tuzağın başka nerede zaten var olduğunu aramak değildir.** FK'ları taramak tek bir katalog sorgusu: `information_schema`'dan, `LOAD_ORDER` dışındaki tablolardan `LOAD_ORDER` içindekilere bakan FK'lar — sonuç tek satırdı (`player_vectors -> players`), ve bu sorgu Gün 18'de de koşulabilirdi.

**Tarih.** 2026-12-14

---

## D-048: İzlenebilirlik bir orandır, ve o oranın paydası istemcide durur

**Bağlam.** Gün 21'in kabul kriteri "isteklerin %100'ü izlenebilir". Bir yüzde olarak yazılmış her kriterin bir paydası olmak zorunda, ve projede o payda yoktu: `tracing.py` (Gün 16) yalnız `eval_agent.py`'ye bağlıydı, API hiçbir istek kaydı tutmuyordu, `/sql` ve `/agent` harcadıkları token'ı hiçbir yere yazmıyordu. "İzlenebilir" bir yapılandırma iddiası olarak kalıyordu; iki sayacın çelişebileceği bir ölçüm değildi.

**Langfuse panoları kurulmadı ve bu bir seçim.** Cloud hesabı açmak kullanıcının anahtarını bekler, self-host (v3) ClickHouse + Redis + MinIO ister ve Gün 20'nin ölçülmüş 480 KB/s bant genişliği o yolu zaten bir kez kesti. Bunun yerine `tracing.enable()` API süreç başlangıcında çağrılıyor, durumu `/health` ve `/ops/requests` basıyor, ve raporda **`off`** olarak ilan ediliyor — Gün 16'nın üç değerli duruşu: izlediğini sanan koşunun eksik verisi sisteme yazılır. Pano kurulmadığı için **ölçülmedi** diye yazılıyor, "çalışıyor" diye değil.

**Karar: istek kaydı ara katmanı, ve korelasyon anahtarı istemcinin ürettiği `X-Request-ID`.** Sunucu tarafında satır saymak "gönderdiğim kadar satır oluşmuş mu" sorusuna cevap verir; id eşlemek **"şu istek bulunabiliyor mu"** sorusuna cevap verir, ve elinde başarısız bir yanıt olan operatörün sorduğu ikincisidir. Bu yüzden başlık yalnız yanıtta üretilmiyor, istekte de **kabul ediliyor** — ve kabul edildiği için yankılanmadan önce doğrulanıyor (kısa, yazdırılabilir ASCII; satır sonu karakteri taşıyan bir değer hem başlık enjeksiyonu hem kötü bir anahtardır). Geçersiz değer isteği düşürmez, üretilmiş bir id ile değiştirilir: çağıranın biçim hatası onun sorgusunu öldürmemeli, ama kaydı da kirletmemeli.

**Ara katman güvenlik katmanının *dışında*, ve bunu bir yorum değil bir test söylüyor.** Gün 19'un `RequestProtection`'ı 401/429/413'ü yönlendirmeden önce cevaplıyor; içeride duran bir ara katman "%100 istek" derken "**kapıyı geçebilen** isteklerin %100'ü"nü kastederdi, ve sonradan aranacak istekler tam olarak reddedilenlerdir. Starlette'in sıralaması (`add_middleware`'in sonuncusu en dışta) sürüm yükseltmesinde sessizce dönebilecek cinsten bir olgu olduğu için `create_app(observe=False)` var: **negatif kontrol** (D-042) — ara katman olmadan aynı 401 isteği kayda hiç girmiyor, yani ölçüm %100'ün altını da raporlayabiliyor.

**Token ve maliyet uçtan geliyor, ara katmanda tahmin edilmiyor.** Ara katman bir model çağrısını göremez; yanıt gövdesinden `usage` çıkarmak CLAUDE.md'nin yasakladığı ikinci tanım olurdu. `/sql`, `/agent` ve anlatılı `/report` sağlayıcının kendi sayılarını `RequestTrace.note_llm` ile bildiriyor — **`finally` içinde**, çünkü reddedilen ya da başarısız istek de token harcadı ve yalnız dönen cevapları faturalamak tam olarak incelenmeye değer koşuları eksik gösterir. Fiyatı listelenmemiş bir model kısmi toplam değil **bilinmiyor** döndürüyor (Gün 16'nın tek fiyat tablosu kuralı).

**Yüzdelikler en yakın sıra, ve örneklem büyüklüğü sayının yanından hiç ayrılmıyor.** Ara değerli bir p95 kimsenin ölçmediği bir sayıdır; en yakın sıra ise log'daki tek bir satırdır. n=3'te p95 üç isteğin en yavaşıdır ve rapor bunu kuyruk tahmini diye okutmuyor.

**Soğuk ve sıcak çağrı ayrı satır, ve hangisi olduğunu çağrı sırası değil `/health` söylüyor.** İlk `/kb/ask` 12,77 sn sürdü, sıcak olanlar 183 ms — birincisini yavaşlatan retrieval değil bge-m3'ün tembel kurulumu (Gün 12). İkisini tek satırda toplamak model yüklemesini retrieval gecikmesi diye raporlamak olurdu; Gün 10 dense'i 0,32 sn ölçmüşken yanına basılan 12 sn'lik bir satır gerileme gibi okunur. Etiketi sıradan türetmek de yetmez: aynı sürece karşı ikinci koşu modeli zaten yüklü bulur ve "soğuk" etiketi **yanlış** olurdu — bu projenin eksik bölümden daha kötü saydığı şey.

**Sonuç/ölçüm (canlı uvicorn, taze süreç).** Kapsam **29/29 = %100**; 401, 404 ve 400 dahil her istek kendi id'siyle geri bulundu. Gecikme (istemci tarafı, n=3): `/health` p50 28,6 ms · `/players` 165,5 · `/players/{id}/similar` 117,1 · `/players/{id}/xg` 50,8 · `/players/{id}/profile` 325,8 · `/players/{id}/report` 601,8 · `/kb/ask` (dense, sıcak) 183,5 · `/kb/ask` (soğuk model) 12 769 · `/sql` 8 598 · `/agent` 5 379; 401 **0,9 ms** (yönlendirmeye hiç ulaşmıyor). Maliyet gerçek: `/sql` 7 281+150 token = **$0,002559**, `/agent` 4 458+162 = **$0,001742**. Rapor: `reports/observability.md`, komut `make obs-report`.

**Yan ürün: bir testin MLflow deposunu kirlettiği görüldü.** SQL eval'i MLflow'a bağlamak (`evals/sql/tracking.py`, planın "eval'ler MLflow'da" satırının son açığı) `scripts/eval_sql.py`'yi varsayılan olarak loglar hale getirdi, ve `tests/test_eval_cli.py` `main()`'i gerçek argümanlarla çağırdığı için **her test koşusu gerçek `mlflow.db`'ye bir stub koşu yazıyordu** — ölçülmüş koşuların yanına. Gün 10'un `ingest()` kusurunun birebir aynısı: insanın sonradan okuduğu durumu sessizce değiştiren test. Düzeltme `log_suite`'u fixture'da bir toplayıcıyla değiştiriyor, böylece varsayılanın **açık** olduğu hâlâ doğrulanıyor ama hiçbir test deposuna yazmıyor; 44 stub koşu silindi.

**İkinci yan ürün, ve bu bir gerileme ölçüldüğü için yakalandı.** `/report`'un anlatı istemcisini token sayabilmek için uçta kurarken sınıfı **import anında** bağladım; `write_narrative` onu her zaman modül özniteliğinden kuruyordu ve testler oradan yamalıyor. Sonuç: stub kullanacağı varsayılan bir veritabanı testi **canlı sağlayıcıyı çağırdı**. Sessiz geçmemesinin tek sebebi testin model adını da doğruluyor olması. Düzeltme `narrative_module.LiteLLMNarrativeClient()` — enjeksiyon noktası nerede kurulduysa orada kalmalı (Gün 13'ün `naming.py` dersinin üçüncü biçimi).

**Tarih.** 2026-12-14

---

## D-049: Kapının eşiği yükseltilemedi, çünkü sağlıklı prompt'un kendi dağılımı regresyon kadar geniş

**Bağlam.** Gün 20 (D-045) kapıyı kasten bozulmuş bir prompt'la sınadı: doğruluk %85,7 → %71,4 düştü, `percentiles-01` D-023'ün yazdığı sessiz boş sonucu birebir verdi — **ama eşik %70 olduğu için kapı geçti**. Marj 1,4 puandı ve n=14'te bir soru 7,1 puan. Eşiği yükseltmek o gün reddedildi, gerekçesi "elimde tek ölçüm var, varyansı bilmiyorum" idi; devredilen somut iş sağlıklı prompt'la birkaç koşunun varyansını ölçmekti.

**Ölçüm.** Aynı 15 soru (`goldset.GATE_QUESTION_IDS`), aynı prompt, `gemini/gemini-3.8-flash`, üç ardışık koşu: **%78,6 · %85,7 · %92,9** (11/14, 12/14, 13/14), süre 33,6/26,2/27,0 sn, koşu başına $0,0849–0,0850, toplam **$0,2549**. Üçü de MLflow'da `text-to-sql` deneyinde `gate-variance` etiketiyle duruyor. Rapor: `reports/eval_sql_variance.md`, komut `make eval-sql-variance`.

**Karar: eşik %70'te bırakıldı, ve bu bir "yapamadım" değil ölçümün söylediği şey.** Sağlıklı prompt'un koşular arası aralığı **14,3 puan = 2 soru**. Gün 20'nin bozuk prompt'u aynı büyüklükte bir düşüş üretmişti (85,7 → 71,4 = 14,3 puan). Yani **sinyal ile gürültü aynı mertebede**: bozuk koşu (%71,4) sağlıklı en kötü koşunun (%78,6) yalnızca **bir soru** altında. %75 gibi bir eşik üç sağlıklı koşuyu geçirip bozuk koşuyu kırardı — ama gözlenen sapma zaten iki soru genişliğinde olduğu için sağlıklı bir PR'ın %71,4'e düşmesi **olasılık dışı değil**, ve n=3 o yanlış-kırmızı oranını ölçemez. D-041'in kuralı burada iki yönlü çalışıyor: planda sayısı olmayan ölçüme eşik uydurmak yasaksa, üç gözlemden yanlış-kırmızı riski uydurmak da yasak.

**Asıl bulgu eşik hakkında değil, toplulaştırılmış eşiğin kendisi hakkında.** 15 soruda tek bir orana bakan bir kapı bir soruluk çözünürlüğe sahiptir, ve yakalaması istenen regresyon da bir-iki soruluktur. Değişen sorular bunu adıyla gösteriyor: `match_detail-02` (yanlış, yanlış, doğru) ve `teams-02` (yanlış, doğru, doğru) koşudan koşuya dönüyor, `transfers-02` **üç koşuda da** yanlış (Gün 20'nin gerçek yanlış diye işaretlediği vaka), kalan **11** soru **üç koşuda da doğru** (14 puanlanan − 2 dönen − 1 sabit yanlış; `unanswerable-01` hiç puanlanmıyor). Bozuk prompt'un kırdığı `percentiles-01` bu kararlı 11'in içinde. Yani çözünürlüğü yüksek kapı ortalamada değil **kararlı kümede**: "sağlıklı koşuların hepsinde doğru olan sorular doğru kalmalı".

**Uygulanmadı ve gerekçesi ölçümden bağımsız.** Kararlı küme n=3'ten türetilmiş bir tahmindir; dördüncü sağlıklı koşu o kümeden bir soruyu çevirirse kapı dokunulmamış bir PR'ı kırmızı yapar. Yanlış-yeşili yanlış-kırmızıya takas etmek bir karardır ve onu da bir sayıyla almak gerekir (daha fazla koşu, ya da 40 soruluk tam kümenin kendi varyansı). Ayrıca iddianın kanıtı için bozuk prompt'un kararlı küme kapısına karşı yeniden koşulması gerekir — ölçülmemiş bir kapı önermek Gün 20'nin düzeltmeye çalıştığı hatanın aynısı. **Bu iş aynı gün yapıldı ve ölçüldü: D-050.**

**Ölçülen şeyin değeri.** Gün 20'nin negatif testi $0,085'e mal olmuş ve kriterin yanlışlıkla karşılanmış sayılmasını engellemişti; bu varyans serisi $0,2549'a mal oldu ve **yanlış bir düzeltmeyi** engelledi. Ölçümden önce makul görünen hamle eşiği %80'e çekmekti: o eşik üç sağlıklı koşunun birini (%78,6) sebepsiz kırmızı yapardı, yani gözlenen dağılımda yaklaşık her üç PR'dan biri. Tek koşuya bakarak eşik seçmek tam olarak bunu yapmaktı.

**Tarih.** 2026-12-14

---

## D-050: Kararlı küme kapısı — iki koşu aynı oranı aldı, biri bozuktu

**Bağlam.** D-049 eşiğin yükseltilemeyeceğini ölçtü ve keskin kapının "kararlı kümede" olduğunu söyledi, ama uygulamadı: önerilen kapı ölçülmemişti, ve ölçülmemiş bir kapı önermek Gün 20'nin düzeltmeye çalıştığı hatanın aynısıydı. Devredilen iş, kapıyı kurup **iki kollu** sınamaktı — sağlıklı prompt geçmeli, bozuk prompt kırmalı.

**Karar.** `evals/sql/stable_set.yaml` + `football_ai.evals.sql.stable` + `scripts/eval_sql.py --require-stable`; `make eval-sql-fast` (yani CI'ın `eval-sql-gate` işi) artık bayrağı geçiyor. Kural tek cümle: **sağlıklı koşuların hepsinde doğru olan soru doğru kalmalı.** Kümedeki 11 soru üç sağlıklı koşudan türetildi ve dosya hangi koşulardan geldiğini (MLflow koşu adlarıyla) yazıyor — "kolay görünen soruları seçmek" ile "ölçülmüş kararlılık" arasındaki fark provenance'tır.

**Ölçüm (iki kol, $0,1588).**

| Kol | Prompt | Doğruluk | Eşik %70 | Kararlı küme | Çıkış |
| --- | --- | --- | --- | --- | --- |
| A | sağlıklı | **%78,6** (11/14) | geçti | **11/11** | **0** |
| B | bozuk (`ENUM_LIKE_COLUMNS` boş) | **%78,6** (11/14) | geçti | **10/11**, `percentiles-01` geriledi | **1** |

**İki koşunun doğruluğu birebir aynı çıktı, ve bu Gün 20'nin bulgusundan daha sert bir sonuç.** Gün 20'de bozuk koşu %71,4 almıştı; oradan "eşiği %75 yapsaydık yakalardık" sonucu çıkarılabilirdi — D-049 bunu varyans gerekçesiyle reddetmişti ama imkânsız olduğunu söylememişti. Bugünkü B kolu söylüyor: **aynı oran, farklı sağlık.** Hiçbir eşik değeri bu iki koşuyu ayıramaz, çünkü ayrılacak bir fark yok. Sebebi de görünür: bozuk koşuda `percentiles-01` düştü ama `transfers-02` tesadüfen doğru geldi — **dört koşudur yanlış olan soru**. Toplulaştırılmış oranda bir gerileme bir şansla telafi edilebiliyor; soru düzeyinde edilemiyor, çünkü her soru başka bir soruyla değil **kendi geçmişiyle** karşılaştırılıyor.

**Bozuk promptun tezahürü yine D-023'ün yazdığı cümle:** `percentiles-01 → row count: expected 8, got 0`. `ENUM_LIKE_COLUMNS` 7 ilişkiden 0'a indirildiğinde model `comp` için insan okunur adı yazıyor ve sorgu **sessizce sıfır satır** döndürüyor. İki günde iki kez aynı şekilde tezahür etmesi, bozmanın gerçekten o garantiyi kaldırdığının kanıtı.

**Kapı eşiğin yerine geçmiyor, yanında koşuyor.** İkisinden biri kırmızı yapabilir. Oranı kaldırmak cazipti — ölçüm onun bu regresyonu göremediğini gösterdi — ama üç koşudan türetilmiş bir kararlı küme topyekûn bir çöküşü **11 ayrı gerileme** diye raporlar ve "model tamamen bozuldu" demez. İki farklı başarısızlık biçimi, iki ayrı kontrol (Gün 12'nin atıflı ret / susma ayrımının aynı biçimi).

**Üç şey kasten kapının dışında.** (1) **Dönen sorular** (`match_detail-02`, `teams-02`): kapıya koymak ölçülmüş gürültüyü kırmızıya çevirirdi. (2) **`transfers-02`**, üç koşuda da yanlış: kapıya koymak CI'ı kalıcı kırmızı yapardı, kümeden silmek Gün 20'nin tespit ettiği gerçek kusuru gizlerdi — kümede ve oranda kalıyor, kapıda değil. (3) **`unanswerable-01`**, tanım gereği puanlanmıyor (Gün 6): `correct is None`. Ve bu üçüncüsü bir kurala dönüştü — **puanlanmamış kararlı soru geçmiş sayılmıyor**: `None`'ı "sorun yok" diye okuyan bir kapı, her sorunun altyapı hatası aldığı bir koşuda yeşil olurdu.

**Daraltılmış koşuda kapı uygulanamıyor ve bu bildiriliyor.** `--category rates` normal bir iştir ve kapının 11 sorusunun çoğunu içermez; bayrak verilmemişse tek satırla "uygulanmadı" denir, verilmişse **başarısızlıktır** (D-042: hep geçen kapı ile hiç koşmayan kapı ayırt edilemez). Bunu bir test kanıtlıyor: hiçbiri kararlı kümede olmayan stub sorularla `--require-stable` çıkış 1 veriyor.

**Kapatılmayan şey, ve açıkça yazılıyor.** Kararlı küme **n=3**'ten türetildi; A kolu dördüncü bir sağlıklı gözlemdi ve 11/11'i korudu, ama bu bir dağılım değil tek bir teyit. Dördüncü değil beşinci koşu o 11'den birini çevirirse kapı dokunulmamış bir PR'ı kırmızı yapar. **Takas açık ve bilinçli: Gün 20'nin ölçülmüş yanlış-yeşili, ölçülmemiş bir yanlış-kırmızı riskiyle değiştirildi.** Yanlış-yeşil sessizdir ve bozuk kodu merge eder; yanlış-kırmızı gürültülüdür ve bir insanı log'a bakmaya zorlar. İkincisi tercih edilebilir, ama "daha iyi" değil **farklı** — ve riski sınırlayacak tek şey daha çok koşudur. Rapor: `reports/eval_sql_stable_gate.md`.

**Bir sayı düzeltildi.** D-049'u yazarken kararlı küme için "12 soru" demiştim; doğrusu **11**. 14 puanlanan sorudan 2'si dönüyor, 1'i sabit yanlış → 11. Hata aritmetikti ve savunulmadı.

**Tarih.** 2026-12-14

---

## D-051: Demo sıfır maliyetle dizüstünde koşuyor — VM ve Cloud Run yapılmadı

**Bağlam.** Plan Gün 22 için "VM veya Cloud Run" ve "Demo 30 sn içinde ilk cevabı verir" diyor. İki model bellekte yaklaşık 4,5 GB istiyor, yani ücretsiz küçük makineler yetmiyor. Azure öğrenci hesabı doğrulanamadı. Kalan bulut seçenekleri ödeme yöntemi istiyordu ve proje sahibi kart eklemek istemedi.

**Karar.** Aynı Docker sistemi dizüstünde koşuyor ve `make demo-up` geçici bir Cloudflare linki açıyor; `make demo-down` kapatıyor. Maliyet €0, yeni hesap yok.

**Alternatifler.** Azure öğrenci makinesi: doğrulama geçmedi. Cloud Run ve ücretli VM: ödeme yöntemi ister. Modelleri küçültmek veya reranker'ı kapatmak: susma yalnız `hybrid_rerank`'te güvenilir (D-035), ölçülmüş eşikler geçersiz olurdu.

**Link herkese açık olduğu için eklenen korumalar.**
- **Parola** (`DEMO_PASSWORD`): sayfa API anahtarını ziyaretçi adına gönderiyor, yani sayfayı açabilen herkes sahibin parasını harcayabilir. Deneme sayısı sınırlı değil, bu yüzden parola uzun ve rastgele olmalı.
- **Harcama sınırı** (`LLM_BUDGET_USD`, demoda $0,50, API süreci başına). Dolunca **402**; 429 zaten istek sınırı ve sağlayıcı kotası demek. Kontrol çağrıdan önce, maliyet çağrıdan sonra bilindiği için toplam sınırı biraz aşabilir.
- **Tünel en son açılıyor**, `/health` veriyi ve iki modeli hazır gösterdikten sonra. Tünel yalnız sayfaya gidiyor; API ve veritabanı yalnız yerel adreslerde. API kapsayıcısında veritabanının yalnız salt okunur rolü var.
- **Hiçbir demo servisi kendiliğinden yeniden başlamıyor.**

**Maliyet sayımında eski bir açık kapandı.** Ajanın `sql_query` aracı kendi model istemcisini kuruyor ve token'ları hiçbir yere yazılmıyordu. Bu yüzden Gün 16'nın $0,0816'sı ve Gün 21'in `/agent` rakamı, bu aracın koştuğu yerlerde **eksiktir**. Düzeltilmiş sayı verilmiyor, çünkü o token'lar hiç kaydedilmedi. API artık ikisini de sayıyor; `scripts/` altındaki ajan ölçümleri ise hâlâ yalnız ajanın kendi token'larını yazıyor.

**`/health` alanı düzeltildi.** `embedder_loaded` ve `reranker_loaded` model nesnesinin kurulduğunu söylüyordu, ağırlıkların yüklendiğini değil. "~600 MB" notları da yanlıştı: modellerin her biri 2,27 GB.

**İmaj.** Kilit dosyası değişmeden GPU paketleri dışarıda bırakılıyor ve torch'un CPU sürümü kuruluyor. Sürüm ile paket listesinin kilitle uyumunu `tests/test_dockerfile.py` denetliyor.

**Ölçüm** (`reports/demo.md`, her sayı tek koşu). Link üzerinden ilk profil **1,10 sn**, ilk ajan cevabı **20,20 sn**, `hybrid_rerank` 16,40 sn. Hazır olma 41 ve 53 sn, imaj 2,64 GB, API bellek tepesi 4,49 GB, toplam model maliyeti $0,0073.

**Sonuç.** "30 sn içinde ilk cevap" **karşılandı**. "VM veya Cloud Run" **karşılanmadı**: sistem bulutta değil, link her açılışta değişiyor ve yalnız dizüstü açıkken yaşıyor.

**Gerçek koşu, testlerin göremediği iki hata buldu.** (1) `demo-down` başarısız oldu ve link açık kaldı; test sahte Docker kullandığı için geçiyordu. (2) Veritabanı portunu yalnız `127.0.0.1`'e açmak, `localhost` kullanan her yerel komutu iki dakikadan uzun bekletti; Windows önce `::1`'i deniyor. İkisi de düzeltildi ve teste bağlandı.

**Tarih.** 2026-12-24

---

## D-052: Kararlı küme kapısının ilk yanlış kırmızısı — kusur referanstaydı

**Bağlam.** D-050 kapıyı kurarken yanlış-kırmızı riskini "ölçülmemiş" diye yazmıştı. PR #5'te gerçekleşti: `match_detail-01` geriledi, `eval-sql-gate` kırmızı oldu. PR SQL üretimine, sorulara veya hakeme dokunmuyordu. Model doğru yedi maçı ve golleri döndürmüş, ama tarihi üçüncü sıraya yazmıştı; referans tarihi birinci sırada istiyordu ve hakem kolonları sırayla eşliyor (D-029).

**Karar.** `match_detail-01` ve `match_detail-02` referanslarından `date` çıkarıldı. Gerekçe başarısızlıktan bağımsız: referans yalnız satırın kimliğini ve sorulan ölçüyü içerir. Bir lig sezonunda ev sahibi ve deplasman maçı tek başına belirler, soru da tarihi sormuyor. `match_detail-01`'in ikincil sıralama anahtarı da `date` yerine takım adları oldu, çünkü doğrulayıcı sıralama kolonunun seçilmiş olmasını şart koşuyor.

**Alternatifler.** Kapıyı yeniden koşmak: aynı alarm geri gelirdi. Soruyu kararlı kümeden çıkarmak: çalışan bir kontrolü silerdi. Hakemin kolon sırasını tümden yok sayması: ev sahibi ile deplasmanın yer değiştirmesini de kabul ederdi.

**Ölçüm ($0).** CI çıktısında ve depodaki raporlarda kayıtlı 14 cevap yeniden puanlandı: önce 4'ü, şimdi 14'ü doğru. `match_detail-02`'nin kayıtlı 7 cevabının 7'si de yalnız bu yüzden yanlış sayılmıştı. Kasten bozulmuş üç cevap (takımlar yer değiştirmiş, yanlış lig, ters sıralama) hâlâ reddediliyor.

**Açık kalan.** Eski doğruluk oranları bu iki soruda olduğundan düşük olabilir; geriye dönük düzeltilmedi. `match_detail-02` kararlı kümeye alınmadı: bunun için yeni sağlıklı koşular gerekir. `teams-02`'nin yuvarlama yüzünden düşmesi ayrı bir konu ve kapıda değil.

**Tarih.** 2026-12-24


---

## D-053: README bir vitrin oldu, kurulum yolu temiz klonda ölçüldü

**Bağlam.** Gün 23'ün kriteri: "Bir başkası README ile 15 dk'da yerelde çalıştırabilir." README 1.519 satırdı ve gün gün mühendislik günlüğüydü; kurulum adımları iki ayrı bölümdeydi. Veriyi indirmek `gh` kurulumu ve GitHub girişi, sonra her terminalde bir ortam değişkeni istiyordu. Benzerlik vektörlerini kuran adım kurulumda hiç geçmiyordu.

**Karar.**
- README yalnız ne yaptığını, nasıl çalıştırılacağını, ölçülen sonuçları ve sınırları anlatıyor. Günlük bölümler `docs/ENGINEERING_LOG.md`'ye, komut listesi `docs/COMMANDS.md`'ye taşındı.
- `make env` rastgele yerel parolalarla `.env` üretir, var olanı değiştirmez. `make data` arşivi hesap istemeden indirir; dosya, sha256'sı tutmadan gerçek adını almaz.
- `OPENPLAY_DATA_DIR` artık `.env`'den okunuyor.
- Zorunlu yol model ve API anahtarı istemiyor. 4,5 GB'lık modeller (`make models`) isteğe bağlı.

**Alternatifler.** Günlüğü README'de bırakmak: kurulum yolunu gizliyordu. Hazır veritabanı dökümü yayımlamak: ETL'i atlar ve ikinci bir veri kaynağı olurdu. Modelleri zorunlu yapmak: indirme tek başına 15 dakikayı aşabilir.

**Ölçüm (tek koşu, 2026-12-28).** GitHub'dan temiz klon (üstüne bu günün henüz commit edilmemiş değişiklikleri), boş `uv` önbelleği, ayrı ve boş veritabanı: **685 sn = 11 dk 25 sn**. `uv sync` 437, `make data` 89, `make setup` 140, `make build-vectors` 12 sn. Ardından anahtarsız ve modelsiz oyuncu arama, profil, xG, benzerlik ve rapor uçları 200 döndü.

**Sınır.** Aynı dizüstünde ölçüldü; araçlar ve 158 MB'lık veritabanı imajı zaten kuruluydu. Başka bir kişi veya başka bir makine denemedi, Linux ve macOS denenmedi.

**Demo videosu.** `docs/demo.mp4`, 2 dk 16 sn, sessiz, İngilizce altyazılı. Gerçek uygulamanın kaydı; yalnız ajanın iki bekleme anı 4 kat hızlandırıldı ve ekranda yazıyor. İki ajan sorusunun maliyeti $0,0071.

**Gün 22 incelemesinin bulguları.** (1) İki test 2026 fiyatını sabit yazıyordu ve 2027-01-01'de CI'ı kıracaktı; tarih ileri alınarak doğrulandı. (2) Reranker'ı indiren bir kurulum adımı yoktu, yeni bir makinede `demo-up` açılmazdı. (3) Demo kapsayıcısı `AGENT_*`, `REPORT_*` ve Gemini dışındaki anahtarları almıyordu. (4) `demo-up` sayfanın ayakta olduğunu kontrol etmeden link açıyordu. (5) `[::1]` portu IPv6'sı kapalı bir makinede veritabanını başlatmayabilir; denenmedi, README'ye çözümü yazıldı. İlk dördü düzeltildi ve teste bağlandı.

**Tarih.** 2026-12-28

---

## D-054: v1.0 kapanış denetimi — eski sayılar kopyalanmadı, yeniden ölçüldü

**Bağlam.** Gün 24'ün kriteri "Tüm çıkış kriterleri yeşil". Kanıtların bir kısmı altı haftalıktı: text-to-SQL 17 Kasım'da, ajan 10 Aralık'ta ölçülmüştü ve o günden beri şema açıklaması ile veritabanı yolu değişti.

**Karar.** Ücretsiz denetimlerin hepsi ve iki ücretli benchmark bugünkü kodla yeniden koşuldu. Sonuçlar tek tabloda: `reports/exit_criteria.md`. Yeniden koşulmayan satırlar (xG eğitimi, 30 canlı saldırı, demo) tarihleriyle yazıldı.

**Ölçüm.** SQL %94,4 (34/36), ajan araç seçimi %96,7 ve görev başarısı %100, recall@5 %94,0, tuzak 4/4, rapor sayıları 1.900/1.900. Maliyet $0,308.

**Bulunan ve düzeltilen kusurlar.**
- `make test-data` `.env` dosyasını hiç okumuyordu, `make validate` de Gün 23'ten eski bir `.env` ile silinmiş depoya gidiyordu. `db.use_local_archive()` artık diskteki arşivi kullanıyor; açıkça verilen `OPENPLAY_DATA_DIR` öncelikli.
- CI son üç yeşil PR koşusunda 10 dakikayı aştı. `eval-rag-gate` artık `lint` ve `test`i beklemiyor. Bekleme ücretli kapılarda para koruyor, bu kapı ise ücretsiz. Bedeli: lint'i düşen bir PR'da da yaklaşık 9 dakikalık CI süresi harcanır.
- Ajan benchmark'ı bağlantı kesintisini "0/30" diye raporladı. Modelden cevap gelmeyen görev artık puanlanmıyor ve önbelleğe yazılmıyor. Eksik koşu kapıdan yine geçmiyor.

**PitchAPI çapraz kontrolü yapılmadı.** Hesap ve anahtar istiyor, ayrıca veri kaynağını açıklamıyor. İki kaynak aynı sağlayıcıdan besleniyor olabilir; bu durumda uyuşma, verinin doğru olduğunu kanıtlamaz.

**Alternatifler.** Eski sayılarla etiket atmak: ucuzdu ama v1.0'ı ölçmezdi. RAG kapısını daha az soruyla koşmak: süreyi kısaltır, ama n=15'te bir soru zaten 6,7 puan. Karşılanmayan kriterleri yeniden tanımlamak: tablo yeşil olurdu, durum değişmezdi.

**Açık kalan.** README'yi başka bir kişi veya makine denemedi. Demo bulutta değil.

**CI süresi ölçüldü (PR #7, `v1.0` kodu, tek koşu).** Yedi iş de geçti, toplam **8 dk 17 sn**: SQL 12/14 ve kararlı küme 11/11, ajan 10/10, recall@5 %93,3 ve tuzak 4/4. Kod zaten `main`'de olduğu için PR geçici bir taban dala açıldı.

**Tarih.** 2026-12-29
