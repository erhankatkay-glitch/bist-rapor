# -*- coding: utf-8 -*-
"""Fırsatlar için STRATEJİ FABRİKASI (Aşama 18) — her piyasa ve zaman dilimi (4 saatlik, günlük, haftalık, aylık) için ayrı.

FiboAyna fabrikasıyla aynı yöntem, normal fırsat kurulumlarına uygulanır:
 1. Olaylar canlı motorla AYNI fonksiyonlardan (firsat.tetikler / simule; 1R-2R-3R merdiveni) üretilir; her olayın o ana kadarki
    özellikleri yazılır (piyasa yönü, üst zaman dilimi, price action, trend, ADX, hacim, RSI, WaveTrend, Stokastik RSI, toplu sinyal).
 2. Aday strateji = kurulum × yön × (en çok 2 teyit filtresi). Kontrol: aynı filtrelerle rastgele mumlarda giriş (stop 1,5 ATR).
 3. Kapılar: yeterli olay, rastgeleye göre fark ≥ 0,05R ve t ≥ 3 (tarihe göre kümelenmiş standart hata), kendi ortalaması ≥ 0,05R, eğitimin iki yarısında ve son diliminde artı.
 4. İleri yürüyen sınama: veri zamana göre 5 dilime bölünür; her dilim yalnız öncekilerle seçilen stratejilerle sınanır.
 5. Puan modeli (ridge) yalnız seçilen stratejilerin olaylarıyla, o zaman dilimine özel; mutlak / aynı mum göreli / karışık
    puan sınamada karşılaştırılır. Geçmezse o zaman diliminde puan verilmez (kural puanı sürer).
Çıktı: f18/model_<is>.json, f18/ozet_<is>.json.  Kullanım: python firsat_fabrika.py <is>  (ör. bist_G, kripto_4S)"""
import itertools
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

import arastirma17 as A17
import dogrulama as DG
import arastirma_firsat as AF
import bist_teknik as T
import firsat as F

EK = A17.EK
RLER = (1.0, 2.0, 3.0)
FILTRELER = ["rejim_uyum", "rejim_ters_degil", "ust_uyum", "yapi", "mum", "oda", "kume", "trend_uyum", "adx20", "rvol15",
             "wt_yukari", "wt_os", "st_yukari", "st_dusuk", "srwt", "rsi_orta", "e20_yakin", "erken", "gec_degil"]
FILTRE_AD = {"rejim_uyum": "piyasa öncüsü aynı yönde", "rejim_ters_degil": "piyasa öncüsü ters değil", "ust_uyum": "üst zaman dilimi aynı yönde",
             "yapi": "piyasa yapısı uyumlu", "mum": "mum teyidi", "oda": "H1'e yer var", "kume": "toplu sinyal değil", "trend_uyum": "EMA50/SMA200 uyumlu",
             "adx20": "ADX ≥ 20", "rvol15": "hacim ≥ 1,5x", "wt_yukari": "WaveTrend yönü uyumlu", "wt_os": "WaveTrend aşırı bölgeden",
             "st_yukari": "Stok. RSI yönü uyumlu", "st_dusuk": "Stok. RSI aşırı bölgeden", "srwt": "Stok. RSI → 1-2 mum sonra WaveTrend", "rsi_orta": "RSI 40-65", "e20_yakin": "EMA20'ye yakın",
             "erken": "erken giriş (dipten ≤ 1,5 ATR)", "gec_degil": "geç değil (dipten ≤ 3 ATR)"}
NMIN = {"4S": 60, "G": 60, "H": 40, "A": 25}
MALIYET = {"bist": 0.004, "abd": 0.002, "kripto": 0.002, "emtia": 0.002}   # gidiş-dönüş komisyon + kayma (oran); kapı: 2 katında da kârlı mı
PLASEBO = ["P~" + f for f in FILTRELER]          # satırları karıştırılmış sahte filtreler (gürültü çıtası için)
DSR_KAPI = os.environ.get("DSR_KAPI", "kapi")    # "kapi": düzeltilmiş Sharpe < DSR_MIN olan strateji atılır; "kayit": yalnız yazılır
T_MIN, FARK_MIN, EN_COK = 3.0, 0.05, 6


def log(*a): print(*a, flush=True)


