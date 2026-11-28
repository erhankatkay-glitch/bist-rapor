# -*- coding: utf-8 -*-
"""Haftalık model portföy + gerçeklik özeti → Telegram (haftada bir, sessiz).

Yalnız haftalık karma portföy bugün yeniden kurulduysa (yeni ISO haftanın ilk akşam çalışması) gönderilir;
diğer günler hiçbir şey göndermez (Telegram'da sinyal kalabalığı olmasın diye). Ayrıntı uygulamada (#portfoy).
Kullanım: python model_tg.py <model_cikti> <gerceklik_cikti>"""
import os, sys, json, datetime as dt
import tg

TSI = dt.timezone(dt.timedelta(hours=3))
PZ = {"bist": "BIST", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia", "karma": "Karma"}


def _oku(yol):
    try: return json.load(open(yol, encoding="utf-8"))
    except Exception: return None


def _y(x):
    return "—" if x is None else f"{x * 100:+.1f}%".replace(".", ",")


def metin(mk, gk, bugun):
    K = _oku(os.path.join(mk, "model", "haftalik.json")) or {}
    P = K.get("aktif") or {}
    if not P or P.get("kurulus", "")[:10] != bugun.isoformat():
        return None
    s = [f"🧺 <b>{tg.buyuk('Haftalık model portföy')}</b> · {bugun:%d.%m.%Y}", tg.AYRAC]
    G = K.get("gecmis") or []
    if G:
        g = G[-1]
        s.append(f"Geçen hafta: <b>{_y(g.get('getiri'))}</b> (kıyas {_y(g.get('kiyas'))}) · en iyi {g.get('en_iyi') or '—'}, en zayıf {g.get('en_kotu') or '—'}")
    oz = K.get("ozet") or {}
    if oz.get("donem"):
        s.append(f"Toplam {oz['donem']} hafta: {_y(oz.get('toplam'))} · kıyas {_y(oz.get('kiyas_toplam'))} · kıyası yendiği hafta %{round((oz.get('yenen') or 0) * 100)}")
    poz = sorted(P.get("pozisyonlar") or [], key=lambda x: -x["agirlik"])
    s.append("")
    s.append(f"<b>Bu hafta (karma)</b> · nakit %{round((P.get('nakit') or 0) * 100)}")
    for x in poz[:8]:
        s.append(f"• {x['kod']} ({PZ.get(x['pz'], x['pz'])}) %{round(x['agirlik'] * 100)}")
    if len(poz) > 8: s.append(f"• … +{len(poz) - 8} varlık daha")
    if not poz: s.append("• Bu hafta pozisyon yok — ekip nakitte bekliyor")
    sat = []
    for pz in ("bist", "abd", "kripto", "emtia"):
        D = _oku(os.path.join(mk, "model", f"haftalik_{pz}.json")) or {}
        A = D.get("aktif") or {}; g = (D.get("gecmis") or [{}])[-1]
        if not A: continue
        sat.append(f"• {PZ[pz]}: {len(A.get('pozisyonlar') or [])} varlık, nakit %{round((A.get('nakit') or 0) * 100)} · geçen hafta {_y(g.get('getiri'))}")
    if sat: s += ["", "<b>Piyasa bazında</b>"] + sat
    R = _oku(os.path.join(gk, "gerceklik", "rapor.json")) or {}
    uyar = [f"{PZ.get(x.get('pz'), x.get('pz'))} {x.get('ad') or x.get('kurulum') or '?'}{(' ' + x['tf']) if x.get('tf') else ''} ({x['karar']})"
            for k in ("fibo", "firsat") for x in R.get(k, []) if x.get("karar") in ("sapıyor", "askıda")]
    oz2 = R.get("ozet") or {}
    if oz2:
        say = lambda k: ", ".join(f"{v} {a}" for a, v in sorted((oz2.get(k) or {}).items()))
        s += ["", "<b>Gerçeklik raporu</b> (beklenen ↔ canlı)", f"• FiboAyna: {say('fibo') or '—'}", f"• Fırsatlar: {say('firsat') or '—'}"]
        if uyar: s.append("⚠️ Beklenenden sapan: " + ", ".join(uyar[:6]) + (" …" if len(uyar) > 6 else ""))
    s += ["", "<i>Model portföy eğitim amaçlıdır; ağırlıklar ve gerekçeler uygulamada.</i>"]
    return "\n".join(s)


def calistir(mk, gk):
    bugun = dt.datetime.now(TSI).date()
    m = metin(mk, gk, bugun)
    if not m:
        print("Bugün haftalık model portföy kurulmadı; Telegram özeti yok."); return
    b = tg.Bot("model")
    b.mesaj(m, "portfoy_model", 46, dugme={"inline_keyboard": [[{"text": "📲 Model portföyü uygulamada aç", "url": tg.UYG + "#portfoy/model"}]]})
    b.kaydet()


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "cikti2")
