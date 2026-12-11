# -*- coding: utf-8 -*-
"""ÇOK ZAMAN DİLİMLİ (MTF) KALDIRAÇLI KRİPTO — yön ve bölge GÜNLÜK grafikten, giriş 1 SAATLİK ya da 4 SAATLİK mumdan.

Neden: gün içi grafikte FiboAyna tetikleri tek başına maliyeti çıkaramadı (fibo_gunici.yml); günlükte ise bazı tetikler sınamayı
geçti ama stop uzak olduğu için kaldıraç kullanılamıyordu. Burada günlük kurulum beklenir, giriş kısa grafikte "küçük yapı
kırılımı" ile yapılır → stop yakın, kaldıraç güvenli.

Günlük kurulum: FiboAyna fabrikasının kripto bölge raporunda (bulten/fibo/bolge_kripto.json) testi geçen tetikler — tek başına
geçenler ya da geçen filtre kombinasyonuyla. Kurulum 3 gün geçerli.
Giriş (AL; SAT aynası): kısa grafikte kapanış son 6 mumun en yükseğinin üstüne çıkar. Giriş o kapanış; stop = son 6 mumun dibi
− ¼ ATR(14); günlük kurulumun stopu kapanışla kırılırsa kurulum iptal. Hedef-1 1,5R'de yarısı kapanır, stop girişe çekilir;
hedef-2 3R; en çok 72 mum (1 s) / 30 mum (4 s). Aynı mumda stop ve hedef → stop (temkinli).
Maliyet R'den düşülür: piyasa emri (gidiş-dönüş %0,14: komisyon %0,05 × 2 + kayma %0,02 × 2) ve limit emir (%0,04: %0,02 × 2).
Kaldıraç oto_sanal.kaldirac_sec: stopta marjinin en fazla yarısı, tasfiye ≥ 1,5 × stop mesafesi (5/10/20x).

python mtf.py test <cikti>   → mtf/test.json (geçmiş: günlük panel olayları + Binance gün içi mumlar)
python mtf.py canli <cikti>  → oto/mtf1s_kripto_vadeli.json, oto/mtf4s_kripto_vadeli.json (saatlik; sanal, emir yok)
Yatırım tavsiyesi değildir."""
import datetime as dt
import json
import os
import sys
import time

import numpy as np
import pandas as pd

TF = {"1h": {"ms": 3_600_000, "pencere": 72, "tut": 72, "ad": "1 saat"}, "4h": {"ms": 14_400_000, "pencere": 18, "tut": 30, "ad": "4 saat"}}
GERI, GECERLI_GUN = 6, 3
MALIYET = {"piyasa": 0.0014, "limit": 0.0004}


def _klines(baz, tf, bas_ms, limit=1000):
    import bist_kripto as KR
    r = KR._get(f"{KR.BINANCE}/klines", symbol=f"{baz}USDT", interval=tf, startTime=int(bas_ms), limit=limit)
    if not r: return None
    d = pd.DataFrame(r).iloc[:, :6]; d.columns = ["t", "Open", "High", "Low", "Close", "Volume"]
    d.index = pd.to_datetime(d["t"], unit="ms"); return d[["Open", "High", "Low", "Close"]].astype(float)


