# -*- coding: utf-8 -*-
"""Türev haritası: (1) gamma pozisyonu (GEX) — SPY, QQQ (Yahoo opsiyon zinciri) ve BTC, ETH (Deribit);
(2) tahmini likidasyon / stop yoğunlaşmaları — BTC, ETH, SOL, XRP (Binance spot mumları, herkese açık veri).

GEX (piyasa yapıcı varsayımı: müşteriler call alır / put alır, yapıcı karşı tarafta): her kullanım fiyatında
  gamma × açık pozisyon × çarpan × S² × %1 ; call'lar +, put'lar −. Toplam pozitifse yapıcılar düşüşte alıp yükselişte
  satar (oynaklık bastırılır), negatifse hareketi büyütür. "Gamma dönüş seviyesi": toplam GEX'in işaret değiştirdiği fiyat.
  Call duvarı: en büyük pozitif GEX'li kullanım fiyatı (direnç), put duvarı: en büyük negatif GEX'li (destek).
Likidasyon (tahmini; borsaların gerçek pozisyon defteri herkese açık değildir): son 30 günün saatlik mumlarında işlem gören
  hacmin bir kısmının 10x / 25x / 50x / 100x kaldıraçla açıldığı varsayılır; uzunların tasfiye fiyatı giriş × (1 − 1/k + bakım),
  kısaların giriş × (1 + 1/k − bakım). Fiyatın sonradan geçtiği (süpürülmüş) seviyeler silinir; kalanlar %0,5'lik kovalarda toplanır.
  Bu, Coinglass vb. ısı haritalarının da kullandığı türden bir tahmindir; kesin değildir.
Kullanım: python turev.py <cikti> → turev/ozet.json. Yatırım tavsiyesi değildir."""
import datetime as dt
import json
import math
import os
import sys

import numpy as np

KALDIRAC = ((10, 0.30), (25, 0.30), (50, 0.25), (100, 0.15))   # (kaldıraç, hacim payı)
BAKIM = 0.005


def _N(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def _n(x): return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)


def gamma(S, K, T, s):
    if T <= 0 or s <= 0 or S <= 0 or K <= 0: return 0.0
    d1 = (math.log(S / K) + 0.5 * s * s * T) / (s * math.sqrt(T))
    return _n(d1) / (S * s * math.sqrt(T))


def gex_hesap(sozlesmeler, S, carpan):
    """sozlesmeler: [{K, T, iv, oi, tip}] → özet."""
    if not sozlesmeler: return None
    def toplam(s_):
        return sum((1 if x["tip"] == "C" else -1) * gamma(s_, x["K"], x["T"], x["iv"]) * x["oi"] * carpan * s_ * s_ * 0.01 for x in sozlesmeler)
    by, bc, bp = {}, {}, {}
    for x in sozlesmeler:
        g = gamma(S, x["K"], x["T"], x["iv"]) * x["oi"] * carpan * S * S * 0.01
        if x["tip"] == "C": bc[x["K"]] = bc.get(x["K"], 0.0) + g
        else: bp[x["K"]] = bp.get(x["K"], 0.0) + g
        by[x["K"]] = by.get(x["K"], 0.0) + (g if x["tip"] == "C" else -g)
    top = sum(by.values())
    izgara = np.linspace(S * 0.85, S * 1.15, 61); deg = [toplam(s_) for s_ in izgara]; donus = None
    for i in range(1, len(izgara)):
        if (deg[i - 1] < 0) != (deg[i] < 0):
            donus = float(izgara[i - 1] + (izgara[i] - izgara[i - 1]) * abs(deg[i - 1]) / (abs(deg[i - 1]) + abs(deg[i]))); break
    yakin = {k: v for k, v in by.items() if S * 0.8 <= k <= S * 1.2}
    cw = max((k for k in bc if S <= k <= S * 1.2), key=lambda k: bc[k], default=None)     # call duvarı: fiyatın üstündeki en büyük call gamması
    pw = max((k for k in bp if S * 0.8 <= k <= S), key=lambda k: bp[k], default=None)     # put duvarı: fiyatın altındaki en büyük put gamması
    dagilim = sorted(yakin.items())
    return {"fiyat": round(S, 4), "toplam_gex": round(top, 0), "rejim": "pozitif" if top > 0 else "negatif", "donus": round(donus, 2) if donus else None,
            "call_duvari": cw, "put_duvari": pw, "dagilim": [[k, round(v, 0)] for k, v in dagilim],
            "yorum": ("Pozitif gamma: piyasa yapıcılar düşüşte alıp yükselişte satar; fiyat duvarlar arasında daha sakin seyretme eğiliminde."
                      if top > 0 else "Negatif gamma: piyasa yapıcılar hareketin yönünde işlem yapar; sert ve hızlı hareket riski yüksek.")
                     + (f" Dönüş seviyesi ≈ {donus:,.0f}." if donus else "")}


