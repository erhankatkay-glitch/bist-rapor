# -*- coding: utf-8 -*-
"""Fırsat motoru: kapanan mumda TAZE oluşan işlem kurulumlarını bulur, her biri için işlem planı
(giriş bölgesi, yapısal + ATR stop, 3 hedef, R oranları, süre), varlığa ve piyasaya özgü geçmiş testi,
çoklu zaman dilimi teyidi, balina izleri ve risk notlarıyla 0–100 puan üretir. Açık kurulumları da izler.

Tüm kurulum kuralları nedenseldir (yalnızca o mumdaki ve öncesindeki veriyi kullanır); canlı sinyal ile
geçmiş testi AYNI fonksiyondan çıkar. SAT (short) kurulumları fiyat ekseni aynalanarak aynı kurallarla bulunur."""
import math, json, os, datetime as dt
import numpy as np
import pandas as pd

import bist_teknik as T

# ------------------------------------------------------------------ sabitler
KURULUM = {
    "KIRILIM": ("Hacimli kırılım", "Hacimli aşağı kırılım",
                "Fiyat son 20 mumun zirvesini ortalamanın üzerindeki hacimle aştı ve mumun üst bölgesinde kapattı.",
                "Fiyat son 20 mumun dibini ortalamanın üzerindeki hacimle kırdı ve mumun alt bölgesinde kapattı."),
    "GERI": ("Trend içi geri çekilme", "Düşüş trendinde tepki satışı",
             "Yükselen trendde EMA20 bölgesine gelen geri çekilme alıcıyla karşılandı; önceki mumun tepesi aşıldı.",
             "Düşen trendde EMA20 bölgesine gelen tepki satıcıyla karşılandı; önceki mumun dibi kırıldı."),
    "SIKISMA": ("Sıkışma kırılımı", "Sıkışma aşağı kırılımı",
                "Bollinger bantları son 120 mumun en dar %20'lik bölgesine sıkıştıktan sonra fiyat üst bandın dışına çıktı.",
                "Bollinger bantları son 120 mumun en dar %20'lik bölgesine sıkıştıktan sonra fiyat alt bandın dışına çıktı."),
    "UYUMSUZ": ("Pozitif uyumsuzluklu dönüş", "Negatif uyumsuzluklu dönüş",
                "Fiyat daha düşük dip yaptı, RSI yapmadı (pozitif uyumsuzluk); ardından önceki mumun tepesini aşan onay mumu geldi.",
                "Fiyat daha yüksek tepe yaptı, RSI yapmadı (negatif uyumsuzluk); ardından önceki mumun dibini kıran onay mumu geldi."),
    "AVI": ("Likidite avı dönüşü", "Tepe likidite avı dönüşü",
            "Son 20 mumun dibinin altındaki stoplar alındı, fiyat aynı mumda dibin üzerine döndü (uzun alt fitil).",
            "Son 20 mumun tepesinin üzerindeki stoplar alındı, fiyat aynı mumda tepenin altına döndü (uzun üst fitil)."),
    "ST": ("SuperTrend al dönüşü", "SuperTrend sat dönüşü",
           "Trend takip göstergesi güçlü trend ortamında (ADX ≥ 20) yukarı döndü.",
           "Trend takip göstergesi güçlü trend ortamında (ADX ≥ 20) aşağı döndü."),
    "FORM": ("Formasyon kırılımı", "Formasyon aşağı kırılımı", "", ""),
    "OB": ("Emir bloğu geri testi", "Ayı emir bloğu geri testi",
           "Yapı kırılımından önceki son düşüş mumunun bölgesine (emir bloğu) ilk geri dönüşte alıcı mumu geldi.",
           "Aşağı yapı kırılımından önceki son yükseliş mumunun bölgesine ilk dönüşte satıcı mumu geldi."),
    "BREAKER": ("Kırıcı blok geri testi", "Kırıcı blok aşağı geri testi",
                "Kırılan ayı bloğu desteğe döndü; yukarıdan ilk geri testte alıcı mumu geldi.",
                "Kırılan boğa bloğu dirence döndü; aşağıdan ilk geri testte satıcı mumu geldi."),
    "HARM": ("Harmonik dönüş", "Harmonik tepe dönüşü",
             "Fiyat harmonik formasyonun dönüş bölgesine (PRZ) geldi ve aynı mumda alıcı onayı oluştu.",
             "Fiyat harmonik formasyonun dönüş bölgesine (PRZ) geldi ve aynı mumda satıcı onayı oluştu."),
    "VCP": ("VCP kırılımı (Minervini)", "Ters VCP aşağı kırılımı",
            "Güçlü yükseliş trendinde giderek daralan üç geri çekilme ve kuruyan hacimden sonra tabanın tepesi hacimle kırıldı.",
            "Düşüş trendinde daralan üç tepki ve kuruyan hacimden sonra tabanın dibi hacimle kırıldı."),
    "MOMENTUM": ("Momentum patlaması", "Aşağı momentum patlaması",
                 "Sakin bir günün ardından en az %4 ve 1,5 ATR'lik yükseliş, artan hacim ve mumun tepesine yakın kapanış.",
                 "Sakin bir günün ardından en az %4 ve 1,5 ATR'lik düşüş, artan hacim ve mumun dibine yakın kapanış."),
    "WT": ("WaveTrend dip dönüşü", "WaveTrend tepe dönüşü",
           "WaveTrend aşırı satım bölgesinde (−53 altı) yukarı kesti ve mum alıcıyla kapattı.",
           "WaveTrend aşırı alım bölgesinde (+53 üstü) aşağı kesti ve mum satıcıyla kapattı."),
    "WTT": ("Trend içi WaveTrend dönüşü", "Düşüş trendinde WaveTrend dönüşü",
            "Yükselen trendde (EMA20 > EMA50) WaveTrend sıfırın altında yukarı kesti: geri çekilme bitiyor.",
            "Düşen trendde (EMA20 < EMA50) WaveTrend sıfırın üstünde aşağı kesti: tepki bitiyor."),
    "STOCH": ("Trend içi Stokastik RSI dönüşü", "Düşüş trendinde Stokastik RSI dönüşü",
              "Yükselen trendde Stokastik RSI 20'nin altında yukarı kesti (geri çekilmeden dönüş).",
              "Düşen trendde Stokastik RSI 80'in üstünde aşağı kesti (tepkiden dönüş)."),
    "EP": ("Episodic pivot (haber boşluğu)", "Aşağı haber boşluğu",
           "Fiyat en az %6 boşlukla açıldı, hacim ortalamanın 3 katını aştı ve boşluk gün boyu korundu (genellikle önemli bir habere tepki).",
           "Fiyat en az %6 aşağı boşlukla açıldı, hacim ortalamanın 3 katını aştı ve boşluk gün boyu korundu."),
}
# Aşama 7 kurulumları (arastirma_firsat.py, 27.11.2026): yalnızca canlı filtreyle birlikte ESKİ ve YENİ yarıda ayrı ayrı
# ortalama sonucu +0,02R'nin üzerinde olan (piyasa, tf) → {(kurulum, yön)} açılır. Parantezde eski / yeni yarı ortR.
EK_KURULUM = {
    ("bist", "G"): {("OB", 1), ("BREAKER", 1), ("HARM", 1)},    # OB +0,148/+0,063 · BREAKER +0,199/+0,145 · HARM +0,112/+0,048
    ("bist", "4S"): {("BREAKER", 1), ("HARM", 1)},              # BREAKER +0,184/+0,053 · HARM +0,289/+0,036
    ("abd", "G"): {("BREAKER", 1), ("HARM", 1)},                # BREAKER +0,199/+0,079 · HARM +0,027/+0,086
    ("abd", "H"): {("BREAKER", 1), ("HARM", 1)},                # BREAKER +0,358/+0,228 · HARM +0,237/+0,177
    ("kripto", "G"): {("HARM", -1)},                            # HARM SAT +0,641/+0,563
}
# Aşama 10c (28.11.2026, arastirma_qd.py QD_KAYNAK=10c: boyama testi, tarih eşlemeli Monte Carlo, 4 dönem, BH-FDR, kör %20).
# Parantez: geliştirme dönemi rastgele girişe göre fazla R / kör dönem fazla R. VCP: 5 yılda < 50 olay (test edilemedi, kapalı).
EK_KURULUM[("bist", "G")] |= {("EP", -1), ("MOMENTUM", -1)}   # EP SAT +0,75/+0,39 · MOMENTUM SAT +0,17/+0,23 (BIST SAT tabanı −0,26R)
EK_KURULUM[("abd", "G")] |= {("MOMENTUM", 1)}                 # MOMENTUM AL +0,055/+0,079
# Elenenler: kripto 4S'te hepsi; OB BIST 4S, ABD G/H'de (eski yarı ≤ 0); tüm SAT yönleri (kripto G harmonik hariç).
# RVOL: göreli hacim zaten "Hacim x" teyidi ve hacim puanı olarak (medyana göre) skorlanıyor; ayrı filtre eklenmedi.
DURUM_AD = {"TEYİT": "teyit", "YUKARI KIRILIM": "yukarı kırılım", "AŞAĞI KIRILIM": "aşağı kırılım", "KIRILIM": "kırılım"}
KALITE = {"VCP": 13, "MOMENTUM": 9, "EP": 11, "FORM": 15, "UYUMSUZ": 12, "KIRILIM": 12, "GERI": 12, "SIKISMA": 10, "AVI": 10, "ST": 8, "OB": 12, "BREAKER": 10, "HARM": 12, "WT": 10, "WTT": 10, "STOCH": 9}
# Aşama 10b: QuantDinger kütüphanesinden sıkı testi geçen göstergeler (qd_kabul.json; arastirma_qd.py).
# {"bist|G": [{"ad", "yon", "baslik", "aciklama"}]} — betikler qd_kutuphane/ altında (Apache-2.0, NOTICE).
try:
    QD_KABUL = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "qd_kabul.json"), encoding="utf-8"))
except Exception:
    QD_KABUL = {}
QD_KABUL = {k: v for k, v in QD_KABUL.items() if isinstance(v, list)}
for _l in QD_KABUL.values():
    for _q in _l:
        _k = f"QD:{_q['ad']}"; _e = KURULUM.get(_k, ("", "", "", ""))
        KURULUM[_k] = ((_q["baslik"], _e[1], _q["aciklama"], _e[3]) if _q["yon"] == 1 else (_e[0], _q["baslik"], _e[2], _q["aciklama"]))
        KALITE[_k] = 9


