# -*- coding: utf-8 -*-
"""Masa teşhisi (20.12.2026): kapanan / gölge işlemlerin giriş, stop, çıkış nedeni, süre, R dökümü — zarar nereden geliyor?
FiboAyna kaynaklı işlemlerde strateji adı YAZILMAZ (yalnız "FiboAyna"). Fiyat/sinyal verisi şifreli dosyadan okunur, günlüğe yalnız özet."""
import json, collections
import numpy as np, pandas as pd
import oto_sanal as OS


def _yol(p):
    y = str(p.get("yol") or p.get("kaynak") or "?")
    return "FiboAyna" if "fibo" in y.lower() else y[:40]


def _sure(p):
    try: return round((pd.Timestamp(p["kapanis"]) - pd.Timestamp(p["acilis"])).total_seconds() / 3600, 1)
    except Exception: return None


def main():
    S = OS._al("oto/kvmasa_kripto_vadeli.json") or {}
    K = S.get("kapali") or []
    print("başlangıç:", S.get("baslangic"), "· nakit", S.get("nakit"), "· kapanan", len(K), "· açık", len(S.get("acik") or []))
    print("alanlar:", sorted({k for p in K for k in p})[:60])
    for p in K:
        rp = abs(p["giris"] - p["stop"]) / p["giris"] if p.get("giris") else None
        hareket = (p["cikis"] - p["giris"]) / p["giris"] * p["yon"] if p.get("giris") else None
        print(f'{p.get("acilis","")[:16]} → {str(p.get("kapanis",""))[:16]} ({_sure(p)} sa) {p.get("kod")} {"UZUN" if p["yon"] > 0 else "KISA"} yol={_yol(p)} '
              f'puan={p.get("puan")} giriş={p.get("giris")} stop={p.get("stop")} stop%={rp and round(rp*100,2)} çıkış={p.get("cikis")} hareket%={hareket and round(hareket*100,2)} '
              f'kaldıraç={p.get("kaldirac")} risk$={p.get("risk_usd")} kâr$={p.get("kar")} R={p.get("R")} fonlama={p.get("fonlama")} | {p.get("sebep")}')
        for o in (p.get("olaylar") or [])[:6]: print("     ·", o.get("t", "")[:16], o.get("karar"), o.get("neden"))
    for p in S.get("acik") or []:
        print("AÇIK", p.get("acilis", "")[:16], p.get("kod"), p["yon"], _yol(p), "giriş", p.get("giris"), "stop", p.get("stop"), "kâr şimdi", p.get("kar_simdi"))
    G = (S.get("golge") or {}).get("kapali") or []
    print("\nGÖLGE kapanan", len(G))
    by = collections.defaultdict(list); seb = collections.Counter()
    for g in G:
        by[_yol(g)].append(g["R"]); seb[str(g.get("sebep"))[:50]] += 1
    for y, r in by.items(): print(f"  {y}: n={len(r)} ort_R={np.mean(r):+.2f} kazanma={np.mean([x > 0 for x in r]):.0%}")
    print("  çıkış nedenleri:", seb.most_common(8))
    for g in G[-24:]:
        rp = abs(g["giris"] - g["stop"]) / g["giris"]
        print(f'  {g.get("acilis","")[:16]} → {str(g.get("kapanis",""))[:16]} ({_sure(g)} sa) {g["kod"]} {"UZUN" if g["yon"] > 0 else "KISA"} {_yol(g)} stop%={rp*100:.2f} R={g["R"]} | {g.get("sebep")}')
    KO = S.get("karsi_olgu") or {}
    print("\nkarşı-olgu özet:", json.dumps({k: v for k, v in KO.items() if k != "defter"}, ensure_ascii=False, default=str)[:1500])


if __name__ == "__main__":
    main()
