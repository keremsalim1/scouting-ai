# CLAUDE.md — Football Intelligence AI

Bu dosya her oturumda geçerlidir. Ayrıntılı 24 günlük plan: `docs/PLAN.md`. Kararlar: `DECISIONS.md`.

## Proje
AI destekli futbol scouting ve oyuncu performans analizi platformu. Bir AI/ML mühendisliği portföy projesi; geliştirici (ben) konuları öğrenerek ilerliyor.

- **Sezon:** 2025–26 (tamamlanmış, sabit veri)
- **Ligler:** Premier League (`eng`), La Liga (`esp`), Serie A (`ita`)
- **Süre:** 4 hafta × 6 gün = 24 gün. Hafta sonu sürümleri: `v0.1`, `v0.2`, `v0.3`, `v1.0`
- **Kapsam dışı:** 2026–27 sezonu, canlı veri, kullanıcı bazlı JWT/RLS, PII maskeleme, sentetik sağlık verisi, fine-tuning, video/tracking

## Öncelik sırası (asla değişmez)
1. Temel scouting motoru (metrikler, profil, benzerlik)
2. Güvenilir text-to-SQL
3. RAG (scouting metodolojisi bilgi tabanı)
4. Çalışan LangGraph ajanı
5. Diğer her şey (kendi xG modeli, PitchAPI, ek görseller) — yalnızca tampon günlerde

Geride kalırsak önce 5. maddeden kes.

## Mimari ve teknolojiler
- Python 3.12, `uv`, `ruff`, `pytest`, `pre-commit`
- Veri: `openplay` paketi, pandas, DuckDB (keşif), PostgreSQL + pgvector (tek veritabanı)
- SQL güvenliği: sqlglot allowlist (yalnız SELECT, izinli tablolar), salt-okunur DB rolü, `LIMIT`, statement timeout
- LLM: LiteLLM · Ajan: LangGraph + Pydantic · RAG: bge-m3 / multilingual-e5-large, pgvector + tam metin + RRF, bge-reranker-v2-m3
- API/UI: FastAPI, Streamlit, mplsoccer · Eval: Ragas, MLflow · İzleme: Langfuse · Deploy: Docker Compose, GitHub Actions
- Repo: `src/football_ai/{data,metrics,sql_agent,scouting,rag,agents,api,ui}`, `kb/`, `evals/`, `tests/`, `reports/`, `config/`, `scripts/`, `infra/`

## Veri gerçekleri (OpenPlay data-v0.1.0, doğrulandı)
- Lisans CC-BY 4.0; her çıktıda atıf: **"openplay (Noah Bair)"**. Ham parquet/csv dosyaları asla git'e girmez.
- Sezon `"2025/26"` yazılır, veride `"2526"` saklanır.
- Koordinatlar 0–100, her takım x=100'e hücum eder. Metre: x×1,05, y×0,68.
- `minutes_played` uzatma dahil "expanded minutes" (tam maç ~98 dk).
- `player_match_stats.position` başlangıç pozisyonu; sonradan girenlerde `Sub`.
- `player_season_stats` oyuncu + takım bazında toplar (takım değiştiren = iki satır).
- `score_matches_events` null olabilen boolean → `fillna(True)`.
- Pres (pressure) olayı ve ilerletici taşıma verisi yok.
- Paket indirme 403 verirse: dosyaları `https://github.com/nlbair/openplay/releases/download/data-v0.1.0/<dosya>` adresinden `data/openplay/`'e indir, `OPENPLAY_DATA_DIR=data/openplay` kullan.
- Gün 1 sonucu: 3 ligde 380/380 maç, xG ve pas bitiş koordinatı %100 dolu, known_gaps/data_issues boş.

## Metrik kuralları
- Per-90: `Σ sayım / Σ minutes_played × 90`
- (npxG + xA)/90: `(Σ npxg + Σ xa) / Σ minutes_played × 90`
- Oranlar toplamların oranıdır, maç değerlerinin ortalaması değil (ör. pas isabeti `Σ passes_completed / Σ passes × 100`; xG/şut `Σ npxg / Σ (shots − penalties_taken)`).
- G − xG: `Σ non_penalty_goals − Σ npxg`.
- Payda 0 ise sonuç null (0 değil). Per-90 değerleri yalnızca OpenPlay içinde karşılaştırılır.
- Yüzdelikler: aynı lig + aynı pozisyon grubu + minimum dakika (varsayılan 900) içinde.
- Tüm metrikler `config/metrics.yaml`'da tanım, formül, birim ve "yüksek iyi mi" alanlarıyla tanımlı ve testli olmalı.

## Veri kalitesi politikası
Eşikler hedeftir, durdurucu değildir. Her kontrol `pass` / `degraded` / `disabled` döner. Başarısızlıkta durma: kapsamı, eksik kayıtları ve etkilenen analizleri raporla. Kritik eşik altında (xG veya pas koordinatı doluluğu < %90, maç kapsamı < %95) ilgili özellik `config/feature_flags.json` ile kapatılır ve ajan o aracı çağırmaz.

## Scouting kuralları
- **LLM sayı üretmez.** Raporlardaki tüm sayılar araç/veritabanı çıktısından gelir; LLM yalnızca yorum yazar. Raporlardaki sayılar veritabanıyla doğrulanır.
- Her scouting raporunda zorunlu: oyuncu/takım/lig/sezon, pozisyon grubu, dakika ve maç, kullanılan minimum dakika, örneklem uyarısı, veri kapsamı, metriklerin per-90 + yüzdelik + karşılaştırma grubu büyüklüğü, istatistik tanımları, benzer profiller, xG değerlendirmesi (uygunsa), sınırlamalar, veri atfı.
- Benzerlik: aynı pozisyon grubu, minimum dakika, lig içi z-skor, takım bağlamı (topa sahip olma düzeltmesi). Her sonuçta şu not: **"Benzerlik oyun profilinin benzerliğidir, oyuncu kalitesi değildir."**

