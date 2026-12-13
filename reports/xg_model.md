# Kendi xG modelimiz — Gün 18

Koşu süresi: 191.2 sn · maliyet: $0 (model çağrısı yok)

## Popülasyon

| Adım | Satır |
| --- | --- |
| Ham (eng/esp/ita dışı dahil) | 669 404 |
| Lig dışı çıkarıldı | −325 579 |
| Penaltı çıkarıldı | −4 189 |
| Seri atış çıkarıldı | −0 |
| Kendi kalesine gol çıkarıldı | −1 133 |
| **Modelleme popülasyonu** | **338 503** |

Seri atış filtresi bu üç ligde **0 satır** çıkardı — ölçüldü. Filtre duruyor çünkü başka bir veri sürümünde satır olabilir, ama bugün bir şey elemiyor.

## Bölme

| Dilim | Sezon | Şut |
| --- | --- | --- |
| Eğitim | 1415–2223 | 253 550 |
| Seçim (grid + early stopping) | 2324 | 29 152 |
| Kalibrasyon (kalibratör fit) | 2425 | 27 785 |
| Test (bir kez skorlanır) | 2526 | 28 016 |

Seçim ve kalibrasyon **ayrı sezonlar**: modeli seçen satırlarda kalibratör fit etmek düzeltme sonrası ECE'yi iyimser yapar, ve ECE bu günün başlık sayısı.

## Model seçimi

**Gönderilen model: `lightgbm_big_chance_calibrated`.** Seçim yalnızca **seçim sezonunun** (2324) log loss'una bakıyor; test sezonu bu kararın hiçbir yerine girmiyor. Bu bir düzeltme: önceden hangi modelin saklanacağını kodda elle yazılmış bir sabit belirliyordu (`PRIMARY_MODEL`), yani günün amacı ölçerek seçmekken seçimin kendisi ölçülmemişti. Test metriklerine göre seçmek ise model seçimini test setine taşımak olurdu — bu günün en sıkı kuralı "test bir kez skorlanır".

| Aday | Seçim sezonu log loss |
| --- | --- |
| `lightgbm_big_chance` | 0.2523 |
| `logistic_big_chance` | 0.2552 |
| `lightgbm_recency` | 0.2675 |
| `lightgbm` | 0.2676 |
| `logistic` | 0.2706 |

`baseline_rate` ve teşhis fit'i adaylıktan hariç: biri hiçbir şutu ayırt etmiyor, diğeri zararı ölçmek için var. Ham/kalibre tercihi ampirik değil **beyan**: kalibratör 2425'te fit ediliyor, yani onu aynı sezonda ham haliyle karşılaştırmak kalibratörün gördüğü veride seçim yapmak olurdu. Kalibre edilmiş sürüm gönderiliyor çünkü günün kriteri kalibrasyon ve düzeltme ayrı tutulmuş bir sezonda fit edildi.

## Sonuçlar

| Model | n | log loss | log loss %95 | Brier | ECE | ECE %95 | Kalibre |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline_rate | 27 960 | 0.3128 | 0.3050–0.3208 | 0.08557 | 0.0022 | 0.0001–0.0057 | — |
| logistic | 27 960 | 0.2708 | 0.2640–0.2781 | 0.07592 | 0.0129 | 0.0103–0.0164 | — |
| logistic_calibrated | 27 960 | 0.2724 | 0.2647–0.2808 | 0.07564 | 0.0075 | 0.0054–0.0112 | isotonic |
| logistic_big_chance | 27 960 | 0.2528 | 0.2461–0.2602 | 0.07111 | 0.0118 | 0.0098–0.0155 | — |
| logistic_big_chance_calibrated | 27 960 | 0.2543 | 0.2468–0.2629 | 0.07079 | 0.0072 | 0.0053–0.0108 | isotonic |
| lightgbm | 27 960 | 0.2675 | 0.2605–0.2749 | 0.07508 | 0.0117 | 0.0092–0.0153 | — |
| lightgbm_calibrated | 27 960 | 0.2759 | 0.2669–0.2873 | 0.07484 | 0.0065 | 0.0047–0.0101 | isotonic |
| lightgbm_big_chance | 27 960 | 0.2501 | 0.2435–0.2576 | 0.07039 | 0.0147 | 0.0118–0.0179 | — |
| lightgbm_big_chance_calibrated | 27 960 | 0.2606 | 0.2510–0.2717 | 0.07009 | 0.0058 | 0.0042–0.0093 | isotonic |
| lightgbm_recency | 27 960 | 0.2672 | 0.2603–0.2749 | 0.07505 | 0.0113 | 0.0090–0.0152 | — |
| lightgbm_recency_calibrated | 27 960 | 0.2776 | 0.2677–0.2882 | 0.07494 | 0.0060 | 0.0048–0.0102 | isotonic |
| lightgbm_balanced_diagnostic | 27 960 | 0.5622 | 0.5564–0.5684 | 0.18933 | 0.3009 | 0.2972–0.3045 | — |
| lightgbm_balanced_diagnostic_calibrated | 27 960 | 0.2706 | 0.2628–0.2788 | 0.07495 | 0.0077 | 0.0057–0.0113 | isotonic |
| openplay | 27 960 | 0.2750 | 0.2681–0.2826 | 0.07683 | 0.0117 | 0.0099–0.0155 | — |

