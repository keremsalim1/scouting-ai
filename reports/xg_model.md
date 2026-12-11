# Kendi xG modelimiz — Gün 18

Koşu süresi: 305.5 sn · maliyet: $0 (model çağrısı yok)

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

## Sonuçlar

| Model | n | log loss | Brier | ECE | ECE %95 aralık | Kalibre |
| --- | --- | --- | --- | --- | --- | --- |
| baseline_rate | 27 960 | 0.3128 | 0.08557 | 0.0022 | 0.0002–0.0055 | — |
| logistic | 27 960 | 0.2724 | 0.07564 | 0.0075 | 0.0058–0.0116 | isotonic |
| logistic_big_chance | 27 960 | 0.2543 | 0.07079 | 0.0071 | 0.0050–0.0106 | isotonic |
| lightgbm | 27 960 | 0.2759 | 0.07484 | 0.0060 | 0.0045–0.0098 | isotonic |
| lightgbm_big_chance | 27 960 | 0.2606 | 0.07009 | 0.0065 | 0.0046–0.0096 | isotonic |
| lightgbm_recency | 27 960 | 0.2776 | 0.07494 | 0.0061 | 0.0048–0.0099 | isotonic |
| lightgbm_balanced_diagnostic | 27 960 | 0.2706 | 0.07495 | 0.0066 | 0.0055–0.0107 | isotonic |
| openplay | 27 960 | 0.2750 | 0.07683 | 0.0112 | 0.0097–0.0152 | — |

Aralıklar bootstrap yüzdelikleri. Aralık olmadan "karşılaştırılabilir" demek anlamsız olurdu: bu büyüklükte bir test setinde küçük farklar gürültüden ayrılamaz.

**ECE tek başına yeterli değil, ve bunun kanıtı tablonun içinde.** `baseline_rate` ECE'de 0.0022 alıyor — tablodaki en iyi değerlerden biri, hatta gerçek modellerin en iyisinden (0.0060) daha düşük. Sebep yapısal: eğitim taban oranını herkese tahmin eden bir model **tanım gereği** ortalamada doğru, tek kovaya düşer ve o kovada tahmini ile gözleneni neredeyse birebir eşleşir. Aynı model log loss'ta tablonun en kötüsü (0.3128) çünkü hiçbir şutu diğerinden ayırt edemiyor. Yani kalibrasyon **ayırt ediciliği ölçmez**; iki sayı birlikte okunmak zorunda ve bu raporun hiçbir yerinde ECE yalnız başına bir model seçmek için kullanılmıyor.

**Sıralama (log loss):** en iyi `logistic_big_chance` (0.2543), en kötü `lightgbm_recency` (0.2776).

**Beklenmeyen sonuç ve geçiştirilmiyor:** temel çizgi olarak konulan lojistik regresyon (0.2543) log loss'ta LightGBM'i (0.2606) geçti. Bu günün varsayımı tersiydi — ağaç tabanlı modelin etkileşimleri yakalayıp öne geçmesi bekleniyordu. Makul açıklama: özellik kümesi ağırlıklı olarak tek-sıcak kategoriler artı düzgün bir geometrik ilişki (mesafe ve açı), ve lojistik regresyon bu biçimi doğrudan modelliyor; ağaçlar aynı pürüzsüz yüzeyi basamak fonksiyonlarıyla yaklaşmak zorunda. Bu bir açıklama, kanıt değil: kesin cevap için özellik bazlı bir ablation gerekir ve o bugünün kapsamında değil.

## Kalibrasyon

| Model | İstenen kova | Etkin kova | ECE |
| --- | --- | --- | --- |
| baseline_rate | 10 | 1 | 0.0022 |
| logistic | 10 | 10 | 0.0075 |
| logistic_big_chance | 10 | 10 | 0.0071 |
| lightgbm | 10 | 9 | 0.0060 |
| lightgbm_big_chance | 10 | 9 | 0.0065 |
| lightgbm_recency | 10 | 10 | 0.0061 |
| lightgbm_balanced_diagnostic | 10 | 10 | 0.0066 |
| openplay | 10 | 10 | 0.0112 |

**Etkin kova sayısı ayrı basılıyor çünkü istenen sayıya eşit olmak zorunda değil:** sabit tahmin üreten bir model (ör. `baseline_rate`) quantile kovalarını sessizce tek kovaya düşürür. İstenen sayıyı basıp etkin sayıyı saklamak raporda yalan bir alan olurdu.

