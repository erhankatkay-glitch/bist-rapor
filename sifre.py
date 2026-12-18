# -*- coding: utf-8 -*-
"""FiboAyna çıktılarının şifrelenmesi (açık depoda kimse okuyamasın; yalnız şifreyi bilen uygulama açar).

Şifre kullanıcınındır: GitHub Secrets'ta FIBO_SIFRE adıyla durur, telefonda uygulamaya bir kez girilir. Koda / depoya yazılmaz.
Yöntem: PBKDF2-SHA256 (250.000 tur, rastgele tuz) ile anahtar → AES-256-GCM (rastgele 12 baytlık iv). Tarayıcıdaki WebCrypto ile
aynı: docs/index.html bu zarfı açar. Zarf: {"kk_sifreli": 1, "iter": …, "tuz": b64, "iv": b64, "veri": b64}.
FIBO_SIFRE tanımlı değilse hiçbir şey şifrelenmez (eski davranış), şifreli dosya gelirse olduğu gibi bırakılır.

Kullanım: python sifre.py coz <klasör>     → klasördeki şifreli zarfları yerinde açar (iş akışında klonlanan önceki durum için)
          python sifre.py sifrele <klasör> → korunan dosyaları yerinde şifreler"""
import base64
import fnmatch
import json
import os
import sys

TUR = 250_000
KORUNAN = ("fibo/bist.json", "fibo/abd.json", "fibo/kripto.json", "fibo/emtia.json", "fibo/ana.json", "fibo/kayit_*.json",
           "oto/fibo_*.json", "oto/fibomodel_*.json", "model/fibo_*.json", "arsiv/fibo_*.json", "arsiv/fibomodel_*.json", "ekip10/*.json", "plan/fibo_*.json", "gercek/*.json",
           "oto/kvmasa_*.json", "fibo/canli_*.json")   # 18.12.2026: canlı mumla FiboAyna çizimi (TradingView ile aynı an)   # 12.12.2026: ekip FiboAyna sinyalleriyle de işlem açar → defteri FiboAyna giriş / stop / hedef seviyelerini içerir


def sifre():
    return os.environ.get("FIBO_SIFRE", "").strip()


def korunan(goreli):
    g = goreli.replace(os.sep, "/").lstrip("./")
    return any(fnmatch.fnmatch(g, k) for k in KORUNAN)


def _anahtar(s, tuz, tur=TUR):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=tuz, iterations=tur).derive(s.encode("utf-8"))


_ONBELLEK = {}


def sifrele_bayt(veri, s=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    s = s or sifre(); tuz = os.urandom(16); iv = os.urandom(12)
    sif = AESGCM(_anahtar(s, tuz)).encrypt(iv, veri, None)
    b = lambda x: base64.b64encode(x).decode()
    return json.dumps({"kk_sifreli": 1, "iter": TUR, "tuz": b(tuz), "iv": b(iv), "veri": b(sif)}, separators=(",", ":")).encode()


def zarf_mi(o):
    return isinstance(o, dict) and o.get("kk_sifreli") == 1 and "veri" in o


def coz(o, s=None):
    """Zarfsa açar (JSON nesnesi döner); değilse aynen döner. Şifre yoksa / yanlışsa iş DURUR (SystemExit): açılamayan bir
    defteri boş sanıp sıfırdan yazmak geçmişi silerdi."""
    if not zarf_mi(o): return o
    s = s or sifre()
    if not s: raise SystemExit("Şifreli FiboAyna dosyası var ama FIBO_SIFRE tanımlı değil (GitHub Secrets).")
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise SystemExit("Şifreli FiboAyna dosyası açılamadı: 'cryptography' paketi kurulu değil (requirements.txt).")
    try:
        tuz = base64.b64decode(o["tuz"]); k = (s, o["tuz"], o.get("iter", TUR))
        if k not in _ONBELLEK: _ONBELLEK[k] = _anahtar(s, tuz, o.get("iter", TUR))
        return json.loads(AESGCM(_ONBELLEK[k]).decrypt(base64.b64decode(o["iv"]), base64.b64decode(o["veri"]), None))
    except Exception:
        raise SystemExit("Şifreli FiboAyna dosyası açılamadı: FIBO_SIFRE yanlış ya da değişmiş.")


acik = coz   # okuyucular için kısa ad: veri = sifre.acik(r.json())


def _dosyalar(klasor):
    for kok, _, ds in os.walk(klasor):
        for d in ds:
            if d.endswith(".json"):
                yol = os.path.join(kok, d); yield yol, os.path.relpath(yol, klasor)


def coz_klasor(klasor):
    n = 0
    if not os.path.isdir(klasor): return 0
    for yol, _ in _dosyalar(klasor):
        try:
            with open(yol, "rb") as f:
                bas = f.read(20)
            if b"kk_sifreli" not in bas: continue
            o = coz(json.load(open(yol, encoding="utf-8")))
            if o is not None:
                json.dump(o, open(yol, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":")); n += 1
        except Exception as x:
            print("çözülemedi:", yol, x, file=sys.stderr)
    print(f"Şifreli dosyalar açıldı: {n}")
    return n


def sifrele_klasor(klasor, yalniz=None):
    """Korunan dosyaları yerinde şifreler. yalniz: göreli yol önekleri (yayınlanan birimler)."""
    if not sifre(): return 0
    n = 0
    for yol, gor in _dosyalar(klasor):
        if not korunan(gor): continue
        if yalniz is not None and not any(gor.replace(os.sep, "/").startswith(y.replace(os.sep, "/")) for y in yalniz): continue
        veri = open(yol, "rb").read()
        if b"kk_sifreli" in veri[:20]: continue
        open(yol, "wb").write(sifrele_bayt(veri)); n += 1
    print(f"Şifrelenen FiboAyna dosyası: {n}")
    return n


if __name__ == "__main__":
    if len(sys.argv) < 3: raise SystemExit(__doc__)
    {"coz": coz_klasor, "sifrele": sifrele_klasor}[sys.argv[1]](sys.argv[2])
