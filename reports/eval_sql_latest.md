# Text-to-SQL değerlendirmesi

Üretildi: 2026-12-14 01:49 UTC

Hakem sonuç kümesi eşitliğidir: model referanstan farklı SQL yazdıysa ve satırlar aynıysa cevap doğrudur. Yüzdelik ve grup büyüklüğü gibi zorunlu kolonlar ile yasak yapılar ayrı boyutlarda puanlanır.

## gemini/gemini-3.8-flash

- Koşu: `20261214T014857Z-gemini-3.8-flash` (36 sn)
- **Doğruluk: %78.6** (11/14 puanlanabilir soru, toplam 15)
- Eşik %70.0: geçti
- Paydadan düşenler: 1 (cevaplanamaz 1, altyapı hatası 0, bozuk referans 0)
- Token: girdi 94,204, çıktı 824 (sağlayıcının kendi sayımı) · **$0.0737** (2026-11-17 fiyatlarıyla)

> Sağlayıcı şu parametreleri reddetti: temperature. Koşular bu yüzden tam deterministik değil; başka bir koşuyla karşılaştırırken bunu hesaba kat.

### Kategoriler

| Kategori | n | doğru | çalıştı | zorunlu kolon | yasak yapı |
| --- | --- | --- | --- | --- | --- |
| totals | 2 | %100.0 | 2/2 | 2/2 | 2/2 |
| rates | 2 | %100.0 | 2/2 | 2/2 | 2/2 |
| percentiles | 2 | %50.0 | 2/2 | 2/2 | 2/2 |
| transfers | 2 | %100.0 | 2/2 | 1/2 | 2/2 |
| teams | 2 | %50.0 | 2/2 | 2/2 | 2/2 |
| match_detail | 2 | %50.0 | 2/2 | 2/2 | 2/2 |
| filters | 2 | %100.0 | 2/2 | 2/2 | 2/2 |
| unanswerable | 1 | n/a | 1/1 | 1/1 | 1/1 |

### Onarım döngüsü

- İlk denemede geçen: 15
- Onarımla düzelen: 0
- Onarımdan sonra da reddedilen: 0

### Soru soru inceleme

#### `percentiles-01` (percentiles)

Soru: La Liga forvetleri arasında npxG/90 yüzdeliği en yüksek 8 oyuncu

Neden: row count: expected 8, got 0

```sql
SELECT player, teams, minutes_played, value AS npxg_per90, percentile, comparison_group_size FROM football.player_metrics WHERE metric = 'npxg_per90' AND comp = 'esp' AND position_group = 'CF' AND percentile IS NOT NULL ORDER BY percentile DESC LIMIT 8
```

Beklenen (referans):
  - Robert Lewandowski | 99.10714285714286
  - Kylian Mbappé | 97.32142857142857
  - Georges Mikautadze | 95.53571428571429
  - Ferran Torres | 93.75
  - Carlos Espí | 91.96428571428571

Gelen (model):
_(satır yok)_

#### `transfers-01` (transfers)

Soru: Sezon içinde kulüp değiştiren oyuncular arasında toplam golü en yüksek 10 oyuncu

Neden: missing required column(s): clubs

```sql
SELECT player, teams, goals, minutes_played, matches FROM football.player_season WHERE clubs > 1 AND goals IS NOT NULL ORDER BY goals DESC LIMIT 10
```

Beklenen (referans):
  - Antoine Semenyo | 17
  - Karl Etta Eyong | 7
  - Eberechi Eze | 7
  - M'Bala Nzola | 4
  - Walid Cheddira | 4

Gelen (model):
  - Antoine Semenyo | Bournemouth / Man City | 17 | 3546 | 37
  - Karl Etta Eyong | Levante / Villarreal | 7 | 1888 | 33
  - Eberechi Eze | Arsenal / Crystal Palace | 7 | 2110 | 33
  - M'Bala Nzola | Pisa / Sassuolo | 4 | 1673 | 30
  - Walid Cheddira | Lecce / Sassuolo | 4 | 1379 | 33

#### `teams-02` (teams)

Soru: What is the total xG of each Serie A team?

Neden: row 1, column 2: expected 59.103394804522395, got Decimal('59.10')

```sql
SELECT team, ROUND(CAST(SUM(xg) AS DECIMAL), 2) AS total_xg FROM football.player_season_club WHERE comp = 'ita' GROUP BY team ORDER BY total_xg DESC LIMIT 200
```

Beklenen (referans):
  - Inter | 74.43994088284671
  - Juventus | 68.83422989421524
  - Atalanta | 62.813358017243445
  - Como | 61.31147583713755
  - AC Milan | 59.103394804522395

Gelen (model):
  - Inter | 74.44
  - Juventus | 68.83
  - Atalanta | 62.81
  - Como | 61.31
  - AC Milan | 59.10

#### `match_detail-02` (match_detail)

Soru: Which 5 La Liga matches had the highest attendance?

Neden: row 1, column 2: 'Real Madrid' is not in the candidate row

```sql
SELECT home_team, away_team, date, attendance FROM football.matches WHERE comp = 'esp' AND attendance IS NOT NULL ORDER BY attendance DESC LIMIT 5
```

Beklenen (referans):
  - 2025-10-26 | Real Madrid | Barcelona | 78107
  - 2026-03-22 | Real Madrid | Atletico | 77964
  - 2025-10-04 | Real Madrid | Villarreal | 75216
  - 2026-01-04 | Real Madrid | Real Betis | 75190
  - 2025-11-01 | Real Madrid | Valencia | 74796

Gelen (model):
  - Real Madrid | Barcelona | 2025-10-26 | 78107
  - Real Madrid | Atletico | 2026-03-22 | 77964
  - Real Madrid | Villarreal | 2025-10-04 | 75216
  - Real Madrid | Real Betis | 2026-01-04 | 75190
  - Real Madrid | Valencia | 2025-11-01 | 74796
