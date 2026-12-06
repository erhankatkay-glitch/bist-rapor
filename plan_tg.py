# -*- coding: utf-8 -*-
"""Telegram'da takvime bağlı 📋 plan kartları ve gün sonu özeti (sessiz bildirim). Uygulamanın Plan ekranıyla aynı veri (plan.py).

  python plan_tg.py <cikti> gun <pz>   — o piyasanın "Bugünün planı" (seans açılmadan: BIST 09:30, ABD + emtia 16:00, kripto 03:15 TSİ)
                                         + yeni kurulmuş haftalık / aylık / yıllık liste varsa "Haftanın / Ayın / Yılın planı"
  python plan_tg.py <cikti> gunsonu    — akşam gün sonu özeti: bugün açılan / kapanan, oto hesaplar, model portföyler, yönetici

Gönderilenler bulten/ptg/plan_durum.json'da tutulur: yedek tetikler aynı kartı ikinci kez göndermez, yeni liste bir kez duyurulur.
FiboAyna verisi yalnız okunur."""
import datetime as dt
import json
import os
import sys

import plan as PL

TSI = dt.timezone(dt.timedelta(hours=3))
PZ_AD = {"bist": "BIST", "abd": "ABD", "emtia": "Emtia", "kripto": "Kripto"}
UF_BASLIK = {"gunluk": "Bugünün planı", "haftalik": "Haftanın planı", "aylik": "Ayın planı", "yillik": "Yılın planı"}
SIM = {"TL": "₺", "USD": "$", "USDT": "$"}


def _s(x):
    import oto_bildirim
    return oto_bildirim._sayi(x)


def _yz(x, nd=1):
    if x is None: return "–"
    return ("+" if x >= 0 else "−") + "%" + f"{abs(x) * 100:.{nd}f}".replace(".", ",")


def _para(x, p, nd=None):
    if x is None: return "–"
    nd = (0 if p == "TL" else 2) if nd is None else nd
    s = f"{abs(x):,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("−" if x < 0 else "") + SIM.get(p, "") + s


def _kod(k): return str(k).replace(".US", "").replace("@OKX", "").split("/")[0]


def _izgara(L, pz, tip):
    out = []
    for x in L:
        sag = f"%{x['agirlik'] * 100:.1f}".replace(".", ",") if tip == "model" and x.get("agirlik") is not None else (
            f"puan {x['puan']:.0f}" if x.get("puan") is not None else "")
        out.append({"sol": _kod(x["kod"]) + (" SAT" if (x.get("yon") or 1) < 0 else "") + (f" {x['tf']}" if x.get("tf") else ""), "sag": sag,
                    "alt": f"giriş {_s(x.get('giris'))} · stop {_s(x.get('stop'))}" if x.get("giris") is not None else "", "logo": (x["kod"], x.get("pz") or pz),
                    **({"sag_renk": "#EF4444", "sol": _kod(x["kod"]) + " · TEMEL RİSK"} if x.get("temel_risk") else {})})
    return out


def _degisim_satir(ad, d):
    import kart as K
    if not d: return None
    if not d["giren"] and not d["cikan"]: return {"sol": ad, "sag": "aynı", "nokta": K.C["silik"], "alt": "önceki listeyle aynı varlıklar"}
    return {"sol": ad, "sag": f"+{len(d['giren'])} / −{len(d['cikan'])}", "nokta": K.C["altin"],
            "alt": " · ".join(x for x in ((f"giren: {', '.join(_kod(k) for k in d['giren'])}" if d["giren"] else ""),
                                         (f"çıkan: {', '.join(_kod(k) for k in d['cikan'])}" if d["cikan"] else "")) if x)}


