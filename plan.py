# -*- coding: utf-8 -*-
"""📋 Plan: her piyasa için "ne alacağım · ne denetleyeceğim · performans" özeti (uygulamanın ilk ekranı ve Telegram plan kartları).

Çıktılar (cikti/plan/):
  <pz>.json        — Bugün · Bu hafta · Bu ay · Bu yıl: model portföy + o vadedeki fırsatlar (+ ayda strateji havuzu),
                     geçerlilik ve yenilenme tarihi; denetim: o piyasanın oto hesapları, açık işlemleri, yönetici uyarıları
  fibo_<pz>.json   — aynı vadeler için FiboAyna model portföyü + bugünün FiboAyna sinyalleri ve FiboAyna oto hesapları
                     (sifre.KORUNAN: FIBO_SIFRE tanımlıysa şifreli yayınlanır)
  performans.json  — FiboAyna dışı tüm oto hesaplar para birimine göre: başlangıç, şu anki değer, getiri, aynı dönemde endeks
  fibo_performans.json — FiboAyna oto hesapları (aynı alanlar; uygulama şifreyi açınca toplamlara katar)

FiboAyna verisi yalnız OKUNUR; paketine, çizim / sinyal kurallarına dokunulmaz.
Kullanım: python plan.py <cikti>   (oto_sanal.py'den sonra; önce cikti/, sonra DURUM_KLON, sonra yayındaki bulten okunur)"""
import datetime as dt
import glob
import json
import os
import sys

import requests

HAM = "https://raw.githubusercontent.com/erhankatkay-glitch/bist-rapor/bulten/"
PZ = ("bist", "abd", "emtia", "kripto")
UFUK = (("gunluk", "Bugün"), ("haftalik", "Bu hafta"), ("aylik", "Bu ay"), ("yillik", "Bu yıl"))
TF_UFUK = {"gunluk": ("4S", "G"), "haftalik": ("H",), "aylik": ("A",), "yillik": ()}
HESAP_PZ = {"bist": ("bist", "karma"), "abd": ("abd",), "emtia": ("emtia",), "kripto": ("kripto", "kripto_spot", "kripto_vadeli")}
KAYNAK = {"firsat": "Fırsatlar", "fibo": "FiboAyna", "ejmaG": "EMA–JMA günlük", "ejma4S": "EMA–JMA 4 saat", "bolge": "Bölge (PDA/GZ)",
          "mtf1s": "Günlük + 1 saat", "mtf4s": "Günlük + 4 saat", "majorG": "Büyük coinler", "ict": "ICT", "kvmasa": "Vadeli masası", "klasik": "Klasik botlar", "teknik": "Teknik fabrika", "model": "Model portföy",
          "fibomodel": "FiboAyna model", "havuz": "Strateji havuzu"}
HESAP_AD = {"bist": "BIST", "abd": "ABD", "emtia": "Emtia", "kripto": "Kripto", "kripto_spot": "Kripto spot", "kripto_vadeli": "Kripto vadeli", "karma": "Karma"}
UF_AD = {"gunluk": "günlük", "haftalik": "haftalık", "aylik": "aylık", "yillik": "yıllık"}
ENDEKS = {"bist": ("XU100", "BIST 100"), "karma": ("XU100", "BIST 100"), "abd": ("SP500", "S&P 500"), "emtia": ("ALTIN", "Altın (ons)"),
          "kripto": ("BTC", "Bitcoin"), "kripto_spot": ("BTC", "Bitcoin"), "kripto_vadeli": ("BTC", "Bitcoin")}
PARA_PZ = {"bist": "TL", "karma": "TL", "abd": "USD", "emtia": "USD", "kripto": "USDT", "kripto_spot": "USDT", "kripto_vadeli": "USDT"}
GUN = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
AY = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
DIZIN = []


def _oku(f):
    try: return __import__("sifre").acik(json.load(open(f, encoding="utf-8")))
    except Exception: return None


