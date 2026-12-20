# -*- coding: utf-8 -*-
"""KRİPTO VADELİ MASASI (Kripto Vadeli Ekibi): 8 puan uzmanı + 11 aday uzman + risk sorumlusu + öğrenen katman + strateji kaynakları; ilk tasarım 12 uzmanlı karar motoru + bağımsız pozisyon yönetim motoru (kullanıcının 08.12.2026 tasarımı).

Giriş motoru (saatte bir, kapanmış mumlarla): her coin için LONG ve SHORT ayrı puanlanır (100 puan):
  SMC / ICT 20 · Price Action 15 · Formasyon 10 · Momentum (Stokastik RSI, FiboAyna WaveTrend) 10 · Trend / yapı 15 ·
  Hacim / emir akışı 15 · BTC korelasyon ve piyasa riski 10 · Risk / maliyet 5.
  Hiçbir gösterge tek başına işlem açtırmaz: puan ≥ 75 VE Baş Risk Sorumlusu (CRO) veto etmezse sanal işlem açılır.
  85+ çok güçlü, 75–84 güçlü, 65–74 izleme listesi, altı işlem yok.
Zaman dilimleri: 4 saat ana yön ve yapı · 1 saat SMC / ICT / trend · 15 dakika formasyon, süpürme ve giriş · anlık: BTC şoku, stop.
Mevcut sistemin çıktıları da uzmanlara girer (yalnız okunur): FiboAyna günlük WaveTrend / Stokastik RSI / VIDYA (fibo/s_kripto),
FiboAyna bölgeleri (radar/kripto), günlük teknik tarama (kripto/ozet.csv: formasyon, mum, kesişim / uyumsuzluk, balina, yapı,
destek / direnç, kırılım, RS), likidasyon haritası (turev/ozet.json), korelasyon (korelasyon/ozet.json), alfa modeli (alfa/kripto.json),
ekonomik takvim (haber/takvim.json), OKX fonlama oranı. FiboAyna'nın kodu ve kuralları değişmez.

Pozisyon yönetim motoru (giriş ekibinin fikrine bağlı kalmadan; canlı fiyatla oto_sanal her turda çağırır, mumlu kısmı saatlik):
  Çıkış modu geçmiş testle seçilir (degerlendirme/kv_masa.json → ayar): AVIZE = 1R'de stop başabaşa + en iyi fiyattan 3 × ATR(1s)
  izleyen stop; MOTOR = aşağıdaki dolar merdiveni (8 $ risk için tasarlandı; pozisyonun kendi riskine göre ölçeklenir):
  −5 $ yapı 1 saatlikte bozulduysa KAPAT · −7 $ momentum da tersse yarısını KÜÇÜLT · mutlak sınır KAPAT.
  Kâr merdiveni: +5 $ stop başabaşa (KORU) · +8 $ %30 kâr al · +10 $ %30 daha + izleyen stop · +20 $ kalanın yarısını realize et.
  İzleyen stop: ATR (2 × ATR 1s), yapı (son higher low / lower high) ve EMA21 (1s) içinden fiyata en yakın olanı; stop asla gevşemez.
  BTC acil protokolü: oto_sanal BTC kalkanı tetiklenirse ters yöndeki altcoin pozisyonları KAPAT (PROTECT); veri yoksa yeni işlem yok.
Güvenlik: izole marjin, en çok 20x (aynı riskte en düşük uygun kaldıraç), stopta ≈4 $ risk, aynı coinde tek pozisyon, en çok 5 pozisyon
(bekleyen limit emirler dahil), aynı yönde en çok 2, aynı coin + yönde kapanıştan sonra 4 saat bekleme, günlük zarar sınırı 10 $, art arda 3 kayıpta 12 saat mola, kayıp telafisi için büyütme yok, fonlama ve komisyon net kâra dahil.
Öğrenme: her işlemde uzman puanları saklanır; ogrenme özeti hangi uzman olumluyken net R'nin daha iyi olduğunu gösterir.
Ağırlıklar ancak geçmiş veri + ileriye dönük testle doğrulanınca değişir (bu sürümde sabit).
Kullanım: python kv_masa.py <cikti>   (sanal; gerçek emir yok. Yatırım tavsiyesi değildir.)"""
import datetime as dt
import math
import json
import os
import sys
import time

import numpy as np
import pandas as pd
import requests

AGIRLIK = {"smc_ict": 20, "pa": 15, "formasyon": 10, "momentum": 10, "trend": 15, "hacim": 15, "btc": 10, "risk": 5}
AGIRLIK0 = dict(AGIRLIK)   # başlangıç ağırlıkları; geçmiş test daha iyisini örnek dışında doğrularsa (kv_masa_test.agirlik_arastir) canlıda o kullanılır
ESIK_ISLEM, ESIK_GUCLU, ESIK_IZLE = 75, 85, 65
TUT_SAAT = 72   # en uzun tutma süresi: geçmiş testteki TUT (72 saat) ile aynı
PUAN75_IZLEME = True   # 12.12.2026 kullanıcı kararı: "puan 75+" yolu geçmiş testte hiç oluşmuyor (puan testte 65'i geçmiyor; değeri yalnız
#                        canlıdaki test edilmemiş ek verilere dayanıyor) → işlem açmaz, GÖLGE pozisyon olarak izlenir; canlı kayıtla kanıtlanınca açılır
ESIK_TEYIT = 40   # testi geçen ICT sinyali ya da öğrenen eşiği varken masanın en az teyit puanı
RISK_USD = 4.0              # stopta hedef kayıp (komisyon + kayma dahil); mutlak sınır 5 $ (12.12.2026: başlangıç döneminde 8 → 4 $, kullanıcı isteği)
MUTLAK_USD = 5.0
GUNLUK_ZARAR_USD = 10.0
HAFTALIK_ZARAR_USD = 25.0   # 12.12.2026: son 7 günde (kayan) kapanan işlemlerin toplam zararı bu sınırı aşarsa yeni işlem yok
KOR_RISK_MAKS = 1.75        # korelasyonlu toplam risk (RISK_USD katı): aday + aynı yöndeki açıkların risk × korelasyon toplamı
KOR_VARSAYILAN = 0.8        # korelasyonu ölçülemeyen açık pozisyon için temkinli varsayım (altcoin–altcoin tipik)
ARD_KAYIP, MOLA_SAAT = 3, 12
AYNI_YON = 2   # 12.12.2026: 3 → 2 (BTC %1-2 sıçradı, aynı yöndeki 3 short birlikte stop oldu)
MAKS, TUTAR_MAKS, KOM = 5, 200.0, 0.0005
HESAP = "kvmasa_kripto_vadeli"
EVREN_MAKS = 600   # 12.12.2026: Binance USDT-M sürekli vadelilerinin hepsi (522 sözleşme; 1 milyon $ hacim süzgecinden sonra kalanların tamamı)
MIN_STOP = 0.015


def log(*a): print(*a, flush=True)


# ------------------------------------------------------------------ veri
OKX_BAR = {"15m": "15m", "1h": "1H", "4h": "4H", "1d": "1Dutc"}


def mumlar_okx(baz, aralik, n=300):
    """12.12.2026: Binance'te SPOT paritesi olmayan (yalnız vadeli) coinler için OKX sürekli vadeli mumları (sayfalı, en çok n).
    Alıcı (taker) payı OKX mumunda yok → TakerBuy sütunu konmaz; o uzman bu coinde nötr kalır."""
    try:
        sat, son = [], None
        while len(sat) < n:
            p = {"instId": f"{baz}-USDT-SWAP", "bar": OKX_BAR[aralik], "limit": 100 if son else 300}   # geçmiş ucu en çok 100
            if son: p["after"] = son
            for dene in range(3):   # OKX herkese açık uç: saniyede ~10 istek; sınıra takılırsa (kod ≠ 0) kısa bekleyip yeniden
                j = requests.get("https://www.okx.com/api/v5/market/history-candles" if son else "https://www.okx.com/api/v5/market/candles", params=p, timeout=15).json()
                if str(j.get("code", "0")) == "0": break
                time.sleep(0.6 * (dene + 1))
            d = j.get("data") or []
            if not d: break
            sat += d; son = d[-1][0]
            if len(d) < 100: break
        if not sat:
            _OKX_YOK.add(baz); return mumlar_hl(baz, aralik, n)   # OKX'te sözleşme yok → Hyperliquid
        df = pd.DataFrame([x[:9] for x in sat], columns=["t", "Open", "High", "Low", "Close", "v", "Volume", "qv", "ok"]).drop_duplicates("t")
        df = df[df["ok"] == "1"]   # yalnız kapanmış mumlar
        df.index = pd.to_datetime(df["t"].astype("int64"), unit="ms"); df = df.sort_index()
        return df[["Open", "High", "Low", "Close", "Volume"]].astype(float).iloc[-n:]
    except Exception as ex:
        log("OKX mum", baz, aralik, str(ex)[:60]); return None


_OKX_YOK = set()
_ORACLE = set(); _ORACLE_VERI = {}


def mumlar_oracle(baz, aralik, n=300):
    """Oracle sunucusunun yayınladığı Binance VADELİ mumları (vadeli_mum/<BAZ>.json.gz; başka ücretsiz kaynakta olmayan coinler)."""
    try:
        if baz not in _ORACLE_VERI:
            import gzip, oto_sanal as OS
            yol = f"vadeli_mum/{baz}.json.gz"; ham = None
            if OS.KLON and os.path.exists(os.path.join(OS.KLON, yol)): ham = open(os.path.join(OS.KLON, yol), "rb").read()
            else:
                r = requests.get(OS.HAM + yol, timeout=20); ham = r.content if r.status_code == 200 else None
            _ORACLE_VERI[baz] = json.loads(gzip.decompress(ham)) if ham else None
        V_ = _ORACLE_VERI[baz]
        if not V_ or not V_.get(aralik): return None
        df = pd.DataFrame(V_[aralik], columns=["t", "Open", "High", "Low", "Close", "Volume", "TakerBuy"])
        df.index = pd.to_datetime(df["t"], unit="ms")
        return df[["Open", "High", "Low", "Close", "Volume", "TakerBuy"]].iloc[-n:]
    except Exception as ex:
        log("Oracle mum", baz, aralik, str(ex)[:60]); return None
HL_ARALIK = {"15m": ("15m", 900), "1h": ("1h", 3600), "4h": ("4h", 14400), "1d": ("1d", 86400)}


def mumlar_hl(baz, aralik, n=300):
    """Hyperliquid sürekli vadeli mumları (OKX'te de olmayan vadeli coinler için; ücretsiz, anahtarsız). Alıcı payı yok."""
    try:
        iv, sn = HL_ARALIK[aralik]; bit = int(time.time() * 1000); bas = bit - (n + 2) * sn * 1000
        for ad in (baz, "k" + baz):
            d = requests.post("https://api.hyperliquid.xyz/info", json={"type": "candleSnapshot", "req": {"coin": ad, "interval": iv, "startTime": bas, "endTime": bit}}, timeout=20).json()
            if isinstance(d, list) and d: break
        if not isinstance(d, list) or not d: return None
        df = pd.DataFrame([{"t": x["t"], "T": x["T"], "Open": float(x["o"]), "High": float(x["h"]), "Low": float(x["l"]), "Close": float(x["c"]), "Volume": float(x["v"])} for x in d])
        df = df[df["T"] < time.time() * 1000]   # yalnız kapanmış mumlar
        df.index = pd.to_datetime(df["t"], unit="ms")
        return df[["Open", "High", "Low", "Close", "Volume"]].iloc[-n:]
    except Exception as ex:
        log("Hyperliquid mum", baz, aralik, str(ex)[:60]); return None


def mumlar(baz, aralik, n=300):
    import bist_kripto as KR
    if baz in _ORACLE:   # Binance'in kendi vadeli mumları (Oracle sunucusu); yoksa aşağıdaki yedekler
        d_ = mumlar_oracle(baz, aralik, n)
        if d_ is not None and len(d_): return d_
    if baz in YALNIZ_VADELI: return mumlar_okx(baz, aralik, n) if baz not in _OKX_YOK else mumlar_hl(baz, aralik, n)
    r = KR._get(f"{KR.BINANCE}/klines", symbol=f"{baz}USDT", interval=aralik, limit=n)
    if not r: return None
    d = pd.DataFrame(r).iloc[:, :10]
    d.columns = ["t", "Open", "High", "Low", "Close", "Volume", "ct", "qv", "n", "TakerBuy"]
    d.index = pd.to_datetime(d["t"], unit="ms")
    d = d[["Open", "High", "Low", "Close", "Volume", "TakerBuy", "ct"]].astype(float)
    simdi = time.time() * 1000
    return d[d["ct"] < simdi].drop(columns="ct")          # yalnız kapanmış mumlar


def fonlama(baz):
    try:
        x = requests.get("https://www.okx.com/api/v5/public/funding-rate", params={"instId": f"{baz}-USDT-SWAP"}, timeout=10).json()["data"][0]
        return float(x["fundingRate"])
    except Exception:
        return None


def acik_pozisyon(baz):
    """OKX açık pozisyon (OI) geçmişi, saatlik: son 6 saatte OI değişimi (ücretsiz, anahtarsız). → oran ya da None"""
    try:
        d = requests.get("https://www.okx.com/api/v5/rubik/stat/contracts/open-interest-volume", params={"ccy": baz, "period": "1H"}, timeout=10).json()["data"]
        oi = [float(x[1]) for x in sorted(d, key=lambda z: int(z[0]))]
        return oi[-1] / oi[-7] - 1 if len(oi) >= 7 and oi[-7] > 0 else None
    except Exception:
        return None


# ------------------------------------------------------------------ göstergeler
def ema(x, n): return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def rsi(c, n=14):
    d = pd.Series(c).diff(); u = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); w = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + u / w.replace(0, np.nan))).fillna(50).to_numpy()


def stoch_rsi(c):
    r = pd.Series(rsi(c)); lo, hi = r.rolling(14).min(), r.rolling(14).max()
    st = (100 * (r - lo) / (hi - lo).replace(0, np.nan)).fillna(50); K = st.rolling(3).mean(); D = K.rolling(3).mean()
    return K.to_numpy(), D.to_numpy()


def macd_hist(c):
    m = ema(c, 12) - ema(c, 26); return m - ema(m, 9)


