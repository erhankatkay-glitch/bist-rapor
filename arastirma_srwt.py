# -*- coding: utf-8 -*-
"""Kullanıcı gözlemi testi: "Stokastik RSI (K mavi, D turuncu) kesişiminden 1-2 gün sonra WaveTrend'de de aynı yönde kesişim mutlaka oluyor."
Her piyasa (günlük, 2019-2026), her yön için:
 1) Takip oranı: StochRSI kesişiminden sonraki 0..L gün içinde aynı yönde WT kesişimi olma oranı ↔ rastgele günden başlayan aynı uzunlukta
    penceredeki oran (taban). Fark büyükse gözlem gerçek bir ilişki.
 2) Gecikme dağılımı: WT kesişimi kaç gün sonra geliyor (ters yönde WT kesişimi araya girmeden).
 3) İşlem değeri: ileri getiriler (5/10/20 gün) — yalnız StochRSI, yalnız WT, "StochRSI sonra 1-2 gün içinde WT" (giriş WT günü kapanışı),
    aşırı satım/alım bölgesinde (K<20 / K>80) olanlar ayrı; tüm günler tabanıyla. Dönem kararlılığı: 2019-22 ve 2023-26 ayrı.
Kullanım: python arastirma_srwt.py <pz>  → srwt/<pz>.json"""
import json, os, sys
import numpy as np, pandas as pd
import firsat_fabrika as FF
import teknik_ek as TE


def kesisim(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    up = np.zeros(len(a), bool); dn = np.zeros(len(a), bool)
    up[1:] = (a[:-1] <= b[:-1]) & (a[1:] > b[1:]); dn[1:] = (a[:-1] >= b[:-1]) & (a[1:] < b[1:])
    return up, dn


def analiz(veri_):
    L = 5; ileri = (5, 10, 20)
    R = {y: {"takip": {l: [0, 0] for l in range(L + 1)}, "taban": {l: [0, 0] for l in range(L + 1)}, "gecikme": [], "kapsam": [0, 0],
             "getiri": {}} for y in ("al", "sat")}
    def ekle(y, grup, yil, fw):
        G = R[y]["getiri"].setdefault(grup, {})
        for k, v in fw.items():
            if v is None or not np.isfinite(v): continue
            for donem in ("tum", "2019-22" if yil <= 2022 else "2023-26"):
                G.setdefault(f"{donem}|{k}", []).append(v)
    for kod, df in veri_.items():
        try:
            df = df[df.index >= "2018-06-01"].dropna(subset=["Close"])
            if len(df) < 250: continue
            c = df["Close"]; K, D = TE.stoch_rsi(c); W1, W2 = TE.wavetrend(df)
            su, sd = kesisim(K, D); wu, wd = kesisim(W1, W2)
            Kv = K.values; C = c.values; n = len(c); yil = df.index.year.values
            fwd = {h: np.r_[C[h:] / C[:-h] - 1, [np.nan] * h] for h in ileri}
            for y, s, w, wt in (("al", su, wu, wd), ("sat", sd, wd, wu)):
                isr = np.flatnonzero(s); r = R[y]
                for i in isr:
                    if i < 220 or i + L >= n: continue
                    # gecikme: sonraki aynı yön WT kesişimi, araya ters WT girmeden
                    gec = None
                    for j in range(i, min(n, i + 15)):
                        if w[j]: gec = j - i; break
                        if wt[j] and j > i: break
                    if gec is not None: r["gecikme"].append(gec)
                    for l in range(L + 1):
                        r["takip"][l][1] += 1; r["takip"][l][0] += int(gec is not None and gec <= l)
                    bolge = (Kv[i] < 30) if y == "al" else (Kv[i] > 70)
                    ekle(y, "stoch", yil[i], {h: fwd[h][i] for h in ileri})
                    if bolge: ekle(y, "stoch_bolge", yil[i], {h: fwd[h][i] for h in ileri})
                    if gec is not None and 1 <= gec <= 2 and i + gec < n:
                        j = i + gec
                        ekle(y, "stoch_sonra_wt", yil[j], {h: fwd[h][j] for h in ileri})
                        if bolge: ekle(y, "stoch_sonra_wt_bolge", yil[j], {h: fwd[h][j] for h in ileri})
                # taban: rastgele (her) günden başlayan pencerede aynı yönde WT kesişimi
                ok = np.arange(220, n - L)
                for l in range(L + 1):
                    var = np.zeros(len(ok), bool)
                    for d in range(l + 1): var |= w[ok + d]
                    r["taban"][l][0] += int(var.sum()); r["taban"][l][1] += len(ok)
                # kapsam: WT kesişimlerinin kaçında 1-2 gün önce StochRSI kesişimi vardı
                for j in np.flatnonzero(w):
                    if j < 222: continue
                    r["kapsam"][1] += 1; r["kapsam"][0] += int(s[j - 1] or s[j - 2])
                    ekle(y, "wt", yil[j], {h: fwd[h][j] for h in ileri})
                for i in range(220, n, 5): ekle(y, "tum_gunler", yil[i], {h: fwd[h][i] for h in ileri})
        except Exception as ex:
            print("hata", kod, ex)
    out = {}
    for y, r in R.items():
        g = r["gecikme"]
        out[y] = {"takip_orani": {l: round(a / b, 3) if b else None for l, (a, b) in r["takip"].items()},
                  "taban_orani": {l: round(a / b, 3) if b else None for l, (a, b) in r["taban"].items()},
                  "n_stoch": r["takip"][0][1],
                  "gecikme_dagilimi": {str(k): round(v / len(g), 3) for k, v in sorted(pd.Series(g).value_counts().items())} if g else {},
                  "kapsam": round(r["kapsam"][0] / r["kapsam"][1], 3) if r["kapsam"][1] else None,
                  "getiri": {grp: {k: {"n": len(v), "ort": round(float(np.mean(v)) * (1 if y == "al" else -1), 4),
                                         "kazanma": round(float(np.mean(np.array(v) > 0 if y == "al" else np.array(v) < 0)), 3)}
                                     for k, v in G.items() if len(v) >= 30} for grp, G in r["getiri"].items()}}
    return out


if __name__ == "__main__":
    pz = sys.argv[1]
    v, _ = FF.veri(pz, "G")
    print(pz, len(v), "varlık", flush=True)
    o = analiz(v)
    os.makedirs("srwt", exist_ok=True)
    json.dump(o, open(f"srwt/{pz}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for y in ("al", "sat"):
        x = o[y]; print(y, "takip", x["takip_orani"], "taban", x["taban_orani"], "kapsam", x["kapsam"])
        for g, G in x["getiri"].items(): print("  ", g, {k: (d["n"], d["ort"], d["kazanma"]) for k, d in G.items() if k.endswith("|10")})
