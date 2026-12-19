# -*- coding: utf-8 -*-
"""GERÇEK (ya da test) BINANCE VADELİ HESAP — sistemin kripto vadeli oto hesaplarının işlemlerini Binance USDⓈ-M'de küçük bakiyeyle aynalar.

Karar veren sistemdir (oto_sanal + strateji yöneticisi + denetim kurulu); bu modül yalnız uygular:
  • Kaynak hesap (oto/<kaynak>_kripto_vadeli.json) YENİ bir pozisyon açtığında — başlama anından sonra ve en geç GEC_SAAT saat önce açılmışsa —
    Binance'te aynı yönde, işlem başı TEMINAT USDT teminat × kaynak kaldıracı (en çok MAKS_KALDIRAC) büyüklüğünde piyasa emriyle açılır.
  • Açılır açılmaz zarar kes emri BORSAYA konur (STOP_MARKET, işaret fiyatı, /fapi/v1/algoOrder): bu iş hiç çalışmasa da pozisyon korunur.
    Stop emri konamazsa pozisyon hemen kapatılır (korumasız pozisyon bırakılmaz).
  • Kaynak kısmi kâr alınca (kalan payı düşünce) aynı oranda kapatılır; stop girişe çekilince borsadaki stop da taşınır.
  • Kaynak pozisyonu kapatınca Binance'teki de kapatılır. Borsada stop çalışmışsa kayıt "borsada stop" diye kapanır.
  • Güvenlik: yönetici "kapalı / askıda" dediği kaynaktan yeni işlem alınmaz; aynı anda en çok BUTCE / TEMINAT pozisyon; bakiye başlangıcın
    %(100 − ZARAR_SINIRI) altına inerse yeni işlem açılmaz (Telegram'a bir kez uyarı); kullanılabilir bakiye yetmezse açılmaz.
Gizlilik (depo açık): API anahtarı yalnız GitHub Secrets'ta (BINANCE_KEY / BINANCE_SECRET). Bakiye, pozisyon ve tutarlar iş günlüğüne YAZILMAZ;
defter gercek/binance.json'da FIBO_SIFRE ile ŞİFRELİ tutulur (sifre.KORUNAN). Ayrıntı yalnız Telegram kartında (özel sohbet).
Ortam: BINANCE_ORTAM = testnet / demo (varsayılan; Binance Demo Trading, sahte para: demo-fapi.binance.com) | gercek.  Anahtar yoksa hiçbir şey yapmaz.
Not: Binance, işlem izni olan anahtarlarda IP kısıtlaması ister; gerçek hesapta bu modül sabit IP'li bir sunucuda çalıştırılır."""
import datetime as dt
import hashlib
import hmac
import json
import math
import os
import sys
import time
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP
from urllib.parse import urlencode

import requests

ADRES = {"testnet": "https://demo-fapi.binance.com", "demo": "https://demo-fapi.binance.com", "gercek": "https://fapi.binance.com"}
AYAR = {"BUTCE": 100.0, "TEMINAT": 10.0, "MAKS_KALDIRAC": 5, "GEC_SAAT": 3.0, "ZARAR_SINIRI": 0.30,
        "KAYNAK": "kvmasa"}   # kullanıcı kararı (11.12.2026): gerçek otomatik işlemler yalnız Kripto Vadeli Masası'ndan
DEFTER = "gercek/binance.json"


def kademe(D):
    """Gerçek hesapta risk çarpanı (kademeli büyüme): ilk 15 gerçek işlem ×0,25; 15–30 arası ort. R ≥ 0 ise ×0,5;
    30+ işlem ve ort. R > 0 ise ×1. Sonuç kötüleşirse kademe geri iner. → (çarpan, açıklama)"""
    R = [x["kar"] / x["risk_usd"] for x in (D.get("kapali") or []) if x.get("ortam") == "gercek"
         and x.get("risk_usd") and x.get("kar") is not None]
    n = len(R); m = sum(R) / n if n else 0.0
    if n >= 30 and m > 0: return 1.0, f"tam risk ({n} gerçek işlem, ort {m:+.2f}R)"
    if n >= 15 and m >= 0: return 0.5, f"yarım risk ({n} gerçek işlem, ort {m:+.2f}R)"
    return 0.25, f"çeyrek risk ({n} gerçek işlem" + (f", ort {m:+.2f}R" if n else "") + ")"


def ayar(k):
    v = os.environ.get("BINANCE_" + k)
    if v in (None, ""): return AYAR[k]
    return type(AYAR[k])(v) if not isinstance(AYAR[k], str) else v


def _t(s):
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except Exception:
        return None


