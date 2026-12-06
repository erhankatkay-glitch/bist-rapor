# -*- coding: utf-8 -*-
"""Model portföyler (günlük · haftalık · aylık · yıllık): 7 rollü ekibin kararı, performansı ölçülür.

Kaynaklar (hepsi bülten dalında hazır): Fırsatlar (açık kurulumlar, puan, Zaman Makinesi olasılığı), FiboAyna sinyalleri (ekibin
ileri yürüyen sınamayla seçtiği stratejiler, puan), teknik karne (çok zaman dilimli puan, son 30 kapanış), temel analiz (BIST / ABD
değerleme, sağlık, fırsat skoru; kripto / emtia temel skoru ve model değer), piyasa rejimi (önerilen hisse oranı), döviz.

Ufka göre ekip farklı bilgi kullanır (kısa ufukta sinyal ve olasılık, uzun ufukta temel ve risk dağılımı):
- Günlük (1-5 gün): yalnız taze, puanı ≥65 sinyaller; olasılık ve beklenen R ile sıralanır; risk eşitlenir (stop mesafesine göre ağırlık).
- Haftalık (1-4 hafta): sinyal + teknik puan + temel; oynaklığa göre ağırlık.
- Aylık (1-3 ay): teknik (%35) + temel (%35) + momentum (%15) + sinyal (%15); risk eşitleme, piyasa başına üst sınır.
- Yıllık (6-12 ay): önce varlık sınıfı dağılımı (BIST, ABD, altın/emtia, kripto, nakit: rejim ve değerlemeye göre), sınıf içinde
  kaliteli ve makul fiyatlı şirketler (sağlık, potansiyel, güven).
Piyasa rejimi düşüşteyse o piyasanın payı düşer, kalan nakitte (TL) bekler. Yeniden kurma: günlük her gün, haftalık pazartesi,
aylık ayın ilk günü, yıllık yılın ilk günü (ilk kez kurulurken hemen). Arada her gün performans ölçülür (TL bazında, kur dahil);
kıyas: aynı piyasa ağırlıklarıyla endeksler (BIST 100, S&P 500, Bitcoin, ons altın). Geçmiş portföylerin sonuçları saklanır.
Kullanım: python model_portfoy.py <cikti>"""
import datetime as dt
import json
import math
import os
import sys

