# Kararlı küme kapısı: iki kollu ölçüm

- Model: `gemini/gemini-3.8-flash`
- Soru kümesi: CI kapısının 15 sorusu (`GATE_QUESTION_IDS`), 14'ü puanlanıyor
- Kararlı küme: `evals/sql/stable_set.yaml` — 11 soru, Gün 21'in üç sağlıklı koşusundan türetildi
- Üretildi: 2026-12-14
- Maliyet: $0,0851 + $0,0737 = **$0,1588**

## Sonuç

| Kol | Prompt | Doğruluk | Eşik (%70) | Kararlı küme | Çıkış |
| --- | --- | --- | --- | --- | --- |
| A | sağlıklı | **%78,6** (11/14) | geçti | **11/11 korundu** | **0** |
| B | bozuk (`ENUM_LIKE_COLUMNS` boş) | **%78,6** (11/14) | geçti | **10/11** — `percentiles-01` geriledi | **1** |

**İki koşunun doğruluğu birebir aynı.** Bu, Gün 20'nin bulgusundan daha sert bir
sonuç: orada bozuk koşu %71,4 almıştı ve "eşiği %75'e çekseydik yakalardık"
denebilirdi. Burada bozuk ve sağlıklı koşu **aynı oranı** aldı, yani
**hiçbir eşik** (ne %70, ne %75, ne %78) bu ikisini ayırt edemez. Ayıran tek
şey soru düzeyindeki kural oldu.

Neden aynı oran çıktı: bozuk koşuda `percentiles-01` düştü ama `transfers-02`
tesadüfen doğru geldi — sağlıklı koşuda ve ondan önceki üç koşunun hepsinde
yanlış olan soru. Toplulaştırılmış bir oranda bir gerileme ile bir şans
telafi edilebiliyor; kararlı küme kuralında edilemiyor, çünkü soru soruyu
değil **kendini** karşılaştırıyor.

## Bozuk promptun tezahürü, D-023'ün yazdığı gibi

```
percentiles-01   WRONG   row count: expected 8, got 0
```

`ENUM_LIKE_COLUMNS` düşük kardinaliteli kolonların gerçek değerlerini
listeler. Boşaltıldığında model `comp` için insan okunur bir ad yazıyor ve
sorgu **sessizce sıfır satır** döndürüyor — D-023'ün "hatadan beter" dediği
şey. 7 ilişki → 0.

## Kapının davranışı

- Kapı **eşiğin yerine geçmiyor, yanında koşuyor**: ikisinden biri kırmızı
  yapabilir. Oran hâlâ gerekli, çünkü üç koşudan türetilmiş bir kararlı küme
  topyekûn bir çöküşü 11 ayrı gerileme diye raporlar, "çöktü" demez.
- **Puanlanmamış kararlı soru geçmiş sayılmıyor** (`correct is None` →
  sağlayıcı düştü ya da referans bozuldu). Gün 6'nın kuralı: paydadan düşen üç
  şeyin üçü de ayrı sebeple düşer.
- **Eksik soru geçiş değil, bildirilen bir durum.** `--category rates` gibi
  daraltılmış bir koşuda kapı uygulanmıyor; `--require-stable` verilmişse
  uygulanamaması başarısızlık (D-042: hiç koşmayan kapı ile hep geçen kapı
  ayırt edilemez).
- `transfers-02` (üç koşuda da yanlış) **kapıya girmiyor** ama kümede ve
  oranda kalıyor: kapıya koymak CI'ı kalıcı kırmızı yapar, kümeden silmek Gün
  20'nin tespit ettiği gerçek kusuru gizlerdi.

## Bu ölçümün kapatmadığı şey

Kararlı küme **n=3'ten** türetildi. Dördüncü sağlıklı koşu o 11'den birini
çevirirse kapı dokunulmamış bir PR'ı kırmızı yapar — ve bugünkü A kolu bir
dördüncü gözlemdi, 11/11'i korudu, ama bu bir sayı değil tek bir teyit.
Takas açık: Gün 20'nin yanlış-yeşili, ölçülmemiş bir yanlış-kırmızı riskiyle
değiştirildi. O riski sınırlayacak tek şey daha çok koşudur.

Veri atfı: openplay (Noah Bair).
