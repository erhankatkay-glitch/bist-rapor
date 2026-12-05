# -*- coding: utf-8 -*-
"""Dışarıdan gelen TradingView (Pine) stratejilerinin değerlendirmesi: göstergeyi birebir Python'a çevirir, dört piyasada ve
günlük + 4 saatlik grafikte geçmiş işlemleri çıkarır, aynı sınama hattından geçirir.

Sınama (doğru bilgi şartı):
  - Sinyal mum KAPANIŞINDA oluşur, işlem bir sonraki mumun AÇILIŞINDA yapılır (ileriye bakma yok)
  - Maliyet: gidiş-dönüş komisyon + kayma (BIST %0,4, diğerleri %0,2); 2 katında da bakılır
  - Kıyas 1: al-tut (aynı varlıklar, aynı dönem)
  - Kıyas 2: rastgele giriş — her işlem aynı varlıkta, aynı sürede ama RASTGELE zamanda açılsa (200 tekrar); strateji %95'ini geçmeli
  - Dönemler: ≤2023 (eğitim) ve 2024+ (sınama) ayrı; ikisinde de artı olmalı
Kullanım: python strateji_test.py <cikti> [ema_jma]   Çıktı: bulten/degerlendirme/<ad>.json"""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

MALIYET = {"bist": 0.004, "abd": 0.002, "kripto": 0.002, "emtia": 0.002}


# ------------------------------------------------------------------ EMA 8-13-21 + JMA 55 (Osman Bayram, Pine v6) birebir
def jma(src, n=55, faz=50, guc=1):
    """Pine'daki Guppy JMA: var değişkenler 0'dan başlar (göstergeyle aynı ısınma)."""
    pr = 0.5 if faz < -100 else 2.5 if faz > 100 else faz / 100 + 1.5
    beta = 0.45 * (n - 1) / (0.45 * (n - 1) + 2); alpha = beta ** guc
    j0 = j1 = j2 = jv = 0.0; out = np.empty(len(src))
    for i, x in enumerate(np.asarray(src, dtype=float)):
        j0 = (1 - alpha) * x + alpha * j0
        j1 = (x - j0) * (1 - beta) + beta * j1
        j2 = (j0 + pr * j1 - jv) * (1 - alpha) ** 2 + alpha ** 2 * j2
        jv = j2 + jv; out[i] = jv
    return pd.Series(out, index=src.index)


def ema_pine(x, n):
    """Pine ta.ema: ilk değer SMA(n) ile tohumlanır."""
    x = x.astype(float); out = pd.Series(np.nan, index=x.index); a = 2 / (n + 1)
    if len(x) < n: return out
    v = x.iloc[:n].mean(); out.iloc[n - 1] = v
    for i in range(n, len(x)):
        v = a * x.iloc[i] + (1 - a) * v; out.iloc[i] = v
    return out


def ema_jma_sinyal(d, al_kesen="EMA 8"):
    """→ durum serisi (1 AL konumu, -1 SAT konumu, 0 başlangıç) ve sinyal noktaları (bar kapanışında)."""
    c = d["Close"]
    e1, e2, e3, e4 = ema_pine(c, 8), ema_pine(c, 13), ema_pine(c, 21), jma(c, 55, 50, 1)
    kaynak = {"EMA 8": e1, "EMA 13": e2, "EMA 21": e3}[al_kesen]
    al_tam = (e1 > e2) & (e2 > e3) & (kaynak > e4)
    al = al_tam & ~al_tam.shift(1, fill_value=False)
    alt = lambda a: (a < e4) & (a.shift(1) >= e4.shift(1))
    sat = alt(e1) | alt(e2) | alt(e3)
    durum, s, sin = 0, [], []
    for i in range(len(c)):
        if al.iloc[i] and durum != 1: durum = 1; sin.append((i, 1))
        elif sat.iloc[i] and durum != -1: durum = -1; sin.append((i, -1))
        s.append(durum)
    return pd.Series(s, index=c.index), sin


# ------------------------------------------------------------------ işlemler ve sınama
def islemler(d, sin, yon_mod="uzun"):
    """Sinyal kapanışta → işlem sonraki mumun açılışında. uzun: AL→SAT; kisa: SAT→AL. Isınma: ilk 120 mum sayılmaz."""
    o = d["Open"].to_numpy(float); out = []
    acik = None
    for i, y in sin:
        if i < 120 or i + 1 >= len(o): continue
        giris_yonu = 1 if yon_mod == "uzun" else -1
        if acik is None and y == giris_yonu: acik = (i + 1, y)
        elif acik is not None and y == -giris_yonu:
            j = i + 1; g, c = o[acik[0]], o[j]
            if g > 0 and c > 0: out.append({"gi": acik[0], "ci": j, "r": (c / g - 1) * giris_yonu, "t": d.index[acik[0]]})
            acik = None
    return out