def al(yol):
    for d in DIZIN:
        f = os.path.join(d, yol)
        if os.path.exists(f): return _oku(f)
    try:
        r = requests.get(HAM + yol, timeout=30)
        return __import__("sifre").acik(r.json()) if r.status_code == 200 else None
    except Exception:
        return None


def dosyalar(desen):
    """oto/<desen> adları (yerel dizinlerde; yoksa GitHub ağacından)."""
    ad = set()
    for d in DIZIN:
        ad |= {os.path.basename(f) for f in glob.glob(os.path.join(d, "oto", desen))}
    if ad: return sorted(ad)
    try:
        t = requests.get("https://api.github.com/repos/erhankatkay-glitch/bist-rapor/git/trees/bulten?recursive=1", timeout=30).json()
        import fnmatch
        return sorted(os.path.basename(x["path"]) for x in t.get("tree", []) if fnmatch.fnmatch(x["path"], "oto/" + desen))
    except Exception:
        return []


# ------------------------------------------------------------------ takvim

def tatil_mi(pz, d):
    """Resmî tatil (veri_kalite.TATIL: Borsa İstanbul ve NYSE tabloları); emtia ABD takvimini izler, kripto hiç tatil yapmaz."""
    if pz == "kripto": return False
    try:
        import veri_kalite as VK
        return d.isoformat() in VK.TATIL.get("bist" if pz == "bist" else "abd", set())
    except Exception:
        return False


def seans_gunu(pz, d):
    """d ya da sonraki ilk işlem günü (hafta sonu ve resmî tatil atlanır; kripto her gün açık)."""
    while pz != "kripto" and (d.weekday() >= 5 or tatil_mi(pz, d)): d += dt.timedelta(days=1)
    return d


def tarih_yaz(d, gun=True):
    return (f"{GUN[d.weekday()]} " if gun else "") + f"{d:%d.%m}"


def gecerlilik(pz, uf, kurulus):
    """Liste kurulduğu akşamın ertesi gününün dönemine aittir (model_portfoy.yenile_mi). → (dönem başı, dönem sonu, metin, yenilenme metni)"""
    if not kurulus: return None
    k = dt.datetime.fromisoformat(kurulus)
    k = (k.astimezone(dt.timezone(dt.timedelta(hours=3))) if k.tzinfo else k).date()
    k1 = k + dt.timedelta(days=1)
    if uf == "gunluk":
        b = seans_gunu(pz, k1); s = b; y = seans_gunu(pz, b + dt.timedelta(days=1))
        return b, s, f"{tarih_yaz(b)} için", f"{tarih_yaz(y)} yenilenir"
    if uf == "haftalik":
        b = k1 - dt.timedelta(days=k1.weekday()); s = b + dt.timedelta(days=6); y = s + dt.timedelta(days=1)
        return b, s, f"{b:%d.%m}–{s:%d.%m} haftası için", f"{tarih_yaz(y)} yenilenir"
    if uf == "aylik":
        b = k1.replace(day=1); y = (b + dt.timedelta(days=32)).replace(day=1); s = y - dt.timedelta(days=1)
        return b, s, f"{AY[b.month - 1]} {b.year} için", f"1 {AY[y.month - 1]}'{_ek(y.month)} yenilenir"
    b = dt.date(k1.year, 1, 1); s = dt.date(k1.year, 12, 31)
    return b, s, f"{b.year} yılı için", f"1 Ocak {b.year + 1}'{_ek_yil(b.year + 1)} yenilenir"


def _ek(ay):   # "1 Ocak'ta", "1 Nisan'da" … (ünsüz yumuşaması yok, yalnız t/d)
    return "ta" if AY[ay - 1][-1] in "fstkçşhp" else "da"


def _ek_yil(y):
    return {0: "da", 1: "de", 2: "de", 3: "te", 4: "te", 5: "te", 6: "da", 7: "de", 8: "de", 9: "da"}[y % 10]


