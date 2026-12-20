# -*- coding: utf-8 -*-
"""Ons altın / gümüş için SPOT'a yakın günlük mum (20.12.2026).
Yahoo GC=F / SI=F vadeli (COMEX, sürekli kontrat): uç fiyatlar ve son günler TradingView XAUUSD / XAGUSD'den sapıyordu (25.11 gümüş dibi Yahoo 40,05,
spot 38,2; cuma mumu pazar günü hâlâ yoktu) → FiboAyna'nın 0 noktası farklı çıkıyordu. OKX XAU-/XAG-USDT-SWAP (7/24, spot fiyatı izleyen sürekli
sözleşme; canlı fiyatta zaten kullanılıyor) günlük mumları (UTC günü) sözleşmenin var olduğu dönem için Yahoo'nun yerine konur; öncesi Yahoo'dur
ve birleşme gününde oranla hizalanır (sıçrama olmaz). Çizim / kural değişmez, yalnız veri."""
import time
import pandas as pd
import requests

OKX = {"GC=F": "XAU-USDT-SWAP", "SI=F": "XAG-USDT-SWAP"}


def okx_gunluk(inst, sayfa=30):
    out = []; after = None
    for _ in range(sayfa):
        p = {"instId": inst, "bar": "1Dutc", "limit": 100}
        if after: p["after"] = after
        try:
            r = requests.get("https://www.okx.com/api/v5/market/history-candles", params=p, timeout=20).json().get("data") or []
        except Exception:
            break
        if not r: break
        out += r; after = r[-1][0]
        if len(r) < 100: break
        time.sleep(0.12)
    if not out: return None
    d = pd.DataFrame([x[:6] for x in out], columns=["t", "Open", "High", "Low", "Close", "Volume"]).astype(float)
    d.index = pd.to_datetime(d["t"].astype("int64"), unit="ms").dt.normalize(); d = d.drop(columns="t").sort_index()
    return d[~d.index.duplicated(keep="last")]


def birlestir(y, o):
    """y: Yahoo (vadeli) günlük, o: OKX spot-swap günlük → OKX döneminde OKX, öncesi oranla hizalanmış Yahoo."""
    if o is None or o.empty: return y
    if y is None or y.empty: return o
    yi = y.copy(); tz = yi.index.tz
    yi.index = (yi.index.tz_convert("UTC").tz_localize(None) if tz is not None else yi.index).normalize()
    bas = o.index[0]; ort = yi.index[yi.index >= bas]
    oran = float(o["Close"].reindex(ort[:5]).dropna().mean() / yi["Close"].reindex(ort[:5]).dropna().mean()) if len(ort) else 1.0
    if not (0.8 < oran < 1.25): oran = 1.0
    once = yi[yi.index < bas].copy()
    for c in ("Open", "High", "Low", "Close"): once[c] = once[c] * oran
    yeni = o.copy()
    if "Volume" in yi: yeni["Volume"] = yi["Volume"].reindex(yeni.index).fillna(0.0)
    d = pd.concat([once, yeni[[c for c in once.columns if c in yeni.columns]]]).sort_index()
    d = d[~d.index.duplicated(keep="last")]
    if tz is not None: d.index = d.index.tz_localize(tz)   # takvim günü korunur (UTC→yerel dönüşüm günü kaydırırdı)
    return d


def uygula(out, harita):
    """out: {kod: yahoo df}, harita: {kod: yahoo sembol} → GC=F / SI=F kodları OKX ile birleştirilir (başarısızsa dokunulmaz)."""
    for k, s in harita.items():
        if s in OKX and k in out:
            try:
                o = okx_gunluk(OKX[s])
                if o is not None and len(o) > 30:
                    out[k] = birlestir(out[k], o); print(f"{k}: spot-swap günlük ({OKX[s]}, {len(o)} gün, {o.index[0].date()}→)", flush=True)
            except Exception as x:
                print(k, "OKX spot birleşmedi:", str(x)[:60], flush=True)
    return out
