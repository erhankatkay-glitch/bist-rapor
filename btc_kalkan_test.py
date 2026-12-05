# -*- coding: utf-8 -*-
"""BTC KALKANI testi: BTC kısa sürede sert ters hareket ettiğinde altcoin pozisyonlarını korumak getiriyi artırıyor mu?

İşlem seti (geniş, gerçekçi): EMA 8-13-21 + JMA 55'in kripto 4 saatlik işlemleri (uzun = AL→SAT, kısa = SAT→AL), 2024+,
70 likit Binance altcoini. Giriş/çıkış 4 saatlik mumun açılışında (strateji_test.py ile aynı). Maliyet %0,2 gidiş-dönüş.
Kalkan 1 saatlik mumlarla izlenir (ileriye bakma yok: tetik mumun KAPANIŞINDA görülür, işlem bir sonraki 1 saatlik açılışta):
  tetik     : BTC'nin son 1 saatlik (ya da 4 saatlik) getirisi pozisyona TERS yönde ≥ eşik
  KAPAT     : tetikte pozisyonu kapat
  KARDAKİ   : tetikte kârdaysa kapat, zarardaysa devam
  BAŞABAŞ   : tetikte kârdaysa stopu girişe çek (sonra fiyat girişe dönerse girişten çık), zarardaysa devam
Kıyas: kalkansız (aynı işlemler). Fark eşleştirilmiş: işlem başı fark ortalaması ve t; yıl yıl kararlılık.
Kullanım: python btc_kalkan_test.py <cikti>   Çıktı: bulten/degerlendirme/btc_kalkan.json"""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

import strateji_test as ST

MAL = 0.002
ESIKLER = [("1s", 0.015), ("1s", 0.02), ("1s", 0.025), ("1s", 0.03), ("4s", 0.03), ("4s", 0.04), ("4s", 0.05)]


def veri():
    import firsat_fabrika as FF, kapanis as K
    ev = [e["baz"] for e in sorted(K.kripto_evren(), key=lambda e: -e["hacim"]) if e["borsa"] == "Binance" and e["baz"] != "BTC"][:70]
    v4, v1 = {}, {}
    for b in ev + ["BTC"]:
        try:
            d4 = FF._binance_uzun(b, "4h", "2023-06-01"); d1 = FF._binance_uzun(b, "1h", "2024-01-01")
            if len(d4) >= 400 and len(d1) >= 500: v4[b], v1[b] = d4, d1
        except Exception as x:
            print("veri", b, str(x)[:60], flush=True)
    return v4, v1


def islem_seti(v4):
    T = []
    for b, d in v4.items():
        if b == "BTC": continue
        _, sin = ST.ema_jma_sinyal(d)
        for ym in ("uzun", "kisa"):
            for x in ST.islemler(d, sin, ym):
                gi, ci = d.index[x["gi"]], d.index[x["ci"]]
                if gi >= pd.Timestamp("2024-01-01"):
                    T.append({"b": b, "yon": 1 if ym == "uzun" else -1, "g_t": gi, "c_t": ci, "g": float(d["Open"].iloc[x["gi"]]), "c": float(d["Open"].iloc[x["ci"]])})
    return T


def simule(T, v1, pencere, esik):
    btc = v1["BTC"]["Close"]; br = btc.pct_change(1 if pencere == "1s" else 4)
    out = {"KAPAT": [], "KARDAKI": [], "BASABAS": []}; taban, tet, yil = [], 0, []
    for x in T:
        h = v1[x["b"]]
        if x["g_t"] < h.index[0] or x["g_t"] < btc.index[0]: continue      # 1 saatlik veri bu işlemi kapsamıyor
        seg = h[(h.index >= x["g_t"]) & (h.index < x["c_t"])]
        y, g = x["yon"], x["g"]; r0 = (x["c"] / g - 1) * y - MAL
        taban.append(r0); yil.append(x["g_t"].year)
        if len(seg) < 2:
            for k in out: out[k].append(r0)
            continue
        b_ = br.reindex(seg.index)
        ters = (b_ * y <= -esik).to_numpy().copy()
        ters[-1] = False   # son mumda tetik: sonraki açılış zaten çıkış
        idx = np.flatnonzero(ters)
        if not len(idx):
            for k in out: out[k].append(r0)
            continue
        tet += 1; i = idx[0]
        acil = float(seg["Open"].iloc[i + 1]); kar_mi = (float(seg["Close"].iloc[i]) / g - 1) * y > 0
        r_kapat = (acil / g - 1) * y - MAL
        out["KAPAT"].append(r_kapat)
        out["KARDAKI"].append(r_kapat if kar_mi else r0)
        if kar_mi:   # stop girişe: sonraki mumlarda fiyat girişe değerse girişten çık (0 − maliyet)
            sonra = seg.iloc[i + 1:]
            dokun = ((sonra["Low"] <= g) if y > 0 else (sonra["High"] >= g)).to_numpy()
            out["BASABAS"].append(-MAL if dokun.any() else r0)
        else:
            out["BASABAS"].append(r0)
    taban = np.array(taban); yil = np.array(yil); sonuc = {}
    for k, v in out.items():
        v = np.array(v); d = v - taban
        t = float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))) if d.std(ddof=1) > 0 else 0.0
        sonuc[k] = {"ort": round(float(v.mean()), 5), "fark": round(float(d.mean()), 5), "t": round(t, 2),
                    "en_kotu": round(float(v.min()), 4), "kazanma": round(float((v > 0).mean()), 3),
                    "yillar": {str(a): round(float(d[yil == a].mean()), 5) for a in sorted(set(yil))}}
    return {"pencere": pencere, "esik": esik, "islem": int(len(taban)), "tetiklenen": tet,
            "kalkansiz": {"ort": round(float(taban.mean()), 5), "en_kotu": round(float(taban.min()), 4), "kazanma": round(float((taban > 0).mean()), 3)}, "kalkan": sonuc}


def calistir(cikti):
    v4, v1 = veri(); print("varlık", len(v4), flush=True)
    T = islem_seti(v4); print("işlem", len(T), flush=True)
    S = []
    for p, e in ESIKLER:
        for yon_ad, yon in (("uzun", 1), ("kisa", -1), ("hepsi", 0)):
            Tx = [x for x in T if not yon or x["yon"] == yon]
            r = simule(Tx, v1, p, e); r["yon"] = yon_ad; S.append(r)
            print(p, e, yon_ad, r["tetiklenen"], r["kalkansiz"]["ort"], {k: (v["fark"], v["t"]) for k, v in r["kalkan"].items()}, flush=True)
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "sonuc": S},
              open(os.path.join(cikti, "degerlendirme", "btc_kalkan.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