class Binance:
    def __init__(self, key, gizli, ortam="testnet"):
        self.key, self.gizli, self.url, self.ortam = key, gizli.encode(), ADRES[ortam], ortam
        self.ozel = requests.Session(); self.ozel.headers["X-MBX-APIKEY"] = key

    def istek(self, yontem, yol, p=None, imzali=True):
        p = dict(p or {})
        if imzali:
            p["timestamp"] = int(time.time() * 1000); p["recvWindow"] = 10000
            q = urlencode(p); p["signature"] = hmac.new(self.gizli, q.encode(), hashlib.sha256).hexdigest()
        r = self.ozel.request(yontem, self.url + yol, params=p, timeout=20)
        try: j = r.json()
        except Exception: j = {"code": r.status_code, "msg": r.text[:120]}
        if r.status_code >= 400: raise HataBinance(j.get("code"), j.get("msg"))
        return j


def teshis(key, gizli, ortam):
    """Anahtar hatasında sorunun yerini ayırır; anahtarın hiçbir parçasını yazmaz: anahtar bu ortamda tanınıyor mu
    (imzasız, yalnız API-key isteyen uç) ve anahtar ile gizli aynı değer mi."""
    print(f"teşhis: ortam {ortam}, anahtar ile gizli aynı mı: {'EVET (yanlış)' if key == gizli else 'hayır'}")
    try:
        r = requests.post(ADRES[ortam] + "/fapi/v1/listenKey", headers={"X-MBX-APIKEY": key}, timeout=20)
        if r.status_code < 400: print("teşhis: API anahtarı bu ortamda TANINIYOR → sorun gizli anahtar (Secret) ya da vadeli işlem izni")
        else: print("teşhis: API anahtarı bu ortamda TANINMIYOR (yanlış kutuda ya da başka ortamın anahtarı)")
    except Exception as ex: print("teşhis yapılamadı:", type(ex).__name__)


class HataBinance(Exception):
    def __init__(self, kod, msg): super().__init__(f"{kod}: {msg}"); self.kod = kod


def _yuvarla(x, adim, asagi=True):
    a = Decimal(str(adim)); q = (Decimal(str(x)) / a).to_integral_value(ROUND_DOWN if asagi else ROUND_HALF_UP) * a
    return format(q.normalize(), "f")


