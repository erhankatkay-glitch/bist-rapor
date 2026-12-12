# -*- coding: utf-8 -*-
"""BÜYÜK COİNLER araştırması (BTC, ETH, SOL, XRP, BNB): hangi strateji, hangi grafikte rastgele girişi yeniyor?

Adaylar (literatürde bilinen, kendi kodumuzla): EMA–JMA (Osman Bayram), Donchian 20/10 ve 55/20 (Turtle), EMA 20/50 kesişimi,
trend içi aşırı satım (Connors: EMA200 üstünde RSI(2) < 10, EMA5 üstünde çık), SuperTrend (10, 3), MACD kesişimi (EMA200 filtreli),
Bollinger sıkışma kırılımı. Her biri UZUN ve KISA (kısa = fiyat ekseni aynalanmış aynı kural), 4 saatlik ve günlük.
İşlem: sinyal mum KAPANIŞINDA, giriş sonraki açılışta; çıkış kuralı ya da 2,5 × ATR(14) stop (mum içinde dokunursa stop fiyatından).
Maliyet %0,2 gidiş-dönüş (vadeli %0,1 + kayma). Sınama (hepsi şart): rastgele zamanlı aynı süreli girişlerin %95'ini geçmek,
t ≥ 2,5 (çok aday denendiği için 2 değil), ≤2023 ve 2024+ dönemlerinin ikisinde de artı, maliyet 2 katında artı.
Kullanım: python majors_test.py <cikti>   Çıktı: bulten/degerlendirme/majors.json"""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

import strateji_test as ST

COINLER = ["BTC", "ETH", "SOL", "XRP", "BNB"]
MAL = 0.002


def ema(x, n): return x.ewm(span=n, adjust=False).mean()


