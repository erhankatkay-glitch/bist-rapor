# -*- coding: utf-8 -*-
"""META-ETİKETLEME (López de Prado, "Advances in Financial Machine Learning", Böl. 3.6) — öğrenen katmanın yeni görevi.

Eski öğrenen katman 100 puanlık masa adaylarından kazananı seçmeye çalışıyordu; o havuz baştan ekside (−0,13R) ve puanlar sonucu
taşımıyor → tabandan iyi olamadı. Burada BİRİNCİL karar (yön + giriş + stop + çıkış) testi geçmiş stratejiden gelir; öğrenen katman
yalnız "bu sinyal bu koşulda tutar mı?" sorusunu sorar ve zayıf sinyali eler. Yön üretmez, işlem açtırmaz; yalnız eler.

Havuz: ICT testinin KRİPTO GÜNLÜK'te güncel kararı "geçti" ya da "ileri test" olan kurallarının BÜTÜN geçmiş işlemleri (maliyet düşülmüş R).
Kural başına ayrı modeller (ict_test içindeki eski süzgeç: 572–4885 işlem, 5 özellik) şansı geçemedi → kurallar birleştirilir
(örnek sayısı artar) ve bağlam zenginleşir. Özellikler (hepsi giriş mumunun KAPANIŞINDA bilinir; işlem yönünde = kısa işlemde aynalı):
  stop %, RSI, EMA50 uzaklığı, ATR %, haftanın günü (eski 5) · BTC: SMA200 uzaklığı, 20 mum getirisi, oynaklık rejimi (ATR % / son 100
  mumun ortancası) · piyasa genişliği (evrende kapanışı SMA20 üstünde olan coin payı − 0,5) · coinin BTC'ye göre 20 mum göreli gücü ·
  teknik kütüphane skoru (teknik_kutuphane.skor_serisi) · kural kimliği (tek-sıcak).
Öğrenme: kv_masa_test.ogren — önce tahmin, sonra öğren; etiket ancak işlem GERÇEKTEN kapandıktan sonra öğrenilir (sızıntısız).
Karar kapıları (hepsi): (1) model tabandan iyi (log-loss farkının haftaya göre kümelenmiş t ≥ 2); (2) görülmemiş ikinci yarıda,
eşiği YALNIZ ilk yarının tahminlerinden belirlenen süzgeçten geçen işlemlerin ortalaması − bütün işlemlerin ortalaması ≥ +0,05R ve haftalık
blok önyüklemede bu farkın %5 alt sınırı > 0; (3) süzülenler artıda; (4) ikinci yarının 3 diliminin en az 2'sinde fark artı;
(5) sağlama: özellikler zamanda karıştırılınca (bilgi kopar) aynı süzgeç fark üretmemeli (yoksa ölçümde kusur var).
Geçerse canlıda (ict_canli.py) aynı özellik fonksiyonuyla olasılık hesaplanır; eşiğin altındaki sinyal "elendi" olur (masa almaz).
Geçmezse hiçbir şeyi değiştirmez. Kullanım: python meta_etiket.py <cikti>"""
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ESIK_ORAN = 0.30          # süzgeç: ilk yarı tahminlerinin alt %30'u elenir
FARK_MIN = 0.05


def log(*a): print(*a, flush=True)


def genislik_serisi(V, n=20):
    """Her gün: evrende kapanışı SMA20 üstünde olan coinlerin payı (o gün verisi olanlar arasında)."""
    ust, say = None, None
    for d in V.values():
        c = d["Close"].astype(float); s = c.rolling(n, min_periods=n).mean()
        u = (c > s).astype(float).where(s.notna()); v = s.notna().astype(float)
        ust = u.fillna(0) if ust is None else ust.add(u.fillna(0), fill_value=0)
        say = v if say is None else say.add(v, fill_value=0)
    if ust is None: return pd.Series(dtype=float)
    return (ust / say.replace(0, np.nan)).dropna()


def btc_ozellik(btc):
    """BTC günlük tablosundan (işlem yönünde: kısa için aynalı verilir) mum mum: SMA200 uzaklığı, 20 mum getirisi, oynaklık rejimi."""
    import ict_kural as IK
    c = btc["Close"].astype(float); A = pd.Series(IK.atr(btc), index=btc.index) / c
    return pd.DataFrame({"sma200": c / c.rolling(200, min_periods=120).mean() - 1, "g20": c / c.shift(20) - 1,
                         "oyn": A / A.rolling(100, min_periods=50).median()}, index=btc.index)


