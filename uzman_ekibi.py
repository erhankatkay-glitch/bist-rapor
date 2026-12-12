# -*- coding: utf-8 -*-
"""10 UZMANLI ARAŞTIRMA EKİBİ (10 + 5 + 3 + 1) — mevcut 7 rollü karne ekibinden AYRI, kural tabanlı ve kendini sınayan bir ekip.

  10 uzman   : her biri yalnız kendi alanının verisine bakar ve −2…+2 arası puan + gerekçe verir.
               Trend · Momentum · Weinstein evresi · FiboAyna yapısı · Akıllı para (SMC) · Hacim ve para akışı · Temel analiz ·
               Risk ve oynaklık · Makro / piyasa rejimi · Geçmiş test (karne)
  5 kişilik kurul (TradingAgents tarzı tartışma):
               Boğa savunucusu · Ayı savunucusu · Risk denetçisi · Şeytanın avukatı (çelişki arar) · Veri denetçisi
  3 komite   : kısa vade (1-2 hafta) · orta vade (1-3 ay) · uzun vade (6-12 ay) — uzman puanlarını kendi ağırlıklarıyla birleştirir.
  1 baş yönetici: orta vade görüşü + güven derecesi + tez bozucu seviye.

Sürekli öğrenme (başarı / hata arşivi): her gün uzman puanları ve fiyatlar ekip10/gecmis_<pz>.json'a yazılır. Yeterli geçmiş
birikince her uzmanın puanının sonraki 10 / 20 / 60 günlük getiriyi ne kadar sıraladığı (sıra korelasyonu, IC — alphalens
yöntemi) ölçülür; komite ağırlıkları bu kanıta göre güncellenir (eşit ağırlığa doğru büzülerek). Kanıtı olmayan uzmanın
ağırlığı düşer; ters çalışan uzman sıfırlanır. Gerçek kişileri taklit eden "yatırımcı personası" yoktur; uzmanlar alan adıyla anılır.
Girdi: yalnız herkese açık piyasa verisinden üretilmiş bulten dosyaları. Çıktı: bulten/ekip10/<pz>.json. Yatırım tavsiyesi değildir.
Kullanım: python uzman_ekibi.py <cikti> [piyasa ...]"""
import datetime as dt
import io
import json
import math
import os
import sys

import numpy as np
import pandas as pd
import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
PZ = ("bist", "abd", "kripto", "emtia")
UZMAN = [("trend", "Trend uzmanı"), ("momentum", "Momentum uzmanı"), ("weinstein", "Weinstein evre uzmanı"), ("fibo", "FiboAyna uzmanı"),
         ("smc", "Akıllı para (SMC) uzmanı"), ("akis", "Hacim ve para akışı uzmanı"), ("temel", "Temel analist"), ("risk", "Risk ve oynaklık uzmanı"),
         ("makro", "Makro / rejim uzmanı"), ("gecmis", "Geçmiş test uzmanı"),
         ("alfa", "Alfa uzmanı (Qlib + akademik faktörler)"), ("supurme", "Süpürme uzmanı (stop avı ve geri alma)"),
         ("ict", "ICT uzmanı (eğitim serisi kuralları: PO3, Silver Bullet, swing, FVG/OB)"),
         ("teknik", "Teknik kütüphane uzmanı (89 teknik: yapı, SMC/likidite, price action, hacim, göstergeler, Wyckoff/Fibonacci + teknik fabrika)")]
UK = [k for k, _ in UZMAN]
# komitelerin başlangıç (önsel) ağırlıkları — öğrenme kanıtı biriktikçe güncellenir
ONSEL = {"kisa": {"trend": 1, "momentum": 1.5, "weinstein": 0.5, "fibo": 1.2, "smc": 1.2, "akis": 1.2, "temel": 0.3, "risk": 0.6, "makro": 0.8, "gecmis": 1, "alfa": 0.8, "supurme": 1.0, "ict": 0.8, "teknik": 0.6},
         "orta": {"trend": 1.2, "momentum": 1, "weinstein": 1.2, "fibo": 1, "smc": 0.8, "akis": 1, "temel": 0.8, "risk": 0.6, "makro": 1, "gecmis": 1, "alfa": 0.8, "supurme": 0.6, "ict": 0.4, "teknik": 0.4},
         "uzun": {"trend": 1, "momentum": 0.6, "weinstein": 1.5, "fibo": 0.8, "smc": 0.4, "akis": 0.6, "temel": 1.6, "risk": 0.6, "makro": 1, "gecmis": 0.6, "alfa": 0.6, "supurme": 0.3, "ict": 0.2, "teknik": 0.2}}
UFUK_GUN = {"kisa": 10, "orta": 20, "uzun": 60}
PENCERE = {"kisa": 10, "orta": 10, "uzun": 28}   # ölçüm penceresi (takvim günü): uzun ufukta anlık görüntüler seyreltildiği için geniş


def tut(s, bugun):
    """Geçmiş anlık görüntüyü saklama kuralı: son 40 gün hepsi; 40–115 gün arası üç günde bir (uzun ufuk ölçümü için, dosya küçük kalsın)."""
    d = dt.date.fromisoformat(s["tarih"]); yas = (bugun - d).days
    return yas <= 40 or (yas <= 115 and d.toordinal() % 3 == 0)


def al(yol):
    try:
        r = requests.get(HAM + yol, timeout=40)
        if r.status_code != 200: return None
        return __import__("sifre").acik(r.json())
    except Exception:
        return None


def csv_al(yol):
    try:
        r = requests.get(HAM + yol, timeout=40)
        return pd.read_csv(io.StringIO(r.text)) if r.status_code == 200 else None
    except Exception:
        return None


def _f(x):
    try:
        x = float(x); return x if math.isfinite(x) else None
    except Exception:
        return None


def _b(x): return str(x).strip().lower() in ("true", "1", "evet")
def _k(x, a=-2.0, b=2.0): return float(max(a, min(b, x)))
def _yz(x): return ("+" if x >= 0 else "−") + "%" + f"{abs(x) * 100:.1f}".replace(".", ",")


