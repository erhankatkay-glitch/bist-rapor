# -*- coding: utf-8 -*-
"""CFTC Commitments of Traders (COT) — vadeli piyasalarda kim ne tarafta? (resmi açık veri, publicreporting.cftc.gov SODA API)

Her salı itibarıyla açık pozisyonun dağılımı, cuma 15:30 ET'de yayımlanır.
  Emtia (Disaggregated, yalnız vadeli): "fonlar" (managed money = spekülatif fonlar) ve "üretici/ticari" (producer/merchant = korunma yapan
    gerçek kullanıcılar) net konumu.
  Finansal (Traders in Financial Futures): "hedge fonlar" (leveraged money) ve "varlık yöneticileri" (asset manager: emeklilik fonu, yatırım fonu).
Ölçüler: net konum (uzun − kısa), açık pozisyona oranı, COT endeksi (net konumun son 156 haftalık aralıktaki yeri, 0-100), 1 ve 4 haftalık değişim.
Okuma (literatürdeki yaygın yorum; kendi sınamamızdan geçmeden sinyal sayılmaz): fon endeksi ≥ 90 kalabalık uzun (geri dönüş riski),
≤ 10 kalabalık kısa (kısa sıkışması potansiyeli); ticari kesim endeksi uç değerde ise fonların tersi yönde "akıllı para" sayılır.
Çıktı: bulten/cot/ozet.json. Kullanım: python cot.py <cikti>. Yatırım tavsiyesi değildir."""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd
import requests

API = "https://publicreporting.cftc.gov/resource/"
DISAGG, TFF = "72hh-3qpy", "gpe5-46if"
# bizim kod → (CFTC sözleşme kodu, ad)
EMTIA = {"ALTIN": ("088691", "Altın"), "GUMUS": ("084691", "Gümüş"), "BAKIR": ("085692", "Bakır"), "PALADYUM": ("075651", "Paladyum"),
         "PLATIN": ("076651", "Platin"), "WTI": ("067651", "Ham petrol (WTI)"), "BRENT": ("06765T", "Brent petrol"), "DOGALGAZ": ("023651", "Doğal gaz"),
         "BUGDAY": ("001602", "Buğday"), "MISIR": ("002602", "Mısır"), "SOYA": ("005602", "Soya"), "KAHVE": ("083731", "Kahve"),
         "KAKAO": ("073732", "Kakao"), "SEKER": ("080732", "Şeker"), "PAMUK": ("033661", "Pamuk")}
FINANS = {"SP500": ("13874A", "S&P 500"), "NDX": ("209742", "Nasdaq 100"), "DOW": ("124603", "Dow Jones"), "RUT": ("239742", "Russell 2000"),
          "BTC": ("133741", "Bitcoin (CME)"), "ETH": ("146021", "Ether (CME)"), "DXY": ("098662", "Dolar endeksi"), "VIX": ("1170E1", "VIX"),
          "UST10": ("043602", "ABD 10 yıllık tahvil"), "EUR": ("099741", "Euro")}
ESLE = {"GRAMALTIN": "ALTIN", "GRAMGUMUS": "GUMUS", "BTC/USDT": "BTC", "ETH/USDT": "ETH"}   # bizim varlık → COT kaydı
HAFTA = 156   # COT endeksi penceresi (3 yıl)


def _cek(ds, kodlar, alanlar, yil=4):
    bas = (dt.date.today() - dt.timedelta(days=365 * yil)).isoformat()
    w = "cftc_contract_market_code in(" + ",".join(f"'{k}'" for k in kodlar) + f") AND report_date_as_yyyy_mm_dd > '{bas}'"
    r = requests.get(API + ds + ".json", params={"$select": ",".join(["report_date_as_yyyy_mm_dd", "cftc_contract_market_code", "open_interest_all"] + alanlar),
                                                  "$where": w, "$limit": 50000, "$order": "report_date_as_yyyy_mm_dd"}, timeout=90)
    r.raise_for_status()
    d = pd.DataFrame(r.json())
    if not len(d): return d
    d["tarih"] = pd.to_datetime(d["report_date_as_yyyy_mm_dd"]).dt.date
    for c in ["open_interest_all"] + alanlar: d[c] = pd.to_numeric(d[c], errors="coerce")
    return d


def endeks(s, n=HAFTA):
    """COT endeksi: son değerin son n haftalık aralıktaki yeri (0-100)."""
    x = s.dropna().iloc[-n:]
    if len(x) < 26: return None
    lo, hi = x.min(), x.max()
    return None if hi == lo else round(float((x.iloc[-1] - lo) / (hi - lo) * 100), 1)


