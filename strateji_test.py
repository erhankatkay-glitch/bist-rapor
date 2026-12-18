# -*- coding: utf-8 -*-
"""Dışarıdan gelen TradingView (Pine) stratejilerinin değerlendirmesi: göstergeyi birebir Python'a çevirir, dört piyasada ve
günlük + 4 saatlik grafikte geçmiş işlemleri çıkarır, aynı sınama hattından geçirir.

Sınama (doğru bilgi şartı):
  - Sinyal mum KAPANIŞINDA oluşur, işlem bir sonraki mumun AÇILIŞINDA yapılır (ileriye bakma yok)
  - Maliyet: gidiş-dönüş komisyon + kayma (BIST %0,4, diğerleri %0,2); 2 katında da bakılır
  - Kıyas 1: al-tut (aynı varlıklar, aynı dönem)
  - Kıyas 2: rastgele giriş — her işlem aynı varlıkta, aynı sürede ama RASTGELE zamanda açılsa (200 tekrar); strateji %95'ini geçmeli
  - Dönemler: ≤2023 (eğitim) ve 2024+ (sınama) ayrı; ikisinde de artı olmalı
Kullanım: python strateji_test.py <cikti> [ema_jma]   Çıktı: bulten/degerlendirme/<ad>.json"""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

MALIYET = {"bist": 0.004, "abd": 0.002, "kripto": 0.002, "emtia": 0.002}


# ------------------------------------------------------------------ EMA 8-13-21 + JMA 55 (Osman Bayram, Pine v6) birebir
def jma(src, n=55, faz=50, guc=1):
    """Pine'daki Guppy JMA: var değişkenler 0'dan başlar (göstergeyle aynı ısınma)."""
    pr = 0.5 if faz < -100 else 2.5 if faz > 100 else faz / 100 + 1.5
    beta = 0.45 * (n - 1) / (0.45 * (n - 1) + 2); alpha = beta ** guc
    j0 = j1 = j2 = jv = 0.0; out = np.empty(len(src))
    for i, x in enumerate(np.asarray(src, dtype=float)):
        j0 = (1 - alpha) * x + alpha * j0
        j1 = (x - j0) * (1 - beta) + beta * j1
        j2 = (j0 + pr * j1 - jv) * (1 - alpha) ** 2 + alpha ** 2 * j2
        jv = j2 + jv; out[i] = jv
    return pd.Series(out, index=src.index)


def ema_pine(x, n):
    """Pine ta.ema: ilk değer SMA(n) ile tohumlanır."""
    x = x.astype(float); out = pd.Series(np.nan, index=x.index); a = 2 / (n + 1)
    if len(x) < n: return out
    v = x.iloc[:n].mean(); out.iloc[n - 1] = v
    for i in range(n, len(x)):
        v = a * x.iloc[i] + (1 - a) * v; out.iloc[i] = v
    return out


def ema_jma_sinyal(d, al_kesen="EMA 8"):
    """→ durum serisi (1 AL konumu, -1 SAT konumu, 0 başlangıç) ve sinyal noktaları (bar kapanışında)."""
    c = d["Close"]
    e1, e2, e3, e4 = ema_pine(c, 8), ema_pine(c, 13), ema_pine(c, 21), jma(c, 55, 50, 1)
    kaynak = {"EMA 8": e1, "EMA 13": e2, "EMA 21": e3}[al_kesen]
    al_tam = (e1 > e2) & (e2 > e3) & (kaynak > e4)
    al = al_tam & ~al_tam.shift(1, fill_value=False)
    alt = lambda a: (a < e4) & (a.shift(1) >= e4.shift(1))
    sat = alt(e1) | alt(e2) | alt(e3)
    durum, s, sin = 0, [], []
    for i in range(len(c)):
        if al.iloc[i] and durum != 1: durum = 1; sin.append((i, 1))
        elif sat.iloc[i] and durum != -1: durum = -1; sin.append((i, -1))
        s.append(durum)
    return pd.Series(s, index=c.index), sin