# ------------------------------------------------------------------ 10 uzman (her biri: (puan, [gerekçeler]) ya da None = veri yok)
def u_trend(r, **_):
    p, g = 0.0, []
    t = str(r.get("Trend", ""))
    if t.startswith("YÜKSELEN"): p += 1; g.append("yükselen tepe ve dipler")
    elif t.startswith("DÜŞEN"): p -= 1; g.append("alçalan tepe ve dipler")
    e = str(r.get("EMA sırası", ""))
    if "Boğa" in e: p += 0.7; g.append("ortalamalar boğa diziliminde")
    elif "Ayı" in e: p -= 0.7; g.append("ortalamalar ayı diziliminde")
    if r.get("SMA200 üstünde") is not None and str(r.get("SMA200 üstünde")) != "nan":
        if _b(r["SMA200 üstünde"]): p += 0.4; g.append("200 günlük ortalamanın üstünde")
        else: p -= 0.4; g.append("200 günlük ortalamanın altında")
    adx = _f(r.get("ADX"))
    if adx and adx >= 25 and p != 0: p *= 1.2; g.append(f"trend gücü yüksek (ADX {adx:.0f})")
    return _k(p), g


def u_momentum(r, **_):
    p, g = 0.0, []
    rsi = _f(r.get("RSI")); mp = _f(r.get("Momentum puanı")); rs = _f(r.get("RS"))
    if rsi is not None:
        if 55 <= rsi <= 72: p += 0.6; g.append(f"RSI {rsi:.0f} güçlü bölgede")
        elif rsi > 78: p -= 0.4; g.append(f"RSI {rsi:.0f} aşırı alımda")
        elif rsi < 40: p -= 0.6; g.append(f"RSI {rsi:.0f} zayıf")
    if mp is not None:
        if mp >= 80: p += 0.8; g.append(f"momentum sırası ilk %{100 - mp:.0f}'te")
        elif mp <= 20: p -= 0.8; g.append("momentum sırası en zayıf %20'de")
    if rs is not None:
        if rs >= 70: p += 0.5; g.append(f"endekse göre güçlü (RS {rs:.0f})")
        elif rs <= 30: p -= 0.5; g.append(f"endekse göre zayıf (RS {rs:.0f})")
    m = str(r.get("MACD kesişimi", ""))
    if m == "Yukarı": p += 0.3; g.append("MACD yukarı kesti")
    elif m == "Aşağı": p -= 0.3; g.append("MACD aşağı kesti")
    return (_k(p), g) if g else None


def u_weinstein(r, **_):
    ev = str(r.get("Weinstein evresi", ""))
    if not ev or ev == "nan": return None
    p = {"2": 1.6, "1": 0.2, "3": -0.6, "4": -1.6}.get(ev[:1], 0.0); g = [f"Weinstein evre {ev}"]
    if _b(r.get("Evre 2'ye yeni geçiş")): p += 0.4; g.append("evre 2'ye hacimli yeni geçiş")
    u = _f(r.get("30H ortalamaya uzaklık"))
    if u is not None and u > 0.25 and ev.startswith("2"): p -= 0.4; g.append("30 haftalık ortalamadan çok uzaklaşmış")
    return _k(p), g


def u_fibo(r, fv=None, **_):
    if not fv: return None
    f = fv.get("f"); p, g = 0.0, []
    if not f: return None
    if fv.get("boga"):
        if f > fv["boga"]: p += 0.6; g.append("Boğa Çizgisi üstünde")
        else: p -= 0.6; g.append("Boğa Çizgisi altında")
    bl = [x for x in fv.get("bulut") or [] if x]
    if bl:
        if f > max(bl): p += 0.5; g.append("VIDYA 5-8-14 bulutu üstünde")
        elif f < min(bl): p -= 0.5; g.append("VIDYA bulutunun altında")
    ho = fv.get("ho") or {}
    for k, ad in (("h", "haftalık"), ("a", "aylık")):
        L = [x for x in ho.get(k) or [] if x]
        if L:
            o = sum(1 for x in L if f > x) / len(L)
            if o >= 0.75: p += 0.3; g.append(f"{ad} VIDYA'ların çoğunun üstünde")
            elif o <= 0.25: p -= 0.3; g.append(f"{ad} VIDYA'ların çoğunun altında")
    s = [x for x in fv.get("sin") or [] if (x.get("puan") or 0) >= 65 and (x.get("gun") or 99) <= 5 and not x.get("askida")]
    if s:
        al_ = any(x.get("yon", "al") == "al" for x in s); p += 0.6 if al_ else -0.6; g.append("taze FiboAyna " + ("AL" if al_ else "SAT") + " sinyali")
    fm = fv.get("fm") or {}
    if fm.get("kirik") and not fm.get("basarisiz") and not fm.get("hedef_gecti"):
        p += 0.4 if fm.get("yukselis") else -0.4; g.append(f"{fm.get('ad', 'formasyon')} kırılımı")
    return _k(p), g


def u_smc(r, **_):
    p, g = 0.0, []
    trend_up = str(r.get("Trend", "")).startswith("YÜKSELEN"); trend_dn = str(r.get("Trend", "")).startswith("DÜŞEN")
    if _b(r.get("BOS")):
        if trend_up: p += 0.7; g.append("yükselişte yapı kırılımı (BOS)")
        elif trend_dn: p -= 0.7; g.append("düşüşte yapı kırılımı (BOS)")
    if _b(r.get("CHoCH")):
        p += -0.5 if trend_up else 0.5 if trend_dn else 0; g.append("karakter değişimi (CHoCH): yön dönüyor olabilir")
    ob = str(r.get("Emir bloğu içinde", ""))
    if ob == "Boğa": p += 0.8; g.append("boğa emir bloğu içinde")
    elif ob == "Ayı": p -= 0.8; g.append("ayı emir bloğu içinde")
    bz = str(r.get("Bölge", ""))
    if bz.startswith("iskonto") and _b(r.get("FVG içinde")): p += 0.4; g.append("iskonto bölgesinde boşluk (FVG) içinde")
    elif bz.startswith("premium"): p -= 0.3; g.append("premium (pahalı) bölgede")
    if _b(r.get("Likidite süpürme")): p += 0.3 if trend_dn else -0.3 if trend_up else 0; g.append("likidite süpürmesi (stop avı) görüldü")
    return (_k(p), g) if g else (0.0, ["belirgin akıllı para izi yok"])


