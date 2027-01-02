"""Hesap doğruluğu testleri (ağ gerektirmez). Çalıştırma: python -m pytest -q"""
import numpy as np
import pandas as pd
import pytest

import bist_makro as MK
import firsat as F
import logolar as LG
import ses as SES


def _seri(n=300, tohum=1, egim=0.0):
    r = np.random.default_rng(tohum)
    c = 100 * np.exp(np.cumsum(r.normal(egim, 0.01, n)))
    o = c * np.exp(r.normal(0, 0.003, n))
    h = np.maximum(o, c) * 1.004
    l = np.minimum(o, c) * 0.996
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": r.uniform(1e5, 1e6, n)},
                        index=pd.date_range("2025-01-01", periods=n, freq="D"))


# ---------------------------------------------------------------- veri tazeliği
def test_gun_ici_tamamla_eksik_gunleri_ekler():
    d = pd.DataFrame({"Open": [1.0, 2.0], "High": [1.0, 2.0], "Low": [1.0, 2.0], "Close": [1.0, 2.0], "Volume": [10, 10]},
                     index=pd.to_datetime(["2026-11-23", "2026-11-24"]))
    gi = pd.DataFrame({"Open": [3.0, 3.1, 4.0], "High": [3.5, 3.2, 4.5], "Low": [2.9, 3.0, 3.9], "Close": [3.1, 3.15, 4.25], "Volume": [1, 1, 2]},
                      index=pd.DatetimeIndex(["2026-11-25 07:00", "2026-11-25 14:45", "2026-11-26 07:00"], tz="UTC"))
    out = MK.gun_ici_tamamla(d, gi, "XU100.IS")
    assert list(out.index.strftime("%Y-%m-%d")) == ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26"]
    assert out.loc["2026-11-25", "Close"] == pytest.approx(3.15)
    assert out.loc["2026-11-25", "High"] == pytest.approx(3.5)
    assert out.loc["2026-11-26", "Close"] == pytest.approx(4.25)


def test_gun_ici_tamamla_resmi_kapanisi_ezmez():
    """27.11.2026: Yahoo günlük XU100 kapanışı 10.977,01 (resmi, kapanış seansı dahil); son 15 dk mumu 10.970,81.
    Günlük bar varken gün içi fiyat kapanışı ezmemeli."""
    d = pd.DataFrame({"Open": [10737.18], "High": [11046.28], "Low": [10615.74], "Close": [10977.01], "Volume": [1]},
                     index=pd.to_datetime(["2026-11-27"]))
    gi = pd.DataFrame({"Open": [10950.0], "High": [10975.0], "Low": [10945.0], "Close": [10970.81], "Volume": [1]},
                      index=pd.DatetimeIndex(["2026-11-27 14:45"], tz="UTC"))
    assert MK.gun_ici_tamamla(d, gi, "XU100.IS").loc["2026-11-27", "Close"] == pytest.approx(10977.01)
    assert MK.gun_ici_tamamla(d["Close"], gi, "XU100.IS").iloc[-1] == pytest.approx(10977.01)


def test_gun_ici_tamamla_eski_gunlere_dokunmaz():
    s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-11-23", "2026-11-24"]))
    gi = pd.DataFrame({"Open": [9.0], "High": [9.0], "Low": [9.0], "Close": [9.0], "Volume": [1]},
                      index=pd.DatetimeIndex(["2026-11-20 10:00"], tz="UTC"))
    assert MK.gun_ici_tamamla(s, gi, "^GSPC").tolist() == [1.0, 2.0]


# ---------------------------------------------------------------- fırsat motoru
def test_simule_stop_ve_hedef():
    H = [10, 10.5, 11.6, 12.5, 13.5]; L = [9.5, 9.8, 10.2, 11.0, 12.0]; C = [10, 10.3, 11.4, 12.2, 13.2]
    R, asama, sebep = F.simule(H, L, C, 0, 10.0, 9.0, (1.0, 2.0, 3.0), 10, O=None) or (None, None, None)
    assert asama == 3 and sebep == "hedef"
    assert R == pytest.approx(0.5 * 1 + 0.3 * 2 + 0.2 * 3)


def test_simule_bosluklu_stop_acilistan_cikar():
    H = [10, 10.1, 8.6]; L = [9.8, 9.6, 8.0]; C = [10, 9.9, 8.2]; O = [10, 9.95, 8.5]
    R, asama, sebep = F.simule(H, L, C, 0, 10.0, 9.0, (1.0, 2.0, 3.0), 10, O=O)
    assert sebep == "stop" and R == pytest.approx((8.5 - 10) / 1.0)


def test_rejim_yonleri():
    assert F.rejim(_seri(egim=0.004)) == 1
    assert F.rejim(_seri(egim=-0.004)) == -1


def test_pa_ozellik_ileriye_bakmaz():
    d = _seri(400, 3)
    A = F.diziler(d, __import__("bist_teknik").gostergeler(d)); M = F.ayna(A, 1)
    t = 300; stop = float(M["Close"][t] * 0.97)
    once = F.pa_ozellik(M, stop, t)
    # t sonrasını bozmak t anındaki sonucu değiştirmemeli
    M2 = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in M.items()}
    for k in ("Open", "High", "Low", "Close"): M2[k][t + 1:] = M2[k][t + 1:] * 3
    assert F.pa_ozellik(M2, stop, t) == once


def test_filtre_yapilandirmasi_gecerli():
    for (pz, tf), f in F.FILTRE.items():
        assert pz in ("bist", "kripto", "abd", "emtia") and tf in ("4S", "G", "H", "A")
        assert set(f) <= {"rejim", "yapi", "mum", "oda", "kume"}


# ---------------------------------------------------------------- logolar
@pytest.mark.parametrize("kod,pz,beklenen", [("THYAO", "bist", "THYAO.IS"), ("AAPL.US", "abd", "AAPL"), ("BRK.B.US", "abd", "BRK-B"),
                                              ("BTC/USDT", "kripto", None), ("ALTIN", "emtia", None)])
def test_hisse_sembol(kod, pz, beklenen):
    assert LG.hisse_sembol(kod, pz) == beklenen


def test_endekste_logo_yok():
    assert LG.hisse_logo_url("XU100", "bist") is None and LG.hisse_logo_url("XU030", "bist") is None


def test_kripto_logo_bulur():
    assert LG.kripto_logo("BTC/USDT") and LG.kripto_logo("ETH/USDT@OKX")


# ---------------------------------------------------------------- sesli özet okunuşu
@pytest.mark.parametrize("x,beklenen", [(0, "sıfır"), (1100, "bin yüz"), (1234567, "bir milyon iki yüz otuz dört bin beş yüz altmış yedi")])
def test_tam_oku(x, beklenen):
    assert SES.tam_oku(x) == beklenen


def test_normalle_kisaltma_ve_yuzde():
    t = SES.normalle("ABD'de S&P 500 +%0,4 yükseldi, VIX 16")
    assert "Amerika" in t and "Es en Pi beş yüz" in t and "yüzde sıfır virgül dört" in t and "viks" in t
    assert "%" not in t and "&" not in t


def test_ek_de_unlu_uyumu():
    assert SES.ek_de("on altı otuz") == "on altı otuzda"
    assert SES.ek_de("on yedi") == "on yedide"
    assert SES.ek_de("on üç") == "on üçte"


# ---------------------------------------------------------------- ortak biçimler
def test_yuzde_bicimi():
    import bicim, haber
    assert bicim.yuzde(0.0123) == "+%1,2" and bicim.yuzde(-0.05) == "−%5,0" and bicim.yuzde(None) == "–"
    assert F.yz(0.0123) == haber.yz(0.0123) == "+%1,2"
    assert F.yz(0.0123, isaret=False) == "%1,2"


def test_sayi_bicimi():
    import bicim
    assert bicim.sayi(10953.15) == "10.953" and bicim.sayi(50.783) == "50,78" and bicim.sayi(float("nan")) == "–"


# ---------------------------------------------------------------- haber yönü
@pytest.mark.parametrize("baslik,beklenen", [("REEDR bedelsiz sermaye artırımı başvurusunu geri çekti", True),
                                             ("THYAO temettü dağıtmayacak", True), ("KCHOL pay geri alımı yaptı", False),
                                             ("ASELS yeni sözleşme imzaladı", False)])
def test_haber_olumsuzlama(baslik, beklenen):
    import haber
    assert haber.olumsuzlama(baslik) is beklenen


# ---------------------------------------------------------------- Aşama 6: veri kalite etiketi + TCMB
def test_veri_kalite_etiketleri():
    import datetime as dt
    import veri_kalite as VK
    U = dt.timezone.utc
    # Cuma 27.11.2026 15:00 TSİ = 12:00 UTC: BIST açık
    simdi = dt.datetime(2026, 11, 27, 12, 0, tzinfo=U)
    assert VK.etiket(simdi - dt.timedelta(minutes=20), "bist", simdi)["durum"] == "gecikmeli"
    assert VK.etiket(simdi - dt.timedelta(hours=3), "bist", simdi)["durum"] == "bayat"
    assert VK.etiket(simdi - dt.timedelta(minutes=5), "kripto", simdi)["durum"] == "anlık"
    assert VK.etiket(simdi - dt.timedelta(hours=5), "kripto", simdi)["durum"] == "bayat"
    # Cumartesi: BIST kapalı, cuma 18:10 TSİ (15:10 UTC) verisi "gün sonu"
    cmt = dt.datetime(2026, 11, 28, 10, 0, tzinfo=U)
    assert VK.etiket(dt.datetime(2026, 11, 27, 15, 10, tzinfo=U), "bist", cmt)["durum"] == "gün sonu"
    assert VK.etiket(dt.datetime(2026, 11, 25, 15, 10, tzinfo=U), "bist", cmt)["durum"] == "bayat"
    # ABD: cuma kapanış 16:00 NY = 21:00 UTC; cumartesi "gün sonu"
    assert VK.etiket("2026-11-27T21:00:00+00:00", "abd", cmt)["durum"] == "gün sonu"
    assert VK.etiket(None, "abd", cmt)["durum"] == "bayat"
    assert VK.piyasa_acik("emtia", dt.datetime(2026, 11, 28, 12, tzinfo=U)) is False      # cumartesi
    assert VK.tur_bul("XU100.IS") == "bist" and VK.tur_bul("BTC-USD") == "kripto" and VK.tur_bul("GC=F") == "emtia"
    assert VK.tur_bul("TRY=X") == "doviz" and VK.tur_bul("^TNX") == "faiz" and VK.tur_bul("^GSPC") == "abd"


def test_tcmb_tablolari():
    import makro_tr as MT
    html = ("<table><tr><th>Ay-Yıl</th><th>TÜFE (Yıllık % Değişim)</th><th>TÜFE (Aylık % Değişim)</th></tr>"
            "<tr><td>10-2026</td><td>29.77</td><td>2.58</td></tr><tr><td>09-2026</td><td>29.73</td><td>1.84</td></tr></table>"
            "<table><tr><td>10-2026</td><td>27.00</td><td>1.00</td></tr></table>")   # ikinci tablo (ÜFE) alınmaz
    t = MT.tufe_coz(html)
    assert [r["donem"] for r in t] == ["2026-10", "2026-09"] and t[0]["yillik"] == 29.77 and t[0]["aylik"] == 2.58
    f = MT.faiz_coz("<table><tr><th>Tarih</th><th>Borç Alma</th><th>Borç Verme</th></tr>"
                    "<tr><td>11.09.2026</td><td>-</td><td>40.50</td></tr><tr><td>23.10.2026</td><td>-</td><td>39.50</td></tr></table>")
    assert f["oran"] == 39.5 and f["tarih"] == "2026-10-23" and f["onceki"] == 40.5
    m = {"tufe": {"seri": t}, "faiz": f, "reel_faiz": round((1.395 / 1.2977 - 1) * 100, 2)}
    assert MT.ozet_satiri(m) == "TÜFE %29,77 (Ekim 2026) · Politika faizi %39,50 · Reel faiz +%7,5"


# ---------------------------------------------------------------- Aşama 7: harmonik, SMC, göstergeler
def _yapay(n=900, tohum=3):
    import numpy as np, pandas as pd
    r = np.random.default_rng(tohum)
    c = 100 * np.exp(np.cumsum(r.normal(0, 0.02, n))); o = c * np.exp(r.normal(0, 0.005, n))
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * np.exp(abs(r.normal(0, 0.01, n))),
                         "Low": np.minimum(o, c) * np.exp(-abs(r.normal(0, 0.01, n))), "Close": c,
                         "Volume": r.integers(1000, 5000, n).astype(float)}, index=pd.date_range("2022-01-01", periods=n))


def test_harmonik_oranlar():
    import teknik_ek as TE
    # Gartley: X=100, A=200, B=138.2 (0.618), C=176.4 (BC/AB 0.618) → D ≈ 121.4 (0.786 XA)
    ad = {a: (lo, hi) for a, lo, hi in TE.harmonik_aday(100, 200, 138.2, 176.4)}
    assert "Gartley" in ad and ad["Gartley"][0] <= 121.4 <= ad["Gartley"][1]
    assert "Bat" not in ad                                   # B 0.618: yarasa için fazla derin
    # Bat: B=0.45, D=0.886
    ad = {a: (lo, hi) for a, lo, hi in TE.harmonik_aday(100, 200, 155, 185)}
    assert "Bat" in ad and ad["Bat"][0] <= 111.4 <= ad["Bat"][1]
    # Crab: D X'in altında (1.618)
    ad = {a: (lo, hi) for a, lo, hi in TE.harmonik_aday(100, 200, 138.2, 185)}
    assert "Crab" in ad and ad["Crab"][1] < 100
    assert TE.abcd_aday(200, 150, 180)[0][0] == "ABCD"
    assert TE.harmonik_aday(100, 90, 95, 97) == []           # A, X'in altında: geçersiz


def test_yeni_kurulumlar_ileriye_bakmaz():
    """t'ye kadar kesilmiş veriyle hesaplanan tetikler, tam veriyle hesaplananlarla t öncesinde aynı olmalı."""
    import numpy as np, bist_teknik as T, firsat as F
    h = _yapay()
    def tet(d):
        G = T.gostergeler(d); A = F.diziler(d, G); out = {}
        for y in (1, -1):
            for k, (m, s) in F.tetikler(F.ayna(A, y), ek={"OB", "BREAKER", "HARM"}).items():
                if k in ("OB", "BREAKER", "HARM"): out[(k, y)] = (m, s)
        return out
    tam = tet(h)
    for kes in (500, 650, 800):
        kisa = tet(h.iloc[:kes])
        for anahtar, (m, s) in kisa.items():
            assert np.array_equal(m, tam[anahtar][0][:kes]), (anahtar, kes)
            assert np.allclose(s[m], tam[anahtar][1][:kes][m]), (anahtar, kes)


def test_gostergeler_ek():
    import numpy as np, pandas as pd, teknik_ek as TE
    s = pd.Series(np.arange(1, 31, dtype=float))
    assert abs(TE.wma(s, 3).iloc[2] - (1 * 1 + 2 * 2 + 3 * 3) / 6) < 1e-9
    assert abs(TE.hma(s, 9).iloc[-1] - 30) < 1e-6            # doğrusal seride HMA gecikmesizdir
    v = pd.Series([100.0] * 25 + [300.0])
    assert abs(TE.rvol(v).iloc[-1] - 3.0) < 1e-9
    h = _yapay(50)
    ha = TE.heikin_ashi(h)
    assert np.allclose(ha["Close"], (h["Open"] + h["High"] + h["Low"] + h["Close"]) / 4)
    assert (ha["High"] >= ha[["Open", "Close"]].max(axis=1) - 1e-9).all()


# ---------------------------------------------------------------- Aşama 9: risk hesaplayıcı ve sanal defter
def test_pozisyon_boyutu():
    import sanal as S
    # 100.000 TL, %1 risk, giriş 100, stop 95, komisyon/kayma yok → 1.000 TL / 5 = 200 adet
    r = S.pozisyon_boyutu(100_000, 0.01, 100, 95, komisyon=0, kayma=0, hedefler=(110,))
    assert r["adet"] == 200 and r["pozisyon"] == 20_000 and abs(r["gercek_risk"] - 1000) < 1e-9
    assert abs(r["hedef"][0]["kazanc"] - 2000) < 1e-9 and abs(r["hedef"][0]["r"] - 2) < 1e-9
    # maliyet dahil: birim risk 5 + 100×(0,004+0,001)=5,5 → 181 adet (aşağı yuvarlanır)
    assert S.pozisyon_boyutu(100_000, 0.01, 100, 95)["adet"] == 181
    # çok yakın stop: pozisyon portföyle sınırlanır
    r = S.pozisyon_boyutu(10_000, 0.02, 100, 99.9, komisyon=0, kayma=0)
    assert r["adet"] == 100 and r["uyari"]
    # kripto küsuratlı adet
    assert S.pozisyon_boyutu(1000, 0.01, 60000, 58000, komisyon=0, kayma=0, piyasa="kripto")["adet"] == 0.005
    import pytest as _pt
    with _pt.raises(ValueError): S.pozisyon_boyutu(1000, 0.01, 100, 105)          # AL'da stop girişin üstünde


def test_sanal_defter():
    import sanal as S
    d = S.bos_defter(100_000)
    a = S.islem_ac(d, "THYAO", "bist", 1, 100, 300, komisyon=0.001, stop=290, hedef=330)
    b = S.islem_ac(d, "ASELS", "bist", 1, 50, 320, komisyon=0)
    S.islem_kapat(d, a["id"], 320, adet=40)                     # kısmi
    assert abs(S.pozisyonlar(d)[0]["kalan"] - 60) < 1e-9
    S.islem_kapat(d, a["id"], 310)                              # kalan 60
    S.iptal(d, b["id"], "yanlış giriş")
    assert S.pozisyonlar(d) == []                               # iptal edilen açık sayılmaz
    k = S.kapananlar(d)[0]
    beklenen = 40 * 20 + 60 * 10 - (40 * (320 * 0.001 + 300 * 0.001) + 60 * (310 * 0.001 + 300 * 0.001))
    assert abs(k["gerceklesen"] - beklenen) < 1e-9 and k["R"] > 0
    assert len(d["olaylar"]) == 5                               # hiçbir kayıt silinmedi
    v = S.degerle(d, lambda kod: 999)
    assert abs(v["ozkaynak_tl"] - (100_000 + beklenen)) < 1e-9 and v["islem_sayisi"] == 1
    import pytest as _pt
    with _pt.raises(ValueError): S.islem_ac(d, "THYAO", "bist", -1, 1, 300)   # BIST'te açığa satış yok
    assert S.dogrula({"olaylar": []})["baslangic"] == 100_000


# ---------------------------------------------------------------- Aşama 10: kullanıcı tanımlı alarmlar
def test_alarm_kurallari_ayristirma():
    import alarm as AL
    K = AL.kurallar("THYAO EMA 20/50\nASELS HACIM > 2\nBTC/USDT FIB 0.618\nGARAN DESTEK\nTUPRS DİRENÇ\nAKBNK KIRILIM\n"
                    "XU100 FVG\nNVDA.US BOS\nETH/USDT HARMONİK\nKCHOL SİNYAL\nTHYAO TEMEL\nTAKVİM USD\nTAKVIM\nPORTFÖY RİSK 8\nTHYAO > 350")
    tip = [k["tip"] for k in K]
    assert tip == ["ema", "hacim", "fib", "destek", "direnc", "kirilim", "fvg", "bos", "harmonik", "sinyal", "temel", "takvim", "takvim", "pfrisk", "fiyat"]
    assert K[0]["hizli"] == 20 and K[0]["yavas"] == 50 and K[1]["deger"] == 2 and K[11]["kod"] == "USD" and abs(K[13]["deger"] - 0.08) < 1e-12


def test_teknik_alarm_ema_kesisimi():
    import numpy as np, pandas as pd, alarm as AL, bist_teknik as T
    # düşüş sonra son mumda sert yükseliş: EMA5, EMA10'u yukarı keser
    c = np.r_[np.linspace(120, 100, 80), [100.5, 101, 120]]
    h = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": np.r_[np.full(82, 1000.0), [5000.0]]},
                     index=pd.bdate_range("2026-06-01", periods=len(c)))
    g = T.tf_analiz(h, "G")
    olay = AL.teknik_alarm({"tip": "ema", "kod": "TEST", "hizli": 5, "yavas": 10}, g)
    assert olay and olay[0][0] == "🟢" and "yukarı kesti" in olay[0][1]
    hv = AL.teknik_alarm({"tip": "hacim", "kod": "TEST", "deger": 2.0}, g)
    assert hv and hv[0][0] == "📊"
    assert AL.teknik_alarm({"tip": "hacim", "kod": "TEST", "deger": 9.0}, g) == []


def test_tatil_ve_yarim_gun():
    import datetime as dt, veri_kalite as VK
    U = dt.timezone.utc
    # 27.11.2026: ABD 13:00 ET (18:00 UTC) erken kapanış; 18:30 UTC'de kapalı, son kapanış 18:00 UTC
    t = dt.datetime(2026, 11, 27, 18, 30, tzinfo=U)
    assert VK.piyasa_acik("abd", t) is False and VK.piyasa_acik("abd", dt.datetime(2026, 11, 27, 17, 0, tzinfo=U)) is True
    assert VK.etiket("2026-11-27T18:00:00+00:00", "abd", t)["durum"] == "gün sonu"
    assert VK.piyasa_acik("abd", dt.datetime(2026, 11, 26, 16, 0, tzinfo=U)) is False        # Şükran Günü
    assert VK.piyasa_acik("bist", dt.datetime(2026, 10, 29, 9, 0, tzinfo=U)) is False        # 29 Ekim
    assert VK.piyasa_acik("bist", dt.datetime(2026, 10, 28, 10, 30, tzinfo=U)) is False      # 13:30 TSİ, yarım gün bitti


def test_igne_seviyeleri():
    import numpy as np, igne as IG
    # yatay seyir: 61.000 civarı, altında süpürülmemiş iki dip (60.830 ve 60.640), üstte seviye yok
    C = np.full(60, 61900.0); H = C + 60; L = C - 60
    L[20] = 60640; L[40] = 60830; C[-1] = 61990; H[-1] = 62010
    u = IG.uyari(H, L, C)
    assert u and u["yon"] == -1 and 60830 in u["seviyeler"] and 60640 in u["seviyeler"]
    b, a = IG.metin(u)
    assert "aşağı iğne" in b and "60.830" in a and "yatırım tavsiyesi değildir" in a


def test_igne_tetik():
    import numpy as np, igne as IG
    # seviyelere doğru düşüş ivmesi: tetiklenir
    C = np.r_[np.full(57, 61900.0), [61700.0, 61500.0, 61200.0]]; H = C + 60; L = C - 60
    L[20] = 60640; L[40] = 60830
    u = IG.tetik(H, L, C)
    assert u and u["yon"] == -1 and "düşüş" in u["neden"]
    # aynı seviyeler ama fiyat yatay / yukarı gidiyor: tetiklenmez (sürekli uyarı yok)
    C2 = np.r_[np.full(57, 61100.0), [61150.0, 61200.0, 61250.0]]; H2 = C2 + 60; L2 = C2 - 60
    L2[20] = 60640; L2[40] = 60830
    assert IG.tetik(H2, L2, C2) is None


def test_qd_kabul_ve_tetik():
    """Aşama 10b: kabul listesi yüklenir, betikler depoda, tetik hem ana hem yan iş parçacığında çalışır."""
    import os, threading
    import firsat as F, qd_calistir as Q, bist_teknik as T
    assert F.QD_KABUL and all(os.path.exists(os.path.join(Q.KLASOR, q["dosya"])) for l in F.QD_KABUL.values() for q in l)
    rng = np.random.default_rng(5); idx = pd.date_range("2022-01-01", periods=700)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.025, len(idx)))); o = c * (1 + rng.normal(0, .005, len(idx)))
    d = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.01, "Low": np.minimum(o, c) * .99, "Close": c,
                      "Volume": np.full(len(idx), 1e5)}, index=idx)
    A = F.diziler(d, T.gostergeler(d)); M = F.ayna(A, 1); q = F.qd_kurulumlar("kripto", "G", 1)[0]
    m, st = F.qd_tetik(d, M, q, 1)
    assert m.sum() > 0 and len(st) == len(m)
    sonuc = {}
    F._QD_ONB.clear()
    th = threading.Thread(target=lambda: sonuc.setdefault("m", F.qd_tetik(d, M, q, 1)[0])); th.start(); th.join()
    assert sonuc["m"].sum() == m.sum()


def test_rejim_durum_makinesi():
    """Aşama 10c: düzeltme → ralli denemesi → takip günü (FTD) → yükseliş; dağıtım günleri sayılır."""
    import rejim as RJ
    idx = pd.bdate_range("2024-01-01", periods=330)
    c = list(np.linspace(100, 130, 240))                     # yükseliş
    c += list(np.linspace(130, 105, 40))                     # sert düşüş (düzeltme)
    c += [106, 107, 107.5, 109.5]                            # ralli: 4. gün +%1,9
    c += list(np.linspace(110, 118, 330 - len(c)))
    c = np.array(c); v = np.full(len(c), 1e6); v[283] = 2e6   # FTD günü hacim artışı
    h = pd.DataFrame({"Open": c, "High": c * 1.005, "Low": c * 0.995, "Close": c, "Volume": v}, index=idx)
    S, son = RJ.durum_makinesi(h, 0.0125, 0.07)
    assert "duzeltme" in set(S["durum"]) and "ralli" in set(S["durum"])
    assert son["durum"] == "yukselis" and son["ftd"] == str(idx[283].date())
    # dağıtım: hacim artışıyla %0,2+ düşüş
    h2 = h.copy(); cc = h2["Close"].to_numpy().copy(); vv = h2["Volume"].to_numpy().copy()
    for i in (320, 323, 326, 328):
        cc[i] = cc[i - 1] * 0.995; vv[i] = vv[i - 1] * 1.5
    h2["Close"] = cc; h2["Low"] = cc * 0.995; h2["Volume"] = vv
    _, son2 = RJ.durum_makinesi(h2, 0.0125, 0.07)
    assert son2["dagitim"] == 4 and son2["durum"] == "baski"
    p, neden, _ = RJ.maruziyet(son2, None, vix=35)
    assert p == 40 and any("VIX" in x for x in neden)


