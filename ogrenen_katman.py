# -*- coding: utf-8 -*-
"""ÖĞRENEN KATMAN — formasyon kırılımları (fırsat sistemi) için başarı olasılığı.

Formasyon kuralları DEĞİŞMEZ; yalnız çıktıları okunur. Her piyasada (günlük) geçmiş formasyon kırılımları canlı motorla AYNI
fonksiyonlardan üretilir (firsat._form_kirilimlari, _form_stop, simule: 1R-2R-3R merdiveni), her olayın o ana kadarki bağlamı
(arastirma17.ozellik: RSI, ADX, hacim, trend, piyasa yönü, üst zaman dilimi, price action, WaveTrend, Stok. RSI …) + formasyon adı yazılır.

Öğrenme (Sabancı yöntemi, kv_masa_test.ogren): önce tahmin sonra öğren (prequential) — taban oran / çevrimiçi lojistik / küçük sinir ağı.
Canlı süzgeç yalnız şu şartlarla açılır (ICT ile aynı): öğrenen tabanı ikinci yarıda t ≥ 2 ile geçti, lojistik ikinci yarıda tabandan iyi,
eşik = İLK yarıdaki tahminlerin alt %30'u; görülmemiş ikinci yarıda eşiğin üstündekilerin ortalama R'si hepsinden yüksek ve artı,
elenenlerin altında. Açıksa canlıda eşiğin altındaki formasyon kırılımı fırsat olarak gönderilmez.
Çıktı: bulten/degerlendirme/ogrenen.json. Kullanım: python ogrenen_katman.py <cikti> [pz ...]"""
import datetime as dt
import json
import os
import sys
import time

import numpy as np
import pandas as pd

OZ = ["rsi", "adx", "vk", "rvol15", "trend_uyum", "e20_atr", "risk_atr", "rejim", "ust", "yapi", "mum", "oda", "wt1", "wt_yukari",
      "wt_os", "srk", "st_yukari", "st_dusuk", "dip_atr", "risk_yuzde"]
ADIM, PENCERE = 2, int(os.environ.get("OGREN_PENCERE", "1500"))
VARLIK = {"bist": 150, "abd": 120, "kripto": 80, "emtia": 40}


def log(*a): print(*a, flush=True)


def form_adi(ad):
    return str(ad).split("(")[0].strip()[:40]


def olaylar(pz):
    import arastirma17 as A17, arastirma_firsat as AF, bist_teknik as T, firsat as F, firsat_fabrika as FF
    V, onder = FF.veri(pz, "G"); rejim = AF.rejim_serisi(V[onder]) if onder in V else None
    kod_ = [k for k in V if k != onder][: VARLIK.get(pz, 80)]; out = []; k_ = T.AYAR["G"]["atr_k"]; t0 = time.time()
    for kod in kod_:
        d = V[kod][["Open", "High", "Low", "Close", "Volume"]].dropna()
        if len(d) < 300: continue
        d = d.iloc[-(PENCERE + 260):]
        try:
            G = T.gostergeler(d); A = F.diziler(d, G)
        except Exception as x:
            log("gösterge", kod, str(x)[:60]); continue
        n = len(d); rj = rejim.reindex(d.index, method="ffill").fillna(0).to_numpy() if rejim is not None else np.zeros(n)
        ut = A17.ust_trend(d, "G"); at = A["ATR"]; once = set()
        MS = {y: F.ayna(A, y) for y in (1, -1)}; SAL = {y: F.salinimlar(MS[y]["High"], MS[y]["Low"]) for y in (1, -1)}
        for t in range(max(220, n - PENCERE), n - 1, ADIM):
            try: fl, piv = F._form_kirilimlari(d.iloc[:t + 1], G.iloc[:t + 1], k_, "G")
            except Exception: continue
            simdi = {(f["ad"], f["yon"]) for f in fl if f["yon"] in (1, -1)}
            yeni = simdi - once; once = simdi
            for ad, yon in yeni:
                M = MS[yon]; C = A["Close"]
                st = F._form_stop(piv[:-1], yon, float(C[t]), float(at[t]))
                if st is None or not np.isfinite(at[t]) or at[t] <= 0: continue
                s = F.simule(M["High"].tolist(), M["Low"].tolist(), M["Close"].tolist(), t, M["Close"][t], st * yon, (1.0, 2.0, 3.0), F.MAKS_BAR["G"], M["Open"].tolist())
                if not s: continue
                try: oz = A17.ozellik(M, t, st * yon, SAL[yon], rj[t] * yon, ut[t], yon)
                except Exception: continue
                out.append({"kod": kod, "zaman": d.index[t], "cozum": d.index[min(t + F.MAKS_BAR["G"] + 1, n - 1)],   # sonucun en geç belli olduğu an
                            "form": form_adi(ad), "yon": yon, "R": float(np.clip(s[0], -3, 6)), **oz})
        log(pz, kod, len(out), "olay", round(time.time() - t0), "sn")
    return pd.DataFrame(out)


