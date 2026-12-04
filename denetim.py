# Veri kaynağı yoklaması: CFTC COT (SODA) alanları ve sözleşme kodları; Kenneth French dosya biçimi
import json, os, io, zipfile, requests
os.makedirs("denetim", exist_ok=True); o = {}
B = "https://publicreporting.cftc.gov/resource/"
for ad, ds in (("disagg_fut", "72hh-3qpy"), ("tff_fut", "gpe5-46if"), ("legacy_fut", "6dca-aqww")):
    try:
        r = requests.get(B + ds + ".json", params={"$limit": 2, "$order": "report_date_as_yyyy_mm_dd DESC"}, timeout=60)
        j = r.json(); o[ad] = {"durum": r.status_code, "alanlar": sorted(j[0].keys()) if isinstance(j, list) and j else j, "ornek": j[0] if isinstance(j, list) and j else None}
        r = requests.get(B + ds + ".json", params={"$select": "market_and_exchange_names,cftc_contract_market_code", "$group": "market_and_exchange_names,cftc_contract_market_code",
                                                   "$where": "report_date_as_yyyy_mm_dd > '2026-10-01'", "$limit": 2000}, timeout=60)
        o[ad]["piyasalar"] = r.json()
    except Exception as x:
        o[ad] = {"hata": str(x)}
F = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
for f in ("F-F_Research_Data_5_Factors_2x3_daily_CSV.zip", "F-F_Momentum_Factor_daily_CSV.zip", "Emerging_5_Factors_CSV.zip", "Emerging_MOM_Factor_CSV.zip"):
    try:
        r = requests.get(F + f, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
        z = zipfile.ZipFile(io.BytesIO(r.content)); t = z.read(z.namelist()[0]).decode("latin-1").splitlines()
        o[f] = {"durum": r.status_code, "satir": len(t), "bas": t[:8], "son": t[-6:]}
    except Exception as x:
        o[f] = {"hata": str(x)}
json.dump(o, open("denetim/yoklama.json", "w"), ensure_ascii=False, indent=1)
print("bitti")
