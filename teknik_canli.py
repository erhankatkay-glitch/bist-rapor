# -*- coding: utf-8 -*-
"""Teknik fabrikanın (teknik_fabrika.py) testi GEÇEN ve İLERİ TESTTEKİ stratejilerinin canlı kaydı — kripto vadeli, günlük / 4 saatlik.
Her kapanmış mumda: yeni sinyal (tetik + süzgeçler, son kapanmış mumda) → kayıt (giriş = sonraki açılış, stop / hedef testteki çıkışla);
açık kayıtlar testtekiyle AYNI çıkışla mum mum yönetilir (mum içinde stop önce; IZ: kapanıştan 3 ATR izleyen stop; en çok N mum).
Kripto vadeli ekibi (kv_masa) bu kaydı kaynak olarak okur: giriş yolu = güncel kararı "geçti", gölge = "ileri test".
Evren: ekibin evreni (Binance USDT-M sürekli vadelisi olan, hacmi ≥ 1 milyon $).
Kullanım: python teknik_canli.py <cikti> <G|4S>   Çıktı: teknik/kayit_kripto_<tf>.json"""
import datetime as dt
import json
import os
import sys

import numpy as np
import pandas as pd

import teknik_kutuphane as TK
import teknik_fabrika as TF

ARALIK = {"G": "1d", "4S": "4h"}


def strateji_id(s):
    return f"{'U' if s['yon'] > 0 else 'K'}|{s['tetik']}|{'+'.join(s['suzgec'])}|{s['cikis']}"


