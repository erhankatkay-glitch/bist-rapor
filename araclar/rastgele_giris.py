"""Çıkış benzetimi sağlama: GERÇEK mumlarda RASTGELE zaman + RASTGELE yönle girişler. Doğru bir benzetimde ortalama R ≈ 0 − maliyet olmalı.
Girişten bağımsız belirgin artı çıkarsa çıkış benzetiminde gerçek veriye özgü bir sızıntı vardır."""
import math, numpy as np, kv_masa_test as T
rng = np.random.default_rng(7)
def ist(v):
    v = np.asarray(v, float); return f"n {len(v)} ort {v.mean():+.3f}R t {v.mean() / (v.std(ddof=1) / math.sqrt(len(v))):+.1f} kazanma {(v > 0).mean():.2f}"
import time
bas = int((time.time() - 400 * 86400) * 1000)
TOP = {k: [] for k in ("SABIT", "MOTOR", "AVIZE_piyasa", "AVIZE_geri", "ZAMAN48")}
for b in ("BTC", "ETH", "SOL", "XRP", "DOGE", "LINK"):
    V15 = T.veri(b, "15m", bas)
    o, h, l, c = (V15[x].to_numpy() for x in ("Open", "High", "Low", "Close"))
    tr = np.maximum(h - l, np.maximum(abs(h - np.r_[c[0], c[:-1]]), abs(l - np.r_[c[0], c[:-1]])))
    atr15 = __import__("pandas").Series(tr).ewm(alpha=1 / 56, adjust=False).mean().to_numpy()   # ≈ 1 saatlik ATR ölçeği
    for _ in range(600):
        gi = int(rng.integers(500, len(o) - 400)); yon = int(rng.choice([1, -1])); E = o[gi]
        sy = float(np.clip(rng.uniform(0.012, 0.04), 0.012, 0.15)); atr = atr15[gi - 1] * 2
        m = T.MAL / sy
        TOP["SABIT"].append(T.cikis(o, h, l, c, gi, E, E * sy, yon, "SABIT", atr) - m)
        TOP["MOTOR"].append(T.cikis(o, h, l, c, gi, E, E * sy, yon, "MOTOR", atr) - m)
        for gr, ad in (("piyasa", "AVIZE_piyasa"), ("geri", "AVIZE_geri")):
            r = T.sim(o, h, l, c, gi, yon, E, E * sy, gr, "AVIZE", atr)
            if r is not None: TOP[ad].append(r - T.MAL / (sy * (0.7 if gr == "geri" else 1)))
        r = T.sim(o, h, l, c, gi, yon, E, E * sy, "piyasa", "ZAMAN48", atr)
        if r is not None: TOP["ZAMAN48"].append(r - m)
    print(b, "MOTOR", ist(TOP["MOTOR"][-600:]), flush=True)
for k, v in TOP.items(): print("RASTGELE GİRİŞ", k, ist(v))
