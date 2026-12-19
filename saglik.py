# -*- coding: utf-8 -*-
"""MODÜL SAĞLIK KARNESİ — sistemi ölçer, yeni analiz eklemez (kullanıcı belgesi: "Intelligence Audit").

Her modül için: geçmiş test kararı ve beklenen sonuç · canlı (sanal) kapanmış işlem sayısı ve ortalaması · test–canlı sapması ·
veri tazeliği. Durumlar:
  canlı veri yok · erken (< 10 kapanmış işlem) · uyumlu · sapma (canlı ortalama testin anlamlı altında: z ≤ −2) ·
  bozuldu (sapma + canlı ortalama eksi + ≥ 20 işlem) · testte kaldı · bayat (veri beklenen sürede güncellenmedi).
Sapma z'si = (canlı ort. − test ort.) / kapanış gününe göre kümelenmiş standart hata (aynı gün kapananlar tek olay); yalnız test ve canlının AYNI birimde (R) ölçüldüğü modüllerde.
EMA–JMA ve klasik stratejiler testte yüzde getiriyle ölçülür: yan yana gösterilir, sapma hesaplanmaz (birim farklı).
FiboAyna strateji adları yazılmaz (yalnız toplu). Kullanım: python saglik.py <cikti>  → saglik/karne.json"""
import datetime as dt
import json
import math
import os
import sys

import numpy as np


def _yas_saat(z, simdi):
    try:
        t = dt.datetime.fromisoformat(str(z).replace("Z", "+00:00"))
        if t.tzinfo is None: t = t.replace(tzinfo=dt.timezone.utc)
        return round((simdi - t).total_seconds() / 3600, 1)
    except Exception:
        return None


def canli_ozet(K):
    """K: [(R, kapanış zamanı)] ya da [R]. Aynı GÜN kapanan işlemler tek piyasa hareketini paylaşır (ör. sert BTC yükselişinde bütün kısa
    pozisyonlar birlikte stop olur) → bağımsız olay = kapanış günü; standart hata günlere göre kümelenmiş."""
    K = [(x if isinstance(x, tuple) else (x, None)) for x in K]
    K = [(float(r), str(t or "")[:10]) for r, t in K if r is not None and np.isfinite(float(r))]
    if not K: return {"n": 0}
    a = np.array([r for r, _ in K]); g = [t for _, t in K]
    out = {"n": len(a), "ort_R": round(float(a.mean()), 3), "kazanma": round(float((a > 0).mean()), 3), "toplam_R": round(float(a.sum()), 2)}
    gun = {}
    for (r, t), i in zip(K, range(len(K))): gun.setdefault(t or f"_{i}", []).append(r - a.mean())
    G = len(gun); out["olay"] = G
    if G >= 2:
        se = math.sqrt(sum(sum(v) ** 2 for v in gun.values()) * G / (G - 1)) / len(a)
        out["se_kume"] = round(se, 4) if se > 0 else None
    return out


def durum(test_karar, test_ort, cz, ayni_birim=True):
    """→ (durum, z). Erken / bozuldu eşikleri bağımsız olay (kapanış günü) sayısıyla."""
    if test_karar not in ("geçti", "ileri test"): return "testte kaldı", None
    n, G = cz.get("n", 0), cz.get("olay", 0)
    if n == 0: return "canlı veri yok", None
    z = None
    if ayni_birim and test_ort is not None and cz.get("se_kume"):
        z = round((cz["ort_R"] - test_ort) / cz["se_kume"], 2)
    if G < 10: return "erken", z
    if z is not None and z <= -2:
        return ("bozuldu" if cz["ort_R"] < 0 and G >= 20 else "sapma"), z
    return "uyumlu", z


