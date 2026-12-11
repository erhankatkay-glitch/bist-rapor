# -*- coding: utf-8 -*-
"""finBERT (ProsusAI/finbert, ücretsiz, açık model) haber duygusu → kripto fiyatı: işe yarıyor mu? Anahtar kelime kurallarıyla kıyas.

Haberler: Cointelegraph site haritası (son ~6 ay; başlık yoksa adres metninden). Coin eşleştirme başlıktan (BTC, ETH, SOL, XRP, BNB, DOGE;
coin adı geçmeyen genel piyasa haberleri BTC'ye). Sonuç: yayından sonraki ilk saatlik mumun açılışından 4 ve 24 saat sonrası getiri.
Kıyas: finBERT olumlu − olumsuz farkı; aynı haberlerde anahtar kelime kuralı; t ≥ 2 ve iki yarıda aynı işaret = "işe yarar"
(haber kalkanı / masa uzmanı için). Çıktı: degerlendirme/finbert.json. Kullanım: python haber_finbert_test.py <cikti> [ay]"""
import datetime as dt
import json
import math
import os
import re
import sys
import time

import numpy as np
import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0 (KATKAY research)"}
COIN = {"BTC": ["bitcoin", "btc"], "ETH": ["ethereum", "ether", "eth"], "SOL": ["solana", "sol"], "XRP": ["xrp", "ripple"], "BNB": ["bnb", "binance coin"],
        "DOGE": ["dogecoin", "doge"]}
KURAL = [(r"\b(hack|exploit|drained|stolen|breach)", -1), (r"\bdelist", -1), (r"\b(ban|bans|banned|crackdown)\b", -1),
         (r"\b(lawsuit|sues|sued|charged|fraud|probe)", -1), (r"\b(rate hike|hikes|hawkish)", -1), (r"\b(sells|sold|dumps|outflow)", -1),
         (r"\b(plunge|crash|slump|tumble|falls|drops|slips|sinks)", -1), (r"liquidat", -1),
         (r"\b(approv|green light|legaliz)", 1), (r"\betf\b.*\b(inflow|launch)", 1), (r"\b(rate cut|cuts rates|dovish)", 1),
         (r"\b(buys|bought|acquires|adds|accumulat|inflow)", 1), (r"\b(surge|soar|rall|record high|all-time high|jumps|climbs|bounces)", 1),
         (r"\b(partner|integrat|adopt|lists|listing)", 1)]


def log(*a): print(*a, flush=True)


def basliklar(ay=6):
    """GDELT (ücretsiz, dakika hassasiyetinde yayın zamanı) İngilizce haber başlıkları: bitcoin / ethereum / crypto, 3 günlük pencerelerle.
    (Cointelegraph site haritasında eski haberlerin yayın zamanı yok: hepsi aynı güncelleme tarihini taşıyordu.)"""
    out = set(); bit = dt.datetime.utcnow(); bas = bit - dt.timedelta(days=31 * ay); t0 = time.time()
    for q in ("bitcoin", "crypto"):
        if time.time() - t0 > 40 * 60: log("başlık toplama 40 dakikayı geçti: kalan sorgular atlandı"); break
        t = bas
        while t < bit:
            t2 = min(t + dt.timedelta(days=3), bit)
            prm = {"query": f'{q} sourcelang:english', "mode": "artlist", "maxrecords": 250, "format": "json", "sort": "datedesc",
                   "startdatetime": t.strftime("%Y%m%d%H%M%S"), "enddatetime": t2.strftime("%Y%m%d%H%M%S")}
            for dene in range(2):
                try:
                    j = requests.get("https://api.gdeltproject.org/api/v2/doc/doc", params=prm, headers=UA, timeout=25).json(); break
                except Exception:
                    j = {}; time.sleep(6)
            for x in j.get("articles") or []:
                try: out.add((pd.Timestamp(x["seendate"]).tz_localize(None) if pd.Timestamp(x["seendate"]).tzinfo is None else pd.Timestamp(x["seendate"]).tz_convert(None), x["title"].strip()))
                except Exception: pass
            t = t2; time.sleep(5.5)
    out = sorted({b_: (t_, b_) for t_, b_ in out}.values()); log("başlık", len(out), "ilk", out[0][0] if out else None, "son", out[-1][0] if out else None)
    return out


