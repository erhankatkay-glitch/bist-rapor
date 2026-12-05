# -*- coding: utf-8 -*-
"""ALFA UZMANI — Microsoft Qlib'in "Alpha158" özellik kütüphanesinden (MIT lisansı) uyarlanmış fiyat/hacim özellikleri.

Fikir Qlib'den (qlib/contrib/data/loader.py · Alpha158DL.get_feature_config): mum şekli (KMID, KLEN, KSFT…) ve 5/10/20/60
günlük pencerelerde ROC, MA, STD, MAX/MIN, RSV, eğim (BETA), R², zirve/dip günü (IMAX/IMIN), yükselen gün farkı (CNTD),
kazanç/kayıp dengesi (SUMD), hacim oranları (VMA, VSTD, WVMA, VSUMD), fiyat-hacim korelasyonu (CORR, CORD). Ayrıca HKUDS/Vibe-Trading
(MIT) "Alpha Zoo" akademik faktörlerinden altısı (52 hafta zirvesi, Amihud likiditesizlik, 12-1 momentum, MAX, çarpıklık,
oynaklık) formülden yeniden yazıldı. Kod yeniden
yazıldı (Qlib'in ifade motoru kullanılmıyor); bütün özellikler nedenseldir (t günü yalnız t'ye kadarki veriyle).

Eğitim (uzman_egitim.py içinde): her anlık görüntüde özellikler kesitsel sıraya çevrilir; ileri fazla getiriyle IC'si |t| ≥ 2
olan özellikler işaretleriyle seçilir, birbirine çok benzeyenler (sıra korelasyonu > 0,7) elenir, en çok 8 özellik eşit
ağırlıkla birleşir. İsabet "çapraz uydurma" ile ölçülür: yarılardan biriyle öğrenilen model diğer yarıda puanlanır, arada
60 iş günü ambargo (ileri getiri pencereleri örtüşmesin). Örneklem dışı IC anlamlı değilse uzman kapalı kalır.
Canlı: python alfa.py <cikti> [pz...] → <cikti>/alfa/<pz>.json (son eğitimdeki modelle bugünün puanları)."""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd

PEN = (5, 10, 20, 60)
AD = {"KMID": "mum gövdesi", "KLEN": "mum boyu", "KMID2": "gövde/boy", "KUP": "üst fitil", "KUP2": "üst fitil/boy", "KLOW": "alt fitil",
      "KLOW2": "alt fitil/boy", "KSFT": "kapanışın mum içi konumu", "KSFT2": "kapanış konumu/boy",
      "ROC": "geçmiş fiyat/bugün", "MA": "ortalama/fiyat", "STD": "oynaklık", "BETA": "eğim", "RSQR": "trend düzgünlüğü",
      "MAX": "zirve/fiyat", "MIN": "dip/fiyat", "RSV": "aralıktaki konum", "IMAX": "zirveden geçen süre", "IMIN": "dipten geçen süre",
      "CNTD": "yükselen gün farkı", "SUMD": "kazanç/kayıp dengesi", "VMA": "ortalama hacim/bugün", "VSTD": "hacim oynaklığı",
      "WVMA": "hacimli hareket dalgalılığı", "VSUMD": "hacim artış dengesi", "CORR": "fiyat-hacim uyumu", "CORD": "getiri-hacim uyumu",
      "H52W": "52 hafta zirvesine yakınlık", "ILLIQ": "likiditesizlik (Amihud)", "SKEW": "getiri çarpıklığı", "MOMAY": "12-1 ay momentum",
      "MAXR": "en büyük günlük getiri (piyango)", "RVOL": "günlük getiri oynaklığı"}
MAKS, ESIK_T, BENZER = 8, 2.5, 0.7      # ~80 aday özellik: çoklu test yüzünden eşik t ≥ 2,5


def ad(oz):
    on = oz.rstrip("0123456789"); g = oz[len(on):]
    return AD.get(on, oz) + (f" ({g} gün)" if g else "")


