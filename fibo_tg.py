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
    a = abs(x); s = f"{x:,.2f}" if a >= 1 else (f"{x:.5f}".rstrip("0") if a < 0.1 else f"{x:.4f}".rstrip("0")).ljust(4, "0")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def kart(L, pz, dosya):
    """Uygulamayla aynı tasarımda kart: AL ve SAT ayrı bölümlerde; giriş / stop / hedef ve olasılık. Strateji adı yok."""
    import kart as K, datetime as dt
    p = PARA.get(pz, ""); bol = []
    for al_mi, bas, renk in ((True, "AL SİNYALLERİ", K.C["yesil"]), (False, "SAT SİNYALLERİ", K.C["kirmizi"])):
        X = [(k, s) for k, s in L if (s.get("yon", "al") == "al") == al_mi][:8]
        if not X: continue
        sat = []
        for k, s in X:
            z = s.get("zm") or {}
            alt = f"Giriş ~{p}{_f(s.get('giris'))} · stop {p}{_f(s.get('stop'))}" + (f" · hedef {p}{_f(s['hedef'])}" if s.get("hedef") else "")
            if z.get("hedef") is not None: alt += f"\nÖnce hedefe ulaşma %{z['hedef'] * 100:.0f} · önce stop %{z['stop'] * 100:.0f}"
            sat.append({"sol": k.replace(".US", "").split("/")[0], "sag": f"puan {s['puan']:.0f}", "sag_renk": renk, "nokta": renk, "logo": (k, pz), "alt": alt})
        bol.append({"baslik": bas, "renk": renk, "satirlar": sat})
    kalan = len(L) - sum(len(b["satirlar"]) for b in bol)
    not_ = ("Giriş: sinyalin ertesi günü açılış. Oto hesap bu sinyallere kendiliğinden girer. " + (f"Kalan {kalan} sinyal uygulamada. " if kalan > 0 else "")
            + "Gösterge bazlı analizdir, yatırım tavsiyesi değildir.")
    bugun = dt.datetime.now(dt.timezone(dt.timedelta(hours=3)))
    return K.bildirim_karti(f"FİBOAYNA SİNYALLERİ  ·  {AD.get(pz, pz).upper()}  ·  {bugun:%d.%m.%Y}", f"{len(L)} yeni sinyal",
                            "Puanı 65 ve üstü, bugün oluşan", bol, dosya, not_=not_)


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
    dugme = {"inline_keyboard": [[{"text": "🪞 FiboAyna sinyalleri uygulamada", "url": tg.UYG + "#firsat/fibo"}]]}
    b = tg.Bot("fibo_fm")
    try:
        yol = kart(L, pz, os.path.join(cikti, "fibo", f"sin_{pz}.png"))
        b.album([(yol, f"🪞 <b>FiboAyna sinyalleri</b> · {AD.get(pz, pz)} · {len(L)} yeni")], f"fibo_sin_{pz}", 30, yerine=True, dugme=dugme)
    except Exception as ex:
        print("sinyal kartı çizilemedi, metin gidiyor:", ex)
        b.mesaj("\n".join(sat), f"fibo_sin_{pz}", 30, yerine=True, dugme=dugme)
    b.kaydet()


if __name__ == "__main__":
    calistir(sys.argv[1] if len(sys.argv) > 1 else "cikti", sys.argv[2] if len(sys.argv) > 2 else "bist")
