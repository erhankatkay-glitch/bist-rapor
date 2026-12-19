# -*- coding: utf-8 -*-
"""ICT eğitim serisinin (Bölüm 1–18 + Universal Model) mekanik kurallarının 4 piyasada sınanması.
Kurallar: ict_kural.py. Sınama (hepsi şart, çok aday denendiği için t eşiği 2,5):
  - En az 30 işlem
  - Rastgele kıyas: her işlem aynı varlıkta, RASTGELE bir mumda, aynı stop mesafesi, aynı çıkış kuralı ve aynı en uzun süreyle
    açılsa → stratejinin ortalama R'si rastgele ortalamanın tek yönlü %95 güven sınırını geçmeli (zamanlama gerçekten bir şey katıyor mu?)
  - t ≥ 2,5 (işlem başı net R; aynı hafta açılan işlemler bağımlı sayılır → haftaya göre kümelenmiş standart hata)
  - İki dönemde de artı: günlük veride ≤2023 / 2024+; kısa gün içi veride ilk yarı / ikinci yarı
  - Maliyet iki katında da artı
Maliyet (gidiş-dönüş, komisyon + kayma): oto hesapların kendi maliyeti — BIST %0,4, ABD/emtia/kripto spot %0,2, kripto vadeli %0,1.
Gün içi ABD/emtia vadelileri (ES, NQ, GC, CL…) için gerçekçi vadeli maliyeti %0,03 ayrıca yazılır; karar hesabın maliyetiyle.
Çıktı: bulten/degerlendirme/ict.json. Kullanım: python ict_test.py <cikti>"""
import datetime as dt
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

import ict_kural as IK

NY = "America/New_York"
MAL = {"bist": 0.004, "abd": 0.002, "emtia": 0.002, "kripto": 0.001}
VADELI_MAL = 0.0003
KRIPTO_1S = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "LTC", "TRX", "BCH"]
KRIPTO_5D = ["BTC", "ETH", "SOL", "XRP", "BNB"]
ABD_VAD = ["ES=F", "NQ=F", "YM=F", "RTY=F"]
EMTIA_VAD = ["GC=F", "SI=F", "CL=F", "NG=F", "HG=F", "PL=F", "BZ=F"]
BIST_1S = ["THYAO", "ASELS", "GARAN", "AKBNK", "ISCTR", "YKBNK", "KCHOL", "SAHOL", "BIMAS", "EREGL", "TUPRS", "SISE", "FROTO", "PGSUS",
           "TCELL", "SASA", "HEKTS", "PETKM", "TOASO", "EKGYO", "ARCLK", "ENKAI", "VAKBN", "HALKB", "MGROS", "TTKOM", "ULKER", "KRDMD", "ASTOR", "XU100"]


def log(*a): print(*a, flush=True)


# ------------------------------------------------------------------ veri
def binance(baz, aralik, bas):
    import bist_kripto as KR
    t0 = int(pd.Timestamp(bas).timestamp() * 1000); son = None; out = []
    for _ in range(600):
        prm = {"symbol": f"{baz}USDT", "interval": aralik, "limit": 1000}
        if son: prm["endTime"] = son
        k = KR._get(f"{KR.BINANCE}/klines", **prm)
        if not k: break
        out = k + out; son = k[0][0] - 1
        if k[0][0] <= t0 or len(k) < 1000: break
        time.sleep(0.05)
    df = pd.DataFrame([r[:6] for r in out], columns=["t", "Open", "High", "Low", "Close", "Volume"])
    df.index = pd.DatetimeIndex(pd.to_datetime(df["t"].to_numpy(dtype="int64"), unit="ms", utc=True)).tz_convert(NY).tz_localize(None)
    df = df[["Open", "High", "Low", "Close"]].astype(float)
    df = df[~df.index.duplicated()]
    return df[df.index >= pd.Timestamp(bas)]