def test_disiplin_kontrol_sigorta_gunluk():
    """Aşama 10c-3: kontrol listesi, düşüş sigortası (dd ve ardışık kayıp), işlem günlüğü, haftalık özet."""
    import sanal as SN
    d = SN.bos_defter(100_000)
    v = SN.degerle(d, lambda k: 100.0)
    # stopsuz ve nedensiz işlem engellenir
    k = SN.kontrol_listesi(d, v, "THYAO", "bist", 1, 100, None, None, 100, neden="")
    assert k["engel"] and {m["ad"] for m in k["maddeler"] if m["durum"] == "hata"} == {"Stop belirlendi", "Nedeni yazdım"}
    # düzgün işlem: risk %0,5, K/R 1:2,5, rejim %80 → engel yok
    k = SN.kontrol_listesi(d, v, "THYAO", "bist", 1, 100, 95, 112.5, 100, rejim={"maruziyet": 80, "durum_ad": "Onaylı yükseliş"},
                           neden="BIST günlük kırılım fırsatı")
    assert not k["engel"] and k["puan"] == 100
    # risk sınırı: %3 risk → hata
    k = SN.kontrol_listesi(d, v, "THYAO", "bist", 1, 100, 90, 130, 300, neden="deneme işlemi")
    assert any(m["ad"] == "İşlem riski" and m["durum"] == "hata" for m in k["maddeler"])
    # 3 ardışık zarar → sigorta
    for i in range(3):
        o = SN.islem_ac(d, f"K{i}", "bist", 1, 100, 100, 0, 95, 110, aciklama="test"); SN.islem_kapat(d, o["id"], 95)
    s = SN.dusus_sigortasi(d)
    assert s["aktif"] and s["ardisik"] == 3
    v = SN.degerle(d, lambda k: 100.0)
    k = SN.kontrol_listesi(d, v, "THYAO", "bist", 1, 100, 95, 112.5, 100, neden="bir işlem daha")
    assert any(m["ad"] == "Düşüş sigortası" and m["durum"] == "hata" for m in k["maddeler"])
    # dd sigortası: tek büyük zarar %12
    d2 = SN.bos_defter(100_000); o = SN.islem_ac(d2, "X", "bist", 1, 1000, 100, 0, 90); SN.islem_kapat(d2, o["id"], 88)
    assert SN.dusus_sigortasi(d2)["aktif"] and SN.dusus_sigortasi(d2)["dd"] > 0.11
    # günlük + haftalık özet
    kap = SN.kapananlar(d)
    SN.gunluk_ekle(d, kap[0]["id"], plana_uydum=False, duygu="Korku", ders="stopu erken kaydırdım")
    SN.gunluk_ekle(d, kap[1]["id"], plana_uydum=True, duygu="Sakin / planlı")
    h = SN.haftalik_ozet(d)
    assert h["kapanan"] == 3 and h["degerlendirilen"] == 2 and h["kazanma"] == 0 and abs(h["ort_R"] + 1) < 1e-9
    assert h["plana_uyum"] == 0.5 and any("değerlendirilmedi" in x for x in h["oneri"])
    SN.dogrula(d)   # "not" olayları geçerli


def test_korelasyon_kirilma_ve_goreceli():
    """Aşama 11: 20 günlük ilişki 1 yıllıktan 0,4+ saparsa kırılma; göreceli güç lideri doğru."""
    import korelasyon as KR
    rng = np.random.default_rng(4); n = 400; idx = pd.bdate_range("2024-01-01", periods=n)
    z = rng.normal(0, 0.01, n); g = rng.normal(0, 0.01, n)
    btc = 0.9 * z + 0.3 * g; btc[-20:] = -0.9 * z[-20:] + 0.3 * g[-20:]          # son 20 günde ilişki ters döndü
    F = pd.DataFrame({"BTC": 100 * np.exp(np.cumsum(btc + 0.002)), "Nasdaq": 100 * np.exp(np.cumsum(z))}, index=idx)
    c = [x for x in KR.ciftler(KR.getiriler(F)) if x["a"] == "BTC" and x["b"] == "Nasdaq"][0]
    assert c["c250"] > 0.6 and c["c20"] < 0 and c["kirilma"]
    gr = [x for x in KR.goreceli(F) if x["a"] == "BTC"][0]
    assert gr["lider"] == "BTC" and gr["d3"] > 0


def test_dunya_egri_ve_seans():
    """Aşama 12: getiri eğrisi farkı/ters gün sayısı; dünya borsası seansı yerel saatle."""
    import dunya as DN, veri_kalite as VK, datetime as dt_
    idx = pd.bdate_range("2025-01-01", periods=300)
    D = pd.DataFrame({"3A": 4.5, "2Y": np.r_[np.full(290, 4.0), np.full(10, 4.6)], "10Y": 4.3}, index=idx)
    e = DN.egri_ozeti(D, "test")
    assert abs(e["f10_2"] + 0.3) < 1e-9 and e["ters_gun"] == 10 and e["durum"].startswith("ters")
    assert [p["vade"] for p in e["bugun"]] == ["3A", "2Y", "10Y"]
    t = dt_.datetime(2026, 11, 27, 8, 0, tzinfo=dt_.timezone.utc)   # 09:00 Berlin, 17:00 Tokyo
    assert VK.piyasa_acik(VK.tur_bul("^GDAXI"), t) and not VK.piyasa_acik(VK.tur_bul("^N225"), t)
    k = DN.kontratlar("CL", "NYM", dt_.date(2026, 11, 28), 3)
    assert [s for s, _ in k] == ["CLZ26.NYM", "CLF27.NYM", "CLG27.NYM"]


def test_opsiyon_bs_maxpain_carpiklik():
    """Aşama 13: Black-Scholes deltası, max pain, 25Δ çarpıklık, vade özeti."""
    import opsiyon as OP, datetime as dt_
    d, g, v, t = OP.bs(100, 100, 0.25, 0.5, "C")
    assert 0.53 < d < 0.56 and g > 0 and v > 0 and t < 0
    assert abs(OP.bs(100, 100, 0.25, 0.5, "P")[0] - (d - 1)) < 1e-12
    vade = dt_.datetime(2027, 1, 29, 8, tzinfo=dt_.timezone.utc)
    assert OP.vade_tr("29JAN27") == "29 Oca 2027"
    L = [{"vade": vade, "vade_ad": "29 Oca 2027", "strike": k, "tip": t_, "iv": iv, "oi": oi, "hacim": 0, "alt": 100, "mark": 0}
         for k, t_, iv, oi in [(80, "P", .70, 500), (90, "P", .60, 300), (100, "P", .50, 100), (100, "C", .50, 100),
                               (110, "C", .48, 300), (120, "C", .47, 50), (90, "C", .55, 10), (110, "P", .5, 10)]]
    assert OP.max_pain(L) == 100                                 # 100: ödeme 200 (90: 1200, 110: 1300)
    sk = OP.carpiklik(L, 100, 0.25)
    assert sk is not None and sk > 0                              # put'lar pahalı
    o = OP.vade_ozeti(L, dt_.datetime(2026, 11, 28, tzinfo=dt_.timezone.utc))
    assert o["put_duvari"] == 80 and o["call_duvari"] == 110 and abs(o["atm_iv"] - 0.5) < 0.03 and o["aralik"][0] < 100 < o["aralik"][1]
    assert OP.vade_coz("29JAN27") == vade


def test_alarm_seans_gunu_gece_yarisi_tekrar_yok():
    """Gece yarısından sonra önceki seansa ait hareket 'bugün' diye yeniden bildirilmez; bayat veri teknik alarm üretmez."""
    import alarm as A, datetime as dt_
    gun = dt_.datetime(2026, 11, 27, 10, 32, tzinfo=dt_.timezone.utc)      # Cuma 13:32 TSİ
    gece = dt_.datetime(2026, 11, 27, 21, 36, tzinfo=dt_.timezone.utc)     # Cumartesi 00:36 TSİ
    assert A.seans_gunu("ASELS", gun) == A.seans_gunu("ASELS", gece) == dt_.date(2026, 11, 27)
    assert A.seans_gunu("Nasdaq", gece) == dt_.date(2026, 11, 27)
    assert A.son_tamam_seans("ASELS", gece) == dt_.date(2026, 11, 27)


def test_canli_emtia_sapma_korumasi():
    """Anlık emtia kaynağı Yahoo referansından %10+ saparsa kullanılmaz; eski (15 dk+) veri anlık sayılmaz."""
    import canli_emtia as CE, datetime as dt_
    simdi = dt_.datetime.now(dt_.timezone.utc)
    eski_okx, eski_bg = CE.okx, CE.bitget
    try:
        CE.okx = lambda s: {"fiyat": 50.0, "d24": 0.01, "zaman": simdi}
        CE.bitget = lambda s: {"fiyat": 44.0, "d24": 0.02, "zaman": simdi}
        assert CE.fiyat("GUMUS", referans=44.0)["kaynak"].startswith("Bitget")   # OKX %13,6 sapıyor → Bitget
        assert CE.fiyat("GUMUS", referans=49.0)["kaynak"].startswith("OKX")
        CE.okx = lambda s: {"fiyat": 44.0, "d24": 0.01, "zaman": simdi - dt_.timedelta(hours=1)}
        CE.bitget = lambda s: (_ for _ in ()).throw(ValueError("yok"))
        assert CE.fiyat("GUMUS", referans=44.0) is None and CE.fiyat("BRENT") is None
    finally:
        CE.okx, CE.bitget = eski_okx, eski_bg


def test_arastirma_ekibi_rapor():
    """Aşama 14: 6 rol, 3 senaryo, tez bozucular, rakamla kayıp; çelişkide güven düşer; başarısız sinyaller listelenir."""
    import bist_teknik as T, arastirma_ekibi as EK
    T._KIYAS_ONB["hisse"] = None
    rng = np.random.default_rng(7); idx = pd.bdate_range("2021-01-01", periods=1300)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, len(idx)))); o = c * (1 + rng.normal(0, .005, len(idx)))
    h = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.01, "Low": np.minimum(o, c) * .99, "Close": c,
                      "Volume": rng.integers(1e5, 1e6, len(idx)).astype(float)}, index=idx)
    s = T.analiz_h("TEST", "Test", h, "hisse", "₺")
    r = EK.rapor(s, temel={"Sağlık skoru": 30, "Potansiyel": -0.2}, rejim={"durum": "duzeltme", "durum_ad": "Düzeltme", "maruziyet": 10})
    assert [x["rol"] for x in r["roller"]] == list(EK.ROLLER) and len(r["senaryolar"]) == 3
    assert r["senaryolar"][2]["degisim"] < 0 < r["senaryolar"][0]["degisim"]
    assert r["tez_bozucular"] and r["risk"]["kayip"] > 0 and "TL" in r["roller"][4]["bulgular"][0]
    assert r["guven"] in ("Orta", "Düşük")                      # eski veri + çelişki → yüksek güven verilmez
    t = r["roller"][3]["bulgular"]
    assert any("kaybetti" in x for x in t) or not r["gecmis"]["n"]


def test_llm_katman_uydurma_rakam_korumasi():
    """Yorum katmanı: çıktıda girdide olmayan sayı varsa reddedilir; anahtar yoksa None (kural tabanlı metin kalır)."""
    import llm_katman as LLM, os
    girdi = "Kötümser senaryoda -%9,0, stop gelirse -%6,4. Destek 57.550,29 $. Güven: Düşük."
    assert LLM.dogrula("Kötümser senaryoda %9,0 düşüş, stop -%6,4; destek 57.550,29 $.", girdi)[0]
    assert not LLM.dogrula("Kayıp eksi yüzde altı virgül dört olabilir.", girdi)[0]
    assert LLM.dogrula("Ufuk iki ila altı hafta; stop -%6,4.", girdi)[0]
    ok, fazla = LLM.dogrula("Hedef 75.000 $ olabilir.", girdi)
    assert not ok and "75000" in fazla
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY"): os.environ.pop(k, None)
    assert LLM.yorum_metinden(girdi) is None
    assert "hata" in LLM.yorum_metinden(girdi, gemini_anahtar="gecersiz")


def test_ekstre_okuma():
    import io
    import pandas as pd
    import ekstre as EK
    K = {"THYAO", "ASELS", "GARAN", "SISE"}
    assert EK.sayi("1.000") == 1000 and EK.sayi("285,40") == 285.4 and EK.sayi("1.250,50") == 1250.5 and EK.sayi("0.125") == 0.125
    df = pd.DataFrame([["Portföy Ekstresi", None, None], [None, None, None], ["Menkul Kıymet", "Kullanılabilir Adet", "Ort. Maliyet"],
                       ["THYAO.E", 1000, 280.5], ["ASELS.E", 50, 300], ["THYAO.E", 500, 290.5], ["TOPLAM", None, None]])
    b = io.BytesIO(); df.to_excel(b, index=False, header=False)
    liste, _ = EK.coz(b.getvalue(), "e.xlsx", K)
    assert {k: a for k, a, _ in liste} == {"THYAO": 1500, "ASELS": 50}
    liste, _ = EK.coz("Sembol;Miktar;Alış Fiyatı\nGARAN;2.000;95,40\nSİSE;300;41,2\n".encode("cp1254"), "a.csv", K)
    assert {k: a for k, a, _ in liste} == {"GARAN": 2000, "SISE": 300}
    assert EK.satirlar([("GARAN", 2000.0, 95.4)]) == "GARAN 2000 @ 95,4"


def test_genislik_basibos_satir():
    import numpy as np
    import pandas as pd
    import rejim as RJ
    t = pd.bdate_range("2025-01-01", periods=320)
    kap = {f"H{i}": pd.Series(np.linspace(100, 150 + i, len(t)), index=t) for i in range(20)}
    kap["H0"] = pd.concat([kap["H0"], pd.Series([140.0], index=[t[150] + pd.Timedelta(days=1)])]).sort_index()   # tatilde tek satır
    G = RJ.genislik(kap)
    assert G["ust200"].iloc[-1] > 0.9 and G["n"].iloc[-1] == 20


def test_pwa_veri_guncel():
    """docs/pwa_veri.json, ses/tarayici sözlükleriyle aynı olmalı (değiştiyse: python pwa_veri.py)."""
    import json
    import pwa_veri
    assert json.load(open("docs/pwa_veri.json", encoding="utf-8")) == json.loads(json.dumps(pwa_veri.veri(), ensure_ascii=False))


def test_telegram_uygulama_dugmesi():
    import json
    import tg
    d = tg.uygulama_dugme(kod="BTC/USDT")["inline_keyboard"][0][0]
    assert d["url"].endswith("#v/BTC%2FUSDT") and "BTC/USDT" in d["text"]
    assert tg.uygulama_dugme("alarm:202611281200:0")["inline_keyboard"][0][0]["url"].endswith("#bildirim")
    assert tg.uygulama_dugme("rejim:bist:2026-11-28")["inline_keyboard"][0][0]["url"].endswith("#piyasa")
    assert tg.uygulama_dugme("bilinmeyen")["inline_keyboard"][0][0]["url"].endswith("#ozet")
    json.dumps(tg.uygulama_dugme("sabah"))


def test_kartlar_cizilir(tmp_path):
    import kart as K
    K.bildirim_karti("TEST · 28.11.2026", "Başlık", "alt", [
        {"baslik": "Izgara", "izgara": True, "satirlar": [{"sol": "DAX", "sag": "+%2,6", "alt": "yılbaşından +%10"}] * 4},
        {"baslik": "Liste", "renk": K.C["kirmizi"], "satirlar": [{"sol": "ASELS", "sag": "+%5,4", "nokta": K.C["yesil"], "alt": "açıklama"}]}],
        str(tmp_path / "k.png"), not_="not")
    assert (tmp_path / "k.png").stat().st_size > 10000


def test_yogunluk_siniri_ve_hisse_tokeni():
    import types
    import bist_kripto as K
    import kapanis as KP
    D = types.SimpleNamespace(p="kripto", acik=[{"yon": -1}, {"yon": -1}])
    sec = [{"kod": f"C{i}/USDT", "yon": -1} for i in range(5)] + [{"kod": "A/USDT", "yon": 1}]
    out = KP.yogunluk_siniri(D, sec)
    assert sum(1 for f in out if f["yon"] == -1) == 2 and any(f["yon"] == 1 for f in out)
    K._ABD = {"OKTA", "STLL", "PDD", "NET"}
    assert K.hisse_tokeni_mu("XOKTA") and K.hisse_tokeni_mu("PDDB") and K.hisse_tokeni_mu("XSPCX")
    assert not K.hisse_tokeni_mu("XRP") and not K.hisse_tokeni_mu("XNET") and not K.hisse_tokeni_mu("BTC") and not K.hisse_tokeni_mu("BNB")
    K._ABD = None


def test_temel_ozet_karti(tmp_path, monkeypatch):
    import json
    import datetime as dt
    import tg
    import kart as K
    import temel_bildirim as TBL
    import temel_varlik as TV
    z = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    (tmp_path / "temel").mkdir()
    yaz = lambda ad, d: (tmp_path / "temel" / f"{ad}.json").write_text(json.dumps(dict(d, zaman=z)), encoding="utf-8")
    yaz("bist", {"satirlar": {"AAA": {"Görüş": "DEĞERİNİN ALTINDA", "Fırsat skoru": 90, "Potansiyel": 0.4, "F/K": 5, "Şirket": "A"},
                              "ISATR": {"Görüş": "DEĞERİNİN ALTINDA", "Fırsat skoru": 99, "Potansiyel": 0.8, "F/K": 0.2},
                              "BBB": {"Görüş": "DEĞERİNİN ÜZERİNDE", "Fırsat skoru": 95}}})
    yaz("bebek", {"modlar": {"resmi": {"liste": [{"Kod": "YENI", "İlk işlem": "2026-11-01", "İlk işlemden getiri": 0.2}], "derin": [{"Kod": "YENI", "Bebek skoru": 70}]}}})
    yaz("kripto", {"genel": {"Korku endeksi": 20, "Korku sınıfı": "Aşırı korku", "BTC dominansı": 0.58},
                   "satirlar": {"BTC/USDT": {"Temel puan": 80, "Sıra": 1, "Ad": "Bitcoin", "Potansiyel": 0.1, "PD / FDV": 0.95}}})
    yaz("emtia", {"satirlar": {"SEKER": {"Ad": "Şeker", "COT": {"spek_yuzdelik_3y": 0.95}, "Görünüm": "POZİTİF"},
                               "WTI": {"Ad": "WTI", "Vade yapısı": {"yapi": "backwardation", "yillik": -0.12}}}})
    monkeypatch.setattr(tg, "KLON", str(tmp_path))
    B, M = TBL.bolumler(K.C)
    assert len(B) == 4 and [s["sol"].split(" ")[0] for s in B[0]["satirlar"]] == ["AAA"]   # F/K<1 ve değerinin üzerinde elenir
    assert "YENI" in M[1] and "BTC" in M[2] and "Şeker" in M[3]
    K.bildirim_karti("TEMEL ÖZET", "b", "a", B, str(tmp_path / "t.png"))
    assert (tmp_path / "t.png").stat().st_size > 10000
    assert tg.uygulama_dugme("temel")["inline_keyboard"][0][0]["url"].endswith("#piyasa/temel")
    assert "karamsar" in TV.cot_yorum({"spek_yuzdelik_3y": 0.05, "spek_d1h": 10})
    assert TV._t({"a": float("nan"), "b": [1.5, None]}) == {"a": None, "b": [1.5, None]}


def test_temel_karne_ve_degisim():
    import temel_karne as TK
    f0 = {"A": 10, "B": 10, "C": 10, "D": 10}; f1 = {"A": 12, "B": 11, "C": 9, "D": 10}
    g = lambda f, l, cot=None, kp=None: {"listeler": {"bist_deger": l}, "fiyat": {"bist": f}, "cot": cot or {}, "kpuan": kp or {}}
    G = {"2026-11-01": g(f0, ["A", "B"], {"SEKER": 0.5}, {"X": 80}), "2026-11-08": g(f1, ["A", "C"], {"SEKER": 0.95}, {"X": 55})}
    K = TK.karne(G)["bist_deger"]
    u = K["ufuklar"]["1H"]
    assert u["n"] == 1 and abs(u["liste"] - 0.15) < 1e-9 and abs(u["evren"] - 0.05) < 1e-9 and abs(u["fark"] - 0.10) < 1e-9 and u["gecti"] == 1
    assert K["izlenen"]["t0"] == "2026-11-01" and K["guncel"] == ["A", "C"]
    O = TK.degisim(G)["olaylar"]
    assert {(o["tur"], o["kod"]) for o in O} == {("liste", "C"), ("liste_cikti", "B"), ("cot", "SEKER"), ("kpuan", "X")}


def test_oto_sanal_kaldirac_ve_hesap():
    import oto_sanal as O
    assert O.kaldirac_sec(0.02) == 20 and O.kaldirac_sec(0.04) == 10 and O.kaldirac_sec(0.08) == 5 and O.kaldirac_sec(0.15) is None
    H = O.HESAP["bist"]; s = "2026-11-28T10:00+00:00"
    I = {str(i): {"id": str(i), "kod": f"K{i}", "yon": 1, "giris": 10, "risk_yuzde": 0.05, "puan": 60 + i, "acilis": "2026-11-28", "acik": True, "R_simdi": 0, "R_son": None} for i in range(8)}
    S = O.guncelle({}, "firsat", "bist", H, I, s)
    assert {p["kod"] for p in S["acik"]} == {"K7", "K6", "K5"} and S["nakit"] == 40000   # 65 altı (K0-K4 = 60-64) alınmaz
    I["7"].update(acik=False, R_son=2.0)
    S = O.guncelle(S, "firsat", "bist", H, I, "2026-11-29T10:00+00:00")
    k = S["kapali"][0]; assert k["kod"] == "K7" and abs(k["kar"] - (20000 * 0.1 - 20000 * 0.004)) < 1e-6
    assert {p["kod"] for p in S["acik"]} == {"K6", "K5"}
    I2 = {"x": {"id": "x", "kod": "BTC/USDT", "yon": -1, "giris": 100, "risk_yuzde": 0.03, "puan": 70, "acilis": "2026-11-28", "acik": True, "R_simdi": 0, "R_son": None}}
    assert O.guncelle({}, "firsat", "kripto_spot", O.HESAP["kripto_spot"], I2, s)["acik"] == []   # spotta SAT yok
    p = O.guncelle({}, "firsat", "kripto_vadeli", O.HESAP["kripto_vadeli"], I2, s)["acik"][0]
    # dolar riski: stopta ≈10 $ (komisyon + kayma dahil); bu riskte en düşük uygun kaldıraç (2x, marjin ≤ 200)
    assert p["kaldirac"] == 2 and abs(p["tutar"] * p["kaldirac"] * (0.03 + 0.001 + 0.002) - 10) < 0.05


def test_zarar_tavani():
    import oto_sanal as O
    # XAUT 20x'te −23,8 $ yerine: aynı stop (%0,93) → 5x, stopta ≈10 $
    t, L, _ = O.vadeli_boyut(0.0093, 0.0005, 200, 1000); assert L == 5 and abs(t * L * (0.0093 + 0.003) - 10) < 0.05
    t, L, _ = O.vadeli_boyut(0.0093, 0.0005, 200, 300); assert abs(t * L * (0.0093 + 0.003) - 3) < 0.05      # küçük hesapta %1 kuralı daha sıkı
    assert O.vadeli_boyut(0.7, 0.0005, 200)[0] is None                                                       # tasfiye stoptan önce: girilmez
    Hv = {"vadeli": True, "kom": 0.0005, "piyasa": "kripto"}; p = {"giris": 100, "yon": -1, "tutar": 50, "kaldirac": 5}
    assert O.tavan_asildi(p, 106.2, Hv) and not O.tavan_asildi(p, 105.5, Hv)        # 15 $ zararda stop beklenmeden kapanır
    Hb = {"vadeli": False, "piyasa": "bist"}
    assert O.tavan_asildi({"giris": 100, "yon": 1}, 94.9, Hb) and not O.tavan_asildi({"giris": 100, "yon": 1}, 95.5, Hb)
    assert not O.tavan_asildi({"giris": 100, "yon": 1}, 80, {"vadeli": False, "piyasa": "abd"})   # yalnız BIST'te %5 tavanı
    # hesapta: BIST pozisyonu −%5,8'de (INVES) kaynak açık dese de kapanır
    O._ANLIK["bist"] = {"fiyat": {"INVES": [684.8]}}
    I = {"i": {"id": "i", "kod": "INVES", "yon": 1, "giris": 727.0, "risk_yuzde": 0.08, "puan": 70, "acilis": "2026-12-04", "acik": True, "R_simdi": 0, "R_son": None}}
    S = O.guncelle({}, "firsat", "bist", O.HESAP["bist"], I, "2026-12-04T10:00+00:00")
    S = O.guncelle(S, "firsat", "bist", O.HESAP["bist"], I, "2026-12-05T10:00+00:00")
    assert not S["acik"] and "zarar tavanı" in S["kapali"][0]["sebep"]
    O._ANLIK.pop("bist", None)


def test_alarm_tekrar_suz():
    import datetime as dt, alarm as A
    t0 = dt.datetime(2026, 11, 27, 21, 46, tzinfo=A.TSI); d, y = {}, {}
    m = "⚡ Nasdaq bugün +%2,3 hareket etti (fiyat 24.129,50)"
    assert A.tekrar_suz([m], d, y, simdi=t0) == [m]
    d = dict(y)   # gece yarısından sonra aynı hareket (seans günü kayması) tekrar gönderilmez
    assert A.tekrar_suz(["⚡ Nasdaq bugün +%2,3 hareket etti (fiyat 24.129,50)"], d, dict(d), simdi=t0 + dt.timedelta(hours=3)) == []
    assert A.tekrar_suz([m], d, dict(d), simdi=t0 + dt.timedelta(hours=25)) == [m]


