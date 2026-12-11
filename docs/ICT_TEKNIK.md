# ICT Teknik Dökümanı (strateji ekibi ve bütün ekipler için)

Kaynak: Ekin Yüzbaşıoğlu, "İleri Seviye ICT Eğitimi" Bölüm 1–18 ve "Universal Model" videosu. Videolar NotebookLM'de bölüm bölüm çıkarıldı. Bu dökümanda videoda geçmeyen her ekleme **(bizim varsayım)** diye işaretli.

Kod karşılıkları:
- `ict_kural.py`: kuralların mekanik hali.
- `ict_test.py`: geçmiş sınama.
- `ict_canli.py`: canlı tarayıcı.
- `oto_sanal.py`: "ict" kaynağı, oto hesaplar.
- `uzman_ekibi.py`: ICT uzmanı.

Sonuçlar `bulten/degerlendirme/ict.json` ve `bulten/ict/kayit_<piyasa>_<tf>.json` dosyalarında.

## 1. Kavram sözlüğü

- **True Day Open (gerçek gün açılışı, Midnight Open)**: New York saatiyle 00:00 mumunun açılış fiyatı. Algoritmanın gün referansı. Yükseliş beklenen günde alım bu çizginin ALTINDA (iskonto), düşüş beklenen günde satış ÜSTÜNDE (prim) aranır (Bölüm 2, 17).
- **Power of 3 (PO3, AMD)**: günlük mumun üç evresi. Birikim (accumulation), manipülasyon ve dağıtım (distribution).
  - Boğa günü OLHC sırasıyla gelişir: açılış, London'da günün dibi, sonra tepe, kapanış.
  - Ayı günü OHLC sırasıyla gelişir: açılış, London'da günün tepesi, sonra dip, kapanış.
  - Doji (kararsız) günden uzak durulur (Bölüm 2).
- **London manipülasyonu / New York dönüşü veya devamı**: günün sahte hareketi London seansında yapılır, asıl yön New York seansında gelir (Bölüm 2, 4).
- **PDH / PDL (önceki günün tepesi / dibi)**: likidite mıknatısıdır.
  - Yükselen akışta her gün PDH alınır, düşen akışta PDL.
  - Gün içi işlemin ilk ve "kolay" hedefi bunlardır (Bölüm 4, 5).
  - Inside bar günü (PDH ve PDL alınmaz) genelde haberi olmayan Pazartesi veya tatil günüdür.
- **Daily Swing High / Low**: 3 mumlu tepe veya dip. Ortadaki mum iki yanındakinden yüksek (ya da düşük) olur.
  - Önemli bir seviyede oluşursa 4. gün yüksek olasılıklı gündür ("3-4 günlük döngü"). Haftada 1–2 kez görülür (Bölüm 5).
- **Failure swing / Low Resistance Liquidity (LRL)**: geçilemeyip açık bırakılan tepeler ve dipler. Fiyat dönünce bunları "tereyağından kıl çeker gibi" hızla süpürür (Bölüm 3).
- **High Resistance Liquidity (HRL)**: kilit seviyede sert ret yiyen, korunması beklenen tepe veya dip. Kırılırsa fikir biter (Bölüm 3).
- **External / Internal Range Liquidity (ERL / IRL)**:
  - Dış likidite (ERL): eski tepe ve dipler, eşit tepe ve dipler.
  - İç likidite (IRL): FVG ve dengesizlikler.
  - Fiyat yalnız iki şey yapar: ERL'yi alır ya da IRL'yi dengeler. ERL alındıysa hedef IRL, IRL dolduysa hedef karşı ERL'dir (Bölüm 6).
- **Smart money, order pairing, engineering liquidity**:
  - Büyük emirler aylık, haftalık ve günlük ölçekte birikir.
  - Perakende stopları seviyelerin altında ve üstünde toplanır.
  - Yolda failure swing'lerle likidite "mühendisliği" yapılır.
  - Kaynak: Bölüm 7.
- **Fair Value Gap (FVG)**: 3 mumlu boşluk. Boğa FVG'si: 3. mumun dibi 1. mumun tepesinin üstünde **(bizim varsayım: standart ICT tanımı; videolar bilindiğini varsayıyor)**.
  - FVG'nin orta noktasına CE (consequent encroachment) denir.