def yf_ici(sem, aralik, sure, tz):
    import yfinance as yf
    out = {}
    for _ in range(2):
        eksik = [s for s in sem if s not in out]
        if not eksik: break
        v = yf.download(eksik, period=sure, interval=aralik, auto_adjust=True, progress=False, group_by="ticker", threads=True)
        for s in eksik:
            try:
                d = (v[s] if isinstance(v.columns, pd.MultiIndex) else v).dropna(subset=["Close"]).copy()
                ix = d.index if d.index.tz is not None else d.index.tz_localize("UTC")
                d.index = ix.tz_convert(tz).tz_localize(None)
                d = d[(d["High"] > 0) & (d["Low"] > 0)][["Open", "High", "Low", "Close"]].astype(float)
                if len(d) > 300: out[s] = d
            except Exception as x:
                log("veri", s, str(x)[:80])
        time.sleep(3)
    return out


# ------------------------------------------------------------------ sınama
TERS = os.environ.get("ICT_TERS") == "1"   # 12.12.2026 kullanıcı fikri: kuralın kurulumunda TERS yöne işlem (aynı giriş, aynı stop mesafesi karşıda,
#                                          aynı hedef çarpanı ve süre). Sonuçlar ayrı dosyaya (ict_ters.json); canlıyı etkilemez.


def _ters_r(o, h, l, c, x):
    """Kurulumun ters işlemi: uzun uzayda kısa = aynalı (1/fiyat) uzayda uzun. Stop % aynı, ERL hedefi aynı R çarpanıyla karşı tarafta."""
    om, hm, lm, cm = 1 / o, 1 / l, 1 / h, 1 / c
    Em = 1 / x["E"]; rf = x["risk"]; Sm = Em / (1 + rf)
    hd = None if not x.get("hR") else (Em / (1 - x["hR"] * rf) if x["hR"] * rf < 0.95 else None)
    res = IK.braket(om, hm, lm, cm, x["gi"], Em, Sm, x.get("son", min(x["gi"] + x["m"], len(o) - 1)), limit=bool(x.get("lim")), hedef=hd)
    return None if res is None else (res[0], (Em - Sm) / Em, res[1])


_EVREN = {}   # "pz:kod" → o tarihteki evren maskesi (bool dizi)


