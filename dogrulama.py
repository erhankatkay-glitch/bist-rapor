# -*- coding: utf-8 -*-
"""Strateji fabrikaları için ortak sağlamlık testleri (trade-bot-starter doğrulama listesinden uyarlandı).

1. Plasebo (sahte) filtreler: her gerçek filtrenin satırları rastgele karıştırılmış kopyası. Aynı geçme oranına sahiptir ama hiçbir
   şey bilmez. Fabrika aynı aramayı plasebo filtrelerle de yapar; bir bulgu, tesadüfün aynı aramada ulaşabildiği en iyi sonuçtan
   ("gürültü çıtası") daha iyi değilse atılır.
2. Düzeltilmiş (deflated) Sharpe — Bailey & López de Prado (2014): çok sayıda strateji denendiğinde en iyisinin Sharpe'ı şans
   eseri yüksek çıkar. Denenen aday sayısı (N) ve adayların Sharpe dağılımıyla, gözlenen Sharpe'ın şanstan gerçekten büyük olma
   olasılığı hesaplanır (0-1). Eşik: DSR_MIN.
"""
import math

import numpy as np

DSR_MIN = 0.50   # düzeltilmiş Sharpe olasılığı: bulgunun şanstan büyük olma olasılığı en az %50
GAMMA = 0.5772156649015329   # Euler-Mascheroni


def _Phi(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _Phi_inv(p):
    p = min(max(p, 1e-12), 1 - 1e-12)
    # Acklam yaklaşımı
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00]
    q = min(p, 1 - p)
    if q < 0.02425:
        s = math.sqrt(-2 * math.log(q))
        x = (((((c[0] * s + c[1]) * s + c[2]) * s + c[3]) * s + c[4]) * s + c[5]) / ((((d[0] * s + d[1]) * s + d[2]) * s + d[3]) * s + 1)
        return x if p < 0.5 else -x
    s = p - 0.5; r = s * s
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * s / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def sr0(sr_var, n_deneme):
    """Denenen N adayın Sharpe varyansıyla, şans eseri beklenen en yüksek Sharpe."""
    N = max(2, int(n_deneme))
    return math.sqrt(max(sr_var, 0.0)) * ((1 - GAMMA) * _Phi_inv(1 - 1 / N) + GAMMA * _Phi_inv(1 - 1 / (N * math.e)))


def etkin_n(r, tarih):
    """Aynı hafta açılan işlemler bağımsız değil: haftaya göre kümelenmiş varyansla etkin örnek sayısı (en çok n, en az hafta sayısı)."""
    import pandas as pd
    r = np.asarray(r, float); n = len(r)
    try:
        hf = pd.to_datetime(pd.Series(list(tarih))).dt.strftime("%G-%V").to_numpy()
        g = pd.Series(r - r.mean()).groupby(pd.Index(hf)).sum().to_numpy(); G = len(g)
        if G < 8: return n
        v_k = float((g ** 2).sum()) * G / (G - 1); v_i = float(((r - r.mean()) ** 2).sum())
        return int(max(G, min(n, round(n * v_i / v_k)))) if v_k > 0 else n
    except Exception:
        return n


def dsr(r, sr_var, n_deneme, tarih=None):
    """r: stratejinin işlem getirileri (R). → (olasılık 0-1, gözlenen işlem başı Sharpe, şans çıtası).
    tarih verilirse (12.12.2026): örnek sayısı haftaya göre kümelenmiş ETKİN sayı (aynı hafta açılan işlemler birbirine bağlı)."""
    r = np.asarray(r, float); ok = np.isfinite(r)
    if tarih is not None: tarih = [t for t, o in zip(list(tarih), ok) if o]
    r = r[ok]; n = len(r)
    if n < 10 or r.std(ddof=1) == 0: return None, None, None
    if tarih is not None and len(tarih) == n: n = max(10, etkin_n(r, tarih))
    sd = r.std(ddof=1); sr = r.mean() / sd
    z = (r - r.mean()) / sd; g3 = float((z ** 3).mean()); g4 = float((z ** 4).mean())
    s0 = sr0(sr_var, n_deneme)
    pay = 1 - g3 * sr + (g4 - 1) / 4 * sr * sr
    if pay <= 0: pay = 1e-6
    return float(_Phi((sr - s0) * math.sqrt(n - 1) / math.sqrt(pay))), float(sr), float(s0)


def plasebo(B, sutunlar, tohum=20261204):
    """B: {ad: bool dizisi} → {'P~'+ad: aynı geçme oranlı, satırları karıştırılmış kopya}."""
    rng = np.random.default_rng(tohum); out = {}
    for k in sutunlar:
        v = np.asarray(B[k], bool).copy(); rng.shuffle(v); out["P~" + k] = v
    return out
