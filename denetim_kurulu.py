# -*- coding: utf-8 -*-
"""DENETİM KURULU — bütün ekiplerin ve fabrikaların performans denetimi; günlük · haftalık · aylık · yıllık kendini günceller.

Kurul önceden yazılmış kurallarla çalışır (sonuçlara bakıp sonradan değiştirilmez) ve kararlarını kendisi uygular; kullanıcı onayı
beklemez. TEK İSTİSNA: FiboAyna (oto/fibo_*, oto/fibomodel_*, FiboAyna paketi, çizim / sinyal kuralları) yalnız İZLENİR; kurul
FiboAyna'ya hiçbir ayar yazmaz, hiçbir iş tetiklemez (FIBO_KORUMA aşağıda; testi tests/ içinde).

GÜNLÜK  (her akşam) veri ve hesap denetimi
  • defter tutarlılığı: nakit = başlangıç + Σ kapanan kâr − Σ açık tutar (kısmi kâr alınmamış hesaplarda), eğrinin son noktası = özkaynak,
    hesabın para birimi (BIST/karma TL, ABD/emtia USD, kripto USDT)
  • veri tazeliği: fırsat, model portföy, FiboAyna (yalnız okunur), canlı fiyat, plan dosyalarının yaşı
  • iş akışları: son 24 saatte başarısız çalışan GitHub iş akışları
  • canlı ↔ beklenen: gerçeklik denetçisinin "sapıyor" dediği stratejiler
HAFTALIK (pazar akşamı) ekip ekip teşhis ve tartışma — her oto hesap (≥ 8 kapanan işlem, son 90 gün):
  giriş   kazanma < %30 ve zararların %60'ı ≥ 0,8R            → "giriş zayıf"
  çıkış   1. hedefi gören işlemlerin ≥ %40'ı başabaşta / eksi kapanmış → "kâr geri veriliyor" (yalnız rapor: çıkış kuralı strateji mantığıdır)
  maliyet vadelide fonlama + komisyon kârın ≥ %30'u             → "maliyet yüksek"
  rejim   hesap getirisi aynı dönemde endeksin 10 puandan fazla altında → "piyasa rejimine uymuyor"
  KARAR (otomatik): "giriş zayıf" ya da "rejim" VE ort. R < 0 → hesap 14 gün TEMKİNLİ (yalnız 75+ puanlı sinyaller);
                    ≥ 15 işlemde ort. R < −0,25 ve t ≤ −1,5 → 14 gün ASKIDA. Strateji yöneticisi (strateji_yoneticisi.py) bu ayarı okur;
                    yalnız daha temkinli yöne uygular (kurul hiçbir hesabı yöneticinin kararından daha serbest yapamaz).
AYLIK   (ayın 1'i) lig tablosu (her piyasada ekiplerin getirisi / düşüşü / endekse fark), fabrikaların son çalışması (35 günden eskiyse
        kendiliğinden yeniden çalıştırılır: firsat_fabrika, strateji_havuzu, uzman_egitim — FiboAyna fabrikası hariç), "yeni ekip gerekli mi"
        (bir piyasada 90 günde hiçbir ekip endeksi geçemiyorsa önerilir)
YILLIK  (1 Ocak) emeklilik (≥ 30 işlemde ort. R < 0, t ≤ −2 → 90 gün ASKIDA), bir sonraki yıl için risk bütçesi önerisi
        (canlı getiri / düşüş oranına göre; bütçeler sanal ve kullanıcının — öneri raporda kalır)
ÖZ KARNE: kurulun her otomatik kararı kaydedilir; 30 gün sonra hesabın karar sonrası getirisi karar öncesiyle karşılaştırılır (isabet oranı).

Çıktı: denetim_kurulu/{gunluk,haftalik,aylik,yillik,ayar,karne,ozet}.json
Kullanım: python denetim_kurulu.py <cikti> [gunluk|haftalik|aylik|yillik|hepsi]   (seviye verilmezse tarihten: günlük her gün,
          haftalık pazar, aylık ayın 1'i, yıllık 1 Ocak)"""
