# -*- coding: utf-8 -*-
"""Kripto vadeli masasının GEÇMİŞ VERİ testi + çıkış kurallarının kıyası + öğrenen katman (Sabancı yöntemi).

1) Puan testi: 12 coinde son ~150 günde her 4 saatte bir masa (kv_masa.degerlendir) LONG ve SHORT puanlar (o ana kadarki mumlarla;
   geçmişi olmayan ek çıktılar — FiboAyna, günlük tarama, likidasyon, fonlama — boş kabul edilir, yani puan canlıdan biraz düşüktür).
   Her değerlendirme, sonraki 15 dakikalık açılışta girilmiş gibi 72 saat izlenir.
2) Çıkış kıyası (kullanıcının "stoptan önce kes" sorusu dahil), aynı girişlerle:
   - SABİT: stop · 2R'de yarısı + başabaş · 4R (ICT ortak çıkışı)
   - ERKEN_KES: fiyat −0,6R'ye değince kapat (stop beklenmez), sonrası SABİT
   - MOTOR: masanın dolar merdiveni R'ye çevrilmiş (stopta 8 $ = 1R): +0,625R başabaş, +1R %30, +1,25R %30 + 2×ATR izleyen stop, +2,5R kalanın yarısı
3) Öğrenen katman: her değerlendirmenin uzman puanları + bağlam (RSI, ADX, ATR %) → "işlem artıda kapanır mı" olasılığı.
   Taban oran (şans), çevrimiçi lojistik regresyon ve küçük sinir ağı (tanh, tek gizli katman) her örneği ÖNCE tahmin eder sonra öğrenir
   (prequential log loss). Kazanan, ikinci yarıda tabandan anlamlı iyiyse (eşli t ≥ 2) "geçti": masa bu olasılığı kullanabilir.
Maliyet: gidiş-dönüş %0,1 + %0,2 kayma payı (R'den düşülür). Çıktı: degerlendirme/kv_masa.json"""
import datetime as dt
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

import kv_masa as M

COINLER = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "AVAX", "LINK", "LTC", "SUI", "TRX"]
GUN = int(os.environ.get("MASA_GUN", "150"))
TUT = 72 * 4          # 15 dakikalık mum: 72 saat
MAL = 0.001 + 0.002


def log(*a): print(*a, flush=True)


def veri(baz, aralik, bas_ms):
    import bist_kripto as KR
    out, t = [], bas_ms
    for _ in range(80):
        r = KR._get(f"{KR.BINANCE}/klines", symbol=f"{baz}USDT", interval=aralik, startTime=int(t), limit=1000)
        if not r: break
        out += r; t = r[-1][0] + 1
        if len(r) < 1000: break
        time.sleep(0.05)
    if not out: return None
    d = pd.DataFrame(out).iloc[:, :10]; d.columns = ["t", "Open", "High", "Low", "Close", "Volume", "ct", "qv", "n", "TakerBuy"]
    d.index = pd.to_datetime(d["t"], unit="ms"); d = d[~d.index.duplicated()]
    return d[["Open", "High", "Low", "Close", "Volume", "TakerBuy", "ct"]].astype(float)


def cikis(o, h, l, c, gi, E, risk, yon, kural, atr1=None):
    """Uzun/kısa (yon) işlemin R'si (brüt), 15 dakikalık mumlarla. risk: fiyat birimi."""
    n = min(len(o), gi + TUT); S = E - yon * risk; kalan, rg, korundu, iz = 1.0, 0.0, False, None
    yarim = tp1 = tp2 = tp3 = False
    R = lambda px: (px - E) * yon / risk
    for j in range(gi, n):
        lo, hi = (l[j], h[j]) if yon > 0 else (h[j], l[j])
        kot = R(lo); iyi = R(hi)
        st = S if not korundu else E
        if iz is not None and (iz - st) * yon > 0: st = iz
        if kural == "ERKEN_KES" and not yarim and kot <= -0.6: return rg + kalan * -0.6
        if (lo - st) * yon <= 0:
            px = st if (o[j] - st) * yon > 0 or j == gi else o[j]
            return rg + kalan * R(px)
        if kural in ("SABIT", "ERKEN_KES"):
            if not yarim and iyi >= 2: yarim = True; rg += 0.5 * 2; kalan = 0.5; korundu = True
            if yarim and iyi >= 4: return rg + kalan * 4
        else:   # MOTOR (dolar merdiveni R'ye çevrilmiş: 8 $ = 1R)
            if not korundu and iyi >= 0.625: korundu = True
            if not tp1 and iyi >= 1.0: tp1 = True; p = kalan * 0.3; rg += p * 1.0; kalan -= p
            if not tp2 and iyi >= 1.25:
                tp2 = True; p = kalan * 0.3; rg += p * 1.25; kalan -= p
            if tp2 and atr1 is not None:
                yeni = c[j] - yon * 2 * atr1
                if iz is None or (yeni - iz) * yon > 0: iz = yeni
            if not tp3 and iyi >= 2.5: tp3 = True; p = kalan * 0.5; rg += p * 2.5; kalan -= p
    return rg + kalan * R(c[n - 1])