- **Order Block (OB)**:
  - Boğa akışında fiyatı yukarı taşıyan aşağı kapanışlı (kırmızı) mum, ayı akışında yukarı kapanışlı (yeşil) mum.
  - Yüksek olasılık için dört şart: kilit seviyede olmalı, likidite almış olmalı, yanında FVG bulunmalı, karşı tarafta LRL bırakmalı.
  - Gövdesinin orta noktası "mean threshold"dur (Bölüm 8).
- **IPDA döngüsü**:
  - Her şey konsolidasyonla başlar ve konsolidasyonu genişleme (expansion) izler.
  - Genişlemeden sonra üç olasılık var: geri çekilme, dönüş ya da yeniden konsolidasyon.
  - Konsolidasyondan doğrudan dönüş ya da geri çekilme OLMAZ. Sıkışma içinde "dönüyor" deyip işlem açılmaz (Bölüm 9).
- **RDRB, Breakaway Gap, BPR**:
  - RDRB yukarı–aşağı–yukarı (ya da tersi) teslimattır.
  - Altında ya da üstünde kalan FVG "breakaway gap"tir: fiyat oraya dönmez, giriş RDRB/BPR bölgesinden yapılır (Bölüm 10).
- **Market Maker Buy/Sell Model (MMXM)**:
  - İlk konsolidasyon (original consolidation) ile başlar.
  - Satış kavisi (sell-side curve), en düşük dip ve alış kavisinden (buy-side curve) geçer, sonra başlangıca geri döner.
  - Zaman dilimleri birbirine eşlenir: aylık PDR → günlük yapı, haftalık → 4 saat, günlük → 1 saat; giriş ise 15 dk veya 5 dk (Bölüm 11, 13).
- **Mitigation block**: model kavislerinde kalan karşı yönlü order block'lar. Fiyat geri gelince destek ya da direnç olur, FVG/IFVG ile kesişince güçlenir (Bölüm 12).
- **Silver Bullet**: MMXM'de 2. aşama birikim (düşük riskli alım) ya da 2. aşama dağıtım (düşük riskli satış).
  - Giriş: LTL/LTH oluştuktan sonra, 08:30 NY killzone açılışında mitigation block + FVG + IFVG kesişiminden.
  - Stop: ara tepe/dibin (ITH/ITL) ötesi (Bölüm 14).
- **LTL / ITL / STL**: uzun, orta ve kısa vadeli dip (tepeler için de aynısı). ITL ya da ITH kırılırsa analiz geçersizdir (Bölüm 14).
- **Continuation purge (Turtle Soup)**: trend içinde yakıt almak için yapılan iğneyle likidite süpürmesi (Universal Model).
- **Mevsimsellik**: DXY için Ocak–Şubat tarihsel olarak yükseliş, Nisan–Mayıs düşüş eğilimli, Aralık sakin. Tek başına kural değil, pusula (Bölüm 15).
- **Haftalık ritim**:
  - Pazartesi sakin geçer, Salı genelde London'da haftanın dibini veya tepesini yapar, Çarşamba yüksek etkili haberle ana hareket gelir.
  - Perşembe geri çekilme ya da devam görülür, Cuma haberli günse hedefe genişleme olur.
  - Haber takvimi (Forex Factory kırmızı) kontrol edilmeden plan yapılmaz (Bölüm 16).

## 2. Zaman dilimi eşlemesi (Universal Model)

| Stil | Yön (HTF) | Yapı / purge (MTF) | Giriş (LTF) |
|---|---|---|---|
| Swing | Aylık / haftalık | Günlük | 1 saat |
| Gün içi | Haftalık / günlük | 4 saat / 1 saat | 15 dk – 5 dk |
| Scalp | Günlük / 4 saat | 15 dk | 3 dk – 1 dk |

Bölüm 7, 8, 11 ve 13'te ayrıca şu eşlemeler var: aylık → günlük, haftalık → 4 saat, günlük → 1 saat, 4 saat → 15 dk, 1 saat → 5 dk.

## 3. Saatler

Grafik **New York saatine** ayarlanır (kış UTC−5, yaz UTC−4). Türkiye saatine çevirmek için kışın +8, yazın +7 saat eklenir **(bizim çeviri)**.