### baseline_rate — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0967–0.1248 | 27 960 | 2642 | 2704.4 | 0.0967 |

### logistic — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0257 | 2 276 | 58 | 36.5 | 0.0160 |
| 0.0257–0.0327 | 1 817 | 49 | 52.7 | 0.0290 |
| 0.0327–0.0370 | 5 142 | 186 | 169.5 | 0.0330 |
| 0.0370–0.0476 | 5 004 | 215 | 233.2 | 0.0466 |
| 0.0476–0.0641 | 1 867 | 115 | 112.8 | 0.0604 |
| 0.0641–0.0905 | 1 622 | 102 | 126.6 | 0.0780 |
| 0.0905–0.0967 | 1 685 | 151 | 154.1 | 0.0914 |
| 0.0967–0.1248 | 574 | 62 | 58.6 | 0.1021 |
| 0.1248–0.2292 | 5 023 | 716 | 761.5 | 0.1516 |
| 0.2292–1.0000 | 2 950 | 988 | 1059.8 | 0.3593 |

### logistic_big_chance — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0257 | 1 555 | 32 | 18.1 | 0.0116 |
| 0.0257–0.0327 | 5 427 | 160 | 156.3 | 0.0288 |
| 0.0327–0.0370 | 4 128 | 147 | 148.9 | 0.0361 |
| 0.0370–0.0476 | 5 389 | 234 | 243.1 | 0.0451 |
| 0.0476–0.0641 | 1 | 0 | 0.1 | 0.0537 |
| 0.0641–0.0905 | 6 376 | 428 | 515.5 | 0.0808 |
| 0.0905–0.0967 | 2 | 0 | 0.2 | 0.0941 |
| 0.0967–0.1248 | 474 | 37 | 46.0 | 0.0971 |
| 0.1248–0.2292 | 755 | 176 | 148.2 | 0.1962 |
| 0.2292–1.0000 | 3 853 | 1428 | 1473.5 | 0.3824 |

### lightgbm — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0257 | 4 667 | 106 | 96.5 | 0.0207 |
| 0.0257–0.0327 | 689 | 21 | 21.2 | 0.0308 |
| 0.0327–0.0370 | 3 277 | 118 | 107.8 | 0.0329 |
| 0.0370–0.0476 | 2 923 | 102 | 119.3 | 0.0408 |
| 0.0476–0.0641 | 4 219 | 220 | 225.4 | 0.0534 |
| 0.0641–0.0905 | 2 649 | 200 | 197.4 | 0.0745 |
| 0.0967–0.1248 | 2 420 | 242 | 249.3 | 0.1030 |
| 0.1248–0.2292 | 3 543 | 492 | 546.6 | 0.1543 |
| 0.2292–1.0000 | 3 573 | 1141 | 1201.2 | 0.3362 |

### lightgbm_big_chance — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0257 | 3 516 | 72 | 64.8 | 0.0184 |
| 0.0257–0.0327 | 6 175 | 192 | 183.7 | 0.0297 |
| 0.0327–0.0370 | 297 | 7 | 11.0 | 0.0369 |
| 0.0370–0.0476 | 1 646 | 55 | 64.3 | 0.0390 |
| 0.0476–0.0641 | 7 163 | 336 | 371.0 | 0.0518 |
| 0.0641–0.0905 | 2 077 | 116 | 162.0 | 0.0780 |
| 0.0967–0.1248 | 2 471 | 249 | 261.3 | 0.1057 |
| 0.1248–0.2292 | 719 | 152 | 132.7 | 0.1845 |
| 0.2292–1.0000 | 3 896 | 1463 | 1504.0 | 0.3860 |

### lightgbm_recency — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0257 | 4 781 | 117 | 97.6 | 0.0204 |
| 0.0257–0.0327 | 613 | 14 | 19.1 | 0.0311 |
| 0.0327–0.0370 | 4 455 | 141 | 160.6 | 0.0361 |
| 0.0370–0.0476 | 2 464 | 111 | 109.7 | 0.0445 |
| 0.0476–0.0641 | 3 261 | 188 | 189.6 | 0.0581 |
| 0.0641–0.0905 | 2 639 | 184 | 179.8 | 0.0681 |
| 0.0905–0.0967 | 1 623 | 149 | 151.1 | 0.0931 |
| 0.0967–0.1248 | 1 472 | 147 | 166.3 | 0.1130 |
| 0.1248–0.2292 | 3 139 | 459 | 488.6 | 0.1557 |
| 0.2292–1.0000 | 3 513 | 1132 | 1199.9 | 0.3416 |