def qd_kurulumlar(piyasa, tf, yon):
    return [q for q in QD_KABUL.get(f"{piyasa}|{tf}", []) if q["yon"] == yon]


_QD_ONB = {}


def qd_tetik(h, M, q, yon):
    """QuantDinger göstergesinin AL (yon=1) / SAT (yon=-1) olayları → (maske, aynalanmış stop: 2 ATR)."""
    import qd_calistir as Q
    n = len(M["Close"]); m = np.zeros(n, bool)
    try:
        anahtar = (id(h), q["dosya"])          # aynı varlıkta AL ve SAT için betik bir kez çalışır
        if anahtar not in _QD_ONB:
            if len(_QD_ONB) > 64: _QD_ONB.clear()
            _QD_ONB[anahtar] = Q.sinyaller(os.path.join(Q.KLASOR, q["dosya"]), h)
        r = _QD_ONB[anahtar]
        if r is not None:
            idx = r[0] if yon == 1 else r[1]; m[idx[idx < n]] = True
    except Exception:
        pass
    return m, M["Close"] - 2.0 * M["ATR"]


def qd_durumlar(h, piyasa, tf, pencere=10):
    """Teknik analiz sayfası/PDF için: bu piyasada kabul edilen QuantDinger göstergelerinin son sinyali.
    → [{baslik, yon, yas (mum; yoksa None), aciklama, fazla}]"""
    import qd_calistir as Q
    out = []
    for q in [q for y in (1, -1) for q in qd_kurulumlar(piyasa, tf, y)]:
        try:
            r = Q.sinyaller(os.path.join(Q.KLASOR, q["dosya"]), h)
        except Exception:
            r = None
        idx = (r[0] if q["yon"] == 1 else r[1]) if r is not None else np.array([], int)
        n = len(h); son = int(idx[-1]) if len(idx) else None
        yas = (n - 1 - son) if son is not None and n - 1 - son < pencere else None
        out.append({"baslik": q["baslik"], "yon": q["yon"], "yas": yas, "aciklama": q["aciklama"], "fazla": q["test"]["fazla"]})
    return out


YENI_10C = ("VCP", "MOMENTUM", "EP")


def yeni_kurulum_durumu(h, G, piyasa, tf, pencere=10):
    """Teknik analiz sayfası/PDF: bu piyasada açık (EK_KURULUM) 10c kurulumlarının son tetiği → [{baslik, yon, yas, aciklama}]."""
    acik = [(k, y) for k, y in EK_KURULUM.get((piyasa, tf), set()) if k in YENI_10C]
    if not acik: return []
    A = diziler(h, G); n = len(A["Close"]); out = []
    for k, y in sorted(acik):
        m, _ = tetikler(ayna(A, y), ek={k})[k]
        ii = np.flatnonzero(m); yas = (n - 1 - int(ii[-1])) if len(ii) and n - 1 - int(ii[-1]) < pencere else None
        out.append({"baslik": KURULUM[k][0 if y == 1 else 1], "yon": y, "yas": yas, "aciklama": KURULUM[k][2 if y == 1 else 3]})
    return out


DONUS = {"UYUMSUZ", "AVI", "HARM"}                  # üst zaman dilimine ters de olabilir (karşı trend)
MAKS_BAR = {"4S": 30, "G": 20, "H": 12, "A": 8}
MAKS_RISK = {"4S": 0.08, "G": 0.12, "H": 0.20, "A": 0.30}   # girişten stopa en fazla uzaklık
GIRIS_BAR = {"4S": 2, "G": 2, "H": 1, "A": 1}
SURE_AD = {"4S": lambda n: f"{n} adet 4 saatlik mum", "G": lambda n: f"{n} günlük mum", "H": lambda n: f"{n} hafta",
           "A": lambda n: f"{n} ay"}
BAR_GUN = {("kripto", "4S"): 6, ("kripto", "G"): 1, ("bist", "4S"): 2 * 5 / 7, ("bist", "G"): 5 / 7,
           ("emtia", "4S"): 6 * 5 / 7, ("emtia", "G"): 5 / 7, ("abd", "4S"): 2 * 5 / 7, ("abd", "G"): 5 / 7}
UST_TF = {"4S": "G", "G": "H", "H": "A", "A": "H"}
AGIRLIK = (0.5, 0.3, 0.2)                   # H1/H2/H3'te kapatılan pozisyon payı
GECMIS_BAR = 1500
MIN_PUAN = 65                                # kullanıcı kararı (28.11): fırsat sayılması için en az 65 puan (kural ve model puanı)
BEKLENEN_R_MIN = 0.02                       # geçmiş testte işlem başına beklenen sonuç bunun altındaysa fırsat sayılmaz
PIYASA_ONCEL = 15                           # varlık örneği azken piyasa geneli istatistiğine verilen ağırlık


# ------------------------------------------------------------------ biçim
# Aşama 2 teyit filtreleri — her biri geçmiş testle seçildi (arastirma_firsat.py, 27.11.2026; eski ve yeni yarıda ayrı ayrı olumlu).
#   rejim: 1 = piyasa öncüsü (kripto BTC, BIST XU100) işlem yönünde trendde olmalı; 0 = ters trendde olmamalı
#   yapi: piyasa yapısı işlem yönünde (HL ya da BOS) · mum: tetik mumunda price action teyidi
#   oda: H1'den önce karşı salınım seviyesi yok · kume: aynı mumda piyasanın %15'inden fazlası aynı yönde tetiklenmemiş
FILTRE = {
    ("kripto", "4S"): {"rejim": 1, "yapi": True, "mum": True, "oda": True, "kume": True},   # ortR +0,005 → +0,104
    ("kripto", "G"): {"rejim": 0, "yapi": True},                                          # +0,010 → +0,058
    ("bist", "G"): {"rejim": 1},                                                           # +0,048 → +0,250
    ("bist", "4S"): {"rejim": 0, "yapi": True},                                            # +0,138 → +0,163
    ("abd", "G"): {"rejim": 0},                                                            # +0,065 → +0,073 (küçük ama iki yarıda da)
    ("abd", "H"): {"rejim": 1},                                                            # +0,181 → +0,219
}
# Test edilip filtre eklenmeyenler: BIST haftalık (+0,377, filtreler iyileştirmedi), emtia günlük (+0,102, aynı).
# Geçmişte zararlı olduğu için hiç taranmayan yönler: ABD/emtia/BIST SAT (ABD G −0,14, H −0,23; emtia −0,14; BIST H −0,23).
KUME_ORAN = 0.15
PIV = 3


def salinimlar(H, L):
    """Teyitli salınımlar (ileriye bakmadan): her t için (son tepe, önceki tepe, son dip, önceki dip)."""
    n = len(H)
    out = [np.full(n, np.nan) for _ in range(4)]
    st, st2, sd, sd2 = np.nan, np.nan, np.nan, np.nan
    for t in range(n):
        i = t - PIV
        if i >= PIV:
            w = slice(i - PIV, i + PIV + 1)
            if H[i] == np.max(H[w]): st2, st = st, H[i]
            if L[i] == np.min(L[w]): sd2, sd = sd, L[i]
        out[0][t], out[1][t], out[2][t], out[3][t] = st, st2, sd, sd2
    return out


def pa_ozellik(M, stop, t, sal=None):
    """Aynalanmış (AL yönlü) dizilerde t anındaki price action teyitleri."""
    O, H, L, C = M["Open"], M["High"], M["Low"], M["Close"]
    tepe, tepe2, dip, dip2 = sal if sal is not None else salinimlar(H, L)
    risk = C[t] - stop
    yapi = (np.isfinite(dip[t]) and np.isfinite(dip2[t]) and dip[t] > dip2[t]) or (np.isfinite(tepe[t]) and C[t] > tepe[t])
    rng = H[t] - L[t]
    if rng <= 0 or t < 1:
        mum = False
    else:
        clv = (C[t] - L[t]) / rng; govde = abs(C[t] - O[t]); alt_f = min(O[t], C[t]) - L[t]
        yutan = C[t] > O[t] and O[t] <= min(O[t - 1], C[t - 1]) and C[t] >= max(O[t - 1], C[t - 1])
        igne = alt_f >= 2 * govde and clv >= 0.6
        mum = bool(yutan or igne or clv >= 0.75)
    adaylar = [x for x in (tepe[t], tepe2[t]) if np.isfinite(x) and x > C[t]]
    oda = (min(adaylar) - C[t]) >= risk if adaylar else True
    return {"yapi": bool(yapi), "mum": mum, "oda": bool(oda)}


def rejim(h):
    """Piyasa öncüsünün son mumdaki yönü: +1 yükseliş, -1 düşüş, 0 kararsız (kapanış ve EMA20, EMA50'nin aynı tarafında mı)."""
    try:
        G = T.gostergeler(h); c, e20, e50 = float(h["Close"].iloc[-1]), float(G["EMA20"].iloc[-1]), float(G["EMA50"].iloc[-1])
        return 1 if (c > e50 and e20 > e50) else -1 if (c < e50 and e20 < e50) else 0
    except Exception:
        return None


def fy(x):
    """Fiyat biçimi: büyüklüğe göre ondalık, Türkçe ayraçlar."""
    if x is None or not np.isfinite(x): return "–"
    a = abs(x)
    if a >= 1: d = 2
    elif a == 0: d = 2
    else: d = min(10, max(4, 3 - int(math.floor(math.log10(a)))))
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def yz(x, d=1, isaret=True):
    import bicim
    return bicim.yuzde(x, d, isaret)


def rr(x):
    return f"{x:.1f}R".replace(".", ",")


def rrs(x):
    return f"{x:+.2f}R".replace(".", ",").replace("-", "−")


# ------------------------------------------------------------------ diziler (aynalama ile tek yönlü kurallar)
def _kaydir(x, k=1):
    o = np.full_like(x, np.nan, dtype=float)
    if k < len(x): o[k:] = x[:-k]
    return o


def _rmin(x, n):
    return pd.Series(x).rolling(n, min_periods=1).min().to_numpy()


