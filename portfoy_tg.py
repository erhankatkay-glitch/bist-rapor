# -*- coding: utf-8 -*-
"""Model portföy bildirimleri → Telegram. İki aile AYRI mesajla: 📊 Model portföy ve 🪞 FiboAyna model portföy.

  sabah   : açılış öncesi (hafta içi 09:30 TSİ) — günlük listeler (her piyasa: oto hesabın alacağı 5 varlık, ağırlık, giriş fiyatı)
            + yeni kurulan haftalık / aylık / yıllık listeler (her liste yalnız bir kez duyurulur). Hafta sonu yalnız kripto.
  kapanis : oto hesaptaki paranın son durumu — her ufuk × piyasa: hesap değeri, bugünkü değişim, dönem ve başlangıçtan beri
            getiri; kapanan dönemler (günlük her gün, haftalık / aylık / yıllık dönem sonunda) "dönem kapandı" bölümüyle.
Duyurulan listeler ve kapanan dönemler bulten/ptg/durum.json'da tutulur (aynı şey iki kez gönderilmez).
Kullanım: python portfoy_tg.py <cikti> sabah|kapanis [model|fibomodel ...] [--pz bist,abd,...]  Yatırım tavsiyesi değildir."""
import datetime as dt
import json
import os
import sys

import requests

