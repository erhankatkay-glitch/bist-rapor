# -*- coding: utf-8 -*-
"""MONTE CARLO KURULUM TESTİ — bir işleme girmeden önce 1000 olası gelecek (fikir: Kronos / "1000 gelecek çiz" yaklaşımı;
burada model yerine varlığın KENDİ geçmiş mumlarından blok örnekleme kullanılır, eğitim verisi sızıntısı yoktur).

Her gün (getiri, gün içi en yüksek sapma, en düşük sapma) üçlüsü olarak saklanır; 5 günlük bloklar halinde rastgele
seçilip art arda eklenir (oynaklık kümelenmesi korunsun). Son 20 günün oynaklığı uzun dönemden yüksekse örnekler ona göre
ölçeklenir. Aynı gün hem stop hem hedef görülürse STOP sayılır (temkinli). Sonuç: hedef-1 / hedef-2 / stop olasılığı ve
beklenen R. Yatırım tavsiyesi değildir."""
import numpy as np
import pandas as pd

N, UFUK, BLOK = 1000, 20, 5


def gunluk(d, son=750):
    c = d["Close"].astype(float); p = c.shift(1)
    T = pd.DataFrame({"r": c / p - 1, "h": d["High"].astype(float) / p - 1, "l": d["Low"].astype(float) / p - 1}).dropna().tail(son)
    T["h"] = T[["h", "r"]].max(axis=1); T["l"] = T[["l", "r"]].min(axis=1)
    return T


def olasilik(d, yon, giris, stop, hedefler, ufuk=UFUK, n=N, tohum=7):
    T = gunluk(d)
    if len(T) < 120 or not giris or not stop or (giris - stop) * yon <= 0: return None
    v_uzun, v_kisa = T["r"].std(), T["r"].tail(20).std()
    olc = float(np.clip(v_kisa / v_uzun, 0.7, 2.0)) if v_uzun > 0 else 1.0
    A = T[["r", "h", "l"]].to_numpy() * olc
    rng = np.random.default_rng(tohum); m = len(A) - BLOK
    bas = rng.integers(0, m, size=(n, -(-ufuk // BLOK)))
    idx = (bas[:, :, None] + np.arange(BLOK)).reshape(n, -1)[:, :ufuk]
    S = A[idx]                                              # n × ufuk × (r, h, l)
    kap = giris * np.cumprod(1 + S[:, :, 0], axis=1)
    onceki = np.concatenate([np.full((n, 1), giris), kap[:, :-1]], axis=1)
    yuksek, dusuk = onceki * (1 + S[:, :, 1]), onceki * (1 + S[:, :, 2])
    ilk = lambda m_: np.where(m_.any(axis=1), m_.argmax(axis=1), ufuk + 1)
    st = ilk(dusuk <= stop) if yon > 0 else ilk(yuksek >= stop)
    out = {"n": n, "ufuk": ufuk, "olcek": round(olc, 2), "hedef": []}
    R = abs(giris - stop)
    for h in hedefler:
        hd = ilk(yuksek >= h) if yon > 0 else ilk(dusuk <= h)
        out["hedef"].append(round(float(np.mean(hd < st)), 3))       # aynı gün: stop önce
    h1_ = ilk(yuksek >= hedefler[0]) if yon > 0 else ilk(dusuk <= hedefler[0])
    out["stop"] = round(float(np.mean((st <= ufuk) & (st <= h1_))), 3)       # hedef-1'den ÖNCE stop
    out["sure_doldu"] = round(1 - out["hedef"][0] - out["stop"], 3)
    # beklenen R: hedef-1'de yarısı, hedef-2'de kalanı kapanır; stop −1R; süre dolunca son kapanış
    h1 = ilk(yuksek >= hedefler[0]) if yon > 0 else ilk(dusuk <= hedefler[0])
    h2 = ilk(yuksek >= hedefler[-1]) if yon > 0 else ilk(dusuk <= hedefler[-1])
    son_r = (kap[:, -1] - giris) * yon / R
    r1 = abs(hedefler[0] - giris) / R; r2 = abs(hedefler[-1] - giris) / R
    sonuc = np.where(st < h1, -1.0, np.where(h2 < st, 0.5 * r1 + 0.5 * r2, np.where(h1 < st, 0.5 * r1 + 0.5 * np.where(st <= ufuk, 0.0, np.clip(son_r, -1, r2)), np.clip(son_r, -1, r2))))
    out["beklenen_r"] = round(float(np.mean(sonuc)), 2)
    return out


def kurulum(d, yon, dip_tepe, atr_yuzde=None, bolge=None):
    """Süpürme kurulumu → giriş (son kapanış), stop (iğnenin ötesi + çeyrek ATR), hedef 1,5R ve 3R (AI Agent Lens'teki risk
    haritası düzeni), Monte Carlo olasılıkları ve karar: AL / SAT / BEKLE."""
    c = float(d["Close"].iloc[-1])
    atr = (atr_yuzde or float((d["High"] - d["Low"]).tail(14).mean() / c)) * c
    stop = dip_tepe - 0.25 * atr if yon > 0 else dip_tepe + 0.25 * atr
    R = abs(c - stop)
    if R <= 0 or R / c > 0.25: return None
    h1, h2 = c + yon * 1.5 * R, c + yon * 3 * R
    mc = olasilik(d, yon, c, stop, [h1, h2])
    if not mc: return None
    iyi = mc["hedef"][0] >= 0.45 and mc["beklenen_r"] > 0.1
    r_ = lambda x: float(f"{x:.6g}")          # anlamlı basamak: çok küçük fiyatlı coinlerde 0'a yuvarlanmasın
    return {"yon": yon, "giris": r_(c), "stop": r_(stop), "hedef": [r_(h1), r_(h2)], "mc": mc,
            "karar": ("AL" if yon > 0 else "SAT") if iyi else "BEKLE",
            "neden": (f"1000 senaryoda {mc['ufuk']} günde: önce hedef-1 %{mc['hedef'][0] * 100:.0f}, önce stop %{mc['stop'] * 100:.0f}, "
                      f"ikisi de yok %{mc['sure_doldu'] * 100:.0f}; beklenen {mc['beklenen_r']:+.2f}R").replace(".", ",")}
