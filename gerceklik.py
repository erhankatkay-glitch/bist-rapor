# -*- coding: utf-8 -*-
"""Haftalık gerçeklik raporu (gerçeklik denetçisi + test sonuçları analisti): geçmiş testte BEKLENEN ile canlıda GERÇEKLEŞEN yan yana.

Bölümler: FiboAyna stratejileri (fabrikanın 2019-26 sonucu ↔ canlı defter), Fırsat kurulumları (piyasa geneli geçmiş test ↔ canlı
kapanan işlemler), otomatik sanal hesaplar ve model portföyler (QuantStats ile Sharpe, Sortino, en büyük düşüş, yıllıklaştırılmış getiri).
Değerlendirme: en az 10 canlı işlem yoksa "az veri" (karar verilmez); beklenenin 0,5R'den fazla altında ya da beklenen artıyken canlı
belirgin eksideyse "sapıyor"; diğerleri "uyumlu". Sapan strateji raporda işaretlenir; FiboAyna'da 20 işlemde −0,15R'nin altı zaten askıya alınır.
QuantStats: Ran Aroussi, Apache-2.0 (kullanıcının fork'u: erhankatkay-glitch/quantstats).
Kullanım: python gerceklik.py <cikti>  → <cikti>/gerceklik/rapor.json"""
import datetime as dt
import json
import os
import sys

import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
PZ = ("bist", "abd", "kripto", "emtia")
TSI = dt.timezone(dt.timedelta(hours=3))


def al(yol):
    try:
        r = requests.get(HAM + yol, timeout=40)
        return __import__("sifre").acik(r.json()) if r.status_code == 200 else None   # FiboAyna dosyaları şifreliyse açılır
    except Exception:
        return None


def karar(n, canli, beklenen):
    if n < 10 or canli is None: return "az veri"
    if beklenen is not None and (canli < beklenen - 0.5 or (beklenen > 0.2 and canli < -0.2)): return "sapıyor"
    return "uyumlu"


def saglamlik(L, tur=2000, tohum=7):
    """trade-bot-starter doğrulama listesinden: (1) ortalama R'nin bootstrap %90 güven aralığı (normallik varsaymaz),
    (2) en iyi işlem hariç ortalama (tek işlem sonucu taşıyor mu?). L: işlem R'leri."""
    import random
    L = [float(x) for x in L if x is not None]
    if len(L) < 5: return {}
    rnd = random.Random(tohum); n = len(L)
    ort = sorted(sum(rnd.choice(L) for _ in range(n)) / n for _ in range(tur))
    haric = sorted(L)[:-1]
    return {"ci90": [round(ort[int(tur * 0.05)], 3), round(ort[int(tur * 0.95)], 3)], "eniyi_haric_R": round(sum(haric) / len(haric), 3),
            "tek_islem_tasiyor": (sum(L) > 0) and (sum(haric) <= 0)}


def qs_metrik(seri):
    """[(tarih, değer)] → QuantStats metrikleri (en az 5 gözlem)."""
    try:
        import pandas as pd
        import quantstats as qs
        s = pd.Series([v for _, v in seri], index=pd.to_datetime([t for t, _ in seri])).sort_index()
        s = s[~s.index.duplicated(keep="last")]
        r = s.pct_change().dropna()
        if len(r) < 5: return None
        f = lambda x: None if x is None or x != x else round(float(x), 4)
        return {"gozlem": int(len(r)), "sharpe": f(qs.stats.sharpe(r)), "sortino": f(qs.stats.sortino(r)), "en_buyuk_dusus": f(qs.stats.max_drawdown(s)),
                "yillik_getiri": f(qs.stats.cagr(s)), "oynaklik": f(qs.stats.volatility(r)), "kazanan_gun": f(qs.stats.win_rate(r))}
    except Exception as x:
        return {"hata": str(x)[:80]}