def _kayan_konum(x, d, f):
    """penceredeki en büyük/küçük değerin kaç gün önce olduğu / d (nedensel)."""
    a = np.asarray(x, dtype=float); out = np.full(len(a), np.nan)
    if len(a) < d: return out
    w = np.lib.stride_tricks.sliding_window_view(np.nan_to_num(a, nan=-np.inf if f is np.argmax else np.inf), d)
    out[d - 1:] = (d - 1 - f(w, axis=1)) / d
    return out


def ozellikler(d):
    """d: Open/High/Low/Close/Volume → özellik tablosu (aynı indeks)."""
    o, h, l, c = (d[k].astype(float) for k in ("Open", "High", "Low", "Close"))
    v = d["Volume"].astype(float).where(lambda x: x > 0) if "Volume" in d else pd.Series(np.nan, index=d.index)
    e = 1e-12; F = {}
    F["KMID"] = (c - o) / o; F["KLEN"] = (h - l) / o; F["KMID2"] = (c - o) / (h - l + e)
    F["KUP"] = (h - np.maximum(o, c)) / o; F["KUP2"] = (h - np.maximum(o, c)) / (h - l + e)
    F["KLOW"] = (np.minimum(o, c) - l) / o; F["KLOW2"] = (np.minimum(o, c) - l) / (h - l + e)
    F["KSFT"] = (2 * c - h - l) / o; F["KSFT2"] = (2 * c - h - l) / (h - l + e)
    dc = c.diff(); up, dn = (dc > 0).astype(float), (dc < 0).astype(float)
    ix = pd.Series(np.arange(len(c), dtype=float), index=c.index)
    lv, dv = np.log(v + 1), np.log(v / v.shift(1) + 1)
    r1 = c / c.shift(1) - 1
    for n in PEN:
        mp = max(2, int(n * 0.8))
        R = lambda s: s.rolling(n, min_periods=mp)
        F[f"ROC{n}"] = c.shift(n) / c; F[f"MA{n}"] = R(c).mean() / c; F[f"STD{n}"] = R(c).std() / c
        mx, mn = R(h).max(), R(l).min()
        F[f"MAX{n}"] = mx / c; F[f"MIN{n}"] = mn / c; F[f"RSV{n}"] = (c - mn) / (mx - mn + e)
        F[f"CNTD{n}"] = R(up).mean() - R(dn).mean()
        F[f"SUMD{n}"] = (R(dc.clip(lower=0)).sum() - R((-dc).clip(lower=0)).sum()) / (R(dc.abs()).sum() + e)
        F[f"VMA{n}"] = R(v).mean() / v; F[f"VSTD{n}"] = R(v).std() / v
        a = (r1.abs() * v); F[f"WVMA{n}"] = R(a).std() / (R(a).mean() + e)
        dvv = v.diff(); F[f"VSUMD{n}"] = (R(dvv.clip(lower=0)).sum() - R((-dvv).clip(lower=0)).sum()) / (R(dvv.abs()).sum() + e)
        if n >= 10:
            cov = R(ix * c).mean() - R(ix).mean() * R(c).mean(); var = R(ix * ix).mean() - R(ix).mean() ** 2
            F[f"BETA{n}"] = (cov / (var + e)) / c
            F[f"RSQR{n}"] = R(ix).corr(c) ** 2
            F[f"CORR{n}"] = R(c).corr(lv); F[f"CORD{n}"] = R(r1).corr(dv)
            F[f"IMAX{n}"] = _kayan_konum(h, n, np.argmax); F[f"IMIN{n}"] = _kayan_konum(l, n, np.argmin)
    # akademik faktörler (formüller Vibe-Trading "Alpha Zoo" academic klasöründeki kaynaklardan; kod bizim):
    # George-Hwang 2004 52 hafta zirvesi, Amihud 2002 likiditesizlik, Carhart 1997 12-1 momentum,
    # Bali-Cakici-Whitelaw 2011 MAX (piyango), getiri çarpıklığı, gerçekleşen oynaklık
    F["H52W"] = c / c.rolling(252, min_periods=200).max()
    F["ILLIQ21"] = np.log((r1.abs() / (c * v)).rolling(21, min_periods=15).mean() + 1e-15)
    F["MOMAY"] = c.shift(21) / c.shift(252)
    F["MAXR21"] = r1.rolling(21, min_periods=15).max()
    F["SKEW60"] = r1.rolling(60, min_periods=45).skew()
    F["RVOL60"] = r1.rolling(60, min_periods=45).std()
    X = pd.DataFrame(F, index=d.index)
    return X.replace([np.inf, -np.inf], np.nan)


