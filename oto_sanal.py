# -*- coding: utf-8 -*-
"""Otomatik sanal hesaplar: sinyallere kendiliğinden giren paper-trading hesapları (gerçek para yok, emir gönderilmez).

İki bağımsız kaynak, her biri kendi hesaplarıyla:
- "firsat": normal Fırsatlar sisteminin işlemleri (bulten/firsat/<pz>/acik.json + gecmis.json). İşlem yaşam döngüsü (giriş, stop,
  kademeli hedefler, R) fırsat sisteminden birebir izlenir; hesap yalnız para yönetimini ekler.
- "fibo": FiboAyna sinyallerinin kendi defteri (bulten/fibo/kayit_<pz>.json).

Hesap kuralları (kullanıcının isteği):
- Yalnız puanı en az 65 olan sinyallere girilir (kullanıcı kararı).
- BIST: 100.000 TL, işlem başına 20.000 TL, aynı anda en çok 5 işlem (puanı en yüksek sinyaller).
- ABD ve emtia: 1.000 $, işlem başına 200 $, en çok 5.
- Kripto spot: 1.000 USDT, işlem başına 200 USDT, en çok 5; spotta açığa satış olmadığı için yalnız AL.
- Risk yöneticisi (hesap düzeyi): spot hesaplar yalnız AL; vadelide aynı yönde en çok 3 işlem; hesap tepeden %15 düşünce yalnız 75+ puan,
  %25 düşünce toparlanana dek yeni işlem yok. Özet: en büyük düşüş, kâr faktörü, ortalama R, en uzun kayıp serisi.
- Kripto vadeli (izole marjin): 1.000 USDT, işlem başına 200 USDT marjin, AL ve SAT. Kaldıraç ekip kararıyla işlem başına seçilir:
  5x / 10x / 20x içinden, stop gelirse marjinin en fazla yarısı gidecek (stop% × kaldıraç ≤ 0,5) ve tasfiye fiyatı stopun en az
  1,5 katı uzakta kalacak EN YÜKSEK kaldıraç. Hiçbiri uymuyorsa (stop çok uzak) işlem vadeliye girilmez. Sabit 20x'te tasfiye stoptan
  önce gelir: geçmiş testte işlemlerin yarıya yakını tasfiye oluyordu.
Komisyon: BIST %0,2 · ABD / emtia / kripto spot %0,1 · vadeli %0,05 (işlem tutarı üzerinden, giriş ve çıkış). Fonlama ücreti dahil değil.
Çıktı: bulten/oto/<kaynak>_<hesap>.json. Kullanım: python oto_sanal.py <cikti>"""
import datetime as dt
import json
import os
import sys

import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
HESAP = {
    "bist": {"piyasa": "bist", "para": "TL", "baslangic": 100_000.0, "tutar": 20_000.0, "maks": 5, "kom": 0.002, "vadeli": False},
    "abd": {"piyasa": "abd", "para": "USD", "baslangic": 1_000.0, "tutar": 200.0, "maks": 5, "kom": 0.001, "vadeli": False},
    "emtia": {"piyasa": "emtia", "para": "USD", "baslangic": 1_000.0, "tutar": 200.0, "maks": 5, "kom": 0.001, "vadeli": False},
    "kripto_spot": {"piyasa": "kripto", "para": "USDT", "baslangic": 1_000.0, "tutar": 200.0, "maks": 5, "kom": 0.001, "vadeli": False},
    "kripto_vadeli": {"piyasa": "kripto", "para": "USDT", "baslangic": 1_000.0, "tutar": 200.0, "maks": 5, "kom": 0.0005, "vadeli": True},
}
MIN_PUAN = 65.0      # kullanıcı kararı: fırsat sayılması için en az 65 puan (puanı olmayan sinyale girilmez)
KALDIRAC = (20, 10, 5)
MMR = 0.005          # bakım marjini (tasfiye hesabı)
STOP_MARJIN = 0.5    # stopta marjinin en fazla yarısı
TASFIYE_PAY = 1.5    # tasfiye mesafesi ≥ 1,5 × stop mesafesi
# Risk yöneticisinin portföy kuralları (hesap düzeyinde):
AYNI_YON_MAKS = 3    # vadelide aynı yönde en çok 3 işlem (hepsi aynı piyasa hareketine bağlı olmasın)
FREN_1, FREN_2 = -0.15, -0.25   # tepeden düşüş %15'i geçerse yalnız 75+ puan; %25'i geçerse yeni işlem yok (toparlanana dek)


RISK_MAKS = 0.01     # kullanıcı kararı (21.12.2026, EDEN −20 $ → "10 dolar en fazla"; önce 06.12: %2): bir işlem stopta hesabın en çok %1ini (1.000 $ hesapta 10 $) kaybettirebilir


def riskli_tutar(tutar_maks, ozk, risk_yuzde, L=1):
    """İşlem tutarı (marjin): stop gelirse kayıp = tutar × kaldıraç × stop mesafesi ≤ RISK_MAKS × özkaynak. Tutar en çok hesabın sabit
    işlem tutarı. Strateji kuralları (giriş / stop / hedef) değişmez; yalnız büyüklük stop mesafesine göre ayarlanır. → (tutar, atlama nedeni)"""
    if not risk_yuzde or risk_yuzde <= 0 or not ozk or ozk <= 0: return tutar_maks, None
    t = min(tutar_maks, RISK_MAKS * ozk / (risk_yuzde * (L or 1)))
    if t < 0.1 * tutar_maks: return None, f"stop çok geniş (%{risk_yuzde * 100:.1f}): %{RISK_MAKS * 100:.0f} risk sınırında pozisyon anlamsız küçük"
    return round(t, 2), None


# KULLANICI KARARI (07–09.12.2026; XAUT −23,8 $, XRP −26,4 $, BNB −16,5 $, INVES −%5,8):
# - Kripto vadeli: işlem başı zarar 10–15 $'ı geçmez. Büyüklük stopta ≈10 $ kaybedecek şekilde (komisyon + kayma payı dahil) seçilir;
#   canlı fiyatla zarar 15 $'a ulaşan pozisyon stop beklenmeden kapanır (5 dk'lık denetim arasında stopu aşan sıçramalar için).
#   Kaldıraç: aynı dolar riskte EN DÜŞÜK uygun kaldıraç (marjin ≤ işlem tutarı, tasfiye ≥ 1,5 × stop) → 20x yalnız çok dar stopta.
# - BIST (günlük işlemler): bir pozisyon girişten %5'ten fazla zarar ettiyse stop beklenmeden kapanır.
# Strateji kuralları (giriş, stop, hedef) değişmez; yalnız büyüklük ve acil çıkış eklenir. FiboAyna kodu / çizimi değişmez.
VADELI_RISK_USD = 10.0
VADELI_TAVAN_USD = 15.0
VADELI_KAYMA = 0.002          # stop emri piyasadan dolar: ≈%0,2 kayma payı
BIST_TAVAN = 0.05
KALDIRAC_SIRA = (1, 2, 3, 5, 10, 20)


def vadeli_boyut(risk_yuzde, kom, tutar_maks, ozk=None, sabit_L=None):
    """Dolar riskine göre vadeli büyüklük → (tutar=marjin, kaldıraç, atlama nedeni).
    Stopta kayıp = notional × (stop% + 2·komisyon + kayma) ≤ min(VADELI_RISK_USD, RISK_MAKS × özkaynak)."""
    if not risk_yuzde or risk_yuzde <= 0: return None, None, "stop yok"
    hedef = VADELI_RISK_USD if not ozk else min(VADELI_RISK_USD, RISK_MAKS * ozk)
    notional = hedef / (risk_yuzde + 2 * kom + VADELI_KAYMA)
    for L in ((sabit_L,) if sabit_L else KALDIRAC_SIRA):
        if notional / L <= tutar_maks and (1.0 / L - MMR) >= TASFIYE_PAY * risk_yuzde:
            t = round(notional / L, 2)
            if t < 5.0: return None, None, "pozisyon çok küçük (5 USDT marjinin altında)"
            return t, L, None
    return None, None, f"stop çok uzak (%{risk_yuzde * 100:.1f}): {hedef:g} $ riskle güvenli kaldıraç yok"


def tavan_asildi(p, f, H, ad=None):
    """Canlı fiyat f'de pozisyon zarar tavanını aştı mı → çıkış nedeni ya da None."""
    if not f or not p.get("giris"): return None
    hareket = (f / p["giris"] - 1) * p["yon"]
    if H.get("vadeli"):
        L = p.get("kaldirac") or 1; kl = p.get("kalan", 0.5 if p.get("h1") else 1.0)
        zarar = -p["tutar"] * L * hareket * kl + p["tutar"] * L * H.get("kom", 0.0005) * 2
        if zarar >= VADELI_TAVAN_USD: return f"zarar tavanı: {zarar:.1f} $ ≥ {VADELI_TAVAN_USD:g} $ (stop beklenmedi)".replace(".", ",")
    elif H.get("piyasa") == "bist" and hareket <= -BIST_TAVAN:
        return f"zarar tavanı: %{-hareket * 100:.1f} ≥ %{BIST_TAVAN * 100:.0f} (stop beklenmedi)".replace(".", ",")
    return None


def kaldirac_sec(stop_yuzde):
    for L in KALDIRAC:
        if stop_yuzde * L <= STOP_MARJIN and (1.0 / L - MMR) >= TASFIYE_PAY * stop_yuzde:
            return L
    return None


KLON = os.environ.get("DURUM_KLON", "")   # iş başında klonlanan bulten dalı: ham GitHub önbelleğinden (≈5 dk) daha taze


def _yerel(yol):
    f = os.path.join(KLON, yol) if KLON else ""
    if f and os.path.exists(f):
        try: return __import__("sifre").acik(json.load(open(f, encoding="utf-8")))
        except Exception: return None
    return None