def _asof(s, t):
    try:
        i = s.index.searchsorted(t, side="right") - 1
        return float(s.iloc[i]) if i >= 0 else np.nan
    except Exception:
        return np.nan


OZ_AD = ["stop %", "RSI", "EMA50 uzaklığı", "ATR %", "haftanın günü", "BTC SMA200 uzaklığı", "BTC 20 mum getirisi", "BTC oynaklık rejimi",
         "piyasa genişliği", "BTC'ye göre göreli güç", "teknik kütüphane skoru"]


def ozellik(dd, k, risk, model, yon, BTC, gen, kurallar, skor=None):
    """Tek sinyalin özellik vektörü. dd: İŞLEM YÖNÜNDEKİ mum tablosu (kısa = aynalı), k: sinyal mumu, risk: stop oranı,
    BTC: {+1: btc_ozellik(gerçek), −1: btc_ozellik(aynalı)}, gen: genislik_serisi, kurallar: tek-sıcak sırası, skor: skor_serisi(dd) (önbellek)."""
    import ict_kural as IK
    import teknik_kutuphane as TK
    cc = dd["Close"].to_numpy(float); e50 = pd.Series(cc).ewm(span=50, adjust=False).mean().to_numpy()
    df_ = pd.Series(cc).diff(); up = df_.clip(lower=0).ewm(alpha=1 / 14).mean(); dn = (-df_.clip(upper=0)).ewm(alpha=1 / 14).mean()
    rs = (100 - 100 / (1 + up / dn.replace(0, np.nan))).fillna(50).to_numpy(); A = IK.atr(dd); ix = dd.index
    t0 = ix[k]; t1 = ix[k] + (ix[k] - ix[k - 1]) if k > 0 else ix[k]
    B = BTC[1 if yon > 0 else -1]
    g20c = cc[k] / cc[k - 20] - 1 if k >= 20 else np.nan
    if skor is None: skor = TK.skor_serisi(dd)
    x = [risk, rs[k] / 100, cc[k] / e50[k] - 1, A[k] / cc[k], float(pd.Timestamp(t1).dayofweek) / 6,
         _asof(B["sma200"], t0), _asof(B["g20"], t0), _asof(B["oyn"], t0),
         (_asof(gen, t0) - 0.5) * (1 if yon > 0 else -1), g20c - _asof(B["g20"], t0), float(skor.iloc[k]) if k < len(skor) else np.nan]
    x += [1.0 if (model, yon) == kk else 0.0 for kk in kurallar]
    return np.nan_to_num(np.array(x, float), nan=0.0, posinf=0.0, neginf=0.0)


def olasilik(M, x):
    z = np.clip((np.asarray(x, float) - np.array(M["olcek"]["mu"])) / np.maximum(np.array(M["olcek"]["sd"]), 1e-6), -5, 5)
    v = float(np.dot(M["w"], np.r_[1.0, z])); return 1 / (1 + math.exp(-max(-30, min(30, v))))


