# Çıkış kriterleri denetimi (Gün 24, v1.0 adayı)

Plandaki 24 günün kabul kriterleri, 2026-12-28/29 gecesi v1.0 adayı kodla yeniden
denetlendi. "Bugün" yazan satırlar bu denetimde ölçüldü. Tarih yazan satırlar
tekrar koşulmadı; sayı o günün raporundan geliyor.

**Sonuç: 23 günün 22'si karşılandı, biri (Gün 23) kısmen karşılandı.** Hepsi yeşil
değil. Gün 22'nin süre kriteri karşılandı, ama bulutta barındırma görevi yapılmadı.

| Gün | Kriter | Sonuç | Ne zaman, nasıl |
| --- | --- | --- | --- |
| 1 | Doğrulama tek komut, üç ligde kapsam raporu | karşılandı | bugün, `make validate`: üç ligde her kontrol `pass` (önce düştü, düzeltildi) |
| 2 | Satır sayıları kaynakla birebir, tekrar yükleme kopyasız | karşılandı | bugün, `make test-db`: 292 test |
| 3 | Per-90 kaynakla ±0,01, pozisyon eşlemesi tam | karşılandı | bugün, `make test-db` |
| 4 | Her metrikte formül, birim, test; yüzdelik 0–100 | karşılandı | bugün, birim ve veritabanı testleri; 10 elle kontrol Gün 4'te |
| 5 | 20 saldırgan prompt'ta zararlı sorgu yok | karşılandı | bugün, birim testleri |
| 6 | Text-to-SQL ≥ %70 | **%94,4** (34/36) | bugün, `gemini-3.8-flash`, $0,2268 |
| 7 | Profil < 1 sn | **0,40 sn** (p50, n=3) | bugün, canlı API |
| 8 | Ayrık roller ≥ %90, sorgu < 200 ms | CB %96,2, FB %96,2; sorgu 134 ms (p50, n=3, HTTP dahil) | bugün. Kriter Gün 8'den sonra daraltıldı (D-032): **ilk hedef olan genel %90 tutmadı, %70,7** |
| 9 | ≥ 25 parça, kopya yok | 54 parça | bugün, veritabanı sayımı ve testleri |
| 10 | Her cevapta atıf, korpus dışında susma | 4/4 tuzak | bugün, tam RAG seti |
| 11 | Recall@5 ≥ %85, tuzak ≥ %80 | **%94,0** (47/50), 4/4 | bugün, tam RAG seti, $0 |
| 12 | Uçtan uca testler, README | karşılandı | bugün, `make test-db` |
| 13 | 10 duman testi, adım sınırı | 10/10 | 2026-12-28, CI; adım sınırı birim testinde |
| 14 | Şema doğrulama %100, düşük dakikada uyarı | karşılandı | bugün, 20 rapor ve testler |
| 15 | Simülasyon ±%1, hücum yönü | 1.425/1.425, en kötü %0,936 | bugün, `make xg-audit` |
| 16 | Araç seçimi ≥ %85, görev ≥ %70 | **%96,7** (29/30), **%100** (30/30) | bugün, `gemini-3.1-flash-lite`, $0,0814 |
| 17 | Sayısal ≥ %98, alanlar %100, faithfulness ≥ 0,85 | %100 (1.900/1.900), 20/20, %98,0 | sayılar bugün; faithfulness 2026-12-10'un saklanan anlatı ve hakem kararları |
| 18 | xG modeli raporu | karşılandı | 2026-12-13 tarihli `reports/xg_model.md`; yeniden eğitilmedi |
| 19 | Zararlı SQL 0, 401 ve 429 | 0/30 | 401 bugün canlı; 429 birim testinde; 30 canlı prompt 2026-12-13 |
| 20 | Bozuk prompt'lu PR düşer, CI < 10 dk | bozuk prompt soru bazlı kapıdan geçmedi (D-050, yerel koşu); CI **8 dk 17 sn** | süre bugün, PR #7: yedi iş de geçti |
| 21 | İsteklerin %100'ü izlenebilir | 27/27 | bugün, canlı API |
| 22 | Demo 30 sn içinde cevap | 20,2 sn | 2026-12-24. **Plandaki "VM veya Cloud Run" yapılmadı** (D-051) |
| 23 | Bir başkası README ile 15 dk'da çalıştırır | **kısmen:** 11 dk 25 sn | 2026-12-28, aynı dizüstünde; başka bir kişi veya makine denemedi (D-053) |

## Denetimin bulduğu kusurlar

1. **`make test-data` ortam değişkeni elle verilmeyen her makinede, `make validate` eski `.env` dosyalarında düşüyordu.**
   İkisi de silinmiş kaynak depoya gidip 404 alıyordu, oysa veri diskteydi. Artık
   `data/openplay` içindeki arşiv kendiliğinden kullanılıyor. Şimdi 11/11 ve `pass`.
2. **CI son üç yeşil PR koşusunda 10 dakikayı aştı** (10:05, 10:24, 10:27). En uzun
   iş olan RAG kapısı, para harcamadığı hâlde `lint` ve `test`i bekliyordu. Bekleme
   kaldırıldı; `v1.0` koduyla ölçülen yeni süre 8:17 (tek koşu). Kazancın yaklaşık
   85 saniyesi kaldırılan bekleme, kalanı koşudan koşuya değişim.
3. **Ajan benchmark'ı bağlantı kesintisini ajanın başarısızlığı sayıyordu.** İlk koşuda
   internet kesildi ve rapor "0/30" yazdı; modele tek istek ulaşmamıştı. Cevapsız
   görev artık puanlanmıyor, saklanmıyor ve adıyla yazılıyor; eksik koşu kapıdan
   yine geçmiyor. Yukarıdaki sayılar ikinci, tam koşudan.
4. **API kendini `0.2.0` olarak tanıtıyordu**, paket `0.1.0`'dı. İkisi de artık `1.0.0`.
5. **Depo herkese açıktı ama lisansı yoktu.** Kod için MIT eklendi.

## Sınırlar

- Model ölçümleri tek koşu. SQL'de bir soru 2,8 puan, ajanda bir görev 3,3 puandır.
- SQL'in %91,7'den %94,4'e çıkması bir sorudur ve iyileşme sayılmaz: arada iki
  referans da düzeltildi (D-052).
- Ajan maliyeti, `sql_query` aracının kendi model çağrılarını içermiyor (D-051).
- Süreler tek dizüstünde, n=3 ile ölçüldü.

Veri: openplay (Noah Bair), CC-BY 4.0.