def _al(yol):
    y = _yerel(yol)
    if y is not None: return y
    try:
        r = requests.get(HAM + yol, timeout=30)
        return __import__("sifre").acik(r.json()) if r.status_code == 200 else None   # FiboAyna dosyaları şifreliyse açılır
    except Exception:
        return None


def kaynak_islemler(kaynak, pz):
    """Kaynağın işlemleri tek biçimde: {id, kod, yon, giris, risk_yuzde, puan, acilis, acik, R_simdi, R_son, sebep}"""
    out = {}
    if kaynak == "firsat":
        acik = _al(f"firsat/{pz}/acik.json") or []; gec = _al(f"firsat/{pz}/gecmis.json") or []
        for x in list(gec) + list(acik):
            try:
                g, st = float(x["giris"]), float(x.get("stop_ilk") or x["stop"])
                risk = abs(g - st)
                if not (g > 0 and risk > 0): continue
                yon = int(x.get("yon", 1)); kalan = float(x.get("kalan", 1) or 0); Rr = float(x.get("R") or 0)
                son = x.get("son_fiyat")
                Rs = Rr + (kalan * (float(son) - g) * yon / risk if son is not None and kalan > 0 else 0.0)
                kapali = x.get("durum") != "açık"
                out[x["id"]] = {"id": x["id"], "kod": x["kod"], "yon": yon, "giris": g, "risk_yuzde": risk / g, "puan": x.get("puan"),
                                "acilis": x.get("acilis_utc") or x.get("olusma"), "acik": not kapali, "R_simdi": Rs,
                                "R_son": Rr if kapali else None, "sebep": x.get("sebep"), "ad": x.get("kurulum"),
                                # kademeli kâr alma: H1'de %50, H2'de %30, H3'te %20 kapanır; H1'den sonra stop girişe çekilir
                                "kalan": kalan, "R_gercek": Rr, "asama": int(x.get("asama") or 0), "stop_guncel": float(x["stop"]),
                                "hedefler": [float(h) for h in (x.get("hedef") or [])], "paylar": [0.5, 0.3, 0.2]}
            except Exception:
                continue
    elif kaynak.startswith("ejma") or kaynak.startswith("major"):   # EMA 8-13-21 + JMA 55 canlı kaydı (ema_jma_canli.py / majors_canli.py)
        tf = kaynak[4:] if kaynak.startswith("ejma") else kaynak[5:]
        K = _al(f"ejma/kayit_{pz}_{tf}.json" if kaynak.startswith("ejma") else f"ejma/kayit_major_{tf}.json") or {}
        for x in K.get("acik", []) + K.get("kapali", []):
            kap = x.get("durum") == "kapandı"
            out[x["id"]] = {"id": x["id"], "kod": x["kod"], "yon": int(x.get("yon", 1)), "giris": float(x["giris"]), "risk_yuzde": float(x["risk_yuzde"]), "puan": x.get("puan", 70),
                            "acilis": x.get("acilis"), "acik": not kap, "R_simdi": x.get("R", 0.0), "R_son": x.get("R") if kap else None,
                            "sebep": x.get("sebep"), "ad": x.get("ad")}
    elif kaynak == "klasik":   # klasik tek kurallı botlar (klasik_canli.py): yalnız sıkı sınamayı geçen strateji × piyasa
        K = _al(f"klasik/kayit_{pz}.json") or {}
        for x in K.get("acik", []) + K.get("kapali", []):
            kap = x.get("durum") == "kapandı"
            out[x["id"]] = {"id": x["id"], "kod": x["kod"], "yon": int(x.get("yon", 1)), "giris": float(x["giris"]), "risk_yuzde": float(x["risk_yuzde"]),
                            "puan": x.get("puan", 70), "acilis": x.get("acilis"), "acik": not kap, "R_simdi": x.get("R", 0.0), "R_son": x.get("R") if kap else None,
                            "sebep": x.get("sebep"), "ad": x.get("ad")}
    elif kaynak == "teknik":   # 12.12.2026 teknik fabrika (teknik_canli.py): yalnız GÜNCEL kararı "geçti" olan stratejinin sinyali; spot → yalnız uzun
        K = _al(f"teknik/kayit_{pz}_G.json") or {}
        gecti = {s.get("id") for s in (K.get("stratejiler") or []) if s.get("karar") == "geçti"}
        for x in K.get("acik", []) + K.get("kapali", []):
            if x.get("sid") not in gecti and x.get("durum") != "kapandı": continue
            if int(x.get("yon", 1)) < 0: continue
            kap = x.get("durum") == "kapandı"
            try: g = float(x["giris"]); ry = float(x.get("risk_yuzde") or abs(g - float(x["stop"])) / g)
            except Exception: continue
            out[x["id"]] = {"id": x["id"], "kod": x["kod"], "yon": 1, "giris": g, "risk_yuzde": ry, "puan": 70, "acilis": x.get("acilis"),
                            "acik": not kap, "R_simdi": x.get("R", 0.0), "R_son": x.get("R") if kap else None, "sebep": x.get("sebep"), "ad": x.get("ad")}
    elif kaynak == "ict":   # ICT eğitim serisi kuralları (ict_canli.py): yalnız sınamayı geçen kural × piyasa × zaman dilimi × yön
        for tf in ("G", "4S", "1S", "5D"):
            K = _al(f"ict/kayit_{pz}_{tf}.json") or {}
            for x in K.get("acik", []) + K.get("kapali", []):
                if not x.get("oto"): continue
                kap = x.get("durum") == "kapandı"
                out[x["id"]] = {"id": x["id"], "kod": x["kod"], "yon": int(x.get("yon", 1)), "giris": float(x["giris"]), "risk_yuzde": float(x["risk_yuzde"]),
                                "puan": x.get("puan", 70), "acilis": x.get("acilis"), "acik": not kap, "R_simdi": x.get("R", 0.0),
                                "R_son": x.get("R") if kap else None, "sebep": x.get("sebep"), "ad": x.get("ad"),
                                # 2R'de yarısı kapanır, stop girişe çekilir (Bölüm 18 mekanik çıkış)
                                "kalan": float(x.get("kalan", 1.0)), "R_gercek": float(x.get("R_gercek", 0.0)), "asama": int(x.get("asama", 0)),
                                "stop_guncel": float(x.get("stop_guncel") or x["stop"]), "hedefler": [float(h) for h in (x.get("hedefler") or [])],
                                "paylar": [0.5, 0.5]}
    else:
        K = _al(f"fibo/kayit_{pz}.json") or {}
        for x in K.get("acik", []) + K.get("kapali", []):
            if x.get("giris") is None: continue          # giriş ertesi açılışta dolacak
            yon = -1 if x.get("yon") == "sat" else 1
            g, st = float(x["giris"]), float(x["stop"]); risk = (g - st) * yon
            if not risk > 0: continue
            kapali = "sonuc_tarih" in x
            out[x["id"]] = {"id": x["id"], "kod": x["kod"], "yon": yon, "giris": g, "risk_yuzde": risk / g, "puan": x.get("puan"),
                            # giriş (ertesi açılış) başlangıçtan sonraysa hesaba alınır
                            "acilis": x.get("giris_tarih") or x.get("tarih"), "acik": not kapali, "R_simdi": x.get("R") if kapali else x.get("anlik_R"),
                            "R_son": x.get("R") if kapali else None, "sebep": x.get("neden"), "ad": x.get("ad")}
    return out


def _pnl(p, R, H):
    """İşlemin kâr/zararı (para) ve sonuç: R × risk% = fiyat getirisi; vadelide × kaldıraç, kayıp marjinle sınırlı."""
    r = (R or 0.0) * p["risk_yuzde"]
    L = p.get("kaldirac") or 1
    brut = p["tutar"] * max(-1.0, r * L)
    kom = p["tutar"] * L * H["kom"] * 2
    return brut - kom


def _fon(p, R):
    """Vadeli pozisyonun bugüne kadarki toplam fonlaması (artı = ödenen) ve Binance alanları (işaret, tasfiye, büyüklük, süre)."""
    try:
        import vadeli_sim as VS
        fiyat = p["giris"] * (1 + p["yon"] * (R or 0.0) * p["risk_yuzde"])
        VS.isle(p, fiyat)
    except Exception as x:
        print("fonlama", p.get("kod"), str(x)[:60])
    return p.get("fonlama", 0.0)


# Elle kapatılan pozisyonlar (kullanıcı isteği): bir sonraki çalışmada o anki fiyattan kapanır.
ELLE_KAPAT = {"firsat_kripto_vadeli": {"WBTC/USDT"}}
# Hatalı alınmış (eski sinyal fiyatından) pozisyonlar: kâr/zarar yazılmadan iptal, marjin iade
ELLE_IPTAL = {"firsat_kripto_vadeli": {"ENSO/USDT"}}


def _kaynak_R(p, x_R, x=None):
    """Hesap sinyale geç girdiyse (giriş = o anki fiyat), sinyalin R'si hesabın kendi giriş/stop mesafesine çevrilir.
    Kaynak kademeli kâr aldıysa (x: R_gercek, kalan) toplam R bir fiyata karşılık gelmez: yalnız KALAN kısmın R'si fiyata
    çevrilir, hesabın kendi kesinleşmiş kârına (p["R_gercek"]) ve kalan payına (p["kalan"]) eklenir."""
    if x_R is None or "kaynak_giris" not in p: return x_R
    xg, xk = float((x or {}).get("R_gercek") or 0.0), float((x or {}).get("kalan") if (x or {}).get("kalan") is not None else 1.0)
    if xk <= 1e-9: return float(p.get("R_gercek") or 0.0)            # kaynakta pozisyonun tamamı kademelerle kapandı
    fiyat = p["kaynak_giris"] * (1 + p["yon"] * ((x_R - xg) / xk) * p["kaynak_risk"])
    return float(p.get("R_gercek") or 0.0) + float(p.get("kalan", 1.0)) * p["yon"] * (fiyat / p["giris"] - 1) / p["risk_yuzde"]


