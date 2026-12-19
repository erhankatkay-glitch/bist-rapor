# -*- coding: utf-8 -*-
"""İĞNE (likidite süpürme) STRATEJİSİNİN GEÇMİŞ TESTİ — bütün Binance vadeli coinleri, saatlik, işlem en çok 24 saat.

Sinyal canlıdaki igne.tetik() fonksiyonunun KENDİSİ: her saat kapanışında yalnız o ana kadarki son 300 saatlik mum (geleceğe bakmaz).
  (fiyata %2 içinde en az 2 süpürülmemiş likidite seviyesi, en yakını 1,5 ATR içinde, son 3 saatte o yöne ≥ %0,4 hareket)
Üç işlem biçimi (hepsi sinyalden SONRAKİ mumdan; boşluklu açılışta stop / hedef açılıştan dolar; aynı mumda stop + hedef → stop sayılır):
  V1 iğneye doğru   : sinyal yönünde piyasadan gir, hedef en yakın seviye, stop 1 ATR ters yönde
  V2 süpürme dönüşü : 6 saat içinde bir mum seviyeyi fitille delip seviyenin öbür yanında kapanırsa ERTESİ mum ters yönde gir;
                      stop fitilin ucu ± 0,1 ATR, hedef 2R
  V3 limit karşılama: seviyeye 6 saat geçerli limit emir (ters yönde); stop seviyenin 1 ATR ötesi, hedef sinyal anındaki fiyat
Hepsi 24 saatte kapanır. Maliyet: gidiş-dönüş %0,15 (vadeli taker %0,05 × 2 + kayma), R'den düşülür. Coin başına aynı anda tek işlem.
Karşılaştırma: her işlem için aynı coinde rastgele 5 saatte AYNI geometri (stop / hedef ATR katı, yön, süre) → FAZLA getiri.
Seçim yalnız ilk %60 dönemde (biçim), sınama son %40: fazla ≥ 0,05R, güne göre kümelenmiş t ≥ 2, DSR (3 deneme) ≥ 0,95,
2 kat maliyette artı, sınamanın 3 diliminin en az 2'si artı. Geçerse Kripto Vadeli Ekibi'ne strateji olarak bağlanabilir; geçmezse işlem açmaz.
Kullanım: python igne_test.py <cikti> [coin sayısı=120] [gün=730]"""
import datetime as dt
import json
import os
import sys
import time

import numpy as np
import pandas as pd

import igne as IG

MAL = 0.0015
PENCERE = 300
TUT = 24
BEKLE = 6


def log(*a): print(*a, flush=True)


def saatlik(baz, gun):
    """Binance spot saatlik mumları (sayfalı, kapanmış), data-api.binance.vision."""
    import bist_kripto as KR
    son = int(time.time() * 1000); bas = son - gun * 86400 * 1000; out = []
    while bas < son:
        r = KR._get(f"{KR.BINANCE}/klines", symbol=f"{baz}USDT", interval="1h", startTime=bas, limit=1000)
        if not r: break
        out += r; yeni = int(r[-1][0]) + 3600 * 1000
        if yeni <= bas or len(r) < 1000: break
        bas = yeni; time.sleep(0.05)
    if not out: return None
    d = pd.DataFrame(out).iloc[:, :7]; d.columns = ["t", "Open", "High", "Low", "Close", "Volume", "ct"]
    d.index = pd.to_datetime(d["t"], unit="ms"); d = d[~d.index.duplicated()]
    d = d[d["ct"].astype(float) < time.time() * 1000]
    return d[["Open", "High", "Low", "Close"]].astype(float)


def atr_seri(H, L, C, n=14):
    tr = np.r_[H[0] - L[0], np.maximum(H[1:] - L[1:], np.maximum(np.abs(H[1:] - C[:-1]), np.abs(L[1:] - C[:-1])))]
    return pd.Series(tr).rolling(n, min_periods=n).mean().to_numpy()


