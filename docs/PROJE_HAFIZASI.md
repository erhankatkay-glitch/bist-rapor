# KATKAY YATIRIM A.Ş. — Proje hafızası

Bu dosya her aşamada güncellenir. Amaç: neyin nerede olduğunu, hangi kararların alındığını ve sıradaki işi tek yerde tutmak.

## Değişmeyen kurallar
- Ücretsiz kalır: ücretli API, lisans, abonelik veya sunucu yok.
- Tasarım: siyah-altın KATKAY teması (kullanıcı kararı, 27.11.2026).
- Gizli bilgiler (Telegram, ileride Gemini anahtarı) yalnız GitHub Secrets'ta durur; kodda ve kayıtlarda yer almaz.
- Takas/AKD lisanslıdır, kazınmaz. KAP'ın iç API'si kullanılmaz.
- Çalışan özellik izinsiz kaldırılmaz. Her değişiklik gerçek veriyle (test dalında GitHub Actions) denenir, sonra ana dala alınır.
- Aşama aşama ilerlenir; her aşama sonunda kullanıcı onayı alınır.

## Mimari özet
- **Uygulama:** Streamlit (`app.py`, görünüm `uygulama_stil.py`), Streamlit Cloud'da çalışır. Ağır hesap yapmaz; GitHub Actions'ın ürettiği çıktıları `bulten` dalından okur.
- **Zamanlanmış işler:** GitHub Actions. Çıktılar `yayinla.py` ile yetim `bulten` dalına yazılır (her birim kendi klasörü).
- **Bildirim:** Telegram (`tg.py`: sessiz gönderim, süre sonunda otomatik silme).
- **Veri kaynakları:** Yahoo Finance (yfinance), Binance (data-api.binance.vision) ve OKX, İş Yatırım (mali tablolar), KAP/Borsa İstanbul açık dosyaları, TCMB (haftalık menkul kıymet istatistikleri), ForexFactory takvimi, haber RSS'leri.

## Zamanlanmış işler (TSİ)
| İş | Zaman | Ne yapar |
|---|---|---|
| alarm.yml | 30 dakikada bir | Fiyat alarmları, haber etkisi, yabancı akışı, eski mesajları silme |
| kapanis_bist.yml | 14:17 ve 18:26, hafta içi | 4 saatlik ve günlük fırsatlar, açık kurulum takibi, kapanış bülteni |
| kapanis_abd.yml | ABD 13:34 ve 16:12 ET | Aynısı, ABD için |
| kapanis_kripto.yml | 4 saatte bir | Kripto fırsatları ve takip |
| kapanis_emtia.yml | 4 saatte bir + 01:12 | Emtia fırsatları, günlük bülten |
| sabah_ozet.yml | 09:00 her gün | Sabah kartı + sesli özet (Merve ve Erhan) |
| sabah_raporu.yml | 08:17 hafta içi | Takip listesindeki hisselerin PDF raporları, yabancı oranı toplama |
| backtest.yml | Pazar 09:41 | Skor gruplarının geçmiş testi |

## Modüller
| Modül | Görev |
|---|---|
| bist_teknik.py | Çok zaman dilimli teknik analiz motoru (göstergeler, formasyonlar, destek/direnç, puan) |
| firsat.py | Fırsat motoru: kurulum bulma, işlem planı, takip, performans |
| kapanis.py | Kapanış sonrası çalıştırıcı (fırsat turu, takip, kartlar) |
| teknik_bulten.py | Piyasa geneli kapanış bülteni (PDF + kart) |
| bist_rapor.py | Temel analiz ve değerleme (hisse raporu) |
| bist_varlik.py | Emtia ve kripto analizi |
| bist_kripto.py, bist_abd.py, bist_evren.py, bist_veri.py | Evrenler ve semboller |
| bist_makro.py | Piyasa paneli (+ `gun_ici_tamamla`: geride kalan günlük barları tamamlar) |
| haber.py | Haber sınıflandırma ve piyasa tepkisi, ekonomik takvim |
| alarm.py | Fiyat alarmları (`anlik`: son fiyat ve günlük değişim) |
| sabah.py, ses.py | Sabah kartı ve sesli özet |
| yabanci_akis.py | TCMB haftalık yabancı akışı |
| kart.py, tasarim.py, bist_teknik_rapor.py, ileri_rapor.py, analist.py | Telegram kartları ve PDF tasarımı |
| portfoy.py | Portföy analizi |

## Aşama 1 — Bulgular (27.11.2026)

### Veri doğruluğu
1. **Düzeltildi — BIST 100 bir gün geride.** Yahoo'nun XU100 günlük verisi bazı günler son günü içermiyor. Uygulama 26.11 gecesi 24.11 kapanışını (10.966, −%1,25) gösterdi; doğrusu 10.655,74 (−%2,83). Artık eksik günler 15 dakikalık veriden tamamlanıyor (`bist_makro.gun_ici_tamamla`). Bunu piyasa paneli, kapanış bültenleri ve alarmlar kullanıyor.
2. **Düzeltildi — BIST kapanış bülteni atlanıyordu.** Aynı gecikme yüzünden bülten "tatil" sanılıp üretilmiyordu. Uygulamadaki "BIST son kapanış özeti" bu yüzden eksikti.
3. **Düzeltildi — Alarmlarda eski altın fiyatı.** Vadeli altın ve gümüşte (GC=F, SI=F) 15 dakikalık akış tatil sonrası durdu. Alarm gram altını 2 gün önceki fiyatla 5.911 TL hesapladı; panel 6.035 TL gösteriyordu. Artık iki yol da aynı sonucu veriyor.
4. **Açık — Gram altın vadeli fiyattan hesaplanıyor.** Türkiye'deki gram altın spot onsa dayanır; vadeli ile spot arasında küçük bir fark olur. Ücretsiz ve güvenilir bir spot kaynağı bulunursa değiştirilecek (Stooq artık çalışmıyor).
5. **Açık — Tatil sonrası "günlük değişim".** ABD tatilinde (26.11) vadeli metallerin "günlük" değişimi iki seansı kapsıyor. Kartlarda bu durumun belirtilmesi gerekiyor.

