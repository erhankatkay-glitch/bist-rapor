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
TF_MODEL = None   # aşağıda ict_test model listelerinden
import ict_test as _IT
TF_MODEL = {"G": _IT.MOD_G, "4S": _IT.MOD_4S, "1S": _IT.MOD_1S, "5D": _IT.MOD_5D}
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
OGREN = {}      # (model, pz, tf, yon) → öğrenen katmanın canlı süzgeci (ict_test: ikinci yarıda süzülen işlemler daha iyiyse açık)


def gecenler():
    """ict_test.py'de geçen ya da "ileri test" kararı alan (model, pz, tf, yon) kümesi."""
    D = _onceki("degerlendirme/ict.json") or {}
    ILERI.update((s["model"], s["pz"], s["tf"], s["yon"]) for s in D.get("sonuc", []) if s.get("karar") == "ileri test")
    for s in D.get("sonuc", []):
        c = (s.get("ogrenen") or {}).get("canli") or {}
        if c.get("acik") and (s.get("ogrenen") or {}).get("sizintisiz"): OGREN[(s["model"], s["pz"], s["tf"], s["yon"])] = c   # yalnız sızıntısız eğitim
    G = {(s["model"], s["pz"], s["tf"], s["yon"]) for s in D.get("sonuc", []) if s.get("karar") in ("geçti", "ileri test")}
    # 20.12.2026 kullanıcı onayı: ek modellerden canlıda GÖLGE izlenecekler (parasız; "ileri test" sayılır, masa ICT kararlarında bunları görmez).
    # ABD DIP5: iki dönem artı, 2 kat maliyet artı, rastgeleyi geçti, 6/6 pencere artı; yalnız t 2,12 < 2,5.
    try:
        import ek_test as _EK   # modelleri IK.MODELLER'e kaydeder (ict_kural değişmez)
        for m_, pz_, tf_, y_ in EK_IZLE:
            E_ = _onceki(f"degerlendirme/ek_modeller_{pz_}.json") or {}
            if any(x.get("model") == m_ and x.get("tf") == tf_ and x.get("yon") == y_ and x.get("karar") != "az işlem" for x in E_.get("sonuc", [])):
                G.add((m_, pz_, tf_, y_)); ILERI.add((m_, pz_, tf_, y_))
    except Exception as x_: print("ek modeller", str(x_)[:80])
    return G