def gex_abd(sembol, gun=45):
    import yfinance as yf
    t = yf.Ticker(sembol); S = float(t.fast_info["lastPrice"]); simdi = dt.datetime.now(dt.timezone.utc); L = []
    for v in (t.options or [])[:10]:
        vd = dt.datetime.fromisoformat(v).replace(tzinfo=dt.timezone.utc) + dt.timedelta(hours=20)
        T = (vd - simdi).total_seconds() / (365 * 86400)
        if T <= 0 or T * 365 > gun: continue
        z = t.option_chain(v)
        for tip, df in (("C", z.calls), ("P", z.puts)):
            for _, r in df.iterrows():
                oi = float(r.get("openInterest") or 0); iv = float(r.get("impliedVolatility") or 0)
                if oi > 0 and 0.01 < iv < 5: L.append({"K": float(r["strike"]), "T": T, "iv": iv, "oi": oi, "tip": tip})
    return gex_hesap(L, S, 100)


def gex_kripto(cur, gun=45):
    import opsiyon as OP
    simdi = dt.datetime.now(dt.timezone.utc)
    E = [x for x in OP.enstrumanlar(cur) if x["vade"] > simdi and (x["vade"] - simdi).days <= gun]
    S = float(OP._al("get_index_price", index_name=f"{cur.lower()}_usd")["index_price"])
    L = [{"K": x["strike"], "T": (x["vade"] - simdi).total_seconds() / (365 * 86400), "iv": x["iv"], "oi": x["oi"], "tip": x["tip"]} for x in E if x["oi"] > 0 and x["iv"] > 0]
    return gex_hesap(L, S, 1)


def likidasyon(sembol, saat=720, kova=0.005):
    import requests
    r = requests.get("https://data-api.binance.vision/api/v3/klines", params={"symbol": sembol, "interval": "1h", "limit": min(1000, saat)}, timeout=30)
    k = r.json(); H = np.array([float(x[2]) for x in k]); Lw = np.array([float(x[3]) for x in k]); C = np.array([float(x[4]) for x in k])
    V = np.array([float(x[7]) for x in k])   # USDT cinsinden hacim
    S = C[-1]; n = len(C)
    # her mumdan sonra görülen en düşük / en yüksek (süpürme kontrolü)
    sonra_dusuk = np.minimum.accumulate(Lw[::-1])[::-1]; sonra_yuksek = np.maximum.accumulate(H[::-1])[::-1]
    uzun, kisa = {}, {}
    for i in range(n - 1):
        p = (H[i] + Lw[i] + C[i]) / 3; v = V[i] * 0.5
        for lev, pay in KALDIRAC:
            lu = p * (1 - 1 / lev + BAKIM); lk = p * (1 + 1 / lev - BAKIM)
            if sonra_dusuk[i + 1] > lu:   # henüz süpürülmemiş uzun tasfiyesi (fiyatın altında)
                b = round(math.log(lu / S) / kova); uzun[b] = uzun.get(b, 0) + v * pay
            if sonra_yuksek[i + 1] < lk:
                b = round(math.log(lk / S) / kova); kisa[b] = kisa.get(b, 0) + v * pay
    def liste(d, yon):
        L = [(S * math.exp(b * kova), v) for b, v in d.items() if (b < 0 if yon < 0 else b > 0) and abs(b * kova) <= 0.25]
        mx = max((v for _, v in L), default=1)
        L.sort(key=lambda x: -x[1])
        return [{"fiyat": round(p, 6), "uzaklik": round(p / S - 1, 4), "guc": round(v / mx, 3), "hacim": round(v, 0)} for p, v in L[:8]]
    alt, ust = liste(uzun, -1), liste(kisa, 1)
    return {"fiyat": S, "alt": sorted(alt, key=lambda x: -x["fiyat"]), "ust": sorted(ust, key=lambda x: x["fiyat"]),
            "dagilim": [[round(S * math.exp(b * kova), 6), round(v, 0), "uzun"] for b, v in sorted(uzun.items()) if abs(b * kova) <= 0.2] +
                       [[round(S * math.exp(b * kova), 6), round(v, 0), "kisa"] for b, v in sorted(kisa.items()) if abs(b * kova) <= 0.2]}


def calistir(cikti):
    os.makedirs(os.path.join(cikti, "turev"), exist_ok=True)
    o = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "gex": {}, "likidasyon": {}}
    for ad, fn in (("SPY", lambda: gex_abd("SPY")), ("QQQ", lambda: gex_abd("QQQ")), ("BTC", lambda: gex_kripto("BTC")), ("ETH", lambda: gex_kripto("ETH"))):
        try: o["gex"][ad] = fn(); print(ad, "GEX", {k: v for k, v in (o["gex"][ad] or {}).items() if k != "dagilim"})
        except Exception as x: print("GEX alınamadı:", ad, x, file=sys.stderr)
    for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT"):
        try: o["likidasyon"][s] = likidasyon(s); print(s, "alt", o["likidasyon"][s]["alt"][:2], "üst", o["likidasyon"][s]["ust"][:2])
        except Exception as x: print("likidasyon alınamadı:", s, x, file=sys.stderr)
    json.dump(o, open(os.path.join(cikti, "turev", "ozet.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=float)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