# ------------------------------------------------------------------ veri (uzun geçmiş)
def _binance_uzun(baz, aralik, bas="2019-01-01"):
    import bist_kripto as KR
    son, out, t0 = None, [], int(pd.Timestamp(bas).timestamp() * 1000)
    for _ in range(12):
        prm = {"symbol": f"{baz}USDT", "interval": aralik, "limit": 1000}
        if son: prm["endTime"] = son
        k = KR._get(f"{KR.BINANCE}/klines", **prm)
        if not k: break
        out = k + out; son = k[0][0] - 1
        if k[0][0] <= t0 or len(k) < 1000: break
        time.sleep(0.15)
    df = pd.DataFrame(out, columns=["t", "Open", "High", "Low", "Close", "Volume", "tk", "QuoteVol", "n", "TakerBuy", "b", "c"])
    df.index = pd.to_datetime(df["t"], unit="ms"); df.index.name = None
    return df[["Open", "High", "Low", "Close", "Volume", "TakerBuy"]].astype(float)


def _yf(semboller, sure):
    import yfinance as yf
    out = {}
    for i in range(0, len(semboller), 60):
        g = semboller[i:i + 60]
        v = yf.download(g, period=sure, interval="1d", auto_adjust=True, progress=False, group_by="ticker", threads=True)
        for s in g:
            try:
                d = (v[s] if isinstance(v.columns, pd.MultiIndex) else v).dropna(subset=["Close"])
                d.index = d.index.tz_localize(None) if d.index.tz is not None else d.index
                d = d[(d["High"] > 0) & (d["Low"] > 0)]
                if len(d) >= 300: out[s] = d
            except Exception:
                pass
        time.sleep(2)
    return out


def _resample(veri, kural):
    agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    return {k: d[list(agg)].resample(kural).agg(agg).dropna(subset=["Close"]) for k, d in veri.items()}


def veri(pz, tf, kripto_n=70):
    if pz == "kripto":
        import kapanis as K
        ev = sorted(K.kripto_evren(), key=lambda e: -e["hacim"])
        ev = [e for e in ev if e["borsa"] == "Binance"][:kripto_n]   # strateji testi daha geniş havuz alır (o tarihteki evren için)
        out = {}
        for e in ev + [{"baz": "BTC"}]:
            try:
                d = _binance_uzun(e["baz"], "4h" if tf == "4S" else "1d", "2023-06-01" if tf == "4S" else "2019-01-01")
                if len(d) >= 300: out[e["baz"]] = d
            except Exception as x:
                log("veri", e["baz"], str(x)[:60])
        if tf in ("H", "A"): out = _resample(out, "W-FRI" if tf == "H" else "ME")
        return out, "BTC"
    if pz == "bist" and tf == "4S": return AF.bist4s_veri(150)
    sure = "10y" if tf == "G" else "max"
    if pz == "bist":
        import bist_evren as EV
        df, _, _ = EV.bist_listesi(); kod = sorted(df["Kod"])
        ham = _yf([k + ".IS" for k in kod] + ["XU100.IS"], sure)
        ham = {k[:-3]: d for k, d in ham.items()}
        hac = {k: float((d["Close"] * d["Volume"]).tail(60).mean()) for k, d in ham.items() if k != "XU100"}
        sec = sorted(hac, key=lambda k: -hac[k])[:150]; out = {k: ham[k] for k in sec + ["XU100"] if k in ham}; onder = "XU100"
    elif pz == "abd":
        import bist_abd as AB
        lk, _ = AB.likit_hisseler(AB.tum_hisseler()); sem = list(lk.sort_values("Dolar hacim", ascending=False).head(200)["Sembol"]) + ["^GSPC"]
        out = _yf(sem, sure); out = {("SPX" if k == "^GSPC" else k): d for k, d in out.items()}; onder = "SPX"
    else:
        import bist_varlik as V
        sem = {k: v[0] for k, v in V.VARLIKLAR.items() if v[2] == "emtia" and v[0]}
        ham = _yf(list(sem.values()), sure); ters = {v: k for k, v in sem.items()}
        out = {ters[s]: d for s, d in ham.items()}; onder = None
    if tf in ("H", "A"): out = _resample(out, "W-FRI" if tf == "H" else "ME")
    return out, onder