Aralıklar bootstrap yüzdelikleri. Aralık olmadan "karşılaştırılabilir" demek anlamsız olurdu: bu büyüklükte bir test setinde küçük farklar gürültüden ayrılamaz.

**ECE tek başına yeterli değil, ve bunun kanıtı tablonun içinde.** `baseline_rate` ECE'de 0.0022 alıyor — gerçek modellerin en iyisinden (0.0058) **daha düşük**. Sebep yapısal: eğitim taban oranını herkese tahmin eden bir model **tanım gereği** ortalamada doğru, tek kovaya düşer ve o kovada tahmini ile gözleneni neredeyse birebir eşleşir. Aynı model log loss'ta en kötüler arasında (en kötü 0.5622) (0.3128) çünkü hiçbir şutu diğerinden ayırt edemiyor. Yani kalibrasyon **ayırt ediciliği ölçmez**; iki sayı birlikte okunmak zorunda ve bu raporun hiçbir yerinde ECE yalnız başına bir model seçmek için kullanılmıyor.

**Sıralama (log loss):** en iyi `lightgbm_big_chance` (0.2501), en kötü `lightgbm_balanced_diagnostic` (0.5622).

## Kalibrasyon

| Model | İstenen kova | Etkin kova | ECE |
| --- | --- | --- | --- |
| baseline_rate | 10 | 1 | 0.0022 |
| logistic | 10 | 10 | 0.0129 |
| logistic_calibrated | 10 | 10 | 0.0075 |
| logistic_big_chance | 10 | 10 | 0.0118 |
| logistic_big_chance_calibrated | 10 | 10 | 0.0072 |
| lightgbm | 10 | 10 | 0.0117 |
| lightgbm_calibrated | 10 | 9 | 0.0065 |
| lightgbm_big_chance | 10 | 10 | 0.0147 |
| lightgbm_big_chance_calibrated | 10 | 9 | 0.0058 |
| lightgbm_recency | 10 | 10 | 0.0113 |
| lightgbm_recency_calibrated | 10 | 10 | 0.0060 |
| lightgbm_balanced_diagnostic | 10 | 10 | 0.3009 |
| lightgbm_balanced_diagnostic_calibrated | 10 | 10 | 0.0077 |
| openplay | 10 | 10 | 0.0117 |

**Etkin kova sayısı ayrı basılıyor çünkü istenen sayıya eşit olmak zorunda değil:** sabit tahmin üreten bir model (ör. `baseline_rate`) quantile kovalarını sessizce tek kovaya düşürür. İstenen sayıyı basıp etkin sayıyı saklamak raporda yalan bir alan olurdu.

**Cetvel: havuzlanmış quantile kenarları.** Kova kenarları bir kez, tüm modellerin test tahminleri **artı** OpenPlay'in `xg`'si havuzlanarak hesaplanıyor ve her modele aynısı veriliyor. Sonuç: kenarlar hiçbir model için eşit-sayılı değil — bazı kovalarda birkaç satır, bazılarında binlerce var. Bu bilinçli; her modelin kendi quantile'ını alması keskin ve kör modelleri farklı cetvellerle ölçmek olurdu ve ECE'leri karşılaştırılamaz hale gelirdi. Düzgün [0,1] ızgara ise tahminlerin neredeyse tamamı 0,4'ün altında olduğu için kovaların çoğunu boş bırakırdı.

### baseline_rate — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0912–0.1001 | 27 960 | 2642 | 2704.4 | 0.0967 |

### logistic — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 3 792 | 96 | 65.4 | 0.0172 |
| 0.0241–0.0323 | 2 553 | 95 | 72.0 | 0.0282 |
| 0.0323–0.0398 | 2 209 | 78 | 79.5 | 0.0360 |
| 0.0398–0.0504 | 2 646 | 86 | 118.8 | 0.0449 |
| 0.0504–0.0658 | 3 055 | 156 | 176.5 | 0.0578 |
| 0.0658–0.0912 | 4 012 | 261 | 311.4 | 0.0776 |
| 0.0912–0.1001 | 1 039 | 92 | 99.2 | 0.0955 |
| 0.1001–0.1673 | 4 224 | 518 | 541.5 | 0.1282 |
| 0.1673–0.3148 | 2 753 | 579 | 620.0 | 0.2252 |
| 0.3148–1.0000 | 1 677 | 681 | 810.1 | 0.4831 |

