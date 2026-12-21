# -*- coding: utf-8 -*-
"""STRATEJİ YÖNETİCİSİ — oto hesapların hangisinin çalışmaya devam edeceğine karar veren uzman.
İki ekiple ortak çalışır:
  • Araştırma ekibinin gerçeklik denetçisi (gerceklik.py): geçmiş testte BEKLENEN ↔ canlıda GERÇEKLEŞEN; "sapıyor" işareti
  • Uzman ekibi (uzman_ekibi.py): piyasa genelindeki görüş dağılımı (OLUMLU / NÖTR / OLUMSUZ) ve makro skor
ve her hesabın kendi canlı sonuçlarını (kapanan işlemlerin R'leri, özkaynak, tepeden düşüş) birleştirir.

Kararlar (önceden yazılmış kurallar; sonuçlara bakıp sonradan değiştirilmez):
  KAPALI   özkaynak başlangıcın %60'ının altında  ya da  ≥20 kapanan işlemde ort. R < 0 ve t ≤ −2,5
           → açık pozisyonlar canlı fiyattan kapanır, yeni işlem açılmaz (yalnız elle geri açılır)
  ASKIDA   tepeden düşüş ≥ %25  ya da  ≥15 işlemde ort. R < 0 ve t ≤ −2
           → açık pozisyonlar kendi kurallarıyla sürer, yeni işlem açılmaz; 30 gün sonra kurallar yeniden bakılır
  ENGEL    gerçeklik denetçisi bir Fırsat kurulumu için "sapıyor" derse o kurulumun yeni sinyalleri hesaplara alınmaz (hesap çalışır)
  FREN     bir para birimindeki strateji hesaplarının TOPLAMI son 30 günün tepesinden %15 düşerse hepsi 3 gün askıda (FiboAyna hariç;
           yeniden çekilmesi için düşüş 5 puan daha derinleşmeli ya da 30 gün geçmeli)
  TEMKİNLİ uzman ekibinde piyasa görüşü belirgin olumsuz (OLUMSUZ − OLUMLU ≥ %50) ve hesap yalnız alış yapıyor (spot)
           → yalnız 75+ puanlı sinyaller
  AKTİF    diğerleri
Elle kararlar (kullanıcı): ELLE sözlüğü — kurallardan önce gelir.
DENETİM KURULU (denetim_kurulu.py) haftalık / yıllık teşhisle denetim_kurulu/ayar.json'a süreli "temkinli" / "askıda" yazabilir;
yönetici bunu yalnız kendi kararından DAHA KISITLI ise uygular. FiboAyna hesaplarına kurul ayarı uygulanmaz.
Çıktı: yonetim/kararlar.json {hesap: {durum, neden, tarih, olcum}} · karar değişince Telegram."""
import datetime as dt
import glob
import json
import math
import os
import sys

ELLE = {"mtf1s_kripto_vadeli": ("kapalı", "Kullanıcı kararı (05.12.2026): testte zayıftı (−0,07R), canlıda 1.000 → 397 USDT")}
# Kullanıcı kararı (12.12.2026): kripto VADELİ tarafını yalnız Kripto Vadeli Ekibi (kv_masa) yönetir. Testi geçen stratejilerin sinyalleri
# masaya gider (kv_masa.strateji_sinyalleri); eski vadeli hesaplar yeni işlem açmaz, açık pozisyonları kendi kuralıyla kapanır.
# 12.12.2026 (2): kullanıcı FiboAyna'nın vadeli hesabını da ekibe taşıdı (FiboAyna sinyalleri / çizimleri değişmedi, ekibe giriş yolu).
for _k in ("firsat", "bolge", "mtf4s", "majorG", "ict", "fibo"):
    ELLE[f"{_k}_kripto_vadeli"] = ("askıda", "Kullanıcı kararı (12.12.2026): vadeli tarafını Kripto Vadeli Ekibi yönetir; testi geçen sinyaller masaya gider")
