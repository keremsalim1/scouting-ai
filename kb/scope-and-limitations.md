---
title: Kapsam ve sınırlar — bu projede ne var, ne yok
topic: scope
source: proje notu — CLAUDE.md "Proje" ve "Kapsam dışı", docs/PLAN.md
---

## Hangi sezon, hangi ligler

Bu proje **yalnızca 2025/26 sezonunu** kapsar ve o sezon tamamlanmıştır; veri
donmuştur, canlı güncelleme yoktur. Üç lig vardır: Premier League (`eng`),
La Liga (`esp`) ve Serie A (`ita`). Her ligde 380 maç, toplam 1.140 maç.

Başka hiçbir sezonun verisi **mevcut değildir**. 2024/25, 2023/24 ya da daha
eski sezonlar için sayı sorulamaz; 2026/27 de kapsam dışıdır. Bu bir eksik
yükleme değil, bilinçli bir sınırdır: tek bir donmuş sezon, tam yeniden
yüklenebilir bir ETL ve karşılaştırılabilir yüzdelikler demektir. Sezon
karşılaştırması, gelişim eğrisi ya da "geçen sezona göre" türü sorular bu
veriyle cevaplanamaz.

Başka hiçbir lig **mevcut değildir**: Bundesliga, Ligue 1, Süper Lig, alt
ligler, kupalar ve Avrupa kupaları veride yoktur. Kadın futbolu, genç
kategoriler ve diğer sporlar da kapsam dışıdır — bu projenin eşikleri,
pozisyon grupları ve metrik tanımları yalnızca yukarıdaki üç erkek lig
2025/26 sezonu için doğrulanmıştır.

## Projenin kendi xG modeli yok

Tüm xG ve xA değerleri **OpenPlay veri setinden gelir**. Projenin kendi
eğittiği bir xG modeli **yoktur**; şut kalitesi, sayı üretimi ya da
kalibrasyon OpenPlay'in modeline dayanır ve bu modelin içini bu proje
açıklamaz. Kendi gözetimli xG modeli planda ileri bir güne (Gün 18)
bırakılmıştır; o güne kadar "bizim modelimiz şöyle diyor" biçiminde bir iddia
yoktur. Dolayısıyla model mimarisi, özellikleri, log loss veya Brier skoru
gibi sorular bu korpusta cevaplanamaz.

## Veride olmayan olay ve ölçüm türleri

Aşağıdakiler OpenPlay 2025/26 verisinde **hiç bulunmaz**, dolayısıyla hiçbir
metrik, profil veya benzerlik hesabı bunlara dayanamaz:

- **Pres (pressure) olayı** ve ilerletici taşıma (progressive carry) verisi.
- **Takip (tracking) verisi ve video**: oyuncuların topsuz hareketi, koşu
  mesafesi, hız, sprint sayısı, dizilişin anlık şekli.
- **Gerçek topa sahip olma yüzdesi**: `player_match_stats`'ta `possession`
  kolonu yoktur; kullanılan değer `touches` payından türetilmiş bir vekildir.
- **Oyuncu biyografisi ve fiziksel veri**: yaş, boy, kilo, ayak tercihi,
  milliyet, sözleşme, piyasa değeri, maaş, sakatlık ve sağlık geçmişi.
- **Hakem, seyirci, hava durumu** ve maç dışı bağlam.
- **Transfer piyasası verisi**: bonservis bedelleri, transfer ücretleri,
  kulüp bütçeleri.

Bu listedeki bir şey sorulduğunda doğru cevap bir sayı üretmek değil, verinin
o bilgiyi içermediğini söylemektir.

## Ölçeğin ve karşılaştırmanın sınırı

Per-90 değerleri ve yüzdelikler **yalnızca OpenPlay içinde** karşılaştırılır;
FBref, Wyscout, StatsBomb veya Opta sayılarıyla doğrudan kıyaslanamazlar
çünkü olay tanımları ve toplama kuralları aynı değildir. Yüzdelikler aynı
lig + aynı pozisyon grubu + minimum dakika havuzu içinde anlamlıdır; havuz
20 oyuncunun altına düştüğünde yüzdelik verilmez.

Benzerlik, oyun profilinin benzerliğidir — oyuncu kalitesinin değil. Sistem
"daha iyi oyuncu" sıralaması üretmez ve bir oyuncunun bir takıma uyup
uymayacağına dair bir yargı içermez.