class Hesap:
    """Binance tarafı: sembol kuralları, mod, emirler. API çağrıları tek yerden (testlerde sahte istemci verilir)."""

    def __init__(self, B):
        self.B = B; self._sem = None; self._cift = None

    def semboller(self):
        if self._sem is None:
            self._sem = {}
            for s in self.B.istek("GET", "/fapi/v1/exchangeInfo", imzali=False).get("symbols", []):
                if s.get("status") != "TRADING" or s.get("contractType") != "PERPETUAL" or s.get("quoteAsset") != "USDT": continue
                f = {x["filterType"]: x for x in s.get("filters", [])}
                self._sem[s["symbol"]] = {"adim": float((f.get("MARKET_LOT_SIZE") or f.get("LOT_SIZE") or {}).get("stepSize", 1)),
                                          "min_adet": float((f.get("LOT_SIZE") or {}).get("minQty", 0)),
                                          "tik": float((f.get("PRICE_FILTER") or {}).get("tickSize", 0.0001)),
                                          "min_tutar": float((f.get("MIN_NOTIONAL") or {}).get("notional", 5))}
        return self._sem

    def cift_mod(self):
        """Hedge (çift yönlü) mod: aynı coinde iki kaynak ters yönde olsa da birbirini kapatmaz. Açılamazsa tek yönlü modla devam."""
        if self._cift is None:
            try:
                self._cift = bool(self.B.istek("GET", "/fapi/v1/positionSide/dual").get("dualSidePosition"))
                if not self._cift:
                    self.B.istek("POST", "/fapi/v1/positionSide/dual", {"dualSidePosition": "true"}); self._cift = True
            except HataBinance:
                pass
            # 18.12.2026 (maliyet): komisyonu BNB ile öde (USDⓈ-M vadelide %10 indirim; cüzdanda BNB yoksa borsa USDT keser). Hata işlemi engellemez.
            try:
                if not self.B.istek("GET", "/fapi/v1/feeBurn").get("feeBurn"): self.B.istek("POST", "/fapi/v1/feeBurn", {"feeBurn": "true"})
            except Exception:
                pass
        return bool(self._cift)

    def isaret(self, sem):
        return float(self.B.istek("GET", "/fapi/v1/premiumIndex", {"symbol": sem}, imzali=False)["markPrice"])

    def bakiye(self):
        for a in self.B.istek("GET", "/fapi/v2/balance"):
            if a.get("asset") == "USDT": return float(a.get("balance", 0)), float(a.get("availableBalance", 0))
        return 0.0, 0.0

    def pozisyonlar(self):
        return {(x["symbol"], x.get("positionSide", "BOTH")): float(x["positionAmt"]) for x in self.B.istek("GET", "/fapi/v2/positionRisk")}

    def _ps(self, yon):
        return ("LONG" if yon > 0 else "SHORT") if self.cift_mod() else "BOTH"

    def ac(self, sem, yon, adet, kaldirac):
        try: self.B.istek("POST", "/fapi/v1/marginType", {"symbol": sem, "marginType": "ISOLATED"})
        except HataBinance as h:
            if h.kod != -4046: raise          # -4046: zaten izole
        self.B.istek("POST", "/fapi/v1/leverage", {"symbol": sem, "leverage": int(kaldirac)})
        return self.B.istek("POST", "/fapi/v1/order", {"symbol": sem, "side": "BUY" if yon > 0 else "SELL", "type": "MARKET", "quantity": adet,
                                                        "positionSide": self._ps(yon), "newOrderRespType": "RESULT"})

    def kapat(self, sem, yon, adet):
        p = {"symbol": sem, "side": "SELL" if yon > 0 else "BUY", "type": "MARKET", "quantity": adet, "positionSide": self._ps(yon), "newOrderRespType": "RESULT"}
        if not self.cift_mod(): p["reduceOnly"] = "true"
        return self.B.istek("POST", "/fapi/v1/order", p)

    def stop_koy(self, sem, yon, adet, fiyat):
        p = {"algoType": "CONDITIONAL", "symbol": sem, "side": "SELL" if yon > 0 else "BUY", "type": "STOP_MARKET", "quantity": adet,
             "triggerPrice": fiyat, "workingType": "MARK_PRICE", "priceProtect": "true", "positionSide": self._ps(yon)}
        if not self.cift_mod(): p["reduceOnly"] = "true"
        return self.B.istek("POST", "/fapi/v1/algoOrder", p).get("algoId")

    def dolum(self, sem, yon, bas_ms):
        """bas_ms'den sonra pozisyonu kapatan yöndeki gerçek dolumlar → ortalama fiyat ya da None (stop piyasa emri kayabilir)."""
        try:
            T = self.B.istek("GET", "/fapi/v1/userTrades", {"symbol": sem, "startTime": int(bas_ms), "limit": 100})
            x = [t for t in T if t.get("side") == ("SELL" if yon > 0 else "BUY") and int(t.get("time", 0)) >= bas_ms]
            q = sum(float(t["qty"]) for t in x)
            return sum(float(t["price"]) * float(t["qty"]) for t in x) / q if q > 0 else None
        except Exception:
            return None

    def net_kar(self, sem, bas_ms):
        """bas_ms'den bu yana sembolün NET sonucu: gerçekleşen kâr + komisyon + fonlama (Binance gelir kaydı) → $ ya da None."""
        try:
            T = self.B.istek("GET", "/fapi/v1/income", {"symbol": sem, "startTime": int(bas_ms), "limit": 1000})
            x = [float(t["income"]) for t in T if t.get("incomeType") in ("REALIZED_PNL", "COMMISSION", "FUNDING_FEE")]
            return round(sum(x), 4) if x else None
        except Exception:
            return None

    def stop_iptal(self, algo_id):
        try: self.B.istek("DELETE", "/fapi/v1/algoOrder", {"algoId": algo_id})
        except HataBinance: pass

    def stop_durum(self, algo_id):
        try: return self.B.istek("GET", "/fapi/v1/algoOrder", {"algoId": algo_id}).get("algoStatus")
        except HataBinance: return None


def _ort_fiyat(cevap, yedek):
    try:
        f = float(cevap.get("avgPrice") or 0)
        return f if f > 0 else yedek
    except Exception:
        return yedek


def _ms_(z):
    try: return int(dt.datetime.fromisoformat(str(z).replace("Z", "+00:00")).timestamp() * 1000)
    except Exception: return int(time.time() * 1000) - 7 * 86400_000


def _sembol(baz, sem):
    """Spot adı → Binance USDT-M sürekli sözleşmesi ve fiyat çarpanı: BTC → BTCUSDT (1); PEPE → 1000PEPEUSDT (1000); BABYDOGE → 1MBABYDOGEUSDT."""
    for on, c in (("", 1), ("1000", 1000), ("1000000", 1_000_000), ("1M", 1_000_000)):
        if f"{on}{baz}USDT" in sem: return f"{on}{baz}USDT", c
    return None, 1


class _Kaynaklar(dict):
    eksik = ()   # bu tur defteri OKUNAMAYAN kaynaklar (şifre / ağ / dosya yok)