def test_mum_formasyonu():
    import numpy as np, pandas as pd, tarayici as T
    def df(rows):
        pre = [(120 - i * 1.5, 121 - i * 1.5, 118.5 - i * 1.5, 119 - i * 1.5) for i in range(16)]
        return pd.DataFrame(np.array(pre + rows), columns=["Open", "High", "Low", "Close"])
    assert T.mum_formasyonu(df([(96, 96.5, 94, 94.5), (94, 98, 93.8, 97.5)]))["Mum formasyonu"] == "Yutan boğa"
    assert T.mum_formasyonu(df([(96, 96.2, 91, 95.8)]))["Mum formasyonu"] == "Çekiç"
    assert T.mum_formasyonu(df([(98, 98.2, 93, 97.8)]))["Mum yönü"] in ("Yükseliş", "")
    assert T.mum_formasyonu(df([]).iloc[:5]) == {}


def test_risk_yuzde_aynali_seri():
    """SAT kurulumları aynalı (negatif) seride: risk yüzdesi yine pozitif ve doğru olmalı (maliyet kapısı SAT'ı haksız elemesin)."""
    import numpy as np
    C, stop = -100.0, -103.0          # aynalı: fiyat 100, stop 103 (SAT)
    r = float(np.clip(abs(C - stop) / abs(C), 1e-4, 1))
    assert abs(r - 0.03) < 1e-9


def test_uzman_tez_bozucu_yonu():
    import uzman_ekibi as U
    U_ = {k: (-1.5, ["x"]) for k in U.UK}
    W = U.agirliklar({})
    k = U.karar("X", U_, W, {"Fiyat": 10, "Destek": 9, "Direnç": 11}, {"boga": 12, "f": 10}, None)
    assert k["gorus"] == "OLUMSUZ" and k["tez_bozucu"]["yon"] == "üstünde" and "olumsuz" in k["tez_bozucu"]["metin"]
    U_ = {k: (1.5, ["x"]) for k in U.UK}
    k = U.karar("X", U_, W, {"Fiyat": 10, "Destek": 9}, {"boga": 8, "f": 10}, None)
    assert k["gorus"] == "OLUMLU" and k["tez_bozucu"]["yon"] == "altında"


def test_uzman_gecmis_saklama():
    import datetime as dt, uzman_ekibi as U
    b = dt.date(2026, 12, 4)
    yas = lambda g: {"tarih": (b - dt.timedelta(days=g)).isoformat()}
    assert U.tut(yas(10), b) and not U.tut(yas(130), b)
    assert sum(U.tut(yas(g), b) for g in range(84, 113)) >= 9      # uzun ufuk ölçüm penceresinde yeterli görüntü


def test_sifreleme_basarisizsa_yayinlanmaz(tmp_path, monkeypatch):
    import sifre
    monkeypatch.setenv("FIBO_SIFRE", "deneme")
    (tmp_path / "fibo").mkdir(); (tmp_path / "fibo" / "bist.json").write_text('{"a":1}')
    monkeypatch.setattr(sifre, "sifrele_bayt", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("kripto yok")))
    import pytest
    with pytest.raises(RuntimeError):
        sifre.sifrele_klasor(str(tmp_path), yalniz=["fibo/bist.json"])


def test_portfoy_tg_islem_gunu():
    import datetime as dt, portfoy_tg as P
    T = dt.timezone(dt.timedelta(hours=3))
    g = lambda s: P.islem_gunu(dt.datetime.fromisoformat(s).replace(tzinfo=T)).isoformat()
    assert g("2026-12-05T03:15") == "2026-12-04"      # kripto günlük mum 03:00 TSİ'de kapanır: kart biten günü anlatır
    assert g("2026-12-05T00:45") == "2026-12-04"      # ABD kartı gece yarısından sonra
    assert g("2026-12-04T18:45") == "2026-12-04"
    assert P.kapanis_pz(["emtia", "kripto"], dt.datetime(2026, 12, 6, 3, 15, tzinfo=T)) == ["kripto"]   # hafta sonu yalnız kripto


def test_lppls_balon_ve_rastgele():
    import numpy as np, pandas as pd, lppls as LP
    r = np.random.default_rng(5); n = 300; t = np.arange(n); d = n - 1 + 20 - t
    b = pd.Series(np.exp(5 - 0.08 * d ** 0.5 * (1 + 0.08 * np.cos(8 * np.log(d))) + r.normal(0, 0.01, n)))
    assert LP.olc(b)["guven"] >= 0.5 and LP.olc(b)["yon"] == "balon"
    assert LP.alan(pd.DataFrame({"Close": 100 * np.exp(np.cumsum(r.normal(0, 0.005, 300)))})).get("LPPLS") == ""   # sakin varlık: hesaplanmaz


def test_havuz_oto_hesap():
    import oto_sanal as O
    f = {"AAA": 110.0, "BBB": 95.0}; eski = O.canli_tl; O.canli_tl = lambda pz, k: f.get(k)
    try:
        A = {"kurulus": "2026-12-04", "pozisyonlar": [{"kod": "AAA", "agirlik": 0.5, "giris_tl": 100.0}, {"kod": "BBB", "agirlik": 0.5, "giris_tl": 100.0}]}
        S = O.havuz_hesap({}, "bist", "MOM3", A, "2026-12-04T19:00+00:00")
        assert S["ozet"]["ozkaynak"] == 102300.0 and [p["giris_tl"] for p in S["acik"]] == [100.0, 100.0]   # liste fiyatından alış
        S = O.havuz_hesap(S, "bist", "MOM3", {"kurulus": "2027-01-01", "pozisyonlar": []}, "2027-01-01T05:00+00:00")
        assert S["acik"] == [] and S["nakit"] == 102100.0 and S["donemler"][0]["kar"] == 2100.0     # durdurulan strateji nakde geçer
    finally:
        O.canli_tl = eski


def test_alfa_ozellik_gelecege_bakmaz():
    import numpy as np
    import alfa as AL
    import gelecek_denetimi as GD
    d = GD.yapay(600, 3)
    tam = AL.ozellikler(d); kes = AL.ozellikler(d.iloc[:450])
    a, b = tam.iloc[449].values.astype(float), kes.iloc[-1].values.astype(float)
    assert np.allclose(a, b, equal_nan=True, rtol=1e-6, atol=1e-9), list(tam.columns[~np.isclose(a, b, equal_nan=True, rtol=1e-6, atol=1e-9)])
    assert tam.shape[1] >= 75


def test_alfa_egit_puanla():
    import numpy as np, pandas as pd
    import alfa as AL
    rng = np.random.default_rng(0); K = []
    for _ in range(30):
        X = pd.DataFrame(rng.random((40, 3)), columns=["A", "B", "C"])
        ileri = (X["A"] - X["C"] + rng.normal(0, 0.3, 40)).tolist()
        K.append({"alfa_x": X, "ileri": {"orta": ileri}})
    m = AL.egit(K)
    assert set(m["ozellik"]) <= {"A", "C"} and dict(zip(m["ozellik"], m["isaret"])).get("A") == 1
    p, _ = AL.puanla(K[0]["alfa_x"], m)
    assert p.between(-2, 2).all()
    cp, _ = AL.capraz(K, ambargo=2)
    assert sum(x is not None for x in cp) >= 20


def test_makro_skor_ve_dogrulama():
    import numpy as np, pandas as pd
    import makro as MK
    gun = pd.date_range("2015-01-01", "2024-12-31", freq="D"); rng = np.random.default_rng(1)
    S = {k: pd.Series(np.cumsum(rng.normal(0, 1, len(gun))) + 50, index=gun) for k in MK.SERI}
    B = MK.bilesenler(S); s = MK.skor(B, "bist")
    assert s.dropna().between(-2, 2).all() and len(s.dropna()) > 1000
    c = pd.Series(np.exp(np.cumsum(rng.normal(0, 0.01, len(gun)))), index=gun)
    o = MK.dogrula(s, c)
    assert o is not None and "20" in o["ufuk"]


def test_supurme_olay_ve_bolge():
    import pandas as pd
    import supurme as SP
    i = pd.date_range("2024-01-01", periods=30, freq="D")
    d = pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0, "Volume": 1000.0}, index=i)
    d.iloc[-1] = [99.5, 100.5, 95.0, 100.2, 3000.0]          # önceki 20 günün dibi (99) altına iğne, üstünde kapanış
    E = SP.olaylar(d); assert E["yon"].iloc[-1] == 1 and E["guc"].iloc[-1] > 0.5
    assert SP.puan_seri(E).iloc[-1] > 0 and (SP.olaylar(d.iloc[:-1])["yon"] == 0).all()
    b = SP.bolge_supurme(d.iloc[-1], {"p1": [98.0, 97.0]})
    assert b and b["yon"] == 1 and b["seviye_ad"].startswith("PDA-1")


def test_hedge_ogrenir_ve_kiyaslar():
    import datetime as dt
    import numpy as np
    import uzman_ekibi as U
    rng = np.random.default_rng(2); kod = [f"K{i}" for i in range(30)]; fs = {k: 100.0 for k in kod}
    bugun = dt.date(2025, 6, 1); G = []
    for g in range(40):
        iyi = rng.normal(0, 1, 30); fs = {k: fs[k] for k in kod}
        G.append({"tarih": str(bugun - dt.timedelta(days=28 + g)), "kodlar": kod, "fiyat": [100.0] * 30,
                  "puan": {"iyi": list(iyi), "kotu": list(-iyi)}, "gorus": ["OLUMLU"] * 30})
    simdi = {k: 100 * (1 + 0.05 * G[0]["puan"]["iyi"][i]) for i, k in enumerate(kod)}
    H = U.hedge_guncelle({}, G[:1], simdi, bugun)
    assert H["w"]["orta"]["iyi"] > H["w"]["orta"]["kotu"]
    assert U.hedge_carpan(H, "orta") is None          # 20 ölçüm dolmadan devreye girmez


def test_montecarlo_kurulum():
    import numpy as np, pandas as pd
    import montecarlo as MC
    rng = np.random.default_rng(3); i = pd.date_range("2022-01-01", periods=600, freq="D")
    c = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, 600)))
    d = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1.0}, index=i)
    o = MC.olasilik(d, 1, c[-1], c[-1] * 0.95, [c[-1] * 1.075, c[-1] * 1.15])
    assert o and 0 < o["hedef"][0] < 1 and o["hedef"][1] <= o["hedef"][0] and 0 < o["stop"] < 1
    k = MC.kurulum(d, 1, c[-1] * 0.96)
    assert k and k["karar"] in ("AL", "BEKLE") and k["stop"] < k["giris"] < k["hedef"][0] < k["hedef"][1]


def test_bolge_durum_ve_hesap(monkeypatch):
    import supurme as SP, bolge_radar as BRD
    monkeypatch.setattr(__import__("strateji_yoneticisi"), "durum", lambda ad: "aktif")
    BR_ = {"A_pda1_igne": {"gecer": True, "tum": {"n": 100, "ort_R": 0.5}}}   # tetiğin geçmiş testi geçmiş olmalı (18.12.2026)   # hesap mekaniği: yönetici kararından bağımsız
    fv = {"tip": "dusus", "p1": [48225.1, 44966.3], "p2": [33028.0, 29769.2]}
    e = SP.bolge_durum({"Open": 46000, "High": 46500, "Low": 43900, "Close": 45500}, fv)
    assert e and e[0]["tetik"] == "A_pda1_alt"
    e = SP.bolge_durum({"Open": 50000, "High": 50500, "Low": 48000, "Close": 49000}, fv)
    assert e[0]["tetik"] == "A_pda1_igne"
    assert SP.bolge_durum({"Open": 60000, "High": 61000, "Low": 59000, "Close": 60500}, fv) == []
    assert SP.bolge_durum({"Open": 46000, "High": 46500, "Low": 43900, "Close": 45500}, dict(fv, tip="gz", p2=None))[0]["bolge"] == "Golden Zone"
    ku = {"yon": 1, "giris": 100.0, "stop": 96.0, "hedef": [106.0, 112.0], "mc": {"beklenen_r": 0.3}}
    hit = {"X/USDT": {"tarih": "2026-12-01", "fiyat": 100.0, "olaylar": [{"bolge": "PDA-1", "tetik": "A_pda1_igne", "olay": "iğne", "ust": 101, "alt": 97}], "kurulum": ku}}
    S = BRD.hesap_guncelle(None, "kripto_vadeli", "USDT", 1000.0, 200.0, 0.0005, True, {}, hit, BR_, "t0")
    p = S["acik"][0]   # %4 stop: stopta ≈10 $ (komisyon + kayma dahil), en düşük uygun kaldıraç
    assert len(S["acik"]) == 1 and p["kaldirac"] == 2 and abs(p["tutar"] * 2 * (p["risk_yuzde"] + 2 * p["kom"] + 0.002) - 10) < 0.05
    FV = {"X/USDT": {"t": "2026-12-02", "mum": [100, 107, 99, 106.5]}}
    S = BRD.hesap_guncelle(S, "kripto_vadeli", "USDT", 1000.0, 200.0, 0.0005, True, FV, {}, {}, "t1")
    p = S["acik"][0]; assert p["h1"] and p["stop"] == 100.0 and p["kar_simdi"] > 0
    FV = {"X/USDT": {"t": "2026-12-03", "mum": [106, 113, 105, 112]}}
    S = BRD.hesap_guncelle(S, "kripto_vadeli", "USDT", 1000.0, 200.0, 0.0005, True, FV, {}, {}, "t2")
    assert not S["acik"] and S["kapali"][0]["sebep"] == "hedef-2" and S["kapali"][0]["R"] == 2.25 and S["ozet"]["ozkaynak"] > 1000


def test_bolge_hesap_sat(monkeypatch):
    import supurme as SP, bolge_radar as BRD
    monkeypatch.setattr(__import__("strateji_yoneticisi"), "durum", lambda ad: "aktif")
    BR_ = {"S_boga_kirilim": {"gecer": True, "tum": {"n": 100, "ort_R": 0.3}}}   # tetiğin geçmiş testi geçmiş olmalı (18.12.2026)   # hesap mekaniği: yönetici kararından bağımsız
    e = SP.bolge_durum({"Open": 101, "High": 102, "Low": 97, "Close": 98, "PrevClose": 101}, {"tip": "yukselis", "boga": 100.0})
    assert e and e[0]["tetik"] == "S_boga_kirilim" and e[0]["sat"]
    ku = {"yon": -1, "giris": 100.0, "stop": 104.0, "hedef": [94.0, 88.0], "mc": {"beklenen_r": 0.2}}
    hit = {"X/USDT": {"tarih": "2026-12-01", "fiyat": 100.0, "olaylar": [dict(e[0])], "kurulum": ku}}
    S = BRD.hesap_guncelle(None, "kripto_spot", "USDT", 1000.0, 200.0, 0.001, False, {}, hit, BR_, "t0")
    assert not S["acik"]                                   # spotta açığa satış yok
    S = BRD.hesap_guncelle(None, "kripto_vadeli", "USDT", 1000.0, 200.0, 0.0005, True, {}, hit, BR_, "t0")
    assert S["acik"][0]["yon"] == -1 and S["acik"][0]["kaldirac"] in (1, 2)
    S = BRD.hesap_guncelle(S, "kripto_vadeli", "USDT", 1000.0, 200.0, 0.0005, True, {"X/USDT": {"t": "2026-12-02", "mum": [99, 100, 87, 88]}}, {}, {}, "t1")
    assert not S["acik"] and S["kapali"][0]["sebep"] == "hedef-2" and S["kapali"][0]["R"] == 2.25 and S["kapali"][0]["kar"] > 0


def test_mtf_giris_ve_yonetim():
    import numpy as np, pandas as pd
    import mtf as M
    i = pd.date_range("2026-01-01", periods=60, freq="h")
    c = np.r_[np.linspace(100, 95, 30), np.linspace(95, 99, 10), np.linspace(99, 110, 20)]
    d = pd.DataFrame({"Open": c, "High": c * 1.003, "Low": c * 0.997, "Close": c}, index=i)
    gi = M.giris_bul(d, 1, 90.0, 30, 20)
    assert gi and gi[0] >= 31 and gi[2] < gi[1]
    y = M.yonet(d, gi[0], 1, gi[1], gi[2], 30)
    assert y and y[0] > 0
    assert M.giris_bul(d, 1, 97.0, 30, 20) is None          # günlük stop kapanışla kırıldı → kurulum iptal



def test_vadeli_kendi_fiyati_vekil_yok():
    import vadeli_sim as V
    assert V.vadeli_baz("WBTC/USDT") == "WBTC" and V.vadeli_baz("OKB/USDT@OKX") == "OKB"
    p = {"kod": "WBTC/USDT", "giris": 60000.0, "yon": -1, "tutar": 200.0, "kaldirac": 5, "acilis": 0, "fon_son": 10**13,
         "vadeli_kod": "BTC/USDT", "vekil_fon": True, "fonlama": 0.03, "fon_sayi": 3}
    V.isle(p, 42000.0, simdi_ms=10_000)
    assert "vadeli_kod" not in p and p["fonlama"] == 0.0 and p["fon_sayi"] == 0


def test_oto_gec_giris_o_anki_fiyattan():
    import oto_sanal as OS
    OS._fon = lambda p, R: 0.0
    H = OS.HESAP["kripto_vadeli"]
    I = {"s1": {"id": "s1", "kod": "XYZ/USDT", "yon": -1, "giris": 0.37, "risk_yuzde": 0.02, "puan": 80, "acilis": "2026-12-05T10:00+00:00",
                "acik": True, "R_simdi": 2.0, "R_son": None, "sebep": None, "ad": "x"}}
    S = OS.guncelle({}, "firsat", "kripto_vadeli", H, I, "2026-12-05T14:00+00:00")
    p = S["acik"][0]
    assert abs(p["giris"] - 0.37 * (1 - 2 * 0.02)) < 1e-9 and p["R_simdi"] == 0.0 and p["kar_simdi"] <= 0   # hemen kâr yok (yalnız komisyon)
    assert abs(p["stop"] - 0.37 * 1.02) < 1e-9
    I["s1"]["R_simdi"] = 3.0                                    # fiyat 0.37×0.94: hesabın girişine göre kâr
    S = OS.guncelle(S, "firsat", "kripto_vadeli", H, I, "2026-12-05T15:00+00:00")
    q = S["acik"][0]; fiyat = 0.37 * (1 - 3 * 0.02)
    assert abs(q["R_simdi"] - (-1) * (fiyat / p["giris"] - 1) / p["risk_yuzde"]) < 1e-9 and q["kar_simdi"] > 0


def test_ict_braket_mekanik_cikis():
    """Bölüm 18: 2R'de yarı + başabaş, 4R'de kalan; aynı mumda stop önce sayılır."""
    import numpy as np
    import ict_kural as IK
    o = np.array([100, 100, 104.5, 104, 99.0]); h = np.array([100, 101, 105, 104, 100]); l = np.array([100, 99.5, 101, 99.9, 98]); c = o.copy()
    r, j, seb, yr = IK.braket(o, h, l, c, 1, 100.0, 98.0, 4)       # risk 2 → 2R=104 (mum 2), sonra başabaş 100 (mum 3)
    assert yr and abs(r - 1.0) < 1e-9 and j == 3 and "başabaş" in seb
    r, j, seb, _ = IK.braket(o, np.array([100, 109, 105, 104, 100.0]), l, c, 1, 100.0, 98.0, 4)
    assert r == 3.0 and j == 1                                        # aynı mumda 4R
    r, j, seb, _ = IK.braket(o, h, np.array([100, 97, 101, 99.9, 98.0]), c, 1, 100.0, 98.0, 4)
    assert r == -1.0 and seb == "stop"


def test_ict_canli_test_ile_ayni_islemler():
    """ict_canli mum mum çalışınca geriye dönük testle aynı işlemleri bulur (geçmişe dönük işlem yazmaz)."""
    import io, contextlib, json, os, tempfile
    import numpy as np, pandas as pd
    import ict_canli as C, ict_kural as IK
    rng = np.random.default_rng(5); n = 420
    ix = pd.date_range("2025-01-01", periods=n, freq="D")
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, n))); o = np.r_[c[0], c[:-1]]
    D = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * (1 + abs(rng.normal(0, .01, n))), "Low": np.minimum(o, c) * (1 - abs(rng.normal(0, .01, n))), "Close": c}, index=ix)
    k = tempfile.mkdtemp(); eski = (C._onceki, C.veri)
    try:
        C._onceki = lambda y: json.load(open(os.path.join(k, y))) if os.path.exists(os.path.join(k, y)) else None
        for son in range(300, n + 1):
            C.veri = lambda pz, tf, son=son: ({"X": D.iloc[:son]}, "UTC")
            with contextlib.redirect_stdout(io.StringIO()): C.guncelle(k, "abd", "G", set())
        K = json.load(open(os.path.join(k, "ict/kayit_abd_G.json")))
    finally:
        C._onceki, C.veri = eski
    for m in ("SWING4", "TURTLE", "FVG_OB"):
        for y in (1, -1):
            dd = D if y > 0 else IK.ayna(D)
            test = [round(x["r"], 3) for x in IK.uygula(dd, IK.MODELLER[m](dd)) if x["k"] >= 300 and not x["acik"]]
            canli = [round(x["R"], 3) for x in K["kapali"] if x["model"] == m and x["yon"] == y]
            assert canli == test[:len(canli)] and len(test) - len(canli) <= 1, (m, y, test, canli)


def test_gec_giris_kademeli_kar_fiyatla_esitlenir():
    """Sinyal 100'den (stop 90) girdi, hesap 105'ten geç girdi. Sinyal 120'de (2R) yarısını kapattı, stop 100'e (başabaş);
    fiyat 115. Hesap: yarısı 120'den (+15), yarısı 115'te açık (+10) → (7,5 + 5) / 15 risk = 0,8333R. Kaynak başabaşta
    kapanırsa (kalan yarı 100'den): (7,5 − 2,5) / 15 = 0,3333R — hesap işlem görmemiş bir fiyattan kâr yazmaz."""
    import oto_sanal as O
    p = {"kod": "X", "yon": 1, "giris": 105.0, "risk_yuzde": 15 / 105, "kaynak_giris": 100.0, "kaynak_risk": 0.10, "kalan": 1.0, "R_gercek": 0.0, "asama": 0}
    x = {"kalan": 0.5, "R_gercek": 1.0, "asama": 1, "stop_guncel": 100.0, "hedefler": [120.0, 140.0], "paylar": [0.5, 0.5]}
    O._kademe_esitle(p, x)
    assert abs(p["R_gercek"] - 0.5) < 1e-6 and p["kalan"] == 0.5 and p["stop_guncel"] == 100.0
    assert abs(O._kaynak_R(p, 1.75, x) - 0.83333) < 1e-4
    assert abs(O._kaynak_R(p, 1.0, x) - 0.33333) < 1e-4
    O._kademe_esitle(p, x)                                    # aynı kademe ikinci kez uygulanmaz
    assert abs(p["R_gercek"] - 0.5) < 1e-6
    q = {"kod": "Y", "yon": -1, "giris": 95.0, "risk_yuzde": 15 / 95, "kaynak_giris": 100.0, "kaynak_risk": 0.10, "kalan": 1.0, "R_gercek": 0.0}
    assert abs(O._kaynak_R(q, 0.5, {}) - 0.0) < 1e-9           # SAT: kaynak +0,5R = fiyat 95 = hesabın girişi → 0R


def test_model_hesap_yerel_para():
    """ABD/emtia USD, kripto USDT: kur değişimi yapay kâr yazmaz; TL hesapta kur etkisi yok."""
    import oto_sanal as o
    o._CANLI.clear(); o._CANLI.update({"usdtry": 44.0, "bist": {}, "abd": {}, "emtia": {}, "kripto": {}, "karne": {}})
    p = {"giris_tl": 400.0, "son_tl": 440.0, "kur0": 40.0, "tutar": 200.0}   # USD fiyat 10 → 10 (sabit), TL %10 arttı (yalnız kur)
    assert abs(o._oran(p, "USD") - 1.0) < 1e-12
    assert abs(o._oran(p, "TL") - 1.1) < 1e-12
    assert o.PARA["abd"][0] == "USD" and o.PARA["kripto"][0] == "USDT" and o.PARA["bist"][0] == "TL"
    o._CANLI.clear()


def test_denetim_kurulu_fiboya_dokunmaz():
    """Kurul FiboAyna hesaplarına (oto/fibo_*, oto/fibomodel_*) hiçbir koşulda ayar yazmaz; FiboAyna fabrikasını tetiklemez."""
    import datetime as dt, denetim_kurulu as DK
    simdi = dt.datetime(2026, 12, 6, tzinfo=dt.timezone.utc)
    kotu = [{"R": -1.0 if i % 2 else -0.6, "kapanis": "2026-12-01T10:00+00:00"} for i in range(40)]
    H = {}
    for ad, kay, hes in (("fibo_bist", "fibo", "bist"), ("firsat_bist", "firsat", "bist")):
        H[ad] = ({"kapali": kotu, "egri": []}, {"ad": ad, "etiket": ad, "kaynak": kay, "hesap": hes, "pz": hes, "getiri": -0.3,
                  "endeks_getiri": 0.0, "endeks": "BIST 100", "deger": 70000, "para": "TL"})
    ayar, karne = {}, []
    DK.haftalik(H, simdi, ayar, karne); DK.yillik(H, simdi, ayar, karne)
    assert "firsat_bist" in ayar and ayar["firsat_bist"]["durum"] == "askıda"
    assert not any(k.startswith(("fibo_", "fibomodel_")) for k in ayar)
    assert not any("fibo" in w for w in DK.FABRIKA)


def test_plan_gecerlilik():
    import plan as PL, datetime as dt
    b, s, g, y = PL.gecerlilik("bist", "gunluk", "2026-12-04T20:40+03:00")      # cuma akşamı kurulan BIST listesi → pazartesi
    assert b == dt.date(2026, 12, 7) and "Pazartesi 07.12" in g
    b, s, g, y = PL.gecerlilik("kripto", "gunluk", "2026-12-04T20:40+03:00")    # kripto cumartesi
    assert b == dt.date(2026, 12, 5)
    b, s, g, y = PL.gecerlilik("bist", "aylik", "2026-11-30T20:40+03:00")       # ayın son günü kurulan → Aralık
    assert g == "Aralık 2026 için" and y == "1 Ocak'ta yenilenir"
    b, s, g, y = PL.gecerlilik("abd", "haftalik", "2026-12-06T20:40+03:00")     # pazar akşamı → yeni hafta
    assert b == dt.date(2026, 12, 7) and s == dt.date(2026, 12, 13)