import datetime as dt
import json
import math
import os
import sys

import requests

import plan as PL

TSI = dt.timezone(dt.timedelta(hours=3))
REPO = "erhankatkay-glitch/bist-rapor"
FIBO_KORUMA = ("fibo", "fibomodel")          # bu kaynaklara kurul ayar yazmaz, iş tetiklemez
FABRIKA = ("firsat_fabrika.yml", "strateji_havuzu.yml", "uzman_egitim.yml")   # fibo_fabrika bilerek yok
PARA_BEK = {"bist": "TL", "karma": "TL", "abd": "USD", "emtia": "USD", "kripto": "USDT", "kripto_spot": "USDT", "kripto_vadeli": "USDT"}
SEV = {"kritik": 0, "uyarı": 1, "bilgi": 2}


def _yz(x):
    return "–" if x is None else ("+" if x >= 0 else "−") + "%" + f"{abs(x) * 100:.1f}".replace(".", ",")


def fibo_mu(ad): return ad.split("_")[0] in FIBO_KORUMA


def _t(s):
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


def _istat(R):
    R = [r for r in R if r is not None]
    if len(R) < 2: return len(R), (R[0] if R else None), None
    m = sum(R) / len(R); s = math.sqrt(sum((r - m) ** 2 for r in R) / (len(R) - 1))
    return len(R), m, (m / (s / math.sqrt(len(R))) if s > 0 else None)


def hesaplar():
    YK = (PL.al("yonetim/kararlar.json") or {}).get("hesaplar") or {}
    H = {}
    for f in PL.dosyalar("*.json"):
        S = PL.al(f"oto/{f}")
        if isinstance(S, dict) and S.get("ozet"): H[f[:-5]] = (S, PL.hesap_ozet(f[:-5], S, YK))
    return H, YK


def _r(v):
    try: return f"{float(v):+.2f}R".replace(".", ",")
    except (TypeError, ValueError): return "–"


def bulgu(seviye, alan, baslik, aciklama, hesap=None):
    return {"seviye": seviye, "alan": alan, "baslik": baslik, "aciklama": aciklama, **({"hesap": hesap} if hesap else {})}


# ------------------------------------------------------------------ günlük