def diziler(h, G):
    """Kural motoru için numpy dizileri. Dönen sözlük hem AL (yon=1) hem aynalanmış SAT (yon=-1) için kullanılır."""
    A = {k: h[k].to_numpy(float) for k in ("Open", "High", "Low", "Close", "Volume")}
    for k in ("ATR", "EMA20", "EMA50", "SMA200", "RSI", "BB_UST", "BB_ALT", "BB_ORTA", "BB_GEN", "DC_UST", "DC_ALT", "ST", "ST_YON", "ADX"):
        A[k] = G[k].to_numpy(float)
    for k in ("WT1", "WT2", "SRSI_K", "SRSI_D"):      # Aşama 17
        A[k] = G[k].to_numpy(float) if k in G else np.full(len(h), np.nan)
    A["hacim_var"] = bool(np.nansum(A["Volume"][-60:]) > 0)
    import teknik_ek as TE
    A["rvol"] = TE.rvol(h["Volume"]).to_numpy(float) if A["hacim_var"] else np.full(len(h), np.nan)
    B = T.balina_serisi(h) if A["hacim_var"] else None
    A["vk"] = B["k"].to_numpy(float) if B is not None else np.full(len(h), np.nan)
    A["b_al"] = (B["al"] | B["emilim_al"]).to_numpy(bool) if B is not None else np.zeros(len(h), bool)
    A["b_sat"] = (B["sat"] | B["emilim_sat"]).to_numpy(bool) if B is not None else np.zeros(len(h), bool)
    A["tk"] = B["tk"].to_numpy(float) if B is not None else np.full(len(h), np.nan)
    A["bw_q"] = G["BB_GEN"].rolling(120, min_periods=60).quantile(0.2).shift().to_numpy(float)
    A["idx"] = h.index
    return A


def ayna(A, yon):
    """yon=-1 için fiyatları ters çevirir: SAT kurulumu = aynalanmış serideki AL kurulumu."""
    if yon == 1: return A
    M = dict(A)
    M["Open"], M["Close"] = -A["Open"], -A["Close"]
    M["High"], M["Low"] = -A["Low"], -A["High"]
    for k in ("EMA20", "EMA50", "SMA200", "BB_ORTA", "ST"): M[k] = -A[k]
    M["BB_UST"], M["BB_ALT"] = -A["BB_ALT"], -A["BB_UST"]
    M["DC_UST"], M["DC_ALT"] = -A["DC_ALT"], -A["DC_UST"]
    M["ST_YON"] = -A["ST_YON"]; M["RSI"] = 100 - A["RSI"]
    M["b_al"], M["b_sat"] = A["b_sat"], A["b_al"]
    M["tk"] = 1 - A["tk"]
    if "WT1" in A:
        M["WT1"], M["WT2"] = -A["WT1"], -A["WT2"]; M["SRSI_K"], M["SRSI_D"] = 100 - A["SRSI_K"], 100 - A["SRSI_D"]
    return M


def tetikler(M, ek=None):
    """Aynalanmış (veya AL) dizilerde kurulum maskeleri ve ham stoplar: {kod: (maske, stop)}.
    ek: eklenecek Aşama 7 kurulumları (kümesi); None ise yalnız temel kurulumlar."""
    O, H, L, C = M["Open"], M["High"], M["Low"], M["Close"]; at = M["ATR"]; n = len(C)
    rng = np.where(H - L > 0, H - L, np.nan)
    clv = (C - L) / rng; alt_f = (np.minimum(O, C) - L) / rng
    hv = lambda x: (M["vk"] >= x) if M["hacim_var"] else np.ones(n, bool)
    pC, pH = _kaydir(C), _kaydir(H)
    with np.errstate(invalid="ignore"):
        out = {}
        m = (C > M["DC_UST"]) & (pC <= _kaydir(M["DC_UST"])) & hv(1.5) & (clv >= 0.6) & (C > M["EMA50"])
        out["KIRILIM"] = (m, M["DC_UST"] - 0.75 * at)
        s200 = M["SMA200"]
        trend = (M["EMA20"] > M["EMA50"]) & ((M["EMA50"] > s200) | np.isnan(s200)) & (M["EMA50"] > _kaydir(M["EMA50"], 5))
        dokun = np.fmin(L, _kaydir(L)) <= M["EMA20"] + 0.3 * at
        m = trend & dokun & (C > M["EMA20"]) & (C > O) & (C > pH) & (M["RSI"] >= 40) & (M["RSI"] <= 65)
        out["GERI"] = (m, _rmin(L, 4) - 0.3 * at)
        m = (_kaydir(M["BB_GEN"]) <= _kaydir(M["bw_q"])) & (C > M["BB_UST"]) & (pC <= _kaydir(M["BB_UST"])) & hv(1.3)
        out["SIKISMA"] = (m, M["BB_ORTA"] - 0.25 * at)
        onceki = _kaydir(pd.Series(L).rolling(20, min_periods=10).min().to_numpy())
        m = (L < onceki) & (C > onceki) & (alt_f >= 0.45) & (clv >= 0.55) & hv(1.2)
        out["AVI"] = (m, L - 0.2 * at)
        m = (M["ST_YON"] > 0) & (_kaydir(M["ST_YON"]) < 0) & (M["ADX"] >= 20) & (C > M["EMA50"])
        out["ST"] = (m, M["ST"] - 0.2 * at)
        # Uyumsuzluklu dönüş (döngü; yalnızca onay mumu adaylarında)
        m = np.zeros(n, bool); st = np.full(n, np.nan); R = M["RSI"]
        aday = np.flatnonzero((C > O) & (C > pH) & (R < 55))
        for t in aday:
            if t < 50: continue
            i1 = t - 6 + int(np.argmin(L[t - 6:t]))
            if L[i1] > np.min(L[i1:t + 1]) + 1e-12: continue
            w0 = L[t - 45:t - 10]
            if len(w0) < 10: continue
            i0 = t - 45 + int(np.argmin(w0))
            if L[i1] < L[i0] and R[i1] > R[i0] + 3 and R[i0] < 35:
                m[t] = True; st[t] = L[i1] - 0.3 * at[t]
        out["UYUMSUZ"] = (m, st)
    if ek:
        import teknik_ek as TE
        sal = salinimlar(H, L)
        if "OB" in ek: out["OB"] = TE.ob_tetik(M, sal)
        if "BREAKER" in ek: out["BREAKER"] = TE.breaker_tetik(M, sal)
        if "HARM" in ek: out["HARM"] = TE.harmonik_tetik(M)[:2]
        if "VCP" in ek: out["VCP"] = TE.vcp_tetik(M)
        if "MOMENTUM" in ek: out["MOMENTUM"] = TE.momentum_tetik(M)
        if "EP" in ek: out["EP"] = TE.ep_tetik(M)
        if {"WT", "WTT", "STOCH"} & set(ek) and "WT1" in M:   # Aşama 17: WaveTrend / Stokastik RSI kurulumları
            w1, w2, k_, d_ = M["WT1"], M["WT2"], M["SRSI_K"], M["SRSI_D"]
            wt_al = (w1 > w2) & (_kaydir(w1) <= _kaydir(w2)); st_al = (k_ > d_) & (_kaydir(k_) <= _kaydir(d_))
            trend = M["EMA20"] > M["EMA50"]; dip5 = _rmin(L, 5) - 0.3 * at
            if "WT" in ek: out["WT"] = (wt_al & (w1 < -53) & (C > O), dip5)
            if "WTT" in ek: out["WTT"] = (wt_al & (w1 < 0) & trend & (C > M["EMA50"]), dip5)
            if "STOCH" in ek: out["STOCH"] = (st_al & (k_ < 20) & trend & (C > M["EMA50"]), dip5)
    # tekrarları ayıkla (son 3 mumda aynı kurulum varsa yeni sayma), risk aralığı 1–3,5 ATR
    for k, (m, stop) in out.items():
        m = np.nan_to_num(m.astype(float)).astype(bool)
        once = pd.Series(m).rolling(3, min_periods=1).max().shift().fillna(0).to_numpy(bool)
        m = m & ~once
        risk = C - stop
        stop = np.where(risk < at, C - at, stop)
        m = m & np.isfinite(stop) & (C - stop <= 3.5 * at) & np.isfinite(at) & (at > 0)
        out[k] = (m, stop)
    return out


# ------------------------------------------------------------------ geçmiş testi
def simule(H, L, C, t, giris, stop, rler, maks, O=None):
    """AL yönlü (aynalanmış) simülasyon. Aynı mumda stop ve hedef görülürse stop varsayılır (temkinli).
    Fiyat stopun altında açılırsa (boşluk) çıkış açılış fiyatından yapılır — gerçekçi kayıp.
    Döner (R, aşama, sebep) ya da ufuk tamamlanmadıysa None."""
    risk = giris - stop
    if risk <= 0: return None
    hed = [giris + r * risk for r in rler]
    R, kalan, asama, s = 0.0, 1.0, 0, stop
    n = len(C); son = min(t + maks, n - 1)
    for j in range(t + 1, son + 1):
        if L[j] <= s:
            cikis = min(s, O[j]) if O is not None and O[j] == O[j] else s
            return R + kalan * (cikis - giris) / risk, asama, ("başabaş" if asama else "stop")
        while asama < 3 and H[j] >= hed[asama]:
            R += AGIRLIK[asama] * rler[asama]; kalan -= AGIRLIK[asama]; asama += 1
            if asama == 1: s = giris
        if asama == 3: return R, 3, "hedef"
    if t + maks > n - 1: return None
    return R + kalan * (C[son] - giris) / risk, asama, "süre"


def _istat(sonuc):
    s = [x for x in sonuc if x]
    if not s: return {"n": 0}
    R = np.array([x[0] for x in s]); a = np.array([x[1] for x in s])
    return {"n": len(s), "p1": float((a >= 1).mean()), "p2": float((a >= 2).mean()), "ort_R": float(R.mean()),
            "kazanc": float((R > 0).mean())}


def gecmis_testi(M, maske, stop, tf, rler=(1.0, 2.0, 3.0), hariç_son=True):
    H, L, C, O = M["High"].tolist(), M["Low"].tolist(), M["Close"].tolist(), M["Open"].tolist()
    n = len(C); bas = max(60, n - GECMIS_BAR)
    idx = [t for t in np.flatnonzero(maske) if t >= bas and (not hariç_son or t < n - 1)]
    return _istat([simule(H, L, C, t, C[t], stop[t], rler, MAKS_BAR[tf], O) for t in idx])


