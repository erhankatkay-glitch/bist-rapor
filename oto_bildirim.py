# -*- coding: utf-8 -*-
"""Bütün oto hesapların işlem olayları → Telegram (anında, sesli). Tek yerden: Fırsatlar, FiboAyna, EMA–JMA, Bölge (PDA/GZ),
MTF (günlük + 1/4 saat). Önceki defter ile yeni defter karşılaştırılır:
  🟢 AÇILDI      yeni açık pozisyon
  💰 KÂR ALINDI  kademeli kâr (Fırsatlar H1 %50 / H2 %30; Bölge ve MTF 1. hedefte %50) — stop girişe çekildi
  ✅/🔴 KAPANDI   pozisyon kapandı (kâr / zarar, R, neden)
Model portföy ve strateji havuzu hesapları kendi kartlarıyla (portfoy_tg) bildirilir, burada yok. FiboAyna strateji adı gösterilmez.
Kullanım: python oto_bildirim.py <yeni_klasör> [önceki_klasör]   (önceki yoksa ham GitHub'daki yayındaki defter)"""
import datetime as dt
import glob
import json
import os
import sys

import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
KAYNAK = {"firsat": "Fırsatlar", "fibo": "FiboAyna", "ejmaG": "EMA–JMA günlük", "ejma4S": "EMA–JMA 4 saatlik", "bolge": "Bölge (PDA/GZ)",
          "mtf1s": "Günlük + 1 saat", "mtf4s": "Günlük + 4 saat", "majorG": "Büyük coinler", "ict": "ICT", "kvmasa": "Vadeli masası", "klasik": "Klasik botlar", "teknik": "Teknik fabrika"}
HESAP = {"bist": "BIST", "abd": "ABD", "emtia": "Emtia", "kripto_spot": "Kripto spot", "kripto_vadeli": "Kripto vadeli"}
PARA = {"TL": "₺", "USD": "$", "USDT": "$"}


def _oku(f):
    try: return __import__("sifre").acik(json.load(open(f, encoding="utf-8")))
    except Exception: return None


def _onceki(yol, onceki_dir):
    if onceki_dir:
        f = os.path.join(onceki_dir, yol)
        return _oku(f) if os.path.exists(f) else {}
    try:
        r = requests.get(HAM + yol, timeout=30)
        return __import__("sifre").acik(r.json()) if r.status_code == 200 else {}
    except Exception:
        return None


def _sayi(x):
    """Türkçe fiyat, yuvarlanıp değişmeden: 6 anlamlı basamağa kadar (0,509054 · 0,00001234 · 1,2345 · 45.500,50)."""
    if x is None: return "–"
    import math
    x = float(x); a = abs(x)
    if a >= 1000 or a == 0: s = f"{x:,.2f}"
    else:   # 6 anlamlı basamağa kadar, sondaki sıfırlar atılır (en az 2 ondalık): fiyat yuvarlanıp değişmesin
        s = f"{x:,.{max(2, -int(math.floor(math.log10(a))) + 5)}f}"
        tam, _, on = s.partition("."); on = on.rstrip("0"); s = tam + "." + on.ljust(2, "0")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _hd(p):
    h = p.get("hedefler") or p.get("hedef")
    return (h[0] if h else None) if isinstance(h, list) else h


def _fark(x, g):
    try: return f" ({'+' if x >= g else '−'}%{abs(x / g - 1) * 100:.1f})".replace(".", ",") if x and g else ""
    except Exception: return ""


def _sure(p):
    try:
        a = dt.datetime.fromisoformat(str(p["acilis"]).replace("Z", "+00:00")); b = dt.datetime.fromisoformat(str(p["kapanis"]).replace("Z", "+00:00"))
        if a.tzinfo is None: a = a.replace(tzinfo=dt.timezone.utc)
        if b.tzinfo is None: b = b.replace(tzinfo=dt.timezone.utc)
        g = (b - a).total_seconds() / 86400
        return f" · {g:.0f} gün sürdü" if g >= 1 else f" · {g * 24:.0f} saat sürdü"
    except Exception: return ""


def _kod(k): return str(k).replace(".US", "").replace("@OKX", "").split("/")[0]


def _stop(p, g):
    s = p.get("stop") or p.get("stop_guncel")
    if s is None and p.get("risk_yuzde") and g: s = g * (1 - (1 if p.get("yon", 1) > 0 else -1) * p["risk_yuzde"])
    return s


