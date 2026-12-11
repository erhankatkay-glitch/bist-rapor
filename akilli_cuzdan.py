# -*- coding: utf-8 -*-
"""Akıllı cüzdanlar (Hyperliquid, zincir üstü, ücretsiz): kalıcı olarak kârlı vadeli hesapların ŞU ANKİ net pozisyonları.
Fikir (Mr.Rakun, 11.12.2026): DEX'te her işlem herkese açık → tutarlı kazananların ne yaptığına bak. Polymarket yerine bizim işimiz
kripto vadeli olduğu için Hyperliquid kullanılır.

Seçim: liderlik tablosundan (stats-data.hyperliquid.xyz) aylık VE tüm zamanlar kârı artı, aylık getirisi (ROI) en az %5, hesap değeri
en az 50.000 $ olanlar; piyasa yapıcı / arbitraj botları ayıklanır (aylık hacim / hesap değeri > 200 ise yönlü değil). En iyi 40 hesap.
Çıktı: {"BTC": {"uzun": $, "kisa": $, "net": −1…+1, "hesap": n}, ...}. Kripto vadeli masasının hacim / akış uzmanı kullanır.
Kullanım: python akilli_cuzdan.py <cikti>  → turev/akilli_cuzdan.json"""
import datetime as dt
import json
import os
import sys
import time

import requests

LB = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
INFO = "https://api.hyperliquid.xyz/info"
ADET, MIN_DEGER, MIN_ROI, MAX_DEVIR = 40, 50_000.0, 0.05, 200.0


def _pencere(r, ad):
    for w in r.get("windowPerformances") or []:
        if w[0] == ad: return w[1]
    return {}


def sec():
    L = requests.get(LB, timeout=60).json().get("leaderboardRows") or []
    aday = []
    for r in L:
        try:
            deger = float(r.get("accountValue") or 0); ay, tum = _pencere(r, "month"), _pencere(r, "allTime")
            pnl_ay, roi_ay, pnl_tum, hac_ay = float(ay.get("pnl") or 0), float(ay.get("roi") or 0), float(tum.get("pnl") or 0), float(ay.get("vlm") or 0)
            if deger < MIN_DEGER or pnl_ay <= 0 or pnl_tum <= 0 or roi_ay < MIN_ROI: continue
            if hac_ay / deger > MAX_DEVIR: continue                # piyasa yapıcı / yüksek frekans: yönlü sinyal değil
            aday.append((pnl_tum * 0.5 + pnl_ay, r["ethAddress"], deger))
        except Exception:
            continue
    aday.sort(reverse=True)
    return aday[:ADET]


def pozisyonlar(adres):
    j = requests.post(INFO, json={"type": "clearinghouseState", "user": adres}, timeout=20).json()
    out = []
    for a in j.get("assetPositions") or []:
        p = a.get("position") or {}
        try:
            szi = float(p.get("szi") or 0); ntl = abs(float(p.get("positionValue") or 0))
            c = str(p["coin"]); c = c[1:] if c.startswith("k") and c[1:].isupper() else c     # kPEPE = 1000 PEPE sözleşmesi
            if szi and ntl: out.append((c.upper(), 1 if szi > 0 else -1, ntl))
        except Exception:
            continue
    return out


def hesapla():
    A = sec(); T = {}
    for _, adr, _deger in A:
        try:
            for coin, yon, ntl in pozisyonlar(adr):
                x = T.setdefault(coin, {"uzun": 0.0, "kisa": 0.0, "hesap": 0})
                x["uzun" if yon > 0 else "kisa"] += ntl; x["hesap"] += 1
        except Exception:
            pass
        time.sleep(0.15)
    for x in T.values():
        top = x["uzun"] + x["kisa"]; x["net"] = round((x["uzun"] - x["kisa"]) / top, 3) if top else 0.0
        x["uzun"], x["kisa"] = round(x["uzun"]), round(x["kisa"])
    return {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kaynak": "Hyperliquid liderlik tablosu + zincir üstü pozisyonlar",
            "hesap_sayisi": len(A), "coin": T}


if __name__ == "__main__":
    cikti = sys.argv[1] if len(sys.argv) > 1 else "cikti"
    R = hesapla(); os.makedirs(os.path.join(cikti, "turev"), exist_ok=True)
    json.dump(R, open(os.path.join(cikti, "turev", "akilli_cuzdan.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("akıllı cüzdan:", R["hesap_sayisi"], "hesap,", len(R["coin"]), "coin;", {k: v["net"] for k, v in list(R["coin"].items())[:8]})
