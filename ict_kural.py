# -*- coding: utf-8 -*-
"""ICT (İleri Seviye ICT Eğitimi, Ekin Yüzbaşıoğlu, Bölüm 1–18 + Universal Model) kurallarının MEKANİK karşılığı.
Test (ict_test.py) ve canlı tarayıcı (ict_canli.py) AYNI fonksiyonları kullanır.

Bütün kurallar UZUN yönde yazılır; KISA için fiyat ekseni aynalanır (majors_test.ayna: 1/fiyat, yüksek↔düşük) → aynı kural.
Ortak çıkış (Bölüm 18 "mekanik trade"): 2R'de yarısı kapanır, stop girişe (başabaş) çekilir, kalanı 4R'de kapanır;
süre dolarsa kapanışta çıkılır. Aynı mumda hem stop hem hedef değerse STOP sayılır (temkinli varsayım).

Kurulumlar (videodaki karşılığı):
  SWING4  (Bölüm 5)  : günlük 3 mumlu swing low, sell-side likiditeyi (20 günlük dip) almış ya da açık bir günlük FVG'ye değmiş;
                       4. gün açılışında giriş, stop swing low'un altı.
  TURTLE  (Bölüm 3 + Universal "continuation purge"): yapı yükselişte (son BOS yukarı), mum 10 mumluk dibin altına iğne atıp
                       içeri kapanıyor (likidite alındı, high resistance oluştu); sonraki açılışta giriş, stop iğnenin altı.
  FVG_OB  (Bölüm 6–8): yukarı BOS'u yapan yer değiştirme (displacement) mumunda boğa FVG'si; FVG'nin orta noktasına (CE)
                       limit emir, stop FVG'den önceki son aşağı kapanış mumunun (order block) dibi; 10 mum içinde dolmazsa ya da
                       fiyat önce 2R'ye giderse iptal.
  PO3     (Bölüm 2, 4, 17): 1 saatlik, New York saati. Günlük yön (önceki gün kapanışındaki yapı) yükselişte; gün içinde fiyat
                       00:00 gerçek gün açılışının (True Day Open) ALTINA inmiş (London manipülasyonu); 08:00–11:00 Killzone'da
                       bir saatlik mum önceki mumun tepesinin üstünde kapanıyor (MSS) ve fiyat hâlâ önceki günün tepesinin (PDH)
                       altında → sonraki açılışta giriş, stop günün o ana kadarki dibi, en geç 16:00'da çıkış.
                       BIST uyarlaması (videoda yok): gün açılışı 10:00 seans açılışı, manipülasyon 10–12, giriş 12–15, çıkış 17:00 mumu.
  SB      (Bölüm 14, 17, Universal killzone): 5 dakikalık Silver Bullet. Günlük yön yükselişte; 08:30–11:00 NY arasında
                       oluşan ilk boğa FVG'si gerçek gün açılışının altında (discount); FVG'nin üst kenarına limit, stop FVG'nin
                       ilk mumunun dibi (en az %0,15: Bölüm 18 "küçücük stop atmayın"); 11:00'e dek dolmazsa iptal, en geç 16:00'da çıkış."""
import numpy as np
import pandas as pd


def ayna(d):
    return pd.DataFrame({"Open": 1 / d["Open"], "High": 1 / d["Low"], "Low": 1 / d["High"], "Close": 1 / d["Close"]}, index=d.index)


def diziler(d):
    return (d["Open"].to_numpy(float), d["High"].to_numpy(float), d["Low"].to_numpy(float), d["Close"].to_numpy(float))


def yapi(h, l, c):
    """Piyasa yapısı (order flow): 3 mumlu swing tepe/dip (bir sonraki mum kapanınca kesinleşir); kapanış son swing tepenin
    üstüne çıkarsa +1 (BOS yukarı), son swing dibin altına inerse −1. Kırılan seviye kullanılmış sayılır (yeni swing beklenir)."""
    n = len(c); st = np.zeros(n); sh = sl = np.nan; s = 0
    for i in range(2, n):
        if h[i - 1] > h[i - 2] and h[i - 1] > h[i]: sh = h[i - 1]
        if l[i - 1] < l[i - 2] and l[i - 1] < l[i]: sl = l[i - 1]
        if sh == sh and c[i] > sh: s = 1; sh = np.nan
        elif sl == sl and c[i] < sl: s = -1; sl = np.nan
        st[i] = s
    return st


def gunluk(d):
    g = d.index.normalize()
    D = d.groupby(g).agg(Open=("Open", "first"), High=("High", "max"), Low=("Low", "min"), Close=("Close", "last"))
    return D


