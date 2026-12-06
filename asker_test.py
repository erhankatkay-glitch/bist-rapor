# -*- coding: utf-8 -*-
"""'Maaşın Yetmiyor mu? Sıfırdan Al-Sat' serisi (Bölüm 1–6) sınaması — kripto vadeli, yalnız AL.
Giriş (videodaki): 4 saatlik WT_CROSS_LB (kullanıcının göstergesiyle aynı formül) aşırı satımda yukarı kesişim (WT1 < −53),
  + 4 saatlikte RSI pozitif uyumsuzluğu (fiyat daha düşük dip, RSI daha yüksek dip; dipler 5–60 mum arayla, 3+3 mum pivot)
  + günlükte son 3 günde kapanış Bollinger (20, 2) alt bandının altında. Sinyal mum kapanışında, giriş sonraki açılışta.
Çıkış A (videodaki "asker"): 10x, her asker hesabın %1'i teminat (500 $ → 5 $ teminat, 50 $ pozisyon); STOP YOK; toplam zarar
  ilk teminatın −%250'sine inince 2. asker, −%500'üne inince 3., −%750'sine inince 4. (en çok 4); toplam teminata göre +%100
  kârda çıkış; 180 gün dolarsa piyasadan kapanır. Sonuç hesabın %'si olarak.
Çıkış B (disiplinli): tek asker, stop 2,5 ATR(14, 4 s), hedef fiyatın +%10'u, 30 gün; risk hesabın %1'i → sonuç R.
Maliyet: vadeli %0,1 gidiş-dönüş (her asker için) + fonlama yok (iyimser).
Kıyas: aynı coinlerde rastgele 4 s mumda aynı çıkışla (200 deneme/işlem ortalaması); t, ≤2023 / 2024+.
Çıktı: degerlendirme/asker.json"""
import datetime as dt, json, math, os, sys
import numpy as np, pandas as pd

COINLER = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "LTC", "TRX", "BCH", "DOT", "NEAR", "ATOM", "FIL",
           "APT", "ARB", "OP", "INJ", "SUI", "TIA", "SEI", "PEPE", "WIF", "AAVE", "UNI", "ETC", "XLM", "HBAR"]
MAL = 0.001


def log(*a): print(*a, flush=True)


def wt(d):
    ap = (d["High"] + d["Low"] + d["Close"]) / 3
    esa = ap.ewm(span=10, adjust=False).mean(); de = (ap - esa).abs().ewm(span=10, adjust=False).mean()
    w1 = ((ap - esa) / (0.015 * de.replace(0, np.nan))).ewm(span=21, adjust=False).mean()
    return w1, w1.rolling(4).mean()


def rsi(c, n=14):
    d = c.diff(); up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def sinyal(d4, dG):
    w1, w2 = wt(d4); r = rsi(d4["Close"]).to_numpy(); l = d4["Low"].to_numpy(); n = len(d4)
    kes = ((w1.shift(1) <= w2.shift(1)) & (w1 > w2) & (w1 < -53)).to_numpy()
    # pivot dipler (3 sol + 3 sağ; sağ taraf kesinleşince bilinir)
    piv = np.zeros(n, bool)
    for i in range(3, n - 3):
        if l[i] == l[i - 3:i + 4].min(): piv[i] = True
    uy = np.zeros(n, bool); son_piv = []
    for i in range(n):
        j = i - 3                                       # i. mumda kesinleşen pivot
        if j >= 3 and piv[j]:
            for p in reversed(son_piv):
                if 5 <= j - p <= 60:
                    if l[j] < l[p] and r[j] > r[p]: uy[i:min(n, i + 6)] = True   # uyumsuzluk 6 mum geçerli
                    break
            son_piv.append(j)
    # günlük Bollinger alt bandı altında kapanış (son 3 gün), yalnız KAPANMIŞ günler
    c = dG["Close"]; alt = c.rolling(20).mean() - 2 * c.rolling(20).std()
    bb = (c < alt).astype(float).rolling(3).max().shift(1)       # dünkü ve öncesi (bugün henüz kapanmadı)
    bb4 = bb.reindex(d4.index.normalize(), method="ffill").to_numpy() > 0
    return np.where(kes & uy & bb4)[0]


