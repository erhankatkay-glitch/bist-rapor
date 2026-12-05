# -*- coding: utf-8 -*-
"""MAKRO REJİM — ABD Merkez Bankası St. Louis şubesinin açık veri servisi FRED'den (anahtarsız CSV) finansal koşullar.

Bileşenler (artı = risk iştahı / piyasalar için olumlu):
  kredi   : yüksek getirili tahvil spread'i (BAMLH0A0HYM2) son 3 ayda daralıyorsa artı
  vix     : VIX bir yıllık medyanının altındaysa artı
  kosul   : Chicago Fed finansal koşullar endeksi (NFCI) gevşekse artı (haftalık, 1 hafta gecikmeli)
  dolar   : geniş dolar endeksi (DTWEXBGS) son 3 ayda zayıflıyorsa artı (gelişen piyasa, emtia, kripto için önemli)
  reel    : 10 yıllık reel faiz (DFII10) son 3 ayda düşüyorsa artı (altın ve kripto için önemli)
  egri    : 10y−2y getiri eğrisi (T10Y2Y) — yalnız bilgi
Yayın gecikmesi: günlük seriler 1 iş günü, haftalık seriler 7 gün kaydırılır (o gün gerçekten bilinen değer).
Piyasa başına önsel ağırlıklar aşağıda. Skor zaman serisidir (bir piyasadaki bütün varlıklar için aynı); uzman_egitim.py
geçmişte skorun endeksin sonraki 20/60 günlük getirisiyle ilişkisini iki yarıda ayrı ölçer; iki yarıda da artı değilse
makro uzmanına eklenmez (yalnız bilgi olarak gösterilir).
Canlı: python makro.py <cikti> → <cikti>/makro/ozet.json"""
import datetime as dt
import io
import json
import os
import sys

import numpy as np
import pandas as pd
import requests

SERI = {"BAMLH0A0HYM2": 1, "VIXCLS": 1, "NFCI": 7, "DTWEXBGS": 1, "DFII10": 1, "T10Y2Y": 1}
AGIRLIK = {"abd": {"kredi": 1, "vix": 1, "kosul": 1, "dolar": 0, "reel": 0.5},
           "bist": {"kredi": 0.7, "vix": 0.7, "kosul": 0.5, "dolar": 1, "reel": 0.3},
           "kripto": {"kredi": 0.7, "vix": 0.7, "kosul": 0.7, "dolar": 0.7, "reel": 1},
           "emtia": {"kredi": 0.5, "vix": 0.3, "kosul": 0.3, "dolar": 1, "reel": 1}}
AD = {"kredi": "kredi spread'i", "vix": "VIX", "kosul": "finansal koşullar (NFCI)", "dolar": "dolar endeksi", "reel": "uzun vadeli faiz"}


def fred(kod):
    r = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={kod}", timeout=15)
    r.raise_for_status()
    d = pd.read_csv(io.StringIO(r.text)); d.columns = ["tarih", "deger"]
    d["tarih"] = pd.to_datetime(d["tarih"]); d["deger"] = pd.to_numeric(d["deger"], errors="coerce")
    return d.dropna().set_index("tarih")["deger"]


YF = {"BAMLH0A0HYM2": None, "VIXCLS": "^VIX", "DTWEXBGS": "DX-Y.NYB", "DFII10": "^TNX"}   # FRED erişilemezse piyasa vekilleri


def _yf_vekil():
    """FRED yanıt vermezse (GitHub sunucularından zaman aşımı olabiliyor) Yahoo vekilleri: kredi = −log(HYG/IEF) (yüksek getirili
    tahvil, hazine tahviline göre zayıflarsa spread açılıyor demektir), VIX, dolar endeksi (DXY), 10 yıllık nominal faiz (reel faiz yerine)."""
    import yfinance as yf
    d = yf.download(["HYG", "IEF", "^VIX", "DX-Y.NYB", "^TNX"], period="15y", interval="1d", auto_adjust=True, progress=False, threads=False)["Close"]
    d.index = pd.to_datetime(d.index).tz_localize(None)
    out = {"BAMLH0A0HYM2": -np.log(d["HYG"] / d["IEF"]).dropna() * 100}
    for k, t in YF.items():
        if t: out[k] = d[t].dropna()
    for k in out: out[k].index = out[k].index + pd.Timedelta(days=1)
    return out


def seriler():
    out = {}
    for k, gec in SERI.items():
        try:
            s = fred(k); s.index = s.index + pd.Timedelta(days=gec)        # yayın gecikmesi
            out[k] = s
        except Exception as e:
            print("FRED", k, str(e)[:80])
            if not out: break              # ilk seri bile gelmediyse FRED kapalı: diğerlerini bekleme
    if len(out) < 3:
        try:
            v = _yf_vekil(); v.update(out); out = v; out["_kaynak"] = "yahoo"
        except Exception as e:
            print("Yahoo vekil", str(e)[:80])
    return out


