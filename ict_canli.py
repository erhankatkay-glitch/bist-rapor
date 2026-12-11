# -*- coding: utf-8 -*-
"""ICT canlı tarayıcı: ict_kural.py kurallarını YALNIZ KAPANMIŞ mumlarda çalıştırır, piyasa × zaman dilimi başına kayıt tutar.

- Her kural × yön için: son kapanmış mumda oluşan kurulum → işlem (giriş = o mumun kapanışı; limit emirli kurullarda emir
  bekler, mum fiyatı emre değince dolar). Açık işlemler her turda mumlarla yeniden değerlendirilir: stop, 2R'de yarı kâr +
  başabaş stop, 4R hedef, süre (gün içi: 16:00 NY / BIST 17:00 mumu; günlük: 10 mum).
- "oto": kural o piyasa × zaman dilimi × yönde ict_test.py sınamasını GEÇTİYSE ya da "ileri test" kararı aldıysa True → oto hesap (oto_sanal "ict") bu işleme girer.
  Geçmeyen kuralların kurulumları yalnız bilgi olarak listelenir (uygulamada "test geçmedi" rozetiyle).
- Kayıt, betiğin ilk çalıştığı andan sonraki kurulumlarla başlar (geçmişe dönük işlem yazılmaz). Taramalar arasında kapanan bütün
  mumlara bakılır (iş gecikse de kurulum kaçmaz); gecikmiş sinyalde oto hesap o anki fiyattan, aynı stopla girer.
Çıktı: bulten/ict/kayit_<pz>_<tf>.json. Kullanım: python ict_canli.py <cikti> <pz:tf> [<pz:tf> ...]   ör. kripto:1S abd:G"""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd
import requests

import ict_kural as IK

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
KLON = os.environ.get("DURUM_KLON", "onceki")
NY = "America/New_York"
TF_MODEL = {"G": ("SWING4", "TURTLE", "FVG_OB", "CISD", "SWEEP_MSS_FVG", "IFVG", "OTE79", "BREAKER", "FVG_OB_IND"), "4S": ("SWING4", "TURTLE", "FVG_OB", "CISD", "SWEEP_MSS_FVG", "IFVG", "OTE79", "BREAKER", "FVG_OB_IND"), "1S": ("PO3", "ASYA", "CISD", "SWEEP_MSS_FVG"), "5D": ("SB",)}
TF_AD = {"G": "günlük", "4S": "4 saatlik", "1S": "1 saatlik", "5D": "5 dakikalık"}


def _onceki(yol):
    f = os.path.join(KLON, yol)
    if os.path.exists(f): return json.load(open(f, encoding="utf-8"))
    try:
        r = requests.get(HAM + yol, timeout=30)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


ILERI = set()   # "ileri test" kararlı kurallar (geçti sayılmaz; oto hesapta canlı izlenir)


def gecenler():
    """ict_test.py'de geçen ya da "ileri test" kararı alan (model, pz, tf, yon) kümesi."""
    D = _onceki("degerlendirme/ict.json") or {}
    ILERI.update((s["model"], s["pz"], s["tf"], s["yon"]) for s in D.get("sonuc", []) if s.get("karar") == "ileri test")
    return {(s["model"], s["pz"], s["tf"], s["yon"]) for s in D.get("sonuc", []) if s.get("karar") in ("geçti", "ileri test")}


