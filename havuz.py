# -*- coding: utf-8 -*-
"""STRATEJİ HAVUZU — dışarıdan gelen strateji fikirleri (151 Trading Strategies, QuantConnect Lean örnekleri, Freqtrade topluluğu,
akademik literatür) KENDİ kodumuzla yazılır ve aynı sınama hattından geçer. Kod kopyalanmaz; yalnız fikir (fikirler telifsizdir).

Portföy düzeyi, aylık yenilenen stratejiler (her piyasa ayrı: BIST, ABD, kripto, emtia):
  MOM12_1   kesitsel momentum: son 12 ay (son ay hariç) en iyi %20 (Jegadeesh-Titman; 151 TS §3.1)
  MOM6 / MOM3  daha kısa momentum (kripto ve hızlı piyasalar için)
  REV1      kısa vadeli geri dönüş: geçen ayın en kötü %20'si (151 TS §3.9)
  DUSUKVOL  düşük oynaklık anomalisi: son 6 ayın en sakin %20'si (151 TS §3.4)
  ZIRVE52   52 hafta zirvesine en yakın %20 (George-Hwang)
  MOMVOL    oynaklıkla ölçeklenmiş momentum (Barroso-Santa-Clara)
  MOMTREND  momentum + piyasa filtresi: endeks 10 aylık ortalamanın altındaysa nakit (Faber filtresi)
  TSMOM     zaman serisi momentumu: son 12 ayı artı olan her varlık eşit ağırlık, yoksa nakit (151 TS §10, Moskowitz-Ooi-Pedersen)
  IKILI     ikili momentum (Antonacci; Lean örneği): endeksin 12 ayı artıysa endeks, değilse nakit
  FABER     endeks 10 aylık ortalamanın üstündeyse endeks, değilse nakit (Faber 2007)
  MINERVINI Minervini trend şablonu (fiyat 50/150/200 günlük ortalamaların üstünde ve sıralı, 200 günlük yükseliyor, 52 hafta dibinin
            %30 üstünde, zirvesine %25'ten yakın) geçenlerden 12 aylık göreli gücü en yüksek %20; geçen yoksa nakit
  MAGIC     Greenblatt sihirli formül (yalnız BIST / ABD): kâr getirisi (FAVÖK yerine faaliyet kârı / şirket değeri) ve sermaye getirisi
            sıralamalarının toplamında en iyi %20; finans, GYO ve holdingler hariç
  GRAHAM    Graham sayısı √(22,5 × hisse başı kâr × hisse başı özkaynak) altındaki hisselerden en iskontolu %20 (yalnız BIST / ABD)
Bilanço tabanlı stratejiler (MAGIC, GRAHAM) çeyrek verisi açıklanma gecikmesiyle (BIST 75, ABD 45 gün) kullanılır; elimizdeki bilanço
geçmişi kısa olduğundan 24 aydan az sınamada karar "ileri test": oto hesapla canlı izlenir, "geçti" sayılmaz.

Sınama hattı (portföy stratejilerine uyarlanmış; doğru bilgi şartı):
  1. Kıyasa göre fazla getiri: aylık fazla getirinin t ≥ 2 (kesitsellerde kıyas: eşit ağırlıklı evren; zamanlamada: endeksi tut)
  2. Plasebo: aynı sayıda varlığı her ay RASTGELE seçen 200 portföy; strateji bilgi oranında bunların %95'ini geçmeli
  3. Maliyet iki katında da kıyası geçmeli (devir × MALIYET)
  4. Kararlılık: zamanın üç diliminin her birinde fazla getiri artı
  5. Düzeltilmiş Sharpe (o piyasada denenen strateji sayısıyla) ≥ 0,5
Uyarı: evren bugünkü likit varlıklardan seçilir (hayatta kalma yanlılığı); geçmiş getiriler bir miktar iyimser olabilir.
Çıktı: bulten/havuz/rapor_<pz>.json (geçen ve kalan: "denendi" arşivi). Kullanım: python havuz.py <cikti> <pz>"""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