| NY | TSİ (kış) | Ne |
|---|---|---|
| 00:00 | 08:00 | True Day Open |
| 02:00–05:00 | 10:00–13:00 | London: manipülasyon (günün tepesi/dibi) **(seans saatleri bizim varsayım; videoda "London seansı")** |
| 07:30–11:00 / 08:00–12:00 | 15:30–19:00 / 16:00–20:00 | New York killzone, günün en verimli penceresi |
| 08:30 | 16:30 | Haberler ve Silver Bullet açılışı |
| 09:00–10:30 | 17:00–18:30 | Dönüş (reversal) penceresi |
| 09:30–10:30 | 17:30–18:30 | Scalp penceresi (borsa açılışı) |
| 10:00–11:30 | 18:00–19:30 | London geniş aralık yaptıysa ya da 10:00'da haber varsa |

BIST'in seansı (10:00–18:00 TSİ = 02:00–10:00 NY) New York killzone'unun yalnız başıyla çakışır. Bu nedenle BIST için ayrı bir gün içi uyarlama test edildi **(bizim varsayım)**:
- günün açılışı 10:00,
- manipülasyon 10–12,
- giriş 12–15,
- çıkış 17:00 mumu.

## 4. Tam işlem modeli (Bölüm 18 + Universal Model)

1. **Yön ve hedef (uzun vade bakış)**:
   - HTF'de ERL alındı mı, hedef IRL (FVG) mi, yoksa IRL doldu da hedef karşı ERL mi?
   - Destekler: mevsimsellik, IPDA (konsolidasyondan genişleme), PDH ve PDL.
2. **Yapı ve manipülasyon (orta vade bakış)**:
   - MTF'de continuation purge (turtle soup) ya da order pairing ile likidite alınır.
   - Ret yiyen seviye HRL olur, MSS veya BOS teyidi gelir.
   - Haftalık ritim ve haber günü dikkate alınır.
3. **Zaman penceresi**: NY saati. Alımda fiyat 00:00 açılışının altında, satışta üstünde olmalı. Giriş NY killzone'unda (08:00–12:00), dönüş için 09:00–10:30 penceresinde aranır.
4. **Giriş (kısa vade bakış)**:
   - LTF'de MMXM kavisleri izlenir, displacement sonrası geri çekilme beklenir.
   - Alımda giriş noktaları: aşağı kapanışlı order block, FVG, IFVG, mitigation ya da breaker block.
   - Satımda giriş noktaları: yukarı kapanışlı order block, ayı FVG'si, RDRB/BPR ya da mitigation block.
   - Silver Bullet: 2. aşama birikim veya dağıtım.
5. **Stop**:
   - Yerleşim: korunan LTL/LTH ya da ITL/ITH'nin ötesi, veya giriş order block'unun ötesi.
   - "Küçücük stop atmayın" uyarısı geçerli.
6. **Hedef**: kolay hedef PDH ya da PDL. Ana hedefler LRL, eşit tepe/dip ve original consolidation. Mekanik çıkış 1:2 ya da 1:4 RR; ilerleyince stop girişe çekilir.
7. **Risk**:
   - Prop sınavında ilk işlemde %2 risk alınır, kayıplarda %1'e, sonra %0,5'e düşülür.
   - Fonlu hesapta işlem başına %0,5–1 risk. Aylık %4'te hesap park edilir.
   - İşlem günlüğü tutulur, kazanınca lot artırılmaz.
8. **Filtreler**:
   - Hacimsiz altcoinlerde uygulanmaz.
   - Price action çirkinse zaman dilimi yükseltilir ya da pas geçilir.
   - Trend akarken inatla dönüş aranmaz.

## 5. Mekanik karşılıklar (testte kullanılan tanımlar)

Hepsi uzun yönde yazıldı; kısa yön için fiyat ekseni aynalanır (1/fiyat).

**Ortak çıkış (Bölüm 18):**
- 2R'de yarısı kapanır, stop girişe çekilir, kalanı 4R'de kapanır.
- Süre dolarsa kapanış fiyatından çıkılır.
- Aynı mumda hem stop hem hedef değerse stop sayılır.
- Stop mesafesi en az 0,5 × ATR(14). Videodaki "küçücük stop atmayın" uyarısına dayanıyor; sayı **(bizim varsayım)**. Daha dar stopta maliyet R'yi yutuyor.

**Piyasa yapısı (order flow) (bizim tanım):**
- Swing tepe ve dip 3 mumla belirlenir, bir sonraki mum kapanınca kesinleşir.
- Kapanış son swing tepenin üstündeyse yapı yükseliş (BOS yukarı), son swing dibin altındaysa düşüş.