def kesit(satirlar):
    """{kod: özellik satırı} → kesitsel sıra yüzdeliği (0..1) tablosu."""
    X = pd.DataFrame(satirlar).T
    return X.rank(pct=True)


def _ic(a, b, en_az=15):
    a, b = pd.Series(a, dtype=float), pd.Series(b, dtype=float); m = a.notna() & b.notna()
    if m.sum() < en_az or a[m].nunique() < 3: return None
    return float(a[m].rank().corr(b[m].rank()))


def egit(K, uf="orta", en_az=15):
    """K: [{"alfa_x": DataFrame (varlık × özellik sıra), "ileri": {uf: [fazla getiri]}}] → model ya da None."""
    if len(K) < 12: return None
    ozl = list(K[0]["alfa_x"].columns); st = {}
    for oz in ozl:
        L = [x for x in (_ic(k["alfa_x"][oz].values, k["ileri"][uf], en_az) for k in K) if x is not None]
        if len(L) < 10: continue
        m, s = float(np.mean(L)), float(np.std(L, ddof=1))
        if s > 0: st[oz] = (m, m / (s / np.sqrt(len(L))))
    aday = sorted((oz for oz in st if abs(st[oz][1]) >= ESIK_T), key=lambda z: -abs(st[z][1]))
    if not aday: return None
    havuz = pd.concat([k["alfa_x"][aday] for k in K], ignore_index=True)
    C = havuz.rank().corr().abs()
    sec = []
    for oz in aday:
        if all((C.loc[oz, s_] if pd.notna(C.loc[oz, s_]) else 0) <= BENZER for s_ in sec): sec.append(oz)
        if len(sec) >= MAKS: break
    return {"ozellik": sec, "isaret": [1 if st[z][0] > 0 else -1 for z in sec], "ic": [round(st[z][0], 4) for z in sec],
            "t": [round(st[z][1], 2) for z in sec]}