def asker(o, h, l, c, gi, maks_mum):
    """Videodaki yöntem: → (hesabın %'si, mum, asker sayısı, en kötü anlık zarar %hesap)."""
    m, L = 0.01, 10.0; G = [o[gi]]; n = len(o); en_kotu = 0.0
    for j in range(gi, min(n, gi + maks_mum)):
        tm = m * len(G); N = m * L
        def pnl(p): return sum(N * (p / g - 1) for g in G) - MAL * N * len(G)
        en_kotu = min(en_kotu, pnl(l[j]))
        while len(G) < 4 and pnl(l[j]) <= -2.5 * m * len(G):          # −%250, −%500, −%750 (ilk teminata göre)
            G.append(l[j] if o[j] > l[j] else o[j]); tm = m * len(G)
        # +%100 kâr (toplam teminata göre) için gereken fiyat
        hedef = (tm + N * len(G) + MAL * N * len(G)) / (N * sum(1 / g for g in G))
        if h[j] >= hedef: return tm * 1.0, j - gi, len(G), en_kotu
    j = min(n - 1, gi + maks_mum - 1); N = m * L
    return sum(N * (c[j] / g - 1) for g in G) - MAL * N * len(G), j - gi, len(G), en_kotu


def stoplu(o, h, l, c, at, gi, maks_mum):
    E = o[gi]; S = E - 2.5 * at[gi - 1]; T = E * 1.10
    if not S > 0: return None
    for j in range(gi, min(len(o), gi + maks_mum)):
        if l[j] <= S: return ((min(o[j], S) if j > gi else S) - E) / (E - S) - MAL * E / (E - S)
        if h[j] >= T: return (T - E) / (E - S) - MAL * E / (E - S)
    j = min(len(o) - 1, gi + maks_mum - 1)
    return (c[j] - E) / (E - S) - MAL * E / (E - S)


def ozet(x, rast, t_tarih):
    x = np.array(x); t_tarih = np.array(t_tarih, dtype="datetime64[ns]"); m1 = t_tarih < np.datetime64("2024-01-01")
    se = x.std(ddof=1) / math.sqrt(len(x)) if len(x) > 1 else np.nan
    return {"n": int(len(x)), "ort": round(float(x.mean()), 4), "ortanca": round(float(np.median(x)), 4), "kazanma": round(float((x > 0).mean()), 3),
            "en_kotu": round(float(x.min()), 4), "en_iyi": round(float(x.max()), 4), "t": round(float(x.mean() / se), 2) if se == se and se > 0 else None,
            "rastgele_ort": round(float(np.mean(rast)), 4), "d1": round(float(x[m1].mean()), 4) if m1.any() else None,
            "d2": round(float(x[~m1].mean()), 4) if (~m1).any() else None}


def calistir(cikti):
    import ict_test as IT
    rng = np.random.default_rng(3); A, Ar, B, Br, T, kayit = [], [], [], [], [], []
    for b in COINLER:
        try: d4 = IT.binance(b, "4h", "2021-01-01")
        except Exception as x: log("veri", b, x); continue
        if len(d4) < 600: continue
        dG = d4.resample("1D").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
        o, h, l, c = (d4[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
        pc = np.r_[c[0], c[:-1]]; at = pd.Series(np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))).ewm(alpha=1 / 14, adjust=False).mean().to_numpy()
        S = sinyal(d4, dG); son = -1
        for k in S:
            gi = k + 1
            if gi >= len(o) - 1 or gi <= son: continue
            ra = asker(o, h, l, c, gi, 180 * 6); rb = stoplu(o, h, l, c, at, gi, 30 * 6)
            A.append(ra[0] * 100); B.append(rb if rb is not None else 0.0); T.append(d4.index[gi])
            kayit.append({"coin": b, "tarih": str(d4.index[gi])[:16], "asker_hesap_%": round(ra[0] * 100, 2), "gun": round(ra[1] / 6, 1),
                          "asker": ra[2], "en_kotu_anlik_%": round(ra[3] * 100, 2), "stoplu_R": None if rb is None else round(rb, 2)})
            rr = rng.integers(60, len(o) - 7, size=200)
            Ar.append(np.mean([asker(o, h, l, c, x, 180 * 6)[0] * 100 for x in rr[:60]]))
            Br.append(np.mean([v for v in (stoplu(o, h, l, c, at, x, 30 * 6) for x in rr) if v is not None]))
            son = gi + ra[1]
        log(b, "sinyal", len(S))
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kural": __doc__,
           "asker_yontemi_hesap_yuzde": ozet(A, Ar, T) if A else None, "stoplu_R": ozet(B, Br, T) if B else None,
           "asker_dagilim": {"4_asker": int(sum(1 for k in kayit if k["asker"] == 4)), "180_gunde_kapanmayan": int(sum(1 for k in kayit if k["gun"] >= 179)),
                             "en_kotu_10": sorted(kayit, key=lambda k: k["asker_hesap_%"])[:10]},
           "islemler": kayit}
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "asker.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    log(json.dumps({k: out[k] for k in ("asker_yontemi_hesap_yuzde", "stoplu_R", "asker_dagilim")}, ensure_ascii=False, default=str)[:3000])


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
