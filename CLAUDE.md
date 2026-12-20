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

## Komutlar
- Testler: `python3 -m pytest tests/ -p no:cacheprovider -W ignore -q` (hepsi geçmeli).
- Strateji testi başlat: `gh api -X POST repos/erhankatkay-glitch/bist-rapor/actions/workflows/strateji_test.yml/dispatches -f ref=main -f "inputs[ad]=<durum>"` (durumlar strateji_test.yml içinde).
- Veri dalı: `git clone --depth 1 --branch bulten …` ya da var olan kopyada `git fetch origin bulten && git reset --hard FETCH_HEAD`. Bazı dosyalar şifreli (kk_sifreli), anahtar istenmez.
- FiboAyna özel kodu depoda değil; değişince yalnız `ozel/fibo.enc` işlenir.

## Tuzaklar (bir kez yaşandı)
- Paralel koşular aynı sonuç dosyasına yazarsa birbirini ezer: piyasa başına ayrı dosya ya da sıralı koşu.
- bulten dalı tek kayıtlık (her yayın üstüne yazar); git log tarihi işe yaramaz, dosyadaki "zaman" alanına bak.
- DataFrame.attrs içine numpy dizisi koyma (pandas karşılaştırması patlar, model 0 işlem verir).
- Yahoo: hisselerde auto_adjust=False (TradingView gibi), altın/gümüş için emtia_spot (OKX); vadeli SI=F/GC=F uçları spot değil.
- Bugünkü hacimle seçilen evren hayatta kalma yanlılığı yaratır: her zaman o tarihteki evren.
- Oracle'daki "cancelled" koşular normaldir (yeni bekleyen eskisinin yerini alır).
- İş "başarılı" bitip dosya güncellenmeyebilir: sağlık kartındaki tazelik listesine ekle.
