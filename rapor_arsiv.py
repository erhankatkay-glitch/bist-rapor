# -*- coding: utf-8 -*-
"""Performans raporu arşivi: oluşturulan HER liste (fırsat taramaları, FiboAyna sinyalleri, model portföyler, FiboAyna model
portföyleri) tarihli olarak saklanır: hangi tarihte hangi varlıklar, giriş fiyatı, son / çıkış fiyatı, kâr-zarar.

Çıktı: bulten/arsiv/<aile>_<piyasa>.json
  {"aile", "pz", "zaman", "donemler": {dönem: [{"tarih", "durum": "açık"|"kapandı", "kalemler": [...], "ozet": {...}}, ...]}}
Aileler: firsat (dönem = mum: 4 saat / günlük / haftalık / aylık), fibo (günlük), model ve fibomodel (günlük / haftalık / aylık / yıllık).
Uygulamanın "Raporlar" sekmesi ve araştırma ekipleri (başarı / hata arşivi) bu dosyaları okur. FiboAyna aileleri FIBO_SIFRE ile şifrelenir.
Kullanım: python rapor_arsiv.py <cikti>"""
import datetime as dt
import json
import os
import sys

import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
PZ = ("bist", "abd", "kripto", "emtia")
UFUK = ("gunluk", "haftalik", "aylik", "yillik")
TF_DONEM = {"4S": "4saat", "G": "gunluk", "H": "haftalik", "A": "aylik"}
MIN_PUAN = 65


def al(yol):
    try:
        r = requests.get(HAM + yol, timeout=40)
        return __import__("sifre").acik(r.json()) if r.status_code == 200 else None
    except Exception:
        return None


def _f(x, n=6):
    try: return None if x is None else round(float(x), n)
    except Exception: return None


def _ozet(K, tl=False):
    g = [k["getiri"] for k in K if k.get("getiri") is not None]
    o = {"n": len(K), "ort_getiri": _f(sum(g) / len(g), 4) if g else None, "kazanan": sum(1 for x in g if x > 0), "kaybeden": sum(1 for x in g if x < 0)}
    if tl and any(k.get("agirlik") for k in K):
        o["portfoy_getiri"] = _f(sum((k.get("agirlik") or 0) * (k.get("getiri") or 0) for k in K), 4)
    return o


def _grupla(kalemler, anahtar):
    G = {}
    for k in kalemler: G.setdefault(anahtar(k), []).append(k)
    out = []
    for (donem, tarih), K in G.items():
        out.append({"donem": donem, "tarih": tarih, "durum": "açık" if any(k["durum"] == "açık" for k in K) else "kapandı",
                    "kalemler": sorted(K, key=lambda k: -(k.get("puan") or 0)), "ozet": _ozet(K)})
    return out


def firsat(pz):
    L = []
    for f in (al(f"firsat/{pz}/gecmis.json") or []) + [x for x in (al(f"firsat/{pz}/acik.json") or []) if x.get("durum") == "açık"]:
        acik = f.get("durum") == "açık"; g = f.get("giris"); son = f.get("son_fiyat") if acik else f.get("cikis"); y = f.get("yon") or 1
        st0 = f.get("stop_ilk") or f.get("stop")
        # kapanan işlem kademeli çıkışla (1R-2R-3R) kapanmış olabilir: son çıkış fiyatı değil, gerçekleşen R × ilk risk yüzdesi (uygulamayla aynı)
        getiri = (f["R"] * abs(g - st0) / g if not acik and f.get("R") is not None and g and st0
                  else (son / g - 1) * y if g and son else None)
        L.append({"kod": f["kod"], "ad": f.get("ad"), "yon": "AL" if y == 1 else "SAT", "kurulum": f.get("kurulum"), "puan": _f(f.get("puan"), 1),
                  "giris": _f(g), "son": _f(son), "stop": _f(f.get("stop_ilk") or f.get("stop")), "R": _f(f.get("R"), 3),
                  "getiri": _f(getiri, 4), "durum": "açık" if acik else "kapandı",
                  "cikis_tarih": None if acik else str(f.get("kapanis") or "")[:10], "neden": f.get("sebep"),
                  "_d": TF_DONEM.get(f.get("tf"), "gunluk"), "_t": str(f.get("olusma") or "")[:10]})
    return _grupla(L, lambda k: (k.pop("_d"), k.pop("_t")))


