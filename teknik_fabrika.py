# -*- coding: utf-8 -*-
"""TEKNİK STRATEJİ FABRİKASI (12.12.2026) — kripto VADELİ önce (uzun + kısa), günlük ve 4 saatlik.

Aday = tetik (teknik_kutuphane E_ olayı) × en çok 2 süzgeç (S_ durumu) × çıkış × yön. On binlerce aday aynı anda denenir; bu yüzden
kapılar çok sıkı ve çoklu deneme düzeltmesi aday sayısının tamamıyla yapılır:
  • Evren: o tarihte son 30 günün dolar hacmine göre ilk 70 coin (hayatta kalma yanlılığı yok), giriş sinyal mumundan SONRAKİ açılışta.
  • Maliyet: işlem başına %0,2 (vadeli komisyon + kayma), R'den düşülür; 2 kat maliyette de artı olmalı.
  • Tetiğin katkısı: aynı süzgeç + aynı çıkışla HER mumda girişe göre fark ≥ +0,05R (rastgele giriş kıyası).
  • Haftaya göre kümelenmiş t ≥ 3, DSR (deflated Sharpe, deneme sayısı = bütün adaylar, etkin örnek) ≥ 0,95.
  • Eğitim (≤ 2023) ve sınama (2024+) ayrı ayrı artı; ileriye yürüyen 6 dönemden en az 5'i artı.
  • Coin başına aynı anda tek işlem (örtüşen işlemler atılır) — son sonuçlar bu tekil işlemlerle.
Çıkışlar: R3 = stop 1,5 × ATR, hedef 3R, en çok 30 mum · IZ = stop 2 × ATR, kapanıştan 3 × ATR izleyen stop, en çok 60 mum.
Mum içinde stop ve hedef birlikte değerse STOP sayılır (temkinli).
Çıktı: degerlendirme/teknik_fabrika_<tf>.json (geçen ve ileri testteki stratejiler, Türkçe tanım). Canlı: teknik_canli.py → masa kaynağı."""
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

import teknik_kutuphane as TK

MAL = 0.002
EGITIM_SON = 2023      # adaylar YALNIZ bu yıla kadarki veriyle seçilir; 2024+ hiç görülmemiş sınamadır
NMIN_E = 0.6           # eğitim döneminde en az NMIN × bu kadar olay
SEC_K = 40             # sınamaya çıkarılan aday (tetik × yön başına en iyisi) — sınamadaki çoklu deneme düzeltmesi bu sayıyla
CIKIS = {"R3": (1.5, 3.0, 30, False), "IZ": (2.0, None, 60, True)}
CIKIS_AD = {"R3": "stop 1,5 ATR · hedef 3R · en çok 30 mum", "IZ": "stop 2 ATR · 3 ATR izleyen stop · en çok 60 mum"}
NMIN = {"G": 150, "4S": 300}

try:
    from numba import njit
except Exception:
    def njit(*a, **k):
        return (lambda f: f) if not (len(a) == 1 and callable(a[0])) else a[0]


@njit(cache=True)
def _sim(o, h, l, c, A, k_stop, k_hedef, maks, izle, mal):
    """Her mum i için: i kapanışında sinyal → i+1 açılışında UZUN giriş. → (R, çıkış mumu). Geçersizse R = nan."""
    n = len(o); R = np.full(n, np.nan); J = np.full(n, -1); M = np.full(n, np.nan)
    for i in range(n - 2):
        a = A[i]
        if not (a > 0): continue
        g = o[i + 1]; risk = k_stop * a
        if not (g > 0) or risk < 0.002 * g or risk > 0.5 * g: continue   # sıfıra yakın ATR (bozuk / donuk veri) R'yi sonsuza götürür
        st = g - risk; hd = g + k_hedef * risk if k_hedef > 0 else 1e300; tepe = g; son = min(n - 1, i + maks)
        r = np.nan; jj = -1
        for j in range(i + 1, son + 1):
            if l[j] <= st:
                r = (min(st, o[j]) - g) / risk if j > i + 1 else (st - g) / risk; jj = j; break
            if h[j] >= hd:
                r = (max(hd, o[j]) - g) / risk; jj = j; break
            if izle:
                if c[j] > tepe: tepe = c[j]
                yeni = tepe - 3.0 * A[j]
                if yeni > st: st = yeni
            if j == son:
                r = (c[j] - g) / risk; jj = j
        if jj >= 0:
            M[i] = mal * g / risk; R[i] = r - M[i]; J[i] = jj
    return R, J, M


