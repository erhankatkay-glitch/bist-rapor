"""Hızlı uygulama için temel analiz özetleri: temel/<bist|abd>.json = {zaman, pz, satirlar: {kod: özet satırı}}.

Tam uygulamanın "Hisse" sekmesindeki değerleme / finansal sağlık hesabının toplu (hafif) hâli: bist_rapor.tara — adil değer ve
potansiyel, sağlık skoru, F/K, PD/DD, ROE, temettü, büyüme modeli, para akışı, yabancı payı, fırsat skoru ve gerekçesi.
BIST: tüm hisseler (kapanış taraması evreni). ABD: en likit ilk 300 hisse. Her gece çalışır (temel.yml); bilançolar seyrek değişir.
Kullanım: python temel.py <cikti> <bist|abd>
"""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ABD_ADET = 300


def _temiz(v):
    if isinstance(v, (float, np.floating)):
        return None if not math.isfinite(float(v)) else round(float(v), 6)
    if isinstance(v, (np.integer,)): return int(v)
    if isinstance(v, (dt.date, dt.datetime)): return str(v)[:10]
    return v


def _sabirli(fn, deneme=6):
    """Yahoo hız sınırı (Too Many Requests / 401 crumb) gelince bekleyip yeniden dener; tek tarama korunur (emsaller doğru kalır)."""
    import random
    import threading
    import time
    kilit = threading.Lock()
    durum = {"bekle": 0.0}

    def sar(k, **kw):
        for i in range(deneme):
            dur = durum["bekle"] - time.time()
            if dur > 0: time.sleep(dur)
            try:
                return fn(k, **kw)
            except Exception as x:
                m = str(x)
                if i == deneme - 1 or not any(t in m for t in ("Too Many", "Rate limit", "Crumb", "401", "429")):
                    raise
                with kilit:   # tüm iş parçacıkları birlikte bekler (artan süre)
                    durum["bekle"] = max(durum["bekle"], time.time() + 20 * (i + 1) + random.uniform(0, 5))
    return sar



# Bilanço kartları için çeyreklik seriler (İş Yatırım / Yahoo; veri_cek'in yfinance biçimli tabloları)
BIL_GEL = {"ciro": ("Total Revenue", "Operating Revenue"), "brut": ("Gross Profit",), "favok": ("EBITDA", "Normalized EBITDA"),
           "faal": ("Operating Income",), "net": ("Net Income Common Stockholders", "Net Income")}
BIL_BIL = {"varlik": ("Total Assets",), "ozk": ("Stockholders Equity", "Common Stock Equity"), "borc": ("Total Debt",),
           "nakit": ("Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments")}
BILANCO = {}


def bilanco_seri(dd, n=12):
    """→ {"d": [dönem tarihleri, eskiden yeniye], "ciro": [...], ...} (en çok n çeyrek). Eksik kalem None."""
    def tablo(ad):
        t = dd.get(ad)
        return t if isinstance(t, pd.DataFrame) and not t.empty else None
    g, b = tablo("q_gelir"), tablo("q_bilanco")
    if g is None: return None
    kol = sorted(g.columns)[-n:]
    out = {"d": [str(c)[:10] for c in kol]}
    for k, adlar in BIL_GEL.items():
        ad = next((a for a in adlar if a in g.index), None)
        out[k] = [_temiz(pd.to_numeric(g.loc[ad, c], errors="coerce")) if ad else None for c in kol]
    for k, adlar in BIL_BIL.items():
        ad = next((a for a in adlar if b is not None and a in b.index), None)
        out[k] = [_temiz(pd.to_numeric(b.loc[ad, c], errors="coerce")) if ad and c in b.columns else None for c in kol]
    return out if any(v is not None for v in out["ciro"] + out["net"]) else None


def _kaydeden(fn):
    def sar(k, **kw):
        dd = fn(k, **kw)
        try:
            s_ = bilanco_seri(dd)
            if s_: BILANCO[k] = s_
        except Exception:
            pass
        return dd
    return sar