import dogrulama as DG

MALIYET = {"bist": 0.004, "abd": 0.002, "kripto": 0.002, "emtia": 0.002}   # gidiş-dönüş (fırsat fabrikasıyla aynı)
PAY = 0.2
T_MIN, PLASEBO_N, Q = 2.0, 200, 0.95


def aylik(veri):
    """{kod: günlük OHLCV} → aylık kapanış matrisi + günlük getiri matrisi."""
    C = pd.DataFrame({k: d["Close"] for k, d in veri.items()}).sort_index()
    C.index = pd.to_datetime(C.index).tz_localize(None) if getattr(pd.to_datetime(C.index), "tz", None) else pd.to_datetime(C.index)
    C = C[~C.index.duplicated(keep="last")]
    M = C.resample("ME").last()
    return M, C.pct_change(fill_method=None)


def agirlik_ust(skor, gecerli, pay=PAY, ters=False):
    """Her ay skoru en yüksek (ters=True: en düşük) %pay varlığa eşit ağırlık."""
    W = pd.DataFrame(0.0, index=skor.index, columns=skor.columns)
    for t in skor.index:
        s = skor.loc[t][gecerli.loc[t]].dropna()
        if len(s) < 5: continue
        k = max(1, int(round(len(s) * pay)))
        sec = (s.nsmallest(k) if ters else s.nlargest(k)).index
        W.loc[t, sec] = 1.0 / k
    return W


def minervini(C):
    """Günlük kapanış → ay sonu Minervini trend şablonu (bool matris)."""
    m50, m150, m200 = (C.rolling(n, min_periods=n).mean() for n in (50, 150, 200))
    lo, hi = C.rolling(252, min_periods=200).min(), C.rolling(252, min_periods=200).max()
    k = (C > m150) & (C > m200) & (m150 > m200) & (m200 > m200.shift(21)) & (m50 > m150) & (C > m50) & (C >= 1.3 * lo) & (C >= 0.75 * hi)
    return k.resample("ME").last().fillna(False).astype(bool)


TEMEL_GECIKME = {"bist": 75, "abd": 45}
FINANS = ("Financial", "Bank", "Sigorta", "Holding", "GYO", "Real Estate", "Faktoring")


def temel_matris(pz, M):
    """Bilanço (çeyreklik) + bugünkü piyasa değeri → ay sonu kâr getirisi (EY), sermaye getirisi (ROC), Graham oranı (fiyat / Graham sayısı).
    Piyasa değeri geçmişe fiyatla taşınır (hisse sayısı sabit varsayılır). Çeyrek, açıklanma gecikmesinden sonra kullanılabilir."""
    import requests
    ham = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
    B = requests.get(ham + f"temel/bilanco_{pz}.json", timeout=60).json().get("sirketler") or {}
    T = requests.get(ham + f"temel/{pz}.json", timeout=60).json().get("satirlar") or {}
    gec = dt.timedelta(days=TEMEL_GECIKME[pz])
    EY, ROC, GR = (pd.DataFrame(np.nan, index=M.index, columns=M.columns) for _ in range(3))
    for k in M.columns:
        a = k + ".US" if pz == "abd" and not k.endswith(".US") else k
        b, t = B.get(a), T.get(a)
        if not b or not t or not t.get("Piyasa değeri") or any(f in str(t.get("Sektör") or "") for f in FINANS): continue
        son = M[k].dropna()
        if son.empty: continue
        pd0 = float(t["Piyasa değeri"]) / float(son.iloc[-1])
        acik = [pd.Timestamp(d) + gec for d in b["d"]]
        for ti in M.index:
            j = max([i for i, x in enumerate(acik) if x <= ti], default=-1)
            if j < 3 or pd.isna(M.at[ti, k]): continue
            q = lambda f: b.get(f, [None] * len(b["d"]))
            fa, ne = q("faal")[j - 3:j + 1], q("net")[j - 3:j + 1]
            if any(x is None for x in fa + ne): continue
            ebit, net = sum(fa), sum(ne); ozk, borc, nakit, varl = q("ozk")[j], q("borc")[j], q("nakit")[j] or 0.0, q("varlik")[j]
            cap = pd0 * float(M.at[ti, k])
            if ozk is None or borc is None or varl is None or cap <= 0: continue
            ev = cap + borc - nakit; sermaye = varl - nakit
            if ev > 0 and ebit > 0: EY.at[ti, k] = ebit / ev
            if sermaye > 0 and ebit > 0: ROC.at[ti, k] = ebit / sermaye
            if net > 0 and ozk > 0: GR.at[ti, k] = cap / math.sqrt(22.5 * net * ozk)
    return EY, ROC, GR


