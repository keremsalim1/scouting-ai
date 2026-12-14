# Gözlemlenebilirlik raporu (Gün 21)

- Hedef: `http://127.0.0.1:8000`
- Üretildi: 2026-12-14T01:05:24+00:00
- Langfuse izleme: **off**
- Süreç başından beri kaydedilen istek: 29 (halka kapasitesi 2048, bu raporda dönen 29)
- Fiyat tablosu: `2026-11-17`

## Kapsam (kabul kriteri)

- İstemcinin gönderdiği istek: **29**
- Sunucunun kaydettiği ve id'si eşleşen: **29**
- Kapsam: **%100.0** (29/29)

Her istek kendi `X-Request-ID`'si ile geri bulundu — 401, 404 ve 400 dahil. Hata yolları kasten sürülüyor: bunlar sonradan aranacak isteklerin ta kendisi, ve 401 ara katmanın güvenlik katmanının **dışında** olması sayesinde kayda giriyor.

## Gecikme (istemci tarafı, HTTP dahil)

| uç | n | p50 (ms) | p95 (ms) | en yavaş (ms) | sunucu p95 (ms) | beklenen kod |
| --- | --- | --- | --- | --- | --- | --- |
| health (önkontrol) | 1 | 66.3 | 66.3 | 66.3 | 61.4 | 200 → 200 |
| health | 3 | 28.6 | 30.1 | 30.1 | 29.6 | 200 → 200 |
| players (lookup) | 1 | 149.6 | 149.6 | 149.6 | 148.9 | 200 → 200 |
| players | 3 | 165.5 | 174.5 | 174.5 | 173.8 | 200 → 200 |
| profile | 3 | 325.8 | 329.3 | 329.3 | 328.9 | 200 → 200 |
| similar | 3 | 117.1 | 119.4 | 119.4 | 118.8 | 200 → 200 |
| xg | 3 | 50.8 | 80.9 | 80.9 | 80.6 | 200 → 200 |
| report | 3 | 601.8 | 611.2 | 611.2 | 610.5 | 200 → 200 |
| kb/ask (soğuk model, dense) | 1 | 12769.1 | 12769.1 | 12769.1 | 12768.6 | 200 → 200 |
| kb/ask (dense) | 3 | 183.5 | 197.6 | 197.6 | 197.0 | 200 → 200 |
| 401 (anahtarsız) | 1 | 0.9 | 0.9 | 0.9 | 0.3 | 401 → 401 |
| 404 (olmayan oyuncu) | 1 | 30.5 | 30.5 | 30.5 | 30.1 | 404 → 404 |
| 400 (çözülemeyen lig) | 1 | 16.0 | 16.0 | 16.0 | 15.3 | 400 → 400 |
| sql | 1 | 8597.7 | 8597.7 | 8597.7 | 8597.2 | 200 → 200 |
| agent | 1 | 5378.6 | 5378.6 | 5378.6 | 5377.6 | 200 → 200 |

Her uç 3 kez çağrıldı; `dense` retrieval'da ilk çağrı ayrı satırda, çünkü onu yavaşlatan şey retrieval değil bge-m3'ün tembel kurulumu (Gün 12). İki sayıyı tek satırda toplamak model yüklemesini retrieval gecikmesi diye raporlamak olurdu. Yüzdelikler **en yakın sıra** ile hesaplanır: basılan her sayı gerçekten ölçülmüş tek bir isteğin süresidir, iki ölçümün ortalaması değil. n=3 iken p95 üç koşunun en yavaşıdır; kuyruk tahmini değildir.

Sunucu sütunu ara katmanın kendi ölçümü; istemci sütunuyla arasındaki fark ağ ve istemci tarafı serileştirmedir.

## Maliyet

| uç | prompt | completion | maliyet |
| --- | --- | --- | --- |
| POST /sql | 7281 | 150 | $0.002559 |
| POST /agent | 4458 | 162 | $0.001742 |

Token sayıları sağlayıcının kendi `usage` bloğundan, çarpım `config/llm_pricing.yaml`'dan. Fiyatı listelenmemiş bir model, kısmi toplam yerine **bilinmiyor** döndürür.

Veri atfı: openplay (Noah Bair).