def _kademe_esitle(p, x):
    """Geç girilmiş pozisyonda kaynağın kademeli kâr almasını FİYAT olarak uygular: kaynak hangi payı hangi hedef fiyatında
    kapattıysa hesap da aynı payı o fiyattan kapatır; stop kaynağın yeni stop FİYATINA taşınır (ör. başabaş = kaynağın girişi)."""
    a0, a1 = int(p.get("asama") or 0), int(x.get("asama") or 0)
    if a1 <= a0 or "kalan" not in x: return
    pay = max(0.0, float(p.get("kalan", 1.0)) - float(x["kalan"])); hed = x.get("hedefler") or []
    pl = x.get("paylar") or []; w = [pl[k] if k < len(pl) else 1.0 for k in range(a0, a1)]; tw = sum(w) or 1.0
    rg = float(p.get("R_gercek") or 0.0)
    for k, wk in zip(range(a0, a1), w):          # her kademenin payı kaynağın planındaki oranla (ör. fırsat 50/30/20)
        h = hed[k] if k < len(hed) else None
        if h: rg += pay * wk / tw * p["yon"] * (h / p["giris"] - 1) / p["risk_yuzde"]
    p.update({"R_gercek": round(rg, 4), "kalan": float(x["kalan"]), "asama": a1, "hedefler": hed})
    if x.get("stop_guncel"): p["stop_guncel"] = float(x["stop_guncel"])
# Vadeli sözleşmesi olmayan sarılı coinler: vadeli hesaba alınmaz (gerçekte açılamayacak işlem)
VADELISIZ = {"WBTC", "WETH", "WBETH", "WSOL", "WBNB", "STETH", "WSTETH", "CBBTC", "BTCB", "FDUSD", "USDC", "TUSD"}


_VADELI = {}


def vadeli_var(baz):
    """Coinin gerçekten sürekli vadeli sözleşmesi var mı (OKX USDT-SWAP ya da Hyperliquid)? Yoksa vadeli hesap o coinde işlem
    açamaz (ör. KORUB: Binance'te spot ETF token'ı, vadelisi yok). Liste hiç alınamazsa engel konmaz."""
    if "k" not in _VADELI:
        k = set(); ok = False
        try:
            for x in requests.get("https://www.okx.com/api/v5/public/instruments?instType=SWAP", timeout=15).json().get("data", []):
                b, q = x["instId"].split("-")[:2]
                if q == "USDT" and x.get("state", "live") == "live": k.add(b.upper())
            ok = True
        except Exception as ex: print("OKX sözleşme listesi alınamadı:", str(ex)[:60])
        try:
            for u in requests.post("https://api.hyperliquid.xyz/info", json={"type": "meta"}, timeout=15).json().get("universe", []):
                if not u.get("isDelisted"):
                    n = str(u["name"]); k.add(n.upper())
                    if n.startswith("k") and n[1:].isupper(): k.add(n[1:])     # kPEPE = 1000 PEPE sözleşmesi
            ok = True
        except Exception as ex: print("Hyperliquid sözleşme listesi alınamadı:", str(ex)[:60])
        _VADELI["k"] = k if ok else None
    return True if _VADELI["k"] is None else str(baz).split("/")[0].upper() in _VADELI["k"]


SAPMA_MAKS = 0.10   # vadeli işaret / ikinci borsa spot fiyatı ana spottan bundan fazla saparsa kullanılmaz (ör. OKX QNT vadeli 54$ / spot 112$)
_ANLIK = {}   # canlı stop / kalkan denetimi fiyatları (model portföyün _CANLI önbelleğinden ayrı: biçimleri farklı)
# BTC KALKANI (btc_kalkan_test.py ile sınandı: 1 saatte %2,5 ya da 4 saatte %4 TERS BTC hareketinde altcoin pozisyonunu kapatmak
# işlem başı getiriyi artırdı; daha hassas eşikler zarar verdi). Kapanmış 1 saatlik mumlarla; tetik mumundan önce açılmış pozisyonlar kapanır.
KALKAN_1S, KALKAN_4S = 0.025, 0.04
_KALKAN = {}


def btc_kalkan():
    """→ {"yon": +1 (BTC sert yükseldi: kısalar kapanır) / −1 (sert düştü: uzunlar kapanır) / 0, "t": tetik mumunun kapanışı (ISO), "neden"}"""
    if "v" in _KALKAN: return _KALKAN["v"]
    v = {"yon": 0}
    try:
        d = requests.get("https://www.okx.com/api/v5/market/candles?instId=BTC-USDT&bar=1H&limit=8", timeout=15).json().get("data", [])
        d = sorted(([int(x[0]), float(x[4]), x[8]] for x in d), key=lambda z: z[0])
        d = [x for x in d if x[2] == "1"]            # yalnız kapanmış mumlar
        if len(d) >= 5:
            c = [x[1] for x in d]; r1, r4 = c[-1] / c[-2] - 1, c[-1] / c[-5] - 1
            t = dt.datetime.fromtimestamp(d[-1][0] / 1000 + 3600, dt.timezone.utc).isoformat(timespec="minutes")
            for r, e, ad in ((r1, KALKAN_1S, "1 saatte"), (r4, KALKAN_4S, "4 saatte")):
                if abs(r) >= e:
                    v = {"yon": 1 if r > 0 else -1, "t": t, "neden": f"BTC kalkanı: BTC {ad} {'+' if r > 0 else '−'}%{abs(r) * 100:.1f}".replace(".", ",")}; break
            v["r1"], v["r4"] = round(r1, 4), round(r4, 4)
    except Exception as ex:
        print("BTC kalkanı verisi alınamadı:", str(ex)[:80])
    _KALKAN["v"] = v
    if v["yon"]: print(v["neden"], "· tetik", v["t"])
    return v


def kalkan_vurdu(p, pz):
    """Pozisyon kalkanla kapanmalı mı: kripto, BTC dışı, tetikten önce açılmış, BTC hareketine TERS yönde."""
    if pz != "kripto" or str(p["kod"]).split("/")[0].upper() == "BTC": return None
    k = btc_kalkan()
    if not k["yon"] or p.get("yon", 1) != -k["yon"]: return None
    return k["neden"] if str(p.get("acilis") or "") < k["t"] else None


def anlik_fiyat(kod, pz, vadeli):
    """Sunucunun canlı fiyat dosyaları (kripto 5 dk, diğerleri 15 dk): stop kaynağın bir sonraki taramasını beklemeden yakalansın."""
    if pz not in _ANLIK:
        _ANLIK[pz] = _al(f"canli/{pz}.json") or {}
        if pz == "kripto":   # işin içinden doğrudan OKX: vadeli işaret + spot (dosya 5 dk'dan eski olabilir)
            try:
                C = _ANLIK[pz]; C.setdefault("isaret", {}); C.setdefault("fiyat", {})
                ref = {b: float(v[0]) for b, v in C["fiyat"].items() if v and v[0]}      # sunucu dosyası (Binance spot)
                for x in requests.get("https://www.okx.com/api/v5/market/tickers?instType=SPOT", timeout=15).json().get("data", []):
                    b, q = x["instId"].split("-")
                    if q != "USDT" or not float(x["last"] or 0) > 0: continue
                    if b in ref and abs(float(x["last"]) / ref[b] - 1) > SAPMA_MAKS: continue   # aynı kısaltma, farklı coin
                    C["fiyat"][b] = [float(x["last"])]
                for x in requests.get("https://www.okx.com/api/v5/public/mark-price?instType=SWAP", timeout=15).json().get("data", []):
                    b, q = x["instId"].split("-")[:2]
                    sp = (C["fiyat"].get(b) or [None])[0]
                    if q != "USDT" or not float(x["markPx"] or 0) > 0: continue
                    if sp and abs(float(x["markPx"]) / sp - 1) > SAPMA_MAKS: continue          # vadeli spottan %10+ sapıyor: sözleşme uyumsuz
                    C["isaret"][b] = float(x["markPx"])
            except Exception as ex:
                print("OKX canlı fiyat alınamadı:", str(ex)[:80])
            try:   # 12.12.2026: Binance'in kendi işaret fiyatları (Oracle sunucusu, 5 dk'da bir) — yalnız Binance vadelide olan coinler için
                I_ = _al("vadeli_mum/isaret.json") or {}
                if I_.get("isaret") and (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(I_["zaman"])).total_seconds() < 15 * 60:
                    for b, px in I_["isaret"].items():
                        sp = (C["fiyat"].get(b) or [None])[0]
                        if b not in C["isaret"] and not (sp and abs(px / sp - 1) > SAPMA_MAKS): C["isaret"][b] = float(px)
            except Exception as ex:
                print("Binance işaret fiyatı (Oracle) okunamadı:", str(ex)[:80])
    C = _ANLIK[pz]
    if pz == "kripto":
        b = str(kod).split("/")[0]
        sp = ((C.get("fiyat") or {}).get(b) or [None])[0]
        if vadeli and b in (C.get("isaret") or {}) and not (sp and abs(float(C["isaret"][b]) / sp - 1) > SAPMA_MAKS): return float(C["isaret"][b])
        v = (C.get("fiyat") or {}).get(b); return float(v[0]) if v else None
    v = (C.get("fiyat") or {}).get(kod); return float(v[0]) if v else None


