# -*- coding: utf-8 -*-
"""Coinalyze (ücretsiz API, anahtar GitHub Secrets'ta: COINALYZE_KEY) — Binance USDT sürekli vadelilerinin kendi verisi.

GitHub sunucuları ABD'de olduğu için Binance'in vadeli API'si (fapi) engelli; Coinalyze Binance'in açık pozisyonunu, fonlamasını,
likidasyonlarını ve long/short oranını toplayıp veriyor. Sınır: dakikada 40 istek, her sembol bir istek sayılıyor (20'li paket).
Masanın evrenindeki coinler (Binance USDT, hacim ≥ 1 milyon $) için 2 saatte bir:
  - açık pozisyon (USD) ve 24 saatlik değişimi  - güncel fonlama  - son 24 saatin long / short likidasyonları (USD)
  - long/short hesap oranı (son ve 24 saat önceki)
Çıktı: turev/coinalyze.json → kv_masa okur (yoksa OKX verisiyle devam). Kullanım: python coinalyze_veri.py <cikti>"""
import datetime as dt
import json
import os
import sys
import time

import requests

API = "https://api.coinalyze.net/v1"
SINIR = 36          # dakikada en çok istek (40'ın altında pay)
BUTCE_SN = 17 * 60  # iş 32 dk sınırlı; tek çağrı hız sınırında uzun bekleyebildiği için (18.12: 21 dk bütçe 23,5 dk sürdü) geniş pay
_cagri = []


def log(*a): print(*a, flush=True)


def al(yol, **prm):
    anahtar = (os.environ.get("COINALYZE_KEY") or "").strip()
    n = len(str(prm.get("symbols", "x")).split(","))
    while True:                                   # dakikalık sınır: son 60 sn'deki istek sayısı
        simdi = time.time(); _cagri[:] = [t for t in _cagri if simdi - t < 60]
        if len(_cagri) + n <= SINIR: break
        time.sleep(61 - (simdi - _cagri[0]))
    _cagri.extend([time.time()] * n)
    for _ in range(3):
        r = requests.get(f"{API}/{yol}", params=prm, headers={"api_key": anahtar}, timeout=30)
        if r.status_code == 429: time.sleep(float(r.headers.get("Retry-After", 10)) + 1); continue
        r.raise_for_status(); return r.json()
    return []


def evren():
    import kv_masa as KM, oto_sanal as OS
    return [b for b in KM.evren(OS._al) if b not in OS.VADELISIZ]


def calistir(cikti):
    if not (os.environ.get("COINALYZE_KEY") or "").strip(): log("COINALYZE_KEY yok: atlandı"); return
    t0 = time.time()
    try: ex = al("exchanges")
    except Exception as e: log("borsa listesi alınamadı:", str(e)[:80]); ex = []
    kod = next((e["code"] for e in ex if str(e.get("name", "")).lower() == "binance"), None) or "A"   # Coinalyze'da Binance = A (18.12.2026: /exchanges 404 verdi)
    piyasa = {}
    for m in al("future-markets"):
        if m.get("exchange") == kod and m.get("is_perpetual") and m.get("quote_asset") == "USDT":
            piyasa.setdefault(str(m["base_asset"]).upper(), m["symbol"])
    EV = [b for b in evren() if b in piyasa]; log("Binance kodu", kod, "· evren", len(EV), "coin")
    # 18.12.2026: evren 352 coine çıkınca (dakikada 36 istek, her sembol × 4 uç) tur ~40 dk sürüp 25 dk sınırına takılıyordu → 6 gün veri yok.
    # Evren hacme göre sıralı: süre bütçesi dolunca durulur, o ana kadarki (en likit) coinler yazılır.
    simdi = int(time.time()); bas = simdi - 26 * 3600; O = {}
    for i in range(0, len(EV), 20):
        if time.time() - t0 > BUTCE_SN: log(f"süre bütçesi doldu: {i} / {len(EV)} coin işlendi"); break
        parti = EV[i:i + 20]; S = ",".join(piyasa[b] for b in parti); ters = {piyasa[b]: b for b in parti}
        try:
            for x in al("open-interest-history", symbols=S, interval="1hour", **{"from": bas, "to": simdi}, convert_to_usd="true"):
                h = x.get("history") or []
                if len(h) >= 2:
                    son = h[-1]["c"]; once = next((z["c"] for z in h if z["t"] >= simdi - 24 * 3600 - 1800), h[0]["c"])
                    O.setdefault(ters[x["symbol"]], {}).update(oi_usd=round(son), oi_24s=round(son / once - 1, 4) if once else None)
            for x in al("funding-rate", symbols=S):
                O.setdefault(ters[x["symbol"]], {})["fonlama"] = x.get("value")
            for x in al("liquidation-history", symbols=S, interval="1hour", **{"from": simdi - 24 * 3600, "to": simdi}, convert_to_usd="true"):
                h = x.get("history") or []
                O.setdefault(ters[x["symbol"]], {}).update(lik_long_24s=round(sum(z.get("l", 0) for z in h)), lik_short_24s=round(sum(z.get("s", 0) for z in h)))
            for x in al("long-short-ratio-history", symbols=S, interval="1hour", **{"from": bas, "to": simdi}):
                h = x.get("history") or []
                if h:
                    once = next((z["r"] for z in h if z["t"] >= simdi - 24 * 3600 - 1800), h[0]["r"])
                    O.setdefault(ters[x["symbol"]], {}).update(ls_oran=h[-1]["r"], ls_24s_once=once)
        except Exception as e:
            log("parti hatası", parti[:3], str(e)[:100])
        log(i + len(parti), "/", len(EV))
    os.makedirs(os.path.join(cikti, "turev"), exist_ok=True)
    json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kaynak": "Coinalyze (Binance USDT sürekli vadeli)",
               "coin": O}, open(os.path.join(cikti, "turev", "coinalyze.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    log("yazıldı:", len(O), "coin")


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
