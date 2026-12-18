"""BIST VERİ TEMİZLİĞİ (19.12.2026): Yahoo'nun bazı BIST serilerinde bölünme / bedelsiz sermaye artırımı düzeltilmemiş.
Borsa İstanbul'da günlük fiyat sınırı ±%10 → bir günde ±%25'i aşan açılış ya da kapanış sıçraması gerçek fiyat hareketi olamaz,
düzeltilmemiş bölünmedir. O günden ÖNCEKİ bütün fiyatlar sıçrama oranıyla geriye doğru düzeltilir (hacim ters orantılı) → seri sürekli.
Yalnız TESTLERDE kullanılır (strateji_test, ict_test, teknik_fabrika, spot_masa_test); fırsat fabrikası ve FiboAyna verisine dokunulmaz."""
import numpy as np
import pandas as pd

ESIK = {"bist": 0.25}


def bolunme_duzelt(d, esik=0.25):
    """→ (düzeltilmiş DataFrame, düzeltme sayısı). Sıçrama günü j: açılış / önceki kapanış (yoksa kapanış / önceki kapanış) − 1, |·| > esik.
    Oran = o günün açılışı / önceki kapanış; j'den önceki OHLC × oran, hacim ÷ oran."""
    if d is None or len(d) < 3 or "Close" not in d: return d, 0
    d = d.copy()
    for kol in ("Open", "High", "Low", "Close", "Adj Close", "Volume"):
        if kol in d: d[kol] = d[kol].astype(float)   # tam sayı hacim sütununa ondalık yazılamaz
    c = d["Close"].to_numpy(float); o = d["Open"].to_numpy(float) if "Open" in d else c
    say = 0
    for j in range(1, len(d)):
        if not (c[j - 1] > 0 and o[j] > 0 and c[j] > 0): continue
        r_o, r_c = o[j] / c[j - 1], c[j] / c[j - 1]
        oran = r_o if abs(r_o - 1) > esik else (r_c if abs(r_c - 1) > esik else None)
        if oran is None: continue
        for kol in ("Open", "High", "Low", "Close", "Adj Close"):
            if kol in d: d.iloc[:j, d.columns.get_loc(kol)] = d[kol].to_numpy(float)[:j] * oran
        if "Volume" in d: d.iloc[:j, d.columns.get_loc("Volume")] = d["Volume"].to_numpy(float)[:j] / oran
        c = d["Close"].to_numpy(float); o = d["Open"].to_numpy(float) if "Open" in d else c; say += 1
    return d, say


def temizle(V, pz):
    """{kod: DataFrame} → aynı yapı; yalnız ESIK'teki piyasalar (BIST). Endeks (XU100) dokunulmaz."""
    if pz not in ESIK or not isinstance(V, dict): return V
    out, top = {}, 0
    for k, d in V.items():
        if k in ("XU100",): out[k] = d; continue
        out[k], n = bolunme_duzelt(d, ESIK[pz]); top += n
    print(f"veri temizliği ({pz}): {top} düzeltilmemiş bölünme / bedelsiz düzeltildi", flush=True)
    return out