## Çalışma şekli
- Ben öğreniyorum: her adımdan önce ne yapacağını ve nedenini kısaca Türkçe açıkla, sonra ne öğrendiğimizi özetle. Kod, yorumlar ve commit mesajları İngilizce.
- Çalışmayan veya test edilmemiş kod bırakma; script'leri çalıştırıp çıktıyı göster.
- Önemli her kararı `DECISIONS.md`'ye ekle: `## D-XXX: Başlık` → Bağlam, Karar, Alternatifler, Sonuç/ölçüm, Tarih.
- Yeni teknikleri ölçerek ekle: benchmark'ta önce/sonra sayıları.
- Her gün sonunda: testler yeşil, README metrik tablosu güncel, anlamlı commit. Her hafta sonunda: Git tag.
- Bir aşamadan sonrakine (ör. Gün 1 doğrulamadan ETL'e) benim onayım olmadan geçme.
- `docs/PLAN.md`'deki kabul kriterleri karşılanmadan günü bitmiş sayma; karşılanmayanı açıkça söyle.

## Komutlar (oluşturuldukça güncelle)
Tam liste: `make help`. Windows'ta `uv` PATH'te değilse `make UV="$APPDATA/Python/Python311/Scripts/uv.exe" <hedef>`.
- `make setup` — sıfırdan her şey: db-up + migrate + validate + etl (~65 sn)
- `make test` / `make test-data` / `make test-db` — birim / gerçek veri / veritabanı testleri
- `make validate` — veri doğrulama raporu + Gün 2–4 bulguları
- `make migrate` / `make etl` / `make counts` / `make etl-bench`
- `make db-up` / `make db-down` / `make db-reset` / `make db-shell`
- `make ask Q="..."` — doğal dil sorusu (LLM anahtarı gerekir) · `make schema-prompt` · `make llm-models`
- `make agent Q="..."` — LangGraph ajanı, araç dökümüyle (`TRACE=--show-results` araç çıktılarını da basar)
- `make report PLAYER="..."` — scouting raporu → `reports/scouting/`; `COMP=eng` belirsizi çözer, `NARRATIVE=1` yorum metni ekler (bir LLM çağrısı)
- `make xg PLAYER="..."` — şut bazlı xG + simülasyon + şut haritası → `reports/xg/` (LLM yok, bedava)
- `make xg-audit` — şutu olan her oyuncu-sezonda simülasyon yakınsaması + mutabakat (~34 sn, $0)
- `make agent-smoke` — 12 duman vakası + adım sınırı → `reports/agent_smoke.md` (gerçek model çağrısı)
- `make api` / `make ui` — FastAPI (8 uç) / Streamlit (ajan, profil, rapor, xG, benzerlik, SQL, metodoloji)
- `make lint` / `make fmt` / `make check`
- `make eval-agent`, `make eval-reports` — ileride (Gün 16, Gün 17)

## Veritabanı (Gün 2)
PostgreSQL 17 + pgvector, tek konteyner, şema `football`. Ayrıntılı gerekçeler D-008…D-013.
- Tablolar: `teams`, `players`, `matches`, `lineups`, `player_match_stats`, `shots`, `passes`, `data_quality`, `data_quality_features`
- `comp` ve `season` her fact tablosunda tekrarlanır; oyuncu/takım adları da denormalize (sezon donmuş + tam yeniden yükleme olduğu için güvenli)
- Doğal anahtarlar; `passes` PK'si `(match_id, event_id, event_id_sub)`. **Ham `events` bu anahtarda tekil değil** — `OffsideGiven` olayları başka olaylarla id paylaşıyor (82 çakışma).
- `q_Cross` → `is_cross` gibi yeniden adlandırmalar ve `is_completed` türetmesi text-to-SQL içindir.
- Idempotency: fact'ler tek transaction'da `TRUNCATE`+`COPY`; `data_quality` append-only, anahtar raporun `generated_at`'i.
- Roller: `football_etl` (yazar), `football_ro` (yalnız SELECT + sunucu tarafı `statement_timeout`). Gün 5 ajanı yalnızca ikinciyi görür.
- Çıktı basan her script `football_ai.console.force_utf8()` çağırmalı — Windows cp1254 varsayılanı Türkçe karakterlerde `print()`'i patlatıyor.

## Pozisyon ve view'lar (Gün 3)
Ayrıntılı gerekçeler D-014…D-017.
- View'lar: `position_map`, `player_season_club` (1771), `player_season` (1723), `player_per90`
- **`player_season` ve `player_season_club` ayrı** — tek view'da karıştırmak 48 takım değiştireni sessizce iki kez saydırır.
- Pozisyon grupları (8): `GK, CB, FB, DM, CM, AM, W, FW`; geniş havuz (4): `GK, DEF, MID, ATT`.
- **`DML`/`DMR` → `FB`** (3-5-2 kanat beki), `DM` değil. `ML`/`MR` → `W`.
- Oylama **grup düzeyinde**, ham pozisyon kodu düzeyinde değil.
- Her satırda `position_source` (`starts` / `main_position` / `unknown`) ve `position_share` var. 900+ dakikanın tamamı `starts`.
- Metrik kolonları toplanırken **`float32` → `double precision` genişletmesi toplamadan önce** yapılır; yoksa per-90'da 1e-8 hata birikir (D-017).
- Oranlarda payda 0 ise `nullif` ile NULL döner, 0 değil.

## Metrikler ve yüzdelikler (Gün 4)
`config/metrics.yaml` çalışma zamanı otoritesidir, dokümantasyon değil. Gerekçeler D-018…D-020.
- Akış: yaml → doğrulama (`football_ai.metrics`) → `metric_definitions` + `metric_config` tabloları → `player_metrics` view'ı. Eşik değiştirmek migration gerektirmez.
- 38 metrik, 8 kategori; her birinde tanım, formül, birim, yön (`higher_is_better`) ve okuduğu kolon var.
- Yüzdelik: berabere duyarlı **orta-sıra** `(altındakiler + 0,5 × berabereler) / n`. `percent_rank` en kötüye 0, `cume_dist` en iyiye 100 verdiği için ikisi de reddedildi.
- **100 her zaman "grubun en iyisi"** — `higher_is_better: false` metriklerde yüzdelik veri katmanında çevrilir, tüketici `if` yazmaz.
- Karşılaştırma grubu: lig + ince rol → (n < 20 ise) **rolü koru, ligleri havuzla** → (yine n < 20 ise) yüzdelik verme, `comparison_scope = 'insufficient'`, değer yine de döner.
- Her satırda `comparison_scope`, `comparison_comp`, `comparison_group_size` var; scouting raporu grup büyüklüğünü yazmak zorunda.
- Yeni metrik eklerken **üç yeri** güncelle: `metrics.yaml`, view'daki `lateral values` listesi — üçüncüsü testtir, sapmayı o yakalar.
- **`count(*) over w` tuzağı:** `w` penceresinde `ORDER BY` varsa çerçeve `RANGE UNBOUNDED PRECEDING … CURRENT ROW` olur ve koşan sayı döner. Sayım için ayrı, **sırasız** pencere kullan.
- **psycopg tuzağı:** sorgu metnindeki çıplak `%` (yorumlar dahil) parametre yer tutucusu sayılır; `mod()` kullan.

## Text-to-SQL (Gün 5)
Gerekçeler D-022…D-025.
- İki katman: **asıl savunma `football_ro` rolü**, sqlglot doğrulayıcı hızlı başarısızlık için. Parser'la tartışılabilir, yetkisi olmayan rolle tartışılamaz.
- Doğrulayıcı: tek ifade; **ağacın tamamı taranır** (veri değiştiren CTE kökte `Select` görünür); ilişki allowlist'i; **tanınmayan fonksiyon reddedilir** (yapısal allowlist, denylist değil); `LIMIT` zorunlu.
- Şema prompt'u **katalogdan üretilir** (`make schema-prompt`), elle yazılmaz. Düşük kardinaliteli kolonların gerçek değerleri listelenir — `comp = 'Premier League'` sessiz boş sonuç verir, hatadan beterdir.
- **Model adı sorulur, hatırlanmaz:** `make llm-models`. `models.list` varlığı, `generateContent` kullanılabilirliği söyler; ikisi aynı değil.
- Reddedilen parametre (`temperature`) düşürülür **ama bayrağa kaydedilir** — sessiz düşürme eval'i karşılaştırılamaz yapar.
- Geçici (503/429/timeout) yeniden denenir, kalıcı (404/401) hemen fırlatılır. Teşhis **son hataya değil tüm çağrı dizisine** bakar.
- **Dakika filtresi soruya bağlı:** oran sorularında `>= 900`, **toplam sorularında yok** (toplam zaten süreyi içerir; filtre az dakikada çok üreteni gizler).
- **Zayıf model prompt geliştirmenin aletidir.** Güçlü model açığı muhakemeyle kapatır ve prompt'un eksik olduğunu söylemez. İki modeli aynı soruya koş: **uyuşmadıkları yer prompt'un belirsiz olduğu yerdir.**

## Text-to-SQL değerlendirmesi (Gün 6)
Gerekçeler D-026…D-029. Gold set: `evals/sql/questions.yaml` (40 soru, 8 kategori).
- **Hakem sonuç kümesidir, SQL metni değil.** Kolonlar isme göre değil, **sıraya göre ama konuma bağlı olmadan** eşleştirilir: referansın kolonları adayın içinde sırayı koruyan bir **alt dizi** olarak bulunur. Model `player_id`'yi başa eklediğinde cevap yanlış sayılmaz (D-029). Eşleme ilk satır çiftinden bir kez türetilip tüm satırlara uygulanır — satır satır kolon seçmek kazara eşleşme üretir.
- **Referans tam olarak cevabı içerir:** satırın kimliği + sorulan ölçü. Prompt'un istediği bağlam (`minutes_played`, `matches`, kulüp) `required_columns`'ın işi. İkisini karıştırmak "doğru cevap" ile "doğru çıktı biçimi"ni tek sayıya çökertir ve %66,7 ile %80,6 arasındaki farkı yaratır.
- **Dört boyut ayrı puanlanır:** `executes`, `correct` (eşik buna), `required_columns`, `no_forbidden`. Dördüncüsü "doğru sayı, yanlış sebep"i yakalar.
- **Üç şey paydadan düşer ve `correct = None` olur:** `unanswerable` kategorisi, `infra_error`, `reference_failed`. Rapor üçünü **ayrı ayrı sayar** — her birinin çözümü farklı.
- **`infra_error` boş `SqlResult.attempts`'ten anlaşılır**, hata metninden değil: gelen her cevap bir `Attempt` ekler, guard'ın reddettiği cevap bile. Attempt yoksa cevap hiç gelmedi.
- **Bozuk referans asla modele yazılmaz.** Migration bir kolonu yeniden adlandırdığında gold set çürür; bu "model yanlış" diye raporlanırsa olmayan bir prompt hatası aranır.
- **Gold set kendi kendisini doğrular** (`make eval-sql-gold`): guard, `EXPLAIN`, few-shot çakışması, kategori sayıları, zorunlu kolonlar gerçek kolon mu (katalogdan), referans kendi `forbidden`'ını ihlal ediyor mu, eşitlik sınırı. **İlk koşuda kendi gold set'imde 5 hata buldu.** Ayrıca kapsam basar: ilişki 8/12, metrik 5/38 — raporlanır, zorlanmaz.
- **Eşitlik iki ayrı yerde tuzak.** (1) Sıralamanın **içinde**: eşit satırların kendi aralarındaki sıra cevabın parçası değil. Karşılaştırıcı **ilk `ORDER BY` anahtarını** paylaşan satırları blok sayar, blok içi sıra serbest; kuyruktaki `, date` yazarın alışkanlığıdır ve karar vermemeli. (2) **Kesme noktasında**: eşitlik varsa soru matematiksel olarak belirsizdir — "en çok gol atılan 5 maç" 7 gollü beş maç varken cevaplanamaz, limit 7ye taşındı. Her iki kontrol aynı anahtarı kullanır; kullanmazsa biri olmayan eşitlik bildirir, diğeri gerçek olanı kaçırır.
- **`desc` sıralamada Postgres NULL'ları BAŞA koyar.** "En yüksek" sorusunda `is not null` filtresi şart; yoksa ilk satırlar değersiz gelir. Payda 0 olan oranlarda (ör. `npxg_per_shot`) bu sık.
- **CI'da LLM yok, ETL yok.** pgvector servisi + yalnız migration + `EXPLAIN`. Veri olmadan şema doğrulaması tamdır; sağlayıcı 503'ü PR'ı kırmızı yapmaz.
- **En yeni flash modeli en çekişenidir.** `gemini-3.8-flash` 5 sorudan 2'sinde 503 verdi (kullanılamaz ölçüm). Model `Makefile`'da değişken: `make eval-sql-both MODEL_STRONG=...`.
- **Ücretsiz katman günlük kotası 40 soruluk bir koşuyu kaldırmıyor.** `3.6-flash` ~15 soruda tükendi. Tam koşu planlarken kotayı hesaba kat; `--category` ve `--only` tam bu yüzden var.
- **`required_columns` sorulan ölçüyü içermez**, yalnız kimlik ve örneklem bağlamını (`player`/`team`, `minutes_played`, `percentile`, `comparison_group_size`). Ölçünün varlığını kolon sayısı kontrolü garanti ediyor; adını şart koşmak hakemin "kolon adları önemsizdir" ilkesiyle çelişir ve takma ad polisliğine dönüşür.
- **Top-N istemeyen soruya keyfi `LIMIT` koymayın.** "80'in üstünde olanlar" bir kümedir; referansı kırpmak tam cevabı yanlış işaretler ve `order_sensitive` küme sorusunda eşitlik sırasını hakem yapar.

## Profil ve radar (Gün 7)
Gerekçe D-031.
- `player_profile(conn, player_id, comp, season)` → `PlayerProfile` (Pydantic, API'ye hazır JSON). `src/football_ai/scouting/profile.py`.
- **Possession verisi yok, touches payından türetildi.** `player_match_stats`'ta `possession` kolonu yok; proxy iki takımın maçtaki `touches` toplamının payı (`infra/migrations/004_possession.sql`: `team_match_touches` → `match_possession` → `player_possession`). FBref/Wyscout'un tracking verisi olmadığında kullandığı aynı proxy.
- **PAdj yalnızca `defending` kategorisinde:** `PAdj = raw_per90 × 50 / avg_opponent_possession_pct`, oyuncunun oynadığı maçlardaki rakip possession'ının dakika-ağırlıklı ortalaması. `duels` ve diğer kategoriler düzeltilmez — kullanıcı talebi savunma eylemleriyle sınırlı.
- **900 dakika altı oyuncu da tam profil alır.** `player_metrics` (Gün 4) bu oyuncuları hiç içermiyor; `player_per90`'dan ham değerlere düşülür, her metrikte `comparison_scope = 'below_minutes_threshold'`, `percentile = null`, ve açık bir `sample_warning` metni — sessizce boş/eksik profil dönmez.
- Radar eksenleri pozisyona özel: `src/football_ai/scouting/categories.py`'deki `POSITION_CATEGORIES`, `discipline` hariç. **mplsoccer'ın `Radar`'ı 3'ten az eksen kabul etmiyor** — GK için tasarımdaki iki kategori (goalkeeping, passing) üçe çıkarıldı (+ duels, hava topu mücadeleleri kalecide de anlamlı).
- Kategori skoru = o kategorideki metriklerin percentile'larının **basit ortalaması**; hepsi null ise skor null, 0 değil (`src/football_ai/scouting/calc.py`).
- Ölçüm: `player_profile` çağrısı ~328 ms (James Milner, DM, Premier League 2025/26) — kabul kriteri <1 sn.

## Benzerlik (Gün 8)
Gerekçe D-032. `similar_players(conn, player_id, comp, season, n, weighting)` → `SimilarityResult` (Pydantic). `src/football_ai/scouting/similarity.py`.
- **Vektör uzayı geniş pozisyon havuzunda, ince grupta değil.** İnce grup kabul metriğini matematiksel olarak tanımsız yapıyordu (CB 21 boyut vs FB 28 boyut, PCA'da ayrı tabanlar) ve ince grup içinde z-skor almak CB'yi FB'den ayıran sinyali tam olarak siliyordu. Boyutlar: GK 11, DEF 28, MID 35, ATT 24.
- Metrik kümesi `POSITION_CATEGORIES`'ten türetiliyor (geniş grup içindeki ince grupların **birleşimi**), ikinci bir liste yok. `discipline` zaten orada hariç.
- **Vektör kategori skorundan değil, tek tek metriklerden kuruluyor.** Kategori ortalaması "çok şut atan az yaratan" ile tersini aynı noktaya çökertir.
- **Kosinüs, Öklid değil:** z-skorlanmış vektörde kosinüs *örüntüyü* karşılaştırır, büyüklüğü değil. "Benzerlik kalite değildir" kuralını gerçek kılan şey bu; Öklid seviyeyi baskın hale getirip özelliği sessizce kalite sıralamasına çevirirdi.
- **`role` ağırlığı karekökle uygulanır.** Kosinüs iç çarpımında boyutu `w` ile ölçeklemek efektif ağırlığı `w²` yapar; spec'teki `1/(C·k_c)` ağırlığı için çarpan `sqrt(1/(C·k_c))` olmalı. Doğrudan uygulamak ağırlığı karesine alır.
- **PCA deterministik olmak zorunda:** bileşen işaretleri fit'ten fit'e dönebilir ve değişmemiş veride tüm vektörleri çalkalar. `random_state` sabit + en büyük mutlak yüklemeyi pozitife zorlayan işaret normalizasyonu. Bu yüzden bileşenler saklanmıyor, yeniden hesaplanıyor. Ölçüm: ikinci build bit-bit aynı (md5 `78fc5d33…`).
- **Imputed girdiler z-skorun ortalama/sapmasından dışlanır.** "Bilmiyoruz" ile "sıfır yaptı" aynı şey değil; dahil etmek dağılımı dolgu değerine doğru çeker ve herkesin skorunu kaydırır. Sayısı her satırda `imputed_dims`.
- **Possession bilinmiyorsa ham değere düşülmez**, boyut imputed sayılır — düzeltilmiş ve ham değerler tek dağılımda karışırsa sessizce yanlış z-skor çıkar.
- `vector(35)` sabit genişlik + sıfır dolgu (MID en geniş). Karşılaştırma hep tek geniş havuz içinde olduğu için dolgu her çifte aynı katkıyı yapar, sıralamayı değiştirmez.
- **`metric_keys` `pca` satırlarında da *girdi* metriklerini tutar** (`pc1…pcN` değil) — scouting raporunun yazmak zorunda olduğu provenance bu. `pca`'da `cardinality(metric_keys) > dims`.
- **Sorgu oyuncusu `player_id` ile dışlanır, satırla değil** — sezon içinde lig değiştirenin iki vektörü var, yoksa "en benzer oyuncu: kendisi" çıkar. Sonuçta bir `player_id` en fazla bir kez görünür.
- **`StaleVectorsError`:** `metrics.yaml` çalışma zamanı otoritesi ama vektörler batch; eşik/metrik değişince depolanmış z-skorlar sessizce çürür. İki kontrol: saklanan `metric_keys` canlı konfigürasyonla aynı mı, **ve** satırdaki `min_minutes` (migration 006) hâlâ geçerli mi — eşik değişimi anahtar listesini aynı bırakır ama popülasyonu, dolayısıyla her z-skoru değiştirir. İkisinden biri tutmazsa reddeder → `make build-vectors`.
- **`season` filtrelenir, `comp` filtrelenmez.** Ligler arası arama ürünün kendisi; başka bir sezonun popülasyonuna karşı sıralamak ise sorulan soru değil. Havuz `count(distinct player_id)` ile sayılır — lig değiştirenin iki satırı var ama bir adaydır.
- 900 dk altı oyuncu vektör almaz ve sorgulanamaz → `PlayerNotQualifiedError`. 200 dakikalık per-90 gürültüdür; üstüne benzerlik listesi kurmak tam olarak yasak olan sessiz yanlışlıktır.
- Her sonuçta zorunlu: **"Benzerlik oyun profilinin benzerliğidir, oyuncu kalitesi değildir."**
- **Rol betimleyicileri `metrics.yaml`'a girmez** (`src/football_ai/scouting/descriptors.py`, migration 007): ortalama pas derinliği (`action_x`) ve merkez hattından uzaklık (`action_lateral_dev`). O dosya her metriğe `higher_is_better` dayatıyor; saha konumunun iyi/kötü yönü yok, zorlamak her profile ve radara anlamsız bir yüzdelik sokardı. Vektör = performans metrikleri + betimleyiciler; `vector_feature_keys()` ikisini birleştirir ve staleness kontrolü onu kullanır.
- **Merkez hattından uzaklık, ham `y` değil** — sol ve sağ bek aynı rolün aynası; ham `y` onları iki uca koyup "benzemez" derdi.
- `role` ağırlığında betimleyiciler kendi kategorisini oluşturur (`positioning`); `metrics.yaml`'da olmayan anahtarı düşürmek vektörün kurulduğu boyutu sessizce silmek olurdu.
- **Ölçümün tavanı rollerin ayrıklığı.** Genişlikte ~4 sd ayrılan CB/FB %96 alıyor; tek eksende sıralı DM/CM/AM alamıyor. %90 hedefi, verinin süreklilik taşıdığı yerde ayrık sınıf ayırt etmesini istiyor.
- Komutlar: `make build-vectors`, `make eval-similarity`.

## Retrieval (Gün 10)
Gerekçe D-035. `methodology_search(conn, query, *, embed_fn, rerank_fn, mode, config)` → `MethodologySearchResult` (Pydantic). `src/football_ai/rag/{config,search,fusion,rerank,retrieval}.py`; parametreler `config/rag.yaml` (çalışma zamanı otoritesi).
- **Araç bulur ve atıf verir, cevap yazmaz.** Pasajlardan metin kurmak Gün 13 ajanının işi. Araç içine LLM koymak özetin özetini çıkarır ve recall@5'i bedelsiz ölçülemez hale getirir.
- **Susma ne RRF skorundan ne dönen `top_n`'den okunur.** RRF yalnız sıraların fonksiyonu: anlamsız sorgunun birincisi mükemmel eşleşmeyle aynı `1/(k+1)+1/(k+1)` puanını alır. Dönen beş satırdan okumak da yanlış — füzyon en güçlü dense eşleşmeyi ilk beşin dışına itebilir, o zaman `hybrid`, `dense`'in cevapladığı soruda susar ve Gün 11'in ablation'ı sıralama kalitesiyle susmayı tek sayıda karıştırır. Sinyal **tüm aday listesi** üzerinden: `dense`/`hybrid`'de kosinüs, `hybrid_rerank`'te cross-encoder puanı.
- **Susma yalnızca `hybrid_rerank`'te güvenilir.** Kosinüs **taşıyamıyor**: iki kapsanan soru (`higher_is_better` 0,5099, `G - xG` 0,5153) üç kapsanmayan sorunun altında puan alıyor, yani dağılımlar örtüşüyor ve kesme noktası yok. `dense`/`hybrid` eşiği (0,5000) orta nokta değil, yanlış ret vermeyecek şekilde ayarlanmış tek-taraflı bir eşik (0/16 yanlış ret, 10/13 ret). Reranker: aralık 0,1266, **13/13** ret, 0 yanlış ret.
- **Kalibrasyon seti sorgu biçimini kapsamazsa sistemi değil kendini ölçer.** İlk set tamamen tam Türkçe cümleydi ve 0,0231'lik bir kosinüs aralığı "ölçtü"; `position_share` / `G - xG` gibi tanımlayıcı biçimli sorgular eklenince aralık negatife döndü. Sayı düzeltildi, savunulmadı.
- **Metin arama sözlüğü şemada yaşar, config'de değil.** Saklanan generated kolon değişmez ifade istiyor; `simple` `009_kb_fts.sql`'e çakılı ve sözlük değişimi yeni migration demek. `config/rag.yaml`'daki değer sorgu tarafını indeksle aynı tutmak için var; uyuşmazlıkta `TextSearchConfigMismatchError`.
- **Leksik sorgu VEYA, VE değil.** `websearch_to_tsquery` VE üretir ve `simple`'da durak kelime listesi yok; `player_season_club nedir?` korpusta hiç geçmeyen "nedir"i şart koşup leksik listeyi boşaltıyordu, yani hibrit sessizce "dense + süs"e dönmüştü. Lexeme'ler Postgres parser'ından alınır (`unnest(to_tsvector(...))`), tokenizasyon indeksle birebir.
- **Reranker çıktısına ikinci sigmoid uygulamayın.** `sentence-transformers` bge-reranker'ın sigmoid'ini `predict()` içinde zaten uyguluyor. Parmak izi: alakasız her pasaj tam **0,500** (= `sigmoid(0)`), en iyi pasaj **0,726** (= `sigmoid(0,97)`). `Reranker.score` sigmoid'i yalnız çıktı [0,1] dışındaysa uygular.
- **`ingest()` commit etmez, çağıran eder.** Gün 9'da ediyordu ve `make test-db` gerçek korpusu iki sahte satırla değiştiriyordu; **iki satır sıfır satır olmadığı için** `EmptyCorpusError` tetiklenmiyor ve `make kb-search` sessizce o satırları arıyordu. `scripts/ingest_kb.py` commit eder, testler geri alır.
- Gecikme: dense/hybrid 0,32 sn, `hybrid_rerank` 10,8–35,3 sn (29 sorguda ortalama 14,2 sn; CPU, 20 aday). Ölçeklenme sınırı, hata değil.
- **Reranker puan ölçeği beyan edilir (`output_scale`), değerlerden tahmin edilmez.** Tahmin etmek puanı batch'e bağımlı ve sınırda monoton olmayan yapıyordu (0,99 → 0,99 ama 1,01 → 0,733); alaka puanı yalnız `(soru, pasaj)` fonksiyonu olmalı. Model beyana aykırı değer döndürürse hata fırlatır — eşik eski ölçeğe göre kalibre edilmiştir.
- Komutlar: `make kb-search Q="..." MODE=dense|hybrid|hybrid_rerank`, `uv run python scripts/calibrate_abstain.py`.

## RAG değerlendirmesi (Gün 11)
Gerekçe D-036. `evals/rag/{questions.yaml,traps.yaml}` + `src/football_ai/evals/rag/{goldset,metrics,validate,runner,report,tracking}.py`. Komutlar: `make eval-rag-gold` (CI'da koşar, model gerektirmez), `make eval-rag`, `make eval-rag-sweep ARGS="--only ..."`.
- **Hiç LLM çağrısı yok, bu yüzden bedava ve istendiği kadar koşulabilir.** Faithfulness Gün 17'ye taşındı: üretilmiş cevabın metriği, ama Gün 10 sentez yapmayan bir araç kurdu — ölçeceği nesne yoktu.
- **Altın set etiketleri elle `kb/` okunarak üretilir, retriever çalıştırılarak değil.** Etiketi sistemin çıktısından almak benchmark'ı kendi kendini ölçer yapar ve tanım gereği ~%100 verir. Etiketler **chunk düzeyinde**: `metric-glossary.md` tek başına 8 chunk, konu düzeyi etiket hepsini denk sayardı.
- **Sorgu biçimi körlüğü ölçümü geçersiz kılar.** Beş biçim (`identifier`, `paraphrase`, `multi_doc`, `neighbour`, `plain`) 10'ar soruyla var, çünkü Gün 10'un tam-cümle kalibrasyon seti var olmayan bir kosinüs aralığı "ölçtü".
- **Tuzaklar eşikleri belirleyen sorulardan tamamen ayrı** — yalnız 13 korpus-dışı değil, 16 kapsanan soru da hariç: onlar eşiği ayarladı, eşik susmayı, susma `recall@5`'i belirliyor.
- **Bir tuzak bir şeyin *var olup olmadığını* sormalı, *nasıl çalıştığını* değil.** İlk koşuda 8/12'nin dört başarısızlığı da bu kusurdandı: "2024/25 sezonunun metrikleri nasıl hesaplanıyor?" 0,5084 aldı çünkü per-90 hesabı korpusta yazılı ve sezon niteleyicisi belgelenmiş bir yöntemi belgelenmemiş yapmıyor. Düzeltmeden sonra 10/12, sistemde tek satır değişmeden.
- **`wrong_tool` türü yok:** "kaç asisti var" bir SQL sorusu ama korpus asist metriğini anlatıyor; reddetmek niyet sınıflandırması ister. Araç seçimi Gün 16'nın kriteri.
- **Her mod iki kez koşar (eşik açık/kapalı) ve `abstention_cost` raporlanır.** Modların eşikleri kendi dağılımlarına göre eşit sıkılıkta değil, yani tek koşu "daha iyi sıralıyor" ile "daha az susuyor"u ayırt edemez. Ölçüldü: reranker eşik açıkken en kötü recall'a (%94), kapalıyken en iyisine (%98) sahip.
- **`context_precision@5` ulaşılabilire göre normalize edilir** (`isabet / min(5, altın_sayısı)`); ham `isabet/5` iki altın chunk'lı soruyu 0,4'te tutar ve havuzlanmış ortalama retrieval kalitesi yerine soru başına etiket sayısını ölçer. `mrr@5` ıskalamada **0** katkı verir, dışlanmaz.
- **50 soruda bir soru iki puandır**, biçim başına (n=10) **on puandır**. Rapor her yüzdenin yanına sayıyı basar; 5 puanın altındaki mod farkları gürültüdür.
- **50 chunk'ta recall@5 kolay bir testtir** (beş pasaj korpusun onda biri). Bu sayıların işi kaliteyi kanıtlamak değil, Gün 13 ajanı araca bağlandığında regresyonu yakalamak.
- **Retrieval aşaması bu ölçekte maliyet optimizasyonu:** reranker'a 10/20/50 aday vermek aynı recall ve MRR'ı veriyor, yalnız süre 797/931/2773 sn. Full-text de ölçülebilir katkı vermiyor.
- **MLflow yerel sqlite (`mlflow.db`), `./mlruns` değil** — MLflow 3.18 dosya backend'ini reddediyor. `mlflow ui --backend-store-uri sqlite:///mlflow.db`.
- **Tarama tek-faktörlü**; çapraz çarpım 54 nokta ≈ 13,6 saat eder.
- **Bu boşluk Gün 12'de kapandı ve tuzak setini ikiye böldü** (bkz. aşağıdaki Gün 12 bölümü): `kb/scope-and-limitations.md` eklendi, 12 tuzağın 9'u cevaplanabilir oldu.

## API ve UI (Gün 12)
Gerekçe D-037. `src/football_ai/api/{app,deps,models,naming}.py` + `src/football_ai/ui/{app,client}.py`. Komutlar: `make api`, `make ui`.
- **Uçlar: `/health`, `/players`, `/players/{id}/profile`, `/players/{id}/similar`, `/kb/ask`, `/sql`.** `/players` planda yoktu; adı `player_id`'ye çeviren bir yol olmadan UI ya LLM çağrısı harcar ya id sabitler. `player_season` okur (lig içi kulüp değişimi tek satır), `player_season_club` değil.
- **İki ayrıcalık düzeyi HTTP katmanında da ayrı:** şema tarifi `football_etl`, üretilen SQL `football_ro`. Ayrı bağımlılıklar, böylece yalnız birini içe alan modül yazma yetkisi edinemez.
- **Modeller süreç ömürlü, tembel ve kilitli.** bge-m3 + reranker ~600 MB; istek başına kurmak `/kb/ask`'i kullanılamaz, import anında kurmak `/health`'i ortak eder. Kilit şart: uvicorn senkron uçları thread pool'da koşturur, eşzamanlı iki ilk istek iki model yükler.
- **Hata kodu sorunun kimin olduğunu söyler:** 404 oyuncu yok · **422 oyuncu var ama dakika eşiğinin altında** · 503 veri kurulmamış (`make build-vectors` / `make ingest-kb`) ya da DB kapalı · 400 guard reddi (sebep ekli) · 502 sağlayıcı · 429 kota. **Boş 200 asla cevap değil.** Susma (`abstained: true`) **200**'dür — Gün 10'un ölçülmüş doğru davranışı.
- **502 ile 400'ü `SqlResult.attempts` boşluğu ayırır**, hata metni değil (Gün 6'nın `infra_error` sinyali). Deneme yoksa cevap hiç gelmedi; kullanıcının sorusunu suçlamak onu olmayan bir prompt hatasına yönlendirir.
- **Satır limiti istemciye açılmaz:** yanıtta raporlanır, istekte kabul edilmez.
- **`comp` ve `season` sınırda normalize edilir, belirsizse reddedilir** (`api/naming.py`). Veri `eng`/`esp`/`ita` ve `2526` saklıyor; `comp = 'Premier League'` sıfır satır eşleşir, yani var olan oyuncuya 404 döner — Gün 5'in şema prompt'unun zaten bildiği sessiz boş sonuç tuzağı. `"2025"` reddedilir (hangi sezon yarısı belli değil), iki yıl ardışık olmak zorunda (`25/26/27` → red).
- **Streamlit DB'ye hiç bağlanmaz, API'yi HTTP ile çağırır.** İki yol iki doğrulama noktasıdır ve geride kalan hep ölçülmeyen taraftır. Radar JSON'dan `PlayerProfile`'a doğrulanıp UI'da çizilir; matplotlib backend'i süreç giriş noktasında zorlanır, kütüphanede değil.
- **UI hata metnini kısaltmaz:** 422'nin "200 dakika oynadı" gerekçesi ekrana aynen gider. Jenerik "bir hata oluştu" kullanıcının işine yarayan tek satırı siler.
- **Streamlit sayfası `AppTest` ile headless koşulur** ve widget'lar `key` taşır: `app.text_input[0]` ekrandaki sıra değil (ilk sıradaki "Soru", kenar çubuğundaki değil).
- Ölçüm (canlı uvicorn, HTTP dahil): `/health` 7 ms, `/players` ~30 ms, profil 610 ms (<1 sn kriteri), benzerlik 253 ms, `/kb/ask` dense 0,3–0,7 sn / `hybrid_rerank` 27–39 sn, `/sql` 28,9 sn (gerçek model, 5 satır, 0 onarım).

## Atıflı ret vs susma (Gün 12)
`kb/scope-and-limitations.md` + migration 010 (`scope` konusu) + `evals/rag/refusals.yaml`. Gerekçe D-037.
- **Kapsam notu tuzak setinin dokuzunu cevaplanabilir yaptı.** Sebep yapısal: tuzak seti tanımı gereği korpusun **sınırlarını** soran sorulardan oluşuyordu, sınırları belgelemek hepsini cevaplar.
- **İki farklı doğru davranış, iki ayrı metrik.** *Atıflı ret*: "bu yok" diye **kaynak göstererek** cevaplamak (11 soru, altın etiketler kapsam chunk'larında, recall ile puanlanır, **susma başarısızlıktır**). *Susma*: korpusun ne belgelediği ne de inkâr ettiği sorular (4 tuzak: tahmin, maç planı, diziliş tespiti, antrenman reçetesi). Tek bir "reddetme oranı" ikincisini birincisinin regresyonu gibi puanlardı.
- **Atıflı rette iki başarısızlık ayrı sayılır:** susmak eşik kalibrasyonu sorunu, kapsam chunk'ı olmadan cevaplamak sıralama sorunu. `cited = not abstained and recall == 1`.
- **Boşalan tuzak türleri geri doldurulmadı.** 4 tuzak = bir tuzak 25 puan, rapor sayıyı oranın yanına basar. Alternatif, korpusun artık cevapladığı sorulara tuzak yazmaktı — Gün 11'in kaldırdığı kusurun aynısı. Doğrulayıcı kuralı "tür başına 4" → "toplamda en az 4"; her ret satırı `moved_from` ile hangi tuzağın yerine geçtiğini yazar.
- **Yeni `kb/` konusu migration gerektirir** ve bu bilinçli: 008'in `topic` check constraint'i kapsam notunu ingest'te reddetti, sessizce korpusu genişletmedi.
- **Ölçüm (54 chunk, `hybrid_rerank`):** recall@5 %94,0 (eşik açık) / %96,0 (kapalı), tuzak **4/4**, atıflı ret **5/11** — ama sıralama **10/11'de kapsam chunk'ını 1. sıraya** koyuyor (MRR 1,00). Altı başarısızlığın altısı da susma, yani kalibrasyon; tek metrik bunu "retrieval bulamıyor" diye okutur ve yanlış yerde düzeltme aratırdı.
- **Reranker da var-olma sorularında susmayı taşıyamıyor** (Gün 10'un kosinüs bulgusunun aynı biçimi): ret puanları 0,0008–0,9998, tuzak 0,0017–0,0631 — dört ret en yüksek tuzağın altında. 4/4 tuzağı reddedip 11/11 reti geçiren eşik **yok**, bu yüzden `config/rag.yaml` değiştirilmedi. Sebep yapısal: cross-encoder konu alakası puanlıyor, "belgelenmiş yokluk" ile "hiç belgelenmemiş" ona aynı görünüyor. Ayrımı yapacak yer pasajı okuyan üretim adımı → **Gün 13 ajanı**.

## LangGraph ajanı (Gün 13)
Gerekçe D-038. `run_agent(question, *, ctx, client, config)` → `AgentRun` (Pydantic). `src/football_ai/agents/{config,prompt,llm,tools,state,graph}.py`, parametreler `config/agent.yaml` (çalışma zamanı otoritesi). Komutlar: `make agent Q="..."`, `make agent-smoke`.
- **Altı araç: `sql_query`, `player_profile`, `similar_players`, `methodology_search` (Gün 13) + `xg_analysis`, `make_chart` (Gün 15).** Gün 13 son ikisini **kayda almadı**: kayıtlı ama "henüz yok" diye hata atan araç, modelin seçeceği ve kullanıcının bekleyeceği araçtır. Gün 15 `TOOLS` tuple'ına ekledi, döngüde başka hiçbir şey değişmedi.
- **Native tool calling** (`litellm.completion(tools=...)`), şemalar Pydantic modellerinden üretilir. **Argüman tipleri düz olmak zorunda:** `str | None` / iç içe model / union → JSON Schema'da `anyOf`/`$defs`, ve reddedilen şema tek argümanı değil tüm çağrıyı düşürür. Yokluk `""` veya `0`; varsayılanı handler koyar. **Şemanın istemediği argüman modelin yanlış yapamadığı argümandır.**
- **Üç düğüm: `plan` (modelle konuşan tek düğüm) → `act` (DB'ye dokunan tek düğüm) → `plan`; bütçe dolunca `halt`.** Ayrı tutmak döngüyü senaryolu istemciyle sıfır maliyetle test edilebilir yapıyor; Gün 21'in izleyeceği sınır da burası.
- **Bütçe tur sayar, çağrı değil** (`max_steps: 6`). Bir turda dört araç isteyen, bir araç isteyenin dört katı harcamıyor. **Bedeli ölçüldü:** `max_steps=1` tek başına aşılamıyor — model üç aracı tek turda isteyebiliyor ve bu bir tur. Adım sınırını sınamak için `max_calls_per_step` de düşürülmeli.
- **Adım sınırı durma, zorlanmış kapanış cevabı değil.** Döngüdeki modelden zorla alınan cevabın arkasında araç çıktısı yoktur. `status="step_limit"` + toplanan kanıt; API'de **409** (boş 200 asla cevap değil, ama bozulan bir şey de yok).
- **Araç hataları `ToolError` olarak modele okunabilir metin döner, istisna olarak kaçmaz.** Gün 12'nin "hata kodu sorunun kimin olduğunu söyler" disiplininin ajan içi karşılığı: "900 dakikanın altında" kullanıcıya sebep olarak ulaşmak zorunda. `QuotaExhausted` ve `ToolCallingUnsupported` istisna: koşuyu durdururlar (biri kendiliğinden geçer, diğeri model adı değiştirilmeli).
- **İsim çözme reddeder, seçmez.** Belirsiz isim aday listesiyle geri çevrilir; en çok dakika oynayan satıra çözmek yanlış oyuncunun sayılarını doğru adın altına koyar ve sonraki hiçbir kontrol yakalamaz. Tam ad eşleşmesi substring'i yener (`Rodri`, `Rodrigo` yüzünden belirsiz olmamalı).
- **Retrieval modu ve SQL satır limiti modele açılmaz.** `hybrid_rerank` config'de sabit: susmanın yalnız o modda güvenilir olduğu ölçüldü (D-035), modele `dense` seçtirmek o garantiyi hız için sessizce düşürme izni olur.
- **`json.dumps(default=str)` tuzağı:** Postgres `numeric` → `Decimal` → `"909"`. Modelin akıl yürüttüğü her sayım string olarak gidiyordu ve **hiçbir şey patlamadı** — model string'i de aynı rahatlıkla alıntılar. `Decimal` tam sayıysa `int`, değilse `float`.
- **Metodoloji sorgusu kullanıcının kendi kelimeleriyle, kendi dilinde geçirilir.** Ajan "Bu sistemde pres verisi var mı?"yı `methodology_search("pressure data")`'ya çevirdi: çevrilmiş sorgu **0,0544** (eşik 0,0753 → sustu), kullanıcının cümlesi **0,9278** (kapsam notu 2. sırada). Gün 11 beş sorgu biçiminde kalibre etti, **beşi de Türkçe**; çeviri hiç ölçülmemiş altıncı biçim. Düzeltme prompt'ta tek paragraf, retrieval kodunda sıfır değişiklik.
- **Duman kontrolü yapısal olmalı, kelime araması değil.** O akıcı "kayıt bulunmamaktadır" cevabı `must_contain: ["yok"]`'u geçiyordu. `must_cite`: bir `methodology_search` pasaj döndürmüş olmak zorunda. Gün 12'nin iki ayrı başarısızlık kuralı (susmak = kalibrasyon, kapsamsız cevap = sıralama) cevabın içinde kelime arayınca ikisi de kaçar.
- **`naming.py` paket köküne taşındı** (`football_ai.naming`): ajan onu import ettiğinde `api/__init__` → app → agents → naming döngüsü oluştu. Geriye uyum aliası bırakılmadı; ikinci import yolu sapan kopyadır.
- Ölçüm: duman koşusu **11/11** (ilk koşu 9/11), 150 sn, 285k+37k token. Tek araçlı sorular 5–18 sn, `methodology_search` içerenler 19–47 sn (reranker CPU).

## Rapor standardı (Gün 14)
Gerekçe D-039. `scouting_report(conn, player_id, comp, season, *, n_similar, weighting)` → `ScoutingReport` (Pydantic). `src/football_ai/scouting/{report,narrative,render}.py`. Komutlar: `make report PLAYER="..." [COMP=eng] [NARRATIVE=1]`.
- **İki katman: kanıt (kod kurar, veritabanından) + anlatı (model yazar, yalnız prose).** Anlatı şemasında **tek bir sayısal alan yok** (`summary`, `role`, `strengths[]`, `weaknesses[]`, `sample_comment`) — Gün 13'ün "şemanın istemediği argüman modelin yanlış yapamadığı argümandır" kuralının çıktı tarafı.
- **Zorunlu alanlar `model_validator` ile dayatılır, metin aramasıyla değil** (Gün 13'ün `must_contain` dersi): yüzdelik varsa grup n > 0 **ve** kapsam dolu; eşik altındaysa `sample_warning` zorunlu **ve** tüm yüzdelikler null (ikisi birlikte); benzer liste boşsa sebebi zorunlu; zorunlu benzerlik cümlesi birebir; sınırlamalar ve atıf boş olamaz. **Eksik rapor kurulamaz.**
- **Eşik altı oyuncu rapor alır, 422 almaz.** `/similar` reddeder, `/report` 200 döner. 1 723 oyuncunun 651'i için üretilemeyen şey standart değildir; reddetmek reddin sebebini açıklayan tek belgeyi siler.
- **Hiçbir bölüm sessizce boş kalmaz:** eksik benzerlik listesi sebebini (eşik altı / çürük vektör), uygulanamayan xG okuması nedenini taşır.
- **`unsupported_numbers()` anlatıdaki her sayıyı kanıt kümesine karşı tarar** ve ihlaller `narrative_unsupported_numbers`'da **ilan edilir**, markdown'da **anlatıdan önce** basılır. Yuvarlama serbest (0,55 → "0,6"), **küçük tam sayı muafiyeti yok** ("5 gol" işaretlenir). Türkçe virgül ve İngilizce nokta aynı belirteçte iki okuma olarak denenir — konvansiyonu tahmin etmek denetimi metnin diline bağımlı yapardı. Gün 17 bu alanı orana çevirecek.
- **Yorum metni varsayılan KAPALI** (`narrative=false`). Kanıt yarısı bedava ve deterministik: **API anahtarı gerektiren rapor standardı standart değildir** (ayrıca her görüntüleme bir LLM çağrısı olamaz).
- **Tanım, formül ve sınırlamalar sabit metin, `config/metrics.yaml`'dan** — metriği modelin kelimeleriyle açıklayan rapor o metriğin iki tanımına sahiptir. G−xG'nin ortalamaya dönüş notu da sabit: model her raporda yeniden ifade ederse tahmine dönüşür.
- **xG okuması radarın kategorilerinden bağımsız.** İlk gerçek rapor bunu yanlış yaptı: `shooting` yalnız AM/W/FW radarında olduğu için DM raporu "şut kaydı yok" yazdı — **yanlış cümle**, ve yanlış gerekçe eksik bölümden kötüdür çünkü okuyucu ona göre karar verir. Artık dört xG metriği `player_metrics`'ten doğrudan okunur; "uygulanamaz" yalnız kaleci veya gerçekten sıfır şut demek.
- **Render tek saf fonksiyon** (`render_markdown`): aynı rapor ekranda, `reports/scouting/`'de ve Gün 17'nin rubriğinde okunur; üç render üç standart demektir. Tanım sözlüğü radar dışı xG metriklerini de listeler.
- **`UNK` pozisyon grubu gerçek bir değerdir** (130 oyuncu-sezon) ve `POSITION_CATEGORIES[...]` doğrudan indekslemesi Gün 7'den beri bunların hepsinde `KeyError` atıyordu — yani `player_profile` ve `/players/{id}/profile` bozularak raporlamak yerine **500** veriyordu. `categories.radar_categories()` kullan, sözlüğü doğrudan indeksleme; bilinmeyen grup `discipline` hariç tüm kategorileri alır (tahmini bir role daraltmak, bilinmeyen şeyi biliniyor gibi göstermek olur).
- **Kabul kriteri hücre bazlı örneklemeyle ölçüldü, tek oyuncuyla değil:** her (pozisyon grubu × eşik üstü/altı) hücresinden 8 oyuncu = 17 hücre, 136 oyuncu-sezon. İlk koşu **%94,1** (8 `UNK` çökmesi), düzeltmeden sonra **136/136 = %100**, ort. 616 ms/rapor; 72 eşik altı oyuncunun 72'sinde uyarı + tüm yüzdelikler null. **Elle seçilen tek test oyuncusu bu kusuru yüzeye çıkarmazdı.**
- Ölçüm: Rodri (DM, 1 683 dk) 21 metrik + 5 benzer + 6 kalite kontrolü; Zito Luvumbo (FW, 385 dk) 19 metrik, tüm yüzdelikler null, uyarı iki yerde. Bir gerçek anlatı çağrısı: **0 desteklenmeyen sayı**.
- **Dil kuralı netleşti: log satırı ve istisna metni İngilizce, ekrana/rapora birebir basılan metin Türkçe.** `player_profile`'ın `sample_warning`'i ve possession notu bu yüzden Türkçeleştirildi (Türkçe raporun ortasındaki İngilizce cümle, yanındaki sayılara karşı da dikkatsizlik olarak okunur). `similarity.PlayerNotQualifiedError` hâlâ İngilizce — o bir istisna metni ve HTTP 422 detayı + ajan araç hatası olarak üç yere gidiyor.

## Şut bazlı xG (Gün 15)
Gerekçe D-040. `xg_analysis(conn, player_id, comp, season)` → `XgAnalysis` (Pydantic). `src/football_ai/scouting/{xg,shotmap}.py`. Komutlar: `make xg PLAYER="..." [COMP=eng]`, `make xg-audit`.
- **Projenin olay düzeyine ilk inişi.** Gün 4/7/14 sezon toplamlarından (`player_match_stats`) çalışıyordu; inmenin tek sebebi `G − xG`'nin **hata payının olmaması**. Rapor "bu fark büyük ölçüde şanstır" cümlesini her seferinde basıyordu ve arkasında hiçbir sayı yoktu — projenin başka hiçbir yerde yapmadığı türden iddia.
- **Simülasyon:** her penaltı dışı şut, olasılığı kendi xG'sine eşit **bağımsız Bernoulli** denemesi. Çıktı: ortalama, sd, %5/%50/%95 ve **`P(gol ≥ gerçekleşen)`**. Bağımsızlık varsayımı sınırlamalara yazılır (seken toplar bağımsız değil → gerçek uçlar biraz daha geniş).
- **±%1 kriteri sampler'ın özelliğidir, oyuncunun değil — ve sabit koşu sayısıyla karşılanamaz.** Bernoulli toplamının beklenen değeri tam `Σp`'dir, her sapma örnekleme hatasıdır; ama kriter **bağıl**, hata **mutlak**. 19 xG'lik santrfor 3 404 koşuda yakınsıyor, 0,034 xG'lik tek şutluk oyuncu **2,6 milyon** istiyor. Koşu sayısı varyanstan hesaplanır (3σ), sabitlenmez.
- **Tavan koşuda değil, çizimde (`MAX_DRAWS`).** İlk sürüm 200 000'de sabitti ve kriteri **sessizce** kaçırdı: `within_tolerance` tesadüfen `True` (%0,73 sapma, 1σ ≈ %1,2). Bir koşunun maliyeti çizdiği **şut** sayısıdır ve milyon koşu isteyen oyuncu tam da neredeyse hiç şutu olmayandır. Koşular **gol sayısı histogramına** biriktirilir (sonuç `[0, şut]` aralığında tam sayı → kayıpsız), bellek koşu sayısından bağımsız.
- **Penaltılar her npxG rakamının dışında; kendi kalesine goller şut değil.** 86 kendi kalesine golün **hepsinde `xg` NULL** ama `player_season_stats.shots` onları sayıyor (76 oyuncu-sezon; kaleci Bernd Leno'nun "1 şutu"). Hariç tutulur ve fark `own_goals_excluded` + mutabakat notunda **ilan edilir**. Gün 4'ün `npxg_per_shot` paydası **değiştirilmedi** — geriye dönük değişiklik Gün 6'nın altın setini ilgisiz bir sebeple kaydırırdı.
- **xG'si olmayan 56 penaltı dışı şut** şut sayısına girer, npxG toplamına girmez ("bilmiyoruz" ≠ "sıfır ettiydi"); sayısı `shots_without_xg`'de.
- **Mutabakat bir alan, varsayım değil.** Şut olayları ile `player_season` toplamları aynı npxG'yi vermek zorunda; birini sessizce seçmek tek isme sahip iki tanım demekti.
- **Şut haritasında koordinat dönüşümü yok** — OpenPlay 0–100 ve her takım x=100'e hücum ediyor, bu tam olarak mplsoccer'ın `opta` sahası. Metreye çevirmek ya da örneklerde sık geçen `statsbomb` sahasını seçmek her şutu yanlış yere koyar **ve bu hata sayılarda görünmez, yalnız sahada görünür**. "Hücum yönü doğru" iki kontrol edilebilir olguya iner: saha 0–100 olan, x=100 dikey yarı sahanın üst kenarı. (Sezon ortalaması x = 85,3.)
- İşaretçi boyutu xG; gol dolu, kaçan boş (yalnız renk kırmızı-yeşil renk körlüğünde başarısız olur). **Penaltı sabit boyutta ve altta**: penaltının xG'si sabittir, boyutlamak bilgi taşımaz ve spot üstündeki 0,76 yığını açık oyun şutlarını gömer.
- **API şutları veri döndürür, PNG değil.** `/players/{id}/xg` şut listesini verir, Streamlit çizer (Gün 12'nin radar için kurduğu yön). `/shotmap.png` çizim kurallarını transportun arkasına koyardı. 422 yok: bunlar gerçekten atılmış şutların toplamı, Gün 8'in reddettiği az örneklemli per-90 oranı değil.
- Ölçüm (canlı uvicorn, HTTP dahil): `/players/{id}/xg` **67 ms** (Haaland, 126 şut); simülasyon raporu 461 ms'e çıkardı (Gün 14'te 616 ms'ti, aynı mertebede).
- **Raporun xG bölümü artık simülasyonu taşıyor** ve `evidence_numbers()` simülasyon sayılarını kapsıyor — yoksa anlatı denetleyicisi raporun kendi çıktısını "desteklenmeyen sayı" diye işaretlerdi.
- **Ajanın iki boş slotu doldu:** `xg_analysis`, `make_chart`. `make_chart` **sonucu cevap olmayan tek araç** — bir dosya yolu döner, model görüntüyü göremez, ve hem araç çıktısı hem prompt bunu açıkça söyler. `xg_analysis` **şut listesini döndürmez**: 122 satır koordinat karakter bütçesini yer, modele lazım olan hesaplayamayacağı şeydir (dağılım).
- **Duman koşusu 13/13, ama ilk koşu 11/13'tü ve düşen vakalardan biri benim yaptığım gerilemeydi.** `sub_threshold_player` (Gün 13'te geçiyordu) `similar_players` yerine `player_profile` çağırdı. **İzole edildi:** Gün 13 prompt + Gün 15'in altı aracı hâlâ `similar_players` seçiyor, yani sebep **ek araç şemaları değil prompt'a eklediğim paragraflar**. Cevap yine de doğruydu (profil `min_minutes_threshold` ve uyarıyı taşıyor, sayı uydurulmadı) — bozulan **yol**du. Benchmark değil prompt düzeltildi, gerekçe testten bağımsız: 900 dakika reddi Gün 8'in tek kaynaklı ölçülmüş cümlesidir, profilden varmak modelin kuralı her seferinde yeniden ifade etmesi demektir (D-039'un metrik tanımı kuralı). Eklenen satır: **"soruyu sahiplenen aracı kullan, cevap verdirilebilecek olanı değil."** Doğrulama 5/5.
- **İkinci düşen vaka kod değil makine, ve teşhis ölçümle doğrulandı.** `methodology_search` `OSError 1455` veriyordu (Windows sayfa dosyası çok küçük) — torch bge-m3 + reranker'ı yükleyemiyor. **Boş disk alanı sayfa dosyası değil:** C:'de 72,5 GB boştu ama `pagefile.sys` 4,32 GB'da duruyordu, commit tavanı 20 GB, anlık commit boşluğu **2,7 GB**. Tabloda en çok şeyi anlatan sayı `PeakUsage = 1,63 GB`: dosya hiç büyümedi, çünkü hata kademeli bellek basıncı değil **tek ve büyük bir rezervasyon**; "sistem tarafından yönetilen" mod yetişmeden reddediyor. Açık alt sınır (16 GB / tavan 32 GB) verilince commit boşluğu 18,4 GB oldu, `make test-db` **tek süreçte** bitti ve vaka geçti. Bir şey zaten doğru çalışıyordu: araç hatası okunabilir mesaja dönüştü, döngü durmadı, ve `must_cite` atıfsız cevabı yakaladı.
- **Düzeltilmiş prompt iki yeni davranış getirdi, ikisi de geçti:** `profile_qualified` artık `player_profile` yanında `xg_analysis`'i de çağırıyor (yönlendirme satırı "bitiricilik sorusu xg_analysis'e gider" diyor), `out_of_scope_season` ise kapsam dışı sezonu modelin hafızasından reddetmek yerine `sql_query`'ye sorup boş sonuçla reddediyor.
- **Maliyet tahmini %30 şaşırdı:** $0,22 dedim, $0,263 çıktı (495 942 + 45 644 token). Sebep: iki tur koşan vakada önceki araç çıktısı prompt'a yeniden yazılıyor.
- Ölçüm (`make xg-audit`, 1 425 oyuncu-sezon): ±%1 içinde **1 425/1 425**, yakınsayan **1 425/1 425**, en kötü sapma **%0,936** (Dodô), mutabakatsız **0**, **33,9 sn**, **$0**.

## Ajan değerlendirmesi (Gün 16)
Gerekçe D-041. `evals/agent/tasks.yaml` (30 görev, 8 kategori) + `src/football_ai/evals/agent/{goldset,judge,runner,report,tracking}.py` + `src/football_ai/{numbers,pricing,tracing}.py`. Komutlar: `make eval-agent [ARGS="--regrade|--force|--only ...|--category ..."]`, `make eval-agent-gold` (LLM yok, CI'a uygun).
- **Üç boyut ayrı puanlanır, biri kapı dışıdır:** `tool_choice` (iz'den), `task_success` (cevabın taşıdıkları), `grounding` (cevaptaki her sayı bir araç çıktısında var mı). Grounding **raporlu, eşiksiz** — planda sayısı olmayan ölçüme eşik koymak kriteri uydurmaktır; orana çevirecek gün Gün 17.
- **Koşu ve puanlama ayrı süreç.** Her `AgentRun` `reports/agent_eval/runs/<model>/<görev>.json`'a yazılır (git'e girmez), `--regrade` modeli hiç çağırmaz. Gün 6 (%66,7→%80,6 hakemi düzelterek) ve Gün 11 (8/12→10/12 sistemde sıfır değişiklikle) bu projenin en büyük kazançlarının benchmark'tan geldiğini ölçtü; **bugün de ilk puanlama 28/30 verdi ve üç kusur $0'a düzeltildi.**
- **Beklenen her olgu bir sorgudur, oyuncu adları dahil.** Çürümüş referans "model yanlış" diye raporlanır (Gün 6). `contains` yalnız **kurallar** için (zorunlu benzerlik cümlesi gibi), olgular için asla.
- **Referans, yargıladığı şeyin ikinci uygulaması olamaz.** Rodri'nin en benzerini SQL'de sıralayan ilk taslak **Locatelli'yi 0,729** ile birinci yaptı, `similar_players` **Pedri'yi 0,619** ile döndürüyor (`role` sorgu anında, karekök düzeltmesiyle). Popülasyonu saymak serbest, **sıralamak yasak** — bir test `<=>` ve `.vec` geçen referansı reddediyor.
- **Hakem düzeltmesi başarısızlığı gördükten sonra yapılıyorsa gerekçesi o başarısızlıktan bağımsız olmak zorunda.** Üçü öyleydi: **kesme yuvarlama kadar meşru** (araç 28,235294 döndü, model "%28,23" yazdı; 0,55→"0,6"yı kabul edip bunu reddetmek aritmetik stil denetlemek olur); **sezon etiketi nicelik değil** ("2026/27 için tahmin yapamam" doğru cevabında `27` dayanaksız işaretlenmişti); **sıfır olgusunun rakamı yok** ("şut girişiminde bulunmamıştır" tam bir cevap) ve **kelime listesi davranışı ölçmez** (`sim-03` reddi kusursuz aktardı ama "şart koşmaktadır" yazdı, benim listemde "eşik" vardı → kriter artık eşiğin kendisi, veritabanından).
- **Token sayacı hatası Gün 13'ten beri duruyordu ve Gün 15'in maliyet rakamını geçersiz kılıyor.** `run_agent` her koşuya istemcinin **kümülatif** sayacını yazıyordu; bir suite tek istemci paylaştığı için 30 koşunun toplamı **üçgensel** oluyor. Teşhisi veren şey testi değil **desen**di: token sayıları görev sırasıyla monoton artıyordu ve hiç araç çağırmayan `ref-03` en yüksekti. İlk rapor **$1,2376** (2 407 282 token) yazdı; gerçek **$0,0816** (155 293 token). Gün 15'in `$0,286`'sı da aynı hatadan — `AgentRun` artık koşunun **kendi deltasını** taşıyor, regresyon testi var.
- **Kendi tahminim 10 kat şaştı çünkü Gün 15'in yanlış rakamından türetilmişti** ($0,66 dedim). Zincir: yanlış tahmin ← yanlış ölçüm ← sayaç hatası.
- **Kalan tek açık rapor edildi, prompt'a dokunulmadı.** `route-01` (belirsiz "Silva") iki koşuda iki yol izledi: `player_profile` (isim çözücü aday listesiyle reddeder) ve `sql_query` (adayları kendisi listeler). Kullanıcıya giden cevap ikisinde de doğru; `tool_choice` ikincisinde düşüyor çünkü soruyu **sahiplenen** araç profildir. Gün 15 benzer sapmada prompt'u düzeltmişti ama orada gerekçe testten bağımsızdı **ve** doğrulama koşusu vardı; burada **n=2 ve iki yön** var — iki gözlemden birinin dönmesi prompt hakkında kanıt değildir.
- **Langfuse üç değerli:** `off` / `on` / `unavailable` (anahtar var, paket yok). Boolean üçüncüyü birinciden ayırt edemez ve düzeltilmesi gereken odur — izlediğini sanırken sessizce hiçbir şey göndermeyen koşunun eksik verisi ajana yazılır (Gün 5'in düşürülen parametre duruşu). Panolar Gün 21.
- **Fiyat tablosu tek yerde** (`football_ai.pricing`): Gün 6 ve Gün 16 aynı tabloyu okuyor, yoksa aynı modelin iki raporda iki maliyeti olur.
- **Sayı okuma tek yerde** (`football_ai.numbers`): Gün 14 anlatıyı rapor kanıtına, Gün 16 cevabı araç çıktısına karşı aynı mantıkla denetliyor; ikinci kopya sapan kopyadır (Gün 13'ün `naming.py` dersi).
- Ölçüm: **araç seçimi %96,7 (29/30, eşik %85)**, **görev başarısı %100 (30/30, eşik %70)**, grounding %100; tur ort. 0,97 (bütçe 6, adım sınırı 0), süre ortanca 12,9 sn / p95 43,7 sn / en yavaş 98,0 sn (reranker CPU), **$0,0816**.

## Durum
- [x] Gün 0: plan onaylandı
- [x] Gün 1: OpenPlay doğrulama — 3 ligde tüm kontroller `pass`
- [x] Gün 2: PostgreSQL + pgvector, idempotent ETL — satır sayıları kaynakla birebir
- [x] Gün 3: position_map + season/per-90 view'ları — per-90 OpenPlay ile farkı 0
- [x] Gün 4: `config/metrics.yaml` (38 metrik) + yüzdelikler — 10 elle kontrol doğru, 182 test yeşil
- [x] Gün 5: güvenli text-to-SQL — 36 saldırgan vakada zararlı sorgu 0, uçtan uca çalışıyor
- [x] Gün 6: 40 soruluk benchmark + `make eval-sql` + CI — **%91,7 (33/36), eşik %70**; `gemini-3.8-flash`, 112 sn, 0 altyapı hatası, $0,23. 394 birim + 124 db testi yeşil, gold set 36/36. Yol: %66,7 → %80,6 (hakemde 3 kusur) → %86,1 (model 3.6→3.8, fiyat aynı) → %91,7 (prompt'ta 3 açık). **En büyük kazanç benchmark'ı düzeltmekten geldi, modelden değil.** Onarım döngüsü: 40/40 ilk denemede, onarım hiç çalışmadı.
- [x] Gün 7: `player_profile()` + pozisyona özel radar — profil ~328 ms (<1 sn), 900dk altı oyuncu dahil her satırda dakika/pozisyon/kapsam dolu. 406 birim + 130 db testi yeşil.
- [x] Gün 8: `similar_players()` + pgvector + 3 ağırlıklandırma — sorgu <200 ms, 1072 oyuncu × 3 = 3216 vektör. **Pozisyon tutarlılığı %70.7 (`role`), hedef %90'ın altında.** Yol: %68.9 → %70.7, rol betimleyicileri eklenerek. **Hedefin tutmamasının nedeni ölçüldü, tahmin edilmedi:** (1) etiket gürültüsü hipotezi *reddedildi* — `position_share >= 0.8`'e kısıtlamak yalnızca %70.5 veriyor ve DM düşüyor; (2) asıl eksik mekânsal boyuttu, eklendi; (3) kalan açık yapısal — DM/CM/AM tek derinlik ekseninde sıralı, CM her iki taraftan komşu topluyor (%21 AM, %28 DM). **Ayrık roller %96 (CB, FB), süreklilikler ~%50 — ve bu doğru davranış.** 433 birim + 159 db testi yeşil. 10 sorgu elle incelendi, kaleci dahil.
- [x] Gün 9: `kb/` korpusu (22 not: 8 metrik kategorisi + 9 proje metodolojisi + 5 veri sözlüğü) + başlık bazlı chunker + bge-m3 (dense, lokal) + `make ingest-kb` — **50 chunk** (hedef ≥25), `duplicates_skipped=0`, `count(*) = count(distinct content_hash) = 50`, her satırda source/title/topic dolu. İkinci çalıştırma aynı sayıyı veriyor (idempotent). 446 birim + 163 db testi yeşil. Retrieval (hibrit arama, RRF, reranker) Gün 10'a bırakıldı.
- [x] Gün 10: `methodology_search()` + hibrit arama (dense + Postgres full-text) + RRF + `bge-reranker-v2-m3` + ölçülmüş susma — **her pasajda atıf** (şemada `not null`), **korpus dışı 10/10 susma** (`hybrid_rerank`). **Kosinüs susmayı taşıyamıyor** (dağılımlar örtüşüyor: iki kapsanan soru üç kapsanmayanın altında), reranker'ın aralığı 0,1266 ve **13/13** korpus dışı soruyu reddediyor, 0 yanlış ret — susmanın yalnız `hybrid_rerank`'te güvenilir olmasının ve onun varsayılan mod olmasının ölçülmüş gerekçesi. **İki hata gerçek çıktıya bakılarak bulundu:** çift sigmoid (alakasız her pasaj tam 0,500 = `sigmoid(0)`) ve leksik VE semantiği (bir soru kelimesi tüm leksik listeyi düşürüyordu — hibrit sessizce "dense + süs" olmuştu). Düzeltme sonrası aynı sorgu çifti 0,973 / 0,000. Gecikme: dense/hybrid 0,32 sn, `hybrid_rerank` ort. 14,2 sn. 484 birim + 179 db testi yeşil. **İnceleme üç şey daha yakaladı:** `ingest()`'in commit etmesi `make test-db`'yi korpus yok edici yapıyordu, reranker ölçeğini değerlerden tahmin etmek puanı batch'e bağımlı kılıyordu, ve 0,0231'lik kosinüs aralığı kalibrasyon setinin biçim körlüğünden doğan bir yapıntıydı.
- [x] Gün 12: FastAPI (6 uç) + Streamlit oyuncu sayfası + uçtan uca testler — profil 610 ms, benzerlik 253 ms, `/sql` gerçek modelle 28,9 sn. **634 birim + 201 db testi yeşil.** İki gerçek bulgu: (1) API'yi `comp="Premier League"`, `season="2025/26"` varsayarak yazdım, veri `eng`/`2526` saklıyor — uçtan uca test yakaladı, aksi halde var olan oyuncuya 404 dönerdi; çeviri artık `football_ai/naming.py`'de bir kez (Gün 13'te import döngüsü yüzünden paket köküne taşındı) ve belirsizi reddediyor. (2) **Kapsam notu (`kb/scope-and-limitations.md`) 12 tuzağın 9'unu cevaplanabilir yaptı** — tuzak seti tanımı gereği korpusun sınırlarını soruyordu. Ölçüm ikiye bölündü: **atıflı ret** (11 soru, kaynak göstererek "bu yok", susma başarısızlık) ve **susma** (4 tuzak, hiç iddia edilmemiş yetenekler). recall@5 %94,0 · tuzak 4/4 · atıflı ret 5/11 ama sıralama 10/11'de doğru chunk'ı 1. sıraya koyuyor; altı başarısızlık da susma. **Eşik düşürmek çözüm değil ve ölçüldü:** ret ve tuzak puan dağılımları örtüşüyor, ayırt edici eşik yok → ayrım Gün 13 ajanının işi.
- [x] Gün 11: 50 soruluk altın set + 12 tuzak + 3 mod × eşik açık/kapalı ablation + MLflow — **recall@5 %94,0 (eşik %85), tuzak reddetme 10/12 = %83,3 (eşik %80)**, 372 sorgu, **maliyet $0**. **Eşleştirilmiş koşular kendilerini ödedi:** reranker eşik açıkken en kötü recall'a (%94) *görünüyor*, kapalıyken en iyisine sahip (%98, MRR 0,947) — aradaki 4 puan yanlış susma ve iki vakanın ikisi de `paraphrase`; tek koşu sonucu tersinden okurdu. **Retrieval bu ölçekte maliyet optimizasyonu:** reranker'a 10/20/50 aday (korpusun tamamı dahil) aynı sayıyı veriyor, yalnız süre 797/931/2773 sn; full-text de ölçülebilir katkı vermiyor (hybrid %96 = dense %96). **En büyük düzeltme yine benchmark'ta:** tuzak 8/12 → 10/12, dört yanlış yazılmış tuzağı düzelterek, sistemde tek satır değişmeden — kural: tuzak bir şeyin *var olup olmadığını* sormalı, *nasıl çalıştığını* değil. 545 birim + 187 db testi yeşil, gold set ilk koşuda bulgusuz.
- [x] Gün 13: LangGraph ajanı — 3 düğüm (`plan`/`act`/`halt`), native tool calling, 4 araç, 6 turluk bütçe + `POST /agent` + Streamlit ajan sekmesi. **Duman koşusu 11/11** (ilk koşu 9/11), 150 sn, 285k+37k token, araç seçimi 11/11 doğru. **715 birim + 221 db testi yeşil.** Leaderboard cevabındaki 5 oyuncu gol/dakika/maç ile veritabanıyla birebir doğrulandı. **İki gerçek bulgu, ikisi de düzeltildi:** (1) **Ajan metodoloji sorgusunu İngilizce'ye çeviriyordu ve bu susmaya yol açıyordu** — `"pressure data"` 0,0544 (eşik 0,0753 → sustu) vs kullanıcının `"pres verisi var mı?"` cümlesi 0,9278; korpus pres verisinin olmadığını yazıyor, ajan ise "kayıt bulunamadı" diyordu, yani Gün 12'nin devrettiği ayrımı ters yapıyordu. Düzeltme prompt'ta tek paragraf, retrieval kodunda sıfır değişiklik. (2) O akıcı yanlış cevap `must_contain: ["yok"]` kontrolünü geçiyordu; kontrol yapısala çevrildi (`must_cite` = retrieval pasaj döndürmüş olmalı). **Gün 12'nin açık bıraktığı atıflı ret artık çalışıyor ve ölçüldü:** ajan kapsam notunu adıyla anarak reddediyor. Üçüncü bulgu sessizdi: `json.dumps(default=str)` `Decimal`'leri string yapıyordu, modelin her sayımı `"909"` olarak gidiyordu ve hiçbir şey patlamıyordu.
- [x] Gün 14: `ScoutingReport` + markdown render + `GET /players/{id}/report` + Streamlit "Rapor" sekmesi + `make report` — **zorunlu alanlar şema doğrulayıcısı, eksik rapor kurulamıyor**; eşik altı oyuncu (385 dk) tam rapor alıyor, tüm yüzdelikler null, uyarı başlıkta ve sınırlamalarda, benzerlik bölümü sebebiyle boş. **757 birim + 238 db testi yeşil.** Kabul kriteri hücre bazlı örneklemle ölçüldü (17 hücre × 8 oyuncu = 136 oyuncu-sezon): ilk koşu **%94,1**, düzeltmeden sonra **136/136 = %100**, ort. 616 ms/rapor. "LLM sayı üretmez" ölçülebilir hale geldi: anlatı şemasında sayısal alan yok, prose'daki her sayı kanıt kümesine karşı taranıyor ve ihlaller raporun kendi alanında ilan ediliyor (gerçek çağrıda **0 desteklenmeyen sayı**). **Gerçek bulgu ilk raporda ve yanlış bir cümleydi, eksik bir bölüm değil:** Rodri'nin xG bölümü "şut kaydı yok" yazdı; sebep DM radarında `shooting` kategorisinin olmaması, oyuncunun şut atmaması değil — gol atan bir ön libero için düpedüz yalan olurdu. xG okuması artık radardan bağımsız okunuyor. **İkinci bulgu Gün 7'den beri duruyordu ve onu bulan şey örnekleme yöntemiydi:** `position_group='UNK'` olan 130 oyuncuda `POSITION_CATEGORIES[...]` `KeyError` atıyor, yani `player_profile` ve `/profile` ucu 500 veriyordu — elle seçilen tek test oyuncusu bunu göstermezdi.
- [x] Gün 15: `xg_analysis()` + şut haritası + ajanın son iki aracı + `GET /players/{id}/xg` + Streamlit "xG" sekmesi + `make xg` / `make xg-audit` — **1 425/1 425 oyuncu-sezonda simülasyon ortalaması xG toplamının ±%1'i içinde**, en kötü sapma %0,936, mutabakatsız 0, 33,9 sn, **$0**. Duman koşusu **13/13**, 205 sn, 518 787 + 52 167 token, **$0,286**. Kabul kriteri tek oyuncuyla değil **şutu olan tüm popülasyonla** ölçüldü ve asıl bulgu oradan geldi: **±%1 bağıl bir hedef, hata ise mutlak** — 19 xG'lik santrfor 3 404 koşuda yakınsıyor, 0,034 xG'lik tek şutluk oyuncu 2,6 milyon istiyor. İlk sürüm koşuyu 200 000'de sabitledi ve kriteri **sessizce** kaçırdı (`within_tolerance` tesadüfen `True`, %0,73 sapma vs 1σ ≈ %1,2). Yanlış knob'du: bir koşunun maliyeti çizdiği şut sayısıdır, tavan çizime taşındı ve koşular gol histogramına biriktirildi. **İkinci bulgu veriden:** 86 kendi kalesine golün hepsinde `xg` NULL ama `player_season_stats.shots` onları sayıyor (76 oyuncu-sezon, kaleci Bernd Leno'nun "1 şutu") — hariç tutuldu ve fark mutabakat alanında ilan edildi, Gün 4'ün paydası geriye dönük değiştirilmedi. **Simülasyonun ne eklediği Rodri'de görünüyor:** `G − xG = −0,59` tek başına "eksik bitirici" diye okunur, `P(≥1 gol) = %83,0` ise attığı tek golün bu şut setinin tipik sonucu olduğunu söylüyor. Şut haritasında **koordinat dönüşümü yok** (OpenPlay 0–100 = mplsoccer `opta`), "hücum yönü doğru" iki test edilebilir olguya indi. **797 birim + 263 veritabanı testi yeşil** (261 demiştim; o sayı bellek tavanı yüzünden dosya dosya koşturmaktan geliyordu, tek süreçte gerçek sayı 263).
- [x] Gün 16: 30 görevlik ajan benchmark'ı + `make eval-agent` + MLflow + opsiyonel Langfuse — **araç seçimi %96,7 (29/30, eşik %85), görev başarısı %100 (30/30, eşik %70)**, grounding %100, tur ort. 0,97, süre ortanca 12,9 sn / p95 43,7 sn, **$0,0816**. 848 birim + 265 veritabanı testi yeşil. **Üç boyut ayrı puanlanıyor** ve grounding kasıtlı olarak kapı dışında (planda sayısı yok → Gün 17). **Koşu ve puanlama ayrıldı:** ilk puanlama 28/30 verdi, dört bulgunun **üçü hakem kusuruydu** ve düzeltmeleri önbellekten **$0**'a yeniden puanlandı — Gün 6 ve Gün 11'in "en büyük kazanç benchmark'ı düzeltmekten gelir" dersinin altyapıya dönmüş hali. **Asıl bulgu bir sayma hatası:** `run_agent` her koşuya istemcinin kümülatif token sayacını yazıyordu, yani 30 koşunun toplamı üçgensel — ilk rapor **$1,2376** yazdı, gerçek **$0,0816**, ve bu **Gün 15'in $0,286'sını da geçersiz kılıyor**. Teşhisi veren şey bir test değil, token sayılarının görev sırasıyla monoton artması ve hiç araç çağırmayan `ref-03`'ün en yüksek olmasıydı. Kalan tek açık (`route-01`, belirsiz "Silva") iki koşuda iki yol izledi; **n=2 ve iki yön** olduğu için rapor edildi, prompt düzeltilmedi.
