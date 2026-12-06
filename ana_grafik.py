# -*- coding: utf-8 -*-
"""Ana göstergeler: her piyasanın ana enstrümanları için günlük mum verisi → bulten/ana/<id>.json + ana/liste.json.

Uygulamanın ana sayfasındaki "Ana göstergeler" kutuları ve dokununca açılan grafik sayfası bunu kullanır.
- BIST: BIST 100, BIST 30 (TL) ve dolar karşılıkları (her mum o günün USD/TRY kapanışına bölünür).
- Emtia: altın, gümüş, paladyum, bakır — dolar (ons / libre) ve TL (altın ve gümüş gram; paladyum ve bakır ons / libre × USD/TRY).
- ABD: S&P 500, Nasdaq 100, Dow Jones, Russell 2000 (yalnız dolar).
Kripto bu dosyada yok: uygulama Binance'ten (USDT ve TL pariteleri) doğrudan alır.
Kullanım: python ana_grafik.py <cikti>"""
import datetime as dt
import json
import os
import sys

import pandas as pd

GUN = 800   # yaklaşık 3 yıllık günlük mum
# id: (ad, grup, para, birim, kaynak, dönüşüm)   kaynak: ("varlik", kod) bist_teknik.gunluk_veri ya da ("yahoo", sembol)
LISTE = {
    "XU100": ("BIST 100", "bist", "₺", "puan", ("yahoo", "XU100.IS"), None),
    "XU030": ("BIST 30", "bist", "₺", "puan", ("yahoo", "XU030.IS"), None),
    "XU100USD": ("BIST 100 ($)", "bist", "$", "puan, dolar", ("yahoo", "XU100.IS"), "usd"),
    "XU030USD": ("BIST 30 ($)", "bist", "$", "puan, dolar", ("yahoo", "XU030.IS"), "usd"),
    "ALTIN": ("Ons altın", "emtia", "$", "$/ons", ("varlik", "ALTIN"), None),
    "GRAMALTIN": ("Gram altın", "emtia", "₺", "₺/gram", ("varlik", "GRAMALTIN"), None),
    "GUMUS": ("Ons gümüş", "emtia", "$", "$/ons", ("varlik", "GUMUS"), None),
    "GRAMGUMUS": ("Gram gümüş", "emtia", "₺", "₺/gram", ("varlik", "GRAMGUMUS"), None),
    "PALADYUM": ("Paladyum", "emtia", "$", "$/ons", ("varlik", "PALADYUM"), None),
    "PALADYUMTL": ("Paladyum (TL)", "emtia", "₺", "₺/ons", ("varlik", "PALADYUM"), "tl"),
    "BAKIR": ("Bakır", "emtia", "$", "$/libre", ("varlik", "BAKIR"), None),
    "BAKIRTL": ("Bakır (TL)", "emtia", "₺", "₺/libre", ("varlik", "BAKIR"), "tl"),
    "SP500": ("S&P 500", "abd", "$", "puan", ("yahoo", "^GSPC"), None),
    "NDX": ("Nasdaq 100", "abd", "$", "puan", ("yahoo", "^NDX"), None),
    "DOW": ("Dow Jones", "abd", "$", "puan", ("yahoo", "^DJI"), None),
    "RUT": ("Russell 2000", "abd", "$", "puan", ("yahoo", "^RUT"), None),
}


def _yahoo(s):
    import yfinance as yf
    import bist_rapor as br
    h = br._naive(yf.Ticker(s).history(period="5y", interval="1d", auto_adjust=True))
    if h is None or h.empty: raise ValueError(f"{s}: veri yok")
    h.index = pd.to_datetime(h.index).normalize()
    return h[["Open", "High", "Low", "Close"]].dropna(subset=["Close"])


def _kur():
    k = _yahoo("TRY=X")["Close"]
    return k[~k.index.duplicated(keep="last")]


def veri(kaynak):
    tur, k = kaynak
    if tur == "yahoo": return _yahoo(k)
    import bist_teknik as TK
    h, _ = TK.gunluk_veri(k)
    h.index = pd.to_datetime(h.index).normalize()
    return h[["Open", "High", "Low", "Close"]]


def _yuvarla(x):
    a = abs(x)
    return round(float(x), 2 if a >= 100 else 4 if a >= 1 else 6)


KRIPTO_TL = ("BTC/TRY", "ETH/TRY", "SOL/TRY", "XRP/TRY")   # FiboAyna çizimi için (uygulama mumları Binance'ten alır)