### logistic_calibrated — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 2 006 | 52 | 29.6 | 0.0148 |
| 0.0241–0.0323 | 2 086 | 55 | 59.5 | 0.0285 |
| 0.0323–0.0398 | 5 143 | 186 | 169.6 | 0.0330 |
| 0.0398–0.0504 | 5 004 | 215 | 233.2 | 0.0466 |
| 0.0504–0.0658 | 1 867 | 115 | 112.8 | 0.0604 |
| 0.0658–0.0912 | 3 015 | 223 | 252.6 | 0.0838 |
| 0.0912–0.1001 | 292 | 30 | 28.0 | 0.0959 |
| 0.1001–0.1673 | 4 682 | 608 | 633.2 | 0.1352 |
| 0.1673–0.3148 | 2 290 | 507 | 549.7 | 0.2401 |
| 0.3148–1.0000 | 1 575 | 651 | 697.1 | 0.4426 |

### logistic_big_chance — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 2 466 | 58 | 48.4 | 0.0196 |
| 0.0241–0.0323 | 3 474 | 97 | 98.6 | 0.0284 |
| 0.0323–0.0398 | 3 469 | 124 | 124.6 | 0.0359 |
| 0.0398–0.0504 | 4 071 | 154 | 183.1 | 0.0450 |
| 0.0504–0.0658 | 4 523 | 219 | 259.7 | 0.0574 |
| 0.0658–0.0912 | 3 520 | 234 | 267.4 | 0.0760 |
| 0.0912–0.1001 | 530 | 42 | 50.7 | 0.0956 |
| 0.1001–0.1673 | 1 253 | 108 | 152.9 | 0.1220 |
| 0.1673–0.3148 | 1 708 | 423 | 430.0 | 0.2518 |
| 0.3148–1.0000 | 2 946 | 1183 | 1338.2 | 0.4543 |

### logistic_big_chance_calibrated — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 1 554 | 32 | 18.0 | 0.0116 |
| 0.0241–0.0323 | 5 428 | 160 | 156.3 | 0.0288 |
| 0.0323–0.0398 | 4 128 | 147 | 148.9 | 0.0361 |
| 0.0398–0.0504 | 5 389 | 234 | 243.1 | 0.0451 |
| 0.0504–0.0658 | 1 | 0 | 0.1 | 0.0537 |
| 0.0658–0.0912 | 6 376 | 428 | 515.5 | 0.0808 |
| 0.0912–0.1001 | 476 | 37 | 46.2 | 0.0971 |
| 0.1001–0.1673 | 27 | 4 | 4.5 | 0.1667 |
| 0.1673–0.3148 | 2 012 | 520 | 491.0 | 0.2441 |
| 0.3148–1.0000 | 2 569 | 1080 | 1126.1 | 0.4383 |

### lightgbm — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 4 703 | 106 | 77.5 | 0.0165 |
| 0.0241–0.0323 | 2 516 | 82 | 70.8 | 0.0281 |
| 0.0323–0.0398 | 2 243 | 77 | 81.0 | 0.0361 |
| 0.0398–0.0504 | 2 878 | 118 | 128.5 | 0.0446 |
| 0.0504–0.0658 | 2 819 | 154 | 164.2 | 0.0582 |
| 0.0658–0.0912 | 2 979 | 209 | 230.2 | 0.0773 |
| 0.0912–0.1001 | 910 | 85 | 87.2 | 0.0958 |
| 0.1001–0.1673 | 4 064 | 457 | 518.0 | 0.1275 |
| 0.1673–0.3148 | 2 933 | 600 | 670.6 | 0.2286 |
| 0.3148–1.0000 | 1 915 | 754 | 860.5 | 0.4493 |

### lightgbm_calibrated — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 3 081 | 74 | 56.7 | 0.0184 |
| 0.0241–0.0323 | 2 275 | 53 | 61.0 | 0.0268 |
| 0.0323–0.0398 | 5 087 | 174 | 174.7 | 0.0344 |
| 0.0398–0.0504 | 1 135 | 47 | 53.4 | 0.0470 |
| 0.0504–0.0658 | 4 563 | 260 | 247.8 | 0.0543 |
| 0.0658–0.0912 | 2 283 | 159 | 173.9 | 0.0762 |
| 0.1001–0.1673 | 5 190 | 601 | 658.0 | 0.1268 |
| 0.1673–0.3148 | 2 727 | 602 | 617.0 | 0.2262 |
| 0.3148–1.0000 | 1 619 | 672 | 722.1 | 0.4460 |

### lightgbm_big_chance — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 5 171 | 113 | 83.7 | 0.0162 |
| 0.0241–0.0323 | 2 670 | 90 | 75.5 | 0.0283 |
| 0.0323–0.0398 | 2 512 | 77 | 90.6 | 0.0361 |
| 0.0398–0.0504 | 2 984 | 120 | 133.4 | 0.0447 |
| 0.0504–0.0658 | 3 341 | 149 | 193.0 | 0.0578 |
| 0.0658–0.0912 | 3 647 | 203 | 282.3 | 0.0774 |
| 0.0912–0.1001 | 942 | 52 | 89.9 | 0.0954 |
| 0.1001–0.1673 | 2 005 | 213 | 238.3 | 0.1188 |
| 0.1673–0.3148 | 1 652 | 378 | 414.7 | 0.2510 |
| 0.3148–1.0000 | 3 036 | 1247 | 1365.0 | 0.4496 |