class PiyasaIstatistik:
    """Tüm varlıkların geçmiş olaylarını birleştirir: (kurulum, yön, tf) → 1R/2R/3R merdiveniyle sonuçlar."""
    def __init__(self): self.d = {}
    def ekle(self, anahtar, sonuc): self.d.setdefault(anahtar, []).extend(sonuc)
    def al(self, anahtar): return _istat(self.d.get(anahtar, []))
    def tablo(self):
        return {f"{k[0]}|{k[1]}|{k[2]}": self.al(k) for k in self.d}


def piyasa_olaylari(M, tetik, tf):
    H, L, C, O = M["High"].tolist(), M["Low"].tolist(), M["Close"].tolist(), M["Open"].tolist()
    n = len(C); bas = max(60, n - GECMIS_BAR); out = {}
    for k, (m, stop) in tetik.items():
        idx = [t for t in np.flatnonzero(m) if bas <= t < n - 1]
        out[k] = [simule(H, L, C, t, C[t], stop[t], (1.0, 2.0, 3.0), MAKS_BAR[tf], O) for t in idx]
    return out


# ------------------------------------------------------------------ formasyon kırılımları (canlı + örneklemli geçmiş)
_FORM_DISLA = ("dönem", "1 yıllık")
_TAZE = ("TEYİT", "KIRILIM")


def _form_kirilimlari(h, G, atr_k, tf="G"):
    piv = T.salinimlar(h, G, atr_k)
    form, _ = T.grafik_formasyonlari(h, G, piv, tf)
    return [f for f in form if any(x in f["durum"] for x in _TAZE) and not any(x in f["ad"] for x in _FORM_DISLA)], piv


def form_tetik(a, tf):
    """Son mumda TAZE gerçekleşen formasyon kırılımları (bir önceki mumda yoktu)."""
    h, G = a["h"], a["G"]
    if len(h) < 60: return []
    k = T.AYAR[tf]["atr_k"]
    simdi, _ = _form_kirilimlari(h, G, k, tf)
    if not simdi: return []
    once, _ = _form_kirilimlari(h.iloc[:-1], G.iloc[:-1], k, tf)
    eski = {(f["ad"], f["yon"]) for f in once}
    return [f for f in simdi if (f["ad"], f["yon"]) not in eski and f["yon"] != 0]


def form_gecmisi(a, tf, yon, rler, adim=2, pencere=400):
    """Formasyon kırılımlarının bu varlıktaki geçmişi (yalnızca o güne kadarki veriyle, örneklemli)."""
    h, G = a["h"], a["G"]; n = len(h); k = T.AYAR[tf]["atr_k"]
    H, L, C = h["High"].to_numpy(float), h["Low"].to_numpy(float), h["Close"].to_numpy(float)
    O = h["Open"].to_numpy(float); at = G["ATR"].to_numpy(float)
    if yon == -1: H, L, C, O = -L, -H, -C, -O
    once = set(); sonuc = []
    for t in range(max(80, n - pencere), n - 1, adim):
        try: fl, piv = _form_kirilimlari(h.iloc[:t + 1], G.iloc[:t + 1], k, tf)
        except Exception: continue
        simdi = {(f["ad"], f["yon"]) for f in fl if f["yon"] == yon}
        yeni = simdi - once; once = simdi
        if not yeni: continue
        st = _form_stop(piv[:-1], yon, C[t] * (1 if yon == 1 else -1), at[t])
        if st is None: continue
        sonuc.append(simule(H.tolist(), L.tolist(), C.tolist(), t, C[t], st * (1 if yon == 1 else -1), rler, MAKS_BAR[tf], O.tolist()))
    return _istat(sonuc)


def _form_stop(piv, yon, fiyat, at):
    """Formasyon için yapısal stop: son onaylı karşı salınım ± 0,3 ATR; 1–3,5 ATR aralığına sığdırılır."""
    sal = [p for p in piv if p[2] == -yon]
    if not sal or not np.isfinite(at) or at <= 0: return None
    st = sal[-1][1] - yon * 0.3 * at
    risk = (fiyat - st) * yon
    if risk < at: st = fiyat - yon * at
    if (fiyat - st) * yon > 3.5 * at: st = fiyat - yon * 3.0 * at
    return st


# ------------------------------------------------------------------ hedefler
def hedef_adaylari(a, yon, giris, at):
    h = a["h"]; out = []
    def ek(p, et, tur):
        if p is not None and np.isfinite(p) and (p - giris) * yon > 0: out.append((float(p), et, tur))
    for p, n_ in (a["sr"]["direnc"] if yon == 1 else a["sr"]["destek"]):
        ek(p - yon * 0.1 * at, f"{'direnç' if yon == 1 else 'destek'} ({n_} temas)", "sr")
    C = h["Close"].to_numpy(float); n = len(C)
    for i, p, tip in a["piv"][:-1]:
        # yalnızca son ~250 mumdaki ve sonradan kapanışla aşılmamış (hâlâ geçerli) salınımlar
        if tip == yon and i >= n - 250 and i + 1 < n and ((C[i + 1:].max() < p) if yon == 1 else (C[i + 1:].min() > p)):
            ek(p - yon * 0.1 * at, f"önceki {'tepe' if yon == 1 else 'dip'} ({h.index[i]:%d.%m.%Y})", "sr")
    f = a.get("fib")
    if f:
        for r, p in f["seviye"].items():
            if 0 < r < 1: ek(p, f"Fib %{r * 100:.1f}".replace(".", ",").replace(",0", ""), "fib")
        for r, p in f["uzanti"].items(): ek(p, f"Fib uzantı %{r * 100:.1f}".replace(".", ","), "fib")
    if a["tf"] in ("4S", "G"):
        for k in ("R1", "R2", "R3") if yon == 1 else ("S1", "S2", "S3"):
            ek(a["pivot"]["Klasik"][k], f"pivot {k}", "pivot")
    yil = {"G": 365 if (pd.DatetimeIndex(h.index[-30:]).dayofweek >= 5).sum() > 4 else 252, "H": 52, "A": 12}.get(a["tf"])
    if yil and len(h) > yil:
        ek(float(h["High"].iloc[-yil:].max()) if yon == 1 else float(h["Low"].iloc[-yil:].min()),
           "1 yıllık zirve" if yon == 1 else "1 yıllık dip", "sr")
    return sorted(out, key=lambda x: (x[0] - giris) * yon)


def plan_kur(a, kod_k, yon, stop, olcu=None):
    """İşlem planı: giriş bölgesi, stop, 3 hedef (yapısal seviyeler; yoksa R hedefi), engeller."""
    h, G = a["h"], a["G"]
    giris = float(h["Close"].iloc[-1]); at = float(G["ATR"].iloc[-1]); risk = (giris - stop) * yon
    if not (risk > 0 and np.isfinite(risk)): return None
    ad = [(p, et, tur, (p - giris) * yon / risk) for p, et, tur in hedef_adaylari(a, yon, giris, at)]
    if olcu is not None and np.isfinite(olcu):
        d = (olcu - giris) * yon / risk
        if d > 0: ad.append((float(olcu), "formasyonun ölçtüğü hedef", "olcu", d))
    ad.sort(key=lambda x: x[3])
    engel = next((x for x in ad if x[2] == "sr" and 0.25 < x[3] < 0.9), None)
    def sec(lo, hi, tercih=None):
        if tercih:
            x = next((x for x in ad if x[2] == tercih and lo <= x[3] <= hi), None)
            if x: return x
        return next((x for x in ad if lo <= x[3] <= hi), None)
    def sentetik(r): return (giris + yon * r * risk, f"{rr(r)} hedefi", "R", r)
    h1 = sec(1.0, 2.2) or sentetik(1.5)
    h2 = (sec(max(h1[3] + 0.5, 1.8), 6.0, "olcu") if olcu else None) or sec(max(h1[3] + 0.5, 2.0), 4.5) or sentetik(max(h1[3] + 1.0, 2.5))
    h3 = sec(max(h2[3] + 0.6, 3.0), 7.0) or sentetik(max(h2[3] + 1.0, 3.5))
    # giriş bölgesi
    seviye = {"KIRILIM": a["G"]["DC_UST" if yon == 1 else "DC_ALT"].iloc[-1],
              "SIKISMA": a["G"]["BB_UST" if yon == 1 else "BB_ALT"].iloc[-1]}.get(kod_k)
    if seviye is not None and np.isfinite(seviye) and 0 < (giris - seviye) * yon <= 1.5 * at:
        bolge = sorted([float(seviye), giris])
    else:
        bolge = sorted([giris - yon * 0.3 * at, giris + yon * 0.1 * at])
    uzak = seviye is not None and np.isfinite(seviye) and (giris - seviye) * yon > 1.5 * at
    return {"giris": giris, "bolge": [float(x) for x in bolge], "stop": float(stop), "risk": float(risk), "atr": at,
            "hedef": [{"fiyat": float(x[0]), "etiket": x[1], "r": float(x[3])} for x in (h1, h2, h3)],
            "engel": {"fiyat": float(engel[0]), "etiket": engel[1], "r": float(engel[3])} if engel else None,
            "uzak": bool(uzak), "seviye": float(seviye) if seviye is not None and np.isfinite(seviye) else None}


# ------------------------------------------------------------------ ana tarama
def _blend(varlik, piyasa, alan="p1"):
    n = varlik.get("n", 0); pm = piyasa.get(alan) if piyasa.get("n", 0) >= 20 else 0.5
    if pm is None: pm = 0.5
    return ((varlik.get(alan) or 0) * n + pm * PIYASA_ONCEL) / (n + PIYASA_ONCEL)


def hafif(h, tf):
    """Ön tarama için yalnızca göstergeler (tam teknik analiz sadece kurulum bulunan varlıklarda yapılır)."""
    return {"h": h, "G": T.gostergeler(h), "tf": tf}


_FMODEL = {}


def _fmodel():
    """Aşama 17 araştırmasının çıktısı (firsat_model.json): piyasa|tf → yön başına puan modeli + sınamayı geçen WT / WTT / STOCH kurulumları."""
    if not _FMODEL:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "firsat_model.json")
        try: _FMODEL.update(json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"_bos": True})
        except Exception: _FMODEL["_bos"] = True
    return _FMODEL


