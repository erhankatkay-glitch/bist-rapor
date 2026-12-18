# -*- coding: utf-8 -*-
"""BÖLGE RADARI + BÖLGE OTO HESAPLARI — kullanıcının fikri: PDA-1, PDA-2 ve Golden Zone'a İNEN ya da İĞNE ATAN her varlık
(BIST, ABD, kripto, emtia; FiboAyna taramasındaki bütün evren) her gün kontrol edilir.

Radar: FiboAyna günlük taramasının yayımladığı bölgeler (p1, p2, tip) ve yapının kurulduğu son mum (mum: A/Y/D/K) okunur —
çizim kuralına dokunulmaz. Olaylar: "temas" (bölgeye indi), "igne" (bölgeye iğne atıp üstünde kapandı), "alt" (alt sınırı
süpürüp geri aldı). Her olay için kurulum: giriş = kapanış, stop = iğnenin / bölgenin altı − ¼ ATR, hedef 1,5R ve 3R;
varlığın kendi geçmişinden 1000 senaryolu Monte Carlo (montecarlo.py). FiboAyna fabrikasının geçmiş testi
(bulten/fibo/bolge_<pz>.json: aynı tetiklerin 2019'dan beri sonuçları, eğitim / sınama ayrı) yanına yazılır.

Oto hesaplar (gerçek para ve emir yok; sanal): kaynak "bolge", oto/bolge_<hesap>.json, öteki oto hesaplarla aynı biçim.
  BIST 100.000 TL (20.000 TL/işlem) · ABD 1.000 $ · emtia 1.000 $ · kripto spot 1.000 USDT · kripto vadeli 1.000 USDT
  (200 USDT marjin, kaldıraç oto_sanal.kaldirac_sec: stopta marjin kaybı ≤ %50, tasfiye ≥ 1,5 × stop). En çok 5 açık işlem.
  Giriş koşulu: bugün kapanan mumda olay + kurulum + Monte Carlo beklenen R > 0 + o piyasada o tetiğin geçmiş testi geçmiş olmalı
  (eğitimde ve 2024 sonrasında artı, t ≥ 2, aynı çıkışla rastgele girişten en az 0,1R iyi); geçmeyene girilmez (neden "atlanan"a yazılır). Yönetim her yeni mumda: önce stop (aynı mumda ikisi birden → stop),
  hedef-1'de yarısı kapanır ve stop girişe çekilir, hedef-2'de kalanı; 20 mum dolunca kapanışta çıkılır.
Kullanım: python bolge_radar.py <cikti> [piyasa ...]. Yatırım tavsiyesi değildir."""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd

import montecarlo as MC
import supurme as SP
import uzman_ekibi as U

PZ = ("bist", "abd", "kripto", "emtia")
HESAP = {"bist": [("bist", "TL", 100_000.0, 20_000.0, 0.002, False)], "abd": [("abd", "USD", 1_000.0, 200.0, 0.001, False)],
         "emtia": [("emtia", "USD", 1_000.0, 200.0, 0.001, False)],
         "kripto": [("kripto_spot", "USDT", 1_000.0, 200.0, 0.001, False), ("kripto_vadeli", "USDT", 1_000.0, 200.0, 0.0005, True)]}
MAKS, SURE = 5, 20
YEREL = os.environ.get("BOLGE_YEREL")      # aynı iş akışında az önce üretilen FiboAyna çıktısı (CDN gecikmesin)


def al(yol):
    if YEREL and os.path.exists(os.path.join(YEREL, yol)):
        try: return __import__("sifre").acik(json.load(open(os.path.join(YEREL, yol), encoding="utf-8")))
        except Exception: pass
    return U.al(yol)