def _kar_koru(p, vadeli=True):
    """Pozisyon yönetim motorunun kâr koruması (kullanıcı kararı 11.12.2026: bütün oto hesaplarda; stratejilerin sinyal kuralları
    değişmez, yalnız hesabın stopu sıkılaşır). Vadeli: +5 $ kârda stop başabaşa, +10 $ ve üstünde kârın yarısı kilitli.
    Spot / BIST: pozisyonun %2,5'i kârda başabaş, %5'i ve üstünde kârın yarısı kilitli. Kilit asla gevşemez (p["kilit"])."""
    k = p.get("kar_simdi") or 0; y = p["yon"]; g = p["giris"]; L = p.get("kaldirac") or 1; kl = p.get("kalan", 1.0) or 1.0
    e1, e2 = (5.0, 10.0) if vadeli else (0.025 * p["tutar"], 0.05 * p["tutar"])
    yeni = None
    # o anki fiyat R'den (12.12.2026 düzeltme): eskiden kar_simdi (kesinleşmiş kademe kârı + komisyon + fonlama dahil) kalan paya
    # bölünüyordu → kademeli kâr alınmış pozisyonda fiyat şişiyor, kilit güncel fiyatın ötesine konup pozisyon olmayan fiyattan kapanıyordu
    r = p.get("risk_yuzde") or 0
    if r and p.get("R_simdi") is not None: f = g * (1 + y * ((float(p["R_simdi"]) - float(p.get("R_gercek") or 0)) / kl) * r)
    else: f = g * (1 + y * (k / (p["tutar"] * L * kl)))   # R yoksa (eski kayıt) kâr tutarından yaklaşık
    if k >= e2 and f is not None and (f - g) * y > 0:
        yeni = g + (f - g) * 0.5                            # kârın yarısı kilitli (fiyat hareketinin yarısı)
    elif k >= e1: yeni = g * (1 + y * 0.001)
    if yeni is not None and f is not None and (f - yeni) * y <= 0: yeni = None   # kilit asla güncel fiyatın ötesine konmaz
    if yeni is not None and (p.get("kilit") is None or (yeni - p["kilit"]) * y > 0): p["kilit"] = round(yeni, 10)
    if p.get("kilit") is not None:
        st = p.get("stop_guncel") or p.get("stop") or g * (1 - y * p.get("risk_yuzde", 0.05))
        if (p["kilit"] - st) * y > 0: p["stop_guncel"] = p["kilit"]; p["korundu"] = True


GUNLUK_ZARAR = 0.02   # bir günde kapanan işlemlerin zararı başlangıç sermayesinin %2'sini geçerse o gün yeni işlem yok (vadeli 20 $, BIST 2.000 TL)
ARD_KAYIP, MOLA_SAAT = 3, 12


def cro_engel(S, baslangic, simdi_iso):
    """Baş Risk Sorumlusu kuralları (masa ile aynı; bütün oto hesaplar): günlük zarar sınırı, art arda kayıpta mola. → neden ya da None"""
    bugun = simdi_iso[:10]; kp = S.get("kapali") or []
    gz = sum(p.get("kar") or 0 for p in kp if str(p.get("kapanis", ""))[:10] == bugun)
    if gz <= -GUNLUK_ZARAR * baslangic: return f"günlük zarar sınırı doldu ({gz:,.0f}; sınır sermayenin %{GUNLUK_ZARAR * 100:.0f}'si)"
    son = kp[-ARD_KAYIP:]
    if len(son) == ARD_KAYIP and all((p.get("kar") or 0) < 0 for p in son):
        try:
            t = dt.datetime.fromisoformat(str(son[-1]["kapanis"]))
            if (dt.datetime.fromisoformat(simdi_iso) - t).total_seconds() < MOLA_SAAT * 3600: return f"art arda {ARD_KAYIP} kayıp: {MOLA_SAAT} saat mola"
        except Exception: pass
    return None


YON = {}   # strateji yöneticisinin kararları (strateji_yoneticisi.py): {hesap: {durum, neden, engelli_kurulum}}


