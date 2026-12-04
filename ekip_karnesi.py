# -*- coding: utf-8 -*-
"""EKİPLERİN KARNESİ — iki araştırma ekibinin görüşleri sonradan gerçekleşenle karşılaştırılır (başarı / hata arşivi).

  7 rollü karne ekibi (arastirma_ekibi / karne): her gün varlık başına etiket (GÜÇLÜ AL … GÜÇLÜ SAT) ve puan (0-100) kaydedilir.
  10 uzmanlı ekip (uzman_ekibi): her gün baş yöneticinin görüşü (OLUMLU / NÖTR / OLUMSUZ) ve orta vade komite puanı.
Ölçüm: 10 / 20 / 60 işlem günü (≈ 14 / 28 / 84 takvim günü) sonraki fiyatla, aynı günün tüm varlıklarına göre FAZLA getiri.
  - etiket / görüş grubu başına: adet, ortalama fazla getiri, isabet (olumlular için fazla getiri > 0, olumsuzlar için < 0)
  - puanın sıra korelasyonu (IC): yüksek puan gerçekten daha iyi getirdi mi
Bu karne uygulamada gösterilir; 10 uzmanlı ekibin ağırlıklarını zaten kendi IC'si belirler, karne ekibininki ise "geçmiş test
uzmanı" üzerinden (karne etiketini kullanır) aynı öğrenmeyle tartılır. Çıktı: bulten/ekip_karne/<pz>.json ve gecmis_<pz>.json.
Kullanım: python ekip_karnesi.py <cikti> [pz ...]"""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd

import uzman_ekibi as U

PZ = ("bist", "abd", "kripto", "emtia")
UFUK = {"kisa": 14, "orta": 28, "uzun": 84}      # takvim günü (≈ 10 / 20 / 60 işlem günü)
PENCERE = 10
OLUMLU = {"GÜÇLÜ AL", "AL"}; OLUMSUZ = {"SAT", "GÜÇLÜ SAT"}


def _ic(a, b):
    a, b = pd.Series(a, dtype=float), pd.Series(b, dtype=float); m = a.notna() & b.notna()
    if m.sum() < 20 or a[m].nunique() < 3: return None
    return float(a[m].rank().corr(b[m].rank()))


def olc(goruntuler, fiyat_simdi, etiket_alan, puan_alan, olumlu, olumsuz):
    bugun = dt.date.today(); out = {}
    for uf, gun in UFUK.items():
        grup, ics = {}, []
        for s in goruntuler:
            yas = (bugun - dt.date.fromisoformat(s["tarih"])).days
            if not (gun <= yas <= gun + PENCERE): continue
            r = np.array([((fiyat_simdi.get(k) or np.nan) / p - 1) if p else np.nan for k, p in zip(s["kodlar"], s["fiyat"])], float)
            if np.isfinite(r).sum() < 20: continue
            ex = r - np.nanmean(r)
            ic = _ic(s.get(puan_alan) or [], ex)
            if ic is not None: ics.append(ic)
            for e, x in zip(s.get(etiket_alan) or [], ex):
                if not np.isfinite(x): continue
                g = grup.setdefault(e, []); g.append(x)
        out[uf] = {"ic": round(float(np.mean(ics)), 4) if ics else None, "olcum": len(ics),
                   "gruplar": {e: {"n": len(L), "fazla": round(float(np.mean(L)), 4),
                                   "isabet": round(float(np.mean([(x > 0) if e in olumlu else (x < 0) if e in olumsuz else abs(x) < 0.03 for x in L])), 3)}
                               for e, L in grup.items() if len(L) >= 10}}
    return out


def calistir(cikti, pzl=PZ):
    os.makedirs(os.path.join(cikti, "ekip_karne"), exist_ok=True)
    bugun = (dt.datetime.utcnow() + dt.timedelta(hours=3)).date().isoformat(); bg = dt.date.fromisoformat(bugun)
    for pz in pzl:
        K = U.al(f"karne/{pz}/liste.json") or {}
        V = [v for v in K.get("varliklar") or [] if v.get("fiyat") and v.get("puan") is not None and v.get("pz", pz) == pz]
        if not V: print(pz, "karne yok"); continue
        fiyat_simdi = {v["kod"]: v["fiyat"] for v in V}
        G = U.al(f"ekip_karne/gecmis_{pz}.json") or {"anlik": []}
        snap = {"tarih": bugun, "kodlar": [v["kod"] for v in V], "fiyat": [v["fiyat"] for v in V], "puan": [v["puan"] for v in V], "etiket": [v.get("etiket") for v in V]}
        G["anlik"] = [s for s in G["anlik"] if s["tarih"] != bugun and U.tut(s, bg)] + [snap]
        karne7 = olc(G["anlik"], fiyat_simdi, "etiket", "puan", OLUMLU, OLUMSUZ)
        E = U.al(f"ekip10/gecmis_{pz}.json") or {"anlik": []}
        fk = {(k if pz != "abd" or k.endswith(".US") else k + ".US"): p for k, p in fiyat_simdi.items()}
        uzman10 = olc([s for s in E.get("anlik") or [] if s.get("gorus")], fk, "gorus", "orta", {"OLUMLU"}, {"OLUMSUZ"})
        o = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "pz": pz,
             "karne_ekibi": karne7, "uzman_ekibi": uzman10, "karne_kayit": len(G["anlik"]), "uzman_kayit": len([s for s in E.get("anlik") or [] if s.get("gorus")])}
        json.dump(o, open(os.path.join(cikti, "ekip_karne", f"{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        json.dump(G, open(os.path.join(cikti, "ekip_karne", f"gecmis_{pz}.json"), "w", encoding="utf-8"), separators=(",", ":"))
        print(pz, "karne kayıt", o["karne_kayit"], "uzman kayıt", o["uzman_kayit"], "| orta vade karne IC", karne7["orta"]["ic"], "uzman IC", uzman10["orta"]["ic"])


if __name__ == "__main__":
    a = sys.argv[1:] or ["cikti"]
    calistir(a[0], tuple(a[1:]) or PZ)