def X_(D, formlar):
    X = D[OZ].astype(float).fillna(0).copy(); X["yon"] = D["yon"].astype(float)
    for f in formlar: X["f_" + f] = (D["form"] == f).astype(float)
    return X


def ogret(D):
    import kv_masa_test as KT
    D = D.sort_values("zaman").reset_index(drop=True)
    if len(D) < 300: return {"n": int(len(D)), "acik": False, "not": "az olay (en az 300)"}
    formlar = [f for f, c in D["form"].value_counts().items() if c >= 30]
    X = X_(D, formlar); kol = list(X.columns); y = (D["R"] > 0).astype(float).to_numpy(); r = D["R"].to_numpy()
    # 12.12.2026: sonuç (R) işlem kapanınca belli olur (en çok MAKS_BAR gün) — etiket ancak o andan sonra öğrenilir (gelecek sızıntısı yok)
    coz = D["cozum"] if "cozum" in D else D["zaman"] + pd.Timedelta(days=30)
    og = KT.ogren(X.to_numpy(float), y, [str(z) for z in D["zaman"]], [str(z) for z in coz]); PR = og["_p"]; nn = len(PR)
    q = float(np.quantile(PR[: nn // 2], 0.30)); ik = slice(nn // 2, nn); tut = PR[ik] >= q
    tum, suz = float(r[ik].mean()), float(r[ik][tut].mean()) if tut.any() else float(r[ik].mean())
    ele = float(r[ik][~tut].mean()) if (~tut).any() else 0.0
    acik = (og["karar"] == "geçti" and og[og["kazanan"]]["ikinci_yari"] < og["taban"]["ikinci_yari"] and og["kazanan"] != "sinir_agi" and suz > tum and suz > 0
            and int((~tut).sum()) >= 30 and ele < suz)
    return {"n": int(nn), "sizintisiz": True, "artı_oran": og["artı_oran"], "kazanan": og["kazanan"], "tabana_fark_t": og["tabana_fark_t"], "karar": og["karar"],
            "log_loss": {k: og[k] for k in ("taban", "lojistik", "sinir_agi", "lojistik_l2")}, "acik": bool(acik), "esik": round(q, 4), "kol": kol,
            "olcek": og["olcek"], "w": og["lojistik_w"], "ikinci_yari": {"hepsi_R": round(tum, 3), "suzulen_R": round(suz, 3), "elenen_R": round(ele, 3),
                                                                           "elenen_oran": round(float((~tut).mean()), 3)},
            "baslangic": str(D["zaman"].iloc[0])[:10], "bitis": str(D["zaman"].iloc[-1])[:10], "form_sayisi": {f: int(c) for f, c in D["form"].value_counts().head(15).items()}}


def olasilik(M, oz, form, yon):
    """Canlı: modelin lojistik ağırlıklarıyla artıda kapanma olasılığı."""
    import math
    x = []
    for k in M["kol"]:
        if k == "yon": x.append(float(yon))
        elif k.startswith("f_"): x.append(float(form_adi(form) == k[2:]))
        else: x.append(float(oz.get(k, 0.0) or 0.0))
    z = np.clip((np.array(x) - np.array(M["olcek"]["mu"])) / np.maximum(np.array(M["olcek"]["sd"]), 1e-6), -5, 5)
    v = float(np.dot(M["w"], np.r_[1.0, z])); return 1 / (1 + math.exp(-max(-30, min(30, v))))


_M = {}


def model_al():
    """Yayındaki öğrenen modeller (klon / yayın)."""
    if not _M:
        yol = "degerlendirme/ogrenen.json"
        for k in (os.environ.get("DURUM_KLON", "onceki"), "cikti"):
            p = os.path.join(k, yol)
            if os.path.exists(p):
                try: _M.update(json.load(open(p, encoding="utf-8"))); break
                except Exception: pass
        if not _M:
            try:
                import requests
                r = requests.get("https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/" + yol, timeout=20)
                if r.status_code == 200: _M.update(r.json())
            except Exception: pass
        _M.setdefault("_bos", True)
    return _M


def calistir(cikti, pzler):
    yol = os.path.join(cikti, "degerlendirme", "ogrenen.json"); os.makedirs(os.path.dirname(yol), exist_ok=True)
    O = {}
    try:
        import requests
        r = requests.get("https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/degerlendirme/ogrenen.json", timeout=20)
        if r.status_code == 200: O = r.json()
    except Exception: pass
    O.setdefault("formasyon", {})
    for pz in pzler:
        try:
            D = olaylar(pz)
            if not len(D): O["formasyon"][pz] = {"n": 0, "acik": False, "not": "olay yok"}; continue
            O["formasyon"][pz] = ogret(D)
            log(pz, {k: v for k, v in O["formasyon"][pz].items() if k not in ("w", "olcek", "kol")})
        except Exception as x:
            import traceback; traceback.print_exc(); log("hata", pz, x)
        O["zaman"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
        O["aciklama"] = __doc__
        json.dump(O, open(yol, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2:] or ["bist", "abd", "kripto", "emtia"])
