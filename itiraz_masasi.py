# -*- coding: utf-8 -*-
"""İTİRAZ MASASI — uzman ekibinin en güçlü olumlu fikirlerini bir dil modeli "öldürmeye" çalışır (fikir: 51bodila/Gemini-
TradingAgents'taki GO / GO SMALLER / NO-GO masası; kod bizim, ücretli çoklu model yerine tek çağrıda dört rol).

Dört rol: veri şüphecisi (veri eksik / çelişkili mi), risk yöneticisi (stop mesafesi, oynaklık), rejim analisti (piyasa ve
makro ortamı), geçmiş test denetçisi (bu kurulum geçmişte tuttu mu). Sonunda tek karar: DEVAM / KÜÇÜLT / VAZGEÇ.
Kurallar: modele YALNIZ ekip raporundaki herkese açık piyasa verisi gider; çıktıdaki her sayı girdide geçmek zorundadır
(llm_katman.dogrula — uydurma rakam koruması). İtiraz puanlara KARIŞMAZ; kararları arşivlenir, ekip karnesi gibi sonradan
ölçülür. Dil modelleri geçmişi bildiği için geriye dönük test edilemez; yalnız canlı ölçülür. Yatırım tavsiyesi değildir.
Kullanım: python itiraz_masasi.py <cikti> [piyasa ...]  (GEMINI_API_KEY / GROQ_API_KEY GitHub Secrets'ta)"""
import datetime as dt
import json
import os
import re
import sys
import time

import llm_katman as LLM
import uzman_ekibi as U

ADET = 3
TALIMAT = (
    "Sen bir yatırım fonunun İTİRAZ MASASISIN. Görevin aşağıdaki olumlu fikri ÇÜRÜTMEYE çalışmak. Dört rol sırayla en güçlü "
    "itirazını tek cümleyle yazar: 1) Veri şüphecisi 2) Risk yöneticisi 3) Rejim analisti 4) Geçmiş test denetçisi. "
    "Sonra son satırda tam olarak 'KARAR: DEVAM' ya da 'KARAR: KÜÇÜLT' ya da 'KARAR: VAZGEÇ' yaz ve bir cümleyle gerekçelendir. "
    "Kurallar: YALNIZ raporda geçen sayıları aynen ve rakamla yaz; yeni sayı, hedef ya da tarih uydurma. Al/sat tavsiyesi verme. "
    "Markdown kullanma. Her rol satırı 'Veri şüphecisi:' gibi rol adıyla başlasın.")


def paket(kod, x, ad):
    s = [f"Varlık: {kod}", f"Ekip görüşü: {x['gorus']}; güven %{round(x['guven'] * 100)}; komite kısa {x['komite']['kisa']}, orta {x['komite']['orta']}, uzun {x['komite']['uzun']}"]
    for k, v in (x.get("uzman") or {}).items():
        if v: s.append(f"{ad.get(k, k)}: puan {v['p']}; " + "; ".join(v["g"][:3]))
    s.append("Boğa tezi: " + " | ".join(x["kurul"]["boga"])); s.append("Ayı tezi: " + " | ".join(x["kurul"]["ayi"]))
    s.append("Risk: " + " | ".join(x["kurul"]["risk"])); s.append("Çelişkiler: " + " | ".join(x["kurul"]["seytan"]))
    if x.get("tez_bozucu"): s.append("Tez bozucu: " + x["tez_bozucu"]["metin"])
    return "\n".join(s)


def calistir(cikti, pzl=U.PZ):
    os.makedirs(os.path.join(cikti, "ekip10"), exist_ok=True)
    for pz in pzl:
        f_ = os.path.join(cikti, "ekip10", f"{pz}.json")
        E = json.load(open(f_, encoding="utf-8")) if os.path.exists(f_) else U.al(f"ekip10/{pz}.json")
        if not E: print(pz, "ekip raporu yok"); continue
        ad = E.get("uzmanlar") or dict(U.UZMAN)
        aday = sorted(((k, x) for k, x in E["varliklar"].items() if x["gorus"] == "OLUMLU"), key=lambda kx: -kx[1]["guven"] * kx[1]["komite"]["orta"])[:ADET]
        eski = U.al(f"ekip10/itiraz_{pz}.json") or {}
        gecmis = eski.get("gecmis") or []
        bugun = (dt.datetime.utcnow() + dt.timedelta(hours=3)).date().isoformat()
        sonuc = {}
        for kod, x in aday:
            onceki = (eski.get("sonuc") or {}).get(kod)
            if onceki and onceki.get("tarih") == bugun: sonuc[kod] = onceki; continue     # aynı gün yeniden sorma
            girdi = paket(kod, x, ad)
            r = LLM.yorum_metinden(girdi, talimat=TALIMAT)
            if not r or not r.get("metin"): print(pz, kod, "itiraz yok:", (r or {}).get("hata")); continue
            m = re.search(r"KARAR:\s*(DEVAM|KÜÇÜLT|VAZGEÇ)", r["metin"])
            sonuc[kod] = {"tarih": bugun, "karar": m.group(1) if m else None, "metin": r["metin"], "model": r["model"]}
            gecmis.append({"tarih": bugun, "kod": kod, "karar": sonuc[kod]["karar"], "orta": x["komite"]["orta"]})
            time.sleep(float(os.environ.get("YZ_ARALIK", "13")))
        json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "pz": pz, "sonuc": sonuc, "gecmis": gecmis[-600:],
                   "not": "Dil modeli itirazı; puanlara karışmaz, canlı ölçülür. Yatırım tavsiyesi değildir."},
                  open(os.path.join(cikti, "ekip10", f"itiraz_{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if os.path.exists(f_):   # aynı çalışmanın ekip raporuna da işle (uygulama varlık sayfasında gösterir)
            for k, v in sonuc.items():
                if k in E["varliklar"]: E["varliklar"][k]["itiraz"] = v
            json.dump(E, open(f_, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print(pz, "itiraz:", {k: v["karar"] for k, v in sonuc.items()})


if __name__ == "__main__":
    a = sys.argv[1:] or ["cikti"]
    calistir(a[0], tuple(a[1:]) or U.PZ)