def oku(sp, uz, ks, oi):
    """Bir oyuncu grubu: net, açık pozisyona oranı, COT endeksi, 1 ve 4 haftalık değişim (açık pozisyonun yüzdesi olarak)."""
    net = sp[uz] - sp[ks]; o = sp[oi].replace(0, np.nan)
    return {"net": int(net.iloc[-1]), "net_oi": round(float(net.iloc[-1] / o.iloc[-1]), 4), "endeks": endeks(net),
            "d1": round(float((net.iloc[-1] - net.iloc[-2]) / o.iloc[-1]), 4) if len(net) > 1 else None,
            "d4": round(float((net.iloc[-1] - net.iloc[-5]) / o.iloc[-1]), 4) if len(net) > 4 else None,
            "seri": [int(x) for x in net.iloc[-52:]]}


def yorum(fon, ticari=None):
    """Kısa Türkçe okuma + yön ipucu (−1…+1; aşırı uçlarda karşıt, ticari kesim uçta ise onunla aynı yön)."""
    p, m = 0.0, []
    e = fon.get("endeks")
    if e is not None:
        if e >= 90: p -= 0.5; m.append(f"fonlar son 3 yılın en uzun konumuna yakın (endeks {e:.0f}): kalabalık uzun, geri dönüş riski")
        elif e <= 10: p += 0.5; m.append(f"fonlar son 3 yılın en kısa konumuna yakın (endeks {e:.0f}): kalabalık kısa, sıkışma potansiyeli")
        elif e >= 70: m.append(f"fonlar uzun tarafta yoğun (endeks {e:.0f})")
        elif e <= 30: m.append(f"fonlar kısa tarafta yoğun (endeks {e:.0f})")
        else: m.append(f"fonlar dengeli (endeks {e:.0f})")
    if fon.get("d4") is not None and abs(fon["d4"]) >= 0.05:
        m.append(f"son 4 haftada fon net konumu {abs(fon['d4']) * 100:.0f} puan {'arttı' if fon['d4'] > 0 else 'azaldı'} (açık pozisyona oranla)")
    if ticari and ticari.get("endeks") is not None:
        t = ticari["endeks"]
        if t >= 90: p += 0.4; m.append(f"üretici/ticari kesim 3 yılın en uzun konumunda (endeks {t:.0f}): gerçek kullanıcılar alıcı")
        elif t <= 10: p -= 0.4; m.append(f"üretici/ticari kesim 3 yılın en kısa konumunda (endeks {t:.0f}): gerçek kullanıcılar satıcı")
    return round(max(-1.0, min(1.0, p)), 2), m


def calistir(cikti):
    out = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kaynak": "CFTC Commitments of Traders (publicreporting.cftc.gov)",
           "emtia": {}, "finans": {}}
    try:
        d = _cek(DISAGG, [v[0] for v in EMTIA.values()], ["m_money_positions_long_all", "m_money_positions_short_all", "prod_merc_positions_long", "prod_merc_positions_short"])
        for k, (kod, ad) in EMTIA.items():
            s = d[d["cftc_contract_market_code"] == kod].sort_values("tarih")
            if len(s) < 30: continue
            fon = oku(s, "m_money_positions_long_all", "m_money_positions_short_all", "open_interest_all")
            tic = oku(s, "prod_merc_positions_long", "prod_merc_positions_short", "open_interest_all")
            p, m = yorum(fon, tic)
            out["emtia"][k] = {"ad": ad, "tarih": str(s["tarih"].iloc[-1]), "acik_poz": int(s["open_interest_all"].iloc[-1]), "fon": fon, "ticari": tic, "ipucu": p, "yorum": m}
    except Exception as x:
        print("COT emtia alınamadı:", x, file=sys.stderr)
    try:
        d = _cek(TFF, [v[0] for v in FINANS.values()], ["lev_money_positions_long", "lev_money_positions_short", "asset_mgr_positions_long", "asset_mgr_positions_short"])
        for k, (kod, ad) in FINANS.items():
            s = d[d["cftc_contract_market_code"] == kod].sort_values("tarih")
            if len(s) < 30: continue
            hf = oku(s, "lev_money_positions_long", "lev_money_positions_short", "open_interest_all")
            vy = oku(s, "asset_mgr_positions_long", "asset_mgr_positions_short", "open_interest_all")
            p, m = yorum(hf)
            m = [x.replace("fonlar", "hedge fonlar").replace("fon net", "hedge fon net") for x in m]
            if vy.get("endeks") is not None:
                m.append(f"varlık yöneticileri (uzun vadeli kurumlar) endeks {vy['endeks']:.0f}")
            out["finans"][k] = {"ad": ad, "tarih": str(s["tarih"].iloc[-1]), "acik_poz": int(s["open_interest_all"].iloc[-1]), "hedge": hf, "kurum": vy, "ipucu": p, "yorum": m}
    except Exception as x:
        print("COT finans alınamadı:", x, file=sys.stderr)
    if not out["emtia"] and not out["finans"]: raise SystemExit("COT verisi alınamadı")
    os.makedirs(os.path.join(cikti, "cot"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "cot", "ozet.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    for g in ("emtia", "finans"):
        for k, v in out[g].items(): print(g, k, v["tarih"], (v.get("fon") or v.get("hedge"))["endeks"], v["ipucu"], "|", "; ".join(v["yorum"][:2]))


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
