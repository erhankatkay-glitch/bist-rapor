# -*- coding: utf-8 -*-
"""SEC bilanço okuyucu (ABD): şirketlerin 10-Q / 10-K ile resmî olarak bildirdiği rakamlar (SEC EDGAR XBRL "company facts").

Fikir: Jake Schincariol'un trader-skill / trader-analyst aracı (MIT). Yahoo'dan bağımsız, birinci elden kaynak:
çeyreklik ciro, brüt / faaliyet / net kâr, seyreltilmiş hisse başı kâr; her çeyrek bir yıl önceki aynı çeyrekle kıyaslanır, son 12 ay (TTM).
4. çeyrek ayrı bildirilmediyse yıllık rakamdan ilk üç çeyrek düşülerek bulunur.
SEC kuralı: istekte iletişim bilgisi (User-Agent) zorunlu, saniyede en çok 10 istek. Ortam değişkeni SEC_USER_AGENT ile değiştirilebilir.
Kullanım: python sec_bilanco.py <cikti> [adet]   → <cikti>/temel/abd_sec.json"""
import datetime as dt
import json
import os
import sys
import time

UA = os.environ.get("SEC_USER_AGENT") or "KATKAY Yatirim arastirma erhankatkay-glitch@users.noreply.github.com"
ETIKET = {
    "ciro": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax",
             "RevenuesNetOfInterestExpense", "InterestAndDividendIncomeOperating"],
    "brut": ["GrossProfit"],
    "faaliyet": ["OperatingIncomeLoss"],
    "net": ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"],
    "hbk": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"],
}


def _get(url, oturum):
    for i in range(4):
        r = oturum.get(url, timeout=30)
        if r.status_code == 200: return r.json()
        if r.status_code in (429, 503): time.sleep(2 * (i + 1)); continue
        return None
    return None


def cik_haritasi(oturum):
    d = _get("https://www.sec.gov/files/company_tickers.json", oturum) or {}
    return {str(v["ticker"]).upper(): int(v["cik_str"]) for v in d.values()}


def _seri(facts, etiketler, birim):
    """Bir kalem için çeyreklik seri: {bitiş tarihi: değer}. 3 aylık bildirimler + (eksik 4. çeyrek = yıllık − 3 çeyrek)."""
    gaap = (facts or {}).get("facts", {}).get("us-gaap", {})
    en_iyi = {}
    for et in etiketler:
        if et not in gaap: continue
        kayit = gaap[et].get("units", {}).get(birim) or []
        ceyrek, yillik = {}, {}
        for x in kayit:
            if x.get("form") not in ("10-Q", "10-K", "10-Q/A", "10-K/A") or "start" not in x: continue
            try:
                s, e = dt.date.fromisoformat(x["start"]), dt.date.fromisoformat(x["end"])
            except Exception:
                continue
            gun = (e - s).days; v = float(x["val"])
            if 80 <= gun <= 100: ceyrek[e] = v          # aynı dönem birden çok bildirilmişse sonuncusu (düzeltmeler) kalır
            elif 350 <= gun <= 380: yillik[e] = (s, v)
        for e, (s, v) in yillik.items():               # 4. çeyrek türetme
            if e in ceyrek: continue
            ic = [ceyrek[k] for k in ceyrek if s < k < e]
            if len(ic) == 3: ceyrek[e] = v - sum(ic)
        if len(ceyrek) > len(en_iyi) or (ceyrek and en_iyi and max(ceyrek) > max(en_iyi)):
            en_iyi = ceyrek
    return dict(sorted(en_iyi.items()))


def ozet(facts):
    S = {k: _seri(facts, v, "USD/shares" if k == "hbk" else "USD") for k, v in ETIKET.items()}
    c = S["ciro"]
    if len(c) < 5: return None
    son = list(c)[-8:]
    def yil_once(e, seri):
        aday = [k for k in seri if 350 <= (e - k).days <= 380]
        return seri[aday[-1]] if aday else None
    q = []
    for e in son:
        r = {"donem": str(e)}
        for k in S:
            v = S[k].get(e); r[k] = v
            o = yil_once(e, S[k]) if v is not None else None
            r[k + "_yoy"] = (v / o - 1) if (v is not None and o not in (None, 0) and o > 0) else None
        for k in ("brut", "faaliyet", "net"):
            r[k + "_marj"] = (r[k] / r["ciro"]) if (r.get(k) is not None and r.get("ciro")) else None
        q.append(r)
    son4 = list(c)[-4:]
    ttm = {k: (sum(S[k][e] for e in son4) if all(e in S[k] for e in son4) else None) for k in S}
    onceki4 = list(c)[-8:-4]
    ttm_once = {k: (sum(S[k][e] for e in onceki4) if len(onceki4) == 4 and all(e in S[k] for e in onceki4) else None) for k in S}
    out = {"son_donem": str(son[-1]), "ceyrekler": q,
           "ttm": {k: v for k, v in ttm.items()},
           "ttm_buyume": {k: (ttm[k] / ttm_once[k] - 1) if ttm[k] is not None and ttm_once[k] and ttm_once[k] > 0 else None for k in S},
           "ttm_net_marj": (ttm["net"] / ttm["ciro"]) if ttm["net"] is not None and ttm["ciro"] else None,
           "kaynak": "SEC EDGAR XBRL (10-Q / 10-K)"}
    return out


def main(cikti, adet=300):
    import requests
    import teknik_bulten as TB
    o = requests.Session(); o.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
    harita = cik_haritasi(o)
    if not harita:
        print("SEC erişimi reddedildi (403). SEC, istekte gerçek ad ve e-posta ister: GitHub Secrets'a SEC_USER_AGENT ekleyin, ör. 'Ad Soyad ad@ornek.com'."); return {}
    kodlar = TB.evren("abd")[:adet]
    sonuc, hata = {}, 0
    for k in kodlar:
        t = k.replace(".US", "").upper(); cik = harita.get(t) or harita.get(t.replace(".", "-")) or harita.get(t.replace("-", "."))
        if not cik: continue
        try:
            f = _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", o)
            z = ozet(f) if f else None
            if z: sonuc[t + ".US"] = z
        except Exception as x:
            hata += 1
            if hata <= 5: print("hata", t, str(x)[:100])
        time.sleep(0.15)                                   # SEC sınırı: saniyede 10 istek
    os.makedirs(os.path.join(cikti, "temel"), exist_ok=True)
    json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "kaynak": "SEC EDGAR XBRL", "satirlar": sonuc},
              open(os.path.join(cikti, "temel", "abd_sec.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=str)
    print(f"SEC: {len(sonuc)} / {len(kodlar)} şirket, {hata} hata")
    return sonuc


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "cikti", int(sys.argv[2]) if len(sys.argv) > 2 else 300)