def u_akis(r, t=None, **_):
    p, g = 0.0, []
    cmf, mfi = _f(r.get("CMF")), _f(r.get("MFI"))
    if cmf is not None:
        if cmf > 0.1: p += 0.6; g.append(f"para girişi (CMF {cmf:+.2f})")
        elif cmf < -0.1: p -= 0.6; g.append(f"para çıkışı (CMF {cmf:+.2f})")
    if mfi is not None and mfi > 80: p -= 0.3; g.append(f"MFI {mfi:.0f} aşırı")
    uy = str(r.get("Fiyat–CVD uyumsuzluğu", ""))
    tk = "" if str(r.get("Hacim kaynağı", "")).startswith("Gerçek") else "tahmini "   # kriptoda borsanın gerçek alıcı hacmi
    if uy.startswith("Birikim"): p += 0.6; g.append(f"fiyat düşerken {tk}alış hacmi artıyor (birikim)")
    elif uy.startswith("Dağıtım"): p -= 0.6; g.append(f"fiyat yükselirken {tk}satış hacmi artıyor (dağıtım)")
    o = str(r.get("Olağan dışı hacim", ""))
    if o == "Alıcılı": p += 0.7; g.append("olağan dışı alıcılı hacim")
    elif o == "Satıcılı": p -= 0.7; g.append("olağan dışı satıcılı hacim")
    if t:
        pa = str(t.get("Para akışı", ""))
        if pa == "GİRİŞ": p += 0.3; g.append("para akışı göstergesi: giriş")
        elif pa == "ÇIKIŞ": p -= 0.3; g.append("para akışı göstergesi: çıkış")
        y = _f(t.get("Yabancı Δ1H"))
        if y is not None and abs(y) >= 0.3: p += 0.3 if y > 0 else -0.3; g.append(f"yabancı payı 1 haftada {y:+.2f} puan".replace(".", ","))
    return (_k(p), g) if g else None


def u_temel(r, t=None, bo=None, **_):
    p, g = 0.0, []
    if t:
        fs = _f(t.get("Fırsat skoru"))
        if fs is not None:
            if fs >= 70: p += 1.2; g.append(f"temel fırsat skoru {fs:.0f}")
            elif fs >= 55: p += 0.5; g.append(f"temel fırsat skoru {fs:.0f}")
            elif fs < 35: p -= 0.8; g.append(f"temel fırsat skoru zayıf ({fs:.0f})")
        po = _f(t.get("Potansiyel"))
        if po is not None and abs(po) >= 0.2: p += 0.4 if po > 0 else -0.4; g.append(f"adil değere uzaklık {_yz(po)}")
        # muhasebe kalitesi ve finansal sağlamlık skorları (bist_rapor: Piotroski F, Altman Z'' gelişmekte olan piyasa, Beneish M)
        pf, az, bm = _f(t.get("Piotroski")), _f(t.get("Altman Z")), _f(t.get("Beneish M"))
        if pf is not None:
            if pf >= 7: p += 0.5; g.append(f"Piotroski F {pf:.0f}/9: finansal gidişat güçlü".replace(".", ","))
            elif pf <= 2: p -= 0.5; g.append(f"Piotroski F {pf:.0f}/9: finansal gidişat zayıf".replace(".", ","))
        if az is not None:
            if az < 1.1: p -= 0.6; g.append(f"Altman Z'' {az:.2f}: finansal sıkıntı bölgesi".replace(".", ","))
            elif az > 2.6: p += 0.2; g.append(f"Altman Z'' {az:.2f}: güvenli bölge".replace(".", ","))
        bs = t.get("Beş soru") or []   # beş soruda şirket: çoğu iyi / çoğu kötü
        iyi, kotu = sum(1 for x in bs if x.get("r") == "iyi"), sum(1 for x in bs if x.get("r") == "kotu")
        if iyi >= 4: p += 0.4; g.append(f"beş sorunun {iyi}'ü olumlu")
        elif kotu >= 3: p -= 0.4; g.append(f"beş sorunun {kotu}'ü olumsuz")
        if bm is not None and t.get("Beneish uyarı"): p -= 0.6; g.append(f"Beneish M {bm:.2f}: kâr makyajı şüphesi (−1,78 üstü ve kâr nakitten büyük)".replace(".", ","))
    if bo:
        if bo.get("net_yoy") is not None:
            if bo["net_yoy"] > 0.25: p += 0.4; g.append(f"net kâr yıllık {_yz(bo['net_yoy'])}")
            elif bo["net_yoy"] < -0.25: p -= 0.4; g.append(f"net kâr yıllık {_yz(bo['net_yoy'])}")
        if bo.get("roe") is not None and bo["roe"] < 0: p -= 0.3; g.append("özkaynak kârlılığı negatif")
    return (_k(p), g) if g else None


def u_risk(r, **_):
    p, g = 0.0, []
    a = _f(r.get("ATR %"))
    if a is not None:
        a = a if a > 0.5 else a * 100   # oran ya da yüzde
        if a > 6: p -= 0.8; g.append(f"günlük oynaklık yüksek (ATR %{a:.1f})".replace(".", ","))
        elif a < 2.5: p += 0.3; g.append(f"oynaklık düşük (ATR %{a:.1f})".replace(".", ","))
    z = _f(r.get("52H zirveye uzaklık")); d_ = _f(r.get("Desteğe uzaklık"))
    if d_ is not None:
        if abs(d_) < 0.03: p += 0.4; g.append("desteğe yakın (stop mesafesi kısa)")
        elif abs(d_) > 0.12: p -= 0.4; g.append(f"en yakın destek uzak ({_yz(-abs(d_))})")
    if z is not None and z < 0.02: p -= 0.2; g.append("52 hafta zirvesine dayanmış")
    lp = _f(r.get("Balon riski (LPPLS)"))
    if lp is not None and lp >= 0.6: p -= 0.6; g.append(f"LPPLS balon işareti (güven {lp:.2f}): hızlanan yükseliş, kırılganlık artıyor")
    elif lp is not None and lp <= -0.6: p += 0.3; g.append(f"LPPLS ters balon (güven {-lp:.2f}): sert düşüşte dip yakın olabilir")
    return (_k(p), g) if g else None


def u_makro(r, rj=None, ct=None, mk=None, **_):
    """Piyasa rejimi + (emtia ve BTC/ETH için) CFTC COT konumlanması: fonlar aşırı uçta mı, üretici/ticari kesim ne yapıyor."""
    p, g = 0.0, []
    if rj:
        d = str(rj.get("durum", "")); ad = rj.get("durum_ad") or d
        p = {"yukselis": 1.2, "onayli_yukselis": 1.4, "ralli": 0.4, "baski": -0.8, "duzeltme": -1.2, "dusus": -1.6}.get(d, 0.0)
        g = [f"piyasa rejimi: {ad}"]
        m = _f(rj.get("maruziyet"))
        if m is not None: g.append(f"önerilen piyasa maruziyeti %{m:.0f}")
    if ct and ct.get("ipucu") is not None:
        p += 0.8 * ct["ipucu"]
        if ct.get("yorum"): g.insert(0, "COT: " + ct["yorum"][0])
    if mk:   # FRED finansal koşullar (yalnız geçmişte bu piyasada iki yarıda da işe yaradıysa puana girer)
        if mk.get("dogrulandi"): p += 0.6 * (mk.get("skor") or 0)
        if mk.get("yorum"): g.append("Makro: " + mk["yorum"] + ("" if mk.get("dogrulandi") else " (bilgi; geçmişte doğrulanmadı)"))
    return (_k(p), g) if g else None