def stratejiler(M, G, endeks, C=None, temel=None):
    """→ {ad: (ağırlık matrisi (ay sonu kararı, sonraki ay tutulur), tür: 'kesit' | 'zaman')}"""
    R = M.pct_change(fill_method=None); gec = M.notna() & M.shift(12).notna()
    vol6 = G.rolling(126, min_periods=80).std().resample("ME").last().reindex(M.index)
    zirve = (M / M.rolling(12, min_periods=10).max())
    out = {}
    m12 = M.shift(1) / M.shift(12) - 1
    out["MOM12_1"] = (agirlik_ust(m12, gec), "kesit")
    out["MOM6"] = (agirlik_ust(M / M.shift(6) - 1, gec), "kesit")
    out["MOM3"] = (agirlik_ust(M / M.shift(3) - 1, gec), "kesit")
    out["REV1"] = (agirlik_ust(R, gec, ters=True), "kesit")
    out["DUSUKVOL"] = (agirlik_ust(vol6, gec & vol6.notna(), ters=True), "kesit")
    out["ZIRVE52"] = (agirlik_ust(zirve, gec), "kesit")
    w = agirlik_ust(m12, gec); iv = (1 / vol6).where(w > 0)
    out["MOMVOL"] = (iv.div(iv.sum(axis=1), axis=0).fillna(0.0), "kesit")
    if endeks is not None and endeks in M:
        ust = (M[endeks] > M[endeks].rolling(10, min_periods=8).mean())
        out["MOMTREND"] = (agirlik_ust(m12, gec).mul(ust.astype(float), axis=0), "kesit")
        e = pd.DataFrame(0.0, index=M.index, columns=M.columns)
        out["IKILI"] = (e.assign(**{endeks: ((M[endeks] / M[endeks].shift(12) - 1) > 0).astype(float)}), "zaman")
        out["FABER"] = (e.assign(**{endeks: ust.astype(float)}), "zaman")
    pos = ((M / M.shift(12) - 1) > 0) & gec
    if endeks in M: pos[endeks] = False
    out["TSMOM"] = (pos.astype(float).div(pos.sum(axis=1).replace(0, np.nan), axis=0).fillna(0.0), "kesit")
    if C is not None:
        mv = minervini(C).reindex(M.index).fillna(False).astype(bool)
        if endeks in mv: mv[endeks] = False
        out["MINERVINI"] = (agirlik_ust(M / M.shift(12) - 1, gec & mv), "kesit")
    if temel is not None:
        EY, ROC, GR = temel
        sk = -(EY.rank(axis=1, ascending=False) + ROC.rank(axis=1, ascending=False))
        out["MAGIC"] = (agirlik_ust(sk, M.notna() & EY.notna() & ROC.notna()), "temel")
        out["GRAHAM"] = (agirlik_ust(GR, M.notna() & GR.notna() & (GR < 1), ters=True), "temel")
    return out


def getiri(W, M, maliyet):
    """Ay sonu ağırlıkla sonraki ayın getirisi − devir × tek yön maliyet."""
    R = M.pct_change(fill_method=None).shift(-1).fillna(0.0)
    brut = (W * R).sum(axis=1)
    devir = W.diff().abs().sum(axis=1).fillna(W.abs().sum(axis=1))
    return (brut - devir * maliyet / 2).shift(1).dropna(), devir.mean()