# ------------------------------------------------------------------ çıkış (Bölüm 18 mekanik)
def braket(o, h, l, c, gi, E, S, son, limit=False):
    """→ (R brüt, çıkış mumu, sebep, 2R'de yarısı alındı mı). Uzun uzayda. limit=True: giriş mumu içinde dolum; o mumda yalnız stop denetlenir."""
    risk = E - S
    if not risk > 0: return None
    yarim = False
    for j in range(gi, son + 1):
        st = E if yarim else S
        if l[j] <= st:
            px = st if (j == gi or o[j] >= st) else o[j]
            r = (px - E) / risk
            return ((1.0 + 0.5 * r) if yarim else r), j, ("başabaş stop (2R'de yarısı alındı)" if yarim else "stop"), yarim
        if limit and j == gi: continue
        if not yarim and h[j] >= E + 2 * risk:
            yarim = True
            if h[j] >= E + 4 * risk: return 3.0, j, "4R hedef (tamamı)", True
            continue
        if yarim and h[j] >= E + 4 * risk: return 3.0, j, "4R hedef (kalan yarı)", True
    r = (c[son] - E) / risk
    return ((1.0 + 0.5 * r) if yarim else r), son, "süre doldu", yarim


def _konum(ix, t):
    """t zamanına (dahil) kadar olan son mumun sırası; t verinin ötesindeyse None (işlem sürüyor)."""
    t = pd.Timestamp(t)
    return None if t > ix[-1] else int(np.searchsorted(ix.values, np.datetime64(t), side="right")) - 1


def plan_son(ix, k, gi):
    """Kurulumun süre sınırı: gün içinde saat (son_t), diğerlerinde girişten sonra `tut` mum. → (sıra, veri yetti mi)"""
    n = len(ix)
    if "son_t" in k:
        j = _konum(ix, k["son_t"])
        return (n - 1, False) if j is None else (j, True)
    j = gi + k.get("tut", 9)
    return (min(j, n - 1), j <= n - 1)


def gecerlilik(ix, k):
    """Limit emrin son geçerli mumu: saat (gec_t) ya da sinyalden sonra gec_n mum. → (sıra, veri yetti mi)"""
    n = len(ix)
    if "gec_t" in k:
        j = _konum(ix, k["gec_t"])
        return (n - 1, False) if j is None else (j, True)
    j = k["k"] + k.get("gec_n", 10)
    return (min(j, n - 1), j <= n - 1)


MIN_ATR = 0.5   # Bölüm 18 "küçücük stop atmayın": stop mesafesi en az 0,5 × ATR(14) (sayı bizim varsayım)


