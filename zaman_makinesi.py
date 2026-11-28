# -*- coding: utf-8 -*-
"""Zaman Makinesi: bir işlem planının (giriş, stop, hedef) olasılıkları — varlığın KENDİ geçmiş mumlarından 10.000 senaryo.

Fikir: Jake Schincariol'un day-trader-skill / trader-timemachine aracı (MIT). Burada günlük (ve 4 saatlik / haftalık) mumlara uyarlandı:
- Son 500 mumdan bloklar (5'er mum) rastgele çekilip art arda eklenir (blok önyükleme: oynaklık kümelenmesi ve kısa vadeli
  ardışıklık korunur). Her mum bir önceki kapanışa göre açılış / tepe / dip / kapanış oranlarıyla taşınır, yani boşluklar ve fitiller de gerçek.
- Her senaryoda ilk olan sayılır: hedef mi, stop mu, süre sonunda ikisi de mi değil. Aynı mumda ikisi birden görülürse stop sayılır (temkinli).
- Açığa satış (yon=-1) fiyat ekseni aynalanarak aynı kuralla.
Sonuç tahmindir, kesinlik değildir: geçmişin hareket biçimini tekrar eder, haberleri ve rejim değişimini bilmez."""
import numpy as np

N_SENARYO = 10_000
BLOK = 5
PENCERE = 500


def oranlar(O, H, L, C):
    """Her mum için (açılış, tepe, dip, kapanış) / önceki kapanış."""
    O, H, L, C = (np.asarray(x, float) for x in (O, H, L, C))
    p = C[:-1]
    R = np.c_[O[1:] / p, H[1:] / p, L[1:] / p, C[1:] / p]
    ok = np.isfinite(R).all(1) & (R > 0).all(1) & (R[:, 1] >= R[:, 2]) & (np.abs(np.log(R[:, 3])) < 0.5)   # veri hatası süzgeci
    return R[ok]


def calistir(O, H, L, C, giris, stop, hedef, yon=1, ufuk=20, n=N_SENARYO, tohum=7):
    """→ {"hedef": p, "stop": p, "yok": p, "ort_R": ..., "medyan_getiri": ..., "n": n, "ufuk": ufuk} ya da None."""
    R = oranlar(O, H, L, C)[-PENCERE:]
    if len(R) < 60 or not (giris > 0) or stop is None or hedef is None: return None
    risk = (giris - stop) * yon
    if not risk > 0 or not ((hedef - giris) * yon > 0): return None
    rng = np.random.default_rng(tohum)
    adim = int(np.ceil(ufuk / BLOK))
    bas = rng.integers(0, len(R) - BLOK, size=(n, adim))
    idx = (bas[:, :, None] + np.arange(BLOK)[None, None, :]).reshape(n, -1)[:, :ufuk]
    X = R[idx]                                            # n × ufuk × 4
    kap = giris * np.cumprod(X[:, :, 3], axis=1)
    onceki = np.c_[np.full(n, giris), kap[:, :-1]]
    yuk, dus = onceki * X[:, :, 1], onceki * X[:, :, 2]
    if yon == 1: h_vur, s_vur = yuk >= hedef, dus <= stop
    else: h_vur, s_vur = dus <= hedef, yuk >= stop
    ilk = lambda m: np.where(m.any(1), m.argmax(1), ufuk + 1)
    th, ts = ilk(h_vur), ilk(s_vur)
    hed = th < ts; sto = ts <= th; sto &= ts <= ufuk; hed &= th <= ufuk
    yok = ~(hed | sto)
    son = kap[:, -1]
    Rv = np.where(hed, (hedef - giris) * yon / risk, np.where(sto, -1.0, (son - giris) * yon / risk))
    return {"hedef": round(float(hed.mean()), 3), "stop": round(float(sto.mean()), 3), "yok": round(float(yok.mean()), 3),
            "ort_R": round(float(Rv.mean()), 3), "medyan_getiri": round(float(np.median(son / giris - 1) * yon), 4), "n": int(n), "ufuk": int(ufuk)}


def cumle(z, ufuk_ad="gün"):
    """Kısa Türkçe özet."""
    if not z: return ""
    r = f"{z['ort_R']:+.2f}".replace(".", ",").replace("-", "−")
    return (f"10.000 senaryoda {z['ufuk']} {ufuk_ad} içinde: önce hedef %{z['hedef'] * 100:.0f} · önce stop %{z['stop'] * 100:.0f} · "
            f"ikisi de değil %{z['yok'] * 100:.0f}; ortalama {r}R")
