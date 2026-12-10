# Rapor kalitesi ölçümü (Gün 17)

Koşu: 2026-12-10 22:51 UTC · sezon 2526 · 20/20 özne · model `gemini/gemini-3.1-flash-lite`

## Kabul kriterleri

| Kriter | Ölçüm | Eşik | Durum | Payda |
| --- | --- | --- | --- | --- |
| Sayısal doğruluk | 100.0% (1900/1900) | 98% | geçti | hücre |
| Zorunlu alanlar | 100.0% (20/20) | 100% | geçti | rapor |
| Faithfulness | 98.0% (192/196) | 0.85 | geçti | iddia |

**Sonuç: GEÇTİ**

## Eşiksiz raporlananlar

- Doğrulanmayan hücre: **238** (benzerlik skorları ve eşik altı grup büyüklükleri; paydaya girmez)
- Anlatısında dayanaksız sayı olmayan rapor: **100.0% (20/20)** (deterministik denetim, LLM'siz)
- Yasak iddia (transfer, tahmin, yaş/sakatlık/mentalite): **0**
- Yüzdelik yönünü ters okuyan rapor: **0**
- Örneklemi dürüst anlatan rapor: **100.0% (20/20)**
- Anlatı/hakem hatası: **0**

## Özneler

| Özne | Oyuncu | Poz. | Dakika | Eşik üstü | Doğru hücre | Zorunlu alanlar | Faithfulness | Süre (sn) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `cell-gk-q` | Maduka Okoye | GK | 2851 | evet | 60/60 | ok | 1.00 (9/9) | 0.89 |
| `cell-gk-s` | Marco Silvestri | GK | 385 | HAYIR | 28/28 | ok | 1.00 (7/7) | 0.17 |
| `cell-cb-q` | David Costas | CB | 2286 | evet | 125/125 | ok | 0.92 (12/13) | 1.04 |
| `cell-cb-s` | Jorge Cabello | CB | 405 | HAYIR | 54/54 | ok | 0.89 (8/9) | 0.18 |
| `cell-fb-q` | Álvaro Núñez | FB | 2148 | evet | 154/154 | ok | 1.00 (11/11) | 1.05 |
| `cell-fb-s` | Dennis Cirkin | FB | 370 | HAYIR | 69/69 | ok | 1.00 (7/7) | 0.18 |
| `cell-dm-q` | Rodrigo Bentancur | DM | 2084 | evet | 125/125 | ok | 1.00 (11/11) | 1.15 |
| `cell-dm-s` | Roméo Lavia | DM | 463 | HAYIR | 54/54 | ok | 1.00 (9/9) | 0.17 |
| `cell-cm-q` | Jude Bellingham | CM | 2085 | evet | 133/133 | ok | 1.00 (10/10) | 1.04 |
| `cell-cm-s` | Ivan Ilic | CM | 449 | HAYIR | 58/58 | ok | 0.89 (8/9) | 0.18 |
| `cell-am-q` | Xavi Simons | AM | 1984 | evet | 132/132 | ok | 1.00 (10/10) | 0.90 |
| `cell-am-s` | Alieu Njie | AM | 357 | HAYIR | 66/66 | ok | 1.00 (9/9) | 0.19 |
| `cell-w-q` | Ander Barrenetxea | W | 1926 | evet | 132/132 | ok | 1.00 (9/9) | 0.92 |
| `cell-w-s` | Antoniu Roca | W | 354 | HAYIR | 66/66 | ok | 1.00 (9/9) | 0.19 |
| `cell-fw-q` | Jacob Murphy | FW | 1826 | evet | 111/111 | ok | 1.00 (11/11) | 0.96 |
| `cell-fw-s` | Adnan Januzaj | FW | 392 | HAYIR | 53/53 | ok | 1.00 (11/11) | 0.23 |
| `cell-unk-s` | Asier Hierro | UNK | 40 | HAYIR | 90/90 | ok | 1.00 (10/10) | 0.66 |
| `edge-transfer` | Antoine Semenyo | W | 3546 | evet | 132/132 | ok | 1.00 (11/11) | 0.42 |
| `edge-high-xg` | Erling Haaland | FW | 3265 | evet | 111/111 | ok | 1.00 (11/11) | 0.40 |
| `edge-no-shots` | Aaron Wan-Bissaka | FB | 2325 | evet | 147/147 | ok | 0.90 (9/10) | 0.48 |

## Yanlış hücreler

Yok: doğrulanan her hücre ham maç satırlarından yeniden türetilen değerle uyuştu.

## Eksik zorunlu alanlar

Yok.

## Desteklenmeyen ve çelişen iddialar

| Özne | Karar | İddia | Hakem gerekçesi |
| --- | --- | --- | --- |
| `cell-cb-q` | unsupported | Müdahale başarısı yüksek bir savunmacı olarak, riskli paslardan ziyade güvenli ve isabetli tercihlere odaklanmaktadır. | Veriler oyuncunun oyun tarzı veya tercihleri hakkında bir neden-sonuç ilişkisi sunmamaktadır. |
| `cell-cb-s` | unsupported | Oyun kurulumunda kısa pas tercihleriyle güvenli oynamaya çalışan bir yapı sergilemektedir. | Veriler pas isabet oranını gösterse de, pasların kısa veya uzun olduğu bilgisi metriklerde yer almamaktadır. |
| `cell-cm-s` | unsupported | Ivan Ilic, oyunun hücum ve savunma geçişlerinde sorumluluk alan bir orta saha oyuncusudur. | Veriler oyuncunun sorumluluk aldığına dair bir kanıt sunmamaktadır. |
| `edge-no-shots` | unsupported | Aaron Wan-Bissaka, savunma disiplini ve pozisyon bilgisiyle öne çıkan bir bek oyuncusudur. | Savunma disiplini ve pozisyon bilgisi gibi öznel nitelikler verilerde yer almamaktadır. |

## Yasak iddialar

Yok: transfer tavsiyesi, tahmin, yaş/sözleşme/sakatlık/mentalite iddiası yok.

## Kaynak kullanımı

- Duvar saati: 11.4 sn · ham veri sorgusu: 9 (pozisyon grubu başına bir kez)
- Rapor süresi: ortanca 0.45 sn · p95 1.05 sn · en yavaş 1.15 sn
- Anlatı: 0 üretildi, 20 önbellekten · hakem kararı: 0 üretildi, 20 önbellekten
- Token: 0 giriş + 0 çıkış
- Maliyet: $0 (model çağrısı yok)

## Yöntem

- **Sayısal doğruluk** raporun okuduğu view zincirini kullanmaz: her hücre `player_match_stats` ham satırlarından Python'da toplanıp `config/metrics.yaml`'ın **beyan ettiği formülle** yeniden hesaplanır. Yüzdelikler aynı yolla kurulan popülasyon üzerinde `(altındakiler + 0,5 × berabereler) / n` ile türetilir.
- **Benzerlik skorları yeniden sıralanmaz** (D-041): popülasyonu saymak serbest, sıralamak yasak. Benzer oyuncuların dakikası ve geniş havuzu doğrulanır, skoru değil.
- **Zorunlu alanlar render edilmiş markdown üzerinde** kontrol edilir; şema doğrulayıcısı (Gün 14) nesneyi zaten eksik kurulamaz yapıyor, buradaki kontrol ekrana ulaşıp ulaşmadığıdır.
- **Faithfulness iddia bazında** ve hakemin yanında LLM'siz sayı denetimi raporlanır; hakem uydurma bir sayıyı 'desteklenmiş' sayarsa deterministik oran onunla açıkça çelişir.

Veri: **openplay (Noah Bair)**, CC-BY 4.0.