### lightgbm_balanced_diagnostic — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0257 | 1 382 | 31 | 18.5 | 0.0134 |
| 0.0257–0.0327 | 4 752 | 116 | 130.8 | 0.0275 |
| 0.0327–0.0370 | 3 648 | 121 | 125.3 | 0.0343 |
| 0.0370–0.0476 | 3 403 | 155 | 154.1 | 0.0453 |
| 0.0476–0.0641 | 2 926 | 186 | 176.2 | 0.0602 |
| 0.0641–0.0905 | 1 659 | 115 | 109.5 | 0.0660 |
| 0.0905–0.0967 | 2 292 | 209 | 208.9 | 0.0912 |
| 0.0967–0.1248 | 619 | 68 | 68.0 | 0.1098 |
| 0.1248–0.2292 | 4 266 | 623 | 694.7 | 0.1629 |
| 0.2292–1.0000 | 3 013 | 1018 | 1083.0 | 0.3594 |

### openplay — kova dökümü

| Aralık | n | Gözlenen gol | Beklenen gol | Ortalama tahmin |
| --- | --- | --- | --- | --- |
| 0.0000–0.0257 | 3 698 | 102 | 67.9 | 0.0184 |
| 0.0257–0.0327 | 1 873 | 67 | 54.8 | 0.0293 |
| 0.0327–0.0370 | 1 089 | 32 | 37.9 | 0.0348 |
| 0.0370–0.0476 | 2 570 | 110 | 108.1 | 0.0421 |
| 0.0476–0.0641 | 3 349 | 127 | 186.7 | 0.0558 |
| 0.0641–0.0905 | 4 950 | 319 | 377.3 | 0.0762 |
| 0.0905–0.0967 | 870 | 58 | 81.4 | 0.0935 |
| 0.0967–0.1248 | 2 986 | 328 | 327.7 | 0.1098 |
| 0.1248–0.2292 | 4 136 | 675 | 680.7 | 0.1646 |
| 0.2292–1.0000 | 2 439 | 824 | 936.6 | 0.3840 |

## OpenPlay karşılaştırması

Her iki model aynı satırlarda skorlandı: **27 960** şut. OpenPlay'in `xg`'si olmayan **56** şut karşılaştırmadan düştü (eğitimde kaldılar — hedef `is_goal` ve o dolu).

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

