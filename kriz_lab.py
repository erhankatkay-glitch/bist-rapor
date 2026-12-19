# -*- coding: utf-8 -*-
"""KRİZ LABORATUVARI — Kripto Vadeli Ekibi'nin asıl giriş yolu (testi geçen / ileri testteki ICT kripto günlük kuralları) geçmişin en sert
günlerinde portföy olarak ne kaybederdi?

Yöntem: kuralların bütün geçmiş işlemleri (ict_test.degerlendir; boşluklu açılışta stop AÇILIŞTAN dolar — kayma dahil) masanın portföy
kurallarıyla sırayla alınır: en çok MAKS pozisyon, aynı yönde en çok AYNI_YON, aynı coinde tek pozisyon, işlem başı risk RISK_USD
(stopta ≈ 4 $). Her pozisyon her gün kapanıştan değerlenir (gerçekleşmemiş kâr / zarar dahil) → günlük portföy sonucu ($).
Ölçülen: en kötü gün, en kötü 7 gün, en büyük düşüş, günlük %99 VaR / CVaR; kriz pencerelerinde (çöküş + ani yükseliş) sonuç.
Stres: (1) stop kayması — stopla kapanan her işleme ek %1 / %3 fiyat kayması (R = kayma / stop mesafesi); (2) borsa kesintisi — stop
çıkışları bir gün gecikir (ertesi gün kapanışından). Gerçek para kapılarından önce "kötü bir günde en çok ne gider" sorusunun cevabı.
Kullanım: python kriz_lab.py <cikti>  → degerlendirme/kriz_lab.json"""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd

KRIZ = [   # (ad, başlangıç, bitiş) UTC günleri
    ("COVID çöküşü", "2020-03-11", "2020-03-16"), ("Çin madencilik yasağı çöküşü", "2021-05-18", "2021-05-24"),
    ("Hafta sonu ani çöküş", "2021-12-03", "2021-12-06"), ("Luna / UST çöküşü", "2022-05-08", "2022-05-14"),
    ("Celsius / 3AC", "2022-06-12", "2022-06-19"), ("FTX çöküşü", "2022-11-07", "2022-11-12"),
    ("USDC depeg / SVB", "2023-03-09", "2023-03-14"), ("Yen carry çözülmesi", "2024-08-02", "2024-08-07"),
    ("Gümrük vergisi tasfiye zinciri", "2025-10-09", "2025-10-13"),
    ("Tesla BTC alımı (ani yükseliş)", "2021-02-07", "2021-02-10"), ("ETF onayı öncesi yükseliş", "2023-10-22", "2023-10-26"),
    ("ABD seçimi sonrası yükseliş", "2024-11-05", "2024-11-12"), ("SVB sonrası dönüş yükselişi", "2023-03-12", "2023-03-15"),
    ("Aralık 2026 yükselişi (canlıda 8 kısa stop)", "2026-12-08", "2026-12-11"),
]


def log(*a): print(*a, flush=True)


def islem_yolu(x, net, dd, mal):
    """Bir işlemin günlük değer yolu (R, maliyet düşülmüş son gün): [(tarih, o günün R değişimi)]. dd işlem yönünde (kısa = aynalı)."""
    cc = dd["Close"].to_numpy(float); ix = dd.index; gi, ci = int(x["gi"]), int(min(x["ci"], len(cc) - 1))
    E, S = float(x["E"]), float(x["S"]); rk = E - S
    if not rk > 0: return []
    yol, onceki = [], 0.0
    for j in range(gi, ci):
        m = (cc[j] - E) / rk; yol.append((ix[j], m - onceki)); onceki = m
    yol.append((ix[ci], net - onceki))
    return yol


def portfoy(T, maks, ayni_yon, risk_usd, R_ayar=None):
    """T: [(giriş zamanı, çıkış zamanı, kod, yön, net R, yol)] → (günlük $ serisi, alınan işlemler). Masanın portföy kuralları."""
    acik, alinan, gun = [], [], {}
    for t0, t1, kod, yon, net, yol in sorted(T, key=lambda z: z[0]):
        acik = [a for a in acik if a[1] > t0]
        if len(acik) >= maks or sum(1 for a in acik if a[3] == yon) >= ayni_yon or any(a[2] == kod for a in acik): continue
        acik.append((t0, t1, kod, yon)); alinan.append((t0, t1, kod, yon, net))
        for t, dr in (R_ayar(yol, net) if R_ayar else yol):
            g = pd.Timestamp(t).normalize(); gun[g] = gun.get(g, 0.0) + dr * risk_usd
    s = pd.Series(gun).sort_index()
    if len(s): s = s.reindex(pd.date_range(s.index.min(), s.index.max(), freq="D"), fill_value=0.0)
    return s, alinan