| Kod | Video | Kural |
|---|---|---|
| SWING4 | Bölüm 5 | Günlük 3 mumlu swing low; 20 günlük dibi süpürmüş ya da açık bir günlük FVG'ye değmiş olmalı. 4. gün açılışta giriş, stop swing low, en çok 10 gün. |
| TURTLE | Bölüm 3, Universal | Yapı yükselişte; mum 10 mumluk dibin altına iğne atıp üstünde kapanıyor. Sonraki açılışta giriş, stop iğnenin dibi. |
| FVG_OB | Bölüm 6–8 | Yukarı BOS'u yapan yer değiştirmede boğa FVG'si. CE'ye limit emir, stop son aşağı kapanış mumunun (OB) dibi. 10 mumda dolmazsa ya da fiyat önce 2R'ye giderse iptal. |
| PO3 | Bölüm 2, 4, 17 | 1 saatlik, NY saati. Önceki gün yapısı yükselişte; gün içinde fiyat 00:00 açılışının altına inmiş. 08–11 arası bir mum öncekinin tepesinin üstünde kapanıyor ve fiyat PDH'nin altında: sonraki açılışta giriş, stop günün dibi, en geç 16:00'da çıkış. |
| SB | Bölüm 14, 17 | 5 dakikalık. Yapı yükselişte; 08:30–11:00 NY arasında 00:00 açılışının altında oluşan ilk boğa FVG'si. Üst kenarına limit, stop 1. mumun dibi (en az %0,15); 11:00'e dek dolmazsa iptal, en geç 16:00'da çıkış. |

**Test edilmeyenler ve nedenleri:**
- **MMXM ve mitigation block**: kavis ve aşamalar videoda bile "şemadaki gibi kusursuz görünmeyebilir" deniyor. Tek anlamlı mekanik tanımı yok; yapı + FVG/OB kurallarıyla kısmen karşılandı.
- **RDRB / breakaway gap**: tanım belirsiz ("tek başına da PDR olabilir").
- **Haber takvimi**: geçmiş haber verisi yok.
- **Mevsimsellik ve haftalık ritim**: strateji değil, filtre. Aşağıda gözlem olarak ölçüldü.
- **Silver Bullet (ABD/emtia)**: Yahoo yalnız son 60 günün 5 dakikalık verisini veriyor; ABD ve emtia vadelilerinde test kısa veriyle yapıldı (bkz. sonuçlar).

## 6. Sınama yöntemi (bütün stratejilerle aynı hat)

- Sinyal mum kapanışında oluşur, işlem sonraki açılışta (ya da limit emrin dolduğu mumda) açılır. İleriye bakma yok.
- Maliyet oto hesaplarınkiyle aynı (gidiş-dönüş): BIST %0,4; ABD, emtia ve kripto spot %0,2; kripto vadeli %0,1. Gün içi ABD ve emtia vadelileri için gerçekçi vadeli maliyeti (%0,03) ayrıca yazılır.
- **Rastgele kıyas**: her işlem aynı varlıkta, rastgele bir mumda, aynı stop mesafesi, aynı çıkış kuralı ve aynı en uzun süreyle açılsa ne olurdu? Strateji bu dağılımın %95 sınırını geçmeli. Yani zamanlama gerçekten bir şey katıyor mu, ona bakılır.
- t ≥ 2,5. Aynı gün açılan işlemler bağımlı sayılır (güne göre kümelenmiş hata). Eşik 2 değil 2,5, çünkü çok aday denendi.
- İki dönemin ikisinde de artı olmalı: günlük ve 4 saatlikte ≤2023 / 2024+, kısa gün içi veride ilk yarı / ikinci yarı.
- Maliyet iki katına çıkınca da artı kalmalı. En az 30 işlem, her dönemde en az 10.

<!-- SONUCLAR -->
## 7. Test sonuçları

Test zamanı: 2026-12-05 22:13 UTC. Net R maliyet dahildir. "Rastgele %95" sütunu, aynı stop ve çıkışla rastgele zamanda açılan işlemlerin üst sınırıdır.

**Oto hesaba bağlananlar:** BIST günlük SWING4 AL (⏳ ileri test, +0,09R, t +3,2); Kripto günlük SWING4 SAT (⏳ ileri test, +0,15R, t +4,0)

⏳ **İleri test**: kural yalnız tek bir şartta kaldı (2 kat maliyet ya da rastgele sınırı); işlem başı artı, t ≥ 2 ve iki dönemde de artı. "Geçti" sayılmaz. Oto hesapta canlı ölçülür, strateji yöneticisi kötü giderse kapatır.