# ------------------------------------------------------------------ "6 kurallı bot" (Evan Mori, 11.12.2026): klasik tek kurallı stratejiler
def _gecis(cond):
    c = cond.fillna(False).astype(bool); return c & ~c.shift(1, fill_value=False)


def _durum_sin(giris, cikis):
    sin, durum = [], 0
    for i in range(len(giris)):
        if giris[i] and durum != 1: durum = 1; sin.append((i, 1))
        elif cikis[i] and durum == 1: durum = -1; sin.append((i, -1))
    return None, sin


def k6_ema(d):
    c = d["Close"]; f, y = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    return _durum_sin(_gecis(f > y).to_numpy(), _gecis(f < y).to_numpy())


def k6_bollinger(d):
    c = d["Close"]; m = c.rolling(20).mean(); sd = c.rolling(20).std(ddof=0)
    return _durum_sin((c < m - 2 * sd).to_numpy(), (c > m).to_numpy())


def k6_macd(d):
    c = d["Close"]; mc = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean(); h = mc - mc.ewm(span=9, adjust=False).mean()
    return _durum_sin(_gecis(h > 0).to_numpy(), ((h < h.shift(1)) & (h.shift(1) > 0)).to_numpy())


def k6_donchian(d):
    c, hi, lo = d["Close"], d["High"], d["Low"]
    return _durum_sin((c > hi.rolling(55).max().shift(1)).to_numpy(), (c < lo.rolling(20).min().shift(1)).to_numpy())


def k6_iz_stop(d):
    """Trend + %8 izleyen stop: kapanış SMA 200 üstüne çıkınca gir; kapanış girişten beri en yüksek kapanışın %8 altına inince çık."""
    c = d["Close"].to_numpy(float); s200 = d["Close"].rolling(200).mean().to_numpy(); sin, ic, tepe = [], False, 0.0
    for i in range(len(c)):
        if not ic and s200[i] == s200[i] and c[i] > s200[i] and (i == 0 or c[i - 1] <= s200[i - 1]): ic = True; tepe = c[i]; sin.append((i, 1))
        elif ic:
            tepe = max(tepe, c[i])
            if c[i] < tepe * 0.92: ic = False; sin.append((i, -1))
    return None, sin


def k6_elder(d, n=10, kat=2.5, ema_n=22):
    """Elder SafeZone (A. Elder, "Come Into My Trading Room", 2002; kullanıcının ilettiği iDeal sistemi, 19.12.2026 — kod çalıştırılmadı,
    kural kitaptan yazıldı): yön = EMA(22) eğimi (bir önceki bardan yüksek). Eğim yukarı dönünce gir. Koruyucu stop (SafeZone, uzun):
    önceki dip − kat × son n mumdaki ortalama aşağı taşma (dip bir önceki dibin altına ne kadar indiyse); stop yalnız yukarı taşınır.
    Çıkış: kapanış stopun altında (ertesi açılışta) ya da EMA eğimi aşağı döner."""
    lo = d["Low"].to_numpy(float); c = d["Close"].to_numpy(float); e = d["Close"].ewm(span=ema_n, adjust=False).mean().to_numpy()
    tas = np.r_[0.0, np.maximum(lo[:-1] - lo[1:], 0.0)]; say = np.r_[0.0, (lo[1:] < lo[:-1]).astype(float)]
    ts = pd.Series(tas).rolling(n).sum().to_numpy(); ss = pd.Series(say).rolling(n).sum().to_numpy()
    ort = np.where(ss > 0, ts / np.maximum(ss, 1), 0.0)
    sin, ic, stop = [], False, -np.inf
    for i in range(2, len(c)):
        yukari, onceki_yukari = e[i] > e[i - 1], e[i - 1] > e[i - 2]
        sz = lo[i - 1] - kat * ort[i] if ort[i] == ort[i] else -np.inf
        if not ic:
            if yukari and not onceki_yukari: ic = True; stop = sz; sin.append((i, 1))
        else:
            if c[i] < stop or not yukari: ic = False; sin.append((i, -1))
            else: stop = max(stop, sz)
    return None, sin


