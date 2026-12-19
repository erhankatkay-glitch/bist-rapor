"""SÜRE SINIRI TESTİ — klasik botlar + EMA–JMA (19.12.2026, kullanıcı: "niye bu kadar uzun tutuyor"; FiboAyna'nınki şifreli modülde).
Giriş ve çıkış kuralları AYNI; yalnız "en çok N gün tut, sinyal çıkmazsa N. günün ertesi açılışında kapat" eklenerek karşılaştırılır.
N ∈ {10, 20, 30, 60, sınırsız}. Ölçüt: işlem başı ort. getiri, haftaya kümeli t, ort. tutma günü ve GÜNLÜK getiri (sermaye verimi:
erken çıkış sermayeyi yeni sinyale açar). Süre sınırı ancak iki yarıda da günlük verimi VE toplam getiriyi bozmadan artırıyorsa önerilir.
Testi geçen (karar haritasında 'geçti') kurallar, temizlenmiş veri (BIST), o tarihteki evren (kripto). Çıktı: degerlendirme/sure_testi.json."""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

SURE = (10, 20, 30, 60, None)


def log(*a): print(*a, flush=True)


def islemler_sureli(d, sin, maks=None, yon_mod="uzun"):
    """strateji_test.islemler ile aynı; maks gün dolunca (çıkış sinyali gelmediyse) maks. mumun ertesi açılışında kapanır."""
    o = d["Open"].to_numpy(float); out = []; acik = None; gy = 1 if yon_mod == "uzun" else -1
    S = {i: y for i, y in sin}; n = len(o)
    for i in range(120, n - 1):
        y = S.get(i)
        if acik is None:
            if y == gy: acik = i + 1
            continue
        tut = i + 1 - acik
        if y == -gy or (maks is not None and tut >= maks):
            g, c = o[acik], o[i + 1]
            if g > 0 and c > 0: out.append({"gi": acik, "ci": i + 1, "r": (c / g - 1) * gy, "t": d.index[acik], "gun": i + 1 - acik})
            acik = None   # süre çıkışından sonra yeni giriş için YENİ bir giriş sinyali beklenir
    return out


def ozet(L, mal):
    if len(L) < 30: return {"n": len(L)}
    r = np.array([x["r"] - mal for x in L]); g = np.array([x["gun"] for x in L], float)
    hf = pd.Series(r).groupby(pd.DatetimeIndex([x["t"] for x in L]).to_period("W")).mean()
    t = float(hf.mean() / (hf.std(ddof=1) / math.sqrt(len(hf)))) if len(hf) > 2 and hf.std() > 0 else 0.0
    T = pd.DatetimeIndex([x["t"] for x in L]); orta = T.sort_values()[len(T) // 2]
    ilk, ikinci = T < orta, T >= orta
    gv = lambda m: float(r[m].sum() / max(g[m].sum(), 1))
    return {"n": len(L), "ort": round(float(r.mean()), 4), "t_hafta": round(t, 2), "ort_gun": round(float(g.mean()), 1),
            "gunluk_verim": round(float(r.sum() / g.sum()), 5), "gunluk_ilk": round(gv(ilk), 5), "gunluk_ikinci": round(gv(ikinci), 5),
            "toplam": round(float(r.sum()), 2)}


def calistir(cikti):
    import firsat_fabrika as FF, strateji_test as ST, veri_temizle as VT
    al = __import__("oto_sanal")._al
    K6 = (al("degerlendirme/klasik6.json") or {}).get("sonuc", []); EJ = (al("degerlendirme/ema_jma.json") or {}).get("sonuc", [])
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "aciklama": __doc__, "sonuc": []}
    for pz in ("bist", "abd", "kripto", "emtia"):
        kur = [s["strateji"] for s in K6 if s.get("pz") == pz and s.get("tf", "G") == "G" and s.get("yon", "uzun") == "uzun"
               and s.get("karar") == "geçti" and s["strateji"] != "k6_bosluk"]
        if any(s.get("pz") == pz and s.get("tf") == "G" and s.get("karar") == "geçti" for s in EJ): kur.append("ema_jma")
        if not kur: continue
        try:
            v = FF.veri(pz, "G", kripto_n=150) if pz == "kripto" else FF.veri(pz, "G"); V = VT.temizle(v[0] if isinstance(v, tuple) else v, pz)
        except Exception as ex: log("veri", pz, ex); continue
        V = {k: d.dropna(subset=["Open", "Close"]) for k, d in V.items() if d is not None and k not in ("XU100", "^GSPC")}
        EV = ST.tarihteki_evren(V, pencere=30) if pz == "kripto" else None
        mal = ST.MALIYET[pz]
        for st in kur:
            L = {s: [] for s in SURE}
            for k, d in V.items():
                if len(d) < 300: continue
                _, sin = ST.K6[st][0](d) if st in ST.K6 else ST.ema_jma_sinyal(d)
                for s in SURE:
                    for x in islemler_sureli(d, sin, s):
                        if EV is not None:
                            e_ = EV.get(k)
                            if e_ is None or x["gi"] >= len(e_) or not e_[x["gi"]]: continue
                        L[s].append(x)
            oz = {("sınırsız" if s is None else f"{s} gün"): ozet(L[s], mal) for s in SURE}
            temel = oz["sınırsız"]; en_iyi = None
            for ad, o in oz.items():
                if ad == "sınırsız" or "gunluk_verim" not in o or "gunluk_verim" not in temel: continue
                if (o["gunluk_ilk"] > temel["gunluk_ilk"] and o["gunluk_ikinci"] > temel["gunluk_ikinci"] and o["toplam"] >= 0.9 * temel["toplam"]
                        and o["t_hafta"] >= temel["t_hafta"] - 0.5):
                    if en_iyi is None or o["gunluk_verim"] > oz[en_iyi]["gunluk_verim"]: en_iyi = ad
            out["sonuc"].append({"pz": pz, "strateji": st, "sure": oz, "oneri": en_iyi or "sınırsız (süre sınırı iyileştirmedi)"})
            log("SÜRE", pz, st, {a: (o.get("n"), o.get("ort"), o.get("t_hafta"), o.get("ort_gun"), o.get("gunluk_verim")) for a, o in oz.items()}, "→", en_iyi)
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "sure_testi.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