def u_gecmis(r, k=None, **_):
    if not k: return None
    e = str(k.get("etiket", "")); pu = _f(k.get("puan"))
    p = {"GÜÇLÜ AL": 1.6, "AL": 0.8, "NÖTR": 0, "SAT": -0.8, "GÜÇLÜ SAT": -1.6}.get(e, 0.0)
    return _k(p), [f"karne: {e}" + (f" ({pu:.0f}/100)" if pu is not None else "")]


def _ts(x):
    """Türkçe sayı: 44966.3 → 44.966,30 ; küçük sayılarda daha çok basamak."""
    x = float(x); b = 2 if abs(x) >= 1 else 6
    return f"{x:,.{b}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def u_alfa(r, a=None, **_):
    if not a: return None
    return _k(a["p"]), (a.get("g") or ["alfa: kesitsel sıralama"])


def u_supurme(r, s=None, **_):
    """Likidite süpürmesi + geri alma: geçmiş dip/tepe (geriye dönük ölçülen) ve FiboAyna bölgeleri (PDA, stop, Boğa Çizgisi)."""
    if not s: return None
    p, g = float(s.get("p") or 0), []
    eg = s.get("_egitim") or {}
    if eg and not (eg.get("al_gecerli") if p > 0 else eg.get("sat_gecerli")):
        p = 0.0           # geçmiş dip/tepe süpürmesi bu piyasada geriye dönük işe yaramadı → yalnız bilgi
    ol = s.get("olay")
    if p and ol: g.append(f"{ol['tarih']}: önceki {'dip' if ol['yon'] > 0 else 'tepe'} ({_ts(ol['seviye'])}) süpürüldü, kapanış "
                          + ("üstünde" if ol["yon"] > 0 else "altında") + " — " + ("dönüş yukarı" if ol["yon"] > 0 else "dönüş aşağı"))
    b = s.get("bolge")
    if b:
        p += 0.5 * b["yon"] * b["guc"]       # FiboAyna bölgesi geriye dönük test edilemiyor: ılımlı katkı, karne ölçecek
        g.insert(0, f"{b['seviye_ad']} ({_ts(b['seviye'])}) {'altına iğne atıp üstünde' if b['yon'] > 0 else 'üstüne iğne atıp altında'} kapandı (geri alma)")
    iz = s.get("izleniyor")
    if iz:
        g.append(f"açık mum {iz['seviye_ad']} ({_ts(iz['seviye'])}) {'altını süpürüyor; kapanış üstünde olursa AL kurulumu' if iz['yon'] > 0 else 'üstünü süpürüyor; kapanış altında olursa SAT kurulumu'}")
    ku = s.get("kurulum")
    if ku:
        g.append(f"Kurulum: {ku['karar']} — giriş {_ts(ku['giris'])}, stop {_ts(ku['stop'])}, hedef {_ts(ku['hedef'][0])} / {_ts(ku['hedef'][1])}; {ku['neden']}")
        if ku["karar"] == "BEKLE": p *= 0.5            # Monte Carlo kurulumu desteklemiyorsa puan yarıya
    if not g: return None
    return _k(p), g


def u_ict(r, ic=None, **_):
    """ICT uzmanı (docs/ICT_TEKNIK.md): ict_canli.py'nin bu varlıktaki açık işlemi ya da bekleyen limit emri. Kuralı o piyasada
    geçmiş sınamayı GEÇTİYSE tam oy (±1), geçmediyse yalnız bilgi (±0,25); bekleyen emir oyun %60'ı."""
    if not ic: return None
    p, g = 0.0, []
    for x in ic:
        bek = x.get("durum") == "bekliyor"
        p += (1.0 if x.get("oto") else 0.25) * (0.6 if bek else 1.0) * (1 if x.get("yon", 1) > 0 else -1)
        g.append(f"{x.get('ad')}: {'limit emir bekliyor' if bek else 'açık işlem'} — giriş {_ts(x['giris'])}, stop {_ts(x.get('stop_guncel') or x['stop'])}"
                 + ("" if x.get("oto") else " (bu kural bu piyasada testi geçmedi; yalnız bilgi)"))
    return _k(p), g[:3]


def u_teknik(r, tk=None, **_):
    """Teknik kütüphane uzmanı (12.12.2026): teknik_kutuphane.ozet katman tablosu (karne üretir) + teknik fabrikanın bu varlıkta
    açık sinyali (testi GEÇEN strateji tam oy, ileri testteki çeyrek). Başlangıç ağırlığı düşük; komite ağırlığını kanıt (IC) belirler."""
    if not tk: return None
    p, g = 0.0, []
    kt = tk.get("kutuphane")
    if kt:
        p += float(kt.get("skor") or 0)
        en = sorted((kt.get("katman") or {}).items(), key=lambda z: -abs(z[1]))[:2]
        g.append("katmanlar: " + ", ".join(f"{a} {'+' if b >= 0 else '−'}{abs(b):.2f}".replace(".", ",") for a, b in en))
    for x in tk.get("sinyal") or []:   # yalnız testi GEÇEN teknik strateji, küçük katkı (uzmanın geçmiş IC'si yalnız kütüphane puanıyla ölçüldü)
        if not x.get("gecti"): continue
        p += 0.5 * (1 if x.get("yon", 1) > 0 else -1)
        g.append(f"teknik fabrika: {x.get('ad')} (testi geçti) açık işlem")
    return _k(p), g[:3]


FN = {"trend": u_trend, "momentum": u_momentum, "weinstein": u_weinstein, "fibo": u_fibo, "smc": u_smc, "akis": u_akis, "temel": u_temel,
      "risk": u_risk, "makro": u_makro, "gecmis": u_gecmis, "alfa": u_alfa, "supurme": u_supurme, "ict": u_ict, "teknik": u_teknik}


def bilanco_ozet(B):
    """Son çeyrek: net kârın geçen yılın aynı çeyreğine göre değişimi ve 12 aylık ROE (uygulamadaki bilancoOzet ile aynı)."""
    n = len(B["d"]); i = n - 1; y = n - 5
    def b(k, j): return B[k][j] if 0 <= j < n else None
    yoy = (b("net", i) / abs(b("net", y)) - (1 if b("net", y) > 0 else -1)) if b("net", i) is not None and b("net", y) else None
    L = B["net"][max(0, i - 3):i + 1]; ttm = sum(L) if len(L) == 4 and all(x is not None for x in L) else None
    oz = b("ozk", i)
    return {"net_yoy": yoy, "roe": ttm / oz if ttm is not None and oz else None}