# ------------------------------------------------------------------ içerik

def _f(x, n=6):
    try: return round(float(x), n) if x is not None else None
    except Exception: return None


_TEMEL = {}


def temel_risk(pz, kod):
    """Altman Z'' < 1,1 (finansal sıkıntı) ya da Beneish uyarısı (M > −1,78 ve kâr nakitten büyük) → kısa uyarı metni; yoksa None (BIST / ABD)."""
    if pz not in ("bist", "abd"): return None
    if pz not in _TEMEL: _TEMEL[pz] = (al(f"temel/{pz}.json") or {}).get("satirlar") or {}
    t = _TEMEL[pz].get(kod) or _TEMEL[pz].get(str(kod).replace(".US", "")) or {}
    n = []
    if t.get("Altman Z") is not None and t["Altman Z"] < 1.1: n.append(f"Altman Z'' {t['Altman Z']:.2f}".replace(".", ","))
    if t.get("Beneish uyarı"): n.append(f"Beneish M {t['Beneish M']:.2f}".replace(".", ","))
    return " · ".join(n) or None


def model_ozet(K, n=10):
    A = (K or {}).get("aktif") or {}
    if not A.get("kurulus"): return None
    P = sorted(A.get("pozisyonlar") or [], key=lambda x: -(x.get("agirlik") or 0))
    G = ((K or {}).get("gecmis") or [])
    once = {x["kod"] for x in (G[-1].get("pozisyonlar") or [])} if G else None
    simdi_k = {x["kod"] for x in P}
    degisim = {"giren": sorted(simdi_k - once), "cikan": sorted(once - simdi_k), "kalan": len(simdi_k & once)} if once is not None else None
    return {"kurulus": A["kurulus"], "degisim": degisim, "getiri": (A.get("getiri") if isinstance(A.get("getiri"), (int, float)) else None),
            "nakit": A.get("nakit"), "adet": len(P),
            "pozisyonlar": [{"kod": x["kod"], "ad": x.get("ad"), "pz": x.get("pz"), "agirlik": _f(x.get("agirlik"), 4), "giris": _f(x.get("giris")),
                             "stop": _f(x.get("stop")), "hedef": _f(x.get("hedef")) if not isinstance(x.get("hedef"), list) else _f(x["hedef"][0]),
                             "para": x.get("para"), "getiri": _f(x.get("getiri"), 4), "neden": (x.get("neden") or "")[:90],
                             "temel_risk": temel_risk(x.get("pz"), x["kod"])} for x in P[:n]]}


def firsatlar(pz, tfs, oto_id, n=10):
    if not tfs: return []
    L = [x for x in (al(f"firsat/{pz}/acik.json") or []) if x.get("tf") in tfs and x.get("durum") in (None, "açık", "bekliyor")]
    L.sort(key=lambda x: -(x.get("puan") or 0))
    return [{"kod": x["kod"], "ad": x.get("ad"), "tf": x["tf"], "yon": x.get("yon", 1), "kurulum": x.get("kurulum"), "puan": _f(x.get("puan"), 1),
             "giris": _f(x.get("giris")), "stop": _f(x.get("stop")), "hedef": _f((x.get("hedef") or [None])[0]), "para": x.get("para"),
             "son": _f(x.get("son_fiyat")), "bitis": x.get("bitis"), "R": _f(x.get("R"), 2), "oto": x.get("id") in oto_id,
             "olusma": x.get("olusma"), "yeni": _yeni(x.get("acilis_utc") or x.get("olusma")), "temel_risk": temel_risk(pz, x["kod"])} for x in L[:n]]


def _yeni(t):
    try:
        d = dt.datetime.fromisoformat(str(t).replace("Z", "+00:00"))
        d = d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
        return (dt.datetime.now(dt.timezone.utc) - d).total_seconds() < 30 * 3600
    except Exception:
        return False