### lightgbm_big_chance_calibrated — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 3 515 | 72 | 64.7 | 0.0184 |
| 0.0241–0.0323 | 6 176 | 192 | 183.7 | 0.0297 |
| 0.0323–0.0398 | 1 942 | 62 | 75.2 | 0.0387 |
| 0.0398–0.0504 | 3 560 | 155 | 170.1 | 0.0478 |
| 0.0504–0.0658 | 3 604 | 181 | 201.0 | 0.0558 |
| 0.0658–0.0912 | 2 077 | 116 | 162.0 | 0.0780 |
| 0.1001–0.1673 | 2 522 | 258 | 269.1 | 0.1067 |
| 0.1673–0.3148 | 1 985 | 494 | 485.0 | 0.2443 |
| 0.3148–1.0000 | 2 579 | 1112 | 1143.8 | 0.4435 |

### lightgbm_recency — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 4 822 | 117 | 78.7 | 0.0163 |
| 0.0241–0.0323 | 2 412 | 60 | 67.7 | 0.0281 |
| 0.0323–0.0398 | 2 299 | 84 | 82.8 | 0.0360 |
| 0.0398–0.0504 | 2 959 | 131 | 132.2 | 0.0447 |
| 0.0504–0.0658 | 2 737 | 160 | 158.5 | 0.0579 |
| 0.0658–0.0912 | 3 059 | 210 | 236.6 | 0.0773 |
| 0.0912–0.1001 | 806 | 59 | 77.0 | 0.0955 |
| 0.1001–0.1673 | 4 086 | 460 | 527.6 | 0.1291 |
| 0.1673–0.3148 | 2 843 | 597 | 644.2 | 0.2266 |
| 0.3148–1.0000 | 1 937 | 764 | 871.1 | 0.4497 |

### lightgbm_recency_calibrated — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 1 776 | 41 | 25.1 | 0.0141 |
| 0.0241–0.0323 | 3 618 | 90 | 91.6 | 0.0253 |
| 0.0323–0.0398 | 4 458 | 141 | 160.8 | 0.0361 |
| 0.0398–0.0504 | 2 465 | 111 | 109.8 | 0.0445 |
| 0.0504–0.0658 | 4 872 | 290 | 294.0 | 0.0603 |
| 0.0658–0.0912 | 1 024 | 82 | 75.2 | 0.0735 |
| 0.0912–0.1001 | 1 756 | 162 | 164.0 | 0.0934 |
| 0.1001–0.1673 | 2 583 | 274 | 323.0 | 0.1250 |
| 0.1673–0.3148 | 3 895 | 802 | 832.1 | 0.2136 |
| 0.3148–1.0000 | 1 513 | 649 | 686.8 | 0.4540 |

### lightgbm_balanced_diagnostic — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 94 | 1 | 1.7 | 0.0176 |
| 0.0241–0.0323 | 80 | 0 | 2.3 | 0.0282 |
| 0.0323–0.0398 | 111 | 1 | 4.0 | 0.0360 |
| 0.0398–0.0504 | 223 | 6 | 10.1 | 0.0452 |
| 0.0504–0.0658 | 443 | 10 | 26.0 | 0.0587 |
| 0.0658–0.0912 | 948 | 22 | 74.7 | 0.0788 |
| 0.0912–0.1001 | 364 | 10 | 34.8 | 0.0957 |
| 0.1001–0.1673 | 2 991 | 74 | 398.3 | 0.1332 |
| 0.1673–0.3148 | 7 092 | 254 | 1713.4 | 0.2416 |
| 0.3148–1.0000 | 15 614 | 2264 | 8790.8 | 0.5630 |

### lightgbm_balanced_diagnostic_calibrated — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 1 380 | 31 | 18.5 | 0.0134 |
| 0.0241–0.0323 | 4 754 | 116 | 130.8 | 0.0275 |
| 0.0323–0.0398 | 3 648 | 121 | 125.3 | 0.0343 |
| 0.0398–0.0504 | 3 485 | 161 | 158.1 | 0.0454 |
| 0.0504–0.0658 | 3 951 | 260 | 243.6 | 0.0617 |
| 0.0658–0.0912 | 1 561 | 115 | 130.1 | 0.0833 |
| 0.0912–0.1001 | 1 283 | 129 | 117.0 | 0.0912 |
| 0.1001–0.1673 | 2 295 | 235 | 290.6 | 0.1266 |
| 0.1673–0.3148 | 4 321 | 906 | 939.0 | 0.2173 |
| 0.3148–1.0000 | 1 282 | 568 | 616.1 | 0.4806 |

