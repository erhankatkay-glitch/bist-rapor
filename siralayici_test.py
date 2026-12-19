"""HAFTALIK KESİTSEL SIRALAYICI (öğrenen katman, doğru soruya — 19.12.2026)
Soru "bu tek sinyal kazanır mı?" değil: "önümüzdeki hafta hangi varlıklar diğerlerinden İYİ gider?" (Gu, Kelly & Xiu 2020; kripto: Liu,
Tsyvinski & Wu 2022). BÜTÜN evren (Binance'teki bütün USDT coinleri / bütün BIST hisseleri), her tarihte yalnız O TARİHTE yeterince likit
olanlar (60 gün ort. işlem hacmi ≥ eşik; sonradan büyüyen kazanan geçmişe taşınmaz).
Özellikler (t kapanışında bilinen; her hafta kesitsel sıra, −0,5…+0,5) — iki set aynı haftalarda karşılaştırılır: TEMEL = getiri 5/21/63 gün, 21 gün oynaklık, 21 günün en büyük günlük
getirisi (piyango), hacim ivmesi (5/60 gün), büyüklük (60 gün hacim), kriptoda 7 gün ortalama fonlama; TEKNİK EKLENMİŞ = temel + RSI,\nEMA 20/50/200 uzaklığı, Bollinger %B, Donchian konumu, MACD histogramı, stokastik, yükselen gün oranı (teknik kütüphanenin sürekli karşılıkları).
Hedef: t → t+7 gün getirisinin kesitsel sırası. Model: ridge (kapalı biçim), GENİŞLEYEN pencere, 13 haftada bir yeniden eğitim, hedefle
çakışmasın diye son 1 hafta eğitime girmez (arındırma). İlk 104 hafta yalnız eğitim.
Portföy: kripto uzun üst üçte bir − kısa alt üçte bir (piyasa nötr); BIST yalnız uzun üst üçte bir − evren ortalaması (açığa satış yok).
Ölçüt: haftalık getiride t ≥ 3, iki yarı artı, 2 kat maliyet artı VE aynı haftalarda basit kıyastan (kripto: momentum + fonlama birleşiği;
BIST: 3 hafta momentum) yüksek Sharpe. Çıktı: degerlendirme/siralayici.json."""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

LIKIT = {"kripto": 1e6, "bist": 2e7}     # 60 gün ort. günlük işlem hacmi (USD / TL)
MAL = {"kripto": 0.001, "bist": 0.002}   # tek yön (pozisyon değişimi başına)
TUT, EGIT_ILK, YENILE, LAMBDA = 7, 104, 13, 10.0


def log(*a): print(*a, flush=True)


def _ix(ix):
    ix = pd.DatetimeIndex(ix); return (ix.tz_convert("UTC").tz_localize(None) if ix.tz is not None else ix).normalize()


def veri(pz):
    import firsat_fabrika as FF, veri_temizle as VT
    if pz == "kripto":
        # BÜTÜN Binance spot USDT çiftleri (bugünkü hacim şartı YOK — kapanis.kripto_evren bugün ≥ 2 milyon $ olanları alıyordu, ~65 coin;
        # bugün zayıflamış ama geçmişte likit olanlar da girsin). Likidite her TARİHTE ayrıca süzülür (LIKIT). Borsadan silinenler yine yok.
        import bist_kripto as KR, time as _t
        pr = KR.binance_pariteler(); bazlar = sorted({b for b in pr[pr["parite"] == "USDT"]["baz"] if b not in KR.STABIL and not KR.hisse_tokeni_mu(b)})
        V = {}
        for b in bazlar:
            try:
                d = FF._binance_uzun(b, "1d", "2019-01-01")
                if len(d) >= 150: V[b] = d
            except Exception as ex: log("veri", b, str(ex)[:50])
        log("kripto bütün çiftler:", len(bazlar), "verisi alınan:", len(V))
    else:
        import bist_evren as EV
        df, _, _ = EV.bist_listesi(); kod = sorted(df["Kod"])
        ham = FF._yf([k + ".IS" for k in kod], "10y"); V = {k[:-3]: d for k, d in ham.items()}   # BÜTÜN BIST (ilk 150 değil)
        V = VT.temizle(V, "bist")
    V = {k: d for k, d in V.items() if d is not None and len(d) > 120 and "Volume" in d}
    C = pd.DataFrame({k: pd.Series(d["Close"].astype(float).to_numpy(), index=_ix(d.index))[lambda z: ~z.index.duplicated()] for k, d in V.items()}).sort_index()
    DV = pd.DataFrame({k: pd.Series((d["Close"] * d["Volume"]).astype(float).to_numpy(), index=_ix(d.index))[lambda z: ~z.index.duplicated()] for k, d in V.items()}).sort_index()
    bugun = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    C, DV = C[C.index < bugun], DV.reindex(C.index)[C.index < bugun]
    return C, DV, V


