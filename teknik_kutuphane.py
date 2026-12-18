# -*- coding: utf-8 -*-
"""TEKNİK KÜTÜPHANE (12.12.2026) — kullanıcının teknik analiz listesinin ÖLÇÜLEBİLİR karşılığı, tek yerde.

Her özellik mum mum hesaplanır ve yalnız o mumun KAPANIŞINDA bilinen bilgiyi kullanır (geleceğe bakmaz; swing tepe/dip bir sonraki mum
kapanınca kesinleşir). Bütün özellikler UZUN (alış) yönünde yazılır; KISA için fiyat ekseni aynalanır (ict_kural.ayna: 1/fiyat,
yüksek↔düşük) — aynı kural ayı versiyonunu verir (yutan boğa → yutan ayı, dip süpürme → tepe süpürme …).

Adlandırma: E_ = olay (tetik: o mumda oldu), S_ = durum (süzgeç: o mumda geçerli).
Katmanlar (listedeki profesyonel çerçeve): rejim · piyasa yapısı · likidite & SMC/ICT · price action & mum · hacim & emir akışı ·
gösterge teyidi · Wyckoff · Fibonacci · seans / zaman seviyeleri · klasik formasyon.

Kapsam dışı (dürüst not): Elliott dalga sayımı ve Gann açıları / zaman döngüleri tek anlamlı mekanik tanıma sahip değil (aynı grafikte
farklı sayımlar) → ölçülemez. Footprint / DOM / tape (tik verisi) ücretsiz yok; kriptoda alıcı payı (taker buy) ile CVD yaklaşığı var.
Harmonik formasyonlar teknik_ek.py'de (oran toleranslı); fabrikada az örnek verdiği için ayrıca kullanılır."""
import numpy as np
import pandas as pd


def _s(x, idx): return pd.Series(np.asarray(x, float), index=idx)


def ema(x, n): return pd.Series(x).ewm(span=n, adjust=False).mean()


def rma(x, n): return pd.Series(x).ewm(alpha=1 / n, adjust=False).mean()


def atr(h, l, c, n=14):
    pc = np.r_[c[0], c[:-1]]
    return rma(np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc))), n).to_numpy()


