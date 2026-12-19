"""SPOT MASA ÖN TESTİ (19.12.2026, kullanıcı onayı) — "her piyasaya kripto masası gibi ortak risk katmanı kurmak işe yarar mı?"
Testi geçen SPOT stratejilerinin (klasik6 + EMA–JMA, günlük, uzun) bütün işlemleri TEK PORTFÖYDE birleştirilir:
  sermaye 1, en çok MAKS pozisyon, her biri 1/MAKS (eşit ağırlık), aynı varlıkta tek pozisyon; günlük değer (giriş açılışı → çıkış açılışı).
Varyantlar (yalnız YENİ girişe etki eder; geleceğe bakmaz — önceki günün kapanışıyla):
  • rejim: piyasa öncüsü (BIST 100 / S&P 500 / BTC; emtiada varlığın kendisi) önceki kapanışı 50 günlük ortalamanın altındaysa yeni alım yok
  • korelasyon: adayın son 60 günlük getirisi açık pozisyonlardan birinin getirisiyle ρ > 0,8 ise girilmez
  • ikisi birden
Karar (kriz laboratuvarıyla aynı): iki yarıda da en büyük düşüş ≥ %20 iyileşir VE toplam getiri ≥ %90 korunursa "uygula".
"uygula" çıkan piyasada spot masa kurulur; çıkmazsa kurulmaz (karmaşıklık ekler). Çıktı: degerlendirme/spot_masa.json."""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

MAKS = 10
ONDER = {"bist": "XU100", "abd": "^GSPC", "kripto": "BTC"}
SICRAMA = {"bist": 0.25, "abd": 0.6, "kripto": 0.8, "emtia": 0.4}   # bunu aşan tek günlük hareket veri hatası sayılır
ATILAN = {}


def log(*a): print(*a, flush=True)


def _naif(ix):
    ix = pd.DatetimeIndex(ix)
    return (ix.tz_convert("UTC").tz_localize(None) if ix.tz is not None else ix).normalize()


def islemleri_topla(pz, V, karar):
    """Testi geçen (karar haritasında 'geçti') klasik6 + EMA–JMA kurallarının işlemleri → [(giriş günü, çıkış günü, kod, gi, ci)]."""
    import strateji_test as ST
    T = []
    kurallar = [k for k in ST.K6 if karar.get(("k6", k)) == "geçti" and k != "k6_bosluk"] + (["ema_jma"] if karar.get(("ejma",)) == "geçti" else [])
    EV = ST.tarihteki_evren(V, pencere=30) if pz == "kripto" else None
    for st in kurallar:
        for k, d in V.items():
            d = d.dropna(subset=["Open", "Close"])
            if len(d) < 300: continue
            _, sin = ST.K6[st][0](d) if st in ST.K6 else ST.ema_jma_sinyal(d)
            cc = d["Close"].to_numpy(float); oo = d["Open"].to_numpy(float)
            sic = np.abs(np.r_[0.0, cc[1:] / cc[:-1] - 1])
            for x in ST.islemler(d, sin, "uzun"):
                # veri hatası: BIST'te günlük fiyat sınırı ±%10 → ±%25'i aşan gün bölünme / bedelsiz düzeltilmemiş veridir; işlem dışarıda
                if sic[x["gi"]:x["ci"] + 1].max() > SICRAMA[pz] or abs(oo[x["ci"]] / cc[x["ci"] - 1] - 1) > SICRAMA[pz]: ATILAN[pz] = ATILAN.get(pz, 0) + 1; continue
                if EV is not None:
                    e_ = EV.get(k)
                    if e_ is None or x["gi"] >= len(e_) or not e_[x["gi"]]: continue
                ix = _naif(d.index)
                T.append((ix[x["gi"]], ix[x["ci"]], k, st, x["gi"], x["ci"]))
    return kurallar, T