def eslestir(b):
    m = b.lower(); cs = [c for c, ad in COIN.items() if any(re.search(r"\b" + re.escape(a) + r"\b", m) for a in ad)]
    return cs or ["BTC"]


def kural(b):
    m = b.lower(); s = sum(y for d, y in KURAL if re.search(d, m)); return int(np.sign(s))


def mumlar(baz, bas):
    import bist_kripto as KR
    out, t = [], int(bas.timestamp() * 1000)
    for _ in range(30):
        r = KR._get(f"{KR.BINANCE}/klines", symbol=f"{baz}USDT", interval="1h", startTime=t, limit=1000)
        if not r: break
        out += r; t = r[-1][0] + 1
        if len(r) < 1000: break
    d = pd.DataFrame(out).iloc[:, :5]; d.columns = ["t", "o", "h", "l", "c"]; d.index = pd.to_datetime(d["t"], unit="ms")
    return d[["o", "c"]].astype(float)


def ist(v):
    v = np.asarray(v, float); v = v[np.isfinite(v)]
    if len(v) < 10: return {"n": int(len(v))}
    return {"n": int(len(v)), "ort": round(float(v.mean()), 5), "t": round(float(v.mean() / (v.std(ddof=1) / math.sqrt(len(v)))), 2)}


def calistir(cikti, ay=6):
    H = basliklar(ay)
    if not H: log("başlık alınamadı"); return
    if len(H) > 8000:   # süre sınırı: en çok 8000 başlık (zamana yayılmış eşit örnek)
        H = [H[i] for i in np.linspace(0, len(H) - 1, 8000).astype(int)]
    log("finBERT'e giden başlık", len(H))
    from transformers import pipeline
    clf = pipeline("text-classification", model="ProsusAI/finbert", truncation=True)
    E = {"positive": 1, "negative": -1, "neutral": 0}
    fb = []
    for i in range(0, len(H), 64):
        r = clf([b for _, b in H[i:i + 64]])
        fb += [(E.get(x["label"], 0), float(x["score"])) for x in r]
    bas = H[0][0] - pd.Timedelta(days=2); M = {c: mumlar(c, bas) for c in COIN}
    K = []
    for (t, b), (s, p) in zip(H, fb):
        for c in eslestir(b):
            d = M.get(c)
            if d is None or not len(d): continue
            i = d.index.searchsorted(t.ceil("h"))
            if i + 24 >= len(d): continue
            g = d["o"].iloc[i]; K.append({"t": t, "coin": c, "fb": s, "guven": p, "kural": kural(b),
                                           "r4": d["c"].iloc[i + 3] / g - 1, "r24": d["c"].iloc[i + 23] / g - 1})
    D = pd.DataFrame(K); log("eşleşen", len(D))
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "haber": len(H), "eslesen": int(len(D)), "ay": ay, "sonuc": {}}
    yari = D["t"].sort_values().iloc[len(D) // 2]
    for ad, kol, sec in (("finBERT", "fb", D["guven"] >= 0.7), ("anahtar kelime", "kural", np.ones(len(D), bool))):
        X = D[sec]
        for uf in ("r4", "r24"):
            # yön × getiri: olumlu haberde uzun, olumsuzda kısa varsayımı (nötr dışı); maliyet yok — yalnız bilgi değeri
            y = X[X[kol] != 0]; v = (y[kol] * y[uf]).to_numpy()
            a, b_ = y[y["t"] < yari], y[y["t"] >= yari]
            out["sonuc"][f"{ad} {uf}"] = {"hepsi": ist(v), "ilk_yari": ist((a[kol] * a[uf]).to_numpy()), "ikinci_yari": ist((b_[kol] * b_[uf]).to_numpy()),
                                          "olumlu": ist(X[X[kol] > 0][uf]), "olumsuz": ist(X[X[kol] < 0][uf]), "notr": ist(X[X[kol] == 0][uf])}
    for k, v in out["sonuc"].items():
        h, a, b_ = v["hepsi"], v["ilk_yari"], v["ikinci_yari"]
        v["karar"] = "işe yarar" if (h.get("t") or 0) >= 2 and (a.get("ort") or 0) > 0 and (b_.get("ort") or 0) > 0 else "işe yaramaz"
        log(k, v["karar"], h)
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "finbert.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", int(sys.argv[2]) if len(sys.argv) > 2 else 6)