def guncelle(onceki, kaynak, ad, H, I, simdi):
    S = onceki if isinstance(onceki, dict) and onceki.get("hesap") == ad else {
        "kaynak": kaynak, "hesap": ad, "para": H["para"], "baslangic": H["baslangic"], "nakit": H["baslangic"],
        "acik": [], "kapali": [], "egri": [], "alinan": [], "baslama": simdi[:10]}
    # 1) açık pozisyonları güncelle / kapat
    eski_ac = {p["id"] for p in S["acik"]}; n_kap0 = len(S["kapali"])
    kalan = []
    yk = YON.get(f"{kaynak}_{ad}") or {}; S["yonetici"] = {k: yk.get(k) for k in ("durum", "neden", "tarih")} if yk else None
    for p in S["acik"]:
        x = I.get(p["id"])
        if yk.get("durum") == "kapalı":   # strateji yöneticisi hesabı kapattı: canlı fiyattan (yoksa son ölçümden) kapat
            f = anlik_fiyat(p["kod"], H["piyasa"], H["vadeli"])
            kl, rg = p.get("kalan", 1.0), p.get("R_gercek", 0.0)
            Rk = rg + kl * (f / p["giris"] - 1) * p["yon"] / p["risk_yuzde"] if f else (x or {}).get("R_simdi", p.get("R_simdi"))
            x = {**(x or {}), "acik": False, "R_son": Rk, "R_simdi": Rk, "sebep": "strateji yöneticisi: hesap kapatıldı"}
        if H["vadeli"] and not vadeli_var(p["kod"]):   # gerçekte açılamazdı: girişten iptal, marjin iade
            S["nakit"] += p["tutar"]; S.setdefault("atlanan", []).append({"id": p["id"], "kod": p["kod"], "neden": "iptal: coinin vadeli sözleşmesi yok (gerçekte açılamazdı)"})
            continue
        if p["kod"] in ELLE_IPTAL.get(f"{kaynak}_{ad}", ()) and str(p.get("acilis", "")) < "2026-12-05T15":
            S["nakit"] += p["tutar"]; S.setdefault("atlanan", []).append({"id": p["id"], "kod": p["kod"], "neden": "iptal: sinyalin eski giriş fiyatından alınmıştı (hatalı kâr)"})
            continue
        if x is not None and "kaynak_giris" in p:
            _kademe_esitle(p, x)
            x = {**x, "R_simdi": _kaynak_R(p, x.get("R_simdi"), x), "R_son": _kaynak_R(p, x.get("R_son"), x)}
        if p["kod"] in ELLE_KAPAT.get(f"{kaynak}_{ad}", ()):
            R = (x or {}).get("R_simdi", p.get("R_simdi"))
            pnl = _pnl(p, R, H)
            if H["vadeli"]: pnl -= _fon(p, R)
            S["nakit"] += p["tutar"] + pnl
            S["kapali"].append({**p, "R": R, "kar": round(pnl, 2), "getiri": round(pnl / p["tutar"], 4), "sebep": "elle kapatıldı", "kapanis": simdi})
            continue
        if x is not None and x["acik"]:
            kn = kalkan_vurdu(p, H["piyasa"]); f = anlik_fiyat(p["kod"], H["piyasa"], H["vadeli"]) if kn else None
            if kn and f:
                kl, rg = p.get("kalan", 1.0), p.get("R_gercek", 0.0)
                x = {**x, "acik": False, "R_son": rg + kl * (f / p["giris"] - 1) * p["yon"] / p["risk_yuzde"], "sebep": f"{kn} (çıkış {f:g})"}
        if x is not None and x["acik"]:   # kaynak hâlâ açık diyor ama canlı fiyat stopu geçtiyse hemen kapat (stoptan)
            f = anlik_fiyat(p["kod"], H["piyasa"], H["vadeli"])
            st = p.get("stop_guncel") or p.get("stop") or p["giris"] * (1 - p["yon"] * p["risk_yuzde"])
            if p.get("kilit") is not None and (p["kilit"] - st) * p["yon"] > 0: st = p["kilit"]   # kâr kilidi kaynağın stopundan sıkıysa o geçerli
            if f and (f - st) * p["yon"] <= 0:
                kl, rg = p.get("kalan", 1.0), p.get("R_gercek", 0.0)
                Rs = rg + kl * (st / p["giris"] - 1) * p["yon"] / p["risk_yuzde"]
                x = {**x, "acik": False, "R_son": Rs, "sebep": ("başabaş stop" if p.get("asama") else "stop") + f" (canlı fiyat {f:g})"}
        if x is not None and x["acik"] and (H["vadeli"] or H["piyasa"] == "bist"):   # zarar tavanı (kullanıcı kararı)
            f = anlik_fiyat(p["kod"], H["piyasa"], H["vadeli"]); tn = tavan_asildi(p, f, H)
            if tn:
                kl, rg = p.get("kalan", 1.0), p.get("R_gercek", 0.0)
                x = {**x, "acik": False, "R_son": rg + kl * (f / p["giris"] - 1) * p["yon"] / p["risk_yuzde"], "sebep": f"{tn} · çıkış {f:g}"}
        if x is None: kalan.append(p); continue          # kaynak geçici olarak okunamadı
        if not x["acik"]:
            pnl = _pnl(p, x["R_son"], H)
            if H["vadeli"]: pnl -= _fon(p, x["R_son"])                   # gerçek fonlama ödemeleri (Binance / OKX geçmişi)
            S["nakit"] += p["tutar"] + pnl
            S["kapali"].append({**p, "R": x["R_son"], "kar": round(pnl, 2), "getiri": round(pnl / p["tutar"], 4), "sebep": x.get("sebep"), "kapanis": simdi})
        else:
            if "kalan" in x and "kaynak_giris" not in p:   # kaynak kademeli kâr aldıysa hesap da aynı payları kapatmış sayılır
                p.update({"kalan": x["kalan"], "R_gercek": x["R_gercek"], "asama": x["asama"], "stop_guncel": x["stop_guncel"], "hedefler": x["hedefler"]})
            p["R_simdi"] = x["R_simdi"]; p["kar_simdi"] = round(_pnl(p, x["R_simdi"], H) - (_fon(p, x["R_simdi"]) if H["vadeli"] else 0), 2)
            _kar_koru(p, H["vadeli"])    # kullanıcı kararı: masanın kâr koruması bütün oto hesaplarda
            kalan.append(p)
    S["acik"] = kalan
    # 2) yeni girişler: kaynakta açık, hesaba daha önce alınmamış, en yüksek puanlı; boş yer ve nakit kadar
    alinan = set(S["alinan"])
    aday = [x for x in I.values() if x["acik"] and x["id"] not in alinan and x["acilis"] and str(x["acilis"])[:10] >= S["baslama"]
            and x["puan"] is not None and float(x["puan"]) >= MIN_PUAN]
    if not H["vadeli"]: aday = [x for x in aday if x["yon"] == 1]     # spot hesaplarda açığa satış yok (yalnız kripto vadeli)
    if yk.get("durum") in ("kapalı", "askıda"): aday = []
    elif yk.get("durum") == "temkinli": aday = [x for x in aday if float(x["puan"]) >= 75]
    if yk.get("engelli_kurulum"): aday = [x for x in aday if x.get("ad") not in yk["engelli_kurulum"]]
    # düşüş freni: hesabın tepeden düşüşü
    ozk0 = S["nakit"] + sum(p["tutar"] + (p.get("kar_simdi") or 0) for p in S["acik"])
    tepe0 = max([H["baslangic"]] + [v for _, v in S["egri"]]); dd0 = ozk0 / tepe0 - 1
    S["fren"] = None
    if dd0 <= FREN_2: aday = []; S["fren"] = f"Hesap tepeden %{-dd0 * 100:.0f} düştü: toparlanana dek yeni işlem açılmıyor."
    elif dd0 <= FREN_1: aday = [x for x in aday if float(x["puan"]) >= 75]; S["fren"] = f"Hesap tepeden %{-dd0 * 100:.0f} düştü: yalnız 75+ puanlı sinyaller."
    S["cro"] = cro_engel(S, H["baslangic"], simdi)
    if S["cro"]: aday = []
    aday.sort(key=lambda x: -(x["puan"] or 0))
    for x in aday:
        if len(S["acik"]) >= H["maks"] or S["nakit"] < H["tutar"]:   # şartları geçti ama yer yok: sonra eski fiyatla girilmesin diye atlanır
            alinan.add(x["id"]); S.setdefault("atlanan", []).append({"id": x["id"], "kod": x["kod"], "neden": f"hesap dolu ({len(S['acik'])}/{H['maks']} işlem)"}); continue
        if any(p["kod"] == x["kod"] for p in S["acik"]):
            alinan.add(x["id"]); S.setdefault("atlanan", []).append({"id": x["id"], "kod": x["kod"], "neden": "aynı varlıkta açık işlem var"}); continue
        if H["vadeli"] and (str(x["kod"]).split("/")[0].upper() in VADELISIZ or not vadeli_var(x["kod"])):
            alinan.add(x["id"]); S.setdefault("atlanan", []).append({"id": x["id"], "kod": x["kod"], "neden": "vadeli sözleşmesi yok (OKX / Hyperliquid)"}); continue
        if H["vadeli"] and sum(1 for p in S["acik"] if p["yon"] == x["yon"]) >= AYNI_YON_MAKS:
            alinan.add(x["id"]); S.setdefault("atlanan", []).append({"id": x["id"], "kod": x["kod"], "neden": f"aynı yönde en çok {AYNI_YON_MAKS} işlem"}); continue
        # ICT: kaynak R'yi yalnız mum kapanınca günceller (günlükte 24 saat) → giriş, canlı fiyat varsa o anki fiyattan (aynı stop)
        if kaynak == "ict" and not x.get("R_son"):
            f_ = anlik_fiyat(x["kod"], H["piyasa"], H["vadeli"])
            if f_ and f_ > 0 and x["risk_yuzde"] > 0:
                x = {**x, "R_simdi": round((f_ - x["giris"]) * x["yon"] / (x["giris"] * x["risk_yuzde"]), 4)}
        # Sinyal hesaba alınmadan önce yol aldıysa (ör. boşalan yere sonradan girildi): giriş o anki fiyat, stop aynı; R buna göre
        g0, r0, R0 = x["giris"], x["risk_yuzde"], float(x.get("R_simdi") or 0.0)
        gec_giris = abs(R0) > 0.05
        if gec_giris:
            fiyat = g0 * (1 + x["yon"] * R0 * r0); stop0 = g0 * (1 - x["yon"] * r0); r1 = (fiyat - stop0) * x["yon"] / fiyat
            if r1 <= 0.002:
                alinan.add(x["id"]); S.setdefault("atlanan", []).append({"id": x["id"], "kod": x["kod"], "neden": "fiyat stopa dayanmış: geç giriş yapılmadı"}); continue
            x = {**x, "giris": fiyat, "risk_yuzde": r1, "R_simdi": 0.0}
        L = None
        if H["vadeli"]:   # dolar riskine göre büyüklük; kaldıraç bu riskte en düşük uygun olan (majors sabit 2x)
            tutar, L, neden = vadeli_boyut(x["risk_yuzde"], H["kom"], H["tutar"], ozk0, sabit_L=2 if kaynak.startswith("major") else None)
        else:
            tutar, neden = riskli_tutar(H["tutar"], ozk0, x["risk_yuzde"], 1)
        if tutar is None:
            alinan.add(x["id"]); S.setdefault("atlanan", []).append({"id": x["id"], "kod": x["kod"], "neden": neden}); continue
        p = {"id": x["id"], "kod": x["kod"], "ad": x.get("ad"), "yon": x["yon"], "giris": x["giris"], "risk_yuzde": round(x["risk_yuzde"], 5),
             "puan": x["puan"], "tutar": tutar, "kaldirac": L, "acilis": simdi, "R_simdi": x["R_simdi"]}
        if gec_giris: p.update({"kaynak_giris": g0, "kaynak_risk": r0, "gec_giris": True})
        p["kar_simdi"] = round(_pnl(p, x["R_simdi"], H), 2)
        p["stop"] = round(x["giris"] * (1 - x["yon"] * x["risk_yuzde"]), 10)
        if H["vadeli"]: _fon(p, x["R_simdi"])
        S["nakit"] -= tutar; S["acik"].append(p); alinan.add(x["id"])
    S["_olay"] = {"acilan": [p for p in S["acik"] if p["id"] not in eski_ac], "kapanan": S["kapali"][n_kap0:]}
    S["alinan"] = sorted(alinan)[-3000:]
    S["atlanan"] = (S.get("atlanan") or [])[-100:]
    S["kapali"] = S["kapali"][-500:]
    # 3) özkaynak ve özet
    ozk = S["nakit"] + sum(p["tutar"] + (p.get("kar_simdi") or 0) for p in S["acik"])
    gun = simdi[:10]
    if S["egri"] and S["egri"][-1][0] == gun: S["egri"][-1] = [gun, round(ozk, 2)]
    else: S["egri"].append([gun, round(ozk, 2)])
    S["egri"] = S["egri"][-730:]
    kp = S["kapali"]
    tepe, dd = H["baslangic"], 0.0
    for _, v in S["egri"]:
        tepe = max(tepe, v); dd = min(dd, v / tepe - 1)
    S["ozet"] = {"ozkaynak": round(ozk, 2), "getiri": round(ozk / H["baslangic"] - 1, 4), "acik": len(S["acik"]), "kapanan": len(kp),
                 "kazanma": round(sum(1 for x in kp if x["kar"] > 0) / len(kp), 3) if kp else None,
                 "toplam_kar": round(sum(x["kar"] for x in kp), 2), "en_buyuk_dusus": round(dd, 4),
                 "kar_faktoru": (round(sum(x["kar"] for x in kp if x["kar"] > 0) / -sum(x["kar"] for x in kp if x["kar"] < 0), 2)
                                 if any(x["kar"] < 0 for x in kp) else None),
                 "ort_R": round(sum((x.get("R") or 0) for x in kp) / len(kp), 3) if kp else None,
                 "en_uzun_kayip": max([0] + [len(g) for g in "".join("k" if x["kar"] < 0 else "-" for x in kp).split("-")])}
    S["kurallar"] = {k: H[k] for k in ("baslangic", "tutar", "maks", "kom", "vadeli")}; S["kurallar"]["min_puan"] = MIN_PUAN
    S["kurallar"]["risk_maks"] = RISK_MAKS; S["kurallar"]["boyut"] = f"işlem tutarı en çok {H['tutar']:g}; stop gelirse kayıp hesabın en çok %{RISK_MAKS * 100:.0f}'i"
    S["kurallar"]["fren"] = "tepeden %15 düşüşte yalnız 75+ puan, %25'te yeni işlem yok"
    if H["vadeli"]: S["kurallar"]["ayni_yon"] = AYNI_YON_MAKS
    if H["vadeli"]:
        S["kurallar"]["kaldirac"] = f"stopta ≈{VADELI_RISK_USD:g} $ kayıp; bu riskte en düşük uygun kaldıraç (2–20x, tasfiye ≥ 1,5 × stop)"
        S["kurallar"]["boyut"] = f"stopta kayıp ≈{VADELI_RISK_USD:g} $ (komisyon + kayma dahil); zarar {VADELI_TAVAN_USD:g} $'a ulaşırsa stop beklenmeden kapanır"
    elif H["piyasa"] == "bist": S["kurallar"]["tavan"] = f"pozisyon %{BIST_TAVAN * 100:.0f} zarara ulaşırsa stop beklenmeden kapanır"
    S["zaman"] = simdi
    return S


# ------------------------------------------------------------------ model portföy hesapları

_CANLI = {}