def _gecmis(pz, kodlar):
    """Monte Carlo için günlük geçmiş (yalnız radarda çıkan varlıklar)."""
    import firsat_fabrika as FF
    out = {}
    if pz == "kripto":
        for k in kodlar:
            if "@" in k: continue                        # yalnız Binance pariteleri
            try:
                d = FF._binance_uzun(k.split("/")[0], "1d", (dt.date.today() - dt.timedelta(days=1100)).isoformat())
                bugun = pd.Timestamp(dt.datetime.utcnow().date())
                if len(d) and d.index[-1].normalize() >= bugun: d = d.iloc[:-1]      # açık mum hariç
                out[k] = d
            except Exception:
                pass
        return out
    if pz == "emtia":
        import bist_varlik as V
        sem = {k: V.VARLIKLAR[k][0] for k in kodlar if k in V.VARLIKLAR and V.VARLIKLAR[k][0]}
    elif pz == "bist": sem = {k: k + ".IS" for k in kodlar}
    else: sem = {k: k.replace(".US", "") for k in kodlar}
    if not sem: return out
    ham = FF._yf(sorted(set(sem.values())), "5y")
    for k, s in sem.items():
        if s in ham: out[k] = ham[s]
    return out


def radar(pz):
    F = al(f"fibo/{pz}.json") or {}
    V = F.get("varliklar") or {}
    BR = ((al(f"fibo/bolge_{pz}.json") or {}).get("ozet")) or {}
    hit = {}
    once = (al(f"radar/{pz}.json") or {}).get("bolgede") or {}          # varlık → bölgede görüldüğü son gün (ilk temas ayrımı)
    bolgede = {}
    for kod, fv in V.items():
        m = fv.get("mum")
        if not (isinstance(m, list) and len(m) >= 4): continue
        son = dict(zip(("Open", "High", "Low", "Close", "PrevClose"), m))
        ol = SP.bolge_durum(son, fv)
        if not ol: continue
        t_ = fv.get("t") or ""; ilk = once.get(kod)
        taze = not ilk or ilk >= t_ or (dt.date.fromisoformat(t_[:10]) - dt.date.fromisoformat(ilk[:10])).days > 14
        if ilk and ilk >= t_: taze = once.get("_taze_" + kod, True)              # aynı günün yeniden çalışması
        bolgede[kod] = t_ if not (ilk and ilk >= t_) else ilk; bolgede["_taze_" + kod] = taze
        for e in ol:
            if e["tetik"].endswith("temas") and not taze: e["olay"] = "bölgede (devam ediyor)"; e["devam"] = True
        hit[kod] = {"tarih": t_, "fiyat": m[3], "olaylar": ol, "tip": fv.get("tip"), "basamak": fv.get("bas")}
    G = _gecmis(pz, list(hit)) if hit else {}
    for kod, h in hit.items():
        d = G.get(kod); al_ = [x for x in h["olaylar"] if not x.get("sat")]; e = al_[0] if al_ else h["olaylar"][0]
        if d is not None and len(d) > 150:
            try:
                ayni = str(d.index[-1].date()) == h["tarih"]
                if not e.get("sat"):
                    dip = min(float(h["fiyat"]), e["alt"], float(d["Low"].iloc[-1]) if ayni else 1e18)
                    h["kurulum"] = MC.kurulum(d, 1, dip)
                else:                                     # Boğa'yı aşağı kırdı / geçemedi: SAT kurulumu (stop mumun tepesi ya da Boğa üstü)
                    tepe = max(float(h["fiyat"]), e["ust"], float(d["High"].iloc[-1]) if ayni else -1e18)
                    h["kurulum"] = MC.kurulum(d, -1, tepe)
            except Exception as x:
                print("kurulum", kod, str(x)[:60])
        h["test"] = {x["tetik"]: _test(BR.get(x["tetik"])) for x in h["olaylar"]}
    for kod, t_ in once.items():          # bölgeden çıkmış olanların son temas tarihi 14 gün saklanır
        if kod not in bolgede and not kod.startswith("_taze_") and t_ and (dt.date.today() - dt.date.fromisoformat(t_[:10])).days <= 14: bolgede[kod] = t_
    return hit, BR, len(V), V, bolgede


def _test(b):
    if not b: return None
    return {k: b.get(k) for k in ("ad", "cikis", "tum", "egitim", "sinama", "kaldirac", "gecer", "rastgele_ort_R")}