# ------------------------------------------------------------------ olaylar (kurulumlar + kontrol, aynı özelliklerle)
def olaylar(veri_, onder, tf):
    rejim = AF.rejim_serisi(veri_[onder]) if onder in veri_ else None
    kayit = []
    bas0 = 220 if tf in ("4S", "G") else 60
    for kod, d in veri_.items():
        if kod == onder or len(d) < bas0 + 30: continue
        try:
            G = T.gostergeler(d); A = F.diziler(d, G)
        except Exception as ex:
            log("gösterge", kod, ex); continue
        n = len(A["Close"])
        rj = rejim.reindex(d.index, method="ffill").fillna(0).to_numpy() if rejim is not None else np.zeros(n)
        ut = A17.ust_trend(d, tf)
        for yon in (1, -1):
            M = F.ayna(A, yon); tet = F.tetikler(M, ek=EK)
            sal = F.salinimlar(M["High"], M["Low"])
            H, L, C, O = M["High"].tolist(), M["Low"].tolist(), M["Close"].tolist(), M["Open"].tolist()
            at = M["ATR"]
            isler = [(k, m, st) for k, (m, st) in tet.items()]
            km = np.zeros(n, bool); km[bas0::5] = True
            isler.append(("K", km, np.array(C) - 1.5 * at))
            for k, m, stop in isler:
                for t in np.flatnonzero(m):
                    if t < bas0 or t >= n - 1 or not np.isfinite(stop[t]) or not np.isfinite(at[t]) or at[t] <= 0: continue
                    s = F.simule(H, L, C, t, C[t], stop[t], RLER, F.MAKS_BAR[tf], O)
                    if not s: continue
                    oz = A17.ozellik(M, t, stop[t], sal, rj[t] * yon, ut[t], yon)
                    kayit.append({"kod": kod, "zaman": d.index[t], "kurulum": k, "yon": yon, "R": float(s[0]), "asama": s[1], **oz})
    df = pd.DataFrame(kayit)
    if len(df):
        say = df[df["kurulum"] != "K"].groupby(["zaman", "yon"])["kod"].transform("count")
        df["kume"] = 1.0
        df.loc[say.index, "kume"] = ((say / max(1, len(veri_) - 1)) <= F.KUME_ORAN).astype(float)
        df["R"] = df["R"].clip(-3, 6)           # veri hatası / boşluk aşırılarını sınırla
    return df


def bayraklar(df):
    B = pd.DataFrame(index=df.index)
    B["rejim_uyum"] = df["rejim"] > 0; B["rejim_ters_degil"] = df["rejim"] >= 0; B["ust_uyum"] = df["ust"] > 0
    for k in ("yapi", "mum", "oda", "kume", "trend_uyum", "rvol15", "wt_yukari", "wt_os", "st_yukari", "st_dusuk", "srwt"): B[k] = df[k] > 0.5
    B["adx20"] = df["adx"] >= 20; B["rsi_orta"] = (df["rsi"] >= 40) & (df["rsi"] <= 65); B["e20_yakin"] = df["e20_atr"] <= 2
    d_ = df["dip_atr"] if "dip_atr" in df else pd.Series(0.0, index=df.index)
    B["erken"] = d_ <= 1.5; B["gec_degil"] = d_ <= 3.0
    return B


# ------------------------------------------------------------------ fabrika
class Hiz:
    """Hızlı değerlendirme: (kurulum, yön) satır dizinleri ve filtre matrisi numpy'da."""
    def __init__(self, df, B, dil):
        self.R = df["R"].to_numpy(float); self.a = df["asama"].to_numpy(); self.dil = np.asarray(dil)
        sut = FILTRELER + [p for p in PLASEBO if p in B]; self.Bm = B[sut].to_numpy(bool)
        self.fi = {f: i for i, f in enumerate(sut)}
        g = df.groupby(["kurulum", "yon"]).indices; self.idx = {k: np.asarray(v) for k, v in g.items()}
        self.gun = pd.factorize(pd.to_datetime(df["zaman"]).dt.normalize())[0]
        ry = df["risk_yuzde"].to_numpy(float) if "risk_yuzde" in df else np.full(len(df), 0.05)
        self.mR = MALIYET.get(getattr(df, "attrs", {}).get("pz", ""), 0.003) / np.clip(ry, 0.003, None)   # işlem başı maliyet (R cinsinden)   # tarih kümeleri (aynı gün olayları birbirine bağlı)

    def degerle(self, kur, yon, fl, dilim):
        """dilim: kabul edilen dilim numaraları (küme)."""
        r_ = self.idx.get((kur, yon)); k_ = self.idx.get(("K", yon))
        if r_ is None or k_ is None: return None
        def sec_(ix):
            m = np.isin(self.dil[ix], dilim)
            for f in fl: m &= self.Bm[ix, self.fi[f]]
            return ix[m]
        a, b = sec_(r_), sec_(k_)
        if len(a) < 5 or len(b) < 5: return None
        r, r0 = self.R[a], self.R[b]
        # tarihe göre kümelenmiş standart hata (MIT 18.S096 / mit-trader): aynı gün onlarca hissede çıkan sinyaller bağımsız sayılmaz
        def kse(ix, x):
            u = x - x.mean(); g = np.bincount(self.gun[ix], u); G = int((g != 0).sum())
            v = float((g ** 2).sum()) / len(x) ** 2 * (G / max(1, G - 1))
            return max(v, x.var(ddof=1) / len(x))     # kümeleme varyansı asla bağımsız varsayımın altına inmez
        se = math.sqrt(kse(a, r) + kse(b, r0))
        return {"n": int(len(r)), "R": float(r.mean()), "R0": float(r0.mean()), "fark": float(r.mean() - r0.mean()),
                "t": float((r.mean() - r0.mean()) / se) if se > 0 else 0.0, "kazanma": float((r > 0).mean()), "p1": float((self.a[a] >= 1).mean()),
                "sr": float(r.mean() / r.std(ddof=1)) if r.std(ddof=1) > 0 else 0.0, "_r": r,
                "R_2x_maliyet": float((r - 2 * self.mR[a]).mean())}