def sinyaller(H, L, C):
    """Her saat t için igne.tetik(son 300 mum) → [(t, yon, s1, fiyat, atr)]. Ön süzgeç: |3 saatlik hareket| ≥ %0,4 (tetik zaten ister)."""
    out = []; n = len(C)
    iv = np.full(n, 0.0); iv[3:] = np.abs(C[3:] / C[:-3] - 1)
    for t in np.flatnonzero(iv >= 0.004):
        if t < PENCERE: continue
        s = slice(t + 1 - PENCERE, t + 1)
        try: u = IG.tetik(H[s], L[s], C[s])
        except Exception: u = None
        if u: out.append((int(t), int(u["yon"]), float(u["seviyeler"][0]), float(C[t]), float(IG.atr(H[s], L[s], C[s]))))
    return out


def braket(o, h, l, c, gi, yon, E, S, T, son, limit=False):
    """→ (R brüt, çıkış mumu). yon işlem yönü; S stop, T hedef (None: yok). limit=True: giriş mumu içinde dolum → o mumda yalnız stop
    denetlenir (mumun tepesi / dibi dolumdan ÖNCE oluşmuş olabilir; hedef sayılırsa geleceğe bakılır)."""
    rk = abs(E - S)
    if not rk > 0: return None
    for j in range(gi, son + 1):
        if yon > 0:
            if l[j] <= S: px = S if o[j] >= S or j == gi else o[j]; return (px - E) / rk, j
            if limit and j == gi: continue
            if T is not None and h[j] >= T: px = T if o[j] <= T or j == gi else o[j]; return (px - E) / rk, j
        else:
            if h[j] >= S: px = S if o[j] <= S or j == gi else o[j]; return (E - px) / rk, j
            if limit and j == gi: continue
            if T is not None and l[j] <= T: px = T if o[j] >= T or j == gi else o[j]; return (E - px) / rk, j
    return (c[son] - E) / rk * (1 if yon > 0 else -1), son


def islem(v, sg, o, h, l, c, A):
    """Bir sinyalden v biçiminin işlemi → (giriş mumu, çıkış mumu, yön, R net, stop ATR katı, hedef ATR katı) ya da None."""
    t, yon, s1, p, a = sg; n = len(c)
    if not a > 0 or t + 2 >= n: return None
    if v == "V1":
        gi = t + 1; E = o[gi]; S = E - yon * a; T = s1
        if (T - E) * yon <= 0: return None
        r = braket(o, h, l, c, gi, yon, E, S, T, min(gi + TUT - 1, n - 1))
        ty = yon; st_k = 1.0; hd_k = abs(T - E) / a
    elif v == "V2":
        r = None
        for j in range(t + 1, min(t + 1 + BEKLE, n - 1)):
            if (yon < 0 and l[j] < s1 and c[j] > s1) or (yon > 0 and h[j] > s1 and c[j] < s1):
                gi = j + 1; E = o[gi]; ty = -yon
                uc = l[t + 1:j + 1].min() if yon < 0 else h[t + 1:j + 1].max()
                S = uc - 0.1 * a if ty > 0 else uc + 0.1 * a
                if (E - S) * ty <= 0: return None
                T = E + ty * 2 * abs(E - S)
                r = braket(o, h, l, c, gi, ty, E, S, T, min(gi + TUT - 1, n - 1)); st_k = abs(E - S) / a; hd_k = 2 * st_k
                break
        if r is None: return None
    else:   # V3
        r = None; ty = -yon
        for j in range(t + 1, min(t + 1 + BEKLE, n)):
            if (yon < 0 and l[j] <= s1) or (yon > 0 and h[j] >= s1):
                gi = j; E = min(s1, o[j]) if yon < 0 else max(s1, o[j])
                S = s1 - ty * a; T = p
                if (T - E) * ty <= 0 or (E - S) * ty <= 0: return None
                r = braket(o, h, l, c, gi, ty, E, S, T, min(gi + TUT - 1, n - 1), limit=True); st_k = abs(E - S) / a; hd_k = abs(T - E) / a
                break
        if r is None: return None
    R, cj = r
    risk = abs(E - S) / E
    return gi, cj, ty, R - MAL / risk, st_k, hd_k, risk