def _yon(p, vadeli):
    ka = f" {p['kaldirac']}x" if p.get("kaldirac") else ""
    return (("SAT" if p.get("yon", 1) < 0 else "AL") if vadeli else "AL") + ka


PZ = {"bist": "bist", "abd": "abd", "emtia": "emtia", "kripto_spot": "kripto", "kripto_vadeli": "kripto"}


def olaylar(yeni_dir, onceki_dir=None):
    """→ olay listesi: {tip: acildi|kar|kapandi, metin (yedek düz metin), kart satırı alanları}"""
    sat = []
    for f in sorted(glob.glob(os.path.join(yeni_dir, "oto", "*.json"))):
        ad = os.path.basename(f)[:-5]; kay = ad.split("_")[0]
        if kay not in KAYNAK: continue
        hesap = ad[len(kay) + 1:]
        Y = _oku(f); O = _onceki(f"oto/{ad}.json", onceki_dir)
        if not Y or O is None: continue
        pr = PARA.get(Y.get("para"), ""); vadeli = hesap.endswith("vadeli"); bas = f"{KAYNAK[kay]} · {HESAP.get(hesap, hesap)}"
        pz = PZ.get(hesap, "kripto")
        oa = {p["id"]: p for p in O.get("acik", [])}; ok_ = {p["id"] for p in O.get("kapali", [])}
        for p in Y.get("acik", []):
            q = oa.get(p["id"])
            if q is None and p["id"] not in ok_:
                yon = ("SAT" if p.get("yon", 1) < 0 else "AL") if vadeli else "AL"
                ka = f" {p['kaldirac']}x" if p.get("kaldirac") else ""
                g = p.get("giris") if p.get("giris") is not None else p.get("giris_tl")
                ad_ = p.get("ad") if p.get("ad") and kay != "fibo" else ""
                sat.append({"tip": "acildi", "kod": p["kod"], "pz": pz,
                            "metin": f"🟢 <b>AÇILDI</b> · {bas}\n<b>{_kod(p['kod'])}</b> {yon}{ka} · giriş {_sayi(g)} · stop {_sayi(p.get('stop'))} · {pr}{_sayi(p.get('tutar'))}"
                                     + (f"\n<i>{ad_}</i>" if ad_ else ""),
                            "sol": f"{_kod(p['kod'])}  {yon}{ka}", "sag": f"{pr}{_sayi(p.get('tutar'))}", "nokta": "yesil" if p.get("yon", 1) > 0 else "kirmizi",
                            "bas": bas, "alt": f"AÇILDI · giriş {_sayi(g)} · stop {_sayi(_stop(p, g))}{_fark(_stop(p, g), g)}"
                                   + (f" · hedef {_sayi(_hd(p))}{_fark(_hd(p), g)}" if _hd(p) else "") + (f"\n{ad_}" if ad_ else "")})
            elif q is not None:
                kademe = (p.get("asama") or 0) > (q.get("asama") or 0) or (p.get("h1") and not q.get("h1"))
                if kademe:
                    if p.get("h1"): ne = f"1. hedef görüldü: %50 kapandı, {pr}{_sayi(p.get('kar_alinan'))} kesinleşti"
                    else: ne = f"H{p.get('asama')} görüldü: pozisyonun %{round((1 - (p.get('kalan') or 1)) * 100)}'i kapandı (+{(p.get('R_gercek') or 0):.2f}R kesinleşti)".replace(".", ",")
                    sat.append({"tip": "kar", "kod": p["kod"], "pz": pz,
                                "metin": f"💰 <b>KÂR ALINDI</b> · {bas}\n<b>{_kod(p['kod'])}</b> · {ne} · stop girişe çekildi",
                                "sol": f"{_kod(p['kod'])} {_yon(p, vadeli)}", "sag": f"+{(p.get('R_gercek') or 0):.2f}R".replace(".", ","), "sag_renk": "altin", "nokta": "altin",
                                "bas": bas, "alt": f"KÂR ALINDI · {ne} · stop girişe çekildi"})
        for p in Y.get("kapali", []):
            if p["id"] in ok_ or p["id"] not in oa: continue   # yalnız bu turda kapananlar
            k = p.get("kar") or 0; ar = "+" if k >= 0 else "−"
            yz_ = f"{ar}%{abs((p.get('getiri') or 0) * 100):.1f}".replace(".", ","); R_ = f"{(p.get('R') or 0):+.2f}R".replace(".", ",")
            # 18.12.2026: pozisyon yüzdesi (USAR −%23) geniş stoplu küçük pozisyonda hesabın kaybını olduğundan büyük gösteriyordu → hesabın yüzdesi
            hb_ = Y.get("baslangic") or (Y.get("ozet") or {}).get("ozkaynak")
            if hb_: yz_ = f"{ar}%{abs(k / hb_ * 100):.1f} hesap".replace(".", ",") + f" · poz. {yz_}"
            sat.append({"tip": "kapandi", "kod": p["kod"], "pz": pz,
                        "metin": f"{'✅' if k >= 0 else '🔴'} <b>KAPANDI</b> · {bas}\n<b>{_kod(p['kod'])}</b> {ar}{pr}{_sayi(abs(k))} ({yz_}) · {R_} · {p.get('sebep') or ''}",
                        "sol": f"{_kod(p['kod'])} {_yon(p, vadeli)}", "sag": f"{ar}{pr}{_sayi(abs(k))}  ({yz_})", "sag_renk": "yesil" if k >= 0 else "kirmizi",
                        "nokta": "yesil" if k >= 0 else "kirmizi", "bas": bas, "alt": f"KAPANDI · {p.get('sebep') or ''} · {R_}" + _sure(p)})
    return sat