### BIST

| Kural | TF | Yön | İşlem | Net R | t | Rastgele %95 | Dönem 1 / 2 | Karar |
|---|---|---|---|---|---|---|---|---|
| SWING4 | günlük | AL | 16190 | +0,087 | +3,2 | +0,081 | +0,12 / +0,03 | ⏳ ileri test |
| SWING4 | günlük | SAT | 18142 | -0,159 | -8,3 | -0,128 | -0,20 / -0,09 | ❌ kaldı |
| TURTLE | günlük | AL | 1446 | -0,030 | -0,5 | +0,114 | -0,06 / +0,02 | ❌ kaldı |
| TURTLE | günlük | SAT | 1814 | -0,128 | -3,1 | -0,116 | -0,16 / -0,08 | ❌ kaldı |
| FVG_OB | günlük | AL | 1045 | +0,003 | +0,1 | +0,136 | +0,05 / -0,06 | ❌ kaldı |
| FVG_OB | günlük | SAT | 1273 | -0,106 | -2,4 | -0,081 | -0,15 / -0,03 | ❌ kaldı |
| PO3 | 1 saat | AL | 2602 | -0,396 | -11,7 | -0,334 | -0,37 / -0,42 | ❌ kaldı |
| PO3 | 1 saat | SAT | 3121 | -0,239 | -8,2 | -0,277 | -0,24 / -0,24 | ❌ kaldı |

### Kripto

| Kural | TF | Yön | İşlem | Net R | t | Rastgele %95 | Dönem 1 / 2 | Karar |
|---|---|---|---|---|---|---|---|---|
| SWING4 | günlük | AL | 5831 | +0,005 | +0,1 | -0,001 | +0,06 / -0,04 | ❌ kaldı |
| SWING4 | günlük | SAT | 5694 | +0,150 | +4,0 | +0,155 | +0,08 / +0,21 | ⏳ ileri test |
| TURTLE | günlük | AL | 672 | -0,083 | -0,9 | +0,056 | +0,10 / -0,26 | ❌ kaldı |
| TURTLE | günlük | SAT | 601 | +0,092 | +1,3 | +0,204 | -0,01 / +0,18 | ❌ kaldı |
| FVG_OB | günlük | AL | 337 | +0,013 | +0,1 | +0,101 | +0,10 / -0,05 | ❌ kaldı |
| FVG_OB | günlük | SAT | 298 | +0,048 | +0,6 | +0,281 | +0,05 / +0,05 | ❌ kaldı |
| SWING4 | 4 saat | AL | 11440 | -0,029 | -1,2 | -0,044 | +0,02 / -0,09 | ❌ kaldı |
| SWING4 | 4 saat | SAT | 11075 | +0,024 | +1,1 | +0,003 | +0,02 / +0,03 | ❌ kaldı |
| TURTLE | 4 saat | AL | 1400 | -0,008 | -0,2 | -0,027 | +0,04 / -0,07 | ❌ kaldı |
| TURTLE | 4 saat | SAT | 1131 | -0,035 | -0,7 | +0,036 | -0,05 / -0,02 | ❌ kaldı |
| FVG_OB | 4 saat | AL | 566 | +0,036 | +0,6 | +0,040 | +0,02 / +0,05 | ❌ kaldı |
| FVG_OB | 4 saat | SAT | 512 | -0,043 | -0,7 | +0,078 | -0,08 / -0,01 | ❌ kaldı |
| PO3 | 1 saat | AL | 4267 | -0,127 | -4,4 | -0,068 | -0,12 / -0,13 | ❌ kaldı |
| PO3 | 1 saat | SAT | 4718 | -0,006 | -0,2 | -0,028 | -0,04 / +0,02 | ❌ kaldı |
| SB | 5 dk | AL | 999 | -0,462 | -7,9 | -0,279 | – / -0,46 | ❌ kaldı |
| SB | 5 dk | SAT | 851 | -0,113 | -1,5 | -0,197 | – / -0,11 | ❌ kaldı |

### ABD

