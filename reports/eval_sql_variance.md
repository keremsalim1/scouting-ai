# Text-to-SQL kapısı: koşular arası varyans

- Model: `gemini/gemini-3.8-flash`
- Soru kümesi: CI kapısının 15 sorusu (`GATE_QUESTION_IDS`)
- Koşu: 3  ·  puanlanabilen koşu: 3
- Etiket: `gate-variance`
- Üretildi: 2026-12-14T01:07:19+00:00

## Koşular

| # | doğruluk | doğru/puanlanan | süre (sn) | maliyet | not |
| --- | --- | --- | --- | --- | --- |
| 1 | %78.6 | 11/14 | 33.6 | $0.0849 | — |
| 2 | %85.7 | 12/14 | 26.2 | $0.0850 | — |
| 3 | %92.9 | 13/14 | 27.0 | $0.0850 | — |

## Dağılım

- En düşük: **%78.6**  ·  ortanca: **%85.7**  ·  en yüksek: **%92.9**  (n=3)
- Aralık: **14.3 puan** = 2 soru
- Bir soru bu kümede **7.1 puan**.

n=3'te bir minimum alt sınır değildir. Bu satırlar üç gözlemin kendisidir;
güven aralığı değil, ve eşik önerisi de buna göre okunmalı.

## Koşular arasında değişen sorular

| soru | kararlar |
| --- | --- |
| `match_detail-02` | yanlış, yanlış, doğru |
| `teams-02` | yanlış, doğru, doğru |

Her koşuda aynı sorunun düşmesi ile her koşuda başka bir sorunun düşmesi iki ayrı teşhistir: birincisi sınırda bir vaka, ikincisi çözümleme gürültüsü. Ortalama ikisini de gizler.

## Eşik önerisi (uygulanmadı)

En kötü gözlem %78.6, bir soru %7.1 puan.
Bir soruluk pay bırakan eşik: **%71.4** (yuvarlanmış: %70).

Bu bir öneridir, otomatik uygulanmaz: kapıyı değiştirmek bir karardır, bu dosya ise onun kanıtı. Gün 20'nin bozuk prompt ölçümü %71,4 vermişti; önerilen eşiğin o koşuyu kırmış olup olmayacağı karar notunda yazılmalı.

Veri atfı: openplay (Noah Bair).