def degerlendir(X, y, R, T, TC, rng=None):
    """Sızıntısız öğrenme + süzgeç kapıları. X sıralı (karar zamanına göre). → sonuç sözlüğü (ve canlı parametreler)."""
    import kv_masa_test as KT
    rng = rng or np.random.default_rng(23)
    og = KT.ogren(X, y, T, TC); P = og.pop("_p"); n = len(P); yari = n // 2
    q = float(np.quantile(P[:yari], ESIK_ORAN))           # eşik YALNIZ ilk yarının tahminlerinden
    R2, P2, T2 = R[yari:], P[yari:], np.array(T[yari:]); tut = P2 >= q
    tum, suz = float(R2.mean()), (float(R2[tut].mean()) if tut.any() else float("nan")); ele = float(R2[~tut].mean()) if (~tut).any() else float("nan")
    fark = suz - tum
    hafta = pd.to_datetime(pd.Series(T2)).dt.to_period("W").astype(str).to_numpy(); hk = pd.unique(hafta)
    gi = {h: np.flatnonzero(hafta == h) for h in hk}; bs = []
    for _ in range(2000):   # haftalık blok önyükleme: süzgecin farkı (süzülen ort. − hepsi ort.)
        ix = np.concatenate([gi[h] for h in rng.choice(hk, len(hk))]); m_ = tut[ix]
        if m_.any(): bs.append(R2[ix][m_].mean() - R2[ix].mean())
    alt = float(np.quantile(bs, 0.05)) if bs else float("nan")
    dil = [float(R2[s][tut[s]].mean() - R2[s].mean()) if tut[s].any() else 0.0 for s in np.array_split(np.arange(len(R2)), 3)]
    # sağlama: özellik satırlarını karıştır (bilgi kopar, etiket ve zaman aynı) → süzgeç farkı ~0 olmalı
    Xk = X[rng.permutation(n)]; ogk = KT.ogren(Xk, y, T, TC); Pk = ogk.pop("_p"); qk = float(np.quantile(Pk[:yari], ESIK_ORAN)); tk_ = Pk[yari:] >= qk
    fark_k = float(R2[tk_].mean() - R2.mean()) if tk_.any() else 0.0
    neden = []
    if og["karar"] != "geçti": neden.append(f"model tabandan iyi değil (log-loss farkı t {og['tabana_fark_t']:.2f} < 2)")
    if not (fark >= FARK_MIN): neden.append(f"süzgeç farkı {fark:+.3f}R < +{FARK_MIN}R")
    if not (alt > 0): neden.append(f"haftalık önyüklemede farkın %5 alt sınırı {alt:+.3f}R ≤ 0")
    if not (suz > 0): neden.append(f"süzülen işlemler eksi ({suz:+.3f}R)")
    if sum(1 for v in dil if v > 0) < 2: neden.append(f"ikinci yarının 3 diliminden yalnız {sum(1 for v in dil if v > 0)}'inde fark artı")
    if fark_k >= max(FARK_MIN, 0.5 * fark) and fark > 0: neden.append(f"sağlama: karıştırılmış özelliklerde de fark {fark_k:+.3f}R (ölçüm şüpheli)")
    # canlı eşik: SON model ağırlıklarıyla ikinci yarının olasılık dağılımında aynı oran (ölçek kayması olmasın)
    Z = np.clip((X[yari:] - np.array(og["olcek"]["mu"])) / np.array(og["olcek"]["sd"]), -5, 5)
    Ps = 1 / (1 + np.exp(-(np.c_[np.ones(len(Z)), Z] @ np.array(og["lojistik_w"]))))
    return {**{k: og[k] for k in ("ornek", "artı_oran", "kazanan", "tabana_fark_t", "taban", "lojistik", "lojistik_l2", "sinir_agi", "sizintisiz")},
            "ikinci_yari": {"hepsi_R": round(tum, 3), "suzulen_R": round(suz, 3), "elenen_R": round(ele, 3), "fark_R": round(fark, 3),
                            "onyukleme_alt_R": round(alt, 3), "dilim_fark_R": [round(v, 3) for v in dil], "elenen_oran": round(float((~tut).mean()), 3),
                            "n": int(len(R2)), "karistirilmis_fark_R": round(fark_k, 3)},
            "karar": "geçti" if not neden else "kaldı", "neden": neden,
            "canli": {"olcek": og["olcek"], "w": og["lojistik_w"], "esik": round(float(np.quantile(Ps, ESIK_ORAN)), 4)}}