def _yukari_kesti(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return np.r_[False, (a[1:] > b[1:]) & (a[:-1] <= b[:-1])]


def swinglar(h, l):
    """3 mumlu swing: i-1'deki tepe/dip i mumunun kapanışında kesinleşir → (son_tepe, son_dip, önceki_tepe, önceki_dip) dizileri (o ana dek bilinen)."""
    n = len(h); st = np.full(n, np.nan); sd = np.full(n, np.nan); ot = np.full(n, np.nan); od = np.full(n, np.nan)
    t1 = d1 = t0 = d0 = np.nan
    for i in range(2, n):
        if h[i - 1] > h[i - 2] and h[i - 1] > h[i]: t0, t1 = t1, h[i - 1]
        if l[i - 1] < l[i - 2] and l[i - 1] < l[i]: d0, d1 = d1, l[i - 1]
        st[i], sd[i], ot[i], od[i] = t1, d1, t0, d0
    return st, sd, ot, od


def kirilan_seviye(kirildi, seviye, pencere):
    """Her mum için: son `pencere` mum içinde (bu mum hariç) gerçekleşen en son kırılımın KIRILAN seviyesi (kırılım anındaki değer) ve kaç
    mum önce olduğu. 20 mumluk tepe / dip kırılımdan sonra kayar; tuzak / geri test soruları eski (kırılan) seviyeye göre sorulmalı."""
    n = len(seviye); lv = np.full(n, np.nan); yas = np.full(n, 10 ** 6); son_k = -1; son_l = np.nan
    for i in range(n):
        if son_k >= 0 and i - son_k <= pencere: lv[i] = son_l; yas[i] = i - son_k
        if kirildi[i] and seviye[i] == seviye[i]: son_k, son_l = i, seviye[i]
    return lv, yas


def ozellikler(d):
    """d: Open/High/Low/Close/Volume (+ isteğe bağlı TakerBuy) → bool DataFrame (UZUN yönlü E_/S_ özellikleri)."""
    o, h, l, c = (d[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    v = d["Volume"].to_numpy(float) if "Volume" in d else np.ones(len(c))
    n = len(c); idx = d.index; F = {}
    rng = np.maximum(h - l, 1e-12); govde = abs(c - o); ust = h - np.maximum(o, c); alt = np.minimum(o, c) - l
    A = atr(h, l, c); A = np.where(A > 0, A, np.nan)
    pc = np.r_[c[0], c[:-1]]; po, ph, pl = np.r_[o[0], o[:-1]], np.r_[h[0], h[:-1]], np.r_[l[0], l[:-1]]
    p2o, p2c = np.r_[o[:2], o[:-2]], np.r_[c[:2], c[:-2]]
    bog = c > o; ayi = c < o; pbog = np.r_[False, bog[:-1]]; payi = np.r_[False, ayi[:-1]]
    e20, e50 = ema(c, 20).to_numpy(), ema(c, 50).to_numpy()
    sma200 = pd.Series(c).rolling(200, min_periods=150).mean().to_numpy()
    dusus5 = c < pd.Series(c).shift(5).to_numpy()   # kısa düşüş bağlamı (dönüş mumları için)
    l20p = pd.Series(l).rolling(20, min_periods=10).min().shift(1).to_numpy(); h20p = pd.Series(h).rolling(20, min_periods=10).max().shift(1).to_numpy()
    c20p = pd.Series(c).rolling(20, min_periods=10).max().shift(1).to_numpy()

    # ---------------- A. Mum formasyonları (dönüş mumları düşüş bağlamında)
    F["E_cekic"] = (alt >= 2 * govde) & (ust <= 0.3 * rng) & dusus5
    F["E_ters_cekic"] = (ust >= 2 * govde) & (alt <= 0.3 * rng) & dusus5
    F["E_yusufcuk_doji"] = (govde <= 0.1 * rng) & (ust <= 0.1 * rng) & dusus5
    F["E_yutan_boga"] = bog & payi & (c >= po) & (o <= pc) & (govde > abs(pc - po))
    F["E_harami_boga"] = bog & payi & (o > pc) & (c < po) & (abs(pc - po) > 1.5 * govde)
    F["E_delen_mum"] = bog & payi & (o < pc) & (c > (po + pc) / 2) & (c < po)
    F["E_cimbiz_dip"] = (abs(l - pl) <= 0.05 * A) & payi & bog & dusus5
    F["E_kicker_boga"] = bog & payi & (o > po)
    F["E_dis_bar_boga"] = (h > ph) & (l < pl) & bog & (c > ph)
    F["E_sabah_yildizi"] = np.r_[False, False, (ayi[:-2] & (abs(c[1:-1] - o[1:-1]) < 0.3 * abs(c[:-2] - o[:-2])) & bog[2:] & (c[2:] > (o[:-2] + c[:-2]) / 2))]
    F["E_uc_beyaz_asker"] = bog & pbog & np.r_[False, False, bog[:-2]] & (c > pc) & (pc > p2c) & (ust < 0.3 * rng)
    F["E_uc_iceride_yukari"] = np.r_[False, F["E_harami_boga"][:-1]] & bog & (c > ph)
    F["E_uc_disarida_yukari"] = np.r_[False, F["E_yutan_boga"][:-1]] & bog & (c > pc)
    F["E_marubozu_boga"] = bog & (govde >= 0.9 * rng) & (rng > A)
    F["E_uc_cizgi_vurus"] = bog & payi & np.r_[False, payi[:-1]] & np.r_[False, False, payi[:-2]] & (c > np.r_[o[:3], o[:-3]])
    # ---------------- B. Mum davranışları / price action
    F["E_pin_bar"] = (alt >= 0.66 * rng) & (l <= l20p * 1.002)
    ic_bar = (h <= ph) & (l >= pl); pic = np.r_[False, ic_bar[:-1]]
    F["E_ic_bar_kirilim"] = pic & (c > ph)
    rr = pd.Series(rng); nr7 = (rr <= rr.rolling(7).min()).to_numpy(); nr4 = (rr <= rr.rolling(4).min()).to_numpy()
    F["E_nr7_kirilim"] = np.r_[False, nr7[:-1]] & (c > ph); F["E_nr4_kirilim"] = np.r_[False, nr4[:-1]] & (c > ph)
    F["E_basarisiz_kirilim"] = (l < l20p) & (c > l20p)                    # failed breakdown / stop avı
    F["E_itki_mumu"] = bog & (govde > 2 * A)                              # displacement
    sikis = pd.Series(rng / np.nan_to_num(A, nan=1)).rolling(5).mean().to_numpy() < 0.7
    F["E_sikisma_sonrasi_genisleme"] = np.r_[False, sikis[:-1]] & bog & (rng > 1.5 * A)
    F["E_guclu_kapanis"] = bog & (c >= h - 0.1 * rng) & (rng > A)
    # ---------------- C. Destek / direnç
    F["E_20_kirilim"] = c > c20p
    kir_ust = c > c20p; lv10, _ = kirilan_seviye(kir_ust, c20p, 10)
    F["E_kirilim_retest"] = (lv10 == lv10) & (l <= lv10 * 1.005) & (c > lv10) & ~(c > lv10 * 1.03)
    F["E_direnc_destege"] = (lv10 == lv10) & (abs(l - lv10) <= 0.3 * np.nan_to_num(A, nan=1e9)) & bog & (c > lv10)
    # ---------------- D. Piyasa yapısı (HH/HL, BOS, CHoCH)
    st, sd, ot, od = swinglar(h, l)
    yapi = np.zeros(n); s_ = 0; kul_t = kul_d = np.nan
    for i in range(n):
        if st[i] == st[i] and c[i] > st[i] and st[i] != kul_t: s_ = 1; kul_t = st[i]
        elif sd[i] == sd[i] and c[i] < sd[i] and sd[i] != kul_d: s_ = -1; kul_d = sd[i]
        yapi[i] = s_
    py = np.r_[0, yapi[:-1]]
    F["E_bos_yukari"] = (yapi == 1) & (py != 1); F["E_choch_yukari"] = (yapi == 1) & (py == -1)
    F["S_yapi_yukari"] = yapi == 1
    F["S_hh_hl"] = (st > ot) & (sd > od)
    # ---------------- E. SMC / ICT
    fvg_ust = np.full(n, np.nan); fvg_alt = np.full(n, np.nan)          # son açık boğa FVG
    ifvg = np.zeros(n, bool); fvg_ret = np.zeros(n, bool); ayi_ust = np.nan; ayi_alt = np.nan
    for i in range(2, n):
        fu, fa = (fvg_ust[i - 1], fvg_alt[i - 1]) if i > 2 else (np.nan, np.nan)
        if l[i] > h[i - 2] and (c[i] - o[i]) > 0.5 * (A[i] if A[i] == A[i] else 0): fu, fa = l[i], h[i - 2]
        elif fu == fu and c[i] < fa: fu = fa = np.nan                       # kapanışla doldu / geçersiz
        elif fu == fu and l[i] <= fu and c[i] > fa and i > 2: fvg_ret[i] = True
        if h[i] < l[i - 2]: ayi_ust, ayi_alt = l[i - 2], h[i]               # ayı FVG
        if ayi_ust == ayi_ust and c[i] > ayi_ust: ifvg[i] = True; ayi_ust = ayi_alt = np.nan   # ayı FVG yukarı kırıldı → IFVG
        fvg_ust[i], fvg_alt[i] = fu, fa
    F["E_fvg_olustu"] = np.r_[False, False, (l[2:] > h[:-2]) & (govde[2:] > 1.0 * np.nan_to_num(A[2:], nan=1e9))]
    F["E_fvg_retest"] = fvg_ret; F["E_ifvg"] = ifvg; F["S_acik_fvg"] = fvg_ust == fvg_ust
    ob_alt = np.full(n, np.nan); ob_ust = np.full(n, np.nan); son_ayi = -1; obr = np.zeros(n, bool)
    for i in range(1, n):
        ob_alt[i], ob_ust[i] = ob_alt[i - 1], ob_ust[i - 1]
        if ayi[i - 1]: son_ayi = i - 1
        if F["E_bos_yukari"][i] and son_ayi >= 0: ob_alt[i], ob_ust[i] = l[son_ayi], h[son_ayi]
        elif ob_alt[i] == ob_alt[i] and c[i] < ob_alt[i]: ob_alt[i] = ob_ust[i] = np.nan
        elif ob_alt[i] == ob_alt[i] and not F["E_bos_yukari"][i] and l[i] <= ob_ust[i] and c[i] > ob_ust[i]: obr[i] = True
    F["E_ob_retest"] = obr
    lo40 = pd.Series(l).rolling(40, min_periods=20).min().to_numpy(); hi40 = pd.Series(h).rolling(40, min_periods=20).max().to_numpy()
    ar40 = (hi40 - lo40) > 0                                              # sıfır aralıkta (donuk / askıdaki seri) bölge tanımsız
    F["S_iskonto"] = ar40 & (c <= (lo40 + hi40) / 2)
    F["S_ote"] = ar40 & (c >= hi40 - 0.79 * (hi40 - lo40)) & (c <= hi40 - 0.62 * (hi40 - lo40))
    # ---------------- F. Likidite
    F["E_ssl_supurme"] = F["E_basarisiz_kirilim"] & (alt > govde)
    eq = (abs(sd - od) <= 0.15 * A) & (sd == sd)
    F["E_esit_dip_supurme"] = np.r_[False, eq[:-1]] & (l < np.r_[np.nan, sd[:-1]]) & (c > np.r_[np.nan, sd[:-1]])
    F["S_esit_tepe_ustte"] = (abs(st - ot) <= 0.15 * A) & (st > c)          # yukarıda alım likiditesi (hedef çekimi)
    # ---------------- G. Göstergeler (trend)
    F["S_ema20_50"] = e20 > e50; F["S_sma200_ustu"] = c > sma200
    F["E_ema20_50_kesisim"] = _yukari_kesti(e20, e50)
    mid = (h + l) / 2; up = mid - 3 * np.nan_to_num(A); dn = mid + 3 * np.nan_to_num(A); tr_ = np.zeros(n); fu_ = up.copy(); fd_ = dn.copy()   # yön ilk kırılıma kadar belirsiz (0): başlangıçta uzun tarafa yanlılık yok
    for i in range(1, n):
        fu_[i] = max(up[i], fu_[i - 1]) if c[i - 1] > fu_[i - 1] else up[i]; fd_[i] = min(dn[i], fd_[i - 1]) if c[i - 1] < fd_[i - 1] else dn[i]
        tr_[i] = 1 if c[i] > fd_[i - 1] else (-1 if c[i] < fu_[i - 1] else tr_[i - 1])
    F["S_supertrend"] = tr_ == 1; F["E_supertrend_don"] = (tr_ == 1) & (np.r_[1, tr_[:-1]] == -1)
    t9 = (pd.Series(h).rolling(9).max() + pd.Series(l).rolling(9).min()) / 2; k26 = (pd.Series(h).rolling(26).max() + pd.Series(l).rolling(26).min()) / 2
    sa = ((t9 + k26) / 2).shift(26).to_numpy(); sb = ((pd.Series(h).rolling(52).max() + pd.Series(l).rolling(52).min()) / 2).shift(26).to_numpy()
    F["S_ichimoku_bulut_ustu"] = c > np.fmax(sa, sb); F["E_tenkan_kijun"] = _yukari_kesti(t9.to_numpy(), k26.to_numpy())
    upm = np.r_[0, np.diff(h)]; dnm = -np.r_[0, np.diff(l)]
    pdm = np.where((upm > dnm) & (upm > 0), upm, 0.0); ndm = np.where((dnm > upm) & (dnm > 0), dnm, 0.0)
    trr = rma(np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc))), 14).to_numpy()
    pdi = 100 * rma(pdm, 14).to_numpy() / trr; ndi = 100 * rma(ndm, 14).to_numpy() / trr
    adx = rma(100 * abs(pdi - ndi) / np.where(pdi + ndi > 0, pdi + ndi, np.nan), 14).to_numpy()
    F["S_adx_trend_yukari"] = (np.nan_to_num(adx) > 25) & (pdi > ndi)
    ar_up = pd.Series(h).rolling(26).apply(lambda x: (np.argmax(x) + 1) / 26 * 100, raw=True).to_numpy()
    F["S_aroon_yukari"] = np.nan_to_num(ar_up) > 70
    vmp = pd.Series(abs(h - pl)).rolling(14).sum(); vmn = pd.Series(abs(l - ph)).rolling(14).sum(); trs = pd.Series(np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))).rolling(14).sum()
    F["S_vortex_yukari"] = (vmp / trs).to_numpy() > (vmn / trs).to_numpy()
    hm = ema(2 * ema(c, 10) - ema(c, 20), 4).to_numpy(); F["S_hma_yukselen"] = hm > np.r_[hm[0], hm[:-1]]
    sar = np.full(n, np.nan); yuk = True; af = 0.02; ep = h[0]; sar[0] = l[0]
    for i in range(1, n):
        s0 = sar[i - 1] + af * (ep - sar[i - 1])
        if yuk:
            s0 = min(s0, l[i - 1], l[i - 2] if i > 1 else l[i - 1])
            if l[i] < s0: yuk = False; s0 = ep; ep = l[i]; af = 0.02
            elif h[i] > ep: ep = h[i]; af = min(0.2, af + 0.02)
        else:
            s0 = max(s0, h[i - 1], h[i - 2] if i > 1 else h[i - 1])
            if h[i] > s0: yuk = True; s0 = ep; ep = h[i]; af = 0.02
            elif l[i] < ep: ep = l[i]; af = min(0.2, af + 0.02)
        sar[i] = s0
    F["S_psar_alti"] = sar < c
    # ---------------- H. Momentum
    dl = pd.Series(c).diff(); rsi = (100 - 100 / (1 + rma(dl.clip(lower=0), 14) / rma(-dl.clip(upper=0), 14).replace(0, np.nan))).to_numpy()
    F["E_rsi_30_donus"] = _yukari_kesti(rsi, np.full(n, 30)); F["S_rsi_50_ustu"] = np.nan_to_num(rsi) > 50
    lo_r = pd.Series(rsi).rolling(14).min(); hi_r = pd.Series(rsi).rolling(14).max()
    sk = (100 * (pd.Series(rsi) - lo_r) / (hi_r - lo_r).replace(0, np.nan)).rolling(3).mean(); sdd = sk.rolling(3).mean()
    F["E_stochrsi_dipten"] = _yukari_kesti(sk.to_numpy(), sdd.to_numpy()) & (np.nan_to_num(sdd.to_numpy(), nan=50) < 20)
    mac = ema(c, 12) - ema(c, 26); sig = ema(mac, 9)
    F["E_macd_kesisim"] = _yukari_kesti(mac.to_numpy(), sig.to_numpy()); F["S_macd_pozitif"] = mac.to_numpy() > 0
    tp = (h + l + c) / 3; ma_tp = pd.Series(tp).rolling(20).mean(); md = pd.Series(tp).rolling(20).apply(lambda x: np.mean(abs(x - x.mean())), raw=True)
    cci = ((pd.Series(tp) - ma_tp) / (0.015 * md.replace(0, np.nan))).to_numpy()
    F["E_cci_donus"] = _yukari_kesti(cci, np.full(n, -100))
    wr = (-100 * (pd.Series(h).rolling(14).max() - c) / (pd.Series(h).rolling(14).max() - pd.Series(l).rolling(14).min()).replace(0, np.nan)).to_numpy()
    F["E_williams_donus"] = _yukari_kesti(wr, np.full(n, -80))
    tsi = 100 * ema(ema(dl, 25), 13) / ema(ema(dl.abs(), 25), 13).replace(0, np.nan); F["S_tsi_sinyal_ustu"] = (tsi > ema(tsi, 7)).to_numpy()
    bp = c - np.minimum(l, pc); trx = np.maximum(h, pc) - np.minimum(l, pc)
    av = lambda k: pd.Series(bp).rolling(k).sum() / pd.Series(trx).rolling(k).sum().replace(0, np.nan)
    uo = (100 * (4 * av(7) + 2 * av(14) + av(28)) / 7).to_numpy(); F["E_uo_donus"] = _yukari_kesti(uo, np.full(n, 30))
    ao = (pd.Series(mid).rolling(5).mean() - pd.Series(mid).rolling(34).mean()).to_numpy(); F["E_ao_sifir"] = _yukari_kesti(ao, np.zeros(n))
    trix = ema(ema(ema(c, 15), 15), 15).pct_change().to_numpy(); F["S_trix_pozitif"] = np.nan_to_num(trix) > 0
    roc = pd.Series(c).pct_change(20).to_numpy(); F["S_roc20_pozitif"] = np.nan_to_num(roc) > 0
    # ---------------- I. Volatilite
    bm = pd.Series(c).rolling(20).mean(); bs = pd.Series(c).rolling(20).std(); bu, bl = (bm + 2 * bs).to_numpy(), (bm - 2 * bs).to_numpy()
    F["E_bb_alt_geri_alma"] = (np.r_[np.nan, c[:-1]] < np.r_[np.nan, bl[:-1]]) & (c > bl)
    bbw = (bu - bl) / bm.to_numpy(); sqz = bbw <= pd.Series(bbw).rolling(120, min_periods=60).min().to_numpy() * 1.1
    F["E_sikisma_kirilim"] = np.r_[False, sqz[:-1]] & (c > bu)
    km = ema(c, 20).to_numpy(); F["E_keltner_kirilim"] = _yukari_kesti(c, km + 2 * np.nan_to_num(A))
    atrp = A / c; F["S_dusuk_oynaklik"] = atrp < pd.Series(atrp).rolling(120, min_periods=60).median().to_numpy()
    # ---------------- J. Hacim & emir akışı
    vo = pd.Series(v); rvol = (vo / vo.rolling(20, min_periods=10).mean().shift(1)).to_numpy()
    F["S_rvol2"] = np.nan_to_num(rvol) > 2
    obv = np.cumsum(np.sign(np.r_[0, np.diff(c)]) * v); ob_ = pd.Series(obv).rolling(20)
    F["S_obv_zirve"] = (obv >= ob_.max().to_numpy()) & (obv > ob_.min().to_numpy())   # düz OBV (hacimsiz / donuk veri) zirve sayılmaz
    mf = tp * v; pos = pd.Series(np.where(tp > np.r_[tp[0], tp[:-1]], mf, 0)).rolling(14).sum(); neg = pd.Series(np.where(tp < np.r_[tp[0], tp[:-1]], mf, 0)).rolling(14).sum()
    mfi = (100 - 100 / (1 + pos / neg.replace(0, np.nan))).to_numpy(); F["E_mfi_donus"] = _yukari_kesti(mfi, np.full(n, 20))
    clv = ((c - l) - (h - c)) / rng; cmf = (pd.Series(clv * v).rolling(20).sum() / vo.rolling(20).sum().replace(0, np.nan)).to_numpy()
    F["S_cmf_pozitif"] = np.nan_to_num(cmf) > 0.05
    ad = np.cumsum(clv * v); F["S_ad_yukselen"] = ad > pd.Series(ad).rolling(10).mean().to_numpy()
    fi = ema(np.r_[0, np.diff(c)] * v, 13).to_numpy(); F["S_force_pozitif"] = fi > 0
    vwap20 = (pd.Series(tp * v).rolling(20).sum() / vo.rolling(20).sum().replace(0, np.nan)).to_numpy(); F["S_vwap_ustu"] = c > vwap20
    if "TakerBuy" in d:
        delta = 2 * d["TakerBuy"].to_numpy(float) - v; cvd = np.cumsum(np.nan_to_num(delta))
        F["S_cvd_yukselen"] = cvd > pd.Series(cvd).rolling(20).mean().to_numpy()
        F["E_cvd_ayrisma"] = (c <= l20p * 1.01) & (cvd > pd.Series(cvd).shift(10).to_numpy())   # fiyat dipte, alıcı delta artıyor
    else:
        F["S_cvd_yukselen"] = np.zeros(n, bool); F["E_cvd_ayrisma"] = np.zeros(n, bool)
    F["E_satis_doruklugu"] = (np.nan_to_num(rvol) > 3) & (alt > govde) & (l <= l20p)          # selling climax / durduran hacim
    F["E_hacimli_kirilim"] = F["E_20_kirilim"] & (np.nan_to_num(rvol) > 1.5)
    # ---------------- K. Wyckoff
    lo60 = pd.Series(l).rolling(60, min_periods=40).min().shift(1).to_numpy(); hi60 = pd.Series(h).rolling(60, min_periods=40).max().shift(1).to_numpy()
    yatay = (hi60 - lo60) / c < 0.35
    F["E_wyckoff_spring"] = yatay & (l < lo60) & (c > lo60)
    F["E_wyckoff_sos"] = yatay & (c > hi60) & (np.nan_to_num(rvol) > 1.3)
    # ---------------- L. Fibonacci
    F["S_altin_cep"] = ((hi40 - lo40) > 0) & (c >= hi40 - 0.65 * (hi40 - lo40)) & (c <= hi40 - 0.618 * (hi40 - lo40) + 0.25 * np.nan_to_num(A))
    F["E_altin_cep_donus"] = F["S_altin_cep"] & bog
    # ---------------- M. Seans / zaman seviyeleri (günlük ve üstü için hafta / ay; gün içi için gün)
    t = pd.DatetimeIndex(idx)
    for ad_, per in (("hafta", t.to_period("W")), ("ay", t.to_period("M"))):
        g = pd.DataFrame({"h": h, "l": l, "p": per}, index=idx)
        ust_ = g.groupby("p")["h"].max().shift(1); alt_ = g.groupby("p")["l"].min().shift(1)
        PH = per.map(ust_).to_numpy(float); PL = per.map(alt_).to_numpy(float)
        F[f"E_onceki_{ad_}_tepesi_kirildi"] = _yukari_kesti(c, PH)
        F[f"E_onceki_{ad_}_dibi_supurme"] = (l < PL) & (c > PL)
    if len(t) > 1 and (t[1] - t[0]) < pd.Timedelta(days=1):
        g = pd.DataFrame({"h": h, "l": l, "p": t.floor("D")}, index=idx)
        PDH = t.floor("D").map(g.groupby("p")["h"].max().shift(1)).to_numpy(float); PDL = t.floor("D").map(g.groupby("p")["l"].min().shift(1)).to_numpy(float)
        F["E_pdh_kirildi"] = _yukari_kesti(c, PDH); F["E_pdl_supurme"] = (l < PDL) & (c > PDL)
    # ---------------- N. Klasik formasyon
    ikili = (abs(sd - od) <= 0.5 * A) & (sd == sd) & (od == od)
    boyun = pd.Series(h).rolling(20, min_periods=10).max().shift(1).to_numpy()
    F["E_ikili_dip"] = ikili & _yukari_kesti(c, boyun)
    F["E_bayrak_boga"] = (pd.Series(c).pct_change(10).shift(5).to_numpy() > 0.15) & (pd.Series(rng).rolling(5).mean().to_numpy() < 0.8 * np.nan_to_num(A, nan=1e9)) & (c > pd.Series(h).rolling(5).max().shift(1).to_numpy())
    # ---------------- Q. EK HAREKETLİ ORTALAMALAR / GÖSTERGELER (12.12.2026: listenin kalan ölçülebilir başlıkları)
    cs = pd.Series(c); vs = pd.Series(v)
    vwma = ((cs * vs).rolling(20).sum() / vs.rolling(20).sum().replace(0, np.nan)).to_numpy(); F["S_vwma_ustu"] = c > vwma
    er10 = (cs.diff(10).abs() / cs.diff().abs().rolling(10).sum().replace(0, np.nan)).fillna(0).to_numpy()
    sc = (er10 * (2 / 3 - 2 / 31) + 2 / 31) ** 2; kama = np.full(n, np.nan)
    for i in range(n):
        kama[i] = c[i] if i == 0 or kama[i - 1] != kama[i - 1] else kama[i - 1] + sc[i] * (c[i] - kama[i - 1])
    F["S_kama_yukselen"] = (c > kama) & (kama > np.r_[kama[0], kama[:-1]])
    e1 = ema(c, 20); e2 = ema(e1, 20); e3 = ema(e2, 20)
    dema = (2 * e1 - e2).to_numpy(); tema = (3 * e1 - 3 * e2 + e3).to_numpy()
    F["S_dema_ustu"] = c > dema; F["S_tema_yukselen"] = tema > np.r_[tema[0], tema[:-1]]
    zl = ema(cs + (cs - cs.shift(9)), 20).to_numpy(); F["S_zlema_ustu"] = c > zl
    w_ = np.exp(-((np.arange(9) - 0.85 * 8) ** 2) / (2 * (9 / 6) ** 2)); w_ /= w_.sum()
    alma = cs.rolling(9).apply(lambda x: float(np.dot(x, w_)), raw=True).to_numpy(); F["S_alma_ustu"] = c > alma
    lo14 = pd.Series(l).rolling(14).min(); hi14 = pd.Series(h).rolling(14).max()
    stk = (100 * (cs - lo14) / (hi14 - lo14).replace(0, np.nan)).rolling(3).mean(); std_ = stk.rolling(3).mean()
    F["E_stokastik_dipten"] = _yukari_kesti(stk.to_numpy(), std_.to_numpy()) & (np.nan_to_num(std_.to_numpy(), nan=50) < 20)
    ppo = (100 * (ema(c, 12) - ema(c, 26)) / ema(c, 26)).to_numpy(); ppos = ema(ppo, 9).to_numpy()
    F["S_ppo_pozitif"] = np.nan_to_num(ppo) > 0; F["E_ppo_kesisim"] = _yukari_kesti(ppo, ppos)
    dpo = c - cs.rolling(20).mean().shift(11).to_numpy(); F["S_dpo_pozitif"] = np.nan_to_num(dpo) > 0      # nedensel DPO (geçmiş ortalama)
    hl_e = ema(h - l, 10); F["S_chaikin_oynaklik_artiyor"] = np.nan_to_num((hl_e / hl_e.shift(10) - 1).to_numpy()) > 0
    F["S_hacim_osilatoru_pozitif"] = (ema(v, 5) - ema(v, 20)).to_numpy() > 0
    # ---------------- R. HACİM PROFİLİ (POC / VAH / VAL; son 100 mum, önceki mumlara kadar) + ÇAPALI VWAP (son swing dibinden)
    poc = np.full(n, np.nan); vah = np.full(n, np.nan); val = np.full(n, np.nan); tp_ = (h + l + c) / 3
    for i in range(60, n):
        a0 = max(0, i - 100); px = tp_[a0:i]; vv = v[a0:i]
        lo_, hi_ = px.min(), px.max()
        if not hi_ > lo_: continue
        k_ = np.minimum(((px - lo_) / (hi_ - lo_) * 30).astype(int), 29); hist = np.bincount(k_, weights=vv, minlength=30)
        if hist.sum() <= 0: continue
        pb = int(hist.argmax()); top = hist[pb]; lo_b = hi_b = pb
        while top < 0.7 * hist.sum() and (lo_b > 0 or hi_b < 29):   # değer alanı: POC'tan iki yana, hacmin %70'i
            sol = hist[lo_b - 1] if lo_b > 0 else -1; sag = hist[hi_b + 1] if hi_b < 29 else -1
            if sag >= sol: hi_b += 1; top += sag
            else: lo_b -= 1; top += sol
        bw = (hi_ - lo_) / 30; poc[i] = lo_ + (pb + 0.5) * bw; vah[i] = lo_ + (hi_b + 1) * bw; val[i] = lo_ + lo_b * bw
    F["S_poc_ustu"] = c > poc; F["E_val_geri_alma"] = (l < val) & (c > val); F["E_vah_kirilim"] = _yukari_kesti(c, vah)
    avw = np.full(n, np.nan); sv_ = sp_ = 0.0; son_d = np.nan
    for i in range(n):
        if sd[i] == sd[i] and sd[i] != son_d: son_d = sd[i]; sv_ = sp_ = 0.0   # yeni (kesinleşmiş) swing dibi: çapa
        sv_ += v[i]; sp_ += tp_[i] * v[i]; avw[i] = sp_ / sv_ if sv_ > 0 else np.nan
    F["S_capali_vwap_ustu"] = c > avw
    # ---------------- S. KLASİK FORMASYONLAR (kesinleşmiş swinglerle; boyun / çizgi kırılımı kapanışla)
    T_, D_ = [], []   # (indeks, fiyat) kesinleşmiş swing tepe / dipleri
    ters_obo = np.zeros(n, bool); y_ucgen = np.zeros(n, bool); s_ucgen = np.zeros(n, bool); d_kama = np.zeros(n, bool)
    uclu = np.zeros(n, bool); trend_kir = np.zeros(n, bool)
    for i in range(2, n):
        if h[i - 1] > h[i - 2] and h[i - 1] > h[i]: T_.append((i - 1, h[i - 1]))
        if l[i - 1] < l[i - 2] and l[i - 1] < l[i]: D_.append((i - 1, l[i - 1]))
        a_ = A[i] if A[i] == A[i] else 0.0
        if not a_ or len(T_) < 2 or len(D_) < 2: continue
        sonT = max(p for _, p in T_[-2:])
        kir = c[i] > sonT and pc[i] <= sonT
        if len(D_) >= 3:
            (i1, l1), (i2, l2), (i3, l3) = D_[-3:]
            ara = [p for j, p in T_ if i1 < j < i3]
            if ara and abs(l1 - l3) <= 1.5 * a_ and l2 < min(l1, l3) - 0.5 * a_:            # ters omuz-baş-omuz
                boyun = max(ara); ters_obo[i] = c[i] > boyun and pc[i] <= boyun
            if max(l1, l2, l3) - min(l1, l2, l3) <= 0.5 * a_ and ara:                       # üçlü dip
                boyun = max(ara); uclu[i] = c[i] > boyun and pc[i] <= boyun
        if len(T_) >= 3 and len(D_) >= 3:
            th = [p for _, p in T_[-3:]]; dl = [p for _, p in D_[-3:]]
            duz_tepe = max(th) - min(th) <= 0.6 * a_; yuk_dip = dl[0] < dl[1] < dl[2]; dus_tepe = th[0] > th[1] > th[2]; dus_dip = dl[0] > dl[1] > dl[2]
            y_ucgen[i] = duz_tepe and yuk_dip and kir                                          # yükselen üçgen kırılımı
            s_ucgen[i] = dus_tepe and yuk_dip and kir                                           # simetrik üçgen yukarı kırılımı
            d_kama[i] = dus_tepe and dus_dip and (th[0] - th[2]) > (dl[0] - dl[2]) and kir      # düşen kama (daralan) yukarı kırılımı
        (j1, p1), (j2, p2) = T_[-2:]
        if p2 < p1 and j2 > j1:   # düşen trend çizgisi (son iki tepe): kapanışla üstüne çıkış
            egim = (p2 - p1) / (j2 - j1); cz = p2 + egim * (i - j2); czo = p2 + egim * (i - 1 - j2)
            trend_kir[i] = c[i] > cz and pc[i] <= czo and i - j2 <= 60
    F["E_ters_obo"] = ters_obo; F["E_uclu_dip"] = uclu; F["E_yukselen_ucgen"] = y_ucgen; F["E_simetrik_ucgen"] = s_ucgen
    F["E_dusen_kama"] = d_kama; F["E_trend_cizgisi_kirilim"] = trend_kir
    rim = pd.Series(h).rolling(20).max().shift(40).to_numpy(); dip_ = pd.Series(l).rolling(40).min().shift(10).to_numpy()
    kulp = pd.Series(l).rolling(10).min().shift(1).to_numpy(); tepe_son = pd.Series(h).rolling(10).max().shift(1).to_numpy()
    derin = (rim - dip_) / rim
    F["E_fincan_kulp"] = (derin > 0.12) & (derin < 0.5) & (abs(tepe_son - rim) <= 0.05 * rim) & ((tepe_son - kulp) < 0.5 * (rim - dip_)) & (c > np.fmax(rim, tepe_son)) & (pc <= np.fmax(rim, tepe_son))
    r30h = pd.Series(h).rolling(30).max().shift(1).to_numpy(); r30l = pd.Series(l).rolling(30).min().shift(1).to_numpy()
    dar = (r30h - r30l) < 4 * np.nan_to_num(A, nan=1e9)
    dok_u = pd.Series(h >= r30h - 0.3 * np.nan_to_num(A)).rolling(30).sum().shift(1).to_numpy(); dok_a = pd.Series(l <= r30l + 0.3 * np.nan_to_num(A)).rolling(30).sum().shift(1).to_numpy()
    F["E_dikdortgen_kirilim"] = dar & (np.nan_to_num(dok_u) >= 2) & (np.nan_to_num(dok_a) >= 2) & (c > r30h) & (pc <= r30h)
    # ---------------- T. YUVARLAK / PSİKOLOJİK SEVİYELER
    adim = 5 * 10 ** (np.floor(np.log10(np.where(c > 0, c, 1))) - 1)
    sev = np.floor(c / adim) * adim
    F["E_yuvarlak_seviye_kirilim"] = (pc < sev) & (c >= sev)
    F["S_yuvarlak_seviye_yakin"] = np.minimum(c - sev, sev + adim - c) < 0.3 * np.nan_to_num(A, nan=0)
    # ---------------- U. EK MUM / VSA
    F["E_topac"] = (govde <= 0.3 * rng) & (ust >= 0.25 * rng) & (alt >= 0.25 * rng) & dusus5
    F["E_yuksek_dalga"] = (govde <= 0.15 * rng) & (ust >= 0.35 * rng) & (alt >= 0.35 * rng) & (rng > 1.5 * np.nan_to_num(A, nan=1e9)) & dusus5
    hp2, lp2 = np.r_[h[:2], h[:-2]], np.r_[l[:2], l[:-2]]
    F["E_terk_edilmis_bebek"] = np.r_[False, False, ayi[:-2]] & (np.r_[0, govde[:-1]] <= 0.1 * np.r_[1, rng[:-1]]) & (ph < lp2) & bog & (l > ph)
    big4 = np.r_[np.zeros(4, bool), (bog & (govde > np.nan_to_num(A, nan=1e9)))[:-4]]
    o4, c4, h4, l4 = (np.r_[x[:4], x[:-4]] for x in (o, c, h, l))
    kucuk3 = np.ones(n, bool)
    for k in (1, 2, 3):
        hk, lk, gk = np.r_[h[:k], h[:-k]], np.r_[l[:k], l[:-k]], np.r_[govde[:k], govde[:-k]]
        kucuk3 &= (hk <= h4) & (lk >= l4) & (gk < 0.5 * np.maximum(c4 - o4, 1e-12))
    F["E_yukselen_uc_metot"] = big4 & kucuk3 & bog & (c > c4)
    mat = big4 & (np.r_[o[:3], o[:-3]] > c4)
    for k in (1, 2, 3): mat &= np.r_[l[:k], l[:-k]] > (o4 + c4) / 2
    F["E_mat_hold"] = mat & bog & (c > pd.Series(h).rolling(4).max().shift(1).to_numpy())
    v2 = np.minimum(np.r_[v[0], v[:-1]], np.r_[v[:2], v[:-2]])
    F["E_arz_yok"] = ayi & (rng < 0.7 * np.nan_to_num(A, nan=0)) & (v < v2) & (c > e50)        # VSA: düşüş mumu, dar, hacim azalıyor, yükseliş içinde
    # ---------------- V. AÇILIŞ ARALIĞI (gün içi veride: günün ilk mumu; ORB / initial balance)
    if len(t) > 1 and (t[1] - t[0]) < pd.Timedelta(days=1):
        gun = t.floor("D"); g = pd.DataFrame({"h": h, "l": l, "g": gun}, index=idx)
        ilk_h = g.groupby("g")["h"].transform("first").to_numpy(); ilk_mi = gun != pd.DatetimeIndex(np.r_[[pd.NaT], gun[:-1]])
        F["E_orb_kirilim"] = ~ilk_mi & _yukari_kesti(c, ilk_h) & (pd.DatetimeIndex(idx) - gun < pd.Timedelta(hours=12))
    # ---------------- O. PİYASA REJİMİ (12.12.2026; mimari belgesi §2): fabrika bu durumları süzgeç olarak dener → "hangi rejimde hangi
    # strateji" sorusunu ölçerek cevaplar (rejime uymayan strateji sınamada elenir). Yönsüz ölçüler aynalı veride de aynıdır.
    ch = pd.Series(c); r1 = ch.pct_change()
    er = (ch.diff(20).abs() / ch.diff().abs().rolling(20).sum().replace(0, np.nan)).to_numpy()            # Kaufman verimlilik oranı
    F["S_verimli_trend"] = np.nan_to_num(er) > 0.4
    tr1 = pd.Series(np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc))))
    chop = (100 * np.log10(tr1.rolling(14).sum() / (pd.Series(h).rolling(14).max() - pd.Series(l).rolling(14).min()).replace(0, np.nan)) / np.log10(14)).to_numpy()
    F["S_dalgali_piyasa"] = np.nan_to_num(chop) > 61.8                                                   # Choppiness endeksi
    atrp_r = pd.Series(atrp).rolling(250, min_periods=120).rank(pct=True).to_numpy()
    F["S_oynaklik_sikismis"] = np.nan_to_num(atrp_r, nan=0.5) < 0.2; F["S_oynaklik_genislemis"] = np.nan_to_num(atrp_r, nan=0.5) > 0.8
    vr = (np.log(ch).diff(10).rolling(120, min_periods=80).var() / (10 * np.log(ch).diff().rolling(120, min_periods=80).var()).replace(0, np.nan)).to_numpy()
    F["S_kalici_hareket"] = np.nan_to_num(vr, nan=1) > 1.15; F["S_ortalamaya_donen"] = np.nan_to_num(vr, nan=1) < 0.85   # varyans oranı (Hurst yaklaşığı)
    e200 = ema(c, 200).to_numpy(); e50s = pd.Series(e50)
    F["S_guclu_boga_trendi"] = (c > e50) & (e50 > e200) & (e50s.diff(10).to_numpy() > 0)
    kes10 = pd.Series(F["E_ema20_50_kesisim"]).rolling(10, min_periods=1).max().to_numpy().astype(bool)
    F["S_erken_boga_gecisi"] = kes10 & (c < e200)                                                      # düşüşten yükselişe erken geçiş
    F["S_asiri_uzama"] = (c - e20) > 3 * np.nan_to_num(A, nan=1e9)                                     # parabolik / tükenme riski
    # ---------------- P. TUZAK TESPİTİ (mimari belgesi §3): kırılım gerçek mi, sahte mi?
    # 12.12.2026 düzeltme: kırılan SEVİYE kırılım anında saklanır (20 mumluk tepe / dip kırılımla kayar; kayan seviyeye bakınca tuzak her mumda tetikleniyordu)
    l20c = pd.Series(c).rolling(20, min_periods=10).min().shift(1).to_numpy()
    lvd, yd = kirilan_seviye(c < l20c, l20c, 3)                                 # son 3 mumda kapanışla kırılan dip
    F["E_ayi_tuzagi"] = (lvd == lvd) & (c > lvd) & (pc <= lvd)                   # kırılan dibin üstüne geri kapanış (aynada: boğa tuzağı)
    lvu, yu = kirilan_seviye(kir_ust, c20p, 3)                                   # son 3 mumda kapanışla kırılan tepe
    F["S_kirilim_kabul_gordu"] = (lvu == lvu) & (yu <= 2) & (c > lvu) & (pc > lvu)   # kırılımdan sonra iki kapanış kırılan seviyenin üstünde
    rv_k = np.r_[np.nan, np.nan_to_num(rvol, nan=1)[:-1]]
    hacim_kir = np.full(n, np.nan); son_rv = np.nan
    for i in range(n):
        hacim_kir[i] = son_rv
        if kir_ust[i]: son_rv = np.nan_to_num(rvol[i], nan=1)
    F["S_dusuk_hacimli_kirilim"] = (lvu == lvu) & (np.nan_to_num(hacim_kir, nan=9) < 1.0)   # kırılım mumunun göreli hacmi < 1 (tuzak riski)
    F["E_kirilim_geri_dondu"] = (lvu == lvu) & (c < lvu) & (pc >= lvu)          # kırılan tepenin altına geri kapanış (aynada: sahte aşağı kırılım)
    out = pd.DataFrame({k: np.nan_to_num(np.asarray(x, float), nan=0).astype(bool) for k, x in F.items()}, index=idx)
    return out