# ------------------------------------------------------------------ oto hesaplar
def _ozet(S):
    K = S["kapali"]; kar = [x["kar"] for x in K]
    oz = S["nakit"] + sum(p["tutar"] + p.get("kar_simdi", 0) for p in S["acik"])
    eg = S.setdefault("egri", [])
    bugun = dt.date.today().isoformat()
    if eg and eg[-1][0] == bugun: eg[-1][1] = round(oz, 2)
    else: eg.append([bugun, round(oz, 2)])
    tepe, dd = -1e18, 0.0
    for _, v in eg: tepe = max(tepe, v); dd = min(dd, v / tepe - 1)
    seri, en = 0, 0
    for k in kar:
        seri = seri + 1 if k < 0 else 0; en = max(en, seri)
    kaz, kay = sum(k for k in kar if k > 0), -sum(k for k in kar if k < 0)
    return {"ozkaynak": round(oz, 2), "getiri": round(oz / S["baslangic"] - 1, 4), "acik": len(S["acik"]), "kapanan": len(K),
            "kazanma": round(sum(k > 0 for k in kar) / len(K), 3) if K else None, "toplam_kar": round(sum(kar), 2),
            "en_buyuk_dusus": round(dd, 4), "kar_faktoru": round(kaz / kay, 2) if kay > 0 else None,
            "ort_R": round(float(np.mean([x["R"] for x in K])), 2) if K else None, "en_uzun_kayip": en}


def _fonlama(p, fiyat):
    try:
        import vadeli_sim as VS
        VS.isle(p, float(fiyat))
    except Exception as x:
        print("fonlama", p.get("kod"), str(x)[:60])
    return p.get("fonlama", 0.0)


def _kar(p, fiyat, oran=1.0):
    """oran kadar pozisyonun kârı (marjin × kaldıraç × getiri − komisyon); kayıp marjinle sınırlı."""
    L = p.get("kaldirac") or 1
    g = (fiyat / p["giris"] - 1) * p["yon"]
    return max(-p["tutar"] * oran, p["tutar"] * oran * (L * g - 2 * p["kom"] * L))