KAYNAKLAR = ("firsat", "fibo", "ejmaG", "ejma4S", "bolge", "mtf1s", "mtf4s", "majorG", "ict", "kvmasa", "klasik", "teknik")
ACIKLAMA = {"kapalı": "hesap kapatıldı", "askıda": "yeni işlem açılmıyor", "temkinli": "yalnız 75+ puanlı sinyaller", "aktif": "çalışıyor"}
# Sinyallerine sabit puan (70) veren stratejiler: "temkinli"de 75 şartını hiçbir sinyal geçemez → pratikte yeni işlem açılmaz (açıkça yazılır)
SABIT_PUAN = {"ejmaG", "ejma4S", "ict"}
SIRA = {"kapalı": 0, "askıda": 1, "temkinli": 2, "aktif": 3}   # küçük = daha kısıtlı


_D = {}


def durum(ad):
    """Başka işlerden (mtf.py, bolge_radar.py) okumak için: hesabın yönetici kararı ("aktif" varsayılan).
    Kullanıcının elle kararları (ELLE) ağdan bağımsız önce gelir: karar dosyası okunamazsa devredilen / kapatılan hesap açılmaz."""
    if ad in ELLE: return ELLE[ad][0]
    if "k" not in _D:
        try:
            import requests
            r = requests.get("https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/yonetim/kararlar.json", timeout=20)
            _D["k"] = (r.json().get("hesaplar") or {}) if r.status_code == 200 else {}
        except Exception:
            _D["k"] = {}
    return ((_D["k"].get(ad) or {}).get("durum")) or "aktif"


def _kapanmis_yol(p):
    """kv_masa._kapanmis_yol ile aynı: artık işlem açamayan (kapatılmış) giriş yolundan kalan işlem (geçersiz / eski ICT kuralı / öğrenen / puan 75+)."""
    y = str(p.get("yol") or "")
    return bool(p.get("gecersiz")) or y.startswith("ICT kuralı") or y.startswith("öğrenen") or y == "puan 75+"


def _istat(K):
    R = [x.get("R") for x in K if x.get("R") is not None]
    if len(R) < 2: return len(R), (R[0] if R else None), None
    m = sum(R) / len(R); s = math.sqrt(sum((r - m) ** 2 for r in R) / (len(R) - 1))
    return len(R), m, (m / (s / math.sqrt(len(R))) if s > 0 else None)


FREN_DUSUS, FREN_GUN, FREN_EK = 0.15, 3, 0.05


def toplam_egri(Sler):
    """Aynı para birimindeki hesapların günlük toplam özkaynağı (hesap başlamadan önceki günler başlangıç bakiyesiyle)."""
    gun = sorted({g for S in Sler for g, _ in (S.get("egri") or [])})
    top = []
    for g in gun:
        t = 0.0
        for S in Sler:
            v = [x for d, x in (S.get("egri") or []) if d <= g]
            t += v[-1] if v else (S.get("baslangic") or 0)
        top.append((g, t))
    return top


def fren_hesapla(Sler, simdi, eski):
    """TOPLAM ZARAR FRENİ (portföy düzeyi): bir para birimindeki strateji hesaplarının TOPLAMI son 30 günün tepesinden %15 düşerse
    o para birimindeki tüm strateji hesapları 3 gün yeni işlem açmaz (açıklar kendi kurallarıyla sürer). Fren bitince, düşüş önceki
    fren seviyesinden 5 puan daha derinleşmedikçe (ya da 30 gün geçmedikçe) yeniden çekilmez. FiboAyna hesapları hariç."""
    eg = toplam_egri(Sler)
    if not eg: return eski or {}, None
    sinir = (simdi - dt.timedelta(days=30)).date().isoformat()
    tepe = max([v for g, v in eg if g >= sinir] or [eg[-1][1]])
    simdiki = sum(((S.get("ozet") or {}).get("ozkaynak") or S.get("baslangic") or 0) for S in Sler)
    dd = simdiki / tepe - 1 if tepe else 0.0
    F = dict(eski or {}); F.update({"dusus": round(dd, 4), "tepe": round(tepe, 2), "deger": round(simdiki, 2), "hesap": len(Sler)})
    aktif = F.get("bitis", "") > simdi.isoformat()
    if not aktif and dd <= -FREN_DUSUS + 1e-9:
        once = F.get("seviye"); eskimis = F.get("tarih", "") < (simdi - dt.timedelta(days=30)).isoformat()
        if once is None or eskimis or dd <= once - FREN_EK + 1e-9:
            F.update({"tarih": simdi.isoformat(timespec="minutes"), "bitis": (simdi + dt.timedelta(days=FREN_GUN)).isoformat(timespec="minutes"),
                      "seviye": round(dd, 4)}); aktif = True
    return F, (f"Toplam fren: bu para birimindeki strateji hesaplarının toplamı son 30 günün tepesinden %{-F['seviye'] * 100:.0f} düştü "
               f"(sınır %{FREN_DUSUS * 100:.0f}); {F['bitis'][:10]} tarihine kadar yeni işlem yok") if aktif else None


