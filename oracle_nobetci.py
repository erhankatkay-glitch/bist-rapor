# -*- coding: utf-8 -*-
"""ORACLE NÖBETÇİSİ (12.12.2026) — dış zamanlayıcı (cron-job.org) ve kişisel erişim anahtarı GEREKMEZ.
GitHub, "*/5" zamanlamasını pratikte saatte bire indiriyor. Kullanıcının ücretsiz Oracle sunucusundaki çalıştırıcıda uzun süren bu iş,
her NOBET_DK dakikada bir:
  1) oto hesap turunu (oto_sanal.yml) GitHub'ın iş anahtarıyla (GITHUB_TOKEN, actions: write) tetikler,
  2) tur bitince Binance aynalamasını (binance_vadeli.py) + Binance işaret fiyatlarını (binance_mum.py isaret) çalıştırıp yayınlar
     (tek çalıştırıcı başka işle bloklanmasın diye aynalama bu işin İÇİNDE),
  3) saatte bir Binance vadeli listesi + eksik coin mumlarını (binance_mum.py tam) yeniler.
~5 sa 40 dk sonra çıkar; saatlik zamanlama bir sonrakini sıraya koyduğu için hemen yenisi başlar (kesintisiz).
Kullanım: python oracle_nobetci.py"""
import datetime as dt
import os
import shutil
import subprocess
import sys
import time

import requests

REPO = os.environ.get("GITHUB_REPOSITORY", "erhankatkay-glitch/bist-rapor")
TOK = os.environ.get("GH_TOKEN", "")
DK = int(os.environ.get("NOBET_DK", "10"))
SURE = int(os.environ.get("NOBET_SURE_DK", "340")) * 60
PY = sys.executable
H = {"Authorization": f"Bearer {TOK}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def log(*a): print(dt.datetime.now(dt.timezone.utc).strftime("%H:%M:%S"), *a, flush=True)


def oto_tetikle():
    """oto_sanal.yml'yi tetikler; bu turun çalışmasının kimliğini döndürür (bulamazsa None)."""
    t0 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=5)
    r = requests.post(f"https://api.github.com/repos/{REPO}/actions/workflows/oto_sanal.yml/dispatches", headers=H, json={"ref": "main"}, timeout=30)
    if r.status_code != 204: log("oto tetiklenemedi", r.status_code, r.text[:120]); return None
    for _ in range(18):   # çalışmanın görünmesini bekle (en çok 3 dk)
        time.sleep(10)
        try:
            R = requests.get(f"https://api.github.com/repos/{REPO}/actions/workflows/oto_sanal.yml/runs", headers=H,
                             params={"event": "workflow_dispatch", "per_page": 5}, timeout=30).json().get("workflow_runs", [])
            for x in R:
                if dt.datetime.fromisoformat(x["created_at"].replace("Z", "+00:00")) >= t0: return x["id"]
        except Exception as ex: log("çalışma aranamadı", str(ex)[:80])
    return None


def bitmesini_bekle(rid, en_cok=22 * 60):
    bas = time.time()
    while time.time() - bas < en_cok:
        try:
            x = requests.get(f"https://api.github.com/repos/{REPO}/actions/runs/{rid}", headers=H, timeout=30).json()
            if x.get("status") == "completed": return x.get("conclusion")
        except Exception: pass
        time.sleep(20)
    return "zaman aşımı"


def calis(*a, sure=900):
    try: return subprocess.run([PY, *a], timeout=sure).returncode
    except Exception as ex: log("çalıştırılamadı", a, str(ex)[:80]); return -1


def aynala(tam):
    """Binance aynalaması + işaret fiyatları (+ saatte bir liste / mumlar) → tek yayın."""
    gh = os.environ["GH_URL"]
    subprocess.run(["rm", "-rf", "onceki", "cikti", "gecici"]); os.makedirs("gecici")
    os.environ["TMPDIR"] = os.path.abspath("gecici")   # yayinla.py süre aşımında öldürülünce ~300 MB'lık klonu /tmp'de kalıyordu → 21.12'de disk doldu, sunucu durdu
    r = subprocess.run(f'git clone -q --depth 1 --filter=blob:none --sparse --branch bulten "{gh}" onceki && '
                       'git -C onceki sparse-checkout set oto gercek yonetim degerlendirme vadeli_mum', shell=True)
    if r.returncode != 0: subprocess.run(f'git clone -q --depth 1 --branch bulten "{gh}" onceki', shell=True)
    os.environ["DURUM_KLON"] = "onceki"
    calis("binance_vadeli.py", "cikti", sure=600)
    calis("binance_mum.py", "cikti", "tam" if tam else "isaret", sure=600)
    if os.path.isdir("cikti") and os.listdir("cikti"):
        calis("yayinla.py", "cikti", f"Oracle nöbetçisi {dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H%M}", sure=900)


def main():
    if not TOK: log("GH_TOKEN yok"); return
    subprocess.run("find /tmp -maxdepth 1 -user $(id -un) -name 'tmp*' -mmin +60 -exec rm -rf {} +", shell=True)   # eski koşulardan kalan klonlar
    log("boş disk (GB):", round(shutil.disk_usage(".").free / 1e9, 1))
    bas = time.time(); son_saat = None
    while time.time() - bas < SURE:
        t = time.time()
        rid = oto_tetikle()
        if rid: log("oto turu", rid, "→", bitmesini_bekle(rid))
        saat = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d%H")
        aynala(tam=(saat != son_saat)); son_saat = saat
        kalan = DK * 60 - (time.time() - t)
        if time.time() - bas + max(0, kalan) >= SURE: break
        if kalan > 0: time.sleep(kalan)
    log("nöbet bitti; bir sonraki nöbetçi sırada")


if __name__ == "__main__":
    main()