def puan_modeli(piyasa, tf):
    return (_fmodel().get(f"{piyasa}|{tf}") or {}).get("model")


def ek_kurulumlar(piyasa, tf, yon):
    k = {k for k, y in EK_KURULUM.get((piyasa, tf), set()) if y == yon}
    m = _fmodel().get(f"{piyasa}|{tf}") or {}
    k |= set(m.get("yeni_kurulum" if yon == 1 else "yeni_kurulum_sat") or [])
    v2 = fabrika(piyasa, tf, yon)
    if v2: k |= {s["kurulum"] for s in v2["secim"]} & {"OB", "BREAKER", "HARM", "VCP", "MOMENTUM", "EP", "WT", "WTT", "STOCH"}
    return k


def fabrika(piyasa, tf, yon):
    """Aşama 18 strateji fabrikası: bu piyasa / zaman dilimi / yön ileri yürüyen sınamayı geçtiyse {secim, model} (yoksa None)."""
    v2 = (_fmodel().get(f"{piyasa}|{tf}") or {}).get("v2")
    if not v2 or str(yon) not in (v2.get("aktif_yonler") or []): return None
    return {"secim": [s for s in v2["secim"] if s["yon"] == yon], "model": (v2.get("model") or {}).get(str(yon)) or {}}


def bayrak(oz, f):
    """Fabrika filtreleri (firsat_fabrika.bayraklar ile aynı) — model_ozellik çıktısından."""
    if f == "rejim_uyum": return oz["rejim"] > 0
    if f == "rejim_ters_degil": return oz["rejim"] >= 0
    if f == "ust_uyum": return oz["ust"] > 0
    if f == "adx20": return oz["adx"] >= 20
    if f == "rsi_orta": return 40 <= oz["rsi"] <= 65
    if f == "e20_yakin": return oz["e20_atr"] <= 2
    if f == "erken": return oz.get("dip_atr", 0) <= 1.5
    if f == "gec_degil": return oz.get("dip_atr", 0) <= 3.0
    return oz.get(f, 0) > 0.5


UST_KURAL = {"4S": "D", "G": "W-FRI", "H": "ME"}


def ust_trend(d, tf):
    """Üst zaman diliminin TAMAMLANMIŞ son mumunda trend: +1 (kapanış > EMA20 > EMA50), −1 (tersi), 0 (arastirma17 ile aynı)."""
    k = UST_KURAL.get(tf)
    if not k: return np.zeros(len(d))
    agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last"}
    u = d[list(agg)].resample(k).agg(agg).dropna()
    c = u["Close"]; e20, e50 = c.ewm(span=20, adjust=False).mean(), c.ewm(span=50, adjust=False).mean()
    tr_ = pd.Series(np.where((c > e20) & (e20 > e50), 1, np.where((c < e20) & (e20 < e50), -1, 0)), index=u.index).shift(1)
    return tr_.reindex(d.index, method="ffill").fillna(0).to_numpy()


def srwt(M, t):
    """Kullanıcı gözlemi: Stok. RSI K'nin D'yi yukarı kesmesinden 1-2 mum sonra WaveTrend'in de yukarı kesmesi (son 2 mum içinde).
    Aynalanmış dizilerde (SAT) aynı tanım aşağı yönü verir."""
    if not all(x in M for x in ("WT1", "WT2", "SRSI_K", "SRSI_D")) or t < 4: return 0.0
    w1, w2, k_, d_ = M["WT1"], M["WT2"], M["SRSI_K"], M["SRSI_D"]
    xu = lambda a, b, j: a[j - 1] <= b[j - 1] and a[j] > b[j]
    for j in (t, t - 1):
        if xu(w1, w2, j) and (xu(k_, d_, j - 1) or xu(k_, d_, j - 2)): return 1.0
    return 0.0


def model_ozellik(M, t, stop, sal, rj, ut, yon, kume):
    """arastirma17.ozellik ile birebir aynı (aynalanmış dizilerde)."""
    C, at = M["Close"], M["ATR"]
    oz = pa_ozellik(M, stop, t, sal)
    e50, s200 = M["EMA50"][t], M["SMA200"][t]
    w1, w2, k_, d_ = (M[x][t] if x in M else np.nan for x in ("WT1", "WT2", "SRSI_K", "SRSI_D"))
    vk = M["vk"][t]; rv = M["rvol"][t]
    return {"rsi": float(M["RSI"][t]), "adx": float(M["ADX"][t]), "vk": float(np.clip(vk, 0, 5)) if np.isfinite(vk) else 1.0,
            "rvol15": float(np.isfinite(rv) and rv >= 1.5),
            "trend_uyum": float(C[t] > e50 and (not np.isfinite(s200) or e50 > s200)),
            "e20_atr": float(np.clip((C[t] - M["EMA20"][t]) / at[t], -3, 6)), "risk_atr": float(np.clip((C[t] - stop) / at[t], 0, 4)),
            "rejim": float(rj or 0), "ust": float(ut * yon), "yapi": float(oz["yapi"]), "mum": float(oz["mum"]), "oda": float(oz["oda"]),
            "kume": float(kume), "wt1": float(np.clip(w1, -100, 100) / 100) if np.isfinite(w1) else 0.0, "wt_yukari": float(w1 > w2),
            "wt_os": float(w1 < -53), "wt_ob": float(w1 > 53), "srk": float(k_ / 100) if np.isfinite(k_) else 0.5,
            "st_yukari": float(k_ > d_), "st_dusuk": float(k_ < 20), "st_yuksek": float(k_ > 80), "srwt": srwt(M, t),
            "dip_atr": float(np.clip((C[t] - np.min(M["Low"][max(0, t - 19):t + 1])) / at[t], 0, 10)) if at[t] > 0 else 0.0}


def model_puan(oz, kurulum, Mm):
    """Ridge tahmini → geçmiş dağılımdaki yüzdelik (0-100)."""
    w, ol, q = Mm["agirlik"], Mm["olcek"], Mm["dagilim"]
    x = dict(oz); x.update({k: float(k == "k_" + kurulum) for k in w if k.startswith("k_")})
    z = w["sabit"] + sum(v * (x.get(k, 0.0) - ol["ort"].get(k, 0.0)) / (ol["sd"].get(k, 1.0) or 1.0) for k, v in w.items() if k != "sabit")
    if z > q[-1]: p = min(100.0, 95 + (z - q[-1]) / max(1e-9, q[-1] - q[-2]) * 20)
    elif z < q[0]: p = max(0.0, 5 - (q[0] - z) / max(1e-9, q[1] - q[0]) * 20)
    else: p = float(np.interp(z, q, [5, 25, 50, 75, 95]))
    return round(p, 1), round(float(z), 3)


def _yuzde(z, q):
    if z > q[-1]: return min(100.0, 95 + (z - q[-1]) / max(1e-9, q[-1] - q[-2]) * 20)
    if z < q[0]: return max(0.0, 5 - (q[0] - z) / max(1e-9, q[1] - q[0]) * 20)
    return float(np.interp(z, q, [5, 25, 50, 75, 95]))


MODEL_MIN_PUAN = 65   # kullanıcı kararı: model puanıyla fırsat sayılması için en az 65


def varlik_tara(v, tf, yonler, pist, olay_topla=True, piyasa=None):
    """Tek varlık, tek zaman dilimi. v: {kod, ad, para, a (tf_analiz ya da hafif), ust | ust_fn, rs, ...}.
    Son mumdaki taze kurulumları döndürür; ayrıca piyasa istatistiğine geçmiş olayları ekler."""
    a = v["a"]
    if a is None or len(a["h"]) < 80: return []
    A = diziler(a["h"], a["G"]); n = len(A["Close"]); son = n - 1
    bulunan = []
    for yon in yonler:
        M = ayna(A, yon); tet = tetikler(M, ek=ek_kurulumlar(piyasa, tf, yon) or None)
        for q in qd_kurulumlar(piyasa, tf, yon):
            tet[f"QD:{q['ad']}"] = qd_tetik(a["h"], M, q, yon)
        if olay_topla:
            for k, s in piyasa_olaylari(M, tet, tf).items(): pist.ekle((k, yon, tf), s)
        for k, (m, stop) in tet.items():
            if m[son]:
                b_ = {"kod_k": k, "yon": yon, "stop": float(stop[son]) * yon, "M": M, "tet": (m, stop)}
                if k == "HARM":
                    import teknik_ek as TE
                    b_["desen"] = TE.DESEN_AD.get(TE.harmonik_tetik(M)[2][son], "")
                bulunan.append(b_)
    # formasyon kırılımları
    try:
        for f in form_tetik(a, tf):
            if f["yon"] not in yonler: continue
            piv = a.get("piv") or T.salinimlar(a["h"], a["G"], T.AYAR[tf]["atr_k"])
            st = _form_stop(piv[:-1], f["yon"], float(a["h"]["Close"].iloc[-1]), float(a["G"]["ATR"].iloc[-1]))
            if st is not None: bulunan.append({"kod_k": "FORM", "yon": f["yon"], "stop": st, "form": f})
    except Exception:
        pass
    return bulunan