def maruziyet(hs):
    """Aynı varlık kaç oto hesapta açık, toplam ne tutarda (hesabın para biriminde)."""
    M = {}
    for h in hs:
        for p in h["acik"]:
            k = str(p["kod"]).replace("@OKX", "")
            m = M.setdefault(k, {"kod": k, "hesaplar": [], "tutar": {}, "yon": set()})
            m["hesaplar"].append(h["etiket"]); m["tutar"][h["para"]] = round(m["tutar"].get(h["para"], 0) + (p.get("tutar") or 0), 2); m["yon"].add(p.get("yon", 1))
    out = [{**m, "yon": sorted(m["yon"])} for m in M.values()]
    out.sort(key=lambda m: (-len(m["hesaplar"]), -sum(m["tutar"].values())))
    return out


def havuz(pz, n=5):
    H = al(f"havuz/aktif_{pz}.json") or {}
    out = []
    for ad, A in (H.get("stratejiler") or {}).items():
        if A.get("durduruldu"): continue
        P = sorted(A.get("pozisyonlar") or [], key=lambda x: -(x.get("agirlik") or 0))
        out.append({"ad": ad, "kurulus": A.get("kurulus"), "adet": len(P),
                    "pozisyonlar": [{"kod": x["kod"], "agirlik": _f(x.get("agirlik"), 4), "giris": _f(x.get("giris"))} for x in P[:n]]})
    return out


def fibo_sinyaller(pz, oto_kod, n=12):
    F = al(f"fibo/{pz}.json") or {}; sec = F.get("secim") or {}
    L = []
    for kod, v in (F.get("varliklar") or {}).items():
        for s in v.get("sin") or []:
            if (s.get("gun") or 0) > 2: continue
            L.append({"kod": kod, "yon": 1 if s.get("yon") != "sat" else -1, "ad": (sec.get(s.get("ad")) or {}).get("ad") or "", "puan": s.get("puan"),
                      "giris": _f(s.get("giris") or s.get("fiyat")), "stop": _f(s.get("stop")), "hedef": _f(s.get("hedef")), "tarih": s.get("tarih"),
                      "gun": s.get("gun"), "oto": kod in oto_kod, "yeni": (s.get("gun") or 0) <= 1, "temel_risk": temel_risk(pz, kod)})
    L.sort(key=lambda x: (x["gun"] or 0, -(x["puan"] or 0)))
    return L[:n]


# ------------------------------------------------------------------ hesaplar / performans

_ENDEKS = {}


def endeks_seri(e):
    if e not in _ENDEKS:
        if e == "BTC":
            g = ((al("karne/kripto/BTC-USDT.json") or {}).get("grafik") or {})
        else:
            g = al(f"ana/{e}.json") or {}
        _ENDEKS[e] = list(zip(g.get("t") or [], g.get("c") or []))
    return _ENDEKS[e]


def endeks_son(e):
    """Endeksin en güncel değeri: canli/<pz>.json (15 dk) varsa o, yoksa günlük serinin son kapanışı."""
    pz, k = {"XU100": ("bist", "XU100"), "SP500": ("abd", "SP500"), "ALTIN": ("emtia", "ALTIN"), "BTC": ("kripto", "BTC")}.get(e, (None, None))
    v = ((al(f"canli/{pz}.json") or {}).get("fiyat") or {}).get(k) if pz else None
    if v and v[0]: return float(v[0])
    S = endeks_seri(e)
    return S[-1][1] if S else None


def endeks_getiri(e, bas):
    """Hesabın başladığı günün ÖNCEKİ kapanışından (hesap o gün içinde açıldı) bugüne endeks getirisi."""
    S = endeks_seri(e)
    if not S or not bas: return None
    once = [c for t, c in S if str(t)[:10] < bas]
    c0 = once[-1] if once else S[0][1]; son = endeks_son(e)
    return round(son / c0 - 1, 4) if c0 and son else None