def canli_tl(pz, kod):
    """Pozisyonun şu anki TL fiyatı: canli/<pz>.json (BIST/ABD/emtia, 15 dk) ya da Binance (kripto) × USD/TRY; yoksa karne. None: bulunamadı.
    Model portföy dosyası yalnız akşam ölçüldüğü için oto hesap gün içinde kendi fiyatıyla ölçer."""
    if not _CANLI:
        for p in ("bist", "abd", "emtia"):
            _CANLI[p] = {k: v[0] for k, v in ((_al(f"canli/{p}.json") or {}).get("fiyat") or {}).items() if v and v[0]}
        for p in PZ_TUM:
            for v in (_al(f"karne/{p}/liste.json") or {}).get("varliklar") or []:
                _CANLI.setdefault("karne", {})[(p, v["kod"])] = (v.get("fiyat"), v.get("para"))
        try:
            t = requests.get("https://data-api.binance.vision/api/v3/ticker/price", timeout=20).json()
            _CANLI["kripto"] = {x["symbol"]: float(x["price"]) for x in t}
        except Exception:
            _CANLI["kripto"] = {}
        # model portföyün giriş fiyatıyla aynı kur kaynağı (dunya/ozet.json) önce: farklı kaynak yapay kâr/zarar yazmasın
        _CANLI["usdtry"] = next((x["son"] for x in ((_al("dunya/ozet.json") or {}).get("doviz") or []) if x.get("ad") == "USD/TRY"), None) or _CANLI["kripto"].get("USDTTRY")
    kur = _CANLI.get("usdtry")
    f, para = (_CANLI.get("karne") or {}).get((pz, kod), (None, None))
    if pz == "kripto":
        s = str(kod).split("@")[0].replace("/", "")
        if s.endswith("TRY"):   # TL paritesi: fiyat zaten TL (kurla çarpılmaz)
            return _CANLI["kripto"].get(s) or (f if para == "₺" else None)
        p = _CANLI["kripto"].get(s) or _CANLI["kripto"].get(s.replace("USDT", "") + "USDT") or f
        return p * kur if p and kur else None
    p = _CANLI.get(pz, {}).get(kod) or f
    if not p: return None
    usd = pz == "abd" or (pz == "emtia" and kod not in ("GRAMALTIN", "GRAMGUMUS") and para != "₺")
    return p * kur if usd and kur else (p if not usd else None)


PZ_TUM = ("bist", "abd", "kripto", "emtia")

# Her piyasa (bist/abd/kripto/emtia/karma) × ufuk (günlük/haftalık/aylık/yıllık) için ayrı sanal hesap: model portföy her yeniden
# kurulduğunda ağırlığı en yüksek 5 varlık eşit tutarla alınır, bir sonraki kuruluşta hepsi kapatılıp yeni 5'li alınır.
# Ölçüm TL bazlı (model portföyün kendi ölçümüyle aynı: giris_tl → son_tl). Komisyon %0,2 (giriş + çıkış).
MODEL_PZ = ("bist", "abd", "kripto", "emtia", "karma")
MODEL_UFUK = ("gunluk", "haftalik", "aylik", "yillik")
MODEL_H = {"baslangic": 100_000.0, "tutar": 20_000.0, "maks": 5, "kom": 0.002}
# Her hesap kendi para biriminde: BIST/karma TL, ABD/emtia USD, kripto USDT (diğer oto hesaplarla aynı bütçeler).
# Fiyatlar TL izlenir (giris_tl/son_tl); USD/USDT hesapta değer = tutar × (son_tl/kur_şimdi) / (giris_tl/kur0) — kur farkı yapay kâr yazmaz.
PARA = {"bist": ("TL", 100_000.0, 20_000.0), "karma": ("TL", 100_000.0, 20_000.0),
        "abd": ("USD", 1000.0, 200.0), "emtia": ("USD", 1000.0, 200.0), "kripto": ("USDT", 1000.0, 200.0)}


def _kur():
    canli_tl("bist", "_")   # önbelleği doldurur
    return _CANLI.get("usdtry")


def _oran(p, para):
    """Pozisyonun giriş→şimdi değer çarpanı, hesabın para biriminde."""
    r = p["son_tl"] / p["giris_tl"]
    if para == "TL": return r
    k0, k = p.get("kur0"), _kur()
    return r * k0 / k if k0 and k else r


def model_hesap(onceki, pz, uf, simdi, fibo=False):
    K = _al(f"model/fibo_{uf}_{pz}.json" if fibo else f"model/{uf}.json" if pz == "karma" else f"model/{uf}_{pz}.json") or {}
    A = K.get("aktif") or {}
    para, bas, tut = PARA[pz]
    H = {**MODEL_H, "baslangic": bas, "tutar": tut}
    kur0 = A.get("usdtry0") or _kur()
    S = onceki if isinstance(onceki, dict) and onceki.get("hesap") == f"{pz}_{uf}" and onceki.get("para", "TL") == para else {
        "kaynak": "fibomodel" if fibo else "model", "hesap": f"{pz}_{uf}", "pazar": pz, "ufuk": uf, "para": para, "baslangic": H["baslangic"], "nakit": H["baslangic"],
        "acik": [], "kapali": [], "egri": [], "kurulus": None, "baslama": simdi[:10]}
    # yeni kurulan portföyde son fiyat henüz ölçülmemiş olabilir → giriş fiyatı kullanılır (yoksa hesap bir dönem boş kalırdı)
    poz = {x["kod"]: {**x, "son_tl": x.get("son_tl") or x["giris_tl"]} for x in (A.get("pozisyonlar") or []) if x.get("giris_tl")}
    def _deger(p):
        x = poz.get(p["kod"]) if S["kurulus"] == A.get("kurulus") else None
        # alış fiyatı = listenin giriş fiyatı (kartta görünenle aynı; önceden canlı fiyatla açılan pozisyonlar da hizalanır)
        if x and x.get("giris_tl") and p.get("acilis") == A.get("kurulus"): p["giris_tl"] = float(x["giris_tl"])
        c = canli_tl(p.get("pz") if p.get("pz") in PZ_TUM else pz, p["kod"])
        son = c if c else (float(x["son_tl"]) if x else p.get("son_tl", p["giris_tl"]))
        p["son_tl"] = son
        return p["tutar"] * _oran(p, para)
    for p in S["acik"]:
        p["deger"] = round(_deger(p), 2); p["kar_simdi"] = round(p["deger"] - p["tutar"] - p["tutar"] * H["kom"], 2)
    if A.get("kurulus") and A.get("kurulus") != S["kurulus"]:
        # portföy yeniden kuruldu: eskileri kapat, en iyi 5'i al
        for p in S["acik"]:
            kar = p["deger"] - p["tutar"] - p["tutar"] * H["kom"] * 2
            S["nakit"] += p["tutar"] + kar
            S["kapali"].append({**p, "kar": round(kar, 2), "getiri": round(kar / p["tutar"], 4), "kapanis": simdi, "sebep": "portföy yenilendi"})
        S["acik"] = []
        en_iyi = sorted(poz.values(), key=lambda x: -(x.get("agirlik") or 0))[:H["maks"]]
        tutar = min(H["tutar"], S["nakit"] / max(1, len(en_iyi)))
        for x in en_iyi:
            c = canli_tl(x.get("pz", pz), x["kod"])
            # alış listenin giriş fiyatından (kartta görünen fiyat); son fiyat canlı
            p = {"id": f"{A['kurulus']}_{x['kod']}", "kod": x["kod"], "ad": x.get("ad"), "pz": x.get("pz", pz), "yon": 1,
                 "giris_tl": float(x["giris_tl"]), "son_tl": float(c or x["son_tl"]), "agirlik": x.get("agirlik"), "tutar": round(tutar, 2),
                 "acilis": A["kurulus"], "neden": x.get("neden"), "kur0": kur0}
            p["deger"] = p["tutar"] * _oran(p, para); p["kar_simdi"] = round(p["deger"] - p["tutar"] - p["tutar"] * H["kom"], 2)
            S["nakit"] -= p["tutar"]; S["acik"].append(p)
        S["kurulus"] = A["kurulus"]
    S["kapali"] = S["kapali"][-500:]
    ozk = S["nakit"] + sum(p["tutar"] + p["kar_simdi"] for p in S["acik"])
    gun = simdi[:10]
    if S["egri"] and S["egri"][-1][0] == gun: S["egri"][-1] = [gun, round(ozk, 2)]
    else: S["egri"].append([gun, round(ozk, 2)])
    S["egri"] = S["egri"][-730:]
    kp = S["kapali"]; tepe, dd = H["baslangic"], 0.0
    for _, v in S["egri"]:
        tepe = max(tepe, v); dd = min(dd, v / tepe - 1)
    S["ozet"] = {"ozkaynak": round(ozk, 2), "getiri": round(ozk / H["baslangic"] - 1, 4), "acik": len(S["acik"]), "kapanan": len(kp),
                 "kazanma": round(sum(1 for x in kp if x["kar"] > 0) / len(kp), 3) if kp else None,
                 "toplam_kar": round(sum(x["kar"] for x in kp), 2), "en_buyuk_dusus": round(dd, 4),
                 "kar_faktoru": (round(sum(x["kar"] for x in kp if x["kar"] > 0) / -sum(x["kar"] for x in kp if x["kar"] < 0), 2)
                                 if any(x["kar"] < 0 for x in kp) else None), "ort_R": None, "en_uzun_kayip": None}
    S["kurallar"] = {"baslangic": H["baslangic"], "tutar": H["tutar"], "maks": H["maks"], "kom": H["kom"], "vadeli": False,
                     "para": para,
                     "kural": f"model portföy her kurulduğunda ağırlığı en yüksek 5 varlık eşit tutarla alınır; sonraki kuruluşta kapatılır ({para} bazlı)"}
    S["zaman"] = simdi
    return S