def atr(d, n=14):
    pc = d["Close"].shift(1)
    tr = pd.concat([d["High"] - d["Low"], (d["High"] - pc).abs(), (d["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean().to_numpy()


def adx(d, n=14):
    h, l = d["High"], d["Low"]; up, dn = h.diff(), -l.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0); ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
    a = pd.Series(atr(d, n), index=d.index)
    pdi = 100 * pd.Series(pdm, index=d.index).ewm(alpha=1 / n, adjust=False).mean() / a
    ndi = 100 * pd.Series(ndm, index=d.index).ewm(alpha=1 / n, adjust=False).mean() / a
    dx = 100 * (pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan)
    return float(dx.ewm(alpha=1 / n, adjust=False).mean().iloc[-1]), float(pdi.iloc[-1]), float(ndi.iloc[-1])


def vwap_gun(d):
    g = d.index.normalize(); tp = (d["High"] + d["Low"] + d["Close"]) / 3
    return float(((tp * d["Volume"]).groupby(g).cumsum() / d["Volume"].groupby(g).cumsum()).iloc[-1])


def swinglar(h, l, k=2):
    """Kesinleşmiş swing tepe ve dipleri (k mum her iki yanda): → [(sıra, fiyat)], [(sıra, fiyat)]"""
    T, D = [], []
    for i in range(k, len(h) - k):
        if h[i] == max(h[i - k:i + k + 1]): T.append((i, h[i]))
        if l[i] == min(l[i - k:i + k + 1]): D.append((i, l[i]))
    return T, D


# ------------------------------------------------------------------ uzmanlar (her biri 0…1 arası pay + gerekçe; yön: +1 LONG, −1 SHORT)
import re as _re
BALINA_AL = _re.compile(r"alımı|birikim|Alım emilimi")      # teknik_bulten / kart ile aynı sınıflama
BALINA_SAT = _re.compile(r"satışı|dağıtım|Satış emilimi")


def _balina_net(metin):
    """Günlük taramanın 'Balina' hücresi → (alım izi sayısı − satış izi sayısı)."""
    if not metin: return 0
    parca = [x.strip() for x in str(metin).split(",") if x.strip()]
    return sum(1 for x in parca if BALINA_AL.search(x)) - sum(1 for x in parca if BALINA_SAT.search(x))
def _ayna(d):
    """SHORT değerlendirmesi için fiyat ekseni aynalanır (ICT kurallarıyla aynı yöntem): aynı kural, ters yön."""
    import ict_kural as IK
    a = IK.ayna(d[["Open", "High", "Low", "Close"]]); a["Volume"] = d["Volume"]
    if "TakerBuy" in d: a["TakerBuy"] = d["Volume"] - d["TakerBuy"]   # OKX yedek verisinde alıcı payı yok (sütun eklenmez → uzman nötr)
    return a


def u_smc_ict(d1, d15, d4, yon, simdi, bolge, ict=None):
    """SMC (BOS/CHoCH, süpürme, FVG, eşit dipler) + ICT (premium/discount, OTE, killzone, yer değiştirme) + FiboAyna bölgesi."""
    import ict_kural as IK
    p, g = 0.0, []
    o, h, l, c = IK.diziler(d1); st = IK.yapi(h, l, c)
    if st[-1] == 1: p += 0.2; g.append("1s yapı yukarı (BOS)")
    if st[-1] == 1 and (st[-30:-1] == -1).any(): p += 0.05; g.append("CHoCH: yapı yeni döndü")
    o15, h15, l15, c15 = IK.diziler(d15); n = len(c15)
    if any(l15[i] < l15[max(0, i - 20):i].min() and c15[i] > l15[max(0, i - 20):i].min() for i in range(max(21, n - 8), n)):
        p += 0.2; g.append("15d likidite süpürmesi (dip alındı, içeri kapandı)")
    if any(l[i] > h[i - 2] for i in range(len(c) - 6, len(c))): p += 0.1; g.append("1s boğa FVG (yer değiştirme)")
    lo, hi = d4["Low"].iloc[-30:].min(), d4["High"].iloc[-30:].max(); px = c[-1]
    if hi > lo:
        konum = (px - lo) / (hi - lo)
        if konum <= 0.5: p += 0.15; g.append(f"4s işlem aralığında indirim bölgesi (%{konum * 100:.0f})")
        if 0.21 <= konum <= 0.38: p += 0.1; g.append("OTE (0,62–0,79 geri çekilme)")
    T, D = swinglar(h15, l15)
    if len(D) >= 2 and abs(D[-1][1] / D[-2][1] - 1) < 0.002: p += 0.05; g.append("eşit dipler (likidite havuzu)")
    s = simdi.hour
    if 7 <= s < 10 or 12 <= s < 15: p += 0.05; g.append("killzone (Londra / New York)")
    if bolge: p += 0.1; g.append(f"FiboAyna bölgesi: {bolge}")
    if ict: p += 0.3; g.append(f"ileri testteki ICT kuralı sinyal verdi: {ict.replace(' (ileri test)', '')}" if "(ileri test)" in ict else f"testi geçen ICT kuralı sinyal verdi: {ict}")
    return min(1.0, p), g


def u_pa(d1, d15, yon=1, oz=None):
    import tarayici as T
    p, g = 0.0, []
    m_gun = (oz or {}).get("Mum +" if yon > 0 else "Mum −")   # günlük taramanın son günlük mumu (gerçek yönlü metin)
    if m_gun: p += 0.15; g.append(f"günlük mum: {str(m_gun)[:40]}")
    for d, ad, w in ((d1, "1s", 0.45), (d15, "15d", 0.35)):
        m = T.mum_formasyonu(d[["Open", "High", "Low", "Close"]])
        if m.get("Mum yönü") == "Yükseliş": p += w; g.append(f"{ad} {m['Mum formasyonu']}")
    o, h, l, c = (d15[k].to_numpy() for k in ("Open", "High", "Low", "Close"))
    if (min(o[-1], c[-1]) - l[-1]) > 2 * abs(c[-1] - o[-1]) and c[-1] > o[-1]: p += 0.2; g.append("15d dipten reddediş (iğne)")
    return min(1.0, p), g


def u_formasyon(oz, yon, d1):
    """Günlük tarama (formasyon, kırılım) + 1 saatlik kırılım-geri test."""
    p, g = 0.0, []
    if oz:
        a, b = (oz.get("Formasyon +"), oz.get("Formasyon −")) if yon > 0 else (oz.get("Formasyon −"), oz.get("Formasyon +"))
        if a:   # teyitli / kırılmış formasyon tam puan; yalnız "oluşumda / içinde" olan daha az (henüz gerçekleşmedi)
            p += 0.4 if ("TEYİT" in str(a) or "KIRILIM" in str(a)) else 0.25; g.append(f"günlük formasyon: {a}")
        if b: p -= 0.2
        k = oz.get("Kırılım") if yon > 0 else oz.get("Kırılım −")
        if k: p += 0.3; g.append(f"kırılım: {k}")
    h, l, c = d1["High"].to_numpy(), d1["Low"].to_numpy(), d1["Close"].to_numpy()
    tepe = h[-30:-6].max()
    if c[-6:].max() > tepe and l[-3:].min() <= tepe * 1.003 and c[-1] > tepe: p += 0.3; g.append("1s kırılım + geri test")
    return max(0.0, min(1.0, p)), g


def u_momentum(d1, fibo, oz, yon=1):
    """Stokastik RSI (tek başına sinyal değil), RSI, MACD, FiboAyna WaveTrend / Stokastik RSI (günlük, yalnız okunur)."""
    p, g = 0.0, []; c = d1["Close"].to_numpy()
    K, D = stoch_rsi(c)
    if K[-1] > D[-1] and K[-2] <= D[-2] and K[-2] < 40: p += 0.25; g.append(f"1s Stokastik RSI yukarı kesişim (K ≈{K[-1] if yon > 0 else 100 - K[-1]:.0f})")
    elif K[-1] > D[-1]: p += 0.1
    r = rsi(c)[-1]
    if 40 <= r <= 68: p += 0.1
    mh = macd_hist(c)
    if mh[-1] > mh[-2] > mh[-3]: p += 0.15; g.append("MACD histogramı yükseliyor")
    if fibo:
        w1, w2 = fibo.get("wt1"), fibo.get("wt2")
        if w1 is not None and w2 is not None:
            if w1 > w2: p += 0.25; g.append(f"FiboAyna WaveTrend yukarı ({w1 * yon:.0f}/{w2 * yon:.0f})")   # SHORT'ta fibo aynalı (−wt): gerçek değer gösterilir
            if w1 < -50 and w1 > w2: p += 0.1; g.append("FiboAyna WaveTrend aşırı satımdan dönüyor")
        k_, d_ = fibo.get("srK"), fibo.get("srD")
        if k_ is not None and d_ is not None and k_ > d_: p += 0.1; g.append("FiboAyna günlük Stokastik RSI yukarı")
    if oz:   # günlük taramada bu yönde (gizli dahil) uyumsuzluk: LONG pozitif, SHORT negatif
        ara = ("pozitif" if yon > 0 else "negatif") + " uyumsuzluk"
        if ara in (str(oz.get("Kesişim/Uyumsuzluk") or "") + " " + str(oz.get("Sinyal +" if yon > 0 else "Sinyal −") or "")).lower():
            p += 0.1; g.append(f"günlük {ara}")
    return min(1.0, p), g


def u_trend(d4, d1, d15, fibo, oz, yon=1):
    """Piyasa yapısı ve trend: EMA 9/21/50/200 (4s), çoklu zaman dilimi yapı uyumu, ADX, VWAP, FiboAyna VIDYA, destek / direnç."""
    import ict_kural as IK
    p, g = 0.0, []; c4 = d4["Close"].to_numpy(); px = c4[-1]
    e = [ema(c4, n)[-1] for n in (9, 21, 50, 200)]
    if px > e[2] > e[3]: p += 0.25; g.append("4s fiyat > EMA50 > EMA200")
    if e[0] > e[1]: p += 0.1
    uy = sum(1 for d in (d4, d1, d15) if IK.yapi(*IK.diziler(d)[1:])[-1] == 1)
    p += 0.1 * uy; g.append(f"yapı uyumu {uy}/3 zaman dilimi")
    a, pdi, ndi = adx(d1)
    if a >= 20 and pdi > ndi: p += 0.15; g.append(f"ADX {a:.0f} (trend güçlü, yön yukarı)")
    if d15["Close"].iloc[-1] > vwap_gun(d15): p += 0.1; g.append("fiyat günlük VWAP üstünde")
    if fibo and fibo.get("v14") is not None and px > fibo["v14"]: p += 0.1; g.append("FiboAyna VIDYA 14 üstünde")
    yg = str((oz or {}).get("Yapı") or "")
    if ("YÜKSELEN" in yg and yon > 0) or ("DÜŞEN" in yg and yon < 0): p += 0.1; g.append(f"günlük yapı: {yg}")
    return min(1.0, p), g


def u_hacim(d1, yon, lik, fon, oz):
    """RVOL, CVD (Binance gerçek alıcı hacmi), balina, likidasyon haritası (mıknatıs), fonlama (kalabalık taraf)."""
    import tarayici as T
    p, g = 0.0, []; V = d1["Volume"].to_numpy()
    rv = V[-3:].mean() / max(V[-50:-3].mean(), 1e-12); c_ = d1["Close"].to_numpy()
    if rv >= 1.5 and c_[-1] > c_[-4]: p += 0.25; g.append(f"RVOL {rv:.1f} (yüksek hacim bu yönde)")   # aynalı uzayda: işlem yönünde hareket
    elif rv >= 1.5: g.append(f"RVOL {rv:.1f} ama hacim ters yönde")
    cv = T.cvd(d1)
    if (cv.get("CVD eğimi") or 0) > 0.05: p += 0.25; g.append(f"CVD alıcı lehine ({cv['CVD eğimi'] * yon:+.2f})")
    if "Birikim" in str(cv.get("Fiyat–CVD uyumsuzluğu", "")): p += 0.1; g.append("fiyat–CVD birikim uyumsuzluğu")
    bn = _balina_net((oz or {}).get("Balina"))
    if bn * yon > 0: p += 0.1; g.append(f"balina izi bu yönde: {str(oz['Balina'])[:50]}")
    elif bn * yon < 0: p -= 0.1; g.append(f"balina izi ters yönde: {str(oz['Balina'])[:50]}")
    if lik:
        ust = [x for x in lik.get("ust" if yon > 0 else "alt", []) if abs(x["uzaklik"]) < 0.04]
        if ust and max(x["guc"] for x in ust) > 0.6: p += 0.15; g.append("yakın likidasyon kümesi hedef yönünde (mıknatıs)")
    oi = (oz or {}).get("_oi") if isinstance(oz, dict) else None
    if oi is not None:
        fy = d1["Close"].iloc[-1] / d1["Close"].iloc[-7] - 1
        if oi > 0.02 and fy > 0: p += 0.15; g.append(f"açık pozisyon artıyor (+%{oi * 100:.1f}) ve fiyat bu yönde: yeni para giriyor")
        elif oi < -0.03 and fy > 0: p -= 0.1; g.append("fiyat bu yönde ama açık pozisyon azalıyor (kapatma rallisi)")
    ak = (oz or {}).get("_akilli") if isinstance(oz, dict) else None
    if ak and ak.get("hesap", 0) >= 3:   # Hyperliquid'de kalıcı kârlı cüzdanların net pozisyonu (zincir üstü, akilli_cuzdan.py)
        if ak["net"] * yon >= 0.3: p += 0.15; g.append(f"akıllı cüzdanlar bu yönde ({ak['hesap']} hesap, net {ak['net'] * yon:+.2f})")
        elif ak["net"] * yon <= -0.3: p -= 0.15; g.append(f"akıllı cüzdanlar ters yönde ({ak['hesap']} hesap)")
    cz = (oz or {}).get("_cz") if isinstance(oz, dict) else None
    if cz and cz.get("ls_oran"):   # Coinalyze: Binance'te long / short hesap oranı (kalabalık taraf ters işaret)
        ls = float(cz["ls_oran"])
        if ls >= 2.5: p += -0.1 if yon > 0 else 0.1; g.append(f"Binance hesaplarının çoğu long (oran {ls:.2f}): long tarafı kalabalık")
        elif ls <= 0.7: p += 0.1 if yon > 0 else -0.1; g.append(f"Binance hesaplarının çoğu short (oran {ls:.2f}): short tarafı kalabalık")
    if cz and (cz.get("lik_long_24s") or cz.get("lik_short_24s")):
        ll, ss = cz.get("lik_long_24s") or 0, cz.get("lik_short_24s") or 0
        if max(ll, ss) >= 1e6 and max(ll, ss) >= 3 * max(1, min(ll, ss)):
            g.append(f"24 saatte {'long' if ll > ss else 'short'} likidasyonları ağır basıyor (long {ll / 1e6:.1f} M$, short {ss / 1e6:.1f} M$)")
    stb = (oz or {}).get("_stable") if isinstance(oz, dict) else None
    if stb and stb.get("d7") is not None:   # DefiLlama: toplam stablecoin arzı (piyasaya giren / çıkan nakit)
        if stb["d7"] * yon > 0.005: p += 0.1; g.append(f"stablecoin arzı 7 günde %{stb['d7'] * 100:+.1f} (nakit bu yönü destekliyor)")
        elif stb["d7"] * yon < -0.005: p -= 0.1; g.append(f"stablecoin arzı 7 günde %{stb['d7'] * 100:+.1f} (nakit ters yönde)")
    if fon is not None:
        f = fon * yon
        if f < 0: p += 0.15; g.append(f"fonlama karşı tarafta kalabalık ({fon * 100:+.3f}%)")
        elif f > 0.0005: p -= 0.2; g.append(f"fonlama aşırı, bu taraf kalabalık ({fon * 100:+.3f}%)")
    return max(0.0, min(1.0, p)), g


def u_btc(btc1, d1, yon, kalkan):
    """BTC yönü, coin–BTC korelasyonu, ani BTC oynaklığı (ATR'ye göre uyarlanmış)."""
    p, g = 0.5, []
    if kalkan.get("yon") and kalkan["yon"] == -yon: return 0.0, ["BTC kalkanı ters yönde tetiklendi"]
    cb = btc1["Close"].to_numpy(); eb = ema(cb, 50)
    # SHORT'ta btc1 aynalı gelir (degerlendir): aynalı BTC'nin EMA50 üstünde olması = gerçek BTC'nin işlem yönünde olması.
    # 12.12.2026 düzeltme: eskiden burada yön bir kez daha ters çevriliyordu → SHORT'ta BTC yükselirken puan veriliyordu.
    lehte = bool(cb[-1] > eb[-1])
    if lehte: p += 0.3; g.append("BTC 1s EMA50'ye göre aynı yönde")
    else: p -= 0.3; g.append("BTC ters yönde")
    a = atr(btc1)[-1] / cb[-1]; hareket = abs(cb[-1] / cb[-2] - 1)
    if hareket > 3 * a: p -= 0.3; g.append(f"BTC ani hareket (1 saatte %{hareket * 100:.1f} > 3 ATR)")
    try:
        bh = btc1["Close"].reindex(d1.index)   # aynı saatler (eksik mumlu coinde kaymasın)
        r1 = d1["Close"].iloc[-168:].pct_change(); r2 = bh.iloc[-168:].pct_change(); k = r1.corr(r2)
        if k > 0.7 and not lehte: p -= 0.2; g.append(f"BTC korelasyonu yüksek ({k:.2f}) ve BTC ters")
    except Exception: pass
    return max(0.0, min(1.0, p)), g


def u_risk(stop_yuzde, fon, oz, yon, px):
    """Risk / maliyet: stop mesafesi makul mü, maliyet R'nin ne kadarı, hedefe (direnç) alan var mı."""
    p, g = 1.0, []
    mal = 2 * KOM + 0.002
    if mal / stop_yuzde > 0.25: p -= 0.5; g.append(f"maliyet stopun %{mal / stop_yuzde * 100:.0f}'i")
    if stop_yuzde > 0.08: p -= 0.3; g.append(f"stop geniş (%{stop_yuzde * 100:.1f})")
    try:
        ser = float(str(oz.get("Direnç" if yon > 0 else "Destek")).replace(",", "").split()[0]) if oz else None
        if ser and (ser - px) * yon > 0 and abs(ser / px - 1) < 2 * stop_yuzde: p -= 0.4; g.append(f"en yakın {'direnç' if yon > 0 else 'destek'} 2R'den yakın")
    except Exception: pass
    return max(0.0, p), g


# ------------------------------------------------------------------ ADAY uzmanlar (12.12.2026): KAYIT MODU — hesaplanır, kaydedilir, gerekçede
# görünür ama PUANA GİRMEZ. kv_masa_test geçmiş testinde (göreli güç, sıkışma) ya da biriken canlı kayıtlarla (prim, emir defteri)
# öğrenen katmana anlamlı katkı kanıtlanırsa puana alınır. Hepsi 0…1 pay + gerekçe; SHORT'ta mumlar aynalıdır (degerlendir).
ADAY = ("goreli", "sikisma", "prim", "defter", "risk_yer", "pa_geri", "hacim_yon", "turev", "baglam", "fibo_tam", "temel")


def u_temel(tp, yon):
    """Temel analiz uzmanı (aday, 12.12.2026): coinin temel puanı (temel_varlik.py: arz yapısı, likidite, değerleme, gelir / TVL, 0–100).
    Uzunda yüksek, kısada düşük temel puan olumlu. Geçmiş (o tarihteki) temel veri yok → yalnız canlı kayıtla sınanır."""
    if tp is None: return None, []
    v = float(tp) / 100.0; v = v if yon > 0 else 1 - v
    return float(np.clip(v, 0, 1)), [f"temel puan {tp:.0f}/100"]
# 12.12.2026: risk_yer / pa_geri / hacim_yon — geçmiş testte "zayıf" çıkan risk, Price Action ve hacim uzmanlarının YENİDEN TASARIMI.
# Eskilerin testteki parçaları (stop mesafesi, tek mum formasyonu, RVOL / CVD) öğrenene yeni bilgi vermiyordu; bu tasarımlar yalnız mumla
# ölçülebilir ve önce aday olarak sınanır: katkısı gürültü payını aşan, eskisinin yerine puana alınır.


def u_fibo_tam(fv, px, yon, ws=None):
    """FİBOAYNA SORUMLUSU (12.12.2026, kullanıcı isteği): kullanıcının FiboAyna göstergesinin BÜTÜN çizimleri — kod / kural değişmez, yalnız
    çıktıları okunur (canlı: günlük tarama fibo/kripto.json; geçmiş test: aynı fonksiyonlar o güne kadarki günlük mumlarla).
    · Boğa Çizgisi (haftalık VIDYA) · 5-8-14 bulutu · hareketli ortalama tablosu (günlük / haftalık / aylık VIDYA 5…233, H34 / H55 dahil)
    · yapı tipi (Golden Zone / yükseliş / düşüş / bant) · fiyat PDA-1 / PDA-2 alım bölgesinde mi · FiboAyna stop noktası (yapı bozuldu mu, stop
    mesafesi) · formasyon (yön ve durum) · özel WaveTrend ve Stokastik RSI (günlük). SHORT'ta kurallar ters yönde okunur. → 0…1 (0,5 nötr)."""
    if not fv or not px: return None, []
    p, g = 0.5, []
    try:
        bg = fv.get("boga")
        if bg and bg == bg:
            if (px - bg) * yon > 0: p += 0.12; g.append("Boğa Çizgisi işlem yönünde")
            else: p -= 0.12; g.append("Boğa Çizgisi ters tarafta")
        bd = fv.get("bd")
        if bd in ("yukari", "asagi"):
            if (bd == "yukari") == (yon > 0): p += 0.08; g.append("5-8-14 bulutu işlem yönünde")
            else: p -= 0.08; g.append("5-8-14 bulutu ters")
        ho = fv.get("ho") or {}
        vs = [v for k_ in ("g", "h", "a") for v in (ho.get(k_) or []) if v and v == v]   # geçmişi yetmeyen (NaN) ortalama sayılmaz
        if vs:
            fr = sum(1 for v in vs if (px - v) * yon > 0) / len(vs)
            p += 0.2 * (fr - 0.5); g.append(f"hareketli ortalama tablosu: {fr * 100:.0f}%'i işlem yönünde (günlük / haftalık / aylık)")
        tip = fv.get("tip")
        if tip in ("gz", "yukselis"):
            p += 0.1 if yon > 0 else -0.1; g.append("FiboAyna yapısı yükselişte" + (" (Golden Zone)" if tip == "gz" else ""))
        elif tip == "dusus":
            p += 0.1 if yon < 0 else -0.1; g.append("FiboAyna yapısı düşüşte")
        st = fv.get("stop")
        if yon > 0:
            for ad_, z in (("PDA-1", fv.get("p1")), ("PDA-2", fv.get("p2"))):
                if z and min(z) <= px <= max(z): p += 0.1; g.append(f"fiyat {ad_} alım bölgesinde"); break
            if st and px > st and (px - st) / px <= 0.08: p += 0.05; g.append("FiboAyna stopu yakın (makul risk)")
            elif st and px <= st: p -= 0.15; g.append("FiboAyna stopu kırılmış")
        else:
            if st and px < st: p += 0.1; g.append("fiyat FiboAyna stopunun altında (yapı bozuldu)")
        fm = fv.get("fm") or {}
        if fm.get("ad") and not fm.get("basarisiz"):
            yk = bool(fm.get("yukselis"))
            if yk == (yon > 0): p += 0.08; g.append(f"formasyon işlem yönünde: {str(fm.get('ad'))[:30]}")
            else: p -= 0.08; g.append(f"formasyon ters: {str(fm.get('ad'))[:30]}")
        if ws:
            if ws.get("wt1") is not None and ws.get("wt2") is not None and (ws["wt1"] - ws["wt2"]) * yon > 0: p += 0.05; g.append("özel WaveTrend işlem yönünde")
            if ws.get("srK") is not None and ws.get("srD") is not None and (ws["srK"] - ws["srD"]) * yon > 0: p += 0.04; g.append("Stokastik RSI işlem yönünde")
    except Exception:
        return None, []
    return float(np.clip(p, 0, 1)), g


def u_baglam(d4):
    """Bağlam (haftalık / günlük, 4s mumlardan): · haftalık aralıkta (son 42 mum = 7 gün) konum işlem yönünde güçlü ama tepede değil (%50–90)
    · 20 günlük ortalamanın (EMA120, 4s) üstünde ve eğimi işlem yönünde · fiyat 50 günlük tepeye %3'ten yakın değil (hedef yönünde alan).
    Aynalı uzayda SHORT için tersi. → 0…1"""
    h, l, c = (d4[k].to_numpy() for k in ("High", "Low", "Close")); p, g = 0.0, []
    if len(c) < 130: return 0.0, []
    hi, lo = h[-42:].max(), l[-42:].min(); kn = (c[-1] - lo) / (hi - lo) if hi > lo else 0.5
    if 0.5 <= kn <= 0.9: p += 0.4; g.append(f"haftalık aralıkta konum %{kn * 100:.0f} (güçlü, tepede değil)")
    e = ema(c, 120)
    if c[-1] > e[-1] and e[-1] > e[-7]: p += 0.3; g.append("20 günlük ortalamanın üstünde, eğim işlem yönünde")
    if c[-1] < h[-300:].max() * 0.97: p += 0.3; g.append("50 günlük tepeye %3'ten uzak (hedef yönünde alan)")
    return min(1.0, p), g


def u_turev(T, d1, yon):
    """Türev (vadeli piyasa akışı) — KENDİ geçmişine göre ölçülür (borsalar arası seviye farkı karışmasın):
    · açık pozisyon (OI) 24 saatte artıyor VE fiyat işlem yönünde → yeni para bu yönde (+0,35); OI düşerken yön hareketi (kapatma) → 0
    · agresif alıcı / satıcı hacim oranı son 4 saatte 7 günlük ortalamasından işlem yönünde belirgin sapmış (+0,3)
    · hesapların long / short oranı 7 günlük z-skoruyla KARŞI tarafa yığılmış (kalabalık ters: +0,35); işlem tarafına aşırı yığılma (−0,2)
    T: zaman dizinli (UTC, saat dilimsiz) tablo; sütunlar oi, taker (alış / satış), ls (long / short hesap oranı). Yoksa (None, [])."""
    if T is None or len(T) < 48: return None, []
    p, g = 0.0, []; t_son = T.index[-1]
    try:
        o24 = T["oi"].asof(t_son - pd.Timedelta(hours=24)); doi = T["oi"].iloc[-1] / o24 - 1 if o24 and o24 == o24 else None
        fy = d1["Close"].iloc[-1] / d1["Close"].iloc[-25] - 1 if len(d1) > 25 else 0.0   # aynalı uzayda: işlem yönünde hareket > 0
        if doi is not None and doi > 0.03 and fy > 0: p += 0.35; g.append(f"açık pozisyon 24 saatte %{doi * 100:+.0f} ve fiyat işlem yönünde (yeni para)")
        hf = T[T.index > t_son - pd.Timedelta(days=7)]
        tk4 = np.log(hf["taker"][hf.index > t_son - pd.Timedelta(hours=4)].clip(lower=1e-6)).mean(); tk7 = np.log(hf["taker"].clip(lower=1e-6)).mean()
        if tk4 == tk4 and tk7 == tk7 and (tk4 - tk7) * yon > 0.05: p += 0.3; g.append("agresif hacim son 4 saatte işlem yönüne kaydı")
        ls = np.log(hf["ls"].clip(lower=1e-6)); z = (ls.iloc[-1] - ls.mean()) / ls.std() if ls.std() > 0 else 0.0
        if z * yon < -1: p += 0.35; g.append("hesaplar karşı tarafa yığılmış (kalabalık ters)")
        elif z * yon > 1.5: p -= 0.2; g.append("hesaplar bu tarafa aşırı yığılmış")
    except Exception:
        return None, []
    return float(np.clip(p, 0, 1)), g


def turev_okx(baz):
    """Canlı türev verisi (OKX rubik, saatlik, ~7+ gün): oi (USD), taker (alış / satış), ls (long / short hesap oranı) → tablo ya da None."""
    try:
        def al_(yol, **p):
            d = requests.get("https://www.okx.com/api/v5/rubik/stat/" + yol, params={"ccy": baz, "period": "1H", **p}, timeout=10).json().get("data") or []
            time.sleep(0.45); return d
        oi = {int(r[0]): float(r[1]) for r in al_("contracts/open-interest-volume")}
        tk = {int(r[0]): float(r[2]) / max(float(r[1]), 1e-9) for r in al_("taker-volume", instType="CONTRACTS")}
        ls = {int(r[0]): float(r[1]) for r in al_("contracts/long-short-account-ratio")}
        ts = sorted(set(oi) & set(tk) & set(ls))
        if len(ts) < 48: return None
        return pd.DataFrame({"oi": [oi[t] for t in ts], "taker": [tk[t] for t in ts], "ls": [ls[t] for t in ts]},
                            index=pd.to_datetime(ts, unit="ms"))
    except Exception:
        return None


def u_risk_yer(d4, px, stop_yuzde):
    """Risk (yer): hedef yönündeki ilk engel (4s kesinleşmiş swing tepesi; aynalı uzayda SHORT için dip) kaç R uzakta.
    1R'den yakın engel → 0; 3R ve üstü (ya da 90 mumda engel yok) → 1."""
    h, l = d4["High"].to_numpy()[-90:], d4["Low"].to_numpy()[-90:]
    T_, _ = swinglar(h, l)
    ust = [v for _, v in T_ if v > px * 1.002]
    oda = (min(ust) / px - 1) / max(stop_yuzde, 1e-6) if ust else 4.0
    p = float(np.clip((oda - 1) / 2, 0, 1))
    return p, [f"hedef yönündeki ilk 4s engeli {'yok (90 mum)' if not ust else f'{oda:.1f}R uzakta'}"]


def u_pa_geri(d1):
    """Price Action (geri çekilme): son 1s itkisinin (itki dibi → son swing tepesi) %30–65'i geri alınmış ve son mum işlem yönünde dönmüş."""
    o, h, l, c = (d1[k].to_numpy() for k in ("Open", "High", "Low", "Close"))
    T_, _ = swinglar(h, l)
    if not T_ or T_[-1][0] < 26 or len(c) - 1 - T_[-1][0] < 2: return 0.0, []
    iH, H = T_[-1]; L = l[iH - 24:iH].min()
    if H <= L: return 0.0, []
    r = (H - c[-1]) / (H - L); p, g = 0.0, []
    if 0.3 <= r <= 0.65:
        p = 0.6; g.append(f"1s itkisinin %{r * 100:.0f}'i geri alındı (devam bölgesi)")
        if c[-1] > o[-1] and c[-1] > c[-2]: p = 1.0; g.append("son 1s mumu işlem yönünde döndü")
    return p, g


def u_hacim_yon(d1, d15):
    """Hacim (yönlü): son 24 saatte hacmin işlem yönündeki mumlardaki payı + agresif alıcı (taker) payı son 2 saatte günlük ortalamanın üstünde."""
    o, c, V = (d1[k].to_numpy()[-24:] for k in ("Open", "Close", "Volume")); p, g = 0.0, []
    s_ = V[c > o].sum() / max(V.sum(), 1e-12)
    if s_ > 0.5: p += float(min(0.6, (s_ - 0.5) * 4)); g.append(f"24 saatte hacmin %{s_ * 100:.0f}'i işlem yönündeki mumlarda")
    if "TakerBuy" in d15:
        tb = (d15["TakerBuy"] / d15["Volume"].replace(0, np.nan)).to_numpy()
        son, gun = np.nanmean(tb[-8:]), np.nanmean(tb[-96:])
        if son == son and gun == gun and son > gun + 0.02: p += 0.4; g.append("agresif alıcı payı son 2 saatte günlük ortalamanın üstünde")
    return min(1.0, p), g


def u_goreli(d1, btc1, yon=1):
    """Göreli güç: coinin 24 saat ve 7 günlük getirisi BTC'ninkinden iyi mi (aynalı uzayda = işlem yönünde güçlü: SHORT'ta BTC'den zayıf).
    BTC serisi coinin mum saatlerine hizalanır (eksik mumlu coinde kayma olmasın). Metin gerçek yönle."""
    b_ = btc1["Close"].reindex(d1.index).ffill(); ok = b_.notna().to_numpy()
    c, b = d1["Close"].to_numpy()[ok], b_.to_numpy()[ok]; p, g = 0.0, []
    for n_, ad, w in ((24, "24 saat", 0.5), (168, "7 gün", 0.5)):
        if len(c) > n_ and len(b) > n_:
            fark = (c[-1] / c[-1 - n_] - 1) - (b[-1] / b[-1 - n_] - 1)
            if fark > 0: p += w; g.append(f"BTC'ye göre {'güçlü' if yon > 0 else 'zayıf'} ({ad})")
    return p, g


def u_sikisma(d1):
    """Oynaklık sıkışması: 1 saatlik Bollinger (20, 2) bant genişliği son 120 mumun en dar %20'sinde mi; sıkışmadan sonra
    bant işlem yönünde kırıldı mı (aynalı uzayda üst bant = gerçek yönde kırılım)."""
    c = pd.Series(d1["Close"].to_numpy()); m = c.rolling(20).mean(); sd = c.rolling(20).std(); bw = (4 * sd / m).to_numpy()
    if len(c) < 140 or np.isnan(bw[-1]): return 0.0, []
    esik = np.nanquantile(bw[-120:], 0.2); p, g = 0.0, []
    once = bool(np.nanmin(bw[-6:-1]) <= esik); simdi_ = bool(bw[-1] <= esik)
    if simdi_: p += 0.4; g.append("oynaklık sıkışması (bant en dar %20'de)")
    if once and c.iloc[-1] > (m + 2 * sd).iloc[-1]: p += 0.6; g.append("sıkışma sonrası bant işlem yönünde kırıldı")
    return min(1.0, p), g


def u_prim(prim, yon):
    """Vadeli prim: işaret fiyatının endekse (spot sepeti) göre primi. Aynı yönde aşırı prim = o taraf kalabalık (geç kalınmış)."""
    if prim is None: return None, []
    x = prim * yon
    if x > 0.003: return 0.2, [f"vadeli prim bu yönde aşırı (%{prim * 100:+.2f}): kalabalık"]
    if x < -0.001: return 0.8, [f"vadeli prim ters yönde (%{prim * 100:+.2f}): karşı taraf kalabalık"]
    return 0.5, []


def u_defter(denge, yon):
    """Emir defteri: fiyatın ±%1'i içindeki alış − satış miktarı / toplam (OKX vadeli). İşlem yönünde baskın taraf destek."""
    if denge is None: return None, []
    p = 0.5 + 0.5 * max(-1.0, min(1.0, denge * yon))
    return p, ([f"emir defteri bu yönde ağır (denge {denge * yon:+.2f})"] if denge * yon > 0.2 else
               [f"emir defteri ters yönde ağır (denge {denge * yon:+.2f})"] if denge * yon < -0.2 else [])


def primler():
    """OKX: USDT sürekli vadelilerin işaret fiyatı / endeks fiyatı − 1 → {baz: prim} (tek istek + tek istek)."""
    try:
        idx = {x["instId"].split("-")[0]: float(x["idxPx"]) for x in requests.get("https://www.okx.com/api/v5/market/index-tickers",
               params={"quoteCcy": "USDT"}, timeout=15).json().get("data", []) if float(x.get("idxPx") or 0) > 0}
        out = {}
        for x in requests.get("https://www.okx.com/api/v5/public/mark-price", params={"instType": "SWAP"}, timeout=15).json().get("data", []):
            b, q = x["instId"].split("-")[:2]
            if q == "USDT" and b in idx and float(x.get("markPx") or 0) > 0: out[b] = float(x["markPx"]) / idx[b] - 1
        return out
    except Exception as ex:
        log("vadeli prim alınamadı:", str(ex)[:80]); return {}


def defter_dengesi(baz):
    """OKX vadeli emir defteri (400 kademe): fiyatın ±%1'i içinde (alış − satış) / (alış + satış)."""
    try:
        d = requests.get("https://www.okx.com/api/v5/market/books", params={"instId": f"{baz}-USDT-SWAP", "sz": 400}, timeout=10).json()["data"][0]
        a = [(float(x[0]), float(x[1])) for x in d["asks"]]; b = [(float(x[0]), float(x[1])) for x in d["bids"]]
        if not a or not b: return None
        orta = (a[0][0] + b[0][0]) / 2
        al = sum(q for px, q in b if px >= orta * 0.99); sat = sum(q for px, q in a if px <= orta * 1.01)
        return (al - sat) / (al + sat) if al + sat > 0 else None
    except Exception:
        return None


def u_rejim(d4, btc4):
    a, _, _ = adx(d4); vol = float(np.std(np.diff(np.log(btc4["Close"].to_numpy()[-60:])))) * np.sqrt(6 * 365)
    return {"adx_4s": round(a, 1), "btc_yillik_oynaklik": round(vol, 2), "durum": "trend" if a >= 25 else "yatay" if a < 18 else "geçiş"}


def ogrenen_olasilik(O, uz, yon, d1, sy):
    """Öğrenen katman (kv_masa_test.py): geçmiş testte şansı (taban oranı) anlamlı geçtiyse işlemin artıda kapanma olasılığı; yoksa None."""
    if not O or O.get("karar") != "geçti" or O.get("kazanan") not in ("lojistik", "lojistik_l2"): return None   # ikisi de aynı biçim: w · [1, z]
    if not O.get("sizintisiz"): return None   # 12.12.2026: gelecek sızıntısı düzeltilmeden (etiketin hemen öğrenilmesi) eğitilmiş model kullanılmaz
    # özellikler: uzmanların ham (0–1) puanı; eski model (ozellik_olcek yok) başlangıç ağırlıklarıyla ölçeklenmiş puanla eğitildi
    ham = O.get("ozellik_olcek") == "ham"
    c = d1["Close"].to_numpy(); x = np.array([uz[u] if ham else uz[u] * AGIRLIK0[u] for u in AGIRLIK0] + [yon, rsi(c)[-1], adx(d1)[0], atr(d1)[-1] / c[-1], sy], float)
    z = np.clip((x - np.array(O["olcek"]["mu"])) / np.array(O["olcek"]["sd"]), -5, 5)
    return float(1 / (1 + np.exp(-(np.array(O["lojistik_w"]) @ np.r_[1.0, z]))))


def u_quant(kod, yon, alfa, ogren):
    """Olasılık / beklenen değer: alfa modelinin yönü ve öğrenen katmanın olasılığı (yalnız testi geçtiyse)."""
    g = []; k = 1.0
    if ogren is not None:
        k = 0.7 + 0.6 * ogren; g.append(f"öğrenen katman: artıda kapanma olasılığı %{ogren * 100:.0f}")
    a = (alfa or {}).get(kod) or {}
    if a.get("p") is not None:
        if (a["p"] > 0) == (yon > 0): g.append(f"alfa modeli lehte ({a['p']:+.2f})")
        else: k -= 0.1; g.append(f"alfa modeli aleyhte ({a['p']:+.2f})")
    return k, g


def u_fiboayna(fv, px, yon):
    """FiboAyna uzmanı (kullanıcının göstergesi; kod / kural değişmez, yalnız günlük tarama çıktısı fibo/kripto.json okunur):
    Boğa Çizgisi, 5-8-14 bulutu, yapı tipi (Golden Zone ↗ / düşüş ↘ / bant), fiyatın alım bölgesinde (PDA-1 / GZ) olup olmadığı,
    FiboAyna stop seviyesi ve FiboAyna fabrikasının aynı / ters yöndeki taze sinyali (öğrenen katmanın elediği sinyal sayılmaz).
    Ağırlıklı puana girmez (geçmiş testi saatlik masada yapılamadı): puanı en çok ±%10 değiştiren çarpan + gerekçe."""
    if not fv or not px: return 1.0, [], None
    p, g = 0.5, []
    bg = fv.get("boga")
    if bg:
        if (px - bg) * yon > 0: p += 0.15; g.append(f"Boğa Çizgisi {'üstünde' if yon > 0 else 'altında'} ({bg:g})")
        else: p -= 0.15; g.append(f"Boğa Çizgisi ters tarafta ({bg:g})")
    bd = fv.get("bd")
    if bd in ("yukari", "asagi"):
        if (bd == "yukari") == (yon > 0): p += 0.1; g.append("FiboAyna bulutu bu yönde")
        else: p -= 0.1; g.append("FiboAyna bulutu ters yönde")
    tip = fv.get("tip")
    if tip == "gz" and yon > 0 or tip == "dusus" and yon < 0: p += 0.05; g.append(f"yapı: {'Golden Zone ↗' if tip == 'gz' else 'düşüş ↘'} · {fv.get('bas') or ''}".strip(" ·"))
    elif tip in ("gz", "dusus"): p -= 0.05
    b1 = fv.get("p1")
    if b1 and yon > 0 and min(b1) <= px <= max(b1) * 1.01: p += 0.1; g.append(f"fiyat FiboAyna alım bölgesinde ({min(b1):g}–{max(b1):g})")
    st = fv.get("stop")
    if st and yon > 0 and px < st: p -= 0.15; g.append(f"fiyat FiboAyna stopunun altında ({st:g})")
    for x in (fv.get("sin") or [])[:3]:
        if x.get("elendi") or (x.get("gun") or 0) > 2: continue
        sy = 1 if x.get("yon", "al") == "al" else -1
        if sy == yon: p += 0.2; g.append(f"FiboAyna sinyali bu yönde ({x.get('ad', '')}{', olasılık %' + str(round(x['olasilik'] * 100)) if x.get('olasilik') is not None else ''})")
        else: p -= 0.2; g.append(f"FiboAyna sinyali ters yönde ({x.get('ad', '')})")
        break
    p = max(0.0, min(1.0, p))
    return 0.9 + 0.2 * p, g, round(p, 2)


# ------------------------------------------------------------------ strateji fabrikası → masa (12.12.2026, kullanıcı kararı)
# Kripto vadeli tarafını yalnız bu ekip yönetir. Sıkı testi (rastgele giriş, haftalık kümeli t, çoklu deneme DSR, ileriye yürüyen dönem,
# o tarihteki evren) GÜNCEL olarak geçen her stratejinin taze sinyali masaya giriş yolu olur; ileri testtekiler gölgede (parasız) izlenir.
# Masa kendi risk kurallarını uygular: boyut (stopta ≈ RISK_USD), CRO vetosu, en çok MAKS pozisyon, aynı yönde AYNI_YON, günlük zarar, BTC acil.
# Çıkış KAYNAK modunda: stratejinin geçmiş testte ölçülen çıkışı aynen izlenir (stop / kısmi kâr / stop taşıma / çıkış sinyali) — avantaj
# o çıkışla ölçüldü; masanın 72 saat / izleyen stop kuralları bu pozisyonlara uygulanmaz (testte olmayan çıkış avantajı bozardı).
TAZE_SAAT = {"G": 30, "4S": 6, "1S": 2}   # sinyal en fazla bu kadar saat eski olabilir (zaman dilimine göre: saatlik kurulum 30 saat sonra bayattır)
STOP_MAKS = 0.30         # 20.12.2026: stop girişten %30'dan uzaksa strateji sinyali alınmaz (gölgede EDEN short stopu %295: mutlak sınır her seferinde stoptan önce kesti)
KOVALAMA = 0.35          # fiyat sinyal girişinden bu kadar R lehe kaçtıysa girilmez (geç giriş = daha kötü R)


def _karar_haritasi(al):
    """{(kaynak, strateji, tf, yön): karar} — degerlendirme/*.json'daki GÜNCEL test kararları (strateji fabrikası sürekli yeniler)."""
    K = {}
    for s_ in (al("degerlendirme/ict.json") or {}).get("sonuc", []):
        if s_.get("pz") == "kripto": K[("ict", s_.get("model"), s_.get("tf"), s_.get("yon"))] = s_.get("karar")
    for s_ in (al("degerlendirme/majors.json") or {}).get("sonuc", []):
        K[("major", s_.get("ad"), s_.get("tf"), s_.get("yon"))] = s_.get("karar")
    for s_ in (al("degerlendirme/ema_jma.json") or {}).get("sonuc", []):
        if s_.get("pz") == "kripto": K[("ejma", "ema_jma", s_.get("tf"), s_.get("yon"))] = s_.get("karar_sik") or s_.get("karar")
    for tf_ in ("G", "4S"):   # teknik fabrika (teknik_kutuphane × süzgeç × çıkış): strateji kimliğine göre
        T_ = al(f"degerlendirme/teknik_fabrika_{tf_}.json") or {}
        for s_ in (T_.get("gecen") or []) + (T_.get("ileri") or []):
            K[("teknik", f"{'U' if s_['yon'] > 0 else 'K'}|{s_['tetik']}|{'+'.join(s_['suzgec'])}|{s_['cikis']}", tf_)] = s_.get("karar")
    for s_ in (al("degerlendirme/klasik6.json") or {}).get("sonuc", []):
        if s_.get("pz") == "kripto": K[("klasik", s_.get("strateji"), s_.get("tf"), s_.get("yon"))] = s_.get("karar_sik") or s_.get("karar")
    return K


SISTEM_T_ESIGI = 3.0   # 19.12.2026 SİSTEM ÇAPI ÇOKLU TEST ENGELİ (Harvey, Liu & Zhu 2016: finans faktör araştırmasında yeni bulgu için t ≥ 3).
# Fabrikalar ayrı ayrı yüzlerce kurgu deniyor (ICT 264, teknik, klasik, EMA–JMA, büyük coinler...); her biri kendi t ≥ 2,5 eşiğiyle geçince
# bütün sistemde şansla geçen sayısı büyür. Masa (gerçek paraya giden yol) yalnız kümeli t ≥ 3 olanla girer; altındakiler GÖLGEDE izlenir.


def _t_degeri(s_):
    for k in ("t_kume", "t"):
        try:
            if s_.get(k) is not None: return float(s_[k])
        except Exception: pass
    return None


def karar_haritasi_sistem(al):
    """_karar_haritasi + sistem çapı engel: "geçti" ama kümeli t < SISTEM_T_ESIGI → "ileri test" (gölge). t bilinmiyorsa karar değişmez."""
    K = _karar_haritasi(al); T = {}
    for s_ in (al("degerlendirme/ict.json") or {}).get("sonuc", []):
        if s_.get("pz") == "kripto": T[("ict", s_.get("model"), s_.get("tf"), s_.get("yon"))] = _t_degeri(s_)
    for s_ in (al("degerlendirme/majors.json") or {}).get("sonuc", []): T[("major", s_.get("ad"), s_.get("tf"), s_.get("yon"))] = _t_degeri(s_)
    for s_ in (al("degerlendirme/ema_jma.json") or {}).get("sonuc", []):
        if s_.get("pz") == "kripto": T[("ejma", "ema_jma", s_.get("tf"), s_.get("yon"))] = _t_degeri(s_)
    for s_ in (al("degerlendirme/klasik6.json") or {}).get("sonuc", []):
        if s_.get("pz") == "kripto": T[("klasik", s_.get("strateji"), s_.get("tf"), s_.get("yon"))] = _t_degeri(s_)
    for k, v in list(K.items()):
        t = T.get(k)
        if v == "geçti" and t is not None and t < SISTEM_T_ESIGI: K[k] = "ileri test"
    return K


class _Kayitlar(dict):
    """kaynak_kayitlari çıktısı; .eksik = bu tur okunamayan kaynak dosyaları (ağ / şifre hatası)."""
    eksik = ()


def kaynak_kayitlari(al):
    """{sinyal id: kaynak kaydı} — strateji canlı kayıtlarının hepsi (açık + kapalı): masa pozisyonu kaynağın çıkışını buradan izler.
    Okunamayan dosya .eksik'e yazılır: o tur kaydı görünmeyen pozisyon "kaynak yok" sayılmaz (ağ kesintisi pozisyon kapattırmaz)."""
    out = _Kayitlar(); eksik = []
    yollar = [(f"ict/kayit_kripto_{tf}.json", "ict", tf) for tf in ("G", "4S", "1S")] + [
        ("ejma/kayit_major_G.json", "major", "G"), ("ejma/kayit_kripto_G.json", "ejma", "G"), ("ejma/kayit_kripto_4S.json", "ejma", "4S"),
        ("klasik/kayit_kripto.json", "klasik", "G"), ("teknik/kayit_kripto_G.json", "teknik", "G"), ("teknik/kayit_kripto_4S.json", "teknik", "4S")]
    for yol_, kay, tf in yollar:
        K = al(yol_)
        if K is None:
            eksik.append(yol_); K = {}
        for x in (K.get("acik") or []) + (K.get("kapali") or []):
            if x.get("id"): out[x["id"]] = {**x, "_kaynak": kay, "_tf": tf}
    # FiboAyna'nın kendi defteri (fibo_tarama.kayit_guncelle; şifreli, al() açar): FiboAyna fabrikasının seçtiği stratejilerin sinyalleri.
    # Kayıt değiştirilmez, yalnız okunur. Çıkış kuralı GÜNLÜK KAPANIŞ stopudur (kapanış stopun altı → ertesi açılış), hedef / bulut / 40 gün.
    try:
        K = al("fibo/kayit_kripto.json")
        if K is None: eksik.append("fibo"); K = {}
    except BaseException as ex_:   # şifre yok / açılamadı: ekip durmasın, yalnız FiboAyna kaynağı bu tur yok
        log("FiboAyna kaydı okunamadı:", type(ex_).__name__); K = {}; eksik.append("fibo")
    import hashlib
    for x in (K.get("acik") or []) + (K.get("kapali") or []):
        if not x.get("id"): continue
        # FiboAyna kayıt kimliği "kod|STRATEJİ ADI|tarih": masa defteri herkese açık → ad sızmasın diye özetlenir (kullanıcı kuralı)
        fid = "fibo-" + hashlib.sha256(str(x["id"]).encode()).hexdigest()[:16]
        hed = x.get("hedef") if x.get("cikis") in ("yapi", "r2") else None   # FiboAyna: yalnız bu iki çıkışta hedefe dokunma çıkışı var
        kod = str(x.get("kod", "")).replace("-", "/"); kod = kod if "/" in kod else kod + "/USDT"
        g = x.get("giris") if x.get("giris") is not None else x.get("sinyal_fiyat")
        t_ = str(x.get("tarih") or "")[:10]
        acilis = (pd.Timestamp(t_) + pd.Timedelta(days=1)).strftime("%Y-%m-%dT00:00+00:00") if t_ else None   # sinyal günü kapanışı → ertesi gün girilir
        out[fid] = {"id": fid, "kod": kod, "yon": -1 if x.get("yon") == "sat" else 1, "giris": g, "stop": x.get("stop"), "hedef": hed,
                        "acilis": acilis, "durum": "kapandı" if x.get("sonuc_tarih") else "açık", "sebep": x.get("neden"),
                        "elendi": x.get("elendi"), "R": x.get("R"), "_kaynak": "fibo", "_tf": "G", "_kapanis_stop": True}
    out.eksik = tuple(eksik)
    return out


def strateji_sinyalleri(al, simdi, KR=None):
    """{(baz, yön): [sinyal]} — taze (≤ TAZE_SAAT), açık, GÜNCEL kararı "geçti" (giriş) ya da "ileri test" (gölge) olan strateji sinyalleri."""
    KH = karar_haritasi_sistem(al); KR = KR if KR is not None else kaynak_kayitlari(al); out = {}
    for id_, x in KR.items():
        kay, tf = x["_kaynak"], x["_tf"]
        sinir = (simdi - dt.timedelta(hours=TAZE_SAAT.get(tf, 2))).isoformat(timespec="minutes")
        if x.get("durum") == "kapandı" or x.get("elendi") or str(x.get("acilis") or "") < sinir: continue
        yon = int(x.get("yon", 1)); ys = "uzun" if yon > 0 else "kisa"
        if kay == "ict": anahtar = ("ict", x.get("model"), tf, ys)
        elif kay == "major": anahtar = ("major", "EMAJMA", tf, ys)   # majors_canli: büyük coinlerde EMA 8-13-21 + JMA 55
        elif kay == "ejma": anahtar = ("ejma", "ema_jma", tf, ys)
        elif kay == "teknik":
            anahtar = ("teknik", x.get("sid"), tf)
        elif kay == "fibo": anahtar = None   # FiboAyna fabrikasının seçtiği strateji: seçim kapıları (rastgele kıyas, t ≥ 3, ileri yürüyen, PBO, DSR) geçilmiş
        else: anahtar = ("klasik", x.get("strateji"), tf, ys)
        karar = "geçti" if anahtar is None else KH.get(anahtar)
        if karar not in ("geçti", "ileri test"): continue
        try: g, st = float(x["giris"]), float(x.get("stop_guncel") or x["stop"])
        except Exception: continue
        if not (g > 0 and (g - st) * yon > 0): continue
        ad = {"ict": f"ICT {x.get('model')} {tf}", "major": f"Büyük coinler EMA–JMA {tf}", "ejma": f"EMA–JMA {tf}", "klasik": f"Klasik {x.get('strateji')} {tf}",
              "fibo": "FiboAyna", "teknik": f"Teknik fabrika {tf}: {x.get('ad', '')}"}[kay]   # FiboAyna strateji adı gösterilmez (kullanıcı kuralı)
        out.setdefault((str(x["kod"]).split("/")[0], yon), []).append({"id": id_, "kaynak": kay, "ad": ad + (" (ileri test)" if karar != "geçti" else ""),
                                                                     "gecti": karar == "geçti", "giris": g, "stop": st, "acilis": x.get("acilis"),
                                                                     "kapanis_stop": bool(x.get("_kapanis_stop")), "kalan": float(x.get("kalan", 1.0) or 1.0),
                                                                     "hedef": x.get("hedef")})
    return out


KO_ALINDI = "alındı"
SPRT_MU0, SPRT_MU1, SPRT_A, SPRT_PENCERE = 0.15, 0.0, 0.10, 60   # sıralı test: H0 "testteki gibi ≥ +0,15R" vs H1 "avantaj yok (0R)", α = β = %10


def sprt(R, mu0=SPRT_MU0, mu1=SPRT_MU1, a=SPRT_A):
    """Wald sıralı olasılık oranı testi (normal yaklaşım, σ veriden, en az 0,8R). → ("avantaj yok" | "testle uyumlu" | None, Λ, n).
    30 işlem beklemeden: kötü strateji ~10–20 sinyalde elenir, iyisi erken teyit edilir. Son SPRT_PENCERE sinyal (eski sonuçlar unutulur)."""
    R = [float(r) for r in R if r is not None][-SPRT_PENCERE:]
    if len(R) < 5: return None, 0.0, len(R)
    m = sum(R) / len(R); sd = max(0.8, (sum((r - m) ** 2 for r in R) / (len(R) - 1)) ** 0.5)
    lam = sum(((r - mu0) ** 2 - (r - mu1) ** 2) / (2 * sd * sd) for r in R)   # log(L1 / L0)
    ust, alt = math.log((1 - a) / a), math.log(a / (1 - a))
    return ("avantaj yok" if lam >= ust else "testle uyumlu" if lam <= alt else None), round(lam, 2), len(R)


def sprt_strateji(S):
    """Karşı-olgu defterinden (testi geçen HER sinyal; alınsın alınmasın, kaynağın kendi R'si) strateji başına sıralı test."""
    G = {}   # aynı gün kapanan sinyaller birlikte hareket eder (BTC hamlesi): gün başına ORTALAMA R tek gözlem sayılır (sahte hızlı karar olmasın)
    for e in (S.get("karsi_olgu") or {}).values():
        if e.get("neden") == "öğrenen katman eledi": continue   # öğrenen katmanın elediği (masanın hiç almayacağı) sinyaller stratejiyi yargılamaz
        if e.get("R") is not None:
            G.setdefault(str(e.get("ad") or "").replace(" (ileri test)", ""), {}).setdefault(str(e.get("kapanis") or e.get("son") or "")[:10], []).append(float(e["R"]))
    out = {}
    for ad, gunler in G.items():
        R = [sum(v) / len(v) for _, v in sorted(gunler.items())]
        k, lam, n = sprt(R)
        out[ad] = {"karar": k, "lam": lam, "n": n, "sinyal": sum(len(v) for v in gunler.values()),
                   "ort_R": round(sum(R[-SPRT_PENCERE:]) / len(R[-SPRT_PENCERE:]), 3)}
    return out


def karsi_olgu_guncelle(S, STR, KR, NED, simdi):
    """KARŞI-OLGU DEFTERİ: testi geçen her strateji sinyali (alınsın alınmasın) kaydedilir; alınmadıysa SON nedeni yazılır.
    Sonuç, kaynak stratejinin KENDİ kaydından okunur (sinyal alınsaydı ne olurdu = kaynağın gerçekleşen R'si). Böylece her süzgecin / vetonun
    para kazandırıp kaybettirdiği ölçülür. Alınanlarda masanın R'si ile kaynağın R'si karşılaştırılır (uygulama farkı)."""
    sz = simdi.isoformat(timespec="minutes"); L = S.setdefault("karsi_olgu", {}); ALN = set(S.get("kaynak_alinan") or [])
    for (b, yon), lst in STR.items():
        for sg in lst:
            if not sg["gecti"]: continue   # ileri testtekiler zaten gölgede izleniyor
            e = L.setdefault(sg["id"], {"kod": f"{b}/USDT", "yon": yon, "kaynak": sg["kaynak"], "ad": sg["ad"], "ilk": sz, "neden": None, "alindi": False})
            n = NED.get(sg["id"]) or (KO_ALINDI if sg["id"] in ALN else None)
            if n == KO_ALINDI: e["alindi"] = True; e["neden"] = KO_ALINDI
            elif not e["alindi"]:
                if n: e["neden"] = n                                                    # bu turdaki somut neden (son geçerli olan)
                elif not e.get("neden"): e["neden"] = "masa değerlendirmedi (evren dışı / veri eksik)"   # genel neden somut nedeni ezmez
            e["son"] = sz
    for sid, x in KR.items():   # öğrenen katmanın (ICT kural süzgeci / meta-etiketleme) elediği taze sinyaller
        if x.get("elendi") and x.get("durum") != "kapandı" and sid not in L:
            sinir = (simdi - dt.timedelta(hours=TAZE_SAAT.get(x.get("_tf"), 2))).isoformat(timespec="minutes")
            if str(x.get("acilis") or "") >= sinir:
                L[sid] = {"kod": str(x.get("kod")), "yon": int(x.get("yon", 1)), "kaynak": x.get("_kaynak"), "ilk": sz, "son": sz, "alindi": False,
                          "neden": "öğrenen katman eledi", "ad": "FiboAyna" if x.get("_kaynak") == "fibo" else str(x.get("ad") or x.get("model") or "")[:60]}
    eski = (simdi - dt.timedelta(days=45)).isoformat(timespec="minutes")
    for sid, e in L.items():
        if e.get("R") is not None or e.get("kayip"): continue
        x = KR.get(sid)
        if x is not None and x.get("durum") == "kapandı" and x.get("R") is not None:
            try: e["R"] = round(float(x["R"]), 3); e["kapanis"] = sz
            except Exception: pass
        elif x is None and not getattr(KR, "eksik", ()) and str(e.get("ilk", "")) < eski: e["kayip"] = True   # kaynak kaydı silinmiş: sonuç bilinmiyor
    if len(L) > 1500:
        for k in sorted(L, key=lambda k: str(L[k].get("ilk", "")))[: len(L) - 1500]: L.pop(k)
    S["karsi_olgu_ozet"] = karsi_olgu_ozet(S)


def karsi_olgu_ozet(S):
    """Neden başına: kapanmış sinyal sayısı, kaynağın ortalama R'si (alınsaydı), toplam R. Alınanlarda masa R − kaynak R (uygulama farkı)."""
    L = S.get("karsi_olgu") or {}; gr = {}
    for e in L.values():
        if e.get("R") is None: continue
        n = e.get("neden") or "?"
        if n.startswith("veto:"):   # veto metnindeki sayılar (tutar, oran) her olayda farklı: kural adına göre grupla
            import re as _re
            t_ = _re.sub(r"\([^)]*\)", "", n[5:]); t_ = _re.sub(r"[-−≤≥<>]?\s*\d[\d.,]*\s*\$?", "", t_)
            n = "veto: " + _re.sub(r"\s+", " ", t_.split(":")[0]).strip(" :;,")[:50]
        gr.setdefault(n, []).append(e["R"])
    out = {"neden": {k: {"n": len(v), "ort_R": round(float(np.mean(v)), 3), "toplam_R": round(float(np.sum(v)), 2)} for k, v in sorted(gr.items(), key=lambda kv: -len(kv[1]))},
           "bekleyen": sum(1 for e in L.values() if e.get("R") is None and not e.get("kayip")), "toplam": len(L)}
    mk = {p.get("kaynak_id"): p.get("R") for p in S.get("kapali", []) if p.get("kaynak_id") and p.get("R") is not None}
    fk = [(mk[k], e["R"]) for k, e in L.items() if k in mk and e.get("R") is not None]
    if fk: out["uygulama_farki"] = {"n": len(fk), "masa_R": round(float(np.mean([a for a, _ in fk])), 3), "kaynak_R": round(float(np.mean([b for _, b in fk])), 3),
                                    "fark_R": round(float(np.mean([a - b for a, b in fk])), 3)}
    al = gr.get(KO_ALINDI, []); alm = [r for k, v in gr.items() if k != KO_ALINDI for r in v]
    if al and alm: out["alinan_vs_alinmayan"] = {"alinan_R": round(float(np.mean(al)), 3), "alinmayan_R": round(float(np.mean(alm)), 3)}
    return out


SOK_SENARYO = (-0.20, -0.10, -0.05, 0.05, 0.10, 0.20)   # BTC'nin ani hareketi
SOK_BETA = 1.3   # altcoinler sert harekette BTC'den büyük oynar (korelasyon ≈ 1, beta > 1)


def sok_senaryosu(S):
    """Açık pozisyonlar varken BTC birden ±%5 / %10 / %20 oynasa (altcoinler × SOK_BETA, hepsi aynı yönde): stoplar boşlukla geçilir
    (dolum şok fiyatından, stop fiyatından değil), kayıp en çok pozisyonun marjini (tasfiye). → {senaryo: $ sonuç}, en kötü, özkaynağa oranı."""
    P = [p for p in S.get("acik", []) if p.get("giris")]
    out = {}
    for m in SOK_SENARYO:
        top = 0.0
        for p in P:
            px = float(p.get("son_px") or p["giris"]); b = str(p.get("kod", "")).split("/")[0]
            h = m if b == "BTC" else m * SOK_BETA
            notional = float(p.get("tutar") or 0) * float(p.get("kaldirac") or 1) * float(p.get("kalan", 1.0) or 1.0)
            pnl = notional * p["yon"] * h
            top += max(pnl, -float(p.get("tutar") or 0) * float(p.get("kalan", 1.0) or 1.0))   # en çok marjin gider
        out[f"BTC {m * 100:+.0f}%"] = round(top, 2)
    ozk = (S.get("ozet") or {}).get("ozkaynak") or S.get("baslangic") or 1000.0
    en = min(out.values()) if out else 0.0
    return {"senaryo": out, "en_kotu_usd": round(en, 2), "en_kotu_yuzde": round(en / ozk * 100, 2), "pozisyon": len(P), "beta": SOK_BETA}


def borsa_stopu(p):
    """Gerçek hesapta borsaya konacak stop fiyatı: normalde güncel stop; kapanış stoplu kaynakta felaket sınırının fiyatı."""
    st = p.get("stop_guncel") or p.get("stop")
    if not p.get("kapanis_stop"): return st
    zarar = max(MUTLAK_USD, 1.25 * (p.get("risk_usd") or RISK_USD)); bas = (p.get("tutar") or 0) * (p.get("kaldirac") or 1) * (p.get("kalan", 1.0) or 1.0)
    if not bas: return st
    return p["giris"] * (1 - p["yon"] * zarar / bas)


def _kaynak_x(kaynak, p):
    """Pozisyonun kaynak kaydı; kaynak listesi hiç okunmadıysa ya da kayıt yok ama bir kaynak dosyası okunamadıysa False (bu tur bilinmiyor)."""
    if kaynak is None or kaynak is False: return False
    x = kaynak.get(p.get("kaynak_id"))
    return False if x is None and getattr(kaynak, "eksik", ()) else x


def kaynak_esitle(p, x):
    """KAYNAK modundaki pozisyon: kaynağın son durumu → (karar, pay, neden) ya da None. p yerinde güncellenir (stop taşıma)."""
    if x is False: return None   # kaynak listesi bu tur okunmadı
    if not x:
        p["kaynak_yok"] = p.get("kaynak_yok", 0) + 1
        return ("CLOSE", 1.0, "strateji kaydı 1 saattir bulunamıyor: çıkış izlenemez, kapatıldı") if p["kaynak_yok"] >= 12 else None
    p.pop("kaynak_yok", None)
    y = p["yon"]
    if x.get("durum") == "kapandı":
        return "CLOSE", 1.0, f"strateji çıkışı ({p.get('kaynak_ad', '')}): {x.get('sebep') or 'kaynak kapattı'}"
    st_k = x.get("stop_guncel") or x.get("stop")
    try:
        st_k = float(st_k)
        if (st_k - p.get("stop_guncel", p["stop"])) * y > 0: p["stop_guncel"] = st_k; p["korundu"] = (st_k - p["giris"]) * y >= 0
    except Exception: pass
    kl_k = x.get("kalan")
    if kl_k is not None:
        kl_k = float(kl_k); kl_p = p.get("kalan", 1.0); hedef = kl_k / max(p.get("kaynak_kalan0", 1.0), 1e-9)   # giriş anındaki kaynak payına göre
        if hedef < kl_p - 1e-6: return "TAKE PROFIT", (kl_p - hedef) / kl_p, f"strateji kısmi kâr aldı ({p.get('kaynak_ad', '')}): kalan %{kl_k * 100:.0f}"
    return None


FF_LISTE = []   # Forex Factory yüksek etkili ABD verileri (serbest_veri.py)


def korelasyon(VERI, a, b, n=168):
    """İki coinin son n saatlik (1 saatlik getiri) korelasyonu; veri yoksa None. VERI: {baz: (mumlar, ...)} ya da {baz: DataFrame}."""
    try:
        def _c(x):
            x = VERI.get(str(x).split("/")[0])
            x = x[0]["1h"] if isinstance(x, tuple) else x
            return x["Close"].iloc[-n - 1:]
        ra, rb = _c(a).pct_change(), _c(b).pct_change()
        k = ra.corr(rb.reindex(ra.index))
        return None if k is None or not np.isfinite(k) else float(k)
    except Exception:
        return None


def kor_risk(tum, kod, yon, VERI, risk_c=None):
    """Korelasyonlu toplam risk ($): aday + aynı yöndeki açık / bekleyen pozisyonların risk × max(korelasyon, 0).
    Ters yöndekiler korunma sayılmaz (temkinli). Örn. aynı yönde 0,9 korelasyonlu 2 altcoin ≈ tek bir büyük BTC bahsi."""
    r = float(risk_c if risk_c is not None else RISK_USD); ayr = []
    for p in tum:
        if p.get("yon") != yon or p.get("kod") == kod: continue
        k = korelasyon(VERI, kod, p["kod"]) if VERI else None
        k = KOR_VARSAYILAN if k is None else max(0.0, k)
        r += float(p.get("risk_usd") or RISK_USD) * k; ayr.append((p["kod"], round(k, 2)))
    return round(r, 2), ayr


def _kapanmis_yol(p):
    """Artık hiç işlem açamayan (kapatılmış) giriş yolundan kalan işlem mi: geçersiz sayılıp kapatılan ya da eski ICT kuralı / öğrenen / puan 75+."""
    y = str(p.get("yol") or "")
    return bool(p.get("gecersiz")) or y.startswith("ICT kuralı") or y.startswith("öğrenen") or y == "puan 75+"


def haftalik_zarar(S, simdi):
    """Son 7 günde (kayan pencere) kapanan işlemlerin net kârı ($). 18.12.2026: kapatılmış giriş yollarından kalan işlemler SAYILMAZ —
    o yollar artık işlem açamıyor; zararları testi geçen strateji sinyallerini haftalık sınırla engelliyordu (karşı-olgu: 2 sinyal)."""
    sinir = (simdi - dt.timedelta(days=7)).isoformat(timespec="minutes")
    return round(sum(p.get("kar", 0) for p in S.get("kapali", []) if str(p.get("kapanis", "")) >= sinir and not _kapanmis_yol(p)), 2)


REJIM = {"boga": None}   # 19.12.2026 PORTFÖY RİSKİ (madde 5): calistir() doldurur — BTC'nin önceki TAMAMLANMIŞ gün kapanışı > SMA50 ise boğa


def btc_boga(d):
    """Günlük BTC mumları (son satır açık gün olabilir) → boğa mı (önceki tamamlanmış gün kapanışı > 50 günlük ortalama)? Veri yoksa None."""
    if d is None or len(d) < 52: return None
    c = d["Close"].astype(float)
    ix = pd.DatetimeIndex(d.index); bugun = pd.Timestamp.now(tz="UTC").normalize()
    ix = ix.tz_convert("UTC") if ix.tz is not None else ix.tz_localize("UTC")
    c = c[ix.normalize() < bugun]   # açık (bugünkü) mum hariç
    if len(c) < 50: return None
    return bool(c.iloc[-1] > c.iloc[-50:].mean())


def cro(S, kod, yon, stop_yuzde, L, simdi, takvim, kalkan, veri_tamam, VERI=None):
    """Baş Risk Sorumlusu: veto nedenleri (boşsa onay)."""
    v = []
    # 19.12.2026 KALDIRILDI: "BTC yükselişte short yok" — bütün evrenle (hayatta kalma yanlılığı düzeltilmiş) kriz laboratuvarında düşüşü iki yarıda
    # azalttı (−97→−71 $, −63→−37 $) ama ikinci yarıda kârın %41'ini sildi (456→270 $; ölçüt kâr ≥ %90) → "uygulama". Eski olumlu sonuç dar (bugünkü
    # likit 65 coin) veriydi. Yarım boy varyantı da kaldı (ikinci yarı %85).
    # 19.12.2026 uzun tarafı — bütün evrenle YENİDEN DOĞRULANDI (masa_uzun_rejim, EMA–JMA kripto uzun portföyü): BTC düşüş rejimindeyken uzun almamak
    # Sharpe 0,42 → 1,03, en büyük düşüş −%95 → −%66; iki yarıda da (ilk 0,98→1,59 / −%81→−%59; ikinci −0,35→+0,29 / −%89→−%66). Kalıyor.
    if yon > 0 and REJIM.get("boga") is False: v.append("BTC düşüş rejiminde (önceki gün kapanışı 50 günlük ortalamanın altında): uzun yok")
    try:
        import serbest_veri as SVM
        ff = SVM.ff_veto(FF_LISTE, simdi)
        if ff: v.append(ff)
    except Exception: pass
    if not veri_tamam: v.append("veri eksik: körlemesine işlem yok")
    try:
        dy = __import__("strateji_yoneticisi").durum(HESAP)
        if dy in ("kapalı", "askıda"): v.append(f"strateji yöneticisi: hesap {dy}")
    except Exception: pass
    if kalkan.get("yon"): v.append("BTC acil protokolü (kalkan tetikli): yeni işlem yok")
    tum = S["acik"] + (S.get("bekleyen") or [])   # bekleyen limit girişler de sayılır (dolunca açık pozisyon olur)
    if any(p["kod"] == kod for p in tum): v.append("aynı coinde açık pozisyon / bekleyen emir")
    # 12.12.2026: geçmiş test her coine 4 saatte bir bakar; canlı masa saatlik → stop olan coine 1 saat sonra aynı yönde yeniden girebiliyordu.
    # Testteki koşulla aynı: aynı coin + yönde son kapanıştan 4 saat geçmeden yeni işlem yok.
    for x in reversed(S["kapali"][-60:]):
        if x.get("kod") == kod and x.get("yon") == yon:
            try:
                if (simdi - pd.Timestamp(x["kapanis"]).to_pydatetime()).total_seconds() < 4 * 3600: v.append("aynı coin ve yönde son 4 saatte işlem kapandı (testteki aralık)")
            except Exception: pass
            break
    if len(tum) >= MAKS: v.append(f"en çok {MAKS} pozisyon")
    if sum(1 for p in tum if p["yon"] == yon) >= AYNI_YON: v.append(f"aynı yönde en çok {AYNI_YON} (altcoinler BTC ile birlikte hareket eder: tek BTC hamlesi hepsini vurur)")
    bugun = simdi.date().isoformat()
    gz = sum(p.get("kar", 0) for p in S["kapali"] if str(p.get("kapanis", ""))[:10] == bugun and not _kapanmis_yol(p))   # 18.12: kapatılmış yollar sayılmaz
    if gz <= -GUNLUK_ZARAR_USD: v.append(f"günlük zarar sınırı ({gz:.1f} $)")
    hz = haftalik_zarar(S, simdi)
    if hz <= -HAFTALIK_ZARAR_USD: v.append(f"haftalık zarar sınırı (son 7 gün {hz:.1f} $ ≤ −{HAFTALIK_ZARAR_USD:g} $)")
    kr, kra = kor_risk(tum, kod, yon, VERI)
    if kr > KOR_RISK_MAKS * RISK_USD: v.append(f"korelasyonlu toplam risk {kr:.1f} $ > {KOR_RISK_MAKS * RISK_USD:.1f} $ (" + ", ".join(f"{k_.split('/')[0]} ρ {r_:.2f}" for k_, r_ in kra) + ")")
    son = [p for p in S["kapali"] if not _kapanmis_yol(p)][-ARD_KAYIP:]   # 18.12: art arda kayıp molası kapatılmış yolların zararıyla tetiklenmez
    if len(son) == ARD_KAYIP and all(p.get("kar", 0) < 0 for p in son):
        t = pd.Timestamp(son[-1]["kapanis"]).to_pydatetime()
        if (simdi - t).total_seconds() < MOLA_SAAT * 3600: v.append(f"art arda {ARD_KAYIP} kayıp: {MOLA_SAAT} saat mola")
    if L is None: v.append("güvenli kaldıraç yok (tasfiye stoptan önce)")
    for e in takvim:
        try:
            t = pd.Timestamp(e["zaman"]).tz_convert("UTC").to_pydatetime()
            if 0 <= (t - simdi).total_seconds() <= 2 * 3600 and any(x in e.get("baslik", "") for x in ("Fed", "FOMC", "CPI", "Nonfarm", "Interest Rate")):
                v.append(f"2 saat içinde yüksek etkili veri: {e['baslik'][:40]}"); break
        except Exception: pass
    return v


_TERS_MUM = {"Yutan boğa": "Yutan ayı", "Çekiç": "Asılı adam", "Ters çekiç": "Kayan yıldız", "Delen mum": "Kara bulut",
             "Sabah yıldızı": "Akşam yıldızı", "Üç beyaz asker": "Üç kara karga", "Boğa haramisi": "Ayı haramisi"}
_TERS_METIN = [("yapı yukarı", "yapı aşağı"), ("dip alındı", "tepe alındı"), ("boğa FVG", "ayı FVG"), ("eşit dipler", "eşit tepeler"),
               ("dipten reddediş", "tepeden reddediş"), ("alıcı lehine", "satıcı lehine"), ("birikim uyumsuzluğu", "dağıtım uyumsuzluğu"), ("yukarı", "aşağı"), ("yükseliyor", "düşüyor"), ("aşırı satımdan", "aşırı alımdan"),
               ("fiyat > EMA50 > EMA200", "fiyat < EMA50 < EMA200"), ("VWAP üstünde", "VWAP altında"), ("VIDYA 14 üstünde", "VIDYA 14 altında")]


_TERS_UZMAN = ("smc_ict", "pa", "momentum", "trend", "hacim")


def _aynali_metin(k, x):
    """Bu gerekçe aynalı mumlardan mı üretildi? (FiboAyna bölgesi / ICT sinyali / hacimde dış veri metinleri zaten gerçek yönlüdür)"""
    if x.startswith(("FiboAyna bölgesi", "testi geçen ICT", "ileri testteki ICT")): return False
    if k == "hacim": return x.startswith(("CVD", "fiyat–CVD"))
    if x.startswith(("günlük mum", "günlük yapı", "günlük pozitif", "günlük negatif")): return False
    return True


def _ters_gerekce(s):
    """SHORT değerlendirmesi aynalı mumlarda yapılır; aynalı uzaydaki gerekçe metnini gerçek fiyat yönüne çevirir
    (yalnız gösterim — puan değişmez). Örn. aynalı 'yapı yukarı' = gerçekte yapı aşağı."""
    import re
    m = re.match(r"4s işlem aralığında indirim bölgesi \(%(\d+)\)", s)
    if m: return f"4s işlem aralığında pahalı (premium) bölge (%{100 - int(m.group(1))})"
    for a, b in _TERS_MUM.items():
        if s.endswith(" " + a): return s[: -len(a)] + b
    for a, b in _TERS_METIN:
        s = s.replace(a, b)
    return s


def degerlendir(kod, V, ek, yon, simdi):
    """Tek coin, tek yön → (puan, uzman sonuçları, stop, gerekçeler). SHORT için mumlar aynalanır."""
    d4, d1, d15 = (V[k] if yon > 0 else _ayna(V[k]) for k in ("4h", "1h", "15m"))
    btc1 = V["btc1"] if yon > 0 else _ayna(V["btc1"])
    fibo = ek.get("fibo") or {}
    if yon < 0 and fibo: fibo = {"wt1": -fibo.get("wt1", 0), "wt2": -fibo.get("wt2", 0), "srK": 100 - fibo.get("srK", 50), "srD": 100 - fibo.get("srD", 50),
                                  "v14": (1 / fibo["v14"]) if fibo.get("v14") else None}
    def uzmanlar(e, fb):   # mum dışı girdiler e'den (canlı: hepsi; öğrenen girdisi: geçmiş testteki gibi yalnız mumlar)
        U = {}
        U["smc_ict"] = u_smc_ict(d1, d15, d4, yon, simdi, (e.get("bolge") or {}).get(yon), (e.get("ict") or {}).get(yon))
        U["pa"] = u_pa(d1, d15, yon, e.get("oz"))
        U["formasyon"] = u_formasyon(e.get("oz"), yon, d1)
        U["momentum"] = u_momentum(d1, fb, e.get("oz"), yon)
        U["trend"] = u_trend(d4, d1, d15, fb, e.get("oz"), yon)
        U["hacim"] = u_hacim(d1, yon, e.get("lik"), e.get("fon"), {**(e.get("oz") or {}), "_oi": e.get("oi"), "_akilli": e.get("akilli"), "_stable": e.get("stable"), "_cz": e.get("cz")} if yon > 0 else {"Balina": (e.get("oz") or {}).get("Balina"), "_oi": e.get("oi"), "_akilli": e.get("akilli"), "_stable": e.get("stable"), "_cz": e.get("cz")})
        U["btc"] = u_btc(btc1, d1, yon, e.get("kalkan", {}))
        return U
    U = uzmanlar(ek, fibo)
    # stop: 15 dakikalık son swing dibi − ¼ ATR(1s) (aynalı uzayda) → gerçek fiyata çevrilir
    l15 = d15["Low"].to_numpy(); a1 = atr(d1)[-1]; px = d1["Close"].iloc[-1]
    _, D = swinglar(d15["High"].to_numpy(), l15)
    taban = min([x[1] for x in D[-3:]] + [l15[-12:].min()]) - 0.25 * a1
    # aynalı uzayda taban = 1 / (gerçek tepe + pay): gerçek stop mesafesi px/taban − 1 = (px − taban)/taban (eskiden /px → SHORT stopu
    # yapının biraz içine düşüyordu; fark stop%² kadar). LONG'da gerçek fiyat: (px − taban)/px.
    stop_yuzde = ((px - taban) / (px if yon > 0 else taban)) if px > taban > 0 else 0.01
    # geçmiş test (11.12.2026): 15 dakikalık yapı stopu çoğu zaman %1'in altında → maliyet + kayma (%0,3) R'nin %30–75'ini yiyordu.
    # Stop en az 1,2 × ATR(1s) ve en az %1,5: maliyet R'nin en çok %20'si.
    stop_yuzde = float(np.clip(max(stop_yuzde, 1.2 * a1 / px, MIN_STOP), MIN_STOP, 0.15))
    U["risk"] = u_risk(stop_yuzde, ek.get("fon"), ek.get("oz"), yon, V["1h"]["Close"].iloc[-1])
    puan = sum(AGIRLIK[k] * U[k][0] for k in AGIRLIK)
    # 12.12.2026: öğrenen katman (kv_masa_test) uzmanları YALNIZ MUMLARLA görerek öğrendi (günlük tarama, FiboAyna, likidasyon, fonlama,
    # ICT sinyali, bölge geçmiş testte boş). Canlıda bu ek veriler uzman puanını yükseltir → olasılık şişer. Öğrenen katmana geçmiş testteki
    # koşulla aynı (yalnız mum) uzman puanları verilir; ek veriler masanın puanında ve gerekçede kalır. RSI / ADX / ATR de gerçek fiyattan.
    if ek.get("ogrenen"):
        Ut = uzmanlar({"kalkan": ek.get("kalkan", {})}, {}); Ut["risk"] = u_risk(stop_yuzde, None, None, yon, V["1h"]["Close"].iloc[-1])
    else: Ut = U
    P = ogrenen_olasilik(ek.get("ogrenen"), {k: v[0] for k, v in Ut.items()}, yon, V["1h"], stop_yuzde)
    kq, gq = u_quant(kod, yon, ek.get("alfa"), P); puan *= kq
    kf, gf, pf = u_fiboayna(ek.get("fiboayna"), float(V["1h"]["Close"].iloc[-1]), yon)
    puan *= kf; gq = gq + ([f"FiboAyna uzmanı ×{kf:.2f}"] if pf is not None else []) + gf
    # aday uzmanlar: kayıt modu (puanı değiştirmez)
    A = {"goreli": u_goreli(d1, btc1, yon), "sikisma": u_sikisma(d1), "prim": u_prim(ek.get("prim"), yon), "defter": u_defter(ek.get("defter"), yon),
         "risk_yer": u_risk_yer(d4, px, stop_yuzde), "pa_geri": u_pa_geri(d1), "hacim_yon": u_hacim_yon(d1, d15), "turev": u_turev(ek.get("turev"), d1, yon), "baglam": u_baglam(d4),
         "fibo_tam": u_fibo_tam(ek.get("fibo_tam", ek.get("fiboayna")), float(V["1h"]["Close"].iloc[-1]), yon, ek.get("fibo_ws", ek.get("fibo_gercek"))),
         "temel": u_temel(ek.get("temel"), yon)}
    gq = gq + [f"[aday] {x}" for v in A.values() for x in v[1]]
    if yon < 0:   # aynalı mumlarla hesaplanan uzmanların gerekçe metni gerçek yöne çevrilir
        for k in _TERS_UZMAN:
            U[k] = (U[k][0], [_ters_gerekce(x) if _aynali_metin(k, x) else x for x in U[k][1]])
    return round(puan, 1), {k: round(AGIRLIK[k] * v[0], 1) for k, v in U.items()}, stop_yuzde, {k: v[1] for k, v in U.items()} | {"quant": gq, "_p": P, "_aday": {k: (None if v[0] is None else round(float(v[0]), 3)) for k, v in A.items()},
                                                                                                    "_ut": {k: round(float(v[0]), 3) for k, v in Ut.items()}}


# ------------------------------------------------------------------ pozisyon yönetim motoru
def _kar(p, f, oran=None):
    """Kalan payın kâr/zararı (komisyon dahil), + realize edilenler."""
    kl = p.get("kalan", 1.0) if oran is None else oran
    g = (f / p["giris"] - 1) * p["yon"]
    return p["tutar"] * p["kaldirac"] * kl * (g - 2 * KOM)


def uclar(kod, bas_iso):
    """Son kontrolden bu yana (en çok 100 dk) OKX vadeli İŞARET fiyatının 1 dakikalık mumlarından en yüksek / en düşük → (yüksek, düşük) ya da None.
    5 dakikalık anlık fiyat kontrolü arada stopa değip dönen iğneyi görmüyordu (geçmiş test 15 dk mumun tepe / dibini, Binance stop emri her işlemi görür)."""
    try:
        b = int(pd.Timestamp(bas_iso).timestamp() * 1000)
        d = requests.get("https://www.okx.com/api/v5/market/mark-price-candles", params={"instId": f"{str(kod).split('/')[0]}-USDT-SWAP", "bar": "1m", "limit": 100},
                         timeout=10).json().get("data") or []
        # [ts, o, h, l, c, ...]: yalnız son kontrolden SONRA başlayan mumlar (önceki dakika, o kontrolde taşınan stopu geriye dönük tetiklemesin)
        x = [(float(r[2]), float(r[3])) for r in d if int(r[0]) >= b]
        return (max(a for a, _ in x), min(z for _, z in x)) if x else None
    except Exception:
        return None


def yonet(p, f, simdi_iso, mum=None, kalkan=None, uc=None):
    """Tek pozisyon için karar: HOLD / PROTECT / REDUCE / TAKE PROFIT / CLOSE → (karar, pay, neden). p yerinde güncellenir (stop, izleyen)."""
    y = p["yon"]; acik = _kar(p, f) ; top = acik + p.get("realize", 0.0)
    st = p.get("stop_guncel", p["stop"])
    if p.get("gecersiz"): return "CLOSE", 1.0, p["gecersiz"]
    if p.get("kapanis_stop"):   # FiboAyna: stop GÜNLÜK KAPANIŞLA (testteki gibi) → kaynak kapatır; mum içinde yalnız felaket sınırı
        if kalkan and kalkan.get("yon") == -y and str(p["kod"]).split("/")[0] != "BTC": return "CLOSE", 1.0, "PROTECT: BTC acil protokolü"
        hd = p.get("hedef")
        if hd:
            fb = f if not uc else (max(f, uc[0]) if y > 0 else min(f, uc[1]))
            if (fb - hd) * y >= 0:
                p["_cikis_px"] = hd if (f - hd) * y < 0 else f; return "CLOSE", 1.0, f"strateji hedefi ({hd:g})"
        if acik <= -max(MUTLAK_USD, 1.25 * (p.get("risk_usd") or RISK_USD)): return "CLOSE", 1.0, f"felaket sınırı ({acik:.1f} $; kapanış stopu beklenmedi)"
        return kaynak_esitle(p, p.pop("_kaynak_x", False)) or ("HOLD", 0.0, "")
    if (f - st) * y <= 0: return "CLOSE", 1.0, ("başabaş / izleyen stop" if p.get("korundu") else "stop") + f" ({st:g})"
    if uc:   # arada stopa değip dönen iğne: stop fiyatından kapanır (geçmiş test ve Binance stop emri gibi)
        ters = uc[1] if y > 0 else uc[0]
        if (ters - st) * y <= 0:
            p["_cikis_px"] = st; return "CLOSE", 1.0, ("başabaş / izleyen stop" if p.get("korundu") else "stop") + f" ({st:g}, arada iğneyle değdi)"
    if kalkan and kalkan.get("yon") == -y and str(p["kod"]).split("/")[0] != "BTC": return "CLOSE", 1.0, "PROTECT: BTC acil protokolü"
    ru = p.get("risk_usd") or 8.0                       # risk_usd'siz (eski) kayıt: merdivenin tasarlandığı 8 $
    rs = ru / 8.0                                       # merdiven 8 $ risk için tasarlandı: pozisyonun kendi riskine göre ölçeklenir
    mutlak = max(MUTLAK_USD, 1.25 * ru)
    if acik <= -mutlak: return "CLOSE", 1.0, f"mutlak zarar sınırı ({acik:.1f} $)"
    ck = p.get("cikis_modu", "MOTOR"); rk = abs(p["giris"] - p["stop"]) or 1e-12; Rf = (f - p["giris"]) * y / rk
    if ck == "KAYNAK":   # strateji pozisyonu: stop (yukarıda) + stratejinin kendi çıkışı; masanın süre / izleyen kuralı yok
        hd = p.get("hedef")
        if hd:   # testte hedefe mum içinde dokunulunca çıkılır; kaynak kaydı mum kapanınca yazılır → masa 5 dk'da bir canlı izler
            fb = f if not uc else (max(f, uc[0]) if y > 0 else min(f, uc[1]))
            if (fb - hd) * y >= 0: p["_cikis_px"] = hd if (f - hd) * y < 0 else f; return "CLOSE", 1.0, f"strateji hedefi ({hd:g})"
        x_ = p.pop("_kaynak_x", False)
        if isinstance(x_, dict) and x_.get("hedef"): p["hedef"] = x_["hedef"]   # kaynak girişi gerçek açılışla doldurunca hedef de güncellenir
        return kaynak_esitle(p, x_) or ("HOLD", 0.0, "")
    if ck != "ZAMAN48":   # 12.12.2026: geçmiş test her çıkış modunda işlemi en geç 72 saatte kapatır (kv_masa_test.TUT); canlıda sınır yoktu
        try:
            # kullanıcı kararı: süre dolunca masa yeniden değerlendirir; şimdi olsa yine girerdiyse (giriş yolu geçiyor) süre uzatılır (uzatma_son)
            son_ = max(pd.Timestamp(p["acilis"]) + pd.Timedelta(hours=TUT_SAAT), pd.Timestamp(p["uzatma_son"]) if p.get("uzatma_son") else pd.Timestamp(p["acilis"]))
            if pd.Timestamp(simdi_iso) >= son_:
                return "CLOSE", 1.0, (f"{TUT_SAAT} saat doldu, masa devam kararı vermedi" if not p.get("uzatma_son") else "uzatma süresi doldu, masa devam kararını yenilemedi")
        except Exception: pass
    if ck == "ZAMAN48":
        try:
            if (pd.Timestamp(simdi_iso) - pd.Timestamp(p["acilis"])).total_seconds() >= 48 * 3600: return "CLOSE", 1.0, "48 saat doldu (zaman sınırı)"
        except Exception: pass
    if ck == "SABIT":   # geçmiş testte seçilen: 2R'de yarısı + başabaş, 4R'de kalanı
        if not p.get("tp1") and Rf >= 2: p["tp1"] = True; p["korundu"] = True; p["stop_guncel"] = p["giris"] * (1 + y * 2 * KOM); return "TAKE PROFIT", 0.5, "2R: yarısı alındı, stop başabaşa"
        if p.get("tp1") and Rf >= 4: return "CLOSE", 1.0, "4R hedef"
        return "HOLD", 0.0, ""
    if ck == "AVIZE":   # 1R'den sonra en iyi fiyattan 3 × ATR(1s) izleyen stop
        # 12.12.2026: 1R'ye ulaşan işlem artık zararla kapanamaz — stop önce başabaşa (komisyon dahil) çekilir.
        # (BTC short +1,13R gördü, sonra −1R stop oldu.)
        # 12.12.2026: kontroller arasındaki en iyi fiyat da sayılır (geçmiş testte 15 dk mumun tepesi): arada 1R'ye değip dönen işlem de korunur.
        # Sıra testteki gibi temkinli: önce stop (yukarıda, ters uç), sonra başabaş / izleyen.
        fb = f if not uc else (max(f, uc[0]) if y > 0 else min(f, uc[1]))
        Rb = (fb - p["giris"]) * y / rk
        if Rb >= 1 and not p.get("korundu"):
            be = p["giris"] * (1 + y * 2 * KOM)
            if (be - st) * y > 0: p["stop_guncel"] = st = be
            p["korundu"] = True
        if Rb >= 1 or p.get("tepe") is not None:
            p["tepe"] = fb if p.get("tepe") is None or (fb - p["tepe"]) * y > 0 else p["tepe"]
            yeni = p["tepe"] - y * 3 * (p.get("atr_px") or rk)
            if (yeni - st) * y > 0: p["stop_guncel"] = st = yeni; p["korundu"] = True
        if (f - st) * y <= 0: return "CLOSE", 1.0, f"izleyen stop ({st:g}; arada görülen en iyi fiyattan sonra geri döndü)"   # testte: sonraki mumun açılışı
        return "HOLD", 0.0, ""
    m = mum or p.get("mum") or {}
    if acik <= -5 * rs and m.get("yapi_bozuldu"): return "CLOSE", 1.0, f"−{5 * rs:g} $ ve 1s yapı bozuldu ({acik:.1f} $)"
    if acik <= -7 * rs and m.get("momentum_ters") and not p.get("kucultuldu"):
        p["kucultuldu"] = True; return "REDUCE", 0.5, f"−{7 * rs:g} $ ve momentum ters: yarısı kapatıldı ({acik:.1f} $)"
    # kâr merdiveni (toplam = açık + realize)
    if top >= 5 * rs and not p.get("korundu"):
        p["korundu"] = True; p["stop_guncel"] = p["giris"] * (1 + y * 2 * KOM); return "PROTECT", 0.0, f"+{5 * rs:g} $: stop başabaşa ({top:.1f} $)"
    if top >= 8 * rs and not p.get("tp1"):
        p["tp1"] = True; return "TAKE PROFIT", 0.3, f"+{8 * rs:g} $: %30 kâr alındı ({top:.1f} $)"
    if top >= 10 * rs and not p.get("tp2"):
        p["tp2"] = True; p["izle"] = True; return "TAKE PROFIT", 0.3, f"+{10 * rs:g} $: %30 daha alındı, izleyen stop açık ({top:.1f} $)"
    if top >= 20 * rs and not p.get("tp3"):
        p["tp3"] = True; return "TAKE PROFIT", 0.5, f"+{20 * rs:g} $: kalanın yarısı realize ({top:.1f} $)"
    if p.get("izle") and m.get("izleyen"):
        yeni = m["izleyen"]
        if (yeni - st) * y > 0 and (f - yeni) * y > 0: p["stop_guncel"] = yeni
    return "HOLD", 0.0, ""


def mum_durumu(p, d1):
    """Saatlik mumlarla pozisyon bağlamı: yapı bozuldu mu, momentum ters mi, izleyen stop (ATR / yapı / EMA21 → fiyata en yakını)."""
    import ict_kural as IK
    d = d1 if p["yon"] > 0 else _ayna(d1)
    o, h, l, c = IK.diziler(d); st = IK.yapi(h, l, c); K, D = stoch_rsi(c); mh = macd_hist(c)
    a = atr(d)[-1]; e21 = ema(c, 21)[-1]; _, SW = swinglar(h, l)
    aday = [c[-1] - 2 * a, e21 - 0.25 * a] + ([SW[-1][1] - 0.1 * a] if SW else [])
    iz = max(x for x in aday if x < c[-1]) if any(x < c[-1] for x in aday) else None
    if iz is not None and p["yon"] < 0: iz = 1 / iz
    return {"yapi_bozuldu": bool(st[-1] == -1), "momentum_ters": bool(K[-1] < D[-1] and mh[-1] < mh[-2]), "izleyen": iz}


def yonet_hesap(S, fiyat, simdi_iso, kalkan=None, mumlar_=None, fon=False, uc=None, kaynak=None):
    """Hesabın bütün açık pozisyonları: kısmi kapanışlar realize edilir, kapananlar deftere yazılır. Değişiklik olduysa True.
    Bekleyen limit girişler (geri çekilme girişi) önce: fiyat limite değdiyse açılır, stop önce gelirse ya da 4 saat dolarsa iptal."""
    degisti = False; kalan = []; bek = []
    for b_ in S.get("bekleyen") or []:
        f = fiyat(b_["kod"])
        if not f: bek.append(b_); continue
        y = b_["yon"]
        # 12.12.2026: arada limite değip dönen iğne de doldurur (geçmiş test 15 dk mumun dibi / tepesiyle doldurur, Binance limit emri de dolardı)
        bas_ = b_.get("son_kontrol") or (pd.Timestamp(b_["son"]) - pd.Timedelta(hours=4)).isoformat()
        u_ = uc(b_["kod"], bas_) if uc else None; b_["son_kontrol"] = simdi_iso
        simdi_dokundu = (f - b_["giris"]) * y <= 0
        dokundu = simdi_dokundu or bool(u_ and ((u_[1] if y > 0 else u_[0]) - b_["giris"]) * y <= 0)
        if not dokundu and ((f - b_["stop"]) * y <= 0 or simdi_iso >= b_["son"]): degisti = True; continue          # stop önce geldi / süre doldu: iptal
        if kalkan and kalkan.get("yon") == -y and str(b_["kod"]).split("/")[0] != "BTC": degisti = True; continue   # BTC acil protokolü: ters yöndeki emir iptal
        if (dokundu and S["nakit"] >= b_["tutar"] and not any(p["kod"] == b_["kod"] for p in S["acik"])
                and len(S["acik"]) < MAKS and sum(1 for p in S["acik"] if p["yon"] == y) < AYNI_YON):
            p = {k_: v for k_, v in b_.items() if k_ != "son"}; p["acilis"] = simdi_iso
            p["giris"] = (min(f, b_["giris"]) if y > 0 else max(f, b_["giris"])) if simdi_dokundu else b_["giris"]
            p["son_kontrol"] = bas_   # dolduğu pencerede stopa da değdiyse açık pozisyon döngüsü aynı pencereyle kapatır (testteki gibi)
            # limitten daha iyi dolduysa stop mesafesi (dolayısıyla risk) değişir: R ve kâr merdiveni gerçek girişle
            p["risk_yuzde"] = round(abs(p["giris"] - p["stop"]) / p["giris"], 5); p["risk_usd"] = round(p["tutar"] * p["kaldirac"] * (p["risk_yuzde"] + 2 * KOM), 2)
            S["nakit"] -= p["tutar"]; S["acik"].append(p); degisti = True; continue
        if simdi_iso >= b_["son"]: degisti = True; continue   # dokundu ama sınır / nakit yüzünden dolmadı ve süre bitti
        bek.append(b_)
    S["bekleyen"] = bek
    for p in S["acik"]:
        f = fiyat(p["kod"])
        if not f: kalan.append(p); continue
        if mumlar_ and p["kod"] in mumlar_: p["mum"] = mumlar_[p["kod"]]
        if fon:   # 12.12.2026: sanal masada fonlama hiç işlenmiyordu (kâr / R fonlamasız). Binance uzlaşmaları; kısmi kapanışta kalan pay kadar
            try:
                import vadeli_sim as VS
                kl0 = p.get("kalan", 1.0); e_ = VS.isle(p, f)
                if kl0 < 1 and e_: p["fonlama"] = round(p.get("fonlama", 0.0) - e_ * (1 - kl0), 4)
            except Exception as ex: log("masa fonlama", p.get("kod"), str(ex)[:60])
        u_ = uc(p["kod"], p.get("son_kontrol") or p["acilis"]) if uc else None
        p["son_kontrol"] = simdi_iso
        if p.get("cikis_modu") == "KAYNAK": p["_kaynak_x"] = _kaynak_x(kaynak, p)
        karar, pay, neden = yonet(p, f, simdi_iso, kalkan=kalkan, uc=u_)
        if karar == "CLOSE" and p.get("_cikis_px") is not None: f = p.pop("_cikis_px")
        p["son_px"] = f   # şok senaryosu (kriz laboratuvarı) için son fiyat
        if karar == "HOLD": p["kar_simdi"] = round(_kar(p, f) + p.get("realize", 0.0) - p.get("fonlama", 0.0), 2); kalan.append(p); continue
        degisti = True
        p.setdefault("olaylar", []).append({"t": simdi_iso, "karar": karar, "neden": neden, "fiyat": f})
        if karar in ("REDUCE", "TAKE PROFIT"):
            kl = p.get("kalan", 1.0); parca = kl * pay; k = _kar(p, f, parca)
            p["realize"] = round(p.get("realize", 0.0) + k, 4); p["kalan"] = round(kl - parca, 4); S["nakit"] += p["tutar"] * parca + k
            p["kar_simdi"] = round(_kar(p, f) + p["realize"] - p.get("fonlama", 0.0), 2); kalan.append(p); continue
        if karar == "PROTECT": p["kar_simdi"] = round(_kar(p, f) + p.get("realize", 0.0) - p.get("fonlama", 0.0), 2); kalan.append(p); continue
        k = _kar(p, f) - p.get("fonlama", 0.0); kl = p.get("kalan", 1.0)
        S["nakit"] += p["tutar"] * kl + k
        kar = round(p.get("realize", 0.0) + k, 2); risk_usd = p.get("risk_usd") or RISK_USD
        S["kapali"].append({**{a: b for a, b in p.items() if a not in ("mum", "kar_simdi")}, "cikis": f, "kar": kar, "R": round(kar / risk_usd, 2),
                            "getiri": round(kar / p["tutar"], 4), "sebep": neden, "kapanis": simdi_iso})
    S["acik"] = kalan
    # gölge pozisyonlar (izlemedeki "puan 75+" yolu): parasız, aynı yönetim (stop / başabaş / izleyen / 72 saat); sonuç R olarak kaydedilir
    G_ = S.get("golge")
    if G_ and G_.get("acik"):
        gk = []
        for p in G_["acik"]:
            f = fiyat(p["kod"])
            if not f: gk.append(p); continue
            u_ = uc(p["kod"], p.get("son_kontrol") or p["acilis"]) if uc else None; p["son_kontrol"] = simdi_iso
            if p.get("cikis_modu") == "KAYNAK": p["_kaynak_x"] = _kaynak_x(kaynak, p)
            karar, pay, neden = yonet(p, f, simdi_iso, kalkan=kalkan, uc=u_)
            if karar in ("REDUCE", "TAKE PROFIT") and p.get("cikis_modu") == "KAYNAK":   # strateji gölgesi: kısmi kâr payı R'ye eklenir, kalan sürer
                rk = abs(p["giris"] - p["stop"]) or 1e-12; kl = p.get("kalan", 1.0); parca = kl * pay
                p["R_realize"] = p.get("R_realize", 0.0) + parca * ((f - p["giris"]) * p["yon"] / rk - 2 * KOM * p["giris"] / rk); p["kalan"] = kl - parca
                gk.append(p); degisti = True; continue
            if karar in ("CLOSE", "REDUCE", "TAKE PROFIT") :
                fc = p.pop("_cikis_px", None) or f; rk = abs(p["giris"] - p["stop"]) or 1e-12
                R_ = p.get("R_realize", 0.0) + p.get("kalan", 1.0) * ((fc - p["giris"]) * p["yon"] / rk - 2 * KOM * p["giris"] / rk)
                G_["kapali"].append({**{k_: p[k_] for k_ in ("kod", "yon", "giris", "stop", "acilis", "puan")}, "yol": p.get("yol"), "cikis": fc, "kapanis": simdi_iso,
                                     "R": round(R_, 3), "sebep": neden}); degisti = True; continue
            gk.append(p)
        G_["acik"] = gk; G_["kapali"] = G_["kapali"][-300:]
    if G_:
        r_ = [x["R"] for x in G_.get("kapali") or []]
        G_["ozet"] = {"n": len(r_), "ort_R": round(float(np.mean(r_)), 3) if r_ else None, "kazanma": round(float(np.mean([x > 0 for x in r_])), 3) if r_ else None,
                      "acik": len(G_.get("acik") or [])}
        yy = {}
        for x in G_.get("kapali") or []: yy.setdefault(str(x.get("yol") or "puan 75+ (gölge)"), []).append(x["R"])
        G_["ozet"]["yol"] = {k_: {"n": len(v), "ort_R": round(float(np.mean(v)), 3)} for k_, v in yy.items()}
    return degisti


# ------------------------------------------------------------------ öğrenme
def ogrenme(S):
    """CANLI UZMAN KARNESİ: her kapanan işlemde hangi uzman olumluydu (payının yarısından fazlası) ve işlem kazandı mı?
    isabet = olumluyken kazanan / olumlu; olumlu_R / diger_R = uzman olumluyken ve değilken ortalama R. Aday uzmanlar (kayıt modu)
    da aynı ölçüyle izlenir (pay ≥ 0,5 = olumlu). Ağırlıkları DEĞİŞTİRMEZ; yalnız rapor (10 işlemden azsa 'az örnek')."""
    K = [x for x in S["kapali"] if x.get("uzman")]
    out = {"islem": len(K)}
    if len(K) < 3: out["not"] = "en az 3 kapanmış işlem gerekir"; return out
    if len(K) < 10: out["az_ornek"] = True
    def kart(olumlu):
        a = [x for x, o in zip(K, olumlu) if o]; b = [x for x, o in zip(K, olumlu) if o is False]
        return {"olumlu_n": len(a), "isabet": round(sum(1 for x in a if (x.get("kar") or 0) > 0) / len(a), 3) if a else None,
                "olumlu_R": round(float(np.mean([x["R"] for x in a])), 3) if a else None, "diger_n": len(b),
                "diger_R": round(float(np.mean([x["R"] for x in b])), 3) if b else None}
    for u, w in AGIRLIK.items():
        out[u] = kart([(x["uzman"].get(u) or 0) > w / 2 for x in K])
    out["aday"] = {a: kart([None if (x.get("aday") or {}).get(a) is None else x["aday"][a] >= 0.5 for x in K]) for a in ADAY}
    return out


def yol_testi(f, sizintisiz=True):
    """Öğrenen katman giriş yolunun (en iyi %20) geçmiş test kapısı (sızıntısız testten gelmeli)."""
    return bool(sizintisiz and (f.get("n") or 0) >= 30 and (f.get("ort_R") or 0) > 0 and (f.get("t_kume") or 0) >= 2.5 and (f.get("wf_arti") or 0) >= 5
                and ((f.get("long") or {}).get("ort_R") or 0) > 0 and ((f.get("short") or {}).get("ort_R") or 0) > 0)


KAPI_GUN, KAPI_ISLEM, KAPI_DUSUS, KAPI_KAYMA, KAPI_KAYMA_N = 30, 30, 0.10, 0.003, 5


def stop_kaymasi(B):
    """Binance aynasının stopla kapanan pozisyonları: gerçek dolum ile stop seviyesi arasındaki fark (oran; artı = aleyhte). → (ortalama, sayı)"""
    k = []
    for x in (B or {}).get("kapali") or []:
        if str(x.get("sebep") or "") not in ("borsada stop", "stop seviyesi geçildi"): continue
        try:
            st, f, y = float(x["stop"]), float(x["cikis"]), int(x["yon"])
            if st > 0 and f > 0: k.append((st - f) * y / st)
        except Exception:
            pass
    return (float(np.mean(k)) if k else None), len(k)


def kapilar(S, B=None, bugun=None):
    """GERÇEK HESAP KAPILARI (kullanıcı kararı 18.12.2026): masanın ŞU ANKİ giriş yolunun (testi geçen strateji sinyalleri) demo sonuçları.
    Eski / geçersiz yollardan kalan işlemler sayılmaz. → [(metin, geçti mi)]"""
    bugun = bugun or dt.date.today()
    yol = lambda p: str(p.get("yol") or "").startswith("strateji") and not p.get("gecersiz")
    kp = sorted([p for p in S.get("kapali") or [] if yol(p)], key=lambda p: str(p.get("kapanis") or ""))
    ilk = min([str(p.get("acilis") or "9")[:10] for p in kp + [q for q in S.get("acik") or [] if yol(q)]] or ["9"])
    try: gun = (bugun - dt.date.fromisoformat(ilk)).days
    except Exception: gun = 0
    ortR = float(np.mean([p.get("R") or 0 for p in kp])) if kp else None
    eg = np.cumsum([float(p.get("kar") or 0) for p in kp]) if kp else np.array([0.0])
    dd = float((eg - np.maximum.accumulate(np.r_[0.0, eg])[1:]).min()) / float(S.get("baslangic") or 1000.0)
    ky, kn = stop_kaymasi(B)
    return [(f"En az {KAPI_GUN} gün demo, strateji yolu ({gun} gün)", gun >= KAPI_GUN),
            (f"En az {KAPI_ISLEM} kapanmış işlem ({len(kp)})", len(kp) >= KAPI_ISLEM),
            ("Ortalama R artıda" + (f" ({ortR:+.2f}R)" if ortR is not None else ""), ortR is not None and ortR > 0),
            (f"En büyük düşüş %{KAPI_DUSUS * 100:.0f}'dan az (%{dd * 100:.1f})", dd > -KAPI_DUSUS),
            (f"Ortalama stop kayması %{KAPI_KAYMA * 100:.1f}'ten az (" + (f"%{ky * 100:.2f}, {kn} stop" if ky is not None else "henüz ölçülmedi") + f"; en az {KAPI_KAYMA_N} stop gerekir)",
             ky is not None and kn >= KAPI_KAYMA_N and ky < KAPI_KAYMA)]


def binance_hazir(oku):
    """Gerçek Binance hesabına bağlanma kapıları (kapilar(); uygulamadaki 🧠 Masa sayfasıyla aynı). → (hazır mı, eksikler)"""
    S = oku(f"oto/{HESAP}.json") or {}
    try: B = oku("gercek/binance.json") or {}
    except BaseException: B = {}
    K = kapilar(S, B)
    eksik = [a for a, ok in K if not ok]
    return not eksik, eksik


# ------------------------------------------------------------------ ana akış
def _ozet(S):
    kp = S["kapali"]; ozk = S["nakit"] + sum(p["tutar"] * p.get("kalan", 1.0) + (p.get("kar_simdi") or 0) - p.get("realize", 0.0) for p in S["acik"])
    tepe, dd = S["baslangic"], 0.0
    for _, v in S.get("egri", []): tepe = max(tepe, v); dd = min(dd, v / tepe - 1)
    # 12.12.2026: eğri günde tek nokta (günün son değeri) → gün içi dip görülmüyordu; Binance kapısı (düşüş < %10) eksik ölçülebilirdi.
    # Her yönetim turunda (5 dk) özkaynak tepesi ve en derin düşüş ayrıca izlenir.
    S["oz_tepe"] = max(float(S.get("oz_tepe") or S["baslangic"]), tepe, ozk)
    S["dd_min"] = round(min(float(S.get("dd_min") or 0.0), dd, ozk / S["oz_tepe"] - 1), 4); dd = S["dd_min"]
    return {"ozkaynak": round(ozk, 2), "getiri": round(ozk / S["baslangic"] - 1, 4), "acik": len(S["acik"]), "kapanan": len(kp),
            "kazanma": round(sum(1 for x in kp if x["kar"] > 0) / len(kp), 3) if kp else None, "toplam_kar": round(sum(x["kar"] for x in kp), 2),
            "en_buyuk_dusus": round(dd, 4), "ort_R": round(float(np.mean([x["R"] for x in kp])), 3) if kp else None,
            "kar_faktoru": (round(sum(x["kar"] for x in kp if x["kar"] > 0) / -sum(x["kar"] for x in kp if x["kar"] < 0), 2) if any(x["kar"] < 0 for x in kp) else None),
            "en_uzun_kayip": max([0] + [len(g) for g in "".join("k" if x["kar"] < 0 else "-" for x in kp).split("-")]),
            "olcut_R": __import__("olcut").olcutler([x.get("R") for x in kp], [x.get("kapanis") for x in kp])}


HACIM_MIN = 1e6          # 24 saatlik en az 1 milyon $ spot işlem hacmi (altı: kayma / veri kalitesi yetersiz)
STABIL = {"USDC", "FDUSD", "TUSD", "USDP", "DAI", "EUR", "EURI", "AEUR", "USD1", "BFUSD", "XUSD", "RLUSD", "USDE", "PAXG", "XAUT", "RWUSD", "PYUSD", "FRAX", "USDS"}


def _stabil_mi(b):
    """Dolara / euroya / altına bağlı token (sabit coin, RWUSD gibi 1:1 getiri ürünü): fiyatı oynamaz, taranmaz."""
    b = str(b).upper()
    return b in STABIL or b.startswith("USD") or b.endswith("USD") or b.startswith("EUR")


def _evrene_uygun(b):
    """Ekip evreni süzgeci (tek yerde): sabit / kaldıraçlı token, hisse tokenı, kripto olmayan vadeli değil."""
    import bist_kripto as KR
    b = str(b).upper()
    return b.isalnum() and not _stabil_mi(b) and not b.endswith(("UP", "DOWN", "BULL", "BEAR")) and not KR.hisse_tokeni_mu(b) and b not in KRIPTO_DEGIL


KRIPTO_DEGIL = {"ANTB", "ANTHROPIC", "OPENAI", "SPACEX", "SNDK",
                "XAU", "XAG", "XPT", "XPD", "NATGAS", "WTI", "BRENT", "COPPER", "GOLD", "SILVER", "OIL"}   # Binance'in emtia (TradFi) vadelileri   # halka arz öncesi şirket / hisse tokenları (hisse listesinde olmayanlar)
YALNIZ_VADELI = set()   # Binance spot paritesi olmayan, vadeli hacmiyle evrene giren coinler (mumları OKX'ten)


_BUM = {}


def binance_vadeli_listesi():
    """{baz: Binance sembolü} — Binance USDT-M SÜREKLİ vadelileri (işlemde olanlar). İşlemler Binance'te açılacağı için ekip yalnız bunları tarar
    (kullanıcı kararı 12.12.2026). Binance vadeli API'si GitHub'ın ABD sunucularına kapalı → önce gerçek uç, açılmazsa Binance Demo'nun
    aynı listesi. 1000PEPE / 1MBABYDOGE gibi paket sözleşmeler baz adına çevrilir. Liste hiç alınamazsa None."""
    if "k" in _BUM: return _BUM["k"]
    out = None
    try:   # 1) kullanıcının Oracle sunucusundan (binance_mum.py, saatte bir): gerçek Binance listesi + gerçek vadeli hacim
        import oto_sanal as OS
        L_ = OS._al("vadeli_mum/liste.json") or {}
        if L_.get("sozlesme") and (pd.Timestamp.now(tz="UTC") - pd.Timestamp(L_["zaman"])).total_seconds() < 3 * 3600:
            out = {b: x["sembol"] for b, x in L_["sozlesme"].items()}; _BUM["hacim"] = {b: float(x.get("hacim") or 0) for b, x in L_["sozlesme"].items()}
            _ORACLE.update(L_.get("mumlu") or []); log("Binance vadeli listesi:", len(out), "sözleşme · Oracle sunucusu ·", len(_ORACLE), "coinin mumu oradan")
            _BUM["k"] = out; return out
        out = None
    except Exception as ex: log("Oracle vadeli listesi okunamadı:", str(ex)[:60]); out = None
    for u in ("https://fapi.binance.com", "https://demo-fapi.binance.com"):
        try:
            r = requests.get(u + "/fapi/v1/exchangeInfo", timeout=20)
            if r.status_code != 200: continue
            out = {}
            for x in r.json().get("symbols", []):
                if x.get("status") != "TRADING" or x.get("contractType") != "PERPETUAL" or x.get("quoteAsset") != "USDT": continue
                b = str(x.get("baseAsset", "")).upper()
                for on in ("1000000", "1000", "1M"):
                    if b.startswith(on) and len(b) > len(on) and b[len(on):].isalpha(): b = b[len(on):]; break
                out[b] = x["symbol"]
            if len(out) > 50: log("Binance vadeli listesi:", len(out), "sözleşme ·", u.split("//")[1]); break
            out = None
        except Exception as ex: log("Binance vadeli listesi alınamadı:", u.split("//")[1], str(ex)[:60])
    if out is None:
        # 12.12.2026: Binance vadeli uçları (gerçek + demo) GitHub'ın ABD sunucularına KAPALI çıktı → ekip yedek listeye düşüp ~116 coin tarıyordu.
        # CoinGecko'nun türev borsa uç noktası Binance vadeli sözleşmelerini ve 24 saatlik VADELİ hacmini verir (ücretsiz, ABD'den erişilir).
        try:
            r = requests.get("https://api.coingecko.com/api/v3/derivatives/exchanges/binance_futures", params={"include_tickers": "unexpired"}, timeout=30)
            if r.status_code == 200:
                out = {}; H = {}
                for x in r.json().get("tickers") or []:
                    if str(x.get("target", "")).upper() != "USDT" or str(x.get("contract_type", "perpetual")).lower() != "perpetual": continue
                    b = str(x.get("base", "")).upper(); sm = str(x.get("symbol", "")).upper().replace("_PERP", "").replace("-", "")
                    for on in ("1000000", "1000", "1M"):
                        if b.startswith(on) and len(b) > len(on) and b[len(on):].isalpha(): b = b[len(on):]; break
                    if not b.isalnum(): continue
                    out[b] = sm or f"{b}USDT"; H[b] = max(H.get(b, 0.0), float(((x.get("converted_volume") or {}).get("usd")) or 0))
                if len(out) > 50: _BUM["hacim"] = H; log("Binance vadeli listesi:", len(out), "sözleşme · CoinGecko (vadeli hacmiyle)")
                else: out = None
        except Exception as ex: log("Binance vadeli listesi CoinGecko'dan da alınamadı:", str(ex)[:60]); out = None
    _BUM["k"] = out
    return out


def vadeli_hacimler():
    """{baz: 24 saatlik VADELİ işlem hacmi $} — OKX USDT-SWAP + Hyperliquid (Binance vadeli API'si GitHub'ın ABD sunucularına kapalı).
    Vadeli masası vadeli işlem açar: likidite süzgeci (≥ 1 milyon $) spot hacmi kadar vadeli hacmine de bakmalı."""
    V = {}
    try:
        for x in requests.get("https://www.okx.com/api/v5/market/tickers", params={"instType": "SWAP"}, timeout=15).json().get("data", []):
            b, q = x["instId"].split("-")[:2]
            if q != "USDT": continue
            V[b.upper()] = max(V.get(b.upper(), 0.0), float(x.get("volCcy24h") or 0) * float(x.get("last") or 0))
    except Exception as ex: log("OKX vadeli hacim alınamadı:", str(ex)[:60])
    try:
        m, c = requests.post("https://api.hyperliquid.xyz/info", json={"type": "metaAndAssetCtxs"}, timeout=15).json()
        for u, x in zip(m.get("universe", []), c):
            if u.get("isDelisted"): continue
            n_ = str(u["name"]); n_ = n_[1:] if n_.startswith("k") and n_[1:].isupper() else n_
            V[n_.upper()] = max(V.get(n_.upper(), 0.0), float(x.get("dayNtlVlm") or 0))
    except Exception as ex: log("Hyperliquid vadeli hacim alınamadı:", str(ex)[:60])
    return V


def evren(al):
    """Binance'teki BÜTÜN USDT paritelerinden: 24 saatlik hacmi ≥ 1 milyon $, stabil / kaldıraçlı token olmayan ve sürekli vadeli
    sözleşmesi olan (OKX / Hyperliquid) coinler, hacme göre. Liste alınamazsa radar + canlı fiyat listesine döner."""
    import bist_kripto as KR
    try:
        T = requests.get(f"{KR.BINANCE}/ticker/24hr", timeout=30).json()
        L = []
        for x in T:
            sm = x.get("symbol", "")
            if not sm.endswith("USDT"): continue
            b = sm[:-4]
            if not _evrene_uygun(b): continue
            if int(x.get("count") or 0) == 0: continue
            L.append((float(x.get("quoteVolume") or 0), b))
        # 12.12.2026: süzgeç aynı (≥ 1 milyon $ hacim) ama hacim = max(spot, VADELİ). Önceden yalnız Binance SPOT hacmine bakılıyordu:
        # spotu zayıf ama vadelisi çok işlem gören coinler ve Binance'te spot paritesi hiç olmayan (yalnız vadeli) coinler hiç taranmıyordu.
        VH = vadeli_hacimler(); spot = {b for _, b in L}
        binance_vadeli_listesi()
        for b, v in (_BUM.get("hacim") or {}).items(): VH[b] = max(VH.get(b, 0.0), v)   # Binance'in kendi vadeli hacmi (CoinGecko)
        L = [(max(v, VH.get(b, 0.0)), b) for v, b in L]
        # yalnız vadeli coin: bilinen bir kripto SPOT piyasası olmalı (Binance ya da OKX; kripto karnesiyle aynı liste) — OKX / Hyperliquid'deki
        # hisse (NVDA, SOXL), halka arz öncesi şirket (ANTHROPIC) ve emtia vadelileri kripto değildir
        try: KS = set(KR.evren()["Kod"].astype(str).str.upper())
        except Exception as ex: KS = None; log("kripto listesi alınamadı (yalnız vadeli coinler alınmaz):", str(ex)[:60])
        BUM = binance_vadeli_listesi()
        for b, v in VH.items():
            if BUM is not None and b not in BUM: continue   # yalnız Binance'te sözleşmesi olanlar
            kabul = True if BUM is not None else (b in KS if KS is not None else False)   # Binance listesi yoksa: bilinen kripto spot piyasası şart
            if b not in spot and kabul and _evrene_uygun(b):
                L.append((v, b)); YALNIZ_VADELI.add(b)
        # 12.12.2026: Binance'in hisse tokenları (SOXLB, NVDAB, GOOGLB …) kripto değil — karne / kapanış evreniyle aynı süzgeç
        L = [(v, b) for v, b in L if _evrene_uygun(b)]
        if BUM is not None: L = [(v, b) for v, b in L if b in BUM]   # Binance USDT-M sürekli vadelisi olmayan coin taranmaz
        L = [(v, b) for v, b in L if v >= HACIM_MIN]
        tek = [b for _, b in sorted(L, reverse=True)]
        if len(tek) >= 20: return tek[:EVREN_MAKS]
    except Exception as ex: log("Binance 24 saat listesi alınamadı:", str(ex)[:80])
    C = al("canli/kripto.json") or {}; R = al("radar/kripto.json") or {}
    adaylar = [k.split("/")[0] for k in (R.get("radar") or {}) if "@" not in k] + list((C.get("fiyat") or {}).keys())
    tek = []
    BUM = binance_vadeli_listesi()
    for b in ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE"] + adaylar:   # yedek yol da aynı süzgeçten geçer (önceden süzgeçsizdi)
        b = str(b).upper()
        if b not in tek and _evrene_uygun(b) and (BUM is None or b in BUM): tek.append(b)
    return tek[:EVREN_MAKS]


def ozellik_gunlugu(cikti, simdi, hepsi):
    """Masanın taradığı her coin × yönün ham uzman puanları + aday uzmanlar + geçmişi olmayan dış veriler (fonlama, açık pozisyon,
    long/short oranı, vadeli prim, emir defteri, balina) 4 saatte bir masa_gunluk/<tarih_saat>.json.gz'ye yazılır.
    Son 120 gün tutulur (yayinla.py). Amaç: geçmiş testte boş kalan uzmanları 30–60 gün sonra gerçek veriyle sınamak (sonuç = sonraki mumlardan hesaplanır)."""
    import gzip
    sat = [{"k": x["kod"].split("/")[0], "y": x["yon"], "p": x["puan"], "u": {u: round(v / AGIRLIK[u], 3) if AGIRLIK.get(u) else v for u, v in x["uzman"].items()},
            "a": x.get("aday"), "ut": x.get("ut"), "h": x.get("ham"), "d": x.get("defter_ham"), "o": x.get("olasilik"),
            # FiboAyna kaynaklı satır: herkese açık günlükte FiboAyna sinyali (yol adı, FiboAyna stop mesafesi) görünmez → masanın kendi stopu
            "s": x.get("stop_masa", x["stop_yuzde"]) if "FiboAyna" in str(x.get("yol") or "") else x["stop_yuzde"],
            "yol": "strateji" if "FiboAyna" in str(x.get("yol") or "") else x.get("yol")} for x in hepsi]
    os.makedirs(os.path.join(cikti, "masa_gunluk"), exist_ok=True)
    with gzip.open(os.path.join(cikti, "masa_gunluk", f"{simdi:%Y-%m-%d_%H}.json.gz"), "wt", encoding="utf-8") as f:
        json.dump({"zaman": simdi.isoformat(timespec="minutes"), "agirlik": AGIRLIK, "satir": sat}, f, ensure_ascii=False, separators=(",", ":"))
    log("özellik günlüğü:", len(sat), "satır")


def boyut(OS, risk_yuzde):
    """Masanın riski (stopta ≈RISK_USD) için marjin ve EN DÜŞÜK uygun kaldıraç → (tutar, kaldıraç, neden).
    12.12.2026 düzeltme: eskiden 10 $ risk için seçilen kaldıraç korunup marjin küçültülüyordu → gereğinden yüksek kaldıraç."""
    oran = OS.VADELI_RISK_USD / RISK_USD
    t, L, ned = OS.vadeli_boyut(risk_yuzde, KOM, TUTAR_MAKS * oran)   # aynı koşul, ölçekli tavanla: notional/L ≤ TUTAR_MAKS
    if not t: return None, None, ned
    t = round(t / oran, 2)
    if t < 5.0: return None, None, "pozisyon çok küçük (5 USDT marjinin altında)"
    return t, L, None


def calistir(cikti):
    import oto_sanal as OS
    simdi = dt.datetime.now(dt.timezone.utc); sz = simdi.isoformat(timespec="minutes")
    try: S = OS._defter(f"oto/{HESAP}.json") or {}
    except Exception as ex: log("defter okunamadı, tur atlandı:", ex); return
    if not S: S = {"kaynak": "kvmasa", "hesap": "kripto_vadeli", "para": "USDT", "baslangic": 1000.0, "nakit": 1000.0, "acik": [], "kapali": [],
                   "egri": [], "alinan": [], "atlanan": [], "baslama": simdi.date().isoformat()}
    for p_ in S.get("acik", []) + S.get("kapali", []) + S.get("bekleyen", []):   # 12.12.2026 öncesi SHORT gerekçeleri aynalı metinle yazılmıştı: bir kez düzelt
        sur = 2 if p_.get("gerekce_ters") == 2 else 1 if p_.get("gerekce_ters") else 0
        if p_.get("yon", 1) < 0 and isinstance(p_.get("gerekce"), dict) and sur < 2:
            ks = _TERS_UZMAN if sur == 0 else ("hacim",)
            p_["gerekce"] = {k: ([_ters_gerekce(x) if _aynali_metin(k, x) else x for x in v] if k in ks and isinstance(v, list) else v) for k, v in p_["gerekce"].items()}
        p_["gerekce_ters"] = 2
    al = OS._al
    ozcsv = {}
    try:
        import io
        df = pd.read_csv(io.StringIO(requests.get(OS.HAM + "kripto/ozet.csv", timeout=30).text))
        ozcsv = {str(r["Kod"]).split("/")[0]: {k: (None if pd.isna(v) else v) for k, v in r.items()} for _, r in df.iterrows()}
    except Exception as ex: log("günlük tarama okunamadı:", ex)
    lik = ((al("turev/ozet.json") or {}).get("likidasyon") or {})
    alfa = {str(k).split("/")[0]: v for k, v in ((al("alfa/kripto.json") or {}).get("varliklar") or {}).items()}
    radar = al("radar/kripto.json") or {}
    takvim = (al("haber/takvim.json") or {}).get("liste") or []
    CZD = al("turev/coinalyze.json") or {}
    try: CZ = CZD.get("coin") or {} if (simdi - dt.datetime.fromisoformat(CZD["zaman"])).total_seconds() < 5 * 3600 else {}
    except Exception: CZ = {}
    log("Coinalyze (Binance vadeli verisi):", len(CZ), "coin")
    FVK = (al("fibo/kripto.json") or {}).get("varliklar") or {}; log("FiboAyna günlük tarama:", len(FVK), "coin")
    try:   # ücretsiz ek kaynaklar: DefiLlama stablecoin arzı + Forex Factory takvimi
        import serbest_veri as SVM
        SV = SVM.topla(); FF_LISTE[:] = SV.get("ff_takvim") or []
        os.makedirs(os.path.join(cikti, "turev"), exist_ok=True)
        json.dump(SV, open(os.path.join(cikti, "turev", "serbest.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        log("serbest veri: stablecoin", SV.get("stablecoin"), "| FF yüksek etkili", len(FF_LISTE), SV.get("hata") or "")
    except Exception as ex:
        SV = {}; log("serbest veri alınamadı:", str(ex)[:80])
    TST = al("degerlendirme/kv_masa.json") or {}; OGR = TST.get("ogrenen")
    AGT = TST.get("agirlik") or {}
    if AGT.get("gecerli") and set(AGT.get("yeni") or {}) == set(AGIRLIK0):
        AGIRLIK.update(AGT["yeni"]); log("uzman ağırlıkları (geçmiş testte örnek dışı doğrulandı):", AGIRLIK)
    else: log("uzman ağırlıkları başlangıç değerinde:", AGIRLIK, AGT.get("neden") or "")
    AY = TST.get("ayar") or {}
    AYAR = AY["en_iyi"].split("|") if AY.get("gecerli") and AY.get("en_iyi") else ["yapi", "piyasa", "MOTOR", "hepsi"]   # stop|giriş|çıkış|filtre
    log("ayar:", AYAR, "(geçmiş testte görülmemiş dönemde de üstün)" if AY.get("gecerli") else "(varsayılan)")
    try:
        import akilli_cuzdan as AC
        AKL = AC.hesapla(); os.makedirs(os.path.join(cikti, "turev"), exist_ok=True)
        json.dump(AKL, open(os.path.join(cikti, "turev", "akilli_cuzdan.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        AKL = AKL.get("coin") or {}; log("akıllı cüzdan:", len(AKL), "coin")
    except Exception as ex:
        AKL = {}; log("akıllı cüzdan alınamadı:", str(ex)[:80])
    ICT, ICT_OTO = {}, set()   # testi geçen / ileri testteki ICT kurallarının son 2 gündeki açık sinyalleri (ict_canli.py): {(baz, yön): kural}
    # 12.12.2026: sinyaldeki oto / ileri etiketi sinyal ANINDAKİ test kararıdır; kural sonradan (ör. sızıntısız haftalık ölçütle) "ileri test"e
    # düşmüş olabilir → kuralın GÜNCEL kararı degerlendirme/ict.json'dan okunur (yoksa sinyaldeki etiket)
    ICTD = al("degerlendirme/ict.json") or {}
    GUNCEL = {(s_["model"], s_["tf"], s_["yon"]): s_.get("karar") for s_ in ICTD.get("sonuc", []) if s_.get("pz") == "kripto"}
    for tf in ("G", "4S", "1S"):
        for x in ((al(f"ict/kayit_kripto_{tf}.json") or {}).get("acik") or []):
            if (x.get("oto") or x.get("ileri")) and not x.get("elendi") and str(x.get("acilis", ""))[:10] >= (simdi - dt.timedelta(days=2)).date().isoformat():
                a_ = (str(x["kod"]).split("/")[0], int(x.get("yon", 1)))
                gk = GUNCEL.get((x.get("model"), tf, "uzun" if int(x.get("yon", 1)) > 0 else "kisa")) if GUNCEL else None
                if GUNCEL and gk not in ("geçti", "ileri test"): continue   # kural artık geçmiyor
                gecti = (gk == "geçti") if GUNCEL else (bool(x.get("oto")) and not x.get("ileri"))   # yalnız güncel "geçti" kararı giriş yoludur
                if a_ not in ICT_OTO: ICT[a_] = f"{x.get('model')} {tf}" + ("" if gecti else " (ileri test)")
                # 12.12.2026: ICT_OTO artık doldurulmaz — testi geçen ICT kuralı strateji yolundan (kaynak çıkışıyla) girer
    PRIM = primler(); log("vadeli prim:", len(PRIM), "coin")
    kalkan = OS.btc_kalkan()
    btc1, btc4 = mumlar("BTC", "1h"), mumlar("BTC", "4h")
    try: REJIM["boga"] = btc_boga(mumlar("BTC", "1d", 80))
    except Exception as ex: REJIM["boga"] = None; log("BTC rejimi:", str(ex)[:60])
    log("BTC rejimi:", {True: "yükseliş (süzgeç yok)", False: "düşüş (uzun yok)", None: "bilinmiyor (süzgeç kapalı)"}[REJIM["boga"]])
    if btc1 is None or btc4 is None: log("BTC verisi yok: yeni işlem yok (CRO)"); return
    # 1) açık pozisyonlar: saatlik bağlam + yönetim
    mum_b = {}
    for p in S["acik"]:
        d = mumlar(p["kod"].split("/")[0], "1h", 120)
        if d is not None and len(d) > 60: mum_b[p["kod"]] = mum_durumu(p, d)
    fiyatlar = {}
    def fiyat(kod):
        if kod not in fiyatlar: fiyatlar[kod] = OS.anlik_fiyat(kod, "kripto", True)
        return fiyatlar[kod]
    TEMEL = {str(k).split("/")[0]: t.get("Temel puan") for k, t in ((al("temel/kripto.json") or {}).get("satirlar") or {}).items()}
    KR = kaynak_kayitlari(al); STR = strateji_sinyalleri(al, simdi, KR)   # strateji fabrikası → masa
    NED = {}   # karşı-olgu defteri: bu turda her strateji sinyalinin alınma / alınmama nedeni
    try: SPRT_S = sprt_strateji(S); S["sprt"] = SPRT_S
    except Exception as ex: SPRT_S = {}; log("sıralı test:", str(ex)[:80])
    log("sıralı test (strateji başına):", {k_: (v_["karar"], v_["n"], v_["ort_R"]) for k_, v_ in SPRT_S.items()})
    log("strateji sinyali (taze, güncel kararı geçti / ileri test):", sum(len(v) for v in STR.values()), sorted(STR)[:10])
    # 12.12.2026: GEÇERSİZ GİRİŞ YOLU — testi geçmediği anlaşılan / kapatılan yoldan açılmış pozisyon tutulmaz (girişin dayanağı kalmadı).
    # Eski ICT yolu (kural masa çıkışıyla değil kendi çıkışıyla test edilmişti), sızıntılı öğrenen, izlemeye alınan puan 75+.
    sizsiz = bool((OGR or {}).get("sizintisiz")) and (OGR or {}).get("kazanan") in ("lojistik", "lojistik_l2")
    for p_ in S["acik"]:
        y_ = str(p_.get("yol") or "")
        if p_.get("cikis_modu") == "KAYNAK" or p_.get("gecersiz"): continue
        if y_.startswith("ICT kuralı") or (y_.startswith("öğrenen") and not sizsiz) or (y_ == "puan 75+" and PUAN75_IZLEME) or not y_:
            p_["gecersiz"] = f"giriş yolu artık geçerli değil ({y_ or 'eski kayıt'}): masa pozisyonu tutmaz"
    yonet_hesap(S, fiyat, sz, kalkan, mum_b, fon=True, uc=uclar, kaynak=KR)
    # 2) tarama
    adaylar, izleme, hepsi = [], [], []; EV = evren(al); taranan = 0
    BUM = binance_vadeli_listesi()
    EV = [b for b in EV if b not in OS.VADELISIZ and (b in BUM if BUM is not None else OS.vadeli_var(f"{b}/USDT"))]
    log("evren (Binance USDT-M vadelisi olan" + ("" if BUM is not None else " — liste alınamadı, OKX/Hyperliquid") + ", spot ya da vadeli hacmi ≥ 1 milyon $)", len(EV), "· yalnız vadeli:", len([b for b in EV if b in YALNIZ_VADELI]), EV[:12])
    from concurrent.futures import ThreadPoolExecutor

    def _veri(b):   # ağ işleri paralel (6 iş parçacığı): mumlar, fonlama, açık pozisyon, FiboAyna serisi
        try:
            return b, {"4h": mumlar(b, "4h"), "1h": mumlar(b, "1h", 760), "15m": mumlar(b, "15m")}, fonlama(b), acik_pozisyon(b), al(f"fibo/s_kripto/{b}-USDT.json")
        except Exception as ex:
            return b, None, None, None, None
    t_v = time.time()
    with ThreadPoolExecutor(6) as ex_: VERI = {x[0]: x[1:] for x in ex_.map(_veri, EV)}
    log("veri", len(VERI), "coin", round(time.time() - t_v), "sn")
    for b in EV:
        kod = f"{b}/USDT"
        try:
            M_, fon_b, oi_b, fibo_s = VERI.get(b) or (None, None, None, None)
            if not M_: continue
            h_uzun = M_["1h"]   # 760 mum: sert piyasa filtresi geçmiş testteki gibi son 30 güne (720 saat) göre; uzmanlar son 300 mumu görür
            V = {**M_, "1h": h_uzun.iloc[-300:] if h_uzun is not None else None, "btc1": btc1}
            tam = all(v is not None and len(v) > 120 for v in V.values())
            if not tam: log("veri eksik", b, {a_: (None if v is None else len(v)) for a_, v in V.items()}); continue
            taranan += 1
            fva = FVK.get(kod) or FVK.get(b) or FVK.get(f"{b}-USDT")
            fibo = fibo_s
            fibo = {k: (fibo[k][-1] if isinstance(fibo.get(k), list) and fibo[k] else None) for k in ("wt1", "wt2", "srK", "srD", "v14")} if fibo else {}
            hb = (radar.get("radar") or {}).get(kod) or {}
            bolge = {}
            for e in hb.get("olaylar") or []: bolge[-1 if e.get("sat") else 1] = f"{e.get('bolge', '')} · {e.get('olay', '')}"
            L_ = lik.get(f"{b}USDT")
            ek = {"ogrenen": OGR, "oz": ozcsv.get(b), "lik": L_, "fon": (CZ.get(b) or {}).get("fonlama") if (CZ.get(b) or {}).get("fonlama") is not None else fon_b, "oi": oi_b, "cz": CZ.get(b), "akilli": AKL.get(b), "stable": (SV.get("stablecoin") or None), "alfa": alfa, "fibo": fibo, "fibo_gercek": fibo, "fiboayna": fva, "bolge": bolge, "kalkan": kalkan, "ict": {y_: ICT.get((b, y_)) for y_ in (1, -1)}, "prim": PRIM.get(b), "temel": TEMEL.get(b)}
            for yon in (1, -1):
                puan, uz, sy, ger = degerlendir(b + "/USDT", V, ek, yon, simdi)
                c1 = V["1h"]["Close"].to_numpy(); atr_p = float(atr(V["1h"])[-1] / c1[-1])
                # sert oynaklık: kv_masa_test ile aynı tanım — ATR% son 30 günün (720 saat, en az 200) %90'lık diliminin üstünde
                ap = pd.Series(atr(h_uzun) / h_uzun["Close"].to_numpy()); es_ = ap.rolling(24 * 30, min_periods=200).quantile(0.9).iloc[-1]
                sert = bool(ap.iloc[-1] > es_) if es_ == es_ else False
                sy = {"yapi": sy, "atr15": max(1.5 * atr_p, 0.006), "atr2": max(2 * atr_p, 0.008), "yapi_genis": sy + 0.5 * atr_p}.get(AYAR[0], sy)
                tutar, L, ned = boyut(OS, sy)
                P = ger.pop("_p", None); aday = ger.pop("_aday", {}); ut_ = ger.pop("_ut", None); ictk = ek["ict"].get(yon) if (b, yon) in ICT_OTO else None   # giriş yolu: yalnız testi geçmiş kural
                fe = (OGR or {}).get("filtre_esik"); fad = (OGR or {}).get("filtre_esik_ad")
                f20 = (((OGR or {}).get("filtre") or {}).get("ust_20") or {})
                if fe is not None and (f20.get("ort_R") or 0) > 0 and (f20.get("t_kume") or f20.get("t") or 0) >= 2.5 and f20.get("wf_arti", 6) >= 5:
                    fe = max(fe, f20["p_esik"])
                    if not fad or int(fad[4:]) > 20: fad = "ust_20"
                # 12.12.2026: eşik canlıdaki SON modelin ölçeğinde (aynı dilim, ör. en iyi %20): testteki p_esik sürekli güncellenen modeldendi
                se_ = ((OGR or {}).get("son_esik") or {}).get(fad) if fe is not None and fad else None
                if se_ is not None: fe = se_
                # giriş yolları (hepsinde CRO onayı şart): 1) 75+ puan  2) testi geçen ICT kuralının sinyali + masa teyidi (puan ≥ 40)
                # 3) öğrenen katmanın örnek dışı testte artıda çıkan olasılık eşiği + puan ≥ 40
                yol = "puan 75+" if puan >= ESIK_ISLEM else (f"ICT kuralı ({ictk}) + masa teyidi + öğrenen %{P * 100:.0f}" if ictk and puan >= ESIK_TEYIT and (fe is None or (P is not None and P >= fe)) else
                       (f"öğrenen olasılık %{P * 100:.0f} ≥ eşik" if (fe and P is not None and P >= fe and puan >= ESIK_TEYIT) else None))
                if yol and AYAR[3] == "filtre" and sert: yol = None   # testte seçilen: sert oynaklıkta (ATR son günlerin %90'lık diliminin üstü) yeni işlem yok
                # 4) strateji fabrikası: GÜNCEL testi geçen stratejinin taze sinyali (masa puanı yalnız kaydedilir; testte olmayan süzgeç eklenmez)
                px0 = float(V["1h"]["Close"].iloc[-1]); sgl = None
                KA_ = S.setdefault("kaynak_alinan", [])
                for sg in sorted(STR.get((b, yon)) or [], key=lambda z: not z["gecti"]):
                    if sg["id"] in KA_: continue
                    rk_ = abs(sg["giris"] - sg["stop"])
                    if (px0 - sg["stop"]) * yon <= 0: NED[sg["id"]] = "stop geçilmiş (sinyal geç görüldü)"; continue
                    if (px0 - sg["giris"]) * yon > KOVALAMA * rk_: NED[sg["id"]] = f"fiyat kaçmış (girişten {KOVALAMA:g}R'den uzak)"; continue
                    # 20.12.2026 (masa teşhisi): fiyat girişten STOPA DOĞRU da uzaklaştıysa kalan stop mesafesi testtekinden dar → aynı dolar riskiyle daha büyük
                    # pozisyon, gürültüyle stop (11.12 short'ları: günlük sinyal, 18 saat sonra giriş). Test edilen işleme yakın kalmak için iki yönde de bant.
                    if (sg["giris"] - px0) * yon > KOVALAMA * rk_: NED[sg["id"]] = f"fiyat stopa yaklaşmış (girişten {KOVALAMA:g}R'den fazla aleyhte)"; continue
                    if rk_ / px0 > STOP_MAKS: NED[sg["id"]] = f"stop çok geniş (%{rk_ / px0 * 100:.0f} > %{STOP_MAKS * 100:.0f}; boyut asgari tutarın altına düşer, mutlak sınır stoptan önce keser)"; continue
                    sgl = sg; break
                for sg in STR.get((b, yon)) or []:
                    if sgl and sg["id"] != sgl["id"] and sg["id"] not in NED and sg["id"] not in KA_: NED[sg["id"]] = "aynı coinde başka strateji sinyali seçildi"
                if sgl and sgl["gecti"] and (SPRT_S.get(sgl["ad"]) or {}).get("karar") == "avantaj yok":
                    sp_ = SPRT_S[sgl["ad"]]; NED[sgl["id"]] = f"sıralı test: canlıda avantaj yok ({sp_['n']} gün / {sp_['sinyal']} sinyal, ort {sp_['ort_R']:+.2f}R)"; sgl = None
                if sgl and sgl["gecti"]:   # testi geçen strateji önceliklidir (puan 75+ gölgesi / öğrenen yolu yerine; sert süzgeç testinde yoktu)
                    yol = f"strateji: {sgl['ad']}"
                elif sgl and not sgl["gecti"]:   # ileri testteki strateji: gölgede (parasız), kaynağın çıkışıyla izlenir
                    G_ = S.setdefault("golge", {"acik": [], "kapali": []}); KA_.append(sgl["id"])
                    G_["acik"].append({"id": f"{kod}|{sz}|s", "kod": kod, "yon": yon, "giris": px0, "stop": sgl["stop"], "stop_guncel": sgl["stop"],
                                       "risk_yuzde": round(abs(px0 - sgl["stop"]) / px0, 5), "tutar": 100.0, "kaldirac": 1, "kalan": 1.0, "realize": 0.0,
                                       "acilis": sz, "puan": puan, "cikis_modu": "KAYNAK", "kaynak_id": sgl["id"], "kaynak_ad": sgl["ad"],
                                       "kaynak_kalan0": sgl.get("kalan", 1.0), "kapanis_stop": sgl.get("kapanis_stop", False), "hedef": sgl.get("hedef"), "yol": f"strateji (gölge): {sgl['ad']}"})
                    sgl = None
                sy_s = abs(px0 - sgl["stop"]) / px0 if sgl and yol and yol.startswith("strateji") else None
                golge = bool(yol == "puan 75+" and PUAN75_IZLEME)
                if golge: yol = None   # izlemede: işlem açılmaz, aşağıda gölge pozisyon
                # açık pozisyonun devam kararı (süre sınırına 4 saatten az kaldıysa): aynı coin + yönde giriş yolu yine geçiyorsa 4 saat uzat
                for p_ in S["acik"]:
                    if p_["kod"] == kod and p_["yon"] == yon and p_.get("cikis_modu") != "ZAMAN48":
                        try: yas = (simdi - pd.Timestamp(p_["acilis"]).to_pydatetime()).total_seconds() / 3600
                        except Exception: yas = 0
                        if yas >= TUT_SAAT - 4 and yol:
                            p_["uzatma_son"] = (simdi + dt.timedelta(hours=4)).isoformat(timespec="minutes"); p_["uzatma_sayi"] = p_.get("uzatma_sayi", 0) + 1
                            p_.setdefault("olaylar", []).append({"t": sz, "karar": "UZAT", "neden": f"masa yeniden değerlendirdi, yine girerdi ({yol}): 4 saat uzatıldı"})
                if sy_s is not None:   # strateji yolu: stratejinin kendi stopu ve boyutu (stopta ≈ RISK_USD)
                    tutar, L, ned = boyut(OS, sy_s)
                kayit = {"kod": kod, "yon": yon, "puan": puan, "uzman": uz, "stop_yuzde": round(sy_s if sy_s is not None else sy, 4), "gerekce": ger, "olasilik": None if P is None else round(P, 3),
                         "kaynak": sgl if sy_s is not None else None, "stop_masa": round(sy, 4),
                         "ict": ictk, "yol": yol, "atr_p": atr_p, "sert": sert, "aday": aday, "ut": ut_,
                         "ham": {"fon": ek.get("fon"), "oi": oi_b, "ls": (CZ.get(b) or {}).get("ls_oran"), "prim": ek.get("prim"),
                                 "balina": _balina_net((ek.get("oz") or {}).get("Balina")), "px": float(c1[-1])}}; hepsi.append(kayit)
                if golge:
                    kayit["golge"] = "puan 75+ (izlemede)"; izleme.append(kayit)
                    G_ = S.setdefault("golge", {"acik": [], "kapali": []})
                    son_k = max((g["kapanis"] for g in G_["kapali"] if g["kod"] == kod and g["yon"] == yon), default=None)
                    bekle = bool(son_k and (simdi - pd.Timestamp(son_k).to_pydatetime()).total_seconds() < 4 * 3600)   # gerçek pozisyonlardaki 4 saat kuralı
                    if not bekle and not any(g["kod"] == kod and g["yon"] == yon for g in G_["acik"]):
                        px_ = float(V["1h"]["Close"].iloc[-1]); st_ = px_ * (1 - yon * sy)
                        G_["acik"].append({"id": f"{kod}|{sz}|g", "kod": kod, "yon": yon, "giris": px_, "stop": st_, "stop_guncel": st_, "risk_yuzde": round(sy, 5),
                                           "tutar": 100.0, "kaldirac": 1, "kalan": 1.0, "realize": 0.0, "acilis": sz, "puan": puan, "cikis_modu": AYAR[2],
                                           "atr_px": atr_p * px_, "risk_usd": round(100.0 * (sy + 2 * KOM), 2), "yol": "puan 75+ (gölge)"})
                if yol:
                    veto = cro(S, kod, yon, sy_s if sy_s is not None else sy, L, simdi, takvim, kalkan, tam, VERI)
                    kayit["veto"] = veto
                    if sy_s is not None and sgl:
                        if veto: NED[sgl["id"]] = "veto: " + veto[0]
                        elif not tutar: NED[sgl["id"]] = "boyut / güvenli kaldıraç yok"
                    if not veto and tutar: adaylar.append((puan, kayit, tutar, L))
                    else: izleme.append(kayit)
                elif puan >= ESIK_IZLE: izleme.append(kayit)
            kk_ = [x for x in hepsi[-2:] if x["kod"] == kod]
            if any(x["puan"] >= ESIK_IZLE or x["yol"] for x in kk_) and sum(1 for x in hepsi if "defter_ham" in x) < 80:
                dd_ = defter_dengesi(b)
                for x in kk_: x["defter_ham"] = dd_; x["aday"]["defter"] = u_defter(dd_, x["yon"])[0]
                tv_ = turev_okx(b)   # türev adayı (OKX rubik): yalnız izlenen / yolu açılan coinlerde (istek sınırı)
                for x in kk_:
                    d1x = V["1h"] if x["yon"] > 0 else _ayna(V["1h"])
                    v_ = u_turev(tv_, d1x, x["yon"])[0]; x["aday"]["turev"] = None if v_ is None else round(v_, 3)
        except Exception as ex:
            log("masa", b, str(ex)[:100])
    adaylar.sort(key=lambda x: -x[0])
    for puan, k, tutar, L in adaylar:
        tum = S["acik"] + (S.get("bekleyen") or [])   # aynı turda birden çok aday: sınırlar her eklemeden sonra yeniden sayılır
        sid_ = (k.get("kaynak") or {}).get("id")
        def ned_(n):
            if sid_: NED[sid_] = n
        if any(p["kod"] == k["kod"] for p in tum) or len(tum) >= MAKS or S["nakit"] < tutar: ned_("limit: pozisyon sayısı / nakit (aynı turda)"); continue
        if sum(1 for p in tum if p["yon"] == k["yon"]) >= AYNI_YON: ned_(f"limit: aynı yönde en çok {AYNI_YON} (aynı turda)"); continue
        if kor_risk(tum, k["kod"], k["yon"], VERI)[0] > KOR_RISK_MAKS * RISK_USD: ned_("limit: korelasyonlu toplam risk (aynı turda)"); continue   # aynı turda eklenenlerle korelasyonlu risk yeniden
        px = OS.anlik_fiyat(k["kod"], "kripto", True)
        if not px: ned_("anlık fiyat yok"); continue
        st = px * (1 - k["yon"] * k["stop_yuzde"]); gir = px
        sg_ = k.get("kaynak")
        if sg_:   # strateji yolu: stratejinin stop FİYATI (testteki gibi), piyasadan giriş; stop geçildiyse girilmez
            st = sg_["stop"]
            if (px - st) * k["yon"] <= 0: ned_("stop geçilmiş (sinyal geç görüldü)"); continue
            t2, L2, _ = boyut(OS, abs(px - st) / px)
            if not t2: ned_("boyut / güvenli kaldıraç yok"); continue
            tutar, L = t2, L2
        if AYAR[1] == "geri" and not sg_:   # testte seçilen: stop mesafesinin %30'u kadar lehe limit giriş (4 saat geçerli); aynı dolar riskiyle yeniden boyut
            gir = px - 0.3 * (px - st)
            r2 = abs(gir - st) / gir; t2, L2, _ = boyut(OS, r2)
            if not t2: continue
            tutar, L = t2, L2
        p = {"id": f"{k['kod']}|{sz}", "kod": k["kod"], "ad": "Kripto vadeli masası", "yon": k["yon"], "giris": gir, "stop": st, "stop_guncel": st,
             "risk_yuzde": round(abs(gir - st) / gir, 5), "tutar": tutar, "kaldirac": L, "acilis": sz, "puan": puan, "uzman": k["uzman"], "gerekce": k["gerekce"], "gerekce_ters": 2,
             "risk_usd": round(tutar * L * (abs(gir - st) / gir + 2 * KOM), 2), "kalan": 1.0, "realize": 0.0, "cikis_modu": AYAR[2], "atr_px": k["atr_p"] * px,
             "aday": k.get("aday"), "karar": "çok güçlü" if puan >= ESIK_GUCLU else "güçlü" if puan >= ESIK_ISLEM else "teyitli", "yol": k.get("yol"), "olasilik": k.get("olasilik")}
        if sg_:
            p.update({"cikis_modu": "KAYNAK", "kaynak_id": sg_["id"], "kaynak_ad": sg_["ad"], "kaynak_kalan0": sg_.get("kalan", 1.0), "karar": "strateji",
                      "kapanis_stop": sg_.get("kapanis_stop", False), "hedef": sg_.get("hedef")})
            S.setdefault("kaynak_alinan", []).append(sg_["id"]); NED[sg_["id"]] = KO_ALINDI
        S["alinan"].append(p["id"])
        if AYAR[1] == "geri":
            p["son"] = (simdi + dt.timedelta(hours=4)).isoformat(timespec="minutes"); S.setdefault("bekleyen", []).append(p)
            log("LİMİT", k["kod"], "LONG" if k["yon"] > 0 else "SHORT", f"{gir:g}"); continue
        S["nakit"] -= tutar; S["acik"].append(p)
        log("AÇ", k["kod"], "LONG" if k["yon"] > 0 else "SHORT", puan, f"{L}x", tutar)
    try:   # tanı: testi geçen her taze strateji sinyalinin bu turdaki akıbeti (alınmadıysa neden) — günlükte görünür
        _poz = {p_.get("kaynak_id") for p_ in (S.get("acik") or []) + (S.get("kapali") or []) if p_.get("kaynak_id")}
        _alin = lambda i_: "alındı (masa pozisyonu)" if i_ in _poz else "gölgede (testi geçmedi / ileri test)"
        _ak = {}
        for (b_, y_), lst in STR.items():
            for sg in lst:
                n_ = NED.get(sg["id"]) or (_alin(sg["id"]) if sg["id"] in (S.get("kaynak_alinan") or []) else ("evren dışı (Binance vadeli yok / hacim < 1 milyon $ / veri eksik)" if b_ not in VERI or not (VERI.get(b_) or [None])[0] else "masa değerlendirmedi"))
                _ak.setdefault(("geçti" if sg["gecti"] else "ileri test") + " → " + _re.sub(r"[-+]?\d+([.,]\d+)?", "#", n_), []).append(f"{b_}{'+' if y_ > 0 else '-'}")
        log("strateji sinyali akıbeti:", {k_: v_[:6] for k_, v_ in sorted(_ak.items())})
        # madde 3 (test–canlı uyumu): akıbet sayaçları kalıcı — her sinyal kimliği bir kez sayılır (son nedeni); sağlık karnesinde görünür
        AKS = S.setdefault("akibet", {})
        for (b_, y_), lst in STR.items():
            for sg in lst:
                n_ = NED.get(sg["id"]) or (_alin(sg["id"]) if sg["id"] in (S.get("kaynak_alinan") or []) else "evren dışı / değerlendirilmedi")
                AKS[sg["id"]] = {"t": sz, "gecti": sg["gecti"], "neden": _re.sub(r"[-+]?\d+([.,]\d+)?", "#", n_)[:90]}
        if len(AKS) > 2000:
            for k_ in sorted(AKS, key=lambda k_: AKS[k_]["t"])[: len(AKS) - 2000]: AKS.pop(k_)
        oz_ = {}
        for e_ in AKS.values(): oz_.setdefault(("geçti" if e_["gecti"] else "ileri test") + " → " + e_["neden"], 0); oz_[("geçti" if e_["gecti"] else "ileri test") + " → " + e_["neden"]] += 1
        S["akibet_ozet"] = dict(sorted(oz_.items(), key=lambda z: -z[1]))
    except Exception as ex: log("akıbet günlüğü:", str(ex)[:80])
    try: karsi_olgu_guncelle(S, STR, KR, NED, simdi)
    except Exception as ex: log("karşı-olgu defteri:", str(ex)[:100])
    S["izleme"] = sorted(izleme, key=lambda x: -x["puan"])[:20]
    S["en_iyi"] = sorted(hepsi, key=lambda x: -x["puan"])[:10]; S["taranan"] = taranan
    log("taranan", taranan, "en iyi:", [(x["kod"], x["yon"], x["puan"]) for x in S["en_iyi"][:6]])
    S["rejim"] = u_rejim(btc4, btc4)
    S["kapali"] = S["kapali"][-500:]; S["alinan"] = S["alinan"][-800:]; S["kaynak_alinan"] = S.get("kaynak_alinan", [])[-800:]
    S["strateji_kaynak"] = {"zaman": sz, "taze_sinyal": sum(len(v) for v in STR.values()),
                            "gecen": sorted({z["ad"] for v in STR.values() for z in v if z["gecti"]}),
                            "ileri": sorted({z["ad"] for v in STR.values() for z in v if not z["gecti"]})}
    gun = sz[:10]; S["ozet"] = _ozet(S); oz = S["ozet"]["ozkaynak"]
    if S["egri"] and S["egri"][-1][0] == gun: S["egri"][-1] = [gun, oz]
    else: S["egri"].append([gun, oz])
    S["ozet"] = _ozet(S); S["ogrenme"] = ogrenme(S); S["zaman"] = sz
    try: S["kapilar"] = kapilar(S, al("gercek/binance.json") or {})   # uygulama kapıları buradan gösterir (tek kaynak)
    except BaseException as ex: log("kapılar:", type(ex).__name__)
    try: S["sok"] = sok_senaryosu(S)
    except Exception as ex: log("şok senaryosu:", str(ex)[:80])
    S["ayar"] = {"stop": AYAR[0], "giris": AYAR[1], "cikis": AYAR[2], "filtre": AYAR[3], "kaynak": "geçmiş test (görülmemiş dönemde üstünse)" if AY.get("gecerli") else "varsayılan"}
    S["kurallar"] = {"baslangic": 1000.0, "tutar": TUTAR_MAKS, "maks": MAKS, "kom": KOM, "vadeli": True, "agirlik": AGIRLIK,
                     "esik": {"islem": ESIK_ISLEM, "guclu": ESIK_GUCLU, "izleme": ESIK_IZLE},
                     "risk": f"stopta ≈{RISK_USD:g} $, mutlak {MUTLAK_USD:g} $; günlük zarar {GUNLUK_ZARAR_USD:g} $; haftalık zarar {HAFTALIK_ZARAR_USD:g} $; korelasyonlu toplam risk ≤ {KOR_RISK_MAKS * RISK_USD:g} $; art arda {ARD_KAYIP} kayıpta {MOLA_SAAT} saat mola",
                     "yonetim": ("1R'de stop başabaşa, sonra en iyi fiyattan 3 × ATR(1s) izleyen stop" if AYAR[2] == "AVIZE" else
                                 f"−{5 * RISK_USD / 8:g} $ + yapı bozuk → kapat · −{7 * RISK_USD / 8:g} $ + momentum ters → yarısı · +{5 * RISK_USD / 8:g} $ başabaş · "
                                 f"+{8 * RISK_USD / 8:g} $ %30 · +{10 * RISK_USD / 8:g} $ %30 + izleyen stop · +{20 * RISK_USD / 8:g} $ kalanın yarısı")
                                 + ("" if AYAR[2] == "ZAMAN48" else f" · {TUT_SAAT} saat dolunca masa yeniden değerlendirir: yine girerdiyse devam (4'er saat uzatılır), girmezse kapanır"),
                     "ayni_yon": AYNI_YON,
                     "durum": "ileri test (sanal): ağırlıklar geçmiş veri + canlı sonuçla doğrulanana dek sabit"}
    if simdi.hour % 4 == 0:
        try: ozellik_gunlugu(cikti, simdi, hepsi)
        except Exception as ex: log("özellik günlüğü yazılamadı:", str(ex)[:80])
    os.makedirs(os.path.join(cikti, "oto"), exist_ok=True)
    json.dump(S, open(os.path.join(cikti, "oto", f"{HESAP}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"),
              default=lambda x: x.item() if hasattr(x, "item") else str(x))
    log("masa: açık", len(S["acik"]), "izleme", len(S["izleme"]), "özet", S["ozet"])


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