def hesap_ozet(ad, S, yon):
    kay = ad.split("_")[0]; hesap = ad[len(kay) + 1:]
    pz_h = hesap.rsplit("_", 1)[0] if kay in ("model", "fibomodel") else hesap.split("_")[0] if kay == "havuz" else hesap
    oz = S.get("ozet") or {}; para = S.get("para") or PARA_PZ.get(pz_h, "TL"); bas = S.get("baslama") or (S.get("egri") or [[None]])[0][0]
    e = ENDEKS.get(pz_h, ENDEKS.get(hesap, ("XU100", "BIST 100")))
    etiket = (f"{KAYNAK.get(kay, kay)} · {HESAP_AD.get(pz_h, pz_h)}" + (f" {UF_AD.get(hesap.rsplit('_', 1)[-1], '')}" if kay in ("model", "fibomodel") else "")
              + (f" · {hesap.split('_', 1)[1]}" if kay == "havuz" else ""))
    Y = (yon or {}).get(ad) or {}
    acik = [{"kod": p["kod"], "yon": p.get("yon", 1), "kaldirac": p.get("kaldirac"), "giris": _f(p.get("giris") if p.get("giris") is not None else p.get("giris_tl")),
             "stop": _f(p.get("stop_guncel") or p.get("stop")), "tutar": _f(p.get("tutar"), 2), "kar": _f(p.get("kar_simdi"), 2),
             "getiri": round(p["kar_simdi"] / p["tutar"], 4) if p.get("tutar") and p.get("kar_simdi") is not None else None,
             "acilis": p.get("acilis"), "kalan": p.get("kalan")} for p in S.get("acik") or []]
    return {"ad": ad, "etiket": etiket, "kaynak": kay, "hesap": hesap, "pz": pz_h, "para": para, "baslangic": S.get("baslangic"),
            "deger": oz.get("ozkaynak"), "getiri": oz.get("getiri"), "baslama": bas, "acik_sayi": len(acik), "acik": acik,
            "kapanan": oz.get("kapanan"), "kazanma": oz.get("kazanma"), "dusus": oz.get("en_buyuk_dusus"),
            "endeks": e[1], "endeks_getiri": endeks_getiri(e[0], bas), "zaman": S.get("zaman"),
            "yonetici": {"durum": Y.get("durum"), "neden": Y.get("neden"), "aciklama": Y.get("aciklama")} if Y else None}


def performans(hesaplar):
    B = {}
    for h in hesaplar:
        if h["baslangic"] is None or h["deger"] is None: continue
        b = B.setdefault(h["para"], {"para": h["para"], "hesaplar": [], "toplam": {"baslangic": 0.0, "deger": 0.0}})
        b["hesaplar"].append({k: h[k] for k in ("ad", "etiket", "kaynak", "pz", "baslangic", "deger", "getiri", "baslama", "endeks", "endeks_getiri", "acik_sayi")})
        b["toplam"]["baslangic"] += h["baslangic"]; b["toplam"]["deger"] += h["deger"]
    for b in B.values():
        t = b["toplam"]; t["getiri"] = round(t["deger"] / t["baslangic"] - 1, 4) if t["baslangic"] else None
        t["baslangic"] = round(t["baslangic"], 2); t["deger"] = round(t["deger"], 2); t["hesap"] = len(b["hesaplar"])
        b["hesaplar"].sort(key=lambda x: -(x["getiri"] or 0))
    return [B[p] for p in ("TL", "USD", "USDT") if p in B]


# ------------------------------------------------------------------ ana