def plan_bolumleri(P, F, uf):
    import kart as K
    u = next((x for x in P.get("ufuklar") or [] if x["ufuk"] == uf), {}) or {}
    f = next((x for x in (F or {}).get("ufuklar") or [] if x["ufuk"] == uf), {}) or {}
    pz = P["pz"]; B = []
    M = (u.get("model") or {}).get("pozisyonlar") or []
    d = (u.get("model") or {}).get("degisim"); fd = ((f.get("model") or {}).get("degisim")) if F else None
    dsat = [x for x in (_degisim_satir("Model portföy", d), _degisim_satir("FiboAyna model", fd)) if x]
    if dsat: B.append({"baslik": "DÜNDEN NE DEĞİŞTİ" if uf == "gunluk" else "ÖNCEKİ LİSTEYE GÖRE", "satirlar": dsat})
    B.append({"baslik": "MODEL PORTFÖY", "izgara": True, "satirlar": _izgara(M[:9], pz, "model")} if M else
             {"baslik": "MODEL PORTFÖY", "satirlar": [{"sol": "Liste henüz kurulmadı", "nokta": K.C["silik"]}]})
    if uf != "yillik":
        Fr = u.get("firsat") or []
        B.append({"baslik": "FIRSATLAR", "izgara": True, "satirlar": _izgara(Fr[:6], pz, "firsat")} if Fr else
                 {"baslik": "FIRSATLAR", "satirlar": [{"sol": "Bu vadede açık fırsat yok", "nokta": K.C["silik"]}]})
    if uf == "aylik" and u.get("havuz"):
        B.append({"baslik": "STRATEJİ HAVUZU", "satirlar": [{"sol": s["ad"], "sag": f"{s['adet']} varlık", "nokta": K.C["altin"],
                  "alt": " · ".join(f"{_kod(x['kod'])} %{x['agirlik'] * 100:.1f}".replace(".", ",") for x in s["pozisyonlar"][:5])} for s in u["havuz"][:4]]})
    if F:
        FM = (f.get("model") or {}).get("pozisyonlar") or []
        if FM: B.append({"baslik": "FİBOAYNA MODEL", "izgara": True, "satirlar": _izgara(FM[:6], pz, "model")})
        if uf == "gunluk" and f.get("sinyal"):
            S = sorted(f["sinyal"], key=lambda x: -(x.get("puan") or 0))[:6]
            B.append({"baslik": "FİBOAYNA SİNYALLERİ", "izgara": True, "satirlar": _izgara(S, pz, "sinyal")})
    return u, B


def denetim_bolumu(P, F):
    import kart as K
    D = ((P.get("denetim") or {}).get("hesaplar") or []) + (((F or {}).get("denetim") or {}).get("hesaplar") or [])
    U = ((P.get("denetim") or {}).get("uyarilar") or []) + (((F or {}).get("denetim") or {}).get("uyarilar") or [])
    acik = sum(h.get("acik_sayi") or 0 for h in D)
    sat = [{"sol": f"{len(D)} oto hesap · {acik} açık işlem", "sag": f"{len(U)} uyarı" if U else "uyarı yok", "nokta": K.C["altin"],
            "sag_renk": K.C["altin"] if U else K.C["yesil"]}]
    for x in U[:3]:
        sat.append({"sol": x["hesap"], "sag": x.get("durum"), "sag_renk": K.C["kirmizi"] if x.get("durum") in ("kapalı", "askıda") else K.C["altin"],
                    "nokta": K.C["altin"], "alt": x.get("aciklama") or x.get("neden") or ""})
    return {"baslik": "NE DENETLEYECEĞİM", "satirlar": sat}


def _durum(cikti):
    return PL.al("ptg/plan_durum.json") or {}


