# -*- coding: utf-8 -*-
"""Sinyal gecikmesi denetimi: canlı fırsat ve FiboAyna sinyalleri hareketin ne kadarı gerçekleştikten sonra geldi?

Her sinyal için (AL; SAT için ayna):
  dip_bar   : son 20 mumdaki en düşük dipten sinyale kadar geçen mum sayısı
  dip_atr   : girişin o dipten uzaklığı (ATR cinsinden)
  kacan_pay : dipten sonraki 20 mumluk hareketin (dip → zirve) girişten ÖNCE gerçekleşen payı (0 = en dipte, 1 = zirvede)
  risk_yuzde: giriş–stop mesafesi (%)
Çıktı: gecikme/rapor.json — aile × piyasa × zaman dilimi özetleri ve uzaklık kovasına göre sonuç (R).
Kullanım: python gecikme.py <cikti>"""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd
import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
PZ = ("bist", "abd", "kripto", "emtia")


def al(y):
    try:
        r = requests.get(HAM + y, timeout=40)
        return __import__("sifre").acik(r.json()) if r.status_code == 200 else None
    except Exception:
        return None


_ON = {}


def seri(kod):
    if kod not in _ON:
        import bist_teknik as TK
        try:
            h, _ = TK.gunluk_veri(kod); h.index = pd.to_datetime(h.index).tz_localize(None).normalize(); _ON[kod] = h
        except Exception:
            _ON[kod] = None
    return _ON[kod]


def olc(kod, tarih, giris, stop, yon):
    h = seri(kod)
    if h is None or not giris: return None
    t = pd.Timestamp(str(tarih)[:10])
    i = int(h.index.searchsorted(t, side="right")) - 1
    if i < 25: return None
    H, L, C = h["High"].to_numpy(float), h["Low"].to_numpy(float), h["Close"].to_numpy(float)
    tr = np.maximum(H[1:] - L[1:], np.maximum(abs(H[1:] - C[:-1]), abs(L[1:] - C[:-1])))
    atr = float(np.mean(tr[i - 14:i]))
    if atr <= 0: return None
    if yon > 0:
        j0 = i - 19 + int(np.argmin(L[i - 19:i + 1])); uc = L[j0]; yol = (giris - uc) / atr
        son = H[i + 1:i + 21]; tepe = float(son.max()) if len(son) else None
        pay = (giris - uc) / (tepe - uc) if tepe and tepe > uc else None
    else:
        j0 = i - 19 + int(np.argmax(H[i - 19:i + 1])); uc = H[j0]; yol = (uc - giris) / atr
        son = L[i + 1:i + 21]; dip = float(son.min()) if len(son) else None
        pay = (uc - giris) / (uc - dip) if dip and dip < uc else None
    return {"dip_bar": int(i - j0), "dip_atr": round(float(yol), 2), "kacan_pay": None if pay is None else round(float(min(max(pay, 0), 1.5)), 3),
            "risk_yuzde": round(abs(giris - stop) / giris, 4) if stop else None, "tamam": len(son) >= 20}


def kayitlar():
    L = []
    for p in PZ:
        for f in (al(f"firsat/{p}/gecmis.json") or []) + [x for x in (al(f"firsat/{p}/acik.json") or []) if x.get("durum") == "açık"]:
            L.append({"aile": "firsat", "pz": p, "tf": f.get("tf"), "kod": f["kod"], "tarih": f.get("olusma"), "giris": f.get("giris"),
                      "stop": f.get("stop_ilk") or f.get("stop"), "yon": f.get("yon") or 1, "R": f.get("R") if f.get("durum") != "açık" else None, "ad": f.get("kurulum")})
        K = al(f"fibo/kayit_{p}.json") or {}
        for durum in ("acik", "kapali"):
            for s in K.get(durum) or []:
                if (s.get("puan") or 0) < 65: continue
                L.append({"aile": "fibo", "pz": p, "tf": "G", "kod": s["kod"], "tarih": s.get("tarih"), "giris": s.get("giris"), "stop": s.get("stop"),
                          "yon": -1 if s.get("yon") == "sat" else 1, "R": s.get("R") if durum == "kapali" else None, "ad": s.get("ad")})
    return L


def ozet(L):
    def med(k): v = [x[k] for x in L if x.get(k) is not None]; return round(float(np.median(v)), 3) if v else None
    o = {"n": len(L), "dip_bar": med("dip_bar"), "dip_atr": med("dip_atr"), "kacan_pay": med("kacan_pay"), "risk_yuzde": med("risk_yuzde")}
    kv = {}
    for x in L:
        if x.get("R") is None: continue
        b = "≤1,5 ATR" if x["dip_atr"] <= 1.5 else "1,5–3 ATR" if x["dip_atr"] <= 3 else "> 3 ATR"
        kv.setdefault(b, []).append(x["R"])
    o["sonuc_kova"] = {k: {"n": len(v), "ort_R": round(float(np.mean(v)), 3)} for k, v in kv.items()}
    return o


def calistir(cikti):
    L = kayitlar(); out = []
    for x in L:
        try:
            m = olc(x["kod"], x["tarih"], x["giris"], x["stop"], x["yon"])
            if m: out.append({**x, **m})
        except Exception as e:
            print("ölçülemedi", x["kod"], e, file=sys.stderr)
    G = {}
    for x in out: G.setdefault(f'{x["aile"]}|{x["pz"]}|{x["tf"]}', []).append(x)
    rapor = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "genel": {a: ozet([x for x in out if x["aile"] == a]) for a in ("firsat", "fibo")},
             "grup": {k: ozet(v) for k, v in sorted(G.items())}, "ornek": sorted(out, key=lambda x: -(x["dip_atr"] or 0))[:25]}
    os.makedirs(os.path.join(cikti, "gecikme"), exist_ok=True)
    json.dump(rapor, open(os.path.join(cikti, "gecikme", "rapor.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    print(json.dumps({"genel": rapor["genel"], "grup": rapor["grup"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