def sec(H, df, son_dilim, tf):
    """son_dilim dahil önceki dilimlerle seçim (ileriye bakmadan)."""
    if son_dilim < 1: return []
    egit = list(range(son_dilim + 1)); yarim = son_dilim // 2
    parca = [list(range(yarim + 1)), list(range(yarim + 1, son_dilim + 1)), [son_dilim]]
    nmin = NMIN[tf] * (son_dilim + 1) / 5
    out = []
    plas = [p for p in PLASEBO if p in H.fi]
    for yon in (1, -1):
        aday = []; srs = []; psr = []; cita = {}
        for kur in sorted({k for (k, y) in H.idx if y == yon} - {"K"}):
            # gürültü çıtası: aynı arama, bilgi taşımayan (karıştırılmış) filtrelerle — tesadüfün ulaşabildiği en iyi t
            pb = -9.0; d0 = H.degerle(kur, yon, (), egit); sr_b = d0["sr"] if d0 else None
            for fl in [(f,) for f in plas] + list(itertools.combinations(plas, 2)):
                d = H.degerle(kur, yon, fl, egit)
                if d and d["n"] >= nmin:
                    pb = max(pb, d["t"]); srs.append(d["sr"])
                    if sr_b is not None: psr.append(d["sr"] - sr_b)   # sahte filtrenin kurulumun kendi Sharpe'ından sapması = saf seçim gürültüsü
            cita[kur] = pb
            for fl in [()] + [(f,) for f in FILTRELER] + list(itertools.combinations(FILTRELER, 2)):
                d = H.degerle(kur, yon, fl, egit)
                if d and d["n"] >= nmin: srs.append(d["sr"])
                if not d or d["n"] < nmin or d["fark"] < FARK_MIN or d["t"] < T_MIN or d["R"] < FARK_MIN: continue
                if fl and d["t"] <= pb: continue          # filtre, sahte filtrelerin tesadüfen ulaştığından iyi değil → bulgu değil
                if d["R_2x_maliyet"] <= 0: continue        # komisyon + kayma iki katına çıkınca zarar ediyor → kâğıt üstünde kazanç
                aday.append((d["t"], kur, fl, d))
        aday.sort(key=lambda x: -x[0]); secilen = []
        # Sharpe varyansı yalnız sahte (bilgisiz) adaylardan: şansın ürettiği Sharpe yayılımı; deneme sayısı = tüm adaylar
        srv = float(np.var(psr)) if len(psr) > 2 else 0.0
        for tt, kur, fl, d in aday:
            if len(secilen) >= EN_COK: break
            if any(s["kurulum"] == kur for s in secilen): continue
            if not all((dp := H.degerle(kur, yon, fl, pr)) and dp["fark"] > 0 for pr in parca): continue
            # filtresiz kurulum yalnız kurulumlar arasından seçildi (deneme = kurulum sayısı); filtreli aday tüm kombinasyonlardan
            nb = len({k for (k, y_) in H.idx if y_ == yon} - {"K"})
            p_, sr_, s0_ = DG.dsr(d["_r"] - d["R0"], srv, nb)   # kontrol girişine göre fazla getirinin düzeltilmiş Sharpe'ı
            if fl:   # filtreli adayda soru "filtre, kurulumun kendisine bir şey katıyor mu": sapma Sharpe'ı ile
                d0 = H.degerle(kur, yon, (), egit)
                if d0: p_, sr_, s0_ = DG.dsr(d["_r"] - d0["R"], srv, len(srs))
            if DSR_KAPI == "kapi" and p_ is not None and p_ < DG.DSR_MIN: continue
            e = {k: v for k, v in d.items() if k != "_r"}
            e.update({"gurultu_t": round(cita[kur], 2), "dsr": None if p_ is None else round(p_, 3), "sr0": None if s0_ is None else round(s0_, 3), "deneme": len(srs)})
            secilen.append({"kurulum": kur, "yon": yon, "filtre": list(fl), "egitim": e})
        out += secilen
    return out