# ---------------- PİYASA REJİMİ (öncü varlıktan; ayrı: varlığın kendi özelliği değil, fabrikaya süzgeç olarak eklenir)
REJIM = {"S_rejim_yukselis": 1, "S_rejim_dusus": -1, "S_rejim_yatay": 0}
REJIM_AD = {"S_rejim_yukselis": "Piyasa rejimi: yükseliş (öncü > SMA200, SMA50 > SMA200)",
            "S_rejim_dusus": "Piyasa rejimi: düşüş (öncü < SMA200, SMA50 < SMA200)",
            "S_rejim_yatay": "Piyasa rejimi: yatay / geçiş"}


def gunluk_yap(d):
    """Gün içi (ör. 4 saatlik) mumlardan TAMAMLANMIŞ günlük mumlar (gün sonu verisi eksik günler atılır)."""
    x = d[["Open", "High", "Low", "Close"]].copy(); ix = pd.DatetimeIndex(x.index)
    g = x.groupby(ix.normalize()).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"})
    say = pd.Series(1, index=ix).groupby(ix.normalize()).count(); adim = (ix[1:] - ix[:-1]).min() if len(ix) > 1 else pd.Timedelta(days=1)
    tam = say >= max(1, int(round(pd.Timedelta(days=1) / adim)))
    return g[tam.reindex(g.index).fillna(False).to_numpy(bool)]