def k6_bosluk(d, yon_mod="uzun"):
    """Boşluk dolumu: açılış önceki kapanıştan %2'den fazla aşağıda (uzun) / yukarıda (kısa) → açılışta gir, önceki kapanışa dönerse oradan,
    dönmezse günün kapanışında çık (aynı gün; ileriye bakma yok: giriş bilgisi açılışta belli)."""
    o, h, l, c = (d[k].to_numpy(float) for k in ("Open", "High", "Low", "Close")); out = []
    for i in range(121, len(o)):
        g = o[i] / c[i - 1] - 1
        if yon_mod == "uzun" and g < -0.02:
            x = c[i - 1] if h[i] >= c[i - 1] else c[i]; out.append({"gi": i, "ci": i, "r": x / o[i] - 1, "t": d.index[i]})
        elif yon_mod == "kisa" and g > 0.02:
            x = c[i - 1] if l[i] <= c[i - 1] else c[i]; out.append({"gi": i, "ci": i, "r": 1 - x / o[i], "t": d.index[i]})
    return out


TREND_N = (5, 10, 20, 30, 60, 90, 150, 250, 360)


def k6_trend_ens(d):
    """12.12.2026 — Trend topluluğu (Zarattini, Pagani, Barbon 2025, "Catching Crypto Trends"): 9 Donchian modeli (5–360 günlük kapanış).
    Model n: kapanış son n günün en yüksek kapanışına eşitse uzun; izleyen stop = son n gün kapanış kanalının orta noktası (yalnız yukarı taşınır),
    kapanış stopun altına inince çıkar. Topluluk: modellerin en az yarısı uzundaysa gir, yarısının altına inince çık (makalede maruziyet
    ortalaması; tek işlem biçimine bu eşikle çevrildi). Hepsi o günün kapanışıyla (geleceğe bakmaz)."""
    c = d["Close"].to_numpy(float); m = len(c); E = np.zeros(m)
    for n in TREND_N:
        mx = pd.Series(c).rolling(n, min_periods=n).max().to_numpy(); mn = pd.Series(c).rolling(n, min_periods=n).min().to_numpy()
        orta = (mx + mn) / 2; ic = False; st = 0.0
        for i in range(m):
            if mx[i] != mx[i]: continue
            if not ic and c[i] >= mx[i]: ic = True; st = orta[i]
            elif ic:
                st = max(st, orta[i])
                if c[i] < st: ic = False
            E[i] += ic
    E /= len(TREND_N)
    return _durum_sin(E >= 0.5, E < 0.5)


K6 = {"k6_ema": (k6_ema, "EMA 12/26 kesişimi"), "k6_bollinger": (k6_bollinger, "Bollinger alt bant dönüşü → orta bantta çık"),
      "k6_macd": (k6_macd, "MACD histogram artıya geçer → zayıflayınca çık"), "k6_donchian": (k6_donchian, "Donchian: 55 gün zirvesi → 20 gün dibinde çık"),
      "k6_bosluk": (None, "Boşluk dolumu: %2'den büyük açılış boşluğu → önceki kapanışta çık"), "k6_iz_stop": (k6_iz_stop, "SMA 200 üstü giriş + %8 izleyen stop"),
      "k6_trend_ens": (k6_trend_ens, "Trend topluluğu: 9 Donchian modeli (5–360 gün), yarısı uzunsa gir (Zarattini vd. 2025)"),
      "k6_elder": (k6_elder, "Elder SafeZone: EMA 22 eğimi yukarı dönünce gir → SafeZone stopu (2,5 × ort. aşağı taşma) ya da eğim aşağı")}