def puanla(X, model):
    """X: kesitsel sıra tablosu; → (puan Series −2..+2, katkılar DataFrame)."""
    if not model: return None, None
    oz = [z for z in model["ozellik"] if z in X.columns]
    if not oz: return None, None
    isr = dict(zip(model["ozellik"], model["isaret"]))
    K = pd.DataFrame({z: isr[z] * (X[z] - 0.5) for z in oz})
    s = K.mean(axis=1, skipna=True).where(K.notna().sum(axis=1) >= max(1, len(oz) // 2))
    return (s.rank(pct=True) - 0.5) * 4, K


def capraz(K, uf="orta", ambargo=6, en_az=15):
    """İki katlı çapraz uydurma: her yarı, diğer yarıdan (sınırda ambargo bırakılarak) öğrenilen modelle puanlanır."""
    n = len(K); y = n // 2
    if y < 14: return [None] * n, {}
    mA = egit(K[:max(0, y - ambargo)], uf, en_az); mB = egit(K[y + ambargo:], uf, en_az)
    out = []
    for i, k in enumerate(K):
        m = mB if i < y else mA
        p, _ = puanla(k["alfa_x"], m)
        out.append(None if p is None else [None if pd.isna(x) else float(x) for x in p.values])
    return out, {"ilk_yari_modeli": mA, "ikinci_yari_modeli": mB}


def gerekce(K, kod, n=2):
    if K is None or kod not in K.index: return []
    r = K.loc[kod].dropna().sort_values(key=lambda s: -s.abs())[:n]
    return [f"alfa: {ad(z)} {'lehte' if x > 0 else 'aleyhte'}" for z, x in r.items()]


# ------------------------------------------------------------------ canlı puanlama
def kod_cevir(pz, k):
    return k + ".US" if pz == "abd" else (k + "/USDT" if pz == "kripto" else k)


def canli(cikti, pzl=("bist", "abd", "kripto", "emtia")):
    """Bugünün alfa puanları + süpürme kurulumları (kapanmış mumlarla) → <cikti>/alfa/<pz>.json."""
    import firsat_fabrika as FF
    import supurme as SP
    import uzman_ekibi as U
    os.makedirs(os.path.join(cikti, "alfa"), exist_ok=True)
    for pz in pzl:
        EG = U.al(f"ekip10/egitim_{pz}.json") or {}
        m = (EG.get("alfa") or {}).get("model"); acik = bool(m) and bool((EG.get("alfa") or {}).get("acik"))
        FV = ((U.al(f"fibo/{pz}.json") or {}).get("varliklar")) or {}
        try: veri, onder = FF.veri(pz, "G")
        except Exception as e: print(pz, "veri yok", str(e)[:80]); continue
        bugun = pd.Timestamp(dt.datetime.utcnow().date())
        S, SPV = {}, {}
        for k, d in veri.items():
            if (k == onder and pz != "kripto") or len(d) < 80: continue      # kriptoda önder (BTC) evrenin parçası
            if (bugun - d.index[-1].tz_localize(None).normalize()).days > 6: continue      # işlem görmeyen
            acik_mum = None
            if pz == "kripto" and d.index[-1].tz_localize(None).normalize() >= bugun:      # Binance günlük mumu 00:00 UTC'de kapanır
                acik_mum = d.iloc[-1]; d = d.iloc[:-1]
            try: S[k] = ozellikler(d.tail(300)).iloc[-1]
            except Exception: pass
            kk = kod_cevir(pz, k); fv = FV.get(kk) or FV.get(k)
            try:
                E = SP.olaylar(d.tail(120)); ps = float(SP.puan_seri(E).iloc[-1]); bz = SP.bolge_supurme(d.iloc[-1], fv)
                iz = SP.bolge_supurme(acik_mum, fv) if acik_mum is not None else None
                if ps or bz or iz:
                    son = E[E["yon"] != 0].tail(1)
                    yon_ = (bz or {}).get("yon") or (int(son["yon"].iloc[-1]) if not son.empty and ps else 0)
                    ku = None
                    if yon_:
                        import montecarlo as MC
                        uc = float(d["Low"].tail(SP.SON).min()) if yon_ > 0 else float(d["High"].tail(SP.SON).max())
                        try: ku = MC.kurulum(d, yon_, uc)
                        except Exception as e: print("kurulum", k, str(e)[:60])
                    SPV[kk] = {"p": round(ps, 2), "bolge": bz, "izleniyor": iz, "kurulum": ku,
                               "olay": None if son.empty else {"tarih": str(son.index[-1].date()), "yon": int(son["yon"].iloc[-1]),
                                                               "guc": float(son["guc"].iloc[-1]), "seviye": round(float(son["seviye"].iloc[-1]), 6)}}
            except Exception as e:
                print("süpürme", k, str(e)[:60])
        out = {}
        if acik and len(S) >= 8:
            X = kesit(S); p, KT = puanla(X, m)
            if p is not None:
                out = {kod_cevir(pz, k): {"p": round(float(p[k]), 2), "g": gerekce(KT, k)} for k in X.index if pd.notna(p.get(k))}
        json.dump({"pz": pz, "acik": acik, "zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "model": m if acik else None,
                   "varliklar": out, "supurme": SPV, "supurme_egitim": EG.get("supurme")},
                  open(os.path.join(cikti, "alfa", f"{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"),
                  default=lambda x: x.item() if hasattr(x, "item") else str(x))
        print(pz, "alfa", len(out), "varlık; süpürme", len(SPV), "varlık")


if __name__ == "__main__":
    a = sys.argv[1:] or ["cikti"]
    canli(a[0], tuple(a[1:]) or ("bist", "abd", "kripto", "emtia"))
