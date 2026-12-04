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


def al(yol):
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


def _gun(s):
    return str(s or "")[:10]


def pazarlar(simdi):
    """Hafta sonu yalnız kripto (kullanıcı kararı); hafta içi dört piyasa."""
    return ("kripto",) if simdi.weekday() >= 5 else PZ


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
            sat = [{"sol": str(x["kod"]).replace(".US", "").split("/")[0], "sag": f"%{round((x.get('agirlik') or 0) * 100)}",
                    "alt": f"giriş {_fy(x.get('giris'))}{' ' + x['para'] if x.get('para') else ''}", "logo": (x["kod"], pz)} for x in poz]
            if not sat:
                sat = [{"sol": "Bu dönem pozisyon yok", "alt": f"ekip nakitte bekliyor (nakit %{round((A.get('nakit') or 0) * 100)})"}]
                bolum = {"baslik": f"{UF_AD[uf].upper()} · {PZ_AD[pz].upper()}", "satirlar": sat}
            else:
                bolum = {"baslik": f"{UF_AD[uf].upper()} · {PZ_AD[pz].upper()}" + ("" if uf == "gunluk" else " · YENİ LİSTE"), "izgara": True, "satirlar": sat}
            bol.append(bolum); yeni[anahtar] = kur
    return (bol or None), yeni


def sabah(cikti, aile, durum, simdi, bot):
    import kart as K
    ik, bas, ad, _, _ = AILE[aile]
    pzl = pazarlar(simdi)
    bol, yeni = sabah_icerik(aile, durum, simdi, pzl)
    if not bol: print(aile, "sabah: liste yok"); return False
    uzun = sorted({k.split("|")[1] for k in yeni if not k.split("|")[1] == "gunluk"}, key=UFUK.index)
    alt = ("Yeni: " + ", ".join(UF_AD[u].lower() for u in uzun) + " listesi" + (" · " if uzun else "")) if uzun else ""
    alt += "Oto hesap her listenin ilk 5 varlığını alır"
    yol = os.path.join(cikti, "ptg", f"sabah_{aile}.png")
    K.bildirim_karti(f"{bas}  ·  AÇILIŞ  ·  {simdi:%d.%m.%Y}", "Bugünün listeleri" if simdi.weekday() < 5 else "Kripto listeleri", alt, bol, yol,
                     not_="Listeler önceki kapanış fiyatlarıyla kuruldu. Gerekçe ve ağırlıkların tamamı uygulamada. Model portföy eğitim amaçlıdır, yatırım tavsiyesi değildir.")
    dg = {"inline_keyboard": [[{"text": "📲 Listeler uygulamada", "url": tg.UYG + "#firsat/model"}]]}
    if bot.album([(yol, f"{ik} <b>{ad}</b> · açılış · {simdi:%d.%m.%Y}")], f"ptg_sabah_{aile}", 20, yerine=True, dugme=dg):
        durum.setdefault("liste", {}).update(yeni); return True
    return False


# ------------------------------------------------------------------ kapanış: oto hesaptaki para
def kapanis_icerik(aile, durum, simdi, pzl):
    import kart as K
    _, _, _, m_yol, o_yol = AILE[aile]
    rk = lambda x: K.C["soluk"] if x is None else (K.C["yesil"] if x >= 0 else K.C["kirmizi"])
    bol, kapanan, yeni_kap = [], [], {}
    toplam = {"deger": 0.0, "bas": 0.0}
    for uf in UFUK:
        sat = []
        for pz in pzl:
            S = al(o_yol.format(pz=pz, uf=uf)) or {}; M = al(m_yol.format(uf=uf, pz=pz)) or {}
            oz = S.get("ozet") or {}
            if oz.get("ozkaynak") is None: continue
            eg = S.get("egri") or []; bugun_ = simdi.date().isoformat()
            dun = next((v for t, v in reversed(eg) if str(t)[:10] < bugun_), None)
            gunluk = oz["ozkaynak"] / dun - 1 if dun else None
            A = M.get("aktif") or {}
            sat.append({"sol": f"{PZ_AD[pz]} · başl. {_yz(oz.get('getiri'))}", "sag": _tl(oz["ozkaynak"]), "sag_renk": rk(oz.get("getiri")),
                        "alt": f"bugün {_yz(gunluk)} · liste {_yz(A.get('getiri'))}"})
            toplam["deger"] += oz["ozkaynak"]; toplam["bas"] += S.get("baslangic") or 100_000
            # kapanan dönemler: model geçmişindeki, henüz duyurulmamış son dönem
            G = M.get("gecmis") or []
            if G:
                g = G[-1]; anahtar = f"{aile}|{uf}|{pz}"
                if durum.get("kapanan", {}).get(anahtar) != g.get("kapanis") and _gun(g.get("kapanis")) >= (simdi.date() - dt.timedelta(days=4)).isoformat():
                    kp = [x for x in S.get("kapali") or [] if x.get("acilis") == g.get("kurulus")]; kar = sum(x.get("kar") or 0 for x in kp)
                    t0, t1 = _gun(g.get("kurulus")), _gun(g.get("kapanis"))
                    alt_ = f"{t0[8:10]}.{t0[5:7]} → {t1[8:10]}.{t1[5:7]} · kıyas {_yz(g.get('kiyas'))}"
                    if kp: alt_ += f" · oto hesap {'+' if kar >= 0 else '−'}{_tl(abs(kar))}"
                    alt_ += f" · en iyi {g.get('en_iyi') or '–'}, en zayıf {g.get('en_kotu') or '–'}"
                    kapanan.append({"sol": f"{UF_AD[uf]} · {PZ_AD[pz]}", "sag": _yz(g.get("getiri")), "sag_renk": rk(g.get("getiri")), "alt": alt_})
                    yeni_kap[anahtar] = g.get("kapanis")
        if sat: bol.append({"baslik": f"{UF_AD[uf].upper()} HESAPLAR", "izgara": True, "sutun": 2, "satirlar": sat})
    if kapanan: bol.insert(0, {"baslik": "DÖNEMİ KAPANAN LİSTELER", "renk": K.C["altin"], "satirlar": kapanan})
    return (bol or None), yeni_kap, toplam