# ------------------------------------------------------------------ veri (yalnız kapanmış mumlar; saat: NY, BIST İstanbul, kripto günlük/4S UTC)
def veri(pz, tf):
    import ict_test as IT
    simdi_utc = pd.Timestamp.now(tz="UTC")
    if pz == "kripto":
        if tf in ("G", "4S"):
            import firsat_fabrika as FF, kapanis as KP
            ev = [e["baz"] for e in sorted(KP.kripto_evren(), key=lambda e: -e["hacim"]) if e["borsa"] == "Binance"][:70] if tf == "G" else IT.KRIPTO_1S
            out, adim = {}, pd.Timedelta(days=1) if tf == "G" else pd.Timedelta(hours=4)
            for b in ev:
                try:
                    d = FF._binance_uzun(b, "1d" if tf == "G" else "4h", "2023-01-01" if tf == "G" else "2025-06-01")[["Open", "High", "Low", "Close"]]
                    d = d[d.index + adim <= simdi_utc.tz_localize(None)]
                    if len(d) >= 120: out[b + "/USDT"] = d
                except Exception as x:
                    print("veri", b, str(x)[:60])
            return out, "UTC"
        bas = (simdi_utc - pd.Timedelta(days=70 if tf == "1S" else 12)).strftime("%Y-%m-%d")
        out = {}
        for b in (IT.KRIPTO_1S if tf == "1S" else IT.KRIPTO_5D):
            try:
                d = IT.binance(b, "1h" if tf == "1S" else "5m", bas)
                adim = pd.Timedelta(hours=1) if tf == "1S" else pd.Timedelta(minutes=5)
                d = d[d.index + adim <= simdi_utc.tz_convert(NY).tz_localize(None)]
                if len(d) > 100: out[b + "/USDT"] = d
            except Exception as x:
                print("veri", b, str(x)[:60])
        return out, NY
    if tf == "G":
        import firsat_fabrika as FF
        V, onder = FF.veri(pz, "G"); V.pop(onder, None)
        V = {k: v[["Open", "High", "Low", "Close"]].dropna() for k, v in V.items()}
        if pz == "bist":
            tsi = simdi_utc.tz_convert("Europe/Istanbul")
            if tsi.hour < 18 or (tsi.hour == 18 and tsi.minute < 15):
                V = {k: v[v.index.normalize() < tsi.tz_localize(None).normalize()] for k, v in V.items()}
        else:
            ny = simdi_utc.tz_convert(NY)
            if ny.hour < 17:
                V = {k: v[v.index.normalize() < ny.tz_localize(None).normalize()] for k, v in V.items()}
        return V, "UTC"
    tz = "Europe/Istanbul" if pz == "bist" else NY
    sem = {"abd": IT.ABD_VAD, "emtia": IT.EMTIA_VAD if tf == "1S" else IT.EMTIA_VAD[:3], "bist": [k + ".IS" for k in IT.BIST_1S]}[pz]
    V = IT.yf_ici(sem, "1h" if tf == "1S" else "5m", "60d" if tf == "1S" else "10d", tz)
    adim = pd.Timedelta(hours=1) if tf == "1S" else pd.Timedelta(minutes=5)
    simdi = simdi_utc.tz_convert(tz).tz_localize(None)
    V = {k.replace(".IS", ""): d[d.index + adim <= simdi] for k, d in V.items()}
    return V, tz


def _utc(t, tz):
    t = pd.Timestamp(t)
    return (t.tz_localize(tz) if tz != "UTC" else t.tz_localize("UTC")).tz_convert("UTC").isoformat(timespec="minutes")


# ------------------------------------------------------------------ değerlendirme
def _sira(ix, t):
    """Kaydedilmiş mum zamanının veri içindeki sırası (yoksa None)."""
    j = int(np.searchsorted(ix.values, np.datetime64(pd.Timestamp(t)), side="left"))
    return j if j < len(ix) and ix[j] == pd.Timestamp(t) else None


def _kk(x):
    """Kayıttaki süre bilgisi → ict_kural kurulum sözlüğü."""
    k = {}
    for a in ("son_t", "gec_t"):
        if x.get(a): k[a] = pd.Timestamp(x[a])
    for a in ("tut", "gec_n"):
        if x.get(a) is not None: k[a] = int(x[a])
    return k