EK_IZLE = [("DIP5", "abd", "G", "uzun")]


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
    else:
        hd = x.get("hedef_erl"); hd = None if hd is None else (hd if x["yon"] > 0 else 1 / hd)
        r, ci, seb, yr = IK.braket(o, h, l, c, gi, E, S, son, limit=bool(x.get("limit")), hedef=hd)
    x["R"] = round(float(r), 4); x["son_fiyat"] = float(d["Close"].iloc[ci]); x["son_mum"] = str(ix[ci])
    x.update({"kalan": 0.5 if yr else 1.0, "R_gercek": 1.0 if yr else 0.0, "asama": 1 if yr else 0, "stop_guncel": x["giris"] if yr else x["stop"]})
    if not (seb == "süre doldu" and not yetti):
        x.update({"durum": "kapandı", "sebep": seb, "cikis_mum": str(ix[ci]), "kapanis": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")})
    return x


def _ref(V, pz, tf):
    """SMT göstergesi: BIST XU100, ABD S&P 500, kripto BTC (BTC'ninki ETH); emtia yok."""
    import ict_test as IT
    try:
        if pz == "kripto":
            b = V.get("BTC/USDT"); e = V.get("ETH/USDT")
            if b is not None: IK.REF[f"c_{pz}{tf}"] = b
            if e is not None: IK.REF[f"c_{pz}{tf}_eth"] = e
            for k, v in V.items(): v.attrs["ref"] = f"c_{pz}{tf}_eth" if k == "BTC/USDT" else f"c_{pz}{tf}"
        elif pz in ("bist", "abd") and tf == "G":
            import yfinance as yf
            x = yf.download("XU100.IS" if pz == "bist" else "^GSPC", period="5y", interval="1d", auto_adjust=True, progress=False)
            if isinstance(x.columns, pd.MultiIndex): x.columns = x.columns.get_level_values(0)
            x.index = pd.DatetimeIndex(x.index).tz_localize(None); IK.REF[f"c_{pz}{tf}"] = x[["Open", "High", "Low", "Close"]].dropna()
            for v in V.values(): v.attrs["ref"] = f"c_{pz}{tf}"
    except Exception as e:
        print("SMT göstergesi", pz, tf, str(e)[:80])


def olasilik(c, dd, k, risk):
    """Öğrenen katmanın (lojistik) işlemin artıda kapanma olasılığı; özellikler ict_test.degerlendir ile aynı (uzun uzayda)."""
    import math
    cc = dd["Close"].to_numpy(float); e50 = pd.Series(cc).ewm(span=50, adjust=False).mean().to_numpy()
    df_ = pd.Series(cc).diff(); up = df_.clip(lower=0).ewm(alpha=1 / 14).mean(); dn = (-df_.clip(upper=0)).ewm(alpha=1 / 14).mean()
    rs = (100 - 100 / (1 + up / dn.replace(0, np.nan))).fillna(50).to_numpy(); A = IK.atr(dd); ix = dd.index
    t1 = ix[k] + (ix[k] - ix[k - 1]) if k > 0 else ix[k]
    x = np.array([risk, rs[k] / 100, cc[k] / e50[k] - 1, A[k] / cc[k], float(pd.Timestamp(t1).dayofweek) / 6])
    z = np.clip((x - np.array(c["olcek"]["mu"])) / np.maximum(np.array(c["olcek"]["sd"]), 1e-6), -5, 5)
    v = float(np.dot(c["w"], np.r_[1.0, z])); return 1 / (1 + math.exp(-max(-30, min(30, v))))


def guncelle(cikti, pz, tf, GEC):
    yol = f"ict/kayit_{pz}_{tf}.json"
    simdi = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    K = _onceki(yol) or {"acik": [], "kapali": [], "bekleyen": [], "baslama": simdi}
    V, tz = veri(pz, tf)
    _ref(V, pz, tf)
    acik = {x["id"]: x for x in K.get("acik", [])}; kapali = K.get("kapali", []); bek = {x["id"]: x for x in K.get("bekleyen", [])}
    # META-ETİKETLEME (meta_etiket.py): yalnız sızıntısız testi GEÇTİYSE; testteki aynı özellik fonksiyonu, eşiğin altındaki sinyal elenir
    META = None
    if pz == "kripto" and tf == "G":
        try:
            M_ = _onceki("degerlendirme/meta_etiket.json") or {}
            if M_.get("karar") == "geçti" and M_.get("sizintisiz") and "BTC/USDT" in V:
                import meta_etiket as ME
                b_ = V["BTC/USDT"]; KUR_ = [tuple(z) for z in M_["kurallar"]]
                META = {"M": M_["canli"], "kur": KUR_, "gen": ME.genislik_serisi(V), "BTC": {1: ME.btc_ozellik(b_), -1: ME.btc_ozellik(IK.ayna(b_))}, "skor": {}}
                print("meta-etiketleme süzgeci açık:", KUR_)
        except Exception as ex: print("meta-etiketleme yüklenemedi:", str(ex)[:80]); META = None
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
                Ef = min(o[dolum], E)
                if Ef <= S: bek.pop(b["id"]); continue   # boşlukla stopun da altında açıldı: testte (braket → None) işlem yok; canlıda bütün piyasanın taramasını düşürüyordu
                g = Ef if b["yon"] > 0 else 1 / Ef; rp = abs(g - b["stop"]) / g
                x = {**b, "giris": g, "risk_yuzde": round(rp, 5), "dolum_mum": str(ix[dolum]), "limit": True, "acilis": _utc(ix[dolum], tz),
                     "oto": bool(b.get("oto")) and (b["model"], pz, tf, "uzun" if b["yon"] > 0 else "kisa") in GEC,   # emir beklerken kural testten düştüyse oto hesap girmez
                     "durum": "açık", "hedefler": [b["hedef_erl"]] if b.get("hedef_erl") else [g * (1 + b["yon"] * 2 * rp), g * (1 + b["yon"] * 4 * rp)], "stop_guncel": b["stop"]}
                bek.pop(b["id"]); x = degerle(x, d); yeni += 1
                if x["durum"] == "kapandı": kapali.append(x); kap += 1
                else: acik[x["id"]] = x
        # 2) açık işlemler
        for x in [x for x in acik.values() if x["kod"] == kod]:
            x = degerle(x, d)
            if x["durum"] == "kapandı": kapali.append(x); acik.pop(x["id"]); kap += 1
        # 3) son kapanmış mumlarda yeni kurulum (ilk çalışmada yalnız işaretlenir: geçmişe dönük işlem yazılmaz)
        for model in list(TF_MODEL[tf]) + sorted({m_ for m_, p_, t_, _ in EK_IZLE if p_ == pz and t_ == tf}):   # + gölge ek modeller
            for yon in (1, -1):
                dd = d if yon > 0 else IK.ayna(d)
                if yon < 0: dd.attrs.update(d.attrs); dd.attrs["ayna"] = True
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
                    if "hedef" in k and not k["hedef"] >= E_l + IK.ERL_MIN_R * (E_l - k["S"]): continue   # ERL: karşı likidite 1R'den yakın
                    St = float(k["S"] if yon > 0 else 1 / k["S"])
                    x = {"id": sid, "kod": kod, "yon": yon, "model": model, "tf": tf, "pz": pz, "stop": St, "stop_guncel": St, "puan": 70,
                         "oto": (model, pz, tf, "uzun" if yon > 0 else "kisa") in GEC, "ileri": (model, pz, tf, "uzun" if yon > 0 else "kisa") in ILERI, "R": 0.0, "kalan": 1.0, "R_gercek": 0.0, "asama": 0,
                         "sinyal_mum": str(ix[k["k"]]), "ad": f"ICT · {IK.AD[model]} · {TF_AD[tf]} {'AL' if yon > 0 else 'SAT'}"}
                    for a in ("son_t", "gec_t"):
                        if a in k: x[a] = str(k[a])
                    for a in ("tut", "gec_n"):
                        if a in k: x[a] = int(k[a])
                    og = OGREN.get((model, pz, tf, "uzun" if yon > 0 else "kisa"))
                    if og and x["oto"]:
                        try:
                            p_ = olasilik(og, dd, k["k"], (E_l - k["S"]) / E_l); x["olasilik"] = round(p_, 3)
                            if p_ < og["esik"]: x["oto"] = False; x["elendi"] = f"öğrenen katman: olasılık {p_:.2f} < eşik {og['esik']:.2f}"
                        except Exception as ex: print("öğrenen", model, kod, str(ex)[:60])
                    if META and x["oto"] and (model, yon) in META["kur"]:
                        try:
                            import meta_etiket as ME, teknik_kutuphane as TK
                            sk_ = META["skor"].get((kod, yon))
                            if sk_ is None: sk_ = META["skor"][(kod, yon)] = TK.skor_serisi(dd)
                            p_ = ME.olasilik(META["M"], ME.ozellik(dd, k["k"], (E_l - k["S"]) / E_l, model, yon, META["BTC"], META["gen"], META["kur"], sk_))
                            x["meta_olasilik"] = round(p_, 3)
                            if p_ < META["M"]["esik"]: x["oto"] = False; x["elendi"] = f"meta-etiketleme: olasılık {p_:.2f} < eşik {META['M']['esik']:.2f}"
                        except Exception as ex: print("meta", model, kod, str(ex)[:60])
                    if "hedef" in k: x["hedef_erl"] = float(k["hedef"] if yon > 0 else 1 / k["hedef"])
                    if k["tip"] == "acilis":
                        g = float(d["Close"].iloc[k["k"]]); rp = abs(g - St) / g
                        if not ((g - St) * yon > 0): continue
                        x.update({"giris": g, "risk_yuzde": round(rp, 5), "acilis": simdi, "durum": "açık", "son_fiyat": g,
                                  "hedefler": [x["hedef_erl"]] if "hedef_erl" in x else [g * (1 + yon * 2 * rp), g * (1 + yon * 4 * rp)]})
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