# ------------------------------------------------------------------ öğrenme (IC)
def _spearman(a, b):
    a, b = pd.Series(a), pd.Series(b); m = a.notna() & b.notna()
    if m.sum() < 20 or a[m].nunique() < 3: return None
    return float(a[m].rank().corr(b[m].rank()))


def ogren(gecmis, fiyat_simdi, pz=None):
    """gecmis: [{tarih, kodlar, fiyat, puan{uzman: [..]}}] → {ufuk: {uzman: {ic, n}}} ve ağırlıklar."""
    bugun = dt.date.today(); IC = {u: {k: [] for k in UK} for u in UFUK_GUN}
    carp = 1.0 if pz == "kripto" else 1.4   # işlem günü → takvim günü (kripto 7/24: 1,0)
    for s in gecmis:
        gun = (bugun - dt.date.fromisoformat(s["tarih"])).days
        for uf, h in UFUK_GUN.items():
            if not (h * carp <= gun <= h * carp + PENCERE[uf]): continue
            ret = [((fiyat_simdi.get(kd) or np.nan) / p - 1) if p else np.nan for kd, p in zip(s["kodlar"], s["fiyat"])]
            for k in UK:
                v = s["puan"].get(k)
                if v: ic = _spearman([np.nan if x is None else x for x in v], ret)
                else: ic = None
                if ic is not None: IC[uf][k].append(ic)
    return {uf: {k: {"ic": round(float(np.mean(v)), 4) if v else None, "n": len(v)} for k, v in d.items()} for uf, d in IC.items()}


# ------------------------------------------------------------------ çevrimiçi ağırlık (Hedge) ve yansıma hafızası
ETA, PAYLAS = 4.0, 0.05     # öğrenme hızı; "sabit pay" (Herbster–Warmuth): her adımda %5 eşite dönüş → rejim değişince toparlanır


def _baskin(puanlar, gorus):
    L = [(k, v) for k, v in puanlar.items() if v is not None]
    if not L or gorus not in ("OLUMLU", "OLUMSUZ"): return None
    return (max if gorus == "OLUMLU" else min)(L, key=lambda x: x[1])[0]


def hedge_guncelle(H, gecmis, fiyat_simdi, bugun, pz=None):
    """Olgunlaşan her canlı anlık görüntü bir kez işlenir: uzmanın IC'si kadar ağırlığı çarpımsal artar/azalır (Hedge / üstel
    ağırlıklı ortalama — river.ensemble.EWARegressor ile aynı kural). Aynı anda "önceden" (prequential) karşılaştırma: güncellemeden
    ÖNCEKİ Hedge ağırlıklarıyla komitenin IC'si ile eşit ağırlıklı komitenin IC'si kaydedilir; Hedge ancak kazanıyorsa kullanılır.
    Yansıma hafızası: orta ufukta olgunlaşan görüşler kurulum imzasına (rejim | görüş | sürükleyen uzman) göre sayılır."""
    H.setdefault("w", {}); H.setdefault("islenen", {}); H.setdefault("kiyas", {}); H.setdefault("hafiza", {})
    for s_ in sorted(gecmis, key=lambda x: x["tarih"]):
        gun = (bugun - dt.date.fromisoformat(s_["tarih"])).days
        for uf, h in UFUK_GUN.items():
            carp = 1.0 if pz == "kripto" else 1.4   # işlem günü → takvim günü (kripto 7/24)
            if not (h * carp <= gun <= h * carp + PENCERE[uf]) or s_["tarih"] in H["islenen"].setdefault(uf, []): continue
            ret = [((fiyat_simdi.get(kd) or np.nan) / p - 1) if p else np.nan for kd, p in zip(s_["kodlar"], s_["fiyat"])]
            w = H["w"].setdefault(uf, {})
            P = {k: [np.nan if x is None else x for x in v] for k, v in s_["puan"].items() if v and any(x is not None for x in v)}
            for k in P: w.setdefault(k, 1.0)
            # önceden kıyas
            def kom(agr):
                t_ = sum(agr.get(k, 0) for k in P) or 1
                return [sum(agr.get(k, 0) * (0 if np.isnan(P[k][i]) else P[k][i]) for k in P) / t_ for i in range(len(ret))]
            ich, ice = _spearman(kom(w), ret), _spearman(kom({k: 1.0 for k in P}), ret)
            if ich is not None and ice is not None: H["kiyas"].setdefault(uf, []).append([round(ich, 4), round(ice, 4)])
            for k in P:
                ic = _spearman(P[k], ret)
                if ic is not None: w[k] *= math.exp(ETA * ic)
            t_ = sum(w.values()) or 1; n_ = len(w)
            for k in w: w[k] = round((1 - PAYLAS) * w[k] / t_ + PAYLAS / n_, 6)
            H["islenen"][uf] = (H["islenen"][uf] + [s_["tarih"]])[-400:]
            if uf == "orta" and s_.get("gorus"):
                ex = pd.Series(ret, dtype=float); ex = ex - ex.mean()
                for i, gr in enumerate(s_["gorus"]):
                    if gr not in ("OLUMLU", "OLUMSUZ") or pd.isna(ex.iloc[i]): continue
                    bk = _baskin({k: P[k][i] if not np.isnan(P[k][i]) else None for k in P}, gr)
                    if not bk: continue
                    im = f"{s_.get('rejim') or '-'}|{gr}|{bk}"; c_ = H["hafiza"].setdefault(im, [0, 0, 0.0])
                    c_[0] += 1; c_[1] += int(ex.iloc[i] > 0 if gr == "OLUMLU" else ex.iloc[i] < 0); c_[2] = round(c_[2] + float(ex.iloc[i]), 5)
    return H


def hedge_carpan(H, uf, en_az=20):
    """Hedge yeterli adım gördüyse ve önceden kıyasta eşit ağırlığı geçtiyse uzman başına çarpan (ortalama 1); yoksa None."""
    K = (H or {}).get("kiyas", {}).get(uf) or []; w = (H or {}).get("w", {}).get(uf) or {}
    if len(K) < en_az or not w: return None
    if np.mean([a for a, _ in K[-60:]]) <= np.mean([b for _, b in K[-60:]]): return None
    t_ = sum(w.values()) or 1
    return {k: len(w) * v / t_ for k, v in w.items()}


