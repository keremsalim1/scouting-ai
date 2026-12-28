# Text-to-SQL değerlendirmesi

Üretildi: 2026-12-28 20:47 UTC

Hakem sonuç kümesi eşitliğidir: model referanstan farklı SQL yazdıysa ve satırlar aynıysa cevap doğrudur. Yüzdelik ve grup büyüklüğü gibi zorunlu kolonlar ile yasak yapılar ayrı boyutlarda puanlanır.

## gemini/gemini-3.8-flash

- Koşu: `20261228T204550Z-gemini-3.8-flash` (113 sn)
- **Doğruluk: %94.4** (34/36 puanlanabilir soru, toplam 40)
- Eşik %70.0: geçti
- Paydadan düşenler: 4 (cevaplanamaz 4, altyapı hatası 0, bozuk referans 0)
- Token: girdi 291,347, çıktı 2,209 (sağlayıcının kendi sayımı) · **$0.2268** (2026-11-17 fiyatlarıyla)

> Sağlayıcı şu parametreleri reddetti: temperature. Koşular bu yüzden tam deterministik değil; başka bir koşuyla karşılaştırırken bunu hesaba kat.

### Kategoriler

| Kategori | n | doğru | çalıştı | zorunlu kolon | yasak yapı |
| --- | --- | --- | --- | --- | --- |
| totals | 5 | %100.0 | 5/5 | 5/5 | 5/5 |
| rates | 6 | %100.0 | 6/6 | 6/6 | 6/6 |
| percentiles | 5 | %100.0 | 5/5 | 5/5 | 5/5 |
| transfers | 5 | %80.0 | 5/5 | 3/5 | 4/5 |
| teams | 5 | %80.0 | 5/5 | 5/5 | 5/5 |
| match_detail | 5 | %100.0 | 5/5 | 5/5 | 5/5 |
| filters | 5 | %100.0 | 5/5 | 5/5 | 5/5 |
| unanswerable | 4 | n/a | 4/4 | 4/4 | 4/4 |

### Onarım döngüsü

- İlk denemede geçen: 40
- Onarımla düzelen: 0
- Onarımdan sonra da reddedilen: 0

### Soru soru inceleme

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

#### `transfers-02` (transfers)

Soru: Kulüp değiştiren oyuncuların her kulüpteki dakikaları nedir?

Neden: forbidden structure(s): player_season; row count: expected 144, got 96

```sql
SELECT psc.player, psc.team, psc.minutes_played, psc.matches FROM football.player_season_club AS psc JOIN football.player_season AS ps ON psc.player_id = ps.player_id AND psc.season = ps.season AND psc.comp = ps.comp WHERE ps.clubs > 1 ORDER BY psc.player, psc.minutes_played DESC LIMIT 200
```

Beklenen (referans):
  - Adama Traoré | Fulham | 376
  - Adama Traoré | West Ham | 180
  - Ademola Lookman | Atalanta | 852
  - Ademola Lookman | Atletico | 672
  - Adrià Pedrosa | Elche | 1245

Gelen (model):
  - Adama Traoré | Fulham | 376 | 15
  - Adama Traoré | West Ham | 180 | 9
  - Adrià Pedrosa | Elche | 1245 | 26
  - Adrià Pedrosa | Sevilla | 13 | 1
  - Alfon González | Villarreal | 385 | 10

#### `transfers-04` (transfers)

Soru: Kulüp değiştirenler arasında toplam asisti en yüksek 5 oyuncu

Neden: missing required column(s): clubs

```sql
SELECT player, teams, assists, minutes_played, matches FROM football.player_season WHERE clubs > 1 AND assists IS NOT NULL ORDER BY assists DESC LIMIT 5
```

Beklenen (referans):
  - Giovane | 5
  - Hans Nicolussi Caviglia | 4
  - Antoine Semenyo | 4
  - Karl Etta Eyong | 4
  - Emil Holm | 4

Gelen (model):
  - Giovane | Verona / Napoli | 5 | 2011 | 33
  - Hans Nicolussi Caviglia | Parma Calcio 1913 / Fiorentina | 4 | 1583 | 26
  - Antoine Semenyo | Bournemouth / Man City | 4 | 3546 | 37
  - Karl Etta Eyong | Levante / Villarreal | 4 | 1888 | 33
  - Emil Holm | Bologna / Juventus | 4 | 974 | 18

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