### openplay — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0241 | 3 235 | 88 | 56.4 | 0.0174 |
| 0.0241–0.0323 | 2 228 | 76 | 62.8 | 0.0282 |
| 0.0323–0.0398 | 1 933 | 69 | 69.7 | 0.0360 |
| 0.0398–0.0504 | 2 409 | 102 | 108.0 | 0.0449 |
| 0.0504–0.0658 | 3 144 | 115 | 182.6 | 0.0581 |
| 0.0658–0.0912 | 4 681 | 310 | 362.5 | 0.0774 |
| 0.0912–0.1001 | 1 219 | 94 | 116.5 | 0.0956 |
| 0.1001–0.1673 | 4 958 | 639 | 629.5 | 0.1270 |
| 0.1673–0.3148 | 2 848 | 621 | 635.6 | 0.2232 |
| 0.3148–1.0000 | 1 305 | 528 | 635.7 | 0.4871 |

## OpenPlay karşılaştırması

Her iki model aynı satırlarda skorlandı: **27 960** şut. OpenPlay'in `xg`'si olmayan **56** şut karşılaştırmadan düştü (eğitimde kaldılar — hedef `is_goal` ve o dolu).

### Toplam gol mutabakatı

| Model | Toplam tahmin | Gerçekleşen | Fark |
| --- | --- | --- | --- |
| baseline_rate | 2704.4 | 2642 | %+2.4 |
| logistic | 2894.3 | 2642 | %+9.6 |
| logistic_calibrated | 2765.3 | 2642 | %+4.7 |
| logistic_big_chance | 2953.6 | 2642 | %+11.8 |
| logistic_big_chance_calibrated | 2749.7 | 2642 | %+4.1 |
| lightgbm | 2888.4 | 2642 | %+9.3 |
| lightgbm_calibrated | 2764.7 | 2642 | %+4.6 |
| lightgbm_big_chance | 2966.4 | 2642 | %+12.3 |
| lightgbm_big_chance_calibrated | 2754.6 | 2642 | %+4.3 |
| lightgbm_recency | 2876.5 | 2642 | %+8.9 |
| lightgbm_recency_calibrated | 2762.3 | 2642 | %+4.6 |
| lightgbm_balanced_diagnostic | 11056.1 | 2642 | %+318.5 |
| lightgbm_balanced_diagnostic_calibrated | 2769.1 | 2642 | %+4.8 |
| openplay | 2859.3 | 2642 | %+8.2 |

**Bu tablo bizi de bağlıyor, yalnız referansı değil.** OpenPlay'in 2025/26'da golleri fazla tahmin ettiğini söylemek, aynı yönde fazla tahmin eden kendi modellerimizi yazmadan yapılırsa seçici alıntı olur. Yukarıdaki fark kolonu her model için aynı hesapla basılıyor.

**Kalibrasyon üstünlüğü her modelde net değil ve aralıklar bunu söylüyor.** Aşağıdaki modellerin ECE %95 aralığı OpenPlay'in aralığıyla (0.0099–0.0155) çakışıyor, yani onlar için "OpenPlay'i geçtik" demek desteklenmiyor: `logistic`, `logistic_calibrated`, `logistic_big_chance`, `logistic_big_chance_calibrated`, `lightgbm`, `lightgbm_calibrated`, `lightgbm_big_chance`, `lightgbm_recency`, `lightgbm_recency_calibrated`. Çakışmayan modellerde bile ayrışma kıl payı olabilir; nokta tahminlerini aralıklarına bakmadan sıralamak bu raporun yapmadığı şey.

### Referansın kendisi 12 sezonda

| Sezon | n | log loss | Brier | Σxg / gol |
| --- | --- | --- | --- | --- |
| 1415 | 28 610 | 0.2594 | 0.07296 | 0.960 |
| 1516 | 28 319 | 0.2640 | 0.07479 | 0.959 |
| 1617 | 28 605 | 0.2768 | 0.07854 | 0.896 |
| 1718 | 27 881 | 0.2700 | 0.07653 | 0.969 |
| 1819 | 29 046 | 0.2633 | 0.07349 | 1.039 |
| 1920 | 28 378 | 0.2715 | 0.07637 | 1.014 |
| 2021 | 26 297 | 0.2828 | 0.08055 | 0.972 |
| 2122 | 27 908 | 0.2708 | 0.07622 | 0.976 |
| 2223 | 28 112 | 0.2691 | 0.07528 | 0.995 |
| 2324 | 29 095 | 0.2759 | 0.07796 | 1.002 |
| 2425 | 27 737 | 0.2783 | 0.07841 | 1.016 |
| 2526 | 27 960 | 0.2750 | 0.07683 | 1.082 |

**Örneklem-içi avantaj kanıtı yok.** OpenPlay'in tüm sezonlarda tek bir `xg_model` etiketi var, bu yüzden 2025/26'yı görmüş olabileceği düşünülmüştü; görmüş olsaydı o sezonun **en iyi** sezonu olmasını beklerdik, değil. Ölçüm bunun yerine başka bir şey gösteriyor: referans 2025/26'da golleri fazla tahmin ediyor.