import tg

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
TSI = dt.timezone(dt.timedelta(hours=3))
PZ = ("bist", "abd", "kripto", "emtia")
PZ_AD = {"bist": "BIST", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia"}
UFUK = ("gunluk", "haftalik", "aylik", "yillik")
UF_AD = {"gunluk": "Günlük", "haftalik": "Haftalık", "aylik": "Aylık", "yillik": "Yıllık"}
AILE = {"model": ("📊", "MODEL PORTFÖY", "Model portföy", "model/{uf}_{pz}.json", "oto/model_{pz}_{uf}.json"),
        "fibomodel": ("🪞", "FİBOAYNA MODEL PORTFÖY", "FiboAyna model portföy", "model/fibo_{uf}_{pz}.json", "oto/fibomodel_{pz}_{uf}.json")}
MAKS = 5   # oto hesap her kuruluşta ağırlığı en yüksek 5 varlığı alır (oto_sanal.MODEL_H)


YEREL = os.environ.get("PTG_YEREL", "")   # bu işte az önce güncellenen dosyalar (ör. oto hesaplar) önce buradan okunur


def al(yol):
    if YEREL and os.path.exists(os.path.join(YEREL, yol)):
        try: return __import__("sifre").acik(json.load(open(os.path.join(YEREL, yol), encoding="utf-8")))
        except Exception: pass
    try:
        r = requests.get(HAM + yol, timeout=40)
        return __import__("sifre").acik(r.json()) if r.status_code == 200 else None
    except Exception:
        return None


def _yz(x):
    return "–" if x is None else ("+" if x >= 0 else "−") + "%" + f"{abs(x) * 100:.1f}".replace(".", ",")


def _tl(x):
    return "–" if x is None else "₺" + f"{x:,.0f}".replace(",", ".")


def _fy(x):
    if x is None: return "–"
    a = abs(x); s = f"{x:,.2f}" if a >= 1 else f"{x:.4f}".rstrip("0")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _kucuk(s):
    """Türkçe küçük harf (İ→i, I→ı)."""
    return str(s).replace("İ", "i").replace("I", "ı").lower()


ALT_YAZI = {"BIST AÇILIŞ": "BIST açılış", "ABD AÇILIŞ": "ABD açılış", "EMTİA YENİ SEANS": "emtia yeni seans", "KRİPTO YENİ GÜN": "kripto yeni gün",
            "AÇILIŞ": "açılış", "BIST KAPANIŞI": "BIST kapanışı", "ABD KAPANIŞI": "ABD kapanışı", "EMTİA KAPANIŞI": "emtia kapanışı",
            "KRİPTO GÜNLÜK KAPANIŞ": "kripto günlük kapanış", "KAPANIŞ": "kapanış"}


def _gun(s):
    return str(s or "")[:10]


def pazarlar(simdi):
    """Hafta sonu yalnız kripto (kullanıcı kararı); hafta içi dört piyasa."""
    return ("kripto",) if simdi.weekday() >= 5 else PZ


def cikis_plan(uf, kurulus):
    """Listenin planlanan çıkışı (yenilendiği akşam, 20:40 TSİ): günlük ertesi akşam, haftalık o haftanın pazar akşamı,
    aylık ayın son günü, yıllık 31 Aralık (model_portfoy.yenile_mi: yeni dönemin listesi bir önceki akşam kurulur)."""
    k = dt.datetime.fromisoformat(kurulus).date(); k1 = k + dt.timedelta(days=1)   # liste ertesi günün dönemine ait
    if uf == "gunluk": c = k1
    elif uf == "haftalik": c = k1 + dt.timedelta(days=6 - k1.weekday())                       # o haftanın pazarı
    elif uf == "aylik": c = (k1.replace(day=1) + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)   # ayın son günü
    else: c = dt.date(k1.year, 12, 31)
    return c


def _tarih(x, saat=True):
    try:
        t = dt.datetime.fromisoformat(str(x)); return t.strftime("%d.%m.%Y %H:%M" if saat else "%d.%m.%Y")
    except Exception:
        return str(x or "–")[:10]


def islem_gunu(simdi):
    """Kapanış kartının anlattığı gün: UTC − 1 saat (kripto günlük mumu 00:00 UTC = 03:00 TSİ'de kapanır; kart 03:15'te
    biten günü anlatır. BIST 15:45, ABD 21:45, emtia 22:15 UTC'de zaten aynı gün)."""
    return (simdi.astimezone(dt.timezone.utc) - dt.timedelta(hours=1)).date()


def kapanis_pz(pzl, simdi):
    """Kapanış kartı: hafta sonu (işlem günü) yalnız kripto kalır."""
    return [p for p in pzl if p == "kripto" or islem_gunu(simdi).weekday() < 5]


# ------------------------------------------------------------------ sabah: listeler
def sabah_icerik(aile, durum, simdi, pzl):
    """→ (bölümler, yeni duyurulanlar {anahtar: kuruluş}) ya da (None, {})."""
    import kart as K
    _, _, _, m_yol, _ = AILE[aile]
    bol, yeni = [], {}
    if "liste" not in durum:   # ilk çalıştırma: mevcut uzun dönem listeleri "duyuruldu" say (kart bir kerede devleşmesin)
        durum["liste"] = {f"{aile}|{uf}|{pz}": ((al(m_yol.format(uf=uf, pz=pz)) or {}).get("aktif") or {}).get("kurulus")
                          for uf in UFUK[1:] for pz in PZ}
    elif not any(k.startswith(aile + "|") for k in durum["liste"]):
        durum["liste"].update({f"{aile}|{uf}|{pz}": ((al(m_yol.format(uf=uf, pz=pz)) or {}).get("aktif") or {}).get("kurulus")
                               for uf in UFUK[1:] for pz in PZ})
    for uf in UFUK:
        for pz in pzl:
            M = al(m_yol.format(uf=uf, pz=pz)) or {}; A = M.get("aktif") or {}
            kur = A.get("kurulus"); anahtar = f"{aile}|{uf}|{pz}"
            if not kur: continue
            if uf != "gunluk" and durum.get("liste", {}).get(anahtar) == kur: continue   # uzun dönem listesi zaten duyuruldu
            poz = sorted(A.get("pozisyonlar") or [], key=lambda x: -(x.get("agirlik") or 0))[:MAKS]
            tarih_ = f"Giriş {_tarih(kur)} · planlanan çıkış {cikis_plan(uf, kur):%d.%m.%Y} 20:40"
            sat = [{"sol": str(x["kod"]).replace(".US", "").split("/")[0], "sag": f"%{round((x.get('agirlik') or 0) * 100)}",
                    "alt": f"giriş ₺{_fy(x.get('giris_tl') or x.get('giris'))}" + (f" · {x['para']}{_fy(x['giris'])}" if x.get("para") not in (None, "₺") and x.get("giris") else ""),
                    "logo": (x["kod"], pz)} for x in poz]
            bas_ = UF_AD[uf].upper() + ("" if len(pzl) == 1 else f" · {PZ_AD[pz].upper()}") + ("" if uf == "gunluk" else " · YENİ LİSTE")
            if not sat:
                bolum = {"baslik": bas_, "aciklama": tarih_, "satirlar": [{"sol": "Bu dönem pozisyon yok", "alt": f"ekip nakitte bekliyor (nakit %{round((A.get('nakit') or 0) * 100)})"}]}
            else:
                bolum = {"baslik": bas_, "aciklama": tarih_, "izgara": True, "satirlar": sat}
            bol.append(bolum); yeni[anahtar] = kur
    return (bol or None), yeni


def gerceklik_bolum():
    """Haftalık gerçeklik özeti (beklenen ↔ canlı): stratejiler geçmiş testte söz verdiği gibi mi çalışıyor.
    FiboAyna strateji adları gösterilmez (kullanıcının fikri mülkiyeti)."""
    import kart as K
    R = al("gerceklik/rapor.json") or {}; oz = R.get("ozet") or {}
    if not oz: return None
    say = lambda k: ", ".join(f"{v} {a}" for a, v in sorted((oz.get(k) or {}).items())) or "—"
    sap = [f"{PZ_AD.get(x.get('pz'), x.get('pz'))} " + ("FiboAyna stratejisi" if k == "fibo" else (x.get("kurulum") or x.get("ad") or "?") + (f" {x['tf']}" if x.get("tf") else ""))
           for k in ("fibo", "firsat") for x in R.get(k, []) if x.get("karar") in ("sapıyor", "askıda")]
    sat = [{"sol": "FiboAyna sinyalleri", "alt": say("fibo")}, {"sol": "Fırsat stratejileri", "alt": say("firsat")}]
    if sap: sat.append({"sol": "Beklenenden sapan", "nokta": K.C["kirmizi"], "alt": ", ".join(sap[:6]) + (" …" if len(sap) > 6 else "")})
    return {"baslik": "GERÇEKLİK · HAFTALIK", "aciklama": "Stratejiler geçmiş testte beklenen sonucu canlıda veriyor mu", "satirlar": sat}


def sabah(cikti, aile, durum, simdi, bot, pzl=None, etiket="AÇILIŞ"):
    import kart as K
    ik, bas, ad, _, _ = AILE[aile]
    pzl = pzl or pazarlar(simdi)
    bol, yeni = sabah_icerik(aile, durum, simdi, pzl)
    if bol and aile == "model" and etiket == "BIST AÇILIŞ" and simdi.weekday() == 0:   # pazartesi: haftalık gerçeklik satırı
        try:
            gb = gerceklik_bolum()
            if gb: bol.append(gb)
        except Exception as x:
            print("gerçeklik özeti eklenemedi:", x)
    if not bol: print(aile, "sabah: liste yok"); return False
    uzun = sorted({k.split("|")[1] for k in yeni if not k.split("|")[1] == "gunluk"}, key=UFUK.index)
    alt = ("Yeni: " + ", ".join(UF_AD[u].lower() for u in uzun) + " listesi" + (" · " if uzun else "")) if uzun else ""
    alt += "Oto hesap her listenin ilk 5 varlığını alır"
    yol = os.path.join(cikti, "ptg", f"sabah_{aile}_{'_'.join(pzl)}.png")
    K.bildirim_karti(f"{bas}  ·  {etiket}  ·  {simdi:%d.%m.%Y}", (" + ".join(PZ_AD[p] for p in pzl)) + " listeleri", alt, bol, yol,
                     not_="Listeler önceki kapanış fiyatlarıyla kuruldu. Gerekçe ve ağırlıkların tamamı uygulamada. Model portföy eğitim amaçlıdır, yatırım tavsiyesi değildir.")
    dg = {"inline_keyboard": [[{"text": "📲 Listeler uygulamada", "url": tg.UYG + "#firsat/model"}]]}
    if bot.album([(yol, f"{ik} <b>{ad}</b> · {ALT_YAZI.get(etiket, _kucuk(etiket))} · {simdi:%d.%m.%Y}")], f"ptg_sabah_{aile}_{'_'.join(pzl)}", 20, yerine=True, dugme=dg):
        durum.setdefault("liste", {}).update(yeni); return True
    return False


# ------------------------------------------------------------------ kapanış: oto hesaptaki para
def kapanis_icerik(aile, durum, simdi, pzl):
    import kart as K
    _, _, _, m_yol, o_yol = AILE[aile]
    rk = lambda x: K.C["soluk"] if x is None else (K.C["yesil"] if x >= 0 else K.C["kirmizi"])
    bol, kapanan, yeni_kap, tek, gun_poz, gun_tarih = [], [], {}, [], [], None
    toplam = {"deger": 0.0, "bas": 0.0}
    for uf in UFUK:
        sat = []
        for pz in pzl:
            S = al(o_yol.format(pz=pz, uf=uf)) or {}; M = al(m_yol.format(uf=uf, pz=pz)) or {}
            oz = S.get("ozet") or {}
            if oz.get("ozkaynak") is None: continue
            eg = S.get("egri") or []; bugun_ = islem_gunu(simdi).isoformat()   # hesap eğrisi UTC gününe göre; önceki günün son değeri
            dun = next((v for t, v in reversed(eg) if str(t)[:10] < bugun_), None)
            gunluk = oz["ozkaynak"] / dun - 1 if dun else None
            A = M.get("aktif") or {}
            ac = S.get("acik") or []
            # listenin dönem getirisi: oto hesabın açık pozisyonları şimdiki (kapanış) fiyatla; yoksa model dosyasının son ölçümü
            lg = (sum(p.get("deger") or p["tutar"] for p in ac) / sum(p["tutar"] for p in ac) - 1) if ac and sum(p["tutar"] for p in ac) else A.get("getiri")
            sat.append({"sol": (f"{PZ_AD[pz]} · " if len(pzl) > 1 else "") + f"başl. {_yz(oz.get('getiri'))}", "sag": _tl(oz["ozkaynak"]), "sag_renk": rk(oz.get("getiri")),
                        "alt": f"bugün {_yz(gunluk)} · liste {_yz(lg)} · giriş {_tarih(A.get('kurulus'), False)[:5]}"})
            toplam["deger"] += oz["ozkaynak"]; toplam["bas"] += S.get("baslangic") or 100_000
            # kapanan dönemler: model geçmişindeki, henüz duyurulmamış son dönem
            G = (M.get("gecmis") or []) if uf != "gunluk" else []   # günlük listenin sonucu zaten kartta ("liste")
            if G:
                g = G[-1]; anahtar = f"{aile}|{uf}|{pz}"
                if durum.get("kapanan", {}).get(anahtar) != g.get("kapanis") and _gun(g.get("kapanis")) >= (simdi.date() - dt.timedelta(days=4)).isoformat():
                    kp = [x for x in S.get("kapali") or [] if x.get("acilis") == g.get("kurulus")]; kar = sum(x.get("kar") or 0 for x in kp)
                    t0, t1 = _gun(g.get("kurulus")), _gun(g.get("kapanis"))
                    alt_ = f"giriş {_tarih(g.get('kurulus'))} → çıkış {_tarih(g.get('kapanis'))} · kıyas {_yz(g.get('kiyas'))}"
                    if kp: alt_ += f" · oto hesap {'+' if kar >= 0 else '−'}{_tl(abs(kar))}"
                    alt_ += f" · en iyi {g.get('en_iyi') or '–'}, en zayıf {g.get('en_kotu') or '–'}"
                    kapanan.append({"sol": f"{UF_AD[uf]} · {PZ_AD[pz]}", "sag": _yz(g.get("getiri")), "sag_renk": rk(g.get("getiri")), "alt": alt_})
                    yeni_kap[anahtar] = g.get("kapanis")
        if not sat: continue
        if len(pzl) == 1:   # tek piyasa kartı: dört ufuk tek ızgarada; günlük listenin varlıkları ayrıca
            sat[0]["sol"] = f"{UF_AD[uf]} · " + sat[0]["sol"]; tek.append(sat[0])
            if uf == "gunluk" and ac:
                gun_poz = [{"sol": str(p["kod"]).replace(".US", "").split("/")[0], "sag": _yz((p.get("deger") or p["tutar"]) / p["tutar"] - 1),
                            "sag_renk": rk((p.get("deger") or p["tutar"]) - p["tutar"]),
                            "alt": f"{_fy(p.get('giris_tl'))} → {_fy(p.get('son_tl'))} ₺", "logo": (p["kod"], pzl[0])} for p in ac]
                kur_ = (ac[0].get("acilis") or A.get("kurulus"))
                gun_tarih = f"Giriş {_tarih(kur_)} · planlanan çıkış {cikis_plan('gunluk', kur_):%d.%m.%Y} 20:40" if kur_ else None
        else:
            bol.append({"baslik": f"{UF_AD[uf].upper()} HESAPLAR", "izgara": True, "sutun": 2, "satirlar": sat})
    if tek: bol.append({"baslik": "HESAPLAR", "izgara": True, "sutun": 2, "satirlar": tek})
    if gun_poz: bol.append({"baslik": "GÜNLÜK LİSTE · VARLIKLAR", "aciklama": gun_tarih, "izgara": True, "satirlar": gun_poz})
    if kapanan: bol.insert(0, {"baslik": "DÖNEMİ KAPANAN LİSTELER", "renk": K.C["altin"], "satirlar": kapanan})
    return (bol or None), yeni_kap, toplam


def kapanis(cikti, aile, durum, simdi, bot, pzl=None, etiket="KAPANIŞ"):
    import kart as K
    ik, bas, ad, _, _ = AILE[aile]
    pzl = kapanis_pz(pzl or pazarlar(simdi), simdi)
    if not pzl: print("hafta sonu: bu piyasa için kapanış kartı yok"); return False
    bol, yeni_kap, top = kapanis_icerik(aile, durum, simdi, pzl)
    if not bol: print(aile, "kapanış: hesap yok"); return False
    tg_ = top["deger"] / top["bas"] - 1 if top["bas"] else None
    yol = os.path.join(cikti, "ptg", f"kapanis_{aile}_{'_'.join(pzl)}.png")
    ig = islem_gunu(simdi)   # işlem günü (ABD ve kripto kartı TSİ gece yarısından sonra gelir)
    K.bildirim_karti(f"{bas}  ·  {etiket}  ·  {ig:%d.%m.%Y}", f"Oto hesaplar: {_tl(top['deger'])}",
                     f"{' + '.join(PZ_AD[p] for p in pzl)} · 4 ufuk · toplam başlangıçtan {_yz(tg_)}", bol, yol,
                     not_="Her hesap ₺100.000 ile başladı; listedeki en güçlü 5 varlık ₺20.000'er alınır, liste yenilenince satılır (komisyon %0,2). "
                          "Sanal hesaptır, yatırım tavsiyesi değildir.")
    dg = {"inline_keyboard": [[{"text": "🗂 Tarihli döküm (Raporlar)", "url": tg.UYG + "#firsat/rapor"}]]}
    if bot.album([(yol, f"{ik} <b>{ad}</b> · {ALT_YAZI.get(etiket, _kucuk(etiket))} · {ig:%d.%m.%Y}")], f"ptg_kapanis_{aile}_{'_'.join(pzl)}", 26, yerine=True, dugme=dg):
        durum.setdefault("kapanan", {}).update(yeni_kap); return True
    return False


# ------------------------------------------------------------------ 🧪 strateji havuzu oto hesapları (havuz.py → oto_sanal.havuz_hesap)
HV_AD = {"MOM12_1": "Momentum 12-1 ay", "MOM6": "Momentum 6 ay", "MOM3": "Momentum 3 ay", "REV1": "Kısa vadeli geri dönüş", "DUSUKVOL": "Düşük oynaklık",
         "ZIRVE52": "52 hafta zirvesine yakın", "MOMVOL": "Oynaklıkla ölçekli momentum", "MOMTREND": "Momentum + piyasa filtresi", "TSMOM": "Zaman serisi momentumu",
         "IKILI": "İkili momentum", "FABER": "Faber 10 ay", "MINERVINI": "Minervini trend şablonu", "MAGIC": "Greenblatt sihirli formül", "GRAHAM": "Graham sayısı"}


def havuz_sabah_icerik(durum, pzl):
    """Yeni kurulan (aylık) havuz listeleri: her liste bir kez duyurulur. İlk çalıştırmada mevcut listeler duyurulmuş sayılır."""
    ilk = not any(k.startswith("havuz|") for k in durum.get("liste", {}))
    bol, yeni = [], {}
    for pz in PZ:
        A = (al(f"havuz/aktif_{pz}.json") or {}).get("stratejiler") or {}
        for ad, L in A.items():
            anahtar, kur = f"havuz|{pz}|{ad}", L.get("kurulus")
            if not kur or durum.get("liste", {}).get(anahtar) == kur: continue
            yeni[anahtar] = kur
            if ilk or pz not in pzl: continue
            poz = sorted(L.get("pozisyonlar") or [], key=lambda x: -(x.get("agirlik") or 0))
            ek = " · ileri test (bilanço geçmişi kısa)" if L.get("ileri_test") else ""
            if L.get("durduruldu") or not poz:
                bol.append({"baslik": f"{PZ_AD[pz].upper()} · {HV_AD.get(ad, ad).upper()}", "aciklama": f"Liste {_tarih(kur, False)}{ek}",
                            "satirlar": [{"sol": "Bu ay pozisyon yok", "alt": "strateji bu ay sinyal vermedi ya da sınamada kaldı: hesap nakde geçti"}]})
                continue
            sat = [{"sol": str(x["kod"]).replace(".US", "").split("/")[0], "sag": f"%{x['agirlik'] * 100:.0f}".replace(".", ","),
                    "alt": f"giriş ₺{_fy(x.get('giris_tl'))}", "logo": (x["kod"], pz)} for x in poz[:12]]
            bol.append({"baslik": f"{PZ_AD[pz].upper()} · {HV_AD.get(ad, ad).upper()} · YENİ LİSTE", "izgara": True,
                        "aciklama": f"Liste {_tarih(kur, False)} · {len(poz)} varlık · bir ay tutulur{ek}" + (f" · ilk 12 gösteriliyor" if len(poz) > 12 else ""), "satirlar": sat})
    return (bol or None), yeni


def havuz_kapanis_icerik(durum, simdi, pzl):
    import kart as K
    rk = lambda x: K.C["soluk"] if x is None else (K.C["yesil"] if x >= 0 else K.C["kirmizi"])
    sat, kapanan, yeni_kap, top = [], [], {}, {"deger": 0.0, "bas": 0.0}
    for pz in pzl:
        A = (al(f"havuz/aktif_{pz}.json") or {}).get("stratejiler") or {}
        for ad, L in A.items():
            S = al(f"oto/havuz_{pz}_{ad}.json") or {}; oz = S.get("ozet") or {}
            if oz.get("ozkaynak") is None: continue
            eg = S.get("egri") or []; bugun_ = islem_gunu(simdi).isoformat()
            dun = next((v for t, v in reversed(eg) if str(t)[:10] < bugun_), None)
            ac = sorted(S.get("acik") or [], key=lambda p: -(p.get("kar_simdi") or 0) / (p.get("tutar") or 1))
            enl = f" · en iyi {str(ac[0]['kod']).replace('.US', '').split('/')[0]} {_yz(ac[0]['kar_simdi'] / ac[0]['tutar'])}" if ac else ""
            sat.append({"sol": f"{PZ_AD[pz]} · {HV_AD.get(ad, ad)}" + (" (ileri test)" if L.get("ileri_test") else ""), "sag": _tl(oz["ozkaynak"]), "sag_renk": rk(oz.get("getiri")),
                        "alt": f"başl. {_yz(oz.get('getiri'))} · bugün {_yz(oz['ozkaynak'] / dun - 1 if dun else None)} · bu liste {_yz(oz.get('donem_getiri'))} · {len(ac)} varlık{enl}"})
            top["deger"] += oz["ozkaynak"]; top["bas"] += S.get("baslangic") or 100_000
            D = S.get("donemler") or []
            if D:
                d = D[-1]; anahtar = f"havuz|{pz}|{ad}"
                if durum.get("kapanan", {}).get(anahtar) != d.get("kapanis"):
                    if _gun(d.get("kapanis")) >= (simdi.date() - dt.timedelta(days=4)).isoformat():
                        kapanan.append({"sol": f"{PZ_AD[pz]} · {HV_AD.get(ad, ad)}", "sag": _yz(d.get("getiri")), "sag_renk": rk(d.get("getiri")),
                                        "alt": f"liste {_tarih(d.get('kurulus'), False)} → {_tarih(d.get('kapanis'), False)} · {d.get('adet')} varlık · "
                                               f"{'+' if (d.get('kar') or 0) >= 0 else '−'}{_tl(abs(d.get('kar') or 0))}"})
                    yeni_kap[anahtar] = d.get("kapanis")
    bol = []
    if kapanan: bol.append({"baslik": "AYI KAPANAN LİSTELER", "renk": K.C["altin"], "satirlar": kapanan})
    if sat: bol.append({"baslik": "STRATEJİ HAVUZU HESAPLARI", "satirlar": sat})
    return (bol or None), yeni_kap, top


def havuz_gonder(cikti, tur, durum, simdi, bot, pzl, etiket):
    import kart as K
    if tur == "sabah":
        bol, yeni = havuz_sabah_icerik(durum, pzl)
        if not bol: durum.setdefault("liste", {}).update(yeni); print("havuz sabah: yeni liste yok"); return False
        yol = os.path.join(cikti, "ptg", f"sabah_havuz_{'_'.join(pzl)}.png")
        K.bildirim_karti(f"STRATEJİ HAVUZU  ·  {etiket}  ·  {simdi:%d.%m.%Y}", "Yeni aylık listeler", "Oto hesap listenin tamamını ağırlıklarıyla alır", bol, yol,
                         not_="Sınamayı geçen (ya da ileri testteki) stratejilerin bu ayki listeleri; her strateji ₺100.000'lik ayrı sanal hesapla izlenir. Yatırım tavsiyesi değildir.")
        dg = {"inline_keyboard": [[{"text": "🧪 Strateji havuzu", "url": tg.UYG + "#piyasa/havuz"}]]}
        if bot.album([(yol, f"🧪 <b>Strateji havuzu</b> · yeni listeler · {simdi:%d.%m.%Y}")], f"ptg_sabah_havuz_{'_'.join(pzl)}", 20, yerine=True, dugme=dg):
            durum.setdefault("liste", {}).update(yeni); return True
        return False
    pzl = kapanis_pz(pzl, simdi)
    if not pzl: return False
    bol, yeni_kap, top = havuz_kapanis_icerik(durum, simdi, pzl)
    if not bol: print("havuz kapanış: hesap yok"); return False
    ig = islem_gunu(simdi); tg_ = top["deger"] / top["bas"] - 1 if top["bas"] else None
    yol = os.path.join(cikti, "ptg", f"kapanis_havuz_{'_'.join(pzl)}.png")
    K.bildirim_karti(f"STRATEJİ HAVUZU  ·  {etiket}  ·  {ig:%d.%m.%Y}", f"Oto hesaplar: {_tl(top['deger'])}", f"{' + '.join(PZ_AD[p] for p in pzl)} · toplam başlangıçtan {_yz(tg_)}", bol, yol,
                     not_="Her strateji ₺100.000 ile başladı; listenin tüm varlıkları ağırlıklarıyla alınır, liste aylık yenilenince satılır (komisyon %0,2). Sanal hesaptır, yatırım tavsiyesi değildir.")
    dg = {"inline_keyboard": [[{"text": "🧪 Strateji havuzu", "url": tg.UYG + "#piyasa/havuz"}]]}
    if bot.album([(yol, f"🧪 <b>Strateji havuzu</b> · {ALT_YAZI.get(etiket, _kucuk(etiket))} · {ig:%d.%m.%Y}")], f"ptg_kapanis_havuz_{'_'.join(pzl)}", 26, yerine=True, dugme=dg):
        durum.setdefault("kapanan", {}).update(yeni_kap); return True
    return False


def calistir(cikti, tur, aileler, pzl=None, etiket="KAPANIŞ"):
    os.makedirs(os.path.join(cikti, "ptg"), exist_ok=True)
    simdi = dt.datetime.now(TSI)
    durum = al("ptg/durum.json") or {}
    gun_ = (simdi.date() if tur == "sabah" else islem_gunu(simdi)).isoformat(); kilit = f"{tur}|{etiket}|{','.join(pzl or pazarlar(simdi))}"
    if durum.get("gonderildi", {}).get(kilit) == gun_ and "--zorla" not in sys.argv:   # yedek tetik: aynı gün ikinci kez gönderme
        print("bugün zaten gönderildi:", kilit); return
    bot = tg.Bot("model"); gitti = False
    for a in aileler:
        try:
            if a == "havuz": gitti |= bool(havuz_gonder(cikti, tur, durum, simdi, bot, pzl or pazarlar(simdi), etiket)); continue
            gitti |= bool(sabah(cikti, a, durum, simdi, bot, pzl, etiket) if tur == "sabah" else kapanis(cikti, a, durum, simdi, bot, pzl, etiket))
        except Exception as x:
            import traceback; traceback.print_exc(); print("portföy bildirimi gönderilemedi:", a, x, file=sys.stderr)
    bot.kaydet()
    if gitti:
        durum.setdefault("gonderildi", {})[kilit] = gun_
        json.dump(durum, open(os.path.join(cikti, "ptg", "durum.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    pz_ = next((x.split("=", 1)[1].split(",") for x in sys.argv if x.startswith("--pz=")), None)
    tur_ = a[1] if len(a) > 1 else "sabah"
    et = next((x.split("=", 1)[1] for x in sys.argv if x.startswith("--etiket=")), "AÇILIŞ" if tur_ == "sabah" else "KAPANIŞ")
    calistir(a[0] if a else "cikti", a[1] if len(a) > 1 else "sabah", a[2:] or list(AILE), pz_, et)