def portfoy(T, V, mal, giris_izin=None, kor=None):
    """Eşit ağırlıklı portföy simülasyonu → günlük getiri serisi, alınan işlem sayısı."""
    gun = {}; acik = []; alinan = 0
    CL = {k: pd.Series(d["Close"].astype(float).to_numpy(), index=_naif(d.index)) for k, d in V.items()}
    OP = {k: pd.Series(d["Open"].astype(float).to_numpy(), index=_naif(d.index)) for k, d in V.items()}
    for t0, t1, kod, st, gi, ci in sorted(T, key=lambda z: z[0]):
        acik = [a for a in acik if a[1] > t0]
        if len(acik) >= MAKS or any(a[2] == kod for a in acik): continue
        if giris_izin is not None and not giris_izin(kod, t0): continue
        if kor is not None and any(kor(kod, a[2], t0) for a in acik): continue
        acik.append((t0, t1, kod)); alinan += 1
        c, o = CL[kod], OP[kod]
        E0 = 1.0 + sum(v for g_, v in gun.items() if g_ < t0)   # 19.12 düzeltme: pozisyon = girişteki ÖZKAYNAĞIN 1/MAKS'ı (bileşik)
        if E0 <= 0: continue
        g0 = float(o.iloc[gi]); onceki = 1.0; w = E0 / MAKS
        for j in range(gi, ci):
            v = float(c.iloc[j]) / g0; gun[c.index[j]] = gun.get(c.index[j], 0.0) + (v - onceki) * w; onceki = v
        v = float(o.iloc[ci]) / g0 * (1 - mal); gun[o.index[ci]] = gun.get(o.index[ci], 0.0) + (v - onceki) * w
    p = pd.Series(gun).sort_index()   # günlük kâr/zarar (başlangıç sermayesi 1 birim)
    if not len(p): return p, alinan
    E = 1.0 + p.cumsum()
    return p / E.shift(1).fillna(1.0), alinan   # günlük GETİRİ = o günün kâr/zararı / önceki günün özkaynağı


def ozet(s):
    if len(s) < 30: return {"gun": len(s)}
    eg = (1 + s).cumprod(); dd = float((eg / eg.cummax() - 1).min())
    yil = max((s.index[-1] - s.index[0]).days / 365.25, 0.1)
    return {"gun": len(s), "toplam": round(float(eg.iloc[-1] - 1), 4), "yillik": round(float(eg.iloc[-1] ** (1 / yil) - 1), 4),
            "en_buyuk_dusus": round(dd, 4), "en_kotu_gun": round(float(s.min()), 4),
            "sharpe": round(float(s.mean() / s.std(ddof=1) * math.sqrt(252)), 2) if s.std() > 0 else 0.0}