def tum_seriler(kripto=False):
    """{id: tüm geçmiş günlük OHLCV} — FiboAyna çizimi (fibo/ana.json) ve kutular aynı seriyi kullanır."""
    kur = None; onbellek = {}; out = {}
    for i, (ad, grup, para, birim, kaynak, donus) in LISTE.items():
        try:
            if kaynak not in onbellek: onbellek[kaynak] = veri(kaynak)
            h = onbellek[kaynak].copy()
            h = h[~h.index.duplicated(keep="last")].sort_index()
            for c in ("Open", "High", "Low"): h[c] = h[c].fillna(h["Close"])
            if donus:
                if kur is None: kur = _kur()
                f = kur.reindex(h.index, method="ffill")
                h = h[["Open", "High", "Low", "Close"]].div(f, axis=0) if donus == "usd" else h[["Open", "High", "Low", "Close"]].mul(f, axis=0)
                h = h.dropna()
            h = h[["Open", "High", "Low", "Close"]].copy(); h["Volume"] = 0.0
            out[i] = h
        except Exception as x:
            print("ana seri alınamadı:", i, x, file=sys.stderr)
    if kripto:
        import bist_kripto as KR
        for k in KRIPTO_TL:
            try:
                b, p, br = KR.coz(k); h = KR.mumlar(b, "TRY", br, gun=3000)[0]
                h.index = pd.to_datetime(h.index).normalize()
                h = h[h.index < pd.Timestamp.utcnow().tz_localize(None).normalize()]     # yalnız kapanmış günlük mumlar
                out[k.replace("/", "")] = h[["Open", "High", "Low", "Close", "Volume"]]
            except Exception as x:
                print("kripto TL alınamadı:", k, x, file=sys.stderr)
    return out


def canli_yama(S, cikti):
    """Yahoo, BIST endekslerinin günlük mumunu çoğu zaman bir gün geç yayınlar (06.12'de XU100'ün son mumu 03.12 idi). Aynı işte üretilen
    canli/bist.json'daki endeks değeri (tarihiyle) daha yeniyse son mum ondan tamamlanır: yeni günse kapanışla eklenir, aynı günse kapanış
    güncellenir. Yalnız TL endeksler (dolar karşılıkları kur gerektirdiği için olduğu gibi kalır)."""
    f = os.path.join(cikti, "canli", "bist.json")
    try:
        C = json.load(open(f, encoding="utf-8")) if os.path.exists(f) else \
            __import__("requests").get("https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/canli/bist.json", timeout=20).json()
    except Exception:
        return
    for i in ("XU100", "XU030"):
        v = (C.get("fiyat") or {}).get(i)
        if i not in S or not v or not v[0] or len(v) < 4 or not v[3]: continue
        h = S[i]; g = pd.Timestamp(v[3]); p = float(v[0])
        if g > h.index[-1]:
            S[i] = pd.concat([h, pd.DataFrame({"Open": [p], "High": [p], "Low": [p], "Close": [p], "Volume": [0.0]}, index=[g])])
        elif g == h.index[-1]:
            h = h.copy(); h.loc[g, "Close"] = p; h.loc[g, "High"] = max(h.loc[g, "High"], p); h.loc[g, "Low"] = min(h.loc[g, "Low"], p); S[i] = h


def calistir(cikti):
    os.makedirs(os.path.join(cikti, "ana"), exist_ok=True)
    liste = []
    S = tum_seriler()
    canli_yama(S, cikti)
    for i, (ad, grup, para, birim, kaynak, donus) in LISTE.items():
        try:
            if i not in S: continue
            h = S[i].iloc[-GUN:]
            if len(h) < 30: raise ValueError("az veri")
            d = {"id": i, "ad": ad, "grup": grup, "para": para, "birim": birim, "zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
                 "t": [x.strftime("%Y-%m-%d") for x in h.index], **{k: [_yuvarla(v) for v in h[c]] for k, c in
                                                                     (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close"))}}
            json.dump(d, open(os.path.join(cikti, "ana", f"{i}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
            c = d["c"]
            liste.append({"id": i, "ad": ad, "grup": grup, "para": para, "birim": birim, "son": c[-1], "deg": c[-1] / c[-2] - 1 if c[-2] else None,
                          "tarih": d["t"][-1], "seri": c[-40:]})
            print(i, len(c), c[-1])
        except Exception as x:
            print("ana grafik alınamadı:", i, x, file=sys.stderr)
    if liste:
        json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "liste": liste},
                  open(os.path.join(cikti, "ana", "liste.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
