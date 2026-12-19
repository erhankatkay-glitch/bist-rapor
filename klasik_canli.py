# -*- coding: utf-8 -*-
"""Klasik tek kurallı botların CANLI kaydı (sanal): yalnız sıkı sınamayı GEÇEN (degerlendirme/klasik6.json, karar_sik = "geçti") strateji ×
piyasa çiftleri. Test evreniyle aynı varlıklar (firsat_fabrika.veri: BIST en likit 150, ABD en likit 200), aynı kurallar
(strateji_test.K6), günlük kapanışta. Boşluk dolumu gün içi (açılışta gir, gün içinde çık) olduğu için canlıya alınmaz.

Kayıt biçimi EMA–JMA kaydıyla aynı (oto_sanal "klasik" kaynağı okur): risk_yuzde = 2 × ATR(14) / kapanış (yalnız büyüklük ve R için;
stratejinin kendi çıkışı geçerli; %8 izleyen stop stratejisinde %8). Oto hesapta ayrıca hesap kuralları geçerli (BIST %5 zarar tavanı,
kâr koruma, günlük zarar sınırı) — bunlar testte yoktu. Çıktı: klasik/kayit_<pz>.json. Kullanım: python klasik_canli.py <cikti> bist abd"""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd
import requests

import strateji_test as ST

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"


def _al(yol):
    try:
        r = requests.get(HAM + yol, timeout=30); return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def gecenler(pz):
    D = _al("degerlendirme/klasik6.json") or {}
    return [s["strateji"] for s in D.get("sonuc", []) if s.get("pz") == pz and s.get("karar_sik") in ("geçti", "ileri test") and s.get("yon") == "uzun"
            and s.get("strateji") in ST.K6 and s["strateji"] != "k6_bosluk"]


def ileri(pz):
    D = _al("degerlendirme/klasik6.json") or {}
    return {s["strateji"] for s in D.get("sonuc", []) if s.get("pz") == pz and s.get("karar_sik") == "ileri test"}


def calistir(cikti, pzler):
    import firsat_fabrika as FF
    simdi = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    os.makedirs(os.path.join(cikti, "klasik"), exist_ok=True)
    for pz in pzler:
        G = gecenler(pz)
        onceki = _al(f"klasik/kayit_{pz}.json") or {"acik": [], "kapali": []}
        # 19.12.2026: testten DÜŞEN stratejinin açık pozisyonları da izlenir (çıkış kuralıyla kapanır), yalnız YENİ giriş yapılmaz.
        # Önceden düşen stratejinin açıkları dondurulup kalıyordu (masa da kaynağın çıkışını buradan izliyor).
        DUS = sorted({x.get("strateji") for x in onceki.get("acik", []) if x.get("strateji") in ST.K6} - set(G))
        if not G and not DUS:
            print(pz, "sıkı sınamayı geçen klasik strateji yok"); continue
        V, onder = FF.veri(pz, "G"); IL = ileri(pz)
        if pz == "kripto":   # Binance günlük: bugünün (UTC) oluşan mumu atılır, yalnız kapanmış mumlar
            bugun = pd.Timestamp(dt.datetime.now(dt.timezone.utc).date())
            V = {(k if k == onder else k + "/USDT"): v[v.index.tz_localize(None).normalize() < bugun] if v.index.tz is not None else v[v.index.normalize() < bugun]
                 for k, v in V.items()}
        acik = {x["id"]: x for x in onceki.get("acik", [])}; kapali = onceki.get("kapali", [])
        for st in G + DUS:
            fn, ad = ST.K6[st]
            for kod, d in V.items():
                if kod == onder or len(d) < 260: continue
                try:
                    d = d.dropna(subset=["Open", "Close"]); _, sin = fn(d)
                    c = d["Close"].to_numpy(float); n = len(c); son = n - 1
                    pc = d["Close"].shift(1); tr = pd.concat([d["High"] - d["Low"], (d["High"] - pc).abs(), (d["Low"] - pc).abs()], axis=1).max(axis=1)
                    atr = float(tr.ewm(alpha=1 / 14, adjust=False).mean().iloc[-1])
                    anahtar = f"klasik-{pz}-{st}-{kod}"
                    ac = [x for x in acik.values() if x["id"].startswith(anahtar + "-")]
                    son_sin = [y for i, y in sin if i == son]
                    tarih = str(d.index[-1])[:10]
                    for p in ac:   # açık: güncel R, çıkış sinyali bugün geldiyse kapat
                        p["son_fiyat"] = float(c[-1]); p["son_mum"] = tarih
                        p["R"] = (c[-1] / p["giris"] - 1) / p["risk_yuzde"]
                        if -1 in son_sin:
                            p.update({"durum": "kapandı", "sebep": "stratejinin çıkış kuralı", "kapanis": simdi}); kapali.append(p); acik.pop(p["id"], None)
                    if 1 in son_sin and not ac and st in G:
                        risk = 0.08 if st == "k6_iz_stop" else max(0.01, 2 * atr / c[-1])
                        p = {"id": f"{anahtar}-{tarih}", "kod": kod, "yon": 1, "giris": float(c[-1]), "giris_mum": tarih, "acilis": simdi,
                             "stop": float(c[-1] * (1 - risk)), "risk_yuzde": round(risk, 5), "puan": 70, "R": 0.0, "son_fiyat": float(c[-1]),
                             "durum": "açık", "ad": f"{ad} (günlük{', ileri test' if st in IL else ''})", "son_mum": tarih, "strateji": st,
                             "ileri": st in IL}
                        acik[p["id"]] = p
                except Exception as x:
                    print("klasik", pz, st, kod, str(x)[:60])
        out = {"zaman": simdi, "pz": pz, "tf": "G", "stratejiler": G, "acik": list(acik.values()), "kapali": kapali[-1000:],
               "kural": {st: ST.K6[st][1] for st in G}, "ileri_test": sorted(IL), "dusen": DUS, "not": "Sıkı sınamayı geçen ya da ileri testteki strateji × piyasa; sanal."}
        json.dump(out, open(os.path.join(cikti, "klasik", f"kayit_{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=float)
        print(pz, G, "açık", len(out["acik"]), "kapalı", len(out["kapali"]))


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2:] or ["bist", "abd", "emtia", "kripto"])
