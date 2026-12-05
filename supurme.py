# -*- coding: utf-8 -*-
"""SÜPÜRME UZMANI — likidite süpürmesi ve geri alma (sweep & reclaim / "stop avı").

Kurulum (AL yönü): mum, önceki bir dibin ya da bir bölgenin (PDA, Fibo seviyesi, destek) ALTINA iğne atar, ama kapanışı
seviyenin ÜSTÜNDE yapar → aşağıdaki stoplar süpürülmüş, satıcılar tutunamamıştır. SAT yönü aynanın tersidir (tepe üstüne
iğne, altında kapanış). Güç: iğnenin mum boyuna oranı, hacmin 20 günlük ortalamaya oranı, kapanışın mum içi konumu.

İki seviye ailesi:
  1) geçmiş dipler / tepeler (son 20 ve 55 mumun en düşüğü / en yükseği, son mum hariç) → geriye dönük ölçülebilir;
     uzman_egitim.py her piyasada olay sonrası 5/10/20 mumluk fazla getiriyi ve isabeti iki yarıda ayrı ölçer.
  2) FiboAyna bölgeleri (PDA-1, PDA-2, stop seviyesi, Fibo seviyeleri) → yalnız canlı (geçmişleri kurulamaz). FiboAyna
     çizim kuralları DEĞİŞMEZ; burada yalnız yayımlanmış seviyeler okunur.
Yalnız KAPANMIŞ mum kullanılır; açık mumdaki süpürme "izleniyor (kapanış bekleniyor)" diye ayrı gösterilir."""
import numpy as np
import pandas as pd

PEN = (20, 55)
SON = 3          # olay son kaç mum içinde geçerli sayılır


def olaylar(d):
    """→ DataFrame: yon (+1 AL / −1 SAT / 0), guc (0..1), seviye; yalnız geçmişe bakar."""
    o, h, l, c = (d[k].astype(float) for k in ("Open", "High", "Low", "Close"))
    v = d["Volume"].astype(float) if "Volume" in d else pd.Series(np.nan, index=d.index)
    boy = (h - l).replace(0, np.nan)
    hv = (v / v.rolling(20, min_periods=10).mean().shift(1)).clip(0, 4)
    yon = pd.Series(0, index=d.index); guc = pd.Series(0.0, index=d.index); sev = pd.Series(np.nan, index=d.index)
    for n in PEN:
        dip = l.rolling(n, min_periods=n).min().shift(1); tepe = h.rolling(n, min_periods=n).max().shift(1)
        al = (l < dip) & (c > dip); sat = (h > tepe) & (c < tepe)
        g_al = (0.4 * ((np.minimum(o, c) - l) / boy).clip(0, 1) + 0.3 * ((c - l) / boy).clip(0, 1) + 0.3 * (hv.fillna(1) / 4)) * (1.15 if n == 55 else 1)
        g_sat = (0.4 * ((h - np.maximum(o, c)) / boy).clip(0, 1) + 0.3 * ((h - c) / boy).clip(0, 1) + 0.3 * (hv.fillna(1) / 4)) * (1.15 if n == 55 else 1)
        for m, y, g, s in ((al, 1, g_al, dip), (sat, -1, g_sat, tepe)):
            m = m.fillna(False) & (g.fillna(0) > guc)
            yon[m] = y; guc[m] = g[m].clip(0, 1); sev[m] = s[m]
    return pd.DataFrame({"yon": yon, "guc": guc.round(3), "seviye": sev})


def puan_seri(E):
    """olay tablosu → her mum için uzman puanı (son SON mumdaki en güçlü olay, yaşla sönümlenir); olay yoksa 0."""
    p = (E["yon"] * E["guc"] * 2).astype(float)
    out = p.copy()
    for k in range(1, SON):
        aday = (p.shift(k) * (1 - 0.3 * k)).fillna(0)
        out = out.where(out.abs() >= aday.abs(), aday)
    return out.fillna(0).clip(-2, 2)


def bolge_supurme(son, fv):
    """FiboAyna bölgelerine göre süpürme: son = kapanmış son mum (Open/High/Low/Close); fv = fibo varlık kaydı."""
    if not fv: return None
    sev = []
    for ad_, k in (("PDA-1", "p1"), ("PDA-2", "p2")):
        z = fv.get(k)
        if isinstance(z, (list, tuple)) and len(z) == 2 and all(isinstance(x, (int, float)) for x in z):
            sev.append((f"{ad_} alt sınırı", min(z))); sev.append((f"{ad_} üst sınırı", max(z)))
    for ad_, k in (("stop seviyesi", "stop"), ("Boğa Çizgisi", "boga"), ("Fibo 0", "E")):
        if isinstance(fv.get(k), (int, float)): sev.append((ad_, float(fv[k])))
    o, h, l, c = (float(son[k]) for k in ("Open", "High", "Low", "Close"))
    en = None
    for ad_, s in sev:
        if l < s < c and (min(o, c) - l) > 0: y = 1
        elif h > s > c and (h - max(o, c)) > 0: y = -1
        else: continue
        g = ((min(o, c) - l) if y == 1 else (h - max(o, c))) / max(h - l, 1e-12)
        if en is None or g > en[2]: en = (y, ad_, g, s)
    if not en: return None
    return {"yon": en[0], "seviye_ad": en[1], "seviye": round(en[3], 6), "guc": round(min(1.0, 0.5 + en[2]), 2)}