| Kural | TF | Yön | İşlem | Net R | t | Rastgele %95 | Dönem 1 / 2 | Karar |
|---|---|---|---|---|---|---|---|---|
| SWING4 | günlük | AL | 31001 | +0,053 | +2,3 | +0,033 | +0,04 / +0,08 | ❌ kaldı |
| SWING4 | günlük | SAT | 32283 | -0,183 | -9,5 | -0,153 | -0,18 / -0,18 | ❌ kaldı |
| TURTLE | günlük | AL | 3145 | -0,027 | -0,7 | +0,037 | -0,04 / +0,01 | ❌ kaldı |
| TURTLE | günlük | SAT | 2468 | -0,230 | -6,6 | -0,135 | -0,23 / -0,24 | ❌ kaldı |
| FVG_OB | günlük | AL | 3256 | -0,003 | -0,1 | +0,064 | -0,00 / -0,00 | ❌ kaldı |
| FVG_OB | günlük | SAT | 2941 | -0,169 | -4,9 | -0,113 | -0,17 / -0,16 | ❌ kaldı |
| PO3 | 1 saat | AL | 452 | -0,587 | -8,6 | -0,423 | -0,52 / -0,66 | ❌ kaldı |
| PO3 | 1 saat | SAT | 439 | -0,390 | -4,9 | -0,346 | -0,39 / -0,39 | ❌ kaldı |
| SB | 5 dk | AL | 5 | – | – | – | – / – | – az işlem |
| SB | 5 dk | SAT | 11 | – | – | – | – / – | – az işlem |

### Emtia

| Kural | TF | Yön | İşlem | Net R | t | Rastgele %95 | Dönem 1 / 2 | Karar |
|---|---|---|---|---|---|---|---|---|
| SWING4 | günlük | AL | 2646 | -0,003 | -0,1 | +0,010 | -0,03 / +0,05 | ❌ kaldı |
| SWING4 | günlük | SAT | 2666 | -0,107 | -3,4 | -0,089 | -0,11 / -0,10 | ❌ kaldı |
| TURTLE | günlük | AL | 153 | +0,112 | +0,9 | +0,164 | +0,12 / +0,09 | ❌ kaldı |
| TURTLE | günlük | SAT | 151 | +0,076 | +0,6 | +0,058 | +0,16 / -0,15 | ❌ kaldı |
| FVG_OB | günlük | AL | 276 | +0,060 | +0,6 | +0,106 | -0,01 / +0,23 | ❌ kaldı |
| FVG_OB | günlük | SAT | 264 | -0,332 | -3,6 | -0,023 | -0,46 / -0,05 | ❌ kaldı |
| PO3 | 1 saat | AL | 716 | -0,189 | -4,9 | -0,139 | -0,20 / -0,18 | ❌ kaldı |
| PO3 | 1 saat | SAT | 654 | -0,230 | -5,3 | -0,135 | -0,27 / -0,19 | ❌ kaldı |
| SB | 5 dk | AL | 17 | – | – | – | – / – | – az işlem |
| SB | 5 dk | SAT | 14 | – | – | – | – / – | – az işlem |

### Yorum (strateji ekibi)

- **Gün içi Power of 3** (London manipülasyonu sonrası NY girişi) dört piyasada da zararda ya da sıfırda; AL yönü her yerde rastgele girişten kötü. Videodaki haliyle mekanik kullanılmamalı. Ekipler bunu yalnız bağlam bilgisi olarak kullanabilir.
- **3-4 günlük swing modeli** (Bölüm 5) en güçlü aday. BIST'te AL, kriptoda SAT yönünde işlem başı artı ve t ≥ 3. Ancak birinde maliyet, diğerinde rastgele sınırı aşılamadı.
- **Turtle Soup ve FVG/OB geri çekilmesi** günlük ve 4 saatlikte rastgele girişten ayrışmadı. Yön bilgisi taşımıyorlar; filtre olarak bile kanıtsız.
- **Silver Bullet**: ABD ve emtia vadelilerinde Yahoo yalnız 60 günlük 5 dakikalık veri veriyor, işlem sayısı karar için yetersiz. Kriptoda 2024'ten bu yana 5 dakikalık veriyle sınandı: AL −0,46R, SAT −0,11R; kullanılmamalı.

### Gözlem: haftanın tepe ve dibi hangi gün (Bölüm 16)

| Varlık | Hafta | Tepe: Pzt / Sal / Çar / Per / Cum | Dip: Pzt / Sal / Çar / Per / Cum |
|---|---|---|---|
| XU100 | 505 | %24 / %13 / %12 / %18 / %33 | %33 / %16 / %17 / %12 / %23 |
| SPX | 522 | %16 / %15 / %15 / %17 / %38 | %30 / %16 / %13 / %16 / %24 |
| BTC | 428 | %32 / %14 / %14 / %14 / %26 | %37 / %11 / %11 / %15 / %25 |
| BTC | 257 | %32 / %14 / %18 / %12 / %24 | %35 / %14 / %10 / %16 / %26 |