MALIYET = {"kripto": 0.002, "bist": 0.004, "abd": 0.002, "emtia": 0.002}   # gidiş-dönüş komisyon + kayma (firsat_fabrika ile aynı)
NMIN_PZ = {"kripto": {"G": 150, "4S": 300}, "bist": {"G": 150}, "abd": {"G": 150}, "emtia": {"G": 60}}


def dosya(pz, tf):
    return f"teknik_fabrika_{tf}.json" if pz == "kripto" else f"teknik_fabrika_{pz}_{tf}.json"


def coin_paneli(d, yon, mal=MAL):
    """Bir coin × yön: özellikler + her çıkışın R'si (maliyetli) ve çıkış mumu."""
    dd = d if yon > 0 else TK.ayna(d)
    F = TK.ozellikler(dd)
    o, h, l, c = (dd[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    A = TK.atr(h, l, c)
    out = {"F": F}
    for ck, (ks, kh, mk, iz) in CIKIS.items():
        R, J, M = _sim(o, h, l, c, A, ks, kh if kh else 0.0, mk, iz, mal)
        out["R_" + ck] = R; out["J_" + ck] = J; out["M_" + ck] = M
    return out


def _t(n, s, s2):
    m = s / n; v = (s2 - n * m * m) / max(n - 1, 1)
    return m, (m / math.sqrt(v / n) if v > 0 else 0.0)


def _rejim_kimligi(tek, sinir):
    """Stratejinin piyasa rejimine göre sonucu: {rejim: {n, ort_R, sinama_n, sinama_R}} (işlem giriş anındaki rejim; tek: (t, R, maliyet, rejim))."""
    if not tek or all(not np.isfinite(x[3]) for x in tek): return None
    t = pd.DatetimeIndex([x[0] for x in tek]); r = np.array([x[1] for x in tek], float); rv = np.array([x[3] for x in tek], float)
    G = {k: rv == v for k, v in TK.REJIM.items()}; tn = t.tz_convert("UTC").tz_localize(None) if t.tz is not None else t
    sn = pd.Timestamp(sinir); sn = sn.tz_convert("UTC").tz_localize(None) if sn.tzinfo is not None else sn
    s_m = (tn > sn)
    out = {}
    for k, ad in (("S_rejim_yukselis", "yükseliş"), ("S_rejim_dusus", "düşüş"), ("S_rejim_yatay", "yatay")):
        m = G[k]; ms = m & np.asarray(s_m)
        out[ad] = {"n": int(m.sum()), "ort_R": round(float(r[m].mean()), 3) if m.sum() else None,
                   "sinama_n": int(ms.sum()), "sinama_R": round(float(r[ms].mean()), 3) if ms.sum() else None}
    return out


def calistir(cikti, tf="G", pz="kripto"):
    """pz: kripto (vadeli: uzun + kısa; o tarihteki ilk 70) · bist / abd / emtia (spot: yalnız uzun, bütün evren)."""
    import firsat_fabrika as FF, strateji_test as ST, ict_test as IT, kv_masa_test as KT
    t0 = time.time(); NMIN = NMIN_PZ[pz]; mal = MALIYET[pz]
    v = __import__("veri_temizle").veri(pz, tf); V = v[0]
    onder = v[1] if isinstance(v, tuple) and len(v) > 1 else None
    # PİYASA REJİMİ (öncünün günlük kapanışından; teknik_kutuphane.rejim_serisi): fabrikaya süzgeç olarak girer (rejime özel strateji) ve
    # her stratejinin rejim kimliği (yükseliş / düşüş / yatay sonuçları) raporlanır. 4 saatlikte öncünün tamamlanmış günleri kullanılır.
    ADIM = pd.Timedelta(days=1) if tf == "G" else pd.Timedelta(hours=4)
    try:
        ld_ = V.get(onder) if onder else None
        if ld_ is None and pz == "kripto": ld_ = V.get("BTC")
        RJ = TK.rejim_serisi(ld_ if tf == "G" else TK.gunluk_yap(ld_)) if ld_ is not None else None
    except Exception as ex: print("rejim:", str(ex)[:80], file=sys.stderr); RJ = None
    print("rejim serisi:", None if RJ is None else RJ.value_counts().to_dict(), flush=True)
    # PİYASALAR ARASI (18.12.2026): DXY / Nasdaq / ABD 10Y / VIX durumları süzgeç olarak; mumun KAPANIŞINDA bilinen değer
    KAP = {"kripto": pd.Timedelta(days=1) if tf == "G" else pd.Timedelta(hours=4), "bist": pd.Timedelta(hours=15)}.get(pz, pd.Timedelta(hours=21))
    CS = TK.capraz_veri(); print("piyasalar arası:", None if CS is None else list(CS.columns), flush=True)
    # BAĞLAM (18.12.2026): göreceli güç için öncünün AYNI zaman dilimindeki mumları (kripto BTC, BIST XU100, ABD S&P 500; emtia yok)
    LDR = V.get("BTC") if pz == "kripto" else (V.get(onder) if onder else None)
    if onder in V and pz != "kripto": V = {k: d for k, d in V.items() if k != onder}   # piyasa öncüsü endeks (XU100, S&P 500) varlık değil
    _N = __import__("veri_temizle").EVREN_N.get(pz) if (pz == "kripto" or tf == "G") else None
    if _N: EV = ST.tarihteki_evren({k: d for k, d in V.items() if "Volume" in d}, n=_N, pencere=180 if tf == "4S" else 30)   # 30 günlük hacim (4 saatlikte 180 mum; önceden 5 gündü)
    else: EV = {k: np.ones(len(d), bool) for k, d in V.items()}   # hisse / emtia evreni sabit liste (kripto gibi sonradan doğan kazanan yok)
    YONLER = (1, -1) if pz == "kripto" else (1,)
    try: GEN = TK.genislik_serisi(V, EV)   # piyasa genişliği (o tarihteki evrenle)
    except Exception as ex: print("genişlik:", str(ex)[:80], file=sys.stderr); GEN = None
    satir = []   # her yön için birleşik panel
    for yon in YONLER:
        parca = []
        for k, d in V.items():
            d = d.dropna(subset=["Open", "High", "Low", "Close"])
            d = d[(d[["Open", "High", "Low", "Close"]] > 0).all(axis=1)]   # sıfır / eksi fiyatlı bozuk mumlar
            if len(d) < 400 or k not in EV: continue
            try: P = coin_paneli(d, yon, mal)
            except Exception as ex: print("panel", k, str(ex)[:60], file=sys.stderr); continue
            ev = pd.Series(EV[k], index=V[k].index).reindex(d.index).fillna(False).to_numpy(bool)
            m = ev & (np.arange(len(d)) >= 250)                                   # ısınma (SMA 200 / 120 mumluk pencereler)
            df = P["F"][m].copy(); df["_kod"] = k; df["_i"] = np.flatnonzero(m); df["_t"] = d.index[m]
            RJk = RJ if RJ is not None else (TK.rejim_serisi(d) if pz == "emtia" else None)   # emtianın ortak öncüsü yok: varlığın kendi rejimi
            if RJk is not None:
                G_ = TK.rejim_ekle(d.index[m], RJk, ADIM)
                for c_, v_ in G_.items(): df[c_] = v_.to_numpy(bool)
                df["_rj"] = np.select([G_[k_].to_numpy(bool) for k_ in TK.REJIM], list(TK.REJIM.values()), np.nan)
            else: df["_rj"] = np.nan
            if CS is not None:
                for c_, v_ in TK.capraz_ekle(d.index[m], CS, KAP).items(): df[c_] = v_.to_numpy(bool)
            try:
                BG = TK.baglam(d, yon, tf, LDR if k != "BTC" else None, GEN)
                for c_ in BG.columns: df[c_] = BG[c_].to_numpy(bool)[m]
            except Exception as ex: print("bağlam", k, str(ex)[:60], file=sys.stderr)
            for ck in CIKIS:
                # veri hatası temizliği (gerçeklik denetçisi; fırsat / FiboAyna fabrikalarıyla aynı): |R| > 30 hatalı mum sayılır (atılır),
                # kalanlar −5R / +10R ile sınırlanır (Yahoo'da fiyatın bir gün 1000 kat sıçraması R'yi 10²⁵'e çıkarıyordu)
                r_ = P["R_" + ck][m].copy(); r_[np.abs(r_) > 30] = np.nan; r_ = np.clip(r_, -5, 10)
                df["R_" + ck] = r_; df["J_" + ck] = P["J_" + ck][m]; df["M_" + ck] = P["M_" + ck][m]
            parca.append(df)
        satir.append(pd.concat(parca, ignore_index=True) if parca else None)
        print("yön", yon, "satır", 0 if satir[-1] is None else len(satir[-1]), round(time.time() - t0), "sn", flush=True)
    # eğitim / sınama sınırı: günlükte 2023 sonu (2019–2023 eğitim, 2024+ sınama). 4 saatlik kripto verisi 2023 Haziran'dan başladığı için
    # orada sınır dönemin %60'ı (yıl sınırı 7 aylık eğitim bırakıyordu).
    tum_t = pd.to_datetime(pd.concat([x["_t"] for x in satir if x is not None]))
    SINIR = pd.Timestamp(f"{EGITIM_SON}-12-31 23:59") if tf == "G" else tum_t.quantile(0.6)
    if getattr(SINIR, "tzinfo", None) is None and getattr(tum_t.dt, "tz", None) is not None: SINIR = SINIR.tz_localize(tum_t.dt.tz)
    print("eğitim / sınama sınırı", SINIR, flush=True)
    aday, tum = [], 0
    for yi, yon in enumerate(YONLER):
        D = satir[yi]
        if D is None: continue
        TET = [c for c in D.columns if c.startswith("E_") and D[c].sum() >= NMIN[tf]]
        SUZ = [c for c in D.columns if c.startswith("S_") and 0.05 < D[c].mean() < 0.95]
        Sm = D[SUZ].to_numpy(np.float64)
        egit = (pd.to_datetime(D["_t"]) <= SINIR).to_numpy()
        for ck in CIKIS:
            R = D["R_" + ck].to_numpy(float); ok = np.isfinite(R) & egit; Rz = np.where(ok, R, 0.0); Sk = Sm * ok[:, None]
            # taban: yalnız süzgeç (her mumda giriş) — tekli ve ikili süzgeç için n, ΣR
            n1 = Sk.sum(0); s1 = (Sk * Rz[:, None]).sum(0); n2 = Sk.T @ Sm; s2 = (Sk * Rz[:, None]).T @ Sm
            n0, s0 = ok.sum(), Rz.sum()
            for t in TET:
                m = D[t].to_numpy(bool) & ok
                if m.sum() < NMIN_E * NMIN[tf]: continue
                Ss = Sm[m]; r = Rz[m]; r2 = r * r
                tn1 = Ss.sum(0); ts1 = (Ss * r[:, None]).sum(0); tq1 = (Ss * r2[:, None]).sum(0)
                tn2 = Ss.T @ Ss; ts2 = (Ss * r[:, None]).T @ Ss; tq2 = (Ss * r2[:, None]).T @ Ss
                komb = [((), m.sum(), r.sum(), r2.sum(), n0, s0)]
                for a in range(len(SUZ)):
                    komb.append(((a,), tn1[a], ts1[a], tq1[a], n1[a], s1[a]))
                    for b in range(a + 1, len(SUZ)): komb.append(((a, b), tn2[a, b], ts2[a, b], tq2[a, b], n2[a, b], s2[a, b]))
                for fl, n, s, q, bn, bs in komb:
                    tum += 1
                    if n < NMIN_E * NMIN[tf]: continue
                    ort, tt = _t(n, s, q); taban = bs / bn if bn > 0 else 0.0
                    # ön eleme ve sıralama FARK t'siyle (rastgele girişe göre katkı / standart hata): eğilim tek başına aday öne çıkarmasın
                    tf_ = tt * (ort - taban) / ort if ort > 0 else 0.0
                    if ort > 0 and ort - taban >= 0.05 and tf_ >= 3:
                        aday.append({"yon": yon, "tetik": t, "suzgec": [SUZ[i] for i in fl], "cikis": ck, "n": int(n), "ort_R": ort, "t": tf_, "t_ham": tt, "fark": ort - taban})
    print("aday", tum, "ön elemeyi geçen", len(aday), round(time.time() - t0), "sn", flush=True)
    aday.sort(key=lambda x: -x["t"]); gor0, secilen = set(), []
    for a in aday:
        k0 = (a["yon"], a["tetik"])
        if k0 in gor0: continue
        gor0.add(k0); secilen.append(a)
        if len(secilen) >= SEC_K: break
    son = []; pbo_seri = []   # PBO (bilgi): adayların bütün dönem işlem zamanları + R'leri
    for a in secilen:
        D = satir[YONLER.index(a["yon"])]
        m = D[a["tetik"]].to_numpy(bool).copy()
        for f in a["suzgec"]: m &= D[f].to_numpy(bool)
        X = D[m & np.isfinite(D["R_" + a["cikis"]].to_numpy(float))][["_kod", "_i", "_t", "R_" + a["cikis"], "J_" + a["cikis"], "M_" + a["cikis"], "_rj"]].sort_values(["_kod", "_i"])
        tek = []; son_j = {}   # coin başına aynı anda tek işlem
        for kod, i, t_, r, j, mm, rj_ in X.itertuples(index=False):
            if i <= son_j.get(kod, -1): continue
            son_j[kod] = j; tek.append((t_, r, mm, rj_))
        if len(tek) < NMIN[tf] // 2: continue
        tl = [str(x[0]) for x in tek]; r = np.array([x[1] for x in tek]); tt_ = pd.to_datetime(pd.Series([x[0] for x in tek]))
        mal_r = np.array([x[2] for x in tek])   # işlemin maliyeti R cinsinden
        pbo_seri.append((tt_.to_numpy("datetime64[ns]").astype("int64"), r))
        # sınamada rastgele giriş kıyası: aynı süzgeçler + aynı çıkışla 2024+ HER mumda giriş
        mb = np.ones(len(D), bool)
        for f in a["suzgec"]: mb &= D[f].to_numpy(bool)
        Rb = D["R_" + a["cikis"]].to_numpy(float); mb &= np.isfinite(Rb) & (pd.to_datetime(D["_t"]) > SINIR).to_numpy()
        taban_s = float(Rb[mb].mean()) if mb.sum() >= 30 else 0.0
        eg_m = (tt_ <= SINIR).to_numpy(); sn_m = ~eg_m; e, s_ = r[eg_m], r[sn_m]; tl_s = [t for t, m_ in zip(tl, sn_m) if m_]
        tk = KT._t_kume(r, tl)
        sira = np.argsort(np.array(tl, dtype="datetime64[ns]")); wf = sum(1 for z in np.array_split(r[sira], 6) if len(z) and z.mean() > 0)
        neden = []
        if not len(e) or e.mean() <= 0: neden.append("eğitim (tekil işlem) eksi")
        if len(s_) < max(30, NMIN[tf] // 5): neden.append(f"sınamada (2024+) az işlem ({len(s_)})")
        if not len(s_) or s_.mean() <= 0: neden.append("sınama (görülmemiş dönem) eksi")
        fark_s = float(s_.mean() - taban_s) if len(s_) else 0.0
        if fark_s < 0.05: neden.append(f"sınamada rastgele girişten fark {fark_s:+.2f}R < +0,05R")
        # t ve DSR FAZLA getiriyle (işlem R'si − aynı süzgeç + çıkışla rastgele giriş ortalaması): piyasanın genel yükselişi (kripto uzun
        # eğilimi) tek başına t'yi şişirmesin — rastgele veride uzun eğilim 40 adaydan 6–7'sini "ileri test"e taşıyordu
        fz = s_ - taban_s
        tk_s = KT._t_kume(fz, tl_s) if len(s_) >= 10 else None
        dsr = IT.dsr_hesap(fz, SEC_K, tl_s) if len(s_) >= 10 else 0.0
        # SALDIRI EKİBİ (mimari belgesi §4D): stratejiyi düşürmeye çalışır
        hafta = pd.to_datetime(pd.Series(tl_s)).dt.to_period("W").astype(str).to_numpy() if len(tl_s) else np.array([])
        boot = None
        if len(fz) >= 20:   # haftalık blok önyükleme: haftalar yeniden örneklenir (aynı haftanın işlemleri birlikte) → fazla getirinin %5 alt sınırı
            gr = pd.Series(fz).groupby(hafta); ws, wn = gr.sum().to_numpy(), gr.count().to_numpy(); rng_ = np.random.default_rng(11)
            ix = rng_.integers(0, len(ws), size=(2000, len(ws))); boot = float(np.quantile(ws[ix].sum(1) / wn[ix].sum(1), 0.05))
        sira_s = np.argsort(np.array(tl_s, dtype="datetime64[ns]")) if len(tl_s) else np.array([], int)
        eg_ = np.cumsum(s_[sira_s]) if len(s_) else np.array([0.0]); dd_R = float((eg_ - np.maximum.accumulate(np.r_[0, eg_])[1:]).min()) if len(s_) else 0.0
        seri = 0; en_seri = 0
        for v_ in s_[sira_s]: seri = seri + 1 if v_ <= 0 else 0; en_seri = max(en_seri, seri)
        diger = "IZ" if a["cikis"] == "R3" else "R3"   # parametre kararlılığı: aynı kurulum diğer çıkışla da rastgeleden iyi mi?
        Rd = D["R_" + diger].to_numpy(float); mk_ = m & np.isfinite(Rd) & (pd.to_datetime(D["_t"]) > SINIR).to_numpy()
        mb2 = mb & np.isfinite(Rd)
        diger_fark = float(Rd[mk_].mean() - Rd[mb2].mean()) if mk_.sum() >= 20 and mb2.sum() >= 30 else None
        if boot is None or boot <= 0: neden.append(f"saldırı testi: haftalık önyüklemede fazla getirinin %5 alt sınırı {boot if boot is None else round(boot, 3)} ≤ 0 (kırılgan)")
        if (tk_s or 0) < 2: neden.append(f"sınamada fazla getirinin haftaya göre kümelenmiş t'si {tk_s if tk_s is None else round(tk_s, 2)} < 2")
        if dsr < 0.95: neden.append(f"sınamada fazla getirinin çoklu deneme ({SEC_K} aday) düzeltilmiş Sharpe olasılığı {dsr:.2f} < 0,95")
        if len(s_) and (s_ - mal_r[sn_m]).mean() <= 0: neden.append("sınamada 2 kat maliyette eksi")
        if wf < 5: neden.append(f"ileriye yürüyen 6 dönemin yalnız {wf}'i artı")
        ad = (TK.AD.get(a["tetik"], a["tetik"]) + (" · " + ", ".join(TK.AD.get(f, f) for f in a["suzgec"]) if a["suzgec"] else ""))
        son.append({**{k: a[k] for k in ("yon", "tetik", "suzgec", "cikis")}, "ad": ad + (" (KISA: ayı karşılığı)" if a["yon"] < 0 else ""),
                    "cikis_ad": CIKIS_AD[a["cikis"]], "n": int(len(r)), "ort_R": round(float(r.mean()), 3), "t_kume": None if tk is None else round(tk, 2),
                    "t_sinama": None if tk_s is None else round(tk_s, 2), "dsr": round(dsr, 3), "egitim": round(float(e.mean()), 3) if len(e) else None, "sinama": round(float(s_.mean()), 3) if len(s_) else None,
                    "sinama_n": int(len(s_)), "wf_arti": wf, "fark_R": round(a["fark"], 3), "kazanma": round(float((r > 0).mean()), 3),
                    "fark_sinama_R": round(fark_s, 3), "onyukleme_alt_R": None if boot is None else round(boot, 3),
                    "sinama_olcut": __import__("olcut").olcutler(list(s_), tl_s),
                    "rejim_kimligi": _rejim_kimligi(tek, SINIR),   # görülmemiş dönem: Sharpe / Sortino / Calmar / kâr faktörü / kuyruk riski
                    "sinama_dusus_R": round(dd_R, 2), "en_uzun_kayip_serisi": int(en_seri), "diger_cikis_fark_R": None if diger_fark is None else round(diger_fark, 3),
                    "karar": "geçti" if not neden else ("ileri test" if (len(s_) and s_.mean() > 0 and fark_s >= 0.05 and (tk_s or 0) >= 2 and dsr >= 0.5 and len(neden) <= 2) else "kaldı"), "neden": neden})
    # aynı tetik + yön için yalnız en iyisi (benzer adaylar aynı işlemleri sayar)
    gor, sec = set(), []
    for x in sorted(son, key=lambda z: ({"geçti": 0, "ileri test": 1}.get(z["karar"], 2), -(z["t_kume"] or 0))):
        k = (x["yon"], x["tetik"])
        if k in gor: continue
        gor.add(k); sec.append(x)
    gecen = [x for x in sec if x["karar"] == "geçti"][:12]; ileri = [x for x in sec if x["karar"] == "ileri test"][:12]
    os.makedirs(os.path.join(cikti, "degerlendirme"), exist_ok=True)
    pbo = pbo_hesap(pbo_seri)
    out = {"pbo": pbo, "zaman": pd.Timestamp.now(tz="UTC").isoformat(timespec="minutes"), "pz": pz, "tf": tf, "aday_sayisi": tum, "on_eleme": len(aday),
           "ozellik_sayisi": int(len([c for c in satir[0].columns if c[:2] in ("E_", "S_")])) if satir[0] is not None else 0,
           "gecen": gecen, "ileri": ileri, "yakin": [x for x in sec if x["karar"] == "kaldı"][:10],
           "sinir": str(SINIR)[:16], "kurallar": ("Tetik × ≤2 süzgeç × çıkış × yön; o tarihteki ilk 70 coin" if pz == "kripto" else "Tetik × ≤2 süzgeç × çıkış; yalnız uzun; bütün evren") + f"; maliyet %{mal * 100:.1f}; adaylar YALNIZ {str(SINIR)[:10]} öncesi veriyle seçilir (fark ≥ 0,05R, farkın t'si ≥ 3), tetik × yön başına en iyi {SEC_K} aday sonrasındaki görülmemiş dönemde FAZLA getiriyle sınanır: artı, kümelenmiş t ≥ 2, DSR ({SEC_K} deneme) ≥ 0,95, 2 kat maliyette artı; ileriye yürüyen 5/6; coin başına tek işlem."}
    json.dump(out, open(os.path.join(cikti, "degerlendirme", dosya(pz, tf)), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)
    print("geçen", len(gecen), "ileri", len(ileri), "süre", round(time.time() - t0), "sn")
    return out


def pbo_hesap(seriler, blok=8):
    """Aşırı uyum olasılığı (PBO, CSCV; saglamlik.probability_of_backtest_overfitting) — YALNIZ BİLGİ, karar kurallarına girmez.
    Seçilen adayların bütün dönem işlemleri takvimde eşit 8 zaman bloğuna bölünür; skor = bloktaki ortalama R (işlem yoksa 0).
    70 eğitim/sınama bölmesinde eğitimde en iyi adayın sınamada ortanın altında kalma oranı. %50 civarı = seçim şanstan farksız."""
    S_ = [(t, r) for t, r in seriler if len(r) >= 8]
    if len(S_) < 2: return {"var": False, "neden": "en az 2 aday gerekir"}
    lo = min(int(t.min()) for t, _ in S_); hi = max(int(t.max()) for t, _ in S_) + 1
    sinir = np.linspace(lo, hi, blok + 1)
    M = []
    for t, r in S_:
        b = np.clip(np.searchsorted(sinir, t, side="right") - 1, 0, blok - 1)
        M.append([float(r[b == k].mean()) if (b == k).any() else 0.0 for k in range(blok)])
    import saglamlik as SG
    p = SG.probability_of_backtest_overfitting(M)
    return {"var": bool(p.get("available")), "olasilik": round(float(p.get("probability", 0)), 3), "bolme": int(p.get("samples", 0)),
            "aday": len(M), "blok": blok, "ortanca_logit": p.get("medianLogit")}


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "G", sys.argv[3] if len(sys.argv) > 3 else "kripto")