def fibo():
    out = []
    for p in PZ:
        F = al(f"fibo/{p}.json") or {}; K = al(f"fibo/kayit_{p}.json") or {}
        oz = K.get("ozet") or {}
        RL = {}
        for x in K.get("kapali") or []:
            if x.get("R") is not None: RL.setdefault(x.get("ad"), []).append(x["R"])
        for sid, s in (F.get("secim") or {}).items():
            e = s.get("egitim") or {}; c = oz.get(sid) or {}
            n, cR = c.get("n", 0), c.get("ortR")
            out.append({"pz": p, "ad": s.get("ad") or sid, "yon": s.get("yon", "al"), "beklenen_R": e.get("R"), "beklenen_kazanma": e.get("kazanma"),
                        "rastgeleye_fark": e.get("fark"), "canli_n": n, "canli_R": cR, "canli_kazanma": c.get("kazanma"),
                        "karar": "askıda" if c.get("askida") else karar(n, cR, e.get("R")), **saglamlik(RL.get(sid, []))})
    return out


def firsat():
    import firsat as F
    ad2kod = {}
    for k, v in F.KURULUM.items(): ad2kod[v[0]] = (k, 1); ad2kod[v[1]] = (k, -1)
    out = []
    for p in PZ:
        G = al(f"firsat/{p}/gecmis.json") or []; I = al(f"firsat/{p}/istatistik.json") or {}
        grp = {}
        for x in G:
            if x.get("R") is None: continue
            ilk = str(x.get("kurulum", "")).split(" + ")[0].split(" (")[0]
            kk = ad2kod.get(ilk); a = (x.get("tf"), kk[0] if kk else "FORM", x.get("yon"))
            grp.setdefault(a, []).append(float(x["R"]))
        for (tf, kod, yon), L in grp.items():
            b = (I.get(tf) or {}).get(f"{kod}|{yon}|{tf}") or {}
            cR = sum(L) / len(L)
            out.append({"pz": p, "tf": tf, "kurulum": F.KURULUM.get(kod, ("Formasyon", "Formasyon"))[0 if yon == 1 else 1], "yon": yon,
                        "beklenen_R": b.get("ort_R"), "beklenen_n": b.get("n"), "canli_n": len(L), "canli_R": round(cR, 3),
                        "canli_kazanma": round(sum(1 for r in L if r > 0) / len(L), 3), "karar": karar(len(L), cR, b.get("ort_R")), **saglamlik(L)})
    return sorted(out, key=lambda x: -x["canli_n"])


def oto():
    out = []
    for kay in ("firsat", "fibo"):
        for h in ("bist", "abd", "emtia", "kripto_spot", "kripto_vadeli"):
            S = al(f"oto/{kay}_{h}.json")
            if not S: continue
            o = S.get("ozet") or {}
            out.append({"kaynak": kay, "hesap": h, "baslama": S.get("baslama"), "getiri": o.get("getiri"), "kapanan": o.get("kapanan"),
                        "kazanma": o.get("kazanma"), "kar_faktoru": o.get("kar_faktoru"), "ort_R": o.get("ort_R"), "en_buyuk_dusus": o.get("en_buyuk_dusus"),
                        "qs": qs_metrik(S.get("egri") or [])})
    return out


def model():
    out = []
    for pz in ("karma", "bist", "abd", "kripto", "emtia"):
      for u in ("gunluk", "haftalik", "aylik", "yillik"):
        d = al(f"model/{u}{'' if pz == 'karma' else '_' + pz}.json") or {}
        P = d.get("aktif") or {}; oz = d.get("ozet") or {}
        seyir = [(t, 1 + g) for t, g, _ in (P.get("seyir") or [])]
        out.append({"pazar": pz, "ufuk": u, "aktif_getiri": P.get("getiri"), "aktif_kiyas": P.get("kiyas"), "donem": oz.get("donem"), "toplam": oz.get("toplam"),
                    "kiyas_toplam": oz.get("kiyas_toplam"), "yenen": oz.get("yenen"), "qs": qs_metrik(seyir) if len(seyir) >= 6 else None})
    return out


def calistir(cikti):
    R = {"zaman": dt.datetime.now(TSI).isoformat(timespec="minutes"), "fibo": fibo(), "firsat": firsat(), "oto": oto(), "model": model()}
    ozet = {}
    for k in ("fibo", "firsat"):
        for x in R[k]: ozet.setdefault(k, {}).setdefault(x["karar"], 0); ozet[k][x["karar"]] += 1
    R["ozet"] = ozet
    os.makedirs(os.path.join(cikti, "gerceklik"), exist_ok=True)
    json.dump(R, open(os.path.join(cikti, "gerceklik", "rapor.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=float)
    print("gerçeklik:", ozet)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