def atr(d, n=14):
    pc = d["Close"].shift(1)
    tr = pd.concat([d["High"] - d["Low"], (d["High"] - pc).abs(), (d["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean().to_numpy()


def uygula(d, K):
    """Kurulumları işleme çevirir (varlık başına aynı anda tek işlem). K: kurulum listesi (uzun uzayda).
    Stop mesafesi 0,5 × ATR(14)'ten darsa kurulum alınmaz (maliyet R'yi yutar, video da dar stopu yasaklıyor)."""
    o, h, l, c = diziler(d); n = len(o); ix = d.index; out = []; mesgul = -1; A = atr(d)
    for k in sorted(K, key=lambda z: z["k"]):
        if k["k"] <= mesgul: continue
        S = k["S"]
        if k["tip"] == "acilis":
            gi = k["k"] + 1
            if gi >= n: continue
            E = o[gi]
            if not E > S: continue
            lim = False
        else:
            E0 = k["E"]; hedef = E0 + 2 * (E0 - S); gi = None; gson, _ = gecerlilik(ix, k)
            for j in range(k["k"] + 1, gson + 1):
                if l[j] <= E0: gi = j; break
                if h[j] >= hedef: break
            if gi is None: continue
            E = min(o[gi], E0); lim = True
            if not E > S: continue
        if not (E - S) >= MIN_ATR * A[k["k"]]: continue
        son, yetti = plan_son(ix, k, gi)
        if son < gi: continue
        r, ci, seb, yr = braket(o, h, l, c, gi, E, S, son, limit=lim)
        acik = seb == "süre doldu" and not yetti          # veri bitti, işlem sürüyor (canlı tarayıcı için)
        out.append({"gi": gi, "ci": ci, "E": E, "S": S, "r": r, "risk": (E - S) / E, "m": max(1, son - gi), "t": ix[gi], "k": k["k"],
                    "sebep": seb, "yarim": yr, "acik": acik, "ad": k.get("ad")})
        mesgul = ci
    return out


# ------------------------------------------------------------------ günlük / 4 saatlik kurulumlar
def _fvg_temas(h, l, i, geri=40):
    """i mumu, son `geri` mumda oluşmuş ve o ana dek tamamen dolmamış bir boğa FVG'sine değdi mi?"""
    for k in range(max(2, i - geri), i - 1):
        alt, ust = h[k - 2], l[k]
        if ust <= alt: continue
        if l[k + 1:i].size and l[k + 1:i].min() < alt: continue     # daha önce tamamen doldu
        if l[i] <= ust and l[i] >= alt * 0.995: return True
    return False


def swing4(d):
    o, h, l, c = diziler(d); n = len(o); K = []
    for i in range(25, n):
        if l[i - 1] < l[i - 2] and l[i - 1] < l[i]:
            supurme = l[i - 1] < l[i - 21:i - 1].min()
            if supurme or _fvg_temas(h, l, i - 1):
                K.append({"k": i, "tip": "acilis", "S": l[i - 1], "tut": 9, "ad": "SWING4"})
    return K


def turtle(d, st=None):
    o, h, l, c = diziler(d); n = len(o); st = yapi(h, l, c) if st is None else st; K = []
    for i in range(12, n):
        if st[i - 1] != 1: continue
        dip = l[i - 10:i].min()
        if l[i] < dip and c[i] > dip:
            K.append({"k": i, "tip": "acilis", "S": l[i], "tut": 9, "ad": "TURTLE"})
    return K


def fvg_ob(d, st=None):
    o, h, l, c = diziler(d); n = len(o); st = yapi(h, l, c) if st is None else st; K = []
    for i in range(8, n):
        if not (st[i] == 1 and st[i - 1] != 1): continue
        k = next((k for k in range(i, i - 3, -1) if l[k] > h[k - 2]), None)
        if k is None: continue
        ust, alt = l[k], h[k - 2]; E = (ust + alt) / 2
        ob = next((j for j in range(k - 1, max(0, k - 7), -1) if c[j] < o[j]), None)
        S = l[ob] if ob is not None else l[k - 2]
        if not E > S: continue
        K.append({"k": i, "tip": "limit", "E": E, "S": S, "gec_n": 10, "tut": 9, "ad": "FVG_OB"})
    return K


# ------------------------------------------------------------------ gün içi kurulumlar (saat: New York; BIST yerel uyarlama)
SAAT_NY = {"tdo": 0, "manip": (0, 8), "kz": (8, 9, 10), "son": 15}
SAAT_BIST = {"tdo": None, "manip": (10, 12), "kz": (12, 13, 14), "son": 17}


def _gun_dilim(d):
    g = d.index.normalize().to_numpy()
    gun = np.unique(g); bas = np.searchsorted(g, gun); bit = np.append(bas[1:], len(g))
    return gun, bas, bit


def po3(d, saat=SAAT_NY):
    o, h, l, c = diziler(d); ix = d.index; hr = ix.hour.to_numpy()
    D = gunluk(d); st = yapi(*[D[x].to_numpy(float) for x in ("High", "Low", "Close")])
    gun, bas, bit = _gun_dilim(d); K = []
    for di in range(1, len(gun)):
        if st[di - 1] != 1: continue
        a, b = bas[di], bit[di]
        if saat["tdo"] is None: t0 = a
        else:
            w = np.where(hr[a:b] == saat["tdo"])[0]
            if not len(w): continue
            t0 = a + w[0]
        TDO, PDH = o[t0], D["High"].iloc[di - 1]
        son_t = pd.Timestamp(gun[di]) + pd.Timedelta(hours=saat["son"])
        for j in range(t0 + 1, b):
            if hr[j] > max(saat["kz"]): break
            if hr[j] in saat["kz"]:
                lo = l[t0:j + 1].min()
                if lo < TDO and c[j] > h[j - 1] and c[j] < PDH:
                    if ix[j] < son_t: K.append({"k": j, "tip": "acilis", "S": lo, "son_t": son_t, "ad": "PO3"})
                    break
    return K


def sb(d, min_stop=0.0015):
    o, h, l, c = diziler(d); ix = d.index; dk = (ix.hour * 60 + ix.minute).to_numpy()
    D = gunluk(d); st = yapi(*[D[x].to_numpy(float) for x in ("High", "Low", "Close")])
    gun, bas, bit = _gun_dilim(d); K = []
    for di in range(1, len(gun)):
        if st[di - 1] != 1: continue
        a, b = bas[di], bit[di]
        w = np.where(dk[a:b] == 0)[0]
        if not len(w): continue
        t0 = a + w[0]; TDO = o[t0]
        pen = np.where((dk[a:b] >= 8 * 60 + 30) & (dk[a:b] < 11 * 60))[0]
        g0 = pd.Timestamp(gun[di]); gec_t, son_t = g0 + pd.Timedelta(minutes=10 * 60 + 55), g0 + pd.Timedelta(minutes=15 * 60 + 55)
        for k in a + pen:
            if k - 2 < a: continue
            if l[k] > h[k - 2] and l[k] < TDO:
                E, S = l[k], l[k - 2]
                if not E > S or (E - S) / E < min_stop: continue
                if ix[k] < gec_t: K.append({"k": k, "tip": "limit", "E": E, "S": S, "gec_t": gec_t, "son_t": son_t, "ad": "SB"})
                break
    return K


MODELLER = {"SWING4": swing4, "TURTLE": turtle, "FVG_OB": fvg_ob, "PO3": po3, "SB": sb}
AD = {"SWING4": "3-4 günlük swing modeli (Bölüm 5)", "TURTLE": "Turtle Soup / likidite süpürme (Bölüm 3, Universal)",
      "FVG_OB": "BOS + FVG/Order Block geri çekilmesi (Bölüm 6–8)", "PO3": "Power of 3 · London manipülasyonu, NY girişi (Bölüm 2, 4, 17)",
      "SB": "Silver Bullet 08:30–11:00 NY (Bölüm 14, 17)"}
