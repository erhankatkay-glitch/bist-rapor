# -*- coding: utf-8 -*-
"""TURTLE PORTFÖY TESTİ (20.12.2026) — 1983 Turtle kuralları, parametreler DEĞİŞTİRİLMEDEN, kripto vadeli (USDT-M) üzerinde.
Fikir: AlphaPilotHQ/apilot examples/turtle.ipynb (yalnız okundu; kodu/paketi kullanılmadı, kurallar burada baştan yazıldı).

Kurallar (her gün kapanışta; geleceğe bakmaz — kanallar ve N bir önceki güne kadar):
  • N = 20 günlük ATR (Wilder). Birim = özkaynağın %1'i / N (N kadar fiyat hareketi = özkaynağın %1'i).
  • Sistem 1: kapanış önceki 20 günün tepesini aşarsa uzun / dibini kırarsa kısa; çıkış 10 günlük karşı kanal. Son S1 kırılımı (alınmasa da)
    kârla bittiyse yeni S1 sinyali atlanır (klasik filtre). Sistem 2: 55 günlük kırılım (her zaman), çıkış 20 günlük karşı kanal.
  • Piramit: son girişten lehe her 0,5 N'de bir birim daha (coin başına en çok 4). Stop: son girişin 2 N gerisi (bütün birimler).
    Gün içinde stopa değerse stoptan (boşlukla açıldıysa açılıştan) çıkılır.
  • Sınırlar: aynı yönde toplam en çok 6 birim; brüt kaldıraç ≤ 4.
  • Evren: her gün o tarihteki 30 günlük dolar hacmine göre ilk 50 coin (bütün Binance USDT çiftlerinden; yalnız vadeli sözleşmesi o tarihte
    olanlar = fonlama kaydı başlamış). Evrenden çıkan coinin açık pozisyonu kurallarıyla kapanana dek yönetilir, yeni giriş yapılmaz.
  • Maliyet: işlem başına notional'ın %0,1'i (komisyon + kayma); 2 kat maliyet ayrıca. Fonlama: uzun öder / kısa alır (gerçek oranlar).
Karar: günlük getirinin t ≥ 3, iki yarı artı, 2 kat maliyette artı, rastgele girişli aynı motorun (aynı giriş sıklığı, rastgele yön,
aynı stop/çıkış/boyut) 40 koşusunun %95'ini geçer → geçti; t ≥ 2 ve iki yarı artı → ileri test; yoksa kaldı.
Bilgi: yalnız BTC; yıllara göre; fonlama payı. Çıktı: degerlendirme/turtle.json."""
import datetime as dt, json, math, os, sys
import numpy as np, pandas as pd

MAL = 0.001; RISK = 0.01; MAKS_COIN = 4; MAKS_YON = 6; KALDIRAC = 4.0; EVREN = 50


def log(*a): print(*a, flush=True)


def _ix(ix):
    ix = pd.DatetimeIndex(ix); return (ix.tz_convert("UTC").tz_localize(None) if ix.tz is not None else ix).normalize()


def hazirla(V, FON, M):
    T = {}
    for ad in ("Open", "High", "Low", "Close"):
        T[ad] = pd.DataFrame({k: pd.Series(v[ad].astype(float).to_numpy(), index=_ix(v.index))[lambda z: ~z.index.duplicated()] for k, v in V.items()}).sort_index()
    ix = T["Close"].index; T = {a: b.reindex(ix) for a, b in T.items()}
    C, H, L = T["Close"], T["High"], T["Low"]
    pc = C.shift(1); tr = np.maximum(np.maximum(H - L, (H - pc).abs()), (L - pc).abs())
    N = tr.ewm(alpha=1 / 20, adjust=False, min_periods=20).mean().shift(1)
    K = {"N": N}
    for n in (10, 20, 55):
        K[f"u{n}"] = H.rolling(n, min_periods=n).max().shift(1); K[f"d{n}"] = L.rolling(n, min_periods=n).min().shift(1)
    F = (FON.reindex(index=ix, columns=C.columns) if FON is not None else pd.DataFrame(0.0, index=ix, columns=C.columns)).fillna(0.0)
    M = M.reindex(index=ix, columns=C.columns).fillna(False).astype(bool)
    return {a: b.to_numpy(float) for a, b in T.items()} | {a: b.to_numpy(float) for a, b in K.items()} | {"F": F.to_numpy(float), "M": M.to_numpy(bool), "ix": ix, "kol": list(C.columns)}