def eslesen(df, B, S, mask):
    m = pd.Series(False, index=df.index)
    for s in S:
        x = (df["kurulum"] == s["kurulum"]) & (df["yon"] == s["yon"]) & mask
        for f in s["filtre"]: x &= B[f]
        m |= x
    return m


def model(df, B, S, dil, yon):
    m = eslesen(df, B, [s for s in S if s["yon"] == yon], pd.Series(True, index=df.index))
    D = df[m].copy()
    if len(D) < 150: return {"gecerli": False, "not": "az olay", "n": int(len(D))}
    kur = sorted(D["kurulum"].unique())
    X = A17.X_(D, kur); X = X.loc[:, X.std() > 0]
    E, T_ = (dil[D.index] <= 2).to_numpy(), (dil[D.index] >= 3).to_numpy()
    if E.sum() < 100 or T_.sum() < 40: return {"gecerli": False, "not": "az olay", "n": int(len(D))}
    y = D["R"].clip(-1.5, 4).to_numpy()
    w, ol = A17.ridge(X[E], y[E]); zE, zT = A17.tahmin(X[E], w, ol), A17.tahmin(X[T_], w, ol)
    q = np.percentile(zE, [5, 25, 50, 75, 95])
    gor = lambda Dd, z: z - pd.Series(z, index=Dd.index).groupby(Dd["zaman"]).transform("median").to_numpy()
    qr = np.percentile(gor(D[E], zE), [5, 25, 50, 75, 95])
    r = D["R"].to_numpy()[T_]; sonuc = {}
    for tur, p in (("mutlak", A17.yuzdelik(zT, q)), ("goreli", A17.yuzdelik(gor(D[T_], zT), qr)),
                   ("karisik", 0.5 * A17.yuzdelik(zT, q) + 0.5 * A17.yuzdelik(gor(D[T_], zT), qr))):
        ust = p >= 65; c = pd.qcut(pd.Series(p).rank(method="first"), 4, labels=False).to_numpy(); cr = [float(r[c == i].mean()) for i in range(4)]
        sonuc[tur] = {"ust65_n": int(ust.sum()), "ust65_R": float(r[ust].mean()) if ust.any() else None, "alt_R": float(r[~ust].mean()) if (~ust).any() else None,
                      "ceyrek": [round(v, 3) for v in cr], "pay65": float(ust.mean())}
        sonuc[tur]["gecerli"] = bool(ust.sum() >= 25 and cr[3] > cr[0] and (sonuc[tur]["ust65_R"] or 0) > max(0.0, sonuc[tur]["alt_R"] or 0) + 0.05)
    iyi = [k for k in ("goreli", "karisik", "mutlak") if sonuc[k]["gecerli"]]
    tur = max(iyi, key=lambda k: sonuc[k]["ust65_R"]) if iyi else None
    w2, ol2 = A17.ridge(X, y); z = A17.tahmin(X, w2, ol2)
    return {"gecerli": tur is not None, "tur": tur, "agirlik": w2, "olcek": ol2, "dagilim": np.percentile(z, [5, 25, 50, 75, 95]).tolist(),
            "dagilim_goreli": np.percentile(gor(D, z), [5, 25, 50, 75, 95]).tolist(), "sinama": sonuc, "n": int(len(D))}