def hesap_guncelle(S, ad, para, bas, tutar, kom, vadeli, FV, hit, BR, simdi):
    if not S: S = {"kaynak": "bolge", "hesap": ad, "para": para, "baslangic": bas, "nakit": bas, "acik": [], "kapali": [], "egri": [],
                   "alinan": [], "atlanan": [], "baslama": dt.date.today().isoformat()}
    # 1) açık işlemleri yeni mumla yönet
    kalan = []
    for p in S["acik"]:
        fv = FV.get(p["kod"]) or {}; m = fv.get("mum"); t = fv.get("t")
        if not (isinstance(m, list) and len(m) >= 4) or t is None or t <= p.get("son_mum", ""):
            kalan.append(p); continue
        o_, h_, l_, c_ = m[:4]; p["son_mum"] = t; p["mum_sayisi"] = p.get("mum_sayisi", 0) + 1
        kapat = None
        y = p["yon"]
        stop_vurdu = l_ <= p["stop"] if y > 0 else h_ >= p["stop"]
        gec = (lambda a, b: a < b) if y > 0 else (lambda a, b: a > b)       # açılış stopun ötesindeyse açılıştan çık
        if stop_vurdu:
            kapat = (o_ if gec(o_, p["stop"]) else p["stop"], "stop" if not p.get("h1") else "giriş (stop girişe çekilmişti)")
        else:
            ulas = lambda hd: h_ >= hd if y > 0 else l_ <= hd
            if not p.get("h1") and ulas(p["hedef"][0]):
                k1 = _kar(p, p["hedef"][0], 0.5); p["h1"] = True; p["kar_alinan"] = round(k1, 2); p["stop"] = p["giris"] if p.get("kilit") is None or (p["giris"] - p["kilit"]) * p["yon"] >= 0 else p["kilit"]   # kâr kilidi gevşemez
            if p.get("h1") and ulas(p["hedef"][1]): kapat = (p["hedef"][1], "hedef-2")
            elif p["mum_sayisi"] >= SURE: kapat = (c_, "süre doldu")
        if kapat:
            fiy, seb = kapat; oran = 0.5 if p.get("h1") else 1.0
            kar = (p.get("kar_alinan") or 0) + _kar(p, fiy, oran)
            if vadeli: kar -= _fonlama(p, fiy)                          # gerçek fonlama (Binance / OKX geçmişi)
            S["nakit"] += p["tutar"] + kar
            r0 = abs(p["giris"] - p["stop0"])
            R = (fiy - p["giris"]) * p["yon"] / r0
            if p.get("h1"): R = 0.5 * abs(p["hedef"][0] - p["giris"]) / r0 + 0.5 * R
            S["kapali"].append({**{k: v for k, v in p.items() if k not in ("kar_simdi", "R_simdi")}, "cikis": fiy, "kar": round(kar, 2),
                                "R": round(R, 2), "getiri": round(kar / p["tutar"], 4), "sebep": seb, "kapanis": simdi})
        else:
            p["kar_simdi"] = round((p.get("kar_alinan") or 0) + _kar(p, c_, 0.5 if p.get("h1") else 1.0) - (_fonlama(p, c_) if vadeli else 0), 2)
            p["R_simdi"] = round((c_ - p["giris"]) * p["yon"] / abs(p["giris"] - p["stop0"]), 2)
            kalan.append(p)
    S["acik"] = kalan
    # 2) yeni girişler (bugün kapanan mumdaki bölge olayları)
    aday = []
    for kod, h in hit.items():
        al_ = [x for x in h["olaylar"] if not x.get("sat")]
        if not al_ and not vadeli: continue                 # SAT olayları (Boğa aşağı kırıldı / geçemedi) yalnız kripto vadelide
        ku = h.get("kurulum"); e = al_[0] if al_ else h["olaylar"][0]; id_ = f"{kod}|{e['tetik']}|{h['tarih']}"
        if ku and (ku["yon"] < 0) != bool(e.get("sat")): ku = None
        if e.get("devam"): continue                         # bölgede beklemeye devam: yeni olay değil
        if id_ in S["alinan"] or any(p["kod"] == kod for p in S["acik"]): continue
        tst = BR.get(e["tetik"]) or {}
        neden = None
        if not ku or not ku.get("giris") or (ku["giris"] - ku["stop"]) * ku["yon"] <= 0: neden = "kurulum kurulamadı (geçmiş veri yok ya da stop %25'ten uzak)"
        elif ku["mc"]["beklenen_r"] <= 0: neden = f"Monte Carlo beklenen sonuç {ku['mc']['beklenen_r']:+.2f}R"
        elif (tst.get("tum") or {}).get("n", 0) < 30: neden = f"geçmiş testte {e['tetik']} için yeterli örnek yok ({(tst.get('tum') or {}).get('n', 0)} işlem < 30): testsiz tetikle girilmez"   # 18.12.2026: önceden testsiz / az örnekli tetik girebiliyordu
        elif not tst.get("gecer"):
            sn = (tst.get("sinama") or {}).get("ort_R")
            neden = (f"geçmiş testte {tst.get('ad', e['tetik'])} geçmedi (ort. {tst['tum']['ort_R']:+.2f}R, rastgele giriş {(tst.get('rastgele_ort_R') or 0):+.2f}R"
                     + (f", 2024 sonrası {sn:+.2f}R)" if sn is not None else ")"))
        L = None
        if not neden and vadeli:
            import oto_sanal as OS
            if str(kod).split("/")[0].upper() in OS.VADELISIZ or not OS.vadeli_var(kod): neden = "vadeli sözleşmesi yok (OKX / Hyperliquid)"
        if not neden and vadeli:
            import oto_sanal as OS
            rp = abs(ku["giris"] - ku["stop"]) / ku["giris"]; _, L, ned_ = OS.vadeli_boyut(rp, kom, tutar)   # büyüklük girişte, dolar riskine göre
            if not L: neden = ned_
        if neden:
            S["atlanan"] = (S["atlanan"] + [{"id": id_, "kod": kod, "neden": neden}])[-60:]; S["alinan"].append(id_); continue
        aday.append((ku["mc"]["beklenen_r"], kod, id_, e, ku, L))
    if __import__("strateji_yoneticisi").durum(f"bolge_{ad}" if not str(ad).startswith("bolge_") else ad) in ("kapalı", "askıda"): aday = []   # yönetici izin vermiyor
    if __import__("oto_sanal").cro_engel(S, bas, simdi): aday = []   # günlük zarar sınırı / art arda kayıp molası
    for _, kod, id_, e, ku, L in sorted(aday, reverse=True):
        if len(S["acik"]) >= MAKS or S["nakit"] < tutar: break
        import oto_sanal as OS
        ozk = S["nakit"] + sum(p["tutar"] + p.get("kar_simdi", 0) for p in S["acik"])
        if vadeli: t_, L, ned = OS.vadeli_boyut(abs(ku["giris"] - ku["stop"]) / ku["giris"], kom, tutar, ozk)   # stopta ≈10 $, en çok 15 $
        else: t_, ned = OS.riskli_tutar(tutar, ozk, abs(ku["giris"] - ku["stop"]) / ku["giris"], 1)
        if t_ is None: S["atlanan"] = (S["atlanan"] + [{"id": id_, "kod": kod, "neden": ned}])[-60:]; S["alinan"].append(id_); continue
        S["nakit"] -= t_; S["alinan"].append(id_)
        S["acik"].append({"id": id_, "kod": kod, "ad": e["bolge"] + " · " + e["olay"], "tetik": e["tetik"], "yon": ku["yon"], "giris": ku["giris"],
                          "stop": ku["stop"], "stop0": ku["stop"], "hedef": ku["hedef"], "risk_yuzde": round(abs(ku["giris"] - ku["stop"]) / ku["giris"], 5),
                          "tutar": t_, "kom": kom, "kaldirac": L, "acilis": simdi, "son_mum": hit[kod]["tarih"], "mum_sayisi": 0,
                          "mc": ku["mc"], "R_simdi": 0.0, "kar_simdi": 0.0})
    S["alinan"] = S["alinan"][-800:]
    S["ozet"] = _ozet(S); S["zaman"] = simdi
    S["kurallar"] = {"baslangic": bas, "tutar": tutar, "maks": MAKS, "kom": kom, "vadeli": vadeli,
                     "giris": "PDA-1 / PDA-2 / Golden Zone'a inen ya da iğne atan mum; Monte Carlo beklenen R > 0; yalnız geçmiş testi geçen tetikler (rastgele girişi de yenmeli)",
                     "cikis": "stop (iğne/bölge altı − ¼ ATR) · hedef-1 1,5R'de yarısı ve stop girişe · hedef-2 3R · en çok 20 mum"}
    if vadeli: S["kurallar"]["kaldirac"] = "5x/10x/20x içinden: stopta marjin kaybı ≤ %50 ve tasfiye ≥ 1,5 × stop mesafesi olan en yüksek"
    return S