def kiyas(M, tur, endeks, gec):
    if tur == "zaman" and endeks in M: return M[endeks].pct_change(fill_method=None)
    R = M.pct_change(fill_method=None); g = gec.shift(1, fill_value=False)
    return R.where(g).mean(axis=1)


def plasebo(W, M, gec, maliyet, n=PLASEBO_N, tohum=7):
    """Aynı sayıda varlığı her ay rastgele seçen portföylerin bilgi oranı dağılımı."""
    rng = np.random.default_rng(tohum); say = (W > 0).sum(axis=1); out = []
    k_ = kiyas(M, "kesit", None, gec)
    for _ in range(n):
        Wp = pd.DataFrame(0.0, index=W.index, columns=W.columns)
        for t in W.index:
            k = int(say.loc[t]); aday = np.flatnonzero(gec.loc[t].to_numpy())
            if k and len(aday) >= k: Wp.loc[t, W.columns[rng.choice(aday, k, replace=False)]] = 1.0 / k
        r, _ = getiri(Wp, M, maliyet); x = (r - k_.reindex(r.index)).dropna()
        if len(x) > 12 and x.std() > 0: out.append(float(x.mean() / x.std() * math.sqrt(12)))
    return np.array(out)


def degerle(ad, W, tur, M, gec, endeks, maliyet, pl_ir):
    temel = tur == "temel"; tur = "kesit" if temel else tur
    r, devir = getiri(W, M, maliyet); r2, _ = getiri(W, M, 2 * maliyet)
    k = kiyas(M, tur, endeks, gec).reindex(r.index)
    x = (r - k).dropna(); x2 = (r2 - k).dropna()
    bas = x.index[0] if len(x) else None
    x = x[(W.sum(axis=1).shift(1).reindex(x.index) > 0) | (tur == "zaman")]   # strateji henüz başlamadıysa (ısınma) sayılmaz
    if len(x) < 24:
        if temel and len(x) >= 1:   # bilanço geçmişi kısa: sınanamaz, canlı izlenir
            s_ = (1 + r.loc[x.index]).cumprod(); k_ = (1 + k.loc[x.index]).cumprod()
            return {"ad": ad, "tur": "temel", "karar": "ileri test", "ay": int(len(x)), "bas": str(x.index[0].date()),
                    "toplam": round(float(s_.iloc[-1] - 1), 4), "kiyas_toplam": round(float(k_.iloc[-1] - 1), 4), "fazla_aylik": round(float(x.mean()), 4),
                    "neden": [f"bilanço geçmişi {len(x)} ay: 24 aydan kısa, istatistiksel sınama yapılamaz; oto hesapla canlı izleniyor"]}
        return {"ad": ad, "karar": "az veri", "ay": int(len(x))}
    ir = float(x.mean() / x.std() * math.sqrt(12)) if x.std() > 0 else 0.0
    t = float(x.mean() / (x.std() / math.sqrt(len(x)))) if x.std() > 0 else 0.0
    ir2 = float(x2.mean() / x2.std() * math.sqrt(12)) if x2.std() > 0 else 0.0
    ucte = [float(p.mean()) for p in np.array_split(x.to_numpy(), 3)]
    esik = float(np.quantile(pl_ir, Q)) if len(pl_ir) and tur == "kesit" else 0.0
    s = (1 + r.loc[x.index]).cumprod(); dd = float((s / s.cummax() - 1).min())
    yil = len(x) / 12; cagr = float(s.iloc[-1] ** (1 / yil) - 1) if yil > 0 else None
    kc = float((1 + k.loc[x.index]).prod() ** (1 / yil) - 1) if yil > 0 else None
    return {"ad": ad, "tur": tur, "ay": int(len(x)), "bas": str(x.index[0].date()), "yillik": round(cagr, 4) if cagr is not None else None,
            "kiyas_yillik": round(kc, 4) if kc is not None else None, "fazla_aylik": round(float(x.mean()), 4), "t": round(t, 2), "bilgi_orani": round(ir, 2),
            "bilgi_orani_2x": round(ir2, 2), "plasebo_esik": round(esik, 2), "ucte": [round(u, 4) for u in ucte], "en_buyuk_dusus": round(dd, 3),
            "devir": round(float(devir), 2), "kazanan_ay": round(float((x > 0).mean()), 2), "_x": x}