def rejim_serisi(lider):
    """Öncünün günlük kapanışından rejim (1 yükseliş, −1 düşüş, 0 yatay; 200 gün dolmadan NaN). İndeks = BİLİNDİĞİ an (gün kapanışı = ertesi gün 00:00)."""
    c = lider["Close"].astype(float); s50 = c.rolling(50, min_periods=50).mean(); s200 = c.rolling(200, min_periods=200).mean()
    r = pd.Series(np.where((c > s200) & (s50 > s200), 1.0, np.where((c < s200) & (s50 < s200), -1.0, 0.0)), index=c.index).where(s200.notna())
    ix = pd.DatetimeIndex(r.index)
    ix = ix.tz_convert("UTC").tz_localize(None) if ix.tz is not None else ix
    r.index = ix.normalize() + pd.Timedelta(days=1)
    return r[~r.index.duplicated(keep="last")].sort_index()


def rejim_ekle(idx, rj, adim):
    """Mum açılış zamanları (idx) ve mum süresi (adim) için, mum KAPANIŞINDA bilinen rejimin S_rejim_* sütunları (DataFrame)."""
    t = pd.DatetimeIndex(idx); t = t.tz_convert("UTC").tz_localize(None) if t.tz is not None else t
    t = t + adim
    if rj is None or not len(rj): v = np.full(len(t), np.nan)
    else:
        j = np.searchsorted(rj.index.values, t.values, side="right") - 1
        v = np.where(j >= 0, rj.to_numpy()[np.clip(j, 0, None)], np.nan)
    return pd.DataFrame({k: (v == r_) for k, r_ in REJIM.items()}, index=idx)