def ozet(s, alinan):
    if not len(s): return {"gun": 0}
    eg = s.cumsum(); dd = float((eg - eg.cummax().clip(lower=0)).min())
    h7 = s.rolling(7).sum()
    q = float(np.quantile(s, 0.01)); cv = float(s[s <= q].mean())
    return {"gun": int(len(s)), "islem": len(alinan), "toplam_usd": round(float(s.sum()), 1), "en_kotu_gun_usd": round(float(s.min()), 2),
            "en_kotu_gun": str(s.idxmin().date()), "en_kotu_7gun_usd": round(float(h7.min()), 2), "en_kotu_7gun_bitis": str(h7.idxmin().date()),
            "en_buyuk_dusus_usd": round(dd, 2), "var99_gunluk_usd": round(q, 2), "cvar99_gunluk_usd": round(cv, 2)}


def pencere(s, alinan, bas, bit):
    b, e = pd.Timestamp(bas), pd.Timestamp(bit)
    w = s[(s.index >= b) & (s.index <= e)]
    ac = [a for a in alinan if pd.Timestamp(a[0]) <= e and pd.Timestamp(a[1]) >= b]
    if not len(w): return {"veri": False}
    return {"sonuc_usd": round(float(w.sum()), 2), "en_kotu_gun_usd": round(float(w.min()), 2), "pozisyon": len(ac),
            "stop": sum(1 for a in ac if a[4] <= -0.95 and b <= pd.Timestamp(a[1]) <= e + pd.Timedelta(days=1))}


