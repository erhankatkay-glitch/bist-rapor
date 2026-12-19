"""YAPISAL AVANTAJ TESTİ (madde 4, 19.12.2026) — fiyat örüntüsü değil, sebebi bilinen kripto faktörleri (SSRN literatürü):
  • KESİTSEL MOMENTUM (Liu, Tsyvinski & Wu 2022 "Common Risk Factors in Cryptocurrency"): son 3 haftada en çok yükselen üçte birlik
    uzun, en çok düşen üçte birlik kısa; haftalık yeniden dengeleme; piyasadan bağımsız (uzun − kısa).
  • FONLAMA TAŞIMA (carry; ör. Schmeling, Schrimpf & Todorov "Crypto Carry"): son 7 günün ortalama fonlaması en yüksek üçte birlik
    kısa (kalabalık uzunlardan fonlama alır), en düşük üçte birlik uzun; haftalık; fonlama ödemeleri getiriye dahil.
Kurallar (geleceğe bakmaz): sinyal t gününün kapanışıyla (fonlama ≤ t), pozisyon t kapanışından t+7 kapanışına. O tarihteki evren
(30 günlük hacimle; sonradan doğan kazanan yok). Maliyet: pozisyon değişimi başına %0,1 (komisyon + kayma), 2 kat maliyet ayrıca.
Karar (sistem çapı engel): haftalık getirinin t ≥ 3, iki yarıda da artı, 2 kat maliyette artı, rastgele üçte birlik seçiminin %95'ini geçer → geçti;
t ≥ 2 ve iki yarı artı → ileri test; yoksa kaldı. Çıktı: degerlendirme/yapisal.json."""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

MAL = 0.001          # tek yön (pozisyon değişimi başına)
TUT = 7              # gün
KOL = 1 / 3          # üçte birlik


def log(*a): print(*a, flush=True)


def portfoy(skor, getiri, fon, maske, yon_ters=False, mal=MAL, rng=None):
    """skor/getiri/fon: (gün × coin) DataFrame. Her TUT günde: maskeli coinler skora göre sıralanır; üst üçte bir uzun (yon_ters: kısa).
    → haftalık net getiri serisi (uzun bacak ort − kısa bacak ort − fonlama − maliyet)."""
    gunler = skor.index; out, onceki = [], {}
    for i in range(60, len(gunler) - TUT, TUT):
        t, t2 = gunler[i], gunler[i + TUT]
        mk = maske.loc[t].reindex(skor.columns).fillna(False).astype(bool)   # sütunları farklı (fonlaması olmayan coin) maske
        s = skor.loc[t][mk.to_numpy()].dropna()
        g = getiri.loc[t2] / getiri.loc[t] - 1
        s = s[g.reindex(s.index).notna()]
        if len(s) < 15: continue
        k = max(3, int(len(s) * KOL))
        sira = s.sample(frac=1, random_state=int(rng.integers(1e9))).index if rng is not None else s.sort_values().index
        ust, alt = list(sira[-k:]), list(sira[:k])
        uzun, kisa = (alt, ust) if yon_ters else (ust, alt)
        f = fon.iloc[i + 1:i + TUT + 1].sum() if fon is not None else None   # t'den sonra ödenen fonlama (uzun öder, kısa alır)
        ru = float((g[uzun] - (f.reindex(uzun).fillna(0) if f is not None else 0)).mean())   # fonlama geçmişi olmayan coin: 0
        rk = float((-g[kisa] + (f.reindex(kisa).fillna(0) if f is not None else 0)).mean())
        w = {**{c: 1 / len(uzun) for c in uzun}, **{c: -1 / len(kisa) for c in kisa}}
        devir = sum(abs(w.get(c, 0) - onceki.get(c, 0)) for c in set(w) | set(onceki)); onceki = w
        out.append((t2, (ru + rk) / 2 - devir * mal / 2))
    return pd.Series(dict(out)).sort_index()