def degerlendir(v, tf, bulunan, pist, piyasa, baglam=None):
    """Aynı varlıktaki kurulumları yön bazında birleştirir, plan kurar, geçmişi test eder, puanlar."""
    a = v["a"]; out = []
    for yon in (1, -1):
        ks = [b for b in bulunan if b["yon"] == yon]
        if not ks: continue
        # en sıkı (en yakın) geçerli stop yerine en anlamlı kurulumun stopu: kaliteye göre sırala
        ks.sort(key=lambda b: -KALITE[b["kod_k"]])
        ana = ks[0]; form = next((b["form"] for b in ks if b["kod_k"] == "FORM"), None)
        # Aşama 2 teyitleri (piyasa yönü, yapı, mum, oda, toplu sinyal)
        flt = FILTRE.get((piyasa, tf), {})
        Mt = ana.get("M") or ayna(diziler(a["h"], a["G"]), yon); son = len(Mt["Close"]) - 1
        pa = pa_ozellik(Mt, ana["stop"] * yon, son)
        rj = baglam.get("rejim") if baglam else None
        rj_yon = None if rj is None else rj * yon
        kume_ok = (baglam or {}).get("kume", {}).get(yon, 0) <= KUME_ORAN
        eleme = []
        FB = fabrika(piyasa, tf, yon)
        if FB:   # fabrika etkin: teyit filtrelerini fabrikanın seçtiği birleşimler belirler (eski Aşama 2 filtreleri yerine)
            flt = {}
            try:
                oz_f = model_ozellik(Mt, son, ana["stop"] * yon, salinimlar(Mt["High"], Mt["Low"]), rj_yon, ust_trend(a["h"], tf)[-1], yon, kume_ok)
                kodlar = {b["kod_k"] for b in ks}
                uyan = [x for x in FB["secim"] if x["kurulum"] in kodlar and all(bayrak(oz_f, f_) for f_ in x["filtre"])]
            except Exception:
                uyan = []
            if not uyan:
                if baglam is not None: baglam.setdefault("elenen", []).append((v["kod"], yon, ana["kod_k"], ["fabrika seçimine uymuyor"]))
                continue
            ana = next((b for b in ks if b["kod_k"] == uyan[0]["kurulum"]), ana)
        if "rejim" in flt and rj_yon is not None and rj_yon < flt["rejim"]: eleme.append("piyasa yönü ters")
        for k_ in ("yapi", "mum", "oda"):
            if flt.get(k_) and not pa[k_]: eleme.append(k_)
        if flt.get("kume") and not kume_ok: eleme.append("toplu sinyal")
        if not eleme and ana["kod_k"] == "FORM" and tf == "G":
            # öğrenen katman (ogrenen_katman.py): formasyon kırılımının artıda kapanma olasılığı; süzgeç yalnız görülmemiş dönemde
            # işe yaradıysa açık. Formasyon kuralları değişmez, yalnız düşük olasılıklı kırılım gönderilmez.
            try:
                import ogrenen_katman as OK
                OM = ((OK.model_al().get("formasyon") or {}).get(piyasa) or {})
                if OM.get("acik") and OM.get("sizintisiz"):   # 12.12.2026: sızıntılı (etiketi hemen öğrenen) eğitimden gelen süzgeç kullanılmaz
                    oz_o = model_ozellik(Mt, son, ana["stop"] * yon, salinimlar(Mt["High"], Mt["Low"]), rj_yon or 0, ust_trend(a["h"], tf)[-1], yon, kume_ok)
                    po = OK.olasilik(OM, oz_o, (form or {}).get("ad", ""), yon)
                    if po < OM["esik"]: eleme.append(f"öğrenen katman: olasılık {po:.2f} < {OM['esik']:.2f}")
            except Exception:
                pass
        if eleme:
            if baglam is not None: baglam.setdefault("elenen", []).append((v["kod"], yon, ana["kod_k"], eleme))
            continue
        p = plan_kur(a, ana["kod_k"], yon, ana["stop"], form.get("hedef") if form else None)
        if not p or p["risk"] / p["giris"] > MAKS_RISK[tf]: continue   # stop çok uzak: bu zaman dilimi için makul değil
        rler = tuple(round(x["r"], 2) for x in p["hedef"])
        zm = None
        try:   # Zaman Makinesi: varlığın kendi mumlarından 10.000 senaryo (H1 hedefine karşı stop)
            import zaman_makinesi as ZM
            hh = a["h"]
            zm = ZM.calistir(hh["Open"].to_numpy(), hh["High"].to_numpy(), hh["Low"].to_numpy(), hh["Close"].to_numpy(),
                             float(p["giris"]), float(p["stop"]), float(p["hedef"][0]["fiyat"]), yon, MAKS_BAR[tf])
            if zm: zm["birim"] = {"4S": "mum (4 saat)", "G": "gün", "H": "hafta", "A": "ay"}.get(tf, "mum"); zm["hedef_ad"] = "H1"
        except Exception:
            zm = None
        # geçmiş: bu varlıkta aynı kurulum, bu planın R hedefleriyle
        if ana["kod_k"] == "FORM":
            try: vt = form_gecmisi(a, tf, yon, rler)
            except Exception: vt = {"n": 0}
        else:
            M = ana["M"]; m, st = ana["tet"]
            vt = gecmis_testi(M, m, st, tf, rler)
        pm = pist.al((ana["kod_k"], yon, tf)) if ana["kod_k"] != "FORM" else {"n": 0}
        p1 = _blend(vt, pm, "p1"); ortR = _blend(vt, pm, "ort_R") if (vt.get("n") or pm.get("n", 0) >= 20) else 0.0
        # Kalite kapısı: geçmişte (bu varlık + piyasa geneli harmanı) ortalama sonucu pozitif olmayan kurulum gönderilmez.
        if ortR <= BEKLENEN_R_MIN: continue
        # teyitler
        G = a["G"]; c = p["giris"]; at = p["atr"]
        if "ust" not in v and v.get("ust_fn"):
            try: v["ust"] = v["ust_fn"]()
            except Exception: v["ust"] = None
        ust = v.get("ust"); ust_puan = ust["puan"] if ust else None
        if ust_puan is not None:
            ters = (ust_puan < 35) if yon == 1 else (ust_puan > 65)
            if ters and ana["kod_k"] not in DONUS: continue
        else:
            ters = False
        rsi = float(G["RSI"].iloc[-1]); adx = float(G["ADX"].iloc[-1]); vk = float(ana["M"]["vk"][-1]) if "M" in ana else float(diziler(a["h"], G)["vk"][-1])
        bal, bal_oz = a.get("balina") or [], a.get("balina_ozet") or {}
        bal_yon = sum(x[1] for x in bal)
        e50, s200 = float(G["EMA50"].iloc[-1]), float(G["SMA200"].iloc[-1]) if np.isfinite(G["SMA200"].iloc[-1]) else None
        trend_uyum = (c - e50) * yon > 0 and (s200 is None or (e50 - s200) * yon > 0)
        # puan
        s_bt = float(np.clip((p1 - 0.35) / 0.35, 0, 1)) * 15 + float(np.clip(ortR / 0.40, 0, 1)) * 15
        s_mtf = (float(np.clip(((ust_puan - 40) if yon == 1 else (60 - ust_puan)) / 35, 0, 1)) * 20) if ust_puan is not None else 10
        s_tf = float(np.clip(((a["puan"] - 45) if yon == 1 else (55 - a["puan"])) / 35, 0, 1)) * 10
        s_hb = (float(np.clip((vk - 1) / 2, 0, 1)) * 8 if np.isfinite(vk) else 4) + (7 if bal_yon * yon > 0 else -7 if bal_yon * yon < 0 else 0)
        s_tr = (5 if trend_uyum else 0) + (5 if adx >= 20 else 2 if adx >= 15 else 0)
        s_k = KALITE[ana["kod_k"]] + min(5, 3 * (len(ks) - 1))
        riskler, ceza = [], 0
        if (rsi >= 75 and yon == 1) or (rsi <= 25 and yon == -1):
            riskler.append(f"RSI {rsi:.0f}: kısa vadede {'aşırı alım' if yon == 1 else 'aşırı satım'} bölgesinde"); ceza += 8
        if p["engel"]:
            riskler.append(f"{fy(p['engel']['fiyat'])} seviyesinde {p['engel']['etiket']} H1'den önce engel ({rr(p['engel']['r'])})"); ceza += 10
        uzak_e20 = (c - float(G["EMA20"].iloc[-1])) * yon / at
        if uzak_e20 > 3: riskler.append(f"Fiyat EMA20'den {uzak_e20:.1f} ATR uzaklaşmış; geri çekilme riski".replace(".", ",")); ceza += 5
        if p["uzak"]: riskler.append(f"Fiyat kırılım seviyesinden ({fy(p['seviye'])}) uzaklaştı; bu bölgeye geri çekilmede giriş daha iyi risk/ödül sağlar")
        if bal_yon * yon < 0: riskler.append("Balina izleri ters yönde")
        if ters: riskler.append(f"Üst zaman dilimi ({T.TF_AD[UST_TF[tf]].lower()}) ters yönde: karşı trend işlem, pozisyon küçük tutulmalı")
        if vt.get("n", 0) and vt.get("ort_R", 0) < 0: riskler.append(f"Bu varlıkta bu kurulumun geçmiş ortalaması negatif ({rrs(vt['ort_R'])})"); ceza += 6
        puan = float(np.clip(s_bt + s_mtf + s_tf + s_hb + s_tr + s_k - ceza, 0, 100))
        puan_kural, puan_kaynak, tah_R = puan, "kural", None
        Mm = (puan_modeli(piyasa, tf) or {}).get(str(yon)) or {}
        v2z = None
        if FB:   # fabrika etkin: v2 puan modeli geçerliyse o, değilse kural puanı (v1 modeli bu dağılım için kurulmadı)
            Mm = FB["model"] if (FB["model"] or {}).get("gecerli") else {}
            if Mm:
                try:
                    puan, tah_R = model_puan(oz_f, ana["kod_k"], Mm); puan_kaynak = "model"
                    v2z = {"z": tah_R, "tur": Mm.get("tur"), "q": Mm["dagilim"], "qr": Mm.get("dagilim_goreli")}
                except Exception:
                    puan, puan_kaynak = puan_kural, "kural"
                Mm = {}
        if Mm.get("gecerli") and ana["kod_k"] != "FORM":   # Aşama 17: veriye dayalı puan (Stokastik RSI + WaveTrend dahil)
            try:
                st_m = ana["stop"] * yon
                ut = ust_trend(a["h"], tf)[-1]
                oz_m = model_ozellik(Mt, son, st_m, salinimlar(Mt["High"], Mt["Low"]), rj_yon, ut, yon, kume_ok)
                puan, tah_R = model_puan(oz_m, ana["kod_k"], Mm); puan_kaynak = "model"
            except Exception:
                puan, puan_kaynak = puan_kural, "kural"
        teyit = []
        if ust_puan is not None:
            teyit.append((f"{T.TF_AD[UST_TF[tf]]} {T.puan_etiket(ust_puan)} ({ust_puan:.0f})", (ust_puan >= 50) == (yon == 1)))
        teyit.append((f"{T.TF_AD[tf]} puanı {a['puan']:.0f}", (a["puan"] >= 50) == (yon == 1)))
        if np.isfinite(vk): teyit.append((f"Hacim {vk:.1f}x".replace(".", ","), vk >= 1.5))
        teyit.append((f"RSI {rsi:.0f}", (50 <= rsi < 75) if yon == 1 else (25 < rsi <= 50)))
        teyit.append((f"ADX {adx:.0f}", adx >= 20))
        if trend_uyum: teyit.append(("EMA50/SMA200 trend uyumlu", True))
        if rj_yon is not None:
            teyit.append((f"{'BTC' if piyasa == 'kripto' else 'BIST 100' if piyasa == 'bist' else 'S&P 500' if piyasa == 'abd' else 'Endeks'} yönü "
                          f"{'uyumlu' if rj_yon > 0 else 'kararsız' if rj_yon == 0 else 'ters'}", rj_yon > 0))
        teyit.append(("Yapı: yükselen dip" if yon == 1 else "Yapı: alçalan tepe", pa["yapi"]))
        teyit.append(("Mum teyidi", pa["mum"]))
        teyit.append(("H1'e yer var", pa["oda"] and not p.get("engel")))
        if (baglam or {}).get("kume"): teyit.append(("Toplu sinyal değil", kume_ok))
        if v.get("rs") is not None: teyit.append((f"RS {v['rs']:.0f}", (v["rs"] >= 60) if yon == 1 else (v["rs"] <= 40)))
        try:   # Aşama 17: Stokastik RSI ve WaveTrend teyitleri (gerçek yönde)
            w1, w2 = float(G["WT1"].iloc[-1]), float(G["WT2"].iloc[-1]); k_, d_ = float(G["SRSI_K"].iloc[-1]), float(G["SRSI_D"].iloc[-1])
            teyit.append((f"WaveTrend {w1:.0f}" + (" yukarı" if w1 > w2 else " aşağı"), (w1 > w2) == (yon == 1)))
            teyit.append((f"Stok. RSI {k_:.0f}" + (" K>D" if k_ > d_ else " K<D"), ((k_ > d_) and k_ < 80) if yon == 1 else ((k_ < d_) and k_ > 20)))
        except Exception:
            pass
        adlar = []
        for b in ks:
            if b["kod_k"] == "FORM": adlar.append(f"{b['form']['ad']} – {DURUM_AD.get(b['form']['durum'].split(' (')[0], 'kırılım')}")
            else: adlar.append(KURULUM[b["kod_k"]][0 if yon == 1 else 1] + (f" ({b['desen']})" if b.get("desen") else ""))
        aciklama = (form["aciklama"] if ana["kod_k"] == "FORM" else KURULUM[ana["kod_k"]][2 if yon == 1 else 3])
        out.append({"kod": v["kod"], "ad": v.get("ad", v["kod"]), "para": v.get("para", ""), "piyasa": piyasa, "tf": tf, "yon": yon,
                    "kurulum": ana["kod_k"], "kurulum_ad": " + ".join(dict.fromkeys(adlar)), "aciklama": aciklama,
                    "plan": p, "puan": round(puan, 1), "puan_kural": round(puan_kural, 1), "puan_kaynak": puan_kaynak, "tah_R": tah_R, "zm": zm, "_v2z": v2z, "fabrika": bool(FB), "gecmis": vt, "piyasa_gecmis": pm, "p1_harman": p1, "beklenen_R": ortR,
                    "teyit": teyit, "risk": riskler, "balina": [(x[0], x[1], x[2]) for x in bal], "balina_ozet": bal_oz,
                    "ust_puan": ust_puan, "rsi": rsi, "adx": adx, "hacim_k": vk if np.isfinite(vk) else None,
                    "mum": a["tarih"].isoformat() if hasattr(a["tarih"], "isoformat") else str(a["tarih"]),
                    "ekstra": {}})
    return out