def yonet(x, d, A, mal=TF.MAL):
    """Açık kayıt: girişten sonraki KAPANMIŞ mumlarla testteki çıkış. d: o yönün (kısada aynalı) mumları. Kapanırsa True."""
    y = x["yon"]; ks, kh, mk, iz = TF.CIKIS[x["cikis"]]
    g = x["giris_ayna"]; risk = x["risk_ayna"]; st = x.get("stop_ayna", g - risk); hd = g + kh * risk if kh else None; tepe = x.get("tepe_ayna", g)
    # giriş mumu = sinyal mumundan SONRAKİ ilk mum (hafta sonu / tatil boşluğu olan hisse verisinde "son mum + aralık" yanlış güne düşüyordu)
    i0 = int(np.searchsorted(d.index, pd.Timestamp(x["sinyal_mum"]), side="right")) if x.get("sinyal_mum") else int(np.searchsorted(d.index, pd.Timestamp(x["giris_mum"])))
    o, h, l, c = (d[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    if not x.get("giris_doldu") and i0 < len(o):   # giriş mumu oluştu: testteki gibi o mumun AÇILIŞI giriş; stop / hedef aynı ATR mesafesiyle
        g = float(o[i0]); st = g - risk; tepe = g; hd = g + kh * risk if kh else None
        x.update(giris_ayna=g, stop_ayna=st, tepe_ayna=g, giris_doldu=True, giris=g if y > 0 else 1.0 / g,
                 stop=st if y > 0 else 1.0 / st, hedef=None if hd is None else (hd if y > 0 else 1.0 / hd))
    son_i = x.get("son_i_t")
    bas = i0 if not son_i else int(np.searchsorted(d.index, pd.Timestamp(son_i))) + 1
    for j in range(bas, len(c)):
        if j < i0: continue
        neden = r = None
        if l[j] <= st: r = ((min(st, o[j]) if j > i0 else st) - g) / risk; neden = "stop" if st < g else "izleyen stop"
        elif hd is not None and h[j] >= hd: r = (max(hd, o[j]) - g) / risk; neden = "hedef 3R"
        else:
            if iz:
                tepe = max(tepe, c[j]); st = max(st, tepe - 3 * A[j])
            if j - i0 + 1 >= mk: r = (c[j] - g) / risk; neden = f"süre ({mk} mum)"
        x["son_i_t"] = str(d.index[j]); x["stop_ayna"] = st; x["tepe_ayna"] = tepe
        if neden:
            x.update(durum="kapandı", sebep=neden, R=round(r - mal * g / risk, 3), kapanis=str(d.index[j])); return True
    # gerçek fiyat ölçeğinde güncel stop (ekip izler): kısada ayna tersine çevrilir
    x["stop_guncel"] = st if y > 0 else 1.0 / st
    x["R"] = round((c[-1] - g) / risk, 3) if len(c) else 0.0
    return False


def calistir(cikti, tf="G", pz="kripto"):
    import kv_masa as KM, oto_sanal as OS
    simdi = dt.datetime.now(dt.timezone.utc); mal = TF.MALIYET[pz]
    T = OS._al(f"degerlendirme/{TF.dosya(pz, tf)}") or {}
    STR = [s for s in (T.get("gecen") or []) + (T.get("ileri") or [])]
    K = OS._defter(f"teknik/kayit_{pz}_{tf}.json") or {}
    acik, kapali, gor = list(K.get("acik") or []), list(K.get("kapali") or []), set(K.get("gorulen") or [])
    if pz == "kripto":   # vadeli ekibinin evreni (Binance USDT-M); mumlar Binance / OKX
        EV = KM.evren(OS._al); BUM = KM.binance_vadeli_listesi()
        if BUM is not None: EV = [b for b in EV if b in BUM]
        # testteki evrenle aynı: o anda hacme göre ilk 70 coin (KM.evren hacme göre sıralı; fabrika her tarihte ilk 70'i sınadı).
        # Daha küçük / sığ coinlerde strateji hiç sınanmadı → canlıda da sinyal yok
        EV = EV[:70]
        mum = lambda b: KM.mumlar(b, ARALIK[tf], 600); tam = lambda b: f"{b}/USDT"
    else:   # BIST / ABD / emtia: fırsat fabrikasının evreni ve verisi (günlük; son mum kapanmış gün)
        import firsat_fabrika as FF
        v = FF.veri(pz, tf); VV = v[0] if isinstance(v, tuple) else v
        onder = v[1] if isinstance(v, tuple) and len(v) > 1 else None
        LIDER = VV.get(onder) if onder else None
        VV = {k: d for k, d in VV.items() if k != onder}   # öncü endeks (XU100, S&P 500) işlem görmez
        EV = list(VV); mum = lambda b: VV.get(b).iloc[-600:] if VV.get(b) is not None else None; tam = lambda b: b
    # piyasa rejimi süzgeci (testteki aynı tanım: öncünün günlük kapanışı; teknik_kutuphane.rejim_serisi / rejim_ekle)
    RJ = None
    if any(f.startswith("S_rejim_") for s_ in STR for f in s_.get("suzgec", [])):
        try:
            ld_ = KM.mumlar("BTC", "1d", 600) if pz == "kripto" else LIDER
            RJ = TK.rejim_serisi(ld_) if ld_ is not None else None
        except Exception as ex: print("rejim alınamadı (rejim süzgeçli strateji bu tur sinyal vermez):", str(ex)[:60])
    ADIM = pd.Timedelta(days=1) if tf == "G" else pd.Timedelta(hours=4)
    KAP = {"kripto": ADIM, "bist": pd.Timedelta(hours=15)}.get(pz, pd.Timedelta(hours=21))   # testteki aynı kapanış zamanı
    CS = TK.capraz_veri() if any(f in TK.CAPRAZ_AD for s_ in STR for f in s_.get("suzgec", [])) else None
    # BAĞLAM süzgeçleri (testteki aynı tanım: teknik_kutuphane.baglam): öncü aynı zaman diliminde, genişlik bütün evrenin son mumlarından
    BGF = {f for s_ in STR for f in s_.get("suzgec", []) if f in TK.BAGLAM_AD}
    LDR = GEN = None; ON = {}
    if BGF & {"S_rg_lehte", "S_rg_ivme"}:
        try: LDR = KM.mumlar("BTC", ARALIK[tf], 600) if pz == "kripto" else LIDER
        except Exception as ex: print("öncü alınamadı (göreceli güç süzgeci kapalı):", str(ex)[:60])
    if "S_genislik_lehte" in BGF:
        for b_ in EV:
            try: ON[b_] = mum(b_)
            except Exception: ON[b_] = None
        try: GEN = TK.genislik_serisi({k_: v_ for k_, v_ in ON.items() if v_ is not None})
        except Exception as ex: print("genişlik hesaplanamadı (süzgeç kapalı):", str(ex)[:60])
    gereken = set(EV) | {str(x["kod"]).split("/")[0] if pz == "kripto" else x["kod"] for x in acik}
    print(pz, tf, "strateji", len(STR), "evren", len(EV), "açık", len(acik), flush=True)
    for b in sorted(gereken):
        d = ON[b] if b in ON else mum(b)
        if d is None or len(d) < 300: continue
        for yon in ((1, -1) if pz == "kripto" else (1,)):
            dd = d if yon > 0 else TK.ayna(d)
            A = TK.atr(*(dd[k].to_numpy(float) for k in ("High", "Low", "Close")))
            for x in [x for x in acik if x["kod"] == tam(b) and x["yon"] == yon]:
                if yonet(x, dd, A, mal): acik.remove(x); kapali.append(x)
            if b not in EV or not STR: continue
            F = TK.ozellikler(dd).iloc[-1].copy(); a_ = A[-1]
            RJb = RJ if RJ is not None else (TK.rejim_serisi(d) if pz == "emtia" else None)   # emtia: varlığın kendi rejimi (testteki gibi)
            for c_ in TK.REJIM: F[c_] = bool(TK.rejim_ekle(d.index[-1:], RJb, ADIM)[c_].iloc[-1]) if RJb is not None else False   # rejim yoksa süzgeç kapalı
            if CS is not None:
                for c_, v_ in TK.capraz_ekle(d.index[-1:], CS, KAP).iloc[-1].items(): F[c_] = bool(v_)
            else:
                for c_ in TK.CAPRAZ_AD: F[c_] = False
            try:
                for c_, v_ in TK.baglam(d, yon, tf, LDR if b != "BTC" else None, GEN).iloc[-1].items(): F[c_] = bool(v_)
            except Exception as ex:
                print("bağlam", b, str(ex)[:60])
                for c_ in TK.BAGLAM_AD: F[c_] = False
            for s in STR:
                if s["yon"] != yon or not F.get(s["tetik"]) or not all(F.get(f) for f in s["suzgec"]): continue
                sid = strateji_id(s); key = f"{b}|{sid}|{d.index[-1]}"
                if key in gor or any(x["kod"] == tam(b) and x["sid"] == sid for x in acik): continue
                ks = TF.CIKIS[s["cikis"]][0]; g_a = float(dd["Close"].iloc[-1]); risk = ks * a_   # giriş sonraki açılış: şimdilik son kapanış (yaklaşık)
                if not (a_ > 0) or risk < 0.002 * g_a or risk > 0.5 * g_a: continue   # testteki aynı geçerlilik koşulu
                gir = g_a if yon > 0 else 1.0 / g_a; stop = (g_a - risk) if yon > 0 else 1.0 / (g_a - risk)
                hd = None if not TF.CIKIS[s["cikis"]][1] else ((g_a + 3 * risk) if yon > 0 else 1.0 / (g_a + 3 * risk))
                gor.add(key)
                acik.append({"id": f"teknik-{pz}-{tf}-{key}", "kod": tam(b), "yon": yon, "sid": sid, "ad": s["ad"], "cikis": s["cikis"],
                             "karar_acilista": s.get("karar"), "giris": gir, "stop": stop, "stop_guncel": stop, "hedef": hd, "risk_yuzde": abs(gir - stop) / gir,
                             "giris_ayna": g_a, "risk_ayna": risk, "giris_mum": str(d.index[-1] + (d.index[-1] - d.index[-2])), "sinyal_mum": str(d.index[-1]),
                             "acilis": simdi.isoformat(timespec="minutes"), "durum": "açık", "R": 0.0})
                print("SİNYAL", tf, b, "UZUN" if yon > 0 else "KISA", s["ad"], flush=True)
    os.makedirs(os.path.join(cikti, "teknik"), exist_ok=True)
    out = {"zaman": simdi.isoformat(timespec="minutes"), "pz": pz, "tf": tf, "acik": acik, "kapali": kapali[-600:], "gorulen": sorted(gor)[-4000:],
           "stratejiler": [{"id": strateji_id(s), "ad": s["ad"], "karar": s.get("karar"), "cikis": s["cikis"]} for s in STR]}
    json.dump(out, open(os.path.join(cikti, "teknik", f"kayit_{pz}_{tf}.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=str)
    print("açık", len(acik), "kapalı", len(kapali))


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "G", sys.argv[3] if len(sys.argv) > 3 else "kripto")