# ---------------- PİYASALAR ARASI REJİM (18.12.2026): DXY, Nasdaq, ABD 10 yıllık faiz, VIX — Yahoo günlük; ABD kapanışı ≈ 21:00-22:00 UTC
CAPRAZ_SEM = {"dxy": "DX-Y.NYB", "nasdaq": "^IXIC", "faiz": "^TNX", "vix": "^VIX"}
CAPRAZ_AD = {"S_dxy_yukselen": "Dolar endeksi (DXY) 50 günlük ortalamasının üstünde", "S_nasdaq_boga": "Nasdaq 200 günlük ortalamasının üstünde",
             "S_faiz_yukselen": "ABD 10 yıllık faizi 20 günde yükselmiş", "S_vix_yuksek": "VIX 20'nin üstünde (korku yüksek)"}
CAPRAZ_HAZIR = pd.Timedelta(hours=22)   # ABD günlük verisi o gün 22:00 UTC'den sonra kesin kabul edilir (temkinli)


def capraz_serisi(D):
    """D: {dxy|nasdaq|faiz|vix: günlük OHLC}. → durum tablosu (bool), indeks = BİLİNDİĞİ an (gün + 22 saat, UTC, saat dilimsiz)."""
    cols = {}
    def kap(k):
        d = D.get(k)
        if d is None or not len(d): return None
        c = d["Close"].astype(float); ix = pd.DatetimeIndex(c.index)
        ix = ix.tz_convert("UTC").tz_localize(None) if ix.tz is not None else ix
        c.index = ix.normalize(); return c[~c.index.duplicated(keep="last")]
    c = kap("dxy")
    if c is not None: cols["S_dxy_yukselen"] = (c > c.rolling(50, min_periods=50).mean()).where(c.rolling(50, min_periods=50).mean().notna())
    c = kap("nasdaq")
    if c is not None: cols["S_nasdaq_boga"] = (c > c.rolling(200, min_periods=200).mean()).where(c.rolling(200, min_periods=200).mean().notna())
    c = kap("faiz")
    if c is not None: cols["S_faiz_yukselen"] = (c > c.shift(20)).where(c.shift(20).notna())
    c = kap("vix")
    if c is not None: cols["S_vix_yuksek"] = (c > 20).where(c.notna())
    if not cols: return None
    T = pd.DataFrame(cols).sort_index().ffill()
    T.index = T.index + CAPRAZ_HAZIR
    return T


def capraz_ekle(idx, CS, kapanis):
    """Mum açılış zamanları (idx) + mumun KAPANIŞ süresi (kapanis: Timedelta) → o anda bilinen piyasalar arası durumlar (bool DataFrame).
    Veri yoksa hepsi False (süzgeç kapalı)."""
    t = pd.DatetimeIndex(idx); t = t.tz_convert("UTC").tz_localize(None) if t.tz is not None else t
    t = t + kapanis
    out = {}
    for k in CAPRAZ_AD:
        if CS is None or k not in CS: out[k] = np.zeros(len(t), bool); continue
        s = CS[k]; j = np.searchsorted(s.index.values, t.values, side="right") - 1
        v = np.where(j >= 0, s.to_numpy()[np.clip(j, 0, None)], np.nan)
        out[k] = np.asarray(v == 1.0) | np.asarray(v == True)   # noqa: E712 (NaN → False)
    return pd.DataFrame(out, index=idx)


