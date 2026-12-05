# -*- coding: utf-8 -*-
"""BÜYÜK COİNLER canlı sinyalleri (BTC, ETH, SOL, XRP, BNB) — majors_test.py'de geçen EN güçlü kol:
EMA 8-13-21 + JMA 55, GÜNLÜK, hem UZUN (t 3,3) hem KISA (t 2,6; kısa = fiyat ekseni aynalanmış aynı kural).
Giriş kapanmış günlük mumda; çıkış ters kesişim ya da 2,5 × ATR(14) stop (oto hesap 5 dk'da bir canlı fiyatla denetler).
Ortanca stop ≈ %12 olduğundan oto hesapta kaldıraç 2x (stopta marjin kaybı ≈ %24).
Çıktı: bulten/ejma/kayit_major_G.json → oto_sanal "majorG" hesabı (kripto vadeli).
Kullanım: python majors_canli.py <cikti>"""
import datetime as dt
import json
import os
import sys

import pandas as pd

import ema_jma_canli as EC
import majors_test as MT
import strateji_test as ST

COINLER = ["BTC", "ETH", "SOL", "XRP", "BNB"]


def calistir(cikti):
    import firsat_fabrika as FF
    yol = "ejma/kayit_major_G.json"
    K = EC._onceki(yol) or {"acik": [], "kapali": []}
    acik = {x["kod"]: x for x in K.get("acik", []) if str(x.get("id", "")).startswith("major-")}
    K["kapali"] = [x for x in K.get("kapali", []) if str(x.get("id", "")).startswith("major-")]
    simdi = dt.datetime.now(dt.timezone.utc); sz = simdi.isoformat(timespec="minutes"); yeni = kap = 0
    for b in COINLER:
        try:
            d = FF._binance_uzun(b, "1d", "2022-01-01")
            d = d[d.index + pd.Timedelta(days=1) <= simdi.replace(tzinfo=None)]   # yalnız kapanmış mumlar
        except Exception as x:
            print("veri", b, x); continue
        if len(d) < 300: continue
        kod = b + "/USDT"; c = float(d["Close"].iloc[-1]); t_son = str(d.index[-1])[:10]; a = float(MT.atr(d).iloc[-1])
        du, su = ST.ema_jma_sinyal(d); dk, sk = ST.ema_jma_sinyal(MT.ayna(d)); n = len(d) - 1
        x = acik.get(kod)
        if x is not None:
            x["son_fiyat"] = c; x["R"] = (c / x["giris"] - 1) * x["yon"] / x["risk_yuzde"]
            ters = (du.iloc[-1] != 1) if x["yon"] > 0 else (dk.iloc[-1] != 1)
            if ters:
                x.update({"cikis": c, "kapanis": sz, "durum": "kapandı", "sebep": "ters kesişim (EMA'lardan biri JMA 55'i kesti)"})
                K["kapali"].append(x); acik.pop(kod); kap += 1
                x = None
            else:
                continue
        for yon, sin in ((1, su), (-1, sk)):
            if sin and sin[-1] == (n, 1) and kod not in acik:
                rp = 2.5 * a / c
                acik[kod] = {"id": f"major-{kod}-{t_son}-{yon}", "kod": kod, "yon": yon, "giris": c, "acilis": sz, "stop": c * (1 - yon * rp),
                             "risk_yuzde": round(rp, 5), "puan": 75, "R": 0.0, "son_fiyat": c, "durum": "açık",
                             "ad": f"Büyük coin · EMA 8-13-21 + JMA 55 {'AL' if yon > 0 else 'SAT'} (günlük)"}
                yeni += 1
    K.update({"acik": list(acik.values()), "kapali": K["kapali"][-500:], "zaman": sz,
              "kural": "BTC/ETH/SOL/XRP/BNB günlük EMA 8-13-21 + JMA 55, uzun ve kısa · stop 2,5×ATR · çıkış ters kesişim · kaldıraç 2x"})
    os.makedirs(os.path.join(cikti, "ejma"), exist_ok=True)
    json.dump(K, open(os.path.join(cikti, yol), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("büyük coinler: açık", len(acik), "yeni", yeni, "kapanan", kap)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