# ------------------------------------------------------------------ işlemler ve sınama
def islemler(d, sin, yon_mod="uzun"):
    """Sinyal kapanışta → işlem sonraki mumun açılışında. uzun: AL→SAT; kisa: SAT→AL. Isınma: ilk 120 mum sayılmaz."""
    o = d["Open"].to_numpy(float); out = []
    acik = None
    for i, y in sin:
        if i < 120 or i + 1 >= len(o): continue
        giris_yonu = 1 if yon_mod == "uzun" else -1
        if acik is None and y == giris_yonu: acik = (i + 1, y)
        elif acik is not None and y == -giris_yonu:
            j = i + 1; g, c = o[acik[0]], o[j]
            if g > 0 and c > 0: out.append({"gi": acik[0], "ci": j, "r": (c / g - 1) * giris_yonu, "t": d.index[acik[0]]})
            acik = None
    return out


EVREN_N = 70   # kripto: her tarihte son 30 günlük dolar hacmine göre ilk 70 (o tarihteki evren)


def tarihteki_evren(veri, n=EVREN_N, pencere=30):
    """12.12.2026 HAYATTA KALMA YANLILIĞI düzeltmesi: bugünün en hacimli coinleriyle 2019'dan test etmek, sonradan büyüyen kazananların
    erken yükselişini teste katar (SOL 2020'de 1 $). Her mumda yalnız O TARİHTE son 30 günlük dolar hacmine göre ilk n coin işlem açabilir.
    → {kod: bool dizisi (mum sırasıyla)}. Not: Binance'ten silinmiş coinler havuzda yok (bu yanlılığın kalan kısmı)."""
    dv = pd.DataFrame({k: (d["Close"] * d["Volume"]).rolling(pencere, min_periods=max(5, pencere * 2 // 3)).mean() for k, d in veri.items() if "Volume" in d}).sort_index()
    sira = dv.shift(1).rank(axis=1, ascending=False)   # karar anında bilinen (önceki mumlara kadar) hacim
    return {k: (sira[k] <= n).reindex(veri[k].index).fillna(False).to_numpy() for k in dv.columns}


def degerlendir(veri, pz, tf, yon_mod="uzun", tohum=7, strateji="ema_jma"):
    mal = MALIYET[pz]; rng = np.random.default_rng(tohum)
    T, rast, bh, sure = [], [], [], 0
    EV = tarihteki_evren(veri, pencere=180 if tf == "4S" else 30) if pz == "kripto" else None   # 30 GÜN (4 saatlikte 180 mum)
    for k, d in veri.items():
        d = d.dropna(subset=["Open", "Close"])
        if len(d) < 300: continue
        if strateji == "k6_bosluk": L = k6_bosluk(d, yon_mod)
        else:
            _, sin = (K6[strateji][0](d) if strateji in K6 else ema_jma_sinyal(d))
            if yon_mod == "kisa" and strateji in K6: sin = []   # klasik kurallar yalnız uzun tanımlı (boşluk dolumu hariç)
            L = islemler(d, sin, yon_mod)
        if EV is not None:   # yalnız o tarihte evrende olan coinin işlemi (giriş mumunda)
            ev_ = EV.get(k)
            if ev_ is None: continue
            ev_ = ev_[: len(d)] if len(ev_) >= len(d) else np.r_[ev_, np.zeros(len(d) - len(ev_), bool)]
            L = [x for x in L if ev_[x["gi"]]]
        o = d["Open"].to_numpy(float); n = len(o)
        bh.append(float(d["Close"].iloc[-1] / d["Close"].iloc[120] - 1))
        for x in L:
            x["kod"] = k; T.append(x); sure += x["ci"] - x["gi"]
        if L:   # rastgele: aynı süreler, rastgele başlangıç (200 tekrar), aynı varlık → her tekrar tüm varlıkların işlemleri birlikte
            ds = np.array([x["ci"] - x["gi"] for x in L])
            b = rng.integers(120, np.maximum(121, n - ds), size=(200, len(ds)))
            if EV is not None:   # rastgele kıyas da yalnız evrende olunan mumlardan
                uyg = np.nonzero(ev_[120:])[0] + 120
                if len(uyg): b = uyg[rng.integers(0, len(uyg), size=(200, len(ds)))]; b = np.minimum(b, np.maximum(120, n - 1 - ds))
            if strateji == "k6_bosluk":   # gün içi işlem: rastgele günde açılıştan kapanışa
                cc = d["Close"].to_numpy(float); rast.append((cc[b] / o[b] - 1) * (1 if yon_mod == "uzun" else -1) - mal)
            else:
                rast.append((o[np.minimum(b + ds, n - 1)] / o[b] - 1) * (1 if yon_mod == "uzun" else -1) - mal)
    if not T: return {"pz": pz, "tf": tf, "yon": yon_mod, "islem": 0}
    r = np.array([x["r"] for x in T]); net = r - mal; net2 = r - 2 * mal
    yil = np.array([x["t"].year for x in T])
    def ozet(m):
        x = net[m]
        if len(x) < 5: return {"n": int(len(x))}
        return {"n": int(len(x)), "ort": round(float(x.mean()), 4), "kazanma": round(float((x > 0).mean()), 3),
                "kar_faktoru": round(float(x[x > 0].sum() / -x[x < 0].sum()), 2) if (x < 0).any() else None,
                "t": round(float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))), 2) if x.std(ddof=1) > 0 else None}
    tum = ozet(np.ones(len(net), bool)); tum["ort_2x"] = round(float(net2.mean()), 4)
    rast = np.concatenate(rast, axis=1).mean(axis=1) if rast else np.array([]); esik = float(np.quantile(rast, 0.95)) if len(rast) else None
    egitim, sinama = ozet(yil <= 2023), ozet(yil >= 2024)
    neden = []
    if (tum.get("t") or 0) < 2: neden.append(f"işlem başı getiri anlamlı değil (t {tum.get('t')})")
    if esik is not None and tum["ort"] <= esik: neden.append(f"rastgele zamanlı girişlerin %95'ini geçemedi (ort. {tum['ort']:+.2%} ≤ eşik {esik:+.2%})")
    if tum["ort_2x"] <= 0: neden.append("maliyet iki katında zarar")
    for ad, g in (("≤2023", egitim), ("2024+", sinama)):
        if g.get("ort") is not None and g["ort"] <= 0: neden.append(f"{ad} döneminde zarar (ort. {g['ort']:+.2%})")
    # sıkı kapılar (Roan; ICT ve masa ile aynı): ileriye yürüyen 6 pencerenin ≥5'i artı · çoklu denemeye göre düzeltilmiş Sharpe (DSR) ≥ 0,95
    # · t, aynı hafta açılan işlemler bağımlı sayılarak (haftaya göre kümelenmiş hata) ≥ 2,5
    import ict_test as IT
    sira = np.argsort(np.array([x["t"] for x in T], dtype="datetime64[ns]")); pen = [float(x.mean()) for x in np.array_split(net[sira], 6) if len(x)]
    wf = sum(1 for x in pen if x > 0); dsr = IT.dsr_hesap(net, int(os.environ.get("K6_DENEME", "34")), [x["t"] for x in T])
    # 12.12.2026: günlerce açık kalan işlemler ardışık günlerde aynı hareketi paylaşır → HAFTAYA göre kümelenmiş hata + az küme düzeltmesi
    import kv_masa_test as KT_
    gun = pd.Series(net - net.mean()).groupby(pd.Index([KT_._kume(x["t"]) for x in T])).sum().to_numpy(); G_ = max(len(gun), 2)
    se = math.sqrt(float((gun ** 2).sum()) * G_ / (G_ - 1)) / len(net); tk = float(net.mean() / se) if se > 0 else 0.0
    sik = []
    if wf < 5: sik.append(f"ileriye yürüyen 6 pencerenin yalnız {wf}'i artı")
    if dsr < 0.95: sik.append(f"çoklu denemeye göre düzeltilmiş Sharpe olasılığı {dsr:.2f} < 0,95")
    if tk < 2.5: sik.append(f"haftaya göre kümelenmiş t {tk:.2f} < 2,5")
    karar = "kaldı" if neden else ("geçti" if not sik else "ileri test")
    return {"pz": pz, "tf": tf, "yon": yon_mod, "varlik": len(veri), "islem": int(len(T)), "tum": tum, "egitim": egitim, "sinama": sinama,
            "wf_arti": wf, "wf_pencere": [round(x, 4) for x in pen], "dsr": round(dsr, 3), "t_kume": round(tk, 2), "sik_neden": sik, "karar_sik": karar,
            "rastgele_ort": round(float(rast.mean()), 4) if len(rast) else None, "rastgele_esik95": round(esik, 4) if esik is not None else None,
            "ort_sure_mum": round(sure / len(T), 1), "al_tut_ort": round(float(np.mean(bh)), 3), "karar": "geçti" if not neden else "kaldı", "neden": neden,
            "en_iyi": sorted(({"kod": x["kod"], "r": round(x["r"] - mal, 4), "t": str(x["t"])[:10]} for x in T), key=lambda z: -z["r"])[:3],
            "en_kotu": sorted(({"kod": x["kod"], "r": round(x["r"] - mal, 4), "t": str(x["t"])[:10]} for x in T), key=lambda z: z["r"])[:3]}


def calistir(cikti, ad="ema_jma"):
    import firsat_fabrika as FF
    if ad == "klasik6": return calistir_k6(cikti)
    sonuc = []
    for pz, tf in (("bist", "G"), ("abd", "G"), ("kripto", "G"), ("emtia", "G"), ("kripto", "4S"), ("bist", "4S")):
        try:
            v = FF.veri(pz, tf, kripto_n=150) if pz == "kripto" else FF.veri(pz, tf); veri = __import__("veri_temizle").temizle(v[0] if isinstance(v, tuple) else v, pz)
            for ym in (("uzun", "kisa") if pz == "kripto" else ("uzun",)):
                s = degerlendir(veri, pz, tf, ym); sonuc.append(s)
                print(pz, tf, ym, s.get("islem"), s.get("tum"), s.get("karar"), s.get("neden"), flush=True)
        except Exception as x:
            print("hata", pz, tf, x, file=sys.stderr)
    o = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "ad": ad,
         "strateji": "EMA 8-13-21 + JMA 55 kesişim (Osman Bayram): AL = 8>13>21 dizilimi + EMA 8 JMA 55 üstünde (şartların tamamlandığı mum); "
                     "SAT = EMA 8/13/21'den biri JMA 55'i aşağı keser. Sinyal kapanışta, işlem sonraki açılışta.",
         "sonuc": sonuc}
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(o, open(os.path.join(cikti, "degerlendirme", f"{ad}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


def calistir_k6(cikti):
    """6 klasik tek kurallı bot: aynı veri, aynı sınama (maliyet, 2 kat maliyet, rastgele zamanlama, ≤2023 / 2024+)."""
    import firsat_fabrika as FF
    sonuc = []
    for pz, tf in (("bist", "G"), ("abd", "G"), ("kripto", "G"), ("emtia", "G")):
        try:
            v = FF.veri(pz, tf, kripto_n=150) if pz == "kripto" else FF.veri(pz, tf); veri = __import__("veri_temizle").temizle(v[0] if isinstance(v, tuple) else v, pz)
        except Exception as x:
            print("veri", pz, x, file=sys.stderr); continue
        for st in K6:
            for ym in (("uzun", "kisa") if (pz == "kripto" and st == "k6_bosluk") else ("uzun",)):
                try:
                    s = degerlendir(veri, pz, tf, ym, strateji=st); s["strateji"] = st; s["ad"] = K6[st][1]; sonuc.append(s)
                    print(pz, st, ym, s.get("islem"), (s.get("tum") or {}).get("ort"), (s.get("tum") or {}).get("t"), s.get("karar"), s.get("karar_sik"), s.get("sik_neden"), flush=True)
                except Exception as x:
                    print("hata", pz, st, x, file=sys.stderr)
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "ad": "klasik6", "kaynak": "Evan Mori, '6 trading bots, 1 rule each'",
               "strateji": {k: v[1] for k, v in K6.items()}, "sonuc": sonuc},
              open(os.path.join(cikti, "degerlendirme", "klasik6.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "ema_jma")
