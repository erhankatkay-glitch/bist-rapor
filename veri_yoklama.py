# -*- coding: utf-8 -*-
"""Gümüş/altın için TradingView XAGUSD / XAUUSD (spot) ile aynı fiyatı veren ücretsiz kaynak yoklaması (20.12.2026)."""
import io, requests, pandas as pd, yfinance as yf
for s in ("SI=F", "XAGUSD=X", "XAG=X", "XAGUSD", "GC=F", "XAUUSD=X"):
    try:
        d = yf.download(s, period="9mo", interval="1d", progress=False, auto_adjust=False)
        if d is None or d.empty: print(s, "boş"); continue
        if isinstance(d.columns, pd.MultiIndex): d.columns = d.columns.get_level_values(0)
        print(s, "son:", d.index[-1].date(), "K", round(float(d["Close"].iloc[-1]), 3), "| 9 ay tepe", round(float(d["High"].max()), 2), d["High"].idxmax().date(),
              "dip", round(float(d["Low"].min()), 2), d["Low"].idxmin().date(), "| son 60 gün dip", round(float(d["Low"].iloc[-60:].min()), 2), d["Low"].iloc[-60:].idxmin().date())
    except Exception as x: print(s, "hata", str(x)[:80])
for s in ("xagusd", "xauusd"):
    try:
        r = requests.get(f"https://stooq.com/q/d/l/?s={s}&i=d", timeout=30); d = pd.read_csv(io.StringIO(r.text)); d = d.tail(190)
        print("stooq", s, "son:", d["Date"].iloc[-1], "K", d["Close"].iloc[-1], "| tepe", d["High"].max(), d.loc[d["High"].idxmax(), "Date"], "dip", d["Low"].min(), d.loc[d["Low"].idxmin(), "Date"],
              "| son 60 dip", d["Low"].tail(60).min(), d.loc[d["Low"].tail(60).idxmin(), "Date"])
    except Exception as x: print("stooq", s, "hata", str(x)[:80])
for inst in ("XAG-USDT-SWAP",):
    try:
        r = requests.get("https://www.okx.com/api/v5/market/history-candles", params={"instId": inst, "bar": "1Dutc", "limit": 100}, timeout=30).json()["data"]
        d = pd.DataFrame(r, columns=list("tohlcvVVx")[:len(r[0])]).astype(float); d["t"] = pd.to_datetime(d["t"], unit="ms")
        print("okx", inst, "son:", d["t"].iloc[0].date(), "K", d["c"].iloc[0], "| 100 gün dip", d["l"].min(), d.loc[d["l"].idxmin(), "t"].date(), "tepe", d["h"].max())
    except Exception as x: print("okx", inst, "hata", str(x)[:80])