def canli_liste(S, M, gecen, pz, cikti, ileri=()):
    """Sınamayı geçen stratejilerin BUGÜNKÜ portföyü (son satırdaki karar) → bulten/havuz/aktif_<pz>.json.
    Oto hesap (oto_sanal.havuz_hesap) bu listeyi aynen tutar; liste her ay yenilenir (yeni kuruluş tarihi → eski pozisyonlar satılır)."""
    import requests
    kur = None
    if pz in ("abd", "kripto", "emtia"):
        try:
            dn = requests.get("https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/dunya/ozet.json", timeout=30).json()
            kur = next((x["son"] for x in dn.get("doviz") or [] if x.get("ad") == "USD/TRY"), None)
        except Exception:
            kur = None
    def kod_(k):
        if pz == "abd":
            try:
                import bist_abd as AB; return AB.kod_yap(k)
            except Exception:
                return k if k.endswith(".US") else k + ".US"
        if pz == "kripto": return k if "/" in k else k + "/USDT"
        return k
    tl = lambda k, p: p if pz == "bist" or k in ("GRAMALTIN", "GRAMGUMUS") else (p * kur if kur else None)
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "pz": pz, "usdtry": kur, "stratejiler": {}}
    for ad in gecen:
        W = S[ad][0]; w = W.iloc[-1]; w = w[w > 0]
        if not len(w): continue
        poz = [{"kod": kod_(k), "agirlik": round(float(a), 5), "giris": round(float(M[k].iloc[-1]), 6), "giris_tl": (round(float(tl(k, M[k].iloc[-1])), 6) if tl(k, M[k].iloc[-1]) else None)}
               for k, a in w.sort_values(ascending=False).items() if pd.notna(M[k].iloc[-1])]
        out["stratejiler"][ad] = {"kurulus": str(M.index[-1].date()) if M.index[-1].date() < dt.date.today() else dt.date.today().isoformat(),
                                  "pozisyonlar": poz, "adet": len(poz), **({"ileri_test": True} if ad in ileri else {})}
    try:   # önceki ay geçip bu ay kalan strateji: hesabı nakde geçer (boş liste, yeni kuruluş tarihi)
        once = requests.get(f"https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/havuz/aktif_{pz}.json", timeout=30)
        for ad, v in ((once.json() if once.status_code == 200 else {}).get("stratejiler") or {}).items():
            if ad not in out["stratejiler"] and v.get("pozisyonlar"):
                out["stratejiler"][ad] = {"kurulus": dt.date.today().isoformat(), "pozisyonlar": [], "adet": 0, "durduruldu": True}
    except Exception:
        pass
    os.makedirs(os.path.join(cikti, "havuz"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "havuz", f"aktif_{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(pz, "canlı listeler:", {k: v["adet"] for k, v in out["stratejiler"].items()})


def calistir(cikti, pz):
    import firsat_fabrika as FF
    veri, onder = FF.veri(pz, "G")
    endeks = {"bist": "XU100", "abd": "SPX", "kripto": "BTC"}.get(pz)
    M, G = aylik(veri)
    M = M[M.index >= M.index[0] + pd.DateOffset(months=1)]
    gec = M.notna() & M.shift(12).notna()
    if endeks in gec: gec[endeks] = False          # endeks kesitsel seçimde aday değil
    mal = MALIYET[pz]
    C = pd.DataFrame({k: d["Close"] for k, d in veri.items()}).sort_index()
    C.index = pd.to_datetime(C.index).tz_localize(None) if getattr(pd.to_datetime(C.index), "tz", None) else pd.to_datetime(C.index)
    C = C[~C.index.duplicated(keep="last")]
    tm = None
    if pz in TEMEL_GECIKME:
        try:
            tm = temel_matris(pz, M); print(pz, "bilanço kapsamı (son ay):", int(tm[0].iloc[-1].notna().sum()), "şirket")
        except Exception as x:
            print("bilanço verisi okunamadı:", x, file=sys.stderr)
    S = stratejiler(M, G, endeks, C, tm)
    ornek_W = S["MOM12_1"][0]
    pl = plasebo(ornek_W, M, gec, mal)
    sonuc = [degerle(ad, W, tur, M, gec, endeks, mal, pl) for ad, (W, tur) in S.items()]
    gecerli = [s for s in sonuc if "_x" in s]
    srv = float(np.var(pl / math.sqrt(12))) if len(pl) > 2 else 0.0
    for s in gecerli:
        x = s.pop("_x")
        p_, sr_, s0_ = DG.dsr(x.to_numpy(), srv, len(S))
        s["dsr"] = None if p_ is None else round(p_, 3)
        neden = []
        if s["t"] < T_MIN: neden.append(f"kıyasa göre fazla getiri anlamlı değil (t {s['t']:.1f} < {T_MIN:.0f})")
        if s["tur"] == "kesit" and s["bilgi_orani"] <= s["plasebo_esik"]: neden.append(f"rastgele portföylerin %95'ini geçemedi (bilgi oranı {s['bilgi_orani']:.2f} ≤ {s['plasebo_esik']:.2f})")
        if s["bilgi_orani_2x"] <= 0: neden.append("maliyet iki katında kıyası geçemiyor")
        if min(s["ucte"]) <= 0: neden.append("üç dönemden en az birinde kıyasın gerisinde")
        if s["dsr"] is not None and s["dsr"] < DG.DSR_MIN: neden.append(f"düzeltilmiş Sharpe düşük ({s['dsr']:.2f})")
        s["karar"] = "geçti" if not neden else "kaldı"; s["neden"] = neden
    for s in sonuc: s.pop("_x", None)
    o = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "pz": pz, "varlik": int(M.shape[1]), "ay": int(M.shape[0]),
         "plasebo": {"n": int(len(pl)), "esik95": round(float(np.quantile(pl, Q)), 2) if len(pl) else None},
         "uyari": "Evren bugünkü likit varlıklardan seçildi (hayatta kalma yanlılığı): geçmiş getiriler bir miktar iyimser olabilir.",
         "stratejiler": sorted(sonuc, key=lambda s: ({"geçti": 0, "ileri test": 1}.get(s.get("karar"), 2), -(s.get("bilgi_orani") or -9)))}
    os.makedirs(os.path.join(cikti, "havuz"), exist_ok=True)
    json.dump(o, open(os.path.join(cikti, "havuz", f"rapor_{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    try:   # geçen stratejilerin bugünkü portföyü (oto hesap bu listeyi tutar)
        canli_liste(S, M, [s["ad"] for s in o["stratejiler"] if s.get("karar") in ("geçti", "ileri test")], pz, cikti,
                    ileri={s["ad"] for s in o["stratejiler"] if s.get("karar") == "ileri test"})
    except Exception as x:
        print("canlı liste yazılamadı:", x, file=sys.stderr)
    print(pz, M.shape, "plasebo eşiği", o["plasebo"])
    for s in o["stratejiler"]:
        print(f"  {s['ad']:9s} {s.get('karar'):7s} yıllık {s.get('yillik')} kıyas {s.get('kiyas_yillik')} t {s.get('t')} BO {s.get('bilgi_orani')} BO2x {s.get('bilgi_orani_2x')} "
              f"dsr {s.get('dsr')} üç {s.get('ucte')} | {'; '.join(s.get('neden') or [])}")


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "bist")