### Gerekçe

Modelimiz ECE'de OpenPlay'i geçti, **ama bu kolay bir kazanç**: referans bu test sezonunda golleri belirgin şekilde fazla tahmin ediyor (yukarıdaki Σxg/gol), yani düzgün kalibre edilmiş herhangi bir model onu bu metrikte geçer. Kazanç modelin iyiliğinin kanıtı değil; asıl kanıt log loss ve dilim bazlı davranış.

## Fark analizi

| Boyut | Seviye | n | n (OpenPlay) | Bizim ort. | OpenPlay ort. | Gözlenen oran | Kapsam |
| --- | --- | --- | --- | --- | --- | --- | --- |
| shot_zone | Box Centre | 10 244 | 10 244 | 0.1288 | 0.1319 | 0.1263 | reported |
| shot_zone | Box Left | 2 530 | 2 530 | 0.0645 | 0.0757 | 0.0502 | reported |
| shot_zone | Box Right | 2 341 | 2 341 | 0.0616 | 0.0756 | 0.0534 | reported |
| shot_zone | Deep Box Left | 303 | 303 | 0.0827 | 0.0718 | 0.0825 | reported |
| shot_zone | Deep Box Right | 309 | 309 | 0.0677 | 0.0716 | 0.0777 | reported |
| shot_zone | Out Of Box Centre | 9 426 | 9 426 | 0.0382 | 0.0372 | 0.0424 | reported |
| shot_zone | Out Of Box Deep Left | 64 | 64 | 0.0777 | 0.0202 | 0.0312 | reported |
| shot_zone | Out Of Box Deep Right | 37 | 37 | 0.0902 | 0.0215 | 0.0541 | reported |
| shot_zone | Out Of Box Left | 43 | 43 | 0.0601 | 0.0130 | 0.0930 | reported |
| shot_zone | Out Of Box Right | 39 | 39 | 0.0534 | 0.0109 | 0.0769 | reported |
| shot_zone | Small Box Centre | 1 265 | 1 265 | 0.4063 | 0.4394 | 0.3779 | reported |
| shot_zone | Small Box Left | 650 | 650 | 0.1535 | 0.1532 | 0.1077 | reported |
| shot_zone | Small Box Right | 583 | 583 | 0.1566 | 0.1474 | 0.1389 | reported |
| shot_zone | Thirty Five Plus Centre | 159 | 108 | 0.0285 | 0.0050 | 0.0440 | reported |
| shot_zone | Thirty Five Plus Left | 8 | 6 | 0.0288 | 0.0018 | 0.0000 | insufficient |
| shot_zone | Thirty Five Plus Right | 15 | 12 | 0.0316 | 0.0016 | 0.0667 | insufficient |
| body_part | Head | 5 175 | 5 175 | 0.1020 | 0.1057 | 0.0945 | reported |
| body_part | Left Foot | 9 313 | 9 298 | 0.0970 | 0.1022 | 0.0915 | reported |
| body_part | Other Body Part | 91 | 91 | 0.2097 | 0.1793 | 0.1868 | reported |
| body_part | Right Foot | 13 437 | 13 396 | 0.0972 | 0.1004 | 0.0956 | reported |
| play_pattern | Direct Freekick | 781 | 777 | 0.0554 | 0.0270 | 0.0525 | reported |
| play_pattern | Fast Break | 2 067 | 2 030 | 0.1477 | 0.1724 | 0.1427 | reported |
| play_pattern | From Corner | 4 677 | 4 677 | 0.0902 | 0.1199 | 0.0898 | reported |
| play_pattern | Regular Play | 17 597 | 17 582 | 0.0987 | 0.0944 | 0.0946 | reported |
| play_pattern | Set Piece | 1 786 | 1 786 | 0.0852 | 0.0886 | 0.0756 | reported |
| play_pattern | Throwin Set Piece | 1 108 | 1 108 | 0.0877 | 0.0991 | 0.0785 | reported |
| openplay_decile | D1 0.000-0.023 | 2 796 | 2 796 | 0.0240 | 0.0165 | 0.0272 | reported |
| openplay_decile | D10 0.212-0.977 | 2 796 | 2 796 | 0.3461 | 0.3632 | 0.3244 | reported |
| openplay_decile | D2 0.023-0.033 | 2 795 | 2 795 | 0.0315 | 0.0276 | 0.0333 | reported |
| openplay_decile | D3 0.033-0.044 | 2 797 | 2 797 | 0.0348 | 0.0382 | 0.0354 | reported |
| openplay_decile | D4 0.044-0.057 | 2 796 | 2 796 | 0.0410 | 0.0503 | 0.0408 | reported |
| openplay_decile | D5 0.057-0.071 | 2 796 | 2 796 | 0.0497 | 0.0640 | 0.0393 | reported |
| openplay_decile | D6 0.071-0.085 | 2 795 | 2 795 | 0.0705 | 0.0775 | 0.0755 | reported |
| openplay_decile | D7 0.085-0.106 | 2 797 | 2 797 | 0.0927 | 0.0953 | 0.0812 | reported |
| openplay_decile | D8 0.106-0.138 | 2 796 | 2 796 | 0.1207 | 0.1208 | 0.1241 | reported |
| openplay_decile | D9 0.138-0.212 | 2 796 | 2 796 | 0.1742 | 0.1692 | 0.1638 | reported |
| openplay_decile | xg yok | 56 | 0 | 0.0207 | 0.0000 | 0.0179 | reported |
| comp | eng | 9 411 | 9 396 | 0.1032 | 0.1097 | 0.0986 | reported |
| comp | esp | 9 352 | 9 328 | 0.0980 | 0.0991 | 0.0958 | reported |
| comp | ita | 9 253 | 9 236 | 0.0939 | 0.0979 | 0.0885 | reported |