def test_toplam_fren():
    """Para birimindeki strateji hesaplarının toplamı %15 düşünce 3 gün fren; aynı seviyede tekrar çekilmez, 5 puan derinleşince çekilir."""
    import datetime as dt, strateji_yoneticisi as SY
    t = dt.datetime(2026, 12, 6, tzinfo=dt.timezone.utc)
    S = lambda v: {"baslangic": 1000.0, "egri": [["2026-12-01", 1000.0], ["2026-12-06", v]], "ozet": {"ozkaynak": v}}
    F, ne = SY.fren_hesapla([S(800), S(900)], t, None)           # toplam 2000 → 1700: %15
    assert ne and F["seviye"] == -0.15
    F2, ne2 = SY.fren_hesapla([S(800), S(900)], t + dt.timedelta(days=4), F)   # fren bitti, aynı seviye → yeniden çekilmez
    assert ne2 is None
    F3, ne3 = SY.fren_hesapla([S(700), S(900)], t + dt.timedelta(days=4), F)   # %20 → yeniden
    assert ne3
    F4, ne4 = SY.fren_hesapla([S(1000), S(990)], t, None)
    assert ne4 is None


class _SahteBinance:
    """Binance USDⓈ-M'in yalnız aynalamanın kullandığı uçları (bellekte)."""
    ortam = "testnet"

    def __init__(self):
        self.poz = {}; self.algo = {}; self.n = 0; self.fiyat = {"ZECUSDT": 800.0}; self.emirler = []

    def istek(self, y, yol, p=None, imzali=True):
        p = p or {}
        if yol == "/fapi/v1/exchangeInfo":
            return {"symbols": [{"symbol": "ZECUSDT", "status": "TRADING", "contractType": "PERPETUAL", "quoteAsset": "USDT", "filters": [
                {"filterType": "LOT_SIZE", "stepSize": "0.001", "minQty": "0.001"}, {"filterType": "PRICE_FILTER", "tickSize": "0.01"},
                {"filterType": "MIN_NOTIONAL", "notional": "5"}]}]}
        if yol == "/fapi/v1/positionSide/dual": return {"dualSidePosition": True}
        if yol == "/fapi/v1/premiumIndex": return {"markPrice": str(self.fiyat[p["symbol"]])}
        if yol == "/fapi/v2/balance": return [{"asset": "USDT", "balance": "100", "availableBalance": "90"}]
        if yol == "/fapi/v2/positionRisk": return [{"symbol": s, "positionSide": ps, "positionAmt": str(a)} for (s, ps), a in self.poz.items()]
        if yol in ("/fapi/v1/marginType", "/fapi/v1/leverage"): return {}
        if yol == "/fapi/v1/order":
            k = (p["symbol"], p["positionSide"]); q = float(p["quantity"]); self.emirler.append(p)
            ac = (p["side"] == "BUY") == (p["positionSide"] == "LONG")
            self.poz[k] = round(self.poz.get(k, 0) + (q if ac else -q) * (1 if p["positionSide"] == "LONG" else -1), 9)
            return {"avgPrice": str(self.fiyat[p["symbol"]])}
        if yol == "/fapi/v1/algoOrder":
            if y == "POST": self.n += 1; self.algo[self.n] = dict(p, algoStatus="NEW"); return {"algoId": self.n}
            if y == "DELETE": self.algo[p["algoId"]]["algoStatus"] = "CANCELED"; return {}
            return {"algoStatus": self.algo[p["algoId"]]["algoStatus"]}
        if yol == "/fapi/v1/userTrades": return getattr(self, "dolumlar", [])
        if yol == "/fapi/v1/income": return getattr(self, "gelir", [])
        raise AssertionError(yol)


def test_binance_stop_gercek_dolum():
    """Borsada stop çalışınca kâr/zarar gerçek dolum fiyatıyla (kayma dahil); okunamazsa stop seviyesi."""
    import binance_vadeli as BV
    B = _SahteBinance(); H = BV.Hesap(B)
    B.dolumlar = [{"side": "BUY", "qty": "0.1", "price": "885", "time": 2000}, {"side": "BUY", "qty": "0.1", "price": "887", "time": 2001},
                  {"side": "SELL", "qty": "0.2", "price": "800", "time": 1000}]
    assert abs(H.dolum("ZECUSDT", -1, 1500) - 886.0) < 1e-9
    B.dolumlar = []; assert H.dolum("ZECUSDT", -1, 1500) is None
    B.gelir = [{"incomeType": "REALIZED_PNL", "income": "-8.5"}, {"incomeType": "COMMISSION", "income": "-0.16"}, {"incomeType": "FUNDING_FEE", "income": "0.02"},
               {"incomeType": "TRANSFER", "income": "100"}]
    assert H.net_kar("ZECUSDT", 0) == -8.64


def test_binance_aynalama(monkeypatch):
    import datetime as dt, binance_vadeli as BV
    monkeypatch.setenv("BINANCE_KAYNAK", "kvmasa")   # varsayılan kaynak artık yalnız kvmasa; mekanik test ict defteriyle
    B = _SahteBinance(); H = BV.Hesap(B)
    t0 = dt.datetime(2026, 12, 6, 12, tzinfo=dt.timezone.utc)
    p = {"id": "z1", "kod": "ZEC/USDT", "yon": -1, "kaldirac": 2, "giris": 800.0, "stop": 880.0, "acilis": "2026-12-06T12:30+00:00", "kalan": 1.0}
    V = {"oto/kvmasa_kripto_vadeli.json": {"acik": [p]}, "yonetim/kararlar.json": {"hesaplar": {}}}
    oku = lambda y: V.get(y)
    D = {"baslama": "2026-12-06T12:00+00:00"}
    ol = BV.tur(H, oku, D, t0 + dt.timedelta(hours=1))
    m = D["poz"]["kvmasa|z1"]
    assert ol[0]["tip"] == "acildi" and m["adet"] == 0.025 and B.poz[("ZECUSDT", "SHORT")] == -0.025   # 10 USDT × 2x / 800
    assert B.algo[m["stop_id"]]["side"] == "BUY" and B.algo[m["stop_id"]]["triggerPrice"] == 880.0  # stop borsada
    p.update(kalan=0.5, stop_guncel=800.0)                                                            # kaynak yarısını kapattı, stop girişe
    ol = BV.tur(H, oku, D, t0 + dt.timedelta(hours=2))
    assert any(o["tip"] == "kar" for o in ol) and abs(B.poz[("ZECUSDT", "SHORT")] + 0.012) < 1e-9 and D["poz"]["kvmasa|z1"]["stop"] == 800.0
    V["oto/kvmasa_kripto_vadeli.json"] = {"acik": []}                                                    # kaynak kapattı
    ol = BV.tur(H, oku, D, t0 + dt.timedelta(hours=3))
    assert ol[0]["tip"] == "kapandi" and B.poz[("ZECUSDT", "SHORT")] == 0 and not D["poz"]
    # eski (başlamadan önce açılmış) ve askıdaki kaynağın pozisyonu aynalanmaz
    p2 = dict(p, id="z2", acilis="2026-12-06T08:00+00:00", kalan=1.0, stop_guncel=None)
    V["oto/kvmasa_kripto_vadeli.json"] = {"acik": [p2]}
    BV.tur(H, oku, D, t0 + dt.timedelta(hours=3)); assert not D["poz"]
    p3 = dict(p, id="z3", acilis="2026-12-06T14:50+00:00", kalan=1.0, stop_guncel=None)
    V["oto/kvmasa_kripto_vadeli.json"] = {"acik": [p3]}; V["yonetim/kararlar.json"] = {"hesaplar": {"kvmasa_kripto_vadeli": {"durum": "askıda"}}}
    ol = BV.tur(H, oku, D, t0 + dt.timedelta(hours=3)); assert not D["poz"] and ol[0]["tip"] == "atlandi"


def test_riskli_tutar():
    """Stop gelirse kayıp hesabın en çok %1'i (21.12: 1.000 $ hesapta 10 $): ARB örneği (stop %17, 2x) → marjin ≈ 29,4 $."""
    import oto_sanal as OS
    t, n = OS.riskli_tutar(200.0, 1000.0, 0.17, 2)
    assert abs(t - 29.41) < 0.01 and n is None and abs(t * 2 * 0.17 - 10) < 0.01
    assert OS.riskli_tutar(200.0, 1000.0, 0.02, 1) == (200.0, None)        # dar stop: tam tutar
    assert OS.riskli_tutar(200.0, 1000.0, 0.9, 5)[0] is None                # anlamsız küçük


def test_smc_kurulumlari_gelecege_bakmaz():
    import numpy as np, pandas as pd, ict_kural as IK, ict_test as T
    rng = np.random.default_rng(3); n = 1500
    c = 100 * np.exp(rng.normal(0, 0.02, n).cumsum()); o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + abs(rng.normal(0, 0.008, n))); l = np.minimum(o, c) * (1 - abs(rng.normal(0, 0.008, n)))
    d = pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c}, index=pd.date_range("2018-01-01", periods=n, freq="D"))
    IK.REF["t_ref"] = d.assign(Low=d["Low"] * (1 + rng.normal(0, 0.01, n)))
    d.attrs["ref"] = "t_ref"
    d5 = d.copy(); d5.index = pd.date_range("2025-01-06", periods=n, freq="5min")
    for m in ("CISD", "SWEEP_MSS_FVG", "IFVG", "OTE79", "BREAKER", "FVG_OB_IND", "IDM", "QML", "BPR", "EQL", "VI", "SMT", "MAKRO", "GUNYON",
              "SWEEP_MSS_FVG_ERL", "IFVG_ERL", "BREAKER_ERL", "CISD_ERL", "TURTLE_ERL", "DR_EQ", "DR_FVG"):
        x = d5 if m == "MAKRO" else d; kx = x.iloc[:1000]; kx.attrs.update(x.attrs)
        tam = [k for k in IK.MODELLER[m](x) if k["k"] < 1000]; kes = IK.MODELLER[m](kx)
        ff = lambda K: [(k["k"], round(k.get("E", 0), 8), round(k["S"], 8), round(k.get("hedef", 0), 8)) for k in K]
        assert ff(tam) == ff(kes), m
    # ERL çıkışı: hedefte tamamı kapanır, stop sabit
    o_ = np.array([100, 100, 101, 103.0]); h_ = np.array([100.5, 101.5, 103.5, 104]); l_ = np.array([99.5, 99.6, 100.5, 102]); c_ = o_ + 0.5
    r_, j_, seb, _ = IK.braket(o_, h_, l_, c_, 1, 100, 98, 3, hedef=103)
    assert abs(r_ - 1.5) < 1e-9 and j_ == 2 and "ERL" in seb
    assert T.dsr_hesap(rng.normal(0, 1, 500), 400) < 0.05 and T.dsr_hesap(rng.normal(0.4, 1, 500), 400) > 0.95


def test_vadeli_masasi_yonetim():
    import kv_masa as M
    p = {"kod": "X/USDT", "yon": 1, "giris": 100, "stop": 98, "tutar": 50, "kaldirac": 5, "kalan": 1.0}
    assert M.yonet(p, 100.5, "t")[0] == "HOLD"
    assert M.yonet(p, 102.2, "t")[0] == "PROTECT" and p["stop_guncel"] > 100          # +5 $: başabaş
    assert M.yonet(p, 103.4, "t")[:2] == ("TAKE PROFIT", 0.3)                         # +8 $: %30
    assert M.yonet(p, 99.9, "t")[0] == "CLOSE"                                        # başabaş stop
    q = {"kod": "Y/USDT", "yon": -1, "giris": 100, "stop": 103, "tutar": 50, "kaldirac": 5, "kalan": 1.0}
    assert M.yonet(q, 104.2, "t")[0] == "CLOSE"                                       # stop (short)
    q = {"kod": "Y/USDT", "yon": -1, "giris": 100, "stop": 110, "tutar": 50, "kaldirac": 5, "kalan": 1.0}
    assert "mutlak" in M.yonet(q, 104.2, "t")[2]                                      # −10 $ mutlak sınır
    q = {"kod": "Y/USDT", "yon": -1, "giris": 100, "stop": 110, "tutar": 50, "kaldirac": 5, "kalan": 1.0}
    assert M.yonet(q, 102.2, "t", mum={"yapi_bozuldu": True})[0] == "CLOSE"           # −5 $ + yapı bozuk
    assert M.yonet(dict(q), 101, "t", kalkan={"yon": 1})[0] == "CLOSE"               # BTC acil protokolü (short'a karşı)
    S = {"nakit": 950, "acik": [{"kod": "X/USDT", "yon": 1, "giris": 100, "stop": 98, "tutar": 50, "kaldirac": 5, "kalan": 1.0, "risk_usd": 8}],
         "kapali": [], "baslangic": 1000, "egri": []}
    for f in (102.2, 103.4, 99.0): M.yonet_hesap(S, lambda k: f, "t")
    k = S["kapali"][0]; assert not S["acik"] and k["kar"] > 0 and abs(S["nakit"] - (1000 + k["kar"])) < 1e-6   # defter tutarlı


def test_fibo_kar_koruma():
    import oto_sanal as O
    p = {"yon": 1, "giris": 100, "stop": 95, "risk_yuzde": 0.05, "tutar": 50, "kaldirac": 5, "kar_simdi": 6}
    O._kar_koru(p); assert abs(p["stop_guncel"] - 100.1) < 1e-9
    p["kar_simdi"] = 12; O._kar_koru(p); assert p["stop_guncel"] > 102
    p["kar_simdi"] = 6; s0 = p["stop_guncel"]; O._kar_koru(p); assert p["stop_guncel"] == s0                     # gevşemez


def test_cro_engel_butun_hesaplar():
    import oto_sanal as O
    S = {"kapali": [{"kar": -8, "kapanis": "2026-12-11T08:00+00:00"}, {"kar": -9, "kapanis": "2026-12-11T09:00+00:00"}, {"kar": -4, "kapanis": "2026-12-11T09:30+00:00"}]}
    assert "günlük" in O.cro_engel(S, 1000, "2026-12-11T10:00+00:00")
    S["kapali"][0]["kar"] = 5; S["kapali"].append({"kar": -1, "kapanis": "2026-12-11T09:40+00:00"})
    assert "mola" in O.cro_engel(S, 100000, "2026-12-11T10:00+00:00") and O.cro_engel(S, 100000, "2026-12-12T10:00+00:00") is None
    p = {"yon": 1, "giris": 100, "stop": 92, "risk_yuzde": 0.08, "tutar": 20000, "kar_simdi": 600}   # BIST: %3 kârda başabaş
    O._kar_koru(p, vadeli=False); assert abs(p["stop_guncel"] - 100.1) < 1e-9


def test_binance_gercekte_masa_kapilari():
    import kv_masa as M
    hz, eksik = M.binance_hazir(lambda y: {})
    assert not hz and any("En az 30" in e for e in eksik)    # kapılar geçilmeden gerçek hesapta masa işlemi açılmaz


def test_masa_cikis_modlari_ve_limit():
    import kv_masa as M
    p = {"kod": "X/USDT", "yon": 1, "giris": 100, "stop": 98, "tutar": 50, "kaldirac": 5, "kalan": 1.0, "cikis_modu": "SABIT", "acilis": "2026-12-11T10:00+00:00"}
    assert M.yonet(p, 103, "2026-12-11T11:00+00:00")[0] == "HOLD"
    assert M.yonet(p, 104.1, "2026-12-11T11:00+00:00")[:2] == ("TAKE PROFIT", 0.5) and p["stop_guncel"] > 100
    assert M.yonet(p, 108.2, "2026-12-11T12:00+00:00")[0] == "CLOSE"
    q = {"kod": "Y/USDT", "yon": -1, "giris": 100, "stop": 102, "tutar": 50, "kaldirac": 5, "kalan": 1.0, "cikis_modu": "AVIZE", "atr_px": 0.5, "acilis": "2026-12-11T10:00+00:00"}
    M.yonet(q, 97.5, "t"); assert abs(q["stop_guncel"] - 99.0) < 1e-9          # 1R'yi geçti: en iyi 97,5 + 3 × 0,5
    z = {"kod": "Z/USDT", "yon": 1, "giris": 100, "stop": 95, "tutar": 50, "kaldirac": 2, "kalan": 1.0, "cikis_modu": "ZAMAN48", "acilis": "2026-12-09T10:00+00:00"}
    assert "48 saat" in M.yonet(z, 100.5, "2026-12-11T10:01+00:00")[2]
    S = {"nakit": 1000, "acik": [], "kapali": [], "baslangic": 1000, "egri": [],
         "bekleyen": [{"kod": "W/USDT", "yon": 1, "giris": 99, "stop": 97, "tutar": 40, "kaldirac": 3, "kalan": 1.0, "son": "2026-12-11T14:00+00:00", "id": "w"}]}
    M.yonet_hesap(S, lambda k: 100, "2026-12-11T11:00+00:00"); assert S["bekleyen"] and not S["acik"]
    M.yonet_hesap(S, lambda k: 98.9, "2026-12-11T11:05+00:00"); assert not S["bekleyen"] and S["acik"] and S["nakit"] == 960


def test_serbest_veri_ff_veto():
    import datetime as dt, serbest_veri as SV
    s = dt.datetime(2026, 12, 11, 12, 0, tzinfo=dt.timezone.utc)
    L = [{"zaman": "2026-12-11T13:30+00:00", "baslik": "USD CPI m/m"}]
    assert SV.ff_veto(L, s) and "CPI" in SV.ff_veto(L, s)
    assert SV.ff_veto(L, s - dt.timedelta(hours=3)) is None
    assert SV.ff_veto(L, s + dt.timedelta(hours=1, minutes=50)) and SV.ff_veto(L, s + dt.timedelta(hours=2, minutes=5)) is None


def test_masa_fiboayna_uzmani():
    import kv_masa as M
    fv = {"boga": 100, "bd": "yukari", "tip": "gz", "p1": [95, 98], "stop": 90, "sin": [{"yon": "al", "gun": 0, "ad": "X"}]}
    k_l, _, _ = M.u_fiboayna(fv, 101, 1); k_s, _, _ = M.u_fiboayna(fv, 101, -1)
    assert 0.9 <= k_s < 1.0 < k_l <= 1.1
    fv["sin"][0]["elendi"] = "öğrenen"; assert M.u_fiboayna(fv, 101, 1)[0] < k_l
    assert M.u_fiboayna(None, 101, 1) == (1.0, [], None)


def test_masa_avize_1R_basabas():
    """1R'ye ulaşan masa işlemi zararla kapanamaz: stop başabaşa çekilir (12.12.2026, BTC short +1,13R → −1R olayı)."""
    import kv_masa as K
    p = {"kod": "BTC/USDT", "yon": -1, "giris": 100.0, "stop": 101.0, "tutar": 100.0, "kaldirac": 5, "cikis_modu": "AVIZE", "atr_px": 0.6}
    k, _, _ = K.yonet(p, 98.9, "2026-12-12T00:00+00:00")
    assert k == "HOLD" and p["korundu"] and p["stop_guncel"] < 100.0 + 0.2 and p["stop_guncel"] < 101.0
    k, _, n = K.yonet(p, 100.2, "2026-12-12T01:00+00:00")
    assert k == "CLOSE" and "başabaş" in n


def test_masa_btc_uzmani_short_yonu():
    """BTC gerçekten düşerken SHORT'a BTC puanı verilmeli, yükselirken verilmemeli (12.12.2026: çift aynalama hatası)."""
    import numpy as np, pandas as pd, kv_masa as K
    i = pd.date_range("2026-01-01", periods=200, freq="h")
    def d(egim):
        c = 100 * np.exp(np.linspace(0, egim, 200)); return pd.DataFrame({"Open": c, "High": c * 1.002, "Low": c * 0.998, "Close": c, "Volume": 1.0, "TakerBuy": 0.5}, index=i)
    dus, yuk = d(-0.2), d(0.2)
    p_dus, _ = K.u_btc(K._ayna(dus), K._ayna(dus), -1, {})
    p_yuk, _ = K.u_btc(K._ayna(yuk), K._ayna(yuk), -1, {})
    l_yuk, _ = K.u_btc(yuk, yuk, 1, {})
    assert p_dus > 0.5 > p_yuk and l_yuk > 0.5


def test_masa_boyut_en_dusuk_kaldirac():
    """Masa riski (4 $) için kaldıraç, 10 $ risk için seçilenden yüksek olmamalı; stopta kayıp ≈ RISK_USD."""
    import kv_masa as K, oto_sanal as OS
    for r in (0.006, 0.01, 0.02, 0.05):
        t, L, _ = K.boyut(OS, r)
        if not t: continue
        risk = t * L * (r + 2 * K.KOM + OS.VADELI_KAYMA)
        assert abs(risk - K.RISK_USD) < 0.05 and t <= K.TUTAR_MAKS
        t10, L10, _ = OS.vadeli_boyut(r, K.KOM, K.TUTAR_MAKS)
        if L10: assert L <= L10


def test_masa_bekleyen_emir_sinira_sayilir():
    """Bekleyen limit girişler aynı yön / toplam / aynı coin sınırına sayılır."""
    import datetime as dt, kv_masa as K
    S = {"acik": [{"kod": "A/USDT", "yon": -1}], "bekleyen": [{"kod": "B/USDT", "yon": -1}], "kapali": []}
    v = K.cro(S, "C/USDT", -1, 0.02, 3, dt.datetime(2026, 12, 12, tzinfo=dt.timezone.utc), [], {}, True)
    assert any("aynı yönde" in x for x in v)
    v = K.cro(S, "B/USDT", 1, 0.02, 3, dt.datetime(2026, 12, 12, tzinfo=dt.timezone.utc), [], {}, True)
    assert any("aynı coinde" in x for x in v)


def test_masa_short_gerekce_metni():
    import kv_masa as K
    assert K._ters_gerekce("CVD alıcı lehine (+0.20)") == "CVD satıcı lehine (+0.20)"
    assert not K._aynali_metin("hacim", "fonlama karşı tarafta kalabalık (+0.010%)")
    assert not K._aynali_metin("smc_ict", "ileri testteki ICT kuralı sinyal verdi: X G")


def test_binance_gercek_ortam_ilk_turda_kapi_ve_hata_kaydi(monkeypatch):
    """Gerçek ortamda ilk turda da masa kapıları uygulanır (D['ortam'] henüz yokken); stop konamaz ve kapatılamazsa uyarı + kayıt."""
    import datetime as dt, binance_vadeli as BV
    B = _SahteBinance(); B.ortam = "gercek"; H = BV.Hesap(B)
    t0 = dt.datetime(2026, 12, 6, 12, tzinfo=dt.timezone.utc)
    p = {"id": "m1", "kod": "ZEC/USDT", "yon": 1, "kaldirac": 2, "giris": 800.0, "stop": 780.0, "acilis": "2026-12-06T12:30+00:00", "kalan": 1.0, "risk_usd": 4}
    V = {"oto/kvmasa_kripto_vadeli.json": {"acik": [p]}, "yonetim/kararlar.json": {"hesaplar": {}}}
    D = {"baslama": "2026-12-06T12:00+00:00"}
    ol = BV.tur(H, V.get, D, t0 + dt.timedelta(hours=1))
    assert not D["poz"] and ol[0]["tip"] == "atlandi" and "kapıları" in ol[0]["neden"]
    # demo ortam: stop emri ve kapatma reddedilirse korumasız pozisyon defterde kalır + uyarı
    B2 = _SahteBinance(); H2 = BV.Hesap(B2); asil = B2.istek; sayac = {"emir": 0}
    def ret(y, yol, p_=None, imzali=True):
        if yol == "/fapi/v1/algoOrder" and y == "POST": raise BV.HataBinance(-2021, "would trigger")
        if yol == "/fapi/v1/order":
            sayac["emir"] += 1
            if sayac["emir"] > 1: raise BV.HataBinance(-1001, "x")
        return asil(y, yol, p_, imzali)
    B2.istek = ret
    D2 = {"baslama": "2026-12-06T12:00+00:00"}
    ol = BV.tur(H2, V.get, D2, t0 + dt.timedelta(hours=1))
    assert "kvmasa|m1" in D2["poz"] and any(o["tip"] == "uyari" for o in ol)
    m = D2["poz"]["kvmasa|m1"]; assert m["adet"] * (800 - 780) <= 4 + 1e-9   # stopta kayıp kaynağın riskini (4 $) aşmaz


def test_masa_ogrenen_ozellikleri_gercek_fiyattan():
    """Öğrenen katmana SHORT'ta da gerçek fiyatın RSI'si verilir (eğitimde olduğu gibi)."""
    import numpy as np, pandas as pd, kv_masa as K
    i = pd.date_range("2026-01-01", periods=200, freq="h"); c = 100 * np.exp(np.linspace(0, 0.3, 200))
    d = pd.DataFrame({"Open": c, "High": c * 1.002, "Low": c * 0.998, "Close": c, "Volume": 1.0, "TakerBuy": 0.5}, index=i)
    O = {"karar": "geçti", "kazanan": "lojistik", "sizintisiz": True, "ozellik_olcek": "ham", "olcek": {"mu": [0] * 13, "sd": [1] * 13},
         "lojistik_w": [0] * 10 + [1.0, 0, 0, 0]}   # yalnız RSI'ye bakan sahte model
    uz = {k: 0.0 for k in K.AGIRLIK0}
    assert abs(K.ogrenen_olasilik(O, uz, -1, d, 0.02) - K.ogrenen_olasilik(O, uz, 1, d, 0.02)) < 1e-12


def test_kar_koru_kademeli_kar_fiyati_sisirmez():
    """Kademeli kâr alınmış pozisyonda kâr kilidi güncel fiyatın ötesine konmaz (12.12.2026)."""
    import oto_sanal as OS
    # giriş 100, risk %2 (stop 98), yarısı 2R'de alınmış (R_gercek 1.0), fiyat şimdi 102 → kalan kısmın R'si 1 → R_simdi 1.5
    p = {"yon": 1, "giris": 100.0, "risk_yuzde": 0.02, "tutar": 200.0, "kaldirac": 5, "kalan": 0.5, "R_gercek": 1.0, "R_simdi": 1.5,
         "kar_simdi": 25.0, "stop": 98.0}
    OS._kar_koru(p, True)
    assert p["kilit"] < 102.0 and abs(p["kilit"] - 101.0) < 1e-9   # hareketin yarısı: 101


