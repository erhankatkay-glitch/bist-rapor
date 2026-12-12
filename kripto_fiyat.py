# -*- coding: utf-8 -*-
"""Sunucudan kripto fiyatları (yedek): Binance'e / OKX'e ulaşamayan telefonlar için GitHub Actions 5 dakikada bir son fiyatları
bulten/canli/kripto.json'a yazar (GitHub her ağda açık). Kapsam: hacmi en yüksek 150 USDT paritesi + oto hesaplardaki açık
kripto pozisyonları (OKX'te olanlar dahil). Biçim: {fiyat: {BAZ: [USDT fiyatı, 24 saatlik değişim, TL fiyatı ya da null]}}."""
import datetime as dt
import json
import os
import sys

import requests

H = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"


# oto hesap kaynakları (oto_sanal / bolge_radar / mtf / ema_jma / majors / ict): pozisyonlardaki coinlerin fiyatı mutlaka yazılsın
KAYNAKLAR = ("firsat", "fibo", "bolge", "mtf1s", "mtf4s", "ejmaG", "ejma4S", "majorG", "ict")


def main(cikti):
    t = requests.get("https://data-api.binance.vision/api/v3/ticker/24hr", timeout=20).json()
    usdt = {x["symbol"][:-4]: x for x in t if x["symbol"].endswith("USDT")}
    tr = {x["symbol"][:-3]: float(x["lastPrice"]) for x in t if x["symbol"].endswith("TRY")}
    sec = set(sorted(usdt, key=lambda b: -float(usdt[b]["quoteVolume"]))[:150])
    pozisyon = set()
    for ad in [f"{k}_kripto_{h}" for k in KAYNAKLAR for h in ("spot", "vadeli")]:   # bütün oto hesapların kripto pozisyonları
        try:
            j_ = requests.get(H + f"oto/{ad}.json", timeout=15).json()
            try: j_ = __import__("sifre").acik(j_)   # şifreli defter (FiboAyna / ekip)
            except BaseException: j_ = {}
            for p in (j_ or {}).get("acik", []):
                pozisyon.add(str(p["kod"]).split("/")[0])
        except Exception:
            pass
    sec |= {b for b in pozisyon if b in usdt}
    f = {b: [float(usdt[b]["lastPrice"]), round(float(usdt[b]["priceChangePercent"]) / 100, 5), tr.get(b)] for b in sec}
    eksik = [b for b in pozisyon if b not in usdt]
    if eksik:   # Binance'te olmayanlar (ör. OKB): OKX
        try:
            for x in requests.get("https://www.okx.com/api/v5/market/tickers?instType=SPOT", timeout=20).json().get("data", []):
                b, q = x["instId"].split("-")
                if q == "USDT" and b in eksik:
                    op = float(x.get("sodUtc0") or x.get("open24h") or 0)
                    f[b] = [float(x["last"]), round(float(x["last"]) / op - 1, 5) if op else 0.0, None]
        except Exception as e:
            print("OKX", str(e)[:80])
    isaret = {}   # vadeli işaret fiyatı (OKX sürekli sözleşme; Binance fapi Actions'tan engelli): vadeli pozisyonlar spotla değil bununla
    try:
        for x in requests.get("https://www.okx.com/api/v5/public/mark-price?instType=SWAP", timeout=20).json().get("data", []):
            b, q = x["instId"].split("-")[:2]
            if q == "USDT" and (b in sec or b in pozisyon):
                m, sp = float(x["markPx"] or 0), (f.get(b) or [None])[0]
                if m > 0 and not (sp and abs(m / sp - 1) > 0.10):   # spottan %10+ sapan sözleşme (aynı kısaltma, farklı coin) alınmaz
                    isaret[b] = m
                elif m > 0: print("işaret fiyatı spottan sapıyor, alınmadı:", b, m, sp)
    except Exception as e:
        print("OKX işaret", str(e)[:80])
    os.makedirs(os.path.join(cikti, "canli"), exist_ok=True)
    json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "fiyat": f, "isaret": isaret},
              open(os.path.join(cikti, "canli", "kripto.json"), "w"), separators=(",", ":"))
    print(len(f), "kripto fiyatı")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "cikti")