`insufficient` işaretli dilimler yorumlanmaz: bu proje 900 dakika ve n < 20 eşiklerinin altında başka hiçbir yerde rapor vermiyor, fark analizi de istisna değil. Sayıları yine de basılıyor, çünkü ne kadar ince olduğunu saklamak eşiği gizlemek olurdu.

### En büyük anlaşmazlıklar

| Bizim | OpenPlay | Gol? | Bölge | Vücut | Örüntü | Mesafe (m) |
| --- | --- | --- | --- | --- | --- | --- |
| 1.000 | 0.007 | evet | Out Of Box Deep Left | Right Foot | From Corner | 33.5 |
| 0.821 | 0.007 | evet | Out Of Box Deep Right | Left Foot | From Corner | 33.4 |
| 0.115 | 0.754 | hayır | Small Box Centre | Right Foot | From Corner | 2.2 |
| 0.105 | 0.739 | hayır | Small Box Centre | Left Foot | From Corner | 3.4 |
| 0.105 | 0.728 | hayır | Small Box Centre | Right Foot | From Corner | 3.4 |
| 0.115 | 0.726 | hayır | Small Box Centre | Left Foot | From Corner | 3.4 |
| 0.105 | 0.681 | hayır | Small Box Centre | Left Foot | From Corner | 3.8 |
| 0.077 | 0.651 | hayır | Small Box Centre | Right Foot | Set Piece | 3.9 |
| 0.105 | 0.677 | hayır | Small Box Centre | Left Foot | From Corner | 3.8 |
| 0.077 | 0.648 | hayır | Small Box Centre | Left Foot | Regular Play | 4.2 |
| 0.571 | 0.006 | evet | Out Of Box Deep Right | Left Foot | From Corner | 33.7 |
| 0.077 | 0.636 | hayır | Small Box Centre | Left Foot | From Corner | 4.2 |
| 0.571 | 0.027 | evet | Out Of Box Centre | Other Body Part | Regular Play | 18.7 |
| 0.173 | 0.716 | hayır | Small Box Centre | Right Foot | Regular Play | 2.5 |
| 0.105 | 0.646 | hayır | Small Box Centre | Right Foot | Regular Play | 4.1 |

### Lojistik katsayılar ve LightGBM önemleri

| Özellik | Lojistik katsayı (standartlaştırılmış) |
| --- | --- |
| distance_m | -1.2802 |
| visible_angle | +0.4796 |
| x | -0.3402 |
| body_part_Head | -0.2250 |
| play_pattern_Direct Freekick | +0.2054 |
| assist_type_through_ball | +0.1691 |
| play_pattern_From Corner | -0.1272 |
| shot_zone_Thirty Five Plus Centre | +0.1264 |
| body_part_Right Foot | +0.1022 |
| shot_zone_Out Of Box Deep Left | +0.0912 |
| shot_zone_Out Of Box Left | +0.0865 |
| assist_type_cross | -0.0862 |
| assist_type_corner | -0.0827 |
| body_part_Left Foot | +0.0762 |
| assist_type_pass | +0.0741 |

| Özellik | LightGBM kazanç önemi |
| --- | --- |
| visible_angle | 173305.0 |
| distance_m | 52861.8 |
| body_part_Head | 24355.8 |
| assist_type_through_ball | 15254.9 |
| x | 8185.0 |
| lateral_dev | 7929.7 |
| is_set_piece | 6681.5 |
| assist_type_cross | 4628.4 |
| play_pattern_Fast Break | 3951.5 |
| assist_type_corner | 3754.4 |
| play_pattern_From Corner | 3273.2 |
| y | 3237.9 |
| play_pattern_Direct Freekick | 3145.2 |
| is_one_on_one | 1992.9 |
| is_volley | 1301.9 |

**Katsayılar tek tek etki büyüklüğü olarak okunamaz:** `distance_m`, `x`, `y`, `lateral_dev` ve 16 seviyeli `shot_zone` birbirini neredeyse belirliyor, yani özellikler **eşdoğrusal**. Yön bilgisi anlamlı, büyüklük paylaşımı değil. LightGBM önemleri bu yüzden yanına basılıyor.