import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
TSI = dt.timezone(dt.timedelta(hours=3))
PZ = ("bist", "abd", "kripto", "emtia")
ENDEKS = {"bist": "XU100", "abd": "SP500", "kripto": "BTC/USDT", "emtia": "ALTIN"}
PZ_AD = {"bist": "BIST", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia", "nakit": "Nakit (TL)"}
UFUK = {"gunluk": ("Günlük", 3), "haftalik": ("Haftalık", 10), "aylik": ("Aylık", 42), "yillik": ("Yıllık", 250)}


def al(yol):
    try:
        r = requests.get(HAM + yol, timeout=40)
        return __import__("sifre").acik(r.json()) if r.status_code == 200 else None   # FiboAyna dosyaları şifreliyse açılır
    except Exception:
        return None


# ------------------------------------------------------------------ veri
def veri():
    D = {"karne": {}, "temel": {}, "rejim": {}, "firsat": [], "fibo": [], "fibo_secim": {}}
    for p in PZ:
        k = al(f"karne/{p}/liste.json") or {}
        for v in k.get("varliklar", []): D["karne"][(p, v["kod"])] = v
        t = al(f"temel/{p}.json") or {}
        s = t.get("satirlar") or {}
        if isinstance(s, list): s = dict(s)
        for kod, x in s.items(): D["temel"][(p, kod)] = x
        if p in ("bist", "abd"): D["rejim"][p] = al(f"rejim/{p}.json") or {}
        for f in al(f"firsat/{p}/acik.json") or []:
            if f.get("durum") == "açık": D["firsat"].append({**f, "pz": p})
        fb = al(f"fibo/{p}.json") or {}
        D["fibo_secim"][p] = fb.get("secim") or {}
        D.setdefault("fibo_var", {}).update({(p, kod): v for kod, v in (fb.get("varliklar") or {}).items()})
        for kod, v in (fb.get("varliklar") or {}).items():
            for s_ in v.get("sin", []): D["fibo"].append({**s_, "kod": kod, "pz": p})
    D["faktor"] = al("faktor/ozet.json") or {}      # Kenneth French faktör rejimi (haftalık güncellenir; not olarak)
    dn = al("dunya/ozet.json") or {}
    D["usdtry"] = next((x["son"] for x in dn.get("doviz", []) if x.get("ad") == "USD/TRY"), None)
    return D


def kv(D, p, kod):
    """Karne kaydı (ABD kodları '.US' ile ya da onsuz)."""
    return D["karne"].get((p, kod)) or D["karne"].get((p, kod + ".US")) or D["karne"].get((p, str(kod).replace(".US", "")))


def tv(D, p, kod):
    return D["temel"].get((p, kod)) or D["temel"].get((p, kod + ".US")) or D["temel"].get((p, str(kod).replace(".US", "")))


def usd_mu(p, v):
    return p in ("abd", "kripto") or (p == "emtia" and (v or {}).get("para") == "$")


def sigma(v):
    """Son 30 kapanıştan günlük oynaklık."""
    s = [x for x in (v or {}).get("seri", []) if x]
    if len(s) < 10: return 0.03
    r = [math.log(s[i] / s[i - 1]) for i in range(1, len(s)) if s[i - 1] > 0 and s[i] > 0]
    m = sum(r) / len(r); return max(0.005, math.sqrt(sum((x - m) ** 2 for x in r) / max(1, len(r) - 1)))


def mom(v):
    s = [x for x in (v or {}).get("seri", []) if x]
    return (s[-1] / s[0] - 1) if len(s) >= 10 and s[0] else 0.0


def temel_puan(p, t):
    """0-1 arası temel puan: BIST/ABD fırsat skoru (0-100) ya da kripto/emtia skoru (0-5)."""
    if not t: return None
    if p in ("bist", "abd"):
        f = t.get("Fırsat skoru")
        return None if f is None else max(0.0, min(1.0, f / 100))
    s = t.get("Skor"); return None if s is None else max(0.0, min(1.0, s / 5))


KAPSAM = {"pz": None, "taban": 0.0, "fibo": False}
YONTEM = {"son": None}    # ağırlıkta gerçekten kullanılan yöntem (HRP olmazsa ERC'ye düşülür; notta doğrusu yazılır)   # tek piyasa portföyünde: pz ve en az yatırım oranı (ekip "en iyisini" seçmeye zorlanır)
TABAN = {"gunluk": 0.4, "haftalik": 0.45, "aylik": 0.5, "yillik": 0.6}
EN_AZ = {"gunluk": 5, "haftalik": 8, "aylik": 10, "yillik": 10}


def kapsamda(p):
    return KAPSAM["pz"] is None or p == KAPSAM["pz"]


def maruziyet(D, p):
    m = _maruziyet(D, p)
    return max(m, KAPSAM["taban"]) if KAPSAM["pz"] else m


def _maruziyet(D, p):
    """Piyasa rejimine göre o piyasaya ayrılabilecek en çok pay (0-1)."""
    if p in ("bist", "abd"):
        r = D["rejim"].get(p) or {}; m = r.get("maruziyet")
        if m is None: return {"yukselis": 0.8, "ralli": 0.6, "baski": 0.5, "duzeltme": 0.2}.get(r.get("durum"), 0.6)
        return max(0.0, min(1.0, m / 100))
    if p == "kripto":
        b = kv(D, "kripto", "BTC/USDT") or {}
        return 0.6 if b.get("puan", 50) >= 55 else 0.35 if b.get("puan", 50) >= 40 else 0.15
    return 0.6


# ------------------------------------------------------------------ adaylar
def sinyaller(D, taze_gun):
    """Fırsat + FiboAyna (yalnız AL, puan ≥ 65) → {anahtar: aday}."""
    bugun = dt.datetime.now(TSI).date(); A = {}
    for f in D["firsat"]:
        if not kapsamda(f["pz"]): continue
        if f.get("yon") != 1 or (f.get("puan") or 0) < 65: continue
        try: yas = (bugun - dt.date.fromisoformat(str(f["olusma"])[:10])).days
        except Exception: yas = 99
        if yas > taze_gun: continue
        z = f.get("zm") or {}
        A[(f["pz"], f["kod"])] = {"pz": f["pz"], "kod": f["kod"], "kaynak": "Fırsat · " + str(f.get("kurulum", ""))[:40], "puan": f["puan"],
                                  "giris": f["giris"], "stop": f["stop"], "hedef": (f.get("hedef") or [None])[0], "p_hedef": z.get("hedef"),
                                  "p_stop": z.get("stop"), "ortR": z.get("ort_R")}
    for s in D["fibo"]:
        if not kapsamda(s["pz"]): continue
        if s.get("yon", "al") != "al" or (s.get("puan") or 0) < 65 or s.get("askida"): continue
        if s.get("gun", 9) > taze_gun: continue
        z = s.get("zm") or {}; k = (s["pz"], s["kod"])
        ad = ((D["fibo_secim"].get(s["pz"]) or {}).get(s["ad"]) or {}).get("ad") or s["ad"]
        a = {"pz": s["pz"], "kod": s["kod"], "kaynak": "FiboAyna · " + ad[:40], "puan": s["puan"], "giris": s["giris"], "stop": s["stop"],
             "hedef": s.get("hedef"), "p_hedef": z.get("hedef"), "p_stop": z.get("stop"), "ortR": z.get("ort_R")}
        if k not in A or a["puan"] > A[k]["puan"]: A[k] = a
        elif k in A: A[k]["kaynak"] += " + FiboAyna"
    return A


def _secim(adaylar, n, piyasa_maks):
    sec, say = [], {}
    for a in sorted(adaylar, key=lambda x: -x["skor"]):
        if len(sec) >= n: break
        if say.get(a["pz"], 0) >= piyasa_maks: continue
        sec.append(a); say[a["pz"]] = say.get(a["pz"], 0) + 1
    return sec


_SERI = {}


def seri(p, kod):
    """FiboAyna taramasının yazdığı 400 günlük kapanış serisi (tarihli): {tarih: kapanış}."""
    k = (p, kod)
    if k not in _SERI:
        d = al(f"fibo/s_{p}/" + str(kod).replace("/", "-").replace(".", "_") + ".json") or {}
        if not d.get("t"):        # FiboAyna evreninde değilse: teknik karnenin grafik verisi (son ~160 gün)
            d = ((al(f"karne/{p}/" + str(kod).replace("/", "-") + ".json") or {}).get("grafik")) or {}
        _SERI[k] = {t: c for t, c in zip(d.get("t", []), d.get("c", [])) if c} if d else {}
    return _SERI[k]


def korelasyon(sec, rho0=0.4, daralt=0.4):
    """Seçilen varlıkların ortak işlem günlerindeki günlük getirilerinden korelasyon matrisi; az örnekte gürültüyü azaltmak için
    ortalama 0,4'e doğru daraltılır (%40). Serisi olmayan varlık için 0,4 varsayılır."""
    import numpy as np
    n = len(sec); C = np.full((n, n), rho0); np.fill_diagonal(C, 1.0)
    S = [seri(a["pz"], a["kod"]) for a in sec]
    for i in range(n):
        for j in range(i + 1, n):
            if not S[i] or not S[j]: continue
            ort = sorted(set(S[i]) & set(S[j]))[-260:]
            if len(ort) < 40: continue
            x = np.diff(np.log([S[i][t] for t in ort])); y = np.diff(np.log([S[j][t] for t in ort]))
            if x.std() == 0 or y.std() == 0: continue
            r = float(np.corrcoef(x, y)[0, 1]); C[i, j] = C[j, i] = (1 - daralt) * r + daralt * rho0
    return C


def getiriler(sec):
    """Seçilenlerin ortak günlerdeki günlük getirileri (DataFrame) ya da None."""
    import pandas as pd
    S = {a["kod"]: seri(a["pz"], a["kod"]) for a in sec}
    if any(not v for v in S.values()): return None
    df = pd.DataFrame({k: pd.Series(v) for k, v in S.items()}).sort_index().dropna().tail(261)
    return df.pct_change().dropna() if len(df) >= 40 else None


def hrp(sec):
    """Hiyerarşik risk paritesi (Riskfolio-Lib, Dany Cajas, BSD-3; kullanıcının fork'u erhankatkay-glitch/Riskfolio-Lib):
    varlıklar korelasyona göre kümelenir, risk kümeler arasında dengelenir. Olmazsa None."""
    try:
        import riskfolio as rp
        Y = getiriler(sec)
        if Y is None or Y.shape[1] < 3: return None
        w = rp.HCPortfolio(returns=Y).optimization(model="HRP", codependence="pearson", rm="MV", rf=0, linkage="ward", leaf_order=True)
        return [float(w.loc[a["kod"], "weights"]) for a in sec]
    except Exception as x:
        print("HRP kullanılamadı:", str(x)[:120]); return None


def cvar(sec):
    """Portföyün tarihsel günlük CVaR %95'i (en kötü %5 günlerin ortalama kaybı; Riskfolio-Lib)."""
    try:
        import numpy as np
        import riskfolio as rp
        Y = getiriler(sec)
        if Y is None: return None
        w = np.array([a["agirlik"] for a in sec]); X = Y[[a["kod"] for a in sec]].to_numpy() @ w
        return float(rp.RiskFunctions.CVaR_Hist(X.reshape(-1, 1), alpha=0.05))
    except Exception:
        return None


def erc(sig, C, iter_=300):
    """Eşit risk katkısı (her varlık portföy riskine eşit katkı): w ← w · (hedef / katkı)^½ yinelemesi."""
    import numpy as np
    sig = np.asarray(sig, float); Sg = C * np.outer(sig, sig); n = len(sig)
    w = (1 / sig) / (1 / sig).sum()
    for _ in range(iter_):
        rc = w * (Sg @ w); w = w * np.sqrt((rc.mean() / np.maximum(rc, 1e-18))); w /= w.sum()
    return w


def _agirlik(sec, risk_alan, tavan, D, yontem="erc"):
    """Risk eşitleme (ağırlık ∝ 1 / risk), varlık tavanı ve piyasa rejimi sınırı; sınıra takılan payın artanı sınırı olmayanlara
    dağıtılır (su doldurma). Rejimi düşüşteki piyasada pay 0 olabilir: o varlıklar 'izleme listesi'ne düşer. Kalan nakitte."""
    if not sec: return []
    try:      # gerçek korelasyonla eşit risk katkısı; aynı yöne giden varlıklar daha az pay alır
        w0 = hrp(sec) if yontem == "hrp" else None
        YONTEM["son"] = "hrp" if w0 is not None else "erc"
        if w0 is None: C = korelasyon(sec); w0 = erc([max(0.005, a[risk_alan]) for a in sec], C)
        ham = {id(a): float(x) for a, x in zip(sec, w0)}
        for a, x in zip(sec, w0): a["_C"] = C
    except Exception:
        ham = {id(a): 1.0 / max(0.01, a[risk_alan]) for a in sec}
    mk = {p: maruziyet(D, p) for p in {a["pz"] for a in sec}}
    w = {id(a): 0.0 for a in sec}; acik = {id(a) for a in sec if mk[a["pz"]] > 0}; kalan = 1.0
    for _ in range(30):
        if not acik or kalan <= 1e-6: break
        t = sum(ham[i] for i in acik); dagit = {i: kalan * ham[i] / t for i in acik}; kalan = 0.0
        for a in sec:
            i = id(a)
            if i not in acik: continue
            w[i] += dagit[i]
            if w[i] > tavan: kalan += w[i] - tavan; w[i] = tavan; acik.discard(i)
        for p, m in mk.items():
            top = sum(w[id(a)] for a in sec if a["pz"] == p)
            if top > m + 1e-9:
                f = m / top
                for a in sec:
                    if a["pz"] == p: kalan += w[id(a)] * (1 - f); w[id(a)] *= f; acik.discard(id(a))
    for a in sec: a["agirlik"] = round(w[id(a)], 4); a.pop("_C", None)
    return sec


def _vol(sec, D, rho=0.4):
    """Portföy oynaklığı (yıllık): gerçek korelasyon matrisiyle (yoksa ortalama 0,4)."""
    import numpy as np
    x = np.array([a["agirlik"] * a.get("sigma", sigma(kv(D, a["pz"], a["kod"]))) for a in sec])
    try: C = korelasyon(sec)
    except Exception: C = np.full((len(sec), len(sec)), rho); np.fill_diagonal(C, 1.0)
    return float(math.sqrt(max(0.0, x @ C @ x)) * math.sqrt(252))


ALTIN_TOKEN = ("XAUT", "PAXG", "GRAM", "KAU", "DGX")


def uygun(p, kod, T):
    if p == "kripto" and (not T or T.get("Not") or "@" in kod or (T.get("Sıra") or 999) > 50 or kod.split("/")[0] in ALTIN_TOKEN): return False
    return True


def doldur(D, sec, n, ufuk_gun, risk_alan):
    """Tek piyasa portföyünde ekip kendini zorlar: yeterli güçlü sinyal yoksa teknik + temel + momentumla en iyi adaylar eklenir."""
    var = {(a["pz"], a["kod"]) for a in sec}; ek = []
    for esik in (55, 45, 0):                     # önce güçlüler; piyasa zayıfsa eşik düşer, yine de en iyiler seçilir
        if len(sec) + len(ek) >= n: break
        ek += _aday(D, var | {(x["pz"], x["kod"]) for x in ek}, esik, ufuk_gun)
    ek.sort(key=lambda x: -x["skor"])
    return sec + ek[: max(0, n - len(sec))]


def _aday(D, var, esik, ufuk_gun):
    ek = []
    for (p, kod), v in D["karne"].items():
        if not kapsamda(p) or (p, kod) in var or kod in ENDEKS.values() or (v.get("puan") or 0) < esik or not v.get("fiyat"): continue
        T = tv(D, p, kod)
        if not uygun(p, kod, T): continue
        t = temel_puan(p, T)
        if p in ("bist", "abd") and t is not None and t < 0.45: continue
        sg = sigma(v); stop = round(v["fiyat"] * (1 - 2 * sg * math.sqrt(ufuk_gun)), 6)
        ek.append({"pz": p, "kod": kod, "kaynak": "Ekip seçimi (teknik + temel)", "puan": v["puan"], "fiyat": v["fiyat"], "giris": v["fiyat"], "stop": stop,
                   "hedef": None, "sigma": sg, "risk": (v["fiyat"] - stop) / v["fiyat"],
                   "skor": 0.45 * v["puan"] / 100 + 0.35 * (t if t is not None else 0.5) + 0.2 * max(0, min(1, 0.5 + mom(v) * 3)) - 0.3,
                   "neden": f"güçlü sinyal yetmediği için ekip seçti: teknik {v['puan']:.0f}" + (f" · temel %{t * 100:.0f}" if t is not None else "") + f" · 30 gün %{mom(v) * 100:.0f}"})
    return ek


def kur_gunluk(D):
    A = sinyaller(D, 2)
    ad = []
    for a in A.values():
        v = kv(D, a["pz"], a["kod"]); p = (v or {}).get("fiyat") or a["giris"]
        if not (a["giris"] and a["stop"] and a["stop"] < a["giris"]): continue
        ph, ps = a.get("p_hedef"), a.get("p_stop")
        olas = (ph - ps) if ph is not None and ps is not None else 0.0
        a["skor"] = a["puan"] / 100 + 0.5 * olas + 0.2 * (a.get("ortR") or 0)
        a["risk"] = (a["giris"] - a["stop"]) / a["giris"]; a["fiyat"] = p
        a["neden"] = f"{a['kaynak']} · puan {a['puan']:.0f}" + (f" · olasılık hedef %{ph * 100:.0f} / stop %{ps * 100:.0f}" if ph is not None else "")
        ad.append(a)
    sec = _secim(ad, 8, 8 if KAPSAM["pz"] else 3)
    if KAPSAM["pz"] and len(sec) < EN_AZ["gunluk"]: sec = doldur(D, sec, EN_AZ["gunluk"], 3, "risk")
    return _agirlik(sec, "risk", 0.25, D)


def kur_haftalik(D):
    A = sinyaller(D, 5); ad = []
    for (p, kod), a in A.items():
        v = kv(D, p, kod) or {}; t = temel_puan(p, tv(D, p, kod))
        if (v.get("puan") or 50) < 50: continue
        a["skor"] = 0.5 * a["puan"] / 100 + 0.3 * (v.get("puan") or 50) / 100 + 0.2 * (t if t is not None else 0.5)
        a["fiyat"] = v.get("fiyat") or a["giris"]; a["sigma"] = sigma(v)
        a["neden"] = f"{a['kaynak']} · teknik {v.get('puan', 0):.0f}" + (f" · temel %{t * 100:.0f}" if t is not None else "")
        ad.append(a)
    # sinyal azsa: teknik puanı güçlü ve trendi yukarı olanlarla tamamla
    if len(ad) < 8:
        for (p, kod), v in D["karne"].items():
            if not kapsamda(p): continue
            if kod in ENDEKS.values() or (p, kod) in A or (v.get("puan") or 0) < 70 or mom(v) <= 0: continue
            T = tv(D, p, kod); t = temel_puan(p, T)
            if p == "kripto" and not uygun(p, kod, T): continue
            if p in ("bist", "abd") and t is not None and t < 0.4: continue
            ad.append({"pz": p, "kod": kod, "kaynak": "Teknik karne", "puan": v["puan"], "fiyat": v.get("fiyat"), "giris": v.get("fiyat"),
                       "stop": None, "hedef": None, "sigma": sigma(v),
                       "skor": 0.3 * v["puan"] / 100 + 0.2 * (t if t is not None else 0.5) + 0.1 * min(1, max(-1, mom(v) * 5)),
                       "neden": f"teknik {v['puan']:.0f} · 30 günlük getiri %{mom(v) * 100:.0f}" + (f" · temel %{t * 100:.0f}" if t is not None else "")})
    sec = _secim(ad, 10, 10 if KAPSAM["pz"] else 4)
    if KAPSAM["pz"] and len(sec) < EN_AZ["haftalik"]: sec = doldur(D, sec, EN_AZ["haftalik"], 10, "sigma")
    for a in sec:
        if not a.get("stop"): a["stop"] = round(a["fiyat"] * (1 - 2 * a["sigma"] * math.sqrt(10)), 6)
    return _agirlik(sec, "sigma", 0.2, D)


def kur_aylik(D):
    sin = sinyaller(D, 10); ad = []
    for (p, kod), v in D["karne"].items():
        if not kapsamda(p): continue
        if kod in ENDEKS.values() or (v.get("puan") or 0) < 55: continue
        T = tv(D, p, kod); t = temel_puan(p, T)
        if p in ("bist", "abd") and (t is None or t < 0.5): continue
        if p == "kripto" and (not T or T.get("Not") or "@" in kod or (T.get("Sıra") or 999) > 50 or kod.split("/")[0] in ALTIN_TOKEN): continue   # stabil, hisse/altın tokeni, Binance dışı, ilk 50 dışı
        m = mom(v); s = sin.get((p, kod))
        skor = 0.35 * v["puan"] / 100 + 0.35 * (t if t is not None else 0.5) + 0.15 * max(0, min(1, 0.5 + m * 3)) + (0.15 if s else 0)
        ad.append({"pz": p, "kod": kod, "kaynak": ("Sinyal + " if s else "") + "teknik + temel", "puan": v["puan"], "fiyat": v.get("fiyat"),
                   "giris": v.get("fiyat"), "sigma": sigma(v), "skor": skor, "hedef": None,
                   "neden": f"teknik {v['puan']:.0f} · temel %{(t or 0) * 100:.0f} · 30 gün %{m * 100:.0f}" + (f" · {s['kaynak']}" if s else "")})
    sec = _secim(ad, 12, 12 if KAPSAM["pz"] else 5)
    if KAPSAM["pz"] and len(sec) < EN_AZ["aylik"]: sec = doldur(D, sec, EN_AZ["aylik"], 21, "sigma")
    for a in sec: a["stop"] = round(a["fiyat"] * (1 - 2.2 * a["sigma"] * math.sqrt(21)), 6)
    return _agirlik(sec, "sigma", 0.15, D, "hrp")


def kur_yillik(D):
    """Önce sınıf dağılımı (rejim + değerleme), sınıf içinde kalite + makul fiyat; eşit ağırlık."""
    sinif = {"bist": 0.35, "abd": 0.30, "emtia": 0.15, "kripto": 0.10}
    for p in ("bist", "abd"): sinif[p] *= 0.5 + 0.5 * maruziyet(D, p)          # düzeltmedeki piyasa yarıya kadar azalır
    if KAPSAM["pz"]:                                                            # tek piyasa: sınıf payı = yatırım oranı
        sinif = {KAPSAM["pz"]: max(KAPSAM["taban"], 0.5 + 0.5 * _maruziyet(D, KAPSAM["pz"]))}
    b = tv(D, "kripto", "BTC/USDT") or {}
    if (b.get("Potansiyel") or 0) > 0.3 and "kripto" in sinif and not KAPSAM["pz"]: sinif["kripto"] *= 1.3                 # model değerin belirgin altında
    ad = {p: [] for p in sinif}
    for (p, kod), t in D["temel"].items():
        if p not in sinif: continue
        v = kv(D, p, kod)
        if not v or kod in ENDEKS.values(): continue
        if p in ("bist", "abd"):
            if (t.get("Güven") or "") == "DÜŞÜK" or (t.get("Sağlık skoru") or 0) < 3 or (t.get("Potansiyel") or -1) < 0: continue
            if (t.get("Piyasa değeri") or 0) < (5e9 if p == "bist" else 2e10): continue      # büyük ve likit
            skor = 0.4 * min(1, (t.get("Sağlık skoru") or 0) / 5) + 0.3 * min(1, max(0, t.get("Potansiyel") or 0) / 0.6) + 0.3 * (t.get("Fırsat skoru") or 50) / 100
        elif p == "kripto":
            if kod not in ("BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT") and not (KAPSAM["pz"] and uygun(p, kod, t) and (t.get("Sıra") or 999) <= 20): continue
            skor = (t.get("Skor") or 2.5) / 5 + 0.2 * min(1, max(0, t.get("Potansiyel") or 0))
        else:
            if (kod not in ("ALTIN", "GUMUS") and not KAPSAM["pz"]) or kod in ("GRAMALTIN", "GRAMGUMUS"): continue   # gram altın onsla aynı (TL karşılığı)
            skor = (t.get("Skor") or 2.5) / 5 + 0.2 * min(1, max(0, t.get("Potansiyel") or 0))
        ad[p].append({"pz": p, "kod": kod, "kaynak": "Temel kalite + değerleme", "puan": v.get("puan"), "fiyat": v.get("fiyat"), "giris": v.get("fiyat"),
                      "sigma": sigma(v), "skor": skor, "hedef": None,
                      "neden": (f"sağlık {str(round(t.get('Sağlık skoru') or 0, 1)).replace('.', ',')}/5 · potansiyel %{(t.get('Potansiyel') or 0) * 100:.0f} · fırsat skoru {t.get('Fırsat skoru') or 0:.0f}"
                                if p in ("bist", "abd") else f"temel skor {str(round(t.get('Skor') or 0, 1)).replace('.', ',')}/5 · model değere göre %{(t.get('Potansiyel') or 0) * 100:.0f}")})
    if ad.get("emtia") and max(x["skor"] for x in ad["emtia"]) < 0.55 and not KAPSAM["pz"]: sinif["emtia"] *= 0.5   # emtia temeli zayıf: payı yarıya
    n = {"bist": 10, "abd": 10, "emtia": 3, "kripto": 5} if KAPSAM["pz"] else {"bist": 6, "abd": 6, "emtia": 2, "kripto": 2}; sec = []
    for p, L in ad.items():
        L = sorted(L, key=lambda x: -x["skor"])[:n[p]]
        try:
            h_ = hrp(L) if len(L) > 2 else None
            if h_ is not None or YONTEM["son"] != "hrp": YONTEM["son"] = "hrp" if h_ is not None else "erc"   # bir sınıfta HRP çalıştıysa o yazılır
            w0 = (h_ or erc([max(0.005, x["sigma"]) for x in L], korelasyon(L))) if len(L) > 1 else [1.0]
        except Exception:
            w0 = [1 / len(L)] * len(L)
        for x, w_ in zip(L, w0): x["agirlik"] = round(sinif[p] * float(w_), 4); x["stop"] = None
        sec += L
    return sec


# ------------------------------------------------------------------ FiboAyna model portföyleri (yalnız FiboAyna verisiyle)
# Ekibin kendi puanlaması (kullanıcının Pine kodundaki tarama/puan sistemi KULLANILMAZ): FiboAyna çiziminin ürettiği yapı bilgisi
# (Boğa Çizgisi, 5-8-14 bulutu, günlük/haftalık/aylık VIDYA tabloları, formasyon kırılımı) ve ekibin sınamadan geçirdiği FiboAyna
# sinyalleri. Ufka göre ağırlık: kısa ufukta sinyal ve günlük yapı, uzun ufukta haftalık/aylık VIDYA dizilimi ve Boğa.
FIBO_AGIRLIK = {   # sinyal, ho_g, ho_h, ho_a, boga, bulut, formasyon
    "gunluk": (0.45, 0.20, 0.00, 0.00, 0.05, 0.15, 0.15),
    "haftalik": (0.30, 0.10, 0.30, 0.00, 0.15, 0.00, 0.15),
    "aylik": (0.10, 0.00, 0.20, 0.35, 0.20, 0.00, 0.15),
    "yillik": (0.00, 0.00, 0.15, 0.50, 0.25, 0.00, 0.10),
}
FIBO_N = {"gunluk": 8, "haftalik": 10, "aylik": 10, "yillik": 10}
FIBO_TAZE = {"gunluk": 2, "haftalik": 5, "aylik": 10, "yillik": 20}
FIBO_UFUK_GUN = {"gunluk": 3, "haftalik": 10, "aylik": 21, "yillik": 120}


def _ho_ust(f, L):
    L = [x for x in (L or []) if x]
    return sum(1 for x in L if f > x) / len(L) if L else None


def fibo_skor(v, ad):
    """FiboAyna varlık kaydı → (skor 0-1, en iyi AL sinyali, açıklama parçaları)."""
    f = v.get("f")
    if not f: return None, None, []
    w = FIBO_AGIRLIK[ad]; ho = v.get("ho") or {}
    sin = [s for s in v.get("sin") or [] if s.get("yon", "al") == "al" and (s.get("puan") or 0) >= 65 and not s.get("askida")
           and s.get("gun", 99) <= FIBO_TAZE[ad]]
    s_ = max(sin, key=lambda s: s["puan"], default=None)
    z = (s_ or {}).get("zm") or {}
    sinyal = 0.0 if not s_ else min(1.0, s_["puan"] / 100 + 0.5 * ((z.get("hedef") or 0) - (z.get("stop") or 0)))
    hg, hh, ha = _ho_ust(f, ho.get("g")), _ho_ust(f, ho.get("h")), _ho_ust(f, ho.get("a"))
    boga = 1.0 if v.get("boga") and f > v["boga"] else 0.0
    bl = [x for x in v.get("bulut") or [] if x]
    bulut = (1.0 if bl and f > max(bl) else 0.5 if bl and f > min(bl) else 0.0) * (1.0 if v.get("bd") == "yukari" else 0.7)
    fm = v.get("fm") or {}; ih = (fm.get("ihtimal") or 0) / 100
    form = (ih if fm.get("yukselis") and fm.get("kirik") and not fm.get("basarisiz") and not fm.get("hedef_gecti")
            else 0.3 * ih if fm.get("yukselis") and not fm.get("basarisiz") else 0.0)
    par = [sinyal, hg or 0, hh or 0, ha or 0, boga, bulut, form]
    skor = sum(a * b for a, b in zip(w, par))
    acik = []
    if s_: acik.append(f"sinyal puanı {s_['puan']:.0f}")
    for et, x, ag in (("günlük VIDYA", hg, w[1]), ("haftalık VIDYA", hh, w[2]), ("aylık VIDYA", ha, w[3])):
        if ag and x is not None: acik.append(f"{et} üstünde {round(x * 9)}/9")
    if w[4]: acik.append("Boğa üstünde" if boga else "Boğa altında")
    if w[5] and bl: acik.append("bulut üstünde" if bulut >= 0.7 else "bulut içinde" if bulut > 0 else "bulut altında")
    if form: acik.append(f"{fm.get('ad', 'formasyon')} %{fm.get('ihtimal') or 0:.0f}")
    return skor, s_, acik


def kur_fibo(ad, D):
    ad_ = []
    for (p, kod), v in (D.get("fibo_var") or {}).items():
        if not kapsamda(p) or kod in ENDEKS.values(): continue
        k = kv(D, p, kod)
        if not k or not k.get("fiyat"): continue
        if p == "kripto" and not uygun(p, kod, tv(D, p, kod)): continue
        skor, s_, acik = fibo_skor(v, ad)
        if skor is None: continue
        if ad == "gunluk" and not s_ and skor < 0.35: continue        # kısa ufukta yapı da zayıfsa aday değil
        f = k["fiyat"]; sg = sigma(k)
        st_ = (s_ or {}).get("stop") or v.get("stop")
        if not st_ or st_ >= f: st_ = f * (1 - 2 * sg * math.sqrt(FIBO_UFUK_GUN[ad]))
        ad_.append({"pz": p, "kod": kod, "kaynak": "FiboAyna · " + ("sinyal" if s_ else "yapı"), "puan": round(skor * 100, 1), "fiyat": f,
                    "giris": f, "stop": round(st_, 6), "hedef": (s_ or {}).get("hedef"), "sigma": sg, "risk": max(0.005, (f - st_) / f),
                    "skor": skor, "neden": "FiboAyna puanı " + f"{skor * 100:.0f} · " + " · ".join(acik)})
    sec = _secim(ad_, FIBO_N[ad], FIBO_N[ad] if KAPSAM["pz"] else 4)
    if ad == "yillik":
        for a in sec: a["stop"] = None
        return _agirlik(sec, "sigma", 0.2, D)
    return _agirlik(sec, "risk" if ad == "gunluk" else "sigma", 0.25 if ad == "gunluk" else 0.2, D, "hrp" if ad == "aylik" else "erc")


# ------------------------------------------------------------------ ekip notları
def ekip(ad, sec, D, onceki_sonuc):
    w = {}
    for a in sec: w[a["pz"]] = w.get(a["pz"], 0) + a["agirlik"]
    nakit = max(0.0, 1 - sum(w.values()))
    vol = _vol(sec, D) if sec else 0
    en_kotu = sum(a["agirlik"] * max(0.0, (a["fiyat"] - a["stop"]) / a["fiyat"]) for a in sec if a.get("stop") and a.get("fiyat"))
    rj = {p: (D["rejim"].get(p) or {}).get("durum_ad") for p in ("bist", "abd")}
    R = {
        "Yatırım araştırmacısı": [f"{UFUK[ad][0]} ufukta {len(sec)} varlık seçildi: " + ", ".join(f"{PZ_AD[p]} %{v * 100:.0f}" for p, v in sorted(w.items(), key=lambda x: -x[1]))
                                  + f", nakit %{nakit * 100:.0f}.", "Tez: " + {"gunluk": "taze ve puanı yüksek sinyallerin kısa vadeli hareketi.",
                                                                                "haftalik": "sinyali teknik ve temelle teyit edilen trendler.",
                                                                                "aylik": "teknik görünümü ve temeli birlikte güçlü varlıklar.",
                                                                                "yillik": "kaliteli, makul fiyatlı şirketler ve değerlemesi cazip varlık sınıfları."}[ad]],
        "Finansal analist": [f"Seçimde kullanılan ağırlıklar: " + {"gunluk": "sinyal puanı + 10.000 senaryoluk olasılık + beklenen R.",
                                                                   "haftalik": "sinyal %50 · teknik %30 · temel %20.",
                                                                   "aylik": "teknik %35 · temel %35 · momentum %15 · sinyal %15.",
                                                                   "yillik": "sağlık %40 · potansiyel %30 · fırsat skoru %30 (hisse); temel skor + model değer (kripto, emtia)."}[ad]],
        "İstatistikçi": [f"Sinyaller yalnız ekibin sınamasını geçen stratejilerden (puan ≥ 65) alınır; geçmiş başarı kesinlik değildir.",
                         "Model portföylerin kendi sonucu aşağıda dönem dönem ölçülür; az dönemle yapılan değerlendirme yanıltıcı olabilir."],
        "Test sonuçları analisti": ([f"Bir önceki {UFUK[ad][0].lower()} portföy: %{onceki_sonuc['getiri'] * 100:+.1f} (kıyas %{onceki_sonuc['kiyas'] * 100:+.1f})."]
                                    if onceki_sonuc else ["Bu ufukta henüz kapanmış portföy yok; ilk sonuç dönem sonunda görünecek."]),
        "Risk yöneticisi": [f"Tahmini yıllık oynaklık %{vol * 100:.0f} (gerçek korelasyonlarla); tek varlık en çok %{max([a['agirlik'] for a in sec] or [0]) * 100:.0f}."
                            + (f" Tüm stoplar gelirse portföy kaybı ≈ %{en_kotu * 100:.1f}." if en_kotu else "")
                            + ((lambda c: f" Geçmiş bir yılda en kötü %5 günlerin ortalama kaybı (CVaR) ≈ %{c * 100:.1f}." if c else "")(cvar(sec)) if sec else ""),
                            "Piyasa rejimi: " + ", ".join(f"{PZ_AD[p]} {v}" for p, v in rj.items() if v) + "; düşüşteki piyasanın payı otomatik azaltılır, kalan nakitte bekler."],
        "Gerçeklik denetçisi": [], "Strateji mühendisi": [],
    }
    if KAPSAM.get("fibo"):
        w_ = FIBO_AGIRLIK[ad]; ad_w = ("sinyal", "günlük VIDYA", "haftalık VIDYA", "aylık VIDYA", "Boğa Çizgisi", "5-8-14 bulutu", "formasyon kırılımı")
        R["Yatırım araştırmacısı"][1] = "Tez: yalnız FiboAyna — çizimin yapısı (Boğa, bulut, VIDYA tabloları, formasyon) ve ekibin sınadığı FiboAyna sinyalleri."
        R["Finansal analist"] = ["FiboAyna puanı ağırlıkları: " + " · ".join(f"{a} %{x * 100:.0f}" for a, x in zip(ad_w, w_) if x) + ".",
                                 "Bu puan ekibin kendi puanıdır (kullanıcının Pine kodundaki tarama/puan sistemi kullanılmaz); başarısı aşağıdaki "
                                 "dönem sonuçları ve sanal işlem hesaplarıyla ölçülür, sınamayı geçmezse ağırlıklar değiştirilir."]
    try:   # faktör rejimi: hangi yatırım tarzı kazandırıyor (yalnız bilgi; ağırlığa sınamadan geçmeden girmez)
        FK = D.get("faktor") or {}
        b_ = "gelisen" if KAPSAM.get("pz") == "bist" else "abd"
        if (FK.get(b_) or {}).get("cumle"):
            R["Yatırım araştırmacısı"].append(("Gelişen piyasalarda " if b_ == "gelisen" else "ABD'de ") + FK[b_]["cumle"][0].lower() + FK[b_]["cumle"][1:]
                                             + " (Kenneth French faktörleri; ağırlığa sınamadan geçmeden katılmaz.)")
    except Exception:
        pass
    if KAPSAM["pz"]:
        R["Risk yöneticisi"].append(f"Yalnız {PZ_AD[KAPSAM['pz']]} portföyü: piyasa koşulu zayıf olsa da ekip en iyi {len(sec)} varlığı seçti; "
                                    f"en az %{KAPSAM['taban'] * 100:.0f} yatırımda kalır. Tamamını yatırmak istersen 'nakitsiz ağırlık' sütununu kullan.")
    if nakit > 0.5: R["Gerçeklik denetçisi"].append(f"Nakit %{nakit * 100:.0f}: piyasa koşulları zayıf ya da yeterli güçlü sinyal yok; zorla yatırım yapılmadı.")
    if any(v > 0.6 for v in w.values()): R["Gerçeklik denetçisi"].append("Tek piyasaya yoğunlaşma yüksek; o piyasadaki ortak düşüş tüm portföyü etkiler.")
    if not R["Gerçeklik denetçisi"]: R["Gerçeklik denetçisi"].append("Belirgin çelişki yok; yine de model portföy öneridir, yatırım tavsiyesi değildir.")
    kay = {}
    for a in sec: kay[a["kaynak"].split(" · ")[0]] = kay.get(a["kaynak"].split(" · ")[0], 0) + 1
    R["Strateji mühendisi"].append("Kaynaklar: " + ", ".join(f"{k} ({v})" for k, v in kay.items()) + ". Ağırlık yöntemi: "
                                   + (("sınıf payı + sınıf içinde " if ad == "yillik" and not KAPSAM["pz"] else "")
                                    + ("hiyerarşik risk paritesi (Riskfolio-Lib; korelasyon kümeleri)" + ("; 2-3 varlıklı sınıflarda eşit risk katkısı" if ad == "yillik" and not KAPSAM["pz"] else "") if YONTEM["son"] == "hrp"
                                       else "stop mesafesi ve gerçek korelasyonla eşit risk katkısı" if ad == "gunluk" else "oynaklık ve gerçek korelasyonla eşit risk katkısı")) + ".")
    return [{"rol": k, "bulgular": v} for k, v in R.items()], round(nakit, 4), round(vol, 4)


# ------------------------------------------------------------------ performans
def fiyat_tl(D, p, kod):
    v = kv(D, p, kod)
    if not v or not v.get("fiyat"): return None
    return v["fiyat"] * (D["usdtry"] if usd_mu(p, v) and D["usdtry"] else 1.0)


def deger(D, P):
    """Portföyün kuruluştan bu yana TL getirisi ve aynı piyasa ağırlıklarıyla endeks kıyası."""
    g = k = 0.0
    for x in P["pozisyonlar"]:
        f = fiyat_tl(D, x["pz"], x["kod"])
        if f and x.get("giris_tl"): x["son_tl"] = f; x["getiri"] = round(f / x["giris_tl"] - 1, 4)
        g += x["agirlik"] * (x.get("getiri") or 0.0)
    for p, w in P.get("piyasa", {}).items():
        e0 = P.get("endeks0", {}).get(p); e1 = fiyat_tl(D, p, ENDEKS[p])
        if e0 and e1: k += w * (e1 / e0 - 1)
    return round(g, 4), round(k, 4)


def kur(ad, D, onceki):
    YONTEM["son"] = None
    sec = kur_fibo(ad, D) if KAPSAM.get("fibo") else {"gunluk": kur_gunluk, "haftalik": kur_haftalik, "aylik": kur_aylik, "yillik": kur_yillik}[ad](D)
    gecmis = (onceki or {}).get("gecmis", [])
    notlar, nakit, vol = ekip(ad, [a for a in sec if a["agirlik"]], D, gecmis[-1] if gecmis else None)
    izle = [{"pz": a["pz"], "kod": a["kod"], "neden": a["neden"] + f" · {PZ_AD[a['pz']]} piyasa rejimi nedeniyle şimdilik pay verilmedi"} for a in sec if not a["agirlik"]]
    sec = [a for a in sec if a["agirlik"]]
    poz = []
    for a in sec:
        v = kv(D, a["pz"], a["kod"]) or {}
        poz.append({"pz": a["pz"], "kod": a["kod"], "ad": v.get("ad", a["kod"]), "agirlik": a["agirlik"], "kaynak": a["kaynak"], "neden": a["neden"],
                    "giris": a.get("giris") or v.get("fiyat"), "stop": a.get("stop"), "hedef": a.get("hedef"), "para": v.get("para", ""),
                    "giris_tl": fiyat_tl(D, a["pz"], a["kod"])})
    piyasa = {}
    for x in poz: piyasa[x["pz"]] = round(piyasa.get(x["pz"], 0) + x["agirlik"], 4)
    simdi = dt.datetime.now(TSI)
    return {"ufuk": ad, "ad": UFUK[ad][0], "kurulus": simdi.isoformat(timespec="minutes"), "pozisyonlar": poz, "piyasa": piyasa, "nakit": nakit,
            "vol": vol, "ekip": notlar, "izleme": izle, "endeks0": {p: fiyat_tl(D, p, ENDEKS[p]) for p in piyasa}, "usdtry0": D["usdtry"]}


def yenile_mi(ad, P, simdi):
    """Liste, kurulduğu akşamın ERTESİ gününün dönemine aittir. Yeni dönemin listesi bir önceki akşam (20:40) kurulur ki
    sabah piyasa açılmadan hazır olsun: haftalık pazar akşamı, aylık ayın son günü, yıllık 31 Aralık akşamı."""
    if not P or not P.get("kurulus"): return True
    k = dt.datetime.fromisoformat(P["kurulus"]).date(); b = simdi.date()
    if ad == "gunluk": return b > k
    k1, b1 = k + dt.timedelta(days=1), b + dt.timedelta(days=1)
    if ad == "haftalik": return b1.isocalendar()[:2] != k1.isocalendar()[:2]
    if ad == "aylik": return (b1.year, b1.month) != (k1.year, k1.month)
    return b1.year != k1.year


PAZARLAR = ("karma", "bist", "abd", "kripto", "emtia")
PAZAR_AD = {"karma": "Karma", "bist": "BIST", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia"}


def calistir(cikti):
    D = veri(); simdi = dt.datetime.now(TSI)
    os.makedirs(os.path.join(cikti, "model"), exist_ok=True)
    for pazar in PAZARLAR:
        for ad in UFUK:
            KAPSAM["pz"] = None if pazar == "karma" else pazar
            KAPSAM["taban"] = 0.0 if pazar == "karma" else TABAN[ad]
            dosya = f"{ad}.json" if pazar == "karma" else f"{ad}_{pazar}.json"
            try:
                tek(cikti, D, simdi, ad, pazar, dosya)
            except Exception as x:
                import traceback; traceback.print_exc(); print("model kurulamadı:", pazar, ad, x)
    # FiboAyna model portföyleri: her piyasa × ufuk ayrı (model/fibo_<ufuk>_<piyasa>.json)
    KAPSAM["fibo"] = True
    for pazar in ("bist", "abd", "kripto", "emtia"):
        for ad in UFUK:
            KAPSAM["pz"] = pazar; KAPSAM["taban"] = TABAN[ad]
            try:
                tek(cikti, D, simdi, ad, pazar, f"fibo_{ad}_{pazar}.json")
            except Exception as x:
                import traceback; traceback.print_exc(); print("FiboAyna modeli kurulamadı:", pazar, ad, x)
    KAPSAM["pz"] = None; KAPSAM["taban"] = 0.0; KAPSAM["fibo"] = False


def tek(cikti, D, simdi, ad, pazar, dosya):
    onceki = al(f"model/{dosya}") or {}
    P = onceki.get("aktif")
    gecmis = onceki.get("gecmis", [])
    if P:
        P["getiri"], P["kiyas"] = deger(D, P); P["olcum"] = simdi.isoformat(timespec="minutes")
        sy = [x for x in P.get("seyir", []) if x[0] != simdi.date().isoformat()]
        P["seyir"] = (sy + [[simdi.date().isoformat(), P["getiri"], P["kiyas"]]])[-400:]
    ayni_gun = P and os.environ.get("MODEL_YENIDEN") and P.get("kurulus", "")[:10] == simdi.date().isoformat()
    if ayni_gun or yenile_mi(ad, P, simdi):
        if P and P.get("pozisyonlar") is not None and not ayni_gun:      # dönemi kapat, sonucunu sakla
            gecmis.append({"kurulus": P["kurulus"], "kapanis": simdi.isoformat(timespec="minutes"), "getiri": P.get("getiri", 0.0),
                           "kiyas": P.get("kiyas", 0.0), "adet": len(P["pozisyonlar"]), "nakit": P.get("nakit"), "seyir": P.get("seyir", [])[-60:],
                           "en_iyi": max(P["pozisyonlar"], key=lambda x: x.get("getiri") or -9, default={}).get("kod"),
                           "en_kotu": min(P["pozisyonlar"], key=lambda x: x.get("getiri") or 9, default={}).get("kod"),
                           # rapor arşivi için dönemin tam listesi: varlık, ağırlık, giriş / son fiyat (TL), getiri
                           "pozisyonlar": [{k: x.get(k) for k in ("kod", "ad", "pz", "agirlik", "giris", "giris_tl", "son_tl", "getiri", "neden")} for x in P["pozisyonlar"]]})
        P = kur(ad, D, {"gecmis": gecmis}); P["getiri"], P["kiyas"] = 0.0, 0.0; P["olcum"] = P["kurulus"]
        P["seyir"] = [[simdi.date().isoformat(), 0.0, 0.0]]; P["pazar"] = pazar
        yat = sum(x["agirlik"] for x in P["pozisyonlar"]) or 1
        for x in P["pozisyonlar"]: x["tam_agirlik"] = round(x["agirlik"] / yat, 4)   # nakitsiz (tamamı yatırılırsa) ağırlık
    gecmis = gecmis[-400:]
    top = {"donem": len(gecmis), "toplam": None, "kiyas_toplam": None, "yenen": None}
    if gecmis:
        t = k = 1.0
        for x in gecmis: t *= 1 + x["getiri"]; k *= 1 + x["kiyas"]
        top = {"donem": len(gecmis), "toplam": round(t - 1, 4), "kiyas_toplam": round(k - 1, 4),
               "yenen": round(sum(1 for x in gecmis if x["getiri"] > x["kiyas"]) / len(gecmis), 3)}
    json.dump({"zaman": simdi.isoformat(timespec="minutes"), "pazar": pazar, "aktif": P, "gecmis": gecmis, "ozet": top},
              open(os.path.join(cikti, "model", dosya), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=float)
    print(pazar, ad, len(P["pozisyonlar"]), "pozisyon, nakit", P["nakit"], "getiri", P.get("getiri"), "dönem", len(gecmis))


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