# ------------------------------------------------------------------ strateji havuzu hesapları (havuz.py'de sınamayı geçen stratejiler)
# Her (piyasa, strateji) için ₺100.000'lik ayrı hesap: listenin TÜM varlıkları ağırlıklarıyla, listenin giriş fiyatından alınır;
# liste yenilenince (aylık) hepsi o anki fiyattan satılıp yeni liste alınır. Komisyon %0,2 (her yön). Ölçüm TL bazlı, canlı fiyatla.
HAVUZ_H = {"baslangic": 100_000.0, "kom": 0.002}


def havuz_hesap(onceki, pz, ad, A, simdi, kur0=None):
    para, bas, _ = PARA[pz]
    H = {**HAVUZ_H, "baslangic": bas}
    kur0 = (A or {}).get("usdtry0") or kur0 or _kur()
    S = onceki if isinstance(onceki, dict) and onceki.get("hesap") == f"{pz}_{ad}" and onceki.get("para", "TL") == para else {
        "kaynak": "havuz", "hesap": f"{pz}_{ad}", "pazar": pz, "strateji": ad, "para": para, "baslangic": H["baslangic"], "nakit": H["baslangic"],
        "acik": [], "kapali": [], "egri": [], "kurulus": None, "baslama": simdi[:10], "donemler": []}
    for p in S["acik"]:
        c = canli_tl(pz, p["kod"])
        if c: p["son_tl"] = c
        p["deger"] = round(p["tutar"] * _oran(p, para), 2); p["kar_simdi"] = round(p["deger"] - p["tutar"] - p["tutar"] * H["kom"], 2)
    if A and A.get("kurulus") and A["kurulus"] != S["kurulus"]:
        if S["acik"]:   # liste yenilendi: eskileri sat, dönem sonucunu yaz
            kar_t = 0.0
            for p in S["acik"]:
                kar = p["deger"] - p["tutar"] - p["tutar"] * H["kom"] * 2; kar_t += kar
                S["nakit"] += p["tutar"] + kar
                S["kapali"].append({**p, "kar": round(kar, 2), "getiri": round(kar / p["tutar"], 4), "kapanis": simdi, "sebep": "liste yenilendi"})
            yat = sum(p["tutar"] for p in S["acik"])
            S["donemler"].append({"kurulus": S["kurulus"], "kapanis": simdi[:10], "kar": round(kar_t, 2), "getiri": round(kar_t / yat, 4) if yat else None, "adet": len(S["acik"])})
            S["acik"] = []
        sermaye = S["nakit"]; topw = sum(x["agirlik"] for x in A["pozisyonlar"] if x.get("giris_tl")) or 1
        for x in A["pozisyonlar"]:
            if not x.get("giris_tl"): continue
            tutar = round(sermaye * x["agirlik"] / topw, 2)
            c = canli_tl(pz, x["kod"])
            p = {"id": f"{A['kurulus']}_{x['kod']}", "kod": x["kod"], "pz": pz, "yon": 1, "giris_tl": float(x["giris_tl"]), "son_tl": float(c or x["giris_tl"]),
                 "agirlik": x["agirlik"], "tutar": tutar, "acilis": A["kurulus"], "kur0": kur0}
            p["deger"] = round(p["tutar"] * _oran(p, para), 2); p["kar_simdi"] = round(p["deger"] - p["tutar"] - p["tutar"] * H["kom"], 2)
            S["nakit"] -= tutar; S["acik"].append(p)
        S["kurulus"] = A["kurulus"]
    S["kapali"] = S["kapali"][-800:]
    ozk = S["nakit"] + sum(p["tutar"] + p["kar_simdi"] for p in S["acik"])
    gun = simdi[:10]
    if S["egri"] and S["egri"][-1][0] == gun: S["egri"][-1] = [gun, round(ozk, 2)]
    else: S["egri"].append([gun, round(ozk, 2)])
    S["egri"] = S["egri"][-1500:]
    tepe, dd = H["baslangic"], 0.0
    for _, v in S["egri"]: tepe = max(tepe, v); dd = min(dd, v / tepe - 1)
    yat = sum(p["tutar"] for p in S["acik"])
    S["ozet"] = {"ozkaynak": round(ozk, 2), "getiri": round(ozk / H["baslangic"] - 1, 4), "acik": len(S["acik"]), "en_buyuk_dusus": round(dd, 4),
                 "donem_getiri": round(sum(p["kar_simdi"] for p in S["acik"]) / yat, 4) if yat else None, "donem_sayisi": len(S["donemler"])}
    S["kurallar"] = {"baslangic": H["baslangic"], "kom": H["kom"], "kural": f"listenin tüm varlıkları ağırlıklarıyla alınır; liste aylık yenilenince satılıp yenisi alınır ({para} bazlı)", "para": para}
    S["zaman"] = simdi
    return S


def _defter(yol):
    """Hesabın önceki durumu. Dosya hiç yoksa (404) yeni hesap ({}); başka hata (ağ, 5xx) olursa istisna: o hesap bu tur yazılmaz,
    yayındaki eski defter korunur (okunamayan defteri boş sanıp üstüne yazmak işlem geçmişini silerdi)."""
    ck = os.environ.get("DURUM_CIKTI")
    if ck and os.path.exists(os.path.join(ck, yol)):        # aynı işte az önce yazılmış (ör. oto_sanal canlı denetimi → mtf / masa): en taze
        return __import__("sifre").acik(json.load(open(os.path.join(ck, yol), encoding="utf-8")))
    if KLON and os.path.isdir(os.path.join(KLON, "oto")):   # klon varsa defter oradan (dosya yoksa yeni hesap)
        f = os.path.join(KLON, yol)
        return __import__("sifre").acik(json.load(open(f, encoding="utf-8"))) if os.path.exists(f) else {}
    r = requests.get(HAM + yol, timeout=30)
    if r.status_code == 404: return {}
    if r.status_code != 200: raise RuntimeError(f"{yol}: HTTP {r.status_code}")
    return __import__("sifre").acik(r.json())


def canli_bolge(S, ad, simdi):
    """Bölge / MTF hesabı (h1 = 1. hedefte %50 + stop girişe; 2. hedefte kalan kapanır) canlı fiyatla: değişiklik olduysa True."""
    import bolge_radar as BR
    pz = "kripto" if "kripto" in ad else ad.split("_")[1]; vadeli = ad.endswith("vadeli"); degisti = False; kalan = []
    for p in S["acik"]:
        f = anlik_fiyat(p["kod"], pz, vadeli); y = p["yon"]
        if not f: kalan.append(p); continue
        kapat = None
        kn = kalkan_vurdu(p, pz)
        if (YON.get(ad) or {}).get("durum") == "kapalı": kapat = (f, "strateji yöneticisi: hesap kapatıldı")
        elif kn: kapat = (f, kn)
        elif (f - p["stop"]) * y <= 0: kapat = (p["stop"], ("stop" if not p.get("h1") else "giriş (stop girişe çekilmişti)") + " · canlı fiyat")
        elif tavan_asildi(p, f, {"vadeli": vadeli, "piyasa": pz, "kom": p.get("kom", 0.0005)}): kapat = (f, tavan_asildi(p, f, {"vadeli": vadeli, "piyasa": pz, "kom": p.get("kom", 0.0005)}))
        else:
            kk = {**p, "kar_simdi": (p.get("kar_alinan") or 0) + BR._kar(p, f, 0.5 if p.get("h1") else 1.0), "kalan": 0.5 if p.get("h1") else 1.0,
                  "stop_guncel": p["stop"], "risk_yuzde": p.get("risk_yuzde") or abs(p["giris"] - p["stop0"]) / p["giris"]}
            _kar_koru(kk, vadeli)
            if kk.get("kilit") is not None and (kk["kilit"] - p["stop"]) * y > 0: p["stop"] = kk["kilit"]; p["kilit"] = kk["kilit"]; degisti = True
            if not p.get("h1") and (f - p["hedef"][0]) * y >= 0:
                p["h1"] = True; p["kar_alinan"] = round(BR._kar(p, p["hedef"][0], 0.5), 2); p["stop"] = p["giris"] if p.get("kilit") is None or (p["giris"] - p["kilit"]) * p["yon"] >= 0 else p["kilit"]   # kâr kilidi gevşemez; degisti = True
            if p.get("h1") and len(p["hedef"]) > 1 and (f - p["hedef"][1]) * y >= 0: kapat = (p["hedef"][1], "hedef-2 · canlı fiyat")
        if kapat:
            fiy, seb = kapat; oran = 0.5 if p.get("h1") else 1.0
            kar = (p.get("kar_alinan") or 0) + BR._kar(p, fiy, oran)
            if vadeli: kar -= BR._fonlama(p, fiy)
            S["nakit"] += p["tutar"] + kar
            r0 = abs(p["giris"] - p["stop0"]); R_ = (fiy - p["giris"]) * y / r0
            if p.get("h1"): R_ = 0.5 * abs(p["hedef"][0] - p["giris"]) / r0 + 0.5 * R_
            S["kapali"].append({**{k: v for k, v in p.items() if k not in ("kar_simdi", "R_simdi")}, "cikis": fiy, "kar": round(kar, 2),
                                "R": round(R_, 2), "getiri": round(kar / p["tutar"], 4), "sebep": seb, "kapanis": simdi})
            degisti = True
        else:
            kalan.append(p)
    S["acik"] = kalan
    if degisti:
        try: S["ozet"] = BR._ozet(S)
        except Exception: pass
    return degisti


OLAYLAR = []
HESAP_AD = {"bist": "BIST", "abd": "ABD", "emtia": "Emtia", "kripto_spot": "Kripto spot", "kripto_vadeli": "Kripto vadeli"}


def _sayi(x):
    if x is None: return "–"
    a = abs(x); s_ = f"{x:,.2f}" if a >= 1 else f"{x:.6f}".rstrip("0")
    return s_.replace(",", "X").replace(".", ",").replace("X", ".")