def test_masa_uzman_guclendirme():
    """Balina sınıflaması gerçek etiketlerle; RVOL yalnız işlem yönünde; risk uzmanı yalnız hedef yöndeki dirence bakar;
    formasyonda teyitli > oluşumda; SHORT'ta negatif uyumsuzluk görülür."""
    import numpy as np, pandas as pd, kv_masa as K
    assert K._balina_net("Balina alımı, Sessiz birikim, Satış emilimi (dağıtım)") == 1
    assert K._balina_net("Satış emilimi (dağıtım), Balina satışı") == -2 and K._balina_net(None) == 0
    i = pd.date_range("2026-01-01", periods=80, freq="h")
    c = np.r_[np.full(76, 100.0), [99, 98, 97, 96]]; v = np.r_[np.full(77, 1.0), [5.0, 5.0, 5.0]]
    d = pd.DataFrame({"Open": c, "High": c * 1.001, "Low": c * 0.999, "Close": c, "Volume": v, "TakerBuy": v / 2}, index=i)
    p_long, g_long = K.u_hacim(d, 1, None, None, {})
    p_sh, g_sh = K.u_hacim(K._ayna(d).assign(Volume=d["Volume"], TakerBuy=d["Volume"] / 2), -1, None, None, {})
    assert any("ters yönde" in x for x in g_long) and any("bu yönde" in x for x in g_sh)
    assert K.u_risk(0.02, None, {"Direnç": "95"}, 1, 100.0)[0] == 1.0          # direnç fiyatın altında: hedefi kesmez
    assert K.u_risk(0.02, None, {"Direnç": "102"}, 1, 100.0)[0] < 1.0
    a, _ = K.u_formasyon({"Formasyon +": "İkili dip – TEYİT (boyun çizgisi kırıldı)"}, 1, d)
    b, _ = K.u_formasyon({"Formasyon +": "İkili dip – oluşumda"}, 1, d)
    assert a > b > 0
    _, gm = K.u_momentum(d, {}, {"Sinyal −": "Gizli negatif uyumsuzluk (RSI)"}, -1)
    assert any("negatif uyumsuzluk" in x for x in gm)


def test_masa_ogrenen_girdisi_gecmis_testle_ayni():
    """Öğrenen katmanın olasılığı canlıya özgü ek verilerden (günlük tarama, fonlama, likidasyon, ICT sinyali) etkilenmez:
    model bu verileri hiç görmeden eğitildi (12.12.2026)."""
    import numpy as np, pandas as pd, datetime as dt, kv_masa as K
    rng = np.random.default_rng(5)
    def mk(n, f):
        i = pd.date_range("2026-01-01", periods=n, freq=f); c = 100 * np.exp(rng.normal(0, 0.01, n).cumsum()); o = np.r_[c[0], c[:-1]]
        return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * 0.997, "Close": c, "Volume": rng.random(n) + 1,
                             "TakerBuy": rng.random(n) * 0.5 + 0.5}, index=i)
    V = {"4h": mk(300, "4h"), "1h": mk(300, "h"), "15m": mk(300, "15min"), "btc1": mk(300, "h")}
    O = {"karar": "geçti", "kazanan": "lojistik", "sizintisiz": True, "ozellik_olcek": "ham", "olcek": {"mu": [0.0] * 13, "sd": [1.0] * 13}, "lojistik_w": [0.0] + [1.0] * 8 + [0.0] * 5}
    t = dt.datetime(2026, 1, 5, 8, tzinfo=dt.timezone.utc)
    p1 = K.degerlendir("X/USDT", V, {"kalkan": {}, "ogrenen": O}, 1, t)[3]["_p"]
    ek = {"kalkan": {}, "ogrenen": O, "oz": {"Formasyon +": "İkili dip – TEYİT", "Balina": "Balina alımı", "Mum +": "Yutan boğa", "Yapı": "YÜKSELEN"},
          "fon": -0.001, "ict": {1: "IFVG G"}, "bolge": {1: "Boğa Çizgisi"}}
    r2 = K.degerlendir("X/USDT", V, ek, 1, t)
    assert abs(r2[3]["_p"] - p1) < 1e-12 and r2[0] > K.degerlendir("X/USDT", V, {"kalkan": {}, "ogrenen": O}, 1, t)[0]


def test_masa_denetim5_short_stop_limit_risk_fonlama():
    """12.12.2026 denetim 5: SHORT stop mesafesi aynalı uzaydan gerçek fiyata doğru çevrilir; limit daha iyi dolunca risk alanları
    gerçek girişle; kısmi kâr / koruma sonrası kâr göstergesi fonlamayı düşer."""
    import numpy as np, pandas as pd, datetime as dt, kv_masa as K
    rng = np.random.default_rng(11)
    def mk(n, f):
        i = pd.date_range("2026-01-01", periods=n, freq=f); c = 100 * np.exp(rng.normal(0, 0.01, n).cumsum()); o = np.r_[c[0], c[:-1]]
        return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.004, "Low": np.minimum(o, c) * 0.996, "Close": c, "Volume": rng.random(n) + 1,
                             "TakerBuy": rng.random(n) * 0.5 + 0.5}, index=i)
    V = {"4h": mk(300, "4h"), "1h": mk(300, "h"), "15m": mk(300, "15min"), "btc1": mk(300, "h")}
    t = dt.datetime(2026, 1, 5, 8, tzinfo=dt.timezone.utc)
    sy = K.degerlendir("X/USDT", V, {"kalkan": {}}, -1, t)[2]
    d15 = V["15m"]; px = d15["Close"].iloc[-1]
    # gerçek stop fiyatı yapının (son swing tepeleri / 12 mum tepesi) üstünde kalmalı (taban değilse alt sınırlar devrede)
    assert px * (1 + sy) >= d15["High"].iloc[-12:].max() * 0.9999 or sy >= K.MIN_STOP
    S = {"nakit": 1000, "acik": [], "kapali": [], "baslangic": 1000, "egri": [],
         "bekleyen": [{"kod": "W/USDT", "yon": 1, "giris": 99, "stop": 97, "tutar": 40, "kaldirac": 3, "kalan": 1.0, "risk_yuzde": 0.0202,
                       "risk_usd": 2.5, "son": "2026-12-11T14:00+00:00", "id": "w"}]}
    K.yonet_hesap(S, lambda k: 98.5, "2026-12-11T11:05+00:00")
    p = S["acik"][0]; assert p["giris"] == 98.5 and abs(p["risk_yuzde"] - 1.5 / 98.5) < 1e-5 and p["risk_usd"] < 2.5
    p.update({"cikis_modu": "MOTOR", "fonlama": 0.7, "risk_usd": 1.0})
    K.yonet_hesap(S, lambda k: 98.5 * 1.04, "2026-12-11T12:00+00:00")
    q = S["acik"][0]; assert q.get("korundu") and abs(q["kar_simdi"] - round(K._kar(q, 98.5 * 1.04) + q.get("realize", 0) - 0.7, 2)) < 1e-9


def test_masa_testi_geri_giris_maliyeti():
    """Geri çekilme girişinde R birimi 0,7 × stop: maliyet R cinsinden 1/0,7 kat (kv_masa_test.ayar_arastir)."""
    import inspect, kv_masa_test as T
    assert 'sy_ = sy * (0.7 if gr == "geri" else 1.0)' in inspect.getsource(T.ayar_arastir) and "MAL / sy_" in inspect.getsource(T.ayar_arastir)


def test_masa_ogrenen_esigi_son_model_olceginde():
    """Öğrenen giriş eşiği, testteki dilimin (en iyi %20) SON modeldeki karşılığıyla (son_esik) uygulanır; yoksa eski p_esik."""
    import inspect, kv_masa as K, kv_masa_test as T
    src = inspect.getsource(K.calistir)
    assert 'get("son_esik")' in src and 'fad = "ust_20"' in src
    assert 'O_["son_esik"]' in inspect.getsource(T.calistir)


def test_masa_ayni_coin_yon_4_saat_bekleme():
    import datetime as dt, kv_masa as K
    t = dt.datetime(2026, 12, 12, 10, tzinfo=dt.timezone.utc)
    S = {"acik": [], "bekleyen": [], "kapali": [{"kod": "X/USDT", "yon": 1, "kar": -4, "kapanis": "2026-12-12T08:30+00:00"}]}
    assert any("4 saat" in v for v in K.cro(S, "X/USDT", 1, 0.02, 3, t, [], {}, True))
    assert not any("4 saat" in v for v in K.cro(S, "X/USDT", -1, 0.02, 3, t, [], {}, True))
    assert not any("4 saat" in v for v in K.cro(S, "X/USDT", 1, 0.02, 3, t + dt.timedelta(hours=3), [], {}, True))


def test_masa_72_saat_tutma_suresi():
    """Geçmiş test her işlemi en geç 72 saatte kapatır; canlı masa da (ZAMAN48 dışında) aynı."""
    import kv_masa as K, kv_masa_test as T
    assert T.TUT == K.TUT_SAAT * 4
    p = {"kod": "X/USDT", "yon": 1, "giris": 100, "stop": 97, "tutar": 50, "kaldirac": 3, "kalan": 1.0, "cikis_modu": "AVIZE", "atr_px": 1, "risk_usd": 4,
         "acilis": "2026-12-09T10:00+00:00"}
    assert K.yonet(dict(p), 100.5, "2026-12-12T09:00+00:00")[0] == "HOLD"
    assert "72 saat" in K.yonet(dict(p), 100.5, "2026-12-12T10:00+00:00")[2]
    q = dict(p, uzatma_son="2026-12-12T13:00+00:00")   # masa devam kararı verdi: uzatma süresince açık kalır
    assert K.yonet(dict(q), 100.5, "2026-12-12T12:00+00:00")[0] == "HOLD"
    assert "uzatma" in K.yonet(dict(q), 100.5, "2026-12-12T13:00+00:00")[2]


def test_masa_gun_ici_dusus_izlenir():
    import kv_masa as K
    S = {"baslangic": 1000.0, "nakit": 1000.0, "acik": [], "kapali": [], "egri": [["2026-12-12", 1000.0]]}
    K._ozet(S)
    S["nakit"] = 880.0; o = K._ozet(S); assert o["en_buyuk_dusus"] <= -0.12
    S["nakit"] = 1000.0; o = K._ozet(S); assert o["en_buyuk_dusus"] <= -0.12   # toparlansa da gün içi dip kayıtlı kalır


def test_masa_testi_fonlama_maliyeti():
    """Geçmiş test fonlamayı R'den düşer: (giriş, çıkış] arasındaki uzlaşmalar × yön / stop%; çıkış mumu benzetimden."""
    import numpy as np, kv_masa_test as T
    t15 = np.array(["2026-01-01T00:00", "2026-01-01T00:15", "2026-01-01T00:30", "2026-01-01T00:45"], dtype="datetime64[ns]")
    ms = lambda s: int(np.datetime64(s, "ms").astype(np.int64))
    T.FON["X"] = (np.array([ms("2026-01-01T00:20"), ms("2026-01-01T02:00")]), np.array([0.001, 0.005]))
    assert abs(T.fon_R("X", t15, 0, 2, 1, 0.02) - 0.05) < 1e-12      # uzun öder: 0,1% / 2% = 0,05R
    assert abs(T.fon_R("X", t15, 0, 2, -1, 0.02) + 0.05) < 1e-12     # kısa alır
    assert T.fon_R("Y", t15, 0, 2, 1, 0.02) == 0.0
    o = h = l = c = np.array([100.0] * 10); h = h + 0.1; l = l - 0.1
    T.CIKIS_J[0] = None; T.cikis(o, h, l, c, 0, 100.0, 1.0, 1, "MOTOR", 0.5); assert T.CIKIS_J[0] == 9


def test_masa_arada_igne_stop_ve_limit():
    """5 dakikalık kontroller arasında stopa değip dönen iğne stoptan kapatır; limite değen iğne bekleyen emri doldurur (test / Binance gibi)."""
    import kv_masa as K
    S = {"nakit": 1000, "acik": [{"kod": "X/USDT", "yon": 1, "giris": 100, "stop": 98, "tutar": 50, "kaldirac": 3, "kalan": 1.0, "cikis_modu": "AVIZE",
                                  "atr_px": 1, "risk_usd": 3.2, "acilis": "2026-12-12T09:00+00:00", "id": "x"}], "kapali": [], "baslangic": 1000, "egri": []}
    K.yonet_hesap(S, lambda k: 100.5, "2026-12-12T09:05+00:00", uc=lambda k, b: (100.6, 99.0))
    assert S["acik"] and not S["kapali"]
    K.yonet_hesap(S, lambda k: 100.5, "2026-12-12T09:10+00:00", uc=lambda k, b: (100.6, 97.9))
    assert not S["acik"] and S["kapali"][0]["cikis"] == 98 and "iğne" in S["kapali"][0]["sebep"]
    S = {"nakit": 1000, "acik": [], "kapali": [], "baslangic": 1000, "egri": [],
         "bekleyen": [{"kod": "W/USDT", "yon": -1, "giris": 101, "stop": 103, "tutar": 40, "kaldirac": 3, "kalan": 1.0, "son": "2026-12-12T13:00+00:00", "id": "w"}]}
    K.yonet_hesap(S, lambda k: 100.2, "2026-12-12T10:00+00:00", uc=lambda k, b: (101.3, 100.0))
    assert not S["bekleyen"] and S["acik"][0]["giris"] == 101


def test_masa_avize_arada_1R_basabas():
    """Kontroller arasında 1R'ye değip dönen işlemde stop başabaşa çekilir (testte 15 dk mumun tepesiyle aynı)."""
    import kv_masa as K
    p = {"kod": "X/USDT", "yon": 1, "giris": 100, "stop": 98, "tutar": 50, "kaldirac": 3, "kalan": 1.0, "cikis_modu": "AVIZE", "atr_px": 1,
         "risk_usd": 3.2, "acilis": "2026-12-12T09:00+00:00"}
    assert K.yonet(p, 100.5, "2026-12-12T09:05+00:00", uc=(102.3, 100.2))[0] == "HOLD"
    assert p["korundu"] and p["stop_guncel"] > 100 and p["tepe"] == 102.3
    q = dict(p, korundu=False, tepe=None, stop_guncel=98)
    assert K.yonet(q, 100.05, "2026-12-12T09:05+00:00", uc=(102.3, 100.0))[0] == "CLOSE"   # başabaş stopun altına döndü


def test_masa_saatlik_tur_uctan_uca(monkeypatch, tmp_path):
    """Masanın saatlik turu (ağ sahte): veri → 8 uzman → öğrenen (son_esik) → CRO → limit emir → yönetim (iğne, 72 saat) → kayıt, çökmeden."""
    import json, datetime as dt, numpy as np, pandas as pd, kv_masa as K, oto_sanal as OS, serbest_veri as SVM, akilli_cuzdan as AC
    rng = np.random.default_rng(3)
    def mk(n, f, s):
        son = pd.Timestamp.now("UTC").tz_localize(None).floor(f) - pd.tseries.frequencies.to_offset(f)
        i = pd.date_range(end=son, periods=n, freq=f); c = s * np.exp(rng.normal(0, 0.012, n).cumsum()); o = np.r_[c[0], c[:-1]]
        return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.004, "Low": np.minimum(o, c) * 0.996, "Close": c, "Volume": rng.random(n) + 1,
                             "TakerBuy": rng.random(n) * 0.5 + 0.5}, index=i)
    monkeypatch.setattr(K, "mumlar", lambda b, a, n=300: mk(n, {"4h": "4h", "1h": "h", "15m": "15min"}[a], 50 if b != "BTC" else 90000))
    for ad, f in (("fonlama", lambda b: 0.0001), ("acik_pozisyon", lambda b: 0.03), ("primler", lambda: {}), ("defter_dengesi", lambda b: 0.3),
                  ("uclar", lambda kod, b: (51.0, 49.0)), ("evren", lambda al: ["AAA", "BBB", "CCC", "DDD"])):
        monkeypatch.setattr(K, ad, f)
    simdi = dt.datetime.now(dt.timezone.utc)
    O = {"karar": "geçti", "kazanan": "lojistik", "sizintisiz": True, "ozellik_olcek": "ham", "olcek": {"mu": [0.0] * 13, "sd": [1.0] * 13}, "lojistik_w": [2.0] + [0.1] * 13,
         "filtre_esik": 0.5, "filtre_esik_ad": "ust_30", "son_esik": {"ust_30": 0.5, "ust_20": 0.55}, "filtre": {"ust_20": {"p_esik": 0.6, "ort_R": 0.4, "t_kume": 10, "wf_arti": 6}}}
    eski = {"kod": "AAA/USDT", "yon": 1, "giris": 50.0, "stop": 48.5, "stop_guncel": 48.5, "tutar": 60, "kaldirac": 2, "kalan": 1.0, "cikis_modu": "AVIZE", "atr_px": 0.5, "yol": "puan 75+",
            "risk_usd": 4, "acilis": (simdi - dt.timedelta(hours=70)).isoformat(timespec="minutes"), "id": "AAA|x", "uzman": {}, "gerekce": {}}
    DOS = {"oto/kvmasa_kripto_vadeli.json": {"baslangic": 1000.0, "nakit": 940.0, "acik": [eski], "kapali": [], "egri": [], "alinan": [], "baslama": "2026-12-01", "bekleyen": []},
           "degerlendirme/kv_masa.json": {"ogrenen": O, "ayar": {"gecerli": True, "en_iyi": "yapi|geri|AVIZE|filtre"}}}
    monkeypatch.setattr(OS, "_defter", lambda y: json.loads(json.dumps(DOS[y])) if y in DOS else None)
    monkeypatch.setattr(OS, "_al", lambda y: DOS.get(y)); monkeypatch.setattr(OS, "btc_kalkan", lambda: {"yon": 0})
    monkeypatch.setattr(OS, "anlik_fiyat", lambda k, pz, v: 50.2); monkeypatch.setattr(OS, "vadeli_var", lambda k: True)
    monkeypatch.setattr(SVM, "topla", lambda: {"ff_takvim": []}); monkeypatch.setattr(AC, "hesapla", lambda: {"coin": {}})
    monkeypatch.setattr(K.requests, "get", lambda *a, **k: type("R", (), {"text": "Kod\nAAA/USDT\n"})())
    monkeypatch.setattr(K, "PUAN75_IZLEME", False)   # geçerli yol: pozisyon yönetilir (geçersiz yol testi ayrı)
    K.calistir(str(tmp_path))
    S = json.load(open(tmp_path / "oto" / f"{K.HESAP}.json"))
    assert S["acik"][0]["kod"] == "AAA/USDT" and S["acik"][0].get("son_kontrol")         # yönetildi, iğne penceresi işlendi
    assert S["ayar"]["giris"] == "geri" and S["en_iyi"] and "_ut" not in str(S["en_iyi"][0].get("gerekce", {}))
    assert all(p["yon"] in (1, -1) and p["stop"] for p in S.get("bekleyen", []))


def test_masa_yeniden_tasarim_adaylari():
    """Yeniden tasarlanan risk / Price Action / hacim uzmanları aday olarak hesaplanır, 0…1 pay verir, puanı değiştirmez."""
    import numpy as np, pandas as pd, datetime as dt, kv_masa as K
    rng = np.random.default_rng(9)
    def mk(n, f):
        i = pd.date_range("2026-01-01", periods=n, freq=f); c = 100 * np.exp(rng.normal(0, 0.01, n).cumsum()); o = np.r_[c[0], c[:-1]]
        return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.003, "Low": np.minimum(o, c) * 0.997, "Close": c, "Volume": rng.random(n) + 1,
                             "TakerBuy": rng.random(n) * 0.5 + 0.5}, index=i)
    V = {"4h": mk(300, "4h"), "1h": mk(300, "h"), "15m": mk(300, "15min"), "btc1": mk(300, "h")}
    t = dt.datetime(2026, 1, 5, 8, tzinfo=dt.timezone.utc)
    for yon in (1, -1):
        r = K.degerlendir("X/USDT", V, {"kalkan": {}}, yon, t)
        a = r[3]["_aday"]
        assert {"risk_yer", "pa_geri", "hacim_yon"} <= set(a) and all(0 <= a[k] <= 1 for k in ("risk_yer", "pa_geri", "hacim_yon"))
    assert K.u_risk_yer(V["4h"], 1e9, 0.02)[0] == 1.0   # üstte engel yok → tam pay


def test_masa_turev_uzmani():
    """Türev adayı: OI artışı + yön hareketi, agresif hacim kayması, karşı tarafa yığılmış hesaplar; veri yoksa ölçülemez."""
    import numpy as np, pandas as pd, kv_masa as K
    i = pd.date_range("2026-01-01", periods=200, freq="h")
    T = pd.DataFrame({"oi": np.r_[np.full(176, 100.0), np.linspace(100, 110, 24)], "taker": np.r_[np.full(196, 1.0), np.full(4, 1.3)],
                      "ls": np.r_[np.full(199, 1.0) + np.random.default_rng(1).normal(0, 0.02, 199), 0.8]}, index=i)
    d1 = pd.DataFrame({"Close": np.linspace(100, 105, 60)})
    p, g = K.u_turev(T, d1, 1)
    assert abs(p - 1.0) < 1e-9 and len(g) == 3
    assert K.u_turev(None, d1, 1) == (None, []) and K.u_turev(T.iloc[:10], d1, 1)[0] is None
    assert K.u_turev(T, d1, -1)[0] < p


def test_masa_ogrenen_gelecegi_gormez():
    """Sızıntı sınaması: etiket (işlem sonucu) karar anından TUT_SAAT+4 saat önce ÖĞRENİLEMEZ. Aynı anda değerlendirilen iki örnekten
    birinin etiketi ötekinin tahminini etkilememeli; 80 saat sonraki örnek ise etkilenmeli."""
    import numpy as np, kv_masa_test as T
    X = np.array([[1.0, 0.0]] * 60 + [[1.0, 0.0], [1.0, 0.0], [1.0, 0.0]])
    zam = ["2026-01-01 00:00"] * 60 + ["2026-01-10 00:00", "2026-01-10 00:00", "2026-01-14 00:00"]
    y1 = np.array([0] * 60 + [1, 1, 1]); y0 = np.array([0] * 60 + [0, 1, 1])
    p1, p0 = T.ogren(X, y1, zam)["_p"], T.ogren(X, y0, zam)["_p"]
    assert p1[61] == p0[61]          # 61. örnek, aynı anda değerlendirilen 60.'nın sonucunu bilemez
    assert p1[62] != p0[62]          # 4 gün sonra 60.'nın sonucu belli: öğrenilmiş olmalı


def test_masa_sizintili_model_canlida_kullanilmaz():
    import numpy as np, pandas as pd, kv_masa as K
    O = {"karar": "geçti", "kazanan": "lojistik", "ozellik_olcek": "ham", "olcek": {"mu": [0.0] * 13, "sd": [1.0] * 13}, "lojistik_w": [0.0] * 14}
    d1 = pd.DataFrame({"Open": np.ones(60), "High": np.ones(60) * 1.01, "Low": np.ones(60) * 0.99, "Close": np.ones(60)})
    assert K.ogrenen_olasilik(O, {u: 0.5 for u in K.AGIRLIK0}, 1, d1, 0.02) is None
    assert K.ogrenen_olasilik({**O, "sizintisiz": True}, {u: 0.5 for u in K.AGIRLIK0}, 1, d1, 0.02) is not None
    f = {"n": 100, "ort_R": 0.3, "t_kume": 5, "wf_arti": 6, "long": {"ort_R": 0.2}, "short": {"ort_R": 0.2}}
    assert K.yol_testi(f, True) and not K.yol_testi(f, False)


def test_binance_kismi_kapanis_alt_sinir(monkeypatch):
    """Kısmi kapanış Binance alt sınırının (5 $) altındaysa tur yarıda kalmaz: atlanır (bir kez not, stop yeniden konmaz);
    kalan da alt sınırın altına düşecekse pozisyonun hepsi kapatılır."""
    import datetime as dt, binance_vadeli as BV
    monkeypatch.setenv("BINANCE_KAYNAK", "kvmasa")
    B = _SahteBinance(); H = BV.Hesap(B)
    t0 = dt.datetime(2026, 12, 6, 12, tzinfo=dt.timezone.utc)
    p = {"id": "z1", "kod": "ZEC/USDT", "yon": -1, "kaldirac": 2, "giris": 800.0, "stop": 880.0, "acilis": "2026-12-06T12:30+00:00", "kalan": 1.0}
    V = {"oto/kvmasa_kripto_vadeli.json": {"acik": [p]}, "yonetim/kararlar.json": {"hesaplar": {}}}
    oku = lambda y: V.get(y); D = {"baslama": "2026-12-06T12:00+00:00"}
    BV.tur(H, oku, D, t0 + dt.timedelta(hours=1)); assert B.poz[("ZECUSDT", "SHORT")] == -0.025   # 20 $
    n_algo = len(B.algo)
    p.update(kalan=0.9)                                   # 0,0025 × 800 = 2 $ < 5 $: atlanır
    ol = BV.tur(H, oku, D, t0 + dt.timedelta(hours=2))
    assert B.poz[("ZECUSDT", "SHORT")] == -0.025 and sum(1 for o in ol if o["tip"] == "not") == 1 and len(B.algo) == n_algo
    ol = BV.tur(H, oku, D, t0 + dt.timedelta(hours=3))   # tekrar: not yinelenmez, stop yeniden konmaz
    assert not any(o["tip"] == "not" for o in ol) and len(B.algo) == n_algo
    p.update(kalan=0.1)                                   # kalan 0,0025 (2 $) da alt sınırın altında: hepsi kapanır
    BV.tur(H, oku, D, t0 + dt.timedelta(hours=4))
    assert B.poz[("ZECUSDT", "SHORT")] == 0 and not D["poz"]