def rastgele(rng, o, h, l, c, A, ty, st_k, hd_k, k=5):
    """Aynı coinde rastgele k saat, aynı geometri (yön, stop / hedef ATR katı, 24 saat) → ortalama net R."""
    n = len(c); out = []
    for _ in range(k):
        r0 = int(rng.integers(PENCERE, n - TUT - 2)); a = A[r0]
        if not a > 0: continue
        gi = r0 + 1; E = o[gi]; S = E - ty * st_k * a; T = E + ty * hd_k * a
        x = braket(o, h, l, c, gi, ty, E, S, T, min(gi + TUT - 1, n - 1))
        if x: out.append(x[0] - MAL / (abs(E - S) / E))
    return float(np.mean(out)) if out else np.nan


def calistir(cikti, adet=120, gun=730):
    import ict_test as IT, kv_masa as KM, kv_masa_test as KT, oto_sanal as OS
    t0 = time.time(); rng = np.random.default_rng(11)
    EV = KM.evren(OS._al)[:adet]
    log("evren", len(EV))
    K = {v: [] for v in ("V1", "V2", "V3")}
    for b in EV:
        try: d = saatlik(b, gun)
        except Exception as ex: log("veri", b, str(ex)[:60]); continue
        if d is None or len(d) < PENCERE + 200: continue
        o, h, l, c = (d[x].to_numpy(float) for x in ("Open", "High", "Low", "Close")); A = atr_seri(h, l, c)
        S_ = sinyaller(h, l, c)
        for v in K:
            mesgul = -1
            for sg in S_:
                if sg[0] <= mesgul: continue
                x = islem(v, sg, o, h, l, c, A)
                if not x: continue
                gi, cj, ty, R, st_k, hd_k, risk = x; mesgul = cj
                K[v].append({"kod": b, "t": str(d.index[gi]), "yon": ty, "R": R, "R2": R - MAL / risk, "rs": rastgele(rng, o, h, l, c, A, ty, st_k, hd_k)})
        log(b, "sinyal", len(S_), {v: len(K[v]) for v in K}, round(time.time() - t0), "sn")
    tum_t = sorted(x["t"] for v in K for x in K[v])
    if not tum_t: log("işlem yok"); return
    sinir = tum_t[int(len(tum_t) * 0.6)]
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "evren": len(EV), "gun": gun, "sinir": sinir,
           "kurallar": __doc__.split("Kullanım")[0].strip(), "bicim": {}}
    for v, L in K.items():
        D = pd.DataFrame(L)
        if D.empty: out["bicim"][v] = {"n": 0}; continue
        D = D.dropna(subset=["rs"]); D["fz"] = D["R"] - D["rs"]; e, s = D[D["t"] < sinir], D[D["t"] >= sinir]
        def oz(X):
            if len(X) < 10: return {"n": int(len(X))}
            return {"n": int(len(X)), "ort_R": round(float(X["R"].mean()), 3), "rastgele_R": round(float(X["rs"].mean()), 3), "fazla_R": round(float(X["fz"].mean()), 3),
                    "kazanma": round(float((X["R"] > 0).mean()), 3), "t_kume": round(float(KT._t_kume(X["fz"].to_numpy(), list(X["t"].str[:10])) or 0), 2),
                    "uzun": int((X["yon"] > 0).sum()), "kisa": int((X["yon"] < 0).sum()), "maliyet2x_R": round(float(X["R2"].mean()), 3)}
        out["bicim"][v] = {"egitim": oz(e), "sinama": oz(s), "olcut_sinama": __import__("olcut").olcutler(list(s["R"]), list(s["t"]))}
    # biçim YALNIZ eğitimde seçilir (fazla getiriye göre)
    en = max(K, key=lambda v: (out["bicim"][v].get("egitim") or {}).get("fazla_R", -9))
    B = out["bicim"][en]; s = B.get("sinama") or {}
    D = pd.DataFrame(K[en]).dropna(subset=["rs"]); D["fz"] = D["R"] - D["rs"]; S_ = D[D["t"] >= sinir]
    dsr = IT.dsr_hesap(S_["fz"].to_numpy(), 3, list(S_["t"].str[:10])) if len(S_) >= 10 else 0.0
    fz_s = S_.sort_values("t")["fz"].to_numpy(); dil = [float(x.mean()) for x in np.array_split(fz_s, 3)] if len(fz_s) >= 30 else []
    neden = []
    if (s.get("n") or 0) < 30: neden.append(f"sınamada {s.get('n', 0)} işlem < 30")
    if not (s.get("ort_R", -9) > 0): neden.append(f"sınamada ort. {s.get('ort_R')}R ≤ 0")
    if not (s.get("fazla_R", -9) >= 0.05): neden.append(f"rastgeleye göre fazla {s.get('fazla_R')}R < 0,05")
    if not ((s.get("t_kume") or 0) >= 2): neden.append(f"kümelenmiş t {s.get('t_kume')} < 2")
    if not (dsr >= 0.95): neden.append(f"DSR {dsr:.2f} < 0,95")
    if not (s.get("maliyet2x_R", -9) > 0): neden.append("2 kat maliyette eksi")
    if sum(1 for x in dil if x > 0) < 2: neden.append(f"sınamanın 3 diliminden {sum(1 for x in dil if x > 0)}'i artı")
    out.update({"secilen": en, "dsr": round(float(dsr), 3), "dilim_fazla_R": [round(x, 3) for x in dil], "neden": neden,
                "karar": "geçti" if not neden else ("ileri test" if s.get("ort_R", -9) > 0 and s.get("fazla_R", -9) >= 0.05 and (s.get("t_kume") or 0) >= 2 else "kaldı")})
    log("İĞNE:", en, out["karar"], s, neden)
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "igne.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)


