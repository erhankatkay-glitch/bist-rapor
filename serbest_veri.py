# -*- coding: utf-8 -*-
"""Ücretsiz, anahtarsız ek veri kaynakları (kripto vadeli masası için).

- DefiLlama stablecoin arzı (stablecoins.llama.fi): toplam dolar stablecoin arzının 7 / 30 günlük değişimi. Arz artıyorsa piyasaya
  nakit giriyor (alıcı yakıtı), azalıyorsa çıkıyor. Masada hacim / likidite uzmanına küçük bir ek (±0,1) olarak girer.
- Forex Factory haftalık takvim (nfs.faireconomy.media, FF'nin herkese açık JSON'u): yüksek etkili ABD verileri. CRO, verinin
  2 saat öncesinden 30 dakika sonrasına kadar yeni işlem açtırmaz.
Kaynak ulaşılamazsa boş döner (masa eskisi gibi çalışır). Çıktı: turev/serbest.json."""
import datetime as dt

import requests

UA = {"User-Agent": "Mozilla/5.0 (KATKAY PWA; ucretsiz veri)"}


def stablecoin():
    r = requests.get("https://stablecoins.llama.fi/stablecoincharts/all", headers=UA, timeout=30); r.raise_for_status()
    L = [x for x in r.json() if (x.get("totalCirculatingUSD") or {}).get("peggedUSD")]
    if len(L) < 31: return None
    v = [float(x["totalCirculatingUSD"]["peggedUSD"]) for x in L]
    d7, d30 = v[-1] / v[-8] - 1, v[-1] / v[-31] - 1
    return {"toplam_milyar": round(v[-1] / 1e9, 1), "d7": round(d7, 4), "d30": round(d30, 4),
            "tarih": dt.datetime.fromtimestamp(int(L[-1]["date"]), dt.timezone.utc).date().isoformat(),
            "yon": 1 if d7 > 0.005 else -1 if d7 < -0.005 else 0}


def ff_takvim():
    r = requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", headers=UA, timeout=30); r.raise_for_status()
    out = []
    for e in r.json():
        if str(e.get("impact", "")).lower() != "high" or e.get("country") != "USD": continue
        try: t = dt.datetime.fromisoformat(str(e["date"]).replace("Z", "+00:00")).astimezone(dt.timezone.utc)
        except Exception: continue
        out.append({"zaman": t.isoformat(timespec="minutes"), "baslik": f"USD {e.get('title', '')}", "etki": "yüksek",
                    "beklenti": e.get("forecast"), "onceki": e.get("previous"), "kaynak": "Forex Factory"})
    return sorted(out, key=lambda x: x["zaman"])


def topla():
    S = {"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")}
    for ad, fn in (("stablecoin", stablecoin), ("ff_takvim", ff_takvim)):
        try: S[ad] = fn()
        except Exception as x: S[ad] = None; S.setdefault("hata", {})[ad] = str(x)[:120]
    return S


def ff_veto(liste, simdi):
    """Yüksek etkili ABD verisine 2 saatten az kaldıysa ya da 30 dakikadan az geçtiyse: veto nedeni (yoksa None)."""
    for e in liste or []:
        try:
            t = dt.datetime.fromisoformat(e["zaman"]); fark = (t - simdi).total_seconds()
            if -1800 <= fark <= 7200: return f"Forex Factory: yüksek etkili veri {e['baslik'][:40]} ({t.strftime('%H:%M')} UTC)"
        except Exception: pass
    return None


if __name__ == "__main__":
    import json
    print(json.dumps(topla(), ensure_ascii=False, indent=1))
