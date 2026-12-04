# -*- coding: utf-8 -*-
"""Faktör rejimi — Kenneth French veri kütüphanesi (Dartmouth, herkese açık akademik veri).

ABD: Fama/French 5 faktör (piyasa, küçük−büyük SMB, değer HML, kârlılık RMW, yatırım CMA; günlük) + momentum (MOM; günlük).
Gelişen piyasalar: Fama/French 5 faktör + momentum (aylık) — BIST için en yakın kıyas.
Soru: şu an hangi yatırım tarzı kazandırıyor? (momentum mu, değer mi, kalite mi, küçük şirketler mi). Her faktörün 1/3/6/12 aylık
birikimli getirisi ve 12 aylık Sharpe'ı. Faktör getirileri zamana göre sürekliliğe sahiptir (faktör momentumu, akademik bulgu);
model portföy ekibi bunu not olarak kullanır, ağırlığa ancak kendi sınamamızdan geçerse girer.
Veri 1-2 ay gecikmeli yayımlanır (CRSP / Bloomberg aylık güncellemesi). Çıktı: bulten/faktor/ozet.json. Kullanım: python faktor.py <cikti>"""
import datetime as dt
import io
import json
import os
import sys
import zipfile

import numpy as np
import pandas as pd
import requests

KAYNAK = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
AD = {"Mkt-RF": "Piyasa (risk primi)", "SMB": "Küçük şirketler", "HML": "Değer (ucuz hisseler)", "RMW": "Kârlılık (kalite)",
      "CMA": "Düşük yatırım (temkinli büyüme)", "MOM": "Momentum (kazananlar)", "Mom": "Momentum (kazananlar)", "WML": "Momentum (kazananlar)"}


def _csv(dosya):
    r = requests.get(KAYNAK + dosya, timeout=90, headers={"User-Agent": "Mozilla/5.0 (KATKAY arastirma)"}); r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content)); return z.read(z.namelist()[0]).decode("latin-1").splitlines()


def tablo(satirlar):
    """İlk sayısal tabloyu (başlık satırı ',' ile başlar) okur; yıllık bölüme gelince durur. → DataFrame (yüzde değil oran)."""
    bas = None; veri = []
    for s in satirlar:
        p = [x.strip() for x in s.split(",")]
        if bas is None:
            if len(p) > 1 and p[0] == "" and any(x for x in p[1:]): bas = p[1:]
            continue
        if not p[0] or not p[0].isdigit(): 
            if veri: break
            continue
        if len(p[0]) == 4 and veri and len(str(veri[-1][0])) > 4: break      # aylıktan yıllık bölüme geçiş
        try: veri.append([p[0]] + [float(x) for x in p[1:len(bas) + 1]])
        except ValueError: continue
    d = pd.DataFrame(veri, columns=["t"] + bas)
    f = "%Y%m%d" if len(d["t"].iloc[0]) == 8 else "%Y%m"
    d.index = pd.to_datetime(d["t"], format=f); d = d.drop(columns="t")
    d = d.replace(-99.99, np.nan) / 100
    return d


def ozet(d, aylik):
    out = {}; son = d.index[-1]
    for c in d.columns:
        if c == "RF": continue
        s = d[c].dropna()
        if not len(s): continue
        def bir(ay):
            x = s[s.index > son - pd.DateOffset(months=ay)]
            return round(float((1 + x).prod() - 1), 4) if len(x) else None
        y12 = s[s.index > son - pd.DateOffset(months=12)]
        k = 12 if aylik else 252
        sh = round(float(y12.mean() / y12.std() * np.sqrt(k)), 2) if len(y12) > 5 and y12.std() > 0 else None
        out[c] = {"ad": AD.get(c, c), "a1": bir(1), "a3": bir(3), "a6": bir(6), "a12": bir(12), "sharpe12": sh,
                  "durum": "çalışıyor" if (bir(6) or 0) > 0 and (bir(12) or 0) > 0 else "zayıf" if (bir(6) or 0) < 0 and (bir(12) or 0) < 0 else "karışık"}
    return {"son_veri": str(son.date()), "faktor": out}


def calistir(cikti):
    o = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kaynak": "Kenneth R. French Data Library (Dartmouth)"}
    try:
        f5 = tablo(_csv("F-F_Research_Data_5_Factors_2x3_daily_CSV.zip")); mom = tablo(_csv("F-F_Momentum_Factor_daily_CSV.zip"))
        o["abd"] = ozet(f5.join(mom.rename(columns={mom.columns[0]: "MOM"}), how="left"), False)
    except Exception as x:
        print("ABD faktörleri alınamadı:", x, file=sys.stderr)
    try:
        e5 = tablo(_csv("Emerging_5_Factors_CSV.zip")); em = tablo(_csv("Emerging_MOM_Factor_CSV.zip"))
        o["gelisen"] = ozet(e5.join(em.rename(columns={em.columns[0]: "MOM"}), how="left"), True)
    except Exception as x:
        print("Gelişen piyasa faktörleri alınamadı:", x, file=sys.stderr)
    if "abd" not in o and "gelisen" not in o: raise SystemExit("faktör verisi alınamadı")
    for b in ("abd", "gelisen"):
        if b in o:
            F = o[b]["faktor"]; s = sorted((k for k in F if k != "Mkt-RF" and F[k]["a6"] is not None), key=lambda k: -F[k]["a6"])
            o[b]["siralama"] = s
            yz = lambda x: ("+" if x >= 0 else "−") + "%" + f"{abs(x) * 100:.1f}".replace(".", ",")
            o[b]["cumle"] = (f"Son 6 ayda en çok kazandıran tarz: {F[s[0]]['ad'].lower()} ({yz(F[s[0]]['a6'])}), "
                             f"en zayıf: {F[s[-1]]['ad'].lower()} ({yz(F[s[-1]]['a6'])}). Veri {o[b]['son_veri'][8:10]}.{o[b]['son_veri'][5:7]}.{o[b]['son_veri'][:4]} tarihine kadar.") if s else ""
    os.makedirs(os.path.join(cikti, "faktor"), exist_ok=True)
    json.dump(o, open(os.path.join(cikti, "faktor", "ozet.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    for b in ("abd", "gelisen"):
        if b in o: print(b, o[b]["son_veri"], o[b]["cumle"])


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
