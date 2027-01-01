# Miço pilot — Superpowers / Karpathy yaklaşımı

Durum: Deneysel çalışma protokolü; eklenti kurulumu veya klinik validasyon değildir.
Mevcut AGENTS.md kuralları önceliklidir.

## İş akışı
1. Sorunu ve kabul kriterlerini tanımla; en küçük değişikliği seç.
2. Ayrı dalda çalış; mevcut testlerin başlangıç sonucunu kaydet.
3. Hata için önce başarısız regresyon testi, sonra minimal düzeltme ve yeniden test.
4. PMID/DOI kimlik eşleşmesini klinik iddia doğrulamasından ayır. Kaynak bulunamazsa doğrulanamadı yaz.
5. Gerçek hasta verisi, kimlik bilgisi, anahtar veya gizli belge kullanma. Yeni ücretli API veya bağımlılık ekleme.
6. pytest, pip check ve mevcut güvenlik denetiminin gerçek çıktısını incele. Başarısız veya çalıştırılmamış kontrolü başarılı sayma.
7. Bağımsız inceleme ve insan onayı olmadan ana dala birleştirme. Klinik kullanım iddiasında bulunma.

## Pilot kabul kriterleri
- Mevcut uygulama kodu ve bağımlılıklar değişmemiş olmalı.
- Test sonuçları ve güvenlik bulguları ayrı raporlanmalı.
- Uydurma kaynak, kaynakla desteklenmeyen iddia ve hassas veri aktarımı engellenmeli.

Kaynak: https://github.com/obra/superpowers (özellikle verification-before-completion).

## 2027-01-01 doğrulama kaydı
- CI 53193667447: Python 3.11 ve 3.12 ayrı ayrı 1234 passed, 6 skipped; pip check başarılı.
- Atlanan testler: test_live_pubmed_design_regression.py (5), test_pubmed_source_verification.py (1). RUN_LIVE_PUBMED=1 ile ayrı çalıştırılmalı; 75 PMID başlık/DOI eşleşmesi dahil. Henüz canlı sonuç yok.
- pip-audit başarısız: Pillow 13.0.0, CVE-2026-137940; düzeltme sürümü taramada boş. Güvenlik kapısı açık kalır, birleştirme yapılmaz.
- Nemotron bağımsız protokol incelemesi koşullu kabul; kaynak kodu veya klinik validasyon değil. Tarama çalıştırılmış ve başarısız olmuştur.
- Kabul: canlı test sonuçları, sıfır bilinen bağımlılık açığı, bağımsız kod incelemesi ve insan onayı. Klinik iddia-kaynak uyumu ayrıca değerlendirilir.
- CI kaydı: https://github.com/kadehci-oss/medical-research-ai-/actions/runs/53193667447

## Harici canlı PubMed çapraz kontrolü (2027-01-01)
PubCrawl search_pubmed ile dört kayıt dosyasındaki 75 benzersiz PMID sorgulandı. 75 kayıt döndü; PMID, normalize başlık ve DOI 75/75 eşleşti. Başlık karşılaştırması Unicode NFKC, küçük harf ve harf/rakam dışı karakterlerin kaldırılmasıyla yapıldı; DOI küçük harf ve URL öneki normalizasyonuyla karşılaştırıldı. Bu, uygulamanın kendi verify_pmid fonksiyonunun veya altı canlı pytest testinin çalıştırılması değildir.
Beş erratum bildirimi: 36129693→36350317; 36041474→36641196; 25517348→NEJM 2015;372:394 (düzeltme PMID dönmedi); 39826968→39922672; 39652885→41405878. Dönen kayıtlarda geri çekilme işareti yok. Düzeltmelerin klinik etkisi henüz incelenmedi. Güvenlik ve canlı uygulama testleri kapıları açık kalır.

## Erratum ön incelemesi (2027-01-01)
- 36129693: tablo yuvarlama ve dipnot düzeltmeleri; https://doi.org/10.1001/jamacardio.2022.4032
- 25517348: başlangıç mRS tablo kategorisi eşitsizlik yönü düzeltilmiş; https://doi.org/10.1056/NEJMx140064
- 39652885: noninferiority yöntem açıklaması ve eFigure 3 ilk grafik verileri düzeltilmiş; https://doi.org/10.1001/jama.2025.25495
- 36041474 ve 39826968: düzeltme kaydı mevcut, tam metin erişilemedi; https://doi.org/10.1016/S0140-6736(23)00018-1 ve https://doi.org/10.1016/S0140-6736(25)00206-5
- Beş kaydın klinik etki büyüklükleri ve sonuç yorumları için nihai doğrulama yapılmadı. Düzeltme bildirimi geri çekilme değildir. Düzeltme kapsamı belirsizse insan incelemesi gerektirir; otomatik klinik onay verilmez.

## Yayın düzeltmesi ve geri çekilme kabul kriterleri
- PMID 36641196 ve 39922672 PubMed üzerinden tekrar doğrulandı; düzeltme içeriği ve klinik etkisi doğrulanamadı.
- Önerilen uygulama davranışı: geri çekilmiş yayın klinik kanıt sentezinden dışlanır; endişe bildirimi veya incelenmemiş erratum insan incelemesine yönlendirilir; ağ hatası ya da eksik metadata 'doğrulanamadı' olarak gösterilir, temiz kayıt sayılmaz.
- Sentetik regresyon senaryoları: temiz kayıt, erratum, geri çekilme, endişe bildirimi, bağlantı hatası. Her senaryoda kaynak kimliği ve klinik destek durumu ayrı tutulur.
- Bu kriterler tasarımdır; uygulama kodu ve yeni testler henüz yazılmadı veya çalıştırılmadı.