| Boyut | Seviye | n | Bizim ort. | OpenPlay ort. | Gözlenen oran | Kapsam |
| --- | --- | --- | --- | --- | --- | --- |
| shot_zone | Box Centre | 10 244 | 0.1291 | 0.1319 | 0.1263 | reported |
| shot_zone | Box Left | 2 530 | 0.0681 | 0.0757 | 0.0502 | reported |
| shot_zone | Box Right | 2 341 | 0.0652 | 0.0756 | 0.0534 | reported |
| shot_zone | Deep Box Left | 303 | 0.0733 | 0.0718 | 0.0825 | reported |
| shot_zone | Deep Box Right | 309 | 0.0642 | 0.0716 | 0.0777 | reported |
| shot_zone | Out Of Box Centre | 9 426 | 0.0391 | 0.0372 | 0.0424 | reported |
| shot_zone | Out Of Box Deep Left | 64 | 0.0799 | 0.0202 | 0.0312 | reported |
| shot_zone | Out Of Box Deep Right | 37 | 0.0875 | 0.0215 | 0.0541 | reported |
| shot_zone | Out Of Box Left | 43 | 0.0593 | 0.0130 | 0.0930 | reported |
| shot_zone | Out Of Box Right | 39 | 0.0591 | 0.0109 | 0.0769 | reported |
| shot_zone | Small Box Centre | 1 265 | 0.4023 | 0.4394 | 0.3779 | reported |
| shot_zone | Small Box Left | 650 | 0.1478 | 0.1532 | 0.1077 | reported |
| shot_zone | Small Box Right | 583 | 0.1458 | 0.1474 | 0.1389 | reported |
| shot_zone | Thirty Five Plus Centre | 159 | 0.0267 | 0.0050 | 0.0440 | reported |
| shot_zone | Thirty Five Plus Left | 8 | 0.0344 | 0.0018 | 0.0000 | insufficient |
| shot_zone | Thirty Five Plus Right | 15 | 0.0418 | 0.0016 | 0.0667 | insufficient |
| body_part | Head | 5 175 | 0.0990 | 0.1057 | 0.0945 | reported |
| body_part | Left Foot | 9 313 | 0.0983 | 0.1022 | 0.0915 | reported |
| body_part | Other Body Part | 91 | 0.1857 | 0.1793 | 0.1868 | reported |
| body_part | Right Foot | 13 437 | 0.0983 | 0.1004 | 0.0956 | reported |
| play_pattern | Direct Freekick | 781 | 0.0578 | 0.0270 | 0.0525 | reported |
| play_pattern | Fast Break | 2 067 | 0.1607 | 0.1724 | 0.1427 | reported |
| play_pattern | From Corner | 4 677 | 0.0885 | 0.1199 | 0.0898 | reported |
| play_pattern | Regular Play | 17 597 | 0.0981 | 0.0944 | 0.0946 | reported |
| play_pattern | Set Piece | 1 786 | 0.0829 | 0.0886 | 0.0756 | reported |
| play_pattern | Throwin Set Piece | 1 108 | 0.0905 | 0.0991 | 0.0785 | reported |
| season | 2526 | 28 016 | 0.0987 | 0.1023 | 0.0943 | reported |
| comp | eng | 9 411 | 0.1061 | 0.1097 | 0.0986 | reported |
| comp | esp | 9 352 | 0.0963 | 0.0991 | 0.0958 | reported |
| comp | ita | 9 253 | 0.0937 | 0.0979 | 0.0885 | reported |

`insufficient` işaretli dilimler yorumlanmaz: bu proje 900 dakika ve n < 20 eşiklerinin altında başka hiçbir yerde rapor vermiyor, fark analizi de istisna değil. Sayıları yine de basılıyor, çünkü ne kadar ince olduğunu saklamak eşiği gizlemek olurdu.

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
| logistic | `c888a8db12b4a03ff89c64fbf315cdd9` |
| logistic_big_chance | `f545db1a7b758b40979658ee728fc0eb` |
| lightgbm | `8fd1bade0fcde4975cce4c463a607ca2` |
| lightgbm_big_chance | `44e9cff58b027c50636079e3c882762c` |
| lightgbm_recency | `b3adde5bd6763cd377b294efbc5076d7` |
| lightgbm_balanced_diagnostic | `e1ff4832b8b60919817e87f8a500db72` |

LightGBM determinizm ayarları: `{'deterministic': True, 'force_row_wise': True, 'num_threads': 4}`

Taranan grid:

- `{'n_estimators': 400, 'num_leaves': 31, 'learning_rate': 0.05, 'min_child_samples': 50}`
- `{'n_estimators': 400, 'num_leaves': 15, 'learning_rate': 0.05, 'min_child_samples': 100}`
- `{'n_estimators': 800, 'num_leaves': 31, 'learning_rate': 0.02, 'min_child_samples': 50}`
- `{'n_estimators': 800, 'num_leaves': 63, 'learning_rate': 0.02, 'min_child_samples': 200}`

Tahminlerin veritabanına yazılması: **written** (28016 satır, model `lightgbm`, sürüm `d6bf296-5251a2c4088c`).

## Sınırlamalar

- Model **ürüne bağlı değil**. OpenPlay'in `openplay_xg_v1`'i kanonik kalıyor; raporlardaki, metriklerdeki ve benzerlik vektörlerindeki hiçbir sayı bu modelden okunmuyor.
- Eğitim penceresinde ölçülmüş kovaryat kayması var (yukarıdaki tablo); dokuz sezon eşit ağırlıkla eğitiliyor.
- Katsayılar eşdoğrusallık nedeniyle tek tek yorumlanamaz; yön evet, büyüklük hayır.
- Penaltılar, seri atışlar ve kendi kalesine goller popülasyon dışında, yani bu sayılar **açık oyun şutları** hakkında.
- Karşılaştırma OpenPlay'in `xg`'si olan satırlarla sınırlı; iki payda yukarıda ayrı basıldı.

Veri: openplay (Noah Bair), CC-BY 4.0.
