# -*- coding: utf-8 -*-
"""Kripto vadeli masasının GEÇMİŞ VERİ testi + çıkış kurallarının kıyası + öğrenen katman (Sabancı yöntemi).

1) Puan testi: 12 coinde son ~150 günde her 4 saatte bir masa (kv_masa.degerlendir) LONG ve SHORT puanlar (o ana kadarki mumlarla;
   geçmişi olmayan ek çıktılar — FiboAyna, günlük tarama, likidasyon, fonlama — boş kabul edilir, yani puan canlıdan biraz düşüktür).
   Her değerlendirme, sonraki 15 dakikalık açılışta girilmiş gibi 72 saat izlenir.
2) Çıkış kıyası (kullanıcının "stoptan önce kes" sorusu dahil), aynı girişlerle:
   - SABİT: stop · 2R'de yarısı + başabaş · 4R (ICT ortak çıkışı)
   - ERKEN_KES: fiyat −0,6R'ye değince kapat (stop beklenmez), sonrası SABİT
   - MOTOR: masanın dolar merdiveni R'ye çevrilmiş (stopta 8 $ = 1R): +0,625R başabaş, +1R %30, +1,25R %30 + 2×ATR izleyen stop, +2,5R kalanın yarısı
3) Öğrenen katman: her değerlendirmenin uzman puanları + bağlam (RSI, ADX, ATR %) → "işlem artıda kapanır mı" olasılığı.
   Taban oran (şans), çevrimiçi lojistik regresyon ve küçük sinir ağı (tanh, tek gizli katman) her örneği ÖNCE tahmin eder sonra öğrenir
   (prequential log loss). Kazanan, ikinci yarıda tabandan anlamlı iyiyse (eşli t ≥ 2) "geçti": masa bu olasılığı kullanabilir.
Maliyet: gidiş-dönüş %0,1 + %0,2 kayma payı (R'den düşülür). Çıktı: degerlendirme/kv_masa.json"""
import datetime as dt
import json
import math
import os
import sys
import time

import requests

import numpy as np
import pandas as pd

import kv_masa as M

COINLER = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "LTC", "SUI", "TRX",
           # 12.12.2026: evren genişletildi (farklı sektör / oynaklık: L1, L2, DeFi, meme, yapay zekâ)
           "DOT", "NEAR", "APT", "ARB", "OP", "INJ", "AAVE", "UNI", "FET", "WIF", "TIA", "SEI"]
COINLER = [c for c in os.environ.get("MASA_COIN", ",".join(COINLER)).split(",") if c]
GUN = int(os.environ.get("MASA_GUN", "600"))   # boğa + ayı dönemleri birlikte (yalnız düşüş döneminde öğrenmesin)
DSR_MASA = 0.95   # masanın çoklu deneme kapısı (ICT'deki gibi 0,95; dogrulama.DSR_MIN 0,50 tek başına zayıf: rastgele veride geçilebiliyor)
TUT = M.TUT_SAAT * 4   # 15 dakikalık mum: 72 saat (canlı masa da aynı sürede kapatır)
MAL = 0.001 + 0.002


def log(*a): print(*a, flush=True)


RASTGELE = os.environ.get("MASA_RASTGELE") == "1"   # sızıntı sınaması: gerçek veri yerine rastgele yürüyüş (öngörülemez)


def _rastgele_veri(baz, aralik, bas_ms):
    f = {"4h": "4h", "1h": "h", "15m": "15min", "1d": "D"}[aralik]; off = pd.tseries.frequencies.to_offset(f)
    son = pd.Timestamp.now("UTC").tz_localize(None).floor(f) - off
    n = int((son - pd.Timestamp(int(bas_ms), unit="ms")) / pd.Timedelta(seconds={"4h": 14400, "h": 3600, "15min": 900, "D": 86400}[f])) + 1
    rng = np.random.default_rng(abs(hash((baz, aralik))) % 2**32)
    i = pd.date_range(end=son, periods=n, freq=f); c = 50 * np.exp(rng.normal(0, 0.006 if f == "15min" else 0.012, n).cumsum()); o = np.r_[c[0], c[:-1]]
    s_ = 0.003 if f == "15min" else 0.006   # fitiller rastgele (sabit oranlı fitil yerel tepe / dip oluşturamaz: yapı uzmanları çalışmaz)
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * (1 + np.abs(rng.normal(0, s_, n))), "Low": np.minimum(o, c) * (1 - np.abs(rng.normal(0, s_, n))),
                         "Close": c, "Volume": rng.random(n) + 1, "TakerBuy": rng.random(n) * 0.5 + 0.5, "ct": 0.0}, index=i)


def rastgele_sinama():
    """Her testten önce: aynı kod RASTGELE YÜRÜYÜŞTE (öngörülemez fiyat) çalıştırılır. Burada öğrenen katman 'geçti' der ya da Binance yol
    kapısı açılırsa testte geleceği gören bir sızıntı var demektir → gerçek sonuç canlıda kullanılmaz (12.12.2026'da böyle bir sızıntı bulundu)."""
    import subprocess, tempfile, json as _j
    d = tempfile.mkdtemp()
    env = {**os.environ, "MASA_RASTGELE": "1", "MASA_COIN": "RA,RB,RC", "MASA_GUN": "120"}
    try:
        subprocess.run([sys.executable, os.path.abspath(__file__), d], env=env, check=True, timeout=1800, capture_output=True)
        J = _j.load(open(os.path.join(d, "degerlendirme", "kv_masa.json"))); O = J.get("ogrenen") or {}
        f = (O.get("filtre") or {}).get("ust_20") or {}
        gecti = O.get("karar") == "geçti" or M.yol_testi(f, True) or bool((J.get("ayar") or {}).get("gecerli"))
        return {"gecti_mi": bool(gecti), "ogrenen": O.get("karar"), "tabana_fark_t": O.get("tabana_fark_t"),
                "ust_20": {k: f.get(k) for k in ("n", "ort_R", "t_kume", "wf_arti")}, "ayar_gecerli": (J.get("ayar") or {}).get("gecerli")}
    except Exception as ex:
        return {"hata": str(ex)[:200]}


def veri(baz, aralik, bas_ms):
    if RASTGELE: return _rastgele_veri(baz, aralik, bas_ms)
    import bist_kripto as KR
    out, t = [], bas_ms
    for _ in range(80):
        r = KR._get(f"{KR.BINANCE}/klines", symbol=f"{baz}USDT", interval=aralik, startTime=int(t), limit=1000)
        if not r: break
        out += r; t = r[-1][0] + 1
        if len(r) < 1000: break
        time.sleep(0.05)
    if not out: return None
    d = pd.DataFrame(out).iloc[:, :10]; d.columns = ["t", "Open", "High", "Low", "Close", "Volume", "ct", "qv", "n", "TakerBuy"]
    d.index = pd.to_datetime(d["t"], unit="ms"); d = d[~d.index.duplicated()]
    return d[["Open", "High", "Low", "Close", "Volume", "TakerBuy", "ct"]].astype(float)


CIKIS_J, GIRIS_J = [None], [None]   # son benzetimin çıkış / giriş mumu (fonlama maliyeti için)
FON = {}   # baz → (zaman ms dizisi, oran dizisi): Binance vadeli fonlama geçmişi


PAKET = ("", "1000", "1M", "1000000")   # Binance vadeli paket sözleşmeleri: PEPE → 1000PEPEUSDT, BABYDOGE → 1MBABYDOGEUSDT


def fonlama_gecmis(baz, bas_ms):
    """Fonlama geçmişi; spot adıyla bulunamazsa paket sözleşme adlarıyla (1000PEPE…) denenir (oranlar çarpandan bağımsız)."""
    if RASTGELE: return None
    for on in PAKET:   # önce Binance (fapi / arşiv) bütün adlarla; arşive girmemiş son haftalar OKX'ten (öneksiz ad) eklenir
        F = _fonlama_gecmis(on + baz, bas_ms, okx=False)
        if F is not None:
            G = _okx_fonlama(baz, bas_ms, list(zip(F[0].tolist(), F[1].tolist())))
            return G if G is not None else F
    F = _okx_fonlama(baz, bas_ms, [])   # arşivsiz coin: yalnız OKX (yaklaşık son 3 ay)
    if F is None: log("fonlama geçmişi yok:", baz)
    return F