def capraz_veri():
    """Yahoo'dan dört seri (fabrika ve canlı aynı kaynak), TEK TEK ve iş parçacıksız (18.12.2026: toplu indirmede yfinance önbelleği
    'database is locked' verip ^IXIC düşüyordu → Nasdaq süzgeçli strateji canlıda sessizce sinyal vermezdi). Eksik seri açıkça yazılır.
    → capraz_serisi(...) ya da None."""
    import time as _t
    try:
        import yfinance as yf
    except Exception:
        return None
    D = {}
    for k, sem in CAPRAZ_SEM.items():
        for den in range(3):
            try:
                v = yf.download(sem, period="max", interval="1d", auto_adjust=True, progress=False, threads=False)
                if isinstance(v.columns, pd.MultiIndex): v.columns = v.columns.get_level_values(0)
                v = v.dropna(subset=["Close"])
                if len(v) >= 300: D[k] = v; break
            except Exception as ex:
                print("piyasalar arası veri", sem, "deneme", den + 1, str(ex)[:60])
            _t.sleep(2 + 3 * den)
        if k not in D: print(f"UYARI: piyasalar arası seri alınamadı: {sem} → bu süzgeçli stratejiler bu tur sinyal vermez")
    return capraz_serisi(D) if D else None


# ---------------- BAĞLAM SÜZGEÇLERİ (18.12.2026): göreceli güç, üst zaman dilimi uyumu, piyasa genişliği, takvim — fabrikaya ADAY süzgeç
# (fabrika kendi testleriyle seçer; FiboAyna ve fırsat fabrikası kurallarına dokunmaz). Yöne göre yazılır (kısada işlem yönünde = zayıflık),
# aynalanmaz: hepsi gerçek fiyattan. Her değer mumun KAPANIŞINDA bilinir (geleceğe bakmaz; test: test_baglam_gelecege_bakmaz).
BAGLAM_AD = {"S_rg_lehte": "Göreceli güç işlem yönünde (öncüye oranı 50 mum ortalamasının üstünde; kısada altında)",
             "S_rg_ivme": "Göreceli güç ivmesi işlem yönünde (öncüye göre 20 mumluk fazla getiri; kısada eksi)",
             "S_ust_tf_uyumlu": "Üst zaman dilimi uyumlu (4 saatlikte günlük, günlükte haftalık trend işlem yönünde)",
             "S_genislik_lehte": "Piyasa genişliği işlem yönünde (evrenin %60'ı 50 mum ortalamasının üstünde; kısada %40'ın altı)",
             "S_gun_pzt_sal": "Takvim: pazartesi / salı", "S_gun_cuma": "Takvim: cuma",
             "S_ay_basi": "Takvim: ayın ilk 3 günü", "S_ay_sonu": "Takvim: ayın son 3 günü"}


def _utc_naif(ix):
    ix = pd.DatetimeIndex(ix)
    return ix.tz_convert("UTC").tz_localize(None) if ix.tz is not None else ix


def _bilinen_degeri(seri, t):
    """seri: indeksi BİLİNDİĞİ an olan değerler; t: anlar → o anda bilinen son değer (yoksa NaN)."""
    if seri is None or not len(seri): return np.full(len(t), np.nan)
    j = np.searchsorted(seri.index.values, t.values, side="right") - 1
    return np.where(j >= 0, seri.to_numpy(float)[np.clip(j, 0, None)], np.nan)


def ust_tf_trend(d, tf):
    """Üst zaman diliminin trendi (+1 / −1), indeks = bilindiği an. 4S → tamamlanmış günler, SMA50; G → haftalar (pazar biter), SMA20."""
    if tf == "4S":
        D = gunluk_yap(d); c = D["Close"].astype(float); n = 50; bil = pd.Timedelta(days=1)
        c.index = _utc_naif(c.index).normalize()
    else:
        c = d["Close"].astype(float).copy(); c.index = _utc_naif(c.index)
        c = c.resample("W-SUN").last().dropna(); n = 20; bil = pd.Timedelta(days=1)   # hafta pazar biter → pazartesi 00:00'da kesin
    sm = c.rolling(n, min_periods=n).mean()
    r = pd.Series(np.where(c > sm, 1.0, -1.0), index=c.index).where(sm.notna())
    r.index = r.index + bil
    return r[~r.index.duplicated(keep="last")].sort_index()


def genislik_serisi(V, EV=None, n=50, en_az=10):
    """Piyasa genişliği: her mumda evrendeki (o tarihteki evren maskesi EV varsa yalnız onlar) varlıkların SMA50 üstündeki oranı.
    Aynı zaman diliminin kapanışları aynı anda bilinir. En az `en_az` varlık yoksa NaN."""
    U, S = [], []
    for k, d in V.items():
        if d is None or len(d) < n + 5: continue
        c = d["Close"].astype(float); sm = c.rolling(n, min_periods=n).mean()
        ust = (c > sm).astype(float).where(sm.notna())
        if EV is not None and k in EV:
            ust = ust.where(pd.Series(EV[k], index=d.index).reindex(ust.index).fillna(False).to_numpy(bool))
        ix = _utc_naif(ust.index); ust.index = ix; U.append(ust[~ix.duplicated(keep="last")])
    if not U: return None
    T = pd.concat(U, axis=1)
    say = T.notna().sum(1)
    return T.mean(1).where(say >= en_az)


def baglam(d, yon, tf, lider=None, genislik=None):
    """d'nin her mumu için BAĞLAM süzgeçleri (bool DataFrame, indeks d.index). lider: öncünün aynı zaman dilimindeki mumları (yoksa göreceli
    güç kapalı); genislik: genislik_serisi() (yoksa kapalı). Göreceli güç / genişlik aynı mumun kapanışıyla (aynı anda bilinir); üst zaman
    dilimi yalnız TAMAMLANMIŞ gün / haftadan."""
    idx = d.index; n = len(d); c = d["Close"].astype(float).to_numpy(); out = {}
    tn = _utc_naif(idx)
    if lider is not None and len(lider):
        lc = lider["Close"].astype(float).copy(); lc.index = _utc_naif(lc.index); lc = lc[~lc.index.duplicated(keep="last")].sort_index()
        l_ = _bilinen_degeri(lc, tn)   # aynı zaman damgalı öncü mumu (aynı anda kapanır) ya da öncekiler
        oran = pd.Series(c / l_)
        sm = oran.rolling(50, min_periods=50).mean(); iv = oran / oran.shift(20) - 1
        out["S_rg_lehte"] = ((oran - sm) * yon > 0).to_numpy() & sm.notna().to_numpy()
        out["S_rg_ivme"] = (iv * yon > 0).to_numpy() & iv.notna().to_numpy()
    else:
        out["S_rg_lehte"] = np.zeros(n, bool); out["S_rg_ivme"] = np.zeros(n, bool)
    adim = pd.Timedelta(days=1) if tf == "G" else pd.Timedelta(hours=4)
    try: ut = _bilinen_degeri(ust_tf_trend(d, tf), tn + adim)
    except Exception: ut = np.full(n, np.nan)
    out["S_ust_tf_uyumlu"] = np.nan_to_num(ut) * yon > 0
    if genislik is not None:
        g = genislik.reindex(tn).to_numpy(float)
        out["S_genislik_lehte"] = (g >= 0.6) if yon > 0 else (g <= 0.4)
        out["S_genislik_lehte"] &= np.isfinite(g)
    else: out["S_genislik_lehte"] = np.zeros(n, bool)
    gun = tn.weekday; ay_g = tn.day; ay_son = tn.days_in_month
    out["S_gun_pzt_sal"] = np.isin(gun, (0, 1)); out["S_gun_cuma"] = (gun == 4)
    out["S_ay_basi"] = ay_g <= 3; out["S_ay_sonu"] = ay_g >= ay_son - 2
    return pd.DataFrame({k: np.asarray(v, bool) for k, v in out.items()}, index=idx)


def ayna(d):
    """KISA yön için: fiyat ekseni aynası (ict_kural.ayna) + alıcı payı satıcıya döner."""
    import ict_kural as IK
    a = IK.ayna(d[["Open", "High", "Low", "Close"]])
    a["Volume"] = d["Volume"] if "Volume" in d else 1.0
    if "TakerBuy" in d: a["TakerBuy"] = d["Volume"] - d["TakerBuy"]
    return a


