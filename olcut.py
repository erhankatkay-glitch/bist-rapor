# -*- coding: utf-8 -*-
"""ORTAK PERFORMANS ÖLÇÜTLERİ — strateji fabrikaları, masa testi ve canlı hesaplar aynı tanımla ölçülür.

Girdi: işlem sonuçları (R ya da $; birimden bağımsız) ve isteğe bağlı kapanış tarihleri.
  beklenti (ort.), kazanma oranı, kâr faktörü, en büyük düşüş (sıralı birikimli toplamın tepeden dibe en derin farkı),
  toparlanma faktörü (toplam / |en büyük düşüş|), kuyruk riski (en kötü %5 işlemin ortalaması = CVaR %5, en kötü işlem).
  Tarih varsa: haftalık toplamlar (işlemsiz haftalar 0) üzerinden yıllık Sharpe ve Sortino (× √52), Calmar (yıllık toplam / |en büyük düşüş|).
  Tarih yoksa Sharpe / Sortino işlem başınadır (yıllıklanmaz) ve Calmar hesaplanmaz.
Sharpe / Sortino'da risksiz getiri 0 alınır (R birimli işlem serilerinde anlamlı karşılığı yok)."""
import math

import numpy as np
import pandas as pd


def _y(x, n=3):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


def olcutler(deger, tarih=None, en_az=5):
    r = np.asarray([v for v in deger if v is not None], float)
    if tarih is not None:
        T = pd.to_datetime(pd.Series([t for t, v in zip(tarih, deger) if v is not None]), utc=True, errors="coerce")
        ok = T.notna().to_numpy(); r, T = r[ok], T[ok].reset_index(drop=True)
        sira = np.argsort(T.to_numpy()); r, T = r[sira], T.iloc[sira].reset_index(drop=True)
    else:
        T = None
    r = r[np.isfinite(r)] if T is None else r
    n = len(r)
    if n < en_az: return {"n": int(n)}
    eg = np.cumsum(r); dd = float((eg - np.maximum.accumulate(np.r_[0.0, eg])[1:]).min())
    poz, neg = r[r > 0].sum(), -r[r < 0].sum()
    k5 = max(1, int(math.ceil(0.05 * n))); kuyruk = float(np.sort(r)[:k5].mean())
    out = {"n": int(n), "beklenti": _y(r.mean()), "kazanma": _y((r > 0).mean()), "kar_faktoru": _y(poz / neg) if neg > 0 else None,
           "toplam": _y(r.sum(), 2), "en_buyuk_dusus": _y(dd, 2), "toparlanma": _y(r.sum() / -dd, 2) if dd < 0 else None,
           "kuyruk_cvar5": _y(kuyruk), "en_kotu": _y(r.min())}
    if T is not None and n:
        hf = pd.Series(r, index=T.dt.tz_localize(None).dt.to_period("W")).groupby(level=0).sum()
        tum = pd.period_range(hf.index.min(), hf.index.max(), freq="W")
        w = hf.reindex(tum, fill_value=0.0).to_numpy(float)
        if len(w) >= 8:
            sd = w.std(ddof=1); asagi = np.sqrt(np.mean(np.minimum(w, 0.0) ** 2))
            out["sharpe_yillik"] = _y(w.mean() / sd * math.sqrt(52), 2) if sd > 0 else None
            out["sortino_yillik"] = _y(w.mean() / asagi * math.sqrt(52), 2) if asagi > 0 else None
            yil = len(w) / 52.0
            out["calmar"] = _y((r.sum() / yil) / -dd, 2) if dd < 0 else None
            out["hafta"] = int(len(w))
    else:
        sd = r.std(ddof=1); asagi = np.sqrt(np.mean(np.minimum(r, 0.0) ** 2))
        out["sharpe_islem"] = _y(r.mean() / sd) if sd > 0 else None
        out["sortino_islem"] = _y(r.mean() / asagi) if asagi > 0 else None
    return out