def _fonlama_gecmis(baz, bas_ms, okx=True):
    """Binance USDT-M fonlama uzlaşmaları (8 / 4 / 1 saatte bir). Kaynak sırası: fapi (ABD sunucularında kapalı) → Binance açık veri arşivi
    (data.binance.vision aylık CSV) + son ayların boşluğu için OKX geçmişi. Hiçbiri yoksa None (fonlama 0 sayılır; raporda listelenir)."""
    out = []
    try:
        t = int(bas_ms)
        for _ in range(20):
            r = requests.get("https://fapi.binance.com/fapi/v1/fundingRate", params={"symbol": f"{baz}USDT", "startTime": t, "limit": 1000}, timeout=20)
            if r.status_code != 200: break
            r = r.json()
            if not isinstance(r, list) or not r: break
            out += [(int(x["fundingTime"]), float(x["fundingRate"])) for x in r]; t = out[-1][0] + 1
            if len(r) < 1000: break
            time.sleep(0.1)
    except Exception: out = []
    if not out:   # açık veri arşivi: aylık zip (başlık: calc_time, funding_interval_hours, last_funding_rate)
        import io, zipfile
        ay = pd.Timestamp(int(bas_ms), unit="ms").to_period("M"); son = pd.Timestamp.utcnow().tz_localize(None).to_period("M")
        try:   # bu adla arşiv var mı (son tam ay): yoksa ayları tek tek denemeden OKX'e geç
            if requests.head(f"https://data.binance.vision/data/futures/um/monthly/fundingRate/{baz}USDT/{baz}USDT-fundingRate-{son - 1}.zip", timeout=15).status_code != 200: ay = son
        except Exception: pass
        while ay < son:
            try:
                r = requests.get(f"https://data.binance.vision/data/futures/um/monthly/fundingRate/{baz}USDT/{baz}USDT-fundingRate-{ay}.zip", timeout=30)
                if r.status_code == 200:
                    z = zipfile.ZipFile(io.BytesIO(r.content)); d = pd.read_csv(z.open(z.namelist()[0]))
                    out += [(int(a_), float(b_)) for a_, b_ in zip(d.iloc[:, 0], d.iloc[:, -1])]
            except Exception: pass
            ay += 1
        if okx: out = _okx_fonlama(baz, bas_ms, out)
    if not out: return None
    out = sorted(set(out))
    return np.array([a_ for a_, _ in out], dtype=np.int64), np.array([b_ for _, b_ in out], float)


def _okx_fonlama(baz, bas_ms, out):
    """Arşivde olmayan son günler (ya da arşivsiz coin): OKX fonlama geçmişi (yaklaşık son 3 ay). baz paket öneki olmadan (PEPE-USDT-SWAP)."""
    if True:   # baz paket öneksiz verilir (yalnız fonlama_gecmis çağırır)
        try:
            sonm = max((a_ for a_, _ in out), default=int(bas_ms)); after = None
            for _ in range(10):
                p = {"instId": f"{baz}-USDT-SWAP", "limit": 100}
                if after: p["after"] = after
                d = requests.get("https://www.okx.com/api/v5/public/funding-rate-history", params=p, timeout=15).json().get("data") or []
                if not d: break
                out += [(int(x["fundingTime"]), float(x.get("realizedRate") or x["fundingRate"])) for x in d if int(x["fundingTime"]) > sonm]
                after = d[-1]["fundingTime"]
                if int(after) <= sonm: break
                time.sleep(0.1)
        except Exception: pass
    if not out: return None
    out = sorted(set(out))
    return np.array([a_ for a_, _ in out], dtype=np.int64), np.array([b_ for _, b_ in out], float)


TUREV = {}   # baz → tablo (oi, taker, ls; 5 dk): Binance açık veri arşivi "metrics"


def turev_gecmis(baz, bas_ms):
    """Vadeli piyasa metrics geçmişi; spot adıyla yoksa paket sözleşme adlarıyla (oranlar ve USD açık pozisyon çarpandan bağımsız)."""
    if RASTGELE: return None
    for on in PAKET:
        T_ = _turev_gecmis(on + baz, bas_ms)
        if T_ is not None: return T_
    log("türev geçmişi yok:", baz); return None


def _turev_gecmis(baz, bas_ms):
    """Binance USDT-M günlük metrics arşivi (5 dk: sum_open_interest_value, sum_taker_long_short_vol_ratio, count_long_short_ratio) →
    tablo (oi, taker, ls) saatlik örneklenmiş; alınamazsa None. Canlıda aynı ölçümler OKX rubik'ten (kv_masa.turev_okx)."""
    if RASTGELE: return None
    import io, zipfile
    from concurrent.futures import ThreadPoolExecutor
    gunler = pd.date_range(pd.Timestamp(int(bas_ms), unit="ms").normalize(), pd.Timestamp.now("UTC").tz_localize(None).normalize() - pd.Timedelta(days=1))
    def bir(g):
        try:
            r = requests.get(f"https://data.binance.vision/data/futures/um/daily/metrics/{baz}USDT/{baz}USDT-metrics-{g:%Y-%m-%d}.zip", timeout=30)
            if r.status_code != 200: return None
            z = zipfile.ZipFile(io.BytesIO(r.content)); return pd.read_csv(z.open(z.namelist()[0]))
        except Exception:
            return None
    if bir(gunler[-1]) is None and bir(gunler[-3]) is None: return None   # bu adla arşiv yok: 600 günü tek tek denemeden geç
    with ThreadPoolExecutor(12) as ex: P = [x for x in ex.map(bir, gunler) if x is not None and len(x)]
    if not P: return None
    d = pd.concat(P); d["t"] = pd.to_datetime(d["create_time"])
    d = d.set_index("t").sort_index()
    out = pd.DataFrame({"oi": pd.to_numeric(d["sum_open_interest_value"], errors="coerce"), "taker": pd.to_numeric(d["sum_taker_long_short_vol_ratio"], errors="coerce"),
                        "ls": pd.to_numeric(d["count_long_short_ratio"], errors="coerce")}).dropna()
    out = out[~out.index.duplicated()].resample("1h").last().dropna()   # canlıdaki OKX saatlik ile aynı sıklık
    log("türev", baz, len(out), "saat")
    return out


FIBO = {}   # baz → {gün (tamamlanmış): (fv, ws)} — FiboAyna'nın o güne kadarki günlük mumlarla durumu


def _fibo_moduller():
    """Kullanıcının FiboAyna modülleri (şifreli paket; kod / kural DEĞİŞMEZ, yalnız çağrılır). Yoksa None. Kod hiçbir kayda yazılmaz."""
    try:
        import fibo_tarama as FT, fibo_formasyon as FM, fibo_cekirdek as F
        return FT, FM, F
    except Exception:
        pass
    try:
        if os.environ.get("FIBO_YEREL"): sys.path.insert(0, os.environ["FIBO_YEREL"])
        elif os.environ.get("FIBO_ANAHTAR"):
            import fibo_yukle; fibo_yukle.ac()
        else: return None
        import fibo_tarama as FT, fibo_formasyon as FM, fibo_cekirdek as F
        return FT, FM, F
    except Exception as ex:
        log("FiboAyna modülleri açılamadı:", type(ex).__name__); return None


def _fibo_is(arg):
    """Süreç havuzu için: bir coinin günlük FiboAyna durumları (kendi 1 saatlik verisiyle)."""
    b, bas = arg
    try: return fibo_gunluk(b, veri(b, "1h", bas), bas)
    except Exception as ex: log("FiboAyna", b, str(ex)[:80]); return None