def fibo(pz):
    K = al(f"fibo/kayit_{pz}.json") or {}; L = []
    for durum, liste in (("açık", K.get("acik") or []), ("kapandı", K.get("kapali") or [])):
        for s in liste:
            if (s.get("puan") or 0) < MIN_PUAN: continue        # listede gösterilen (fırsat sayılan) sinyaller
            y = -1 if s.get("yon") == "sat" else 1; g = s.get("giris"); son = s.get("son") if durum == "açık" else s.get("cikis_fiyat")
            L.append({"kod": s["kod"], "yon": "SAT" if y < 0 else "AL", "strateji": s.get("ad"), "puan": s.get("puan"), "giris": _f(g), "son": _f(son),
                      "stop": _f(s.get("stop")), "R": _f(s.get("R") if durum == "kapandı" else s.get("anlik_R"), 3),
                      "getiri": _f(s.get("getiri"), 4) if durum == "kapandı" and s.get("getiri") is not None else (_f((son / g - 1) * y, 4) if g and son else None),
                      "durum": durum, "cikis_tarih": s.get("sonuc_tarih"), "neden": s.get("neden"), "_t": s.get("tarih")})
    return _grupla(L, lambda k: ("gunluk", k.pop("_t")))


def _poz(x, durum):
    return {"kod": x.get("kod"), "ad": x.get("ad"), "pz": x.get("pz"), "agirlik": _f(x.get("agirlik"), 4), "giris": _f(x.get("giris")),
            "giris_tl": _f(x.get("giris_tl")), "son_tl": _f(x.get("son_tl")), "getiri": _f(x.get("getiri"), 4), "neden": x.get("neden"), "durum": durum}


def model(pz, fibo_mu):
    out = []
    for uf in UFUK:
        d = al(f"model/fibo_{uf}_{pz}.json" if fibo_mu else f"model/{uf}.json" if pz == "karma" else f"model/{uf}_{pz}.json") or {}
        for g in d.get("gecmis") or []:
            K = [_poz(x, "kapandı") for x in g.get("pozisyonlar") or []]
            out.append({"donem": uf, "tarih": str(g.get("kurulus"))[:10], "kapanis": str(g.get("kapanis") or "")[:10], "durum": "kapandı", "kalemler": K,
                        "ozet": {**_ozet(K, True), "portfoy_getiri": _f(g.get("getiri"), 4), "kiyas": _f(g.get("kiyas"), 4), "nakit": g.get("nakit"),
                                 "en_iyi": g.get("en_iyi"), "en_kotu": g.get("en_kotu"), "ayrinti_yok": not K}})
        A = d.get("aktif")
        if A and A.get("pozisyonlar") is not None:
            K = [_poz(x, "açık") for x in A["pozisyonlar"]]
            out.append({"donem": uf, "tarih": str(A.get("kurulus"))[:10], "durum": "açık", "kalemler": K,
                        "ozet": {**_ozet(K, True), "portfoy_getiri": _f(A.get("getiri"), 4), "kiyas": _f(A.get("kiyas"), 4), "nakit": A.get("nakit")}})
    return out


