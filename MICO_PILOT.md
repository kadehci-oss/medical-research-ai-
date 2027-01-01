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