def besinci_soru_emsal(out):
    """Beş sorunun 5.'si (ucuz mu, pahalı mı?) tarama içinde emsal istatistiği çıkmadıysa (ör. ABD): aynı taramadaki aynı sektörün
    (en az 5 şirket) medyan F/K, PD/DD ve FD/Satış'ına göre doldurulur. Adil değer kullanılmaz."""
    import statistics as st
    grup = {}
    for r in out.values(): grup.setdefault(r.get("Sektör") or "Diğer", []).append(r)
    med = {}
    for s, L in grup.items():
        for k, lo, hi in (("F/K", 0, 80), ("PD/DD", 0, 30), ("FD/Satış", 0, 40)):
            v = [x[k] for x in L if isinstance(x.get(k), (int, float)) and lo < x[k] < hi]
            if len(v) >= 5: med[(s, k)] = st.median(v)
    tr = lambda x: f"{x:,.1f}x".replace(",", "X").replace(".", ",").replace("X", ".")
    for r in out.values():
        B = r.get("Beş soru") or []
        q = next((x for x in B if x.get("s", "").startswith("Ucuz") and x.get("c") == "Veri yok"), None)
        if not q: continue
        oran, parca = [], []
        for k in ("F/K", "PD/DD", "FD/Satış"):
            v, e = r.get(k), med.get((r.get("Sektör") or "Diğer", k))
            if isinstance(v, (int, float)) and v > 0 and e: oran.append(v / e); parca.append(f"{k} {tr(v)} (sektör {tr(e)})")
        if not oran: continue
        o = sorted(oran)[len(oran) // 2]; a = ", ".join(parca)
        q.update({"c": "Ucuz", "r": "iyi", "a": a + " — sektörden iskontolu"} if o < 0.8 else {"c": "Pahalı", "r": "kotu", "a": a + " — sektöre göre primli"} if o > 1.25
                 else {"c": "Makul", "r": "orta", "a": a + " — sektöre yakın"})


def main(klasor, pz):
    if pz in ("kripto", "emtia"):          # bilançosuz varlıklar: arz/likidite, türev, vade eğrisi, COT (temel_varlik.py)
        import temel_varlik as TV
        return (TV.kripto if pz == "kripto" else TV.emtia)(klasor)
    import bist_rapor as br
    import teknik_bulten as TB
    kodlar = TB.evren(pz)
    if pz == "abd":
        kodlar = kodlar[:ABD_ADET]                       # evren likiditeye göre sıralı
        br.baglam("AAPL.US")
    else:
        br.baglam("THYAO")
    print(pz, len(kodlar), "hisse taranıyor…")
    satirlar, hatalar = br.tara(kodlar, veri_fn=_kaydeden(_sabirli(br.veri_cek)), isci=3 if pz == "bist" else 6)
    if hatalar:
        import collections
        print("hata nedenleri:", collections.Counter(str(v)[:70] for v in hatalar.values()).most_common(6))
    out = {}
    for r in satirlar:
        kod = str(r.get("Kod"))
        if pz == "abd" and not kod.endswith(".US"): kod += ".US"
        out[kod] = {k: _temiz(v) for k, v in r.items() if not str(k).startswith("_")}
    besinci_soru_emsal(out)
    os.makedirs(os.path.join(klasor, "temel"), exist_ok=True)
    with open(os.path.join(klasor, "temel", f"{pz}.json"), "w", encoding="utf-8") as f:
        json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "pz": pz, "satirlar": out,
                   "hata": len(hatalar)}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Temel ({pz}): {len(out)} hisse, {len(hatalar)} hata")
    try:   # bilanço kartları: çeyreklik satış, kâr, marj, borç, özkaynak serileri (temel/bilanco_<pz>.json)
        B = {(k + ".US" if pz == "abd" and not str(k).endswith(".US") else k): v for k, v in BILANCO.items()}
        json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "pz": pz, "sirketler": B},
                  open(os.path.join(klasor, "temel", f"bilanco_{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print(f"Bilanço serileri: {len(B)} şirket")
    except Exception as x:
        print("bilanço serileri yazılamadı:", x, file=sys.stderr)
    if pz == "bist":
        try: bebek(klasor, satirlar)
        except Exception as x: print("Bebek listesi üretilemedi:", x, file=sys.stderr)


def bebek(klasor, satirlar):
    """Tam uygulamanın Bebek sekmesi (resmi XHARZ bebekleri, genç ve küçük şirketler) + derin analiz (bebek skoru), hazır hesaplanmış.
    Derin analiz için yukarıdaki temel taramanın satırları kullanılır (aynı hesap)."""
    import copy
    import bist_borsa as BB
    import bist_evren as EV
    df, harz, not_ = EV.bist_listesi()
    ilk = EV.ilk_islemler(list(df["Kod"]))
    try: resmi_ilk = BB.ilk_islem()
    except Exception: resmi_ilk = {}
    by = {str(r.get("Kod")): r for r in satirlar}
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "evren": len(df), "not": not_, "modlar": {}}
    for mod in ("resmi", "genc", "kucuk"):
        liste, resmi = EV.bebekler(df, ilk if mod != "kucuk" else {}, set(harz), resmi_ilk=resmi_ilk, mod=mod)
        derin = [copy.deepcopy(by[x["Kod"]]) for x in liste[:150] if x["Kod"] in by]
        derin = EV.bebek_skoru(derin)
        ek = {x["Kod"]: x for x in liste}
        for x in derin:
            x.update({k: v for k, v in ek.get(x["Kod"], {}).items() if k not in x})
            x["Risk notu"] = EV.risk_notlari(x)
        temiz = lambda d: {k: _temiz(v) for k, v in d.items() if not str(k).startswith("_")}
        out["modlar"][mod] = {"resmi": bool(resmi), "liste": [temiz(x) for x in liste],
                              "derin": sorted([temiz(x) for x in derin], key=lambda x: -(x.get("Bebek skoru") or -1))}
        print(f"Bebek ({mod}): {len(liste)} şirket, {len(derin)} derin")
    with open(os.path.join(klasor, "temel", "bebek.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"), default=str)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "bist")