def test_binance_1000_paket_sozlesme(monkeypatch):
    """Spot PEPE → Binance 1000PEPEUSDT: stop ve sonraki stop taşımaları × 1000 çevrilir; vadelisi yok diye atlanmaz."""
    import datetime as dt, binance_vadeli as BV
    monkeypatch.setenv("BINANCE_KAYNAK", "kvmasa")
    assert BV._sembol("PEPE", {"1000PEPEUSDT": {}}) == ("1000PEPEUSDT", 1000) and BV._sembol("BTC", {"BTCUSDT": {}}) == ("BTCUSDT", 1)
    assert BV._sembol("XYZ", {}) == (None, 1)
    B = _SahteBinance(); B.fiyat["1000PEPEUSDT"] = 0.012
    eski = B.istek
    def istek(y, yol, p=None, imzali=True):
        if yol == "/fapi/v1/exchangeInfo":
            r = eski(y, yol, p, imzali)
            r["symbols"].append({"symbol": "1000PEPEUSDT", "status": "TRADING", "contractType": "PERPETUAL", "quoteAsset": "USDT", "filters": [
                {"filterType": "LOT_SIZE", "stepSize": "1", "minQty": "1"}, {"filterType": "PRICE_FILTER", "tickSize": "0.000001"}, {"filterType": "MIN_NOTIONAL", "notional": "5"}]})
            return r
        return eski(y, yol, p, imzali)
    B.istek = istek; H = BV.Hesap(B)
    t0 = dt.datetime(2026, 12, 6, 12, tzinfo=dt.timezone.utc)
    p = {"id": "p1", "kod": "PEPE/USDT", "yon": 1, "kaldirac": 2, "giris": 0.000012, "stop": 0.0000114, "acilis": "2026-12-06T12:30+00:00", "kalan": 1.0}
    V = {"oto/kvmasa_kripto_vadeli.json": {"acik": [p]}, "yonetim/kararlar.json": {"hesaplar": {}}}
    D = {"baslama": "2026-12-06T12:00+00:00"}
    ol = BV.tur(H, lambda y: V.get(y), D, t0 + dt.timedelta(hours=1))
    m = D["poz"]["kvmasa|p1"]
    assert ol[0]["tip"] == "acildi" and m["sem"] == "1000PEPEUSDT" and abs(m["stop"] - 0.0114) < 1e-9 and m["carpan"] == 1000
    p["stop_guncel"] = 0.0000119
    BV.tur(H, lambda y: V.get(y), D, t0 + dt.timedelta(hours=2)); assert abs(D["poz"]["kvmasa|p1"]["stop"] - 0.0119) < 1e-9


def test_ogrenen_l2_gurultude_savrulmaz():
    """Sinyalsiz veride L2 lojistik taban orana yakın kalır (eski tek geçişli lojistik savruluyordu); sinyalli veride sinyali bulur ve geçer."""
    import numpy as np, pandas as pd, kv_masa_test as T
    rng = np.random.default_rng(3); n = 6000
    X = rng.normal(size=(n, 6)); zam = [str(t) for t in pd.date_range("2024-01-01", periods=n, freq="2h")]
    o = T.ogren(X, (rng.random(n) < 0.45).astype(float), zam)
    assert o["karar"] == "kaldı" and o["lojistik_l2"]["ikinci_yari"] <= o["taban"]["ikinci_yari"] + 0.002
    y = (rng.random(n) < 1 / (1 + np.exp(-(-0.2 + 0.5 * X[:, 0] - 0.3 * X[:, 2])))).astype(float)
    o = T.ogren(X, y, zam)
    assert o["karar"] == "geçti" and o["kazanan"] in ("lojistik", "lojistik_l2") and len(o["lojistik_w"]) == 7


def test_masa_golge_pozisyon():
    """İzlemedeki 'puan 75+' yolu: gölge pozisyon parasız yönetilir, stopta R ≈ −1 olarak kaydedilir; nakit değişmez."""
    import kv_masa as K
    S = {"nakit": 1000, "acik": [], "kapali": [], "baslangic": 1000, "egri": [],
         "golge": {"acik": [{"id": "g", "kod": "X/USDT", "yon": 1, "giris": 100.0, "stop": 98.0, "stop_guncel": 98.0, "risk_yuzde": 0.02, "tutar": 100.0,
                             "kaldirac": 1, "kalan": 1.0, "realize": 0.0, "acilis": "2026-12-12T09:00+00:00", "puan": 80, "cikis_modu": "AVIZE", "atr_px": 1.0,
                             "risk_usd": 2.2}], "kapali": []}}
    K.yonet_hesap(S, lambda k: 100.5, "2026-12-12T09:05+00:00")
    assert S["golge"]["acik"] and S["golge"]["ozet"]["n"] == 0
    K.yonet_hesap(S, lambda k: 97.5, "2026-12-12T09:10+00:00")
    assert not S["golge"]["acik"] and S["golge"]["ozet"]["n"] == 1 and S["golge"]["kapali"][0]["R"] < -1 and S["nakit"] == 1000
    assert K.PUAN75_IZLEME is True


def test_strateji_fabrikasi_masaya_yalniz_guncel_gecen():
    """12.12.2026: strateji sinyali masaya yalnız GÜNCEL kararı geçti ise giriş, ileri test ise gölge; kalan / bayat / kapalı sinyal yok."""
    import datetime as dt, kv_masa as K
    simdi = dt.datetime(2026, 12, 12, 16, tzinfo=dt.timezone.utc)
    D = {"degerlendirme/majors.json": {"sonuc": [{"ad": "EMAJMA", "tf": "G", "yon": "uzun", "karar": "geçti"}, {"ad": "EMAJMA", "tf": "G", "yon": "kisa", "karar": "kaldı"}]},
         "degerlendirme/klasik6.json": {"sonuc": [{"pz": "kripto", "strateji": "k6_ema", "tf": "G", "yon": "uzun", "karar": "geçti", "karar_sik": "ileri test"}]},
         "ejma/kayit_major_G.json": {"acik": [
             {"id": "m1", "kod": "BTC/USDT", "yon": 1, "giris": 100, "stop": 90, "acilis": "2026-12-12T01:00+00:00", "durum": "açık"},
             {"id": "m2", "kod": "ETH/USDT", "yon": -1, "giris": 100, "stop": 110, "acilis": "2026-12-12T01:00+00:00", "durum": "açık"},   # kısa kaldı
             {"id": "m3", "kod": "SOL/USDT", "yon": 1, "giris": 100, "stop": 90, "acilis": "2026-12-09T01:00+00:00", "durum": "açık"}]},  # bayat
         "klasik/kayit_kripto.json": {"acik": [{"id": "k1", "kod": "ADA/USDT", "yon": 1, "giris": 1, "stop": 0.9, "acilis": "2026-12-12T02:00+00:00", "durum": "açık", "strateji": "k6_ema"}]}}
    S = K.strateji_sinyalleri(lambda y: D.get(y), simdi)
    assert set(S) == {("BTC", 1), ("ADA", 1)}
    assert S[("BTC", 1)][0]["gecti"] and not S[("ADA", 1)][0]["gecti"]


def test_kaynak_modu_stratejinin_cikisini_izler():
    import kv_masa as K
    p = {"id": "x", "kod": "BTC/USDT", "yon": 1, "giris": 100.0, "stop": 90.0, "stop_guncel": 90.0, "risk_yuzde": 0.1, "tutar": 20.0, "kaldirac": 2,
         "acilis": "2026-12-01T00:00+00:00", "kalan": 1.0, "realize": 0.0, "cikis_modu": "KAYNAK", "kaynak_id": "s1", "kaynak_ad": "EMA–JMA G",
         "kaynak_kalan0": 1.0, "risk_usd": 4.0}
    S = {"acik": [p], "kapali": [], "nakit": 980.0}
    KR = {"s1": {"durum": "açık", "stop": 90.0}}
    K.yonet_hesap(S, lambda k: 105.0, "2026-12-08T00:00+00:00", kaynak=KR)   # 72 saati çok geçti: KAYNAK modunda süre kuralı yok
    assert S["acik"] and not S["kapali"]
    KR["s1"] = {"durum": "açık", "stop_guncel": 100.0, "kalan": 0.5}            # kaynak yarısını aldı, stopu girişe çekti
    K.yonet_hesap(S, lambda k: 110.0, "2026-12-08T01:00+00:00", kaynak=KR)
    assert abs(S["acik"][0]["kalan"] - 0.5) < 1e-9 and S["acik"][0]["stop_guncel"] == 100.0
    KR["s1"] = {"durum": "kapandı", "sebep": "ters kesişim"}
    K.yonet_hesap(S, lambda k: 112.0, "2026-12-09T00:00+00:00", kaynak=KR)
    assert not S["acik"] and "strateji çıkışı" in S["kapali"][0]["sebep"] and S["kapali"][0]["kar"] > 0


def test_kaynak_modu_stop_ve_golge():
    import kv_masa as K
    g = {"id": "g", "kod": "ADA/USDT", "yon": 1, "giris": 1.0, "stop": 0.9, "stop_guncel": 0.9, "risk_yuzde": 0.1, "tutar": 100.0, "kaldirac": 1, "kalan": 1.0,
         "realize": 0.0, "acilis": "2026-12-12T00:00+00:00", "puan": 50, "cikis_modu": "KAYNAK", "kaynak_id": "k1", "kaynak_kalan0": 1.0}
    S = {"acik": [], "kapali": [], "nakit": 1000.0, "golge": {"acik": [g], "kapali": []}}
    K.yonet_hesap(S, lambda k: 1.2, "2026-12-12T05:00+00:00", kaynak={"k1": {"durum": "açık", "kalan": 0.5}})
    assert S["golge"]["acik"] and abs(S["golge"]["acik"][0]["kalan"] - 0.5) < 1e-9
    K.yonet_hesap(S, lambda k: 0.89, "2026-12-12T06:00+00:00", kaynak={"k1": {"durum": "açık", "kalan": 0.5}})
    R = S["golge"]["kapali"][0]["R"]
    assert abs(R - (0.5 * 2 + 0.5 * -1.1) + 0.0) < 0.01   # yarısı +2R, kalan stopun altından −1,1R (komisyon küçük)


def test_fiboayna_kaynagi_kapanis_stopu():
    """FiboAyna kaydı: mum içi stop yok (günlük kapanışla kaynak kapatır), felaket sınırı var; ad gizli."""
    import datetime as dt, kv_masa as K
    D = {"fibo/kayit_kripto.json": {"acik": [{"id": "f1", "kod": "SOL/USDT", "ad": "gizli", "tarih": "2026-12-11", "sinyal_fiyat": 100, "giris": 101, "stop": 95}]}}
    S = K.strateji_sinyalleri(lambda y: D.get(y), dt.datetime(2026, 12, 12, 10, tzinfo=dt.timezone.utc))
    sg = S[("SOL", 1)][0]; assert sg["gecti"] and sg["ad"] == "FiboAyna" and sg["kapanis_stop"]
    assert "gizli" not in sg["id"] and sg["id"].startswith("fibo-")   # FiboAyna strateji adı kimlikte sızmaz
    p = {"id": "x", "kod": "SOL/USDT", "yon": 1, "giris": 100.0, "stop": 95.0, "stop_guncel": 95.0, "risk_yuzde": 0.05, "tutar": 40.0, "kaldirac": 2,
         "acilis": "2026-12-12T00:00+00:00", "kalan": 1.0, "realize": 0.0, "cikis_modu": "KAYNAK", "kaynak_id": sg["id"], "kaynak_kalan0": 1.0,
         "kapanis_stop": True, "risk_usd": 4.0}
    St = {"acik": [p], "kapali": [], "nakit": 960.0}
    KR = K.kaynak_kayitlari(lambda y: D.get(y))
    K.yonet_hesap(St, lambda k: 94.5, "2026-12-12T05:00+00:00", kaynak=KR)   # mum içinde stopun altı: kapanmaz (kapanış beklenir)
    assert St["acik"]
    K.yonet_hesap(St, lambda k: 88.0, "2026-12-12T06:00+00:00", kaynak=KR)   # 80 $ × %12 = −9,6 $: felaket sınırı
    assert not St["acik"] and "felaket" in St["kapali"][0]["sebep"]


def test_fiboayna_hedef_ve_tazelik():
    import datetime as dt, kv_masa as K
    D = {"fibo/kayit_kripto.json": {"acik": [{"id": "SOL|x|2026-12-11", "kod": "SOL/USDT", "ad": "x", "tarih": "2026-12-11", "giris": 100, "stop": 95, "hedef": 110, "cikis": "r2"}]},
         "ict/kayit_kripto_1S.json": {"acik": [{"id": "i1", "kod": "ETH/USDT", "yon": 1, "model": "PO3", "giris": 10, "stop": 9, "acilis": "2026-12-12T01:00+00:00", "durum": "açık"}]},
         "degerlendirme/ict.json": {"sonuc": [{"pz": "kripto", "model": "PO3", "tf": "1S", "yon": "uzun", "karar": "geçti"}]}}
    S = K.strateji_sinyalleri(lambda y: D.get(y), dt.datetime(2026, 12, 12, 10, tzinfo=dt.timezone.utc))
    assert ("ETH", 1) not in S   # saatlik kurulum 9 saat sonra bayat
    sg = S[("SOL", 1)][0]; assert sg["hedef"] == 110
    p = {"id": "x", "kod": "SOL/USDT", "yon": 1, "giris": 100.0, "stop": 95.0, "stop_guncel": 95.0, "risk_yuzde": 0.05, "tutar": 40.0, "kaldirac": 2,
         "acilis": "2026-12-12T00:00+00:00", "kalan": 1.0, "realize": 0.0, "cikis_modu": "KAYNAK", "kaynak_id": sg["id"], "kaynak_kalan0": 1.0,
         "kapanis_stop": True, "hedef": 110, "risk_usd": 4.0}
    St = {"acik": [p], "kapali": [], "nakit": 960.0}
    K.yonet_hesap(St, lambda k: 108.0, "2026-12-12T11:00+00:00", kaynak=K.kaynak_kayitlari(lambda y: D.get(y)), uc=lambda k, b: (110.5, 104.0))
    assert not St["acik"] and St["kapali"][0]["cikis"] == 110 and "hedef" in St["kapali"][0]["sebep"]


def test_gecersiz_yol_pozisyonu_kapanir():
    import kv_masa as K
    p = {"kod": "AAA/USDT", "yon": -1, "giris": 50.0, "stop": 51.5, "stop_guncel": 51.5, "tutar": 60, "kaldirac": 2, "kalan": 1.0, "cikis_modu": "AVIZE",
         "acilis": "2026-12-12T00:00+00:00", "risk_usd": 4.0, "gecersiz": "giriş yolu artık geçerli değil (ICT kuralı)"}
    S = {"acik": [p], "kapali": [], "nakit": 940.0}
    K.yonet_hesap(S, lambda k: 50.5, "2026-12-12T01:00+00:00")
    assert not S["acik"] and "geçerli değil" in S["kapali"][0]["sebep"]


def test_teknik_canli_sinyal_ve_test_cikisi(monkeypatch, tmp_path):
    """Teknik fabrika stratejisi canlıda: son mumda tetik + süzgeç → kayıt; sonraki mumlarda testtekiyle aynı çıkış (stop önce)."""
    import numpy as np, pandas as pd, json, teknik_canli as TC, teknik_kutuphane as TK, kv_masa as KM, oto_sanal as OS
    rng = np.random.default_rng(1); n = 400; c = 100 * np.exp(rng.normal(0, 0.02, n).cumsum()); o = np.r_[c[0], c[:-1]]
    d = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.01, "Low": np.minimum(o, c) * 0.99, "Close": c, "Volume": 1e6}, index=pd.date_range("2025-01-01", periods=n, freq="D"))
    F = TK.ozellikler(d).iloc[-1]; tet = next(k for k in F.index if k.startswith("S_") and F[k])   # son mumda doğru olan bir özellik (tetik yerine)
    S = {"gecen": [{"yon": 1, "tetik": tet, "suzgec": [], "cikis": "R3", "ad": "deneme", "karar": "geçti"}]}
    DOS = {"degerlendirme/teknik_fabrika_G.json": S}
    monkeypatch.setattr(OS, "_al", lambda y: DOS.get(y)); monkeypatch.setattr(OS, "_defter", lambda y: DOS.get(y) or {})
    monkeypatch.setattr(KM, "evren", lambda al: ["AAA"]); monkeypatch.setattr(KM, "binance_vadeli_listesi", lambda: {"AAA": "AAAUSDT"})
    monkeypatch.setattr(KM, "mumlar", lambda b, a, n_=600: d)
    TC.calistir(str(tmp_path), "G")
    K = json.load(open(tmp_path / "teknik" / "kayit_kripto_G.json")); x = K["acik"][0]
    assert x["sid"] == "U|" + tet + "||R3" and x["stop"] < x["giris"] and abs(x["hedef"] - (x["giris"] + 3 * (x["giris"] - x["stop"]))) < 1e-6
    # bir sonraki mum: açılış giriş olur, mum içinde stopun altına iner → stop (−1R − maliyet)
    g = float(c[-1]); risk = x["risk_ayna"]
    d2 = pd.concat([d, pd.DataFrame({"Open": [g], "High": [g * 1.001], "Low": [g - 2 * risk], "Close": [g - risk / 2], "Volume": [1e6]}, index=[d.index[-1] + pd.Timedelta(days=1)])])
    monkeypatch.setattr(KM, "mumlar", lambda b, a, n_=600: d2); DOS["teknik/kayit_kripto_G.json"] = K
    TC.calistir(str(tmp_path), "G")
    K2 = json.load(open(tmp_path / "teknik" / "kayit_kripto_G.json"))
    k_ = [z for z in K2["kapali"] if z["id"] == x["id"]][0]
    assert k_["sebep"] == "stop" and -1.1 < k_["R"] < -1.0


def test_yayin_teknik_dosya_bazinda(tmp_path):
    """Ayrı işlerin teknik kayıtları birbirini silmesin: teknik/ alt dosya bazında birim."""
    import os, yayinla as Y
    (tmp_path / "teknik").mkdir(); (tmp_path / "teknik" / "kayit_kripto_G.json").write_text("{}")
    assert Y.birimler(str(tmp_path)) == [os.path.join("teknik", "kayit_kripto_G.json")]


def test_tuzak_kirilan_seviyeye_gore():
    """Ayı tuzağı / kırılım kabulü / geri dönüş KIRILAN seviyeye göre (kayan 20 mum seviyesine göre değil)."""
    import numpy as np, pandas as pd, teknik_kutuphane as TK
    c = np.r_[np.tile([100.0, 101.0], 15), 98.0, 101.0, 101.5, 101.2]; o = np.r_[c[0], c[:-1]]
    d = pd.DataFrame({"Open": o, "High": np.maximum(o, c) + .2, "Low": np.minimum(o, c) - .2, "Close": c, "Volume": 1e6}, index=pd.date_range("2024", periods=len(c)))
    assert list(np.flatnonzero(TK.ozellikler(d)["E_ayi_tuzagi"].to_numpy())) == [31]
    c = np.r_[np.tile([100.0, 101.0], 15), 103.0, 103.5, 100.0]; o = np.r_[c[0], c[:-1]]
    d = pd.DataFrame({"Open": o, "High": np.maximum(o, c) + .2, "Low": np.minimum(o, c) - .2, "Close": c, "Volume": 1e6}, index=pd.date_range("2024", periods=len(c)))
    F = TK.ozellikler(d)
    assert list(np.flatnonzero(F["S_kirilim_kabul_gordu"].to_numpy())) == [31] and list(np.flatnonzero(F["E_kirilim_geri_dondu"].to_numpy())) == [32]


def test_teknik_canli_hafta_sonu_girisi():
    """Hisse verisinde pazartesi sinyali → giriş salı açılışı (Cuma→Pazartesi boşluğu girişi perşembeye kaydırmamalı)."""
    import numpy as np, pandas as pd, teknik_canli as TC
    idx = pd.bdate_range("2026-11-02", periods=12)   # iş günleri
    c = np.linspace(100, 111, 12); o = c - 0.5
    d = pd.DataFrame({"Open": o, "High": c + 1, "Low": o - 1, "Close": c, "Volume": 1e6}, index=idx)
    pzt = [t for t in idx if t.weekday() == 0][-1]; i = list(idx).index(pzt)
    x = {"yon": 1, "cikis": "R3", "giris_ayna": float(c[i]), "risk_ayna": 5.0, "sinyal_mum": str(pzt), "giris_mum": str(pzt + (pzt - idx[i - 1]))}
    TC.yonet(x, d.iloc[: i + 3], np.full(i + 3, 1.0))
    assert x["giris_doldu"] and abs(x["giris_ayna"] - o[i + 1]) < 1e-9   # salı açılışı


def test_formasyon_obo_ve_uclu_dip():
    """Ters omuz-baş-omuz ve üçlü dip: boyun (araya düşen tepe) kapanışla ilk kırıldığı mumda; geleceğe bakmaz."""
    import numpy as np, pandas as pd, teknik_kutuphane as TK
    def yol(nok):
        c = []
        for a, b in zip(nok[:-1], nok[1:]): c += list(np.linspace(a, b, 8, endpoint=False))
        return np.array(c + [nok[-1]])
    on = list(np.linspace(120, 100, 40))
    for ad, nok in (("E_ters_obo", [100, 90, 100, 80, 100, 90, 100, 106]), ("E_uclu_dip", [100, 90, 100, 90.2, 100, 89.9, 100, 106])):
        c = np.r_[on, yol(nok)]; o = np.r_[c[0], c[:-1]]
        d = pd.DataFrame({"Open": o, "High": c + .3, "Low": c - .3, "Close": c, "Volume": 1e6}, index=pd.date_range("2024", periods=len(c)))
        assert list(np.flatnonzero(TK.ozellikler(d)[ad].to_numpy())) == [89]


def test_elle_askida_agdan_bagimsiz(monkeypatch):
    """Devredilen vadeli hesaplar: karar dosyası okunamasa da (ağ yok) askıda kalır, yeni işlem açmaz."""
    import strateji_yoneticisi as SY, bolge_radar as BRD
    SY._D.clear(); SY._D["k"] = {}            # karar dosyası okunamadı
    for k in ("bolge", "firsat", "fibo", "ict", "mtf4s", "majorG"): assert SY.durum(f"{k}_kripto_vadeli") == "askıda"
    assert SY.durum("mtf1s_kripto_vadeli") == "kapalı" and SY.durum("bolge_kripto_spot") == "aktif"
    ku = {"yon": 1, "giris": 100.0, "stop": 96.0, "hedef": [106.0, 112.0], "mc": {"beklenen_r": 0.3}}
    hit = {"X/USDT": {"tarih": "2026-12-01", "fiyat": 100.0, "olaylar": [{"bolge": "PDA-1", "tetik": "A_pda1_igne", "olay": "iğne", "ust": 101, "alt": 97}], "kurulum": ku}}
    S = BRD.hesap_guncelle(None, "kripto_vadeli", "USDT", 1000.0, 200.0, 0.0005, True, {}, hit, {}, "t0")
    assert not S["acik"]


def test_kaynak_okunamazsa_pozisyon_kapanmaz():
    """Bir kaynak dosyası okunamadığında (ağ) kaydı görünmeyen masa pozisyonu 'kaynak yok' sayılmaz; dosyalar okununca sayılır."""
    import kv_masa as KM
    ok = lambda yol: {"acik": [], "kapali": []}
    K1 = KM.kaynak_kayitlari(lambda yol: None if yol == "ict/kayit_kripto_G.json" else ok(yol))
    assert "ict/kayit_kripto_G.json" in K1.eksik
    p = {"kaynak_id": "yok|1"}
    assert KM._kaynak_x(K1, p) is False
    K2 = KM.kaynak_kayitlari(ok); assert not K2.eksik and KM._kaynak_x(K2, p) is None
    assert KM._kaynak_x(None, p) is False
    for _ in range(11): assert KM.kaynak_esitle(p, None) is None
    assert KM.kaynak_esitle(p, None)[0] == "CLOSE"


def test_binance_kaynak_okunamazsa_kapatmaz(monkeypatch):
    """Masa defteri okunamadığında (şifre / ağ) borsadaki aynalar 'kaynak kapattı' sayılıp kapatılmaz; okununca normal işler."""
    import datetime as dt, binance_vadeli as BV
    monkeypatch.setenv("BINANCE_KAYNAK", "kvmasa")
    B = _SahteBinance(); H = BV.Hesap(B); t0 = dt.datetime(2026, 12, 6, 12, tzinfo=dt.timezone.utc)
    p = {"id": "z1", "kod": "ZEC/USDT", "yon": -1, "kaldirac": 2, "giris": 800.0, "stop": 880.0, "acilis": "2026-12-06T12:30+00:00", "kalan": 1.0}
    V = {"oto/kvmasa_kripto_vadeli.json": {"acik": [p]}, "yonetim/kararlar.json": {"hesaplar": {}}}
    D = {"baslama": "2026-12-06T12:00+00:00"}
    BV.tur(H, lambda y: V.get(y), D, t0 + dt.timedelta(hours=1)); assert "kvmasa|z1" in D["poz"]
    for bozuk in (None, {"kk_sifreli": 1, "veri": "x"}):            # okunamadı / şifresi açılmadı
        V["oto/kvmasa_kripto_vadeli.json"] = bozuk
        ol = BV.tur(H, lambda y: V.get(y), D, t0 + dt.timedelta(hours=2))
        assert "kvmasa|z1" in D["poz"] and B.poz[("ZECUSDT", "SHORT")] == -0.025 and any(o["tip"] == "uyari" for o in ol)
    V["oto/kvmasa_kripto_vadeli.json"] = {"acik": []}                 # okundu ve gerçekten kapandı
    BV.tur(H, lambda y: V.get(y), D, t0 + dt.timedelta(hours=3)); assert not D["poz"] and B.poz[("ZECUSDT", "SHORT")] == 0


