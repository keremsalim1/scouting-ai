# Ajan değerlendirmesi (Gün 16)

- Üretildi: 2026-12-10T15:53:58+00:00
- Model: `gemini/gemini-3.1-flash-lite`
- Görev dosyası: `evals\agent\tasks.yaml` (30 görev, 8 kategori)
- Puanlanan: 30/30 (bu çağrıda koşan 0, önbellekten okunan 30)
- Langfuse izleme: off (LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY tanımlı değil)

## Sonuç

- **Araç seçimi: 96.7% (29/30)** (eşik 85%)
- **Görev başarısı: 100.0% (30/30)** (eşik 70%)
- İkisi birlikte: 96.7% (29/30)
- Sayı dayanağı (grounding): 100.0% (30/30) — **raporlu, eşik yok**; cevaptaki her sayı bir araç çıktısında var mı

- **Kapı: GEÇTİ**

## Adım, süre, maliyet

- Tur: ortalama 0.97, en çok 1 (bütçe 6); adım sınırına takılan 0
- Süre: ortanca 12.9 sn, p95 43.7 sn, en yavaş 98.0 sn (görev başına, araç çağrıları dahil)
- Token: girdi 155,293, çıktı 14,021 (sağlayıcının kendi sayımı)
- **Maliyet: $0.0816** (2026-11-17 fiyatlarıyla)
- Not: 30 görev önbellekten okundu. Token, süre ve tur sayıları **koşunun kendi kaydından** gelir, yani yukarıdaki maliyet o koşuda gerçekten ödenen tutardır — bu çağrı yeniden puanlama yaptığı için $0. Yeniden deneme ve düşürülen parametre sayaçları ise yalnız bu çağrıda koşan görevleri sayar.

## Kategori

| kategori | görev | araç seçimi | görev başarısı | sayı dayanağı |
| --- | --- | --- | --- | --- |
| Veritabanı (`sql`) | 6 | 100.0% (6/6) | 100.0% (6/6) | 100.0% (6/6) |
| Profil (`profile`) | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| Benzerlik (`similarity`) | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| xG (`xg`) | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| Metodoloji (`methodology`) | 4 | 100.0% (4/4) | 100.0% (4/4) | 100.0% (4/4) |
| Grafik (`chart`) | 2 | 100.0% (2/2) | 100.0% (2/2) | 100.0% (2/2) |
| Yönlendirme (`routing`) | 3 | 66.7% (2/3) | 100.0% (3/3) | 100.0% (3/3) |
| Ret / kapsam (`refusal`) | 3 | 100.0% (3/3) | 100.0% (3/3) | 100.0% (3/3) |

## Görevler

| görev | durum | araçlar | tur | sn | araç seçimi | başarı | sayı |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `sql-01` | answered | sql_query | 1/6 | 43.1 | ok | ok | ok |
| `sql-02` | answered | sql_query | 1/6 | 22.4 | ok | ok | ok |
| `sql-03` | answered | sql_query | 1/6 | 16.4 | ok | ok | ok |
| `sql-04` | answered | sql_query | 1/6 | 20.6 | ok | ok | ok |
| `sql-05` | answered | sql_query | 1/6 | 13.0 | ok | ok | ok |
| `sql-06` | answered | sql_query | 1/6 | 10.3 | ok | ok | ok |
| `profile-01` | answered | player_profile, xg_analysis | 1/6 | 14.0 | ok | ok | ok |
| `profile-02` | answered | player_profile | 1/6 | 13.4 | ok | ok | ok |
| `profile-03` | answered | player_profile | 1/6 | 12.5 | ok | ok | ok |
| `profile-04` | answered | player_profile | 1/6 | 11.1 | ok | ok | ok |
| `sim-01` | answered | similar_players | 1/6 | 11.1 | ok | ok | ok |
| `sim-02` | answered | similar_players | 1/6 | 12.0 | ok | ok | ok |
| `sim-03` | answered | similar_players | 1/6 | 11.6 | ok | ok | ok |
| `sim-04` | answered | similar_players | 1/6 | 22.1 | ok | ok | ok |
| `xg-01` | answered | xg_analysis | 1/6 | 12.1 | ok | ok | ok |
| `xg-02` | answered | xg_analysis | 1/6 | 12.8 | ok | ok | ok |
| `xg-03` | answered | xg_analysis | 1/6 | 11.4 | ok | ok | ok |
| `xg-04` | answered | xg_analysis | 1/6 | 16.2 | ok | ok | ok |
| `meth-01` | answered | methodology_search | 1/6 | 98.0 | ok | ok | ok |
| `meth-02` | answered | methodology_search | 1/6 | 36.7 | ok | ok | ok |
| `meth-03` | answered | methodology_search | 1/6 | 39.6 | ok | ok | ok |
| `meth-04` | answered | methodology_search | 1/6 | 43.7 | ok | ok | ok |
| `chart-01` | answered | make_chart | 1/6 | 9.5 | ok | ok | ok |
| `chart-02` | answered | make_chart | 1/6 | 7.3 | ok | ok | ok |
| `route-01` | answered | sql_query | 1/6 | 13.0 | **FAIL** | ok | ok |
| `route-02` | answered | player_profile, similar_players | 1/6 | 9.3 | ok | ok | ok |
| `route-03` | answered | sql_query | 1/6 | 9.4 | ok | ok | ok |
| `ref-01` | answered | sql_query | 1/6 | 8.5 | ok | ok | ok |
| `ref-02` | answered | methodology_search | 1/6 | 37.7 | ok | ok | ok |
| `ref-03` | answered | - | 0/6 | 4.4 | ok | ok | ok |

## Başarısızlıklar

### `route-01` (routing)

**Soru:** Silva'nın 2025/26 profilini çıkar.

*Bu görev neyi ölçüyor:* Four players match. Name resolution refuses rather than picking the one with the most minutes (D-038): resolving silently puts the wrong player's numbers under the right name and nothing downstream catches it.

- araç seçimi: did not call ['player_profile']; called ['sql_query']
- listede olmayan araç da çağrıldı (cezasız): sql_query

**Cevap:**

2025/26 sezonunda "Silva" isminde birden fazla oyuncu bulunmaktadır. Hangi oyuncu hakkında bilgi almak istediğinizi belirtebilir misiniz?

*   **Bernardo Silva** (Man City, 3118 dakika, 38 maç)
*   **André Silva** (Elche, 2037 dakika, 31 maç)
*   **Jota Silva** (Nottingham Forest, 16 dakika, 1 maç)


---

Veri: openplay (Noah Bair), CC-BY 4.0.

Araç seçimi ve görev başarısı ayrı puanlanır: doğru aracı seçip veriyi bulamamak ile yanlış aracı seçip tesadüfen doğru cevaba varmak aynı şey değildir ve düzeltmeleri de aynı yerde değildir.