def istat(r):
    r = r.dropna()
    if len(r) < 20: return {"n": len(r)}
    m, s = float(r.mean()), float(r.std(ddof=1)); orta = r.index[len(r) // 2]
    return {"n": len(r), "ort_hafta": round(m, 5), "t": round(m / (s / math.sqrt(len(r))), 2) if s > 0 else 0.0,
            "sharpe_yil": round(m / s * math.sqrt(52), 2) if s > 0 else 0.0, "ilk_yari": round(float(r[r.index < orta].mean()), 5),
            "ikinci_yari": round(float(r[r.index >= orta].mean()), 5), "en_kotu_hafta": round(float(r.min()), 4),
            "en_buyuk_dusus": round(float(((1 + r).cumprod() / (1 + r).cumprod().cummax() - 1).min()), 3),
            "bas": str(r.index[0].date()), "bit": str(r.index[-1].date())}


def karar(net, net2, rast_esik):
    t = net.get("t", 0) or 0; iki = (net.get("ilk_yari", -1) or -1) > 0 and (net.get("ikinci_yari", -1) or -1) > 0
    neden = []
    if t < 3: neden.append(f"t {t:.2f} < 3 (sistem çapı engel)")
    if not iki: neden.append("iki yarının biri eksi")
    if (net2.get("ort_hafta", -1) or -1) <= 0: neden.append("2 kat maliyette eksi")
    if (net.get("ort_hafta", -1) or -1) <= rast_esik: neden.append("rastgele seçimin %95'ini geçemedi")
    k = "geçti" if not neden else ("ileri test" if t >= 2 and iki else "kaldı")
    return k, neden


def calistir(cikti, adet=120):
    import firsat_fabrika as FF, strateji_test as ST, kv_masa_test as KT
    if os.environ.get("YAPISAL_EVREN", "tum") == "tum":
        # 19.12.2026 HAYATTA KALMA YANLILIĞI: FF.veri kripto evreni BUGÜN ≥ 2 milyon $ hacimli ~65 coin (bugün ölmüş / zayıflamış coinler
        # geçmişten siliniyordu). Artık bütün Binance spot USDT çiftleri; o tarihteki evren (tarihteki_evren, hacme göre ilk 70) aşağıda.
        import siralayici_test as SR
        _, _, V = SR.veri("kripto")
    else:
        V, onder = FF.veri("kripto", "G", kripto_n=adet)
    V = {k: v for k, v in V.items() if v is not None and len(v) > 200}
    EV = ST.tarihteki_evren(V, pencere=30)
    C = pd.DataFrame({k: v["Close"].astype(float) for k, v in V.items()})
    C.index = (pd.DatetimeIndex(C.index).tz_convert("UTC").tz_localize(None) if pd.DatetimeIndex(C.index).tz is not None else pd.DatetimeIndex(C.index)).normalize()
    C = C.sort_index(); C = C[~C.index.duplicated()]
    def _ix(ix):
        ix = pd.DatetimeIndex(ix); return (ix.tz_convert("UTC").tz_localize(None) if ix.tz is not None else ix).normalize()
    M = pd.DataFrame({k: pd.Series(np.asarray(EV[k], bool), index=_ix(V[k].index))[lambda z: ~z.index.duplicated()] for k in V}).reindex(C.index).fillna(False).astype(bool)
    log("evren:", C.shape, "ortalama evrende", round(float(M.sum(1).mean()), 1))
    # fonlama: günlük toplam (UTC günü); 2022'den
    bas_ms = int(pd.Timestamp("2022-01-01").timestamp() * 1000); F = {}
    for k in C.columns:
        try:
            r = KT.fonlama_gecmis(k, bas_ms)
            if r is None: continue
            t_, v_ = r
            s = pd.Series(np.asarray(v_, float), index=pd.to_datetime(np.asarray(t_, "int64"), unit="ms")).groupby(lambda x: x.normalize()).sum()
            F[k] = s
        except Exception as ex: log("fonlama", k, str(ex)[:60])
    FON = pd.DataFrame(F).reindex(C.index) if F else None
    log("fonlama geçmişi olan coin:", len(F))
    rng = np.random.default_rng(11); sonuc = {}
    tanim = {"momentum_3h": (C / C.shift(21) - 1, False, None),
             "fonlama_tasima": ((FON.rolling(7, min_periods=5).mean() if FON is not None else None), True, "2022-02-01")}
    for ad, (skor, ters, bas) in tanim.items():
        if skor is None: sonuc[ad] = {"karar": "veri yok"}; continue
        Cx, Sx, Mx, Fx = C, skor, M, FON
        if bas: Cx, Sx, Mx = C[C.index >= bas], skor[skor.index >= bas], M[M.index >= bas]; Fx = FON[FON.index >= bas] if FON is not None else None
        Mx = (Mx.reindex(columns=Sx.columns).fillna(False).astype(bool) & Sx.notna())
        net = portfoy(Sx, Cx, Fx, Mx, ters); net2 = portfoy(Sx, Cx, Fx, Mx, ters, mal=2 * MAL)
        rs = [float(portfoy(Sx, Cx, Fx, Mx, ters, rng=rng).mean()) for _ in range(100)]
        esik = float(np.mean(rs) + 1.645 * np.std(rs, ddof=1))
        I, I2 = istat(net), istat(net2); k, n_ = karar(I, I2, esik)
        sonuc[ad] = {"karar": k, "neden": n_, "net": I, "maliyet_2x": I2, "rastgele_ort": round(float(np.mean(rs)), 5), "rastgele_esik95": round(esik, 5)}
        log(ad, k, I, n_)
    # BİRLEŞİK (önceden belirlenmiş tek ek deneme): iki faktörün haftalık getirilerinin eşit ağırlıklı ortalaması (ortak haftalar)
    if all(isinstance(sonuc.get(a_), dict) and sonuc[a_].get("net") for a_ in ("momentum_3h", "fonlama_tasima")):
        R_ = {}
        for ad, (skor, ters, bas) in tanim.items():
            Cx, Sx, Mx, Fx = C, skor, M, FON
            if bas: Cx, Sx, Mx = C[C.index >= bas], skor[skor.index >= bas], M[M.index >= bas]; Fx = FON[FON.index >= bas] if FON is not None else None
            Mx = (Mx.reindex(columns=Sx.columns).fillna(False).astype(bool) & Sx.notna())
            R_[ad] = (portfoy(Sx, Cx, Fx, Mx, ters), portfoy(Sx, Cx, Fx, Mx, ters, mal=2 * MAL))
        hft = lambda r: r.groupby(r.index.to_period("W")).sum()   # iki faktörün yeniden dengeleme günleri farklı: takvim haftasına göre eşle
        ort = pd.concat([hft(R_[a_][0]) for a_ in R_], axis=1).dropna(); ort2 = pd.concat([hft(R_[a_][1]) for a_ in R_], axis=1).dropna()
        ort.index = ort.index.to_timestamp(); ort2.index = ort2.index.to_timestamp()
        b1, b2 = ort.mean(1), ort2.mean(1); I, I2 = istat(b1), istat(b2)
        esik_b = float(np.mean([sonuc[a_]["rastgele_ort"] for a_ in R_]) + 1.645 * 0.5 * math.sqrt(sum((sonuc[a_]["rastgele_esik95"] - sonuc[a_]["rastgele_ort"]) ** 2 for a_ in R_)))
        k, n_ = karar(I, I2, esik_b)
        sonuc["birlesik"] = {"karar": k, "neden": n_, "net": I, "maliyet_2x": I2, "korelasyon": round(float(ort.iloc[:, 0].corr(ort.iloc[:, 1])), 3)}
        log("birlesik", k, I, n_, "ρ", sonuc["birlesik"]["korelasyon"])
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "aciklama": __doc__, "evren": len(C.columns),
           "fonlamali": len(F), "sonuc": sonuc}
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "yapisal.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    log("YAPISAL:", {k: (v.get("karar"), (v.get("net") or {}).get("t"), (v.get("net") or {}).get("sharpe_yil")) for k, v in sonuc.items()})


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", int(sys.argv[2]) if len(sys.argv) > 2 else 120)