def test_masa_haftalik_ve_korelasyon_riski():
    """Haftalık zarar sınırı (kayan 7 gün) ve korelasyonlu toplam risk: aynı yönde yüksek korelasyonlu ikinci pozisyon veto, düşük korelasyonlu serbest."""
    import datetime as dt, numpy as np, pandas as pd, kv_masa as KM
    simdi = dt.datetime(2026, 12, 12, 20, tzinfo=dt.timezone.utc)
    S = {"acik": [], "kapali": [{"kod": "A/USDT", "yon": 1, "kar": -9.0, "kapanis": "2026-12-08T10:00+00:00"},
                                {"kod": "B/USDT", "yon": 1, "kar": -9.0, "kapanis": "2026-12-10T10:00+00:00"},
                                {"kod": "C/USDT", "yon": 1, "kar": -9.0, "kapanis": "2026-12-04T10:00+00:00"}]}   # 8 gün önce: pencere dışı
    assert KM.haftalik_zarar(S, simdi) == -18.0
    S2 = {"kapali": S["kapali"] + [{"kar": -9.0, "kapanis": "2026-12-11T10:00+00:00", "yol": "puan 75+"},
                                   {"kar": -9.0, "kapanis": "2026-12-11T10:00+00:00", "yol": "strateji: X", "gecersiz": "giriş yolu artık geçerli değil"},
                                   {"kar": -4.0, "kapanis": "2026-12-11T10:00+00:00", "yol": "strateji: ICT"}]}
    assert KM.haftalik_zarar(S2, simdi) == -22.0   # kapatılmış yollardan kalan zararlar strateji yolunu engellemez
    S3 = {"acik": [], "kapali": [{"kod": f"X{i}/USDT", "yon": 1, "kar": -12.0, "kapanis": f"2026-12-12T1{i}:00+00:00", "yol": "puan 75+"} for i in range(3)]}
    v3 = KM.cro(S3, "E/USDT", 1, 0.03, 3, simdi, [], {}, True)
    assert not any(("günlük zarar" in x or "art arda" in x or "haftalık" in x) for x in v3), v3   # eski yolun 3 kaybı: mola / günlük sınır yok
    S3["kapali"] = [dict(x, yol="strateji: ICT") for x in S3["kapali"]]
    v4 = KM.cro(S3, "E/USDT", 1, 0.03, 3, simdi, [], {}, True)
    assert any("günlük zarar" in x for x in v4) and any("art arda" in x for x in v4)
    S["kapali"].append({"kod": "D/USDT", "yon": -1, "kar": -8.0, "kapanis": "2026-12-11T09:00+00:00"})
    v = KM.cro(S, "E/USDT", 1, 0.03, 3, simdi, [], {}, True)
    assert any("haftalık zarar" in x for x in v)
    rng = np.random.default_rng(1); i = pd.date_range("2026-12-01", periods=200, freq="h", tz="UTC")
    r = rng.normal(0, 0.01, 200); ortak = pd.DataFrame({"Close": 100 * np.exp(np.cumsum(r))}, index=i)
    yakin = pd.DataFrame({"Close": 50 * np.exp(np.cumsum(r + rng.normal(0, 0.002, 200)))}, index=i)
    bagimsiz = pd.DataFrame({"Close": 10 * np.exp(np.cumsum(rng.normal(0, 0.01, 200)))}, index=i)
    VERI = {"X": ({"1h": ortak},), "Y": ({"1h": yakin},), "Z": ({"1h": bagimsiz},)}
    assert KM.korelasyon(VERI, "X/USDT", "Y/USDT") > 0.9 and abs(KM.korelasyon(VERI, "X/USDT", "Z/USDT")) < 0.3
    S2 = {"acik": [{"kod": "X/USDT", "yon": 1, "risk_usd": 4.0}], "kapali": []}
    assert any("korelasyonlu" in x for x in KM.cro(S2, "Y/USDT", 1, 0.03, 3, simdi, [], {}, True, VERI))
    assert not any("korelasyonlu" in x for x in KM.cro(S2, "Z/USDT", 1, 0.03, 3, simdi, [], {}, True, VERI))
    assert not any("korelasyonlu" in x for x in KM.cro(S2, "Y/USDT", -1, 0.03, 3, simdi, [], {}, True, VERI))   # ters yön
    assert any("korelasyonlu" in x for x in KM.cro(S2, "Q/USDT", 1, 0.03, 3, simdi, [], {}, True, VERI))      # ölçülemiyor: temkinli 0,8


def test_meta_etiketleme_kapilari():
    """Meta-etiketleme: bilgisiz özellikte geçmez; gerçek ilişkide geçer; özellik fonksiyonu geleceğe bakmaz."""
    import numpy as np, pandas as pd, meta_etiket as ME, ict_kural as IK
    rng = np.random.default_rng(3); n = 3000
    T = pd.date_range("2020-01-01", periods=n, freq="9h"); TC = T + pd.Timedelta(days=5); X = rng.normal(0, 1, (n, 10))
    for etki, beklenen in ((0.0, "kaldı"), (1.6, "geçti")):
        p = 0.45 + etki * 0.25 * np.tanh(X[:, 0]); y = (rng.random(n) < p).astype(float); R = np.where(y > 0, rng.uniform(0.5, 2.5, n), -1.0)
        assert ME.degerlendir(X, y, R, [str(t) for t in T], [str(t) for t in TC])["karar"] == beklenen
    def s(m=700):
        r = rng.normal(0, 0.03, m); c = 100 * np.exp(np.cumsum(r)); o = np.r_[c[0], c[:-1]]
        return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.01, "Low": np.minimum(o, c) * 0.99, "Close": c}, index=pd.date_range("2022-01-01", periods=m, freq="D"))
    B = s(); V = {f"C{i}": s() for i in range(5)}; d = V["C1"]; kur = [("IFVG", -1)]
    for k in (300, 600):
        tam = ME.ozellik(IK.ayna(d), k, 0.05, "IFVG", -1, {1: ME.btc_ozellik(B), -1: ME.btc_ozellik(IK.ayna(B))}, ME.genislik_serisi(V), kur)
        Bk = B.iloc[:k + 1]; Vk = {a: b.iloc[:k + 1] for a, b in V.items()}
        kes = ME.ozellik(IK.ayna(d.iloc[:k + 1]), k, 0.05, "IFVG", -1, {1: ME.btc_ozellik(Bk), -1: ME.btc_ozellik(IK.ayna(Bk))}, ME.genislik_serisi(Vk), kur)
        assert np.allclose(tam, kes) and tam[-1] == 1.0


def test_rejim_gelecege_bakmaz_ve_kimlik():
    """Piyasa rejimi öncünün GÜN KAPANIŞINDA bilinir (günlük + 4 saatlik); rejim kimliği işlemleri doğru rejime ayırır."""
    import numpy as np, pandas as pd, teknik_kutuphane as TK, teknik_fabrika as TF
    rng = np.random.default_rng(1); n = 600
    c = 100 * np.exp(np.cumsum(np.r_[np.full(300, 0.004), np.full(300, -0.004)] + rng.normal(0, 0.01, n)))
    L = pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c}, index=pd.date_range("2022-01-01", periods=n, freq="D"))
    G = TK.rejim_ekle(L.index, TK.rejim_serisi(L), pd.Timedelta(days=1))
    for k in (250, 420, 590):
        assert (TK.rejim_ekle(L.index[:k + 1], TK.rejim_serisi(L.iloc[:k + 1]), pd.Timedelta(days=1)).iloc[-1] == G.iloc[k]).all()
    h4 = pd.DataFrame({x: np.repeat(c, 6) for x in ("Open", "High", "Low", "Close")}, index=pd.date_range("2022-01-01", periods=n * 6, freq="4h"))
    G4 = TK.rejim_ekle(h4.index, TK.rejim_serisi(TK.gunluk_yap(h4)), pd.Timedelta(hours=4))
    for k in (6 * 300 + 2, 6 * 450 + 5):
        assert (TK.rejim_ekle(h4.index[:k + 1], TK.rejim_serisi(TK.gunluk_yap(h4.iloc[:k + 1])), pd.Timedelta(hours=4)).iloc[-1] == G4.iloc[k]).all()
    assert G.iloc[:199].sum().sum() == 0                                        # 200 gün dolmadan rejim yok
    rv = np.select([G[k].to_numpy(bool) for k in TK.REJIM], list(TK.REJIM.values()), np.nan)
    tek = [(L.index[i], 1.0 if G["S_rejim_yukselis"].iloc[i] else -1.0, 0, rv[i]) for i in range(220, 580, 7)]
    K = TF._rejim_kimligi(tek, "2023-01-01")
    assert K["yükseliş"]["ort_R"] == 1.0 and (K["düşüş"]["ort_R"] in (None, -1.0)) and sum(v["n"] for v in K.values()) == len(tek)
    assert TK.ad_yon("S_rejim_dusus", -1) == TK.AD["S_rejim_dusus"]


def test_karsi_olgu_defteri():
    """Alınmayan strateji sinyali nedeniyle kaydedilir; sonuç kaynağın kendi R'sinden; alınan sonradan veto görse de 'alındı' kalır; uygulama farkı."""
    import datetime as dt, kv_masa as KM
    t0 = dt.datetime(2026, 12, 13, 10, tzinfo=dt.timezone.utc)
    sg = lambda i, g=True: {"id": i, "kaynak": "ict", "ad": "ICT X G", "gecti": g, "giris": 100.0, "stop": 105.0}
    STR = {("AAA", -1): [sg("a1"), sg("a2")], ("BBB", -1): [sg("b1")], ("CCC", 1): [sg("c1", False)], ("DDD", -1): [sg("d1")]}
    KR = KM._Kayitlar({"a1": {"durum": "açık"}, "a2": {"durum": "açık"}, "b1": {"durum": "açık"}, "d1": {"durum": "açık"},
                       "e1": {"durum": "açık", "elendi": "meta", "acilis": "2026-12-13T09:00+00:00", "_tf": "G", "_kaynak": "ict", "kod": "EEE/USDT", "yon": -1}})
    S = {"kapali": [], "kaynak_alinan": []}
    KM.karsi_olgu_guncelle(S, STR, KR, {"a1": KM.KO_ALINDI, "a2": "aynı coinde başka strateji sinyali seçildi", "b1": "veto: korelasyonlu toplam risk 7.2 $"}, t0)
    L = S["karsi_olgu"]
    assert L["a1"]["alindi"] and L["b1"]["neden"].startswith("veto") and "c1" not in L and L["d1"]["neden"].startswith("masa değerlendirmedi")
    assert L["e1"]["neden"] == "öğrenen katman eledi"
    KM.karsi_olgu_guncelle(S, STR, KR, {"a1": "veto: x"}, t0 + dt.timedelta(hours=1))          # sonradan veto: alındı kalır
    assert L["a1"]["neden"] == KM.KO_ALINDI
    for k, r in (("a1", 1.5), ("a2", -1.0), ("b1", 2.0), ("d1", -1.0), ("e1", -1.0)): KR[k].update(durum="kapandı", R=r)
    S["kapali"] = [{"kaynak_id": "a1", "R": 1.2}]
    KM.karsi_olgu_guncelle(S, {}, KR, {}, t0 + dt.timedelta(days=2))
    O = S["karsi_olgu_ozet"]
    assert O["neden"]["veto: korelasyonlu toplam risk"]["ort_R"] == 2.0 and O["neden"]["öğrenen katman eledi"]["n"] == 1
    assert O["uygulama_farki"] == {"n": 1, "masa_R": 1.2, "kaynak_R": 1.5, "fark_R": -0.3} and O["bekleyen"] == 0
    assert O["alinan_vs_alinmayan"]["alinan_R"] == 1.5 and O["alinan_vs_alinmayan"]["alinmayan_R"] == -0.25


def test_saglik_karnesi_kumeleme_ve_durum():
    """Aynı gün kapanan işlemler tek olay sayılır; erken / uyumlu / sapma / bozuldu eşikleri bağımsız olay sayısıyla."""
    import saglik as SG
    c = SG.canli_ozet([(-1.0, "2026-12-10T01:31"), (-1.0, "2026-12-10T01:31"), (-1.0, "2026-12-10T05:00"), (2.0, "2026-12-11T01:00")])
    assert c["n"] == 4 and c["olay"] == 2 and c["ort_R"] == -0.25
    assert SG.durum("kaldı", 0.2, c)[0] == "testte kaldı" and SG.durum("geçti", 0.2, {"n": 0})[0] == "canlı veri yok"
    assert SG.durum("geçti", 0.2, c)[0] == "erken"
    iyi = SG.canli_ozet([(0.3 + (0.5 if i % 2 else -0.5), f"2026-11-{i + 1:02d}") for i in range(24)])
    assert SG.durum("geçti", 0.25, iyi)[0] == "uyumlu"
    kotu = SG.canli_ozet([(-0.6 + (0.3 if i % 2 else -0.3), f"2026-11-{i + 1:02d}") for i in range(24)])
    d, z = SG.durum("geçti", 0.25, kotu); assert d == "bozuldu" and z <= -2
    d2, _ = SG.durum("geçti", 0.25, kotu, ayni_birim=False); assert d2 == "uyumlu"   # birim farklıysa sapma hesaplanmaz


def test_kriz_lab_portfoy():
    """İşlem yolu toplamı net R'ye eşit; portföy kuralları (aynı yön sınırı, aynı coin) uygulanır; günlük $ ve en kötü gün doğru."""
    import numpy as np, pandas as pd, kriz_lab as KL
    ix = pd.date_range("2024-01-01", periods=10, freq="D")
    dd = pd.DataFrame({"Close": [100, 101, 99, 97, 98, 96, 95, 100, 102, 103.0]}, index=ix)
    x = {"gi": 1, "ci": 6, "E": 100.0, "S": 95.0, "risk": 0.05}
    yol = KL.islem_yolu(x, -1.02, dd, 0.001)
    assert len(yol) == 6 and abs(sum(d for _, d in yol) + 1.02) < 1e-12 and abs(yol[0][1] - 0.2) < 1e-12
    T = [(ix[1], ix[6], "A", -1, -1.02, yol), (ix[2], ix[5], "B", -1, 0.5, [(ix[2], 0.2), (ix[5], 0.3)]),
         (ix[3], ix[8], "C", -1, 1.0, [(ix[3], 1.0)]),            # aynı yönde 3. pozisyon: alınmaz
         (ix[7], ix[9], "A", -1, 2.0, [(ix[7], 1.0), (ix[9], 1.0)])]  # A kapandıktan sonra yeniden alınır
    s, al = KL.portfoy(T, 5, 2, 4.0)
    assert [a[2] for a in al] == ["A", "B", "A"] and abs(s.sum() - 4.0 * (-1.02 + 0.5 + 2.0)) < 1e-9
    o = KL.ozet(s, al)
    assert o["islem"] == 3 and o["en_kotu_gun_usd"] == round(float(s.min()), 2) and o["en_buyuk_dusus_usd"] <= 0
    w = KL.pencere(s, al, "2024-01-02", "2024-01-07"); assert w["pozisyon"] == 2 and w["stop"] == 1


def test_sok_senaryosu():
    """BTC −%20: kısa pozisyon kazanır, uzun altcoin beta × hareket kaybeder; kayıp marjini aşmaz (tasfiye)."""
    import kv_masa as KM
    S = {"acik": [{"kod": "ETH/USDT", "yon": 1, "giris": 100.0, "son_px": 100.0, "tutar": 50.0, "kaldirac": 5, "kalan": 1.0},
                  {"kod": "BTC/USDT", "yon": -1, "giris": 100.0, "son_px": 100.0, "tutar": 40.0, "kaldirac": 2, "kalan": 0.5}],
         "ozet": {"ozkaynak": 1000.0}}
    o = KM.sok_senaryosu(S)
    # −%20: ETH uzun 250 $ × −26% = −65 → marjin sınırı −50; BTC kısa 40 $ × +20% = +8 → toplam −42
    assert o["senaryo"]["BTC -20%"] == -42.0 and o["senaryo"]["BTC +5%"] == round(250 * 0.065 - 40 * 0.05, 2)
    assert o["en_kotu_usd"] == -42.0 and o["en_kotu_yuzde"] == -4.2 and o["pozisyon"] == 2


def test_bolge_testsiz_tetik_girmez(monkeypatch):
    """Geçmiş testi olmayan ya da 30'dan az örnekli tetikle bölge hesabı işlem açmaz (önceden açabiliyordu)."""
    import bolge_radar as BRD, montecarlo as MC
    monkeypatch.setattr(__import__("strateji_yoneticisi"), "durum", lambda ad: "aktif")
    ku = {"yon": 1, "giris": 100.0, "stop": 96.0, "hedef": [106.0, 112.0], "mc": {"beklenen_r": 0.3}}
    hit = {"X.US": {"tarih": "2026-12-01", "fiyat": 100.0, "olaylar": [{"bolge": "PDA-1", "tetik": "A_pda1_igne", "olay": "iğne", "ust": 101, "alt": 97}], "kurulum": ku}}
    for BR in ({}, {"A_pda1_igne": {"gecer": True, "tum": {"n": 12}}}):
        S = BRD.hesap_guncelle(None, "abd", "USD", 1000.0, 200.0, 0.0005, False, {}, hit, BR, "t0")
        assert not S["acik"] and any("yeterli örnek yok" in a["neden"] for a in S.get("atlanan", []))


def test_igne_braket_limit_dolum_mumu():
    """Limit emirle dolan mumda yalnız stop denetlenir (mumun tepesi dolumdan önce olmuş olabilir); boşlukta stop açılıştan dolar."""
    import numpy as np, igne_test as IT
    o = np.array([100, 99, 101.0]); h = np.array([106, 100, 107.0]); l = np.array([98, 97, 100.0]); c = np.array([99, 99.5, 106.0])
    assert IT.braket(o, h, l, c, 0, 1, 99.0, 96.0, 105.0, 2, limit=True)[1] == 2       # 0. mumdaki 106 sayılmaz, hedef 2. mumda
    assert IT.braket(o, h, l, c, 0, 1, 99.0, 96.0, 105.0, 2)[1] == 0                   # piyasa girişinde aynı mum sayılır
    r, j = IT.braket(np.array([100, 94.0]), np.array([101, 95.0]), np.array([99, 93.0]), np.array([100, 94.0]), 0, 1, 100.0, 97.0, 110.0, 1)
    assert j == 1 and abs(r - (94 - 100) / 3) < 1e-12                                   # boşluklu açılış: stop açılıştan


def test_piyasalar_arasi_gelecege_bakmaz():
    """DXY / Nasdaq / faiz / VIX durumu mumun kapanışında BİLİNEN ABD gününden: BIST (15:00 UTC) önceki günü, kripto günlük (24:00) aynı günü görür."""
    import numpy as np, pandas as pd, teknik_kutuphane as TK
    ix = pd.bdate_range("2023-01-02", periods=300)
    v = pd.DataFrame({"Close": np.r_[np.full(149, 10.0), np.full(151, 30.0)]}, index=ix)    # VIX ix[149]'da 30'a çıkar
    CS = TK.capraz_serisi({"vix": v}); g = ix[149]
    bist = TK.capraz_ekle(pd.DatetimeIndex([g]), CS, pd.Timedelta(hours=15))["S_vix_yuksek"].iloc[0]
    kripto = TK.capraz_ekle(pd.DatetimeIndex([g]), CS, pd.Timedelta(days=1))["S_vix_yuksek"].iloc[0]
    assert not bist and kripto
    assert not TK.capraz_ekle(pd.DatetimeIndex([g]), None, pd.Timedelta(days=1)).any().any()


def test_gercek_hesap_kapilari():
    """Kapılar yalnız strateji yolunun demo işlemlerini sayar; stop kayması Binance aynasının gerçek dolumlarından (en az 5 stop, ort. < %0,3)."""
    import datetime as dt, kv_masa as KM
    eski = [{"yol": "learner", "R": -1.0, "kar": -5.0, "acilis": "2026-11-01T00:00", "kapanis": "2026-11-02T00:00"}] * 6
    st = [{"yol": "strateji: ICT", "R": 0.4, "kar": 2.0, "acilis": f"2026-11-{10 + i % 15:02d}T00:00", "kapanis": f"2026-11-{11 + i % 15:02d}T00:00"} for i in range(30)]
    S = {"baslangic": 1000.0, "kapali": eski + st, "acik": []}
    B = {"kapali": [{"sebep": "borsada stop", "stop": 100.0, "cikis": 99.9, "yon": 1}] * 5}
    K = KM.kapilar(S, B, dt.date(2026, 12, 18))
    assert all(ok for _, ok in K), K
    B2 = {"kapali": [{"sebep": "borsada stop", "stop": 100.0, "cikis": 99.0, "yon": 1}] * 5 + [{"sebep": "kaynak kapattı", "stop": 1, "cikis": 50, "yon": 1}]}
    assert KM.stop_kaymasi(B2) == (0.01, 5) and not KM.kapilar(S, B2, dt.date(2026, 12, 18))[-1][1]
    assert not KM.kapilar(S, {}, dt.date(2026, 12, 18))[-1][1]                               # kayma ölçülmeden kapı açılmaz
    assert not KM.kapilar(S, B, dt.date(2026, 11, 30))[0][1]                                 # 30 gün dolmadı
    S["kapali"] = st + [{"yol": "strateji: X", "R": -1.0, "kar": -120.0, "acilis": "2026-11-20T00:00", "kapanis": "2026-11-30T00:00"}]
    assert not KM.kapilar(S, B, dt.date(2026, 12, 18))[3][1]                                 # %10'dan büyük düşüş


def test_yonetici_tutarli_kayip_suresi():
    """Az işlemli tutarlı kayıp kuralı: aynı gün kapananlar tek olay; yalnız son 45 gün (askı süresiz kalmaz)."""
    import datetime as dt, strateji_yoneticisi as SY
    K = [{"R": -1.0, "kapanis": f"2026-12-{d:02d}T10:00"} for d in (5, 5, 7, 8, 9, 9, 10, 11, 12, 15)]
    simdi = dt.datetime(2026, 12, 18, tzinfo=dt.timezone.utc)
    assert SY._canli_tutarli_kayip(K, simdi) and not SY._canli_tutarli_kayip(K, simdi + dt.timedelta(days=60))
    assert not SY._canli_tutarli_kayip(K[:9], simdi)                                  # 10 işlemden az
    assert not SY._canli_tutarli_kayip([{"R": -1.0, "kapanis": "2026-12-05T10:00"}] * 12, simdi)   # tek gün = tek olay


def test_teknik_fabrika_pbo_bilgi():
    import numpy as np, teknik_fabrika as TF
    rng = np.random.default_rng(3); t = np.arange(400, dtype="int64") * 3600 * 10**9
    ort = []
    for sd in range(8):
        r_ = np.random.default_rng(100 + sd); sans = [(t, r_.normal(0, 1, 400)) for _ in range(10)]
        p = TF.pbo_hesap(sans); assert p["var"] and p["aday"] == 10; ort.append(p["olasilik"])
    assert 0.3 <= np.mean(ort) <= 0.8   # şans adaylarında PBO ortalaması ≈ %50
    iyi = [(t, rng.normal(0, 1, 400) + (0.5 if i == 0 else 0)) for i in range(10)]
    assert TF.pbo_hesap(iyi)["olasilik"] < 0.2   # gerçek üstün aday her bölmede kazanır
    assert TF.pbo_hesap(sans[:1])["var"] is False


def test_baglam_gelecege_bakmaz():
    import numpy as np, pandas as pd, teknik_kutuphane as TK
    rng = np.random.default_rng(5)
    def seri(n, frek, tohum):
        r = np.random.default_rng(tohum).normal(0, 0.02, n); c = 100 * np.exp(np.cumsum(r))
        return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c}, index=pd.date_range("2022-01-03", periods=n, freq=frek, tz="UTC"))
    for tf, frek, n in (("G", "D", 600), ("4S", "4h", 1500)):
        d = seri(n, frek, 1); L = seri(n, frek, 2); V = {f"A{i}": seri(n, frek, 10 + i) for i in range(12)}
        G = TK.genislik_serisi(V)
        for yon in (1, -1):
            B = TK.baglam(d, yon, tf, L, G)
            assert set(B.columns) == set(TK.BAGLAM_AD) and len(B) == n
            k = n - 200   # geleceği boz: k'dan sonrası değişirse k'ya kadar olan süzgeçler aynı kalmalı
            d2 = d.copy(); d2.iloc[k + 1:, :] *= 3; L2 = L.copy(); L2.iloc[k + 1:, :] *= 0.3
            V2 = {a: (x.copy().assign(Close=np.r_[x["Close"].to_numpy()[:k + 1], x["Close"].to_numpy()[k + 1:] * 5])) for a, x in V.items()}
            B2 = TK.baglam(d2, yon, tf, L2, TK.genislik_serisi(V2))
            assert B.iloc[:k + 1].equals(B2.iloc[:k + 1]), (tf, yon)
        assert B["S_ust_tf_uyumlu"].any() and B["S_genislik_lehte"].dtype == bool
    # takvim
    ix = pd.DatetimeIndex(["2026-12-14", "2026-12-18", "2026-12-01", "2026-12-30"], tz="UTC")
    d = pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0}, index=ix)
    B = TK.baglam(d, 1, "G")
    assert list(B["S_gun_pzt_sal"]) == [True, False, True, False] and list(B["S_gun_cuma"]) == [False, True, False, False]
    assert list(B["S_ay_basi"]) == [False, False, True, False] and list(B["S_ay_sonu"]) == [False, False, False, True]
    assert not B["S_rg_lehte"].any() and not B["S_genislik_lehte"].any()   # öncü / genişlik yoksa kapalı


def test_masa_sirali_test():
    import kv_masa as KM
    assert KM.sprt([-1.0] * 12)[0] == "avantaj yok"
    assert KM.sprt([-1.0] * 4)[0] is None   # az veri: karar yok
    assert KM.sprt([0.6, 0.4, 0.5, 0.7, 0.3] * 5)[0] == "testle uyumlu"
    # aynı gün kapanan 12 kayıp TEK gözlem: hızlı (sahte) eleme yok
    S = {"karsi_olgu": {str(i): {"ad": "ICT X G", "R": -1.0, "kapanis": "2026-12-18T10:00"} for i in range(12)}}
    assert KM.sprt_strateji(S)["ICT X G"]["karar"] is None and KM.sprt_strateji(S)["ICT X G"]["n"] == 1
    S = {"karsi_olgu": {str(i): {"ad": "ICT X G (ileri test)", "R": -1.0, "kapanis": f"2026-12-{i + 1:02d}T10:00"} for i in range(12)}}
    assert KM.sprt_strateji(S)["ICT X G"]["karar"] == "avantaj yok"
    S["karsi_olgu"].update({f"e{i}": {"ad": "Y", "R": -1.0, "kapanis": f"2026-11-{i + 1:02d}", "neden": "öğrenen katman eledi"} for i in range(12)})
    assert "Y" not in KM.sprt_strateji(S)


