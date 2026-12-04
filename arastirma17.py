# -*- coding: utf-8 -*-
"""Aşama 17 araştırması: normal Fırsatlar sistemine Stokastik RSI ve WaveTrend'i katar ve puanı yeniden kurar.

Ekip (araştırmacı, analist, istatistikçi, test analisti, risk yöneticisi, gerçeklik denetçisi + strateji mühendisi):
 1. Tüm kurulumlar (temel + Aşama 7/10c + yeni WT / WTT / STOCH) canlı motorla AYNI fonksiyonlardan (firsat.tetikler / simule) olay üretir.
 2. Her olayın o ana kadarki özellikleri yazılır (ileriye bakmadan): RSI, ADX, hacim, trend uyumu, EMA20 uzaklığı, risk/ATR, piyasa yönü,
    price action teyitleri, toplu sinyal, üst zaman dilimi trendi, WaveTrend ve Stokastik RSI durumları.
 3. Kontrol: aynı merdivenle (1R/2R/3R) rastgele giriş. Yeni kurulum yalnız eski ve yeni yarıda ayrı ayrı kontrolden iyiyse açılır.
 4. Puan modeli: zamanın ilk %60'ında kurulur (ridge), son %40'ında sınanır; çeyrekler sıralıysa ve 65+ puanlılar diğerlerinden
    belirgin iyiyse o piyasa / zaman dilimi / yön için geçerli sayılır.
Çıktı: f17/olay_<is>.csv.gz, f17/ozet_<is>.json, f17/model_<is>.json (birleştirilmiş hâli firsat_model.json).  Kullanım: python arastirma17.py <is> [<is> ...]"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

import arastirma_firsat as AF
import bist_teknik as T
import firsat as F

EK = {"OB", "BREAKER", "HARM", "VCP", "MOMENTUM", "EP", "WT", "WTT", "STOCH"}
RLER = (1.0, 2.0, 3.0)
UST_KURAL = {"4S": "D", "G": "W-FRI", "H": "ME"}


def log(*a): print(*a, flush=True)


def ust_trend(d, tf):
    """Üst zaman diliminin TAMAMLANMIŞ son mumunda trend: +1 (kapanış > EMA20 > EMA50), −1 (tersi), 0."""
    k = UST_KURAL.get(tf)
    if not k: return np.zeros(len(d))
    agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last"}
    u = d[list(agg)].resample(k).agg(agg).dropna()
    c = u["Close"]; e20, e50 = c.ewm(span=20, adjust=False).mean(), c.ewm(span=50, adjust=False).mean()
    tr = pd.Series(np.where((c > e20) & (e20 > e50), 1, np.where((c < e20) & (e20 < e50), -1, 0)), index=u.index).shift(1)
    return tr.reindex(d.index, method="ffill").fillna(0).to_numpy()


def ozellik(M, t, stop, sal, rj, ut, yon):
    C, at = M["Close"], M["ATR"]
    oz = F.pa_ozellik(M, stop, t, sal)
    e50, s200 = M["EMA50"][t], M["SMA200"][t]
    w1, w2, k_, d_ = M["WT1"][t], M["WT2"][t], M["SRSI_K"][t], M["SRSI_D"][t]
    vk = M["vk"][t]; rv = M["rvol"][t]
    return {"rsi": float(M["RSI"][t]), "adx": float(M["ADX"][t]), "vk": float(np.clip(vk, 0, 5)) if np.isfinite(vk) else 1.0,
            "rvol15": float(np.isfinite(rv) and rv >= 1.5),
            "trend_uyum": float(C[t] > e50 and (not np.isfinite(s200) or e50 > s200)),
            "e20_atr": float(np.clip((C[t] - M["EMA20"][t]) / at[t], -3, 6)), "risk_atr": float(np.clip((C[t] - stop) / at[t], 0, 4)),
            "rejim": float(rj), "ust": float(ut * yon), "yapi": float(oz["yapi"]), "mum": float(oz["mum"]), "oda": float(oz["oda"]),
            "wt1": float(np.clip(w1, -100, 100) / 100) if np.isfinite(w1) else 0.0, "wt_yukari": float(w1 > w2), "wt_os": float(w1 < -53),
            "wt_ob": float(w1 > 53), "srk": float(k_ / 100) if np.isfinite(k_) else 0.5, "st_yukari": float(k_ > d_), "st_dusuk": float(k_ < 20),
            "st_yuksek": float(k_ > 80), "srwt": F.srwt(M, t),
            # gecikme ölçüsü: girişin son 20 mumdaki uç noktadan (AL'da dip, SAT'ta ayna sayesinde tepe) uzaklığı, ATR cinsinden
            "dip_atr": float(np.clip((C[t] - np.min(M["Low"][max(0, t - 19):t + 1])) / at[t], 0, 10)) if at[t] > 0 else 0.0,
            "risk_yuzde": float(np.clip(abs(C[t] - stop) / abs(C[t]), 1e-4, 1)) if C[t] else 0.05}   # SAT'ta seri aynalı (negatif fiyat): mutlak değer


def olaylar(veri, onder, tf, pz):
    rejim = AF.rejim_serisi(veri[onder]) if onder in veri else None
    kayit, kontrol = [], []
    for kod, d in veri.items():
        if kod == onder: continue
        try:
            G = T.gostergeler(d); A = F.diziler(d, G)
        except Exception as ex:
            log("gösterge", kod, ex); continue
        n = len(A["Close"]); bas = 220 if tf not in ("H", "A") else 60
        rj = rejim.reindex(d.index, method="ffill").fillna(0).to_numpy() if rejim is not None else np.zeros(n)
        ut = ust_trend(d, tf)
        for yon in (1, -1):
            M = F.ayna(A, yon); tet = F.tetikler(M, ek=EK)
            sal = F.salinimlar(M["High"], M["Low"])
            H, L, C, O = M["High"].tolist(), M["Low"].tolist(), M["Close"].tolist(), M["Open"].tolist()
            for k, (m, stop) in tet.items():
                for t in np.flatnonzero(m):
                    if t < bas or t >= n - 1: continue
                    s = F.simule(H, L, C, t, C[t], stop[t], RLER, F.MAKS_BAR[tf], O)
                    if not s: continue
                    kayit.append({"kod": kod, "zaman": d.index[t], "kurulum": k, "yon": yon, "R": s[0], "asama": s[1],
                                  **ozellik(M, t, stop[t], sal, rj[t] * yon, ut[t], yon)})
            at = M["ATR"]
            for t in range(bas, n - 1, 7):     # kontrol: rastgele giriş, stop 1,5 ATR, aynı merdiven
                if not np.isfinite(at[t]) or at[t] <= 0: continue
                s = F.simule(H, L, C, t, C[t], C[t] - 1.5 * at[t], RLER, F.MAKS_BAR[tf], O)
                if s: kontrol.append({"zaman": d.index[t], "yon": yon, "R": s[0]})
    df = pd.DataFrame(kayit)
    if len(df):
        say = df.groupby(["zaman", "yon"])["kod"].transform("count")
        df["kume"] = ((say / max(1, len(veri) - 1)) <= F.KUME_ORAN).astype(float)
    return df, pd.DataFrame(kontrol)


OZ = ["rsi", "adx", "vk", "rvol15", "trend_uyum", "e20_atr", "risk_atr", "rejim", "ust", "yapi", "mum", "oda", "kume",
      "wt1", "wt_yukari", "wt_os", "wt_ob", "srk", "st_yukari", "st_dusuk", "st_yuksek", "dip_atr"]


def ridge(X, y, lam=10.0):
    m, s = X.mean(), X.std().replace(0, 1)
    Z = ((X - m) / s).to_numpy(); A_ = np.c_[np.ones(len(Z)), Z]
    w = np.linalg.solve(A_.T @ A_ + lam * np.diag([0] + [1] * Z.shape[1]), A_.T @ y)
    return {"sabit": float(w[0]), **{k: float(v) for k, v in zip(X.columns, w[1:])}}, {"ort": {k: float(v) for k, v in m.items()}, "sd": {k: float(v) for k, v in s.items()}}


def tahmin(X, w, ol):
    z = np.full(len(X), w["sabit"])
    for k, v in w.items():
        if k != "sabit": z += v * (X[k].to_numpy() - ol["ort"][k]) / (ol["sd"][k] or 1)
    return z


def yuzdelik(z, q):
    q = np.asarray(q); p = np.interp(z, q, [5, 25, 50, 75, 95])
    p = np.where(z > q[-1], np.minimum(100, 95 + (z - q[-1]) / max(1e-9, q[-1] - q[-2]) * 20), p)
    return np.where(z < q[0], np.maximum(0, 5 - (q[0] - z) / max(1e-9, q[1] - q[0]) * 20), p)


def X_(d, kurulumlar):
    X = d[OZ].astype(float).fillna(0).copy()
    for k in kurulumlar: X["k_" + k] = (d["kurulum"] == k).astype(float)
    return X


def model(df, ad):
    out = {}
    for yon in (1, -1):
        d = df[df["yon"] == yon].sort_values("zaman").reset_index(drop=True)
        if len(d) < 300: out[str(yon)] = {"gecerli": False, "not": "az olay", "n": int(len(d))}; continue
        kur = sorted(d["kurulum"].unique())
        X = X_(d, kur); X = X.loc[:, X.std() > 0]
        kes = int(len(d) * 0.6); E, S = slice(0, kes), slice(kes, None)
        y = d["R"].clip(-1.5, 4).to_numpy()
        w, ol = ridge(X.iloc[E], y[E]); zE, zS = tahmin(X.iloc[E], w, ol), tahmin(X.iloc[S], w, ol)
        q = np.percentile(zE, [5, 25, 50, 75, 95]); p = yuzdelik(zS, q); r = d["R"].to_numpy()[S]
        ust = p >= 65; c = pd.qcut(pd.Series(p).rank(method="first"), 4, labels=False).to_numpy()
        cr = [float(r[c == i].mean()) for i in range(4)]
        sin = {"n": int(len(r)), "ust65_n": int(ust.sum()), "ust65_R": float(r[ust].mean()) if ust.any() else None,
               "alt_R": float(r[~ust].mean()) if (~ust).any() else None, "ceyrek": [round(v, 3) for v in cr], "hepsi_R": float(r.mean()),
               "baslangic": str(d["zaman"].iloc[kes])[:10]}
        gec = bool(ust.sum() >= 40 and cr[3] > cr[0] and cr[3] >= max(cr[1], cr[2]) - 0.02 and (sin["ust65_R"] or 0) > (sin["alt_R"] or 0) + 0.05
                   and (sin["ust65_R"] or 0) > 0)
        w2, ol2 = ridge(X, y); z = tahmin(X, w2, ol2)
        out[str(yon)] = {"gecerli": gec, "sinama": sin, "agirlik": w2, "olcek": ol2, "dagilim": np.percentile(z, [5, 25, 50, 75, 95]).tolist(),
                         "n": int(len(d)), "agirlik_sirasi": sorted(((k, round(v, 3)) for k, v in w2.items() if k != "sabit"), key=lambda x: -abs(x[1]))[:12]}
        log(ad, "yön", yon, "geçerli" if gec else "geçersiz", sin)
    return out


def kurulum_karari(df, K, ad):
    """Yeni ve Aşama 7/10c kurulumlarını eski/yeni yarıda kontrolle kıyasla (yalnız bilgi + yeni WT/WTT/STOCH için açma kararı)."""
    orta = df["zaman"].sort_values().iloc[len(df) // 2] if len(df) else None
    out = {}
    for (k, y), g in df.groupby(["kurulum", "yon"]):
        r = {}
        for yari, mk in (("eski", g["zaman"] < orta), ("yeni", g["zaman"] >= orta)):
            kk = K[(K["yon"] == y) & ((K["zaman"] < orta) if yari == "eski" else (K["zaman"] >= orta))]
            r[yari] = {"n": int(mk.sum()), "ortR": round(float(g.loc[mk, "R"].mean()), 3) if mk.any() else None,
                       "kontrolR": round(float(kk["R"].mean()), 3) if len(kk) else None}
        ac = all((r[x]["n"] or 0) >= 30 and r[x]["ortR"] is not None and r[x]["ortR"] > 0.02 and r[x]["ortR"] > (r[x]["kontrolR"] or 0)
                 for x in ("eski", "yeni"))
        out[f"{k}|{y}"] = {**r, "ac": ac}
        log(ad, k, y, r, "AÇ" if ac else "")
    return out


def calistir(isler):
    os.makedirs("f17", exist_ok=True)
    for i in isler:
        ozet, mdl = {}, {}
        t0 = time.time(); pz, tf = AF.PZ_TF[i]
        if i == "kripto4s": veri, onder = AF.kripto_veri("4h")
        elif i == "kriptog": veri, onder = AF.kripto_veri("1d")
        elif i == "bistg": veri, onder = AF.bist_veri()
        elif i == "bist4s": veri, onder = AF.bist4s_veri()
        elif i == "bisth": veri, onder = AF.bist_veri(); veri = AF.haftalik(veri)
        elif i == "abdg": veri, onder = AF.abd_veri()
        elif i == "abdh": veri, onder = AF.abd_veri(); veri = AF.haftalik(veri)
        elif i == "emtiag": veri, onder = AF.emtia_veri()
        else: continue
        log(f"{i}: {len(veri)} varlık, veri {time.time() - t0:.0f} sn")
        df, K = olaylar(veri, onder, tf, pz)
        log(i, len(df), "olay", len(K), "kontrol")
        if not len(df): continue
        df.to_csv(f"f17/olay_{i}.csv.gz", index=False)
        kk = kurulum_karari(df, K, i)
        m = model(df, i)
        ozet[i] = {"olay": int(len(df)), "kurulum": kk, "model": {y: {k: v for k, v in x.items() if k not in ("agirlik", "olcek")} for y, x in m.items()},
                   "kontrol": {str(y): round(float(K[K["yon"] == y]["R"].mean()), 3) for y in (1, -1) if len(K)}}
        mdl[f"{pz}|{tf}"] = {"model": m, "yeni_kurulum": sorted({k.split("|")[0] for k, v in kk.items() if v["ac"] and k.split("|")[0] in ("WT", "WTT", "STOCH")
                                                                and k.endswith("|1")}),
                             "yeni_kurulum_sat": sorted({k.split("|")[0] for k, v in kk.items() if v["ac"] and k.split("|")[0] in ("WT", "WTT", "STOCH")
                                                         and k.endswith("|-1")})}
        json.dump(ozet, open(f"f17/ozet_{i}.json", "w"), ensure_ascii=False, indent=1, default=str)
        json.dump(mdl, open(f"f17/model_{i}.json", "w"), ensure_ascii=False, default=float)
        log(f"{i} süre {time.time() - t0:.0f} sn")


if __name__ == "__main__":
    calistir(sys.argv[1:] or ["bistg"])
