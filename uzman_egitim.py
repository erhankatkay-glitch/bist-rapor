# -*- coding: utf-8 -*-
"""10 UZMANLI EKİBİN GEÇMİŞLE EĞİTİMİ — canlı öğrenmenin haftalarca veri beklemesine gerek kalmasın.

Fiyat ve hacimden hesaplanan uzmanlar (trend, momentum, Weinstein, hacim/para akışı, risk) için son ~5 yılda her 10 işlem gününde
bir "o gün ne bilinirdi" anlık görüntüsü kurulur. Göstergeler nedenseldir (gelecek_denetimi.py ile doğrulandı): t gününün satırı
yalnız t'ye kadarki veriyle hesaplanmış olur. Her görüntüde uzman puanları canlıdakiyle AYNI fonksiyonlarla (uzman_ekibi.FN) üretilir,
sonraki 10 / 20 / 60 işlem günündeki kesitsel fazla getiriyle sıra korelasyonu (IC) ölçülür. Ayrıca piyasa rejimine göre
(endeks 200 günlük ortalamanın üstünde / altında) ayrı IC.

Doğrulama (eğitim işe yarıyor mu?): ilk yarıda öğrenilen ağırlıklar ikinci yarıya uygulanır; komitenin örneklem dışı IC'si
eşit ağırlık ve önsel ağırlıkla karşılaştırılır. Öğrenilmiş ağırlık kazanmıyorsa kullanılmaz ("tahmin birleştirme bulmacası":
basit ortalama çoğu zaman tahmin edilmiş ağırlıkları geçer; bu yüzden ağırlıklar eşite doğru büzülür).
FiboAyna, temel, makro, SMC ve geçmiş test uzmanlarının girdisi geriye dönük kurulamaz; onlar canlı anlık görüntülerle öğrenir.
Çıktı: bulten/ekip10/egitim_<pz>.json. Kullanım: python uzman_egitim.py <cikti> <pz>"""
import datetime as dt
import json
import os
import sys
import time

import numpy as np
import pandas as pd

import alfa as AL
import bist_teknik as T
import makro as MK
import supurme as SP
import tarayici as TR
import uzman_ekibi as U

GERI = ("trend", "momentum", "weinstein", "akis", "risk")      # geriye dönük kurulabilen uzmanlar
ADIM, YIL = 10, 5
UFUK = {"kisa": 10, "orta": 20, "uzun": 60}


def satirlar(h, G, t):
    """t gününün tarayıcı alanları (yalnız t'ye kadarki veri)."""
    hk, Gk = h.iloc[:t + 1], G.iloc[:t + 1]; c = float(hk["Close"].iloc[-1])
    son = lambda k: float(Gk[k].iloc[-1]) if k in Gk and np.isfinite(Gk[k].iloc[-1]) else None
    r = {"Fiyat": c, "RSI": son("RSI"), "ADX": son("ADX"), "ATR %": (son("ATR") / c) if son("ATR") and c else None, "EMA sırası": TR._ema_sirasi(Gk)}
    try:
        os.environ["LPPLS_KAPALI"] = "1"
        r.update(TR._pro_alanlar(Gk, hk, c))
    except Exception:
        pass
    r.pop("_m", None)
    return r


EN_AZ = 15   # bir günde ölçüm için en az varlık (emtiada evren küçük: 8)


def _ic(a, b):
    a, b = pd.Series(a, dtype=float), pd.Series(b, dtype=float); m = a.notna() & b.notna()
    if m.sum() < EN_AZ or a[m].nunique() < 3: return None
    return float(a[m].rank().corr(b[m].rank()))