def _atr(d, n=14):
    pc = d["Close"].shift(1)
    tr = pd.concat([d["High"] - d["Low"], (d["High"] - pc).abs(), (d["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n, min_periods=5).mean()


def giris_bul(d, yon, gun_stop, bas, pencere):
    """d: gün içi mumlar; bas: kurulumdan sonraki ilk mumun konumu. → (konum, giriş, stop) ya da None."""
    H, L, C = d["High"].to_numpy(), d["Low"].to_numpy(), d["Close"].to_numpy(); A = _atr(d).to_numpy()
    for j in range(max(bas, GERI), min(len(d), bas + pencere)):
        if yon > 0 and C[j] < gun_stop: return None              # günlük kurulum bozuldu
        if yon < 0 and C[j] > gun_stop: return None
        tepe, dip = H[j - GERI:j].max(), L[j - GERI:j].min()
        if yon > 0 and C[j] > tepe:
            st = min(L[j - GERI + 1:j + 1].min(), dip) - 0.25 * (A[j] if np.isfinite(A[j]) else 0)
            if st < C[j]: return j, float(C[j]), float(st)
        if yon < 0 and C[j] < dip:
            st = max(H[j - GERI + 1:j + 1].max(), tepe) + 0.25 * (A[j] if np.isfinite(A[j]) else 0)
            if st > C[j]: return j, float(C[j]), float(st)
    return None


def yonet(d, j, yon, g, st, tut):
    """Girişten sonra işlem: → (R brüt, mum sayısı, sebep)."""
    R0 = abs(g - st); h1, h2 = g + yon * 1.5 * R0, g + yon * 3 * R0; stop = st; yarim = False
    H, L, O, C = d["High"].to_numpy(), d["Low"].to_numpy(), d["Open"].to_numpy(), d["Close"].to_numpy()
    for k in range(j + 1, min(len(d), j + 1 + tut)):
        vur = L[k] <= stop if yon > 0 else H[k] >= stop
        if vur:
            cik = O[k] if (O[k] < stop if yon > 0 else O[k] > stop) else stop
            r = (cik - g) * yon / R0
            return (0.5 * 1.5 + 0.5 * r if yarim else r), k - j, "stop" if not yarim else "giriş"
        ulas = (lambda x: H[k] >= x) if yon > 0 else (lambda x: L[k] <= x)
        if not yarim and ulas(h1): yarim = True; stop = g
        if yarim and ulas(h2): return 0.5 * 1.5 + 0.5 * 3.0, k - j, "hedef-2"
    k = min(len(d) - 1, j + tut)
    if k <= j or j + tut >= len(d): return None
    r = (C[k] - g) * yon / R0
    return (0.5 * 1.5 + 0.5 * r if yarim else r), k - j, "süre"


def kaldirac(stop_yuzde):
    import oto_sanal as OS
    return OS.kaldirac_sec(stop_yuzde)


# ------------------------------------------------------------------ geçmiş testi
def gecen_kurallar(BR):
    """bölge raporundan testi geçen (tetik, filtreler, yön) listesi."""
    K = []
    for t, v in (BR.get("ozet") or {}).items():
        yon = 1 if t.startswith("A_") else -1
        if v.get("gecer"): K.append((t, (), yon, v.get("ad")))
        k = v.get("kombinasyon") or {}
        if k.get("gecer") and k.get("filtre"): K.append((t, tuple(k["filtre"]), yon, v.get("ad") + " + " + " + ".join(k.get("filtre_ad") or [])))
    return K


def test(cikti, panel_klasor="panel"):
    import glob
    import uzman_ekibi as U
    BR = U.al("fibo/bolge_kripto.json") or {}
    K = gecen_kurallar(BR)
    print("geçen günlük kurallar:", [k[3] for k in K])
    P = pd.concat([pd.read_pickle(p) for p in sorted(glob.glob(os.path.join(panel_klasor, "**", "panel_kripto_*.pkl.gz"), recursive=True))], ignore_index=True)
    P = P[(P["tarih"].astype(str) >= "2022-01-01") & ~P["kod"].astype(str).str.contains("@")]
    olay = []
    for t, fl, yon, ad in K:
        if t not in P: continue
        m = P[t] == 1
        for f in fl:
            if f in P: m &= P[f] == 1
        for _, r in P[m].iterrows():
            sp = float(r["stop_al" if yon > 0 else "stop_sat"]) if pd.notna(r.get("stop_al" if yon > 0 else "stop_sat")) else np.nan
            olay.append({"kod": r["kod"], "tarih": str(r["tarih"])[:10], "yon": yon, "kural": ad, "gun_stop_y": sp,
                         "gun_R": {c[3:]: float(r[c]) for c in P.columns if c.startswith(("RA_" if yon > 0 else "RS_")) and pd.notna(r[c])}})
    olay = sorted({(o["kod"], o["tarih"], o["yon"]): o for o in olay}.values(), key=lambda o: o["tarih"])
    EN_COK = int(os.environ.get("MTF_EN_COK", "2500"))
    if len(olay) > EN_COK:     # süre sınırı: zamana yayılmış eşit aralıklı örnek (seçim yanlılığı yok)
        olay = [olay[int(i)] for i in np.linspace(0, len(olay) - 1, EN_COK)]
    print("olay:", len(olay), flush=True)
    from concurrent.futures import ThreadPoolExecutor
    def indir(o):
        baz = o["kod"].split("/")[0]; gun = pd.Timestamp(o["tarih"]); out = {}
        for tf in TF:
            try: out[tf] = _klines(baz, tf, (gun - pd.Timedelta(days=3)).value // 10**6)
            except Exception: out[tf] = None
        return out
    with ThreadPoolExecutor(8) as ex: MUM = list(ex.map(indir, olay))
    sonuc = {tf: [] for tf in TF}; gunluk = []
    for n_, o in enumerate(olay):
        gun = pd.Timestamp(o["tarih"])
        # günlük giriş (kıyas): fabrikanın en iyi çıkışıyla, piyasa emri maliyetiyle
        en = (BR.get("ozet") or {}).get(next((t for t, fl, y, a in K if a == o["kural"]), ""), {}).get("cikis")
        if en in o["gun_R"] and o["gun_stop_y"] and o["gun_stop_y"] > 0:
            gunluk.append({"R": o["gun_R"][en] - MALIYET["piyasa"] / o["gun_stop_y"], "stop": o["gun_stop_y"], "yil": o["tarih"][:4]})
        for tf, c in TF.items():
            try:
                d = MUM[n_].get(tf)
                if d is None or len(d) < 60: continue
                kapanis_gun = d[d.index < gun + pd.Timedelta(days=1)]
                if not len(kapanis_gun): continue
                C_gun = float(kapanis_gun["Close"].iloc[-1])
                gun_stop = C_gun * (1 - o["yon"] * (o["gun_stop_y"] if o["gun_stop_y"] == o["gun_stop_y"] else 0.1))
                bas = int(d.index.searchsorted(gun + pd.Timedelta(days=1)))      # günlük mum kapandıktan sonraki ilk gün içi mum
                gi = giris_bul(d, o["yon"], gun_stop, bas, c["pencere"])
                if not gi: continue
                j, g, st = gi; y = yonet(d, j, o["yon"], g, st, c["tut"])
                if not y: continue
                sy = abs(g - st) / g
                sonuc[tf].append({"R": y[0], "stop": sy, "mum": y[1], "sebep": y[2], "yil": o["tarih"][:4], "kural": o["kural"], "L": kaldirac(sy) or 0})
            except Exception as x:
                print("hata", o["kod"], tf, str(x)[:60])
        if n_ % 100 == 0: print(n_, "/", len(olay), flush=True)
    def ozet(L, maliyet):
        if len(L) < 10: return None
        R = np.array([x["R"] - maliyet / max(x["stop"], 0.002) for x in L]); Ls = np.array([x.get("L", 0) for x in L], float)
        S = np.array([x["stop"] for x in L]); ok = Ls > 0
        mg = R[ok] * S[ok] * Ls[ok]
        yil = {}
        for x, r in zip(L, R): yil.setdefault(x["yil"], []).append(r)
        return {"n": len(L), "ort_R": round(float(R.mean()), 3), "isabet": round(float((R > 0).mean()), 3),
                "t": round(float(R.mean() / (R.std(ddof=1) / np.sqrt(len(R)))), 2) if R.std() > 0 else None,
                "ort_stop": round(float(np.median(S)), 4), "kaldirac_uygun": round(float(ok.mean()), 3),
                "ort_kaldirac": round(float(Ls[ok].mean()), 1) if ok.any() else None,
                "ort_marjin_getiri": round(float(mg.mean()), 4) if ok.any() else None,
                "yil": {k: {"n": len(v), "ort_R": round(float(np.mean(v)), 3)} for k, v in sorted(yil.items())}}
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kurallar": [k[3] for k in K], "olay": len(olay),
           "gunluk_giris": {"piyasa": ozet([dict(x, R=x["R"] + MALIYET["piyasa"] / x["stop"]) for x in gunluk], MALIYET["piyasa"]) if gunluk else None},
           "mtf": {tf: {m: ozet(sonuc[tf], v) for m, v in MALIYET.items()} for tf in TF}}
    for tf in TF:
        L = out["mtf"][tf]["limit"] or {}; Pm = out["mtf"][tf]["piyasa"] or {}
        yy = [v["ort_R"] for v in (L.get("yil") or {}).values() if v["n"] >= 10]
        out["mtf"][tf]["gecer"] = bool(L and (L.get("ort_R") or 0) > 0.1 and (L.get("t") or 0) >= 2 and yy and sum(r > 0 for r in yy) >= len(yy) - 1)
        out["mtf"][tf]["gecer_piyasa"] = bool(Pm and (Pm.get("ort_R") or 0) > 0.1 and (Pm.get("t") or 0) >= 2)
    os.makedirs(os.path.join(cikti, "mtf"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "mtf", "test.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({tf: {m: (v or {}).get("ort_R") if isinstance(v, dict) else v for m, v in d.items()} for tf, d in out["mtf"].items()}, ensure_ascii=False))
    print("günlük giriş:", (out["gunluk_giris"]["piyasa"] or {}).get("ort_R"))


# ------------------------------------------------------------------ canlı (saatlik)
def _ozet(S):
    import bolge_radar as BRD
    return BRD._ozet(S)


def canli(cikti):
    import uzman_ekibi as U
    simdi = dt.datetime.now(dt.timezone.utc); sz = simdi.isoformat(timespec="minutes")
    RD = U.al("radar/kripto.json") or {}
    BR = U.al("fibo/bolge_kripto.json") or {}
    K = gecen_kurallar(BR); TST = U.al("mtf/test.json") or {}
    os.makedirs(os.path.join(cikti, "oto"), exist_ok=True)
    gecerli_t = {t for t, fl, y, a in K if not fl}                 # canlı radar filtre bitlerini taşımaz: tek başına geçen tetikler
    for tf, c in TF.items():
        ad = "mtf" + {"1h": "1s", "4h": "4s"}[tf]
        S = __import__("oto_sanal")._defter(f"oto/{ad}_kripto_vadeli.json") or {   # klondan (taze): oto_sanal'ın canlı stop kapanışları ezilmesin"kaynak": ad, "hesap": "kripto_vadeli", "para": "USDT", "baslangic": 1000.0, "nakit": 1000.0,
                                                    "acik": [], "kapali": [], "egri": [], "alinan": [], "atlanan": [], "kurulum": {},
                                                    "baslama": simdi.date().isoformat()}
        # defter denetimi: nakit = başlangıç + kapananların kâr/zararı − açık marjinler (kapali listesi kırpılmaz)
        nk = S["baslangic"] + sum(p.get("kar") or 0 for p in S["kapali"]) - sum(p["tutar"] for p in S["acik"])
        if abs(nk - S["nakit"]) > 0.01:
            print(f"{ad}: nakit defteri onarıldı {S['nakit']:.2f} → {nk:.2f}"); S["nakit"] = nk
            S["egri"] = []                     # eski eğri yanlış nakitle çizildi: bugünden yeniden başlar
        # 1) yeni günlük kurulumlar (radar)
        for kod, h in (RD.get("radar") or {}).items():
            if "@" in kod: continue
            for e in h["olaylar"]:
                if e["tetik"] not in gecerli_t or e.get("devam"): continue
                yon = -1 if e.get("sat") else 1; key = f"{kod}|{e['tetik']}|{h['tarih']}"
                if key in S["kurulum"] or key in S["alinan"]: continue
                ku = h.get("kurulum") or {}
                gst = ku.get("stop") if ku and ku.get("yon") == yon else (e["alt"] if yon > 0 else e["ust"])
                OS_ = __import__("oto_sanal")
                if str(kod).split("/")[0].upper() in OS_.VADELISIZ or not OS_.vadeli_var(kod): continue   # vadeli sözleşmesi yok (OKX / Hyperliquid)
                S["kurulum"][key] = {"kod": kod, "yon": yon, "tetik": e["tetik"], "ad": e["bolge"] + " · " + e["olay"], "tarih": h["tarih"], "gun_stop": gst}
        # 2) kurulumlarda giriş ara
        for key, k in list(S["kurulum"].items()):
            if (simdi.date() - dt.date.fromisoformat(k["tarih"])).days > GECERLI_GUN:
                S["kurulum"].pop(key); S["alinan"].append(key); continue
            if any(p["kod"] == k["kod"] for p in S["acik"]) or len(S["acik"]) >= 5 or S["nakit"] < 200: continue
            try:
                gun = pd.Timestamp(k["tarih"]); d = _klines(k["kod"].split("/")[0], tf, (gun - pd.Timedelta(days=3)).value // 10**6)
                d = d[d.index + pd.Timedelta(milliseconds=c["ms"]) <= pd.Timestamp(simdi.replace(tzinfo=None))]       # yalnız kapanmış mumlar
                bas = int(d.index.searchsorted(gun + pd.Timedelta(days=1)))
                gi = giris_bul(d, k["yon"], float(k["gun_stop"]), bas, c["pencere"])
            except Exception as x:
                print("mtf", k["kod"], str(x)[:60]); continue
            if gi is None:
                if len(d) - bas >= c["pencere"]: S["kurulum"].pop(key); S["alinan"].append(key)
                continue
            j, g, st = gi
            if len(d) - 1 - j > 2:                                   # giriş mumu çok eskide kaldı (çalışma kaçtı): geç girme
                S["kurulum"].pop(key); S["alinan"].append(key); S["atlanan"] = (S["atlanan"] + [{"id": key, "kod": k["kod"], "neden": "giriş mumu kaçırıldı"}])[-60:]; continue
            sy = abs(g - st) / g; L = __import__("oto_sanal").vadeli_boyut(sy, 0.0007, 200.0)[1]
            S["kurulum"].pop(key); S["alinan"].append(key)
            if not L:
                S["atlanan"] = (S["atlanan"] + [{"id": key, "kod": k["kod"], "neden": f"stop çok uzak (%{sy * 100:.1f})"}])[-60:]; continue
            R0 = abs(g - st)
            if __import__("strateji_yoneticisi").durum(ad + "_kripto_vadeli") in ("kapalı", "askıda"):   # strateji yöneticisi yeni işleme izin vermiyor
                S["atlanan"] = (S["atlanan"] + [{"id": key, "kod": k["kod"], "neden": "strateji yöneticisi: hesap " + __import__("strateji_yoneticisi").durum(ad + "_kripto_vadeli")}])[-60:]; continue
            ce = __import__("oto_sanal").cro_engel(S, S["baslangic"], sz)
            if ce: S["atlanan"] = (S["atlanan"] + [{"id": key, "kod": k["kod"], "neden": ce}])[-60:]; continue
            ozk = S["nakit"] + sum(p["tutar"] + (p.get("kar_simdi") or 0) for p in S["acik"])
            tutar, L, ned = __import__("oto_sanal").vadeli_boyut(sy, 0.0007, 200.0, ozk)     # stopta ≈10 $ (hesabın en çok %2'si), canlıda 15 $ tavan
            if tutar is None:
                S["atlanan"] = (S["atlanan"] + [{"id": key, "kod": k["kod"], "neden": ned}])[-60:]; continue
            S["nakit"] -= tutar
            S["acik"].append({"id": key, "kod": k["kod"], "ad": k["ad"], "tetik": k["tetik"], "yon": k["yon"], "giris": g, "stop": st, "stop0": st,
                              "hedef": [g + k["yon"] * 1.5 * R0, g + k["yon"] * 3 * R0], "risk_yuzde": round(sy, 5), "tutar": tutar, "kom": 0.0007,
                              "kaldirac": L, "acilis": sz, "son_t": int(d.index[j].value // 10**6), "mum_sayisi": 0, "R_simdi": 0.0, "kar_simdi": 0.0})
        # 3) açık işlemleri yeni gün içi mumlarla yönet
        kalan = []
        for p in S["acik"]:
            try:
                d = _klines(p["kod"].split("/")[0], tf, p["son_t"] + c["ms"])
                d = d[d.index + pd.Timedelta(milliseconds=c["ms"]) <= pd.Timestamp(simdi.replace(tzinfo=None))] if d is not None else None
            except Exception:
                d = None
            kapat = None
            for t_, m in (d.iterrows() if d is not None else []):
                p["son_t"] = int(t_.value // 10**6); p["mum_sayisi"] += 1; y = p["yon"]
                if (m["Low"] <= p["stop"]) if y > 0 else (m["High"] >= p["stop"]):
                    gec = (m["Open"] < p["stop"]) if y > 0 else (m["Open"] > p["stop"])
                    kapat = (m["Open"] if gec else p["stop"], "stop" if not p.get("h1") else "giriş"); break
                ul = (lambda x: m["High"] >= x) if y > 0 else (lambda x: m["Low"] <= x)
                if not p.get("h1") and ul(p["hedef"][0]):
                    p["h1"] = True; p["kar_alinan"] = round(_kar(p, p["hedef"][0], 0.5), 2); p["stop"] = p["giris"] if p.get("kilit") is None or (p["giris"] - p["kilit"]) * p["yon"] >= 0 else p["kilit"]   # kâr kilidi gevşemez
                if p.get("h1") and ul(p["hedef"][1]): kapat = (p["hedef"][1], "hedef-2"); break
                if p["mum_sayisi"] >= c["tut"]: kapat = (m["Close"], "süre doldu"); break
                p["fiyat"] = float(m["Close"])
            if kapat:
                fiy, seb = kapat; oran = 0.5 if p.get("h1") else 1.0
                kar = (p.get("kar_alinan") or 0) + _kar(p, fiy, oran)
                kar -= _fonlama(p, fiy)                                   # gerçek fonlama (Binance / OKX geçmişi)
                S["nakit"] += p["tutar"] + kar                            # marjin + kâr/zarar nakde döner
                r0 = abs(p["giris"] - p["stop0"]); R = (fiy - p["giris"]) * p["yon"] / r0
                if p.get("h1"): R = 0.75 + 0.5 * R
                S["kapali"].append({**{k_: v for k_, v in p.items() if k_ not in ("kar_simdi", "R_simdi")}, "cikis": fiy, "kar": round(kar, 2), "R": round(R, 2),
                                    "getiri": round(kar / p["tutar"], 4), "sebep": seb, "kapanis": sz})
            else:
                f_ = p.get("fiyat", p["giris"])
                p["kar_simdi"] = round((p.get("kar_alinan") or 0) + _kar(p, f_, 0.5 if p.get("h1") else 1.0) - _fonlama(p, f_), 2)
                p["R_simdi"] = round((f_ - p["giris"]) * p["yon"] / abs(p["giris"] - p["stop0"]), 2); kalan.append(p)
        S["acik"] = kalan; S["alinan"] = S["alinan"][-800:]
        S["ozet"] = _ozet(S); S["zaman"] = sz
        S["kurallar"] = {"baslangic": 1000.0, "tutar": 200.0, "maks": 5, "kom": 0.0007, "vadeli": True,
                         "giris": f"Günlük grafikte testi geçen bölge / Boğa kurulumu (3 gün geçerli) + {c['ad']}lik mumda son {GERI} mumun tepesi (SAT: dibi) kırılınca",
                         "cikis": f"stop son {GERI} mumun dibi − ¼ ATR · hedef-1 1,5R'de yarısı ve stop girişe · hedef-2 3R · en çok {c['tut']} mum",
                         "kaldirac": "5x/10x/20x içinden: stopta marjin kaybı ≤ %50 ve tasfiye ≥ 1,5 × stop mesafesi olan en yüksek",
                         "test": (TST.get("mtf") or {}).get(tf)}
        json.dump(S, open(os.path.join(cikti, "oto", f"{ad}_kripto_vadeli.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"),
                  default=lambda x: x.item() if hasattr(x, "item") else str(x))
        print(ad, "kurulum", len(S["kurulum"]), "açık", len(S["acik"]), "kapanan", len(S["kapali"]), "özkaynak", S["ozet"]["ozkaynak"])


def _fonlama(p, fiyat):
    try:
        import vadeli_sim as VS
        VS.isle(p, float(fiyat))
    except Exception as x:
        print("fonlama", p.get("kod"), str(x)[:60])
    return p.get("fonlama", 0.0)


def _kar(p, fiyat, oran=1.0):
    L = p.get("kaldirac") or 1; g = (fiyat / p["giris"] - 1) * p["yon"]
    return max(-p["tutar"] * oran, p["tutar"] * oran * (L * g - 2 * p["kom"] * L))


if __name__ == "__main__":
    mod = sys.argv[1] if len(sys.argv) > 1 else "canli"
    (test if mod == "test" else canli)(sys.argv[2] if len(sys.argv) > 2 else "cikti", *sys.argv[3:])