TAZELIK = [   # (dosya, ad, en çok saat)
    ("canli/kripto.json", "Kripto anlık fiyatlar", 1), ("vadeli_mum/isaret.json", "Binance vadeli işaret fiyatı (Oracle)", 1),
    ("vadeli_mum/liste.json", "Binance vadeli sözleşme listesi (Oracle)", 3), ("oto/kvmasa_kripto_vadeli.json", "Kripto Vadeli Ekibi defteri", 1.5),
    ("ict/kayit_kripto_G.json", "ICT kripto günlük canlı tarama", 26), ("ict/kayit_kripto_4S.json", "ICT kripto 4 saatlik canlı tarama", 5),
    ("ejma/kayit_kripto_G.json", "EMA–JMA kripto günlük canlı", 26), ("klasik/kayit_kripto.json", "Klasik stratejiler canlı", 26),
    ("teknik/kayit_kripto_G.json", "Teknik fabrika kripto günlük canlı", 26), ("teknik/kayit_kripto_4S.json", "Teknik fabrika kripto 4 saatlik canlı", 5),
    ("degerlendirme/kv_masa.json", "Masa geçmiş testi", 24 * 8), ("degerlendirme/meta_etiket.json", "Meta-etiketleme testi", 24 * 8),
    ("degerlendirme/teknik_fabrika_G.json", "Teknik fabrika araştırması", 24 * 8), ("degerlendirme/ict.json", "ICT kural testleri", 24 * 15),
    # 19.12.2026: FiboAyna BIST defteri 11.12'den beri sessizce güncellenmiyordu (iş "başarılı" bitiyordu) → hisse piyasaları da izlenir (hafta sonu payı 4 gün)
    ("fibo/kayit_kripto.json", "FiboAyna kripto performans defteri", 26), ("fibo/kayit_bist.json", "FiboAyna BIST performans defteri", 24 * 4),
    ("fibo/kayit_abd.json", "FiboAyna ABD performans defteri", 24 * 4), ("fibo/kayit_emtia.json", "FiboAyna emtia performans defteri", 24 * 4),
    ("ict/kayit_bist_G.json", "ICT BIST canlı tarama", 24 * 4), ("ict/kayit_abd_G.json", "ICT ABD canlı tarama", 24 * 4),
    ("klasik/kayit_bist.json", "Klasik stratejiler BIST", 24 * 4), ("klasik/kayit_abd.json", "Klasik stratejiler ABD", 24 * 4),
    ("arsiv/fibo_bist.json", "Performans raporu arşivi", 6),
]


