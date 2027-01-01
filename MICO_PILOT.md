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