def _durum_yaz(cikti, d):
    os.makedirs(os.path.join(cikti, "ptg"), exist_ok=True)
    json.dump(d, open(os.path.join(cikti, "ptg", "plan_durum.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))


def gun(cikti, pz, zorla=False):
    import kart as K, tg
    simdi = dt.datetime.now(TSI); bugun = simdi.date().isoformat()
    durum = _durum(cikti); G = durum.setdefault("gonderildi", {}); Dy = durum.setdefault("duyurulan", {})
    P = PL.al(f"plan/{pz}.json"); F = PL.al(f"plan/fibo_{pz}.json")
    if not P: print("plan yok:", pz); return
    bot = tg.Bot("plan"); dg = {"inline_keyboard": [[{"text": "📋 Planı aç", "url": tg.UYG + "#plan"}]]}
    os.makedirs(os.path.join(cikti, "ptg"), exist_ok=True)
    if not zorla and (pz != "kripto" and (simdi.weekday() >= 5 or PL.tatil_mi(pz, simdi.date()))):
        print("bugün", pz, "seansı yok (hafta sonu / resmî tatil): plan gönderilmez"); return
    isler = []
    if G.get(f"gun|{pz}") != bugun or zorla: isler.append("gunluk")
    for uf in ("haftalik", "aylik", "yillik"):   # yeni kurulan uzun vadeli liste bir kez duyurulur (pazartesi / ayın 1'i / 1 Ocak sabahı)
        k = ((next((x for x in P["ufuklar"] if x["ufuk"] == uf), {}) or {}).get("model") or {}).get("kurulus")
        if k and Dy.get(f"{uf}|{pz}") != k:
            if Dy.get(f"{uf}|{pz}") is None and not zorla: Dy[f"{uf}|{pz}"] = k; continue   # ilk çalıştırma: eskiyi duyurma, işaretle
            isler.append(uf)
    if not isler: print("gönderilecek plan yok:", pz); bot.kaydet(); return
    # birden çok vade aynı sabaha düşerse (ör. pazartesi + ayın 1'i) tek ALBÜM: Telegram'da tek mesaj grubu, her vade okunaklı kendi kartında
    parca = []
    for i, uf in enumerate(isler):
        u, B = plan_bolumleri(P, F, uf)
        if i == 0: B.append(denetim_bolumu(P, F))
        alt = " · ".join(x for x in (u.get("gecerli"), u.get("yenileme")) if x)
        yol = os.path.join(cikti, "ptg", f"plan_{pz}_{uf}.png")
        K.bildirim_karti(f"PLAN  ·  {PZ_AD[pz].upper()}  ·  {simdi:%d.%m}", UF_BASLIK[uf], f"{PZ_AD[pz]} · {alt}", B, yol,
                         not_="Model portföy ağırlıkları ve fırsatların giriş / stop seviyeleri; oto hesaplar bunlarla sanal işlem açar.")
        parca.append((yol, f"📋 <b>{UF_BASLIK[uf]} · {PZ_AD[pz]}</b>\n{alt}"))
    omur = 24 * max({"gunluk": 1, "haftalik": 7, "aylik": 31, "yillik": 366}[uf] for uf in isler)
    gitti = bot.foto(parca[0][0], parca[0][1], f"plan_{pz}_{simdi:%Y%m%d}", omur, dugme=dg, sesli=False) if len(parca) == 1 else \
        bot.album(parca, f"plan_{pz}_{simdi:%Y%m%d}", omur, dugme=dg, sesli=False)
    if gitti:
        for uf in isler:
            if uf == "gunluk": G[f"gun|{pz}"] = bugun
            else: Dy[f"{uf}|{pz}"] = ((next(x for x in P["ufuklar"] if x["ufuk"] == uf).get("model") or {}).get("kurulus"))
        print("gönderildi:", "+".join(isler), pz)
    bot.kaydet(); _durum_yaz(cikti, durum)


# ------------------------------------------------------------------ gün sonu özeti

def _gunluk_degisim(S, gun):
    e = S.get("egri") or []
    if len(e) >= 2 and e[-1][0] == gun and e[-2][1]: return e[-1][1] / e[-2][1] - 1
    return None


def gunsonu(cikti, zorla=False):
    import kart as K, tg
    simdi = dt.datetime.now(TSI); bugun = simdi.date().isoformat()
    durum = _durum(cikti); G = durum.setdefault("gonderildi", {})
    if G.get("gunsonu") == bugun and not zorla: print("gün sonu bugün gönderildi"); return
    acilan, kapanan, kz = 0, 0, {}
    oto, model = [], {}
    YK = (PL.al("yonetim/kararlar.json") or {}).get("hesaplar") or {}
    for f in PL.dosyalar("*.json"):
        ad = f[:-5]; S = PL.al(f"oto/{f}")
        if not isinstance(S, dict) or not S.get("ozet"): continue
        h = PL.hesap_ozet(ad, S, YK); para = h["para"]
        a_ = sum(1 for p in S.get("acik") or [] if str(p.get("acilis") or "")[:10] == bugun)
        kp = [p for p in S.get("kapali") or [] if str(p.get("kapanis") or "")[:10] == bugun]
        if h["kaynak"] in ("model", "fibomodel"):
            model.setdefault((h["kaynak"], h["pz"]), []).append((ad.rsplit("_", 1)[-1], _gunluk_degisim(S, bugun), h, S))
            continue
        if h["kaynak"] == "havuz": continue
        acilan += a_; kapanan += len(kp)
        for p in kp: kz[para] = kz.get(para, 0) + (p.get("kar") or 0)
        if h["acik_sayi"] or a_ or kp:
            d = _gunluk_degisim(S, bugun)
            alt = f"{h['acik_sayi']} açık" + (f" · bugün {a_} açıldı" if a_ else "") + (f" · {len(kp)} kapandı ({_para(sum(p.get('kar') or 0 for p in kp), para)})" if kp else "") + f" · toplam {_yz(h['getiri'])}"
            oto.append({"sol": h["etiket"], "sag": _yz(d) if d is not None else _yz(h["getiri"]), "sag_renk": K.C["yesil"] if (d if d is not None else h["getiri"] or 0) >= 0 else K.C["kirmizi"],
                        "alt": alt, "_s": -abs(d or 0)})
    oto.sort(key=lambda x: x.pop("_s"))
    kz_y = " · ".join(_para(v, p) for p, v in kz.items()) or "—"
    B = [{"baslik": "BUGÜN", "izgara": True, "satirlar": [{"sol": "Açılan", "sag": str(acilan)}, {"sol": "Kapanan", "sag": str(kapanan)},
          {"sol": "Kapananların K/Z", "sag": kz_y, "sag_renk": K.C["yesil"] if sum(kz.values() or [0]) >= 0 else K.C["kirmizi"]}]}]
    if oto: B.append({"baslik": "OTO HESAPLAR  ·  BUGÜNKÜ DEĞİŞİM", "satirlar": oto[:10]})
    msat = []
    for (kay, pz), L in sorted(model.items(), key=lambda x: (x[0][0] != "model", ["bist", "karma", "abd", "emtia", "kripto"].index(x[0][1]) if x[0][1] in ("bist", "karma", "abd", "emtia", "kripto") else 9)):
        sira = {"gunluk": 0, "haftalik": 1, "aylik": 2, "yillik": 3}; L.sort(key=lambda x: sira.get(x[0], 9))
        ort = [d for _, d, _, _ in L if d is not None]; o = sum(ort) / len(ort) if ort else None
        yeni = [PL.UF_AD.get(u, u) for u, _, _, S in L if str(S.get("kurulus") or "")[:10] == bugun]
        msat.append({"sol": f"{'FiboAyna model' if kay == 'fibomodel' else 'Model portföy'} · {PL.HESAP_AD.get(pz, pz)}", "sag": _yz(o) if o is not None else "–",
                     "sag_renk": K.C["yesil"] if (o or 0) >= 0 else K.C["kirmizi"],
                     "alt": " · ".join(f"{PL.UF_AD.get(u, u)} {_yz(h['getiri'])}" for u, _, h, _ in L) + (f" · yeni liste: {', '.join(yeni)}" if yeni else "")})
    if msat: B.append({"baslik": "MODEL PORTFÖYLER  ·  BUGÜN (TOPLAM)", "satirlar": msat})
    say = {}
    for v in YK.values(): say[v.get("durum")] = say.get(v.get("durum"), 0) + 1
    _et = lambda k: f"{PL.KAYNAK.get(k.split('_')[0], k)} · {PL.HESAP_AD.get(k.split('_', 1)[-1], k)}"
    deg = [f"{_et(k)}: {v.get('durum')}" for k, v in YK.items() if str(v.get("tarih") or "")[:10] == bugun and v.get("durum") != "aktif"]
    B.append({"baslik": "YÖNETİCİ", "satirlar": [{"sol": "Bugün değişiklik var" if deg else "Değişiklik yok",
              "sag": " · ".join(f"{n} {d}" for d, n in sorted(say.items(), key=lambda x: str(x[0])) if d), "alt": "; ".join(deg[:4])}]})
    DK = PL.al("denetim_kurulu/gunluk.json") or {}
    if DK.get("bulgular"):
        B.append({"baslik": "DENETİM KURULU", "satirlar": [{"sol": b.get("baslik", ""), "sag": b.get("seviye", ""), "nokta": K.C["kirmizi"] if b.get("seviye") == "kritik" else K.C["altin"],
                  "alt": b.get("aciklama", "")} for b in DK["bulgular"][:4]]})
    os.makedirs(os.path.join(cikti, "ptg"), exist_ok=True); yol = os.path.join(cikti, "ptg", "gunsonu.png")
    K.bildirim_karti(f"GÜN SONU  ·  {simdi:%d.%m}", "Günün özeti", "Bütün oto hesaplar ve model portföyler", B, yol,
                     not_="Sanal hesaplar: gerçek para ve emir yok.")
    bot = tg.Bot("plan"); dg = {"inline_keyboard": [[{"text": "📋 Plan ve performans", "url": tg.UYG + "#plan"}]]}
    if bot.foto(yol, f"🌙 <b>Günün özeti</b> · {simdi:%d.%m.%Y} · {acilan} açıldı · {kapanan} kapandı", "plan_gunsonu", 26, dugme=dg, sesli=False):
        G["gunsonu"] = bugun
    bot.kaydet(); _durum_yaz(cikti, durum)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    cikti = a[0] if a else "cikti"
    PL.DIZIN[:] = [d for d in (cikti, os.environ.get("DURUM_KLON", "")) if d and os.path.isdir(d)]
    z = "--zorla" in sys.argv
    if len(a) > 1 and a[1] == "gunsonu": gunsonu(cikti, z)
    else:
        for pz in (a[2:] if len(a) > 2 else ["bist"]): gun(cikti, pz, z)
