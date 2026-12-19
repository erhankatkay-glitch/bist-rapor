"""YAPISAL FAKTÖRLER — CANLI GÖLGE (19.12.2026): yapisal_test.py'de "ileri test" çıkan kesitsel momentum ve fonlama taşıma faktörleri
parasız, haftalık izlenir (pazar). Her hafta: geçen haftanın listeleri bugünkü fiyat + aradaki fonlamayla kapatılır (gerçekleşen getiri,
maliyet %0,1 × devir), bugünün verisiyle yeni listeler kurulur. Testtekiyle aynı tanım (yapisal_test: 21 gün getiri / 7 gün ortalama fonlama,
üçte birlik uzun–kısa, o tarihteki evren). Defter: yapisal/golge.json (son 260 hafta). Canlı sonuç sağlık karnesinde testle karşılaştırılır."""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd

import yapisal_test as Y


def log(*a): print(*a, flush=True)


def _oku(yol):
    for k in (os.environ.get("DURUM_KLON", "onceki"),):
        try: return json.load(open(os.path.join(k, yol), encoding="utf-8"))
        except Exception: pass
    return None


def calistir(cikti, adet=120):
    import firsat_fabrika as FF, strateji_test as ST, kv_masa_test as KT
    D = _oku("yapisal/golge.json") or {"hafta": [], "acik": {}}
    V, _ = FF.veri("kripto", "G", kripto_n=adet)
    V = {k: v for k, v in V.items() if v is not None and len(v) > 60}
    EV = ST.tarihteki_evren(V, pencere=30)
    def _ix(ix):
        ix = pd.DatetimeIndex(ix); return (ix.tz_convert("UTC").tz_localize(None) if ix.tz is not None else ix).normalize()
    C = pd.DataFrame({k: pd.Series(v["Close"].astype(float).to_numpy(), index=_ix(v.index))[lambda z: ~z.index.duplicated()] for k, v in V.items()}).sort_index()
    C = C[~C.index.duplicated()]
    bugun = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    C = C[C.index < bugun]                      # yalnız tamamlanmış günler
    son = C.index[-1]
    evrende = {k for k in V if len(EV[k]) and bool(EV[k][-1])}
    bas_ms = int((son - pd.Timedelta(days=40)).timestamp() * 1000); F = {}
    for k in C.columns:
        try:
            r = KT.fonlama_gecmis(k, bas_ms)
            if r is None: continue
            F[k] = pd.Series(np.asarray(r[1], float), index=pd.to_datetime(np.asarray(r[0], "int64"), unit="ms")).groupby(lambda x: x.normalize()).sum()
        except Exception: pass
    FON = pd.DataFrame(F).reindex(C.index)
    px = C.loc[son]
    # 1) geçen haftanın listelerini kapat
    for ad, a in list((D.get("acik") or {}).items()):
        t0 = pd.Timestamp(a["t"])
        f = FON[(FON.index > t0) & (FON.index <= son)].sum() if len(FON.columns) else pd.Series(dtype=float)
        def bacak(kodlar, yon):
            r = [(px.get(k) / p0 - 1) * yon + (-(f.get(k, 0.0) or 0.0) if yon > 0 else (f.get(k, 0.0) or 0.0)) for k, p0 in kodlar.items() if px.get(k) == px.get(k) and p0]
            return float(np.mean(r)) if r else 0.0
        net = (bacak(a["uzun"], 1) + bacak(a["kisa"], -1)) / 2 - a.get("devir", 1.0) * Y.MAL / 2
        D["hafta"].append({"ad": ad, "bas": a["t"], "bit": str(son.date()), "getiri": round(net, 5)})
    # 2) yeni listeler
    skorlar = {"momentum_3h": ((C / C.shift(21) - 1).loc[son], False), "fonlama_tasima": (FON.rolling(7, min_periods=5).mean().loc[son] if len(FON.columns) else None, True)}
    yeni = {}
    for ad, (s, ters) in skorlar.items():
        if s is None: continue
        s = s[[k for k in s.index if k in evrende]].dropna()
        if len(s) < 15: log(ad, "yetersiz evren", len(s)); continue
        k_ = max(3, int(len(s) * Y.KOL)); sira = s.sort_values().index
        ust, alt = list(sira[-k_:]), list(sira[:k_]); uzun, kisa = (alt, ust) if ters else (ust, alt)
        eski = (D.get("acik") or {}).get(ad) or {}
        w0 = {**{c: 1 / len(eski.get("uzun", {}) or [1]) for c in eski.get("uzun", {})}, **{c: -1 / len(eski.get("kisa", {}) or [1]) for c in eski.get("kisa", {})}}
        w = {**{c: 1 / len(uzun) for c in uzun}, **{c: -1 / len(kisa) for c in kisa}}
        devir = sum(abs(w.get(c, 0) - w0.get(c, 0)) for c in set(w) | set(w0))
        yeni[ad] = {"t": str(son.date()), "uzun": {k: float(px[k]) for k in uzun}, "kisa": {k: float(px[k]) for k in kisa}, "devir": round(devir, 3)}
    # birleşik (testte geçti, 19.12: t 3,47 · Sharpe 1,6 · DD −%9): iki faktörün aynı haftadaki getirilerinin eşit ağırlıklı ortalaması
    son_h = {h["ad"]: h for h in D["hafta"] if h.get("bit") == str(son.date()) and h["ad"] in ("momentum_3h", "fonlama_tasima")}
    if len(son_h) == 2: D["hafta"].append({"ad": "birlesik", "bas": min(h["bas"] for h in son_h.values()), "bit": str(son.date()),
                                          "getiri": round(sum(h["getiri"] for h in son_h.values()) / 2, 5)})
    D["acik"] = yeni; D["hafta"] = D["hafta"][-780:]
    oz = {}
    for ad in ("momentum_3h", "fonlama_tasima", "birlesik"):
        r = [h["getiri"] for h in D["hafta"] if h["ad"] == ad]
        if r: oz[ad] = {"hafta": len(r), "ort": round(float(np.mean(r)), 5), "toplam": round(float(np.prod([1 + x for x in r]) - 1), 4)}
    D["ozet"] = oz; D["zaman"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    os.makedirs(os.path.join(cikti, "yapisal"), exist_ok=True)
    json.dump(D, open(os.path.join(cikti, "yapisal", "golge.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("YAPISAL GÖLGE:", oz, {ad: (len(v["uzun"]), len(v["kisa"])) for ad, v in yeni.items()})


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
