# -*- coding: utf-8 -*-
"""GECİKME (lead-lag) TESTİ — kripto coinleri birbirine bağlı hareket ediyor; bir hareket diğerlerinden ÖNCE mi geliyor?

Kullanıcının fikri (12.12.2026): sızıntı "geleceği" BTC'nin sonucundan öğreniyordu. Hile olmayan, canlıda da bilinen versiyonu:
GEÇMİŞTE ZATEN OLMUŞ bir hareket (BTC'nin / piyasanın son 1–4 saati) geride kalan coinlerin SONRAKİ saatlerini öngörüyor mu?

Sinyaller (karar t saatinin KAPANIŞINDA, yalnız t'ye kadarki veriyle):
  btc  : BTC'nin son L saatlik getirisi kendi oynaklığına göre sert (|z| ≥ 2) VE coin bu hareketin gerisinde kalmış
         (coinin getirisi − beta × BTC getirisi, kendi oynaklığının yarısından fazla geride) → BTC yönünde coine giriş
  piyasa: coinlerin ortalama son L saatlik getirisi sert (|z| ≥ 1,5) VE coin piyasanın gerisinde kalmış → piyasa yönünde giriş
Beta ve oynaklıklar 30 günlük geçmiş pencereden, bir saat KAYDIRILARAK (karar anındaki saat dahil değil).
Sonuç: giriş t kapanışında (gecikme 0) ya da 1 saat sonra (gecikme 1: masa saatte bir çalıştığı için gerçekçi olan), h = 1/2/4/8 saat
sonraki getiri − maliyet (gidiş-dönüş %0,15). Ayrıca "korumalı": coin − beta × BTC (iki bacak, maliyet × 2).
Güvenilirlik: haftaya göre kümelenmiş t (+ az küme düzeltmesi), 6 ileri dönem, iki yarı. Çoklu deneme (64 birleşim) → kapı t ≥ 3.
Sızıntı sınaması: aynı kod rastgele yürüyüşte (MASA_RASTGELE=1) çalıştırılır; orada kapı geçen olursa sonuç geçersiz.
Kullanım: python gecikme_testi.py <cikti>   Çıktı: bulten/degerlendirme/gecikme.json"""
import json
import math
import os
import subprocess
import sys
import tempfile
import time

import numpy as np
import pandas as pd

import kv_masa_test as KT

GUN = int(os.environ.get("GECIKME_GUN", "500"))
MAL = 0.0015
UFUK = (1, 2, 4, 8)
PENCERE = 24 * 30


def log(*a): print(*a, flush=True)


def kapanislar():
    bas = int((time.time() - (GUN + 40) * 86400) * 1000)
    coin = list(KT.COINLER)
    if not KT.RASTGELE and "MASA_COIN" not in os.environ:
        try:
            import kv_masa as M
            coin += [b for b in M.evren(lambda y: None) if b not in coin][:20]
        except Exception as ex: log("canlı evren alınamadı:", str(ex)[:80])
    C = {}
    for b in dict.fromkeys(["BTC"] + coin):
        try:
            d = KT.veri(b, "1h", bas)
            if d is not None and len(d) > PENCERE + 200: C[b] = d["Close"].astype(float)
        except Exception as ex: log("veri", b, str(ex)[:60])
    D = pd.concat(C, axis=1).sort_index()
    return D.iloc[:-1]   # son (kapanmamış olabilecek) saat alınmaz


def olaylar(D):
    lr = np.log(D).diff()
    btc = lr["BTC"]; alt = [c for c in D.columns if c != "BTC"]
    var_b = btc.rolling(PENCERE, min_periods=200).var().shift(1)
    out = []
    for L in (1, 4):
        rb = btc.rolling(L).sum()
        zb = rb / (np.sqrt(var_b * L))
        RL = lr[alt].rolling(L).sum()
        piy = RL.mean(axis=1); zp = piy / (piy.rolling(PENCERE, min_periods=200).std().shift(1))
        for a in alt:
            ra = lr[a]
            beta = (ra.rolling(PENCERE, min_periods=200).cov(btc) / btc.rolling(PENCERE, min_periods=200).var()).shift(1)
            e = RL[a] - beta * rb                                   # coinin BTC'ye göre fazlası (L saat)
            sd_e = (ra - beta * btc).rolling(PENCERE, min_periods=200).std().shift(1) * math.sqrt(L)
            ep = RL[a] - piy; sd_p = (ra - lr[alt].mean(axis=1)).rolling(PENCERE, min_periods=200).std().shift(1) * math.sqrt(L)
            for sin, yon_s in (("btc", np.where((zb >= 2) & (e <= -0.5 * sd_e), 1, np.where((zb <= -2) & (e >= 0.5 * sd_e), -1, 0))),
                               ("piyasa", np.where((zp >= 1.5) & (ep <= -0.5 * sd_p), 1, np.where((zp <= -1.5) & (ep >= 0.5 * sd_p), -1, 0)))):
                idx = np.nonzero(yon_s)[0]
                for i in idx:
                    out.append((sin, L, a, i, int(yon_s[i]), float(beta.iloc[i]) if beta.iloc[i] == beta.iloc[i] else 1.0))
    return out, lr