def telegram_olaylar():
    """Bu turda açılan / kapanan oto hesap işlemleri → tek Telegram mesajı (bildirim sesli). FiboAyna strateji adı gösterilmez."""
    if not OLAYLAR: return
    import tg
    para = {"TL": "₺", "USD": "$", "USDT": "$"}
    sat = []
    for kaynak, ad, H, ol in OLAYLAR:
        kay = {"fibo": "FiboAyna", "firsat": "Fırsatlar", "ejmaG": "EMA–JMA günlük", "ejma4S": "EMA–JMA 4 saatlik", "klasik": "Klasik botlar",
               "teknik": "Teknik fabrika", "kvmasa": "Kripto vadeli ekibi", "ict": "ICT"}.get(kaynak, kaynak); pr = para.get(H["para"], "")
        for p in ol["acilan"]:
            kod = str(p["kod"]).replace(".US", "").replace("@OKX", "").replace("/", "")
            yon = ("KISA" if p["yon"] < 0 else "UZUN") if H["vadeli"] else "AL"
            ka = f" {p['kaldirac']}x" if p.get("kaldirac") else ""
            sat.append(f"🟢 <b>AÇILDI</b> · {kay} · {HESAP_AD.get(ad, ad)}\n<b>{kod}</b> {yon}{ka} · giriş {_sayi(p['giris'])} · stop {_sayi(p.get('stop'))} · marjin {pr}{_sayi(p['tutar'])}"
                       + (f"\n<i>{p['ad']}</i>" if p.get("ad") and kaynak != "fibo" else ""))
        for p in ol["kapanan"]:
            kod = str(p["kod"]).replace(".US", "").replace("@OKX", "").replace("/", "")
            k = p.get("kar") or 0
            sat.append(f"{'✅' if k >= 0 else '🔴'} <b>KAPANDI</b> · {kay} · {HESAP_AD.get(ad, ad)}\n<b>{kod}</b> {'+' if k >= 0 else '−'}{pr}{_sayi(abs(k))} "
                       f"({'+' if k >= 0 else '−'}%{abs((p.get('getiri') or 0) * 100):.1f}".replace(".", ",") + f") · {(p.get('R') or 0):+.2f}R".replace(".", ",") + f" · {p.get('sebep') or ''}")
    metin = "🤖 <b>Oto hesap işlemleri</b>\n\n" + "\n\n".join(sat)
    b = tg.Bot("oto")
    b.mesaj(metin, f"oto_islem_{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M}", 24 * 7, yerine=False, sesli=True,
            dugme={"inline_keyboard": [[{"text": "📲 Oto hesaplar", "url": tg.UYG + "#portfoy/oto"}]]})
    b.kaydet()


def calistir(cikti):
    simdi = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    os.makedirs(os.path.join(cikti, "oto"), exist_ok=True)
    try:
        import strateji_yoneticisi as SY
        YON.update(SY.calistir(cikti, _al))
    except Exception as ex:
        print("strateji yöneticisi çalışmadı:", ex, file=sys.stderr)
    try:   # yönetici çökse de kullanıcının elle kararları (devredilen / kapatılan hesaplar) geçerli kalır
        import strateji_yoneticisi as SY
        for k_, (d_, n_) in SY.ELLE.items(): YON.setdefault(k_, {"durum": d_, "neden": n_})
    except Exception: pass
    for kaynak in ("firsat", "fibo"):
        onbellek = {}
        for ad, H in HESAP.items():
            pz = H["piyasa"]
            if pz not in onbellek: onbellek[pz] = kaynak_islemler(kaynak, pz)
            try:
                onceki = _defter(f"oto/{kaynak}_{ad}.json")
            except Exception as ex:
                print("önceki defter okunamadı, hesap bu tur atlandı:", kaynak, ad, ex, file=sys.stderr); continue
            S = guncelle(onceki, kaynak, ad, H, onbellek[pz], simdi)
            ol = S.pop("_olay", None)
            if ol and (ol["acilan"] or ol["kapanan"]): OLAYLAR.append((kaynak, ad, H, ol))
            json.dump(S, open(os.path.join(cikti, "oto", f"{kaynak}_{ad}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
            print(kaynak, ad, S["ozet"])
    for kaynak, hesaplar in (("ejmaG", ("bist", "kripto_spot")), ("ejma4S", ("bist", "kripto_spot")), ("majorG", ("kripto_vadeli",)),
                             ("ict", ("bist", "abd", "emtia", "kripto_spot", "kripto_vadeli")), ("klasik", ("bist", "abd", "emtia", "kripto_spot")),
                             ("teknik", ("bist", "abd", "emtia", "kripto_spot"))):
        onb = {}
        for ad in hesaplar:
            H = HESAP[ad]; pz = H["piyasa"]
            try:
                onceki = _defter(f"oto/{kaynak}_{ad}.json")
                if pz not in onb: onb[pz] = kaynak_islemler(kaynak, pz)
                S = guncelle(onceki, kaynak, ad, H, onb[pz], simdi)
                ol = S.pop("_olay", None)
                if ol and (ol["acilan"] or ol["kapanan"]): OLAYLAR.append((kaynak, ad, H, ol))
                json.dump(S, open(os.path.join(cikti, "oto", f"{kaynak}_{ad}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
                print(kaynak, ad, S["ozet"])
            except Exception as ex:
                print("strateji hesabı hata:", kaynak, ad, ex, file=sys.stderr)
    for ad in ("bolge_bist", "bolge_abd", "bolge_emtia", "bolge_kripto_spot", "bolge_kripto_vadeli", "mtf1s_kripto_vadeli", "mtf4s_kripto_vadeli"):
        try:   # Bölge ve MTF hesapları kendi taramalarında açılır; stop / 1. hedef / 2. hedef burada 5 dk'da bir canlı fiyatla
            S = _defter(f"oto/{ad}.json")
            if S and S.get("acik") and canli_bolge(S, ad, simdi):
                json.dump(S, open(os.path.join(cikti, "oto", f"{ad}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
                print("canlı denetim", ad, S.get("ozet"))
        except Exception as ex:
            print("canlı denetim hata:", ad, ex, file=sys.stderr)
    try:   # 🧠 kripto vadeli masası: pozisyon yönetim motoru her turda canlı fiyatla (girişler kv_masa.py saatlik)
        import kv_masa as KM
        S = _defter(f"oto/{KM.HESAP}.json")
        if S and (S.get("acik") or S.get("bekleyen") or (S.get("golge") or {}).get("acik")):   # 12.12.2026: yalnız bekleyen limit emir varken de (dolma kontrolü 5 dk'da bir)
            n0 = len(S["kapali"])
            degisti_ = KM.yonet_hesap(S, lambda k: anlik_fiyat(k, "kripto", True), simdi, btc_kalkan(), fon=True, uc=KM.uclar,
                                     kaynak=KM.kaynak_kayitlari(_al) if any(p_.get("cikis_modu") == "KAYNAK" for p_ in S.get("acik", []) + (S.get("golge") or {}).get("acik", [])) else None)
            dd0 = S.get("dd_min"); S["ozet"] = KM._ozet(S)
            # 12.12.2026: değişiklik olmasa da anlık kâr / fonlama / gün içi en derin düşüş (Binance kapısı) her 5 dakikada kaydedilir
            if degisti_ or S.get("acik") or (S.get("golge") or {}).get("acik") or S.get("dd_min") != dd0:
                if len(S["kapali"]) > n0: OLAYLAR.append(("kvmasa", "kripto_vadeli", HESAP["kripto_vadeli"], {"acilan": [], "kapanan": S["kapali"][n0:]}))
                json.dump(S, open(os.path.join(cikti, "oto", f"{KM.HESAP}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=str)
                print("masa yönetimi", S["ozet"])
    except Exception as ex:
        print("masa yönetimi hata:", ex, file=sys.stderr)
    if os.environ.get("OTO_BILDIRIM", "1") != "0":
        try:
            import oto_bildirim; oto_bildirim.gonder(cikti, KLON or None)
        except Exception as ex:
            print("oto Telegram bildirimi gönderilemedi:", ex, file=sys.stderr)
    for pz in MODEL_PZ:
        for uf in MODEL_UFUK:
            try:
                S = model_hesap(_defter(f"oto/model_{pz}_{uf}.json"), pz, uf, simdi)
                json.dump(S, open(os.path.join(cikti, "oto", f"model_{pz}_{uf}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
                print("model", pz, uf, S["ozet"])
            except Exception as ex:
                print("model hesabı hata:", pz, uf, ex, file=sys.stderr)
    for pz in ("bist", "abd", "kripto", "emtia"):      # strateji havuzu: sınamayı geçen her strateji için ayrı hesap
        try:
            AK = _al(f"havuz/aktif_{pz}.json") or {}
            for ad, A in (AK.get("stratejiler") or {}).items():
                S = havuz_hesap(_defter(f"oto/havuz_{pz}_{ad}.json"), pz, ad, A, simdi, AK.get("usdtry"))
                json.dump(S, open(os.path.join(cikti, "oto", f"havuz_{pz}_{ad}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
                print("havuz", pz, ad, S["ozet"])
        except Exception as ex:
            print("havuz hesabı hata:", pz, ex, file=sys.stderr)
    for pz in ("bist", "abd", "kripto", "emtia"):      # FiboAyna model portföyleri: her piyasa × ufuk ayrı hesap
        for uf in MODEL_UFUK:
            try:
                S = model_hesap(_defter(f"oto/fibomodel_{pz}_{uf}.json"), pz, uf, simdi, fibo=True)
                json.dump(S, open(os.path.join(cikti, "oto", f"fibomodel_{pz}_{uf}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
                print("fibomodel", pz, uf, S["ozet"])
            except Exception as ex:
                print("FiboAyna model hesabı hata:", pz, uf, ex, file=sys.stderr)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