def gunluk(H, simdi):
    B = []; n_kontrol = 0
    for ad, (S, h) in H.items():
        n_kontrol += 3
        bas = S.get("baslangic") or 0; acik = S.get("acik") or []; kap = S.get("kapali") or []
        if PARA_BEK.get(h["pz"]) and S.get("para") and S["para"] != PARA_BEK[h["pz"]] and h["kaynak"] not in ("firsat", "bolge", "ict", "ejmaG", "ejma4S", "fibo"):
            B.append(bulgu("uyarı", "hesap", f"{h['etiket']}: para birimi {S['para']}", f"beklenen {PARA_BEK[h['pz']]}; hesap bir sonraki turda yeniden kurulur", ad))
        kismi = any((p.get("kalan") or 1) < 1 or p.get("h1") or p.get("kar_alinan") for p in acik) or any(p.get("kar_alinan") for p in kap)
        if bas and "nakit" in S and not kismi:
            # masa (kv_masa) kısmi kapanışta marjinin o payını ve realize kârı nakde katar: açık pozisyon için tutar × kalan − realize
            bek = bas + sum(p.get("kar") or 0 for p in kap) - sum((p.get("tutar") or 0) * (p.get("kalan", 1.0) if "realize" in p else 1.0) - (p.get("realize") or 0) for p in acik)
            fark = S["nakit"] - bek
            if abs(fark) > max(0.01 * bas, 1):
                B.append(bulgu("kritik", "defter", f"{h['etiket']}: nakit tutmuyor", f"defterde {S['nakit']:.2f}, işlemlerden hesaplanan {bek:.2f} (fark {fark:+.2f})", ad))
        eg = S.get("egri") or []; oz = (S.get("ozet") or {}).get("ozkaynak")
        if eg and oz and abs(eg[-1][1] - oz) > max(0.005 * (bas or 1), 1):
            B.append(bulgu("uyarı", "defter", f"{h['etiket']}: eğri ≠ özkaynak", f"eğri {eg[-1][1]:.2f}, özkaynak {oz:.2f}", ad))
        z = _t(S.get("zaman"))
        # bölge hesapları günde bir (FiboAyna taraması sonrası radar) yazılır; arada yalnız canlı stop / hedef olunca güncellenir
        es = (30 if simdi.astimezone(TSI).weekday() < 5 else 80) if "bolge" in ad else 6
        if z and (simdi - z).total_seconds() > es * 3600:
            B.append(bulgu("uyarı", "veri", f"{h['etiket']}: hesap {int((simdi - z).total_seconds() // 3600)} saattir güncellenmedi", "oto_sanal işi kontrol edilmeli", ad))
    # veri tazeliği (FiboAyna dosyası yalnız okunur)
    hafta_ici = simdi.astimezone(TSI).weekday() < 5
    for yol, saat, ad_ in [("plan/bist.json", 2, "Plan"), ("yonetim/kararlar.json", 30, "Yönetici kararları")] + \
            [(f"canli/{p}.json", 24 if hafta_ici else 80, f"Canlı fiyat {p}") for p in ("bist", "abd", "emtia", "kripto")] + \
            [(f"model/gunluk_{p}.json", 50 if hafta_ici or p == "kripto" else 90, f"Günlük model {p}") for p in ("bist", "abd", "emtia", "kripto")] + \
            [(f"fibo/{p}.json", 50 if hafta_ici or p == "kripto" else 90, f"FiboAyna tarama {p} (yalnız izlenir)") for p in ("bist", "abd", "emtia", "kripto")]:
        n_kontrol += 1
        D = PL.al(yol); z = _t((D or {}).get("zaman")) if isinstance(D, dict) else None
        if z is None: B.append(bulgu("uyarı", "veri", f"{ad_}: dosya okunamadı", yol)); continue
        yas = (simdi - z).total_seconds() / 3600
        if yas > saat: B.append(bulgu("uyarı" if yas < 3 * saat else "kritik", "veri", f"{ad_}: {yas:.0f} saatlik", f"{yol} beklenen en çok {saat} saat"))
    # iş akışları
    try:
        tk = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        r = requests.get(f"https://api.github.com/repos/{REPO}/actions/runs", params={"status": "failure", "per_page": 50,
                         "created": ">" + (simdi - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")},
                         headers={"Authorization": f"Bearer {tk}"} if tk else {}, timeout=30).json()
        ad_say = {}
        for x in r.get("workflow_runs") or []: ad_say[x["name"]] = ad_say.get(x["name"], 0) + 1
        # sonradan düzelmiş iş akışı (en son çalışması başarılı) bulgu değildir
        son = requests.get(f"https://api.github.com/repos/{REPO}/actions/runs", params={"per_page": 100, "status": "completed"},
                           headers={"Authorization": f"Bearer {tk}"} if tk else {}, timeout=30).json()
        enson = {}
        for x in son.get("workflow_runs") or []: enson.setdefault(x["name"], x.get("conclusion"))
        ad_say = {a: n for a, n in ad_say.items() if enson.get(a) != "success"}
        n_kontrol += 1
        for a, n in sorted(ad_say.items(), key=lambda x: -x[1]):
            B.append(bulgu("kritik" if n >= 3 else "uyarı", "iş akışı", f"{a}: son 24 saatte {n} başarısız çalışma", "GitHub Actions günlüğü"))
    except Exception as ex:
        B.append(bulgu("bilgi", "iş akışı", "iş akışı durumu okunamadı", str(ex)[:120]))
    G = PL.al("gerceklik/rapor.json") or {}
    for x in G.get("firsat") or []:
        if x.get("karar") == "sapıyor":
            B.append(bulgu("uyarı", "canlı ↔ test", f"Fırsat · {PL.HESAP_AD.get(x.get('pz'), x.get('pz'))} · {x.get('kurulum')}: canlı testten sapıyor",
                           f"geçmiş testte işlem başı {_r(x.get('beklenen_R'))}, canlıda {_r(x.get('canli_R'))} ({x.get('canli_n')} işlem): canlı sonuç testin belirgin altında, yönetici yeni sinyallerini almıyor"))
    for x in G.get("fibo") or []:
        if x.get("karar") == "sapıyor":
            B.append(bulgu("bilgi", "canlı ↔ test", f"FiboAyna · {PL.HESAP_AD.get(x.get('pz'), x.get('pz'))} · {x.get('ad')}: sapıyor (yalnız bilgi)",
                           "FiboAyna'ya kurul dokunmaz"))
    B.sort(key=lambda b: SEV.get(b["seviye"], 9))
    return {"zaman": simdi.isoformat(timespec="minutes"), "kontrol": n_kontrol, "bulgular": B,
            "ozet": f"{n_kontrol} kontrol · {sum(b['seviye'] == 'kritik' for b in B)} kritik · {sum(b['seviye'] == 'uyarı' for b in B)} uyarı"}


# ------------------------------------------------------------------ haftalık

def teshis(S, h, simdi, gun=90):
    K = [p for p in S.get("kapali") or [] if (_t(p.get("kapanis")) or simdi) >= simdi - dt.timedelta(days=gun)]
    R = [p.get("R") for p in K if p.get("R") is not None]
    n, m, t = _istat(R)
    out = {"hesap": h["ad"], "ekip": h["etiket"], "n": n, "ort_R": None if m is None else round(m, 3), "t": None if t is None else round(t, 2),
           "kazanma": round(sum(1 for r in R if r > 0) / n, 3) if n else None, "getiri": h["getiri"], "endeks_getiri": h["endeks_getiri"], "tani": [], "tartisma": []}
    if n < 8:
        out["tartisma"].append(f"Az veri: {n} kapanan işlem (en az 8 gerekir); karar yok, izlemede.")
        return out
    zarar = [r for r in R if r <= 0]
    if out["kazanma"] < 0.30 and zarar and sum(1 for r in zarar if r <= -0.8) / len(zarar) >= 0.6:
        out["tani"].append("giriş"); out["tartisma"].append(f"Giriş: kazanma %{out['kazanma'] * 100:.0f}, zararların çoğu tam stop (−1R): sinyaller erken / yanlış yönde.")
    h1 = [p for p in K if (p.get("asama") or 0) >= 1 or p.get("h1")]
    if len(h1) >= 5 and sum(1 for p in h1 if (p.get("R") or 0) <= 0.05) / len(h1) >= 0.4:
        out["tani"].append("çıkış"); out["tartisma"].append(f"Çıkış: 1. hedefi gören {len(h1)} işlemin %{sum(1 for p in h1 if (p.get('R') or 0) <= 0.05) / len(h1) * 100:.0f}'i başabaşta ya da eksi kapandı: kâr geri veriliyor (çıkış kuralı strateji mantığıdır, yalnız rapor).")
    fon = sum(abs(p.get("fonlama") or 0) for p in K); kar = sum(abs(p.get("kar") or 0) for p in K)
    if h["hesap"].endswith("vadeli") and kar and fon / kar >= 0.3:
        out["tani"].append("maliyet"); out["tartisma"].append(f"Maliyet: fonlama kârın %{fon / kar * 100:.0f}'i: uzun süren vadeli pozisyonlar pahalı.")
    if h["getiri"] is not None and h["endeks_getiri"] is not None and h["getiri"] - h["endeks_getiri"] < -0.10 and not h["hesap"].endswith("vadeli"):
        out["tani"].append("rejim"); out["tartisma"].append(f"Rejim: hesap {h['getiri'] * 100:+.1f}%, {h['endeks']} {h['endeks_getiri'] * 100:+.1f}%: piyasanın gidişine uymuyor.")
    if not out["tani"]: out["tartisma"].append(f"Sağlıklı: {n} işlemde ort. {m:+.2f}R, kazanma %{out['kazanma'] * 100:.0f}.")
    return out


def haftalik(H, simdi, ayar, karne):
    E = []; yeni = []
    for ad, (S, h) in sorted(H.items()):
        if h["kaynak"] in ("model", "havuz"): continue         # liste portföyleri işlem R'si üretmez; ayda lig tablosunda
        T = teshis(S, h, simdi); T["fibo"] = fibo_mu(ad)
        karar = None
        if not T["fibo"] and T["n"] >= 15 and T["ort_R"] is not None and T["ort_R"] < -0.25 and T["t"] is not None and T["t"] <= -1.5:
            karar = ("askıda", f"{T['n']} işlemde ort. {T['ort_R']:+.2f}R (t {T['t']:.1f})")
        elif not T["fibo"] and T["n"] >= 8 and (T["ort_R"] or 0) < 0 and ({"giriş", "rejim"} & set(T["tani"])):
            karar = ("temkinli", " + ".join(t for t in T["tani"] if t in ("giriş", "rejim")) + f" sorunu, ort. {T['ort_R']:+.2f}R")
        if T["fibo"]: T["tartisma"].append("FiboAyna: kurul yalnız izler, ayar yazmaz.")
        if karar:
            T["karar"] = {"durum": karar[0], "neden": karar[1]}
            o = ayar.get(ad)
            if not o or o.get("durum") != karar[0] or (_t(o.get("bitis")) or simdi) <= simdi:
                ayar[ad] = {"durum": karar[0], "neden": "Denetim kurulu: " + karar[1], "tarih": simdi.isoformat(timespec="minutes"),
                            "bitis": (simdi + dt.timedelta(days=14)).isoformat(timespec="minutes"), "seviye": "haftalık"}
                karne.append({"hesap": ad, "karar": karar[0], "neden": karar[1], "tarih": simdi.isoformat(timespec="minutes"),
                              "ozk0": h["deger"], "endeks0": h["endeks_getiri"], "getiri0": h["getiri"]})
                yeni.append(ad)
        E.append(T)
    E.sort(key=lambda x: (x.get("karar") is None, -(x["n"] or 0)))
    return {"zaman": simdi.isoformat(timespec="minutes"), "ekipler": E, "yeni_karar": yeni,
            "ozet": f"{len(E)} ekip incelendi · {sum(1 for x in E if x['tani'])} teşhis · {len(yeni)} yeni otomatik karar"}


# ------------------------------------------------------------------ aylık / yıllık

def _son_basarili(wf):
    tk = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    r = requests.get(f"https://api.github.com/repos/{REPO}/actions/workflows/{wf}/runs", params={"status": "success", "per_page": 1},
                     headers={"Authorization": f"Bearer {tk}"} if tk else {}, timeout=30).json()
    x = (r.get("workflow_runs") or [None])[0]
    return _t(x["created_at"]) if x else None


def aylik(H, simdi, tetikle=True):
    lig = {}
    for ad, (S, h) in H.items():
        pz = "kripto" if h["pz"].startswith("kripto") else ("bist" if h["pz"] == "karma" else h["pz"])
        eg = [v for _, v in S.get("egri") or []]; tepe = max(eg) if eg else None
        dd = min((v / max(eg[:i + 1]) - 1 for i, v in enumerate(eg)), default=0) if eg else None
        lig.setdefault(pz, []).append({"hesap": ad, "ekip": h["etiket"], "getiri": h["getiri"], "dusus": None if dd is None else round(dd, 4),
                                       "endekse_fark": None if h["getiri"] is None or h["endeks_getiri"] is None else round(h["getiri"] - h["endeks_getiri"], 4),
                                       "oran": round(h["getiri"] / abs(dd), 2) if h["getiri"] is not None and dd else None, "fibo": fibo_mu(ad)})
    oneri = []
    for pz, L in lig.items():
        L.sort(key=lambda x: -(x["oran"] if x["oran"] is not None else (x["getiri"] or 0) * 100))
        F = [x for x in L if not x["fibo"] and x["endekse_fark"] is not None]
        if len(F) >= 3 and all(x["endekse_fark"] < -0.05 for x in F):
            oneri.append(bulgu("uyarı", "ekip", f"{PL.HESAP_AD.get(pz, pz)}: hiçbir ekip endeksi geçemiyor",
                               "Yeni ekip önerisi: endeks takip + rejim filtresi ekibi (piyasa 200 günlük ortalamanın altındayken nakit) araştırılmalı"))
    fab = []
    for wf in FABRIKA:
        try:
            z = _son_basarili(wf); yas = (simdi - z).days if z else None
            d = {"is": wf, "son_basarili": z.isoformat(timespec="minutes") if z else None, "gun": yas, "tetiklendi": False}
            if (yas is None or yas > 35) and tetikle and (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
                tk = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
                r = requests.post(f"https://api.github.com/repos/{REPO}/actions/workflows/{wf}/dispatches", json={"ref": "main"},
                                  headers={"Authorization": f"Bearer {tk}", "Accept": "application/vnd.github+json"}, timeout=30)
                d["tetiklendi"] = r.status_code == 204
            fab.append(d)
        except Exception as ex:
            fab.append({"is": wf, "hata": str(ex)[:100]})
    return {"zaman": simdi.isoformat(timespec="minutes"), "lig": lig, "fabrikalar": fab, "oneriler": oneri,
            "ozet": f"{sum(len(v) for v in lig.values())} hesap lig tablosunda · {sum(1 for f in fab if f.get('tetiklendi'))} fabrika yeniden çalıştırıldı · {len(oneri)} öneri"}


def yillik(H, simdi, ayar, karne):
    emekli, butce = [], {}
    for ad, (S, h) in H.items():
        if fibo_mu(ad) or h["kaynak"] in ("model", "havuz"): continue
        K = [p for p in S.get("kapali") or [] if (_t(p.get("kapanis")) or simdi) >= simdi - dt.timedelta(days=365)]
        n, m, t = _istat([p.get("R") for p in K])
        if n >= 30 and m is not None and m < 0 and t is not None and t <= -2:
            ayar[ad] = {"durum": "askıda", "neden": f"Denetim kurulu (yıllık emeklilik): {n} işlemde ort. {m:+.2f}R (t {t:.1f})",
                        "tarih": simdi.isoformat(timespec="minutes"), "bitis": (simdi + dt.timedelta(days=90)).isoformat(timespec="minutes"), "seviye": "yıllık"}
            karne.append({"hesap": ad, "karar": "askıda", "neden": "yıllık emeklilik", "tarih": simdi.isoformat(timespec="minutes"), "ozk0": h["deger"], "getiri0": h["getiri"]})
            emekli.append(ad)
        eg = [v for _, v in S.get("egri") or []]
        dd = min((v / max(eg[:i + 1]) - 1 for i, v in enumerate(eg)), default=0) if eg else 0
        if h["getiri"] is not None and h["getiri"] > 0: butce.setdefault(h["para"], {})[ad] = h["getiri"] / max(abs(dd), 0.05)
    for p, B in butce.items():
        top = sum(B.values()) or 1; butce[p] = {k: round(v / top, 3) for k, v in sorted(B.items(), key=lambda x: -x[1])}
    return {"zaman": simdi.isoformat(timespec="minutes"), "emekli": emekli, "butce_onerisi": butce,
            "ozet": f"{len(emekli)} strateji emekliye ayrıldı (90 gün askı) · risk bütçesi önerisi {sum(len(v) for v in butce.values())} hesap"}


def oz_karne(karne, H, simdi):
    """Kurulun kararları işe yaradı mı: karardan ≥ 30 gün sonra hesabın getirisi karar anındakinden iyi mi (endekse göre)."""
    for k in karne:
        if k.get("sonuc") or (_t(k["tarih"]) or simdi) > simdi - dt.timedelta(days=30): continue
        h = (H.get(k["hesap"]) or (None, None))[1]
        if not h or h["getiri"] is None or k.get("getiri0") is None: continue
        fark = h["getiri"] - k["getiri0"]; ef = (h["endeks_getiri"] or 0) - (k.get("endeks0") or 0)
        # temkinli / askıda doğruysa: karar sonrası hesap endeksten kötü gitmemeli (koruma işe yaradı)
        k["sonuc"] = {"tarih": simdi.isoformat(timespec="minutes"), "getiri_farki": round(fark, 4), "endeks_farki": round(ef, 4), "isabet": fark >= ef - 0.01}
    S = [k for k in karne if k.get("sonuc")]
    return {"karar": len(karne), "olculen": len(S), "isabet": round(sum(k["sonuc"]["isabet"] for k in S) / len(S), 3) if S else None}


def telegram(cikti, sonuc, simdi):
    """Haftalık / aylık / yıllık rapor kartı (sessiz). Günlük bulgular gün sonu özetinde (plan_tg) gösterilir."""
    if not ({"haftalik", "aylik", "yillik"} & set(sonuc)): return
    import kart as K, tg
    B = []; AD = {"haftalik": "haftalık", "aylik": "aylık", "yillik": "yıllık"}
    if "haftalik" in sonuc:
        E = sonuc["haftalik"]["ekipler"]
        sat = [{"sol": e["ekip"], "sag": (e.get("karar") or {}).get("durum") or (", ".join(e["tani"]) or "sağlıklı"), "nokta": K.C["kirmizi"] if e.get("karar") else K.C["altin"] if e["tani"] else K.C["yesil"],
                "alt": " ".join(e["tartisma"])[:200]} for e in E if e.get("karar") or e["tani"]][:8]
        az = sum(1 for e in E if e["n"] < 8)
        sat.append({"sol": f"{len(E)} ekip incelendi", "sag": f"{az} az veri", "nokta": K.C["silik"], "alt": "en az 8 kapanan işlemi olmayan ekipte karar verilmez"})
        B.append({"baslik": "HAFTALIK · EKİP TEŞHİSİ", "satirlar": sat})
    if "aylik" in sonuc:
        A = sonuc["aylik"]; sat = []
        for pz, L in A["lig"].items():
            if L: sat.append({"sol": f"{PL.HESAP_AD.get(pz, pz)} lideri: {L[0]['ekip']}", "sag": _yz(L[0]['getiri']), "nokta": K.C["altin"],
                              "alt": f"sonuncu: {L[-1]['ekip']} {_yz(L[-1]['getiri'])}"})
        for f in A["fabrikalar"]:
            sat.append({"sol": f"Fabrika · {f['is'].replace('.yml', '')}", "sag": "yeniden çalıştırıldı" if f.get("tetiklendi") else (f"{f.get('gun')} gün önce" if f.get("gun") is not None else "–"), "nokta": K.C["silik"]})
        for o in A["oneriler"]: sat.append({"sol": o["baslik"], "nokta": K.C["kirmizi"], "alt": o["aciklama"]})
        B.append({"baslik": "AYLIK · LİG VE FABRİKALAR", "satirlar": sat})
    if "yillik" in sonuc:
        Y = sonuc["yillik"]; H_ET = {x["hesap"]: x["ekip"] for L in ((sonuc.get("aylik") or {}).get("lig") or {}).values() for x in L}
        B.append({"baslik": "YILLIK · EMEKLİLİK VE BÜTÇE", "satirlar": [{"sol": f"{len(Y['emekli'])} strateji emekliye ayrıldı", "alt": ", ".join(Y["emekli"]) or "yok", "nokta": K.C["altin"]}]
                  + [{"sol": f"Risk bütçesi önerisi · {p}", "alt": " · ".join(f"{(H_ET.get(k) or k)} %{v * 100:.0f}" for k, v in list(Bd.items())[:6]), "nokta": K.C["silik"]} for p, Bd in Y["butce_onerisi"].items()]})
    os.makedirs(os.path.join(cikti, "denetim_kurulu"), exist_ok=True); yol = os.path.join(cikti, "dk_kart.png")
    ad = " + ".join(AD[x] for x in ("haftalik", "aylik", "yillik") if x in sonuc)
    K.bildirim_karti(f"DENETİM KURULU  ·  {simdi.astimezone(TSI):%d.%m}", "Denetim kurulu raporu", ad.capitalize(), B, yol,
                     not_="Kurul kararlarını kendisi uygular (süreli temkinli / askıda). FiboAyna yalnız izlenir, ayar yazılmaz.")
    b = tg.Bot("plan")
    b.foto(yol, f"🏛️ <b>Denetim kurulu</b> · {ad}", f"denetim_kurulu_{simdi:%Y%m%d}", 24 * 31, sesli=False,
           dugme={"inline_keyboard": [[{"text": "📋 Plan ve denetim", "url": tg.UYG + "#plan"}]]})
    b.kaydet()


def calistir(cikti, seviye=None, simdi=None):
    simdi = simdi or dt.datetime.now(dt.timezone.utc); yerel = simdi.astimezone(TSI)
    sv = {"gunluk"} if seviye is None else ({"gunluk", "haftalik", "aylik", "yillik"} if seviye == "hepsi" else {seviye})
    if seviye is None:
        if yerel.weekday() == 6: sv.add("haftalik")
        if yerel.day == 1: sv.add("aylik")
        if yerel.month == 1 and yerel.day == 1: sv.add("yillik")
    H, _ = hesaplar()
    ayar = {k: v for k, v in ((PL.al("denetim_kurulu/ayar.json") or {}).get("hesaplar") or {}).items()
            if (_t(v.get("bitis")) or simdi) > simdi and not fibo_mu(k)}
    karne = (PL.al("denetim_kurulu/karne.json") or {}).get("kararlar") or []
    os.makedirs(os.path.join(cikti, "denetim_kurulu"), exist_ok=True)
    yaz = lambda ad, o: json.dump(o, open(os.path.join(cikti, "denetim_kurulu", ad + ".json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    oz = PL.al("denetim_kurulu/ozet.json") or {}; sonuc = {}
    for s, fn in (("gunluk", lambda: gunluk(H, simdi)), ("haftalik", lambda: haftalik(H, simdi, ayar, karne)),
                  ("aylik", lambda: aylik(H, simdi)), ("yillik", lambda: yillik(H, simdi, ayar, karne))):
        if s not in sv: continue
        R = fn(); yaz(s, R); sonuc[s] = R; oz[s] = {"zaman": R["zaman"], "ozet": R["ozet"]}; print(s, "·", R["ozet"])
    ayar = {k: v for k, v in ayar.items() if not fibo_mu(k)}       # FiboAyna koruması: son kez süz
    yaz("ayar", {"zaman": simdi.isoformat(timespec="minutes"), "hesaplar": ayar})
    oz["karne"] = oz_karne(karne, H, simdi); oz["aktif_ayar"] = len(ayar)
    yaz("karne", {"zaman": simdi.isoformat(timespec="minutes"), "kararlar": karne[-500:]})
    oz["zaman"] = simdi.isoformat(timespec="minutes"); oz["bulgular"] = (sonuc.get("gunluk") or {}).get("bulgular", [])[:12]; yaz("ozet", oz)
    try: telegram(cikti, sonuc, simdi)
    except Exception as ex: print("kurul kartı gönderilemedi:", ex, file=sys.stderr)
    return oz


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    c = a[0] if a else "cikti"
    PL.DIZIN[:] = [d for d in (c, os.environ.get("DURUM_KLON", "")) if d and os.path.isdir(d)]
    calistir(c, a[1] if len(a) > 1 else None)