def degerlendir(D, O, lr):
    lc = np.log(D); n = len(D); zt = D.index
    S = {}
    for sin, L, a, i, y, be in O:
        for g in (0, 1):
            for h in UFUK:
                j0, j1 = i + g, i + g + h
                if j1 >= n: continue
                fa = lc[a].iat[j1] - lc[a].iat[j0]; fb = lc["BTC"].iat[j1] - lc["BTC"].iat[j0]
                if fa != fa or fb != fb: continue
                for tur, r in (("tek", y * fa - MAL), ("korumali", y * (fa - be * fb) - 2 * MAL)):
                    S.setdefault((sin, L, g, h, tur), []).append((zt[i], y, r))
    sonuc = []
    for (sin, L, g, h, tur), v in S.items():
        if len(v) < 60: continue
        v.sort(key=lambda z: z[0]); r = np.array([x[2] for x in v]); tl = [str(x[0]) for x in v]; yy = np.array([x[1] for x in v])
        pen = [float(x.mean()) for x in np.array_split(r, 6)]; yari = len(r) // 2
        tk = KT._t_kume(r, tl)
        d = {"sinyal": sin, "L_saat": L, "gecikme_saat": g, "ufuk_saat": h, "tur": tur, "n": int(len(r)), "ort_bp": round(float(r.mean()) * 1e4, 1),
             "t_kume": tk, "wf_arti": sum(1 for x in pen if x > 0), "ilk_yari_bp": round(float(r[:yari].mean()) * 1e4, 1),
             "ikinci_yari_bp": round(float(r[yari:].mean()) * 1e4, 1), "long_bp": round(float(r[yy > 0].mean()) * 1e4, 1) if (yy > 0).any() else None,
             "short_bp": round(float(r[yy < 0].mean()) * 1e4, 1) if (yy < 0).any() else None, "kazanma": round(float((r > 0).mean()), 3)}
        d["gecti"] = bool(d["ort_bp"] > 0 and (tk or 0) >= 3 and d["wf_arti"] >= 5 and d["ilk_yari_bp"] > 0 and d["ikinci_yari_bp"] > 0)
        sonuc.append(d)
    return sorted(sonuc, key=lambda d: -(d["t_kume"] or -99))


def rastgele_sinama():
    d = tempfile.mkdtemp()
    env = {**os.environ, "MASA_RASTGELE": "1", "MASA_COIN": ",".join(f"R{i}" for i in range(12)), "GECIKME_GUN": "300"}
    try:
        subprocess.run([sys.executable, os.path.abspath(__file__), d], env=env, check=True, timeout=1800, capture_output=True)
        J = json.load(open(os.path.join(d, "degerlendirme", "gecikme.json")))
        return {"gecen": sum(1 for x in J["sonuc"] if x["gecti"]), "en_iyi_t": max((x["t_kume"] or 0) for x in J["sonuc"]) if J["sonuc"] else None}
    except Exception as ex:
        return {"hata": str(ex)[:200]}


def calistir(cikti):
    t0 = time.time()
    D = kapanislar(); log("veri:", D.shape, round(time.time() - t0), "sn")
    O, lr = olaylar(D); log("sinyal:", len(O))
    R = degerlendir(D, O, lr)
    out = {"zaman": pd.Timestamp.now("UTC").strftime("%Y-%m-%dT%H:%M+00:00"), "gun": GUN, "coin": [c for c in D.columns if c != "BTC"], "maliyet": MAL,
           "birlesim": len(R), "sonuc": R}
    if not KT.RASTGELE:
        out["rastgele_sinama"] = rastgele_sinama(); log("rastgele sınama:", out["rastgele_sinama"])
        rs = out["rastgele_sinama"]
        out["gecerli"] = bool(not rs.get("hata") and rs.get("gecen") == 0)
        out["gecen"] = [x for x in R if x["gecti"]] if out["gecerli"] else []
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "gecikme.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    for x in R[:12]: log(x)
    log("geçen:", sum(1 for x in R if x["gecti"]), "/", len(R), round(time.time() - t0), "sn")


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
