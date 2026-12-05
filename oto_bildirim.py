# -*- coding: utf-8 -*-
"""Bütün oto hesapların işlem olayları → Telegram (anında, sesli). Tek yerden: Fırsatlar, FiboAyna, EMA–JMA, Bölge (PDA/GZ),
MTF (günlük + 1/4 saat). Önceki defter ile yeni defter karşılaştırılır:
  🟢 AÇILDI      yeni açık pozisyon
  💰 KÂR ALINDI  kademeli kâr (Fırsatlar H1 %50 / H2 %30; Bölge ve MTF 1. hedefte %50) — stop girişe çekildi
  ✅/🔴 KAPANDI   pozisyon kapandı (kâr / zarar, R, neden)
Model portföy ve strateji havuzu hesapları kendi kartlarıyla (portfoy_tg) bildirilir, burada yok. FiboAyna strateji adı gösterilmez.
Kullanım: python oto_bildirim.py <yeni_klasör> [önceki_klasör]   (önceki yoksa ham GitHub'daki yayındaki defter)"""
import glob
import json
import os
import sys

import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
KAYNAK = {"firsat": "Fırsatlar", "fibo": "FiboAyna", "ejmaG": "EMA–JMA günlük", "ejma4S": "EMA–JMA 4 saatlik", "bolge": "Bölge (PDA/GZ)",
          "mtf1s": "Günlük + 1 saat", "mtf4s": "Günlük + 4 saat", "majorG": "Büyük coinler"}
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
    if x is None: return "–"
    a = abs(x); s = f"{x:,.2f}" if a >= 1 else f"{x:.6f}".rstrip("0")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _kod(k): return str(k).replace(".US", "").replace("@OKX", "").replace("/", "")


def olaylar(yeni_dir, onceki_dir=None):
    sat = []
    for f in sorted(glob.glob(os.path.join(yeni_dir, "oto", "*.json"))):
        ad = os.path.basename(f)[:-5]; kay = ad.split("_")[0]
        if kay not in KAYNAK: continue
        hesap = ad[len(kay) + 1:]
        Y = _oku(f); O = _onceki(f"oto/{ad}.json", onceki_dir)
        if not Y or O is None: continue
        pr = PARA.get(Y.get("para"), ""); vadeli = hesap.endswith("vadeli"); bas = f"{KAYNAK[kay]} · {HESAP.get(hesap, hesap)}"
        oa = {p["id"]: p for p in O.get("acik", [])}; ok_ = {p["id"] for p in O.get("kapali", [])}
        for p in Y.get("acik", []):
            q = oa.get(p["id"])
            if q is None and p["id"] not in ok_:
                yon = ("KISA" if p.get("yon", 1) < 0 else "UZUN") if vadeli else "AL"
                ka = f" {p['kaldirac']}x" if p.get("kaldirac") else ""
                g = p.get("giris") if p.get("giris") is not None else p.get("giris_tl")
                sat.append(f"🟢 <b>AÇILDI</b> · {bas}\n<b>{_kod(p['kod'])}</b> {yon}{ka} · giriş {_sayi(g)} · stop {_sayi(p.get('stop'))} · {pr}{_sayi(p.get('tutar'))}"
                           + (f"\n<i>{p['ad']}</i>" if p.get("ad") and kay != "fibo" else ""))
            elif q is not None:
                kademe = (p.get("asama") or 0) > (q.get("asama") or 0) or (p.get("h1") and not q.get("h1"))
                if kademe:
                    if p.get("h1"): ne = f"1. hedef görüldü: %50 kapandı, {pr}{_sayi(p.get('kar_alinan'))} kesinleşti"
                    else: ne = f"H{p.get('asama')} görüldü: pozisyonun %{round((1 - (p.get('kalan') or 1)) * 100)}'i kapandı (+{(p.get('R_gercek') or 0):.2f}R kesinleşti)".replace(".", ",")
                    sat.append(f"💰 <b>KÂR ALINDI</b> · {bas}\n<b>{_kod(p['kod'])}</b> · {ne} · stop girişe çekildi")
        for p in Y.get("kapali", []):
            if p["id"] in ok_ or p["id"] not in oa: continue   # yalnız bu turda kapananlar
            k = p.get("kar") or 0
            sat.append(f"{'✅' if k >= 0 else '🔴'} <b>KAPANDI</b> · {bas}\n<b>{_kod(p['kod'])}</b> {'+' if k >= 0 else '−'}{pr}{_sayi(abs(k))} "
                       + f"({'+' if k >= 0 else '−'}%{abs((p.get('getiri') or 0) * 100):.1f}) · {(p.get('R') or 0):+.2f}R".replace(".", ",") + f" · {p.get('sebep') or ''}")
    return sat


def gonder(yeni_dir, onceki_dir=None):
    sat = olaylar(yeni_dir, onceki_dir)
    if not sat: print("oto bildirim: olay yok"); return
    import tg, datetime as dt
    b = tg.Bot("oto")
    for i in range(0, len(sat), 12):   # çok olay varsa 12'şerli mesajlar
        b.mesaj("🤖 <b>Oto hesap işlemleri</b>\n\n" + "\n\n".join(sat[i:i + 12]), f"oto_islem_{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M}_{i}", 24 * 7,
                yerine=False, sesli=True, dugme={"inline_keyboard": [[{"text": "📲 Oto hesaplar", "url": tg.UYG + "#portfoy/oto"}]]})
    b.kaydet()
    print("oto bildirim:", len(sat), "olay")


if __name__ == "__main__":
    gonder(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else None)