def uret(cikti, simdi=None):
    simdi = simdi or dt.datetime.now(dt.timezone.utc)
    zaman = simdi.isoformat(timespec="minutes")
    YK = (al("yonetim/kararlar.json") or {}).get("hesaplar") or {}
    adlar = [a[:-5] for a in dosyalar("*.json")]
    H = {}
    for ad in adlar:
        S = al(f"oto/{ad}.json")
        if isinstance(S, dict) and S.get("ozet"): H[ad] = hesap_ozet(ad, S, YK)
    fibo_mu = lambda h: h["kaynak"] in ("fibo", "fibomodel")
    os.makedirs(os.path.join(cikti, "plan"), exist_ok=True)
    yaz = lambda ad, o: json.dump(o, open(os.path.join(cikti, "plan", ad), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    for pz in PZ:
        hs = [h for h in H.values() if h["pz"] in HESAP_PZ[pz]]
        oto_firsat = {p_id for h in hs if h["kaynak"] == "firsat" for p_id in (x.get("id") for x in (al(f"oto/{h['ad']}.json") or {}).get("acik", []))}
        oto_fibo = {p["kod"] for h in hs if h["kaynak"] == "fibo" for p in h["acik"]}
        P = {"zaman": zaman, "pz": pz, "para": PARA_PZ[pz], "ufuklar": []}
        F = {"zaman": zaman, "pz": pz, "ufuklar": []}
        for uf, ad in UFUK:
            M = model_ozet(al(f"model/{uf}_{pz}.json")); FM = model_ozet(al(f"model/fibo_{uf}_{pz}.json"))
            g = gecerlilik(pz, uf, (M or FM or {}).get("kurulus"))
            u = {"ufuk": uf, "ad": ad, "gecerli": g[2] if g else None, "yenileme": g[3] if g else None,
                 "donem": [g[0].isoformat(), g[1].isoformat()] if g else None, "model": M, "firsat": firsatlar(pz, TF_UFUK[uf], oto_firsat)}
            if uf == "aylik": u["havuz"] = havuz(pz)
            P["ufuklar"].append(u)
            gf = gecerlilik(pz, uf, (FM or {}).get("kurulus"))
            F["ufuklar"].append({"ufuk": uf, "ad": ad, "gecerli": gf[2] if gf else None, "yenileme": gf[3] if gf else None, "model": FM,
                                 "sinyal": fibo_sinyaller(pz, oto_fibo) if uf == "gunluk" else []})
        uyar = [{"hesap": h["etiket"], "durum": h["yonetici"]["durum"], "neden": h["yonetici"]["neden"], "aciklama": h["yonetici"]["aciklama"]}
                for h in hs if h.get("yonetici") and h["yonetici"].get("durum") not in (None, "aktif") and not fibo_mu(h)]
        FR = ((al("yonetim/kararlar.json") or {}).get("fren") or {}).get(PARA_PZ[pz])
        P["denetim"] = {"hesaplar": [h for h in hs if not fibo_mu(h)], "uyarilar": uyar, "fren": FR,
                        "maruziyet": maruziyet([h for h in hs if not fibo_mu(h)])}
        F["denetim"] = {"hesaplar": [h for h in hs if fibo_mu(h)], "maruziyet": maruziyet([h for h in hs if fibo_mu(h)]),
                        "uyarilar": [{"hesap": h["etiket"], "durum": h["yonetici"]["durum"], "neden": h["yonetici"]["neden"], "aciklama": h["yonetici"]["aciklama"]}
                                     for h in hs if fibo_mu(h) and h.get("yonetici") and h["yonetici"].get("durum") not in (None, "aktif")]}
        yaz(f"{pz}.json", P); yaz(f"fibo_{pz}.json", F)
    yaz("performans.json", {"zaman": zaman, "bloklar": performans([h for h in H.values() if not fibo_mu(h)])})
    yaz("fibo_performans.json", {"zaman": zaman, "bloklar": performans([h for h in H.values() if fibo_mu(h)])})
    print("plan:", len(H), "hesap")
    return H


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else "cikti"
    DIZIN[:] = [d for d in (c, os.environ.get("DURUM_KLON", "")) if d and os.path.isdir(d)]
    uret(c)