def calistir(cikti):
    import firsat_fabrika as FF, ict_kural as IK, ict_test as IT, kv_masa as KM, meta_etiket as ME, oto_sanal as OS
    KUR = ME.kurallar_al(OS._al)
    if not KUR: log("kripto günlükte geçen / ileri testte ICT kuralı yok"); return
    V, onder = __import__("veri_temizle").veri("kripto", "G")
    IK.REF["kripto"] = V[onder][["Open", "High", "Low", "Close"]].dropna()
    V = {k: v[["Open", "High", "Low", "Close"]].dropna() for k, v in V.items() if k != onder}
    for v in V.values(): v.attrs["ref"] = "kripto"
    mal = IT.MAL["kripto"]; T = []; rng = np.random.default_rng(5)
    for model, yon in KUR:
        L = []
        try: IT.degerlendir(V, model, "kripto", "G", "uzun" if yon > 0 else "kisa", mal, "yil", rng, topla=L)
        except Exception as ex: log("kural", model, str(ex)[:80]); continue
        for x, net, dd in L:
            if dd is None: continue
            yol = islem_yolu(x, net, dd, mal)
            if yol: T.append((pd.Timestamp(dd.index[int(x["gi"])]), pd.Timestamp(dd.index[int(min(x["ci"], len(dd) - 1))]), x["kod"], yon, net, (yol, x, dd)))
        log("kural", model, "işlem", len(L))
    yalin = [(a, b, c, d, e, f[0]) for a, b, c, d, e, f in T]
    s0, al0 = portfoy(yalin, KM.MAKS, KM.AYNI_YON, KM.RISK_USD)
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kurallar": [[m, y] for m, y in KUR],
           "portfoy_kurali": {"maks": KM.MAKS, "ayni_yon": KM.AYNI_YON, "risk_usd": KM.RISK_USD}, "evren": len(V),
           "temel": ozet(s0, al0), "olcut": __import__("olcut").olcutler([a[4] for a in al0], [str(a[1]) for a in al0])}

    stres = {}
    for p in (0.01, 0.03):
        T2 = []
        for a, b, c, d, e, (yol, x, dd) in T:
            if e <= -0.95:
                ek = p / max(float(x["risk"]), 1e-4); yol = yol[:-1] + [(yol[-1][0], yol[-1][1] - ek)]; e = e - ek
            T2.append((a, b, c, d, e, yol))
        s2, al2 = portfoy(T2, KM.MAKS, KM.AYNI_YON, KM.RISK_USD); stres[f"stop_kaymasi_%{int(p * 100)}"] = ozet(s2, al2)
        if p == 0.03: S3K = (s2, al2)
    T3 = []
    for a, b, c, d, e, (yol, x, dd) in T:   # borsa kesintisi: stop çıkışı bir gün gecikir (ertesi günün kapanışı, daha kötüyse)
        ci = int(min(x["ci"], len(dd) - 1))
        if e <= -0.95 and ci + 1 < len(dd):
            rk = float(x["E"]) - float(x["S"]); r2 = (float(dd["Close"].iloc[ci + 1]) - float(x["E"])) / rk - mal / float(x["risk"])
            if r2 < e:
                yol = yol[:-1] + [(yol[-1][0], yol[-1][1] + 0.0), (dd.index[ci + 1], r2 - e)]; e = r2; b = pd.Timestamp(dd.index[ci + 1])
        T3.append((a, b, c, d, e, yol))
    s3, al3 = portfoy(T3, KM.MAKS, KM.AYNI_YON, KM.RISK_USD); stres["borsa_kesintisi_1gun"] = ozet(s3, al3)
    out["stres"] = stres
    # 18.12.2026 PORTFÖY RİSKİ (madde 5): yükseliş rejiminde short riskini azaltmak / hedef oynaklık işe yarıyor mu? Rejim ve oynaklık GİRİŞTEN
    # ÖNCEKİ günün kapanışıyla (geleceğe bakmaz). Karar: iki yarıda da en büyük düşüş ≥ %20 iyileşir VE toplam kâr ≥ %90 korunursa "uygula".
    btc = IK.REF["kripto"]["Close"].astype(float); sm50 = btc.rolling(50).mean(); vol20 = btc.pct_change().rolling(20).std() * np.sqrt(365)
    hedef_vol = float(vol20.median())
    def _once(seri, t):
        w = seri[seri.index < pd.Timestamp(t).normalize()]
        return float(w.iloc[-1]) if len(w) and w.iloc[-1] == w.iloc[-1] else None
    def _carpan(ad, t, yon):
        if ad == "temel": return 1.0
        c, m = _once(btc, t), _once(sm50, t)
        boga = c is not None and m is not None and c > m
        if ad == "boga_short_yok": return 0.0 if (boga and yon < 0) else 1.0
        if ad == "boga_short_yarim": return 0.5 if (boga and yon < 0) else 1.0
        if ad == "hedef_oynaklik":
            v = _once(vol20, t); return 1.0 if not v else float(min(1.5, max(0.5, hedef_vol / v)))
        return 1.0
    yv = {}
    for ad in ("temel", "boga_short_yok", "boga_short_yarim", "hedef_oynaklik"):
        TV = []
        for a_, b_, c_, d_, e_, yol_ in yalin:
            k_ = _carpan(ad, a_, d_)
            if k_ > 0: TV.append((a_, b_, c_, d_, e_ * k_, [(t, r * k_) for t, r in yol_]))
        sv, alv = portfoy(TV, KM.MAKS, KM.AYNI_YON, KM.RISK_USD)
        orta = sv.index[len(sv) // 2] if len(sv) else None
        yv[ad] = {"hepsi": ozet(sv, alv), "ilk_yari": ozet(sv[sv.index < orta], [x for x in alv if pd.Timestamp(x[1]) < orta]) if orta is not None else {},
                  "ikinci_yari": ozet(sv[sv.index >= orta], [x for x in alv if pd.Timestamp(x[1]) >= orta]) if orta is not None else {}}
    def _uygula(ad):
        ok = True
        for y in ("ilk_yari", "ikinci_yari"):
            t0, tv = yv["temel"][y], yv[ad][y]
            d0, dv = t0.get("en_buyuk_dusus_usd", 0), tv.get("en_buyuk_dusus_usd", 0)
            ok &= (dv >= 0.8 * d0) and (tv.get("toplam_usd", 0) >= 0.9 * t0.get("toplam_usd", 0)) if d0 < 0 else False
        return bool(ok)
    out["portfoy_riski"] = {"varyant": yv, "hedef_vol_yillik": round(hedef_vol, 3),
                            "karar": {ad: ("uygula" if _uygula(ad) else "uygulama") for ad in yv if ad != "temel"}}
    log("PORTFÖY RİSKİ:", {ad: (v["hepsi"].get("toplam_usd"), v["hepsi"].get("en_buyuk_dusus_usd")) for ad, v in yv.items()}, out["portfoy_riski"]["karar"])
    out["kriz"] = [{"ad": ad, "bas": b, "bit": e, **pencere(s0, al0, b, e), "stop_kaymasi_%3_usd": pencere(S3K[0], S3K[1], b, e).get("sonuc_usd")} for ad, b, e in KRIZ]
    ozk = 1000.0
    out["yorum"] = {"baslangic_usd": ozk, "en_kotu_gun_yuzde": round(out["temel"].get("en_kotu_gun_usd", 0) / ozk * 100, 2),
                    "en_buyuk_dusus_yuzde": round(out["temel"].get("en_buyuk_dusus_usd", 0) / ozk * 100, 2),
                    "stresli_en_buyuk_dusus_yuzde": round(min(v.get("en_buyuk_dusus_usd", 0) for v in stres.values()) / ozk * 100, 2)}
    log("KRİZ:", out["temel"], out["yorum"])
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "kriz_lab.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
