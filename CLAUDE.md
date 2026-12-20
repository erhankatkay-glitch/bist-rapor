# Bu depoda çalışırken

## Az kod (20.12.2026, kullanıcı isteği; Ponytail fikri, kendi sözlerimizle)
- Önce var olanı kullan: aynı işi yapan fonksiyon/modül varsa çağır, yenisini yazma (ict_test.degerlendir, veri_temizle.veri, strateji_test.tarihteki_evren, yayinla, sifre…).
- En küçük değişiklik: yalnız istenen davranışı değiştiren satırlar. "İleride lazım olur" diye seçenek, ayar, soyutlama, yeni dosya ekleme.
- Yeni dosya ancak gerçekten ayrı bir iş ise (yeni test/strateji). Tek kullanımlık betik çalıştırıp silinir, depoya girmez.
- Kısayol bilerek alındıysa yanına tek satır yorum: neden ve gerekirse nasıl büyütülür.
- Bitirmeden önce kendi farkına bak: gereksiz satır, tekrar, kullanılmayan değişken, açıklama yığını varsa sil.
- Günlüğe/yanıta uzun döküm basma; özet satırı yeter.

## Asla kısılmayanlar
- Geleceğe bakmama, o tarihteki evren, maliyet, rastgele kıyas ve karar ölçütleri (testlerin katılığı).
- Veri doğrulama, hata yakalama sınırları, şifreleme, gizlilik: FiboAyna kodu/strateji adları günlüğe ve depoya açık yazılmaz; .ozel yayınlanmaz, yalnız ozel/fibo.enc.
- Davranış değişikliğinde test (tests/test_hesaplar.py) ve docs/PROJE_HAFIZASI.md kaydı.

## Değişmez kurallar
- FiboAyna çizim mantığına ve kurallarına dokunulmaz; yalnız veri/altyapı düzeltilir.
- Fırsat fabrikası kurulum ve süzgeçleri değişmez.
- Ücretli servis yok; lisanslı veri kazınmaz; yazma yetkili iş akışlarında üçüncü taraf kod çalıştırılmaz.
- Gerçek Binance işlemi yalnız testi geçen stratejilerle ve kapılar geçildikten sonra.