def olay_calismasi(V, ufuk=(5, 10, 20), yil=6):
    """Geriye dönük olay çalışması: süpürme sonrası fazla getiri (evren ortalamasına göre) ve isabet; iki yarı ayrı."""
    C = pd.DataFrame({k: d["Close"] for k, d in V.items()}).sort_index()
    C = C[C.index >= C.index[-1] - pd.Timedelta(days=int(365 * yil))]
    R = {n: (C.shift(-n) / C - 1) for n in ufuk}
    EX = {n: R[n].sub(R[n].mean(axis=1), axis=0) for n in ufuk}
    satir = []
    for k, d in V.items():
        E = olaylar(d).reindex(C.index); E["yon"] = E["yon"].fillna(0)
        for t in E.index[E["yon"] != 0]:
            satir.append({"t": t, "yon": int(E.at[t, "yon"]), "guc": float(E.at[t, "guc"]), **{f"x{n}": EX[n].at[t, k] for n in ufuk}})
    if not satir: return None
    D = pd.DataFrame(satir).sort_values("t"); orta = D["t"].iloc[len(D) // 2]
    out = {}
    for y, ad_ in ((1, "al"), (-1, "sat")):
        for n in ufuk:
            x = (D.loc[D["yon"] == y, f"x{n}"] * y).dropna()
            if len(x) < 30: continue
            a = (D.loc[(D["yon"] == y) & (D["t"] < orta), f"x{n}"] * y).dropna(); b = (D.loc[(D["yon"] == y) & (D["t"] >= orta), f"x{n}"] * y).dropna()
            gc = (D.loc[(D["yon"] == y) & (D["guc"] >= 0.6), f"x{n}"] * y).dropna()
            out[f"{ad_}_{n}"] = {"n": len(x), "fazla": round(float(x.mean()), 4), "t": round(float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))), 2) if x.std() > 0 else None,
                                 "isabet": round(float((x > 0).mean()), 3), "ilk": round(float(a.mean()), 4) if len(a) else None,
                                 "ikinci": round(float(b.mean()), 4) if len(b) else None,
                                 "guclu": {"n": len(gc), "fazla": round(float(gc.mean()), 4) if len(gc) else None}}
    def gecer(ad_):   # iki yarıda da artı ve 10 mumda t ≥ 2
        s = out.get(f"{ad_}_10") or {}
        return bool(s) and (s.get("t") or 0) >= 2 and (s.get("ilk") or 0) > 0 and (s.get("ikinci") or 0) > 0
    return {"istatistik": out, "al_gecerli": gecer("al"), "sat_gecerli": gecer("sat")}


def bolge_durum(son, fv):
    """Kullanıcının bölge radarı: kapanmış son mum FiboAyna PDA-1 / PDA-2 / Golden Zone (ya da alım bandı) bölgesine
    İNDİ mi (temas), bölgeye İĞNE atıp üstünde mi kapandı (igne), ALT sınırı süpürüp geri mi aldı (alt)?
    → [{bolge, tetik ('A_pda1_igne' gibi; fabrika testindeki adla aynı), olay, ust, alt}] (en güçlüsü başta)."""
    if not fv or son is None: return []
    tip = fv.get("tip"); o, h, l, c = (float(son[k]) for k in ("Open", "High", "Low", "Close"))
    Z = []
    if tip == "dusus":
        if _bolge_ok(fv.get("p1")): Z.append(("pda1", "PDA-1", fv["p1"]))
        if _bolge_ok(fv.get("p2")): Z.append(("pda2", "PDA-2", fv["p2"]))
    elif tip == "gz" and _bolge_ok(fv.get("p1")): Z.append(("gz", "Golden Zone", fv["p1"]))
    elif tip == "bant" and _bolge_ok(fv.get("p1")): Z.append(("bant", "alım bandı", fv["p1"]))
    out = []
    for kod, ad_, z in Z:
        u, a = max(z), min(z)
        if l < a and c > a: ol = "alt"
        elif l <= u and c > u: ol = "igne"
        elif l <= u and h >= a: ol = "temas"
        else: continue
        out.append({"bolge": ad_, "tetik": f"A_{kod}_{ol}", "olay": {"alt": "alt sınırı süpürüp geri aldı", "igne": "bölgeye iğne atıp üstünde kapandı",
                    "temas": "bölgeye indi"}[ol], "ust": float(f"{u:.6g}"), "alt": float(f"{a:.6g}")})
    bg, pc = fv.get("boga"), son.get("PrevClose")
    if isinstance(bg, (int, float)) and bg > 0:      # Boğa Çizgisi: geçti / geçemedi
        if pc is not None and pc <= bg < c:
            out.append({"bolge": "Boğa Çizgisi", "tetik": "A_boga_kirilim", "olay": "Boğa Çizgisi'ni yukarı kırdı", "ust": float(f"{bg:.6g}"), "alt": float(f"{bg:.6g}")})
        elif pc is not None and pc >= bg > c:
            out.append({"bolge": "Boğa Çizgisi", "tetik": "S_boga_kirilim", "olay": "Boğa Çizgisi'ni aşağı kırdı", "ust": float(f"{bg:.6g}"), "alt": float(f"{bg:.6g}"), "sat": True})
        elif h >= bg > c and (pc is None or pc < bg):
            out.append({"bolge": "Boğa Çizgisi", "tetik": "S_boga_red", "olay": "Boğa Çizgisi'ni denedi, geçemedi", "ust": float(f"{bg:.6g}"), "alt": float(f"{bg:.6g}"), "sat": True})
    sira = {"alt": 0, "igne": 1, "kirilim": 2, "temas": 3, "red": 4}
    return sorted(out, key=lambda x: sira.get(x["tetik"].split("_")[-1], 5))


def _bolge_ok(z):
    return isinstance(z, (list, tuple)) and len(z) == 2 and all(isinstance(x, (int, float)) for x in z)