def hafiza_birlestir(eg_h, canli_h):
    """Geçmiş eğitimin hafızası + canlı hafıza → {imza: {n, isabet, fazla}}."""
    T_ = {im: [v["n"], v["isabet"] * v["n"], v["fazla"] * v["n"]] for im, v in (eg_h or {}).items()}
    for im, (n, h, f) in (canli_h or {}).items():
        t = T_.setdefault(im, [0, 0, 0.0]); t[0] += 2 * n; t[1] += 2 * h; t[2] += 2 * f      # canlı kanıt iki kat
    return {im: {"n": n, "isabet": round(h / n, 3), "fazla": round(f / n, 4)} for im, (n, h, f) in T_.items() if n}


def hafiza_notu(HF, rejim, gorus, baskin, ad):
    v = (HF or {}).get(f"{rejim or '-'}|{gorus}|{baskin}")
    if not v or v["n"] < 40: return None, 0.0
    r_ = {"yukselis": "yükselişte", "dusus": "düşüşte"}.get(rejim, "")
    m = f"Hafıza: {r_ + ' ' if r_ else ''}{ad.lower()} sürüklediğinde {gorus} görüş ≈1 ayda %{v['isabet'] * 100:.0f} isabetli ({v['n']} örnek)"
    if v["isabet"] < 0.45: return m + " — zayıf kurulum, güven düşürüldü", -0.15
    if v["isabet"] >= 0.58: return m + " — güçlü kurulum", 0.05
    return None, 0.0


def agirliklar(ic, egitim=None, rejim=None, hedge=None):
    """Komite ağırlıkları. Kanıt iki kaynaktan: (1) geçmiş eğitimi (uzman_egitim.py; ~5 yıl, binlerce görüntü; piyasa rejimine
    göre ayrı) ve (2) canlı anlık görüntüler (ogren). Kurallar ("tahmin birleştirme bulmacası": basit ortalama çoğu zaman tahmin
    edilmiş ağırlıkları geçer):
      - geçmiş eğitimin örneklem dışı doğrulamasında öğrenilmiş ağırlık kazanmadıysa o ufukta ağırlık öğrenilmez;
        kazanan taban (eşit ya da önsel) kullanılır,
      - anlamlı biçimde ters çalışan uzman (t ≤ −2) sıfırlanır,
      - öğrenilen çarpanlar eşit ağırlığa doğru %50 büzülür."""
    W = {}; eg = egitim or {}
    for uf, on in ONSEL.items():
        dg = ((eg.get("dogrulama") or {}).get(uf) or {}).get("karar")
        taban = {k: 1.0 for k in UK} if dg == "eşit" else dict(on)
        tab_r = (((eg.get("ic") or {}).get("rejim") or {}).get(rejim) or {}).get(uf) if rejim else None
        tab_t = ((eg.get("ic") or {}).get("tum") or {}).get(uf) or {}
        w = {}
        for k in UK:
            e = (ic.get(uf) or {}).get(k) or {}
            h = (tab_r or {}).get(k) if tab_r and ((tab_r.get(k) or {}).get("n") or 0) >= 12 else tab_t.get(k)
            h = h or {}
            if (h.get("t") is not None and h["t"] <= -2) or (e.get("n", 0) >= 10 and (e.get("ic") or 0) < -0.03):
                w[k] = 0.0; continue                                  # ters çalışan uzman
            kanit, agr = [], []
            if h.get("ic") is not None and dg in (None, "öğrenilmiş"): kanit.append(h["ic"]); agr.append(h.get("n", 0))
            if e.get("n", 0) >= 5 and e.get("ic") is not None: kanit.append(e["ic"]); agr.append(2 * e["n"])   # canlı kanıt iki kat ağırlıklı
            if kanit:
                icb = float(np.average(kanit, weights=agr)) if sum(agr) else float(np.mean(kanit))
                carp = max(0.0, min(3.0, 1 + 10 * icb))              # IC 0,05 → 1,5x ; IC −0,1 → 0
                w[k] = taban[k] * (0.5 + 0.5 * carp)
            else:
                w[k] = taban[k]
        hc = hedge_carpan(hedge, uf)
        if hc: w = {k: v * (0.5 + 0.5 * hc.get(k, 1.0)) for k, v in w.items()}     # Hedge çarpanı da %50 büzülür
        t = sum(w.values()) or 1; W[uf] = {k: round(v / t, 4) for k, v in w.items()}
    return W


def dersler(eg):
    """Geçmiş eğitimden okunur dersler (TradingAgents'taki karar günlüğü / yansıma fikri; kural tabanlı)."""
    out = []; ad = dict(UZMAN)
    for rj, ra in (("yukselis", "Yükselişte"), ("dusus", "Düşüşte")):
        T_ = (((eg or {}).get("ic") or {}).get("rejim") or {}).get(rj) or {}
        for uf, ua in (("orta", "1 ay"), ("uzun", "3 ay")):
            L = [(k, v["ic"], v.get("t")) for k, v in (T_.get(uf) or {}).items() if v.get("ic") is not None]
            if not L: continue
            b = max(L, key=lambda x: x[1]); z = min(L, key=lambda x: x[1])
            bt = (f", t {b[2]:.1f})" if b[2] is not None else ")")
            if b[1] <= 0 or (b[2] is not None and b[2] < 2):   # istatistiksel olarak anlamlı değilse "isabetli" deme
                out.append(f"{ra} ({ua} ufuk) anlamlı isabetli uzman yok; en iyisi {ad.get(b[0], b[0]).lower()} (IC {b[1]:+.3f}" + bt
                           + f", en zayıfı {ad.get(z[0], z[0]).lower()} (IC {z[1]:+.3f}).")
            else:
                out.append(f"{ra} ({ua} ufuk) en isabetli: {ad.get(b[0], b[0]).lower()} (IC {b[1]:+.3f}"
                           + bt + f"; en zayıf: {ad.get(z[0], z[0]).lower()} (IC {z[1]:+.3f}).")
    for uf, v in ((eg or {}).get("dogrulama") or {}).items():
        out.append(f"{ {'kisa': 'Kısa', 'orta': 'Orta', 'uzun': 'Uzun'}[uf]} vade komitesi: örneklem dışında "
                   + {"öğrenilmiş": "öğrenilmiş ağırlık kazandı, kullanılıyor.", "eşit": "eşit ağırlık kazandı (ağırlık öğrenilmiyor).",
                      "önsel": "başlangıç ağırlıkları kazandı (ağırlık öğrenilmiyor)."}.get(v.get("karar"), "–"))
    import re as _re
    return [_re.sub(r"(\d)\.(\d)", r"\1,\2", x) for x in out]


