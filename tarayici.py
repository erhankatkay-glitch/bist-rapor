# -*- coding: utf-8 -*-
"""Aşama 8: kendi taramanı kur.

Kapanış bültenleri her varlık için tek satırlık bir "tarama satırı" üretir (bulten/<piyasa>/tarama.csv).
Uygulama bu tabloyu okuyup kullanıcının birleştirdiği filtreleri anında uygular; tarama için veri yeniden indirilmez.

Sinyal tanımı: fırsat motorunun kurulumları (kırılım, geri çekilme, sıkışma, uyumsuzluk, likidite avı, SuperTrend,
Aşama 7'de onaylanan emir bloğu / kırıcı blok / harmonik). Son 60 mumdaki en yeni tetik "son sinyal"dir;
tarih, fiyat, yaş (mum) ve o günden bu yana değişim yazılır. Geleceğe bakmaz: tetikler yalnızca kapanmış mumlarla hesaplanır."""
import base64
import json
import zlib

import numpy as np
import pandas as pd

PIYASA_AD = {"bist": "BIST", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia"}
FIB_ORAN = (0.236, 0.382, 0.5, 0.618, 0.786)


# ----------------------------------------------------------------------------- satır üretimi
def son_sinyal(h, G, piyasa, tf="G", pencere=60):
    """Son `pencere` mumdaki en yeni kurulum tetiği → {yon, kurulum, tarih, fiyat, yas, degisim} ya da None."""
    import firsat as F
    A = F.diziler(h, G); n = len(A["Close"]); en = None
    for yon in (1, -1):
        M = F.ayna(A, yon)
        tet = F.tetikler(M, ek=F.ek_kurulumlar(piyasa, tf, yon) or None)
        for q in F.qd_kurulumlar(piyasa, tf, yon):
            tet[f"QD:{q['ad']}"] = F.qd_tetik(h, M, q, yon)
        for k, (m, _) in tet.items():
            idx = np.flatnonzero(m[max(0, n - pencere):]) + max(0, n - pencere)
            if len(idx) and (en is None or idx[-1] > en[0]):
                en = (int(idx[-1]), yon, k)
    if en is None: return None
    t, yon, k = en
    fiyat = float(h["Close"].iloc[t]); son = float(h["Close"].iloc[-1])
    ad = F.KURULUM.get(k, (k, k))[0 if yon == 1 else 1]
    return {"yon": yon, "kurulum": ad, "tarih": h.index[t], "fiyat": fiyat, "yas": n - 1 - t, "degisim": son / fiyat - 1}


def _ema_sirasi(G):
    e20, e50, s200 = (float(G[c].iloc[-1]) if np.isfinite(G[c].iloc[-1]) else None for c in ("EMA20", "EMA50", "SMA200"))
    if None in (e20, e50): return "–"
    if s200 is not None and e20 > e50 > s200: return "Boğa dizilimi"
    if s200 is not None and e20 < e50 < s200: return "Ayı dizilimi"
    return "Karışık"


def _fib(a):
    fb = a.get("fib")
    if not fb: return None, None
    c = a["fiyat"]; en = min(FIB_ORAN, key=lambda r: abs(fb["seviye"][r] - c))
    return f"%{en * 100:.1f}".replace(".", ","), abs(fb["seviye"][en] / c - 1)


def satir(s, piyasa, ek=None):
    """Tek varlığın tarama satırı (teknik_bulten analiz çıktısından)."""
    g = s["tf"].get("G"); hf = s["tf"].get("H")
    if not g: return None
    G, h, c = g["G"], g["h"], g["fiyat"]
    son = lambda k: float(G[k].iloc[-1]) if k in G and np.isfinite(G[k].iloc[-1]) else None
    vol = h["Volume"].iloc[-20:]
    hacim = float((h["Close"].iloc[-20:] * vol).median()) if vol.sum() > 0 else None
    d = g["sr"]["destek"][0][0] if g["sr"]["destek"] else None
    r = g["sr"]["direnc"][0][0] if g["sr"]["direnc"] else None
    pa = g["pa"]; harm = g.get("harm") or []
    fib_ad, fib_uz = _fib(g)
    ob_ici = next((b for b in pa.get("bloklar", []) if b["alt"] <= c <= b["ust"]), None)
    fvg_ici = next((f for f in pa.get("fvg", []) if f[1] <= c <= f[2]), None)
    sin = {}
    try:
        x = son_sinyal(h, G, piyasa)
        if x: sin = {"Sinyal yönü": "AL" if x["yon"] == 1 else "SAT", "Sinyal": x["kurulum"], "Sinyal tarihi": x["tarih"].strftime("%Y-%m-%d"),
                     "Sinyal fiyatı": x["fiyat"], "Sinyal yaşı": x["yas"], "Sinyalden beri": x["degisim"]}
    except Exception:
        pass
    olay = [o[0] for o in pa.get("olaylar", [])]
    out = {
        "Kod": s["kod"], "Ad": s.get("ad"), "Piyasa": PIYASA_AD.get(piyasa, piyasa), "Fiyat": c, "Değişim": g.get("degisim"),
        "1A": float(h["Close"].iloc[-1] / h["Close"].iloc[-22] - 1) if len(h) > 22 else None,
        "Hacim": hacim, "RVOL": son("RVOL"), "RSI": son("RSI"),
        "ATR %": (son("ATR") / c) if son("ATR") and c else None, "ADX": son("ADX"),
        "EMA sırası": _ema_sirasi(G), "Trend": g["pa"]["yapi"],
        "Günlük": g["etiket"], "Haftalık": hf["etiket"] if hf else "–",
        "Günlük puan": round(g["puan"], 1), "Haftalık puan": round(hf["puan"], 1) if hf else None,
        "Çoklu zaman uyumu": (hf is not None) and ((g["puan"] >= 50) == (hf["puan"] >= 50)) and abs(g["puan"] - 50) >= 8 and abs(hf["puan"] - 50) >= 8,
        "Fib seviyesi": fib_ad, "Fib uzaklık": fib_uz,
        "Destek": d, "Desteğe uzaklık": (c / d - 1) if d else None, "Direnç": r, "Dirence uzaklık": (r / c - 1) if r else None,
        "FVG içinde": bool(fvg_ici), "BOS": any("BOS" in o for o in olay), "CHoCH": any("CHoCH" in o for o in olay),
        "Likidite süpürme": any("Likidite avı" in o for o in olay),
        "Emir bloğu içinde": ("Boğa" if ob_ici["yon"] == 1 else "Ayı") if ob_ici else "",
        "Harmonik": ", ".join(f"{f['ad']} ({'boğa' if f['yon'] == 1 else 'ayı'}, {f['durum']})" for f in harm[:2]),
        "Bölge": (pa.get("bolge") or {}).get("bolge", ""),
        "Teknik puan": round(s["puan"], 1) if s.get("puan") is not None else None, "Genel": s.get("etiket"),
        "Veri zamanı": h.index[-1].strftime("%Y-%m-%d"),
    }
    out.update(_pro_alanlar(G, h, c))
    out.update(sin)
    if ek: out.update({k: v for k, v in ek.items() if k in ("RS", "Sektör") and v is not None})
    return out


def _kesisim(a, b, n=3):
    """Son n mumda a, b'yi yukarı (+1) / aşağı (−1) kesti mi; yoksa 0."""
    try:
        a, b = a.iloc[-(n + 1):].values, b.iloc[-(n + 1):].values
        for i in range(len(a) - 1, 0, -1):
            if np.isfinite([a[i], b[i], a[i - 1], b[i - 1]]).all():
                if a[i - 1] <= b[i - 1] and a[i] > b[i]: return 1
                if a[i - 1] >= b[i - 1] and a[i] < b[i]: return -1
    except Exception:
        pass
    return 0


def _pro_alanlar(G, h, c):
    """Profesyonel tarama alanları (yalnız kapanmış mumlardan; geleceğe bakmaz)."""
    son = lambda k: float(G[k].iloc[-1]) if k in G and np.isfinite(G[k].iloc[-1]) else None
    hi52 = float(h["High"].iloc[-252:].max()) if len(h) else None; lo52 = float(h["Low"].iloc[-252:].min()) if len(h) else None
    sma200, sma50, ema20 = son("SMA200"), son("SMA50"), son("EMA20")
    bb_gen = G["BB_GEN"].dropna() if "BB_GEN" in G else pd.Series(dtype=float)
    sa, sb = son("SPAN_A"), son("SPAN_B")
    yon = lambda x: "Yukarı" if x == 1 else "Aşağı" if x == -1 else ""
    out = {
        "52H zirveye uzaklık": (hi52 / c - 1) if hi52 and c else None,
        "52H dibe uzaklık": (c / lo52 - 1) if lo52 and c else None,
        "SMA200 üstünde": bool(sma200 and c > sma200), "SMA50 üstünde": bool(sma50 and c > sma50),
        "EMA20'ye uzaklık": (c / ema20 - 1) if ema20 else None,
        "Altın/ölüm kesişimi": yon(_kesisim(G["SMA50"], G["SMA200"], 5)) if "SMA50" in G and "SMA200" in G else "",
        "MACD kesişimi": yon(_kesisim(G["MACD"], G["MACD_SIG"], 3)) if "MACD" in G and "MACD_SIG" in G else "",
        "Stok. RSI kesişimi": yon(_kesisim(G["SRSI_K"], G["SRSI_D"], 2)) if "SRSI_K" in G else "",
        "WaveTrend kesişimi": yon(_kesisim(G["WT1"], G["WT2"], 2)) if "WT1" in G else "",
        "SuperTrend": ("AL" if son("ST_YON") > 0 else "SAT") if son("ST_YON") is not None else "",
        "Bulut (Ichimoku)": ("Üstünde" if c > max(sa, sb) else "Altında" if c < min(sa, sb) else "İçinde") if sa and sb else "",
        "Bollinger sıkışması": bool(len(bb_gen) > 130 and bb_gen.iloc[-1] <= bb_gen.iloc[-126:].quantile(0.1)),
        "MFI": son("MFI"), "CMF": son("CMF"), "Williams %R": son("WILLR"), "CCI": son("CCI"),
        "Ardışık yükselen gün": int((h["Close"].diff().iloc[::-1].gt(0).cumprod()).sum()) if len(h) > 2 else 0,
        "3A değişim": float(c / h["Close"].iloc[-64] - 1) if len(h) > 64 else None,
        "1Y değişim": float(c / h["Close"].iloc[-253] - 1) if len(h) > 253 else None,
        "6A değişim": float(c / h["Close"].iloc[-127] - 1) if len(h) > 127 else None,
        "9A değişim": float(c / h["Close"].iloc[-190] - 1) if len(h) > 190 else None,
    }
    out.update(weinstein(h))
    out.update(hacim_radari(h))
    out.update(cvd(h))
    out.update(mum_formasyonu(h))
    try:
        import lppls as _LP, os as _os
        if not _os.environ.get("LPPLS_KAPALI"): out.update(_LP.alan(h))   # yalnız son 6 ayda ±%40'tan sert hareket edenlerde hesaplanır
    except Exception:
        pass
    # 12 madde için ham koşullar (RS tabloda eklenince puan hesaplanır)
    cl = h["Close"]; s150 = cl.rolling(150).mean()
    out["_m"] = {"s50": bool(sma50 and c > sma50), "s150": bool(len(cl) > 150 and c > s150.iloc[-1]), "s200": bool(sma200 and c > sma200),
                 "150>200": bool(len(cl) > 200 and sma200 and s150.iloc[-1] > sma200),
                 "200yukari": bool(len(cl) > 222 and G["SMA200"].iloc[-1] > G["SMA200"].iloc[-22]),
                 "50>150>200": bool(len(cl) > 200 and sma50 and sma200 and sma50 > s150.iloc[-1] > sma200),
                 "dip30": bool(lo52 and c >= lo52 * 1.3), "zirve25": bool(hi52 and c >= hi52 * 0.75),
                 "evre2": out.get("Weinstein evresi") == "2 · Yükseliş",
                 "birikim": bool(len(h) > 50 and h["Volume"].iloc[-20:].mean() >= h["Volume"].iloc[-50:].mean()) and (son("CMF") or 0) > 0,
                 "trend": (son("ADX") or 0) >= 20, "oynaklik": bool(son("ATR") and c and son("ATR") / c <= 0.06)}
    return out


def weinstein(h):
    """Stan Weinstein evre analizi (haftalık 30 haftalık ortalama): 1 Taban · 2 Yükseliş · 3 Tepe · 4 Düşüş, ve evre 2'ye hacimli yeni geçiş."""
    try:
        agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
        w = h[list(agg)].resample("W-FRI").agg(agg).dropna(subset=["Close"])
        if len(w) < 40: return {}
        ma = w["Close"].rolling(30).mean(); c = w["Close"]
        egim = ma.iloc[-1] / ma.iloc[-5] - 1; egim_once = ma.iloc[-14] / ma.iloc[-27] - 1 if len(ma.dropna()) > 27 else 0
        duz = abs(egim) < 0.01
        if c.iloc[-1] > ma.iloc[-1] and egim > 0.005: ev = "2 · Yükseliş"
        elif c.iloc[-1] < ma.iloc[-1] and egim < -0.005: ev = "4 · Düşüş"
        elif duz and egim_once > 0: ev = "3 · Tepe"
        elif duz or egim_once < 0: ev = "1 · Taban"
        else: ev = "3 · Tepe"
        ust = (c > ma).iloc[-5:]
        yeni = bool(ev == "2 · Yükseliş" and not ust.iloc[0] and ust.iloc[-1]
                    and w["Volume"].iloc[-4:].max() >= 1.5 * w["Volume"].iloc[-30:-4].mean() if w["Volume"].iloc[-30:-4].mean() > 0 else False)
        return {"Weinstein evresi": ev, "Evre 2'ye yeni geçiş": yeni, "30H ortalamaya uzaklık": float(c.iloc[-1] / ma.iloc[-1] - 1)}
    except Exception:
        return {}


def cvd(h, n=20):
    """Tahmini alış / satış hacmi ve CVD (kümülatif hacim farkı). Her mumun alış payı, kapanışın mum aralığındaki yeri
    (close location value): P = (kapanış − düşük) / (yüksek − düşük); alış = hacim·P, satış = hacim·(1 − P).
    (Fikir: "Volume, Smart Machine Learning Series" göstergesindeki alış/satış hacmi ayrıştırması; kendi basit uygulamamız.)
    Uyumsuzluk: son n mumda fiyat düşerken CVD artıyorsa birikim (pozitif), fiyat yükselirken CVD düşüyorsa dağıtım (negatif)."""
    try:
        H, L, C, V = h["High"], h["Low"], h["Close"], h["Volume"].astype(float)
        if len(h) < n + 5 or V.iloc[-n:].sum() <= 0: return {}
        rng = (H - L).replace(0, np.nan); P = ((C - L) / rng).fillna(0.5).clip(0, 1)
        gercek = "TakerBuy" in h and h["TakerBuy"].iloc[-n:].notna().all() and h["TakerBuy"].iloc[-n:].sum() > 0
        if gercek:   # kripto (Binance): borsanın verdiği gerçek alıcı hacmi; tahmine gerek yok
            P = (h["TakerBuy"].astype(float) / V.replace(0, np.nan)).fillna(0.5).clip(0, 1)
        d = V * (2 * P - 1); c = d.cumsum()
        egim = float((c.iloc[-1] - c.iloc[-n - 1]) / V.iloc[-n:].sum())     # son n mumdaki net alış payı (−1…+1)
        fd = float(C.iloc[-1] / C.iloc[-n - 1] - 1)
        uy = "Birikim (fiyat ↓, CVD ↑)" if fd < -0.02 and egim > 0.05 else "Dağıtım (fiyat ↑, CVD ↓)" if fd > 0.02 and egim < -0.05 else ""
        return {"Alış hacmi payı": round(float(P.iloc[-n:].mul(V.iloc[-n:]).sum() / V.iloc[-n:].sum()), 3), "CVD eğimi": round(egim, 3), "Fiyat–CVD uyumsuzluğu": uy,
                "Hacim kaynağı": "Gerçek (borsa)" if gercek else "Tahmini"}
    except Exception:
        return {}


MUM_YON = {"Yutan boğa": "Yükseliş", "Yutan ayı": "Düşüş", "Çekiç": "Yükseliş", "Asılı adam": "Düşüş", "Ters çekiç": "Yükseliş",
           "Kayan yıldız": "Düşüş", "Delen mum": "Yükseliş", "Kara bulut": "Düşüş", "Sabah yıldızı": "Yükseliş", "Akşam yıldızı": "Düşüş",
           "Üç beyaz asker": "Yükseliş", "Üç kara karga": "Düşüş", "Boğa haramisi": "Yükseliş", "Ayı haramisi": "Düşüş", "Doji": "Kararsız"}


def mum_formasyonu(h):
    """Son kapanmış mumdaki klasik mum formasyonu (TA-Lib'deki tanımların sade, kendi uygulamamız).
    Önce 3 mumluk, sonra 2 mumluk, en son tek mumluk formasyonlara bakılır; dönüş formasyonları önceki 5 mumun yönüyle birlikte okunur.
    Dönüş: {"Mum formasyonu": ad, "Mum yönü": Yükseliş / Düşüş / Kararsız} ya da {}."""
    try:
        if len(h) < 15: return {}
        O, H, L, C = (h[k].astype(float).values for k in ("Open", "High", "Low", "Close"))
        govde = np.abs(C - O); aralik = np.maximum(H - L, 1e-12)
        ust = H - np.maximum(O, C); alt = np.minimum(O, C) - L
        ort = float(np.mean(govde[-11:-1])) or 1e-12
        boga = lambda i: C[i] > O[i]; ayi = lambda i: C[i] < O[i]
        uzun = lambda i: govde[i] >= ort * 1.0; kucuk = lambda i: govde[i] <= ort * 0.35
        dus = C[-2] < C[-7] * 0.985     # önceki 5 mumda düşüş
        yuk = C[-2] > C[-7] * 1.015     # önceki 5 mumda yükseliş
        ad = ""
        # 3 mumluk
        if ayi(-3) and uzun(-3) and kucuk(-2) and max(O[-2], C[-2]) <= C[-3] + govde[-3] * 0.1 and boga(-1) and C[-1] > (O[-3] + C[-3]) / 2 and dus:
            ad = "Sabah yıldızı"
        elif boga(-3) and uzun(-3) and kucuk(-2) and min(O[-2], C[-2]) >= C[-3] - govde[-3] * 0.1 and ayi(-1) and C[-1] < (O[-3] + C[-3]) / 2 and yuk:
            ad = "Akşam yıldızı"
        elif all(boga(i) for i in (-3, -2, -1)) and C[-3] < C[-2] < C[-1] and all(O[i] > O[i - 1] and O[i] <= C[i - 1] for i in (-2, -1)) \
                and all(govde[i] >= ort * 0.6 and ust[i] <= govde[i] * 0.4 for i in (-3, -2, -1)):
            ad = "Üç beyaz asker"
        elif all(ayi(i) for i in (-3, -2, -1)) and C[-3] > C[-2] > C[-1] and all(O[i] < O[i - 1] and O[i] >= C[i - 1] for i in (-2, -1)) \
                and all(govde[i] >= ort * 0.6 and alt[i] <= govde[i] * 0.4 for i in (-3, -2, -1)):
            ad = "Üç kara karga"
        # 2 mumluk
        elif ayi(-2) and boga(-1) and O[-1] <= C[-2] and C[-1] >= O[-2] and govde[-1] > govde[-2] and dus:
            ad = "Yutan boğa"
        elif boga(-2) and ayi(-1) and O[-1] >= C[-2] and C[-1] <= O[-2] and govde[-1] > govde[-2] and yuk:
            ad = "Yutan ayı"
        elif ayi(-2) and uzun(-2) and boga(-1) and O[-1] < C[-2] and (O[-2] + C[-2]) / 2 < C[-1] < O[-2] and dus:
            ad = "Delen mum"
        elif boga(-2) and uzun(-2) and ayi(-1) and O[-1] > C[-2] and O[-2] < C[-1] < (O[-2] + C[-2]) / 2 and yuk:
            ad = "Kara bulut"
        elif ayi(-2) and uzun(-2) and boga(-1) and govde[-1] <= govde[-2] * 0.5 and O[-1] > C[-2] and C[-1] < O[-2] and dus:
            ad = "Boğa haramisi"
        elif boga(-2) and uzun(-2) and ayi(-1) and govde[-1] <= govde[-2] * 0.5 and O[-1] < C[-2] and C[-1] > O[-2] and yuk:
            ad = "Ayı haramisi"
        # tek mum
        elif govde[-1] > 0 and alt[-1] >= 2 * govde[-1] and ust[-1] <= max(govde[-1], aralik[-1] * 0.1) and (dus or yuk):
            ad = "Çekiç" if dus else "Asılı adam"
        elif govde[-1] > 0 and ust[-1] >= 2 * govde[-1] and alt[-1] <= max(govde[-1], aralik[-1] * 0.1) and (dus or yuk):
            ad = "Ters çekiç" if dus else "Kayan yıldız"
        elif govde[-1] <= aralik[-1] * 0.1:
            ad = "Doji"
        return {"Mum formasyonu": ad, "Mum yönü": MUM_YON.get(ad, "")} if ad else {"Mum formasyonu": "", "Mum yönü": ""}
    except Exception:
        return {}


def hacim_radari(h):
    """Olağan dışı hacim: bugünkü hacmin son 50 günün ortalamasından kaç standart sapma uzak olduğu ve yönü."""
    try:
        v = h["Volume"].astype(float)
        if len(v) < 55 or v.iloc[-51:-1].std() == 0: return {}
        z = float((v.iloc[-1] - v.iloc[-51:-1].mean()) / v.iloc[-51:-1].std())
        d = float(h["Close"].iloc[-1] / h["Close"].iloc[-2] - 1)
        return {"Hacim z-skoru": round(z, 2), "Olağan dışı hacim": ("Alıcılı" if d > 0 else "Satıcılı") if z >= 3 else ""}
    except Exception:
        return {}


def tablo(analizler, piyasa, ekler_satir=None):
    ek = {r["Kod"]: r for r in (ekler_satir or [])}
    out = []
    for s in analizler:
        try:
            x = satir(s, piyasa, ek.get(s["kod"]))
            if x: out.append(x)
        except Exception:
            continue
    df = pd.DataFrame(out)
    if not len(df): return df
    # Momentum puanı ("en iyi kazananlar"): 3A %40 + 6A %20 + 9A %20 + 1Y %20 bileşik getirinin piyasa içi yüzdelik sırası (0-100)
    try:
        b = sum(w * pd.to_numeric(df.get(k), errors="coerce").fillna(0) for k, w in (("3A değişim", 0.4), ("6A değişim", 0.2), ("9A değişim", 0.2), ("1Y değişim", 0.2)))
        df["Momentum puanı"] = (b.rank(pct=True) * 100).round(0)
    except Exception:
        pass
    # 12 madde eleme filtresi: kaç maddeyi geçtiği (0-12); RS ≥ 70 tabloda eklenen göreli güçle
    try:
        rs = pd.to_numeric(df.get("RS"), errors="coerce") if "RS" in df else pd.Series([None] * len(df))
        def say(i, m):
            if not isinstance(m, dict): return None
            return int(sum(bool(v) for v in m.values()) + (1 if rs.iloc[i] is not None and not pd.isna(rs.iloc[i]) and rs.iloc[i] >= 70 else 0))
        df["12 madde"] = [say(i, m) for i, m in enumerate(df["_m"])]
    except Exception:
        pass
    return df.drop(columns=["_m"], errors="ignore")


# ----------------------------------------------------------------------------- filtreler
# alan: (etiket, tür, birim çarpanı). Tür: "sayi" (min/max), "secim" (değerlerden biri), "evet" (doğru olanlar)
ALANLAR = {
    "Fiyat": ("Fiyat", "sayi", 1), "Değişim": ("Günlük değişim %", "sayi", 100), "1A": ("1 aylık değişim %", "sayi", 100),
    "Hacim": ("Günlük işlem hacmi (medyan)", "sayi", 1), "RVOL": ("Göreli hacim (RVOL, x)", "sayi", 1),
    "RSI": ("RSI", "sayi", 1), "ATR %": ("ATR % (oynaklık)", "sayi", 100), "ADX": ("ADX (trend gücü)", "sayi", 1),
    "EMA sırası": ("EMA sıralaması", "secim", None), "Trend": ("Piyasa yapısı", "secim", None),
    "Günlük": ("Günlük görünüm", "secim", None), "Haftalık": ("Haftalık görünüm", "secim", None),
    "Teknik puan": ("Teknik puan (0–100)", "sayi", 1), "RS": ("Göreli güç (RS, 0–100)", "sayi", 1),
    "Çoklu zaman uyumu": ("Günlük ve haftalık aynı yönde", "evet", None),
    "Fib uzaklık": ("Fibonacci seviyesine uzaklık %", "sayi", 100),
    "Desteğe uzaklık": ("Desteğe uzaklık %", "sayi", 100), "Dirence uzaklık": ("Dirence uzaklık %", "sayi", 100),
    "FVG içinde": ("Fiyat FVG içinde", "evet", None), "BOS": ("Yapı kırılımı (BOS)", "evet", None),
    "CHoCH": ("Karakter değişimi (CHoCH)", "evet", None), "Likidite süpürme": ("Likidite süpürme", "evet", None),
    "Emir bloğu içinde": ("Fiyat emir bloğunda", "secim", None), "Harmonik": ("Harmonik formasyon var", "var", None),
    "Bölge": ("Premium / iskonto", "secim", None),
    "Sinyal yönü": ("Son sinyal yönü", "secim", None), "Sinyal yaşı": ("Sinyal yaşı (mum)", "sayi", 1),
    "Sinyalden beri": ("Sinyalden beri değişim %", "sayi", 100),
    # profesyonel alanlar
    "52H zirveye uzaklık": ("52 hafta zirvesine uzaklık %", "sayi", 100), "52H dibe uzaklık": ("52 hafta dibinden yükseliş %", "sayi", 100),
    "SMA200 üstünde": ("Fiyat 200 günlük ortalama üstünde", "evet", None), "SMA50 üstünde": ("Fiyat 50 günlük ortalama üstünde", "evet", None),
    "EMA20'ye uzaklık": ("20 günlük ortalamaya uzaklık %", "sayi", 100),
    "Altın/ölüm kesişimi": ("50/200 kesişimi (son 5 gün)", "secim", None), "MACD kesişimi": ("MACD kesişimi (son 3 gün)", "secim", None),
    "Stok. RSI kesişimi": ("Stokastik RSI kesişimi (son 2 gün)", "secim", None), "WaveTrend kesişimi": ("WaveTrend kesişimi (son 2 gün)", "secim", None),
    "SuperTrend": ("SuperTrend yönü", "secim", None), "Bulut (Ichimoku)": ("Ichimoku bulutuna göre", "secim", None),
    "Bollinger sıkışması": ("Bollinger sıkışması (6 ayın en dar %10'u)", "evet", None),
    "MFI": ("Para akışı (MFI)", "sayi", 1), "CMF": ("Chaikin para akışı (CMF)", "sayi", 1), "Williams %R": ("Williams %R", "sayi", 1),
    "CCI": ("CCI", "sayi", 1), "Ardışık yükselen gün": ("Ardışık yükselen gün", "sayi", 1),
    "3A değişim": ("3 aylık değişim %", "sayi", 100), "1Y değişim": ("1 yıllık değişim %", "sayi", 100),
    "Weinstein evresi": ("Weinstein evresi", "secim", None), "Evre 2'ye yeni geçiş": ("Weinstein: evre 2'ye hacimli yeni geçiş", "evet", None),
    "30H ortalamaya uzaklık": ("30 haftalık ortalamaya uzaklık %", "sayi", 100),
    "Momentum puanı": ("Momentum puanı (en iyi kazananlar, 0-100)", "sayi", 1), "12 madde": ("12 madde eleme puanı (0-12)", "sayi", 1),
    "Hacim z-skoru": ("Hacim z-skoru (olağan dışılık)", "sayi", 1), "Olağan dışı hacim": ("Olağan dışı hacim", "secim", None),
    "Alış hacmi payı": ("Tahmini alış hacmi payı (20 mum) %", "sayi", 100), "CVD eğimi": ("CVD eğimi (net alış payı, 20 mum)", "sayi", 1),
    "Fiyat–CVD uyumsuzluğu": ("Fiyat–CVD uyumsuzluğu", "secim", None), "Hacim kaynağı": ("Alış/satış hacmi kaynağı", "secim", None),
    "Balon riski (LPPLS)": ("LPPLS balon güveni (−1 ters balon … +1 balon)", "sayi", 1), "LPPLS": ("LPPLS balon işareti", "secim", None),
    "Mum formasyonu": ("Son mumdaki formasyon", "secim", None), "Mum yönü": ("Mum formasyonunun yönü", "secim", None),
}


def uygula(df, kosullar):
    """kosullar: [{"alan", "min"?, "max"?, "deger"?}] → filtrelenmiş tablo (tüm koşullar VE ile)."""
    m = pd.Series(True, index=df.index)
    for k in kosullar:
        a = k.get("alan")
        if a not in df.columns or a not in ALANLAR: continue
        tur, carp = ALANLAR[a][1], ALANLAR[a][2] or 1
        x = df[a]
        if tur == "sayi":
            x = pd.to_numeric(x, errors="coerce") * carp
            if k.get("min") is not None: m &= x >= float(k["min"])
            if k.get("max") is not None: m &= x <= float(k["max"])
        elif tur == "secim":
            dg = k.get("deger")
            if dg: m &= x.astype(str).isin(dg if isinstance(dg, list) else [dg])
        elif tur == "evet":
            m &= x.astype(str).str.lower().isin(("true", "1", "evet"))
        elif tur == "var":
            m &= x.fillna("").astype(str).str.len() > 0
    return df[m]


HAZIR = {
    "Güçlü trend + taze AL sinyali": [{"alan": "EMA sırası", "deger": ["Boğa dizilimi"]}, {"alan": "ADX", "min": 20},
                                      {"alan": "Sinyal yönü", "deger": ["AL"]}, {"alan": "Sinyal yaşı", "max": 3}],
    "Aşırı satımdan dönüş adayları": [{"alan": "RSI", "max": 35}, {"alan": "Desteğe uzaklık", "max": 4}],
    "Hacimli kırılım": [{"alan": "RVOL", "min": 1.8}, {"alan": "BOS", "deger": True}, {"alan": "Değişim", "min": 1}],
    "Harmonik dönüş bölgesi": [{"alan": "Harmonik"}],
    "Emir bloğunda alıcı bölgesi": [{"alan": "Emir bloğu içinde", "deger": ["Boğa"]}, {"alan": "Bölge", "deger": ["iskonto (ucuz yarı)"]}],
    "Likidite süpürüp dönenler": [{"alan": "Likidite süpürme", "deger": True}],
    "Çoklu zaman dilimi AL uyumu": [{"alan": "Çoklu zaman uyumu", "deger": True}, {"alan": "Günlük", "deger": ["AL", "GÜÇLÜ AL"]}],
    "Endeksten güçlü (RS ≥ 80)": [{"alan": "RS", "min": 80}, {"alan": "Teknik puan", "min": 55}],
    "Sıkışma (düşük oynaklık)": [{"alan": "ATR %", "max": 2.0}, {"alan": "ADX", "max": 18}],
    # profesyonel hazır taramalar
    "Minervini trend şablonu (aşama 2)": [{"alan": "SMA200 üstünde", "deger": True}, {"alan": "SMA50 üstünde", "deger": True},
                                          {"alan": "52H zirveye uzaklık", "max": 25}, {"alan": "52H dibe uzaklık", "min": 30}, {"alan": "RS", "min": 70}],
    "52 hafta zirvesine yakın + hacim": [{"alan": "52H zirveye uzaklık", "max": 3}, {"alan": "RVOL", "min": 1.5}],
    "Altın kesişim (50/200 yukarı)": [{"alan": "Altın/ölüm kesişimi", "deger": ["Yukarı"]}],
    "Bollinger sıkışması + trend üstü": [{"alan": "Bollinger sıkışması", "deger": True}, {"alan": "SMA200 üstünde", "deger": True}],
    "Stok. RSI + WaveTrend aynı yönde yukarı": [{"alan": "Stok. RSI kesişimi", "deger": ["Yukarı"]}, {"alan": "WaveTrend kesişimi", "deger": ["Yukarı"]}],
    "MACD yukarı kesişim + SuperTrend AL": [{"alan": "MACD kesişimi", "deger": ["Yukarı"]}, {"alan": "SuperTrend", "deger": ["AL"]}],
    "Ichimoku bulutu üstü + güçlü trend": [{"alan": "Bulut (Ichimoku)", "deger": ["Üstünde"]}, {"alan": "ADX", "min": 25}],
    "Para girişi (MFI + CMF)": [{"alan": "MFI", "min": 55, "max": 80}, {"alan": "CMF", "min": 0.1}, {"alan": "RVOL", "min": 1.2}],
    "Aşırı satım + para girişi": [{"alan": "RSI", "max": 35}, {"alan": "CMF", "min": 0}],
    "Momentum liderleri (3A ve 1Y)": [{"alan": "3A değişim", "min": 20}, {"alan": "1Y değişim", "min": 40}, {"alan": "SMA50 üstünde", "deger": True}],
    "Weinstein evre 2 (yükseliş)": [{"alan": "Weinstein evresi", "deger": ["2 · Yükseliş"]}, {"alan": "30H ortalamaya uzaklık", "max": 15}],
    "Weinstein: evre 2'ye yeni geçiş": [{"alan": "Evre 2'ye yeni geçiş", "deger": True}],
    "12 madde: en az 10'u geçenler": [{"alan": "12 madde", "min": 10}],
    "En iyi kazananlar (momentum ilk %10)": [{"alan": "Momentum puanı", "min": 90}, {"alan": "SMA50 üstünde", "deger": True}],
    "Gizli birikim (fiyat düşerken alış hacmi artıyor)": [{"alan": "Fiyat–CVD uyumsuzluğu", "deger": ["Birikim (fiyat ↓, CVD ↑)"]}],
    "Dağıtım (fiyat yükselirken satış hacmi artıyor)": [{"alan": "Fiyat–CVD uyumsuzluğu", "deger": ["Dağıtım (fiyat ↑, CVD ↓)"]}],
    "Olağan dışı hacim (alıcılı)": [{"alan": "Olağan dışı hacim", "deger": ["Alıcılı"]}],
    "Olağan dışı hacim (satıcılı)": [{"alan": "Olağan dışı hacim", "deger": ["Satıcılı"]}],
    "Destekte yükseliş mumu (çekiç, yutan boğa, sabah yıldızı…)": [{"alan": "Mum yönü", "deger": ["Yükseliş"]}, {"alan": "Desteğe uzaklık", "max": 4}],
    "Balon işareti (LPPLS, sert yükselenlerde)": [{"alan": "Balon riski (LPPLS)", "min": 0.6}],
    "Ters balon: sert düşüşte dip yakınlığı (LPPLS)": [{"alan": "Balon riski (LPPLS)", "max": -0.6}],
    "Hacimli yutan boğa": [{"alan": "Mum formasyonu", "deger": ["Yutan boğa"]}, {"alan": "RVOL", "min": 1.5}],
    "Trend içinde yükseliş mumu": [{"alan": "Mum yönü", "deger": ["Yükseliş"]}, {"alan": "SMA200 üstünde", "deger": True}],
    "Dirençte düşüş mumu (kayan yıldız, yutan ayı, akşam yıldızı…)": [{"alan": "Mum yönü", "deger": ["Düşüş"]}, {"alan": "Dirence uzaklık", "max": 3}],
    "Ortalamaya geri çekilme (trend içinde)": [{"alan": "SMA200 üstünde", "deger": True}, {"alan": "EMA20'ye uzaklık", "min": -2, "max": 1.5},
                                               {"alan": "ADX", "min": 20}],
}


def kodla(sablon):
    """Şablonu adres satırına sığacak kısa metne çevirir."""
    return base64.urlsafe_b64encode(zlib.compress(json.dumps(sablon, ensure_ascii=False, separators=(",", ":")).encode())).decode().rstrip("=")


def coz(metin):
    try:
        p = metin + "=" * (-len(metin) % 4)
        return json.loads(zlib.decompress(base64.urlsafe_b64decode(p)).decode())
    except Exception:
        return None