AD = {   # Türkçe açıklama (kullanıcıya gösterilecek; UZUN adı — kısada ayı karşılığı)
    "E_cekic": "Çekiç", "E_ters_cekic": "Ters çekiç", "E_yusufcuk_doji": "Yusufçuk doji", "E_yutan_boga": "Yutan boğa", "E_harami_boga": "Boğa harami",
    "E_delen_mum": "Delen mum", "E_cimbiz_dip": "Cımbız dip", "E_kicker_boga": "Boğa kicker", "E_dis_bar_boga": "Dış bar (boğa)", "E_sabah_yildizi": "Sabah yıldızı",
    "E_uc_beyaz_asker": "Üç beyaz asker", "E_uc_iceride_yukari": "Three inside up", "E_uc_disarida_yukari": "Three outside up", "E_marubozu_boga": "Boğa marubozu",
    "E_uc_cizgi_vurus": "Üç çizgi vuruşu", "E_pin_bar": "Pin bar (dipte)", "E_ic_bar_kirilim": "İç bar kırılımı", "E_nr7_kirilim": "NR7 kırılımı", "E_nr4_kirilim": "NR4 kırılımı",
    "E_basarisiz_kirilim": "Başarısız aşağı kırılım", "E_itki_mumu": "İtki (displacement) mumu", "E_sikisma_sonrasi_genisleme": "Sıkışma sonrası genişleme",
    "E_guclu_kapanis": "Güçlü kapanış", "E_20_kirilim": "20 mum zirvesi kırılımı", "E_kirilim_retest": "Kırılım + geri test", "E_direnc_destege": "Direnç desteğe döndü",
    "E_bos_yukari": "BOS (yapı kırılımı)", "E_choch_yukari": "CHoCH (karakter değişimi)", "S_yapi_yukari": "Yapı yukarı", "S_hh_hl": "HH + HL dizisi",
    "E_fvg_olustu": "FVG oluştu", "E_fvg_retest": "FVG geri testi", "E_ifvg": "IFVG (ters FVG)", "S_acik_fvg": "Açık boğa FVG", "E_ob_retest": "Order block geri testi",
    "S_iskonto": "İndirim bölgesi", "S_ote": "OTE (%62–79)", "E_ssl_supurme": "Satış likiditesi süpürüldü", "E_esit_dip_supurme": "Eşit dipler süpürüldü",
    "S_esit_tepe_ustte": "Üstte eşit tepeler (likidite hedefi)", "S_ema20_50": "EMA 20 > 50", "S_sma200_ustu": "SMA 200 üstü", "E_ema20_50_kesisim": "EMA 20/50 kesişimi",
    "S_supertrend": "SuperTrend yukarı", "E_supertrend_don": "SuperTrend döndü", "S_ichimoku_bulut_ustu": "Ichimoku bulutu üstü", "E_tenkan_kijun": "Tenkan/Kijun kesişimi",
    "S_adx_trend_yukari": "ADX > 25, +DI üstte", "S_aroon_yukari": "Aroon yukarı > 70", "S_vortex_yukari": "Vortex yukarı", "S_hma_yukselen": "HMA yükseliyor",
    "S_psar_alti": "Parabolik SAR fiyatın altında", "E_rsi_30_donus": "RSI 30'dan dönüş", "S_rsi_50_ustu": "RSI > 50", "E_stochrsi_dipten": "Stokastik RSI dipten kesişim",
    "E_macd_kesisim": "MACD kesişimi", "S_macd_pozitif": "MACD > 0", "E_cci_donus": "CCI −100 dönüşü", "E_williams_donus": "Williams %R dönüşü",
    "S_tsi_sinyal_ustu": "TSI sinyal üstü", "E_uo_donus": "Ultimate osilatör dönüşü", "E_ao_sifir": "Awesome osilatör sıfır kesişimi", "S_trix_pozitif": "TRIX > 0",
    "S_roc20_pozitif": "20 mum ROC > 0", "E_bb_alt_geri_alma": "Bollinger alt bandı geri alındı", "E_sikisma_kirilim": "Bollinger sıkışma kırılımı",
    "E_keltner_kirilim": "Keltner kırılımı", "S_dusuk_oynaklik": "Düşük oynaklık", "S_rvol2": "Göreli hacim > 2", "S_obv_zirve": "OBV zirvede",
    "E_mfi_donus": "MFI 20'den dönüş", "S_cmf_pozitif": "CMF > 0,05", "S_ad_yukselen": "A/D çizgisi yükseliyor", "S_force_pozitif": "Force index > 0",
    "S_vwap_ustu": "VWAP (20) üstü", "S_cvd_yukselen": "CVD (alıcı delta) yükseliyor", "E_cvd_ayrisma": "CVD ayrışması (dipte alıcı)",
    "E_satis_doruklugu": "Satış doruğu (climax)", "E_hacimli_kirilim": "Hacimli kırılım", "E_wyckoff_spring": "Wyckoff spring", "E_wyckoff_sos": "Wyckoff güç işareti (SOS)",
    "S_altin_cep": "Altın cep (%61,8–65)", "E_altin_cep_donus": "Altın cepte dönüş", "E_onceki_hafta_tepesi_kirildi": "Önceki hafta tepesi kırıldı",
    "E_onceki_hafta_dibi_supurme": "Önceki hafta dibi süpürüldü", "E_onceki_ay_tepesi_kirildi": "Önceki ay tepesi kırıldı", "E_onceki_ay_dibi_supurme": "Önceki ay dibi süpürüldü",
    "E_pdh_kirildi": "Önceki gün tepesi kırıldı",
    "S_vwma_ustu": "VWMA (20) üstü", "S_kama_yukselen": "KAMA yükseliyor, fiyat üstünde", "S_dema_ustu": "DEMA (20) üstü", "S_tema_yukselen": "TEMA (20) yükseliyor",
    "S_zlema_ustu": "ZLEMA (20) üstü", "S_alma_ustu": "ALMA (9) üstü", "E_stokastik_dipten": "Stokastik osilatör dipten kesişim", "S_ppo_pozitif": "PPO > 0",
    "E_ppo_kesisim": "PPO sinyal kesişimi", "S_dpo_pozitif": "DPO > 0", "S_chaikin_oynaklik_artiyor": "Chaikin oynaklığı artıyor", "S_hacim_osilatoru_pozitif": "Hacim osilatörü > 0",
    "S_poc_ustu": "Hacim profili POC üstü", "E_val_geri_alma": "Değer alanı dibi (VAL) geri alındı", "E_vah_kirilim": "Değer alanı tepesi (VAH) kırıldı",
    "S_capali_vwap_ustu": "Çapalı VWAP (son swing dibinden) üstü", "E_ters_obo": "Ters omuz-baş-omuz (boyun kırılımı)", "E_uclu_dip": "Üçlü dip (boyun kırılımı)",
    "E_yukselen_ucgen": "Yükselen üçgen kırılımı", "E_simetrik_ucgen": "Simetrik üçgen yukarı kırılımı", "E_dusen_kama": "Düşen kama yukarı kırılımı",
    "E_trend_cizgisi_kirilim": "Düşen trend çizgisi kırılımı", "E_fincan_kulp": "Fincan-kulp kırılımı", "E_dikdortgen_kirilim": "Dikdörtgen (yatay kanal) yukarı kırılımı",
    "E_yuvarlak_seviye_kirilim": "Yuvarlak / psikolojik seviye kırılımı", "S_yuvarlak_seviye_yakin": "Yuvarlak seviyeye yakın", "E_topac": "Topaç (spinning top) dipte",
    "E_yuksek_dalga": "Yüksek dalga mumu dipte", "E_terk_edilmis_bebek": "Terk edilmiş bebek (boğa)", "E_yukselen_uc_metot": "Yükselen üç metot", "E_mat_hold": "Mat hold (boğa)",
    "E_arz_yok": "VSA: arz yok (yükselişte dar, hacimsiz düşüş mumu)", "E_orb_kirilim": "Açılış aralığı (ORB / initial balance) kırılımı",
    "S_verimli_trend": "Verimli trend (Kaufman ER > 0,4)", "S_dalgali_piyasa": "Dalgalı piyasa (Choppiness > 61,8)", "S_oynaklik_sikismis": "Oynaklık sıkışmış (alt %20)",
    "S_oynaklik_genislemis": "Oynaklık genişlemiş (üst %20)", "S_kalici_hareket": "Kalıcı hareket (varyans oranı > 1,15)", "S_ortalamaya_donen": "Ortalamaya dönen piyasa (VR < 0,85)",
    "S_guclu_boga_trendi": "Güçlü boğa trendi (fiyat > EMA50 > EMA200, eğim yukarı)", "S_erken_boga_gecisi": "Erken boğa geçişi (EMA200 altında 20/50 kesişimi)",
    "S_asiri_uzama": "Aşırı uzama (EMA20'nin 3 ATR üstü)", "E_ayi_tuzagi": "Ayı tuzağı (dip altı kapanış geri alındı)", "S_kirilim_kabul_gordu": "Kırılım kabul gördü (2 kapanış üstte)",
    "S_dusuk_hacimli_kirilim": "Hacimsiz kırılım (tuzak riski)", "E_kirilim_geri_dondu": "Kırılım geri döndü (sahte kırılım)", "E_pdl_supurme": "Önceki gün dibi süpürüldü", "E_ikili_dip": "İkili dip (boyun kırılımı)", "E_bayrak_boga": "Boğa bayrağı"}
AD.update(REJIM_AD); AD.update(CAPRAZ_AD); AD.update(BAGLAM_AD)


KATMAN = {   # listedeki profesyonel çerçevenin katmanları (rejim ayrıca: piyasa rejimi uzmanı)
    "Piyasa yapısı": ("E_trend_cizgisi_kirilim", "E_yuvarlak_seviye_kirilim", "E_bos_yukari", "E_choch_yukari", "S_yapi_yukari", "S_hh_hl", "E_20_kirilim", "E_kirilim_retest", "E_direnc_destege"),
    "Likidite & SMC / ICT": ("E_fvg_olustu", "E_fvg_retest", "E_ifvg", "S_acik_fvg", "E_ob_retest", "S_iskonto", "S_ote", "E_ssl_supurme",
                             "E_esit_dip_supurme", "E_basarisiz_kirilim", "E_itki_mumu", "E_onceki_hafta_dibi_supurme", "E_onceki_ay_dibi_supurme", "E_pdl_supurme"),
    "Price action & mum": ("E_topac", "E_yuksek_dalga", "E_terk_edilmis_bebek", "E_yukselen_uc_metot", "E_mat_hold", "E_cekic", "E_ters_cekic", "E_yusufcuk_doji", "E_yutan_boga", "E_harami_boga", "E_delen_mum", "E_cimbiz_dip", "E_kicker_boga",
                           "E_dis_bar_boga", "E_sabah_yildizi", "E_uc_beyaz_asker", "E_uc_iceride_yukari", "E_uc_disarida_yukari", "E_marubozu_boga",
                           "E_uc_cizgi_vurus", "E_pin_bar", "E_ic_bar_kirilim", "E_nr7_kirilim", "E_nr4_kirilim", "E_sikisma_sonrasi_genisleme", "E_guclu_kapanis"),
    "Hacim & akış": ("S_poc_ustu", "E_val_geri_alma", "E_vah_kirilim", "S_capali_vwap_ustu", "S_hacim_osilatoru_pozitif", "E_arz_yok", "S_rvol2", "S_obv_zirve", "E_mfi_donus", "S_cmf_pozitif", "S_ad_yukselen", "S_force_pozitif", "S_vwap_ustu", "S_cvd_yukselen",
                     "E_cvd_ayrisma", "E_satis_doruklugu", "E_hacimli_kirilim"),
    "Gösterge teyidi": ("S_vwma_ustu", "S_kama_yukselen", "S_dema_ustu", "S_tema_yukselen", "S_zlema_ustu", "S_alma_ustu", "E_stokastik_dipten", "S_ppo_pozitif",
                        "E_ppo_kesisim", "S_dpo_pozitif", "S_ema20_50", "S_sma200_ustu", "E_ema20_50_kesisim", "S_supertrend", "E_supertrend_don", "S_ichimoku_bulut_ustu", "E_tenkan_kijun",
                        "S_adx_trend_yukari", "S_aroon_yukari", "S_vortex_yukari", "S_hma_yukselen", "S_psar_alti", "E_rsi_30_donus", "S_rsi_50_ustu",
                        "E_stochrsi_dipten", "E_macd_kesisim", "S_macd_pozitif", "E_cci_donus", "E_williams_donus", "S_tsi_sinyal_ustu", "E_uo_donus",
                        "E_ao_sifir", "S_trix_pozitif", "S_roc20_pozitif", "E_bb_alt_geri_alma", "E_sikisma_kirilim", "E_keltner_kirilim"),
    "Piyasa rejimi": ("S_verimli_trend", "S_kalici_hareket", "S_guclu_boga_trendi", "S_erken_boga_gecisi"),
    "Tuzak tespiti": ("E_ayi_tuzagi", "S_kirilim_kabul_gordu", "E_kirilim_geri_dondu"),
    "Wyckoff / Fibonacci / seviyeler / formasyon": ("E_ters_obo", "E_uclu_dip", "E_yukselen_ucgen", "E_simetrik_ucgen", "E_dusen_kama", "E_fincan_kulp",
                                                    "E_dikdortgen_kirilim", "E_orb_kirilim", "E_wyckoff_spring", "E_wyckoff_sos", "S_altin_cep", "E_altin_cep_donus", "E_onceki_hafta_tepesi_kirildi",
                                                    "E_onceki_ay_tepesi_kirildi", "E_pdh_kirildi", "E_ikili_dip", "E_bayrak_boga")}


