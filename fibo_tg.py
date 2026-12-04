# -*- coding: utf-8 -*-
"""FiboAyna sinyalleri → Telegram: her taramada piyasa başına TEK mesaj (bugün oluşan, puanı ≥65, askıda olmayan sinyaller).
Fırsat kartlarıyla karışmasın diye başlık 🪞 FİBOAYNA; ayrıntı ve grafik uygulamada (Fırsatlar › FiboAyna).
Strateji adı ve kurallar gösterilmez (kullanıcının fikri mülkiyeti); yalnız varlık, yön, giriş / stop / hedef ve puan.
Kullanım: python fibo_tg.py <cikti> <piyasa>"""
import json, os, sys
import tg

AD = {"bist": "BIST", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia"}
PARA = {"bist": "₺", "abd": "$", "kripto": "$", "emtia": ""}


def _f(x):
    if x is None: return "–"
    a = abs(x); s = f"{x:,.2f}" if a >= 1 else f"{x:.5f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def calistir(cikti, pz):
    try: D = json.load(open(os.path.join(cikti, "fibo", f"{pz}.json"), encoding="utf-8"))
    except Exception: print("fibo çıktısı yok"); return
    L = []
    for kod, v in (D.get("varliklar") or {}).items():
        for s in v.get("sin") or []:
            if s.get("gun") == 0 and (s.get("puan") or 0) >= 65 and not s.get("askida"): L.append((kod, s))
    if not L: print("bugün yeni FiboAyna sinyali yok"); return
    L.sort(key=lambda x: -(x[1].get("puan") or 0))
    p = PARA.get(pz, "")
    sat = [f"🪞 <b>{tg.buyuk('FiboAyna sinyalleri')}</b> · {AD.get(pz, pz)} · {len(L)} yeni", tg.AYRAC]
    for kod, s in L[:10]:
        al = s.get("yon", "al") == "al"; z = s.get("zm") or {}
        sat.append(f"{'🟢 AL' if al else '🔴 SAT'} <b>{kod.replace('.US', '').split('/')[0]}</b> · puan {s['puan']:.0f}\n"
                   f"   giriş ~{p}{_f(s.get('giris'))} · stop {p}{_f(s.get('stop'))}" + (f" · hedef {p}{_f(s['hedef'])}" if s.get("hedef") else "")
                   + (f"\n   olasılık: önce hedef %{z['hedef'] * 100:.0f} / önce stop %{z['stop'] * 100:.0f}" if z.get("hedef") is not None else ""))
    if len(L) > 10: sat.append(f"… ve {len(L) - 10} sinyal daha uygulamada.")
    sat.append("\n<i>Giriş: sinyalin ertesi günü açılış. Oto hesap bu sinyallere kendiliğinden girer; sonuçlar Fırsatlar › FiboAyna › Performans.</i>")
    b = tg.Bot("fibo_fm")
    b.mesaj("\n".join(sat), f"fibo_sin_{pz}", 30, yerine=True,
            dugme={"inline_keyboard": [[{"text": "🪞 FiboAyna sinyalleri uygulamada", "url": tg.UYG + "#firsat/fibo"}]]})
    b.kaydet()


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "bist")
