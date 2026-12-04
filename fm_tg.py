# -*- coding: utf-8 -*-
"""FiboAyna formasyonları → Telegram: piyasa başına günde bir özet (bugün kırılanlar, ihtimale göre en fazla 8).
Tek tek bildirim gönderilmez (kullanıcı: çok sinyal olmasın); ayrıntı uygulamada (Fırsatlar › FiboAyna › Formasyonlar).
Kullanım: python fm_tg.py <cikti> <piyasa>"""
import json, os, sys
import tg

AD = {"bist": "BIST", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia"}


def _f(x):
    if x is None: return "–"
    try: x = float(x)
    except Exception: return str(x)
    a = abs(x); t = f"{x:,.2f}" if a >= 1 else (f"{x:.5f}".rstrip("0") if a < 0.1 else f"{x:.4f}".rstrip("0")).ljust(4, "0")
    return t.replace(",", "X").replace(".", ",").replace("X", ".")


def kart(L, pz, dosya):
    """Uygulamayla aynı tasarımda kart: yukarı / aşağı kırılanlar ayrı bölümlerde, her satırda logo, formasyon, hedef ve ihtimal."""
    import kart as K
    tarih = L[0][1]["kirilim_tarih"]
    bol = []
    for yon, bas, renk in (("yukari", "YUKARI KIRILANLAR", K.C["yesil"]), ("asagi", "AŞAĞI KIRILANLAR", K.C["kirmizi"])):
        X = [(k, f) for k, f in L if (f.get("yon") == "yukari") == (yon == "yukari")][:6]
        if not X: continue
        bol.append({"baslik": bas, "renk": renk, "satirlar": [
            {"sol": f"{k.replace('.US', '').split('/')[0]} · {f['ad']}", "sag": f"%{f['ihtimal']}", "sag_renk": renk, "nokta": renk, "logo": (k, pz),
             "alt": f"Hedef {_f(f.get('hedef'))}" + (" · hacimli kırılım" if f.get("hacimli") else "")}
            for k, f in X]})
    gizli = len(L) - sum(len(b["satirlar"]) for b in bol)
    not_ = ("İhtimal: geçmişte aynı formasyonun hedefe ulaşma oranı. " + (f"Kalan {gizli} formasyon uygulamada. " if gizli > 0 else "")
            + "Gösterge bazlı analizdir, yatırım tavsiyesi değildir.")
    return K.bildirim_karti(f"FİBOAYNA FORMASYONLARI  ·  {AD.get(pz, pz).upper()}  ·  {tarih[8:10]}.{tarih[5:7]}.{tarih[:4]}",
                            f"Bugün kırılan {len(L)} formasyon", "Sağdaki sayı: hedefe ulaşma ihtimali", bol, dosya, not_=not_)


def calistir(cikti, pz):
    try: D = json.load(open(os.path.join(cikti, "fibo", f"{pz}.json"), encoding="utf-8"))
    except Exception: print("fibo çıktısı yok"); return
    L = []
    for kod, v in (D.get("varliklar") or {}).items():
        f = v.get("fm")
        if not f or f.get("gizli") or not f.get("kirik") or f.get("kirilim_tarih") != v.get("t"): continue
        if f.get("ihtimal") is None: continue
        L.append((kod, f))
    if not L: print("bugün kırılan formasyon yok"); return
    L.sort(key=lambda x: -(x[1]["ihtimal"] or 0))
    s = [f"📐 <b>{tg.buyuk('FiboAyna formasyonları')}</b> · {AD.get(pz, pz)} · {L[0][1]['kirilim_tarih'][8:10]}.{L[0][1]['kirilim_tarih'][5:7]}", tg.AYRAC,
         f"Bugün kırılan {len(L)} formasyon (ihtimale göre ilk {min(8, len(L))}):", ""]
    for kod, f in L[:8]:
        ok = "🟢" if f.get("yon") == "yukari" else "🔴"
        s.append(f"{ok} <b>{kod.split('/')[0]}</b> · {f['ad']} · hedef {f['hedef']} · ihtimal %{f['ihtimal']}{' (hacimli)' if f.get('hacimli') else ''}")
    dugme = {"inline_keyboard": [[{"text": "📲 Tüm formasyonlar uygulamada", "url": tg.UYG + "#firsat/fibo"}]]}
    b = tg.Bot("fibo_fm")
    try:
        yol = kart(L, pz, os.path.join(cikti, "fibo", f"fm_{pz}.png"))
        b.album([(yol, f"📐 <b>FiboAyna formasyonları</b> · {AD.get(pz, pz)} · bugün kırılan {len(L)} formasyon")], f"fm_{pz}", 30, yerine=True, dugme=dugme)
    except Exception as ex:
        print("formasyon kartı çizilemedi, metin gidiyor:", ex)
        b.mesaj("\n".join(s), f"fm_{pz}", 30, dugme=dugme)
    b.kaydet()


if __name__ == "__main__":
    calistir(sys.argv[1], sys.argv[2])