def degerle(x, d):
    """Açık işlemi mumlarla yeniden değerlendirir (uzun uzayda): stop, 2R yarı + başabaş, 4R, süre."""
    dd = d if x["yon"] > 0 else IK.ayna(d)
    o, h, l, c = IK.diziler(dd); n = len(o); ix = dd.index
    E, S = (x["giris"], x["stop"]) if x["yon"] > 0 else (1 / x["giris"], 1 / x["stop"])
    if x.get("limit"):
        gi = _sira(ix, x["dolum_mum"])
    else:
        ks = _sira(ix, x["sinyal_mum"]); gi = None if ks is None else ks + 1
    if gi is None or gi >= n: return x                       # giriş sonrası henüz kapanmış mum yok (ya da veri penceresi dışında)
    kk = _kk(x); kk["k"] = gi - 1
    son, yetti = IK.plan_son(ix, kk, gi)
    if son < gi: son = gi
    if not x.get("limit") and o[gi] <= S: r, ci, seb, yr = (o[gi] - E) / (E - S), gi, "stop (açılış boşlukla stopun ötesinde)", False
    else: r, ci, seb, yr = IK.braket(o, h, l, c, gi, E, S, son, limit=bool(x.get("limit")))
    x["R"] = round(float(r), 4); x["son_fiyat"] = float(d["Close"].iloc[ci]); x["son_mum"] = str(ix[ci])
    x.update({"kalan": 0.5 if yr else 1.0, "R_gercek": 1.0 if yr else 0.0, "asama": 1 if yr else 0, "stop_guncel": x["giris"] if yr else x["stop"]})
    if not (seb == "süre doldu" and not yetti):
        x.update({"durum": "kapandı", "sebep": seb, "cikis_mum": str(ix[ci]), "kapanis": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")})
    return x


def guncelle(cikti, pz, tf, GEC):
    yol = f"ict/kayit_{pz}_{tf}.json"
    simdi = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    K = _onceki(yol) or {"acik": [], "kapali": [], "bekleyen": [], "baslama": simdi}
    V, tz = veri(pz, tf)
    acik = {x["id"]: x for x in K.get("acik", [])}; kapali = K.get("kapali", []); bek = {x["id"]: x for x in K.get("bekleyen", [])}
    gorulen = set(K.get("gorulen", [])); SB_ = K.get("son_bar") or {}; yeni = kap = 0
    for kod, d in V.items():
        if len(d) < 60: continue
        ilk = kod not in SB_                       # bu varlık ilk kez taranıyor: kurulumlar yalnız işaretlenir
        onceki_son = pd.Timestamp(SB_.get(kod) or "1900-01-01")
        # 1) bekleyen limit emirler: dolum ya da iptal
        for b in [b for b in bek.values() if b["kod"] == kod]:
            dd = d if b["yon"] > 0 else IK.ayna(d); o, h, l, c = IK.diziler(dd); ix = dd.index
            E, S = (b["giris"], b["stop"]) if b["yon"] > 0 else (1 / b["giris"], 1 / b["stop"]); hedef = E + 2 * (E - S)
            ks = _sira(ix, b["sinyal_mum"])
            if ks is None: bek.pop(b["id"]); continue
            kk = _kk(b); kk["k"] = ks; gson, yetti = IK.gecerlilik(ix, kk)
            dolum = iptal = None
            for j in range(ks + 1, gson + 1):
                if l[j] <= E: dolum = j; break
                if h[j] >= hedef: iptal = "fiyat emre gelmeden 2R'ye gitti"; break
            if dolum is None and iptal is None and yetti: iptal = "süresinde dolmadı"
            if iptal: bek.pop(b["id"]); continue
            if dolum is not None:
                Ef = min(o[dolum], E); g = Ef if b["yon"] > 0 else 1 / Ef; rp = abs(g - b["stop"]) / g
                x = {**b, "giris": g, "risk_yuzde": round(rp, 5), "dolum_mum": str(ix[dolum]), "limit": True, "acilis": _utc(ix[dolum], tz),
                     "durum": "açık", "hedefler": [g * (1 + b["yon"] * 2 * rp), g * (1 + b["yon"] * 4 * rp)], "stop_guncel": b["stop"]}
                bek.pop(b["id"]); x = degerle(x, d); yeni += 1
                if x["durum"] == "kapandı": kapali.append(x); kap += 1
                else: acik[x["id"]] = x
        # 2) açık işlemler
        for x in [x for x in acik.values() if x["kod"] == kod]:
            x = degerle(x, d)
            if x["durum"] == "kapandı": kapali.append(x); acik.pop(x["id"]); kap += 1
        # 3) son kapanmış mumlarda yeni kurulum (ilk çalışmada yalnız işaretlenir: geçmişe dönük işlem yazılmaz)
        for model in TF_MODEL[tf]:
            for yon in (1, -1):
                dd = d if yon > 0 else IK.ayna(d)
                try: KK = IK.MODELLER[model](dd, IK.SAAT_BIST) if (model == "PO3" and pz == "bist") else IK.MODELLER[model](dd)
                except Exception as ex: print("kural", model, kod, str(ex)[:80]); continue
                n = len(dd); ix = dd.index; A = IK.atr(dd); cc = dd["Close"].to_numpy(float)
                for k in KK:
                    if ix[k["k"]] <= onceki_son: continue        # yalnız bir önceki taramadan sonra kapanan mumlardaki kurulumlar
                    sid = f"ict-{pz}-{tf}-{model}-{'U' if yon > 0 else 'K'}-{kod}-{str(ix[k['k']])[:16]}"
                    if sid in gorulen: continue
                    gorulen.add(sid)
                    if ilk: continue
                    if any(x["kod"] == kod and x["model"] == model and x["yon"] == yon for x in list(acik.values()) + list(bek.values())): continue
                    # testteki kural: varlıkta aynı kuralın işlemi o mumda / sonrasında kapandıysa yeni kurulum alınmaz
                    if any(x["kod"] == kod and x["model"] == model and x["yon"] == yon and str(x.get("cikis_mum", "")) >= str(ix[k["k"]]) for x in kapali[-50:]): continue
                    E_l = cc[k["k"]] if k["tip"] == "acilis" else k["E"]        # uzun uzayda giriş
                    if not (E_l - k["S"]) >= IK.MIN_ATR * A[k["k"]]: continue     # testteki kural: stop ≥ 0,5 × ATR
                    St = float(k["S"] if yon > 0 else 1 / k["S"])
                    x = {"id": sid, "kod": kod, "yon": yon, "model": model, "tf": tf, "pz": pz, "stop": St, "stop_guncel": St, "puan": 70,
                         "oto": (model, pz, tf, "uzun" if yon > 0 else "kisa") in GEC, "ileri": (model, pz, tf, "uzun" if yon > 0 else "kisa") in ILERI, "R": 0.0, "kalan": 1.0, "R_gercek": 0.0, "asama": 0,
                         "sinyal_mum": str(ix[k["k"]]), "ad": f"ICT · {IK.AD[model]} · {TF_AD[tf]} {'AL' if yon > 0 else 'SAT'}"}
                    for a in ("son_t", "gec_t"):
                        if a in k: x[a] = str(k[a])
                    for a in ("tut", "gec_n"):
                        if a in k: x[a] = int(k[a])
                    if k["tip"] == "acilis":
                        g = float(d["Close"].iloc[k["k"]]); rp = abs(g - St) / g
                        if not ((g - St) * yon > 0): continue
                        x.update({"giris": g, "risk_yuzde": round(rp, 5), "acilis": simdi, "durum": "açık", "son_fiyat": g,
                                  "hedefler": [g * (1 + yon * 2 * rp), g * (1 + yon * 4 * rp)]})
                        acik[sid] = x; yeni += 1
                    else:
                        Eg = float(k["E"] if yon > 0 else 1 / k["E"])
                        x.update({"giris": Eg, "risk_yuzde": round(abs(Eg - St) / Eg, 5), "olusma": simdi, "durum": "bekliyor"})
                        bek[sid] = x
        SB_[kod] = str(d.index[-1])
    K.update({"son_bar": SB_, "acik": list(acik.values()), "kapali": kapali[-800:], "bekleyen": list(bek.values()), "zaman": simdi, "pz": pz, "tf": tf,
              "gorulen": sorted(gorulen)[-5000:], "oto_kurallar": sorted(f"{m} {y}" for m, p, t, y in GEC if p == pz and t == tf), "varlik": len(V)})
    os.makedirs(os.path.join(cikti, "ict"), exist_ok=True)
    json.dump(K, open(os.path.join(cikti, yol), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=str)
    print(pz, tf, "varlık", len(V), "açık", len(acik), "bekleyen", len(bek), "yeni", yeni, "kapanan", kap)


if __name__ == "__main__":
    a = sys.argv[1:]; GEC = gecenler(); print("sınamayı geçen kurallar:", sorted(GEC))
    for pt in a[1:]:
        pz, tf = pt.split(":")
        if pz not in ("bist", "abd", "emtia", "kripto") or tf not in TF_MODEL: print("bilinmeyen", pt, file=sys.stderr); continue
        try:
            guncelle(a[0], pz, tf, GEC)
        except Exception as x:
            import traceback; traceback.print_exc()
            print("ICT", pz, tf, "hata:", x, file=sys.stderr)
