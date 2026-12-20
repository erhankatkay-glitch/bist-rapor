# -*- coding: utf-8 -*-
"""Ek modeller — FiboAyna'dan TAMAMEN BAĞIMSIZ (FiboAyna kodu/kuralları içe aktarılmaz, kullanılmaz, değiştirilmez).

20.12.2026, kullanıcının incelettiği iki dış fikir, ICT fabrikasının aynı katı sınamasıyla (ict_test.degerlendir: rastgele giriş kıyası,
haftaya kümelenmiş t, ≤2023 / 2024+ iki dönem, 2 kat maliyet, ileriye yürüyen 6 pencere, DSR) ve bütün evren + o tarihteki evren maskesiyle:

1) FIB_GERI — "Smart Money Fibonacci AI [PickMyTrade]" (MPL-2.0) Pine göstergesinin giriş mantığının günlük/4 saatlik uyarlaması:
   onaylı pivot tepesi (5 mum sağ/sol) kapanışla kırılınca A = o pivottan beri en düşük dip, B = kırılım mumunun tepesi (ilk ziyarete kadar yeni
   tepelerle uzar); A–B ≥ 2 ATR. Bölge %61,8–78,6. Mum bölgeye değip (dip ≤ %61,8, tepe ≥ %78,6) aynı mumda %61,8'in üstünde kapanırsa
   (geri alma) + A–B ≥ 4 ATR + yükselen mum + kapanış B'nin altında → sonraki 3 mumda %61,8'in altına inip üstünde kapanan ilk mum (yeniden test)
   GİRİŞ (ertesi açılış). Stop A, hedef 2R, en çok 12 mum. Kapanış %78,6'nın altına inerse ya da 150 mum geçerse harita biter; ziyaretler arası
   %50'ye dönüş gerekir. Göstergenin "AI" oylaması ve New York seans/5–15 dk kuralları ALINMADI (veri yok / öğrenen katmanlar bizde kaldı).
   FIB_GERI_ILK: yalnız haritanın İLK ziyareti.
2) DIP5 / DIP7 — "otomatik put satma botu" yazısının fiyat tarafı (opsiyon yok): günlük kapanış bir önceki kapanışa göre ≥ %5 (%7) düşmüş ve
   RSI(14) < 40 → ertesi açılışta al; stop 1,5 ATR, hedef 1R (küçük hızlı kâr), en çok 20 mum. Yalnız uzun.
Çıktı: degerlendirme/ek_modeller_<piyasa>.json (masa bu dosyayı OKUMAZ; önce sonuç görülür)."""
import os, sys, json, datetime as dt
import numpy as np, pandas as pd
import ict_kural as IK, ict_test as IT


def _rsi(c, n=14):
    dd = pd.Series(c).diff(); up = dd.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); dn = (-dd.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + up / dn.replace(0, np.nan))).fillna(50).to_numpy()


def fib_geri(d, ilk=False, legs=5, min_sw=2.0, min_q=4.0, iyi=3, odul=2.0, tut=12, omur=150):
    o, h, l, c = IK.diziler(d); n = len(c); A_ = IK.atr(d); K = []
    tavan = np.nan; runlo = np.nan; loat = -1
    akt = False; A = B = np.nan; bat = st = -1; ziy = 0; arm = bek = False; durum = 0
    bekle = None   # (kurulum mumu, yeniden test fiyatı, stop)
    for i in range(2 * legs + 1, n):
        atr1 = A_[i - 1]
        p = i - legs   # pivot tepe onayı (i'de kesinleşir)
        if h[p] == h[i - 2 * legs:i + 1].max() and (h[i - 2 * legs:i + 1] == h[p]).sum() == 1:
            tavan = h[p]; seg = l[p:i + 1]; runlo = float(seg.min()); loat = p + int(seg.argmin())
        if runlo == runlo and l[i] < runlo: runlo = l[i]; loat = i
        kir = tavan == tavan and c[i] > tavan
        uygun = kir and runlo == runlo and loat < i and i - loat <= 900 and (h[i] - runlo) >= min_sw * atr1
        dokun = geri = False
        if akt and durum == 0:
            yakin = B - (B - A) * 0.618; uzak = B - (B - A) * 0.786; orta = B - (B - A) * 0.5
            vur = l[i] <= yakin and h[i] >= uzak; kayip = c[i] < uzak
            if arm and vur and not uygun:
                ziy += 1; dokun = True; arm = False; bek = True
            if kayip: durum = -1; bek = False
            elif not uygun:
                if bek and c[i] > yakin: geri = True; bek = False
                if ziy > 0 and c[i] >= B: durum = 1
                elif ziy > 0 and c[i] >= orta: arm = True
                if ziy == 0 and h[i] > B: B = h[i]; bat = i
        # bekleyen yeniden test
        if bekle is not None:
            k0, rp, S = bekle
            if not akt or durum != 0 or uygun or i - k0 > iyi or l[i] <= S: bekle = None
            elif l[i] < rp and c[i] > rp:
                K.append({"k": i, "tip": "acilis", "S": S, "hedef": c[i] + odul * (c[i] - S), "tut": tut, "ad": "FIB_GERI_ILK" if ilk else "FIB_GERI"})
                bekle = None
            elif i - k0 >= iyi: bekle = None
        if dokun and geri and akt and durum == 0 and (B - A) >= min_q * A_[i] and c[i] > o[i] and B > c[i] and (not ilk or ziy == 1):
            bekle = (i, B - (B - A) * 0.618, A)
        if uygun or (akt and i - st >= omur): akt = False
        if uygun:
            akt = True; A = runlo; B = h[i]; bat = i; st = i; ziy = 0; arm = True; bek = False; durum = 0; bekle = None
        if kir: tavan = np.nan
    return K