def calistir(is_):
    pz, tf = is_.split("_"); t0 = time.time()
    veri_, onder = veri(pz, tf); log(is_, len(veri_), "varlık", round(time.time() - t0), "sn")
    df = olaylar(veri_, onder, tf); log(is_, len(df), "olay", round(time.time() - t0), "sn")
    os.makedirs("f18", exist_ok=True)
    if not len(df): return
    df = df.sort_values("zaman").reset_index(drop=True); df.attrs["pz"] = pz
    B = bayraklar(df)
    for k, v in DG.plasebo(B, FILTRELER).items(): B[k] = v
    z = df["zaman"].rank(method="first") / len(df); dil = np.minimum(4, (z * 5).astype(int))
    H = Hiz(df, B, dil); wf = {}
    # ambargo (López de Prado, temizlenmiş sınama): ileri yürüyen her adımda, eğitimin son diliminde işlemi sınama dönemine
    # taşan olaylar (en uzun tutma süresi kadar) eğitimden çıkarılır; sonucu sınama döneminin fiyatlarına bağlı olan işlem eğitimi beslemesin.
    zm = pd.to_datetime(df["zaman"]).dt.tz_localize(None) if getattr(pd.to_datetime(df["zaman"]).dt, "tz", None) else pd.to_datetime(df["zaman"])
    bar = {"4S": pd.Timedelta(hours=7), "G": pd.Timedelta(days=1.45), "H": pd.Timedelta(days=7), "A": pd.Timedelta(days=31)}[tf]
    amb = bar * F.MAKS_BAR[tf]
    for k in (2, 3, 4):
        bas_k = zm[dil == k].min(); dil_k = np.array(dil, copy=True)
        dil_k[(dil_k == k - 1) & (zm.to_numpy() > (bas_k - amb).to_datetime64())] = -1
        S = sec(Hiz(df, B, dil_k), df, k - 1, tf)
        sonuc = {}
        for yon in (1, -1):
            Sy = [s for s in S if s["yon"] == yon]
            m = eslesen(df, B, Sy, dil == k); kk = (df["kurulum"] == "K") & (df["yon"] == yon) & (dil == k)
            if m.any(): sonuc[str(yon)] = {"n": int(m.sum()), "R": round(float(df.loc[m, "R"].mean()), 3), "kontrolR": round(float(df.loc[kk, "R"].mean()), 3) if kk.any() else None}
        wf[f"dilim{k}"] = {"baslangic": str(df.loc[dil == k, "zaman"].min())[:10], "ambargo_cikan": int(((dil == k - 1) & (dil_k == -1)).sum()), "strateji": [f"{s['kurulum']}|{'+'.join(s['filtre'])}|{s['yon']}" for s in S], "sonuc": sonuc}
        log(is_, "ileri", k, wf[f"dilim{k}"])
    S = sec(H, df, 4, tf)
    for s in S:
        son = H.degerle(s["kurulum"], s["yon"], tuple(s["filtre"]), [4])
        if son: son.pop("_r", None)
        s["son_dilim"] = son; s["egitim"] = {k: round(v, 3) for k, v in s["egitim"].items()}
        s["ad"] = F.KURULUM.get(s["kurulum"], (s["kurulum"], s["kurulum"]))[0 if s["yon"] == 1 else 1] + (" · " + ", ".join(FILTRE_AD[f] for f in s["filtre"]) if s["filtre"] else "")
    for s in S:   # gecikme denetimi: stratejinin geçmiş olaylarında girişin dipten uzaklığına göre sonuç
        m = eslesen(df, B, [s], pd.Series(True, index=df.index)); D_ = df[m]
        if "dip_atr" in D_ and len(D_):
            kv = pd.cut(D_["dip_atr"], [-1, 1.5, 3, 99], labels=["≤1,5 ATR", "1,5–3 ATR", "> 3 ATR"])
            s["gecikme"] = {str(k): {"n": int(len(g)), "R": round(float(g["R"].mean()), 3)} for k, g in D_.groupby(kv, observed=True)}
            s["gecikme"]["medyan_dip_atr"] = round(float(D_["dip_atr"].median()), 2)
    M = {str(y): model(df, B, S, dil, y) for y in (1, -1)}
    for y, m in M.items(): log(is_, "model", y, m.get("gecerli"), m.get("tur"), {k: v for k, v in (m.get("sinama") or {}).get(m.get("tur") or "", {}).items()})
    json.dump({f"{pz}|{tf}": {"v2": True, "secim": S, "model": M, "ileri": wf}}, open(f"f18/model_{is_}.json", "w"), ensure_ascii=False, default=float)
    json.dump({"is": is_, "olay": int(len(df)), "varlik": len(veri_), "secim": S, "ileri": wf,
               "model": {y: {k: v for k, v in m.items() if k not in ("agirlik", "olcek")} for y, m in M.items()}},
              open(f"f18/ozet_{is_}.json", "w"), ensure_ascii=False, indent=1, default=float)
    log(is_, "bitti", round(time.time() - t0), "sn")


if __name__ == "__main__":
    for i in sys.argv[1:]: calistir(i)