# ------------------------------------------------------------------ öğrenen katman
def ogren(X, y):
    """Prequential (önce tahmin, sonra öğren) yarış: taban oran, çevrimiçi lojistik, küçük sinir ağı. → özet + kazananın ağırlıkları"""
    n, k = X.shape; mu, sd = X[: max(50, n // 5)].mean(0), X[: max(50, n // 5)].std(0) + 1e-9
    Z = np.clip((X - mu) / sd, -5, 5)
    eps = 1e-6; L = {"taban": np.zeros(n), "lojistik": np.zeros(n), "sinir_agi": np.zeros(n)}
    a, b_ = 1.0, 1.0                                         # taban: Beta(1,1) sayaç
    w = np.zeros(k + 1); lr = 0.02
    rng = np.random.default_rng(7); H = 6; W1 = rng.normal(0, 0.3, (H, k + 1)); W2 = rng.normal(0, 0.3, H + 1); lr2 = 0.01
    sig = lambda z: 1 / (1 + math.exp(-max(-30, min(30, z))))
    PR = np.zeros(n)
    for i in range(n):
        x = np.r_[1.0, Z[i]]; t = y[i]
        p0 = a / (a + b_); p1 = sig(float(w @ x)); PR[i] = p1
        hdn = np.tanh(W1 @ x); hx = np.r_[1.0, hdn]; p2 = sig(float(W2 @ hx))
        for ad, p in (("taban", p0), ("lojistik", p1), ("sinir_agi", p2)):
            p = min(1 - eps, max(eps, p)); L[ad][i] = -(t * math.log(p) + (1 - t) * math.log(1 - p))
        a += t; b_ += 1 - t
        w += lr * (t - p1) * x
        g2 = (t - p2); W2 += lr2 * g2 * hx; W1 += lr2 * np.outer(g2 * W2[1:] * (1 - hdn ** 2), x)
    yari = n // 2; out = {"ornek": int(n), "artı_oran": round(float(y.mean()), 3)}
    for ad, v in L.items(): out[ad] = {"log_loss": round(float(v.mean()), 4), "ikinci_yari": round(float(v[yari:].mean()), 4)}
    kaz = min(("lojistik", "sinir_agi"), key=lambda m: L[m][yari:].mean())
    fark = L["taban"][yari:] - L[kaz][yari:]
    t = float(fark.mean() / (fark.std(ddof=1) / math.sqrt(len(fark)))) if len(fark) > 10 and fark.std() > 0 else 0.0
    out.update({"kazanan": kaz, "tabana_fark_t": round(t, 2), "karar": "geçti" if t >= 2 and fark.mean() > 0 else "kaldı",
                "olcek": {"mu": mu.round(6).tolist(), "sd": sd.round(6).tolist()}, "lojistik_w": w.round(5).tolist()})
    out["_p"] = PR
    return out


def calistir(cikti):
    bas = int((time.time() - (GUN + 60) * 86400) * 1000)
    btc1 = veri("BTC", "1h", bas)
    K = []
    for b in COINLER:
        try:
            V4, V1, V15 = veri(b, "4h", bas - 40 * 86400 * 1000), veri(b, "1h", bas), veri(b, "15m", bas)
            if any(v is None or len(v) < 500 for v in (V4, V1, V15)): log("veri yok", b); continue
            o, h, l, c = (V15[x].to_numpy() for x in ("Open", "High", "Low", "Close")); t15 = V15.index.values
            a1 = M.atr(V1)
            adimlar = [t for t in V4.index[V4.index >= V1.index[0] + pd.Timedelta(days=20)]]
            log(b, "adım", len(adimlar))
            for t in adimlar:
                kes = t + pd.Timedelta(hours=4)                                     # 4s mum kapandı
                d4 = V4[V4.index <= t].iloc[-300:]
                d1 = V1[V1.index + pd.Timedelta(hours=1) <= kes].iloc[-300:]; d15 = V15[V15.index + pd.Timedelta(minutes=15) <= kes].iloc[-300:]
                bb = btc1[btc1.index + pd.Timedelta(hours=1) <= kes].iloc[-300:]
                if min(len(d4), len(d1), len(d15), len(bb)) < 150: continue
                gi = int(np.searchsorted(t15, np.datetime64(kes)))
                if gi >= len(o) - 8: continue
                i1 = len(d1) - 1; atr1 = float(a1[V1.index.get_loc(d1.index[-1])])
                for yon in (1, -1):
                    puan, uz, sy, _ = M.degerlendir(f"{b}/USDT", {"4h": d4, "1h": d1, "15m": d15, "btc1": bb},
                                                     {"kalkan": {}}, yon, kes.to_pydatetime().replace(tzinfo=dt.timezone.utc))
                    E = o[gi]; risk = E * sy; m = MAL / sy
                    r = {k_: cikis(o, h, l, c, gi, E, risk, yon, k_, atr1) - m for k_ in ("SABIT", "ERKEN_KES", "MOTOR")}
                    cc = d1["Close"].to_numpy()
                    K.append({"t": str(kes)[:16], "kod": b, "yon": yon, "puan": puan, "uz": uz, "stop": sy, "R": r,
                              "rsi": float(M.rsi(cc)[-1]), "adx": M.adx(d1)[0], "atr": atr1 / cc[-1]})
        except Exception as ex:
            log("hata", b, str(ex)[:120])
    log("değerlendirme", len(K))
    if not K: return
    K.sort(key=lambda x: x["t"])
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "gun": GUN, "coin": COINLER, "degerlendirme": len(K),
           "not": "Geçmişi olmayan ek çıktılar (FiboAyna, günlük tarama, likidasyon, fonlama) testte boş: puanlar canlıdan düşük.", "dilim": {}, "cikis": {}}
    P = np.array([x["puan"] for x in K])
    def ist(v):
        v = np.array(v); return {"n": int(len(v)), "ort_R": round(float(v.mean()), 3) if len(v) else None,
                                 "t": round(float(v.mean() / (v.std(ddof=1) / math.sqrt(len(v)))), 2) if len(v) > 2 and v.std() > 0 else None,
                                 "kazanma": round(float((v > 0).mean()), 3) if len(v) else None}
    for ad, lo, hi in (("75+", 75, 101), ("65–75", 65, 75), ("55–65", 55, 65), ("45–55", 45, 55), ("45 altı", -1, 45)):
        sec = [x for x in K if lo <= x["puan"] < hi]
        out["dilim"][ad] = {k_: ist([x["R"][k_] for x in sec]) for k_ in ("SABIT", "ERKEN_KES", "MOTOR")}
    # sıralama gücü: puan ile R arasındaki ilişki; en iyi %10 / %20
    for k_ in ("SABIT", "ERKEN_KES", "MOTOR"):
        R = np.array([x["R"][k_] for x in K]); sp = pd.Series(P).corr(pd.Series(R), method="spearman")
        q90, q80 = np.quantile(P, 0.9), np.quantile(P, 0.8)
        out["cikis"][k_] = {"hepsi": ist(R), "ust_yuzde10": ist(R[P >= q90]), "ust_yuzde20": ist(R[P >= q80]), "puan_R_spearman": round(float(sp), 3),
                            "esik_ust10": round(float(q90), 1)}
    out["yon"] = {("LONG" if y_ > 0 else "SHORT"): ist([x["R"]["MOTOR"] for x in K if x["yon"] == y_]) for y_ in (1, -1)}
    # uzman katkısı: uzman yüksekken (payının yarısı üstü) R
    out["uzman"] = {}
    for u, w in M.AGIRLIK.items():
        a = [x["R"]["MOTOR"] for x in K if x["uz"][u] > w / 2]; b_ = [x["R"]["MOTOR"] for x in K if x["uz"][u] <= w / 2]
        out["uzman"][u] = {"yuksek": ist(a), "dusuk": ist(b_)}
    # öğrenen katman
    X = np.array([[x["uz"][u] for u in M.AGIRLIK] + [x["yon"], x["rsi"], x["adx"], x["atr"], x["stop"]] for x in K], float)
    y = np.array([1.0 if x["R"]["MOTOR"] > 0 else 0.0 for x in K])
    try:
        og = ogren(X, y); PR = og.pop("_p")
        out["ogrenen"] = {**og, "ozellik": list(M.AGIRLIK) + ["yon", "rsi", "adx", "atr", "stop"], "hedef": "MOTOR çıkışıyla işlem artıda kapanır"}
        # örnek dışı (önce tahmin, sonra öğren) olasılığa göre ikinci yarıda işlem sonucu: filtre olarak işe yarıyor mu?
        yari = len(K) // 2; Rm = np.array([x["R"]["MOTOR"] for x in K]); P2, R2 = PR[yari:], Rm[yari:]
        esikler = {}
        for q in (0.5, 0.7, 0.8, 0.9, 0.95):
            e = float(np.quantile(P2, q)); esikler[f"ust_{int(round((1 - q) * 100))}"] = {"p_esik": round(e, 4), **ist(R2[P2 >= e])}
        out["ogrenen"]["filtre"] = esikler
        iyi = [v for v in esikler.values() if (v["n"] or 0) >= 100 and (v["ort_R"] or 0) > 0 and (v["t"] or 0) >= 2]
        out["ogrenen"]["filtre_esik"] = min((v["p_esik"] for v in iyi), default=None)   # artıda ve anlamlı olan en geniş dilim
    except Exception as ex: out["ogrenen"] = {"hata": str(ex)[:120]}
    # ICT kural sinyali + masa puanı birlikte (yalnız bilgi): masa puanı yüksekken ICT'nin geçen kurallarıyla aynı yönde mi?
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "kv_masa.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    log(json.dumps({k_: out[k_] for k_ in ("dilim", "cikis")}, ensure_ascii=False)[:3000])
    log("öğrenen:", {k_: v for k_, v in out["ogrenen"].items() if k_ not in ("olcek", "lojistik_w")})


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