def fonlama(kodlar, bas="2020-01-01"):
    import kv_masa_test as KT
    F = {}; bms = int(pd.Timestamp(bas).timestamp() * 1000)
    for k in kodlar:
        try:
            r = KT.fonlama_gecmis(k, bms)
            if r is None: continue
            F[k] = pd.Series(np.asarray(r[1], float), index=pd.to_datetime(np.asarray(r[0], "int64"), unit="ms")).groupby(lambda x: x.normalize()).sum()
        except Exception: pass
    return pd.DataFrame(F)


def ozellikler(C, DV, F=None):
    """→ {ad: DataFrame (gün × varlık)}; hepsi t kapanışında bilinir."""
    g = C.pct_change(fill_method=None)
    X = {"r5": C / C.shift(5) - 1, "r21": C / C.shift(21) - 1, "r63": C / C.shift(63) - 1, "oyn21": g.rolling(21, min_periods=15).std(),
         "piyango21": g.rolling(21, min_periods=15).max(), "hacim_ivme": np.log(DV.rolling(5, min_periods=3).mean() / DV.rolling(60, min_periods=40).mean()),
         "buyukluk": np.log(DV.rolling(60, min_periods=40).mean())}
    if F is not None and len(F.columns): X["fon7"] = F.reindex(C.index).reindex(columns=C.columns).rolling(7, min_periods=5).mean()
    return X


