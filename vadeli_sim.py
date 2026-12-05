# -*- coding: utf-8 -*-
"""Vadeli (USDT-M sürekli kontrat) sanal pozisyon benzetimi — Binance'e yakın: izole marjin, kaldıraç, tasfiye fiyatı,
GERÇEK fonlama oranları (her uzlaşmada: çoğu paritede 8 saatte bir, bazılarında 4 ya da 1 saatte bir), komisyon.

Fonlama: pozisyon büyüklüğü × işaret fiyatı × fonlama oranı; oran artıysa uzun (AL) öder kısa (SAT) alır, eksiyse tersi.
Kaynak: Binance halka açık fonlama geçmişi; erişilemezse OKX (aynı parite) geçmişi. Uzlaşma anındaki fiyat yerine son fiyat
kullanılır (küçük fark). Tasfiye (izole): AL giriş × (1 − 1/K + bakım), SAT giriş × (1 + 1/K − bakım); bakım marjini %0,5.
Gerçek para ve emir yok."""
import time

import requests

MMR = 0.005
_ONB = {}


def _binance(baz, bas, bit):
    r = requests.get("https://fapi.binance.com/fapi/v1/fundingRate", params={"symbol": f"{baz}USDT", "startTime": int(bas), "endTime": int(bit), "limit": 1000}, timeout=10)
    r.raise_for_status()
    return [(int(x["fundingTime"]), float(x["fundingRate"])) for x in r.json()]


def _okx(baz, bas, bit):
    out, after = [], None
    for _ in range(5):
        p = {"instId": f"{baz}-USDT-SWAP", "limit": 100}
        if after: p["after"] = after
        r = requests.get("https://www.okx.com/api/v5/public/funding-rate-history", params=p, timeout=10); r.raise_for_status()
        d = r.json().get("data") or []
        if not d: break
        for x in d:
            t = int(x["fundingTime"]); out.append((t, float(x.get("realizedRate") or x["fundingRate"])))
        after = d[-1]["fundingTime"]
        if int(after) <= bas: break
        time.sleep(0.1)
    return sorted((t, f) for t, f in out if bas < t <= bit)


def fonlamalar(baz, bas, bit):
    """(bas, bit] arasındaki uzlaşmalar: [(zaman_ms, oran)], kaynak."""
    k = (baz, int(bas) // 3_600_000, int(bit) // 3_600_000)
    if k in _ONB: return _ONB[k]
    sonuc = ([], None)
    for ad, fn in (("Binance", _binance), ("OKX", _okx)):
        try:
            L = [(t, f) for t, f in fn(baz, bas, bit) if bas < t <= bit]
            sonuc = (L, ad); break
        except Exception:
            continue
    _ONB[k] = sonuc
    return sonuc


def _ms(z):
    import datetime as dt
    if isinstance(z, (int, float)): return int(z)
    return int(dt.datetime.fromisoformat(str(z).replace("Z", "+00:00")).timestamp() * 1000)


# Sarılı (wrapped) coinlerin vadeli sözleşmesi yok: sinyal kaçmasın diye işlem asıl coinin sürekli sözleşmesinde açılmış sayılır
# (WBTC ≈ BTC fiyatı birebir izler). Fonlama, işaret fiyatı ve tasfiye o sözleşmeden.
VEKIL = {"WBTC": "BTC", "WETH": "ETH", "WBETH": "ETH", "WSOL": "SOL", "WBNB": "BNB", "STETH": "ETH", "WSTETH": "ETH", "CBBTC": "BTC", "BTCB": "BTC"}


def vadeli_baz(kod):
    b = str(kod).split("/")[0].split("@")[0].upper()
    return VEKIL.get(b, b)


def isle(p, fiyat, simdi_ms=None):
    """Pozisyona son uzlaşmalardan bu yana fonlamayı ekler ve Binance alanlarını doldurur. p: giris, yon, tutar (marjin), kaldirac,
    acilis (ISO ya da ms). Dönüş: bu çağrıda eklenen fonlama (artı = ödenen)."""
    simdi_ms = simdi_ms or int(time.time() * 1000)
    L = p.get("kaldirac") or 1; yon = p.get("yon", 1); g = float(p["giris"])
    adet = p["tutar"] * L / g
    if vadeli_baz(p["kod"]) != str(p["kod"]).split("/")[0].split("@")[0].upper():
        p["vadeli_kod"] = vadeli_baz(p["kod"]) + "/USDT"
        if not p.get("vekil_fon"):   # önceden sarılı coinin (fonlaması olmayan) adıyla işlenmiş: asıl sözleşmenin fonlamasıyla baştan say
            p["vekil_fon"] = True; p["fon_son"] = None; p["fonlama"] = 0.0; p["fon_sayi"] = 0
    p["buyukluk"] = round(adet, 8); p["notional"] = round(adet * fiyat, 2); p["fiyat"] = fiyat
    p["tasfiye"] = g * (1 - yon * (1.0 / L - MMR)) if L > 1 else None
    son = p.get("fon_son") or _ms(p["acilis"])
    eklenen = 0.0
    if L > 1 and simdi_ms > son:
        baz = vadeli_baz(p["kod"])
        Ls, kay = fonlamalar(baz, son, simdi_ms)
        for t, f in Ls:
            od = adet * fiyat * f * yon                 # artı oran: uzun öder, kısa alır
            eklenen += od; p["fon_sayi"] = p.get("fon_sayi", 0) + 1
        if kay: p["fon_kaynak"] = kay; p["fon_son"] = simdi_ms      # kaynak okunduysa bu ana kadarki uzlaşmalar işlendi
    p["fonlama"] = round(p.get("fonlama", 0.0) + eklenen, 4)
    p["sure_saat"] = round((simdi_ms - _ms(p["acilis"])) / 3_600_000, 1)
    return eklenen