def bilesenler(S):
    """→ günlük (takvim) bileşen tablosu, z ölçeğinde (−3..+3)."""
    S = {k: v for k, v in S.items() if not k.startswith("_")}
    if not S: return pd.DataFrame()
    gun = pd.date_range(min(s.index[0] for s in S.values()), max(s.index[-1] for s in S.values()), freq="D")
    A = {k: s.reindex(gun.union(s.index)).ffill().reindex(gun) for k, s in S.items()}
    z = lambda x, n=365: (x / x.rolling(n, min_periods=200).std()).clip(-3, 3)
    B = {}
    if "BAMLH0A0HYM2" in A: B["kredi"] = z(-(A["BAMLH0A0HYM2"] - A["BAMLH0A0HYM2"].shift(91)))
    if "VIXCLS" in A:
        v = A["VIXCLS"]; B["vix"] = (-(v - v.rolling(365, min_periods=200).median()) / v.rolling(365, min_periods=200).std()).clip(-3, 3)
    if "NFCI" in A: B["kosul"] = (-A["NFCI"] / A["NFCI"].rolling(1095, min_periods=300).std()).clip(-3, 3)
    if "DTWEXBGS" in A: B["dolar"] = z(-(A["DTWEXBGS"] / A["DTWEXBGS"].shift(91) - 1))
    if "DFII10" in A: B["reel"] = z(-(A["DFII10"] - A["DFII10"].shift(91)))
    if "T10Y2Y" in A: B["egri"] = A["T10Y2Y"]
    return pd.DataFrame(B, index=gun)


def skor(B, pz):
    w = {k: v for k, v in AGIRLIK[pz].items() if v and k in B}
    if not w: return pd.Series(dtype=float)
    s = sum(B[k].fillna(0) * v for k, v in w.items()) / sum(w.values())
    return (s * 1.2).clip(-2, 2)


def dogrula(sk, endeks_kapanis, ufuklar=(20, 60)):
    """Skor ile endeksin sonraki n iş günü getirisinin ilişkisi; örtüşmesin diye n günde bir örnek; iki yarı ayrı."""
    c = endeks_kapanis.dropna()
    if getattr(c.index, "tz", None) is not None: c = c.copy(); c.index = c.index.tz_localize(None)
    c.index = c.index.normalize()
    if len(c) < 400 or sk.empty: return None
    x = sk.reindex(c.index, method="ffill")
    out = {}
    for n in ufuklar:
        ileri = c.shift(-n) / c - 1
        df = pd.DataFrame({"s": x, "r": ileri}).dropna().iloc[::n]
        if len(df) < 20: continue
        y = len(df) // 2
        k = lambda d: round(float(d["s"].rank().corr(d["r"].rank())), 3) if len(d) >= 8 and d["s"].nunique() > 2 else None   # Spearman (scipy gerektirmez)
        tum, a, b = k(df), k(df.iloc[:y]), k(df.iloc[y:])
        out[str(n)] = {"tum": tum, "ilk": a, "ikinci": b, "n": len(df)}
    ok = bool(out) and all((v["ilk"] or 0) > 0 and (v["ikinci"] or 0) > 0 for v in out.values())
    return {"ufuk": out, "dogrulandi": ok}


def ozet(cikti):
    S = seriler(); kaynak = S.get("_kaynak", "FRED"); B = bilesenler(S)
    if B.empty: print("FRED verisi yok"); return
    son = B.dropna(how="all").iloc[-1]
    o = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kaynak": kaynak, "tarih": str(B.dropna(how="all").index[-1].date()),
         "bilesen": {k: (None if pd.isna(v) else round(float(v), 2)) for k, v in son.items()}, "piyasa": {}}
    for pz in AGIRLIK:
        s = skor(B, pz)
        if s.empty: continue
        v = float(s.iloc[-1]); ay = float(s.iloc[-31]) if len(s) > 31 else None
        en = sorted(((k, son.get(k)) for k, w in AGIRLIK[pz].items() if w and pd.notna(son.get(k))), key=lambda x: -abs(x[1]))[:2]
        o["piyasa"][pz] = {"skor": round(v, 2), "ay_once": None if ay is None else round(ay, 2),
                           "yorum": ("makro koşullar destekleyici" if v >= 0.5 else "makro koşullar baskılayıcı" if v <= -0.5 else "makro koşullar nötr")
                           + (" — öne çıkan: " + ", ".join(f"{AD[k]} {'lehte' if x > 0 else 'aleyhte'}" for k, x in en) if en else "")}
    os.makedirs(os.path.join(cikti, "makro"), exist_ok=True)
    json.dump(o, open(os.path.join(cikti, "makro", "ozet.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(o, ensure_ascii=False)[:600])


if __name__ == "__main__":
    ozet(sys.argv[1] if len(sys.argv) > 1 else "cikti")