def ozet(d, son=3):
    """Varlığın son kapanmış mumundaki teknik kütüphane tablosu: her katmanda boğa (uzun) ve ayı (kısa: aynalı) bulgular.
    Olaylar (E_) son `son` mumda, durumlar (S_) son mumda. Katman puanı = (boğa − ayı) / katman büyüklüğü → toplam −2…+2.
    Not: bu bir ÖZET tablodur (hangi teknikler şu an ne diyor); işlem kararı testi geçen stratejilerden gelir."""
    U = ozellikler(d); K_ = ozellikler(ayna(d))
    def aktif(F):
        a = {}
        for k in F.columns:
            v = bool(F[k].iloc[-son:].any()) if k.startswith("E_") else bool(F[k].iloc[-1])
            if v: a[k] = True
        return a
    au, ak = aktif(U), aktif(K_)
    kat, top = {}, 0.0
    for ad, ks in KATMAN.items():
        ks = [k for k in ks if k in U.columns]
        if not ks: continue
        b = [ad_yon(k, 1) for k in ks if k in au]; a = [ad_yon(k, -1) for k in ks if k in ak]
        p = (len(b) - len(a)) / max(4, len(ks) / 3)
        kat[ad] = {"puan": round(float(np.clip(p, -1, 1)), 2), "boga": b[:8], "ayi": a[:8]}
        top += float(np.clip(p, -1, 1))
    return {"skor": round(float(np.clip(2 * top / max(1, len(kat)), -2, 2)), 2), "katman": kat, "mum": str(d.index[-1])[:16]}


_KISA_OZEL = {"E_ters_obo": "Omuz-baş-omuz (boyun kırılımı)", "E_uclu_dip": "Üçlü tepe (boyun kırılımı)", "E_yukselen_ucgen": "Alçalan üçgen kırılımı",
              "E_simetrik_ucgen": "Simetrik üçgen aşağı kırılımı", "E_dusen_kama": "Yükselen kama aşağı kırılımı", "E_trend_cizgisi_kirilim": "Yükselen trend çizgisi kırılımı",
              "E_fincan_kulp": "Ters fincan-kulp kırılımı", "E_dikdortgen_kirilim": "Dikdörtgen aşağı kırılımı", "E_yuvarlak_seviye_kirilim": "Yuvarlak seviye aşağı kırılımı",
              "E_topac": "Topaç tepede", "E_yuksek_dalga": "Yüksek dalga mumu tepede", "E_terk_edilmis_bebek": "Terk edilmiş bebek (ayı)", "E_yukselen_uc_metot": "Düşen üç metot",
              "E_mat_hold": "Mat hold (ayı)", "E_arz_yok": "VSA: talep yok (düşüşte dar, hacimsiz yükseliş mumu)", "E_orb_kirilim": "Açılış aralığı aşağı kırılımı",
              "E_val_geri_alma": "Değer alanı tepesi (VAH) geri verildi", "E_vah_kirilim": "Değer alanı dibi (VAL) kırıldı", "S_poc_ustu": "Hacim profili POC altı",
              "S_capali_vwap_ustu": "Çapalı VWAP (son swing tepesinden) altı", "E_stokastik_dipten": "Stokastik osilatör tepeden kesişim", "S_guclu_boga_trendi": "Güçlü ayı trendi (fiyat < EMA50 < EMA200, eğim aşağı)", "S_erken_boga_gecisi": "Erken ayı geçişi (EMA200 üstünde 20/50 aşağı kesişim)",
              "S_asiri_uzama": "Aşırı uzama aşağı (EMA20'nin 3 ATR altı)", "E_ayi_tuzagi": "Boğa tuzağı (tepe üstü kapanış geri verildi)",
              "S_kirilim_kabul_gordu": "Aşağı kırılım kabul gördü", "E_kirilim_geri_dondu": "Aşağı kırılım geri döndü (sahte kırılım)", "S_adx_trend_yukari": "ADX > 25, −DI üstte", "E_bos_yukari": "BOS aşağı (yapı kırılımı)", "E_choch_yukari": "CHoCH aşağı",
              "S_hh_hl": "LH + LL dizisi", "E_fvg_olustu": "Ayı FVG oluştu", "E_fvg_retest": "Ayı FVG geri testi", "E_ifvg": "IFVG (boğa FVG aşağı kırıldı)",
              "E_ob_retest": "Ayı order block geri testi", "S_ote": "OTE (yukarıdan %62–79)", "E_cekic": "Asılı adam", "E_ters_cekic": "Kayan yıldız", "E_yusufcuk_doji": "Mezar taşı doji", "E_delen_mum": "Kara bulut",
              "E_sabah_yildizi": "Akşam yıldızı", "E_uc_beyaz_asker": "Üç kara karga", "E_uc_iceride_yukari": "Three inside down",
              "E_uc_disarida_yukari": "Three outside down", "E_wyckoff_spring": "Wyckoff upthrust (UT)", "E_wyckoff_sos": "Wyckoff zayıflık işareti (SOW)",
              "E_satis_doruklugu": "Alım doruğu (climax)", "E_ssl_supurme": "Alım likiditesi süpürüldü", "S_iskonto": "Prim bölgesi",
              "E_basarisiz_kirilim": "Başarısız yukarı kırılım", "E_ikili_dip": "İkili tepe (boyun kırılımı)", "E_bayrak_boga": "Ayı bayrağı",
              "E_cvd_ayrisma": "CVD ayrışması (tepede satıcı)", "S_cvd_yukselen": "CVD (satıcı delta) baskın", "S_obv_zirve": "OBV dipte",
              "E_mfi_donus": "MFI 80'den dönüş", "E_rsi_30_donus": "RSI 70'ten dönüş", "S_rsi_50_ustu": "RSI < 50", "E_cci_donus": "CCI +100 dönüşü",
              "E_williams_donus": "Williams %R tepeden dönüş", "E_uo_donus": "Ultimate osilatör tepeden dönüş", "E_bb_alt_geri_alma": "Bollinger üst bandı geri verildi",
              "E_stochrsi_dipten": "Stokastik RSI tepeden kesişim", "S_altin_cep": "Altın cep (yukarıdan %61,8–65)", "E_altin_cep_donus": "Altın cepte aşağı dönüş",
              "S_ema20_50": "EMA 20 < 50", "S_sma200_ustu": "SMA 200 altı", "S_ichimoku_bulut_ustu": "Ichimoku bulutu altı", "S_psar_alti": "Parabolik SAR fiyatın üstünde",
              "S_vwap_ustu": "VWAP (20) altı", "S_macd_pozitif": "MACD < 0", "S_trix_pozitif": "TRIX < 0", "S_roc20_pozitif": "20 mum ROC < 0",
              "S_cmf_pozitif": "CMF < −0,05", "S_force_pozitif": "Force index < 0", "S_ad_yukselen": "A/D çizgisi düşüyor", "S_hma_yukselen": "HMA düşüyor",
              "E_pin_bar": "Pin bar (tepede)", "E_20_kirilim": "20 mum dibi kırılımı", "S_esit_tepe_ustte": "Altta eşit dipler (likidite hedefi)"}


def ad_yon(k, yon):
    """Özelliğin yöne göre adı: kısada (aynalı) ayı karşılığı. Piyasa rejimi ve piyasalar arası durum aynalanmaz (gerçek piyasa)."""
    if k in REJIM_AD: return REJIM_AD[k]
    if k in CAPRAZ_AD: return CAPRAZ_AD[k]
    if k in BAGLAM_AD: return BAGLAM_AD[k]
    if yon > 0: return AD.get(k, k)
    if k in _KISA_OZEL: return _KISA_OZEL[k]
    s = AD.get(k, k)
    for a, b in (("boğa", "ayı"), ("Boğa", "Ayı"), ("yukarı", "aşağı"), ("Yukarı", "Aşağı"), ("dibi", "tepesi"), ("dip", "tepe"), ("Dip", "Tepe"),
                 ("tepesi", "dibi"), ("zirvesi", "dibi"), ("üstü", "altı"), ("yükseliyor", "düşüyor"), ("> 0", "< 0")):
        if a in s: return s.replace(a, b)
    return s + " (ayı)"


def skor_serisi(d, son=3):
    """ozet() ile aynı katman puanının MUM MUM serisi (geçmiş eğitim için: uzman_egitim teknik kütüphane uzmanının IC'sini ölçer).
    Olay (E_) son `son` mumda, durum (S_) o mumda; boğa − ayı (aynalı) / katman büyüklüğü, ±1 kırpılır; toplam −2…+2."""
    U = ozellikler(d); K_ = ozellikler(ayna(d))
    def aktif(F):
        return pd.DataFrame({k: (F[k].rolling(son, min_periods=1).max().astype(bool) if k.startswith("E_") else F[k]) for k in F.columns}, index=F.index)
    au, ak = aktif(U), aktif(K_)
    top = pd.Series(0.0, index=d.index); say = 0
    for ad, ks in KATMAN.items():
        ks = [k for k in ks if k in U.columns]
        if not ks: continue
        p = (au[ks].sum(1) - ak[ks].sum(1)) / max(4, len(ks) / 3)
        top += p.clip(-1, 1); say += 1
    return (2 * top / max(1, say)).clip(-2, 2)