def degerlendir(veri, pz, tf, yon_mod="uzun", tohum=7):
    mal = MALIYET[pz]; rng = np.random.default_rng(tohum)
    T, rast, bh, sure = [], [], [], 0
    for k, d in veri.items():
        d = d.dropna(subset=["Open", "Close"])
        if len(d) < 300: continue
        _, sin = ema_jma_sinyal(d)
        L = islemler(d, sin, yon_mod)
        o = d["Open"].to_numpy(float); n = len(o)
        bh.append(float(d["Close"].iloc[-1] / d["Close"].iloc[120] - 1))
        for x in L:
            x["kod"] = k; T.append(x); sure += x["ci"] - x["gi"]
        if L:   # rastgele: aynı süreler, rastgele başlangıç (200 tekrar), aynı varlık → her tekrar tüm varlıkların işlemleri birlikte
            ds = np.array([x["ci"] - x["gi"] for x in L])
            b = rng.integers(120, np.maximum(121, n - ds), size=(200, len(ds)))
            rast.append((o[np.minimum(b + ds, n - 1)] / o[b] - 1) * (1 if yon_mod == "uzun" else -1) - mal)
    if not T: return {"pz": pz, "tf": tf, "yon": yon_mod, "islem": 0}
    r = np.array([x["r"] for x in T]); net = r - mal; net2 = r - 2 * mal
    yil = np.array([x["t"].year for x in T])
    def ozet(m):
        x = net[m]
        if len(x) < 5: return {"n": int(len(x))}
        return {"n": int(len(x)), "ort": round(float(x.mean()), 4), "kazanma": round(float((x > 0).mean()), 3),
                "kar_faktoru": round(float(x[x > 0].sum() / -x[x < 0].sum()), 2) if (x < 0).any() else None,
                "t": round(float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))), 2) if x.std(ddof=1) > 0 else None}
    tum = ozet(np.ones(len(net), bool)); tum["ort_2x"] = round(float(net2.mean()), 4)
    rast = np.concatenate(rast, axis=1).mean(axis=1) if rast else np.array([]); esik = float(np.quantile(rast, 0.95)) if len(rast) else None
    egitim, sinama = ozet(yil <= 2023), ozet(yil >= 2024)
    neden = []
    if (tum.get("t") or 0) < 2: neden.append(f"işlem başı getiri anlamlı değil (t {tum.get('t')})")
    if esik is not None and tum["ort"] <= esik: neden.append(f"rastgele zamanlı girişlerin %95'ini geçemedi (ort. {tum['ort']:+.2%} ≤ eşik {esik:+.2%})")
    if tum["ort_2x"] <= 0: neden.append("maliyet iki katında zarar")
    for ad, g in (("≤2023", egitim), ("2024+", sinama)):
        if g.get("ort") is not None and g["ort"] <= 0: neden.append(f"{ad} döneminde zarar (ort. {g['ort']:+.2%})")
    return {"pz": pz, "tf": tf, "yon": yon_mod, "varlik": len(veri), "islem": int(len(T)), "tum": tum, "egitim": egitim, "sinama": sinama,
            "rastgele_ort": round(float(rast.mean()), 4) if len(rast) else None, "rastgele_esik95": round(esik, 4) if esik is not None else None,
            "ort_sure_mum": round(sure / len(T), 1), "al_tut_ort": round(float(np.mean(bh)), 3), "karar": "geçti" if not neden else "kaldı", "neden": neden,
            "en_iyi": sorted(({"kod": x["kod"], "r": round(x["r"] - mal, 4), "t": str(x["t"])[:10]} for x in T), key=lambda z: -z["r"])[:3],
            "en_kotu": sorted(({"kod": x["kod"], "r": round(x["r"] - mal, 4), "t": str(x["t"])[:10]} for x in T), key=lambda z: z["r"])[:3]}


def calistir(cikti, ad="ema_jma"):
    import firsat_fabrika as FF
    sonuc = []
    for pz, tf in (("bist", "G"), ("abd", "G"), ("kripto", "G"), ("emtia", "G"), ("kripto", "4S"), ("bist", "4S")):
        try:
            v = FF.veri(pz, tf); veri = v[0] if isinstance(v, tuple) else v
            for ym in (("uzun", "kisa") if pz == "kripto" else ("uzun",)):
                s = degerlendir(veri, pz, tf, ym); sonuc.append(s)
                print(pz, tf, ym, s.get("islem"), s.get("tum"), s.get("karar"), s.get("neden"), flush=True)
        except Exception as x:
            print("hata", pz, tf, x, file=sys.stderr)
    o = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "ad": ad,
         "strateji": "EMA 8-13-21 + JMA 55 kesişim (Osman Bayram): AL = 8>13>21 dizilimi + EMA 8 JMA 55 üstünde (şartların tamamlandığı mum); "
                     "SAT = EMA 8/13/21'den biri JMA 55'i aşağı keser. Sinyal kapanışta, işlem sonraki açılışta.",
         "sonuc": sonuc}
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(o, open(os.path.join(cikti, "degerlendirme", f"{ad}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "ema_jma")