def fibo_gunluk(baz, V1, bas_ms):
    """Her TAMAMLANMIŞ gün için FiboAyna durumu (canlı günlük taramadaki alanlarla aynı): Boğa Çizgisi, bulut, VIDYA tablosu (günlük /
    haftalık / aylık), yapı tipi, PDA-1 / PDA-2, stop, formasyon; özel WaveTrend ve Stokastik RSI. Yalnız o güne kadarki mumlar (ileriye bakmaz)."""
    Mo = _fibo_moduller()
    if Mo is None or V1 is None: return None
    FT, FM, F = Mo
    # canlı günlük tarama FiboAyna'yı uzun geçmişle hesaplar (aylık VIDYA, yapı 474 mum): testte de ≈5,5 yıllık günlük mum
    D = veri(baz, "1d", int(bas_ms) - 2000 * 86400 * 1000)
    if D is None or len(D) < 150: return None
    D = D[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    if len(D) and D.index[-1] + pd.Timedelta(days=1) > V1.index[-1] + pd.Timedelta(hours=1): D = D.iloc[:-1]   # son gün tamamlanmamış
    out = {}; hata = 0; ilk = int(np.searchsorted(D.index.values, np.datetime64(pd.Timestamp(int(bas_ms), unit="ms"))))
    for k in range(max(120, ilk - 1), len(D)):   # yalnız test dönemi (ve öncesindeki gün)
        df = D.iloc[max(0, k - 899):k + 1]
        try:
            b = FT.bugun(df, True); y = b.get("yapi") or {}
            fv = {"boga": b.get("boga"), "bd": (b.get("bulut") or {}).get("durum"),
                  "ho": {"g": list((b.get("vidya_gunluk") or {}).values()), "h": list((b.get("vidya_haftalik") or {}).values()),
                         "a": list((b.get("vidya_aylik") or {}).values())},
                  "tip": y.get("tip"), "p1": y.get("pda1"), "p2": y.get("pda2"), "stop": y.get("stop")}
            d6 = df.iloc[-600:]
            fm = FM.formasyon(d6["High"].values, d6["Low"].values, d6["Close"].values, d6["Volume"].values, [str(x)[:10] for x in d6.index], fmt=str)
            if fm: fv["fm"] = {"ad": fm.get("ad"), "yukselis": fm.get("yukselis"), "basarisiz": fm.get("basarisiz")}
            h_, l_, c_ = (df[x].to_numpy(float) for x in ("High", "Low", "Close"))
            w1, w2 = F.wavetrend(h_, l_, c_); sk, sd_ = F.stoch_rsi(c_)
            ws = {"wt1": float(np.asarray(w1)[-1]), "wt2": float(np.asarray(w2)[-1]), "srK": float(np.asarray(sk)[-1]), "srD": float(np.asarray(sd_)[-1])}
            out[D.index[k]] = (fv, ws)
        except Exception:
            hata += 1
    log("FiboAyna", baz, len(out), "gün", f"({hata} hata)" if hata else "")
    return out or None


def fon_R(baz, t15, gi, gj, yon, sy):
    """(giriş, çıkış] arasındaki fonlama uzlaşmalarının R cinsinden maliyeti: Σ oran × yön / stop% (artı oran uzunu öder)."""
    F = FON.get(baz)
    if F is None or gj is None or sy <= 0: return 0.0
    a = int(np.datetime64(t15[gi], "ms").astype(np.int64)); b = int(np.datetime64(t15[min(gj, len(t15) - 1)], "ms").astype(np.int64)) + 15 * 60_000
    m = (F[0] > a) & (F[0] <= b)
    return float(F[1][m].sum()) * yon / sy


def cikis(o, h, l, c, gi, E, risk, yon, kural, atr1=None):
    """Uzun/kısa (yon) işlemin R'si (brüt), 15 dakikalık mumlarla. risk: fiyat birimi."""
    n = min(len(o), gi + TUT); S = E - yon * risk; kalan, rg, korundu, iz = 1.0, 0.0, False, None
    yarim = tp1 = tp2 = tp3 = False
    R = lambda px: (px - E) * yon / risk
    for j in range(gi, n):
        lo, hi = (l[j], h[j]) if yon > 0 else (h[j], l[j])
        kot = R(lo); iyi = R(hi)
        st = S if not korundu else E
        if iz is not None and (iz - st) * yon > 0: st = iz
        if kural == "ERKEN_KES" and not yarim and kot <= -0.6: CIKIS_J[0] = j; return rg + kalan * -0.6
        if (lo - st) * yon <= 0:
            px = st if (o[j] - st) * yon > 0 or j == gi else o[j]
            CIKIS_J[0] = j; return rg + kalan * R(px)
        if kural in ("SABIT", "ERKEN_KES"):
            if not yarim and iyi >= 2: yarim = True; rg += 0.5 * 2; kalan = 0.5; korundu = True
            if yarim and iyi >= 4: CIKIS_J[0] = j; return rg + kalan * 4
        else:   # MOTOR (dolar merdiveni R'ye çevrilmiş: 8 $ = 1R)
            if not korundu and iyi >= 0.625: korundu = True
            if not tp1 and iyi >= 1.0: tp1 = True; p = kalan * 0.3; rg += p * 1.0; kalan -= p
            if not tp2 and iyi >= 1.25:
                tp2 = True; p = kalan * 0.3; rg += p * 1.25; kalan -= p
            if tp2 and atr1 is not None:
                yeni = c[j] - yon * 2 * atr1
                if iz is None or (yeni - iz) * yon > 0: iz = yeni
            if not tp3 and iyi >= 2.5: tp3 = True; p = kalan * 0.5; rg += p * 2.5; kalan -= p
    CIKIS_J[0] = n - 1; return rg + kalan * R(c[n - 1])


# ------------------------------------------------------------------ öğrenen katman
def ogren(X, y, zaman, cozum=None):
    """Prequential (önce tahmin, sonra öğren) yarış: taban oran, çevrimiçi lojistik, küçük sinir ağı. → özet + kazananın ağırlıkları.
    12.12.2026 SIZINTI DÜZELTMESİ: bir işlemin sonucu (etiket) ancak işlem kapanınca bilinir (en çok TUT_SAAT). Eskiden etiket HEMEN
    öğreniliyordu: aynı saatte 24 coin değerlendirildiği için model A coininin önümüzdeki 72 saatini öğrenip B coinini tahmin ediyordu
    (kripto birlikte hareket eder → geleceği görmek). Rastgele yürüyüşte bile en iyi %20 +0,35R çıkıyordu. Şimdi etiket, karar anından
    TUT_SAAT + 4 saat sonra (kesin kapanmış) öğrenilir; tahminler yalnız o ana kadar kapanmış işlemlerden öğrenilmiş modelle yapılır."""
    tz = pd.to_datetime(pd.Series(list(zaman))).to_numpy(); gec = np.timedelta64(int(M.TUT_SAAT + 4), "h")
    # cozum: her işlemin GERÇEK kapanış zamanı (verilirse; ör. günlerce süren ICT işlemleri) — etiket ancak o andan sonra öğrenilir
    tc = pd.to_datetime(pd.Series(list(cozum))).to_numpy() if cozum is not None else tz + gec
    n, k = X.shape; mu, sd = X[: max(50, n // 5)].mean(0), X[: max(50, n // 5)].std(0) + 1e-9
    Z = np.clip((X - mu) / sd, -5, 5)
    eps = 1e-6; L = {"taban": np.zeros(n), "lojistik": np.zeros(n), "sinir_agi": np.zeros(n), "lojistik_l2": np.zeros(n)}
    # 12.12.2026: tek geçişli (SGD) lojistik düzenlemesiz ve gürültüde savruluyor (sızıntısız formasyon testinde tabandan anlamlı KÖTÜ).
    # Rakip: sonucu belli olmuş BÜTÜN işlemlerle aralıklarla baştan eğitilen L2 düzenlemeli lojistik (aynı sızıntı kuralı).
    from sklearn.linear_model import LogisticRegression
    w3 = None; son_fit = -10 ** 9; R_ = max(200, n // 40); PR1 = np.zeros(n); PR3 = np.zeros(n)
    def fit3(m_):
        if m_ < 200 or not (0 < y[:m_].mean() < 1): return None
        lr_ = LogisticRegression(C=0.1, max_iter=300).fit(Z[:m_], y[:m_]); return np.r_[lr_.intercept_, lr_.coef_[0]]
    a, b_ = 1.0, 1.0                                         # taban: Beta(1,1) sayaç
    w = np.zeros(k + 1); lr = 0.02
    rng = np.random.default_rng(7); H = 6; W1 = rng.normal(0, 0.3, (H, k + 1)); W2 = rng.normal(0, 0.3, H + 1); lr2 = 0.01
    sig = lambda z: 1 / (1 + math.exp(-max(-30, min(30, z))))
    PR = np.zeros(n); q = 0
    def ogret(j):   # j. işlemin (kapanmış) sonucunu öğren
        nonlocal a, b_, w, W1, W2
        x = np.r_[1.0, Z[j]]; t = y[j]
        p1 = sig(float(w @ x)); hdn = np.tanh(W1 @ x); hx = np.r_[1.0, hdn]; p2 = sig(float(W2 @ hx))
        a += t; b_ += 1 - t
        w = w + lr * (t - p1) * x
        g2 = (t - p2); W2n = W2 + lr2 * g2 * hx; W1 = W1 + lr2 * np.outer(g2 * W2[1:] * (1 - hdn ** 2), x); W2 = W2n
    for i in range(n):
        while q < i and tc[q] <= tz[i]: ogret(q); q += 1   # yalnız kapanmış işlemler (sıra: karar zamanı; kapanışı geç olan bekletir)
        if q - son_fit >= R_:
            w3_ = fit3(q)
            if w3_ is not None: w3 = w3_; son_fit = q
        x = np.r_[1.0, Z[i]]; t = y[i]
        p0 = a / (a + b_); p1 = sig(float(w @ x)); PR1[i] = p1
        hdn = np.tanh(W1 @ x); hx = np.r_[1.0, hdn]; p2 = sig(float(W2 @ hx))
        p3 = sig(float(w3 @ x)) if w3 is not None else p0; PR3[i] = p3
        for ad, p in (("taban", p0), ("lojistik", p1), ("sinir_agi", p2), ("lojistik_l2", p3)):
            p = min(1 - eps, max(eps, p)); L[ad][i] = -(t * math.log(p) + (1 - t) * math.log(1 - p))
    while q < n: ogret(q); q += 1   # canlı model: bütün kapanmış işlemlerle
    w3_son = fit3(n)
    yari = n // 2; out = {"ornek": int(n), "artı_oran": round(float(y.mean()), 3)}
    for ad, v in L.items(): out[ad] = {"log_loss": round(float(v.mean()), 4), "ikinci_yari": round(float(v[yari:].mean()), 4)}
    # kazanan canlıda kullanılabilen iki lojistikten (sinir ağı yalnız rapor: canlı ağırlık biçimi yok; milimetrik farkla zayıf modele düşmesin)
    kaz = min(("lojistik", "lojistik_l2"), key=lambda m: L[m][yari:].mean())
    PR = PR3 if kaz == "lojistik_l2" else PR1   # süzgeç / dilimler kazananın olasılığıyla
    fark = L["taban"][yari:] - L[kaz][yari:]
    t = _t_kume(fark, list(zaman)[yari:]) or 0.0   # örtüşen işlemler bağımsız değil → haftaya göre kümelenmiş t
    out.update({"kazanan": kaz, "tabana_fark_t": round(t, 2), "karar": "geçti" if t >= 2 and fark.mean() > 0 else "kaldı",
                "olcek": {"mu": mu.round(6).tolist(), "sd": sd.round(6).tolist()},
                "lojistik_w": (w3_son if kaz == "lojistik_l2" and w3_son is not None else w).round(5).tolist()})
    out["sizintisiz"] = True   # etiket ancak işlem kapanınca öğrenildi (canlı yalnız bunu kullanır)
    out["_p"] = PR
    return out


DIZI = {}


def sim(o, h, l, c, gi, yon, E0, risk, giris, cik, atr1):
    """Değişken giriş / çıkış ile tek işlemin R'si (kendi riskine göre, maliyetsiz). giris: piyasa | geri (stop mesafesinin %30'u lehe limit,
    4 saat içinde dolmazsa işlem yok → None). cik: SABIT | MOTOR | AVIZE (1R'de başabaş, sonra 3×ATR izleyen) | ZAMAN48 (motor, 48 saat sınırı)."""
    S = E0 - yon * risk; E = E0; bas = gi
    if giris == "geri":
        lim = E0 - yon * 0.3 * risk; bas = None
        for j in range(gi, min(len(o), gi + 16)):
            if (l[j] <= lim) if yon > 0 else (h[j] >= lim): bas = j; E = lim; break
            if (l[j] <= S) if yon > 0 else (h[j] >= S): return None
        if bas is None: return None
    GIRIS_J[0] = bas
    rk = abs(E - S)
    if cik in ("SABIT", "MOTOR"): return cikis(o, h, l, c, bas, E, rk, yon, cik, atr1)
    if cik == "ZAMAN48":
        o2, h2, l2, c2 = o[:bas + 192], h[:bas + 192], l[:bas + 192], c[:bas + 192]
        return cikis(o2, h2, l2, c2, bas, E, rk, yon, "MOTOR", atr1)
    n = min(len(o), bas + TUT); st = S; tepe = None
    for j in range(bas, n):
        lo, hi = (l[j], h[j]) if yon > 0 else (h[j], l[j])
        if (lo - st) * yon <= 0:
            px = st if (o[j] - st) * yon > 0 or j == bas else o[j]; CIKIS_J[0] = j; return (px - E) * yon / rk
        if (hi - E) * yon >= rk:
            tepe = hi if tepe is None or (hi - tepe) * yon > 0 else tepe
            if (E - st) * yon > 0: st = E   # canlı masa ile aynı (12.12.2026): 1R görülünce stop başabaşa
        if tepe is not None:
            yeni = tepe - yon * 3 * atr1
            if (yeni - st) * yon > 0: st = yeni
    CIKIS_J[0] = n - 1; return (c[n - 1] - E) * yon / rk


def ayar_arastir(K, PR):
    """Stop × giriş × çıkış × sert piyasa filtresi: öğrenen katmanın en iyi %30'luk dilimindeki işlemlerde. Zamanın ilk 2/3'ünde en iyi
    ayar seçilir, son 1/3'te (görülmemiş) varsayılanla kıyaslanır. Masa ancak görülmemiş dilimde de daha iyiyse bu ayarı kullanır."""
    esik = float(np.quantile(PR, 0.7)); I = [i for i in range(len(K)) if PR[i] >= esik and K[i]["kod"] in DIZI]
    son = {}; I2 = []   # aynı coin × yönde en az 12 saat ara (örtüşen işlemleri seyrelt; süre de kısalır)
    for i in sorted(I, key=lambda i: K[i]["t"]):
        a_ = (K[i]["kod"], K[i]["yon"]); t_ = pd.Timestamp(K[i]["t"])
        if a_ in son and (t_ - son[a_]).total_seconds() < 12 * 3600: continue
        son[a_] = t_; I2.append(i)
    I = I2
    if len(I) < 200: return {"not": "yetersiz örnek"}
    zs = sorted(K[i]["t"] for i in I); kes = zs[int(len(zs) * 2 / 3)]
    SONUC, SR_ = {}, {}
    for stp in ("yapi", "atr15", "atr2", "yapi_genis"):
        for gr in ("piyasa", "geri"):
            for ck in ("MOTOR", "SABIT", "AVIZE", "ZAMAN48"):
                for flt in (False, True):
                    a, b, ta, tb = [], [], [], []
                    for i in I:
                        x = K[i]
                        if flt and x["sert"]: continue
                        E = x["E"]; atr = x["atr1"]
                        sy = {"yapi": x["stop"], "atr15": max(1.5 * atr / E, 0.006), "atr2": max(2 * atr / E, 0.008), "yapi_genis": x["stop"] + 0.5 * atr / E}[stp]
                        o, h, l, c, t15 = DIZI[x["kod"]]
                        CIKIS_J[0] = None; GIRIS_J[0] = x["gi"]
                        r = sim(o, h, l, c, x["gi"], x["yon"], E, E * sy, gr, ck, atr)
                        if r is None: continue
                        sy_ = sy * (0.7 if gr == "geri" else 1.0)
                        r -= MAL / sy_ + fon_R(x["kod"], t15, GIRIS_J[0], CIKIS_J[0], x["yon"], sy_)   # 12.12.2026: geri girişte R birimi 0,7 × stop → maliyet R'de %43 daha büyük
                        (a if x["t"] < kes else b).append(r); (ta if x["t"] < kes else tb).append(x["t"])
                    if len(a) >= 80 and len(b) >= 40:
                        SONUC[f"{stp}|{gr}|{ck}|{'filtre' if flt else 'hepsi'}"] = {"egitim": ist_(a), "sinama": {**ist_(b), "t_kume": _t_kume(b, tb)}}
                        SR_[f"{stp}|{gr}|{ck}|{'filtre' if flt else 'hepsi'}"] = (float(np.mean(a) / np.std(a, ddof=1)) if len(a) > 2 and np.std(a) > 0 else 0.0, b, tb)
    if not SONUC: return {"not": "sonuç yok"}
    en = max(SONUC, key=lambda k: SONUC[k]["egitim"]["ort_R"]); vars_ = "yapi|piyasa|MOTOR|hepsi"
    # 12.12.2026 çoklu deneme düzeltmesi (FiboAyna fabrikasındaki DSR): 64 kombinasyonun en iyisi seçildi → seçilenin sınama işlemlerinin
    # Sharpe'ı, 64 denemenin şansla ulaşacağı Sharpe'ı (eğitimdeki dağılımdan) aşmalı; örnek sayısı haftaya göre etkin sayı
    import dogrulama as DG
    srs = [v[0] for v in SR_.values()]; _, b_en, tb_en = SR_[en]
    dsr_en = DG.dsr(b_en, float(np.var(srs)) if len(srs) > 2 else 0.0, len(SR_), tarih=tb_en)[0] if len(b_en) >= 10 else None
    return {"esik_p": round(esik, 4), "kesim": kes, "en_iyi": en, "en_iyi_sonuc": SONUC[en], "varsayilan": vars_, "varsayilan_sonuc": SONUC.get(vars_),
            "ilk10": sorted(((k, v["egitim"]["ort_R"], v["sinama"]["ort_R"]) for k, v in SONUC.items()), key=lambda z: -z[1])[:10],
            "dsr": None if dsr_en is None else round(dsr_en, 3), "deneme": len(SR_),
            "gecerli": bool(SONUC[en]["sinama"]["ort_R"] > (SONUC.get(vars_) or {"sinama": {"ort_R": -9}})["sinama"]["ort_R"] and SONUC[en]["sinama"]["ort_R"] > 0
                            and (SONUC[en]["sinama"].get("t_kume") or 0) >= 2 and (dsr_en or 0) >= DSR_MASA)}


def agirlik_arastir(K):
    """Uzman ağırlıklarının geçmiş veriden yeniden ayarı (örnek dışı doğrulamalı).
    İlk yarı: her uzmanın ham puanı (0–1) yüksekken (> 0,5) ve düşükken MOTOR çıkışlı R farkı, haftaya göre kümelenmiş t ile.
    Fark artı ve t ≥ 2 → ağırlık ×1,5; eksi ve t ≤ −2 → ×0,5; aksi halde ya da testte verisi olmayan uzman (puanı hiç değişmiyor:
    formasyon / momentum / hacim canlı çıktılara dayanıyor) → aynı. Toplam yine 100.
    Kabul (ikinci yarı, görülmemiş): yeni puanın R ile sıra ilişkisi (Spearman) eskisinden yüksek VE yeni puanın en iyi %20'sinin ortalama R'si
    eskisinin en iyi %20'sinden yüksek. Değilse başlangıç ağırlıkları kalır."""
    W0 = M.AGIRLIK0; yari = len(K) // 2; A, B = K[:yari], K[yari:]
    ham = lambda x, u: x["uz"][u] / W0[u]
    def fark(L, u):
        v = np.array([ham(x, u) for x in L]); R = np.array([x["R"]["MOTOR"] for x in L])
        if v.std() == 0 or (v > 0.5).sum() < 100 or (v <= 0.5).sum() < 100: return None, None
        d = R[v > 0.5].mean() - R[v <= 0.5].mean()
        z = pd.Series(np.where(v > 0.5, R - R[v > 0.5].mean(), 0.0) / max(1, (v > 0.5).sum()) - np.where(v <= 0.5, R - R[v <= 0.5].mean(), 0.0) / max(1, (v <= 0.5).sum()))
        g = z.groupby(pd.Index([_kume(x["t"]) for x in L])).sum().to_numpy(); se = math.sqrt(float((g ** 2).sum()))
        return float(d), (float(d / se) if se > 0 else 0.0)
    carp, ayr = {}, {}
    for u in W0:
        d, t_ = fark(A, u); ayr[u] = {"fark_R": None if d is None else round(d, 3), "t": None if t_ is None else round(t_, 2)}
        carp[u] = 1.0 if t_ is None else 1.5 if (d > 0 and t_ >= 2) else 0.5 if (d < 0 and t_ <= -2) else 1.0
    ham_w = {u: W0[u] * carp[u] for u in W0}; s_ = sum(ham_w.values())
    W1 = {u: round(100 * v / s_, 1) for u, v in ham_w.items()}
    def puan(L, W): return np.array([sum(W[u] * ham(x, u) for u in W) for x in L])
    R2 = np.array([x["R"]["MOTOR"] for x in B]); p0, p1 = puan(B, W0), puan(B, W1)
    sp0, sp1 = float(pd.Series(p0).corr(pd.Series(R2), method="spearman")), float(pd.Series(p1).corr(pd.Series(R2), method="spearman"))
    u0, u1 = float(R2[p0 >= np.quantile(p0, 0.8)].mean()), float(R2[p1 >= np.quantile(p1, 0.8)].mean())
    degisti = any(c != 1.0 for c in carp.values())
    gecerli = bool(degisti and sp1 > sp0 and u1 > u0)
    return {"gecerli": gecerli, "eski": W0, "yeni": W1 if gecerli else W0, "onerilen": W1, "ilk_yari": ayr,
            "ikinci_yari": {"spearman_eski": round(sp0, 4), "spearman_yeni": round(sp1, 4), "ust20_R_eski": round(u0, 3), "ust20_R_yeni": round(u1, 3)},
            "neden": None if gecerli else ("hiçbir uzmanın ilk yarıda anlamlı farkı yok" if not degisti else "görülmemiş ikinci yarıda eskisinden iyi değil")}


def _kume(t_):
    """Güvenilirlik (t) kümesi: ISO HAFTA. İşlemler 72 saate kadar açık kalır ve 4 saatte bir değerlendirilir → ardışık günlerin işlemleri
    aynı fiyat hareketini paylaşır. 12.12.2026'ya dek küme GÜNdü: günler arası bağımlılık görülmüyor, t şişiyordu (rastgele veride t ≈ 2,9)."""
    return pd.Timestamp(str(t_)[:10]).strftime("%G-%V")


def _t_kume(v, tl):
    """Ortalama / haftaya göre kümelenmiş standart hata (küme sayısı < 8 ise None)."""
    v = np.asarray(v, float)
    if len(v) < 3: return None
    g = pd.Series(v - v.mean()).groupby(pd.Index([_kume(x) for x in tl])).sum()
    if len(g) < 8: return None
    G = len(g); se = math.sqrt(float((g.to_numpy() ** 2).sum()) * G / (G - 1)) / len(v)   # az kümede standart hata küçük çıkar: G/(G−1) düzeltmesi
    return round(float(v.mean() / se), 2) if se > 0 else None


def _ust20(PR, Rm, T, yari, q=0.8):
    """İkinci (görülmemiş) yarıda olasılığın en iyi %20'si: ort. R, işlem sayısı, haftaya göre kümelenmiş t."""
    P2, R2, T2 = PR[yari:], Rm[yari:], T[yari:]
    m = P2 >= np.quantile(P2, q); v = R2[m]
    if len(v) < 30: return {"n": int(len(v)), "ort_R": None, "t_kume": None}
    return {"n": int(len(v)), "ort_R": round(float(v.mean()), 3), "t_kume": _t_kume(v, T2[m])}


def uzman_karnesi(K, X, y, PR):
    """Her uzmanın GERÇEK katkısı (ablasyon): o uzmanın özelliği çıkarılıp öğrenen katman yeniden eğitilir; görülmemiş ikinci yarıda
    en iyi %20'nin ort. R'si ne kadar düşüyor (katki_R = tam − çıkarılmış). Ayrıca tek başına gücü: yalnız o uzmanın puanına göre
    en iyi %20'nin R'si ve puan–R sıra ilişkisi. Verisi testte olmayan uzman (puanı hiç değişmiyor) "ölçülemez" diye işaretlenir.
    Karar: katki_R ≤ 0 → "yeniden tasarım" (ağırlığı düşürülmez; uzman yeniden kurulur ve yeni hali bu testten geçmelidir)."""
    yari = len(K) // 2; Rm = np.array([x["R"]["MOTOR"] for x in K]); T = np.array([x["t"] for x in K])
    tam = _ust20(PR, Rm, T, yari); out = {"tam": tam, "uzman": {}}
    # gürültü payı: en iyi %20'nin ortalamasının (haftaya göre kümelenmiş) standart hatası; bunun altındaki fark ayırt edilemez
    se_ = abs(tam["ort_R"] / tam["t_kume"]) if tam.get("ort_R") is not None and tam.get("t_kume") else None; out["gurultu_R"] = None if se_ is None else round(se_, 3)
    esik_ = max(0.02, se_ or 0.02)
    for j, u in enumerate(M.AGIRLIK0):
        v = X[:, j]
        if np.std(v) < 1e-9: out["uzman"][u] = {"durum": "ölçülemez (testte verisi yok)"}; continue
        og = ogren(np.delete(X, j, axis=1), y, T); P_ = og.pop("_p")
        cik = _ust20(P_, Rm, T, yari); tek = _ust20(v, Rm, T, yari)
        sp = float(pd.Series(v[yari:]).corr(pd.Series(Rm[yari:]), method="spearman"))
        k_ = None if tam["ort_R"] is None or cik["ort_R"] is None else round(tam["ort_R"] - cik["ort_R"], 3)
        out["uzman"][u] = {"katki_R": k_, "cikarilinca": cik, "tek_R": tek["ort_R"], "tek_t": tek["t_kume"], "spearman": round(sp, 4),
                           # 12.12.2026: rastgele veride de "güçlü / zayıf" çıkıyordu → güçlü: katkı gürültü payının üstünde; zayıf: katkı yok VE tek başına da
                           # sinyali yok (tek_t < 1); arası sınırda (yeniden tasarım kararı için yeterli kanıt yok)
                           "durum": "ölçülemez (örnek az)" if k_ is None else "güçlü" if k_ >= esik_ else
                                    "zayıf: yeniden tasarım" if k_ <= 0 and (tek["t_kume"] is None or tek["t_kume"] < 1) else "sınırda"}
    return out


def aday_karnesi(K, X, y, PR):
    """Aday uzmanlar (kayıt modu: göreli güç, sıkışma; prim / emir defterinin geçmişi yok): tek başına güç ve öğrenen katmana EKLENİNCE
    görülmemiş ikinci yarıda en iyi %20'nin ort. R'si ne kadar artıyor. Puana alınma ölçütü: katki_R ≥ +0,02 ve t_kume ≥ 2,5."""
    yari = len(K) // 2; Rm = np.array([x["R"]["MOTOR"] for x in K]); T = np.array([x["t"] for x in K])
    tam = _ust20(PR, Rm, T, yari); out = {"taban": tam}; VV = {}
    se_ = abs(tam["ort_R"] / tam["t_kume"]) if tam.get("ort_R") is not None and tam.get("t_kume") else None; esik_ = max(0.02, se_ or 0.02)
    for a in M.ADAY:
        v = np.array([((x.get("aday") or {}).get(a)) if (x.get("aday") or {}).get(a) is not None else np.nan for x in K], float)
        if np.isnan(v).mean() > 0.5 or np.nanstd(v) < 1e-9: out[a] = {"durum": "ölçülemez (geçmiş verisi yok: canlı kayıtla sınanacak)"}; continue
        v = np.nan_to_num(v, nan=float(np.nanmean(v)))
        og = ogren(np.c_[X, v], y, T); P_ = og.pop("_p"); ek_ = _ust20(P_, Rm, T, yari); tek = _ust20(v, Rm, T, yari)
        k_ = None if tam["ort_R"] is None or ek_["ort_R"] is None else round(ek_["ort_R"] - tam["ort_R"], 3)
        out[a] = {"katki_R": k_, "eklenince": ek_, "tek_R": tek["ort_R"], "tek_t": tek["t_kume"],
                  "karar": "ölçülemez (örnek az)" if k_ is None else "puana alınabilir" if k_ >= esik_ and (ek_["t_kume"] or 0) >= 2.5 else "kayıtta kalır"}
        e2 = float(np.quantile(P_[yari:], 0.8)); m2 = P_[yari:] >= e2; VV[a] = (Rm[yari:][m2], list(T[yari:][m2]))
    # 12.12.2026 çoklu deneme: adaylar arasından seçiliyor → "puana alınabilir" için eklenince en iyi %20'nin DSR'si (aday sayısı kadar deneme)
    import dogrulama as DG
    srs = [float(np.mean(v) / np.std(v, ddof=1)) for v, _ in VV.values() if len(v) > 2 and np.std(v) > 0]
    for a, (v, tl) in VV.items():
        p_ = DG.dsr(v, float(np.var(srs)) if len(srs) > 2 else 0.0, max(2, len(M.ADAY)), tarih=tl)[0] if len(v) >= 10 else None
        out[a]["dsr"] = None if p_ is None else round(p_, 3)
        if out[a]["karar"] == "puana alınabilir" and (p_ or 0) < DSR_MASA: out[a]["karar"] = "kayıtta kalır (çoklu deneme düzeltmesini geçemedi)"
    return out


def agac_kiyas(K, X, y, PR):
    """Daha güçlü model adayı: gradyan artırmalı karar ağaçları (uzmanların birlikte etkisini yakalar). İlk yarıyla eğitilir, görülmemiş
    ikinci yarıda lojistik (önce tahmin sonra öğren) ile aynı ölçütle kıyaslanır. Yalnız rapor: canlıya ancak açıkça üstünse alınır."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    yari = len(K) // 2; Rm = np.array([x["R"]["MOTOR"] for x in K]); T = np.array([x["t"] for x in K])
    sinir = pd.Timestamp(str(T[yari])) - pd.Timedelta(hours=M.TUT_SAAT + 4); eg = np.array([pd.Timestamp(str(z)) < sinir for z in T[:yari]])
    m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=200, l2_regularization=1.0,
                                       random_state=7).fit(X[:yari][eg], y[:yari][eg])
    Pa = np.r_[np.zeros(yari), m.predict_proba(X[yari:])[:, 1]]
    a, l = _ust20(Pa, Rm, T, yari), _ust20(PR, Rm, T, yari)
    return {"agac": a, "lojistik": l, "ustun": bool((a["ort_R"] or -9) > (l["ort_R"] or -9) + 0.02 and (a["t_kume"] or 0) >= 2.5)}


def rejim_analizi(K, PR):
    """Öğrenen katmanın en iyi %20'si (görülmemiş ikinci yarı) BTC rejimine göre: trend yukarı / trend aşağı (BTC 1s ADX ≥ 25,
    EMA50'ye göre yön) · yatay (ADX < 18) · geçiş. Hangi piyasa ortamında masanın işe yaradığını gösterir."""
    yari = len(K) // 2; P2 = PR[yari:]; e = np.quantile(P2, 0.8); out = {}
    for ad, f in (("trend_yukari", lambda x: x["btc_adx"] >= 25 and x["btc_yon"] > 0), ("trend_asagi", lambda x: x["btc_adx"] >= 25 and x["btc_yon"] < 0),
                  ("yatay", lambda x: x["btc_adx"] < 18), ("gecis", lambda x: 18 <= x["btc_adx"] < 25)):
        v = [x["R"]["MOTOR"] for x, p in zip(K[yari:], P2) if p >= e and "btc_adx" in x and f(x)]
        out[ad] = ist_(v) if len(v) >= 30 else {"n": len(v)}
    return out


def ist_(v):
    v = np.array(v); return {"n": int(len(v)), "ort_R": round(float(v.mean()), 3), "t": round(float(v.mean() / (v.std(ddof=1) / math.sqrt(len(v)))), 2) if len(v) > 2 and v.std() > 0 else None,
                             "kazanma": round(float((v > 0).mean()), 3)}


def calistir(cikti):
    bas = int((time.time() - (GUN + 60) * 86400) * 1000)
    btc1 = veri("BTC", "1h", bas)
    K = []
    # 12.12.2026: canlı masa ağırlıkla küçük / yeni coinlerde işlem arıyor (CHIP, BARD, ROBO…); test yalnız büyüklerle ölçülürse eşikler
    # canlıyı temsil etmez → canlı evrenden (hacme göre) büyük listede olmayan en çok EK_COIN coin eklenir (geçmişi kısa olan, olduğu kadarıyla).
    EK = []
    if not RASTGELE and int(os.environ.get("MASA_EK_COIN", "20")) > 0 and "MASA_COIN" not in os.environ:
        try: EK = [b for b in M.evren(lambda y: None) if b not in COINLER][: int(os.environ.get("MASA_EK_COIN", "20"))]
        except Exception as ex: log("canlı evren alınamadı:", str(ex)[:80])
        log("canlı evrenden eklenen:", EK)
    # 12.12.2026: FiboAyna günlük durumu coin başına binlerce gün × tam FiboAyna hesabı → testin en yavaş kısmı (5 saat sınırına dayandı).
    # Bütün coinler önceden, işlemci sayısı kadar paralel süreçte. Rastgele (sızıntı) sınamasında FiboAyna anlamsız → atlanır.
    if not RASTGELE and _fibo_moduller() is not None:
        from concurrent.futures import ProcessPoolExecutor
        t_f = time.time(); L_ = COINLER + EK
        with ProcessPoolExecutor(max_workers=max(1, min(4, os.cpu_count() or 2))) as ex_:
            for b_, r_ in zip(L_, ex_.map(_fibo_is, [(b_, bas) for b_ in L_])): FIBO[b_] = r_
        log("FiboAyna günlük durumları (paralel):", sum(1 for v in FIBO.values() if v), "coin,", round(time.time() - t_f), "sn")
    for b in COINLER + EK:
        try:
            V4, V1, V15 = veri(b, "4h", bas - 40 * 86400 * 1000), veri(b, "1h", bas), veri(b, "15m", bas)
            if any(v is None or len(v) < 500 for v in (V4, V1, V15)): log("veri yok", b); continue
            o, h, l, c = (V15[x].to_numpy() for x in ("Open", "High", "Low", "Close")); t15 = V15.index.values; DIZI[b] = (o, h, l, c, t15)
            FON[b] = fonlama_gecmis(b, bas); TUREV[b] = turev_gecmis(b, bas); TV = TUREV[b]; tvi = TV.index.values if TV is not None else None
            if b not in FIBO and not RASTGELE: FIBO[b] = fibo_gunluk(b, V1, bas)
            FG = FIBO.get(b) or {}
            atrp = pd.Series(M.atr(V1) / V1["Close"].to_numpy(), index=V1.index); atr_es = atrp.rolling(24 * 30, min_periods=200).quantile(0.9)
            a1 = M.atr(V1)
            adimlar = [t for t in V4.index[V4.index >= V1.index[0] + pd.Timedelta(days=20)]]
            log(b, "adım", len(adimlar))
            for t in adimlar:
                kes = t + pd.Timedelta(hours=4)                                     # 4s mum kapandı
                d4 = V4[V4.index <= t].iloc[-300:]
                d1 = V1[V1.index + pd.Timedelta(hours=1) <= kes].iloc[-300:]; d15 = V15[V15.index + pd.Timedelta(minutes=15) <= kes].iloc[-300:]
                bb = btc1[btc1.index + pd.Timedelta(hours=1) <= kes].iloc[-300:]
                if min(len(d4), len(d1), len(d15), len(bb)) < 150: continue
                gi = int(np.searchsorted(t15, np.datetime64(kes)))
                if gi >= len(o) - TUT: continue   # 72 saatlik sonucu henüz tamamlanmamış karar anı (etiketi eksik ufuklu olurdu)
                i1 = len(d1) - 1; atr1 = float(a1[V1.index.get_loc(d1.index[-1])])
                cb_ = bb["Close"].to_numpy(); btc_adx = M.adx(bb)[0]; btc_yon = 1 if cb_[-1] > M.ema(cb_, 50)[-1] else -1
                fgv = FG.get(kes.floor("D") - pd.Timedelta(days=1))   # son TAMAMLANMIŞ günün FiboAyna durumu
                tv_ = None
                if tvi is not None:   # karar anına kadar (kes dahil değil: saatlik kayıt saat başı) son 8 gün
                    j_ = int(np.searchsorted(tvi, np.datetime64(kes), side="left")); tv_ = TV.iloc[max(0, j_ - 192):j_] if j_ > 48 else None
                for yon in (1, -1):
                    puan, uz, sy, ger_ = M.degerlendir(f"{b}/USDT", {"4h": d4, "1h": d1, "15m": d15, "btc1": bb},
                                                     {"kalkan": {}, "turev": tv_, "fibo_tam": fgv[0] if fgv else None, "fibo_ws": fgv[1] if fgv else None},
                                                     yon, kes.to_pydatetime().replace(tzinfo=dt.timezone.utc))
                    E = o[gi]; risk = E * sy; m = MAL / sy
                    r = {}
                    for k_ in ("SABIT", "ERKEN_KES", "MOTOR"):   # 12.12.2026: fonlama da maliyet (canlı masada düşülüyor)
                        CIKIS_J[0] = None; r_ = cikis(o, h, l, c, gi, E, risk, yon, k_, atr1); r[k_] = r_ - m - fon_R(b, t15, gi, CIKIS_J[0], yon, sy)
                    cc = d1["Close"].to_numpy()
                    j1 = V1.index.get_loc(d1.index[-1])
                    K.append({"t": str(kes)[:16], "kod": b, "yon": yon, "puan": puan, "uz": uz, "stop": sy, "R": r, "gi": gi, "E": float(E), "atr1": atr1,
                              "sert": bool(atrp.iloc[j1] > atr_es.iloc[j1]) if atr_es.iloc[j1] == atr_es.iloc[j1] else False,
                              "rsi": float(M.rsi(cc)[-1]), "adx": M.adx(d1)[0], "atr": atr1 / cc[-1], "btc_adx": btc_adx, "btc_yon": btc_yon, "aday": ger_.get("_aday") or {}, "ut": ger_.get("_ut")})
        except Exception as ex:
            log("hata", b, str(ex)[:120])
    log("değerlendirme", len(K))
    if not K: return
    K.sort(key=lambda x: x["t"])
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "gun": GUN, "coin": COINLER, "degerlendirme": len(K),
           "not": "Geçmişi olmayan ek çıktılar (FiboAyna, günlük tarama, likidasyon, fonlama uzmanı) testte boş: puanlar canlıdan düşük. Fonlama MALİYETİ (Binance geçmişi) R'den düşülür.",
           "fonlama_verisi": sorted(b_ for b_, v in FON.items() if v is not None),
           "turev_verisi": sorted(b_ for b_, v in TUREV.items() if v is not None), "ek_coin": EK,
           "fibo_verisi": sorted(b_ for b_, v in FIBO.items() if v), "dilim": {}, "cikis": {}}
    P = np.array([x["puan"] for x in K])
    def ist(v):
        v = np.array(v); return {"n": int(len(v)), "ort_R": round(float(v.mean()), 3) if len(v) else None,
                                 "t": round(float(v.mean() / (v.std(ddof=1) / math.sqrt(len(v)))), 2) if len(v) > 2 and v.std() > 0 else None,
                                 "kazanma": round(float((v > 0).mean()), 3) if len(v) else None}
    for ad, lo, hi in (("75+", 75, 101), ("65–75", 65, 75), ("55–65", 55, 65), ("45–55", 45, 55), ("45 altı", -1, 45)):
        sec = [x for x in K if lo <= x["puan"] < hi]
        out["dilim"][ad] = {k_: ist([x["R"][k_] for x in sec]) for k_ in ("SABIT", "ERKEN_KES", "MOTOR")}
    # sıralama gücü: puan ile R arasındaki ilişki; en iyi %10 / %20
    for k_ in ("SABIT", "ERKEN_KES", "MOTOR"):
        R = np.array([x["R"][k_] for x in K]); sp = pd.Series(P).corr(pd.Series(R), method="spearman")
        q90, q80 = np.quantile(P, 0.9), np.quantile(P, 0.8)
        out["cikis"][k_] = {"hepsi": ist(R), "ust_yuzde10": ist(R[P >= q90]), "ust_yuzde20": ist(R[P >= q80]), "puan_R_spearman": round(float(sp), 3),
                            "esik_ust10": round(float(q90), 1)}
    out["yon"] = {("LONG" if y_ > 0 else "SHORT"): ist([x["R"]["MOTOR"] for x in K if x["yon"] == y_]) for y_ in (1, -1)}
    out["olcut_hepsi"] = __import__("olcut").olcutler([x["R"]["MOTOR"] for x in K], [x["t"] for x in K])
    # uzman katkısı: uzman yüksekken (payının yarısı üstü) R
    out["uzman"] = {}
    for u, w in M.AGIRLIK.items():
        a = [x["R"]["MOTOR"] for x in K if x["uz"][u] > w / 2]; b_ = [x["R"]["MOTOR"] for x in K if x["uz"][u] <= w / 2]
        out["uzman"][u] = {"yuksek": ist(a), "dusuk": ist(b_)}
    # öğrenen katman
    X = np.array([[(x["ut"][u] if x.get("ut") else x["uz"][u] / M.AGIRLIK0[u]) for u in M.AGIRLIK0] + [x["yon"], x["rsi"], x["adx"], x["atr"], x["stop"]] for x in K], float)
    try: out["agirlik"] = agirlik_arastir(K); log("ağırlık:", out["agirlik"])
    except Exception as ex: out["agirlik"] = {"gecerli": False, "neden": "hata: " + str(ex)[:100]}
    y = np.array([1.0 if x["R"]["MOTOR"] > 0 else 0.0 for x in K])
    try:
        og = ogren(X, y, [x["t"] for x in K]); PR = og.pop("_p")
        out["ogrenen"] = {**og, "ozellik": list(M.AGIRLIK0) + ["yon", "rsi", "adx", "atr", "stop"], "ozellik_olcek": "ham", "hedef": "MOTOR çıkışıyla işlem artıda kapanır"}
        # örnek dışı (önce tahmin, sonra öğren) olasılığa göre ikinci yarıda işlem sonucu: filtre olarak işe yarıyor mu?
        yari = len(K) // 2; Rm = np.array([x["R"]["MOTOR"] for x in K]); P2, R2 = PR[yari:], Rm[yari:]
        esikler = {}
        T2 = np.array([x["t"] for x in K[yari:]]); Y2 = np.array([x["yon"] for x in K[yari:]])
        for q in (0.5, 0.7, 0.8, 0.9, 0.95):
            e = float(np.quantile(P2, q)); m = P2 >= e; v = R2[m]
            # örtüşen işlemler (4 saatte bir değerlendirme, 72 saat ufuk) bağımsız değil: HAFTAYA göre kümelenmiş t; 6 zaman penceresi; iki yön ayrı
            tk = _t_kume(v, T2[m]) if len(v) else None   # haftaya göre kümelenmiş (örtüşen 72 saatlik işlemler)
            sira = np.argsort(T2[m]); pen = [float(z.mean()) for z in np.array_split(v[sira], 6) if len(z)] if len(v) >= 30 else []
            esikler[f"ust_{int(round((1 - q) * 100))}"] = {"p_esik": round(e, 4), **ist(v), "t_kume": None if tk is None else round(tk, 2),
                "wf_arti": sum(1 for z in pen if z > 0), "wf": [round(z, 3) for z in pen],
                "long": ist(v[Y2[m] > 0]), "short": ist(v[Y2[m] < 0]), "_v": v, "_t": list(T2[m])}
        # 12.12.2026 çoklu deneme: 5 dilim arasından seçiliyor → her dilimin DSR'si (5 deneme, dilimlerin Sharpe dağılımı, etkin örnek sayısı)
        import dogrulama as DG
        srd = [float(np.mean(x["_v"]) / np.std(x["_v"], ddof=1)) for x in esikler.values() if len(x["_v"]) > 2 and np.std(x["_v"]) > 0]
        for x in esikler.values():
            x["dsr"] = (lambda p: None if p is None else round(p, 3))(DG.dsr(x["_v"], float(np.var(srd)) if len(srd) > 2 else 0.0, len(esikler), tarih=x["_t"])[0]) if len(x["_v"]) >= 10 else None
            x["olcut"] = __import__("olcut").olcutler(list(x["_v"]), x["_t"])   # Sharpe / Sortino / Calmar / kâr faktörü / kuyruk riski
            x.pop("_v"); x.pop("_t")
        out["ogrenen"]["filtre"] = esikler
        iyi = [v for v in esikler.values() if (v["n"] or 0) >= 100 and (v.get("ort") or v.get("ort_R") or 0) > 0 and (v.get("t_kume") or 0) >= 2.5 and v.get("wf_arti", 0) >= 5
               and (v.get("dsr") or 0) >= DSR_MASA]
        out["ogrenen"]["filtre_esik"] = min((v["p_esik"] for v in iyi), default=None)   # artıda ve anlamlı olan en geniş dilim
        out["ogrenen"]["filtre_esik_ad"] = min(((k_, v["p_esik"]) for k_, v in esikler.items() if v in iyi), key=lambda z: z[1], default=(None,))[0]
        # 12.12.2026: p_esik'ler testte sürekli güncellenen modelin (önce tahmin, sonra öğren) olasılıklarından; canlı ise SON ağırlıkları
        # kullanır → ölçek kayabilir. Aynı dilimin (ör. en iyi %20) son modeldeki karşılığı: son ağırlıklarla son yarının olasılık dağılımı.
        try:
            O_ = out["ogrenen"]; Zs = np.clip((X[yari:] - np.array(O_["olcek"]["mu"])) / np.array(O_["olcek"]["sd"]), -5, 5)
            Ps = 1 / (1 + np.exp(-(np.c_[np.ones(len(Zs)), Zs] @ np.array(O_["lojistik_w"]))))
            O_["son_esik"] = {k_: round(float(np.quantile(Ps, 1 - int(k_[4:]) / 100)), 4) for k_ in esikler}
        except Exception as ex: log("son eşik hesaplanamadı:", str(ex)[:80])
        try: out["karne"] = uzman_karnesi(K, X, y, PR); log("karne:", {u: (v.get("katki_R"), v.get("tek_R")) for u, v in out["karne"]["uzman"].items()})
        except Exception as ex: out["karne"] = {"hata": str(ex)[:120]}
        try: out["aday"] = aday_karnesi(K, X, y, PR); log("aday uzmanlar:", out["aday"])
        except Exception as ex: out["aday"] = {"hata": str(ex)[:120]}
        try: out["agac"] = agac_kiyas(K, X, y, PR); log("ağaç:", out["agac"])
        except Exception as ex: out["agac"] = {"hata": str(ex)[:120]}
        try:   # görülmemiş ikinci yarının en iyi %20'si: büyük coinler / canlı evrenden eklenen küçük-yeni coinler ayrı
            yari_ = len(K) // 2; e_ = float(np.quantile(PR[yari_:], 0.8)); out["evren_kiyas"] = {}
            for ad_, f_ in (("buyukler", lambda x: x["kod"] in COINLER), ("canli_evren_ek", lambda x: x["kod"] in EK)):
                v_ = np.array([K[i]["R"]["MOTOR"] for i in range(yari_, len(K)) if PR[i] >= e_ and f_(K[i])])
                tl_ = [K[i]["t"] for i in range(yari_, len(K)) if PR[i] >= e_ and f_(K[i])]
                out["evren_kiyas"][ad_] = {"n": int(len(v_)), "ort_R": round(float(v_.mean()), 3) if len(v_) else None, "t_kume": _t_kume(v_, tl_) if len(v_) > 2 else None}
            log("evren kıyas:", out["evren_kiyas"])
        except Exception as ex: out["evren_kiyas"] = {"hata": str(ex)[:120]}
        try: out["rejim"] = rejim_analizi(K, PR); log("rejim:", out["rejim"])
        except Exception as ex: out["rejim"] = {"hata": str(ex)[:120]}
        try: out["ayar"] = ayar_arastir(K, PR); log("ayar:", {k_: out["ayar"].get(k_) for k_ in ("en_iyi", "en_iyi_sonuc", "varsayilan_sonuc", "gecerli")})
        except Exception as ex: out["ayar"] = {"hata": str(ex)[:120]}
    except Exception as ex: out["ogrenen"] = {"hata": str(ex)[:120]}
    if not RASTGELE:   # sızıntı sınaması: aynı kod rastgele yürüyüşte bir kapıyı geçerse gerçek sonuç canlıda kullanılmaz
        rs = rastgele_sinama(); out["rastgele_sinama"] = rs; log("rastgele sınama:", rs)
        if rs.get("gecti_mi") or rs.get("hata"):
            if isinstance(out.get("ogrenen"), dict): out["ogrenen"]["sizintisiz"] = False
            if isinstance(out.get("ayar"), dict): out["ayar"]["gecerli"] = False
    # ICT kural sinyali + masa puanı birlikte (yalnız bilgi): masa puanı yüksekken ICT'nin geçen kurallarıyla aynı yönde mi?
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "kv_masa.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    log(json.dumps({k_: out[k_] for k_ in ("dilim", "cikis")}, ensure_ascii=False)[:3000])
    log("öğrenen:", {k_: v for k_, v in out["ogrenen"].items() if k_ not in ("olcek", "lojistik_w")})


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