def atr(d, n=14):
    pc = d["Close"].shift(1)
    tr = pd.concat([d["High"] - d["Low"], (d["High"] - pc).abs(), (d["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def rsi(c, n):
    d = c.diff(); u = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); a = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + u / a.replace(0, np.nan))


def supertrend(d, n=10, k=3.0):
    a = atr(d, n); hl = (d["High"] + d["Low"]) / 2; up, dn = (hl - k * a).to_numpy(), (hl + k * a).to_numpy(); c = d["Close"].to_numpy()
    yon = np.ones(len(c)); fu, fd = up.copy(), dn.copy()
    for i in range(1, len(c)):
        fu[i] = max(up[i], fu[i - 1]) if c[i - 1] > fu[i - 1] else up[i]
        fd[i] = min(dn[i], fd[i - 1]) if c[i - 1] < fd[i - 1] else dn[i]
        yon[i] = 1 if c[i] > fd[i - 1] else -1 if c[i] < fu[i - 1] else yon[i - 1]
    return pd.Series(yon, index=d.index)


def kurallar(d):
    """→ {ad: (giriş, çıkış)} bool serileri (UZUN yön; kısa için aynalanmış veriyle çağrılır)."""
    c, h, l = d["Close"], d["High"], d["Low"]; out = {}
    durum, _ = ST.ema_jma_sinyal(d); out["EMAJMA"] = ((durum == 1) & (durum.shift(1) != 1), (durum != 1) & (durum.shift(1) == 1))
    out["DONCH20"] = (c > h.rolling(20).max().shift(1), c < l.rolling(10).min().shift(1))
    out["DONCH55"] = (c > h.rolling(55).max().shift(1), c < l.rolling(20).min().shift(1))
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    out["EMA20_50"] = ((e20 > e50) & (e20.shift(1) <= e50.shift(1)), (e20 < e50) & (e20.shift(1) >= e50.shift(1)))
    r2 = rsi(c, 2); out["CONNORS"] = ((c > e200) & (r2 < 10), c > ema(c, 5))
    st = supertrend(d); out["SUPERTREND"] = ((st == 1) & (st.shift(1) == -1), (st == -1) & (st.shift(1) == 1))
    m = ema(c, 12) - ema(c, 26); s = ema(m, 9)
    out["MACD200"] = ((m > s) & (m.shift(1) <= s.shift(1)) & (c > e200), (m < s) & (m.shift(1) >= s.shift(1)))
    mid = c.rolling(20).mean(); sd = c.rolling(20).std(); bw = (4 * sd / mid)
    dar = bw.shift(1) <= bw.rolling(120).quantile(0.2).shift(1)
    out["BBSIKISMA"] = (dar & (c > mid + 2 * sd), c < mid)
    return out


def ayna(d):
    """Kısa yön: fiyatı ters çevir (1/fiyat); yüksek↔düşük yer değiştirir."""
    return pd.DataFrame({"Open": 1 / d["Open"], "High": 1 / d["Low"], "Low": 1 / d["High"], "Close": 1 / d["Close"], "Volume": d.get("Volume", 0)}, index=d.index)


def islemler(d, gir, cik, isinma=210):
    o, h, l = d["Open"].to_numpy(float), d["High"].to_numpy(float), d["Low"].to_numpy(float); a = atr(d).to_numpy(); n = len(o)
    G, C = gir.fillna(False).to_numpy(), cik.fillna(False).to_numpy(); out = []; i = isinma
    while i < n - 2:
        if not G[i]: i += 1; continue
        gi = i + 1; g = o[gi]; st = g - 2.5 * a[i]
        if not (st > 0 and g > 0): i += 1; continue
        j = gi; cikis = None
        while j < n - 1:
            if l[j] <= st: cikis = (j, min(st, o[j]) if o[j] < st else st); break
            if C[j]: cikis = (j + 1, o[j + 1]); break
            j += 1
        if cikis is None: break
        ci, cp = cikis
        out.append({"gi": gi, "ci": ci, "r": cp / g - 1, "t": d.index[gi], "stop": 2.5 * a[i] / g})
        i = max(ci, i + 1)
    return out


_K = {}


def degerlendir(V, ad, yon, tf, rng):
    T, rast = [], []
    for b, d0 in V.items():
        d = d0 if yon == "uzun" else ayna(d0)
        if (tf, b, yon) not in _K: _K[(tf, b, yon)] = kurallar(d)
        gir, cik = _K[(tf, b, yon)][ad]
        L = islemler(d, gir, cik); o = d["Open"].to_numpy(float); n = len(o)
        for x in L: x["b"] = b; T.append(x)
        if L:
            ds = np.array([x["ci"] - x["gi"] for x in L]); bb = rng.integers(210, np.maximum(211, n - ds), size=(200, len(ds)))
            rast.append(o[np.minimum(bb + ds, n - 1)] / o[bb] - 1 - MAL)
    if len(T) < 20: return {"ad": ad, "yon": yon, "tf": tf, "islem": len(T), "karar": "az işlem"}
    r = np.array([x["r"] for x in T]) - MAL; yil = np.array([x["t"].year for x in T])
    t_iid = float(r.mean() / (r.std(ddof=1) / math.sqrt(len(r)))) if r.std(ddof=1) > 0 else 0.0
    # 12.12.2026: aynı hafta açılan işlemler (5 büyük coin birlikte hareket eder) bağımsız değil → haftaya göre kümelenmiş t; ikisinin küçüğü
    import kv_masa_test as KT_, ict_test as IT_
    tl = [str(x["t"]) for x in T]; tk = KT_._t_kume(r, tl); t = min(t_iid, tk) if tk is not None else t_iid
    # çoklu deneme düzeltmesi (FiboAyna fabrikası / ICT ile aynı DSR): 8 strateji × 2 yön × 2 grafik = 32 deneme, etkin örnek sayısıyla
    dsr = IT_.dsr_hesap(r, int(os.environ.get("MAJORS_DENEME", "32")), tl)
    sira = np.argsort(np.array([x["t"] for x in T], dtype="datetime64[ns]")); wf = sum(1 for z in np.array_split(r[sira], 6) if len(z) and z.mean() > 0)
    rr = np.concatenate(rast, axis=1).mean(axis=1); esik = float(np.quantile(rr, 0.95))
    e, s_ = r[yil <= 2023], r[yil >= 2024]
    neden = []
    if r.mean() <= esik: neden.append(f"rastgele girişin %95'ini geçemedi ({r.mean():+.2%} ≤ {esik:+.2%})")
    if t < 2.5: neden.append(f"t {t:.1f} < 2,5")
    if len(e) and e.mean() <= 0: neden.append(f"≤2023 eksi ({e.mean():+.2%})")
    if len(s_) and s_.mean() <= 0: neden.append(f"2024+ eksi ({s_.mean():+.2%})")
    if (r - MAL).mean() <= 0: neden.append("2 kat maliyette eksi")
    if dsr < 0.95: neden.append(f"çoklu denemeye göre düzeltilmiş Sharpe olasılığı {dsr:.2f} < 0,95")
    if wf < 5: neden.append(f"ileriye yürüyen 6 dönemin yalnız {wf}'i artı")
    stop = float(np.median([x["stop"] for x in T]))
    return {"ad": ad, "yon": yon, "tf": tf, "islem": len(T), "ort": round(float(r.mean()), 4), "t": round(t, 2), "t_bagimsiz": round(t_iid, 2),
            "t_kume": None if tk is None else round(tk, 2), "dsr": round(dsr, 3), "wf_arti": wf, "kazanma": round(float((r > 0).mean()), 3),
            "rastgele_esik": round(esik, 4), "egitim": round(float(e.mean()), 4) if len(e) else None, "sinama": round(float(s_.mean()), 4) if len(s_) else None,
            "sinama_n": int(len(s_)), "ortanca_stop": round(stop, 4), "ort_sure_mum": round(float(np.mean([x["ci"] - x["gi"] for x in T])), 1),
            "coin": {b: round(float(np.mean([x["r"] - MAL for x in T if x["b"] == b])), 4) for b in V if any(x["b"] == b for x in T)},
            "karar": "geçti" if not neden else "kaldı", "neden": neden}


def calistir(cikti):
    import firsat_fabrika as FF
    rng = np.random.default_rng(11); S = []
    for tf, iv, bas in (("G", "1d", "2019-01-01"), ("4S", "4h", "2020-06-01")):
        V = {}
        for b in COINLER:
            try: V[b] = FF._binance_uzun(b, iv, bas)
            except Exception as x: print("veri", b, x)
        print(tf, {b: len(d) for b, d in V.items()}, flush=True)
        for ad in ("EMAJMA", "DONCH20", "DONCH55", "EMA20_50", "CONNORS", "SUPERTREND", "MACD200", "BBSIKISMA"):
            for yon in ("uzun", "kisa"):
                s = degerlendir(V, ad, yon, tf, rng); S.append(s)
                print(tf, ad, yon, s.get("islem"), s.get("ort"), s.get("t"), s.get("karar"), "|", "; ".join(s.get("neden") or []), flush=True)
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "coinler": COINLER, "sonuc": S},
              open(os.path.join(cikti, "degerlendirme", "majors.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