def dokunma(cikti, adet=120, gun=730):
    """SAF OLASILIK TESTİ (kullanıcı sorusu 18.12.2026): uyarıdaki en yakın seviyeye 1 / 3 / 6 / 24 saat içinde dokunma oranı, uyarı olmayan
    rastgele saatlerde AYNI uzaklıktaki (ATR katı), aynı yöndeki bir seviyeye dokunma oranıyla karşılaştırılır. Stop / hedef / maliyet yok.
    Sinyal kapanmış mumla (t), dokunma t+1'den itibaren aranır."""
    import kv_masa as KM, kv_masa_test as KT, oto_sanal as OS
    rng = np.random.default_rng(7); EV = KM.evren(OS._al)[:adet]; S_K, R_K = [], []
    for b in EV:
        try: d = saatlik(b, gun)
        except Exception: continue
        if d is None or len(d) < PENCERE + 200: continue
        h, l, c = (d[x].to_numpy(float) for x in ("High", "Low", "Close")); A = atr_seri(h, l, c); n = len(c)
        def ilk(t, yon, sev):
            for j in range(t + 1, min(t + 25, n)):
                if (yon < 0 and l[j] <= sev) or (yon > 0 and h[j] >= sev): return j - t
            return 99
        for t, yon, s1, p, a in sinyaller(h, l, c):
            if t + 25 >= n or not a > 0: continue
            k = abs(s1 - p) / a
            S_K.append((str(d.index[t])[:10], ilk(t, yon, s1), k))
            for _ in range(3):
                r = int(rng.integers(PENCERE, n - 26)); ar = A[r]
                if ar > 0: R_K.append((str(d.index[r])[:10], ilk(r, yon, c[r] + yon * k * ar), k))
        log(b, len(S_K))
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "sinyal": len(S_K), "rastgele": len(R_K), "saat": {}}
    for H_ in (1, 3, 6, 24):
        s_ = np.array([x[1] <= H_ for x in S_K], float); r_ = np.array([x[1] <= H_ for x in R_K], float)
        out["saat"][H_] = {"sinyal_orani": round(float(s_.mean()), 4), "rastgele_orani": round(float(r_.mean()), 4), "fark": round(float(s_.mean() - r_.mean()), 4),
                           "t_kume": round(float(KT._t_kume(s_ - r_.mean(), [x[0] for x in S_K]) or 0), 2)}
    k_ = np.array([x[2] for x in S_K]); out["uzaklik_atr"] = {"ortanca": round(float(np.median(k_)), 2), "ort": round(float(k_.mean()), 2)}
    log("DOKUNMA:", out)
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "igne_dokunma.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def rejim_kontrol(cikti, adet=120, gun=730):
    """19.12.2026 (kullanıcı: "bu kadar kural değişmişken iğne tekrar kontrol edilmeli"): aynı işlemler (V1–V3, aynı braket), şu süzgeç ve
    maliyetlerle yeniden ölçülür: (a) hepsi, (b) yalnız BTC rejimi yönünde (BTC önceki tamamlanmış gün kapanışı ≷ SMA50 — masadaki kural),
    (c) yalnız coinin kendi günlük rejimi yönünde, (d) her biri limit/maker maliyetiyle (%0,05 gidiş-dönüş, şu an %0,15).
    Ölçüt: işlem başı net R, rastgeleye göre fazla R (aynı süzgeç), haftaya kümeli t. Sinyal zamanı: test kapanmış mumla sinyal → sonraki açılış;
    canlı uyarı açık mumla (daha ERKEN) üretilir — gecikme yok."""
    import kv_masa as KM, kv_masa_test as KT, oto_sanal as OS
    rng = np.random.default_rng(13); EV = KM.evren(OS._al)[:adet]
    def gun_rejim(d):
        g = d["Close"].resample("1D").last().dropna(); sm = g.rolling(50).mean()
        r = pd.Series(np.where(g > sm, 1, -1), index=g.index).where(sm.notna()).shift(1)   # ÖNCEKİ günün kapanışı
        return r
    btc = saatlik("BTC", gun); RB = gun_rejim(btc) if btc is not None else None
    L = []
    for b in EV:
        try: d = saatlik(b, gun)
        except Exception: continue
        if d is None or len(d) < PENCERE + 200: continue
        o, h, l, c = (d[x].to_numpy(float) for x in ("Open", "High", "Low", "Close")); A = atr_seri(h, l, c); RC = gun_rejim(d)
        S_ = sinyaller(h, l, c)
        for v in ("V1", "V2", "V3"):
            mesgul = -1
            for sg in S_:
                if sg[0] <= mesgul: continue
                x = islem(v, sg, o, h, l, c, A)
                if not x: continue
                gi, cj, ty, R, st_k, hd_k, risk = x; mesgul = cj; tg = d.index[gi].normalize()
                rb = RB.asof(tg) if RB is not None else np.nan; rc = RC.asof(tg)
                rs = rastgele(rng, o, h, l, c, A, ty, st_k, hd_k)
                L.append({"v": v, "t": str(d.index[gi])[:10], "yon": ty, "R": R, "Rb": R + MAL / risk, "risk": risk, "rs": rs,
                          "btc_uyum": bool(rb == rb and rb == ty), "coin_uyum": bool(rc == rc and rc == ty)})
        log(b, len(L))
    D = pd.DataFrame(L).dropna(subset=["rs"]); out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "sonuc": {}}
    for v in ("V1", "V2", "V3"):
        for ad, m in (("hepsi", None), ("btc_rejimi_yonunde", "btc_uyum"), ("coin_rejimi_yonunde", "coin_uyum")):
            X = D[D["v"] == v]
            if m: X = X[X[m]]
            if len(X) < 30: continue
            for mal_ad, mal in (("simdi_%0,15", MAL), ("maker_%0,05", 0.0005)):
                Rn = X["Rb"] - mal / X["risk"]; rsn = X["rs"] + (MAL - mal) / X["risk"]   # rastgele de aynı maliyetle
                fz = (Rn - rsn).to_numpy()
                out["sonuc"][f"{v} · {ad} · {mal_ad}"] = {"n": int(len(X)), "ort_R": round(float(Rn.mean()), 3), "fazla_R": round(float(fz.mean()), 3),
                                                         "kazanma": round(float((Rn > 0).mean()), 3), "t_kume": round(float(KT._t_kume(fz, list(X["t"])) or 0), 2)}
    iyi = [k for k, x in out["sonuc"].items() if x["ort_R"] > 0 and x["fazla_R"] >= 0.05 and x["t_kume"] >= 3]
    out["karar"] = ("yeniden test edilmeye değer: " + ", ".join(iyi)) if iyi else "kaldı (hiçbir süzgeç / maliyet birleşimi t ≥ 3 ile artıya geçmedi)"
    log("İĞNE REJİM:", {k: (x["n"], x["ort_R"], x["fazla_R"], x["t_kume"]) for k, x in out["sonuc"].items()}, out["karar"])
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "igne_rejim.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