def ozellikler_ta(C):
    """Teknik kütüphanedeki göstergelerin SÜREKLİ (sıralanabilir) karşılıkları — kapanıştan: RSI 14, EMA 20/50/200 uzaklığı, Bollinger %B,
    Donchian 20 konumu, MACD histogramı (fiyata oranla), stokastik 14, 21 günde yükselen gün oranı. Hepsi t kapanışında bilinir."""
    g = C.diff(); up = g.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean(); dn = (-g.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    ema = lambda n: C.ewm(span=n, adjust=False, min_periods=n).mean()
    m20, s20 = C.rolling(20, min_periods=15).mean(), C.rolling(20, min_periods=15).std()
    hi20, lo20 = C.rolling(20, min_periods=15).max(), C.rolling(20, min_periods=15).min()
    hi14, lo14 = C.rolling(14, min_periods=10).max(), C.rolling(14, min_periods=10).min()
    macd = ema(12) - ema(26)
    return {"rsi14": 100 - 100 / (1 + up / dn.replace(0, np.nan)), "ema20_uzak": C / ema(20) - 1, "ema50_uzak": C / ema(50) - 1,
            "ema200_uzak": C / ema(200) - 1, "bollinger_b": (C - (m20 - 2 * s20)) / (4 * s20), "donchian20_konum": (C - lo20) / (hi20 - lo20),
            "macd_hist": (macd - macd.ewm(span=9, adjust=False).mean()) / C, "stokastik14": (C - lo14) / (hi14 - lo14),
            "yukselen_gun21": (g > 0).astype(float).rolling(21, min_periods=15).mean()}


def ozellikler_fibo(V, C, kripto):
    """FiboAyna günlük yapısının GENEL adlı sayısal sonuçları (şifreli modül yalnız çağrılır; kural değişmez, kayda yazılmaz). Her haftalık
    tarih için yalnız o güne kadarki mumlar. Anahtar yoksa boş."""
    if not os.environ.get("FIBO_ANAHTAR"): return {}
    import fibo_yukle; fibo_yukle.ac(); import fibo_tarama as FT
    tarihler = [C.index[i] for i in range(70, len(C.index) - TUT, TUT)]; kayit = {}
    for k, d in V.items():
        try: kayit[k] = FT.siralayici_ozellik(d, kripto, tarihler)
        except Exception: pass
    adlar = sorted({a for o in kayit.values() for v in o.values() for a in v})
    return {a: pd.DataFrame({k: pd.Series({t: v.get(a) for t, v in o.items()}, dtype=float) for k, o in kayit.items()}).reindex(C.index).reindex(columns=C.columns)
            for a in adlar}


def _sira(s):
    s = s.dropna(); return (s.rank(pct=True) - 0.5) if len(s) > 1 else s * 0


def panel(C, DV, X, likit):
    """Haftalık kesitsel panel: her t için likit varlıklar, özellik sıraları ve t → t+7 hedef sırası + ham getiri."""
    dv60 = DV.rolling(60, min_periods=40).mean(); gunler = C.index; P = []
    for i in range(70, len(gunler) - TUT, TUT):
        t, t2 = gunler[i], gunler[i + TUT]
        ev = dv60.loc[t][dv60.loc[t] >= likit].index
        gel = (C.loc[t2, ev] / C.loc[t, ev] - 1).replace([np.inf, -np.inf], np.nan)
        df = pd.DataFrame({ad: _sira(x.loc[t, ev].replace([np.inf, -np.inf], np.nan)) for ad, x in X.items()}).reindex(ev)
        df["hedef"] = _sira(gel); df["getiri"] = gel; df["t"] = t; df["kod"] = df.index
        df = df.dropna(subset=["getiri", "hedef"])
        df[list(X)] = df[list(X)].fillna(0.0)    # eksik özellik = kesitin ortası
        if len(df) >= 30: P.append(df)
    return P


def ridge(Xm, y, lam=LAMBDA):
    A = Xm.T @ Xm + lam * np.eye(Xm.shape[1]); return np.linalg.solve(A, Xm.T @ y)


def ileri_yuru(P, ozl, pz, mal):
    """Genişleyen pencere ridge → haftalık net getiri serisi + katsayı geçmişi (geleceğe bakmaz: t haftası için yalnız t−1'e kadar olan panel)."""
    out, kats, w, onceki = [], [], None, {}
    for j in range(EGIT_ILK, len(P)):
        if w is None or (j - EGIT_ILK) % YENILE == 0:
            E = pd.concat(P[: j - 1])                     # son hafta (hedefi t'ye taşan) arındırıldı
            w = ridge(E[ozl].to_numpy(float), E["hedef"].to_numpy(float)); kats.append((str(P[j]["t"].iloc[0].date()), dict(zip(ozl, np.round(w, 4)))))
        D = P[j]; s = pd.Series(D[ozl].to_numpy(float) @ w, index=D["kod"])
        g = pd.Series(D["getiri"].to_numpy(float), index=D["kod"])
        k = max(5, len(s) // 3); sira = s.sort_values().index; ust, alt = list(sira[-k:]), list(sira[:k])
        if pz == "kripto":
            r = (g[ust].mean() - g[alt].mean()) / 2; wn = {**{c: 1 / len(ust) for c in ust}, **{c: -1 / len(alt) for c in alt}}
        else:
            r = g[ust].mean() - g.mean(); wn = {c: 1 / len(ust) for c in ust}
        devir = sum(abs(wn.get(c, 0) - onceki.get(c, 0)) for c in set(wn) | set(onceki)); onceki = wn
        out.append((P[j]["t"].iloc[0] + pd.Timedelta(days=TUT), float(r) - devir * mal / (2 if pz == "kripto" else 1)))
    return pd.Series(dict(out)).sort_index(), kats


def kiyas(P, pz, mal, hafta):
    """Aynı haftalarda basit kıyas: kripto momentum (r21) + fonlama (ters) eşit ağırlık; BIST 3 hafta momentum."""
    out, onceki = [], {}
    for D in P:
        t2 = D["t"].iloc[0] + pd.Timedelta(days=TUT)
        if t2 not in hafta: continue
        sk = D["r21"] - (D["fon7"] if (pz == "kripto" and "fon7" in D) else 0)
        s = pd.Series(sk.to_numpy(float), index=D["kod"]); g = pd.Series(D["getiri"].to_numpy(float), index=D["kod"])
        k = max(5, len(s) // 3); sira = s.sort_values().index; ust, alt = list(sira[-k:]), list(sira[:k])
        r = (g[ust].mean() - g[alt].mean()) / 2 if pz == "kripto" else g[ust].mean() - g.mean()
        wn = {**{c: 1 / len(ust) for c in ust}, **({c: -1 / len(alt) for c in alt} if pz == "kripto" else {})}
        devir = sum(abs(wn.get(c, 0) - onceki.get(c, 0)) for c in set(wn) | set(onceki)); onceki = wn
        out.append((t2, float(r) - devir * mal / (2 if pz == "kripto" else 1)))
    return pd.Series(dict(out)).sort_index()


def istat(r):
    r = r.dropna()
    if len(r) < 20: return {"n": len(r)}
    m, s = float(r.mean()), float(r.std(ddof=1)); orta = r.index[len(r) // 2]
    return {"n": len(r), "ort_hafta": round(m, 5), "t": round(m / (s / math.sqrt(len(r))), 2) if s > 0 else 0.0,
            "sharpe_yil": round(m / s * math.sqrt(52), 2) if s > 0 else 0.0, "ilk_yari": round(float(r[r.index < orta].mean()), 5),
            "ikinci_yari": round(float(r[r.index >= orta].mean()), 5), "en_buyuk_dusus": round(float(((1 + r).cumprod() / (1 + r).cumprod().cummax() - 1).min()), 3),
            "bas": str(r.index[0].date()), "bit": str(r.index[-1].date())}


def calistir(cikti, piyasalar=("kripto", "bist")):
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "aciklama": __doc__, "piyasa": {}}
    for pz in piyasalar:
        try:
            C, DV, V = veri(pz)
            F = fonlama(list(C.columns)) if pz == "kripto" else None
            X0 = ozellikler(C, DV, F); XT = {**X0, **ozellikler_ta(C)}
            try: XF = ozellikler_fibo(V, C, pz == "kripto")
            except Exception as ex: XF = {}; log("fibo özellikleri alınamadı:", str(ex)[:80])
            XT_all = {**XT, **XF}
            X = X0; ozl = list(X)   # teknik göstergeler gerçekten bilgi katıyor mu? aynı panel ve haftalarda iki set karşılaştırılır
            P = panel(C, DV, XT_all, LIKIT[pz])   # panel bütün özelliklerle; varyantlar sütun alt kümesi
            log(pz, "varlık", C.shape[1], "hafta", len(P), "ort. kesit", round(float(np.mean([len(p) for p in P])), 1) if P else 0)
            if len(P) < EGIT_ILK + 60: out["piyasa"][pz] = {"not": f"yetersiz hafta ({len(P)})"}; continue
            netT, katsT = ileri_yuru(P, list(XT), pz, MAL[pz]); IT = istat(netT)
            log("SIRALAYICI", pz, "teknik eklenmiş (", len(XT), "özellik):", IT)
            IF, katsF = {}, []
            if XF:
                netF, katsF = ileri_yuru(P, ozl + list(XF), pz, MAL[pz]); IF = istat(netF)
                log("SIRALAYICI", pz, "FiboAyna eklenmiş (", len(ozl) + len(XF), "özellik):", IF)
            net, kats = ileri_yuru(P, ozl, pz, MAL[pz]); net2, _ = ileri_yuru(P, ozl, pz, 2 * MAL[pz])
            kv = kiyas(P, pz, MAL[pz], set(net.index))
            I, I2, K = istat(net), istat(net2), istat(kv)
            neden = []
            if (I.get("t") or 0) < 3: neden.append(f"t {I.get('t')} < 3")
            if not ((I.get("ilk_yari") or -1) > 0 and (I.get("ikinci_yari") or -1) > 0): neden.append("iki yarının biri eksi")
            if (I2.get("ort_hafta") or -1) <= 0: neden.append("2 kat maliyette eksi")
            if (I.get("sharpe_yil") or 0) <= (K.get("sharpe_yil") or 0): neden.append(f"basit kıyası yenemedi (Sharpe {I.get('sharpe_yil')} ≤ {K.get('sharpe_yil')})")
            karar = "geçti" if not neden else ("ileri test" if (I.get("t") or 0) >= 2 else "kaldı")
            out["piyasa"][pz] = {"karar": karar, "neden": neden, "siralayici": I, "maliyet_2x": I2, "basit_kiyas": K, "varlik": int(C.shape[1]),
                                 "ort_kesit": round(float(np.mean([len(p) for p in P])), 1), "son_katsayilar": kats[-1][1] if kats else None,
                                 "katsayi_gecmisi": kats[-8:],
                                 "teknik_eklenmis": {"ozellik": len(XT), "sonuc": IT, "son_katsayilar": katsT[-1][1] if katsT else None,
                                                     "yorum": ("teknik göstergeler katkı sağladı" if (IT.get("sharpe_yil") or 0) > (I.get("sharpe_yil") or 0) + 0.1
                                                               else "teknik göstergeler ek bilgi katmadı")},
                                 "fibo_eklenmis": ({"ozellik": len(ozl) + len(XF), "sonuc": IF, "son_katsayilar": katsF[-1][1] if katsF else None,
                                                    "yorum": ("FiboAyna yapısı katkı sağladı" if (IF.get("sharpe_yil") or 0) > (I.get("sharpe_yil") or 0) + 0.1
                                                              else "FiboAyna yapısı ek bilgi katmadı")} if XF else {"not": "anahtar yok / özellik alınamadı"})}
            log("SIRALAYICI", pz, karar, I, "kıyas", K, neden, "katsayı", kats[-1][1] if kats else None)
        except Exception as ex:
            import traceback; traceback.print_exc(); out["piyasa"][pz] = {"hata": str(ex)[:200]}
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    try:   # yalnız bazı piyasalar çalıştıysa ötekilerin önceki sonucu korunur
        eski = (__import__("oto_sanal")._al("degerlendirme/siralayici.json") or {}).get("piyasa") or {}
        out["piyasa"] = {**{k: v for k, v in eski.items() if k not in piyasalar}, **out["piyasa"]}
    except Exception: pass
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "siralayici.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", tuple(sys.argv[2].split(",")) if len(sys.argv) > 2 else ("kripto", "bist"))