def havuz(V, BTCd, kurallar, MAL, rng=None):
    """ICT kurallarının işlemleri + özellikleri. → X, y, R, T, TC, ayrıntı."""
    import ict_kural as IK
    import ict_test as IT
    import teknik_kutuphane as TK
    rng = rng or np.random.default_rng(5)
    gen = genislik_serisi(V); BTC = {1: btc_ozellik(BTCd), -1: btc_ozellik(IK.ayna(BTCd[["Open", "High", "Low", "Close"]]))}
    sat, skor = [], {}
    for model, yon in kurallar:
        L = []
        try: s = IT.degerlendir(V, model, "kripto", "G", "uzun" if yon > 0 else "kisa", MAL, "yil", rng, topla=L)
        except Exception as ex: log("kural", model, yon, str(ex)[:100]); continue
        log("kural", model, "uzun" if yon > 0 else "kısa", "işlem", len(L), "ort R", s.get("ort_R"), s.get("karar"))
        for x, net, dd in L:
            if dd is None: continue
            key = (x["kod"], yon)
            if key not in skor:
                try: skor[key] = TK.skor_serisi(dd)
                except Exception: skor[key] = pd.Series(0.0, index=dd.index)
            sat.append((pd.Timestamp(x["t"]), x["tc"], ozellik(dd, int(x["k"]), float(x["risk"]), model, yon, BTC, gen, kurallar, skor[key]), net, model, yon))
    sat.sort(key=lambda z: z[0])
    X = np.array([z[2] for z in sat], float); R = np.array([z[3] for z in sat], float)
    return X, (R > 0).astype(float), R, [str(z[0]) for z in sat], [str(z[1]) for z in sat], sat


def rejim_kimligi(R, T, lider):
    """Havuzun BTC rejimine göre sonucu (teknik_kutuphane.rejim_serisi): {yükseliş|düşüş|yatay: {n, ort_R}}."""
    import teknik_kutuphane as TK
    try:
        G = TK.rejim_ekle(pd.DatetimeIndex(pd.to_datetime(list(T))), TK.rejim_serisi(lider), pd.Timedelta(days=1))
        return {ad: {"n": int(G[k].sum()), "ort_R": round(float(np.asarray(R)[G[k].to_numpy(bool)].mean()), 3) if G[k].any() else None}
                for k, ad in (("S_rejim_yukselis", "yükseliş"), ("S_rejim_dusus", "düşüş"), ("S_rejim_yatay", "yatay"))}
    except Exception as ex:
        return {"hata": str(ex)[:80]}


def kurallar_al(al):
    I = al("degerlendirme/ict.json") or {}
    return sorted({(s["model"], 1 if s["yon"] == "uzun" else -1) for s in I.get("sonuc", [])
                   if s.get("pz") == "kripto" and s.get("tf") == "G" and s.get("karar") in ("geçti", "ileri test")})


def calistir(cikti):
    import firsat_fabrika as FF
    import ict_kural as IK
    import ict_test as IT
    import oto_sanal as OS
    KUR = kurallar_al(OS._al)
    if not KUR: log("kripto günlükte geçen / ileri testte ICT kuralı yok"); return
    V, onder = __import__("veri_temizle").veri("kripto", "G")
    BTCd = V[onder][["Open", "High", "Low", "Close"]].dropna()
    IK.REF["kripto"] = BTCd
    V = {k: v[["Open", "High", "Low", "Close"]].dropna() for k, v in V.items() if k != onder}
    for v in V.values(): v.attrs["ref"] = "kripto"
    log("evren", len(V), "kural", KUR)
    X, y, R, T, TC, sat = havuz(V, BTCd, KUR, IT.MAL["kripto"])
    if len(R) < 500: log("havuz küçük:", len(R)); return
    S = degerlendir(X, y, R, T, TC)
    # kurala göre: süzgeç her kuralda mı çalışıyor (bilgi)
    kural_ozet = {}
    for (m, yy) in KUR:
        mk = np.array([z[4] == m and z[5] == yy for z in sat])
        if mk.any(): kural_ozet[f"{m} {'uzun' if yy > 0 else 'kısa'}"] = {"n": int(mk.sum()), "ort_R": round(float(R[mk].mean()), 3)}
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "yontem": "meta-etiketleme (birincil sinyal: testi geçen ICT kuralları, kripto günlük)",
           "kurallar": [[m, yy] for m, yy in KUR], "ozellik": OZ_AD + [f"kural: {m} {'uzun' if yy > 0 else 'kısa'}" for m, yy in KUR],
           "havuz": {"n": int(len(R)), "ort_R": round(float(R.mean()), 3), "baslangic": T[0][:10], "bitis": T[-1][:10], "kural": kural_ozet},
           "olcut_havuz": __import__("olcut").olcutler(list(R), T), "rejim_kimligi": rejim_kimligi(R, T, BTCd), **S}
    log("META:", out["karar"], out["ikinci_yari"], out["neden"])
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "meta_etiket.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