## Özellik kayması

| Sezon | Özellik | İşaretlenme oranı |
| --- | --- | --- |
| 1415 | is_one_on_one | %0.38 |
| 1415 | is_big_chance | %11.57 |
| 1516 | is_one_on_one | %0.01 |
| 1516 | is_big_chance | %12.40 |
| 1617 | is_one_on_one | %0.00 |
| 1617 | is_big_chance | %11.51 |
| 1718 | is_one_on_one | %0.01 |
| 1718 | is_big_chance | %13.55 |
| 1819 | is_one_on_one | %0.00 |
| 1819 | is_big_chance | %13.70 |
| 1920 | is_one_on_one | %0.43 |
| 1920 | is_big_chance | %13.75 |
| 2021 | is_one_on_one | %0.37 |
| 2021 | is_big_chance | %15.04 |
| 2122 | is_one_on_one | %1.02 |
| 2122 | is_big_chance | %13.61 |
| 2223 | is_one_on_one | %1.08 |
| 2223 | is_big_chance | %14.40 |
| 2324 | is_one_on_one | %1.52 |
| 2324 | is_big_chance | %15.75 |
| 2425 | is_one_on_one | %2.04 |
| 2425 | is_big_chance | %16.75 |
| 2526 | is_one_on_one | %1.78 |
| 2526 | is_big_chance | %16.53 |

Kolonların hepsi 12 sezonda %100 dolu, ama **doluluk dağılım değil**: `is_one_on_one` dokuz eğitim sezonunun yedisinde neredeyse hiç işaretlenmemiş, test sezonunda ise belirgin. Yakınlık ablation'ı (`lightgbm_recency`) bu yüzden var: "daha çok veri mi, daha benzer veri mi?"

## Üretilebilirlik

| Model | Tahmin digest'i |
| --- | --- |
| baseline_rate | `dcc3709f760b8ab3eb2670bfb996c4e0` |
| logistic | `a1b404a1863c2b3af51272d10a0e0e46` |
| logistic_calibrated | `c888a8db12b4a03ff89c64fbf315cdd9` |
| logistic_big_chance | `e5cf2e8704d59643796cddaffdffc1f4` |
| logistic_big_chance_calibrated | `f545db1a7b758b40979658ee728fc0eb` |
| lightgbm | `2c1de76facbaefa9605dde326edf7b51` |
| lightgbm_calibrated | `8fd1bade0fcde4975cce4c463a607ca2` |
| lightgbm_big_chance | `3d499bf08788fcc1ebad7db5e90b57a0` |
| lightgbm_big_chance_calibrated | `44e9cff58b027c50636079e3c882762c` |
| lightgbm_recency | `9b7e160439587ff3f4ae503241bb98b5` |
| lightgbm_recency_calibrated | `b3adde5bd6763cd377b294efbc5076d7` |
| lightgbm_balanced_diagnostic | `03a142afbbfe1804816ddd4f8fb05daa` |
| lightgbm_balanced_diagnostic_calibrated | `e1ff4832b8b60919817e87f8a500db72` |

LightGBM determinizm ayarları: `{'deterministic': True, 'force_row_wise': True, 'num_threads': 4}`

Taranan grid:

- `{'n_estimators': 400, 'num_leaves': 31, 'learning_rate': 0.05, 'min_child_samples': 50}`
- `{'n_estimators': 400, 'num_leaves': 15, 'learning_rate': 0.05, 'min_child_samples': 100}`
- `{'n_estimators': 800, 'num_leaves': 31, 'learning_rate': 0.02, 'min_child_samples': 50}`
- `{'n_estimators': 800, 'num_leaves': 63, 'learning_rate': 0.02, 'min_child_samples': 200}`

Tahminlerin veritabanına yazılması: **written** (28016 satır, model `lightgbm_big_chance_calibrated`, sürüm `e8ce16c-5251a2c4088c`). Yetim satır: 0. Saklanan vektörün digest'i: `44e9cff58b027c50636079e3c882762c`.

## Sınırlamalar

- Model **ürüne bağlı değil**. OpenPlay'in `openplay_xg_v1`'i kanonik kalıyor; raporlardaki, metriklerdeki ve benzerlik vektörlerindeki hiçbir sayı bu modelden okunmuyor.
- Eğitim penceresinde ölçülmüş kovaryat kayması var (yukarıdaki tablo); dokuz sezon eşit ağırlıkla eğitiliyor.
- Katsayılar eşdoğrusallık nedeniyle tek tek yorumlanamaz; yön evet, büyüklük hayır.
- Penaltılar, seri atışlar ve kendi kalesine goller popülasyon dışında, yani bu sayılar **açık oyun şutları** hakkında.
- Karşılaştırma OpenPlay'in `xg`'si olan satırlarla sınırlı; iki payda yukarıda ayrı basıldı.

Veri: openplay (Noah Bair), CC-BY 4.0.
