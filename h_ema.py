# -*- coding: utf-8 -*-
"""FiboAyna v152'nin H34 / H55 çizgileri: SAATLİK EMA 34 ve EMA 55 (göstergede yalnız çizim; puana / karara girmez).
Uygulamadaki FiboAyna grafiklerinde son mumdan kısa çizgi + "H55 (değer)" / "H34 (değer)" etiketi olarak gösterilir.
Kaynak: BIST / ABD / emtia Yahoo saatlik (60 gün), kripto Binance saatlik. Yalnız FiboAyna grafiği olan varlıklar (fibo/s_<pz>/).
Çıktı: fibo/h_<pz>.json = {"zaman", "deger": {kod: [h34, h55]}}. Kullanım: python h_ema.py <cikti> [pz ...]"""
import datetime as dt
import json
import os
import sys
import time

import pandas as pd
import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
EMTIA = {"ALTIN": "GC=F", "GUMUS": "SI=F", "PLATIN": "PL=F", "PALADYUM": "PA=F", "BAKIR": "HG=F", "BRENT": "BZ=F", "WTI": "CL=F",
         "DOGALGAZ": "NG=F", "BUGDAY": "ZW=F", "MISIR": "ZC=F", "SOYA": "ZS=F", "KAHVE": "KC=F", "KAKAO": "CC=F", "SEKER": "SB=F", "PAMUK": "CT=F"}
ONS_GRAM = 31.1034768


def kodlar(pz):
    """FiboAyna grafiği olan varlıklar: GitHub ağacından fibo/s_<pz>/ dosya adları."""
    r = requests.get("https://api.github.com/repos/erhankatkay-glitch/bist-rapor/git/trees/bulten?recursive=1", timeout=60,
                     headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"} if os.environ.get("GITHUB_TOKEN") else {}).json()
    on = f"fibo/s_{pz}/"
    return [x["path"][len(on):-5] for x in r.get("tree", []) if x["path"].startswith(on) and x["path"].endswith(".json")]


def _ema(c):
    c = c.dropna()
    if len(c) < 60: return None
    return [round(float(c.ewm(span=34, adjust=False).mean().iloc[-1]), 6), round(float(c.ewm(span=55, adjust=False).mean().iloc[-1]), 6)]


def yahoo(semboller):
    import yfinance as yf
    out = {}
    for i in range(0, len(semboller), 200):
        parca = semboller[i:i + 200]
        try:
            d = yf.download(parca, period="60d", interval="1h", auto_adjust=True, progress=False, group_by="ticker", threads=True)
        except Exception as ex:
            print("yahoo", ex); continue
        for s in parca:
            try:
                c = d[s]["Close"] if len(parca) > 1 else d["Close"]
                if isinstance(c, pd.DataFrame): c = c.iloc[:, 0]
                out[s] = c
            except Exception:
                pass
    return out


def binance(baz):
    try:
        import bist_kripto as KR
        r = KR._get(f"{KR.BINANCE}/klines", symbol=f"{baz}USDT", interval="1h", limit=300)
        return pd.Series([float(x[4]) for x in r]) if r else None
    except Exception:
        return None


def calistir(cikti, pzler):
    os.makedirs(os.path.join(cikti, "fibo"), exist_ok=True)
    for pz in pzler:
        try: K = kodlar(pz) if pz != "ana" else []
        except Exception as ex: print("liste", pz, ex); continue
        deger = {}
        if pz == "ana":   # ana göstergeler (ana_grafik.LISTE): endeksler, $ / TL dönüşümlü olanlar
            import ana_grafik as AG
            es = {}
            for k, v in AG.LISTE.items():
                kay = v[4]; s_ = kay[1] if kay[0] == "yahoo" else EMTIA.get(kay[1]) or {"GRAMALTIN": "GC=F", "GRAMGUMUS": "SI=F"}.get(kay[1])
                es[k] = (s_, v[5] or ("gram" if kay[1] in ("GRAMALTIN", "GRAMGUMUS") else None))
            Y = yahoo(sorted({x[0] for x in es.values() if x[0]} | {"USDTRY=X"}))
            kur = Y.get("USDTRY=X")
            for k, (s_, dn) in es.items():
                if not s_ or s_ not in Y: continue
                c = Y[s_]
                if dn and kur is not None:
                    kr = kur.reindex(c.index, method="ffill")
                    c = c / kr if dn == "usd" else c * kr / (ONS_GRAM if dn == "gram" else 1.0)
                v = _ema(c)
                if v: deger[k] = v
        elif pz == "kripto":
            for k in K:
                b = k.split("-")[0].replace("_OKX", "")
                c = binance(b); v = _ema(c) if c is not None else None
                if v: deger[k] = v
                time.sleep(0.03)
        else:
            es = {k: (k + ".IS" if pz == "bist" else k.replace("_US", "").replace("_", "-") if pz == "abd" else EMTIA.get(k)) for k in K}
            if pz == "emtia": es.update({"GRAMALTIN": "GC=F", "GRAMGUMUS": "SI=F"})
            Y = yahoo(sorted({v for v in es.values() if v} | ({"USDTRY=X"} if pz == "emtia" else set())))
            for k, s in es.items():
                if not s or s not in Y: continue
                c = Y[s]
                if k in ("GRAMALTIN", "GRAMGUMUS") and "USDTRY=X" in Y:   # TL / gram: ons fiyatı × dolar kuru / 31,10
                    c = (c * Y["USDTRY=X"].reindex(c.index, method="ffill") / ONS_GRAM)
                v = _ema(c)
                if v: deger[k] = v
        json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "pz": pz, "deger": deger},
                  open(os.path.join(cikti, "fibo", f"h_{pz}.json"), "w", encoding="utf-8"), separators=(",", ":"))
        print(pz, len(K), "varlık,", len(deger), "H34/H55")


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2:] or ["ana", "bist", "abd", "emtia", "kripto"])