def calistir(cikti):
    import firsat_fabrika as FF
    al = __import__("oto_sanal")._al
    K6 = (al("degerlendirme/klasik6.json") or {}).get("sonuc", []); EJ = (al("degerlendirme/ema_jma.json") or {}).get("sonuc", [])
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "aciklama": __doc__, "piyasa": {}}
    # SPOT_KARAR=karar: masanın kullandığı karar alanı ("karar"; spot hesaplar "karar_sik") — kripto UZUN masa stratejileri için rejim testi
    alan = os.environ.get("SPOT_KARAR", "karar_sik"); pzl = [p_ for p_ in os.environ.get("SPOT_PZ", "bist,abd,kripto,emtia").split(",") if p_]
    for pz in pzl:
        try:
            v = FF.veri(pz, "G", kripto_n=150) if pz == "kripto" else FF.veri(pz, "G"); V, onder = v if isinstance(v, tuple) else (v, None); V = __import__("veri_temizle").temizle(V, pz)
        except Exception as ex: log("veri", pz, ex); continue
        karar = {("k6", s["strateji"]): ((s.get(alan) or s.get("karar")) if alan == "karar_sik" else s.get(alan)) for s in K6 if s.get("pz") == pz and s.get("tf") == "G" and s.get("yon", "uzun") == "uzun"}
        for s in EJ:
            if s.get("pz") == pz and s.get("tf") == "G": karar[("ejma",)] = (s.get(alan) or s.get("karar")) if alan == "karar_sik" else s.get(alan)
        on = V.get(onder) if onder else None
        V = {k: d.dropna(subset=["Open", "Close"]) for k, d in V.items() if k != onder and d is not None}
        V = {k: d for k, d in V.items() if len(d) > 300}
        kurallar, T = islemleri_topla(pz, V, karar)
        if not T: out["piyasa"][pz] = {"kurallar": kurallar, "not": "testi geçen spot kuralı / işlem yok"}; log(pz, "işlem yok"); continue
        mal = FF.MALIYET[pz] if hasattr(FF, "MALIYET") else 0.002
        # rejim: öncünün (yoksa varlığın) ÖNCEKİ günkü kapanışı > SMA50
        def rejim_serisi(d):
            c = pd.Series(d["Close"].astype(float).to_numpy(), index=_naif(d.index)); return (c > c.rolling(50).mean()).shift(1)
        R_on = rejim_serisi(on) if on is not None else None
        R_v = {k: rejim_serisi(d) for k, d in V.items()} if R_on is None else None
        def izin(kod, t):
            r = R_on if R_on is not None else R_v[kod]
            w = r[r.index <= t]; return bool(w.iloc[-1]) if len(w) and w.iloc[-1] == w.iloc[-1] else True
        GET = pd.DataFrame({k: pd.Series(d["Close"].astype(float).to_numpy(), index=_naif(d.index)) for k, d in V.items()}).sort_index()
        GET = GET[~GET.index.duplicated()].pct_change()
        def kor(a, b, t):
            w = GET.loc[GET.index < t, [a, b]].tail(60).dropna()
            return len(w) >= 40 and float(w[a].corr(w[b])) > 0.8
        sonuc = {}
        for ad, (iz, ko) in {"temel": (None, None), "rejim": (izin, None), "korelasyon": (None, kor), "rejim_korelasyon": (izin, kor)}.items():
            s, n = portfoy(T, V, mal, iz, ko)
            orta = s.index[len(s) // 2] if len(s) else None
            sonuc[ad] = {"islem": n, "hepsi": ozet(s), "ilk_yari": ozet(s[s.index < orta]) if orta is not None else {},
                         "ikinci_yari": ozet(s[s.index >= orta]) if orta is not None else {}}
        def uygula(ad):
            for y in ("ilk_yari", "ikinci_yari"):
                t0, tv = sonuc["temel"][y], sonuc[ad][y]
                d0, dv = t0.get("en_buyuk_dusus", 0), tv.get("en_buyuk_dusus", 0)
                if not (d0 < 0 and dv >= 0.8 * d0 and tv.get("toplam", -9) >= 0.9 * t0.get("toplam", 0) if t0.get("toplam", 0) > 0 else tv.get("toplam", -9) >= t0.get("toplam", 0)): return False
            return True
        out["piyasa"][pz] = {"kurallar": kurallar, "islem_havuzu": len(T), "veri_hatasi_atilan": ATILAN.get(pz, 0), "varyant": sonuc,
                             "karar": {ad: ("uygula" if uygula(ad) else "uygulama") for ad in sonuc if ad != "temel"}}
        log("SPOT", pz, "veri hatası nedeniyle atılan işlem:", ATILAN.get(pz, 0), kurallar, {ad: (v["islem"], v["hepsi"].get("toplam"), v["hepsi"].get("en_buyuk_dusus")) for ad, v in sonuc.items()}, out["piyasa"][pz]["karar"])
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    dosya = "spot_masa.json" if alan == "karar_sik" else "masa_uzun_rejim.json"
    json.dump(out, open(os.path.join(cikti, "degerlendirme", dosya), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
