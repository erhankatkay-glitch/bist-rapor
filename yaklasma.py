# -*- coding: utf-8 -*-
"""Plan listelerindeki varlık GİRİŞ seviyesine ya da STOP'a yaklaşınca sessiz Telegram bildirimi (oto_sanal işinde, plan.py'den sonra).

Kapsam: Bugünün planı (model portföy, fırsatlar, FiboAyna model, FiboAyna sinyalleri) ve haftalık model portföy.
  GİRİŞTE  fırsatın giriş seviyesi bekleniyordu (liste anında fiyat %1'den uzaktı) ve canlı fiyat artık girişin %1 yakınında
           (model listelerinin girişi liste anındaki kapanış olduğundan onlarda yalnız stop izlenir)
  STOPA YAKIN  alışta fiyat stopun %1,5 üstüne kadar indi (satışta tersi) ya da stopu geçti
Her varlık × olay günde bir kez bildirilir (bulten/ptg/yaklasma.json). Canlı fiyat 40 dakikadan eskiyse (seans kapalı) bakılmaz.
FiboAyna verisi yalnız okunur. Kullanım: python yaklasma.py <cikti>"""
import datetime as dt
import json
import os
import sys

import plan as PL

TSI = dt.timezone(dt.timedelta(hours=3))
GIRIS_YAKIN, STOP_YAKIN, TAZE_DK = 0.01, 0.015, 40


def fiyatlar(pz, simdi):
    C = PL.al(f"canli/{pz}.json") or {}
    try:
        z = dt.datetime.fromisoformat(str(C.get("zaman")).replace("Z", "+00:00"))
        if (simdi - z).total_seconds() > TAZE_DK * 60: return {}
    except Exception:
        return {}
    return {k: v[0] for k, v in (C.get("fiyat") or {}).items() if v and v[0]}


def _fiyat(F, pz, kod):
    if pz == "kripto":
        b = str(kod).split("/")[0].replace("@OKX", "")
        return F.get(b) if not str(kod).endswith("TRY") else None
    return F.get(kod)


def olaylar(simdi):
    out = []
    for pz in PL.PZ:
        F = fiyatlar(pz, simdi)
        if not F: continue
        P = PL.al(f"plan/{pz}.json") or {}; FB = PL.al(f"plan/fibo_{pz}.json") or {}
        kalem = []
        for kaynak, D in (("Model", P), ("FiboAyna model", FB)):
            for u in D.get("ufuklar") or []:
                if u["ufuk"] not in ("gunluk", "haftalik"): continue
                ek = "" if u["ufuk"] == "gunluk" else " (haftalık)"
                kalem += [(f"{kaynak}{ek}", x, 1) for x in ((u.get("model") or {}).get("pozisyonlar") or [])]
                if u["ufuk"] == "gunluk":
                    kalem += [("Fırsat", x, x.get("yon") or 1) for x in u.get("firsat") or []]
                    kalem += [("FiboAyna sinyali", x, x.get("yon") or 1) for x in u.get("sinyal") or []]
        for kay, x, yon in kalem:
            f = _fiyat(F, x.get("pz") if x.get("pz") in PL.PZ else pz, x["kod"])
            g, s = x.get("giris"), x.get("stop")
            if not f: continue
            if s and ((yon > 0 and f <= s * (1 + STOP_YAKIN)) or (yon < 0 and f >= s * (1 - STOP_YAKIN))):
                out.append({"tur": "stop", "pz": pz, "kod": x["kod"], "kaynak": kay, "fiyat": f, "giris": g, "stop": s, "yon": yon,
                            "gecti": (f <= s) if yon > 0 else (f >= s)})
            elif g and abs(f / g - 1) <= GIRIS_YAKIN and x.get("son") and abs(x["son"] / g - 1) > GIRIS_YAKIN:
                # yalnız bekleyen giriş seviyesi: liste kurulurken fiyat girişten uzaktı, şimdi geldi (model listesinin girişi zaten son kapanıştır)
                out.append({"tur": "giris", "pz": pz, "kod": x["kod"], "kaynak": kay, "fiyat": f, "giris": g, "stop": s, "yon": yon})
    return out


def gonder(cikti, simdi=None):
    simdi = simdi or dt.datetime.now(dt.timezone.utc); gun = simdi.astimezone(TSI).date().isoformat()
    D = PL.al("ptg/yaklasma.json") or {}
    if D.get("gun") != gun: D = {"gun": gun, "gonderilen": []}
    yeni = [o for o in olaylar(simdi) if f"{o['tur']}|{o['pz']}|{o['kod']}" not in D["gonderilen"]]
    tekil = {}
    for o in yeni: tekil.setdefault((o["tur"], o["pz"], o["kod"]), o)        # aynı varlık birden çok listede: tek satır
    yeni = list(tekil.values())
    if not yeni: print("yaklaşma: yeni olay yok"); return
    import kart as K, tg, oto_bildirim as OB
    sat = []
    for o in sorted(yeni, key=lambda o: (o["tur"] != "stop", o["pz"])):
        kod = OB._kod(o["kod"]); pz_ad = PL.HESAP_AD.get(o["pz"], o["pz"])
        if o["tur"] == "stop":
            sat.append({"sol": f"{kod} · stop{' geçildi' if o['gecti'] else 'a yakın'}", "sag": OB._sayi(o["fiyat"]), "sag_renk": K.C["kirmizi"], "nokta": K.C["kirmizi"],
                        "logo": (o["kod"], o["pz"]), "alt": f"{pz_ad} · {o['kaynak']} · stop {OB._sayi(o['stop'])}" + (f" · giriş {OB._sayi(o['giris'])}" if o.get("giris") else "")})
        else:
            sat.append({"sol": f"{kod} · giriş seviyesinde", "sag": OB._sayi(o["fiyat"]), "sag_renk": K.C["yesil"], "nokta": K.C["yesil"],
                        "logo": (o["kod"], o["pz"]), "alt": f"{pz_ad} · {o['kaynak']} · giriş {OB._sayi(o['giris'])}" + (f" · stop {OB._sayi(o['stop'])}" if o.get("stop") else "")})
    os.makedirs(os.path.join(cikti, "ptg"), exist_ok=True); yol = os.path.join("yaklasma.png")
    ng = sum(o["tur"] == "giris" for o in yeni); ns = len(yeni) - ng
    alt = " · ".join(x for x in (f"{ng} giriş seviyesinde" if ng else "", f"{ns} stopa yakın" if ns else "") if x)
    K.bildirim_karti(f"SEVİYE  ·  {simdi.astimezone(TSI):%d.%m %H:%M}", "Seviyeye gelenler", alt, [{"baslik": "PLAN LİSTELERİ", "satirlar": sat[:12]}], yol,
                     not_="Plandaki giriş ve stop seviyelerine göre. Canlı fiyat; BIST ~15 dk gecikmeli.")
    b = tg.Bot("plan")
    if b.foto(yol, f"🎯 <b>Seviyeye gelenler</b> · {alt}", f"yaklasma_{simdi:%Y%m%d%H%M}", 24, sesli=False,
              dugme={"inline_keyboard": [[{"text": "📋 Planı aç", "url": tg.UYG + "#plan"}]]}) or not b.aktif:
        D["gonderilen"] += [f"{o['tur']}|{o['pz']}|{o['kod']}" for o in yeni]
    b.kaydet()
    json.dump(D, open(os.path.join(cikti, "ptg", "yaklasma.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("yaklaşma:", alt)


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else "cikti"
    PL.DIZIN[:] = [d for d in (c, os.environ.get("DURUM_KLON", "")) if d and os.path.isdir(d)]
    gonder(c)