def kapanis(cikti, aile, durum, simdi, bot, pzl=None, etiket="KAPANIŞ"):
    import kart as K
    ik, bas, ad, _, _ = AILE[aile]
    pzl = pzl or pazarlar(simdi)
    bol, yeni_kap, top = kapanis_icerik(aile, durum, simdi, pzl)
    if not bol: print(aile, "kapanış: hesap yok"); return False
    tg_ = top["deger"] / top["bas"] - 1 if top["bas"] else None
    yol = os.path.join(cikti, "ptg", f"kapanis_{aile}_{'_'.join(pzl)}.png")
    K.bildirim_karti(f"{bas}  ·  {etiket}  ·  {simdi:%d.%m.%Y}", f"Oto hesaplar: {_tl(top['deger'])}",
                     f"{len(pzl)} piyasa × 4 ufuk · toplam başlangıçtan {_yz(tg_)}", bol, yol,
                     not_="Her hesap ₺100.000 ile başladı; listedeki en güçlü 5 varlık ₺20.000'er alınır, liste yenilenince satılır (komisyon %0,2). "
                          "Sanal hesaptır, yatırım tavsiyesi değildir.")
    dg = {"inline_keyboard": [[{"text": "🗂 Tarihli döküm (Raporlar)", "url": tg.UYG + "#firsat/rapor"}]]}
    if bot.album([(yol, f"{ik} <b>{ad}</b> · {etiket.lower()} · {simdi:%d.%m.%Y}")], f"ptg_kapanis_{aile}_{'_'.join(pzl)}", 26, yerine=True, dugme=dg):
        durum.setdefault("kapanan", {}).update(yeni_kap); return True
    return False


def calistir(cikti, tur, aileler, pzl=None, etiket="KAPANIŞ"):
    os.makedirs(os.path.join(cikti, "ptg"), exist_ok=True)
    simdi = dt.datetime.now(TSI)
    durum = al("ptg/durum.json") or {}
    gun_ = simdi.date().isoformat(); kilit = f"{tur}|{etiket}|{','.join(pzl or pazarlar(simdi))}"
    if durum.get("gonderildi", {}).get(kilit) == gun_ and "--zorla" not in sys.argv:   # yedek tetik: aynı gün ikinci kez gönderme
        print("bugün zaten gönderildi:", kilit); return
    bot = tg.Bot("model"); gitti = False
    for a in aileler:
        try:
            gitti |= bool(sabah(cikti, a, durum, simdi, bot) if tur == "sabah" else kapanis(cikti, a, durum, simdi, bot, pzl, etiket))
        except Exception as x:
            import traceback; traceback.print_exc(); print("portföy bildirimi gönderilemedi:", a, x, file=sys.stderr)
    bot.kaydet()
    if gitti:
        durum.setdefault("gonderildi", {})[kilit] = gun_
        json.dump(durum, open(os.path.join(cikti, "ptg", "durum.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    pz_ = next((x.split("=", 1)[1].split(",") for x in sys.argv if x.startswith("--pz=")), None)
    et = next((x.split("=", 1)[1] for x in sys.argv if x.startswith("--etiket=")), "KAPANIŞ")
    calistir(a[0] if a else "cikti", a[1] if len(a) > 1 else "sabah", a[2:] or list(AILE), pz_, et)
