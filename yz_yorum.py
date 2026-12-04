# -*- coding: utf-8 -*-
"""Yapay zekâ yorumu (hızlı uygulama için hazır): 7 rollü araştırma ekibinin KURAL TABANLI raporunu (karne "ekip") dil modeli
akıcı Türkçe paragrafa çevirir. Ekipten AYRIDIR; yeni bilgi eklemez, her rakam ekip raporundan alınır (llm_katman.dogrula).
Sağlayıcı: OmniRoute (GitHub Actions'ta yerel sunucu) → Gemini (anahtar GitHub Secrets GEMINI_API_KEY). Modele yalnız herkese açık piyasa
verisinden üretilmiş rapor gider. Çıktı: bulten/yz/<pz>.json = {zaman, yorumlar: {kod: {metin, model, zaman, karne_zamani}}}.
Seçim: BIST 30 + takip listeleri + kriptoda ilk 20 + ABD'de ilk 30 + tüm emtia + o günkü FiboAyna sinyalleri. Değişmeyen karneye yeniden
sorulmaz (karne zamanı aynıysa eski yorum kalır). Kullanım: python yz_yorum.py <cikti> [adet_sınırı]"""
import datetime as dt
import json
import os
import sys
import time

import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
BIST30 = ["AKBNK", "ALARK", "ASELS", "ASTOR", "BIMAS", "BRSAN", "CCOLA", "DOAS", "EKGYO", "ENKAI", "EREGL", "FROTO", "GARAN", "GUBRF", "HEKTS",
          "ISCTR", "KCHOL", "KONTR", "KOZAL", "KRDMD", "MGROS", "OYAKC", "PETKM", "PGSUS", "SAHOL", "SASA", "SISE", "TCELL", "THYAO", "TOASO",
          "TUPRS", "YKBNK", "XU100"]


def _al(yol):
    try:
        r = requests.get(HAM + yol, timeout=30); return __import__("sifre").acik(r.json()) if r.status_code == 200 else None
    except Exception:
        return None


def secim():
    S = {"bist": list(BIST30), "abd": [], "kripto": [], "emtia": []}; HEPSI = {}
    for pz in S:
        L = (_al(f"karne/{pz}/liste.json") or {}).get("varliklar", [])
        HEPSI.update({v["kod"]: pz for v in L})
        if pz == "abd": S[pz] += [v["kod"] for v in L[:30]]
        if pz == "kripto": S[pz] += [v["kod"] for v in L[:20]]
        if pz == "emtia": S[pz] += [v["kod"] for v in L]
        F = _al(f"fibo/{pz}.json") or {}
        S[pz] += [k for k, v in (F.get("varliklar") or {}).items() if v.get("sin")]
    for ad in ("takip_listesi.txt", "teknik_takip.txt"):
        try:
            for x in open(ad, encoding="utf-8").read().splitlines():
                x = x.split("#")[0].strip().upper()
                if not x or " " in x: continue
                pz = HEPSI.get(x) or HEPSI.get(x + ".US") or ("kripto" if "/" in x else None)
                if pz: S[pz].append(x if x in HEPSI or "/" in x else x + ".US")
        except Exception:
            pass
    return {k: list(dict.fromkeys(v)) for k, v in S.items()}


def calistir(cikti, sinir=140):
    import llm_katman as LLM
    S = secim(); n = 0
    os.makedirs(os.path.join(cikti, "yz"), exist_ok=True)
    for pz, kodlar in S.items():
        eski = (_al(f"yz/{pz}.json") or {}).get("yorumlar", {})
        out = {}
        for kod in kodlar:
            k = _al(f"karne/{pz}/{str(kod).replace('/', '-').replace(chr(92), '-').replace('@', '_').replace(':', '-')}.json")
            e = (k or {}).get("ekip")
            if not e: continue
            if kod in eski and eski[kod].get("karne_zamani") == k.get("zaman"): out[kod] = eski[kod]; continue
            if n >= sinir: out[kod] = eski.get(kod) or None; continue
            r = LLM.yorum(e); n += 1
            if r and r.get("metin"):
                out[kod] = {"metin": r["metin"], "model": r["model"], "zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "karne_zamani": k.get("zaman")}
            elif kod in eski:
                out[kod] = eski[kod]
            if r and r.get("hata"): print(pz, kod, "yorum yok:", r["hata"][:160])
            time.sleep(float(os.environ.get("YZ_ARALIK", "6")))
        out = {a: b for a, b in out.items() if b}
        json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "yorumlar": out},
                  open(os.path.join(cikti, "yz", f"{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print(pz, len(out), "yorum")
    print("yeni istek:", n)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", int(sys.argv[2]) if len(sys.argv) > 2 else 140)