GRUP = (("acildi", "AÇILAN İŞLEMLER", "yesil"), ("kar", "KÂR ALINDI", "altin"), ("kapandi", "KAPANAN İŞLEMLER", "altin"))


def kart(olay, yol, zaman):
    """Onaylanan tasarım: strateji · piyasa başlıkları altında AÇILDI / KÂR ALINDI / KAPANDI satırları (kart.bildirim_karti)."""
    import kart as K
    bol, gr = [], {}
    for o in olay: gr.setdefault(o.get("bas", ""), []).append(o)
    for bas, g in gr.items():
        bol.append({"baslik": bas.upper(), "satirlar": [
            {"sol": o["sol"], "sag": o.get("sag") if o["tip"] != "acildi" else o.get("sag"), "sag_renk": K.C.get(o.get("sag_renk")) if o.get("sag_renk") else None,
             "nokta": K.C[o["nokta"]], "logo": (o["kod"], o["pz"]), "alt": o.get("alt")} for o in g]})
    n_ = {t: sum(1 for o in olay if o["tip"] == t) for t, _, _ in GRUP}
    alt = " · ".join(x for x in (f"{n_['acildi']} açıldı" if n_["acildi"] else "", f"{n_['kar']} kâr alındı" if n_["kar"] else "",
                                 f"{n_['kapandi']} kapandı" if n_["kapandi"] else "") if x)
    K.bildirim_karti(f"İŞLEM  ·  {zaman:%d.%m %H:%M}", f"{len(olay)} işlem olayı", alt, bol, yol, vurgu=K.C["altin"],
                     not_="Sanal hesaplar: gerçek para ve emir yok.")
    return alt


def gonder(yeni_dir, onceki_dir=None):
    olay = olaylar(yeni_dir, onceki_dir)
    if not olay: print("oto bildirim: olay yok"); return
    import tg, datetime as dt
    b = tg.Bot("oto"); z = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3)
    dugme = {"inline_keyboard": [[{"text": "📲 Oto hesaplar", "url": tg.UYG + "#portfoy/oto"}]]}
    for i in range(0, len(olay), 10):   # çok olay varsa 10'arlı kartlar
        parca = olay[i:i + 10]; anahtar = f"oto_islem_{z:%Y%m%d%H%M}_{i}"; gitti = False
        try:
            os.makedirs("oto_kart", exist_ok=True); yol = os.path.join("oto_kart", f"oto_{i}.png")
            alt = kart(parca, yol, z)
            gitti = bool(b.foto(yol, f"🤖 <b>Oto hesap işlemleri</b> · {alt}", anahtar, 24 * 7, dugme=dugme, sesli=True))
        except Exception as ex:
            print("oto kartı çizilemedi:", ex, file=sys.stderr)
        if not gitti:
            b.mesaj("🤖 <b>Oto hesap işlemleri</b>\n\n" + "\n\n".join(o["metin"] for o in parca), anahtar, 24 * 7, yerine=False, sesli=True, dugme=dugme)
    b.kaydet()
    print("oto bildirim:", len(olay), "olay")


if __name__ == "__main__":
    gonder(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else None)