# ------------------------------------------------------------------ kurul, komite, yönetici
def karar(kod, U, W, r, fv, rj, HF=None, rejim=None):
    """U: {uzman: (puan, gerekçe) | None}."""
    ok = {k: v for k, v in U.items() if v}
    kom = {}
    for uf, w in W.items():
        t = sum(w[k] for k in ok) or 1
        kom[uf] = round(sum(w[k] * ok[k][0] for k in ok) / t, 3)
    puanlar = sorted(((v[0], k) for k, v in ok.items()), reverse=True)
    ad = dict(UZMAN)
    bogalar = [f"{ad[k]}: {ok[k][1][0]}" for p, k in puanlar if p > 0.3][:3]
    ayilar = [f"{ad[k]}: {ok[k][1][0]}" for p, k in sorted(puanlar) if p < -0.3][:3]
    celiski = []
    if ok.get("temel") and ok.get("trend") and ok["temel"][0] * ok["trend"][0] < -0.8: celiski.append("temel ile trend ters yönde")
    if ok.get("makro") and kom["orta"] > 0.4 and ok["makro"][0] < -0.5: celiski.append("hisse olumlu ama piyasa rejimi olumsuz")
    if ok.get("momentum") and ok.get("weinstein") and ok["momentum"][0] * ok["weinstein"][0] < -0.8: celiski.append("kısa vade momentum ile uzun vade evre çelişiyor")
    veri = len(ok) / len(UK)
    yayilim = float(np.std([v[0] for v in ok.values()])) if ok else 2
    guven = max(0.0, min(1.0, 0.35 * veri + 0.35 * max(0, 1 - yayilim / 1.6) + 0.3 * min(1, abs(kom["orta"]) / 1.0) - 0.12 * len(celiski)))
    o = kom["orta"]
    gorus = "OLUMLU" if o >= 0.45 else "OLUMSUZ" if o <= -0.45 else "NÖTR"
    sp_ = ok.get("supurme")
    if sp_ and gorus != "NÖTR":
        for g_ in sp_[1]:
            if g_.startswith("açık mum") and (("AL kurulumu" in g_) == (gorus == "OLUMSUZ")): celiski.append("Süpürme uzmanı: " + g_)
    hn, hd = hafiza_notu(HF, rejim, gorus, _baskin({k: v[0] for k, v in ok.items()}, gorus), ad.get(_baskin({k: v[0] for k, v in ok.items()}, gorus) or "", ""))
    if hn: celiski.append(hn); guven = max(0.0, min(1.0, guven + hd))   # güven zaten hesaplandı; not ek çelişki cezası almaz
    risk = []
    a = _f(r.get("ATR %"))
    if a is not None: risk.append(f"günlük oynaklık %{(a if a > 0.5 else a * 100):.1f}".replace(".", ","))
    d_ = _f(r.get("Destek")); dr = _f(r.get("Direnç")); f = _f(r.get("Fiyat"))
    tez = None
    if gorus == "OLUMSUZ":   # olumsuz görüşün bozucusu yukarıda: Boğa Çizgisi ya da en yakın direnç üstünde kapanış
        if f and fv and fv.get("boga") and fv["boga"] > f: tez = ("Boğa Çizgisi", fv["boga"], "üstünde", "olumsuz")
        elif f and dr and dr > f: tez = ("en yakın direnç", dr, "üstünde", "olumsuz")
    else:
        if f and fv and fv.get("boga") and fv["boga"] < f: tez = ("Boğa Çizgisi", fv["boga"], "altında", "olumlu" if gorus == "OLUMLU" else "nötr")
        elif f and d_ and d_ < f: tez = ("en yakın destek", d_, "altında", "olumlu" if gorus == "OLUMLU" else "nötr")
    tr_ = lambda x: f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return {"komite": kom, "gorus": gorus, "guven": round(guven, 2), "guven_ad": "yüksek" if guven >= 0.66 else "orta" if guven >= 0.4 else "düşük",
            "kurul": {"boga": bogalar or ["güçlü olumlu argüman yok"], "ayi": ayilar or ["güçlü olumsuz argüman yok"],
                      "risk": risk, "seytan": celiski or ["belirgin çelişki yok"], "veri": f"{len(ok)}/{len(UK)} uzmanın verisi var"},
            "tez_bozucu": None if not tez else {"ad": tez[0], "seviye": round(tez[1], 6), "yon": tez[2],
                                                 "metin": f"Fiyat {tez[0]} ({tr_(tez[1])}) {tez[2]} kapanırsa {tez[3]} görüş geçersizleşir."}}