def kaynak_pozisyonlari(oku, YK):
    """{anahtar: (kaynak, p, yönetici durumu)} — kripto vadeli oto hesaplarının açık pozisyonları.
    12.12.2026: defteri okunamayan kaynak .eksik'e yazılır; o kaynağın aynaları "kaynak kapattı" sayılıp borsada KAPATILMAZ
    (önceden okunamayan defter = boş defter → borsadaki bütün aynalar tek turda piyasadan kapanırdı)."""
    out = _Kaynaklar(); eksik = []
    try: import strateji_yoneticisi as SY; ELLE = SY.ELLE
    except Exception: ELLE = {}
    for kay in [k.strip() for k in ayar("KAYNAK").split(",") if k.strip()]:
        try: S = oku(f"oto/{kay}_kripto_vadeli.json")
        except Exception: S = None
        if not isinstance(S, dict) or "acik" not in S:
            eksik.append(kay); continue
        d = (ELLE.get(f"{kay}_kripto_vadeli") or (None,))[0] or ((YK.get(f"{kay}_kripto_vadeli") or {}).get("durum")) or "aktif"
        for p in S.get("acik") or []: out[f"{kay}|{p['id']}"] = (kay, p, d)
    out.eksik = tuple(eksik)
    return out


def tur(H, oku, D, simdi, ol=None):
    """Bir aynalama turu. D: defter (yerinde güncellenir). → olay listesi (Telegram için). Hata olursa o ana dek yapılanlar D ve ol'da kalır."""
    ol = [] if ol is None else ol
    D.setdefault("baslama", simdi.isoformat(timespec="minutes")); D.setdefault("poz", {}); D.setdefault("kapali", []); D.setdefault("gorulen", [])
    YK = (oku("yonetim/kararlar.json") or {}).get("hesaplar") or {}
    K = kaynak_pozisyonlari(oku, YK)
    sem = H.semboller()
    bakiye, kullanilabilir = H.bakiye()
    D.setdefault("bakiye0", bakiye)
    canli = H.pozisyonlar()
    # 1) mevcut aynalar: borsada stop çalıştı mı, kaynak kapandı / kısmi kâr aldı / stop taşıdı mı
    for k, m in list(D["poz"].items()):
        st = H.stop_durum(m["stop_id"]) if m.get("stop_id") else None
        ps = H._ps(m["yon"]); miktar = abs(canli.get((m["sem"], ps), 0.0))
        if st in ("TRIGGERED", "FINISHED") or miktar == 0:
            # 12.12.2026: gerçek dolum fiyatı (stop piyasa emri kayabilir); okunamazsa stop seviyesi
            f = H.dolum(m["sem"], m["yon"], m.get("son_kapat_ms") or _ms_(m["acilis"])) or m["stop"]
            kar = m.get("gerceklesen", 0) + (f - m["giris"]) * m["yon"] * m["adet"]   # kademeli alınan kâr dahil
            D["kapali"].append({**m, "kapanis": simdi.isoformat(timespec="minutes"), "kar_net": H.net_kar(m["sem"], _ms_(m["acilis"]) - 60_000), "cikis": f, "kar": round(kar, 4), "sebep": "borsada stop"})
            ol.append({"tip": "kapandi", **m, "cikis": f, "kar": kar, "sebep": "borsada stop"}); del D["poz"][k]; continue
        src = K.get(k)
        if src is None and m.get("kaynak") in K.eksik:   # kaynağın defteri bu tur okunamadı: bilinmiyor, dokunma (borsadaki stop korur)
            if not any(o.get("tip") == "uyari" and "okunamadı" in str(o.get("metin")) for o in ol):
                ol.append({"tip": "uyari", "metin": f"{m['kaynak']} defteri okunamadı: aynalar bu tur değiştirilmedi (borsadaki stoplar duruyor)"})
            continue
        if src is None:   # kaynak kapattı
            s0 = sem.get(m["sem"]) or {"adim": 1}
            try: r = H.kapat(m["sem"], m["yon"], _yuvarla(m["adet"], s0["adim"]))
            except HataBinance as h:
                if miktar > 0: raise                          # pozisyon duruyor ve kapanmadı: tur durur, defter kaydedilir, sonraki tur yeniden dener
                r = {}                                        # borsada zaten kapanmış
            H.stop_iptal(m["stop_id"])
            f = _ort_fiyat(r, H.isaret(m["sem"])); kar = m.get("gerceklesen", 0) + (f - m["giris"]) * m["yon"] * m["adet"]
            D["kapali"].append({**m, "kapanis": simdi.isoformat(timespec="minutes"), "kar_net": H.net_kar(m["sem"], _ms_(m["acilis"]) - 60_000), "cikis": f, "kar": round(kar, 4), "sebep": "kaynak kapattı"})
            ol.append({"tip": "kapandi", **m, "cikis": f, "kar": kar, "sebep": "kaynak hesap kapattı"}); del D["poz"][k]; continue
        _, p, _ = src; s = sem.get(m["sem"]) or {"adim": 1, "tik": 0.0001}
        hedef = float(_yuvarla(m["adet0"] * (p.get("kalan") if p.get("kalan") is not None else 1.0), s["adim"]))
        yeni_stop = __import__("kv_masa").borsa_stopu(p)   # kapanış stoplu strateji (FiboAyna): borsada felaket sınırı
        if yeni_stop: yeni_stop = yeni_stop * m.get("carpan", 1)   # kaynak birimi → sözleşme birimi (1000PEPE gibi)
        if hedef < m["adet"] - 1e-12 and hedef >= 0:
            az = float(_yuvarla(m["adet"] - hedef, s["adim"]))
            # 12.12.2026: kısmi kapanış Binance alt sınırının (en az adet / tutar) altındaysa reddedilir ve tur yarıda kalırdı (sonraki
            # pozisyonların stopu taşınmaz, yeni işlem açılmaz; her turda tekrar). Kalan da alt sınırın altına düşecekse hepsi kapatılır; değilse
            # bu kısmi kapanış atlanır (stop yine korur). Hata olursa not düşülür, tur devam eder.
            try: fx = H.isaret(m["sem"])
            except HataBinance: fx = m["giris"]
            mn_a, mn_t = s.get("min_adet", 0), s.get("min_tutar", 5)
            if az > 0 and hedef > 0 and (hedef < mn_a or hedef * fx < mn_t):
                az = float(_yuvarla(m["adet"], s["adim"]))   # geride alt sınırın altında (kapatılamaz) artık kalacak: hepsini kapat
            elif az > 0 and (az < mn_a or az * fx < mn_t):   # kısmi kapanış alt sınırın altında: atlanır (bir kez not; stop korur)
                if m.get("atlanan_hedef") != hedef: ol.append({"tip": "not", "metin": f"{m['kod']}: kısmi kâr Binance alt sınırının altında, atlandı (stop koruyor)"})
                m["atlanan_hedef"] = hedef; az = 0.0
            if az > 0:
                try: r = H.kapat(m["sem"], m["yon"], _yuvarla(az, s["adim"]))
                except HataBinance as h_: ol.append({"tip": "not", "metin": f"{m['kod']}: kısmi kapanış reddedildi ({h_.kod})"}); r = None
            if az > 0 and r is not None:
                f = _ort_fiyat(r, H.isaret(m["sem"]))
                kar = (f - m["giris"]) * m["yon"] * az; m["adet"] = round(m["adet"] - az, 12); m["gerceklesen"] = round(m.get("gerceklesen", 0) + kar, 4)
                m["son_kapat_ms"] = int(time.time() * 1000) + 1000   # sonraki stop dolumu bu kısmi kapanışla karışmasın
                ol.append({"tip": "kar", **m, "cikis": f, "kar": kar, "pay": az / m["adet0"]})
        if m["adet"] <= 0:
            H.stop_iptal(m["stop_id"]); D["kapali"].append({**m, "kapanis": simdi.isoformat(timespec="minutes"), "kar_net": H.net_kar(m["sem"], _ms_(m["acilis"]) - 60_000), "kar": m.get("gerceklesen", 0), "sebep": "kademeli kapandı"})
            del D["poz"][k]; continue
        # stop yeniden konur: seviye değiştiyse ya da pozisyon GERÇEKTEN küçüldüyse (hedefe göre değil: atlanan kısmi kapanışta her tur yeniden konmasın)
        if (yeni_stop and abs(yeni_stop - m["stop"]) > s["tik"] / 2) or m["adet"] < m.get("stop_adet", m["adet"]) - 1e-12:
            fs = float(_yuvarla(yeni_stop or m["stop"], s["tik"], asagi=False))
            try:
                yeni = H.stop_koy(m["sem"], m["yon"], _yuvarla(m["adet"], s["adim"]), fs)
            except HataBinance as h:
                yeni = None
                if (H.isaret(m["sem"]) - fs) * m["yon"] <= 0:   # fiyat yeni stopu çoktan geçmiş (emir hemen tetiklenirdi): piyasadan kapat
                    r = H.kapat(m["sem"], m["yon"], _yuvarla(m["adet"], s["adim"])); H.stop_iptal(m["stop_id"]); f = _ort_fiyat(r, H.isaret(m["sem"]))
                    kar = m.get("gerceklesen", 0) + (f - m["giris"]) * m["yon"] * m["adet"]
                    D["kapali"].append({**m, "kapanis": simdi.isoformat(timespec="minutes"), "kar_net": H.net_kar(m["sem"], _ms_(m["acilis"]) - 60_000), "cikis": f, "kar": round(kar, 4), "sebep": "stop seviyesi geçildi"})
                    ol.append({"tip": "kapandi", **m, "cikis": f, "kar": kar, "sebep": "stop seviyesi geçildi"}); del D["poz"][k]; continue
                ol.append({"tip": "not", "metin": f"stop taşınamadı ({h.kod}), eski stop duruyor"})
            if yeni: H.stop_iptal(m["stop_id"]); m["stop_id"] = yeni; m["stop"] = fs; m["stop_adet"] = m["adet"]
    # 2) yeni pozisyonlar
    sinir_alti = bakiye < D["bakiye0"] * (1 - ayar("ZARAR_SINIRI"))
    if sinir_alti and not D.get("sinir_uyari"):
        D["sinir_uyari"] = simdi.isoformat(timespec="minutes"); ol.append({"tip": "uyari", "metin": "bakiye zarar sınırının altında: yeni işlem açılmıyor"})
    gorulen = set(D["gorulen"]); bas = _t(D["baslama"])
    try:
        _yeni(H, K, D, sem, gorulen, bas, simdi, ol, bakiye, kullanilabilir, sinir_alti, oku)
    finally:
        D["gorulen"] = sorted(gorulen)[-3000:]; D["kapali"] = D["kapali"][-1000:]
        D["bakiye"] = bakiye; D["zaman"] = simdi.isoformat(timespec="minutes"); D["ortam"] = H.B.ortam
        try: _anlik(H, D)
        except Exception as ex: print("anlık K/Z okunamadı:", type(ex).__name__)
    return ol