def calistir(cikti):
    import oto_sanal as OS
    def al(yol):   # şifre çözülemezse sifre.acik programı sonlandırır (SystemExit): karne tek dosya yüzünden durmasın
        try: return OS._al(yol)
        except BaseException: return {"kk_sifreli": 1, "_okunamadi": True}
    simdi = dt.datetime.now(dt.timezone.utc); M = []

    # 1) ICT kuralları (kripto): test ort. net R ↔ canlı kayıt R
    I = al("degerlendirme/ict.json") or {}
    for tf in ("G", "4S", "1S"):
        K = al(f"ict/kayit_kripto_{tf}.json") or {}
        for s in I.get("sonuc", []):
            if s.get("pz") != "kripto" or s.get("tf") != tf or s.get("karar") not in ("geçti", "ileri test"): continue
            y = 1 if s["yon"] == "uzun" else -1
            cz = canli_ozet([(x.get("R"), x.get("kapanis")) for x in K.get("kapali", []) if x.get("model") == s["model"] and int(x.get("yon", 1)) == y])
            d, z = durum(s["karar"], s.get("ort_R"), cz)
            M.append({"grup": "Strateji (kripto vadeli kaynağı)", "ad": f"ICT · {s.get('ad', s['model'])} · {tf} · {s['yon']}", "test_karar": s["karar"],
                      "test": {"n": s.get("islem"), "ort_R": s.get("ort_R"), "birim": "R"}, "canli": cz, "acik": sum(1 for x in K.get("acik", []) if x.get("model") == s["model"] and int(x.get("yon", 1)) == y),
                      "durum": d, "z": z})
    # 2) EMA–JMA, büyük coinler, klasik (test yüzde getiri; canlı R → yan yana)
    E = al("degerlendirme/ema_jma.json") or {}
    for s in E.get("sonuc", []):
        if s.get("pz") != "kripto": continue
        k_ = s.get("karar_sik") or s.get("karar")
        if k_ not in ("geçti", "ileri test"): continue
        K = al(f"ejma/kayit_kripto_{s['tf']}.json") or {}
        y = 1 if s["yon"] == "uzun" else -1
        cz = canli_ozet([(x.get("R"), x.get("kapanis")) for x in K.get("kapali", []) if int(x.get("yon", 1)) == y])
        d, z = durum(k_, None, cz, ayni_birim=False)
        M.append({"grup": "Strateji (kripto vadeli kaynağı)", "ad": f"EMA–JMA · {s['tf']} · {s['yon']}", "test_karar": k_,
                  "test": {"n": (s.get("tum") or {}).get("n"), "ort": (s.get("tum") or {}).get("ort"), "birim": "getiri"}, "canli": cz, "durum": d, "z": z})
    J = al("degerlendirme/majors.json") or {}; KM_ = al("ejma/kayit_major_G.json") or {}
    for s in J.get("sonuc", []):
        if s.get("karar") not in ("geçti", "ileri test"): continue
        y = 1 if s.get("yon") == "uzun" else -1
        cz = canli_ozet([(x.get("R"), x.get("kapanis")) for x in KM_.get("kapali", []) if int(x.get("yon", 1)) == y])
        d, z = durum(s["karar"], None, cz, ayni_birim=False)
        M.append({"grup": "Strateji (kripto vadeli kaynağı)", "ad": f"Büyük coinler · {s.get('ad')} · {s.get('tf')} · {s.get('yon')}", "test_karar": s["karar"],
                  "test": {"n": s.get("islem"), "ort": s.get("ort"), "birim": "getiri"}, "canli": cz, "durum": d, "z": z})
    C = al("degerlendirme/klasik6.json") or {}; KK = al("klasik/kayit_kripto.json") or {}
    for s in C.get("sonuc", []):
        if s.get("pz") != "kripto": continue
        k_ = s.get("karar_sik") or s.get("karar")
        if k_ not in ("geçti", "ileri test"): continue
        cz = canli_ozet([(x.get("R"), x.get("kapanis")) for x in KK.get("kapali", []) if x.get("strateji") == s.get("strateji")])
        d, z = durum(k_, None, cz, ayni_birim=False)
        M.append({"grup": "Strateji (kripto vadeli kaynağı)", "ad": f"Klasik · {s.get('ad') or s.get('strateji')} · {s['tf']} · {s['yon']}", "test_karar": k_,
                  "test": {"n": (s.get("tum") or {}).get("n"), "ort": (s.get("tum") or {}).get("ort"), "birim": "getiri"}, "canli": cz, "durum": d, "z": z})
    # 3) Teknik fabrika (5 pazar): test görülmemiş dönem R ↔ canlı R (strateji kimliğine göre)
    import teknik_fabrika as TF, teknik_canli as TC
    for pz, tfs in (("kripto", ("G", "4S")), ("bist", ("G",)), ("abd", ("G",)), ("emtia", ("G",))):
        for tf in tfs:
            T = al(f"degerlendirme/{TF.dosya(pz, tf)}") or {}; K = al(f"teknik/kayit_{pz}_{tf}.json") or {}
            for s in (T.get("gecen") or []) + (T.get("ileri") or []):
                sid = TC.strateji_id(s)
                cz = canli_ozet([(x.get("R"), x.get("kapanis")) for x in K.get("kapali", []) if x.get("sid") == sid])
                d, z = durum(s.get("karar"), s.get("sinama"), cz)
                M.append({"grup": "Strateji (teknik fabrika)", "ad": f"{pz} {tf} · {'UZUN' if s['yon'] > 0 else 'KISA'} · {s.get('ad')}", "test_karar": s.get("karar"),
                          "test": {"n": s.get("sinama_n"), "ort_R": s.get("sinama"), "birim": "R", "dsr": s.get("dsr")}, "canli": cz, "durum": d, "z": z})
    # 4) FiboAyna (toplu; strateji adı yok)
    try:
        F = al("fibo/kayit_kripto.json") or {}
        if F.get("kk_sifreli"): raise ValueError("şifreli")
        cz = canli_ozet([(x.get("R"), x.get("sonuc_tarih")) for x in F.get("kapali", [])])
        M.append({"grup": "Strateji (kripto vadeli kaynağı)", "ad": "FiboAyna stratejileri (toplu)", "test_karar": "geçti", "test": {"birim": "R"},
                  "canli": cz, "durum": durum("geçti", None, cz, ayni_birim=False)[0], "z": None})
    except BaseException:
        M.append({"grup": "Strateji (kripto vadeli kaynağı)", "ad": "FiboAyna stratejileri (toplu)", "durum": "okunamadı (şifre)", "canli": {"n": 0}})

    # 5) Masa, öğrenen katmanlar, karşı-olgu
    out = {"zaman": simdi.isoformat(timespec="minutes"), "moduller": M}
    try:
        S = al("oto/kvmasa_kripto_vadeli.json") or {}
        if S.get("kk_sifreli"): raise ValueError("şifreli")
        import kv_masa as KM
        hz, eksik = KM.binance_hazir(al)
        kp = S.get("kapali") or []
        gecerli = [p for p in kp if str(p.get("yol") or "").startswith("strateji") and not p.get("gecersiz")]
        out["masa"] = {"ozet": {k: (S.get("ozet") or {}).get(k) for k in ("ozkaynak", "getiri", "kapanan", "ort_R", "en_buyuk_dusus", "kazanma")},
                       "strateji_yolu": canli_ozet([(p.get("R"), p.get("kapanis")) for p in gecerli]), "acik": len(S.get("acik") or []),
                       "golge": canli_ozet([(p.get("R"), p.get("kapanis")) for p in (S.get("golge") or {}).get("kapali", [])]),
                       "karsi_olgu": S.get("karsi_olgu_ozet"), "akibet": S.get("akibet_ozet"), "sirali_test": S.get("sprt"), "binance_kapilari": {"hazir": hz, "eksik": eksik}, "sok": S.get("sok"),
                       "yas_saat": _yas_saat(S.get("zaman"), simdi)}
    except BaseException as ex:
        out["masa"] = {"hata": f"masa defteri okunamadı ({type(ex).__name__})"}
    T = al("degerlendirme/kv_masa.json") or {}; ME = al("degerlendirme/meta_etiket.json") or {}
    ict_og = [s for s in I.get("sonuc", []) if s.get("pz") == "kripto" and (s.get("ogrenen") or {}).get("karar")]
    out["ogrenen"] = [
        {"ad": "Masa puanı öğrenen katmanı (100 puan adayları)", "karar": (T.get("ogrenen") or {}).get("karar"), "t": (T.get("ogrenen") or {}).get("tabana_fark_t"),
         "not": "aday havuzu ekside; puanlar sonucu taşımıyor"},
        {"ad": "Meta-etiketleme (testi geçen ICT sinyallerini süzer)", "karar": ME.get("karar"), "t": ME.get("tabana_fark_t"),
         "fark_R": (ME.get("ikinci_yari") or {}).get("fark_R"), "havuz_n": (ME.get("havuz") or {}).get("n")},
        {"ad": "ICT kural başına süzgeçler (kripto)", "karar": f"{sum(1 for s in ict_og if s['ogrenen']['karar'] == 'geçti')}/{len(ict_og)} geçti",
         "canlida_acik": sum(1 for s in ict_og if ((s.get('ogrenen') or {}).get('canli') or {}).get('acik'))}]
    # 6) veri tazeliği
    tz = []
    for yol, ad, maks in TAZELIK:
        d_ = al(yol); z_ = (d_ or {}).get("zaman") if isinstance(d_, dict) else None
        if isinstance(d_, dict) and d_.get("kk_sifreli"): z_ = None; yas = "şifreli"
        else: yas = _yas_saat(z_, simdi)
        tz.append({"ad": ad, "dosya": yol, "yas_saat": yas, "maks_saat": maks,
                   "durum": "yok" if d_ is None else ("bilinmiyor" if not isinstance(yas, (int, float)) else ("taze" if yas <= maks else "bayat"))})
    out["tazelik"] = tz
    KL = al("degerlendirme/kriz_lab.json") or {}
    if KL.get("temel"): out["kriz_lab"] = {"temel": KL["temel"], "yorum": KL.get("yorum"), "zaman": KL.get("zaman"),
                                           "kriz_en_kotu": sorted(KL.get("kriz") or [], key=lambda k: k.get("sonuc_usd") if k.get("sonuc_usd") is not None else 0)[:3]}
    YG = al("yapisal/golge.json") or {}; YT = (al("degerlendirme/yapisal.json") or {}).get("sonuc") or {}
    if YG.get("ozet") is not None or YT:   # yapısal faktörler: test ↔ canlı gölge (haftalık)
        out["yapisal"] = {"canli": YG.get("ozet") or {}, "zaman": YG.get("zaman"),
                          "test": {k: {"karar": v.get("karar"), "t": (v.get("net") or {}).get("t"), "ort_hafta": (v.get("net") or {}).get("ort_hafta"),
                                       "sharpe": (v.get("net") or {}).get("sharpe_yil")} for k, v in YT.items() if isinstance(v, dict)}}
    sy = {}
    for m in M: sy[m["durum"]] = sy.get(m["durum"], 0) + 1
    out["sayim"] = sy; out["bayat"] = [t["ad"] for t in tz if t["durum"] == "bayat"]
    os.makedirs(os.path.join(cikti, "saglik"), exist_ok=True)
    json.dump(out, open(os.path.join(cikti, "saglik", "karne.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    print("sağlık karnesi:", sy, "bayat:", out["bayat"])


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