def calistir(cikti, pzl=PZ):
    simdi = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    os.makedirs(os.path.join(cikti, "radar"), exist_ok=True); os.makedirs(os.path.join(cikti, "oto"), exist_ok=True)
    for pz in pzl:
        hit, BR, n, FV, bolgede = radar(pz)
        json.dump({"zaman": simdi, "pz": pz, "taranan": n, "radar": hit, "bolge_testi": BR, "bolgede": bolgede,
                   "not": "FiboAyna bölgelerine inen / iğne atan varlıklar. Yatırım tavsiyesi değildir."},
                  open(os.path.join(cikti, "radar", f"{pz}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"),
                  default=lambda x: x.item() if hasattr(x, "item") else str(x))
        for ad, para, bas, tutar, kom, vadeli in HESAP[pz]:
            S = None if os.environ.get("BOLGE_SIFIRLA") == "1" else __import__("oto_sanal")._defter(f"oto/bolge_{ad}.json")      # elle sıfırlama (kurallar değişince)
            S = hesap_guncelle(S, ad, para, bas, tutar, kom, vadeli, FV, hit, BR, simdi)
            json.dump(S, open(os.path.join(cikti, "oto", f"bolge_{ad}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"),
                      default=lambda x: x.item() if hasattr(x, "item") else str(x))
            print(pz, ad, "açık", len(S["acik"]), "kapanan", len(S["kapali"]), "özkaynak", S["ozet"]["ozkaynak"])
        print(pz, "radar:", len(hit), "/", n, "varlık", {k: v["olaylar"][0]["tetik"] for k, v in list(hit.items())[:8]})


if __name__ == "__main__":
    a = sys.argv[1:] or ["cikti"]
    calistir(a[0], tuple(a[1:]) or PZ)