ERKEN = {   # (ad: (ivme penceresi saat, ivme eşiği, en yakın seviye en çok kaç ATR, en az kaç seviye %2 içinde))
    "simdiki (3 saat %0,4, 1,5 ATR)": (3, 0.004, 1.5, 2),
    "1 saat ivme (%0,3)": (1, 0.003, 1.5, 2),
    "ivme şartı yok (yalnız yakınlık)": (1, -1.0, 1.5, 2),
    "erken yaklaşım (2,5 ATR, 3 saat %0,4)": (3, 0.004, 2.5, 2),
    "erken + ivme yok (2,5 ATR)": (1, -1.0, 2.5, 2),
}


def erken_kontrol(cikti, adet=120, gun=730):
    """19.12.2026 (kullanıcı: "iğne sinyali en erken nasıl verilir; fiyat ve pozisyon avantajı"): uyarının TETİK şartları gevşetilerek
    daha erken sinyal biçimleri aynı V1 işlemiyle (seviyeye doğru, sonraki açılış, stop 1 ATR, hedef = seviye, ≤ 24 saat) karşılaştırılır.
    Uyarı seviyeleri canlı modülün kendisinden (igne.uyari); yalnız tetik eşikleri değişir. Her biri: hepsi / BTC rejimi yönünde ×
    maliyet %0,15 / maker %0,05. Ölçüt: net R > 0, rastgeleye göre fazla ≥ 0,05R, haftaya kümeli t ≥ 3. Çıktı: degerlendirme/igne_erken.json."""
    import kv_masa as KM, kv_masa_test as KT, oto_sanal as OS
    rng = np.random.default_rng(17); EV = KM.evren(OS._al)[:adet]
    def gun_rejim(d):
        g = d["Close"].resample("1D").last().dropna(); sm = g.rolling(50).mean()
        return pd.Series(np.where(g > sm, 1, -1), index=g.index).where(sm.notna()).shift(1)
    btc = saatlik("BTC", gun); RB = gun_rejim(btc) if btc is not None else None
    L = []
    for b in EV:
        try: d = saatlik(b, gun)
        except Exception: continue
        if d is None or len(d) < PENCERE + 200: continue
        o, h, l, c = (d[x].to_numpy(float) for x in ("Open", "High", "Low", "Close")); A = atr_seri(h, l, c); n = len(c)
        mesgul = {k: -1 for k in ERKEN}
        for t in range(PENCERE, n - 2):
            if all(t <= m for m in mesgul.values()): continue
            sl = slice(t + 1 - PENCERE, t + 1)
            try: u = IG.uyari(h[sl], l[sl], c[sl])
            except Exception: u = None
            if not u or not u.get("seviyeler"): continue
            p = c[t]; a = IG.atr(h[sl], l[sl], c[sl]); s1 = float(u["seviyeler"][0]); yon = int(u["yon"])
            if not a > 0: continue
            yakin_say = sum(1 for x in u["seviyeler"] if abs(x - p) / p <= 0.02); uz = abs(s1 - p) / a
            for ad, (sa, esik, maks_atr, min_say) in ERKEN.items():
                if t <= mesgul[ad] or yakin_say < min_say or uz > maks_atr: continue
                iv = (c[t] / c[t - sa] - 1) * yon
                if iv < esik: continue
                x = islem("V1", (t, yon, s1, float(p), float(a)), o, h, l, c, A)
                if not x: continue
                gi, cj, ty, R, st_k, hd_k, risk = x; mesgul[ad] = cj
                rb = RB.asof(d.index[gi].normalize()) if RB is not None else np.nan
                L.append({"ad": ad, "t": str(d.index[gi])[:10], "yon": ty, "Rb": R + MAL / risk, "risk": risk, "uzaklik_atr": uz,
                          "rs": rastgele(rng, o, h, l, c, A, ty, st_k, hd_k), "btc_uyum": bool(rb == rb and rb == ty)})
        log(b, len(L))
    D = pd.DataFrame(L).dropna(subset=["rs"]); out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "aciklama": erken_kontrol.__doc__, "sonuc": {}}
    for ad in ERKEN:
        for sz, m in (("hepsi", None), ("btc_yonunde", "btc_uyum")):
            X = D[D["ad"] == ad]
            if m: X = X[X[m]]
            if len(X) < 30: continue
            for mal_ad, mal in (("%0,15", MAL), ("maker %0,05", 0.0005)):
                Rn = X["Rb"] - mal / X["risk"]; rsn = X["rs"] + (MAL - mal) / X["risk"]; fz = (Rn - rsn).to_numpy()
                out["sonuc"][f"{ad} · {sz} · {mal_ad}"] = {"n": int(len(X)), "ort_R": round(float(Rn.mean()), 3), "fazla_R": round(float(fz.mean()), 3),
                                                          "kazanma": round(float((Rn > 0).mean()), 3), "t_kume": round(float(KT._t_kume(fz, list(X["t"])) or 0), 2),
                                                          "ort_uzaklik_atr": round(float(X["uzaklik_atr"].mean()), 2)}
    iyi = [k for k, x in out["sonuc"].items() if x["ort_R"] > 0 and x["fazla_R"] >= 0.05 and x["t_kume"] >= 3]
    out["karar"] = ("tam kapıya alınmaya değer: " + ", ".join(iyi)) if iyi else "kaldı (daha erken sinyal de t ≥ 3 ile artıya geçmedi)"
    log("İĞNE ERKEN:", {k: (x["n"], x["ort_R"], x["fazla_R"], x["t_kume"]) for k, x in out["sonuc"].items()}, out["karar"])
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "igne_erken.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "erken":
    erken_kontrol(sys.argv[2] if len(sys.argv) > 2 else "cikti")
elif __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "rejim":
    rejim_kontrol(sys.argv[2] if len(sys.argv) > 2 else "cikti")
elif __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "dokunma":
    dokunma(sys.argv[2] if len(sys.argv) > 2 else "cikti")
elif __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", int(sys.argv[2]) if len(sys.argv) > 2 else 120, int(sys.argv[3]) if len(sys.argv) > 3 else 730)
