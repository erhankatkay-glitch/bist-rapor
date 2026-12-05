# -*- coding: utf-8 -*-
"""docs/ICT_TEKNIK.md içindeki "7. Test sonuçları" bölümünü degerlendirme/ict.json'dan üretir (<!-- SONUCLAR --> ile
<!-- /SONUCLAR --> arası). Kullanım: python ict_dokuman.py <ict.json>"""
import json
import re
import sys

PZ = {"bist": "BIST", "abd": "ABD", "emtia": "Emtia", "kripto": "Kripto"}
TF = {"G": "günlük", "4S": "4 saat", "1S": "1 saat", "5D": "5 dk"}
IKON = {"geçti": "✅ geçti", "ileri test": "⏳ ileri test", "kaldı": "❌ kaldı", "az işlem": "– az işlem"}


def f(x, n=2):
    return "–" if x is None else f"{x:+.{n}f}".replace(".", ",")


def bolum(D):
    S = D.get("sonuc", []); G = D.get("gozlem") or {}
    o = ["<!-- SONUCLAR -->", "## 7. Test sonuçları", "",
         f"Test zamanı: {str(D.get('zaman', ''))[:16].replace('T', ' ')} UTC. Net R maliyet dahildir. \"Rastgele %95\" sütunu, aynı stop ve çıkışla rastgele zamanda açılan işlemlerin üst sınırıdır.", ""]
    gec = [s for s in S if s.get("karar") in ("geçti", "ileri test")]
    o.append("**Oto hesaba bağlananlar:** " + ("; ".join(
        f"{PZ[s['pz']]} {TF[s['tf']]} {s['model']} {'AL' if s['yon'] == 'uzun' else 'SAT'} ({IKON[s['karar']]}, {f(s.get('ort_R'))}R, t {f(s.get('t'), 1)})" for s in gec)
        if gec else "yok. Hiçbir kural bütün şartları geçmedi.") + "")
    o.append("")
    o.append("⏳ **İleri test**: kural yalnız tek bir şartta kaldı (2 kat maliyet ya da rastgele sınırı); işlem başı artı, t ≥ 2 ve iki dönemde de artı. \"Geçti\" sayılmaz. Oto hesapta canlı ölçülür, strateji yöneticisi kötü giderse kapatır.")
    o.append("")
    for pz in ("bist", "kripto", "abd", "emtia"):
        L = [s for s in S if s["pz"] == pz]
        if not L: continue
        o += [f"### {PZ[pz]}", "", "| Kural | TF | Yön | İşlem | Net R | t | Rastgele %95 | Dönem 1 / 2 | Karar |", "|---|---|---|---|---|---|---|---|---|"]
        for s in L:
            d1, d2 = s.get("donem1") or {}, s.get("donem2") or {}
            o.append(f"| {s['model']} | {TF[s['tf']]} | {'AL' if s['yon'] == 'uzun' else 'SAT'} | {s.get('islem', 0)} | {f(s.get('ort_R'), 3)} | {f(s.get('t'), 1)} | "
                     f"{f(s.get('rastgele_esik95'), 3)} | {f(d1.get('ort_R'), 2)} / {f(d2.get('ort_R'), 2)} | {IKON.get(s['karar'], s['karar'])} |")
        o.append("")
    o += ["### Yorum (strateji ekibi)", "",
          "- **Gün içi Power of 3** (London manipülasyonu sonrası NY girişi) dört piyasada da zararda ya da sıfırda; AL yönü her yerde rastgele girişten kötü. Videodaki haliyle mekanik kullanılmamalı. Ekipler bunu yalnız bağlam bilgisi olarak kullanabilir.",
          "- **3-4 günlük swing modeli** (Bölüm 5) en güçlü aday. BIST'te AL, kriptoda SAT yönünde işlem başı artı ve t ≥ 3. Ancak birinde maliyet, diğerinde rastgele sınırı aşılamadı.",
          "- **Turtle Soup ve FVG/OB geri çekilmesi** günlük ve 4 saatlikte rastgele girişten ayrışmadı. Yön bilgisi taşımıyorlar; filtre olarak bile kanıtsız.",
          "- **Silver Bullet**: ABD ve emtia vadelilerinde Yahoo yalnız 60 günlük 5 dakikalık veri veriyor, işlem sayısı karar için yetersiz. Kriptoda 2024'ten bu yana 5 dakikalık veriyle sınandı: AL −0,46R, SAT −0,11R; kullanılmamalı.",
          ""]
    hp = {k: v for k, v in G.items() if k.startswith("haftalik")}
    if hp:
        o += ["### Gözlem: haftanın tepe ve dibi hangi gün (Bölüm 16)", "", "| Varlık | Hafta | Tepe: Pzt / Sal / Çar / Per / Cum | Dip: Pzt / Sal / Çar / Per / Cum |", "|---|---|---|---|"]
        for k, v in hp.items():
            o.append(f"| {v.get('varlik')} | {v.get('hafta')} | {' / '.join('%' + str(round(x * 100)) for x in v['tepe'].values())} | {' / '.join('%' + str(round(x * 100)) for x in v['dip'].values())} |")
        o += ["", "Videodaki \"Salı haftanın dibini veya tepesini yapar\" ritmi bu piyasalarda görülmüyor. Haftanın tepesi ve dibi en çok Pazartesi ve Cuma'da oluşuyor (haftanın uçları). Ritim, haber takvimine bağlı bir forex/endeks vadeli gözlemi olarak kalmalı.", ""]
    m = G.get("mevsim_dxy")
    if m:
        o += ["### Gözlem: DXY mevsimselliği (Bölüm 15, 1990+ aylık)", "", "| Ay | Yıl | Ort. getiri | Artı ay oranı | t |", "|---|---|---|---|---|"]
        for ay, v in m.items():
            o.append(f"| {ay} | {v['n']} | %{v['ort'] * 100:+.2f} | %{v['artı_oran'] * 100:.0f} | {v['t']:+.2f} |".replace(".", ","))
        o += ["", "Ocak–Şubat yükseliş ve Nisan düşüş eğilimi yönde doğru ama istatistiksel olarak zayıf (|t| < 2). Mayıs eğilimi tutmuyor. Aralık ise sakin değil, zayıf: düşüş eğilimli (t ≈ −2). Videodaki gibi \"kural değil, pusula\".", ""]
    o.append("<!-- /SONUCLAR -->")
    return "\n".join(o)


if __name__ == "__main__":
    D = json.load(open(sys.argv[1], encoding="utf-8")); yol = "docs/ICT_TEKNIK.md"
    t = open(yol, encoding="utf-8").read()
    t = re.sub(r"<!-- SONUCLAR -->.*?<!-- /SONUCLAR -->", lambda _: bolum(D), t, flags=re.S) if "<!-- /SONUCLAR -->" in t else t.replace("<!-- SONUCLAR -->", bolum(D))
    open(yol, "w", encoding="utf-8").write(t)
    print("döküman güncellendi")