def _canli_tutarli_kayip(K, simdi=None, gun=45):
    """Az işlemle de görülebilen tutarlı kayıp (testi geçmiş stratejide beklenmez): ≥ 10 kapanmış işlem, kazanma ≤ %15 ve en az 4 FARKLI
    kapanış gününün ≥ %80'i eksi (aynı gün kapananlar tek piyasa hareketi sayılır). → açıklama ya da None."""
    sinir = (simdi - dt.timedelta(days=gun)).isoformat()[:10] if simdi else ""   # yalnız son 45 gün: askı süresiz kalmasın (eski kayıplar yeniden askıya almaz)
    R = [(float(x["R"]), str(x.get("kapanis") or "")[:10]) for x in K if isinstance(x.get("R"), (int, float)) and str(x.get("kapanis") or "")[:10] >= sinir]
    if len(R) < 10: return None
    kaz = sum(1 for r, _ in R if r > 0) / len(R)
    gun = {}
    for r, g in R: gun[g] = gun.get(g, 0.0) + r
    if kaz > 0.15 or len(gun) < 4: return None
    eksi = sum(1 for v in gun.values() if v < 0) / len(gun)
    return f"kazanma %{kaz * 100:.0f}, {len(gun)} farklı günün %{eksi * 100:.0f}'i eksi" if eksi >= 0.8 else None