def calistir(cikti, pzl=PZ):
    os.makedirs(os.path.join(cikti, "ekip10"), exist_ok=True)
    simdi = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"); bugun = (dt.datetime.utcnow() + dt.timedelta(hours=3)).date().isoformat()
    for pz in pzl:
        D = csv_al(f"tarama/{pz}.csv")
        if D is None or not len(D): print(pz, "tarama yok"); continue
        T = ((al(f"temel/{pz}.json") or {}).get("satirlar")) or {}
        FV = ((al(f"fibo/{pz}.json") or {}).get("varliklar")) or {}
        BB = ((al(f"temel/bilanco_{pz}.json") or {}).get("sirketler")) or {}
        K = {v["kod"]: v for v in ((al(f"karne/{pz}/liste.json") or {}).get("varliklar") or [])}
        RJ = al(f"rejim/{pz}.json")
        COT = al("cot/ozet.json") or {}
        import cot as _C
        def cot_kayit(kod):   # bizim varlık kodu → COT kaydı (emtia ya da CME kripto)
            k_ = _C.ESLE.get(kod, kod)
            return (COT.get("emtia") or {}).get(k_) or (COT.get("finans") or {}).get(k_)
        G = al(f"ekip10/gecmis_{pz}.json") or {"anlik": []}
        # anlık görüntüde kodlar uygulamadaki biçimiyle (ABD: .US ekli) durur; şimdiki fiyat da aynı anahtarla
        _fk = lambda k: k if pz != "abd" or k.endswith(".US") else k + ".US"
        fiyat_simdi = {_fk(str(r["Kod"])): _f(r.get("Fiyat")) for _, r in D.iterrows()}
        IC = ogren(G["anlik"], fiyat_simdi, pz)
        EG = al(f"ekip10/egitim_{pz}.json") or {}
        rj_ = str((RJ or {}).get("durum", ""))
        rejim = "yukselis" if rj_ in ("yukselis", "onayli_yukselis") else "dusus" if rj_ in ("duzeltme", "dusus", "baski") else None
        def yerel(yol):   # aynı çalışmada üretilen dosya (alfa.py, makro.py) önce yerelden
            f_ = os.path.join(cikti, yol)
            if os.path.exists(f_):
                try: return json.load(open(f_, encoding="utf-8"))
                except Exception: pass
            return al(yol)
        AL_ = yerel(f"alfa/{pz}.json") or {}
        MK_ = ((yerel("makro/ozet.json") or {}).get("piyasa") or {}).get(pz)
        if MK_: MK_ = dict(MK_, dogrulandi=bool((EG.get("makro") or {}).get("dogrulandi")))
        H = al(f"ekip10/hedge_{pz}.json") or {}
        H = hedge_guncelle(H, G["anlik"], fiyat_simdi, dt.date.fromisoformat(bugun), pz)
        HF = hafiza_birlestir(EG.get("hafiza"), H.get("hafiza"))
        W = agirliklar(IC, EG, rejim, H)
        _spe = EG.get("supurme") or {}
        def _sp(fk_):
            v_ = (AL_.get("supurme") or {}).get(fk_)
            return dict(v_, _egitim=_spe) if v_ else None
        ICT_ = {}                              # ICT tarayıcısı (ict_canli.py): açık işlem ve bekleyen limit emirler
        for tf_ in ("G", "4S", "1S", "5D"):
            k_ict = al(f"ict/kayit_{pz}_{tf_}.json") or {}
            for x_ in [*(k_ict.get("acik") or []), *(k_ict.get("bekleyen") or [])]:
                ICT_.setdefault(str(x_.get("kod")), []).append(x_)
        TKL = (al(f"teknik/kutuphane_{pz}.json") or {}).get("varlik") or {}      # teknik kütüphane katman tablosu (karne)
        TKS = {}                               # teknik fabrika canlı kayıtları (açık işlemler)
        for tf_ in ("G",):
            k_t = al(f"teknik/kayit_{pz}_{tf_}.json") or {}
            gec_ = {s_.get("id"): s_.get("karar") == "geçti" for s_ in (k_t.get("stratejiler") or [])}
            for x_ in k_t.get("acik") or []: TKS.setdefault(str(x_.get("kod")).split("/")[0] if pz == "kripto" else str(x_.get("kod")), []).append({**x_, "gecti": gec_.get(x_.get("sid"), False)})
        def _tk(kod_):
            k0 = kod_.replace(".US", ""); b0 = k0.split("/")[0]
            v_ = {"kutuphane": TKL.get(kod_) or TKL.get(k0) or TKL.get(k0 + ".US"), "sinyal": TKS.get(b0) or TKS.get(kod_)}
            return v_ if (v_["kutuphane"] or v_["sinyal"]) else None
        out = {}; snap = {"tarih": bugun, "rejim": rejim, "kodlar": [], "fiyat": [], "puan": {k: [] for k in UK}, "gorus": [], "orta": []}
        for _, r in D.iterrows():
            kod = str(r["Kod"]); r = r.to_dict()
            fk = kod if pz != "abd" else (kod if kod.endswith(".US") else kod + ".US")
            fv = FV.get(kod) or FV.get(fk); t = T.get(kod) or T.get(fk)
            bo = None
            if BB.get(kod) or BB.get(fk):
                try: bo = bilanco_ozet(BB.get(kod) or BB.get(fk))
                except Exception: bo = None
            U = {}
            for k in UK:
                try: U[k] = FN[k](r, fv=fv, t=t, bo=bo, rj=RJ, k=K.get(kod) or K.get(fk), ct=cot_kayit(kod) if pz in ("emtia", "kripto") else None,
                                  a=(AL_.get("varliklar") or {}).get(fk), s=_sp(fk), mk=MK_,
                                  ic=ICT_.get(kod) or ICT_.get(kod.replace(".US", "")), tk=_tk(fk))
                except Exception: U[k] = None
            kr = karar(kod, U, W, r, fv, RJ, HF, rejim)
            out[fk] = {"uzman": {k: (None if v is None else {"p": round(v[0], 2), "g": v[1][:3]}) for k, v in U.items()}, **kr}
            snap["kodlar"].append(fk); snap["fiyat"].append(_f(r.get("Fiyat"))); snap["gorus"].append(kr["gorus"]); snap["orta"].append(kr["komite"]["orta"])
            for k in UK: snap["puan"][k].append(None if U[k] is None else round(U[k][0], 2))
        bg = dt.date.fromisoformat(bugun)
        G["anlik"] = [s for s in G["anlik"] if s["tarih"] != bugun and tut(s, bg)] + [snap]
        sayim = {g: sum(1 for x in out.values() if x["gorus"] == g) for g in ("OLUMLU", "NÖTR", "OLUMSUZ")}
        json.dump({"zaman": simdi, "pz": pz, "uzmanlar": dict(UZMAN), "agirlik": W, "ic": IC, "rejim": rejim,
                   "egitim": {"goruntu": EG.get("goruntu"), "donem": EG.get("donem"), "dogrulama": EG.get("dogrulama"), "dersler": dersler(EG),
                              "ic_orta": ((EG.get("ic") or {}).get("tum") or {}).get("orta")} if EG else None, "ogrenme_olcum": max((v["n"] for d in IC.values() for v in d.values()), default=0),
                   "sayim": sayim, "hedge": {uf: {"adim": len((H.get("kiyas") or {}).get(uf) or []), "aktif": hedge_carpan(H, uf) is not None} for uf in UFUK_GUN},
                   "makro_fred": MK_, "alfa_acik": bool(AL_.get("acik")), "supurme_egitim": (EG.get("supurme") or {}).get("istatistik"),
                   "hafiza": sorted(({"imza": k, **v} for k, v in HF.items() if v["n"] >= 40), key=lambda x: x["isabet"])[:12],
                   "kurulumlar": sorted(({"kod": k_, **v_} for k_, v_ in (AL_.get("supurme") or {}).items() if v_.get("kurulum") or v_.get("izleniyor")),
                                       key=lambda x: -((x.get("kurulum") or {}).get("mc") or {}).get("beklenen_r", -9))[:30],
                   "varliklar": out}, open(os.path.join(cikti, "ekip10", f"{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        json.dump(G, open(os.path.join(cikti, "ekip10", f"gecmis_{pz}.json"), "w", encoding="utf-8"), separators=(",", ":"))
        json.dump(H, open(os.path.join(cikti, "ekip10", f"hedge_{pz}.json"), "w", encoding="utf-8"), separators=(",", ":"))
        print(pz, len(out), "varlık", sayim, "öğrenme ölçümü:", max((v["n"] for d in IC.values() for v in d.values()), default=0))


if __name__ == "__main__":
    a = sys.argv[1:] or ["cikti"]
    calistir(a[0], tuple(a[1:]) or PZ)
