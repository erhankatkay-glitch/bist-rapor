# -*- coding: utf-8 -*-
"""LPPLS balon göstergesi (Log-Periodic Power Law Singularity; Johansen-Ledoit-Sornette). Kendi uygulamamız (numpy; dış paket yok).

Balonlarda fiyat yalnız yükselmez, hızlanarak yükselir ve gittikçe sıklaşan dalgalanmalar gösterir:
  ln p(t) = A + B·(tc − t)^m + C1·(tc − t)^m·cos(ω ln(tc − t)) + C2·(tc − t)^m·sin(ω ln(tc − t))
tc: modelin "kritik zaman"ı (balonun en kırılgan olduğu an). Filimonov-Sornette doğrusallaştırması: tc, m, ω ızgarada aranır,
A, B, C1, C2 en küçük kareler ile çözülür. Birden çok pencerede (60–250 gün) uydurma yapılır; Sornette süzgecinden geçen
(B < 0, 0,1 ≤ m ≤ 0,9, 6 ≤ ω ≤ 13, tc önümüzdeki 1-60 gün, sönüm ≥ 0,5, en az 2,5 salınım) pencerelerin oranı = balon güveni.
Ters balon (sert düşüşte B > 0) dip yakınlığına işaret eder. Yalnız sert hareket etmiş varlıklarda hesaplanır.
Kesin tahmin değildir; risk uyarısıdır. Yatırım tavsiyesi değildir."""
import numpy as np

TC = np.arange(1, 61, 4)
M = np.arange(0.1, 0.91, 0.1)
W = np.arange(6.0, 13.01, 1.0)
PENCERE = (60, 80, 100, 120, 140, 160, 190, 220, 250)


def uydur(y):
    """y: ln fiyat (eşit aralıklı). → en iyi (hata, tc_ileri, m, ω, A, B, C1, C2) ya da None."""
    n = len(y); t = np.arange(n, dtype=float); en = None
    for dt in TC:
        tc = n - 1 + dt; dtau = tc - t; lg = np.log(dtau)
        for m in M:
            f = dtau ** m
            for w in W:
                X = np.column_stack([np.ones(n), f, f * np.cos(w * lg), f * np.sin(w * lg)])
                b, res, rk, _ = np.linalg.lstsq(X, y, rcond=None)
                if rk < 4: continue
                e = float(res[0]) if len(res) else float(((X @ b - y) ** 2).sum())
                if en is None or e < en[0]: en = (e, int(dt), float(m), float(w), *map(float, b))
    return en


ESIK = 0.6     # yapay veride: gerçek balonların ~%40'ı yakalanır, güçlü ama balonsuz trendlerde yanlış alarm ~%3 (bkz. testler)
KAZANC = 0.7   # LPPLS hatası, basit eğri (2. derece) trendin hatasının en çok %70'i olmalı: gürültüye balon dememek için


def taban_hata(y):
    t = np.arange(len(y), dtype=float); X = np.column_stack([np.ones_like(t), t, t * t])
    b, res, _, _ = np.linalg.lstsq(X, y, rcond=None)
    return float(res[0]) if len(res) else float(((X @ b - y) ** 2).sum())


def gecerli(u, n, yon, taban=None):
    """Sornette süzgeci + basit trende göre açıklama kazancı. yon=1 balon (B<0), yon=−1 ters balon (B>0)."""
    if not u: return False
    if taban is not None and u[0] > KAZANC * taban: return False
    e, dt, m, w, A, B, C1, C2 = u
    C = (C1 ** 2 + C2 ** 2) ** 0.5
    if (B >= 0) if yon == 1 else (B <= 0): return False
    if not (0.1 <= m <= 0.9 and 6 <= w <= 13 and 1 <= dt <= 60): return False
    if C > 0 and m * abs(B) / (w * C) < 0.5: return False                       # sönüm: salınım trendi bozmamalı
    tc = n - 1 + dt
    if w / (2 * np.pi) * np.log(tc / max(dt, 1e-9)) < 2.5: return False         # pencerede yeterli salınım
    return True


def olc(kapanis, yon=None):
    """kapanis: pandas Series (günlük). → {"guven": 0-1, "yon": "balon"|"ters balon", "tc_gun": ortanca gün} ya da {}."""
    c = np.asarray(kapanis.dropna().to_numpy(float))
    if len(c) < 130 or (c <= 0).any(): return {}
    d6 = c[-1] / c[-127] - 1
    if yon is None: yon = 1 if d6 > 0 else -1
    say, tcs, n_ = 0, [], 0
    for p in PENCERE:
        if len(c) < p: continue
        y = np.log(c[-p:]); u = uydur(y); n_ += 1
        if gecerli(u, p, yon, taban_hata(y)): say += 1; tcs.append(u[1])
    if not n_: return {}
    return {"guven": round(say / n_, 2), "yon": "balon" if yon == 1 else "ters balon", "tc_gun": int(np.median(tcs)) if tcs else None, "d6": round(float(d6), 3)}


def alan(h, esik_yukari=0.40, esik_asagi=-0.40):
    """Tarayıcı alanları: yalnız son 6 ayda sert hareket edenlerde hesaplanır (hız için)."""
    try:
        c = h["Close"].dropna()
        if len(c) < 130: return {}
        d6 = float(c.iloc[-1] / c.iloc[-127] - 1)
        if esik_asagi < d6 < esik_yukari: return {"Balon riski (LPPLS)": None, "LPPLS": ""}
        o = olc(c)
        if not o: return {}
        etk = ""
        if o["guven"] >= ESIK:
            etk = (f"Balon işareti (tc ≈ {o['tc_gun']} gün)" if o["yon"] == "balon" else f"Ters balon: dip yakın olabilir (tc ≈ {o['tc_gun']} gün)")
        return {"Balon riski (LPPLS)": o["guven"] if o["yon"] == "balon" else -o["guven"], "LPPLS": etk}
    except Exception:
        return {}