def simule(D, mal=MAL, rng=None, p_giris=None, bas=None, sadece=None):
    """→ (günlük getiri Series, giriş sayısı, fonlama toplamı / başlangıç, uygun gün sayısı). rng verilirse girişler rastgele (p_giris olasılıkla, rastgele yön)."""
    O, H, L, C, N, F, M = D["Open"], D["High"], D["Low"], D["Close"], D["N"], D["F"], D["M"]
    T_, K_ = C.shape; ix = D["ix"]
    kol_ok = np.ones(K_, bool) if sadece is None else np.array([k in sadece for k in D["kol"]])
    E = 1.0; ret = np.full(T_, np.nan); girisler = 0; fon_top = 0.0; uygun = 0
    yon = np.zeros(K_, int); sis = np.zeros(K_, int); adet = np.zeros(K_); birim = np.zeros(K_, int); son_g = np.zeros(K_); stop = np.zeros(K_)
    h_yon = np.zeros(K_, int); h_g = np.zeros(K_); h_stop = np.zeros(K_); h_kazandi = np.zeros(K_, bool)   # S1 filtresi için varsayımsal S1 işlemi
    t0 = 60 if bas is None else max(60, int(np.searchsorted(ix.values, np.datetime64(bas))))
    for t in range(t0, T_):
        E0 = E; pnl = 0.0
        # 1) dünkü pozisyonların bugünkü değişimi + fonlama (dünkü notional üzerinden)
        for j in np.nonzero(yon)[0]:
            if not (C[t, j] == C[t, j]) or not (C[t - 1, j] == C[t - 1, j]): continue
            pnl += yon[j] * adet[j] * (C[t, j] - C[t - 1, j])
            f_ = yon[j] * adet[j] * C[t - 1, j] * F[t, j]; pnl -= f_; fon_top -= f_
        E += pnl
        # 2) varsayımsal S1 (filtre): her coinde 20 gün kırılımı → 10 gün çıkışı / 2N stop
        for j in range(K_):
            c = C[t, j]; n_ = N[t, j]
            if not (c == c and n_ == n_ and n_ > 0): continue
            if h_yon[j] == 0:
                if c > D["u20"][t, j]: h_yon[j] = 1; h_g[j] = c; h_stop[j] = c - 2 * n_
                elif c < D["d20"][t, j]: h_yon[j] = -1; h_g[j] = c; h_stop[j] = c + 2 * n_
            else:
                y = h_yon[j]; cik = (L[t, j] <= h_stop[j]) if y > 0 else (H[t, j] >= h_stop[j])
                ex = (c < D["d10"][t, j]) if y > 0 else (c > D["u10"][t, j])
                if cik or ex:
                    px = h_stop[j] if cik else c; h_kazandi[j] = (px - h_g[j]) * y > 0; h_yon[j] = 0
        # 3) açık pozisyonlar: stop / kanal çıkışı / piramit
        for j in np.nonzero(yon)[0]:
            c = C[t, j]
            if not (c == c): continue
            y = yon[j]; s_ = stop[j]
            dok = (L[t, j] <= s_) if y > 0 else (H[t, j] >= s_)
            kanal = (c < D["d10" if sis[j] == 1 else "d20"][t, j]) if y > 0 else (c > D["u10" if sis[j] == 1 else "u20"][t, j])
            if dok or kanal:
                if dok:
                    o_ = O[t, j]; px = (min(o_, s_) if y > 0 else max(o_, s_)) if o_ == o_ else s_
                    E += y * adet[j] * (px - c)   # kapanışa göre işlenmiş kârı stop fiyatına düzelt
                else: px = c
                E -= adet[j] * px * mal; yon[j] = 0; adet[j] = 0; birim[j] = 0; continue
            n_ = N[t, j]
            if birim[j] < MAKS_COIN and n_ == n_ and n_ > 0 and (c - son_g[j]) * y >= 0.5 * n_:
                if (yon == y).astype(int) @ birim < MAKS_YON:   # yön sınırı birim cinsinden
                    q = RISK * E / n_; brut = sum(adet[i] * C[t, i] for i in np.nonzero(yon)[0] if C[t, i] == C[t, i])
                    if brut + q * c <= KALDIRAC * E:
                        adet[j] += q; birim[j] += 1; son_g[j] = c; stop[j] = c - y * 2 * n_; E -= q * c * mal
        # 4) yeni girişler (yalnız evrendeki, vadeli sözleşmesi olan coinler)
        for j in np.nonzero(M[t] & (yon == 0) & kol_ok)[0]:
            c = C[t, j]; n_ = N[t, j]
            if not (c == c and n_ == n_ and n_ > 0): continue
            uygun += 1; y = 0; s = 0
            if rng is not None:
                if rng.random() < p_giris: y = 1 if rng.random() < 0.5 else -1; s = 2
            else:
                if c > D["u55"][t, j]: y, s = 1, 2
                elif c < D["d55"][t, j]: y, s = -1, 2
                elif c > D["u20"][t, j] and not h_kazandi_once(h_kazandi, h_yon, j, 1): y, s = 1, 1
                elif c < D["d20"][t, j] and not h_kazandi_once(h_kazandi, h_yon, j, -1): y, s = -1, 1
            if not y: continue
            if int(((yon == y).astype(int) * birim).sum()) >= MAKS_YON: continue
            q = RISK * E / n_; brut = sum(adet[i] * C[t, i] for i in np.nonzero(yon)[0] if C[t, i] == C[t, i])
            if brut + q * c > KALDIRAC * E: continue
            yon[j] = y; sis[j] = s; adet[j] = q; birim[j] = 1; son_g[j] = c; stop[j] = c - y * 2 * n_; E -= q * c * mal; girisler += 1
        ret[t] = E / E0 - 1 if E0 > 0 else np.nan
        if E <= 0: ret[t] = -1.0; break
    return pd.Series(ret, index=ix).dropna(), girisler, fon_top, uygun


