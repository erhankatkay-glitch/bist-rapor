# -*- coding: utf-8 -*-
"""EMA 8-13-21 + JMA 55 (Osman Bayram) — CANLI sinyal kaydı. strateji_test.py'de sınamayı geçen kollar:
BIST günlük + 4 saatlik, kripto günlük + 4 saatlik; yalnız AL (açığa satış geçmedi).

Kural (göstergeyle birebir): AL = 8 > 13 > 21 dizilimi + EMA 8 JMA 55 üstünde (şartların tamamlandığı mum);
çıkış = EMA 8/13/21'den biri JMA 55'i aşağı keser. Sinyal YALNIZ KAPANMIŞ mumda; giriş/çıkış o mumun kapanış fiyatından kaydedilir.
Gösterge stop kullanmaz; oto hesapta yalnız %25 felaket stopu vardır (risk_yuzde = 0,25: R = getiri / %25).
Çıktı: bulten/ejma/kayit_<pz>_<tf>.json {acik: [...], kapali: [...]} → oto_sanal "ejmaG" / "ejma4S" hesapları.
Kullanım: python ema_jma_canli.py <cikti> <bist|kripto> [G|4S ...]"""
import datetime as dt
import json
import os
import sys

import pandas as pd
import requests

import strateji_test as ST

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
KLON = os.environ.get("DURUM_KLON", "onceki")
RISK = 0.25


def _onceki(yol):
    f = os.path.join(KLON, yol)
    if os.path.exists(f): return json.load(open(f, encoding="utf-8"))
    try:
        r = requests.get(HAM + yol, timeout=30)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def veri(pz, tf):
    simdi = pd.Timestamp.utcnow().tz_localize(None)
    if pz == "kripto":
        import kapanis as K, firsat_fabrika as FF
        ev = [e for e in sorted(K.kripto_evren(), key=lambda e: -e["hacim"]) if e["borsa"] == "Binance"][:70]
        out = {}
        for e in ev:
            try:
                d = FF._binance_uzun(e["baz"], "4h" if tf == "4S" else "1d", "2025-01-01" if tf == "4S" else "2022-01-01")
                d = d[d.index + pd.Timedelta(hours=4 if tf == "4S" else 24) <= simdi]   # yalnız kapanmış mumlar
                if len(d) >= 300: out[e["baz"] + "/USDT"] = d
            except Exception as x:
                print("veri", e["baz"], str(x)[:60])
        return out
    if tf == "4S":
        import arastirma_firsat as AF
        d, _ = AF.bist4s_veri(150); d.pop("XU100", None); return d
    import firsat_fabrika as FF
    d, _ = FF.veri("bist", "G"); d.pop("XU100", None)
    tsi = simdi + pd.Timedelta(hours=3)
    if tsi.hour < 18 or (tsi.hour == 18 and tsi.minute < 15):   # seans bitmeden bugünkü mum kapanmış sayılmaz
        d = {k: v[v.index.normalize() < tsi.normalize()] for k, v in d.items()}
    return d


def guncelle(cikti, pz, tf):
    yol = f"ejma/kayit_{pz}_{tf}.json"
    K = _onceki(yol) or {"acik": [], "kapali": [], "ilk": True}
    acik = {x["kod"]: x for x in K.get("acik", [])}
    simdi = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    V = veri(pz, tf); yeni, kapanan = 0, 0
    for kod, d in V.items():
        d = d.dropna(subset=["Close"])
        if len(d) < 150: continue
        durum, sin = ST.ema_jma_sinyal(d)
        son_i = len(d) - 1; c = float(d["Close"].iloc[-1]); t_son = str(d.index[-1])[:16]
        x = acik.get(kod)
        if x is not None:
            x["son_fiyat"] = c; x["R"] = (c / x["giris"] - 1) / RISK; x["son_mum"] = t_son
            if durum.iloc[-1] != 1:     # SAT kesişimi geldi (çıkış)
                x.update({"cikis": c, "cikis_mum": t_son, "kapanis": simdi, "sebep": "EMA'lardan biri JMA 55'i aşağı kesti", "durum": "kapandı"})
                K["kapali"].append(x); acik.pop(kod); kapanan += 1
            continue
        if sin and sin[-1] == (son_i, 1):   # AL bu (son, kapanmış) mumda oluştu
            acik[kod] = {"id": f"ejma-{pz}-{tf}-{kod}-{t_son}", "kod": kod, "yon": 1, "giris": c, "giris_mum": t_son, "acilis": simdi,
                         "stop": round(c * (1 - RISK), 10), "risk_yuzde": RISK, "puan": 70, "R": 0.0, "son_fiyat": c, "durum": "açık",
                         "ad": f"EMA 8-13-21 + JMA 55 AL ({'günlük' if tf == 'G' else '4 saatlik'})"}
            yeni += 1
    K.update({"acik": list(acik.values()), "kapali": K["kapali"][-800:], "zaman": simdi, "ilk": False, "pz": pz, "tf": tf,
              "kural": "AL: EMA 8>13>21 + EMA 8 JMA 55 üstünde (kapanmış mum) · çıkış: EMA 8/13/21'den biri JMA 55'i aşağı keser · felaket stopu %25"})
    os.makedirs(os.path.join(cikti, "ejma"), exist_ok=True)
    json.dump(K, open(os.path.join(cikti, yol), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(pz, tf, "varlık", len(V), "açık", len(acik), "yeni", yeni, "kapanan", kapanan)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[1] not in ("bist", "kripto"): sys.exit(f"bilinmeyen piyasa: {a[1]}")
    for tf in (a[2:] or ["G", "4S"]):
        try:
            guncelle(a[0], a[1], tf)
        except Exception as x:
            print("EMA-JMA", a[1], tf, "hata:", x, file=sys.stderr)