def kararlar(oku, simdi, onceki=None, fren=None):
    """oku(yol) → dict | None. onceki: bir önceki kararlar (askı süresi için). fren: {para: fren durumu} (yerinde güncellenir)."""
    onceki = onceki or {}; fren = fren if fren is not None else {}; PARA_S = {}
    G = oku("gerceklik/rapor.json") or {}
    sapan = {(x.get("pz"), x.get("kurulum")) for x in G.get("firsat", []) if x.get("karar") == "sapıyor"}
    E = {}
    for pz in ("bist", "abd", "kripto", "emtia"):
        e = oku(f"ekip10/{pz}.json") or {}; sy = e.get("sayim") or {}; n = sum(sy.values()) or 0
        E[pz] = {"olumsuz_fark": ((sy.get("OLUMSUZ", 0) - sy.get("OLUMLU", 0)) / n) if n else None, "makro": (e.get("makro_fred") or {}).get("skor")}
    DK = (oku("denetim_kurulu/ayar.json") or {}).get("hesaplar") or {}
    # 21.12.2026: testi KALAN stratejinin sanal hesabı yeni işlem açmaz (canlı kayıt dosyası gölge olarak sürer). EMA–JMA kripto uzun bütün evrende
    # kaldıktan sonra sanal hesap ENA/PEPE açmıştı. Spot hesaplar yalnız uzun.
    EJ = {(x.get("pz"), x.get("tf")): x.get("karar") for x in (oku("degerlendirme/ema_jma.json") or {}).get("sonuc", []) if x.get("yon") == "uzun"}
    out = {}
    for kay in KAYNAKLAR:
        for hesap in ("bist", "abd", "emtia", "kripto_spot", "kripto_vadeli"):
            ad = f"{kay}_{hesap}"; S = oku(f"oto/{ad}.json")
            if not S: continue
            pz = "kripto" if hesap.startswith("kripto") else hesap
            if kay != "fibo": PARA_S.setdefault(S.get("para") or "TL", []).append((ad, S))
            oz = (S.get("ozet") or {}); bas = S.get("baslangic") or 1.0; ozk = oz.get("ozkaynak") or bas
            eg = [v for _, v in (S.get("egri") or [])] or [ozk]; tepe = max(eg + [bas]); dd = ozk / tepe - 1
            KAP = [x for x in (S.get("kapali") or []) if not _kapanmis_yol(x)]   # 18.12.2026: kapatılmış giriş yollarının işlemleri hesabın bugünkü kurallarını yargılamaz
            n, ortR, t = _istat(KAP)
            olcum = {"ozkaynak_orani": round(ozk / bas, 3), "tepeden_dusus": round(dd, 3), "islem": n,
                     "ort_R": None if ortR is None else round(ortR, 3), "t": None if t is None else round(t, 2),
                     "ekip_olumsuz_fark": None if E[pz]["olumsuz_fark"] is None else round(E[pz]["olumsuz_fark"], 2)}
            onc = onceki.get(ad) or {}
            if ad in ELLE:
                d, ne = ELLE[ad]
            elif onc.get("durum") == "kapalı":
                d, ne = "kapalı", onc.get("neden")                                    # kapalı hesap kendiliğinden açılmaz
            elif ozk / bas < 0.6:
                d, ne = "kapalı", f"özkaynak başlangıcın %{ozk / bas * 100:.0f}'ına indi (sınır %60)"
            elif n >= 20 and ortR < 0 and t is not None and t <= -2.5:
                d, ne = "kapalı", f"{n} kapanan işlemde ort. {ortR:+.2f}R (t {t:.1f}): anlamlı biçimde kaybediyor"
            elif dd <= -0.25:
                d, ne = "askıda", f"tepeden %{-dd * 100:.0f} düştü (sınır %25)"
            elif n >= 15 and ortR < 0 and t is not None and t <= -2:
                d, ne = "askıda", f"{n} işlemde ort. {ortR:+.2f}R (t {t:.1f})"
            elif n >= 10 and ortR is not None and ortR <= -0.5 and _canli_tutarli_kayip(KAP, simdi):
                d, ne = "askıda", f"canlı sonuç testle çelişiyor: son 45 günde {_canli_tutarli_kayip(KAP, simdi)} (toplam {n} işlem, ort. {ortR:+.2f}R)"   # 18.12.2026 (bölge ABD: 12 işlemin 12'si stop)
            elif onc.get("durum") == "askıda" and onc.get("tarih", "") > (simdi - dt.timedelta(days=30)).isoformat():
                d, ne = "askıda", onc.get("neden")                                    # askı 30 gün sürer
            # 19.12.2026: "uzman ekibi piyasada olumsuz → temkinli (yalnız 75+ puan)" kuralı KALDIRILDI. Hiç test edilmemişti; 5.12'den beri 16 spot
            # hesabı kısıyordu (sabit puanlı EMA–JMA / ICT hesaplarında hiç işlem açılmıyordu). Aynı türden süzgeç (endeks < SMA50 → alım yok)
            # spot masa testinde hiçbir piyasada iki yarıda da işe yaramadı; masanın uzman puanı yolu da canlıda 7/7 kaybetti. Görüş bilgi olarak
            # olcum["ekip_olumsuz_fark"]'ta kalır. Testi geçen stratejileri yalnız kendi canlı sonuçları ve risk sınırları durdurur.
            else:
                d, ne = "aktif", None
            tk = EJ.get((pz, kay[4:])) if kay in ("ejmaG", "ejma4S") and hesap != "kripto_vadeli" else None
            if tk and tk not in ("geçti", "ileri test") and SIRA[d] > SIRA["askıda"]:
                d, ne = "askıda", f"test {tk} (bütün evren): yeni işlem yok, açıklar kendi kuralıyla kapanır"
            dk = DK.get(ad) if kay not in ("fibo", "fibomodel") else None    # Denetim kurulu ayarı: yalnız daha temkinli yöne, FiboAyna hariç
            if dk and dk.get("bitis", "") > simdi.isoformat() and SIRA.get(dk.get("durum"), 9) < SIRA.get(d, 9):
                d, ne = dk["durum"], dk.get("neden")
            tarih = onc.get("tarih") if onc.get("durum") == d else simdi.isoformat(timespec="minutes")
            engel = sorted(k for p_, k in sapan if p_ == pz) if kay == "firsat" else []   # gerçeklik denetçisinin "sapıyor" dediği kurulumlar alınmaz
            ack = ACIKLAMA[d]
            if d == "temkinli" and kay in SABIT_PUAN:
                ack = "bu stratejinin sinyal puanı sabit 70: piyasa olumsuz kaldıkça yeni işlem açılmaz (açık işlemler sürer)"
            out[ad] = {"durum": d, "neden": ne, "tarih": tarih, "olcum": olcum, "aciklama": ack, "engelli_kurulum": engel}
    for para, L in PARA_S.items():
        F, ne = fren_hesapla([S for _, S in L], simdi, fren.get(para)); fren[para] = F
        if not ne: continue
        for ad, _ in L:
            o = out[ad]
            if SIRA.get(o["durum"], 9) > SIRA["askıda"]:
                tarih = (onceki.get(ad) or {}).get("tarih") if (onceki.get(ad) or {}).get("durum") == "askıda" else simdi.isoformat(timespec="minutes")
                o.update({"durum": "askıda", "neden": ne, "tarih": tarih, "aciklama": "toplam fren: yeni işlem açılmıyor"})
    return out