def dip(d, esik=0.05, rsi_e=40, stop_atr=1.5, tut=20):
    o, h, l, c = IK.diziler(d); A = IK.atr(d); R = _rsi(c); K = []
    for i in range(20, len(c) - 1):
        if c[i - 1] > 0 and c[i] / c[i - 1] - 1 <= -esik and R[i] < rsi_e and A[i] > 0:
            E = c[i]; S = E - stop_atr * A[i]
            if S > 0: K.append({"k": i, "tip": "acilis", "S": S, "hedef": E + (E - S) * 1.02, "tut": tut, "ad": f"DIP{int(esik * 100)}"})
    return K


EK = {"FIB_GERI": fib_geri, "FIB_GERI_ILK": lambda d: fib_geri(d, ilk=True),
      "DIP5": dip, "DIP7": lambda d: dip(d, esik=0.07)}
EK_AD = {"FIB_GERI": "Fibonacci onaylı geri alım: BOS → %61,8–78,6 ziyaret + geri alma → 3 mumda yeniden test (PickMyTrade uyarlaması)",
         "FIB_GERI_ILK": "Fibonacci onaylı geri alım, yalnız ilk ziyaret",
         "DIP5": "Sert düşüşte alım: günlük ≥ %5 düşüş + RSI < 40, 1R hızlı kâr",
         "DIP7": "Sert düşüşte alım: günlük ≥ %7 düşüş + RSI < 40, 1R hızlı kâr"}
IK.MODELLER.update(EK); IK.AD.update(EK_AD)   # yalnız bu süreçte (ict_kural dosyası değişmez)


def calistir(cikti, piyasalar=("bist", "abd", "kripto", "emtia")):
    import veri_temizle as VT, strateji_test as ST
    rng = np.random.default_rng(23); S = []
    yol = os.path.join(cikti, "degerlendirme", "ek_modeller.json" if len(piyasalar) > 1 else f"ek_modeller_{piyasalar[0]}.json")   # piyasa başına ayrı dosya: paralel koşular ezişmez

    def yaz():
        os.makedirs(os.path.dirname(yol), exist_ok=True)
        json.dump({"zaman": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "aciklama": __doc__, "sonuc": S},
                  open(yol, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)

    def hazirla(pz, tf):
        V, onder = VT.veri(pz, tf)
        if onder in V: IK.REF[pz] = V[onder][["Open", "High", "Low", "Close"]].dropna()
        _N = VT.EVREN_N.get(pz) if (pz == "kripto" or tf == "G") else None
        V = {k: v.dropna(subset=["Open", "High", "Low", "Close"]) for k, v in V.items() if k != onder}
        EVk = ST.tarihteki_evren({k: v for k, v in V.items() if "Volume" in v}, n=_N, pencere=30) if _N else {}
        W = {}
        for k, v in V.items():
            w = v[["Open", "High", "Low", "Close"]].copy(); w.attrs["ref"] = pz
            if k in EVk: IT._EVREN[f"ek:{pz}:{tf}:{k}"] = np.asarray(EVk[k], bool); w.attrs["evren_k"] = f"ek:{pz}:{tf}:{k}"
            W[k] = w
        return W

    isler = [(pz, "G") for pz in piyasalar] + ([("kripto", "4S")] if "kripto" in piyasalar else [])
    for pz, tf in isler:
        try: V = hazirla(pz, tf)
        except Exception as x: print("veri", pz, tf, x, flush=True); continue
        print(pz, tf, "varlık", len(V), flush=True)
        for m in EK:
            if tf == "4S" and m.startswith("DIP"): continue   # günlük düşüş kuralı
            for yon in (("uzun",) if m.startswith("DIP") else ("uzun", "kisa")):
                try: s = IT.degerlendir(V, m, pz, tf, yon, IT.MAL[pz], "yil", rng)
                except Exception as x: print("hata", m, pz, tf, yon, x, flush=True); continue
                S.append(s); print(pz, tf, m, yon, s.get("islem"), s.get("ort_R"), s.get("t"), s.get("karar"), "|", "; ".join(s.get("neden") or []), flush=True)
                yaz()
    yaz()
    g = [x for x in S if x.get("karar") in ("geçti", "ileri test")]
    print(f"bitti: {sum(x['karar'] == 'geçti' for x in g)} geçen, {sum(x['karar'] == 'ileri test' for x in g)} ileri test / {len(S)}", flush=True)


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", tuple(sys.argv[2].split(",")) if len(sys.argv) > 2 else ("bist", "abd", "kripto", "emtia"))