def h_kazandi_once(h_kazandi, h_yon, j, y):
    """S1 filtresi: varsayımsal S1 işlemi şu an aynı yönde AÇILDIYSA bu kırılım onunla aynıdır; önceki varsayımsal S1 kârla bittiyse atla."""
    return bool(h_kazandi[j])


def istat(r):
    r = r[r.index >= r.index[0]]
    if len(r) < 60: return {"n": len(r)}
    m, s = float(r.mean()), float(r.std(ddof=1)); orta = r.index[len(r) // 2]
    eq = (1 + r).cumprod(); yil = {str(y): round(float((1 + g).prod() - 1), 3) for y, g in r.groupby(r.index.year)}
    return {"n": len(r), "ort_gun": round(m, 6), "t": round(m / (s / math.sqrt(len(r))), 2) if s > 0 else 0.0,
            "sharpe_yil": round(m / s * math.sqrt(365), 2) if s > 0 else 0.0, "toplam": round(float(eq.iloc[-1] - 1), 3),
            "yillik": round(float(eq.iloc[-1] ** (365 / len(r)) - 1), 3), "en_buyuk_dusus": round(float((eq / eq.cummax() - 1).min()), 3),
            "ilk_yari": round(float(r[r.index < orta].mean()), 6), "ikinci_yari": round(float(r[r.index >= orta].mean()), 6),
            "yillar": yil, "bas": str(r.index[0].date()), "bit": str(r.index[-1].date())}


def calistir(cikti):
    import veri_temizle as VT, strateji_test as ST, kv_masa_test as KT
    V, _ = VT.veri("kripto", "G")
    V = {k: v for k, v in V.items() if v is not None and len(v) > 120 and "Volume" in v}
    EV = ST.tarihteki_evren(V, n=EVREN, pencere=30)
    ix0 = sorted(set().union(*[set(_ix(v.index)) for v in V.values()]))
    M = pd.DataFrame({k: pd.Series(np.asarray(EV[k], bool), index=_ix(V[k].index))[lambda z: ~z.index.duplicated()] for k in V}).reindex(ix0).fillna(False).astype(bool)
    aday = [k for k in M.columns if M[k].any()]
    log("evren:", len(V), "coin · ilk 50'ye en az bir gün giren:", len(aday))
    bas_ms = int(pd.Timestamp("2019-09-01").timestamp() * 1000); FON = {}
    for k in aday:
        try:
            r = KT.fonlama_gecmis(k, bas_ms)
            if r is None: continue
            t_, v_ = r
            FON[k] = pd.Series(np.asarray(v_, float), index=pd.to_datetime(np.asarray(t_, "int64"), unit="ms")).groupby(lambda x: x.normalize()).sum()
        except Exception as ex: log("fonlama", k, str(ex)[:60])
    log("vadeli sözleşmesi (fonlama kaydı) olan:", len(FON))
    V = {k: V[k] for k in FON}; FONd = pd.DataFrame(FON)
    # vadeli sözleşmesi o tarihte var mı: ilk fonlama gününden itibaren
    M = M[list(FON)]
    for k in FON: M.loc[M.index < FON[k].index.min(), k] = False
    D = hazirla(V, FONd, M)
    bas = "2020-08-19"
    net, n_g, fon, uygun = simule(D, bas=bas); I = istat(net); I["fonlama_payi"] = round(fon, 3); I["giris"] = n_g
    log("Turtle ilk 50:", I)
    net2, *_ = simule(D, mal=2 * MAL, bas=bas); I2 = istat(net2); log("2 kat maliyet:", I2)
    btc, n_b, fon_b, _ = simule(D, bas=bas, sadece={"BTC"}); IB = istat(btc); IB["fonlama_payi"] = round(fon_b, 3); log("yalnız BTC:", IB)
    p = n_g / max(uygun, 1); rng = np.random.default_rng(31); RS = []
    for i in range(40):
        r_, *_ = simule(D, rng=rng, p_giris=p, bas=bas); RS.append(float(r_.mean()))
    esik = float(np.mean(RS) + 1.645 * np.std(RS, ddof=1)); log("rastgele giriş ort", np.mean(RS), "eşik95", esik)
    t = I.get("t", 0) or 0; iki = (I.get("ilk_yari") or -1) > 0 and (I.get("ikinci_yari") or -1) > 0
    neden = []
    if t < 3: neden.append(f"t {t:.2f} < 3 (sistem çapı engel)")
    if not iki: neden.append("iki yarının biri eksi")
    if (I2.get("ort_gun") or -1) <= 0: neden.append("2 kat maliyette eksi")
    if (I.get("ort_gun") or -1) <= esik: neden.append("rastgele girişin %95'ini geçemedi")
    karar = "geçti" if not neden else ("ileri test" if t >= 2 and iki else "kaldı")
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "aciklama": __doc__, "karar": karar, "neden": neden,
           "ilk50": I, "maliyet_2x": I2, "yalniz_btc": IB, "rastgele_ort": round(float(np.mean(RS)), 6), "rastgele_esik95": round(esik, 6),
           "evren_coin": len(V), "giris_olasiligi": round(p, 5)}
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "degerlendirme", "turtle.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    log("KARAR:", karar, neden)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
