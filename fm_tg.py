# -*- coding: utf-8 -*-
"""FiboAyna formasyonları → Telegram: piyasa başına günde bir özet (bugün kırılanlar, ihtimale göre en fazla 8).
Tek tek bildirim gönderilmez (kullanıcı: çok sinyal olmasın); ayrıntı uygulamada (Fırsatlar › FiboAyna › Formasyonlar).
Kullanım: python fm_tg.py <cikti> <piyasa>"""
import json, os, sys
import tg

AD = {"bist": "BIST", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia"}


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
    b = tg.Bot("fibo_fm")
    b.mesaj("\n".join(s), f"fm_{pz}", 30, dugme={"inline_keyboard": [[{"text": "📲 Tüm formasyonlar uygulamada", "url": tg.UYG + "#firsat/fibo"}]]})
    b.kaydet()


if __name__ == "__main__":
    calistir(sys.argv[1], sys.argv[2])
