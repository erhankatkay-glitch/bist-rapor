# -*- coding: utf-8 -*-
"""Hazır zaman serisi tahmin modellerinin (Kronos, TimesFM 2.5) kripto masası için sınaması. Geçmezse KULLANILMAZ.

Modeller eğitilmez (hazır ağırlıklar, sıfır atış). Her coin için geçmişte belirli günlerde (yalnız o güne kadarki 400 günlük mumla)
1 ve 5 günlük kapanış tahmini alınır; tahminin yönü = işlem yönü.
Kapılar (hepsi şart; ikisi de "ek bilgi" olarak masaya ancak böyle girer):
  - yön isabeti %50'nin anlamlı üstünde (z ≥ 2)
  - yönlü getiri ortalaması artı, haftaya göre kümelenmiş t ≥ 2
  - iki yarıda da artı
  - basit momentum tabanından (son 5 günün yönü) iyi
Çıktı: bulten/degerlendirme/tahmin_modeli.json. Kullanım: python tahmin_modeli_test.py <cikti> [kronos timesfm]"""
import datetime as dt
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

COIN = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "LTC"]
BAGLAM, ADIM, UFUK = 400, int(os.environ.get("TM_ADIM", "4")), (1, 5)


def log(*a): print(*a, flush=True)


def veri():
    import ict_test as IT
    out = {}
    for b in COIN:
        try:
            d = IT.binance(b, "1d", "2021-01-01")
            d["Volume"] = 0.0
            out[b] = d
        except Exception as x: log("veri", b, x)
    return out


def noktalar(d):
    n = len(d); return list(range(BAGLAM, n - max(UFUK), ADIM))


# ------------------------------------------------------------------ modeller (her biri: {(coin, i): {h: tahmini kapanış}})
def kronos(V):
    sys.path.insert(0, os.path.abspath("kronos_kod"))
    from model import Kronos, KronosTokenizer, KronosPredictor
    tok = KronosTokenizer.from_pretrained("NeoQuasar/Kronos-Tokenizer-base"); m = Kronos.from_pretrained("NeoQuasar/Kronos-small")
    P = KronosPredictor(m, tok, device="cpu", max_context=512); out = {}; t0 = time.time()
    for b, d in V.items():
        x = d.rename(columns=str.lower).reset_index().rename(columns={"index": "ts"}); x.columns = ["ts"] + list(x.columns[1:])
        for i in noktalar(d):
            h = x.iloc[i - BAGLAM + 1:i + 1]; ts = pd.Series(pd.to_datetime(h["ts"].values))
            yt = pd.Series(pd.date_range(ts.iloc[-1] + pd.Timedelta(days=1), periods=max(UFUK), freq="D"))
            try:
                p = P.predict(df=h[["open", "high", "low", "close", "volume"]].reset_index(drop=True), x_timestamp=ts, y_timestamp=yt,
                              pred_len=max(UFUK), T=1.0, top_p=0.9, sample_count=1, verbose=False)
                c = p["close"].to_numpy(float); out[(b, i)] = {u: float(c[u - 1]) for u in UFUK}
            except TypeError:
                p = P.predict(df=h[["open", "high", "low", "close", "volume"]].reset_index(drop=True), x_timestamp=ts, y_timestamp=yt,
                              pred_len=max(UFUK), T=1.0, top_p=0.9, sample_count=1)
                c = p["close"].to_numpy(float); out[(b, i)] = {u: float(c[u - 1]) for u in UFUK}
        log("kronos", b, len(out), round(time.time() - t0), "sn")
    return out


def timesfm(V):
    import torch
    from transformers import TimesFm2_5ModelForPrediction
    m = TimesFm2_5ModelForPrediction.from_pretrained("google/timesfm-2.5-200m-transformers").to(torch.float32).eval(); out = {}; t0 = time.time()
    for b, d in V.items():
        c = d["Close"].to_numpy(float); I = noktalar(d)
        for k in range(0, len(I), 32):
            parti = I[k:k + 32]
            with torch.no_grad():
                r = m(past_values=[torch.tensor(c[i - BAGLAM + 1:i + 1], dtype=torch.float32) for i in parti])
            mp = getattr(r, "mean_predictions", None)
            if mp is None: mp = r[0]
            mp = mp.detach().cpu().numpy()
            for j, i in enumerate(parti): out[(b, i)] = {u: float(mp[j, u - 1]) for u in UFUK}
        log("timesfm", b, len(out), round(time.time() - t0), "sn")
    return out