def tara(varliklar, tf, piyasa, yonler=(1,), adet=5, min_puan=MIN_PUAN, ilerleme=None, rejim_degeri=None):
    """varliklar: [{kod, ad, para, a, ust, rs}] → (seçilen fırsatlar, tüm adaylar, piyasa istatistiği).
    rejim_degeri: piyasa öncüsünün yönü (+1/0/-1, bkz. rejim()); None ise rejim filtresi uygulanmaz."""
    pist = PiyasaIstatistik(); bulunanlar = []
    for i, v in enumerate(varliklar):
        try:
            b = varlik_tara(v, tf, yonler, pist, piyasa=piyasa)
            if b: bulunanlar.append((v, b))
        except Exception as ex:
            if ilerleme: ilerleme(f"{v.get('kod')}: {str(ex)[:60]}")
    evren = max(1, len(varliklar))
    baglam = {"rejim": rejim_degeri,
              "kume": {y: sum(1 for _, b in bulunanlar if any(x["yon"] == y and x["kod_k"] != "FORM" for x in b)) / evren for y in (1, -1)}}
    adaylar = []
    for v, b in bulunanlar:
        try:
            if "sr" not in v["a"]: v["a"] = T.tf_analiz(v["a"]["h"], tf)   # hafif ön tarama → tam analiz
            adaylar += degerlendir(v, tf, b, pist, piyasa, baglam)
        except Exception as ex:
            if ilerleme: ilerleme(f"{v.get('kod')} değerlendirme: {str(ex)[:60]}")
    if ilerleme and baglam.get("elenen"):
        ilerleme(f"teyit filtresi {len(baglam['elenen'])} kurulumu eledi (rejim {rejim_degeri}, küme "
                 f"AL %{baglam['kume'][1] * 100:.0f} / SAT %{baglam['kume'][-1] * 100:.0f})")
    # Aşama 18: göreli / karışık puan — aynı taramadaki (aynı mum) adayların ortancasına göre
    for y in (1, -1):
        L = [x for x in adaylar if x.get("_v2z") and x["yon"] == y]
        if not L: continue
        med = float(np.median([x["_v2z"]["z"] for x in L]))
        for x in L:
            z = x["_v2z"]; pm = _yuzde(z["z"], z["q"]); pg = _yuzde(z["z"] - med, z["qr"]) if z.get("qr") else pm
            x["puan"] = round({"mutlak": pm, "goreli": pg, "karisik": 0.5 * pm + 0.5 * pg}.get(z["tur"], pm), 1)
    for x in adaylar: x.pop("_v2z", None)
    adaylar.sort(key=lambda x: -x["puan"])
    secilen = [x for x in adaylar if x["puan"] >= (max(min_puan, MODEL_MIN_PUAN) if x.get("puan_kaynak") == "model" else min_puan)][:adet]
    return secilen, adaylar, pist


# ------------------------------------------------------------------ açık kurulum takibi
def kayit(f, simdi):
    """Seçilen fırsatı takip kaydına çevirir. Zamanlar mum verisinin saat dilimindedir (kripto UTC, BIST TSİ, emtia UTC)."""
    p = f["plan"]; tf = f["tf"]
    mum = pd.Timestamp(f["mum"])
    # Mum etiketi: 4S/G başlangıç, H/A (pandas W/ME) bitiş günüdür
    kapanis = mum + {"4S": pd.Timedelta(hours=4), "G": pd.Timedelta(days=1), "H": pd.Timedelta(days=1), "A": pd.Timedelta(days=1)}[tf]
    if tf in ("H", "A"): gun = MAKS_BAR[tf] * (7 if tf == "H" else 30.5)
    else: gun = MAKS_BAR[tf] / BAR_GUN.get((f["piyasa"], tf), 1)
    kid = f"{f['piyasa']}-{f['kod']}-{tf}-{'AL' if f['yon'] == 1 else 'SAT'}-{mum:%Y%m%d%H%M}"
    return {"id": kid, "piyasa": f["piyasa"], "kod": f["kod"], "ad": f["ad"], "para": f["para"], "tf": tf, "yon": f["yon"],
            "kurulum": f["kurulum_ad"], "puan": f["puan"], "puan_kaynak": f.get("puan_kaynak", "kural"), "puan_kural": f.get("puan_kural"), "zm": f.get("zm"), "giris": p["giris"], "stop": p["stop"], "stop_ilk": p["stop"],
            "risk": float(p["risk"]), "hedef": [float(x["fiyat"]) for x in p["hedef"]], "r": [float(x["r"]) for x in p["hedef"]],
            "olusma": kapanis.isoformat(), "son_kontrol": kapanis.isoformat(),
            "bitis": (kapanis + pd.Timedelta(days=gun)).isoformat(),
            "acilis_utc": simdi.isoformat(), "durum": "açık", "asama": 0, "R": 0.0, "kalan": 1.0, "son_fiyat": p["giris"]}


def ilerlet(k, bars, simdi):
    """Açık kaydı yeni mumlarla ilerletir. bars: index=mum başlangıcı (kaydın saat dilimiyle aynı), High/Low/Close.
    Döner: olay listesi [(tür, metin)]."""
    olay = []
    if k["durum"] != "açık": return olay
    yon = k["yon"]; g = k["giris"]; risk = k["risk"]
    son = pd.Timestamp(k["son_kontrol"])
    if bars is not None and len(bars):
        sure = pd.Series(bars.index[-50:]).diff().median() if len(bars) > 2 else pd.Timedelta(hours=1)
        sure = min(sure if pd.notna(sure) else pd.Timedelta(hours=1), pd.Timedelta(hours=4))
        b = bars[(bars.index >= son) & (bars.index + sure <= pd.Timestamp(simdi))]   # bitmemiş mum işlenmez
        for t, r in b.iterrows():
            hi, lo = (r["High"], r["Low"]) if yon == 1 else (-r["Low"], -r["High"])
            s = k["stop"] * yon; gg = g * yon
            if lo <= s:
                op = r.get("Open", np.nan); op = op * yon if op == op else np.nan
                cikis = min(s, op) if op == op else s            # stopun altında açıldıysa açılıştan çıkış
                k["R"] += k["kalan"] * (cikis - gg) / risk; k["kalan"] = 0
                k["durum"] = "kapandı"; k["sebep"] = "başabaş (H1 sonrası stop girişte)" if k["asama"] else "stop"
                k["kapanis"] = str(t); k["cikis"] = float(cikis * yon)
                olay.append(("stop" if not k["asama"] else "basabas", k["sebep"])); break
            while k["asama"] < 3 and hi >= k["hedef"][k["asama"]] * yon:
                i = k["asama"]; k["R"] += AGIRLIK[i] * k["r"][i]; k["kalan"] -= AGIRLIK[i]; k["asama"] += 1
                olay.append((f"H{i + 1}", f"H{i + 1} ({fy(k['hedef'][i])}) görüldü"))
                if k["asama"] == 1: k["stop"] = g
            if k["asama"] == 3:
                k["durum"] = "kapandı"; k["sebep"] = "tüm hedefler"; k["kapanis"] = str(t); k["cikis"] = k["hedef"][2]; break
            k["son_fiyat"] = float(r["Close"])
        if len(b): k["son_kontrol"] = str(b.index[-1] + sure)
    if k["durum"] == "açık" and simdi >= pd.Timestamp(k["bitis"]):
        c = k["son_fiyat"]
        k["R"] += k["kalan"] * (c - g) * yon / risk; k["kalan"] = 0
        k["durum"] = "kapandı"; k["sebep"] = "süre doldu"; k["kapanis"] = str(simdi); k["cikis"] = c
        olay.append(("sure", "süre doldu, son fiyattan kapatıldı"))
    return olay