def _anlik(H, D):
    """19.12.2026: açık aynaların anlık durumu (uygulama kartı için): borsanın işaret fiyatı ve gerçekleşmemiş K/Z.
    K/Z ayna başına işaret fiyatından hesaplanır (aynı coinde iki ayna aynı yönde olsa da borsanın toplam rakamı iki kez sayılmasın).
    Hiçbir emir göndermez; okunamazsa kart eski haliyle kalır."""
    isaret = {}
    for x in H.B.istek("GET", "/fapi/v2/positionRisk") or []:
        try: f = float(x.get("markPrice") or 0)
        except (TypeError, ValueError): f = 0.0
        if f > 0: isaret[x["symbol"]] = f
    top = 0.0
    for m in D.get("poz", {}).values():
        f = isaret.get(m["sem"])
        if not f:
            try: f = H.isaret(m["sem"])
            except Exception: continue
        kz = (f - m["giris"]) * m["yon"] * m["adet"]
        m["isaret"] = f; m["kar_acik"] = round(kz, 4); top += kz
    D["kar_acik"] = round(top, 4); D["anlik_zaman"] = D.get("zaman")


def _yeni(H, K, D, sem, gorulen, bas, simdi, ol, bakiye, kullanilabilir, sinir_alti, oku):
    """Kaynakta yeni açılan pozisyonları aynalar (tur'un 2. adımı)."""
    for k, (kay, p, durum) in K.items():
        if k in D["poz"] or k in gorulen: continue
        gorulen.add(k)
        ac_t = _t(p.get("acilis"))
        if not ac_t or ac_t < bas or (simdi - ac_t).total_seconds() > ayar("GEC_SAAT") * 3600:
            continue                                            # başlamadan önce ya da çok önce açılmış: aynalanmaz
        def atla(neden): ol.append({"tip": "atlandi", "kaynak": kay, "kod": p["kod"], "neden": neden})
        if H.B.ortam == "gercek" and kay == "kvmasa":   # 12.12.2026: D["ortam"] ilk gerçek turda henüz yoktu → kapı atlanabilirdi
            hz, eksik = __import__("kv_masa").binance_hazir(oku)
            if not hz: atla("masa kapıları geçilmedi: " + "; ".join(eksik[:3])); continue
        if sinir_alti: atla("zarar sınırı"); continue
        if durum in ("kapalı", "askıda"): atla(f"yönetici: {durum}"); continue
        if len(D["poz"]) >= int(ayar("BUTCE") // ayar("TEMINAT")): atla("en çok pozisyon sayısı dolu"); continue
        if kullanilabilir < ayar("TEMINAT") * 1.05: atla("kullanılabilir bakiye yetersiz"); continue
        if "@OKX" in str(p["kod"]): atla("yalnız OKX'te işlem gören coin (Binance'teki aynı adlı parite farklı olabilir)"); continue
        sm, crp = _sembol(str(p["kod"]).split("/")[0].upper(), sem)   # 12.12.2026: PEPE → 1000PEPEUSDT (fiyat × 1000) gibi paket sözleşmeler
        s = sem.get(sm) if sm else None
        if not s: atla("Binance'te vadelisi yok"); continue
        yon = -1 if (p.get("yon") or 1) < 0 else 1
        kal = max(1, min(int(p.get("kaldirac") or 3), int(ayar("MAKS_KALDIRAC"))))
        f = H.isaret(sm); stop = __import__("kv_masa").borsa_stopu(p)
        if not stop and p.get("risk_yuzde") and p.get("giris"): stop = p["giris"] * (1 - yon * p["risk_yuzde"])
        stop = stop * crp if stop else stop   # kaynak (spot birimi) → sözleşme birimi
        if not stop or (f - stop) * yon <= 0: atla("fiyat stopu geçmiş"); continue
        if abs(f / stop - 1) * kal >= 0.8: kal = max(1, int(0.8 / abs(f / stop - 1)))     # stop tasfiyeden önce gelmeli
        # stop gelirse kayıp en çok bütçenin %2'si (oto_sanal.RISK_MAKS ile aynı kural); teminat en çok TEMINAT
        # 12.12.2026: kaynak pozisyonun kendi riski (masa: ≈4 $) esas; yoksa eski kural. Hep bütçenin %2'si ve 10 $ ile sınırlı.
        risk_usd = min(float(p.get("risk_usd") or 1e9), 0.02 * max(bakiye, ayar("BUTCE") * 0.5), __import__("oto_sanal").VADELI_RISK_USD)
        if H.B.ortam == "gercek":   # 18.12.2026 KADEMELİ GERÇEK PARA: ilk işlemler küçük riskle; canlı sonuç testi doğruladıkça büyür
            kd_, kn_ = kademe(D); risk_usd *= kd_
        teminat = min(ayar("TEMINAT"), risk_usd / (abs(f / stop - 1) * kal))
        adet = _yuvarla(teminat * kal / f, s["adim"])
        if float(adet) < s["min_adet"] or float(adet) * f < s["min_tutar"]: atla("tutar Binance alt sınırının altında"); continue
        try:
            r = H.ac(sm, yon, adet, kal)
        except HataBinance as h:
            atla(f"emir reddedildi ({h.kod})"); continue
        giris = _ort_fiyat(r, f); fs = float(_yuvarla(stop, s["tik"], asagi=False))
        try:
            sid = H.stop_koy(sm, yon, adet, fs)
        except HataBinance as h:
            try: H.kapat(sm, yon, adet); atla(f"stop konamadı ({h.kod}): pozisyon hemen kapatıldı"); continue
            except HataBinance as h2:   # kapatma da olmadı: stopsuz kayıt (sonraki turda kaynak kapanınca / yeniden denenir), uyarı
                sid = None; ol.append({"tip": "uyari", "metin": f"{p['kod']}: stop konamadı ({h.kod}) ve kapatılamadı ({h2.kod}) — elle kontrol edin"})
        m = {"kaynak": kay, "id": p["id"], "kod": p["kod"], "sem": sm, "carpan": crp, "yon": yon, "kaldirac": kal, "adet": float(adet), "adet0": float(adet), "giris": giris, "risk_usd": round(risk_usd, 3), "ortam": H.B.ortam,
             "stop": fs, "stop_id": sid, "stop_adet": float(adet), "acilis": simdi.isoformat(timespec="minutes"), "teminat": round(teminat, 2)}
        D["poz"][k] = m; kullanilabilir -= teminat; ol.append({"tip": "acildi", **m})


def telegram(ol, D):
    olay = [o for o in ol if o["tip"] in ("acildi", "kar", "kapandi", "uyari")]
    if not olay: return
    import kart as K, tg, oto_bildirim as OB
    ortam = {"testnet": "TEST (sahte para)", "demo": "DEMO (sahte para)", "gercek": "GERÇEK HESAP"}[D.get("ortam", "testnet")]
    sat = []
    for o in olay:
        if o["tip"] == "uyari": sat.append({"sol": "Uyarı", "nokta": K.C["kirmizi"], "alt": o["metin"]}); continue
        y = ("AL" if o["yon"] > 0 else "SAT") + f" {o['kaldirac']}x"
        if o["tip"] == "acildi":
            sat.append({"sol": f"{OB._kod(o['kod'])} {y}", "sag": f"${o['teminat']:.0f} teminat", "nokta": K.C["yesil"], "logo": (o["kod"], "kripto"),
                        "alt": f"AÇILDI · giriş {OB._sayi(o['giris'] / o.get('carpan', 1))} · borsada stop {OB._sayi(o['stop'] / o.get('carpan', 1))} · kaynak {OB.KAYNAK.get(o['kaynak'], o['kaynak'])}"})
        else:
            k = o.get("kar") or 0
            if o["tip"] == "kapandi":   # Binance gelir kaydındaki NET sonuç (komisyon + fonlama dahil) varsa o gösterilir
                kn = next((x.get("kar_net") for x in reversed(D.get("kapali") or []) if x.get("id") == o.get("id") and x.get("kaynak") == o.get("kaynak")), None)
                if kn is not None: k = kn
            sat.append({"sol": f"{OB._kod(o['kod'])} {y}", "sag": ("+" if k >= 0 else "−") + f"${abs(k):.2f}", "sag_renk": K.C["yesil"] if k >= 0 else K.C["kirmizi"],
                        "nokta": K.C["altin"] if o["tip"] == "kar" else (K.C["yesil"] if k >= 0 else K.C["kirmizi"]), "logo": (o["kod"], "kripto"),
                        "alt": ("KÂR ALINDI · %" + f"{o['pay'] * 100:.0f} kapandı" if o["tip"] == "kar" else f"KAPANDI · {o.get('sebep', '')}") + f" · {OB._sayi((o.get('cikis') or 0) / o.get('carpan', 1))}"})
    yol = "binance_kart.png"
    K.bildirim_karti(f"BINANCE  ·  {ortam}", f"{len(olay)} işlem", f"Bakiye ${D.get('bakiye', 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
                     [{"baslik": "BINANCE VADELİ", "satirlar": sat[:12]}], yol, not_=f"Sistemin kripto vadeli sinyalleri; işlem başı {ayar('TEMINAT'):.0f} USDT teminat, stoplar borsada.")
    b = tg.Bot("binance"); b.foto(yol, f"🟡 <b>Binance · {ortam}</b> · {len(olay)} olay", f"binance_{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M}", 24 * 14, sesli=True); b.kaydet()


def calistir(cikti):
    import re
    # telefondan kopyalanan anahtarda görünmeyen karakter / boşluk / satır sonu kalabiliyor: yalnız yazdırılabilir ASCII tutulur
    temiz = lambda v: re.sub(r"[^\x21-\x7e]", "", v or "")
    key, gizli = temiz(os.environ.get("BINANCE_KEY")), temiz(os.environ.get("BINANCE_SECRET"))
    if len(key) != len((os.environ.get("BINANCE_KEY") or "").strip()) or len(gizli) != len((os.environ.get("BINANCE_SECRET") or "").strip()):
        print("Binance anahtarında görünmeyen karakter vardı, temizlendi (uzunluklar:", len(key), len(gizli), ")")
    if not key or not gizli: print("Binance anahtarı tanımlı değil: gerçek hesap aynalaması kapalı."); return
    if not __import__("sifre").sifre():
        print("FIBO_SIFRE yok: gerçek hesap defteri şifrelenemez, açık depoya yazılmasın diye çalışılmadı."); return
    import plan as PL
    PL.DIZIN[:] = [d for d in (cikti, os.environ.get("DURUM_KLON", "")) if d and os.path.isdir(d)]
    D = PL.al(DEFTER) or {}
    # 12.12.2026: defter yayını çakışmada başarısız olabiliyor (8 deneme; 19:15'te oldu) → sonraki tur ESKİ defteri okuyup borsadaki
    # pozisyonu bilmeyebilirdi. Oracle'ın kalıcı diskinde şifreli yedek: yayındakinden yeniyse o kullanılır.
    YEREL = os.environ.get("BINANCE_YEREL", "/home/runner/kk-durum/binance_defter.enc")
    try:
        if os.path.exists(YEREL):
            Y = __import__("sifre").acik(json.load(open(YEREL, encoding="utf-8")))
            if isinstance(Y, dict) and str(Y.get("_yazildi") or "") > str(D.get("_yazildi") or ""):
                print("Binance defteri: yerel yedek yayındakinden yeni (son yayın başarısız olmuş), yedek kullanılıyor"); D = Y
    except Exception as ex: print("yerel defter yedeği okunamadı:", type(ex).__name__)
    ortam = (os.environ.get("BINANCE_ORTAM") or "testnet").strip()
    H = Hesap(Binance(key, gizli, ortam))
    ol = []
    try:
        tur(H, PL.al, D, dt.datetime.now(dt.timezone.utc), ol)
    except HataBinance as h:
        print("Binance hatası:", str(h)[:160])   # hata metni (ör. bölge engeli, geçersiz anahtar); tutar / bakiye günlüğe yazılmaz
        if h.kod in (-2015, -2014, -1022): teshis(key, gizli, ortam)
        if not ol and not D.get("poz"): return
        # 12.12.2026: tur yarıda kesildiyse de o ana dek açılan / kapanan pozisyonlar deftere yazılır (yoksa borsada izlenmeyen pozisyon kalabilir)
    os.makedirs(os.path.join(cikti, "gercek"), exist_ok=True)
    D["_yazildi"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    json.dump(D, open(os.path.join(cikti, DEFTER), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    try:   # şifreli yerel yedek (yayın başarısız olsa da bir sonraki tur doğru defterle başlasın)
        os.makedirs(os.path.dirname(YEREL), exist_ok=True)
        open(YEREL, "wb").write(__import__("sifre").sifrele_bayt(json.dumps(D, ensure_ascii=False, separators=(",", ":")).encode()))
    except Exception as ex: print("yerel defter yedeği yazılamadı:", type(ex).__name__)
    print(f"Binance ({ortam}): {len(D['poz'])} açık, bu tur {sum(o['tip'] == 'acildi' for o in ol)} açıldı, {sum(o['tip'] == 'kapandi' for o in ol)} kapandı")
    try: telegram(ol, D)
    except Exception as ex: print("Binance kartı gönderilemedi:", type(ex).__name__, file=sys.stderr)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti")