Videodaki "Salı haftanın dibini veya tepesini yapar" ritmi bu piyasalarda görülmüyor. Haftanın tepesi ve dibi en çok Pazartesi ve Cuma'da oluşuyor (haftanın uçları). Ritim, haber takvimine bağlı bir forex/endeks vadeli gözlemi olarak kalmalı.

### Gözlem: DXY mevsimselliği (Bölüm 15, 1990+ aylık)

| Ay | Yıl | Ort. getiri | Artı ay oranı | t |
|---|---|---|---|---|
| Ocak | 37 | %+0,67 | %57 | +1,74 |
| Şubat | 37 | %+0,41 | %62 | +1,65 |
| Nisan | 37 | %-0,49 | %32 | -1,34 |
| Mayıs | 37 | %+0,33 | %54 | +0,83 |
| Aralık | 37 | %-0,74 | %38 | -2,00 |

Ocak–Şubat yükseliş ve Nisan düşüş eğilimi yönde doğru ama istatistiksel olarak zayıf (|t| < 2). Mayıs eğilimi tutmuyor. Aralık ise sakin değil, zayıf: düşüş eğilimli (t ≈ −2). Videodaki gibi "kural değil, pusula".

<!-- /SONUCLAR -->

## 8. Ekiplerin kullanımı

- **Strateji ekibi / oto hesaplar**: Testi geçen ya da "ileri test" kararı alan her kural × piyasa × zaman dilimi × yön oto hesaba bağlandı (Fırsatlar › 📐 ICT › Oto hesap).
  - Hesaplar: BIST 100.000 TL; ABD, emtia ve kripto spot 1.000 $; kripto vadeli 1.000 USDT. İşlem başına 20.000 TL / 200 $; en çok 5 işlem.
  - Spot hesaplar yalnız AL açar.
  - Vadelide kaldıraç stop mesafesine göre 5x/10x/20x seçilir; stopta marjinin en çok yarısı gider.
  - İlk işlemler sistemin kurulduğu andan SONRA gelen ilk fırsatlardır; geçmişe dönük işlem yazılmaz. Gecikmiş sinyalde hesap o anki fiyattan, aynı stopla girer.
- **Strateji yöneticisi**: Diğer hesaplarla aynı kurallar. Dikkat: ICT sinyallerinin puanı sabit 70. Spot hesap "temkinli"ye geçerse (uzman ekibi piyasada belirgin olumsuz) 75 puan şartını hiçbir ICT sinyali geçemez; o dönemde BIST ICT hesabı yeni işlem açmaz, açık işlemler sürer. Bu durum Portföy › 🤖 Oto & Yönetici panosunda yazar. Sermaye %60'ın altına düşerse ya da en az 20 işlemde ortalama R < 0 ve t ≤ −2,5 olursa hesap kapatılır. Tepeden %25 düşüşte hesap askıya alınır.
- **Uzman ekibi (10+1 uzman)**: Yeni "ICT uzmanı" eklendi. Varlıkta açık ICT işlemi ya da bekleyen limit emir varsa oy verir: testi geçen kural ±1, geçmeyen kural yalnız bilgi olarak ±0,25, bekleyen emir oyun %60'ı. Ağırlığı (kısa / orta / uzun ufuk) 0,8 / 0,4 / 0,2 ile başlar; isabeti ölçüldükçe ekip ağırlıkları gibi öğrenilir.
- **Fırsat ve FiboAyna ekipleri**: ICT kavramlarını filtre olarak kullanabilir. True Day Open'ın doğru tarafı, killzone saati, IPDA kuralı (konsolidasyon içinde dönüş arama) ve haftalık ritim bunlardan bazıları. Bir filtre canlıya alınmadan önce aynı sınama hattından geçmeli.
- **Bildirimler**: Oto hesap açılış ve kapanışları Telegram'a kartla gelir (kaynak "ICT").

## 9. Uyarılar (videolardan)