def calistir(cikti):
    os.makedirs(os.path.join(cikti, "arsiv"), exist_ok=True)
    simdi = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    for pz in PZ:
        for aile, fn in (("firsat", lambda: firsat(pz)), ("fibo", lambda: fibo(pz)), ("model", lambda: model(pz, False)), ("fibomodel", lambda: model(pz, True))):
            try:
                L = fn(); D = {}
                for x in sorted(L, key=lambda x: x["tarih"] or "", reverse=True): D.setdefault(x.pop("donem"), []).append(x)
                json.dump({"aile": aile, "pz": pz, "zaman": simdi, "donemler": D}, open(os.path.join(cikti, "arsiv", f"{aile}_{pz}.json"), "w", encoding="utf-8"),
                          ensure_ascii=False, separators=(",", ":"))
                print(aile, pz, {k: len(v) for k, v in D.items()})
            except Exception as x:
                print("arşiv hata:", aile, pz, x, file=sys.stderr)
    try:   # karma (tüm piyasalar) model portföy
        D = {}
        for x in sorted(model("karma", False), key=lambda x: x["tarih"] or "", reverse=True): D.setdefault(x.pop("donem"), []).append(x)
        json.dump({"aile": "model", "pz": "karma", "zaman": simdi, "donemler": D}, open(os.path.join(cikti, "arsiv", "model_karma.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, separators=(",", ":"))
    except Exception as x:
        print("arşiv hata: karma", x, file=sys.stderr)



def _yz(x):
    return "–" if x is None else ("+" if x >= 0 else "−") + "%" + f"{abs(x) * 100:.1f}".replace(".", ",")


def telegram_ozet(cikti, zorla=False):
    """Akşam (21:00 TSİ sonrası ilk tur) tek mesaj: dört ailenin piyasa piyasa performansı. Günde bir kez (arsiv/tg.json)."""
    simdi = dt.datetime.now(dt.timezone(dt.timedelta(hours=3)))
    gun = simdi.date().isoformat(); son = (al("arsiv/tg.json") or {}).get("gun")
    if not zorla and (simdi.hour < 21 or son == gun): return
    HES = {"bist": ["bist"], "abd": ["abd"], "kripto": ["kripto_spot", "kripto_vadeli"], "emtia": ["emtia"]}
    S, B = [], []
    for pz, ad in (("bist", "BIST"), ("abd", "ABD"), ("kripto", "Kripto"), ("emtia", "Emtia")):
        def oto(k):
            g = [((al(f"oto/{k}_{h}.json") or {}).get("ozet") or {}).get("getiri") for h in HES[pz]]
            g = [x for x in g if x is not None]; return sum(g) / len(g) if g else None
        def mdl(dosya):
            a = (al(dosya) or {}).get("aktif") or {}; return a.get("getiri"), a.get("kiyas")
        mh, mk = mdl(f"model/haftalik_{pz}.json"); fh, fk = mdl(f"model/fibo_haftalik_{pz}.json")
        of, ob = oto("firsat"), oto("fibo")
        S.append(f"<b>{ad}</b>\n  🎯 Fırsat hesabı {_yz(of)} · 🪞 FiboAyna hesabı {_yz(ob)}\n"
                 f"  📊 Model (haftalık) {_yz(mh)} <i>kıyas {_yz(mk)}</i> · 🪞📊 FiboAyna model {_yz(fh)}")
        B.append((ad, pz, [("Fırsat hesabı", of, "başlangıçtan beri"), ("FiboAyna hesabı", ob, "başlangıçtan beri"),
                           ("Model", mh, f"kıyas {_yz(mk)}"), ("FiboAyna model", fh, f"kıyas {_yz(fk)}")]))
    import tg
    dugme = {"inline_keyboard": [[{"text": "🗂 Raporları uygulamada aç", "url": tg.UYG + "#firsat/rapor"}]]}
    b = tg.Bot("model")
    try:
        import kart as K
        rk = lambda x: K.C["soluk"] if x is None else (K.C["yesil"] if x >= 0 else K.C["kirmizi"])
        bol = [{"baslik": ad.upper(), "izgara": True, "sutun": 4, "satirlar": [{"sol": e, "sag": _yz(x), "sag_renk": rk(x), "alt": a} for e, x, a in L]}
               for ad, pz, L in B]
        os.makedirs(os.path.join(cikti, "arsiv"), exist_ok=True)
        yol = K.bildirim_karti(f"PERFORMANS ÖZETİ  ·  {simdi:%d.%m.%Y}", "Listelerin bugünkü durumu", "Oto hesaplar, model portföyler, FiboAyna",
                               bol, os.path.join(cikti, "arsiv", "performans.png"),
                               not_="Oto hesaplar: başlangıçtan bu yana. Model: bu haftaki portföyün kuruluştan bu yana getirisi. "
                                    "Tarihli dökümler uygulamada › Raporlar. Yatırım tavsiyesi değildir.")
        b.album([(yol, f"📈 <b>Performans özeti</b> · {simdi:%d.%m.%Y}")], "performans", 26, yerine=True, dugme=dugme)
    except Exception as ex:
        print("performans kartı çizilemedi, metin gidiyor:", ex)
        b.mesaj(f"📈 <b>PERFORMANS ÖZETİ</b> · {simdi:%d.%m.%Y}\n{tg.AYRAC}\n" + "\n".join(S) +
                "\n\n<i>Oto hesaplar: başlangıçtan bu yana. Model: bu haftaki portföyün kuruluştan bu yana getirisi. Her listenin tarihli dökümü uygulamada › Raporlar.</i>",
                "performans", 26, yerine=True, dugme=dugme)
    b.kaydet()
    json.dump({"gun": gun}, open(os.path.join(cikti, "arsiv", "tg.json"), "w"))

if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
    # akşam performans özeti artık portfoy_tg.py kapanış kartlarında (piyasa piyasa); yalnız elle --tg ile gönderilir
    if "--tg" in sys.argv:
        try: telegram_ozet(sys.argv[1] if len(sys.argv) > 1 else "cikti", zorla=True)
        except Exception as x: print("performans özeti gönderilemedi:", x, file=sys.stderr)
