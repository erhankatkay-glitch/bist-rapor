# -*- coding: utf-8 -*-
"""Geleceğe bakma (look-ahead) denetimi — awesome-quant'taki rulelint / backtest-audit-kit fikri, kendi uygulamamız.

Yöntem: her kural / gösterge önce TÜM veriyle hesaplanır, sonra veri t. mumda KESİLİP yeniden hesaplanır. t. mumdaki değer
iki durumda farklıysa kural, t anında var olmayan bilgiyi (sonraki mumları) kullanmış demektir: geçmiş testi gerçekte
olduğundan iyi gösterir, canlıda sinyal "geriye dönük değişir" (repaint). Yapay (rastgele yürüyüş + rejim) fiyat serileriyle
çalışır; ağ gerekmez, her zaman aynı sonucu verir (tohumlu).

Denetlenen: bist_teknik.gostergeler (tüm sütunlar), firsat.diziler / tetikler (her kurulum: maske ve stop, AL ve SAT),
firsat.model_ozellik ve arastirma17.ozellik (fabrikaların özellik satırı), firsat.salinimlar (salınım noktaları).
Kullanım: python gelecek_denetimi.py [cikti]   → <cikti>/denetim/gelecek.json ve ekrana özet"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

import bist_teknik as T
import firsat as F

TUM_EK = {"OB", "BREAKER", "HARM", "VCP", "MOMENTUM", "EP", "WT", "WTT", "STOCH", "UYUMSUZ", "FORM"}


def yapay(n=900, tohum=1):
    """Rejimli rastgele yürüyüş: yükseliş / düşüş / yatay dönemler, oynaklık kümelenmesi, hacim sıçramaları."""
    r = np.random.default_rng(tohum)
    rej = np.repeat(r.choice([0.0015, -0.0012, 0.0], size=n // 60 + 1), 60)[:n]
    sig = 0.018 * np.exp(np.cumsum(r.normal(0, 0.05, n)) * 0.3).clip(0.4, 2.5)
    ret = rej + sig * r.standard_t(4, n) / 1.4
    bosluk = np.where(r.random(n) < 0.025, r.choice([-1, 1], n) * r.uniform(0.065, 0.11, n), 0.0)   # haber boşlukları (EP kurulumu için)
    ret = ret + bosluk
    C = 100 * np.exp(np.cumsum(ret))
    O = np.r_[C[0], C[:-1]] * np.exp(bosluk) * (1 + r.normal(0, 0.003, n))
    H = np.maximum(O, C) * (1 + np.abs(r.normal(0, 0.008, n)))
    L = np.minimum(O, C) * (1 - np.abs(r.normal(0, 0.008, n)))
    V = (1e6 * np.exp(r.normal(0, 0.4, n)) * (1 + 3 * (r.random(n) < 0.04)) * np.where(bosluk != 0, 4.5, 1.0)).round()   # boşluk günü hacimli
    idx = pd.bdate_range("2021-01-04", periods=n)
    return pd.DataFrame({"Open": O, "High": H, "Low": L, "Close": C, "Volume": V}, index=idx)


def _esit(a, b, tol=1e-6):
    if isinstance(a, (bool, np.bool_)) or isinstance(b, (bool, np.bool_)): return bool(a) == bool(b)
    try:
        a, b = float(a), float(b)
    except Exception:
        return a == b
    if np.isnan(a) and np.isnan(b): return True
    if np.isnan(a) or np.isnan(b): return False
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def denetle(h, kesimler):
    """→ {bileşen: {"deneme", "fark", "ornek"}}"""
    S = {}
    def kaydet(ad, ok, ornek=None):
        s = S.setdefault(ad, {"deneme": 0, "fark": 0, "ornek": []})
        s["deneme"] += 1
        if not ok:
            s["fark"] += 1
            if len(s["ornek"]) < 3 and ornek: s["ornek"].append(ornek)
    G = T.gostergeler(h); A = F.diziler(h, G)
    tam = {}
    for yon in (1, -1):
        M = F.ayna(A, yon); tam[yon] = (M, F.tetikler(M, ek=TUM_EK))
    sal_tam = F.salinimlar(A["High"], A["Low"])
    for t in kesimler:
        hk = h.iloc[:t + 1]
        Gk = T.gostergeler(hk); Ak = F.diziler(hk, Gk)
        # 1) göstergeler: kesik verinin son satırı = tam verinin t. satırı
        for c in G.columns:
            if c not in Gk.columns: continue
            ok = _esit(Gk[c].iloc[-1], G[c].iloc[t])
            kaydet(f"gösterge:{c}", ok, None if ok else f"t={t}: kesik {Gk[c].iloc[-1]!r} ≠ tam {G[c].iloc[t]!r}")
        # 2) tetikler (her kurulum, iki yön): maske ve stop
        for yon in (1, -1):
            Mk = F.ayna(Ak, yon); tk = F.tetikler(Mk, ek=TUM_EK); Mt, tt = tam[yon]
            for kod, (m, st) in tt.items():
                if kod not in tk: continue
                mk, sk = tk[kod]
                ok = bool(mk[-1]) == bool(m[t]) and (not bool(m[t]) or _esit(sk[-1], st[t], 1e-6))
                kaydet(f"tetik:{kod}:{'AL' if yon == 1 else 'SAT'}", ok,
                       None if ok else f"t={t}: kesik maske {bool(mk[-1])} stop {sk[-1]:.4f} ≠ tam maske {bool(m[t])} stop {st[t]:.4f}")
            # 3) özellik satırları (sinyal olan mumlarda; fabrikaların ve canlının puan girdisi)
            for kod, (m, st) in tt.items():
                if not bool(m[t]) or not np.isfinite(st[t]): continue
                try:
                    sal_k = F.salinimlar(Mk["High"], Mk["Low"]); sal_t = F.salinimlar(Mt["High"], Mt["Low"])
                    ok_ = F.model_ozellik(Mk, len(Mk["Close"]) - 1, st[t], sal_k, 0, 0, yon, True)
                    ot_ = F.model_ozellik(Mt, t, st[t], sal_t, 0, 0, yon, True)
                    for k in ot_:
                        ok = _esit(ok_.get(k), ot_.get(k), 1e-6)
                        kaydet(f"özellik:{k}", ok, None if ok else f"t={t} {kod}: kesik {ok_.get(k)} ≠ tam {ot_.get(k)}")
                except Exception as x:
                    kaydet("özellik:hata", False, f"{kod}: {x}")
                break
        # 4) salınım noktaları (her t için son/önceki tepe ve dip): kesik verinin son değeri = tam verinin t. değeri
        try:
            sk = F.salinimlar(Ak["High"], Ak["Low"])
            for ad_, a_, b_ in zip(("son tepe", "önceki tepe", "son dip", "önceki dip"), sk, sal_tam):
                ok = _esit(a_[-1], b_[t]); kaydet(f"salınım:{ad_}", ok, None if ok else f"t={t}: kesik {a_[-1]} ≠ tam {b_[t]}")
        except Exception as x:
            kaydet("salınım:hata", False, str(x)[:120])
    return S


def calistir(cikti="cikti", seri=3, n=900):
    t0 = time.time(); TOP = {}
    for tohum in range(1, seri + 1):
        h = yapay(n, tohum)
        # kesim noktaları: düzenli aralık + tam veride HERHANGİ bir kurulumun tetiklendiği her mum (maske, stop ve özellik sınansın)
        A = F.diziler(h, T.gostergeler(h)); ates = set()
        for yon in (1, -1):
            for m, _ in F.tetikler(F.ayna(A, yon), ek=TUM_EK).values(): ates |= {int(i) for i in np.flatnonzero(np.nan_to_num(m).astype(bool)) if 260 <= i < n - 1}
        kes = sorted(set(range(260, n - 1, 9)) | ates)
        for ad, s in denetle(h, kes).items():
            x = TOP.setdefault(ad, {"deneme": 0, "fark": 0, "ornek": []})
            x["deneme"] += s["deneme"]; x["fark"] += s["fark"]; x["ornek"] += s["ornek"][:2]
    sorunlu = {k: v for k, v in TOP.items() if v["fark"]}
    rapor = {"zaman": pd.Timestamp.now("UTC").isoformat(timespec="minutes"), "seri": seri, "mum": n, "sure_sn": round(time.time() - t0),
             "bilesen": len(TOP), "sorunlu": sorunlu, "temiz": sorted(k for k, v in TOP.items() if not v["fark"])}
    os.makedirs(os.path.join(cikti, "denetim"), exist_ok=True)
    json.dump(rapor, open(os.path.join(cikti, "denetim", "gelecek.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    print(f"{len(TOP)} bileşen denetlendi, {len(sorunlu)} sorunlu ({rapor['sure_sn']} sn)")
    for k, v in sorted(sorunlu.items(), key=lambda x: -x[1]["fark"]):
        print(f"  ⚠ {k}: {v['fark']}/{v['deneme']} farklı · {v['ornek'][:1]}")
    return rapor


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", int(sys.argv[2]) if len(sys.argv) > 2 else 3)