- Yüksek zaman dilimine bakmadan alınan işlem şanstır.
- Konsolidasyonda dönüş aranmaz.
- Breakaway gap'e geri dönüş beklenmez.
- ITL ya da ITH kırılırsa fikir çöptür.
- Küçücük stop atılmaz.
- Hayali 1:10 RR peşinden gidilmez.
- Çirkin price action'da işlem yapılmaz.
- Hacimsiz altcoinlerde uygulanmaz.
- Önce backtest ve forward test yapılır.

## 10. SMC / ICT kurulumları (Mehmet Said İNAL paylaşımları, 10.12.2026) ve Top-Down modeli

Ekiplerin eğitim kaynağı. Mekanik olarak yazılabilenler `ict_kural.py`'de kural oldu ve 4 piyasada **aynı sınamadan** geçer
(rastgele kıyas, t ≥ 2,5, iki dönem, 2 kat maliyet + Roan kapıları: ileriye yürüyen 6 pencerenin ≥5'i artı, DSR ≥ 0,95).
Geçen "geçti", yalnız ek kapılarda eksik kalan "ileri test" olur; ikisi de oto ICT hesaplarında izlenir, kalan canlıya alınmaz.

| Kural | Görseldeki kurulum | Mekanik karşılık | Zaman dilimi / piyasa |
|---|---|---|---|
| CISD | CISD (gövde, karşı serinin açılışının ötesinde kapanır) + likidite | ≥2 düşüş mumu serisi son 20 mumun dibini alır; mum gövdesiyle serinin ilk açılışının üstünde kapanır → açılışta giriş, stop serinin dibi | G, 4S, 1S · 4 piyasa |
| SWEEP_MSS_FVG | HTF Liquidity Grab + MSS + FVG (1:2); SSL + MSS + FVG; 4H sweep + LTF shift + FVG | dip süpürülür, 10 mumda kapanış süpürme öncesi tepeyi aşar ve FVG bırakır → FVG orta noktasına limit, stop süpürme dibi | G, 4S, 1S |
| IFVG | Inversion FVG; London Open IFVG | ayı FVG'si gövde kapanışıyla yukarı kırılır → üst kenarın yeniden testine limit | G, 4S |
| OTE79 | Demand → CHoCH → BOS → 0,79 retest | BOS'tan sonra itki ayağının %79 geri çekilmesine limit, stop ayağın dibi | G, 4S |
| BREAKER | BSL → SMS → Breaker Block; FVG + Breaker CE | süpürmeden önceki son yükseliş mumu, MSS ile kırılınca tepesinin testine limit | G, 4S |
| FVG_OB_IND | Order Block + FVG; Dealing range premium/discount; BOS + IDM + OB | BOS + FVG/OB (FVG_OB) ama yalnız 40 mumluk işlem aralığının alt yarısında | G, 4S |
| ASYA | London Open (Asya aralığı TS, CISD) | NY 02–05 arası Asya (20–00) dibi süpürülür, sonra CISD kapanışı → giriş, en geç 11:00 çıkış | 1S kripto |

Henüz kural olmayanlar (ekiplere bağlam, mekaniği belirsiz ya da tek başına sinyal değil):
- **Günlük bias mum çifti kuralları, haftalık → günlük bias:** yön filtresi olarak kullanılır (bütün gün içi kurallarda önceki günün yapısı zaten şart).
- **PD array'ler (IRL → ERL):** hedef seçimi: iç likiditeden (FVG) dış likiditeye (önceki tepe/dip). Ortak çıkış 2R/4R; ERL hedefli çıkış ayrıca sınanacak.
- **AMD / Power of 3:** PO3 kuralı (Bölüm 2, 4, 17) ile aynı fikir.
- **IDM (inducement), EQH/EQL, QML (Quasimodo), BPR, Volume Imbalance, SMT diverjansı, ICT makroları (NY saatleri):** sırayla kurala çevrilecek; SMT için iki ilişkili varlık (BTC–ETH, ES–NQ) gerekir.
- **NY killzone, 4H bias + LTF FVG:** PO3 ve Silver Bullet kurallarının içinde.

**Top-Down modeli (ekip özeti):** HTF (haftalık/günlük) yön → MTF (4S/1S) ilgi alanı (FVG, OB, Breaker) → killzone saatinde
LTF (15D/5D) MSS + yer değiştirme → giriş FVG/OB'de → stop yapının ötesinde → hedef karşı likidite (ERL). Stop dar olmamalı
(en az 0,5 × ATR); her işlem riskle sınırlı (kripto vadelide stopta ≈10 $, BIST'te %5 tavan).