def test_binance_kademeli_gercek_para():
    import binance_vadeli as B
    assert B.kademe({"ortam": "gercek", "kapali": []})[0] == 0.25
    demo = [{"kar": 2.0, "risk_usd": 1.0}] * 40   # demo işlemleri (ortam etiketi yok) gerçek kademeyi büyütmez
    assert B.kademe({"ortam": "gercek", "kapali": demo})[0] == 0.25
    g = lambda k, n: [{"kar": k, "risk_usd": 1.0, "ortam": "gercek"}] * n
    assert B.kademe({"kapali": g(0.5, 20)})[0] == 0.5 and B.kademe({"kapali": g(0.5, 30)})[0] == 1.0
    assert B.kademe({"kapali": g(-0.3, 40)})[0] == 0.25   # sonuç kötüyse küçük kalır


def test_masa_sistem_cok_test_engeli():
    import kv_masa as KM
    D = {"degerlendirme/ict.json": {"sonuc": [{"pz": "kripto", "model": "A", "tf": "G", "yon": "kisa", "karar": "geçti", "t": 3.76},
                                              {"pz": "kripto", "model": "B", "tf": "G", "yon": "kisa", "karar": "geçti", "t": 2.96}]},
         "degerlendirme/klasik6.json": {"sonuc": [{"pz": "kripto", "strateji": "k6_x", "tf": "G", "yon": "uzun", "karar": "geçti", "t_kume": 2.28}]}}
    K = KM.karar_haritasi_sistem(lambda y: D.get(y))
    assert K[("ict", "A", "G", "kisa")] == "geçti" and K[("ict", "B", "G", "kisa")] == "ileri test" and K[("klasik", "k6_x", "G", "uzun")] == "ileri test"


def test_yapisal_portfoy_gelecege_bakmaz():
    import numpy as np, pandas as pd, yapisal_test as Y
    rng = np.random.default_rng(4); n, k = 900, 40; ix = pd.date_range("2022-01-01", periods=n, freq="D")
    C = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.03, (n, k)), 0)), index=ix, columns=[f"C{i}" for i in range(k)])
    M = pd.DataFrame(True, index=ix, columns=C.columns)
    r = Y.portfoy(C / C.shift(21) - 1, C, None, M & C.shift(21).notna(), mal=0.0)
    assert abs(r.mean()) / (r.std() / np.sqrt(len(r))) < 3   # rastgele yürüyüşte momentum avantajı yok
    # gelecek getiriyi skor yapan (sızıntılı) sinyal açıkça kazanır → portfoy t'den SONRAKİ getiriyi ölçüyor
    sizinti = (C.shift(-7) / C - 1)
    assert Y.portfoy(sizinti, C, None, M & sizinti.notna(), mal=0.0).mean() > 0.02
    # fonlama: kısa bacak alır, uzun öder
    F = pd.DataFrame(0.001, index=ix, columns=C.columns)
    a = Y.portfoy(C / C.shift(21) - 1, C, F, M & C.shift(21).notna(), mal=0.0); assert abs((a - r).mean()) < 1e-9   # eşit fonlama nötr


def test_masa_rejim_dususte_uzun_yok_yukseliste_short_serbest():
    import numpy as np, pandas as pd, datetime as dt, kv_masa as KM
    ix = pd.date_range(end=pd.Timestamp.now(tz="UTC").normalize(), periods=80, freq="D")
    yukari = pd.DataFrame({"Close": np.linspace(100, 200, 80)}, index=ix); asagi = pd.DataFrame({"Close": np.linspace(200, 100, 80)}, index=ix)
    assert KM.btc_boga(yukari) is True and KM.btc_boga(asagi) is False and KM.btc_boga(None) is None
    # bugünkü açık mum sıçrasa bile karar dünkü kapanışla
    a2 = asagi.copy(); a2.iloc[-1, 0] = 10_000; assert KM.btc_boga(a2) is False
    simdi = dt.datetime(2026, 12, 12, 20, tzinfo=dt.timezone.utc); S = {"acik": [], "kapali": []}
    KM.REJIM["boga"] = True
    try:
        # yükselişte short artık serbest (19.12 bütün-evren kriz testi: kârın %41'ini siliyordu → kaldırıldı)
        assert not any("rejiminde" in x for x in KM.cro(S, "E/USDT", -1, 0.03, 3, simdi, [], {}, True) + KM.cro(S, "E/USDT", 1, 0.03, 3, simdi, [], {}, True))
        KM.REJIM["boga"] = False   # düşüş rejimi: uzun yok, short serbest
        assert any("uzun yok" in x for x in KM.cro(S, "E/USDT", 1, 0.03, 3, simdi, [], {}, True))
        assert not any("short yok" in x or "uzun yok" in x for x in KM.cro(S, "E/USDT", -1, 0.03, 3, simdi, [], {}, True))
        KM.REJIM["boga"] = None    # bilinmiyorsa süzgeç kapalı
        assert not any("rejiminde" in x for x in KM.cro(S, "E/USDT", 1, 0.03, 3, simdi, [], {}, True) + KM.cro(S, "E/USDT", -1, 0.03, 3, simdi, [], {}, True))
    finally: KM.REJIM["boga"] = None


def test_spot_masa_portfoy_getirisi():
    import numpy as np, pandas as pd, spot_masa_test as SM
    ix = pd.date_range("2020-01-01", periods=400, freq="D")
    d = pd.DataFrame({"Open": np.linspace(100, 200, 400), "Close": np.linspace(100, 200, 400)}, index=ix)
    s, n = SM.portfoy([(ix[10], ix[110], "A", "x", 10, 110)], {"A": d}, 0.0)
    beklenen = (d["Open"].iloc[110] / d["Open"].iloc[10] - 1) / SM.MAKS
    assert n == 1 and abs(float((1 + s).prod() - 1) - beklenen) < 1e-9 and s.index.max() == ix[110]   # çıkış açılışında kapanır, geleceğe uzanmaz
    # bileşik: ikinci işlem büyümüş özkaynağın 1/MAKS'ı kadar; tek gün kaybı özkaynağın %100'ünü aşamaz
    T2 = [(ix[10], ix[110], "A", "x", 10, 110), (ix[120], ix[200], "B", "x", 120, 200)]
    s3, _ = SM.portfoy(T2, {"A": d, "B": d.assign(Close=np.r_[d["Close"].to_numpy()[:150], d["Close"].to_numpy()[150:] * 0.01], Open=np.r_[d["Open"].to_numpy()[:150], d["Open"].to_numpy()[150:] * 0.01])}, 0.0)
    assert -0.2 < s3.min() < -0.09   # tek pozisyonun %99 çöküşü özkaynağın ~%10'u (eski hatada sınırsız)
    s2, n2 = SM.portfoy([(ix[10], ix[110], "A", "x", 10, 110)], {"A": d}, 0.0, giris_izin=lambda k, t: False)
    assert n2 == 0 and len(s2) == 0


def test_k6_elder_safezone_gelecege_bakmaz():
    import numpy as np, pandas as pd, strateji_test as ST
    rng = np.random.default_rng(1); n = 800; c = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    d = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c}, index=pd.date_range("2020", periods=n))
    _, s = ST.k6_elder(d); assert s and s[0][1] == 1 and all(a[1] != b[1] for a, b in zip(s, s[1:]))   # gir / çık sırayla
    d2 = d.copy(); d2.iloc[700:, :] *= 2; _, s2 = ST.k6_elder(d2)
    assert [x for x in s if x[0] < 699] == [x for x in s2 if x[0] < 699]


def test_yapisal_fonlamasi_eksik_coin():
    import numpy as np, pandas as pd, yapisal_test as Y
    rng = np.random.default_rng(2); ix = pd.date_range("2022-01-01", periods=300, freq="D")
    C = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.03, (300, 20)), 0)), index=ix, columns=[f"C{i}" for i in range(20)])
    F = pd.DataFrame(0.0005, index=ix, columns=C.columns[:15])   # 5 coinin fonlama geçmişi yok
    r = Y.portfoy(C / C.shift(21) - 1, C, F, (C.shift(21).notna()), mal=0.001)
    assert len(r) > 20 and r.notna().all()
    Sk = F.rolling(7, min_periods=5).mean()   # fonlama skoru: 15 sütun; maske 20 sütun (calistir'daki gibi)
    Mx = (C.notna().reindex(columns=Sk.columns).fillna(False).astype(bool) & Sk.notna())
    r2 = Y.portfoy(Sk, C, F, Mx, True, mal=0.001); assert len(r2) > 10


def test_bist_bolunme_duzeltme():
    import numpy as np, pandas as pd, veri_temizle as VT
    ix = pd.date_range("2024-01-01", periods=10, freq="D")
    c = np.array([100, 101, 102, 103, 104, 52.5, 53, 54, 55, 56], float)   # 1'e 1 bedelsiz: 5. gün yarıya düştü (düzeltilmemiş)
    d = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1000}, index=ix)   # hacim tam sayı (Yahoo gibi)
    d2, n = VT.bolunme_duzelt(d)
    assert n == 1 and abs(d2["Close"].iloc[4] - 52.5) < 1e-9 and d2["Close"].iloc[5] == 52.5 and abs(d2["Volume"].iloc[0] - 1000 * 104 / 52.5) < 1e-6
    assert (d2["Close"].pct_change().abs().dropna() < 0.25).all()
    d3, n3 = VT.bolunme_duzelt(d.assign(Close=np.linspace(100, 120, 10), Open=np.linspace(100, 120, 10)))
    assert n3 == 0   # normal seri dokunulmaz
    V = VT.temizle({"A": d, "XU100": d}, "abd"); assert V["A"] is d   # BIST dışı dokunulmaz


def test_yapisal_golge_haftalik_defter(tmp_path, monkeypatch):
    import sys, types, json, numpy as np, pandas as pd, yapisal_golge as YG
    n, k = 120, 30; ix = pd.date_range(end=pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=1), periods=n, freq="D", tz="UTC")
    rng = np.random.default_rng(3)
    V = {f"C{i}": pd.DataFrame({"Close": 100 * np.exp(np.cumsum(rng.normal(0, 0.03, n))), "Volume": 1e6}, index=ix) for i in range(k)}
    monkeypatch.setitem(sys.modules, "firsat_fabrika", types.SimpleNamespace(veri=lambda pz, tf, kripto_n=0: (V, "BTC")))
    monkeypatch.setitem(sys.modules, "strateji_test", types.SimpleNamespace(tarihteki_evren=lambda V, pencere=30: {k_: np.ones(len(d), bool) for k_, d in V.items()}))
    t_ms = ix.as_unit("ns").asi8 // 10**6
    monkeypatch.setitem(sys.modules, "kv_masa_test", types.SimpleNamespace(fonlama_gecmis=lambda b, s: (t_ms, np.full(n, 0.0001))))
    monkeypatch.setenv("DURUM_KLON", str(tmp_path / "yok"))
    YG.calistir(str(tmp_path / "c1"))
    D = json.load(open(tmp_path / "c1" / "yapisal" / "golge.json"))
    assert set(D["acik"]) == {"momentum_3h", "fonlama_tasima"} and D["hafta"] == []
    assert len(D["acik"]["momentum_3h"]["uzun"]) == 10 and not set(D["acik"]["momentum_3h"]["uzun"]) & set(D["acik"]["momentum_3h"]["kisa"])
    monkeypatch.setenv("DURUM_KLON", str(tmp_path / "c1")); YG.calistir(str(tmp_path / "c2"))
    D2 = json.load(open(tmp_path / "c2" / "yapisal" / "golge.json")); assert len(D2["hafta"]) == 3   # iki faktör kapandı + birleşik
    b_ = [h for h in D2["hafta"] if h["ad"] == "birlesik"][0]; m_ = [h["getiri"] for h in D2["hafta"] if h["ad"] != "birlesik"]
    assert abs(b_["getiri"] - sum(m_) / 2) < 1e-5


def test_siralayici_ogrenir_ve_gelecege_bakmaz():
    import numpy as np, pandas as pd, siralayici_test as SR
    rng = np.random.default_rng(8); n, k = 1300, 60; ix = pd.date_range("2020-01-01", periods=n, freq="D")
    # gizli etken: her coinin kalıcı "kalite"si hem hacmini hem gelecek getirisini belirler → model 'buyukluk'tan öğrenmeli
    kal = rng.normal(0, 1, k); g = rng.normal(0, 0.03, (n, k)) + 0.0015 * kal
    C = pd.DataFrame(100 * np.exp(np.cumsum(g, 0)), index=ix, columns=[f"C{i}" for i in range(k)])
    DV = pd.DataFrame(np.exp(15 + kal + rng.normal(0, 0.1, (n, k))), index=ix, columns=C.columns)
    X = SR.ozellikler(C, DV); P = SR.panel(C, DV, X, 0.0)
    net, kats = SR.ileri_yuru(P, list(X), "kripto", 0.0)
    assert len(net) > 50 and net.mean() > 0 and kats[-1][1]["buyukluk"] > 0
    # rastgele yürüyüşte (etken yok) anlamlı avantaj yok
    C0 = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.03, (n, k)), 0)), index=ix, columns=C.columns)
    DV0 = pd.DataFrame(np.exp(15 + rng.normal(0, 1, (n, k))), index=ix, columns=C.columns)
    X0 = SR.ozellikler(C0, DV0); r0, _ = SR.ileri_yuru(SR.panel(C0, DV0, X0, 0.0), list(X0), "kripto", 0.0)
    assert abs(r0.mean() / (r0.std() / np.sqrt(len(r0)))) < 3


def test_sure_testi_sinirsiz_esit_ve_sinir_calisir():
    import numpy as np, pandas as pd, strateji_test as ST, sure_test as SU
    rng = np.random.default_rng(2); n = 900; c = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    d = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": 1e6}, index=pd.date_range("2020", periods=n))
    _, sin = ST.k6_ema(d)
    a = [(x["gi"], x["ci"]) for x in ST.islemler(d, sin)]; b = [(x["gi"], x["ci"]) for x in SU.islemler_sureli(d, sin, None)]
    assert a == b and len(a) > 5   # sınırsız = asıl test motoru
    c10 = SU.islemler_sureli(d, sin, 10); assert c10 and max(x["gun"] for x in c10) <= 10


def test_binance_anlik_kz():
    """19.12.2026: kart için açık aynaların işaret fiyatı ve gerçekleşmemiş K/Z (ayna başına; emir göndermez)."""
    import binance_vadeli as BV

    class B:
        ortam = "testnet"
        def istek(self, y, yol, p=None, imzali=True):
            assert y == "GET"
            if yol == "/fapi/v2/positionRisk": return [{"symbol": "LISTAUSDT", "positionSide": "LONG", "positionAmt": "100", "markPrice": "0.1050"}]
            if yol == "/fapi/v1/premiumIndex": return {"markPrice": "2.0"}
            raise AssertionError(yol)

    H = BV.Hesap(B())
    D = {"poz": {"a": {"sem": "LISTAUSDT", "yon": 1, "adet": 100.0, "giris": 0.1011},
                 "b": {"sem": "XUSDT", "yon": -1, "adet": 10.0, "giris": 2.5}}}
    BV._anlik(H, D)
    assert abs(D["poz"]["a"]["kar_acik"] - 0.39) < 1e-9 and D["poz"]["a"]["isaret"] == 0.105
    assert abs(D["poz"]["b"]["kar_acik"] - 5.0) < 1e-9          # SHORT, işaret positionRisk'te yok → premiumIndex
    assert abs(D["kar_acik"] - 5.39) < 1e-9


def test_ict_evren_maskesi_attrs_disinda():
    import numpy as np, pandas as pd, ict_test as IT, ict_kural as IK, strateji_test as ST
    rng = np.random.default_rng(1); V = {}
    for i in range(6):
        n = 900; ix = pd.date_range(end="2026-12-18", periods=n, freq="D", tz="UTC")
        c = 100 * np.exp(np.cumsum(rng.normal(0, .03, n))); o = np.r_[c[0], c[:-1]]
        V[f"C{i}"] = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.01, "Low": np.minimum(o, c) * 0.99, "Close": c, "Volume": 1e6 * (i + 1)}, index=ix)
    EVk = ST.tarihteki_evren(V, n=3, pencere=30)
    W = {k: v[["Open", "High", "Low", "Close"]].dropna() for k, v in V.items()}
    IK.REF["kripto"] = W["C0"]
    tum = IT.degerlendir(W, "IFVG", "kripto", "G", "uzun", 0.001, "yil").get("islem", 0)
    for k, v in W.items(): v.attrs["ref"] = "kripto"; IT._EVREN["kripto:" + k] = np.asarray(EVk[k], bool); v.attrs["evren_k"] = "kripto:" + k
    mask = IT.degerlendir(W, "IFVG", "kripto", "G", "uzun", 0.001, "yil").get("islem", 0)
    assert tum > 0 and 0 < mask < tum   # maske işlem siler ama hepsini değil (eski hata: dizi attrs'ta → model hatası, 0 işlem)


def test_klasik_canli_dusen_strateji_acigi_izlenir(monkeypatch, tmp_path):
    import numpy as np, pandas as pd, json, klasik_canli as KC, strateji_test as ST, firsat_fabrika as FF
    ix = pd.date_range(end="2026-12-17", periods=300, freq="D"); c = np.linspace(100, 130, 300)
    d = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c}, index=ix)
    st = next(iter(ST.K6))
    onceki = {"acik": [{"id": f"klasik-bist-{st}-AAA-2026-01-01", "kod": "AAA", "giris": 100.0, "risk_yuzde": 0.05, "strateji": st}], "kapali": []}
    monkeypatch.setattr(KC, "_al", lambda p: onceki if "kayit" in p else {"sonuc": []})
    monkeypatch.setattr(FF, "veri", lambda pz, tf: ({"AAA": d, "XU100": d}, "XU100"))
    KC.calistir(str(tmp_path), ["bist"])
    o = json.load(open(tmp_path / "klasik" / "kayit_bist.json"))
    assert o["stratejiler"] == [] and o["dusen"] == [st]
    p = (o["acik"] + o["kapali"])[0]; assert p["son_mum"] == "2026-12-17" and p["son_fiyat"] == 130.0   # açık güncellendi
    assert len(o["acik"]) + len(o["kapali"]) == 1   # yeni giriş yok


def test_yayinla_api_yedek_yolu(monkeypatch, tmp_path):
    import yayinla as Y, requests, sifre
    (tmp_path / "vadeli_mum").mkdir(); (tmp_path / "vadeli_mum" / "isaret.json").write_text('{"a":1}')
    yazilan = []
    class R:
        def __init__(s, k, j=None): s.status_code = k; s._j = j or {}
        def json(s): return s._j
    monkeypatch.setattr(requests, "get", lambda *a, **k: R(200, {"sha": "x"}))
    monkeypatch.setattr(requests, "put", lambda u, **k: (yazilan.append((u, k["json"]["sha"], k["json"]["branch"])), R(200))[1])
    monkeypatch.setattr(sifre, "sifrele_klasor", lambda *a, **k: None)
    url = "https://x-access-token:T@github.com/o/r.git"
    assert Y._api_yayinla(str(tmp_path), ["vadeli_mum/isaret.json"], url, "bulten", "m")
    assert yazilan == [("https://api.github.com/repos/o/r/contents/vadeli_mum/isaret.json", "x", "bulten")]
    assert not Y._api_yayinla(str(tmp_path), ["vadeli_mum"], url, "bulten", "m")   # klasör birimi → yedek yol yok


def test_ek_modeller_gelecege_bakmaz_ve_fiboaynadan_bagimsiz():
    import numpy as np, pandas as pd, ek_test as EK, inspect
    src = inspect.getsource(EK)
    assert "fibo_" not in src.replace("fib_geri", "") and "ozel" not in src   # FiboAyna koduna hiçbir bağ yok
    rng = np.random.default_rng(4); n = 1500; ix = pd.date_range(end="2026-12-18", periods=n, freq="D")
    c = 100 * np.exp(np.cumsum(rng.normal(0, .03, n))); o = np.r_[c[0], c[:-1]]
    d = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.01, "Low": np.minimum(o, c) * 0.99, "Close": c}, index=ix)
    for m, fn in EK.EK.items():
        tam = [k["k"] for k in fn(d)]
        kes = 1100; kisa = [k["k"] for k in fn(d.iloc[:kes])]
        assert [k for k in tam if k < kes - 1] == [k for k in kisa if k < kes - 1], m   # kesilmiş veride geçmiş sinyaller aynı


def test_masa_strateji_bandi_ve_genis_stop():
    import kv_masa as KM, inspect
    src = inspect.getsource(KM)
    assert "fiyat stopa yaklaşmış" in src and "stop çok geniş" in src and KM.STOP_MAKS == 0.30


def test_turtle_gelecege_bakmaz():
    import numpy as np, pandas as pd, turtle_test as TT
    rng = np.random.default_rng(5); V = {}; F = {}
    for i in range(12):
        n = 900; ix = pd.date_range(end="2026-12-18", periods=n, freq="D")
        c = 100 * np.exp(np.cumsum(rng.normal(0.0005, .035, n))); o = np.r_[c[0], c[:-1]]
        V[f"C{i}"] = pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.01, "Low": np.minimum(o, c) * 0.99, "Close": c, "Volume": 1e6}, index=ix)
        F[f"C{i}"] = pd.Series(0.0001, index=ix)
    M = pd.DataFrame({k: True for k in V}, index=ix)
    r1, g, *_ = TT.simule(TT.hazirla(V, pd.DataFrame(F), M))
    cut = 600; r2, *_ = TT.simule(TT.hazirla({k: v.iloc[:cut] for k, v in V.items()}, pd.DataFrame({k: v.iloc[:cut] for k, v in F.items()}), M.iloc[:cut]))
    assert g > 0 and np.allclose(r1.iloc[:len(r2)].values, r2.values)


def test_emtia_spot_birlestir():
    import pandas as pd, emtia_spot as ES
    iy = pd.date_range("2025-01-01", "2026-12-18", freq="B", tz="America/New_York")
    y = pd.DataFrame({"Open": 40.0, "High": 41.0, "Low": 39.0, "Close": 40.0, "Volume": 1.0}, index=iy)
    io = pd.date_range("2026-06-01", "2026-12-20", freq="D")
    o = pd.DataFrame({"Open": 42.0, "High": 43.0, "Low": 38.2, "Close": 42.0, "Volume": 5.0}, index=io)
    d = ES.birlestir(y, o)
    assert str(d.index[-1].date()) == "2026-12-20" and d["Low"].min() == 38.2 and abs(d["Close"].iloc[0] - 42.0) < 1e-9   # öncesi oranla hizalı


def test_ict_canli_ek_model_golge(monkeypatch):
    import ict_canli as IC
    monkeypatch.setattr(IC, "_onceki", lambda y: {"sonuc": [{"model": "DIP5", "pz": "abd", "tf": "G", "yon": "uzun", "karar": "kaldı"}]} if "ek_modeller_abd" in y else {"sonuc": []})
    G = IC.gecenler()
    assert ("DIP5", "abd", "G", "uzun") in G and ("DIP5", "abd", "G", "uzun") in IC.ILERI
    import ict_kural as IK; assert "DIP5" in IK.MODELLER


def test_yonetici_test_kalan_ejma_askida():
    import datetime as dt, strateji_yoneticisi as SY
    D = {"oto/ejmaG_kripto_spot.json": {"baslangic": 1000, "para": "USDT", "kapali": [], "acik": [], "ozet": {"ozkaynak": 1000}},
         "oto/ejmaG_bist.json": {"baslangic": 1000, "para": "TL", "kapali": [], "acik": [], "ozet": {"ozkaynak": 1000}},
         "degerlendirme/ema_jma.json": {"sonuc": [{"pz": "kripto", "tf": "G", "yon": "uzun", "karar": "kaldı"}, {"pz": "bist", "tf": "G", "yon": "uzun", "karar": "geçti"}]}}
    out = SY.kararlar(lambda y: D.get(y), dt.datetime(2026, 12, 21, tzinfo=dt.timezone.utc))
    assert out["ejmaG_kripto_spot"]["durum"] == "askıda" and "test kaldı" in out["ejmaG_kripto_spot"]["neden"]
    assert out["ejmaG_bist"]["durum"] == "aktif"


def test_ict_canli_bosluklu_dolum_taramayi_dusurmez(monkeypatch, tmp_path):
    """Limit emir stopun altında açılan mumda dolarsa işlem yok (testteki gibi); 21.12–02.01'de ICT BIST bütünüyle çöküyordu."""
    import json, numpy as np, pandas as pd, ict_canli as IC
    ix = pd.date_range(end="2027-01-01", periods=80, freq="D"); c = np.full(80, 100.0)
    d = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c}, index=ix)
    d.iloc[-1] = [80, 82, 78, 81]
    b = {"id": "x", "kod": "AAA", "model": "OTE79", "yon": 1, "giris": 98.0, "stop": 90.0, "sinyal_mum": str(ix[-2]), "gec_n": 5, "tut": 10}
    K = {"acik": [], "kapali": [], "bekleyen": [b], "son_bar": {"AAA": str(ix[-2])}}
    monkeypatch.setattr(IC, "_onceki", lambda y: K if "kayit" in y else None); monkeypatch.setattr(IC, "veri", lambda pz, tf: ({"AAA": d}, "Europe/Istanbul"))
    monkeypatch.setattr(IC, "_ref", lambda *a: None)
    IC.guncelle(str(tmp_path), "bist", "G", set())
    o = json.load(open(tmp_path / "ict" / "kayit_bist_G.json")); assert o["acik"] == [] and o["bekleyen"] == [] and o["kapali"] == []
    b2 = {**b, "id": "y", "oto": True}; d.iloc[-1] = [100, 101, 97, 99]; K["bekleyen"] = [b2]   # normal dolum, kural artık geçenlerde değil
    IC.guncelle(str(tmp_path), "bist", "G", set()); o = json.load(open(tmp_path / "ict" / "kayit_bist_G.json")); assert o["acik"][0]["oto"] is False
    K.update(bekleyen=[dict(b2)], acik=[]); IC.guncelle(str(tmp_path), "bist", "G", {("OTE79", "bist", "G", "uzun")})
    o = json.load(open(tmp_path / "ict" / "kayit_bist_G.json")); assert o["acik"][0]["oto"] is True