### Fırsat motoru (Aşama 2'nin konusu)
- Kapanan 19 kurulumun 18'i stop oldu (toplam −17 R). 18'i kripto, çoğu 4 saatlik "düşüş trendinde tepki satışı".
- Nedenler: piyasa rejimi (Bitcoin yönü) filtresi yok; price action teyidi yok; stoplar 4 saatlik kripto oynaklığına göre dar.
- Tokenize hisseler (XQQQ, QQQB) kripto taramasına giriyordu (25.11'de filtrelendi).

### Telegram tasarımı (Aşama 4)
Henüz düz metin giden bildirimler:
- `kapanis.py` fırsat metni (grafik yoksa)
- `alarm.py` yedek metni
- `haber.py` haber etkisi yedek metni ve takvim yedek metni
- `teknik_bulten.py` ve `yabanci_akis.py` yedek metinleri

### Tekrarlanan veri çekme
- Yahoo'dan veri çeken 11 modül var. Ortak bir veri ve önbellek katmanı yok; aynı sembol farklı işlerde ayrı ayrı indiriliyor.
- Hedef: tek bir veri katmanı (Aşama 5).

### Dış kaynak denemeleri
- ortakalan.io/mcp otomatik erişimi engelliyor (Cloudflare 1010, "tekrar denemeyin"). Enflasyon için TCMB'nin açık sayfası önerildi.
- Binance ana adresi GitHub sunucularından 451 veriyor; sistem zaten data-api.binance.vision kullanıyor.
- OmniRoute GitHub Actions'ta çalışıyor ama ücretsiz bir sağlayıcı anahtarı (Gemini) olmadan yanıt üretmiyor.

## Aşama 2 — Fırsat motoru (27.11.2026, ilk adım)
Araştırma aracı: `arastirma_firsat.py`. Mevcut kurulumların tüm geçmiş olaylarını önerilen teyitlerle ve teyitsiz karşılaştırır. Aşırı uyuma karşı her filtre hem eski hem yeni yarıda ayrı ayrı kontrol edildi.

| Piyasa | Olay | Teyitsiz ort. R | Seçilen filtre | Filtreli ort. R (eski / yeni yarı) |
|---|---|---|---|---|
| Kripto 4S | 8.135 | +0,005 | BTC yönü + yapı + mum + oda + toplu sinyal değil | +0,104 (+0,077 / +0,170) |
| Kripto G | 4.644 | +0,010 | BTC ters değil + yapı | +0,058 (+0,070 / +0,047) |
| BIST G | 17.910 | +0,048 | BIST 100 yönü | +0,250 (+0,359 / +0,115) |

- BIST'te SAT kurulumları geçmişte açıkça zararlı (GERI SAT −0,67 R); BIST zaten yalnız AL tarıyor.
- 26.11'deki kripto kaybı tam olarak "toplu sinyal" durumuydu: aynı mumda 12 coin aynı yönde.
- Canlıya alındı: `firsat.FILTRE`, `firsat.pa_ozellik`, `firsat.rejim`; `kapanis.REJIM`. Fırsat kartlarının teyit listesinde yeni maddeler görünür.
- İkinci tur testleri (ABD 197 hisse, BIST 4S, BIST/ABD haftalık, emtia):

| Piyasa | Olay (AL) | Teyitsiz | Seçilen filtre | Filtreli (eski / yeni yarı) |
|---|---|---|---|---|
| BIST 4S | 9.618 | +0,138 | BIST 100 ters değil + yapı | +0,163 (+0,162 / +0,164) |
| ABD G | 14.705 | +0,065 | S&P 500 ters değil | +0,073 (+0,041 / +0,097) |
| ABD H | 3.225 | +0,181 | S&P 500 aynı yönde | +0,219 (+0,237 / +0,208) |
| BIST H | 2.343 | +0,377 | filtre yok (hiçbiri iyileştirmedi) | — |
| Emtia G | 1.104 | +0,102 | filtre yok (hiçbiri iyileştirmedi) | — |

- SAT yönü ABD, emtia ve BIST'te her filtreyle zararlı (ABD G −0,14, ABD H −0,23, emtia −0,14, BIST H −0,23); bu piyasalarda SAT taranmaya devam etmeyecek (zaten taranmıyordu).
- Aylık (A) dilimde örnek az; filtre yok.

## Kod haritası (graphify, 27.11.2026)
- graphify GitHub Actions'ta yalnızca kod modunda çalıştırıldı (yapay zekâ anahtarı gerekmez; kod dışarı gitmez): 44 dosya, 1.379 düğüm, 2.799 bağlantı, 54 alt sistem.
- En merkezi dosyalar: bist_rapor.py, app.py, kapanis.py, bist_varlik.py, tasarim.py, firsat.py.
- Aynı işi gören tekrarlı yardımcılar (Aşama 5'te tek yere toplanacak):
  - Biçimleme: yz(), _img(), _png(), _yon()
  - Analiz girişleri: tara(), analiz()

## Aşama 3 — Raporlar (27.11.2026)
- `durum_raporu.py` + `durum_raporu.yml` (her gün 09:41 TSİ):
  - cumartesi haftalık, ayın 1'i aylık rapor.
  - 10 varlık: BIST 100, BIST 30, Dolar/TL, S&P 500, Nasdaq, VIX, ons altın, ons gümüş, Brent, BTC.
  - Kart + PDF Telegram'a gider; `donem/` altında yayınlanır; uygulamada Piyasalar sekmesinde görünür.
- Elle tetik: `.github/tetik/durum` dosyasına `haftalik` ya da `aylik` yazıp main'e push.
- BIST kapanış özeti: uygulama zaten gösteriyordu; eksikliğin sebebi Yahoo gecikmesiyle atlanan bültendi (Aşama 1'de düzeldi).
- Logolar:
  - Kripto: spothq/cryptocurrency-icons (CC0) uygun.
  - Hisse logoları (BIST + ABD): logo.dev ücretsiz plan, publishable anahtar `logolar.LOGO_DEV`. 12/12 test hissesinde gerçek logo geldi.
  - Kişisel kullanımda atıf gerekmiyor; ticari kullanıma geçilirse sayfaya "Logos provided by Logo.dev" bağlantısı eklenmeli.
  - Gizli anahtar (sk_) kullanılmaz; kullanıcıya yenilemesi söylendi.

## Aşama 4 — Telegram tasarımı (27.11.2026)
- Bildirimlerin hepsi KATKAY kartıyla gidiyor:
  - fırsat, toplu fırsat, takip, karne, portföy uyarısı
  - alarm, haber etkisi, takvim
  - kapanış bülteni, yabancı akışı, sabah özeti, durum raporu
- Düz metin yalnızca kart çizilemezse son çare.
- Fırsat kartı: yeni teyitler gösteriliyor ve kart teyit satırı arttıkça uzuyor. Grafik çizilemezse `kapanis.sade_firsat_gonder` grafiksiz kart gönderir.
- Kripto logoları: `logolar.py` + `varlik/kripto/` (CC0).

## Aşama 5 — Arayüz ve kod sağlığı (27.11.2026)
- Uygulama dört ana bölümde; alt menü bunlara gidiyor:
  - Ana Sayfa: Piyasalar, Haberler, Takvim
  - Keşfet: Fırsatlar, Hisse, Teknik, Tarayıcı, Emtia & Kripto, Bebek, Karşılaştır
  - Portföy: Varlıklarım, Performans
  - Takip: Favoriler, Alarmlar
- Ana sayfa: yatay piyasa şeridi (`mini_kart`), günün fırsatları (`gunun_firsatlari`, `firsat_mini`).
- Varlık sayfası (Keşfet › Teknik): `varlik_baslik`, `seviye_karti`, `katkay_notu`. Stiller `uygulama_stil.py` içinde (.vb, .sv, .kn, .mk, .fk).
- Testler: `tests/test_hesaplar.py` (pytest).
  - Kapsam: veri tazeliği, işlem simülasyonu (boşluklu stop dahil), rejim, ileriye bakmama, logolar, sesli özet okunuşu, biçimler.
  - Her push'ta `testler.yml` içinde ruff (tanımsız ad, sözdizimi) ile birlikte çalışır.
- Ortak biçimler: `bicim.py` (yuzde, sayi). firsat.yz, haber.yz ve durum_raporu bunu kullanır.
- Veri katmanı kararı: ayrı bir katman kurulmadı.
  - Uygulamada her veri okuması `st.cache_data` ile zaten önbellekte.
  - GitHub işleri birbirinden bağımsız süreçler; aynı süreç içinde aynı veri iki kez indirilmiyor.
  - Gerçek sorun veri tazeliğiydi; o `gun_ici_tamamla` ile tek yerde çözüldü.
- Arayüz testleri GitHub Actions'ta gerçek tarayıcıyla (playwright, 390 px telefon) yapıldı.

## Sıradaki aşamalar
1. ~~Aşama 1: envanter ve veri denetimi~~ (bu dosya)
2. Aşama 2: Fırsat motoru
   - Rejim filtresi, price action ve piyasa yapısı teyidi, oynaklığa göre stop, 100 puanlık model.
   - Her kural geçmiş testle doğrulanır (vectorbt).
3. Aşama 3: Yeni raporlar
   - BIST kapanış özeti uygulamada.
   - 10 varlık için haftalık ve aylık durum raporu, hedef fiyatlarla.
4. Aşama 4: Tüm Telegram bildirimleri KATKAY tasarımında.
5. ~~Aşama 5: 4 ana bölüm, varlık sayfası, testler (pytest, ruff)~~
6. Gemini anahtarı eklenince: yapay zekâ yorumu (OmniRoute üzerinden ya da doğrudan).

## 27 Kasım 2026
- Kripto logoları artık logo.dev'den (`logolar.kripto_logo_url`); hata olursa yerel CC0 set.
- Tüm Telegram kartlarında satır başında varlık logosu (`bildirim_karti` satırında "logo": (kod, piyasa)).
  Endeks ve emtiada logo yok, renkli nokta kalır.
  Kapsam: alarm, takip, toplu fırsat, haber, durum raporu.
- Tema altın-siyah (`.streamlit/config.toml`); radyolar hap görünümünde.
- Ana sayfa üstüne boğa-ayı görseli geri eklendi (`.hk`, `varlik/hero.jpg`).
- 32 bölümlük talimatın eksik analizi ve yeni aşamalar: `docs/YOL_HARITASI.md`.

## Aşama 6 (27 Kasım 2026)
- `veri_kalite.py`: her fiyata anlık / gecikmeli / kapanış / bayat etiketi; seans saatleri (BIST, ABD, emtia/döviz 24/5, kripto 7/24).
  Ayrıca kaynak + yedek tablosu (`KAYNAKLAR`).
- `bist_makro.piyasa_paneli`: her kalemde zaman (UTC), kaynak ve tür var.
  Bitcoin ve Ethereum için birincil kaynak Binance (anlık), yedek Yahoo.
- `makro_tr.py`: TCMB'nin herkese açık tablolarından TÜFE (yıllık/aylık) ve politika faizi; reel faiz hesabı.
  Yedekler: EVDS, ardından son kayıtlı değer ("bayat").
  Sabah özeti işi her gün `makro/tr_makro.json`'u bülten dalına yazar.
- Uygulama:
  - Mini kartlarda etiket.
  - Ana sayfada "Türkiye makro" kartı.
  - Takip altında "Veri kaynakları ve gecikmeler".
  - Model enflasyonu TCMB'den otomatik alınır.
- Telegram sabah özetine "Türkiye: TÜFE … · Politika faizi … · Reel faiz …" maddesi eklendi.
- Doğrulama (27.11):
  - TCMB'den TÜFE %29,77 (Ekim) ve faiz %36 (23.10) çekildi; faiz haberlerle teyitli.
  - ABD 10Y faizi Yahoo'da 25.11'de kalmış, doğru biçimde "bayat" etiketlendi.

## Aşama 7 (27 Kasım 2026)
- `teknik_ek.py`:
  - Göstergeler: WMA, HMA, Heikin Ashi, RVOL.
  - ATR zigzag (teyitli salınımlar).
  - Harmonik formasyonlar: Gartley, Bat, Butterfly, Crab, Deep Crab, Shark, Cypher, AB=CD; tolerans `TOL`.
  - Emir bloğu (aktif / test edildi / geçersiz), kırıcı blok, eşit tepe/dip, premium/iskonto.
  - Test: kesilmiş veriyle tam veri aynı tetikleri veriyor, yani geleceğe bakmıyor.
- Geçmiş test (Actions, 6 piyasa/dilim, 100 bin+ olay). Canlıda açılanlar `firsat.EK_KURULUM`'da:
  - BIST G: OB, BREAKER, HARM (AL).
  - BIST 4S: BREAKER, HARM.
  - ABD G/H: BREAKER, HARM.
  - Kripto G: HARM SAT.
  - Kripto 4S'te hiçbiri tutmadı.
  - RVOL ayrı filtre olmadı; mevcut "Hacim x" teyidiyle aynı bilgi.
- Analiz sayfası ve PDF:
  - SMC çipleri, grafikte OB kutuları, harmonik PRZ ve eşit tepe/dip çizgileri.
  - Heikin Ashi seçeneği.
  - Sinyaller kart görünümünde.
- Alarmlar: "Yeni formasyon / kırılım" alarmı ve portföy uyarıları harmonik, emir bloğu ve kırıcı blok sinyallerini de kapsıyor.
- Ana sayfa düğmeleri: "Analiz" Keşfet › Hisse araştırma raporunu açar; "Seviye" Keşfet › Teknik'in seviyeler bölümünü açar.

## Fiyat düzeltmesi (27 Kasım 2026 akşam)
- Sorun: BIST'in resmi kapanışı 18:00–18:10 kapanış seansında oluşur, Yahoo'nun 15 dk ve 1 dk verisinde bu seans yok.
  `gun_ici_tamamla` ve `canli_guncelle`, günlük bardaki doğru kapanışı gün içi son fiyatla eziyordu.
  Örnek: XU100 10.970,81 yerine 10.977,01; THYAO 313 yerine 314.
- Düzeltme:
  - Günlük bar varsa gün içi veri yalnız eksik günleri tamamlar.
  - `canli_guncelle` piyasa kapalıyken dokunmaz.
  - `alarm.anlik` günlük kapanışı esas alır.
  - Kapanış işinde saatlik BIST verisinin son mumuna resmi kapanış yazılır (`kapanis.resmi_kapanis_uygula`).
- Altın: Yahoo GC=F vadeli, spotun yaklaşık %1 üstünde.
  Ons altın artık Binance PAXG (spot); GC=F serisi spota ölçekleniyor (`bist_makro.altin_spot_olcekle`).
  Gram altın = spot ons × USD/TRY ÷ 31,1035. Kapalıçarşı fiyatı yerel prim nedeniyle yaklaşık %1–1,5 yüksek olabilir.
- Doğrulama (Actions, 27.11 akşam):
  - Endeksler: XU100 10.977,01 (+%2,18), XU030 13.763,83 (+%2,31); ikisi de resmi kapanışla aynı.
  - Hisseler: THYAO 314, ASELS 332, GARAN 138,10, BIMAS 370,75, TUPRS 330, KCHOL 189,40, AKBNK 59,95.
- Bilinen: Gümüş ve petrol vadeli kontrat; ABD'de Şükran Günü'nde (26.11) günlük bar olmadığı için günlük değişim iki günlük.

## Aşama 8 ve Telegram düzeltmesi (27 Kasım 2026)
- `tarayici.py`: her kapanış bülteni `tarama/<piyasa>.csv` yazar (yayinla ALT_BIRIM'de "tarama", dosya bazında birleşir).
  - Sütunlar: fiyat, değişim, hacim, RVOL, RSI, ATR%, ADX, EMA sırası, yapı, günlük/haftalık görünüm ve çoklu zaman uyumu, RS, Fib, destek/direnç uzaklığı, FVG, BOS/CHoCH, likidite süpürme, emir bloğu, harmonik, premium/iskonto.
  - Son sinyal: kurulum, tarih, fiyat, yaş, sinyalden beri değişim.
- Uygulama Keşfet › Tarayıcı › "Teknik tarama":
  - Piyasa seçimi, 9 hazır şablon, istediğin koşulları VE ile birleştirme, sıralama.
  - Satırdan teknik analize geçiş.
  - Şablon kaydetme: adres satırında `?tarama=` olarak saklanır.
- İlk tablolar Actions'ta üretildi (BIST 628, ABD, kripto, emtia).
- Telegram:
  - Kart açıklaması 1000 karakterden HTML etiketinin ortasından kesiliyordu. Telegram kartı reddediyor, sistem düz metne düşüyordu (haber etkisi).
  - Düzeltme: `tg.guvenli_aciklama` (satır sonundan keser, açık etiketleri kapatır) ve HTML hatasında düz metinle tekrar deneme.
  - Açıklamalar tek satırlık başlık ve bağlantılar oldu; içerik kartta.
  - Kartlarda mavi/turkuaz yerine altın. Sabah kartındaki alt boşluk kırpılıyor.

## Aşama 9 (27 Kasım 2026)
- `sanal.py`:
  - `pozisyon_boyutu`: risk tutarı = portföy × risk %; birim risk = stop mesafesi + giriş × (2×komisyon + kayma).
    Adet piyasaya göre aşağı yuvarlanır (BIST/ABD tam adet, kripto 6 hane). Pozisyon portföyü aşarsa sınırlanır; hedeflerin R'si hesaplanır.
  - Sanal defter yalnız ekleme mantığında: açılış, kısmi/tam kapanış, iptal (silme yok).
    Değerleme `alarm.anlik` fiyatıyla; USD pozisyonlar USD/TRY ile TL'ye çevrilir.
- Saklama:
  - Defter yalnız cihazın tarayıcı deposunda (localStorage "katkay_sanal").
  - İlk açılışta gizli kutu `kk_sanal` üzerinden Python'a aktarılır (yeniden denemeli); her değişiklikte depoya yazılır.
  - JSON yedek indirme/yükleme var. GitHub'a ya da sunucuya hiçbir şey yazılmaz.
- Uygulama:
  - Portföy › "Sanal işlem" ve "Risk hesaplayıcı" sekmeleri.
  - Fırsat kartlarında "Sanal işlem aç" (plan aktarılır, %1 riske göre adet önerilir).
  - Teknik analiz sonucunda "Pozisyon büyüklüğü hesapla" (giriş = fiyat, stop = en yakın destek, ATR stop önerileri, hedef = dirençler).
- Test (Actions, telefon görünümü):
  - İşlem açıldı, sayfa yenilendi, işlem cihaz deposundan geri geldi.
  - Hesaplayıcı: 100.000 TL, %1, 314/300 → 64 adet, risk 996 TL.

## Aşama 10 (27 Kasım 2026)
- `alarm.kurallar` yeni sözdizimi:
  - Teknik: `KOD EMA 20/50`, `KOD HACIM > 2`, `KOD FIB 0.618`, `KOD DESTEK|DIRENC|KIRILIM`, `KOD FVG`, `KOD BOS`, `KOD HARMONIK`, `KOD SINYAL`.
  - Diğer: `KOD TEMEL`, `TAKVIM [ÜLKE]`, `PORTFOY RISK 10`.
- `alarm.teknik_alarm` günlük `tf_analiz` çıktısından değerlendirir.
  - Mum kapanmadıysa mesaja "kapanış teyidi bekleniyor" eklenir.
  - Aynı olay aynı gün tekrar gönderilmez (durum anahtarı).
- Diğer türlerin çalışması:
  - TEMEL: İş Yatırım'daki son dönem günde bir kontrol edilir.
  - TAKVIM: bülten dalındaki `haber/takvim.json`'dan, açıklamaya 75 dk kala.
  - PORTFOY RISK: portfoy.txt toplam zararı.
- Alarm geçmişi 300 kayıt; uygulamada arama var. Kural ekleme ekranı tüm türleri kapsar.
- Varsayılan kurallara `TAKVIM` eklendi.
- Kuru çalıştırma (Actions, gerçek veri): 13 kural 15 sn; ikinci turda tekrar bildirim 0.


## Aşama 10b — QuantDinger göstergeleri (28.11.2026)
- `qd_calistir.py`: QuantDinger betiklerini (df/params → output.signals) varsayılan ayarla çalıştırır; ana iş parçacığında 8 sn zaman aşımı.
- `arastirma_qd.py` + `.github/workflows/qd_arastirma.yml`: boyama (gerçek zaman) testi, tarih eşlemeli Monte Carlo, 4 dönem kontrolü, BH-FDR, kör %20.
- Kabul edilen 12 gösterge `qd_kabul.json`'da; betikler `qd_kutuphane/` (NOTICE + Apache-2.0).
- Bağlı olduğu yerler: fırsat motoru (`firsat.varlik_tara` → kapanış taramaları, Telegram fırsat kartları, Seçki, Günün fırsatları,
  portföy ters sinyal uyarısı), tarayıcı (`tarayici.son_sinyal` → SINYAL alarmı), teknik analiz gösterge karnesi ve sinyal listesi
  (`bist_teknik.tf_analiz(..., tur)` → uygulama Teknik sekmesi ve teknik PDF), PDF sözlüğü, portföy alarmında ters sinyal anahtarı "QD:".

## Aşama 10c (28.11.2026)
- `rejim.py`: kapanis.rejim_turu (BIST/ABD kapanış bülteninden sonra) → `rejim/{p}.json` (yayinla ALT_BIRIM'de), kart değişimde/Cuma.
  Uygulama: rejim_paneli (Ekonomi; kısa satır Seçki ve Günün fırsatları), sabah.py izlenecekler maddesi.
- `teknik_ek.vcp_tetik / momentum_tetik / ep_tetik` → `firsat.tetikler(ek=...)`; açık olanlar EK_KURULUM'da.
  Bağlı yerler: fırsat motoru (kapanış, Telegram kartı, Seçki, Günün fırsatları, kurulum istatistikleri, portföy SAT uyarısı),
  tarayıcı + SINYAL alarmı, teknik analiz karnesi/sinyal listesi (firsat.yeni_kurulum_durumu → tf_analiz), PDF sözlüğü, alarm anahtarı "Kurulum:".
- arastirma_qd.py: R [−5, +3] kırpılır, bozuk fiyatlı varlıklar atlanır (±%60 günlük sıçrama / ≤0 fiyat).
- Disiplin araçları: sanal.kontrol_listesi / dusus_sigortasi / gunluk_ekle ("not" olayı, ref) / haftalik_ozet; defter["ayar"].
  Açılışta "kontrol" (puan + uyarılar) olaya yazılır; stop ve neden zorunlu, diğer kırmızılar "bilerek esnetiyorum" onayıyla.

## Aşama 11 (28.11.2026)
- korelasyon.py (sabah_ozet.yml adımı) → korelasyon/ozet.json; app.korelasyon_bolumu (Ekonomi); sabah.izlenecekler kırılma maddesi;
  bist_teknik.goreceli_satirlar (tf_analiz G, tur ile) → karne + PDF. Sayfa dili "tr" (CSS büyük harfte İ).

## Anlık emtia (28.11.2026, kullanıcı isteği; Firecrawl değerlendirmesi sonrası)
- Firecrawl/firecrawl-mcp-server değerlendirildi: genel web kazıyıcı, piyasa verisi yok; BIST anlık veri lisanslı → kazınmaz (kural).
  Firecrawl AGPL-3.0 ve ağır öz-barındırma (Playwright, Redis, RabbitMQ, PostgreSQL); kullanılmadı.
- canli_emtia.py: OKX / Bitget herkese açık TradFi sürekli vadeli kontratları (GUMUS, PLATIN, BAKIR, WTI, DOGALGAZ); Yahoo'ya göre %10 sapma
  ve 15 dk tazelik koruması, yedek Yahoo. Binance XAU/XAG ABD'den 451 (kullanılmaz); Bybit 403. Brent için açık anlık kaynak yok.
  Bağlı: bist_makro.piyasa_paneli (kaynak "OKX/Bitget 7/24 türev", tur kripto), alarm.anlik, app.ana_satirlar emtia satırları, veri_kalite.KAYNAKLAR.

## Yorum katmanı (28.11.2026)
- llm_katman.py: Gemini (ücretsiz katman, GEMINI_API_KEY; açık "flash" modeli API'den seçilir) → yedek Groq (GROQ_API_KEY).
  Anahtarlar YALNIZ Streamlit Secrets / GitHub Secrets'ta; kullanıcıdan değer istenmez. Modele yalnız herkese açık piyasa raporu gider.
  dogrula(): çıktıdaki her sayı girdide geçmeli, yoksa metin atılır. app.ekip_yorum 6 saat önbellek. Anahtar yoksa kural tabanlı metin.

## Aşama 16 — aracı kurum, yalnız okuma (28.11.2026)
- ekstre.py: coz(bayt, ad, kodlar) → [(kod, adet, maliyet)]; başlık sütunu arama, olmazsa satır satır (PDF: pypdf). app._ekstre_aktar → pf_metin.
- PWA Binance cüzdanı: localStorage "kk_binance_okuma"; wss://ws-api.binance.com:443/ws-api/v3 account.status (omitZeroBalances);
  zaman damgası data-api /api/v3/time'dan. Anahtar değerleri asla depoya/sunucuya/sohbete gelmez.
- PWA güncelleme: sw.js SURUM her değişiklikte artırılır; sayfa ağ-önce, controllerchange'de bir kez yenilenir.

## Hızlı uygulama 1. adım + veri düzeltmeleri (28.11.2026)
- Karneler: karne.py → bulten/karne/<bist|abd|kripto|emtia>/<kod>.json + liste.json. Kapanış taraması (teknik_bulten._yaz) her piyasada
  tüm evrenin karnesini yazar; karne.yml (4'lü matris, 12:10 TSİ + elle) gün ortası tazeler, rejim ve dünya özetini de günceller (Telegram yok).
  Evren: BIST ~630, ABD ~1900 (likit), kripto ~660, emtia 16. yayinla ALT_BIRIM'e "karne" eklendi.
- VERİ HATASI (düzeltildi): Yahoo bazı günlerin satırını kapanışı NaN verir (27.11.2026 BIST hisseleri). gun_ici_tamamla ve canli_guncelle
  bu satırı "var" sayıp günü tamamlamıyordu → analizler bir önceki günde kalıyordu. Artık NaN satırlar atılıp gün içi veriden kuruluyor;
  BIST piyasa kapalıyken tek varlıkta resmi kapanış fast_info.lastPrice ile. dunya._indir de 15 dk veriyle tamamlanıyor.
- VERİ HATASI (düzeltildi): rejim.genislik — tek hissenin tatil satırı (30–31.05.2026) 200 günlük genişliği aylarca %0 yapıyordu;
  yalnız hisselerin en az yarısının işlem gördüğü günler kullanılıyor.

- Canlı fiyatlar (canli.py, canli.yml): seans açıkken 15 dk'da bir canli/<bist|abd|emtia>.json; BIST kapanış sonrası resmi kapanış (fast_info).
  Hızlı uygulama canlı fiyatı yalnız karneden yeniyse gösterir; kripto fiyatları tarayıcıda Binance'ten. Analiz metni kapanış/12:10/18:10 karnesinden.
- Hızlı uygulama 2. adım (28.11.2026): Portföy sekmesi — Varlıklarım (kk_pf_metin), Sanal işlem (kk_sanal: sanal.py ile aynı olay biçimi,
  pozisyon_boyutu/kontrol_listesi/dusus_sigortasi JS karşılıkları; yedek dosyası tam uygulamayla iki yönlü uyumlu), Takip (kk_takip), Risk hesap.
  Hepsi localStorage'da, yalnız telefonda.
- Hızlı uygulama 3. adım (28.11.2026): Piyasa sekmesi alt bölümleri — Genel, Takvim (haber/takvim*.json, Türkçe adlar), Ekonomi (makro/tr_makro,
  yabanci/akis, donem/haftalik), Tarayıcı (tarama/<pz>.csv; tarayici.ALANLAR/HAZIR → docs/pwa_veri.json, pwa_veri.py ile üretilir, test denetler),
  Karşılaştır (karnelerden, tarihe göre hizalı). Fırsatlar: Açık / Son taramalar / Performans (gecmis + istatistik). Özet: sabah özeti + ses.
  Tam uygulamada kalan (sunucu gerektiren): Hisse temel analizi, Bebek taraması, PDF raporlar, alarm tanımlama.
- Telegram A–Z yeni tasarım (28.11.2026): kart.ust_bant (logo + KATKAY YATIRIM + kart türü, sağda tarih), kart.bolum_baslik (aralıklı başlık +
  solan altın çizgi), kart.alt_bant (uygulama adresi + yasal not); bildirim_karti ızgara bölümü (izgara=True). Bütün kartlar bunları kullanır
  (fırsat, bülten, bildirim tabanlı tüm kartlar, sabah). Her mesajın altında hızlı uygulamayı açan düğme: tg.uygulama_dugme (fırsat → #v/KOD,
  alarm → #bildirim, rejim/dünya/… → #piyasa). Düğme reddedilirse mesaj düğmesiz gider.
- Fırsat performansı incelemesi (28.11.2026): kapanan 21 fırsatın 20'si kripto 4S, 17'si SAT; 24–27.11 kripto toparlanmasında birlikte stop
  (BTC rejim filtresi SAT'a izin veriyordu). 4'ü tokenleştirilmiş hisseydi (XSPCX, SPCXB, QQQB, XQQQ). Önlemler: bist_kripto.hisse_tokeni_mu
  geniş ABD listesiyle (142 token daha elendi, _GERCEK_KRIPTO istisnaları), kapanis.yogunluk_siniri (YON_YENI / YON_ACIK). Kurulum
  istatistikleri (geçmiş test) değiştirilmedi: GERI|-1|4S n=2793, H1 %51, ort +0,09R — canlı örnek henüz istatistiksel olarak anlamlı değil.
- Temel / Bebek / PDF (28.11.2026): temel.py (temel.yml, 06:40 TSİ) → bulten/temel/{bist,abd,bebek}.json (br.tara; ABD en likit 300; Yahoo hız sınırı için _sabirli sarmalayıcı: bekle-yeniden dene, BIST isci=3 → 629/629;
  bebek: EV.bebekler + bebek_skoru, derin analiz temel satırlarından). pdf_uret.py (pdf.yml, 05:20 TSİ) → teknik ve araştırma PDF'leri
  GitHub sürüm "raporlar" eklerine (--clobber), dizin bulten/pdf/{teknik,arastirma}.json. Hızlı uygulama: varlık sayfasında temel bölüm ve
  PDF düğmeleri, Piyasa › Temel (değer sıralaması, bebekler, genç, küçük).
- Kripto / emtia temel (28.11.2026): temel_varlik.py (temel.yml matrisi kripto, emtia) → bulten/temel/{kripto,emtia}.json. bist_varlik.analiz
  (detay=False) + kripto: CoinGecko markets (arz, FDV, hacim/PD, ATH, 7g/30g/1y), ilk 60'ta OKX türev (turev_verisi, KR.vadeli) ve DefiLlama
  (KR.protokol); "Temel puan" (liste içi yüzdelik: büyüklük %25, likidite %20, PD/FDV %20, potansiyel %15, skor %20); stablecoin, hisse tokeni
  ve CoinGecko dışı coinler "Not" ile puansız. Emtia: dunya.vade_yapisi(liste) tüm 16 emtia için, CFTC COT (publicreporting.cftc.gov 6dca-aqww,
  COT_KOD), mevsimsellik, altın/gümüş oranı. temel.yml workflow_dispatch input "piyasalar" (JSON liste).
- PWA: varlikTemelHtml / varlikTemelListe; Piyasa › Temel çipleri Kripto ve Emtia; derin bağlantı #piyasa/<alt>[/<mod>] (altRota).
  BIST değer sıralamasında F/K < 1 (hatalı veri: ISATR vb.) elenir.
- Telegram: temel_bildirim.py, sabah.py içinden aynı Bot ile sabah kartından sonra "Temel özet" kartı (BIST değerinin altındaki 5, yeni halka
  arzlar, kripto ilk 100'de temel puanı en yüksek 3, emtia COT/backwardation aşırılıkları); düğme #piyasa/temel (tg.UYG_BOLUM "temel").
- Temel karne (28.11.2026): temel_karne.py (sabah_ozet.yml, sabah.py'den önce) → bulten/temel/{gecmis (100 gün liste+fiyat arşivi), karne
  (1H/1A/3A: liste vs eşit ağırlıklı evren, fark, geçme oranı), degisim (dünden bugüne: listeye giren, COT aşırılığı, kripto puan ±20)}.json.
  temel_bildirim kartının başında "Dünden bugüne değişenler". PWA: Piyasa › Temel › Karne; Özet'te #pf-temel (pfTemelUyari: portföy/sanal/
  takip varlıklarının görüş-puan değişimi, LS kk_temel_gordum; ilk açılışta yalnız kaydeder, ±15 puan veya görüş değişimi uyarır).

## FiboAyna (kullanıcının TradingView göstergesi) — 28.11.2026
- Kaynak: kullanıcının Pine v6 "FiboAyna Tarayıcı" kodu (PDF olarak verildi). Yalnız YAPI (f_find, f_refTop, f_struct, f_d, f_stgCode, f_zoneP,
  f_extra), BÖLGELER (PDA-1/PDA-2/GZ/alım bölgesi/stop, f_scan'in bölge kısmı), BOĞA ÇİZGİSİ (haftalık VIDYA 5, f_htf) ve VIDYA 5-8-14 bulutu /
  HO tablosu (f_vidya, f_htf) Python'a birebir çevrildi. Göstergenin BIST puanlama/tarama/formasyon kısmı KULLANILMAZ (kullanıcı isteği).
  Kurallar ve sabitler referanslarla düzeltilmiştir: DEĞİŞTİRİLMEZ. Doğrulama: BTC 1=87.395 / stop 57.800 ve ETH 1.505/2.807 kod yorumlarındaki
  referanslarla aynı çıktı.
- GİZLİLİK: kod depoda yalnız şifreli (ozel/fibo.enc, Fernet). Anahtar GitHub Secrets FIBO_ANAHTAR (kullanıcı ekledi). fibo_yukle.py paketi
  çalışma anında geçici klasöre açar. Düz metin kaynak yalnız oturumda (/home/claude/.ozel) vardı; ileride değişiklik için kullanıcıdan anahtarı
  ya da paketi açmak gerekir. Sonuçlar (iş çıktıları) da şifreli: fibo-sonuc dalı (fibo-<pz>.enc, fibo-analiz.enc). Loglara kural yazılmaz.
- Paket: fibo_cekirdek.py (çekirdek; numba, düz mumda ZigZag dizisi 2n+2, sıfıra bölme = na), fibo_arastirma.py (geçmiş test, K0 rastgele
  giriş kontrol grubu), fibo_analiz.py, fibo_tarama.py (günlük tarama, kayıt, seri), fibo_model.json (ekibin seçimi + puan modeli).
- Araştırma sonucu (2019-23 eğitim / 2024-26 sınama, aynı çıkış kuralıyla rastgele girişe göre fark): kripto "bölge dönüşü" (B2/B3/B4)
  +0,1…+0,24R iki dönemde de; BIST bulut trendi (T2, bulut çıkışı) ve bölge dönüşü +0,06…+0,10R (sınamada zayıfladı); ABD bulut trendi +0,05…
  +0,09R; emtia T2 (az örnek). GZ tepkisi (B5) ve tek başına çıkış uyarıları (Boğa altı vb.) işe yaramadı. Puan (ridge, beklenen R) yalnız
  kripto ve ABD'de sınamada doğrulandı; BIST/emtia'da puan gösterilmez (puan_gecerli=False).
- Günlük: fibo_tarama.yml (18:50 BIST, 00:45 ABD+emtia, 03:15 kripto) → bulten/fibo/{<pz>.json, kayit_<pz>.json (FiboAyna'nın ayrı performans
  defteri), s_<pz>/<kod>.json (VIDYA serileri)}. Normal fırsat sisteminden tamamen bağımsız.
- PWA: Fırsatlar › FiboAyna (Sinyaller / Performans), varlık sayfasında FiboAyna kartı + HO tablosu.
- QuantDinger (kullanıcının fork'u): BIST verisi yok. saglamlik.py = deflated Sharpe, PBO, blok bootstrap (Apache-2.0, kaynak belirtildi).
- Twelve Data: BIST yalnız gün sonu (Grow planı); canlı BIST lisanslı — alınmadı.

## TradingView grafikleri (PWA) — 28.11.2026
- Varlık sayfasında TradingView Lightweight Charts™ 4.2.0 (jsDelivr, SW önbelleği; Apache-2.0, attributionLogo açık): mum, SMA 20/50/200,
  FiboAyna seviyeleri (Pine renkleri), PDA/GZ/stop/Boğa fiyat çizgileri, VIDYA 5-8-14, sinyal işareti; katman düğmeleri LS kk_grafik_kat.
  Kütüphane yüklenemezse eski SVG grafik kalır.

## Otomatik sanal hesaplar — 28.11.2026
- oto_sanal.py (oto_sanal.yml, 2 saatte bir) → bulten/oto/<firsat|fibo>_<bist|abd|emtia|kripto_spot|kripto_vadeli>.json. Fırsat ve FiboAyna için
  ayrı hesaplar; işlem yaşam döngüsü kaynaktan (R), hesap yalnız para yönetimi: BIST 100 bin TL / 20 bin, diğer 1000 $ / 200 $, en çok 5,
  puan sırası. Kripto spot yalnız AL; vadeli izole, kaldıraç 20/10/5 içinden stop×L ≤ 0,5 ve tasfiye ≥ 1,5×stop olan en yüksek (yoksa girilmez).
  Hesaplar 28.11.2026'dan sonraki sinyallerle başlar. PWA: Portföy › Oto hesaplar. Elle sanal defterden (kk_sanal) ayrı.

## 28.11.2026 akşam — puan modelleri, yapay zekâ, bildirimler
- FiboAyna puanı: ekip her piyasa için ayrı ridge modeli kurdu (piyasa bağlamı: endeks Boğa/bulut, endeks r20/r60, göreli güç, hacim; ayrıca StochRSI K ve WaveTrend özellik olarak). Fırsat = yalnız 65+ puan (PWA fiboBolum filtresi, oto_sanal MIN_PUAN=65).
  - Sınama (2024-26) 65+ puanlı: kripto +0,32R (altı −0,17R), BIST +0,23R (altı +0,06R; 2026'da −0,36R zayıf), ABD +0,38R (altı +0,15R, her yıl artı). Emtia: veri az, model sıralamadı → puansız, fırsata girmez.
  - ABD seçimi: T2 bulut, T1 bulut, T4 bulut (Boğa+bulut+WaveTrend), B6 r2 (bölge + WaveTrend aşırı satım dönüşü). WT/StochRSI sinyalleri diğer piyasalarda sınamayı geçmedi.
- Yapay zekâ yorumu (yz_yorum.yml): OmniRoute (npm, headless, 127.0.0.1) rastgele istemci anahtarıyla (OMNIROUTE_ISTEMCI, maskeli); model doğrudan Gemini'nin seçtiği açık flash modeli (gemini/<ad>). Ön deneme 200 değilse ya da bir istek zaman aşımına uğrarsa o çalıştırmada doğrudan Gemini'ye geçilir.
- Bildirimler: alarm.py tekrar_suz — aynı olay (sayılar ayıklanmış metin) 20 saat içinde ikinci kez gönderilmez (iğne 4 saat). PWA üst bant: türe göre süre (portföy 24s, formasyon 18s, hareket 10s, iğne 2s), aynı olay tekilleştirilir, en çok 3, her biri telefonda bir kez düşer (kk_bant_gorulen), ✕ ile kapanır.
- skills reposu (vercel-labs/skills fork): yalnız yetenek kurma CLI'ı ve find-skills; projeye eklenmedi.

## 28.11.2026 gece — strateji fabrikası (FiboAyna v3), Aşama 17, 7. rol
- Ekip 7 rol: + **strateji mühendisi** (arastirma_ekibi.ROLLER["strateji"]): WT / StochRSI durumu, piyasada geçerli puan modeli ve sınamayı geçen kurulumlar.
- **FiboAyna v3** (şifreli paket): fibo_arastirma.calistir3 → panel (tetik A_/S_, filtre F_, çıkış RA_/RS_: yapi, r2, r3, boga, bulut, iz=3ATR iz süren, k1=1R'de yarı, s10; numba sim; stop en az 1 ATR, açılış stopa 0,5 ATR'den yakınsa işlem yok).
  fibo_fabrika: ~21 bin aday (tetik × ≤2 filtre × çıkış, alış+açığa satış), aynı filtre/çıkışla rastgele kontrol, sembol başına tek işlem, kapılar: n, fark ≥ 0,05R, t ≥ 3, mutlak R ≥ 0,05, iki yarı + son 2 yıl artı; rejim kapısı; ileri yürüyen sınama 2022-26; PBO; ridge puan (mutlak / aynı gün göreli / karışık, sınamada seçilir). Veri temizliği: |R|>30 ya da |getiri|>%300 atılır, R −5…+10 kırpılır (BIST'te Yahoo fiyat sıçramaları milyarlarca R üretiyordu).
  İş akışı fibo_fabrika.yml (aylık 1'inde 23:00 TSİ; yalniz_fabrika=1 ile paneli yeniden üretmeden). Model fibo-sonuc/fibo-model3.enc; fibo_tarama.yml onu çözüp `tara3` çalıştırır (yoksa eski tarama). Defter kayit3 aynı sim ile kapatır; canlıda 20 işlemde ort. < −0,15R strateji askıya.
  İlk sonuç: BIST 5 AL, ABD 5 AL (puan modeli geçmedi → fırsat yok), kripto 5 AL + 3 SAT (puan geçerli; PBO 0,47 yüksek), emtia 1 SAT (puansız). Stratejilerin çoğu Stokastik RSI / WaveTrend içeriyor.
- **Aşama 17 (normal fırsatlar)**: teknik_ek.stoch_rsi / wavetrend; gostergeler SRSI_K/D, WT1/2; oylamaya WaveTrend, durum tablosuna WT ve StochRSI. firsat: WT, WTT, STOCH kurulumları (ek_kurulumlar firsat_model.json'dan), model puanı (model_ozellik + model_puan, ≥65), teyitlerde WT/StochRSI. arastirma17.py + arastirma17.yml → arastirma-cikti/f17. Sonuç: yeni kurulumlar ABD G (WT), BIST 4S (STOCH, WT, WTT), BIST H (WTT), emtia G (WT, WTT), kripto G SAT (STOCH); model puanı BIST 4S (AL+SAT) ve kripto G AL'da geçerli, diğerlerinde kural puanı sürer.
- Oto hesaplar: spot yalnız AL, vadelide aynı yönde ≤3, düşüş freni (−%15 → 75+, −%25 → dur), kâr faktörü / ort. R / kayıp serisi.
- İncelenen: day-trader-skill ve trader-skill (MIT, Jake Schincariol). Önerilen: Zaman Makinesi (olasılık), 13F ünlü yatırımcılar, 8-K bildirimleri, Kongre (House PTR) — kullanıcı onayı bekleniyor.
- **Zaman Makinesi** (zaman_makinesi.py, fikir day-trader-skill MIT): son 500 mumdan 5'li blok önyükleme, 10.000 senaryo → önce hedef / önce stop / hiçbiri, ort. R. Fırsat (H1, MAKS_BAR) ve FiboAyna (hedef yoksa 2R) sinyallerinde `zm`; Telegram metni + kartı, PWA satırı.
- **Portföy dengeleme** (PWA pfDenge): satır biçimi `KOD ADET @ MALİYET %HEDEF`; ±3/5/10 puan bandı, eşit ağırlık; nakit nötr öneri.
- SEC bilanço okuyucu: kullanıcı istemedi (28.11), temel.yml adımı kaldırıldı; sec_bilanco.py kullanılmıyor.
- **Grafik** Lightweight Charts 5.3.0: tek grafikte alt paneller (WaveTrend, Stok. RSI, RSI, MACD; tarayıcıda her zaman diliminde hesaplanır, kk_grafik_kat2), tam ekran (#tv-sar.tam, yatayda paneller sığar), createSeriesMarkers.
- **Sesli sabah özeti**: Gemini çok konuşmacılı TTS (model listeden: lite olmayan en yeni *tts*; şu an gemini-3.8-flash-tts), her konuşma sırası ayrı parça + speech_metadata (speaker, style), sesler Kore (Merve) / Charon (Erhan); yedek edge-tts (hız +%6), sonra gTTS. Gerçek kişi (dublaj sanatçısı) sesi taklit edilmez.
- **Model portföyler** (model_portfoy.py, model_portfoy.yml 20:40 TSİ; bulten/model/<gunluk|haftalik|aylik|yillik>.json): kaynaklar fırsat açık + FiboAyna (≥65, AL) + karne + temel + rejim; su doldurma ağırlık (risk eşitleme, varlık tavanı, rejim payı), kalan nakit; 7 rol notları; TL bazında getiri ve endeks kıyası, dönem sonu geçmişe yazılır. PWA Portföy › Model portföy, tam uygulamada Portföy sekmesinde açılır bölüm. MODEL_YENIDEN=1 aynı gün yeniden kurar.
- **Çıkış uyarıları** yalnız uygulamada (Telegram'a yok): son 4 gün kapanan Fırsat (gecmis.json) ve FiboAyna (kayit kapali) işlemleri; portföyündekiler üstte. Ana sayfa (3) ve Bildirimler (12). kayit3 artık neden (hedef / stop / bulut / Boğa / iz / süre) ve giris_tarih yazar; oto hesaplar FiboAyna'da giriş tarihine bakar.
- **Aşama 18 — Fırsat fabrikası** (firsat_fabrika.py, firsat_fabrika.yml aylık 2'si; çıktı arastirma-cikti/f18): her piyasa × 4S/G/H/A; kurulum × yön × ≤2 filtre (16 bayrak), rastgele kontrol, 5 dilimli ileri yürüyen sınama. firsat_model.json[pz|tf]["v2"]: secim, model, aktif_yonler (3 sınama diliminin hepsinde rastgeleden iyi). Canlı (firsat.fabrika/bayrak): aktif yönde yalnız seçilen birleşimler fırsat, eski Aşama 2 filtreleri devre dışı; v2 modeli geçerliyse puan (göreli/karışık: aynı tarama ortancası). İlk sonuç: aktif BIST 4S AL (model ✓), BIST G AL+SAT (model ✗ → kural puanı), kripto G AL (model ✓). H ve A zaman dilimlerinde ve ABD / emtiada güvenilir iyileşme bulunmadı → eski kurallar sürer.
- **Model portföy** her piyasa ayrı (model/<ufuk>_<bist|abd|kripto|emtia>.json) + karma (<ufuk>.json). Tek piyasada en az yatırım (TABAN: %40-60) ve en az varlık sayısı (EN_AZ); sinyal yetmezse ekip teknik+temel+momentumla eşik düşürerek doldurur; "tam_agirlik" (nakitsiz). Ağırlık: gerçek korelasyonla ERC, aylık/yıllıkta Riskfolio-Lib HRP; CVaR. Kripto: ilk 50, altın tokenleri hariç.
- **Gerçeklik raporu** (gerceklik.py, model_portfoy.yml içinde her akşam; bulten/gerceklik/rapor.json): FiboAyna stratejisi / fırsat kurulumu beklenen ↔ canlı, karar (az veri / uyumlu / sapıyor / askıda), oto hesaplar ve model portföyler QuantStats metrikleri. PWA Fırsatlar › Gerçeklik, tam uygulama Fırsatlar sekmesinde açılır bölüm.
- Kullanıcı forkları: erhankatkay-glitch/Riskfolio-Lib, erhankatkay-glitch/quantstats (PyPI'dan aynı paketler kuruluyor).
- **A–Z denetim (28.11)**: fırsat eşiği her yerde 65 (firsat.MIN_PUAN, oto_sanal, PWA, sabah özeti eski kayıtları da eler, README); fırsat metninde model puanı "(veri modeli)" etiketi; PDF sözlüğüne WaveTrend, Stok. RSI, model puanı, Zaman Makinesi. **Telegram'a tek yenilik**: model_tg.py — haftalık karma model portföy yeniden kurulduğu akşam (haftada bir) özet + piyasa bazında durum + gerçeklik raporu sapmaları; düğme #portfoy/model (PWA derin bağlantısı). Çıkış uyarıları ve diğer model ufukları Telegram'a gönderilmez (kalabalık olmasın).
- **04.12**: Telegram kartlarından uygulama adresi kaldırıldı (kullanıcı isteği; adres yalnız düğmede). Oto hesaplar düzeltildi (fibo kaynağında yorum satırı alanları yutuyordu → KeyError 'acik'); model portföy sanal hesapları eklendi (oto/model_<pz>_<ufuk>.json: her kuruluşta ağırlığı en yüksek 5, TL bazlı; PWA Portföy › Oto hesaplar › "Model portföy"). PWA grafiği: TradingView görünümünde FiboAyna katmanı (FiboKatman primitive; açık tema varsayılan, ☾/☀ düğmesi; HO tablosu katmanı). GRAMGUMUS (gram gümüş TL) eklendi. Kullanıcının Pine kodu (FiboAyna tarayıcı) sohbette paylaşıldı: açık repoya KONMAZ.
- **KESİN KURAL (kullanıcı, 04.12)**: FiboAyna çizim mantığı/kuralları ASLA değiştirilmez; yapı kullanıcının Pine kodundaki kurallarla birebir hesaplanır. Yalnız görünüm (renk, yazı, yerleşim) ayarlanabilir.

## 04.12.2026 — düzen, doğrulama, gecikme, uzman ekibi, Telegram portföy kartları
- **Fırsatlar sekmesi dört aile** (PWA): 🎯 Fırsatlar · 🪞 FiboAyna · 📊 Model portföyler · 🗂 Raporlar. Önce aile, sonra piyasa (pzSecili), sonra görünüm. Portföy sekmesi yalnız kişisel (varlık, sanal, takip, risk). R yanında % (rPct/rYz).
- **Ana göstergeler** (ana_grafik.py, canli.yml): BIST 100/30 TL ve $, emtia $ ve TL, ABD endeksleri; kripto BTC/ETH/SOL/XRP USDT+TL Binance canlı. Dokununca #g/<id> TradingView tarzı FiboAyna grafiği (fibo/ana.json, fibo_tarama.yml `ana` işi). Arama ana göstergeleri de bulur.
- **Şifreleme** (sifre.py): FiboAyna çıktıları FIBO_SIFRE ile PBKDF2-SHA256 + AES-256-GCM (KORUNAN listesi). Şifre varken şifrelenemeyen dosya YAYINLANMAZ (yayinla.py hatayı yukarı atar); cryptography requirements.txt'te. Okuyucular sifre.acik; açılamazsa iş durur (defter sıfırlanmaz). PWA zarfAc (WebCrypto), şifre yalnız telefonda. FIBO_SIFRE'yi kullanıcı Secrets'a ekleyecek (değeri asla istenmez).
- **Doğrulama** (dogrulama.py): plasebo (karıştırılmış) filtrelerle gürültü çıtası, düzeltilmiş Sharpe (DSR ≥ 0,50; varyans sahte filtrelerin kurulumdan sapması; N filtresizde kurulum sayısı), tarihe göre kümelenmiş t, maliyet 2 katında da kârlı (MALIYET bist 0,004, diğer 0,002; SAT aynalı seride risk_yuzde |C|'ye bölünür — 04.12 hatası). Fırsat fabrikası 16 strateji (9 AL, 7 SAT). Gerçeklik: bootstrap %90, en iyi işlem hariç.
- **Gecikme**: kök neden GitHub zamanlayıcısının 1-2,5 saat gecikmesi → her kapanış / FiboAyna / sabah işine erken yedek tetik + hedef saati bekleme + gün/mum kilidi (kilit yalnız başarıdan sonra; emtia işlem günü UTC−6). gecikme.py canlı ölçer; fabrikalarda "erken" (≤1,5 ATR) ve "geç değil" (≤3 ATR) filtreleri.
- **FiboAyna taraması**: kripto yalnız kapanmış günlük mum (00:15 UTC'deki yarım mum atılır); ABD+emtia taraması 22:12+ UTC (emtia kapanışından sonra); defter okunamazsa (404 dışı) iş durur.
- **Türev haritası** (turev.py): GEX (SPY/QQQ Yahoo, BTC/ETH Deribit), likidasyon tahmini (Binance vision vadeli ΔOI + uzun/kısa). **Bilanço** (temel.bilanco_seri). **Tarayıcı**: Weinstein evresi, 12 madde, momentum puanı, olağan dışı hacim, CVD (kriptoda Binance gerçek taker buy, diğerlerinde CLV tahmini; "Hacim kaynağı"), mum formasyonları (kendi uygulamamız, TA-Lib tanımları).
- **10 uzmanlı ekip** (uzman_ekibi.py, ekip10/): 10 uzman + 5 kurul + 3 komite + baş yönetici; günlük anlık görüntü, IC (Spearman) ile komite ağırlığı öğrenmesi (son 40 gün hepsi, 40–115 gün 3 günde bir saklanır); ABD kodları .US. Gerçek kişi taklidi yok.
- **Rapor arşivi** (rapor_arsiv.py, arsiv/): her liste tarihli (fırsat, FiboAyna, model, FiboAyna model); kademeli kapanan fırsatta getiri = R × ilk risk %.
- **Oto hesaplar**: model hesapları listenin giriş fiyatından alır (kartla aynı), son fiyat canlı (canli_tl); önceki defter okunamazsa hesap o tur yazılmaz.
- **Telegram** (kullanıcı kararları 04.12): haber, takvim, dünya, korelasyon, opsiyon, yabancı akışı ayrı gitmez → sabah eki kartı. Tüm bildirimler kart tasarımında (fm_tg, fibo_tg, sabah eki). **Model portföy kartları** (portfoy_tg.py, portfoy_tg.yml): 📊 Model ve 🪞 FiboAyna model AYRI; açılış BIST 09:30, ABD 09:00 New York, emtia yeni seans (paz–per, kapanış ardından), kripto yeni gün (03:15); kapanış BIST 18:45, ABD 00:45, emtia 01:15, kripto 03:15 TSİ (kripto günlük mum 03:00'te kapanır; kart biten günü anlatır). Her listede giriş ve planlanan çıkış (20:40 TSİ yenileme). Pazartesi BIST açılış kartında haftalık gerçeklik satırı. Eski model_tg haftalık özeti ve 21:00 performans özeti kaldırıldı. Hafta sonu yalnız kripto.
- Repo incelemeleri: trade-bot-starter, ai-trading-strategy-agents (2x maliyet), mit-trader (kümelenmiş t), order-flow-screener (gerçek taker hacmi), tradingview-mcp (resmi değil, eklenmedi), 20 repo listesi (emir gönderen araçlar eklenmedi), Vol.SML E1 Pine (CVD fikri kendi kodumuzla). Android APK kullanıcı isteğiyle sonraya.

### 05.12.2026 — Ekip eğitimi tamamlandı
- uzman_egitim.py: emtia evreni küçük (≈15) → günlük en az 8 varlık; vadeli tatil günleri searchsorted ile hizalanıyor (≤4 gün). Emtia artık 100 anlık görüntü.
- uzman_ekibi.dersler: t<2 ya da IC≤0 ise "anlamlı isabetli uzman yok" yazar.
- PWA egitimHtml: karne ölçümü 0 iken "ölçüm birikiyor" (sw katkay-v77).
- ekip_karne ölçümü ilk görüşlerden ≈1 ay sonra dolmaya başlar.

### 05.12.2026 — Ekibe dış kaynaklı uzmanlar
- alfa.py: Qlib Alpha158 (MIT) tarzı ~75 özellik + akademik 6 faktör (Vibe-Trading Alpha Zoo formüllerinden, kod bizim). uzman_egitim çapraz uydurma (60 gün ambargo), |t|≥2,5, en çok 8 özellik; örneklem dışı orta IC t≥2 ise açık. Açık: BIST, ABD, kripto; emtia kapalı.
- supurme.py: dip/tepe süpürmesi + geri alma; olay çalışması 4 piyasada da işe yaramadı (BIST AL sonrası 10 gün −%0,4, t −3,1) → genel süpürme yalnız bilgi; FiboAyna bölgesi (PDA/stop/Boğa) süpürmesi ılımlı katkı (0,5), karne ölçecek.
- montecarlo.py: kurulum giriş/stop/1,5R/3R + 1000 senaryo blok bootstrap; hedef-1 ≥%45 ve E[R]>0,1 değilse BEKLE.
- makro.py: FRED (yanıt vermezse Yahoo vekilleri); hiçbir piyasada iki yarıda da doğrulanmadı → bilgi.
- uzman_ekibi: Hedge (EWA, sabit pay %5) günlük ağırlık, 20 ölçüm + önceden kıyasta eşiti geçerse aktif; yansıma hafızası (rejim|görüş|sürükleyen uzman) zayıf kurulumda güven −0,15.
- itiraz_masasi.py: Gemini/Groq ile DEVAM/KÜÇÜLT/VAZGEÇ, uydurma rakam korumalı, puana karışmaz; Gemini ücretsiz kota 429 veriyor.
- Vibe-Trading kodunu yerelde çalıştırmak güvenlik engeline takıldı; yalnız formüller yeniden yazıldı. Freqtrade/flowsurface GPL: yalnız fikir.

### 05.12.2026 — Bölge radarı (PDA-1 / PDA-2 / Golden Zone)
- .ozel/fibo_arastirma.bolge_tetikleri: A_{pda1,pda2,gz}_{temas,igne,alt} (onaysız; yapı stopu kırılsa da bölge geçerli). Fabrika bunları da aday olarak tarar; bolge_raporu → m3/bolge_<pz>.json (kriptoda kaldıraçlı marjin getirisi), birlestir işi açık özeti bulten/fibo/bolge_<pz>.json'a yazar.
- fibo_tarama çıktısına "mum" (yapının son mumu A/Y/D/K) eklendi — çizim kuralı değişmedi. Paket yenilendi.
- bolge_radar.py (fibo_tarama.yml'de her taramadan sonra; BOLGE_YEREL=cikti): radar/<pz>.json + oto/bolge_<hesap>.json (BIST 100k TL, ABD/emtia 1000 $, kripto spot ve vadeli 1000 USDT). İlk temas / bölgede devam ayrımı (14 gün).
- fibo_tarama.yml'e tg girdisi: elle yeniden taramada tg=0 → Telegram gitmez.
- PWA: Piyasa › Bölge radarı; Portföy › Oto › Bölge (PDA/GZ). sw katkay-v83.
- 05.12 ek: Boğa tetikleri (A_boga_retest, A_boga_red_sonra, A_boga_yakin_alti_bolge, S_boga_red, S_boga_retest_alti) + F_boga_yakin / F_boga_uzak_ust. bolge_raporu her tetik için en iyi filtre kombinasyonunu yalnız 2019-23 ile seçer (aynı filtreli rastgele girişe göre). puan_modeli: HistGradientBoosting meta-model ridge ile 2024+ sınamasında yarışır, +0,05R geçerse seçilir (gbm base64 pickle, fibo_tarama.z3 kullanır). requirements'a scikit-learn. fibo_tarama mum'a önceki kapanış eklendi. bolge_radar: Boğa kırılım/red olayları; kripto vadeli SAT işlemleri.
- 05.12 gün içi: fibo_gunici.yml (ayın 4'ü + elle): kripto 15m/30m/1h/4h, 40 parite, maliyet %0,14 gidiş-dönüş R'den düşülür, dönem 8 dilim → sözde yıl 2019-2026 (ilk 5/8 eğitim). Sonuç: 15m/30m/1h'de hiçbir tetik ve rastgele giriş bile maliyeti çıkaramıyor; ileri yürüyen seçimler sınamada zararda. 4h karışık. Gün içi canlı radar/oto açılmadı. PWA radar › Kripto › zaman dilimi çipleri. Kombinasyon geçme eşiği: sınama ≥ +0,1R ve ≥30 işlem.
- 05.12 MTF: mtf.py (test / canli). Günlük kurulum = bolge_kripto.json'da geçen tetik (canlıda yalnız tek başına geçenler; testte kombinasyonlar da), 3 gün geçerli; giriş 1h/4h'de son 6 mumun tepesi/dibi kırılımı; stop 6 mum dibi − ¼ ATR; 1,5R yarı + BE, 3R; tutma 72 (1h) / 30 (4h) mum. mtf_canli.yml saatlik → oto/mtf1s_kripto_vadeli.json, oto/mtf4s_kripto_vadeli.json (kom 0,07%/taraf). mtf_test.yml (ayın 5'i + elle) → bulten/mtf/test.json; PWA Oto › "Günlük + 1 saat / 4 saat" çipleri test özetiyle.

## Telefon canlı fiyat teşhisi (Aralık 2026, v107)
- Kullanıcının telefonunda (Türkiye, Wi-Fi ve LTE) Binance, OKX ve Coinbase ağ seviyesinde engelli: no-cors bile başarısız. Büyük ihtimalle SPK/BTK erişim engeli.
- CoinGecko açık. Önceki ❌ test kaynaklıydı: `cache:"no-store"` Safari'de ön kontrol (preflight) tetikliyordu. Ayrıca hız sınırı aşılınca 429 CORS başlıksız döner ve Safari bunu "Load failed" gösterir.
- Çözüm:
  - `cgFiyat` tek önbellek; en çok 15 sn'de bir toplu `simple/price` isteği, hata olursa 60 sn bekleme.
  - YEDEK_KAYNAK varsayılanı CoinGecko.
  - `OLU`/`oldur`: engelli kaynak 10 dk denenmez.
- Testte `no-store` kullanma.
- v114 güncellemeleri:
  - Ana ekran kutuları: Binance akışı veri vermezse BtcTurk WS kullanılır (`wss://ws-feed-pro.btcturk.com`, [151,{channel:"ticker",event:SEM}] → [402,{PS,LA,DP}]). O da yoksa Kraken v2 (USD; TL için kur). Akış çalışırken CoinGecko kutuların üzerine yazmaz.
  - Vadeli pozisyonlar:
    - Kaynak sırası: Binance işaret akışı → Hyperliquid `activeAssetCtx` markPx (WS, canlı) → CoinGecko vadeli son fiyat (30 sn) → sunucu OKX işaret fiyatı (5 dk) → "⚠ spot".
    - Etiket fiyatın altında ayrı satırda gösterilir.
    - Kart başlığı yeniden düzenlendi; ".satir .a span" ellipsis yüzünden çıkan "S.." görüntüsü giderildi.
- v119:
  - Strateji havuzuna MINERVINI (trend şablonu + 12 ay göreli güç; tam geçmiş testi), MAGIC (Greenblatt) ve GRAHAM eklendi.
    - MAGIC ve GRAHAM bilanço tabanlı, yalnız BIST ve ABD. Açıklanma gecikmesi: BIST 75 gün, ABD 45 gün.
    - Bilanço geçmişi kısa (8 çeyrek): 24 aydan azsa karar "ileri test" olur; aktif listede `ileri_test` bayrağıyla oto hesap açılır.
  - Hisse sayfasında "Klasik değerleme kıyası" (`kiyasHtml`): Graham sayısı, sihirli formül sırası, temettü verimi (piyasa ve sektör ortancasıyla).
  - portfoy_tg aile "havuz" eklendi (`havuz_gonder`): yeni aylık listeler (sabah) ve hesap durumları ile kapanan listeler (kapanış). Workflow satırlarına "havuz" eklendi.
  - WBTC elle kapatıldı (`ELLE_KAPAT`). Vadelisi olmayan sarılı coinler (`VADELISIZ`) vadeli hesaba alınmaz.
- v124+ (5 Aralık akşam):
  - oto_bildirim.py: tüm oto hesap olayları (açıldı, kademeli kâr, kapandı) Telegram'a sesli gider. Çağrıldığı yerler: oto_sanal (5 dk), mtf_canli, bölge radarı. portfoy_tg'de OTO_BILDIRIM=0.
  - Kademeli kâr: Fırsatlar H1 %50, H2 %30, H3 %20; H1'den sonra stop girişe. Bölge ve MTF: 1. hedefte %50 + başabaş. Kartlarda ve bildirimlerde görünür.
  - canli_bolge: bölge ve MTF hesaplarında 5 dk canlı stop ve hedef denetimi.
  - BTC kalkanı (btc_kalkan_test.py ile sınandı):
    - BTC kapanmış 1 saatlik mumda %2,5 ya da 4 saatte %4 ters hareket ederse, tetikten önce açılmış BTC dışı kripto pozisyonları canlı fiyattan kapanır.
    - %1,5–2 ve 4 saatte %3 gibi hassas eşikler zarar verdi.
  - Hata düzeltmesi: anlik_fiyat önbelleği `_ANLIK` olarak ayrıldı. Model portföyün `_CANLI` önbelleğiyle çakışıp model ve havuz hesaplarına eski fiyat yazdırıyordu (5 Aralık öğleden beri).
  - EMA–JMA canlı: ema_jma_canli.py (kapanis_bist / kapanis_kripto içinde). Oto hesaplar ejmaG / ejma4S (bist, kripto_spot).

## ICT eğitim serisi (06.12.2026)
- Kaynak: Ekin Yüzbaşıoğlu "İleri Seviye ICT Eğitimi" Bölüm 1–18 + Universal Model (NotebookLM çıkarımı). Teknik döküman: docs/ICT_TEKNIK.md (uygulamada Fırsatlar › 📐 ICT › Döküman).
- Kurallar: `ict_kural.py`, kuralların mekanik hali (SWING4, TURTLE, FVG_OB, PO3, SB). Ortak çıkış 2R'de yarı + başabaş, 4R. Stop en az 0,5 ATR.
- Sınama: `ict_test.py` → degerlendirme/ict.json. Kısmi yeniden çalıştırma `ICT_SADECE="kripto:1S,..."`. Dispatch: strateji_test.yml ad=ict | ict_kripto_gunici.
- Sonuç: hiçbir kural bütün şartları geçmedi. İleri test (tek şartta kalan; işlem başı artı, t ≥ 2, iki dönem artı) iki kural: BIST günlük SWING4 AL ve kripto günlük SWING4 SAT. PO3 ve SB her piyasada zararda.
- Canlı tarama: `ict_canli.py` (ict_canli.yml) → ict/kayit_<pz>_<tf>.json. Testle birebir aynı işlemleri üretir (tests: test_ict_canli_test_ile_ayni_islemler). Geçmişe dönük işlem yazmaz.
- Oto: oto_sanal "ict" kaynağı, hesaplar ict_<hesap>. Yalnız oto=True (geçti/ileri test) işlemler. Strateji yöneticisi KAYNAKLAR'da var.
- Uzman ekibi: "ict" uzmanı (oy: geçen ±1, bilgi ±0,25). Telegram: oto_bildirim KAYNAK "ICT".
- Telegram oto bildirimleri artık kart PNG'si (kart.bildirim_karti). Alt bant: yalnız altın renkte yasal not.
- Grafik tam ekran: yalnız grafik + küçük ✕ (v128).

## A'dan Z'ye denetim (06.12.2026)
- mtf.py: `S["nakit"] += ...` yorum satırına kaymıştı → MTF hesaplarında kapanan işlemin marjini nakde dönmüyordu (mtf1s 377 $ eksik). Düzeltildi; mtf.py açılışta defteri doğrular/onarır (nakit = başlangıç + Σkâr − açık marjin).
- oto_sanal geç giriş (kaynak_giris): kaynak kademeli kâr aldığında toplam R fiyata yanlış çevriliyordu. `_kademe_esitle` kademeyi hedef FİYATINDAN uygular, stopu kaynağın yeni stop fiyatına taşır; `_kaynak_R` yalnız kalan payı fiyata çevirir. Kademe payları: fırsat 50/30/20, ICT 50/50.
- Vadeli fiyat güvenliği: OKX QNT vadeli 54 $ / spot 112 $ (sözleşme uyumsuz). Spottan %10+ sapan işaret fiyatı / ikinci borsa spotu kullanılmaz (kripto_fiyat, oto_sanal.anlik_fiyat, uygulama canliPoz).
- kripto_fiyat: bütün oto hesap kaynaklarının pozisyonları izleniyor (ejma, majorG, ict eklendi).
- strateji_yoneticisi: sabit puanlı (70) stratejilerde "temkinli" = yeni işlem yok; açıklamada yazıyor (SABIT_PUAN).
- Vadeli hesaplar yalnız sürekli vadeli sözleşmesi olan coinlerde işlem açar: `oto_sanal.vadeli_var` (OKX USDT-SWAP ∪ Hyperliquid). oto_sanal, mtf, bolge_radar girişlerinde; sözleşmesi olmayan açık pozisyon girişten iptal edilir (ör. KORUB: Binance spot ETF token'ı).
- FiboAyna yalnız çizim (06.12): sinyal taramasına girmeyen varlıklar (600 günden kısa geçmiş, ABD ilk 700 dışı, kripto hisse token'ları, gram altın/gümüş TL) için fibo_tarama.cizim_yaz → fibo/cizim_<pz>.json (şifreli, sin=[]; ısınma 30 gün). Sinyal/puan/defter/radar/oto bu dosyayı okumaz; uygulama fiboGrafikAl ile birleştirir. Ana tarama çıktısı eski paketle birebir aynı (sentetik karşılaştırma). Çizim/sinyal kuralları DEĞİŞTİRİLMEZ.