def degerlendir(V, model, pz, tf, yon, mal, donem="yil", rng=None, vadeli_mal=None, saat=None, topla=None):
    """topla: liste verilirse her işlem (x, net R, giriş uzayındaki mum tablosu) eklenir (meta_etiket.py havuzu için; sonuç değişmez)."""
    rng = rng or np.random.default_rng(5); T, P = [], []
    for kod, d0 in V.items():
        d = d0 if yon == "uzun" else IK.ayna(d0)
        if d is not d0: d.attrs.update(d0.attrs); d.attrs["ayna"] = True
        fn = IK.MODELLER[model]
        try:
            K = fn(d, saat) if (model == "PO3" and saat) else fn(d)
            L = IK.uygula(d, K)
        except Exception as x:
            log("model", model, kod, str(x)[:80]); continue
        if not L: continue
        ev_ = _EVREN.get(d0.attrs.get("evren_k"))   # 19.12: kripto bütün evren → yalnız o TARİHTE hacme göre ilk 70'teyken girilen işlemler (likit, hayatta kalma yanlılığı yok)
        if ev_ is not None:
            L = [x for x in L if 0 <= x.get("gi", -1) < len(ev_) and ev_[x["gi"]]]
            if not L: continue
        if TERS:   # her kurulumun ters işlemi (aynı giriş anı)
            o_, h_, l_, c_ = IK.diziler(d); L2 = []
            for x in L:
                tr_ = _ters_r(o_, h_, l_, c_, x)
                if tr_ is not None: L2.append({**x, "r": tr_[0], "risk": tr_[1], "ci": tr_[2]})   # çıkış mumu da tersin kendi çıkışı
            L = L2
            if not L: continue
        cc = d["Close"].to_numpy(float); e50 = pd.Series(cc).ewm(span=50, adjust=False).mean().to_numpy()
        dd = pd.Series(cc).diff(); up = dd.clip(lower=0).ewm(alpha=1 / 14).mean(); dn = (-dd.clip(upper=0)).ewm(alpha=1 / 14).mean()
        rs = (100 - 100 / (1 + up / dn.replace(0, np.nan))).fillna(50).to_numpy(); A = IK.atr(d)
        for x in L:
            k_ = x["k"]; x["oz"] = [x["risk"], rs[k_] / 100, cc[k_] / e50[k_] - 1, A[k_] / cc[k_], float(pd.Timestamp(x["t"]).dayofweek) / 6]
            x["kod"] = kod; x["tc"] = str(d.index[min(int(x["ci"]), len(d) - 1)]); T.append(x)   # kapanış zamanı (öğrenen için)
            if topla is not None: x["_d"] = d
        P.append((d, L))
    # rastgele kıyas: her işlem için aynı varlıkta rastgele mumda aynı stop %, aynı çıkış kuralı ve süre (işlem başı `kat` deneme)
    kat = int(min(200, max(8, 300_000 // max(1, len(T))))); rast = []
    for d, L in P:
        o, h, l, c = IK.diziler(d); n = len(o)
        for x in L:
            for b in rng.integers(30, max(31, n - x["m"] - 1), size=kat):
                if TERS:   # rastgele kıyas da ters yönde (aynı stop %, aynı süre)
                    E = 1 / o[b]; hd = E / (1 - x["hR"] * x["risk"]) if x.get("hR") and x["hR"] * x["risk"] < 0.95 else None
                    res = IK.braket(1 / o, 1 / l, 1 / h, 1 / c, b, E, E / (1 + x["risk"]), min(b + x["m"], n - 1), hedef=hd)
                    rast.append((res[0] if res else 0.0) - mal / x["risk"]); continue
                E = o[b]; hd = E * (1 + x["hR"] * x["risk"]) if x.get("hR") else None
                res = IK.braket(o, h, l, c, b, E, E * (1 - x["risk"]), min(b + x["m"], n - 1), hedef=hd)
                rast.append((res[0] if res else 0.0) - mal / x["risk"])
    ozet = {"model": model, "ad": IK.AD[model], "pz": pz, "tf": tf, "yon": yon, "varlik": len(V), "islem": len(T), "maliyet": mal}
    if len(T) < 30: return {**ozet, "karar": "az işlem", "neden": [f"yalnız {len(T)} işlem"]}
    risk = np.array([x["risk"] for x in T]); r = np.array([x["r"] for x in T]); net = r - mal / risk; net2 = r - 2 * mal / risk
    if topla is not None: topla.extend((x, float(v), x.pop("_d", None)) for x, v in zip(T, net))
    # 12.12.2026: günlerce açık kalan işlemler ardışık günlerde aynı fiyat hareketini paylaşır → HAFTAYA göre kümelenmiş hata (+ az küme düzeltmesi)
    import kv_masa_test as KT_
    gun = pd.Series(net - net.mean()).groupby(pd.Index([KT_._kume(x["t"]) for x in T])).sum().to_numpy(); G_ = max(len(gun), 2)
    se = math.sqrt(float((gun ** 2).sum()) * G_ / (G_ - 1)) / len(net)
    t = float(net.mean() / se) if se > 0 else 0.0
    rast = np.array(rast); esik = float(rast.mean() + 1.645 * rast.std(ddof=1) / math.sqrt(len(net)))
    rr = rast
    zaman = np.array([x["t"] for x in T], dtype="datetime64[ns]")
    if donem == "yil":
        m1 = zaman < np.datetime64("2024-01-01"); ad1, ad2 = "≤2023", "2024+"
    else:
        orta = np.sort(zaman)[len(zaman) // 2]; m1 = zaman < orta; ad1, ad2 = "ilk yarı", "ikinci yarı"
    e, s_ = net[m1], net[~m1]
    neden = []
    if net.mean() <= esik: neden.append(f"rastgele girişin %95'ini geçemedi ({net.mean():+.3f}R ≤ {esik:+.3f}R)")
    if t < 2.5: neden.append(f"t {t:.2f} < 2,5")
    if len(e) and e.mean() <= 0: neden.append(f"{ad1} eksi ({e.mean():+.3f}R)")
    if len(s_) and s_.mean() <= 0: neden.append(f"{ad2} eksi ({s_.mean():+.3f}R)")
    if net2.mean() <= 0: neden.append(f"2 kat maliyette eksi ({net2.mean():+.3f}R)")
    if len(e) < 10 or len(s_) < 10: neden.append("dönemlerden birinde 10'dan az işlem")
    kv = {}
    for x, v in zip(T, net): kv.setdefault(x["kod"], []).append(v)
    sonuc = {**ozet, "ort_R": round(float(net.mean()), 3), "t": round(t, 2), "kazanma": round(float((net > 0).mean()), 3),
             "kar_faktoru": round(float(net[net > 0].sum() / -net[net < 0].sum()), 2) if (net < 0).any() else None,
             "rastgele_ort": round(float(rr.mean()), 3), "rastgele_esik95": round(esik, 3),
             "donem1": {"ad": ad1, "n": int(len(e)), "ort_R": round(float(e.mean()), 3) if len(e) else None},
             "donem2": {"ad": ad2, "n": int(len(s_)), "ort_R": round(float(s_.mean()), 3) if len(s_) else None},
             "ort_R_2x": round(float(net2.mean()), 3), "ortanca_stop": round(float(np.median(risk)), 4),
             "ort_sure_mum": round(float(np.mean([x["ci"] - x["gi"] for x in T])), 1),
             "baslangic": str(min(x["t"] for x in T))[:10], "bitis": str(max(x["t"] for x in T))[:10],
             "varlik_R": {k: [len(v), round(float(np.mean(v)), 3)] for k, v in sorted(kv.items(), key=lambda z: -len(z[1]))[:12]},
             "karar": "geçti" if not neden else "kaldı", "neden": neden}
    # Roan kapıları (ek): ileriye yürüyen 6 pencerenin en az 5'i artı · çoklu denemeye göre düzeltilmiş Sharpe (DSR) ≥ 0,95
    sira = np.argsort(zaman); pen = [float(x.mean()) for x in np.array_split(net[sira], 6) if len(x)]
    wf = sum(1 for x in pen if x > 0); dsr = dsr_hesap(net, DENEME, [x["t"] for x in T])
    sonuc.update({"wf_artı": wf, "wf_pencere": [round(x, 3) for x in pen], "dsr": round(dsr, 3)})
    roan = []
    if wf < 5: roan.append(f"ileriye yürüyen 6 pencerenin yalnız {wf}'i artı (en az 5)")
    if dsr < 0.95: roan.append(f"çoklu denemeye göre düzeltilmiş Sharpe olasılığı {dsr:.2f} < 0,95")
    sonuc["roan_neden"] = roan
    if sonuc["karar"] == "geçti" and roan: sonuc["karar"] = "ileri test"   # temel sınamayı geçti, ek kapılarda eksik: canlıda izlenir
    if ileri_mi(sonuc): sonuc["karar"] = "ileri test"
    if len(T) >= 200:   # öğrenen katman (Sabancı yöntemi): bağlamdan "işlem artıda kapanır mı" — şansı geçiyor mu?
        try:
            import kv_masa_test as KT
            sira_ = np.argsort(zaman); X = np.array([T[i]["oz"] for i in sira_], float); yy = (net[sira_] > 0).astype(float)
            og = KT.ogren(X, yy, [str(T[i]["t"]) for i in sira_], [T[i]["tc"] for i in sira_])   # etiket ancak işlem kapanınca öğrenilir
            sonuc["ogrenen"] = {k_: og[k_] for k_ in ("ornek", "artı_oran", "kazanan", "tabana_fark_t", "karar", "sizintisiz")}
            sonuc["ogrenen"]["ozellik"] = ["stop %", "RSI", "EMA50 uzaklığı", "ATR %", "haftanın günü"]
            # canlı süzgeç: eşik = ilk yarıdaki tahminlerin alt %30'u; görülmemiş ikinci yarıda süzülen işlemler süzülmemişlerden iyiyse açılır
            PR = og["_p"]; nn = len(PR); y2 = net[sira_]; q = float(np.quantile(PR[: nn // 2], 0.30))
            ik = slice(nn // 2, nn); tut_ = PR[ik] >= q; tum = float(y2[ik].mean()); suz = float(y2[ik][tut_].mean()) if tut_.any() else tum
            ele = float(y2[ik][~tut_].mean()) if (~tut_).any() else 0.0
            ac = og["karar"] == "geçti" and og[og["kazanan"]]["ikinci_yari"] < og["taban"]["ikinci_yari"] and og["kazanan"] != "sinir_agi" and suz > tum and suz > 0 and int((~tut_).sum()) >= 20 and ele < suz
            sonuc["ogrenen"]["canli"] = {"esik": round(q, 4), "olcek": og["olcek"], "w": og["lojistik_w"], "acik": bool(ac),
                                        "ikinci_yari_tum": round(tum, 3), "ikinci_yari_suzulen": round(suz, 3), "ikinci_yari_elenen": round(ele, 3),
                                        "elenen_oran": round(float((~tut_).mean()), 3)}
        except Exception as x_: log("öğrenen", model, str(x_)[:80])
    if vadeli_mal is not None:
        sonuc["ort_R_vadeli_maliyet"] = round(float((r - vadeli_mal / risk).mean()), 3)
    return sonuc


DENEME = int(os.environ.get("ICT_DENEME", "700"))   # sınanan model × piyasa × zaman dilimi × yön sayısı (yaklaşık; çoklu deneme düzeltmesi)


def dsr_hesap(r, N, tarih=None):
    """Deflated Sharpe Ratio (Bailey & López de Prado 2014): işlem başı Sharpe'ın, N bağımsız denemenin en iyisinin şansla ulaşacağı
    Sharpe'ı (SR0) aşma olasılığı; çarpıklık ve basıklık düzeltmeli."""
    from statistics import NormalDist
    r = np.asarray(r, float); T = len(r)
    if T < 10 or r.std(ddof=1) == 0: return 0.0
    if tarih is not None and len(tarih) == T:   # 12.12.2026: aynı hafta açılan işlemler bağımlı → etkin örnek sayısı (dogrulama.etkin_n)
        import dogrulama as DG_
        T = max(10, DG_.etkin_n(r, tarih))
    sr = r.mean() / r.std(ddof=1); z = (r - r.mean()) / r.std(ddof=0)
    sk, ku = float((z ** 3).mean()), float((z ** 4).mean())
    g = 0.5772156649; F = NormalDist().inv_cdf
    sr0 = math.sqrt(1.0 / T) * ((1 - g) * F(1 - 1.0 / N) + g * F(1 - 1.0 / (N * math.e))) if N > 1 else 0.0
    pay = 1 - sk * sr + (ku - 1) / 4 * sr ** 2
    return float(NormalDist().cdf((sr - sr0) * math.sqrt(T - 1) / math.sqrt(max(pay, 1e-9))))


def ileri_mi(x):
    """İLERİ TEST: yalnız tek şartta (2 kat maliyet ya da rastgele sınırı) kalmış; işlem başı artı, t ≥ 2, iki dönemde de artı (≥10'ar işlem)
    → "geçti" sayılmaz, oto hesapta canlı izlenir (strateji yöneticisi kötü giderse kapatır)."""
    n_ = x.get("neden") or []; d1, d2 = x.get("donem1") or {}, x.get("donem2") or {}
    return (len(n_) == 1 and (n_[0].startswith("2 kat maliyette") or n_[0].startswith("rastgele")) and (x.get("ort_R") or 0) > 0
            and (x.get("t") or 0) >= 2 and (d1.get("n") or 0) >= 10 and (d2.get("n") or 0) >= 10 and (d1.get("ort_R") or 0) > 0 and (d2.get("ort_R") or 0) > 0)


# ------------------------------------------------------------------ gözlemler (strateji değil, ekiplere bilgi)
def haftalik_profil(d):
    """Bölüm 16: haftanın tepe ve dibi hangi gün oluşuyor (Pazartesi–Cuma, % hafta)."""
    d = d[d.index.day_of_week < 5]; w = d.index.to_period("W-FRI"); tepe = {i: 0 for i in range(5)}; dip = dict(tepe); n = 0
    for _, g in d.groupby(w):
        if len(g) < 4: continue
        tepe[int(g["High"].idxmax().day_of_week)] += 1; dip[int(g["Low"].idxmin().day_of_week)] += 1; n += 1
    gn = ["Pzt", "Sal", "Çar", "Per", "Cum"]
    return {"hafta": n, "tepe": {gn[i]: round(v / n, 3) for i, v in tepe.items()}, "dip": {gn[i]: round(v / n, 3) for i, v in dip.items()}}


def mevsim_dxy():
    """Bölüm 15: DXY Ocak–Şubat yükseliş, Nisan–Mayıs düşüş eğilimi (aylık getiri ortalaması, 1990+)."""
    import yfinance as yf
    d = yf.download("DX-Y.NYB", period="max", interval="1mo", auto_adjust=True, progress=False)
    c = (d["Close"].iloc[:, 0] if isinstance(d["Close"], pd.DataFrame) else d["Close"]).dropna()
    r = c.pct_change().dropna(); r = r[r.index >= "1990-01-01"]; out = {}
    for ay, ad in ((1, "Ocak"), (2, "Şubat"), (4, "Nisan"), (5, "Mayıs"), (12, "Aralık")):
        x = r[r.index.month == ay]
        out[ad] = {"n": int(len(x)), "ort": round(float(x.mean()), 4), "artı_oran": round(float((x > 0).mean()), 3),
                   "t": round(float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))), 2)}
    return out


ERL_MOD = ("SWEEP_MSS_FVG_ERL", "IFVG_ERL", "BREAKER_ERL", "CISD_ERL", "TURTLE_ERL")
MOD_G = ("SWING4", "TURTLE", "FVG_OB", "CISD", "SWEEP_MSS_FVG", "IFVG", "OTE79", "BREAKER", "FVG_OB_IND",
         "IDM", "QML", "BPR", "EQL", "VI", "SMT", "GUNYON", "DR_EQ", "DR_FVG") + ERL_MOD
MOD_4S = tuple(m for m in MOD_G if m != "GUNYON")
MOD_1S = ("PO3", "ASYA", "CISD", "SWEEP_MSS_FVG", "EQL", "SMT", "SWEEP_MSS_FVG_ERL", "DR_EQ", "DR_FVG")
MOD_5D = ("SB", "MAKRO")


def _smt_ref(V, ad):
    """Kripto SMT: BTC'nin göstergesi ETH, diğerlerininki BTC."""
    if "BTC" in V: IK.REF[ad] = V["BTC"]
    if "ETH" in V: IK.REF[ad + "_eth"] = V["ETH"]
    for k, v in V.items(): v.attrs["ref"] = ad + "_eth" if k == "BTC" else ad


def calistir(cikti):
    import firsat_fabrika as FF
    rng = np.random.default_rng(17); S, G = [], {}
    SADECE = {x.strip() for x in os.environ.get("ICT_SADECE", "").split(",") if x.strip()}
    if SADECE and not TERS:   # yalnız istenen piyasa:zaman dilimleri; diğer sonuçlar yayındaki dosyadan korunur
        import requests
        _yerel = os.environ.get("ICT_ONCEKI", "")   # 19.12: raw önbelleği eski dosyayı veriyordu → paralel koşular birbirini eziyordu; git klonundan oku
        try: O = json.load(open(_yerel, encoding="utf-8")) if _yerel and os.path.exists(_yerel) else requests.get("https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/degerlendirme/ict.json", timeout=30).json()
        except Exception: O = {}
        for x in O.get("sonuc", []):
            if f'{x["pz"]}:{x["tf"]}' in SADECE: continue
            if x.get("karar") == "kaldı" and ileri_mi(x): x["karar"] = "ileri test"
            S.append(x)
        G.update(O.get("gozlem") or {})
    ist = lambda pz, tf: not SADECE or f"{pz}:{tf}" in SADECE
    yaz = lambda: (os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True), json.dump(
        {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kaynak": "İleri Seviye ICT Eğitimi (Ekin Yüzbaşıoğlu) Bölüm 1–18 + Universal Model",
         "kurallar": IK.__doc__, "sonuc": S, "gozlem": G, "ters": TERS}, open(os.path.join(cikti, "degerlendirme", "ict_ters.json" if TERS else "ict.json"), "w", encoding="utf-8"),
        ensure_ascii=False, indent=1, default=str))

    def kos(V, modeller, pz, tf, donem, saat=None, vm=None):
        for m in modeller:
            for yon in ("uzun", "kisa"):
                try:
                    s = degerlendir(V, m, pz, tf, yon, MAL[pz], donem, rng, vm, saat)
                except Exception as x:
                    log("hata", m, pz, tf, yon, x); continue
                S.append(s); log(pz, tf, m, yon, s.get("islem"), s.get("ort_R"), s.get("t"), s.get("karar"), "|", "; ".join(s.get("neden") or []))
        yaz()

    # 1) günlük: 4 piyasa
    for pz in ("bist", "abd", "emtia", "kripto"):
        if not ist(pz, "G"): continue
        try:
            V, onder = __import__("veri_temizle").veri(pz, "G")
            if onder in V:
                try: G[f"haftalik_{pz}"] = {"varlik": onder, **haftalik_profil(V[onder])}
                except Exception: pass
            if onder in V: IK.REF[pz] = V[onder][["Open", "High", "Low", "Close"]].dropna()
            _N = __import__("veri_temizle").EVREN_N.get(pz)
            if _N:   # o tarihteki evren (bütün evrenden, 30 günlük hacme göre ilk N: kripto 70 / BIST 150 / ABD 200)
                import strateji_test as ST_
                V = {k: v.dropna(subset=["Open", "High", "Low", "Close"]) for k, v in V.items()}
                EVk = ST_.tarihteki_evren({k: v for k, v in V.items() if k != onder and "Volume" in v}, n=_N, pencere=30)
            else: EVk = {}
            V = {k: v[["Open", "High", "Low", "Close"]].dropna() for k, v in V.items() if k != onder}
            for k_, v in V.items():
                v.attrs["ref"] = pz
                if k_ in EVk: _EVREN[f"{pz}:{k_}"] = np.asarray(EVk[k_], bool); v.attrs["evren_k"] = f"{pz}:{k_}"   # dizi attrs'a konmaz (pandas karşılaştırması bozulur)
            log(pz, "G varlık", len(V)); kos(V, MOD_G, pz, "G", "yil")
        except Exception as x:
            log("günlük veri", pz, x)
    # 2) kripto 4 saatlik
    if ist("kripto", "4S"):
        V = {}
        for b in KRIPTO_1S:
            try: V[b] = binance(b, "4h", "2020-01-01")
            except Exception as x: log("veri", b, x)
        _smt_ref(V, "kripto4S"); kos(V, MOD_4S, "kripto", "4S", "yil")
    # 3) 1 saatlik Power of 3 (New York saati; BIST yerel uyarlama)
    if ist("kripto", "1S"):
        V = {}
        for b in KRIPTO_1S:
            try: V[b] = binance(b, "1h", "2022-01-01")
            except Exception as x: log("veri", b, x)
        if "BTC" in V:
            try: G["haftalik_kripto_btc"] = {"varlik": "BTC", **haftalik_profil(IK.gunluk(V["BTC"]))}
            except Exception: pass
        _smt_ref(V, "kripto1S"); kos(V, MOD_1S, "kripto", "1S", "yil")
    if ist("abd", "1S"): kos(yf_ici(ABD_VAD, "1h", "730d", NY), ("PO3",), "abd", "1S", "yarı", vm=VADELI_MAL)
    if ist("emtia", "1S"): kos(yf_ici(EMTIA_VAD, "1h", "730d", NY), ("PO3",), "emtia", "1S", "yarı", vm=VADELI_MAL)
    if ist("bist", "1S"): kos(yf_ici([k + ".IS" for k in BIST_1S], "1h", "730d", "Europe/Istanbul"), ("PO3",), "bist", "1S", "yarı", saat=IK.SAAT_BIST)
    # 4) 5 dakikalık Silver Bullet (kripto 2024+; ABD/emtia vadelileri yalnız son 60 gün verisi var)
    if ist("kripto", "5D"):
        V = {}
        for b in KRIPTO_5D:
            try: V[b] = binance(b, "5m", "2024-01-01")
            except Exception as x: log("veri", b, x)
        kos(V, MOD_5D, "kripto", "5D", "yil")
    if ist("abd", "5D"): kos(yf_ici(ABD_VAD, "5m", "60d", NY), MOD_5D, "abd", "5D", "yarı", vm=VADELI_MAL)
    if ist("emtia", "5D"): kos(yf_ici(EMTIA_VAD[:3], "5m", "60d", NY), MOD_5D, "emtia", "5D", "yarı", vm=VADELI_MAL)
    if not SADECE or "dxy" in SADECE:
        try: G["mevsim_dxy"] = mevsim_dxy()
        except Exception as x: log("dxy", x)
    yaz()
    log("bitti:", sum(1 for s in S if s.get("karar") == "geçti"), "geçen,", sum(1 for s in S if s.get("karar") == "ileri test"), "ileri test /", len(S))


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