def getiri(k):
    return k["R"] * k["risk"] / k["giris"]


# ------------------------------------------------------------------ grafik
def grafik(f, a, dosya, n=90):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    h = a["h"].iloc[-n:]; G = a["G"].iloc[-n:]; p = f["plan"]; yon = f["yon"]
    x = np.arange(len(h)); ileri = 14
    fig, ax = plt.subplots(figsize=(7.2, 4.1), dpi=90)
    fig.patch.set_facecolor("white")
    yuk = h["Close"] >= h["Open"]
    w = 0.62
    for i, (o, hi, lo, c, u) in enumerate(zip(h["Open"], h["High"], h["Low"], h["Close"], yuk)):
        col = "#16a34a" if u else "#dc2626"
        ax.vlines(i, lo, hi, color=col, lw=0.8)
        ax.add_patch(Rectangle((i - w / 2, min(o, c)), w, max(abs(c - o), 1e-12), color=col, lw=0))
    ax.plot(x, G["EMA20"], color="#f59e0b", lw=1.0, label="EMA20")
    ax.plot(x, G["EMA50"], color="#6366f1", lw=1.0, label="EMA50")
    if G["SMA200"].notna().any(): ax.plot(x, G["SMA200"], color="#64748b", lw=1.0, ls="--", label="SMA200")
    x0, x1 = len(h) - 1, len(h) - 1 + ileri
    g, s = p["giris"], p["stop"]; hd = [z["fiyat"] for z in p["hedef"]]
    ax.add_patch(Rectangle((x0, min(g, s)), ileri, abs(g - s), color="#dc2626", alpha=0.10, lw=0))
    ax.add_patch(Rectangle((x0, min(g, hd[-1])), ileri, abs(hd[-1] - g), color="#16a34a", alpha=0.07, lw=0))
    def cizgi(y, renk, et, ls="-"):
        ax.hlines(y, x0 - 8, x1, color=renk, lw=1.1, ls=ls)
        ax.text(x1 + 0.3, y, f" {et} {fy(y)}", va="center", fontsize=7.5, color=renk, fontweight="bold")
    cizgi(g, "#1d4ed8", "Giriş"); cizgi(s, "#dc2626", "Stop")
    for i_, y in enumerate(hd): cizgi(y, "#15803d", f"H{i_ + 1}", "--")
    for i, r in enumerate(T.balina_serisi(h).itertuples()):
        if r.al or r.emilim_al: ax.annotate("B", (i, h["Low"].iloc[i]), xytext=(0, -10), textcoords="offset points",
                                           ha="center", fontsize=7, color="#0e7490", fontweight="bold")
        if r.sat or r.emilim_sat: ax.annotate("B", (i, h["High"].iloc[i]), xytext=(0, 6), textcoords="offset points",
                                             ha="center", fontsize=7, color="#9f1239", fontweight="bold")
    ax.set_xlim(-1, x1 + 9)
    lo_ = min(h["Low"].min(), s, *hd); hi_ = max(h["High"].max(), s, *hd); pad = (hi_ - lo_) * 0.04
    ax.set_ylim(lo_ - pad, hi_ + pad)
    adim = max(1, len(h) // 6)
    fmt = "%d.%m %H:%M" if f["tf"] == "4S" else "%d.%m.%y"
    ax.set_xticks(x[::adim]); ax.set_xticklabels([t.strftime(fmt) for t in h.index[::adim]], fontsize=7)
    ax.tick_params(axis="y", labelsize=7); ax.grid(alpha=0.18)
    for sp in ("top", "right"): ax.spines[sp].set_visible(False)
    yon_ad = "AL" if yon == 1 else "SAT"
    ax.set_title(f"{gorunen(f['kod'], f.get('ad'))} · {T.TF_AD[f['tf']]} · {yon_ad} · {f['kurulum_ad']}  (puan {f['puan']:.0f})", fontsize=9, loc="left", fontweight="bold")
    ax.legend(fontsize=7, loc="upper left", frameon=False)
    ax.text(0.0, -0.13, "B: balina hacmi (mavi alım/emilim, kırmızı satış/dağıtım) · yeşil alan hedef, kırmızı alan risk",
            transform=ax.transAxes, fontsize=6.5, color="#64748b")
    fig.tight_layout()
    fig.savefig(dosya, dpi=90); plt.close(fig)
    return dosya


# ------------------------------------------------------------------ mesaj metni (Telegram HTML)
def gorunen(kod, ad=None):
    """ABD hisselerinde '.US' eki yerine şirket adı: 'NVDA (Nvidia)'."""
    if str(kod).endswith(".US"):
        a = ad if ad and ad != kod and ad != kod[:-3] else None
        return f"{kod[:-3]} ({a[:28]})" if a else kod[:-3]
    return kod


def _e(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def firsat_metni(f, tl=None):
    p = f["plan"]; yon = f["yon"]; g = p["giris"]; para = f["para"]
    b = []
    renk = "🟢" if yon == 1 else "🔴"
    b.append(f"{renk} <b>{_e(gorunen(f['kod'], f.get('ad')))} · {'AL' if yon == 1 else 'SAT'}</b> · Puan <b>{f['puan']:.0f}</b>/100"
             + (" (veri modeli)" if f.get("puan_kaynak") == "model" else ""))
    b.append(f"Kurulum: {_e(f['kurulum_ad'])}")
    bol = p["bolge"]
    b.append(f"Giriş: <b>{fy(g)}</b> (bölge {fy(bol[0])} – {fy(bol[1])})")
    b.append(f"Stop: <b>{fy(p['stop'])}</b> ({yz((p['stop'] - g) / g)}) · {'son yapı' if f['kurulum'] != 'ST' else 'SuperTrend'} + ATR payı")
    notlar = ["yarısını kapat, stopu girişe çek", "%30'unu kapat", "kalanı kapat"]
    for i, z in enumerate(p["hedef"]):
        b.append(f"H{i + 1}: <b>{fy(z['fiyat'])}</b> ({yz((z['fiyat'] - g) / g)}) · {rr(z['r'])} · {_e(z['etiket'])} — {notlar[i]}")
    b.append(f"Süre: giriş {GIRIS_BAR[f['tf']]} mum içinde; plan en fazla {SURE_AD[f['tf']](MAKS_BAR[f['tf']])}")
    vt, pm = f["gecmis"], f["piyasa_gecmis"]
    gs = []
    if vt.get("n"): gs.append(f"bu varlıkta {vt['n']} örnek, H1'e stoptan önce ulaşma %{vt['p1'] * 100:.0f}, ort. {rrs(vt['ort_R'])}")
    else: gs.append("bu varlıkta yeterli örnek yok")
    if pm.get("n", 0) >= 20: gs.append(f"piyasa geneli %{pm['p1'] * 100:.0f} ({pm['n']:,} örnek)".replace(",", "."))
    b.append("Geçmiş: " + " | ".join(gs))
    if f.get("zm"):
        import zaman_makinesi as ZM
        b.append("🔮 Olasılık (H1): " + _e(ZM.cumle(f["zm"], f["zm"].get("birim", "mum"))))
    b.append("Teyit: " + " · ".join(f"{_e(t)} {'✓' if ok else '✗'}" for t, ok in f["teyit"]))
    bal = [x for x in f["balina"]]
    canli = f["ekstra"].get("balina_canli")
    if bal or canli:
        parca = [f"{_e(x[0])} ({_e(x[2].split(': ', 1)[0]) if ': ' in x[2] and x[2][:2].isdigit() else 'son 20 mum'})" for x in bal[-3:]]
        if canli: parca.append(canli)
        b.append("🐋 Balina: " + " · ".join(parca))
    if f["ekstra"].get("turev"): b.append("Türev: " + _e(f["ekstra"]["turev"]))
    if tl: b.append(tl)
    if f["risk"]: b.append("⚠️ " + " · ".join(_e(r) for r in f["risk"]))
    return "\n".join(b)


def acik_satiri(k):
    yon = k["yon"]; c = k.get("son_fiyat", k["giris"])
    ger = (c - k["giris"]) / k["giris"] * yon
    asama = " ".join("✅" if i < k["asama"] else "▫️" for i in range(3))
    stop_not = "stop girişte" if k["asama"] else f"stop {fy(k['stop'])}"
    return (f"• {_e(gorunen(k['kod'], k.get('ad')))} {'AL' if yon == 1 else 'SAT'} ({T.TF_AD[k['tf']].lower()}) · giriş {fy(k['giris'])} · {stop_not} · {asama} · şu an {yz(ger)}")


def kapanis_satiri(k):
    ikon = {"stop": "⛔", "tüm hedefler": "🏁", "süre doldu": "⌛"}.get(k.get("sebep"), "↩️")
    return (f"{ikon} {_e(gorunen(k['kod'], k.get('ad')))} {'AL' if k['yon'] == 1 else 'SAT'} ({T.TF_AD[k['tf']].lower()}) kapandı: {_e(k.get('sebep'))} · "
            f"sonuç {rrs(k['R'])} ({yz(getiri(k))})")


def performans(gecmis):
    """gecmis: kapanmış kayıt listesi → özet."""
    if not gecmis: return None
    R = np.array([x["R"] for x in gecmis]); a = np.array([x["asama"] for x in gecmis])
    return {"n": len(R), "h1": float((a >= 1).mean()), "kazanc": float((R > 0).mean()), "ort_R": float(R.mean()), "top_R": float(R.sum()),
            "ort_getiri": float(np.mean([getiri(x) for x in gecmis]))}