def calistir(cikti, pz):
    import firsat_fabrika as FF
    global EN_AZ
    EN_AZ = 8 if pz == "emtia" else 15
    t0 = time.time()
    veri, onder = FF.veri(pz, "G")
    endeks = veri.get(onder) if onder else None
    V = {k: d for k, d in veri.items() if k != onder and len(d) > 300}
    G = {k: T.gostergeler(d) for k, d in V.items()}
    AF, SPP, TKS = {}, {}, {}
    import teknik_kutuphane as TK
    for k, d in V.items():
        try: SPP[k] = SP.puan_seri(SP.olaylar(d))
        except Exception as e: print("süpürme", k, str(e)[:60])
        try:   # 12.12.2026 teknik kütüphane uzmanı: canlıdaki katman puanının (TK.ozet) aynısı mum mum → geçmiş IC ölçülür
            dd = d[[c_ for c_ in ("Open", "High", "Low", "Close", "Volume") if c_ in d]].dropna(subset=["Close"])
            if "Volume" not in dd: dd = dd.assign(Volume=1.0)
            TKS[k] = TK.skor_serisi(dd).reindex(d.index)
        except Exception as e: print("teknik kütüphane", k, str(e)[:60])
        try: AF[k] = AL.ozellikler(d)
        except Exception as e: print("alfa özellik", k, str(e)[:60])
    tum = sorted(set().union(*[d.index for d in V.values()]))
    tum = [x for x in tum if x >= tum[-1] - pd.Timedelta(days=int(365 * YIL))]
    tarihler = tum[260:-1:ADIM]
    rej = None
    if endeks is not None:
        e = endeks["Close"]; rej = (e > e.rolling(200, min_periods=150).mean())
    kayit = []
    for tr in tarihler:
        R, fy, kod_ = [], [], []
        for k, d in V.items():
            t = int(d.index.searchsorted(tr, side="right")) - 1          # o güne kadarki son mum (vadeli tatil günleri farklı olabilir)
            if t < 0 or (tr - d.index[t]).days > 4: continue
            if t < 260: continue
            r = satirlar(d, G[k], t); R.append(r); kod_.append(k)
            fy.append({u: (float(d["Close"].iloc[t + n] / d["Close"].iloc[t] - 1) if t + n < len(d) else np.nan) for u, n in UFUK.items()})
        if len(R) < EN_AZ: continue
        df = pd.DataFrame(R)
        # kesitsel alanlar (tarayici.tablo ile aynı tanım): momentum puanı ve göreli güç (6 aylık getirinin sıra yüzdeliği)
        b = sum(w * pd.to_numeric(df.get(c_), errors="coerce").fillna(0) for c_, w in (("3A değişim", 0.4), ("6A değişim", 0.2), ("9A değişim", 0.2), ("1Y değişim", 0.2)))
        df["Momentum puanı"] = (b.rank(pct=True) * 100).round(0)
        df["RS"] = (pd.to_numeric(df.get("6A değişim"), errors="coerce").rank(pct=True) * 100).round(0)
        puan = {u: [] for u in GERI}
        puan["supurme"] = [float(SPP[k].iloc[V[k].index.searchsorted(tr, side="right") - 1]) if k in SPP else None for k in kod_]
        puan["teknik"] = [(lambda v_: None if v_ != v_ else float(v_))(TKS[k].iloc[V[k].index.searchsorted(tr, side="right") - 1]) if k in TKS else None for k in kod_]
        for _, r in df.iterrows():
            r = r.to_dict()
            for u in GERI:
                try: v = U.FN[u](r); puan[u].append(None if v is None else v[0])
                except Exception: puan[u].append(None)
        X = AL.kesit({k: AF[k].iloc[V[k].index.searchsorted(tr, side="right") - 1] for k in kod_ if k in AF}).reindex(kod_)
        F = pd.DataFrame(fy)
        ex = F - F.mean()                    # kesitsel fazla getiri (eşit ağırlıklı evren ortalamasına göre)
        r_ = None if rej is None else bool(rej.asof(tr)) if not pd.isna(rej.asof(tr)) else None
        kayit.append({"tarih": str(tr.date()), "rejim": None if r_ is None else ("yukselis" if r_ else "dusus"), "n": len(df),
                      "puan": puan, "ileri": {u: ex[u].tolist() for u in UFUK}, "alfa_x": X.reset_index(drop=True)})
    print(pz, len(kayit), "anlık görüntü", round(time.time() - t0), "sn")
    # alfa uzmanı: çapraz uydurmayla örneklem dışı puanlar → diğer uzmanlarla aynı tablolarda ölçülür
    UZ = list(GERI) + ["supurme", "teknik"]; alfa_bilgi = None
    if len(kayit) >= 30:
        cp, ara = AL.capraz(kayit, "orta", ambargo=-(-UFUK["uzun"] // ADIM), en_az=EN_AZ)
        if any(x is not None for x in cp):
            for k, x in zip(kayit, cp): k["puan"]["alfa"] = x if x is not None else [None] * k["n"]
            UZ.append("alfa")
            son = AL.egit(kayit, "orta", EN_AZ)
            alfa_bilgi = {"model": son, "capraz": ara}
    # IC tabloları
    def ic_tablo(K):
        out = {}
        for uf in UFUK:
            out[uf] = {}
            for u in UZ:
                L = [x for x in (_ic(k["puan"][u], k["ileri"][uf]) for k in K) if x is not None]
                if len(L) < 6: out[uf][u] = {"ic": None, "n": len(L)}; continue
                m, s = float(np.mean(L)), float(np.std(L, ddof=1))
                out[uf][u] = {"ic": round(m, 4), "n": len(L), "t": round(m / (s / np.sqrt(len(L))), 2) if s > 0 else None, "isabet": round(float(np.mean([x > 0 for x in L])), 2)}
        return out
    ozet = {"tum": ic_tablo(kayit), "rejim": {g: ic_tablo([k for k in kayit if k["rejim"] == g]) for g in ("yukselis", "dusus")}}
    # örneklem dışı doğrulama: ilk yarının ağırlığı ikinci yarıda
    yarim = len(kayit) // 2; A, B = kayit[:yarim], kayit[yarim:]
    dogrula = {}
    if len(A) >= 12 and len(B) >= 12:
        ica = ic_tablo(A)
        for uf in UFUK:
            def komite(K, w):
                L = []
                for k in K:
                    P = pd.DataFrame({u: pd.Series(k["puan"][u], dtype=float) for u in UZ})
                    s = sum(P[u].fillna(0) * w.get(u, 0) for u in UZ) / (sum(w.values()) or 1)
                    x = _ic(s, k["ileri"][uf])
                    if x is not None: L.append(x)
                return round(float(np.mean(L)), 4) if L else None, len(L)
            esit = {u: 1.0 for u in UZ}
            onsel = {u: U.ONSEL[uf].get(u, 1.0) for u in UZ}
            ogr = {u: max(0.0, 1 + 10 * ((ica[uf][u] or {}).get("ic") or 0)) for u in UZ}
            ogr = {u: 0.5 * ogr[u] + 0.5 for u in UZ}       # eşite doğru %50 büzülme
            dogrula[uf] = {"esit": komite(B, esit)[0], "onsel": komite(B, onsel)[0], "ogrenilmis": komite(B, ogr)[0], "n": komite(B, esit)[1]}
            dogrula[uf]["karar"] = "öğrenilmiş" if (dogrula[uf]["ogrenilmis"] or -9) > max(dogrula[uf]["esit"] or -9, dogrula[uf]["onsel"] or -9) else \
                                   "eşit" if (dogrula[uf]["esit"] or -9) >= (dogrula[uf]["onsel"] or -9) else "önsel"
    if alfa_bilgi:   # örneklem dışı (çapraz) orta vade IC'si anlamlı ve artıysa canlıda açılır
        a_ = ozet["tum"]["orta"].get("alfa") or {}
        alfa_bilgi["acik"] = bool(alfa_bilgi["model"]) and (a_.get("ic") or 0) > 0 and (a_.get("t") or 0) >= 2
        alfa_bilgi["dis_ic"] = {uf: ozet["tum"][uf].get("alfa") for uf in UFUK}
    # makro (FRED) skorunun bu piyasanın endeksiyle geçmiş ilişkisi
    mk = None
    try:
        B = MK.bilesenler(MK.seriler())
        if not B.empty:
            if endeks is not None: ek = endeks["Close"]
            else:
                Rt = pd.DataFrame({k: d["Close"].pct_change() for k, d in V.items()}).mean(axis=1, skipna=True)
                ek = (1 + Rt.fillna(0)).cumprod()
            ek = ek[ek.index >= ek.index[-1] - pd.Timedelta(days=int(365 * 10))]
            mk = MK.dogrula(MK.skor(B, pz), ek)
    except Exception as e:
        print("makro doğrulama", str(e)[:100])
    hafiza = hafiza_kur(kayit, UZ)
    sp = None
    try: sp = SP.olay_calismasi(V)
    except Exception as e: print("süpürme olay çalışması", str(e)[:100])
    o = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "pz": pz, "uzmanlar": UZ,
         "alfa": alfa_bilgi, "makro": mk, "hafiza": hafiza, "supurme": sp, "goruntu": len(kayit),
         "donem": [kayit[0]["tarih"], kayit[-1]["tarih"]] if kayit else None, "ic": ozet, "dogrulama": dogrula,
         "not": "Geçmiş eğitim yalnız fiyat ve hacimden kurulabilen 5 uzmanı kapsar; diğerleri canlı öğrenir. Evren bugünkü likit varlıklar (hayatta kalma yanlılığı)."}
    os.makedirs(os.path.join(cikti, "ekip10"), exist_ok=True)
    json.dump(o, open(os.path.join(cikti, "ekip10", f"egitim_{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x))
    for uf in UFUK: print(pz, uf, {u: (v["ic"], v.get("t")) for u, v in ozet["tum"][uf].items()}, "| doğrulama", dogrula.get(uf))
    print(pz, "alfa:", None if not alfa_bilgi else (alfa_bilgi["acik"], (alfa_bilgi["model"] or {}).get("ozellik")), "| makro:", mk,
          "| hafıza:", len(hafiza), "kurulum")
    if sp: print(pz, "süpürme:", {k: (v["n"], v["fazla"], v["t"], v["ilk"], v["ikinci"]) for k, v in sp["istatistik"].items()}, sp["al_gecerli"], sp["sat_gecerli"])


def hafiza_kur(kayit, UZ, uf="orta", en_az_n=40):
    """Yansıma hafızası (TradingAgents'taki karar → sonuç → ders günlüğünün kural tabanlı karşılığı): eşit ağırlıklı komitenin
    görüşleri, kurulum imzasına (rejim, görüş, görüşü sürükleyen uzman) göre gruplanır; sonraki ≈1 aydaki fazla getiriyle isabet."""
    G = {}
    for k in kayit:
        P = pd.DataFrame({u: pd.Series(k["puan"][u], dtype=float) for u in UZ})
        kom = P.mean(axis=1, skipna=True); ex = pd.Series(k["ileri"][uf], dtype=float)
        for i in range(len(P)):
            s = kom.iloc[i]
            if pd.isna(s) or pd.isna(ex.iloc[i]): continue
            gor = "OLUMLU" if s >= 0.45 else "OLUMSUZ" if s <= -0.45 else None
            if not gor: continue
            satir = P.iloc[i].dropna()
            if satir.empty: continue
            surukle = satir.idxmax() if gor == "OLUMLU" else satir.idxmin()
            imza = f"{k['rejim'] or '-'}|{gor}|{surukle}"
            g = G.setdefault(imza, [0, 0, 0.0]); g[0] += 1
            g[1] += int((ex.iloc[i] > 0) if gor == "OLUMLU" else (ex.iloc[i] < 0)); g[2] += float(ex.iloc[i])
    return {im: {"n": n, "isabet": round(h / n, 3), "fazla": round(t / n, 4)} for im, (n, h, t) in G.items() if n >= en_az_n}


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "bist")