def telegram(eski, yeni):
    deg = [(ad, (eski.get(ad) or {}).get("durum"), v) for ad, v in yeni.items() if (eski.get(ad) or {}).get("durum") != v["durum"] and eski]
    if not deg: return
    import tg, oto_bildirim as OB
    ik = {"kapalı": "⛔", "askıda": "⏸️", "temkinli": "⚠️", "aktif": "▶️"}
    sat = []
    for ad, o, v in deg:
        kay = ad.split("_")[0]; hes = ad[len(kay) + 1:]
        sat.append(f"{ik[v['durum']]} <b>{OB.KAYNAK.get(kay, kay)} · {OB.HESAP.get(hes, hes)}</b>: {o or '–'} → <b>{v['durum'].upper()}</b> ({v['aciklama']})"
                   + (f"\n<i>{v['neden']}</i>" if v.get("neden") else ""))
    b = tg.Bot("oto")
    b.mesaj("🧭 <b>Strateji yöneticisi kararı</b>\n\n" + "\n\n".join(sat), f"yonetici_{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M}", 24 * 14,
            yerine=False, sesli=False, dugme={"inline_keyboard": [[{"text": "🧭 Yönetici panosu", "url": tg.UYG + "#portfoy/yonetici"}]]})
    b.kaydet()


def calistir(cikti, oku, simdi=None):
    simdi = simdi or dt.datetime.now(dt.timezone.utc)
    K0 = oku("yonetim/kararlar.json") or {}
    eski = K0.get("hesaplar") or {}; fren = K0.get("fren") or {}
    yeni = kararlar(oku, simdi, eski, fren)
    os.makedirs(os.path.join(cikti, "yonetim"), exist_ok=True)
    json.dump({"zaman": simdi.isoformat(timespec="minutes"), "hesaplar": yeni, "fren": fren,
               "kurallar": __doc__.split("Kararlar")[1].split("Çıktı:")[0].strip()},
              open(os.path.join(cikti, "yonetim", "kararlar.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    try:
        if os.environ.get("OTO_BILDIRIM", "1") != "0": telegram(eski, yeni)
    except Exception as x:
        print("yönetici Telegram:", x, file=sys.stderr)
    for ad, v in yeni.items():
        if v["durum"] != "aktif": print("yönetici:", ad, v["durum"], v["neden"])
    return yeni