# ------------------------------------------------------------------ sınama
def sina(V, T, ad):
    sonuc = {"model": ad, "tahmin": len(T)}
    for u in UFUK:
        satir = []
        for (b, i), p in T.items():
            d = V[b]; c = d["Close"].to_numpy(float)
            if i + u >= len(c): continue
            yon = 1 if p[u] > c[i] else -1; mom = 1 if c[i] > c[i - 5] else -1; g = c[i + u] / c[i] - 1
            satir.append((str(d.index[i])[:10], yon, yon * g, mom * g, d.index[i]))
        if len(satir) < 100: sonuc[f"{u}g"] = {"karar": "az veri", "n": len(satir)}; continue
        D = pd.DataFrame(satir, columns=["gun", "yon", "r", "mom", "t"]).sort_values("t")
        isabet = float((D["r"] > 0).mean()); z = (isabet - 0.5) / math.sqrt(0.25 / len(D))
        # 5 günlük ufuk 4 günde bir: ardışık örnekler örtüşür → HAFTAYA göre kümelenmiş hata + az küme düzeltmesi (12.12.2026)
        gun = (D["r"] - D["r"].mean()).groupby(pd.to_datetime(D["gun"]).dt.strftime("%G-%V")).sum().to_numpy(); G_ = max(len(gun), 2)
        se = math.sqrt(float((gun ** 2).sum()) * G_ / (G_ - 1)) / len(D)
        t = float(D["r"].mean() / se) if se > 0 else 0.0
        y1, y2 = D["r"].iloc[: len(D) // 2].mean(), D["r"].iloc[len(D) // 2:].mean()
        neden = []
        if z < 2: neden.append(f"yön isabeti %{isabet * 100:.1f} (z {z:.1f} < 2)")
        if t < 2: neden.append(f"t {t:.2f} < 2")
        if y1 <= 0 or y2 <= 0: neden.append(f"yarılardan biri eksi ({y1:+.4f} / {y2:+.4f})")
        if D["r"].mean() <= D["mom"].mean(): neden.append(f"momentum tabanını geçemedi ({D['r'].mean():+.4f} ≤ {D['mom'].mean():+.4f})")
        sonuc[f"{u}g"] = {"n": int(len(D)), "isabet": round(isabet, 4), "z": round(z, 2), "ort_getiri": round(float(D["r"].mean()), 5), "t": round(t, 2),
                          "yari": [round(float(y1), 5), round(float(y2), 5)], "momentum_ort": round(float(D["mom"].mean()), 5),
                          "uzun_oran": round(float((D["yon"] > 0).mean()), 3), "karar": "geçti" if not neden else "kaldı", "neden": neden}
        log(ad, f"{u}g", sonuc[f"{u}g"])
    sonuc["karar"] = "geçti" if any((sonuc.get(f"{u}g") or {}).get("karar") == "geçti" for u in UFUK) else "kaldı"
    return sonuc


def calistir(cikti, modeller):
    V = veri(); log("coin", len(V)); S = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "aciklama": __doc__,
                                          "coin": list(V), "baglam_gun": BAGLAM, "adim_gun": ADIM, "sonuc": {}}
    yol = os.path.join(cikti, "degerlendirme", "tahmin_modeli.json"); os.makedirs(os.path.dirname(yol), exist_ok=True)
    for ad in modeller:
        try:
            T = {"kronos": kronos, "timesfm": timesfm}[ad](V); S["sonuc"][ad] = sina(V, T, ad)
        except Exception as x:
            import traceback; traceback.print_exc(); S["sonuc"][ad] = {"karar": "çalışmadı", "hata": f"{type(x).__name__}: {str(x)[:200]}"}
        json.dump(S, open(yol, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    log("bitti", {k: v.get("karar") for k, v in S["sonuc"].items()})


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2:] or ["kronos", "timesfm"])
