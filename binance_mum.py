# -*- coding: utf-8 -*-
"""Binance USDT-M VADELİ verisi — kullanıcının ücretsiz Oracle sunucusunda (Frankfurt) çalışır (GitHub'ın ABD sunucularına Binance kapalı).
Saatte bir:
  • vadeli_mum/liste.json : bütün işlemdeki USDT sürekli vadeli sözleşmeler (baz → sembol, fiyat çarpanı) + 24 saatlik VADELİ hacim ($)
  • vadeli_mum/<BAZ>.json.gz : başka ücretsiz kaynakta (Binance spot, OKX, Hyperliquid) mumu olmayan vadeli coinlerin KAPANMIŞ mumları
    (15 dk 300, 1 saat 760, 4 saat 600, günlük 600; alıcı payı dahil) — Kripto Vadeli Ekibi (kv_masa.mumlar) okur.
Yalnız herkese açık uçlar (anahtar gerekmez). Kullanım: python binance_mum.py <cikti>"""
import gzip
import json
import os
import sys
import time

import requests

F = "https://fapi.binance.com"
ARALIK = {"15m": 300, "1h": 760, "4h": 600, "1d": 600}
EN_COK = 120          # en çok bu kadar coin (hacme göre); 1 GB RAM'li küçük sunucu ve yayın boyutu için
HACIM_MIN = 1e6


def _get(url, **p):
    for d in range(3):
        try:
            r = requests.get(url, params=p, timeout=20)
            if r.status_code == 200: return r.json()
            if r.status_code in (418, 429): time.sleep(5 * (d + 1))
        except Exception:
            time.sleep(1 + d)
    return None


def baz_adi(b):
    b = str(b).upper()
    for on, c in (("1000000", 1_000_000), ("1000", 1000), ("1M", 1_000_000)):
        if b.startswith(on) and len(b) > len(on) and b[len(on):].isalpha(): return b[len(on):], c
    return b, 1


def isaret(cikti):
    """5 dakikada bir: bütün Binance USDT-M işaret fiyatları tek istekte (/fapi/v1/premiumIndex) → vadeli_mum/isaret.json.
    ABD sunucusundaki ekip, yalnız Binance vadelide olan coinlerin fiyatını buradan alır (stop / giriş için)."""
    os.makedirs(os.path.join(cikti, "vadeli_mum"), exist_ok=True)
    P = _get(F + "/fapi/v1/premiumIndex") or []
    out = {}
    for x in P:
        sm = str(x.get("symbol", ""))
        if not sm.endswith("USDT"): continue
        b, c = baz_adi(sm[:-4]); px = float(x.get("markPrice") or 0)
        if px > 0: out[b] = px / c
    json.dump({"zaman": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()), "isaret": out}, open(os.path.join(cikti, "vadeli_mum", "isaret.json"), "w"),
              separators=(",", ":"))
    print("işaret fiyatı", len(out))


def calistir(cikti):
    t0 = time.time(); os.makedirs(os.path.join(cikti, "vadeli_mum"), exist_ok=True)
    isaret(cikti)
    ex = _get(F + "/fapi/v1/exchangeInfo")
    if not ex: print("Binance vadeli listesi alınamadı"); return
    sem = {}
    for s in ex.get("symbols", []):
        if s.get("status") == "TRADING" and s.get("contractType") == "PERPETUAL" and s.get("quoteAsset") == "USDT":
            b, c = baz_adi(s.get("baseAsset")); sem[b] = (s["symbol"], c)
    hac = {x["symbol"]: float(x.get("quoteVolume") or 0) for x in (_get(F + "/fapi/v1/ticker/24hr") or [])}
    liste = {b: {"sembol": sm, "carpan": c, "hacim": round(hac.get(sm, 0.0))} for b, (sm, c) in sem.items()}
    # başka ücretsiz kaynakta mumu olanlar: Binance spot, OKX USDT-SWAP, Hyperliquid
    spot = {s["baseAsset"].upper() for s in (_get("https://api.binance.com/api/v3/exchangeInfo") or {}).get("symbols", [])
            if s.get("quoteAsset") == "USDT" and s.get("status") == "TRADING"}
    okx = set()
    for x in (_get("https://www.okx.com/api/v5/public/instruments", instType="SWAP") or {}).get("data", []):
        b_, q_ = x["instId"].split("-")[:2]
        if q_ == "USDT": okx.add(b_.upper())
    hl = set()
    try:
        for u in requests.post("https://api.hyperliquid.xyz/info", json={"type": "meta"}, timeout=15).json().get("universe", []):
            n_ = str(u["name"]); hl.add((n_[1:] if n_.startswith("k") and n_[1:].isupper() else n_).upper())
    except Exception: pass
    eksik = sorted([b for b, x in liste.items() if b not in spot and b not in okx and b not in hl and x["hacim"] >= HACIM_MIN],
                   key=lambda b: -liste[b]["hacim"])[:EN_COK]
    simdi = time.time() * 1000; yazilan = []
    for b in eksik:
        sm, c = sem[b]; out = {"sembol": sm, "carpan": c}
        for a, n in ARALIK.items():
            k = _get(F + "/fapi/v1/klines", symbol=sm, interval=a, limit=min(n + 1, 1500)) or []
            # [açılış, O, H, L, C, hacim, kapanış, ...]; yalnız kapanmış mumlar; fiyat çarpanı (1000PEPE) baz birimine çevrilir
            out[a] = [[int(x[0]), float(x[1]) / c, float(x[2]) / c, float(x[3]) / c, float(x[4]) / c, float(x[5]) * c, float(x[9]) * c] for x in k if int(x[6]) < simdi][-n:]
        if out["1h"]:
            with gzip.open(os.path.join(cikti, "vadeli_mum", f"{b}.json.gz"), "wt", encoding="utf-8") as f:
                json.dump(out, f, separators=(",", ":"))
            yazilan.append(b)
        time.sleep(0.15)
    json.dump({"zaman": time.strftime("%Y-%m-%dT%H:%M+00:00", time.gmtime()), "sozlesme": liste, "mumlu": yazilan,
               "kaynak": "Binance USDT-M (Oracle sunucusu)"}, open(os.path.join(cikti, "vadeli_mum", "liste.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    print("sözleşme", len(liste), "· başka kaynakta mumu olmayan", len(eksik), "· yazılan", len(yazilan), "·", round(time.time() - t0), "sn")


if __name__ == "__main__":
    mod = sys.argv[2] if len(sys.argv) > 2 else "tam"
    (isaret if mod == "isaret" else calistir)(sys.argv[1] if len(sys.argv) > 1 else "cikti")
