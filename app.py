# -*- coding: utf-8 -*-
"""BIST Hisse Araştırma – mobil uyumlu web uygulaması (Streamlit)."""
import os, glob, tempfile, datetime as dt, importlib
import pandas as pd
import streamlit as st
import json
from zoneinfo import ZoneInfo
import bist_veri as bv
import bist_isyatirim as isy
import bist_makro as mk
import tasarim as ts
import bist_rapor as br
import bist_varlik as V
import bist_evren as EV
import bist_kripto as KR
import bist_borsa as BB
import bist_ileri as IL
import analist as AN
import bist_teknik as TK
import bist_teknik_rapor as TKR
import firsat as FR
import haber as HB
import io
ts = importlib.reload(ts)
bv = importlib.reload(bv)
isy = importlib.reload(isy)  # alt modüller de güncellensin
mk = importlib.reload(mk)
br = importlib.reload(br)
V = importlib.reload(V)
EV = importlib.reload(EV)
KR = importlib.reload(KR)
BB = importlib.reload(BB)
IL = importlib.reload(IL)
AN = importlib.reload(AN)
TK = importlib.reload(TK)
TKR = importlib.reload(TKR)
FR = importlib.reload(FR)
HB = importlib.reload(HB)


@st.cache_resource(show_spinner=False)
def _modul_kaydi():
    return {}


def _yerel_modulleri_tazele():
    """Streamlit Cloud güncellemeden sonra aynı süreci sürdürür; fonksiyon içinde içe aktarılan yardımcı modüller (sanal, rejim,
    korelasyon, dunya…) eski sürümde kalabilir. Dosyası değişen her yerel modül yeniden yüklenir; süreçteki ilk çalıştırmada hepsi bir kez."""
    import sys as _sys
    kok = os.path.dirname(os.path.abspath(__file__)); kayit = _modul_kaydi(); ilk = not kayit.get("_hazir")
    for ad_, m_ in sorted(list(_sys.modules.items())):
        f_ = getattr(m_, "__file__", None) or ""
        if ad_ == "__main__" or not f_.startswith(kok) or "site-packages" in f_: continue
        try: mt = os.path.getmtime(f_)
        except OSError: continue
        if ilk or (ad_ in kayit and kayit[ad_] != mt):
            try: importlib.reload(m_)
            except Exception: pass
        kayit[ad_] = mt
    kayit["_hazir"] = True


_yerel_modulleri_tazele()
DURUM_EMOJI = {"iyi": "🟢", "orta": "🟡", "zayif": "🔴", "yok": "⚪"}
ETK_RENK = {"GÜÇLÜ AL": "#22C55E", "AL": "#22C55E", "NÖTR": "#E8B84A", "SAT": "#EF4444", "GÜÇLÜ SAT": "#EF4444"}
br = importlib.reload(br)  # kod güncellemelerinin hemen devreye girmesi için

st.set_page_config(page_title="KATKAY YATIRIM A.Ş.", page_icon="varlik/favicon.png", layout="centered", initial_sidebar_state="collapsed")
import uygulama_stil as TS
TS = importlib.reload(TS)
st.markdown(TS.STIL, unsafe_allow_html=True)
REPO = "erhankatkay-glitch/bist-rapor"   # bülten dalının deposu (üst bant da kullanır)
_ust_yer = st.empty()   # üst bant + kayan fiyat şeridi (piyasa verisi gelince doldurulur)

# ---------------- Makro veriler ----------------
@st.cache_data(ttl=3600, show_spinner=False)
def piyasa_verisi(saat):
    return mk.piyasa_paneli()

@st.cache_data(ttl=6 * 3600, show_spinner=False)
def evds_verisi(anahtar, gun):
    return mk.evds_paneli(anahtar)

def _evds_anahtar():
    try:
        k = st.secrets.get("EVDS_KEY", "")
    except Exception:
        k = ""
    return st.session_state.get("evds_key") or k

EVDS_KEY = _evds_anahtar()
EVDS, EVDS_HATA = evds_verisi(EVDS_KEY, dt.date.today().isoformat()) if EVDS_KEY else ({}, {})
OTO = mk.oto_varsayim(EVDS) if EVDS else {}

# ---------------- Ortak ayarlar ----------------
# ---- (taşındı) sekmelerde kullanılan yardımcılar: sekmelerden ÖNCE tanımlanmalı ----
@st.cache_data(ttl=6 * 3600, show_spinner=False)
def evren_cek(gun, surum):
    """Güncel tüm BIST hisseleri (Borsa İstanbul + İş Yatırım), XHARZ kodları ve kaynak notu."""
    try:
        df, harz, not_ = EV.bist_listesi()
        return df, sorted(harz), not_
    except Exception as e:
        return pd.DataFrame({"Kod": list(bv.tum_sirketler()), "Ad": list(bv.tum_sirketler().values())}), [], f"Liste alınamadı: {e}"


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def kripto_evren_cek(gun, surum):
    """Binance + OKX'teki tüm coinler (USDT ve TL pariteleri), hacme göre sıralı."""
    try:
        ev = KR.evren(); return ev, ev.attrs.get("not", "")
    except Exception as e:
        kr = [k for k, v in V.VARLIKLAR.items() if v[2] == "kripto"]
        return pd.DataFrame({"Kod": kr, "Binance USDT": True, "Binance TRY": True, "OKX USDT": True, "OKX TRY": False, "Hacim $": 0.0}), f"Borsa listesi alınamadı: {e}"


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def abd_listesi_cek(gun):
    import bist_abd as AB
    try:
        df = AB.tum_hisseler()
    except Exception:
        df = pd.DataFrame(columns=["Kod", "Sembol", "Ad", "Borsa"])
    return df


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def etf_listesi_cek(gun):
    import bist_abd as AB
    try:
        return AB.etf_listesi()
    except Exception:
        return pd.DataFrame(columns=["Kod", "Sembol", "Ad", "Borsa"])


def abd_sec(key, endeks=True):
    """ABD hissesi seçimi (NYSE + Nasdaq) → 'AAPL.US' gibi kod. Endeksler (endeks=True): SP500, NASDAQ, DOW, VIX."""
    import bist_abd as AB
    df = abd_listesi_cek(GUN)
    dev = [f"{k} — {v}" for k, v in AB.DEV.items()]
    en = [f"{k} — {v}" for k, v in AB.ENDEKS.items()] if endeks else []
    ef = etf_listesi_cek(GUN) if endeks else pd.DataFrame(columns=["Sembol", "Ad"])
    ops = en + dev + [f"{r.Sembol} — {r.Ad}" for r in df.itertuples() if r.Sembol not in AB.DEV] + [f"{r.Sembol} — {r.Ad} (ETF)" for r in ef.itertuples()]
    say = lambda n: f"{n:,}".replace(",", ".")
    etk = f"ABD hissesi ({say(len(df))} hisse" + (f" + {say(len(ef))} ETF + endeksler" if endeks else "") + "; sembol veya ad yazın)"
    sec = st.selectbox(etk, ops, index=None, key=key, placeholder="ör. NVDA, Apple, QQQ, NASDAQ")
    if not sec: return ""
    sem = sec.split(" — ")[0]
    return sem if sem in AB.ENDEKS else AB.kod_yap(sem)


def kripto_sec(key):
    """Coin + parite (USDT / TL) + borsa (Binance / OKX) seçimi → 'PEPE/TRY' gibi kod."""
    ev, not_ = kripto_evren_cek(GUN, br.SURUM)
    def etiket(r):
        b = [x for x, c in (("Binance", "Binance USDT"), ("OKX", "OKX USDT")) if r.get(c)]
        tl = [x for x, c in (("Binance", "Binance TRY"), ("OKX", "OKX TRY")) if r.get(c)]
        return f"{r['Kod']} — {' · '.join(b) or '–'}" + (f" · TL: {'/'.join(tl)}" if tl else "")
    sec = {etiket(r): r for _, r in ev.iterrows()}
    s = st.selectbox(f"Coin ({len(ev)} coin, hacme göre sıralı)", list(sec), index=None, key=f"{key}_c",
                     placeholder="Örn. BTC, PEPE, SOL")
    c1, c2 = st.columns(2)
    par = c1.radio("Parite", ["USDT", "TL (TRY)"], horizontal=True, key=f"{key}_p")
    borsa = c2.radio("Borsa", ["Binance", "OKX"], horizontal=True, key=f"{key}_b")
    if not s: return ""
    r = sec[s]; p = "TRY" if par.startswith("TL") else "USDT"
    if not r.get(f"{borsa} {p}"):
        diger = "OKX" if borsa == "Binance" else "Binance"
        if r.get(f"{diger} {p}"):
            st.caption(f"ⓘ {r['Kod']}/{p} {borsa}'ta yok; {diger} verisi kullanılacak."); borsa = diger
        elif p == "TRY":
            st.caption(f"ⓘ {r['Kod']} için TL paritesi yok; fiyatlar USDT × USD/TRY ile TL'ye çevrilecek.")
    return KR.kod_yap(r["Kod"], p, borsa)


def hisse_sec(etiket, key):
    """Ad veya kodla arama; listede olmayan kodlar da yazılabilir."""
    secenek = bv.arama_secenekleri()
    try:
        s = st.selectbox(etiket, secenek, index=None, key=key, accept_new_options=True,
                         placeholder="Şirket adı veya kodu yazın (örn. aselsan, THYAO)")
    except TypeError:
        s = st.text_input(etiket, key=key, placeholder="Örn. THYAO veya Aselsan")
    return bv.secimden_kod(s) if s else ""


def kart(col, etiket, deger, alt="", renk=None):
    vurgu = renk or "#E8B84A"; yazi = renk or "#F8FAFC"
    col.markdown(f'<div class="kart" style="--v:{vurgu}"><div class="e">{etiket}</div>'
                 f'<div class="d" style="color:{yazi}">{deger}</div><div class="a">{alt}</div></div>', unsafe_allow_html=True)


def ozet_goster(baslik, gorus, kisa, tam, tez, katalizor, risk, senaryo=None):
    """Kurumsal rapor tarzı yatırım özeti (uygulama ekranı)."""
    renk = {"OLUMLU": "#22C55E", "ILIMLI OLUMLU": "#22C55E", "NÖTR": "#E8B84A", "TEMKİNLİ": "#FB923C", "OLUMSUZ": "#EF4444",
            "GÜÇLÜ AL": "#22C55E", "AL": "#22C55E", "SAT": "#EF4444", "GÜÇLÜ SAT": "#EF4444"}.get(gorus, "#E8B84A")
    md = lambda s: s.replace("<b>", "**").replace("</b>", "**")
    st.markdown(f'<div class="kn" style="border-left:3px solid {renk}">'
                f'<div class="sv-b">YATIRIM ÖZETİ · GENEL GÖRÜNÜM '
                f'<span style="color:{renk}">{gorus}</span></div>'
                f'<div class="kn-t">{baslik}</div>'
                f'<div class="kn-y">{kisa}</div></div>', unsafe_allow_html=True)
    with st.expander(":material/article: Yönetici özeti, yatırım tezi ve senaryolar", expanded=False):
        st.markdown(md(tam))
        pos, neg = tez
        if pos: st.markdown("**Yatırım tezini destekleyenler**\n" + "\n".join(f"{i}. **{a_}.** {b_}" for i, (a_, b_) in enumerate(pos, 1)))
        if neg: st.markdown("**Riskler ve izlenecekler**\n" + "\n".join(f"{i}. **{a_}.** {b_}" for i, (a_, b_) in enumerate(neg, 1)))
        for b_, d_, p_, ac in senaryo or []:
            st.markdown(f"**{b_}: {d_}** ({p_}) — {ac}")
        if katalizor: st.markdown("**İzlenecek katalizörler**\n" + "\n".join(f"- {AN.bas_buyuk(x)}" for x in katalizor))
        if risk: st.markdown("**Başlıca riskler**\n" + "\n".join(f"- {AN.bas_buyuk(x)}" for x in risk))


def ileri_ozet(m, para="TL", s=None):
    """İleri analizlerin ekranda gösterilecek özeti (önbelleğe alınabilir sade veri)."""
    il = (m or {}).get("ileri") if m is not None else (s or {}).get("ileri")
    il = il or {}
    o = {}
    k = il.get("karne")
    if k is not None and not k.empty:
        o["karne_yorum"] = IL.karne_yorumu(k)
        g = pd.concat([k[k["Aktif"]], k[(~k["Aktif"]) & (k["Örnek"] >= 5)].sort_values("İsabet (20g)", ascending=False)]).head(10)
        o["karne"] = [{"Sinyal": ("→ " if r["Aktif"] else "") + r["Sinyal"].replace("Mum: ", "").replace("Formasyon: ", ""), "Yön": "Al" if r["Yön"] > 0 else "Sat",
                       "Örnek": int(r["Örnek"]), "İsabet %": round(r["İsabet (20g)"] * 100), "Ort. 20g %": round(r["20g ort"] * 100, 1)} for _, r in g.iterrows()]
    if il.get("aralik"): o["aralik_yorum"] = IL.aralik_yorumu(il["aralik"], para)
    pr = il.get("profil")
    if pr: o["profil_yorum"] = (f"En çok işlem gören fiyat (POC) {IL._f(pr['poc'])} {para}; değer alanı {IL._f(pr['val'])}–{IL._f(pr['vah'])} {para}. "
                                f"Fiyat {pr['konum']}.")
    if il.get("avwap"): o["avwap"] = {k_: IL._f(v) for k_, v in il["avwap"].items()}
    if m:
        if m.get("bilanco"): o["bilanco_yorum"] = IL.bilanco_yorumu(m["bilanco"], m.get("bilanco_sonraki"))
        if m.get("aciga"): o["aciga_yorum"] = BB.aciga_yorumu(m["kod"], m["aciga"].get("satir"), m["aciga"].get("oran"), m["aciga"].get("donem"))
        if m.get("kap") is not None:
            o["kap_yorum"] = BB.kap_yorumu(m["kap"])
            o["kap"] = [{"Tarih": f"{x['tarih']:%d.%m}" if x.get("tarih") else "", "Konu": x["konu"], "Başlık": x["baslik"], "link": x.get("link")} for x in m["kap"][:8]]
        if m.get("rs") is not None: o["rs"] = m["rs"]
        if m.get("mikro"):
            mk = m["mikro"]; o["mikro_yorum"] = KR.mikro_yorum(mk.get("defter"), mk.get("islem"), mk.get("taker"), "$" if m.get("para") == "USD" else "TL")
        if m.get("vadeli"): o["vadeli_yorum"] = KR.vadeli_yorum(m["vadeli"], (m.get("mikro") or {}).get("fiyat_7g"))
        if m.get("defi"): o["defi_yorum"] = KR.defi_yorum(m["defi"].get("stable"), m["defi"].get("tvl"), m["defi"].get("protokol"))
    return o


def ileri_goster(o, baslik="🔬 İleri analiz"):
    if not o: return
    with st.expander(baslik, expanded=False):
        if o.get("rs") is not None: st.markdown(f"**Göreli güç puanı:** {o['rs']}/99 (piyasadaki tüm hisseler içinde)")
        if o.get("karne_yorum"):
            st.markdown("**Sinyal karnesi (geçmiş başarı)**  \n" + o["karne_yorum"])
            st.dataframe(pd.DataFrame(o["karne"]), hide_index=True, use_container_width=True)
        if o.get("aralik_yorum"): st.markdown("**Olası fiyat aralığı**  \n" + o["aralik_yorum"])
        if o.get("profil_yorum"):
            st.markdown("**Hacim profili**  \n" + o["profil_yorum"])
            if o.get("avwap"): st.caption(" · ".join(f"{k}: {v}" for k, v in o["avwap"].items()))
        for k_, b_ in (("bilanco_yorum", "Bilanço tepkisi"), ("aciga_yorum", "Açığa satış"), ("mikro_yorum", "Emir defteri ve işlem akışı"),
                       ("vadeli_yorum", "Vadeli piyasa"), ("defi_yorum", "Likidite ve DeFi")):
            if o.get(k_): st.markdown(f"**{b_}**  \n{o[k_]}")
        if o.get("kap_yorum"):
            st.markdown("**KAP gündemi**  \n" + o["kap_yorum"])
            for x in o.get("kap") or []:
                st.markdown(f"- {x['Tarih']} · *{x['Konu']}* · [{x['Başlık'][:100]}]({x['link']})")


def renk_pot(p):
    return "#1E8E5A" if p is not None and p > 0.15 else "#C0392B" if p is not None and p < -0.15 else "#D9A21B"


def renk_skor(s):
    s = s or 0
    return "#1E8E5A" if s >= 3.5 else "#D9A21B" if s >= 2.5 else "#C0392B"


@st.cache_data(ttl=6 * 3600, show_spinner=False, max_entries=200)
def analiz(kod, emsal, prm, gun, surum):
    klasor = tempfile.mkdtemp()
    d, m, emsaller, endeks = br.analiz_et(kod, emsal, log=lambda x: None, **dict(prm))
    dosya = os.path.join(klasor, f"{dosya_adi(m['kod'])}_Arastirma_Raporu_{dt.date.today():%Y%m%d}.pdf")
    br.pdf_olustur(d, m, emsaller, endeks, dosya)
    with open(dosya, "rb") as f:
        pdf = f.read()
    k = d["hist"]["Close"].dropna()
    return {
        "dosya": os.path.basename(dosya), "pdf": pdf, "ozet": br.ozet_satir(m), "grafik": br.grafikler(d, m, endeks),
        "fiyat": k[k.index >= k.index[-1] - pd.Timedelta(days=365)],
        "guclu": m["guclu"], "zayif": m["zayif"], "kur_notu": m.get("kur_notu"), "guven": m["guven"],
        "kaynak": m.get("kaynak"), "kaynak_hata": m.get("kaynak_hata"),
        "sinirlandi": m.get("sinirlandi"), "skor_etiket": m["skor_etiket"], "veri": m.get("veri"),
        "pb": br.PB, "yontemler": [{"Yöntem": y[0], "Değer": y[1], "Ağırlık": y[4], "Dahil": "✓" if y[6] else "hariç", "Not": y[5]}
                      for y in m["yontemler"]],
        "saglik": m["saglik"],
        "akis_ozet": (m.get("akis") or {}).get("ozet"), "akis_yorum": br.akis_yorumlari(m),
        "genel": br.genel_degerlendirme(m), "haber": m.get("haber"), "seviye": m.get("seviye"), "ileri": ileri_ozet(m, br.PB),
        "tek": AN.karne(m), "sade": br.sade_ozet(m), "ekip": ekip_raporu(m["mta"], br.ozet_satir(m)) if m.get("mta") else None,
        "baslik": AN.baslik_tezi(m), "gorus": AN.gorus(m)[0], "ozet_kisa": AN.yonetici_ozeti(m, kisa=True), "ozet_tam": AN.yonetici_ozeti(m),
        "tez": AN.yatirim_tezi(m), "katalizor": AN.katalizorler(m), "risk": AN.riskler(m), "senaryo": AN.senaryolar(m),
        "teknik": {tf: (a_["etiket"], a_["puan"]) for tf, a_ in ((m.get("mta") or {}).get("tf") or {}).items() if a_},
        "usd": {k: v for k, v in (m.get("usd") or {}).items() if k != "seri"} if m.get("usd") else None,
        "yabanci": (m.get("yabanci") or {}).get("oran"),
        "fiyat_zamani": ts.zaman_metni(m.get("fiyat_zamani") or m["tarih"]), "veri_eski": (m.get("veri") or {}).get("eski"),
        "uretim": dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M"),
    }


@st.cache_data(ttl=6 * 3600, show_spinner=False, max_entries=30)
def tarama(kodlar, prm, gun, surum):
    return br.tara(list(kodlar), **dict(prm))


def tablo_goster(satirlar, sirala="Sağlık skoru"):
    if not satirlar:
        st.info("Sonuç yok."); return
    df = pd.DataFrame(satirlar)
    for c in ("Potansiyel", "ROE", "Temettü verimi", "1Y getiri"):
        df[c] = df[c].apply(lambda x: None if x is None else round(x * 100, 1))
    df = df.sort_values(sirala, ascending=sirala in ("F/K", "PD/DD"), na_position="last")
    st.dataframe(df[["Kod", "Şirket", "Sağlık skoru", "Potansiyel", "Fiyat", "Adil değer", "F/K", "PD/DD", "ROE",
                     "Temettü verimi", "1Y getiri", "Teknik"] + [c for c in ("Para akışı", "Yabancı %", "Yabancı Δ1H", "Yabancı Δ1A", "Yabancı Δ3A", "Veri puanı", "Kaynak") if c in df]],
                 hide_index=True, use_container_width=True,
                 column_config={
                     "Sağlık skoru": st.column_config.ProgressColumn("Skor", min_value=0, max_value=5, format="%.2f"),
                     "Potansiyel": st.column_config.NumberColumn("Potansiyel %", format="%.1f"),
                     "Fiyat": st.column_config.NumberColumn(format="%.2f"),
                     "Adil değer": st.column_config.NumberColumn(format="%.2f"),
                     "F/K": st.column_config.NumberColumn(format="%.1f"),
                     "PD/DD": st.column_config.NumberColumn(format="%.2f"),
                     "ROE": st.column_config.NumberColumn("ROE %", format="%.1f"),
                     "Temettü verimi": st.column_config.NumberColumn("Temettü %", format="%.1f"),
                     "1Y getiri": st.column_config.NumberColumn("1Y %", format="%.1f"),
                     "Yabancı %": st.column_config.NumberColumn(format="%.2f"),
                     "Yabancı Δ1H": st.column_config.NumberColumn("Yabancı 1 hafta (puan)", format="%+.2f"),
                     "Yabancı Δ1A": st.column_config.NumberColumn("Yabancı 1 ay (puan)", format="%+.2f"),
                     "Yabancı Δ3A": st.column_config.NumberColumn("Yabancı 3 ay (puan)", format="%+.2f"),
                 })


def varlik_goster(r, on="v"):
    sym = "$" if r["para"] == "USD" else "₺"
    st.markdown(baslik_seridi(r.get("kod", r["ad"]), r["ad"], "kripto" if r.get("tur") == "kripto" else "emtia"), unsafe_allow_html=True)
    st.caption(f"🕒 Fiyat zamanı: {r.get('fiyat_zamani')} TSİ · Rapor üretimi: {r.get('uretim')}")
    renk = {"iyi": "#22C55E", "orta": "#E8B84A", "zayif": "#EF4444"}[V.durum_gorunum(r["gorunum"])]
    c1, c2 = st.columns(2)
    kart(c1, "SON FİYAT", f"{br.tl(r['fiyat'])} {sym}", f"≈ {br.tl(r['fiyat_tl'])} ₺" if r["para"] == "USD" else "")
    kart(c2, "GENEL GÖRÜNÜM", r["gorunum"], f"Skor {br.ond(r['skor'], 1)}/5", renk)
    c1, c2 = st.columns(2)
    kart(c1, "1 YIL ($)", br.yz(r["r_usd"].get("1Y")), f"TL reel: {br.yz(r['r_reel'])}", "#22C55E" if (r["r_usd"].get("1Y") or 0) > 0 else "#EF4444")
    kart(c2, "VOLATİLİTE", br.yz(r["vol"]), f"Zirveden: {br.yz(r['zirveden'])}")
    st.download_button(":material/download: PDF Raporu İndir", data=r["pdf"], file_name=r["dosya"], mime="application/pdf", type="primary", key=f"{on}_dl")
    ozet_goster(r["baslik"], r["gorus_v"], r["ozet_kisa"], r["ozet_tam"], r["tez"], r["kr"][0], r["kr"][1])
    ekip_goster(r.get("ekip"), on)
    b1, b2, b3 = st.tabs(["Göstergeler karnesi", "Grafikler", "Değerlendirme"])
    with b1:
        for soru, cevap, durum in r["tek"]:
            st.markdown(f"{DURUM_EMOJI.get(durum, '⚪')} **{soru}**  \n{cevap}")
        if r["guclu"]: st.markdown("**Analist notları – olumlu**\n" + "\n".join(f"- 🟢 {x}" for x in r["guclu"]))
        if r["zayif"]: st.markdown("**Analist notları – dikkat**\n" + "\n".join(f"- 🔴 {x}" for x in r["zayif"]))
    with b2:
        for ad_ in ("logbant", "mayer", "fiyat", "korku", "tlusd", "mevsim", "akis"):
            if ad_ in r["graf"]: st.image(r["graf"][ad_], use_container_width=True)
    ileri_goster(r.get("ileri"))
    with b3:
        for bas, metin in r["genel"]:
            st.markdown(f"**{bas}.** {metin}")


@st.cache_data(ttl=15 * 60, show_spinner=False, max_entries=40)
def dosya_adi(kod):
    """Varlık kodundan güvenli dosya adı ("BTC/USDT" → "BTC-USDT"; eğik çizgi klasör sanılmasın)."""
    return str(kod).replace("/", "-").replace("\\", "-").replace("@", "_").replace(":", "-")


def ekip_raporu(s, temel=None):
    """Aşama 14: yedi rollü araştırma ekibi (piyasa istatistiği, rejim ve opsiyon verisiyle)."""
    import arastirma_ekibi as EK
    try:
        pz = EK.PIYASA.get(s.get("tur"), "bist")
        ist = json_oku(f"firsat/{pz}/istatistik.json", ZAMAN)
        rj = json_oku(f"rejim/{pz}.json", ZAMAN) if pz in ("bist", "abd") else None
        op = s.get("opsiyon")
        if op is None and s.get("tur") == "kripto":
            baz = str(s.get("kod", "")).split("/")[0]
            op = ((json_oku("opsiyon/ozet.json", ZAMAN) or {}).get("paralar") or {}).get(baz)
        e = EK.rapor(s, temel, ist, rj, op)
        if e:
            import llm_katman as LLM
            yz = ekip_yorum(LLM.rapor_metni(e))
            if yz and yz.get("metin"): e["yz"] = yz
            elif yz and yz.get("hata"): e["yz_hata"] = yz["hata"]
            elif _sir("GEMINI_API_KEY") is None and _sir("GROQ_API_KEY") is None: e["yz_hata"] = "anahtar tanımlı değil (Secrets'ta GEMINI_API_KEY bulunamadı)"
        return e
    except Exception as ex:
        print("ekip:", ex); return None


def _sir(ad):
    try: return st.secrets.get(ad) or os.environ.get(ad)
    except Exception: return os.environ.get(ad)


@st.cache_data(ttl=6 * 3600, show_spinner=False, max_entries=300)
def _ekip_yorum_onb(girdi, anahtar_var, surum=0):
    import llm_katman as LLM
    r = LLM.yorum_metinden(girdi, _sir("GEMINI_API_KEY"), _sir("GROQ_API_KEY"))
    if r and r.get("hata"): raise _YorumHata(r["hata"])   # hatalar önbelleğe alınmaz (bir sonraki denemede yeniden sorulur)
    return r


class _YorumHata(Exception):
    pass


def ekip_yorum(girdi):
    import llm_katman as LLM
    try: return _ekip_yorum_onb(girdi, bool(_sir("GEMINI_API_KEY") or _sir("GROQ_API_KEY")), LLM.SURUM)
    except _YorumHata as ex: return {"hata": str(ex)}



def ekip_goster(e, on):
    """Araştırma ekibi raporu: özet, senaryolar, tez bozucular, roller."""
    import html as _h
    if not e: return
    renk = "#22C55E" if e["gorunum"].startswith("AL") else "#EF4444" if e["gorunum"].startswith("SAT") else "#E8B84A"
    gr = {"Yüksek": "#22C55E", "Orta": "#E8B84A", "Düşük": "#EF4444"}[e["guven"]]
    if e.get("yz"):   # dil modeli: 7 rollü araştırma ekibinden AYRI (ekip kural tabanlıdır)
        st.markdown(f'<div class="ko"><div class="ko-u"><b>Yapay zekâ yorumu</b><span style="font-size:.66rem;color:#A1A1AA">{_h.escape(e["yz"]["model"])}</span></div>'
                    f'<div class="ko-y2">{_h.escape(e["yz"]["metin"])}</div><div class="ko-s">Bu metni bir dil modeli yazdı; 7 rollü araştırma ekibinin parçası değildir. '
                    'Ekibin kural tabanlı raporunu özetler, içindeki her rakam o rapordan alınır ve otomatik kontrol edilir.</div></div>', unsafe_allow_html=True)
    with st.expander(":material/groups: Araştırma ekibi (7 rol · kural tabanlı) — senaryolar, tez bozucular, güven", expanded=False):
        st.markdown(f'<div class="ko" style="border-color:{gr}"><div class="ko-u"><b style="color:{renk}">{_h.escape(e["gorunum"])}</b>'
                    f'<span style="color:{gr}">güven: {e["guven"]}</span></div><div class="ko-y2">{_h.escape(e["ozet"])}</div></div>', unsafe_allow_html=True)
        st.markdown("".join(
            f'<div class="dn"><div class="dn-a"><b>{x["ad"]}</b><span>{_h.escape(x["kosul"])}</span></div><div class="dn-f"><b>{TK.sayi(x["fiyat"])}</b>'
            f'<span style="color:{"#22C55E" if x["degisim"] > 0 else "#EF4444" if x["degisim"] < 0 else "#A1A1AA"}">{br.yz(x["degisim"])}</span></div></div>'
            for x in e["senaryolar"]), unsafe_allow_html=True)
        st.markdown("**Tez bozucular** — bu olursa görünüm geçersiz olur:")
        for x in e["tez_bozucular"]: st.markdown(f"- {x}")
        sekme = st.tabs([rl["ad"] for rl in e["roller"]])
        for t_, rl in zip(sekme, e["roller"]):
            with t_:
                st.caption(f"İlke: {rl['ilke']}")
                for b in rl["bulgular"]: st.markdown(f"- {b}")
        st.caption(e["uyari"] + " Rol ilkeleri agency-agents (MIT) şablonlarından uyarlanmıştır.")
        if e.get("yz_hata"): st.caption(f"Yapay zekâ özeti yok — {e['yz_hata']}. Kural tabanlı metin gösteriliyor.")


def teknik_analiz(kod, zaman, surum, kisa=False):
    s = TK.analiz(kod, kisa_vade=kisa)
    ekip = ekip_raporu(s)
    klasor = tempfile.mkdtemp(); yol = os.path.join(klasor, f"{dosya_adi(s['kod'])}_Teknik_{dt.date.today():%Y%m%d}.pdf")
    TKR.teknik_pdf(s, yol, ekip=ekip)
    with open(yol, "rb") as f: pdf = f.read()
    graf = {tf: TKR.g_teknik(a, f"{s['kod']} · {TK.TF_AD[tf]} · {a['etiket']}", dpi=130).getvalue() for tf, a in s["tf"].items() if a}
    graf_ha = {}
    for tf, a in s["tf"].items():
        if a:
            try: graf_ha[tf] = TKR.g_teknik(a, f"{s['kod']} · {TK.TF_AD[tf]} · {a['etiket']}", dpi=130, ha=True).getvalue()
            except Exception: pass
    tfo = {tf: {"etiket": a["etiket"], "puan": a["puan"], "sayim": a["oy"]["sayim"], "sinyal": [(x[0], x[1], x[2]) for x in a["sinyal"]],
                "destek": a["sr"]["destek"], "direnc": a["sr"]["direnc"], "yapi": a["pa"]["yapi"], "ma": a["oy"]["ma_etiket"],
                "osc": a["oy"]["osc_etiket"], "pivot": a["pivot"]["Klasik"], "bloklar": a["pa"].get("bloklar", []),
                "likidite": a["pa"].get("likidite", []), "bolge": a["pa"].get("bolge"), "harm": a.get("harm", []),
                "atr": float(a["G"]["ATR"].iloc[-1]) if pd.notna(a["G"]["ATR"].iloc[-1]) else None}
           for tf, a in s["tf"].items() if a}
    g = s["tf"].get("G") or {}
    return {"kod": s["kod"], "ad": s["ad"], "etiket": s["etiket"], "puan": s["puan"], "yorum": AN.teknik_ozet(s), "baslik": AN.teknik_baslik(s),
            "senaryo": AN.teknik_senaryo(s), "pdf": pdf, "ekip": ekip,
            "dosya": os.path.basename(yol), "graf": graf, "graf_ha": graf_ha, "tf": tfo, "para": s["para"], "fiyat": g.get("fiyat"), "degisim": g.get("degisim"),
            "fiyat_zamani": ts.zaman_metni(s.get("fiyat_zamani")), "ileri": ileri_ozet(None, {"₺": "TL", "$": "$"}.get(s["para"], ""), s),
            "gun": _gun_ozeti(g.get("h"))}


def _gun_ozeti(h):
    try:
        x = h.iloc[-1]
        return {"yuksek": float(x["High"]), "dusuk": float(x["Low"]), "hacim": float(x["Volume"] * x["Close"]) if x.get("Volume") else None}
    except Exception:
        return {}


def _kisa_tutar(v, para):
    if not v: return "–"
    for b, e in ((1e9, "Mr"), (1e6, "Mn"), (1e3, "B")):
        if v >= b: return f"{para}{v / b:.1f} {e}".replace(".", ",")
    return f"{para}{v:.0f}"


def baslik_seridi(kod, ad, pz):
    """Rapor ekranlarının başı: logo + kod + ad (tasarımdaki varlık başlığı, fiyatsız)."""
    import logolar as LG
    u = LG.logo_url(kod, pz)
    lg = f'<img src="{u}" alt="" class="vb-l">' if u else f'<span class="vb-l vb-h">{str(kod)[:3]}</span>'
    return f'<div class="vb" style="padding:12px 14px"><div class="vb-k">{lg}<div><div class="vb-ad">{str(kod).replace(".US", "")}</div><div class="vb-e">{ad}</div></div></div></div>'


def varlik_baslik(r, pz):
    """Tasarımdaki varlık başlık kartı: logo, ad, büyük fiyat, değişim, gün aralığı ve üç zaman dilimi görünümü."""
    import logolar as LG
    u = LG.logo_url(r["kod"], pz)
    lg = f'<img src="{u}" alt="" class="vb-l">' if u else f'<span class="vb-l vb-h">{str(r["kod"])[:3]}</span>'
    d = r.get("degisim") or 0; renk = "#4ADE80" if d > 0 else "#F87171" if d < 0 else "#A1A1AA"
    g = r.get("gun") or {}
    tfk = ""
    for tf in ("G", "H", "A"):
        x = r["tf"].get(tf)
        if x:
            c = ETK_RENK.get(x["etiket"], "#A1A1AA")
            tfk += f'<div><div class="vb-e">{TK.TF_AD[tf]}</div><div class="vb-p" style="color:{c}">{x["etiket"]}</div><div class="vb-e">{x["puan"]:.0f}/100</div></div>'
    return (f'<div class="vb"><div class="vb-u"><div class="vb-k">{lg}<div><div class="vb-ad">{r["kod"]}</div><div class="vb-e">{r["ad"]}</div></div></div>'
            f'<div style="text-align:right"><div class="vb-f">{TK.sayi(r["fiyat"])}</div><div style="color:{renk};font-weight:800">{br.yz(d)}</div></div></div>'
            f'<div class="vb-3"><div><div class="vb-e">Gün yüksek</div><b>{TK.sayi(g.get("yuksek")) if g.get("yuksek") else "–"}</b></div>'
            f'<div><div class="vb-e">Gün düşük</div><b>{TK.sayi(g.get("dusuk")) if g.get("dusuk") else "–"}</b></div>'
            f'<div><div class="vb-e">Hacim</div><b>{_kisa_tutar(g.get("hacim"), r.get("para") or "")}</b></div></div>'
            f'<div class="vb-3">{tfk}</div></div>')


def seviye_karti(r):
    """Beklenen seviyeler: günlük destek/dirençler, fiyata uzaklık, seviye çubuğu, kazanç/risk."""
    x = r["tf"].get("G") or {}; f = r["fiyat"]
    if not x or not f: return ""
    ust = [v for v, _ in x.get("direnc", []) if v > f][:2]; alt = [v for v, _ in x.get("destek", []) if v < f][:2]
    sat = []
    if alt: sat.append(("Önce gelebilir" if len(alt) > 0 else "", "En yakın destek / tekrar test", alt[0], "#F87171"))
    for i, v in enumerate(ust): sat.append((f"{i + 1}. hedef", "Direnç / önceki tepe", v, "#4ADE80"))
    if len(alt) > 1: sat.append(("Risk bölgesi", "Altında görünüm bozulur", alt[1], "#F87171"))
    satir = "".join(f'<div class="sv-s"><div><b>{a}</b><div class="vb-e">{b}</div></div><div style="text-align:right"><b>{TK.sayi(v)}</b>'
                    f'<div class="vb-e" style="color:{c}">{br.yz(v / f - 1)} {"yukarıda" if v > f else "aşağıda"}</div></div></div>' for a, b, v, c in sat)
    kr = ""
    if ust and alt and f > alt[-1]:
        oran = (ust[0] - f) / (f - alt[-1]); kr = f"1 : {oran:.1f}".replace(".", ",")
    seviyeler = sorted([v for v in alt + ust] + [f])
    lo, hi = seviyeler[0], seviyeler[-1]; poz = (f - lo) / (hi - lo) * 100 if hi > lo else 50
    noktalar = "".join(f'<span class="sv-n" style="left:{(v - lo) / (hi - lo) * 100 if hi > lo else 50:.0f}%;background:{"#4ADE80" if v > f else "#F87171"}"></span>' for v in alt + ust)
    return (f'<div class="sv"><div class="sv-b">BEKLENEN SEVİYELER</div>{satir}'
            f'<div class="sv-c"><div class="sv-cz"></div>{noktalar}<span class="sv-f" style="left:{poz:.0f}%"></span></div>'
            f'<div class="vb-3"><div><div class="vb-e">KAZANÇ / RİSK</div><b style="color:#E8B84A">{kr or "–"}</b></div>'
            f'<div><div class="vb-e">RİSKE MESAFE</div><b>{br.yz(alt[-1] / f - 1) if alt else "–"}</b></div>'
            f'<div><div class="vb-e">GÜNLÜK</div><b>{br.yz(r.get("degisim") or 0)}</b></div></div></div>')


def katkay_notu(r):
    sen = "".join(f'<div class="kn-s">{"▲" if "Yükseliş" in b_ else "▼"} <b>{b_}:</b> {t_} → hedef <b>{h_}</b></div>' for b_, t_, h_, i_ in (r.get("senaryo") or []))
    return (f'<div class="kn"><div class="sv-b">KATKAY NOTU</div><div class="kn-t">{r["baslik"]}</div>'
            f'<div class="kn-y">{r["yorum"]}</div>{sen}<div class="vb-e" style="margin-top:8px">Gösterge bazlı analizdir, yatırım tavsiyesi değildir. '
            f'Son veri: {r["fiyat_zamani"]}</div></div>')


@st.cache_data(ttl=10 * 60, show_spinner=False)
def bulten_oku(piyasa, zaman):
    import requests
    taban = f"https://raw.githubusercontent.com/{REPO}/bulten/{piyasa}/"; q = f"?t={zaman}"
    m = requests.get(taban + "meta.json" + q, timeout=20)
    if m.status_code != 200: return None
    meta = m.json(); al = lambda yol: requests.get(taban + yol + q, timeout=60).content
    ozet = pd.read_csv(io.BytesIO(al("ozet.csv")))
    kr_ = requests.get(taban + "kapanis_karti.png" + q, timeout=30)
    return {"meta": meta, "pdf": al("bulten.pdf"), "ozet": ozet, "kart": kr_.content if kr_.status_code == 200 else None,
            "graf": {g_["kod"]: al(g_["dosya"]) for g_ in meta.get("grafikler", [])[:10]},
            "rapor": {os.path.basename(r_): al(r_) for r_ in meta.get("raporlar", [])}}


@st.cache_data(ttl=3 * 3600, show_spinner=False, max_entries=60)
def varlik_analiz(kod, prm, saat, surum):
    br.PARAM.update({k.upper(): v for k, v in dict(prm).items()})
    klasor = tempfile.mkdtemp()
    dosya, m = V.rapor(kod, klasor=klasor)
    with open(dosya, "rb") as f:
        pdf = f.read()
    graf = {}
    for ad_, fn in (("fiyat", lambda: br.g_fiyat(m["hist"], None, m["kod"], m.get("seviye"))), ("tlusd", lambda: V.g_tl_usd(m)),
                    ("mevsim", lambda: V.g_mevsim(m)), ("akis", lambda: br.g_akis(m["hist"], m)),
                    ("logbant", lambda: V.g_logbant(m)), ("mayer", lambda: V.g_mayer(m)), ("korku", lambda: V.g_korku(m))):
        try:
            b_ = fn()
            if b_: graf[ad_] = b_.getvalue()
        except Exception:
            pass
    return {"pdf": pdf, "dosya": os.path.basename(dosya), "ad": m["ad"], "kod": m["kod"], "para": m["para"], "tur": m["tur"],
            "fiyat": m["fiyat"], "fiyat_tl": m["fiyat_tl"], "skor": m["genel_skor"], "gorunum": m["gorunum"],
            "r_usd": m["r_usd"], "r_tl": m["r_tl"], "r_reel": m["r_reel"], "vol": m["vol"], "mayer": m["mayer"],
            "zirveden": m["zirveden"], "tek": AN.karne_etiketle(V.tek_bakista(m), m.get("mta")), "sade": V.sade_ozet(m),
            "baslik": AN.varlik_baslik(m), "gorus_v": AN.varlik_gorus(m)[0], "ozet_kisa": AN.varlik_ozeti(m, kisa=True), "ozet_tam": AN.varlik_ozeti(m),
            "tez": AN.varlik_tezi(m), "kr": AN.varlik_katalizor_risk(m), "guclu": m["guclu"], "zayif": m["zayif"],
            "genel": V.genel_degerlendirme(m), "ileri": ileri_ozet(m, "$" if m["para"] == "USD" else "TL"), "graf": graf, "korku": {k: v for k, v in (m.get("korku") or {}).items() if k != "seri"} or None,
            "cg": m.get("cg"), "global": m.get("global"), "turev": m.get("turev"), "sharpe": m.get("sharpe"),
            "adil": m.get("adil"), "pot": m.get("potansiyel"), "etiket": (m.get("deger") or {}).get("etiket"),
            "saglik": m.get("saglik"), "fiyat_zamani": ts.zaman_metni(m.get("fiyat_zamani")), "ekip": ekip_raporu(m["mta"]) if m.get("mta") else None,
            "uretim": dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M")}


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def varlik_tarama(gun, surum, n_kripto=50):
    return V.tara(V.varsayilan_liste(n_kripto))


@st.cache_data(ttl=900, show_spinner=False)
def firsat_oku(piyasa, zaman):
    import requests
    taban = f"https://raw.githubusercontent.com/{REPO}/bulten/firsat/{piyasa}/"; q = f"?t={zaman}"
    out = {}
    for d in ("son", "acik", "gecmis", "olaylar", "istatistik"):
        try:
            r = requests.get(taban + d + ".json" + q, timeout=20)
            out[d] = r.json() if r.status_code == 200 else None
        except Exception:
            out[d] = None
    out["graf"] = {}
    for tf, x in (out.get("son") or {}).items():
        for kod, yol in x.get("grafik", {}).items():
            try:
                r = requests.get(taban + yol + q, timeout=30)
                if r.status_code == 200: out["graf"][(tf, kod)] = r.content
            except Exception:
                pass
    return out


def _md(html):
    import re
    return re.sub("<[^>]+>", "", html.replace("<b>", "**").replace("</b>", "**")).replace("\n", "  \n")


@st.cache_data(ttl=600, show_spinner=False)
def haber_oku(zaman):
    import requests
    taban = f"https://raw.githubusercontent.com/{REPO}/bulten/haber/"; q = f"?t={zaman}"
    out = {}
    for d in ("son", "takvim"):
        try:
            r = requests.get(taban + d + ".json" + q, timeout=20); out[d] = r.json() if r.status_code == 200 else None
        except Exception:
            out[d] = None
    return out


@st.cache_data(ttl=900, show_spinner=False)
def json_oku(yol, zaman):
    import requests
    try:
        r = requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/{yol}?t={zaman}", timeout=20)
        return r.json() if r.status_code == 200 else None
    except Exception:
        return None


def _degisim_metni(v):
    parca = []
    for et, k in (("1G", "d1G"), ("1A", "d1A"), ("YBB", "YBB")):
        if v.get(k) is not None: parca.append(f"{et} {br.yz(v[k])}")
    return " · ".join(parca)


def spark_svg(seri, renk, w=150, h=58):
    """Son 60 günün mini fiyat grafiği: parlak çizgi + aşağı doğru solan alan."""
    if not hasattr(seri, "dropna"): seri = pd.Series(list(seri or []), dtype=float)
    v = [float(x) for x in seri.dropna().iloc[-60:]]
    if len(v) < 2: return ""
    lo, hi = min(v), max(v); hi = hi if hi > lo else lo + 1
    pts = " ".join(f"{i * (w - 2) / (len(v) - 1) + 1:.1f},{h - 3 - (x - lo) / (hi - lo) * (h - 8):.1f}" for i, x in enumerate(v))
    alan = f"1,{h} " + pts + f" {w - 1},{h}"
    gid = "g" + format(abs(hash((renk, round(v[-1], 6), len(v)))) % 10**8, "x")
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}"><defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{renk}" stop-opacity=".45"/><stop offset="1" stop-color="{renk}" stop-opacity="0"/></linearGradient></defs>'
            f'<polygon points="{alan}" fill="url(#{gid})"/>'
            f'<polyline points="{pts}" fill="none" stroke="{renk}" stroke-width="2" stroke-linejoin="round" style="filter:drop-shadow(0 0 3px {renk})"/></svg>')


def _vk_tam(v):
    if not v.get("tur"): return ""
    e = VK.etiket(v.get("zaman"), v.get("tur"))
    return VK.rozet_html(e) + f'<div class="pk-alt">{v.get("kaynak", "")} · {e["aciklama"]}</div>'


def piyasa_karti(ad_, v):
    d = v.get("d1G") or 0; renk = "#22C55E" if d > 0 else "#EF4444" if d < 0 else "#A1A1AA"
    sinif = "y" if d > 0 else "k" if d < 0 else "n"; ok = "▲" if d > 0 else "▼" if d < 0 else "■"
    deger = br.ond(v["deger"], 2 if v["deger"] < 10000 else 0)
    birim = {"puan": "", "TL": " ₺", "$": " $", "%": "%"}.get(v["birim"], "")
    alt = " · ".join(x for x in (f"1A {br.yz(v['d1A'])}" if v.get("d1A") is not None else "", f"YBB {br.yz(v['YBB'])}" if v.get("YBB") is not None else "") if x)
    import logolar as LG
    lg = LG.logo_url({"Bitcoin": "BTC", "Ethereum": "ETH"}.get(ad_, ""), "kripto") if ad_ in ("Bitcoin", "Ethereum") else None
    if lg: ad_ = f'<img src="{lg}" alt="" style="width:18px;height:18px;vertical-align:-3px;margin-right:6px">{ad_}'
    return (f'<div class="pk"><div><div class="pk-ad">{ad_}</div><div class="pk-d">{deger}{birim}</div>'
            f'<span class="rozet {sinif}">{ok} {br.yz(d)}</span> {_vk_tam(v)}<div class="pk-alt">{alt}</div></div>'
            f'<div>{spark_svg(v["seri"], renk)}</div></div>')


MINI_LOGO = {"Bitcoin": ("BTC", "kripto"), "Ethereum": ("ETH", "kripto")}


def rejim_paneli(p, kisa=False):
    """Aşama 10c: piyasa rejimi (kapanış taramasında hesaplanır: rejim/{p}.json)."""
    import html as _h, rejim as RJ_
    try:
        r = json_oku(f"rejim/{p}.json", ZAMAN)
    except Exception:
        r = None
    if not r: return ""
    renk = {"yukselis": "#22C55E", "baski": "#E8B84A", "ralli": "#E8B84A", "duzeltme": "#EF4444"}[r["durum"]]
    if kisa:
        return (f'<div class="rj-k" style="--v:{renk}"><b>{_h.escape(r["endeks"])}</b><span>{_h.escape(r["durum_ad"])}</span>'
                f'<em>önerilen hisse oranı %{r["maruziyet"]}</em>{"<i>⚠ tepe uyarısı</i>" if r.get("tepe_uyarisi") else ""}</div>')
    g = r.get("genislik") or {}; ge = r.get("gecmis") or {}
    yz = lambda x: f"%{x * 100:.0f}" if x is not None else "–"
    seri = ge.get("ust50") or []
    sp = ""
    if len(seri) > 5:
        w, h = 320, 70; mn, mx = 0.0, 1.0
        pts = " ".join(f"{i * w / (len(seri) - 1):.1f},{h - (v - mn) / (mx - mn) * h:.1f}" for i, v in enumerate(seri))
        sp = (f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" class="rj-sp"><line x1="0" x2="{w}" y1="{h * .5}" y2="{h * .5}" stroke="#3F3F46" stroke-dasharray="3 4"/>'
              f'<polyline points="{pts}" fill="none" stroke="#E8B84A" stroke-width="2"/></svg>'
              f'<div class="rj-alt">50 günlüğün üstündeki hisse oranı · son {len(seri)} seans (kesikli çizgi %50)</div>')
    gun = r.get("dagitim_gunleri") or []
    ger = "".join(f"<li>{_h.escape(x)}</li>" for x in r.get("gerekce", []))
    return (f'<div class="rj" style="--v:{renk}">'
            f'<div class="rj-u"><div><small>{_h.escape(r["endeks"])} · PİYASA REJİMİ</small><b>{_h.escape(r["durum_ad"])}</b>'
            f'<span>{_h.escape(RJ_.durum_alt(r))}</span></div>'
            f'<div class="rj-m"><b>%{r["maruziyet"]}</b><span>önerilen<br>hisse oranı</span></div></div>'
            f'<div class="rj-b"><div style="width:{r["maruziyet"]}%"></div></div>'
            + ('<div class="rj-t">⚠ Tepe uyarısı: endeks zirveye yakınken genişlik bozuluyor ve dağıtım günleri artıyor.</div>' if r.get("tepe_uyarisi") else "")
            + f'<div class="rj-g"><div><b>{yz(g.get("ust50"))}</b><span>50 günlük üstü</span></div><div><b>{yz(g.get("ust200"))}</b><span>200 günlük üstü</span></div>'
              f'<div><b>{g.get("zirve", "–")} / {g.get("dip", "–")}</b><span>yeni zirve / dip</span></div></div>'
            f'{sp}<details><summary>Neden bu oran?</summary><ul>{ger}</ul>'
            f'<p>Dağıtım günü: endeksin önceki güne göre artan hacimle %0,2+ düştüğü gün (kurumsal satış izi). Son 25 seansta 4+ gün baskı, '
            f'6+ gün düzeltme işaretidir. Takip günü: düzeltmeden sonra rallinin 4. gününden itibaren güçlü ve hacimli yükseliş; yeni '
            f'yükseliş trendinin teyidi sayılır. Yatırım tavsiyesi değildir.</p>'
            + (f'<p>Dağıtım günleri: {", ".join(x[8:10] + "." + x[5:7] for x in gun)}</p>' if gun and r["durum"] in ("yukselis", "baski") else "") + '</details></div>')


def korelasyon_bolumu():
    """Aşama 11: piyasalar arası ilişkiler (korelasyon/ozet.json, sabah iş akışında hesaplanır)."""
    import html as _h
    try: o = json_oku("korelasyon/ozet.json", ZAMAN)
    except Exception: o = None
    if not o: return
    st.markdown(TS.bb("Piyasalar arası ilişkiler"), unsafe_allow_html=True)
    tr2 = lambda x: (f"{x:+.2f}".replace(".", ",") if x is not None else "–")
    def cubuk(c):   # −1…+1 ölçeğinde 20/60/250 günlük işaretler
        if c["c60"] is None: return ""
        x = lambda v: 50 + 50 * max(-1, min(1, v))
        return (f'<div class="ko-o"><div class="ko-0"></div>'
                + (f'<i class="ko-y" style="left:{x(c["c250"]):.1f}%" title="1 yıl"></i>' if c["c250"] is not None else "")
                + (f'<i class="ko-k" style="left:{x(c["c20"]):.1f}%" title="20 gün"></i>' if c["c20"] is not None else "")
                + f'<i class="ko-a" style="left:{x(c["c60"]):.1f}%" title="60 gün"></i></div>'
                '<div class="ko-e"><span>−1 ters</span><span>0</span><span>+1 aynı</span></div>')
    html_ = ""
    for c in o["ciftler"]:
        renk = "#22C55E" if (c["c60"] or 0) >= 0.4 else "#EF4444" if (c["c60"] or 0) <= -0.4 else "#A1A1AA"
        html_ += (f'<div class="ko{" ko-kir" if c["kirilma"] else ""}"><div class="ko-u"><b>{_h.escape(c["a"])} – {_h.escape(c["b"])}</b>'
                  f'<span style="color:{renk}">{tr2(c["c60"])}</span></div><div class="ko-s">{_h.escape(c["soru"])}</div>{cubuk(c)}'
                  f'<div class="ko-y2">{_h.escape(c["yorum"])}</div></div>')
    st.markdown('<div class="ko-not">● 60 gün &nbsp; <span style="color:#F5D27A">◆</span> 20 gün &nbsp; <span style="color:#71717A">|</span> 1 yıl · '
                '20 gün 1 yıldan 0,4+ saparsa <b style="color:#EF4444">kırılma</b></div>' + html_, unsafe_allow_html=True)
    if o.get("goreceli"):
        st.markdown(TS.bb("Göreceli güç"), unsafe_allow_html=True)
        k = ""
        for g in o["goreceli"]:
            renk = "#22C55E" if (g["d3"] or 0) > 0 else "#EF4444"
            k += (f'<div class="ko"><div class="ko-u"><b>{_h.escape(g["a"])} / {_h.escape(g["b"])}</b>'
                  f'<span style="color:{renk}">{br.yz(g["d3"]) if g["d3"] is not None else "–"} <small>3 ay</small></span></div>'
                  f'{spark_svg(g["seri"], renk, 320, 46)}<div class="ko-y2">{_h.escape(g["yorum"])}</div></div>')
        st.markdown(k, unsafe_allow_html=True)
    if o.get("sektor"):
        st.markdown(TS.bb("BIST sektör rotasyonu"), unsafe_allow_html=True)
        st.dataframe(pd.DataFrame([{"Sektör": x["sektor"], "RS (medyan)": x["rs"], "1 ay %": None if x["d1a"] is None else x["d1a"] * 100,
                                    "Hisse": x["n"], "Öne çıkanlar": x["lider"]} for x in o["sektor"]]), hide_index=True, use_container_width=True,
                     column_config={"RS (medyan)": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
                                    "1 ay %": st.column_config.NumberColumn(format="%+.1f")})
        st.caption("RS: hissenin BIST 100'e göre göreceli gücü (0–100, kapanış taraması). Yüksek RS'li sektörlerde para dönüyor olabilir.")
    with st.expander("Korelasyon matrisi (60 gün)"):
        M = o["matris"]; V = M["varliklar"]
        renk = lambda v: "transparent" if v is None else (f"rgba(34,197,94,{abs(v):.2f})" if v > 0 else f"rgba(239,68,68,{abs(v):.2f})")
        kis = {"BIST 100 ($)": "BIST$", "Dolar endeksi": "DXY", "ABD 10Y faiz": "10Y", "S&P 500": "S&P", "Nasdaq": "NDX", "USD/TRY": "USDTRY",
               "Gümüş": "Gümüş", "Altın": "Altın", "Brent": "Brent"}
        tab = '<div class="km-t"><table><tr><th></th>' + "".join(f"<th>{kis.get(v, v)}</th>" for v in V) + "</tr>" + "".join(
            f"<tr><th>{kis.get(V[i], V[i])}</th>" + "".join(f'<td style="background:{renk(x)}">{"" if x is None else f"{x:.1f}".replace("0.", ".").replace(".", ",")}</td>'
                                                          for x in r) + "</tr>" for i, r in enumerate(M["deger"])) + "</table></div>"
        st.markdown(tab, unsafe_allow_html=True)
        st.caption("Yeşil aynı yönlü, kırmızı ters yönlü hareket. Korelasyon nedensellik göstermez.")


def dunya_sekmesi():
    """Aşama 12: dünya borsaları, döviz majörleri, ABD getiri eğrisi, emtia vade yapısı (dunya/ozet.json, sabah iş akışı)."""
    import html as _h
    try: o = json_oku("dunya/ozet.json", ZAMAN)
    except Exception: o = None
    if not o:
        st.info("Dünya verisi henüz üretilmedi; sabah iş akışında hesaplanır."); return
    yz = lambda x: (("+" if x >= 0 else "-") + f"%{abs(x) * 100:.1f}".replace(".", ",")) if x is not None else "–"
    rk = lambda x: "#22C55E" if (x or 0) > 0 else "#EF4444" if (x or 0) < 0 else "#A1A1AA"
    t_ = dt.datetime.fromisoformat(o["zaman"]).astimezone(ZoneInfo("Europe/Istanbul"))
    st.caption(f"Günlük kapanış verisi · güncelleme {t_:%d.%m %H:%M} TSİ · kaynak Yahoo Finance ve ABD Hazinesi. Yeşil nokta: seans şu an açık.")
    per = st.radio("Dönem", ["1 gün", "1 hafta", "1 ay", "Yılbaşından beri"], horizontal=True, index=1, key="dn_per")
    alan = {"1 gün": "d1", "1 hafta": "d5", "1 ay": "d21", "Yılbaşından beri": "ytd"}[per]
    for bolge in ("Asya", "Avrupa", "Amerika"):
        b = [x for x in o["borsalar"] if x["bolge"] == bolge]
        if not b: continue
        st.markdown(TS.bb(f"{bolge} borsaları"), unsafe_allow_html=True)
        st.markdown("".join(
            f'<div class="dn"><i class="dn-n" style="background:{"#22C55E" if x.get("acik") else "#3F3F46"}"></i>'
            f'<div class="dn-a"><b>{_h.escape(x["ad"])}</b><span>{_h.escape(x["ulke"])} · trend {x["trend"]}</span></div>'
            f'{spark_svg(x["seri"], rk(x["d21"]), 90, 30)}<div class="dn-f"><b>{br.ond(x["son"], 0 if x["son"] > 1000 else 2)}</b>'
            f'<span style="color:{rk(x[alan])}">{yz(x[alan])}</span></div></div>' for x in b), unsafe_allow_html=True)
    if o.get("doviz"):
        st.markdown(TS.bb("Döviz majörleri ve TL"), unsafe_allow_html=True)
        st.markdown("".join(
            f'<div class="dn"><div class="dn-a"><b>{_h.escape(x["ad"])}</b><span>trend {x["trend"]}</span></div>'
            f'{spark_svg(x["seri"], "#E8B84A", 90, 30)}<div class="dn-f"><b>{TK.sayi(x["son"])}</b>'
            f'<span style="color:#D4D4D8">{yz(x[alan])}</span></div></div>' for x in o["doviz"]), unsafe_allow_html=True)
        st.caption("Paritede yükseliş, soldaki para biriminin değer kazanması demektir (ör. USD/JPY ↑ = dolar yen karşısında güçlendi).")
    e = o.get("egri")
    if e and e.get("bugun"):
        st.markdown(TS.bb("ABD getiri eğrisi"), unsafe_allow_html=True)
        w, h, pad = 340, 150, 26
        hepsi = [p["getiri"] for k in ("bugun", "ay_once", "yil_once") for p in (e.get(k) or [])]
        mn, mx = min(hepsi) - 0.2, max(hepsi) + 0.2
        import math
        xk = lambda ay: pad + (math.log(ay) / math.log(360)) * (w - pad - 6)
        yk = lambda g: 8 + (mx - g) / (mx - mn) * (h - 30)
        def cizgi(ps, renk, kal, kesik=""):
            if not ps: return ""
            return (f'<polyline points="{" ".join(f"{xk(p["ay"]):.1f},{yk(p["getiri"]):.1f}" for p in ps)}" fill="none" stroke="{renk}" '
                    f'stroke-width="{kal}" {kesik}/>')
        eks = "".join(f'<text x="{xk(p["ay"]):.1f}" y="{h - 8}" font-size="8" fill="#71717A" text-anchor="middle">{p["vade"]}</text>'
                      for p in e["bugun"] if p["vade"] in ("1A", "3A", "1Y", "2Y", "5Y", "10Y", "30Y"))
        izg = "".join(f'<line x1="{pad}" x2="{w}" y1="{yk(v):.1f}" y2="{yk(v):.1f}" stroke="#26272B"/><text x="2" y="{yk(v) + 3:.1f}" font-size="8" fill="#71717A">%{v:g}</text>'
                      for v in [round(mn + (mx - mn) * i / 3, 1) for i in range(1, 4)])
        _kesik = 'stroke-dasharray="4 4"'
        svg = (f'<svg viewBox="0 0 {w} {h}" class="dn-eg">{izg}{cizgi(e.get("yil_once"), "#52525B", 1.5, _kesik)}'
               f'{cizgi(e.get("ay_once"), "#A1A1AA", 1.5)}{cizgi(e["bugun"], "#E8B84A", 2.6)}{eks}</svg>')
        f = e["f10_2"] if e["f10_2"] is not None else e["f10_3a"]
        st.markdown(f'<div class="ko{" ko-kir" if f is not None and f < 0 else ""}"><div class="ko-u"><b>Eğri: {_h.escape(e["durum"])}</b>'
                    f'<span style="color:{"#EF4444" if (f or 0) < 0 else "#E8B84A"}">{("10Y–2Y " if e["f10_2"] is not None else "10Y–3A ") + (f"{f:+.2f}".replace(".", ",") if f is not None else "–")}</span></div>'
                    f'{svg}<div class="ko-not"><span style="color:#E8B84A">━</span> bugün ({e["tarih"][8:10]}.{e["tarih"][5:7]}) &nbsp; '
                    f'<span style="color:#A1A1AA">━</span> 1 ay önce &nbsp; <span style="color:#52525B">┅</span> 1 yıl önce</div>'
                    f'<div class="ko-y2">{_h.escape(e["yorum"])}</div><div class="ko-s">Kaynak: {_h.escape(e["kaynak"])}</div></div>', unsafe_allow_html=True)
        fs = e.get("fark_seri") or {}
        if fs.get("deger"):
            vals = fs["deger"]; lo, hi = min(min(vals), -0.1), max(max(vals), 0.1); W, H = 340, 70
            pts = " ".join(f"{i * W / (len(vals) - 1):.1f},{(hi - v) / (hi - lo) * H:.1f}" for i, v in enumerate(vals))
            st.markdown(f'<div class="ko"><div class="ko-u"><b>{"10Y–2Y" if e["f10_2"] is not None else "10Y–3A"} farkı · son 2 yıl</b></div>'
                        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" style="width:100%;height:70px"><line x1="0" x2="{W}" y1="{hi / (hi - lo) * H:.1f}" '
                        f'y2="{hi / (hi - lo) * H:.1f}" stroke="#71717A" stroke-dasharray="3 4"/><polyline points="{pts}" fill="none" stroke="#E8B84A" stroke-width="2"/></svg>'
                        f'<div class="ko-s">Kesikli çizgi sıfır: altı ters eğri.</div></div>', unsafe_allow_html=True)
    if o.get("vade"):
        st.markdown(TS.bb("Emtia vade yapısı"), unsafe_allow_html=True)
        k = ""
        for v in o["vade"]:
            ps = v["noktalar"]; lo, hi = min(p["fiyat"] for p in ps), max(p["fiyat"] for p in ps); W, H = 300, 44
            pts = " ".join(f"{i * W / (len(ps) - 1):.1f},{(H - 4) - (p['fiyat'] - lo) / ((hi - lo) or 1) * (H - 8):.1f}" for i, p in enumerate(ps))
            renk = {"contango": "#A1A1AA", "backwardation": "#22C55E", "düz": "#A1A1AA"}[v["yapi"]]
            k += (f'<div class="ko"><div class="ko-u"><b>{_h.escape(v["ad"])}</b><span style="color:{renk}">{v["yapi"]} · {yz(v["yillik"])}/yıl</span></div>'
                  f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" style="width:100%;height:44px"><polyline points="{pts}" fill="none" stroke="#E8B84A" stroke-width="2"/></svg>'
                  f'<div class="ko-e"><span>{ps[0]["vade"]} · {TK.sayi(ps[0]["fiyat"])}</span><span>{ps[-1]["vade"]} · {TK.sayi(ps[-1]["fiyat"])}</span></div>'
                  f'<div class="ko-y2">{_h.escape(v["yorum"])}</div></div>')
        st.markdown(k, unsafe_allow_html=True)
        st.caption("Vadeli kontrat fiyatları gecikmeli günlük kapanıştır; vade yapısı arz-talep dengesine dair ipucudur, tek başına al-sat sinyali değildir.")


def opsiyon_bolumu():
    """Aşama 13: BTC/ETH opsiyon piyasası (opsiyon/ozet.json, kripto iş akışı 4 saatte bir; kaynak Deribit)."""
    import html as _h
    try: o = json_oku("opsiyon/ozet.json", ZAMAN)
    except Exception: o = None
    if not o or not o.get("paralar"): return
    with st.expander(":material/stacked_line_chart: Opsiyon piyasası (BTC · ETH) — oynaklık, çarpıklık, vade seviyeleri", expanded=False):
        c = st.radio("Para", list(o["paralar"]), horizontal=True, key="op_para", label_visibility="collapsed")
        p = o["paralar"][c]; d = p.get("dvol") or {}
        tl = lambda x: f"{x:,.0f}".replace(",", ".") if x else "–"
        yz = lambda x, nd=1: f"%{x * 100:.{nd}f}".replace(".", ",") if x is not None else "–"
        t_ = dt.datetime.fromisoformat(p["zaman"]).astimezone(ZoneInfo("Europe/Istanbul"))
        st.caption(f"Deribit herkese açık verisi · {t_:%d.%m %H:%M} TSİ · endeks {tl(p['endeks'])} $")
        sk = p.get("skew_25d"); pc = p.get("pc_oi")
        hucre = [(f"{d.get('deger', 0):.0f}", "DVOL", f"1 yıllık sıra {d.get('yuzdelik', 0) * 100:.0f}/100"),
                 (yz(p.get("gerceklesen_30g"), 0), "gerçekleşen 30g", "geçmiş oynaklık"),
                 (f"{sk:+.1f}".replace(".", ",") if sk is not None else "–", "25Δ çarpıklık", "+: put pahalı"),
                 (f"{pc:.2f}".replace(".", ",") if pc else "–", "put/call (OI)", "0,8 üstü korunma ağır"),
                 (f"${tl(p.get('oi_usd') / 1e9 if p.get('oi_usd') else 0)} mr" if p.get("oi_usd") else "–", "açık pozisyon", "toplam"),
                 ("ters" if p.get("ters_yapi") else "normal", "vade yapısı", "ters = stres")]
        st.markdown('<div class="kl"><div class="kl-g">' + "".join(f"<div><b>{x}</b><span>{y}<br><i style='font-style:normal;color:#71717A'>{z}</i></span></div>"
                                                                    for x, y, z in hucre) + "</div>"
                    + "".join(f'<div class="kl-o">• {_h.escape(m)}</div>' for m in p.get("yorum", [])) + "</div>", unsafe_allow_html=True)
        if d.get("seri"):
            st.markdown('<div class="ko"><div class="ko-u"><b>DVOL · son 120 gün</b><span style="color:#E8B84A">' + f"{d['deger']:.0f}</span></div>"
                        + spark_svg(d["seri"], "#E8B84A", 320, 50) + f'<div class="ko-s">1 yıllık aralık {d["yil_min"]:.0f} – {d["yil_max"]:.0f}</div></div>',
                        unsafe_allow_html=True)
        vy = p.get("vade_yapisi") or []
        if len(vy) >= 3:
            W, H = 320, 70; lo = min(v["atm_iv"] for v in vy); hi = max(v["atm_iv"] for v in vy)
            pts = " ".join(f"{i * W / (len(vy) - 1):.1f},{(H - 6) - (v['atm_iv'] - lo) / ((hi - lo) or 1) * (H - 14):.1f}" for i, v in enumerate(vy))
            st.markdown(f'<div class="ko"><div class="ko-u"><b>Vade yapısı (ATM zımni oynaklık)</b><span>{yz(vy[0]["atm_iv"], 0)} → {yz(vy[-1]["atm_iv"], 0)}</span></div>'
                        f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" style="width:100%;height:70px"><polyline points="{pts}" fill="none" stroke="#E8B84A" stroke-width="2"/></svg>'
                        f'<div class="ko-e"><span>{vy[0]["vade_ad"]}</span><span>{vy[-1]["vade_ad"]}</span></div>'
                        '<div class="ko-s">Yükselen eğri normaldir; yakın vadenin uzaktan yüksek olması kısa vadeli stres demektir.</div></div>', unsafe_allow_html=True)
        bv_ = p.get("buyuk_vadeler") or []
        pcs = lambda v: f"{v['pc_oi']:.2f}".replace(".", ",") if v.get("pc_oi") else "–"
        if bv_:
            st.markdown(TS.bb("Büyük vadeler"), unsafe_allow_html=True)
            st.markdown("".join(
                f'<div class="ko"><div class="ko-u"><b>{v["vade_ad"]} · {v["gun"]:.0f} gün</b><span style="color:#E8B84A">max pain {tl(v["max_pain"])}</span></div>'
                f'<div class="ko-y2">Beklenen hareket ±{yz(v["beklenen_hareket"])} → <b>{tl(v["aralik"][0])} – {tl(v["aralik"][1])}</b> (%68 olasılık bandı)</div>'
                f'<div class="ko-y2">Call duvarı <b style="color:#EF4444">{tl(v["call_duvari"])}</b> ({tl(v["call_duvari_oi"])} {c}) · '
                f'put duvarı <b style="color:#22C55E">{tl(v["put_duvari"])}</b> ({tl(v["put_duvari_oi"])} {c}) · P/C {pcs(v)}</div></div>'
                if v.get("aralik") else "" for v in bv_), unsafe_allow_html=True)
            st.caption("Max pain: vadede opsiyon alıcılarına en az ödeme yaptıran fiyat. Call duvarı direnç, put duvarı destek gibi çalışabilir; garanti değildir.")
        g = p.get("greeks_atm_30g")
        if g:
            st.caption(f"ATM greeks ({p.get('skew_vade')} vadesi, {tl(g['strike'])} call): delta {g['delta']:.2f} · gamma {g['gamma']:.2e} · "
                       f"vega {g['vega']:.1f} $ / IV puanı · theta {g['theta']:.1f} $ / gün".replace(".", ","))


def makro_karti(m):
    """TÜFE + politika faizi + reel faiz kartı (TCMB)."""
    t = m["tufe"]["seri"]; s = t[0]
    seri = list(reversed(t[:13]))
    mx = max(r["yillik"] for r in seri); mn = min(r["yillik"] for r in seri)
    w, h = 300, 60
    nok = " ".join(f"{i * w / max(1, len(seri) - 1):.1f},{h - 6 - (r['yillik'] - mn) / max(1e-9, mx - mn) * (h - 12):.1f}" for i, r in enumerate(seri))
    svg = (f'<svg width="100%" viewBox="0 0 {w} {h}" preserveAspectRatio="none" style="height:60px">'
           f'<polyline points="{nok}" fill="none" stroke="#E8B84A" stroke-width="2"/></svg>')
    onc = t[1]["yillik"] if len(t) > 1 else None
    yon = "" if onc is None else (f'<span class="rozet {"k" if s["yillik"] > onc else "y"}">'
                                  f'{"▲" if s["yillik"] > onc else "▼"} önceki ay %{br.ond(onc, 2)}</span>')
    f = m.get("faiz") or {}
    sat = []
    if s.get("aylik") is not None: sat.append(f'Aylık %{br.ond(s["aylik"], 2)}')
    if f: sat.append(f'Politika faizi <b>%{br.ond(f["oran"], 2)}</b> ({f["tarih"][8:10]}.{f["tarih"][5:7]}.{f["tarih"][:4]})')
    if m.get("reel_faiz") is not None: sat.append(f'Reel faiz <b>{"+" if m["reel_faiz"] >= 0 else "−"}%{br.ond(abs(m["reel_faiz"]), 1)}</b>')
    bayat = m["tufe"].get("bayat") or f.get("bayat")
    vk = VK.rozet_html({"durum": "bayat" if bayat else "aylık veri", "renk": "#EF4444" if bayat else "#A1A1AA",
                        "aciklama": "TCMB sitesine son denemede ulaşılamadı; son kayıtlı değer." if bayat else "Aylık açıklanan resmi veri."})
    return (f'<div class="pk" style="display:block"><div class="pk-ad">Yıllık enflasyon (TÜFE) · {MT.donem_adi(s["donem"])} {vk}</div>'
            f'<div class="pk-d">%{br.ond(s["yillik"], 2)}</div>{yon}'
            f'<div style="margin-top:8px">{svg}</div>'
            f'<div class="pk-alt">{" · ".join(sat)}<br>Kaynak: {m["tufe"]["kaynak"]} · son 13 ay. TÜFE her ayın 3\'ünde 10:00\'da açıklanır.</div></div>')


PWA_URL = "https://erhankatkay-glitch.github.io/bist-rapor/index.html"   # hızlı uygulama (grafik sayfası gömülü açılır)
ANA_GRUP = {"bist": ("BIST", ["XU100", "XU030", "XU100USD", "XU030USD"]),
            "kripto": ("Kripto", ["BTCUSDT", "BTCTRY", "ETHUSDT", "ETHTRY", "SOLUSDT", "SOLTRY", "XRPUSDT", "XRPTRY"]),
            "emtia": ("Emtia", ["ALTIN", "GRAMALTIN", "GUMUS", "GRAMGUMUS", "PALADYUM", "PALADYUMTL", "BAKIR", "BAKIRTL"]),
            "abd": ("ABD", ["SP500", "NDX", "DOW", "RUT"])}


@st.cache_data(ttl=60, show_spinner=False)
def ana_gostergeler(dakika):
    """Telefondaki uygulamanın ana sayfa kutularıyla aynı veri: bulten/ana/liste.json + kripto Binance (USDT ve TL pariteleri)."""
    import requests
    out = {}
    L = (json_oku("ana/liste.json", dakika) or {}).get("liste") or []
    for x in L: out[x["id"]] = {"ad": x["ad"], "son": x.get("son"), "deg": x.get("deg"), "seri": x.get("seri") or [], "para": x.get("para", "")}
    sem = ANA_GRUP["kripto"][1]
    try:
        t = requests.get("https://data-api.binance.vision/api/v3/ticker/24hr", params={"symbols": json.dumps(sem, separators=(",", ":"))}, timeout=10).json()
        for x in t:
            k = requests.get("https://data-api.binance.vision/api/v3/klines", params={"symbol": x["symbol"], "interval": "1h", "limit": 24}, timeout=10).json()
            out[x["symbol"]] = {"ad": x["symbol"].replace("USDT", "/USDT").replace("TRY", "/TL"), "son": float(x["lastPrice"]),
                                "deg": float(x["priceChangePercent"]) / 100, "seri": [float(r[4]) for r in k], "para": "₺" if x["symbol"].endswith("TRY") else "$"}
    except Exception:
        pass
    return out


def ana_gosterge_html(V):
    """Gruplu kutular; dokununca Keşfet › Grafik (FiboAyna grafiği) o göstergeyle açılır."""
    h = ""
    for g, (ad, ids) in ANA_GRUP.items():
        kutu = []
        for i in ids:
            v = V.get(i)
            if not v or v.get("son") is None: continue
            d = v.get("deg") or 0; renk = "#22C55E" if d > 0 else "#EF4444" if d < 0 else "#A1A1AA"
            fiy = br.ond(v["son"], 2 if abs(v["son"]) < 1000 else 0)
            kutu.append(f'<div class="mk ag-k" role="button" data-kk="{i}|Grafik|harita|"><div class="mk-a"><span class="mk-ad">{v["ad"]}</span></div>'
                        f'<div class="mk-d">{fiy}</div><div class="mk-y" style="color:{renk}">{"▲" if d > 0 else "▼" if d < 0 else "■"} {br.yz(d)}</div>'
                        f'{spark_svg(v.get("seri") or [], renk, 116, 30)}</div>')
        if kutu: h += f'<div class="ag-b">{ad}</div><div class="serit-k serit-mk">' + "".join(kutu) + "</div>"
    return h


def mini_kart(ad_, v):
    """Ana sayfadaki yatay şerit için küçük piyasa kartı."""
    d = v.get("d1G") or 0; renk = "#22C55E" if d > 0 else "#EF4444" if d < 0 else "#A1A1AA"
    ok = "▲" if d > 0 else "▼" if d < 0 else "■"
    deger = br.ond(v["deger"], 2 if v["deger"] < 1000 else 0)
    lg = ""
    if ad_ in MINI_LOGO:
        import logolar as LG
        u = LG.logo_url(*MINI_LOGO[ad_])
        if u: lg = f'<img src="{u}" alt="" class="mk-l">'
    vk = ""
    if v.get("tur"):
        _e = VK.etiket(v.get("zaman"), v.get("tur"))
        vk = f'<i class="mk-n" title="{_e["durum"]}: {_e["aciklama"]}" style="background:{_e["renk"]}"></i>'

    return (f'<div class="mk"><div class="mk-a"><span class="mk-ad">{lg}{KISA_AD.get(ad_, ad_)}</span>{vk}</div><div class="mk-d">{deger}</div>'
            f'<div class="mk-y" style="color:{renk}">{ok} {br.yz(d)}</div>{spark_svg(v["seri"], renk, 116, 34)}</div>')


def _arama_secenekleri():
    import bist_abd as AB
    out = {}
    for s in bv.arama_secenekleri(): out[f"BIST · {s}"] = (bv.secimden_kod(s), "Hisse")
    for k, v in V.VARLIKLAR.items():
        if v[2] == "kripto": out[f"Kripto · {k} — {v[1]}"] = (f"{k}/USDT", "Kripto")
        elif v[2] == "emtia": out[f"Emtia · {k} — {v[1]}"] = (k, "Emtia")
    for k, ad in AB.DEV.items(): out[f"ABD · {k} — {ad}"] = (AB.kod_yap(k), "ABD")
    for k, ad in (("SP500", "S&P 500"), ("NDX", "Nasdaq 100"), ("DOW", "Dow Jones"), ("RUT", "Russell 2000"), ("VIX", "VIX")): out[f"Endeks · {k} — {ad}"] = (k, "ABD")
    out["Endeks · XU100 — BIST 100"] = ("XU100", "Hisse"); out["Endeks · XU030 — BIST 30"] = ("XU030", "Hisse")
    for k, ad in (("XU100USD", "BIST 100 dolar"), ("XU030USD", "BIST 30 dolar"), ("PALADYUMTL", "Paladyum TL"), ("BAKIRTL", "Bakır TL"),
                  ("BTCTRY", "Bitcoin TL"), ("ETHTRY", "Ethereum TL"), ("SOLTRY", "Solana TL"), ("XRPTRY", "XRP TL")):
        out[f"Ana gösterge · {k} — {ad}"] = (k, "Grafik")
    return out


ARAMA_SECENEK = _arama_secenekleri()


def _ara_sec():
    """Aramada seçilen varlık önce grafiğiyle açılır (telefondaki uygulama gibi); ayrıntılı analiz Grafik sekmesindeki düğmeyle."""
    s = st.session_state.get("ana_ara")
    if s and s in ARAMA_SECENEK:
        kod, tur = ARAMA_SECENEK[s]
        st.session_state["gr_kod"] = kod; st.session_state["gr_tur"] = tur
        st.session_state["_kk_gr"] = True
        st.session_state["ana_ara"] = None


ULKE_BAYRAK = {"USD": "🇺🇸", "EUR": "🇪🇺", "CNY": "🇨🇳", "GBP": "🇬🇧", "JPY": "🇯🇵", "TRY": "🇹🇷"}


def _veri_tr(baslik, ulke):
    try:
        import ses as SES
        return SES.veri_adi(baslik, None)
    except Exception:
        return baslik


def takvim_mini(e):
    t_ = pd.Timestamp(e["zaman"])
    return (f'<div class="mk" style="width:168px"><div class="mk-a">{ULKE_BAYRAK.get(e["ulke"], "")} {t_:%d.%m · %H:%M}</div>'
            f'<div style="font-size:.84rem;font-weight:750;margin-top:4px;line-height:1.25">{_veri_tr(e["baslik"], e["ulke"])[:60]}</div>'
            f'<div class="mk-a" style="margin:4px 0 6px">{("beklenti " + e["beklenti"]) if e.get("beklenti") else "&nbsp;"}</div></div>')


def takvim_karti(t_, e, arsiv, simdi_):
    x = [a_ for a_ in arsiv if a_["baslik"] == e["baslik"] and a_["ulke"] == e["ulke"] and a_.get("tepki")]
    tep = []
    for v in ("Altın", "S&P 500 vadeli", "Bitcoin", "Dolar/TL"):
        d = [a_["tepki"][v]["1s"] for a_ in x if v in a_["tepki"] and "1s" in a_["tepki"][v]]
        if d: tep.append(f'<span class="cip">{v} ±%' + f"{sum(abs(z) for z in d) / len(d) * 100:.1f}".replace(".", ",") + "</span>")
    gecti = t_ < simdi_
    dk = int((t_ - simdi_).total_seconds() // 60)
    durum = ('<span class="cip">açıklandı</span>' if gecti else
             f'<span class="cip cip-a">{dk // 60} sa {dk % 60} dk sonra</span>' if dk < 24 * 60 else f'<span class="cip cip-a">yaklaşıyor</span>')
    kutu = "".join(f'<div><div class="vb-e">{ad}</div><b>{e.get(k) or "–"}</b></div>' for ad, k in (("Beklenti", "beklenti"), ("Önceki", "onceki")))
    return (f'<div class="tk{" tk-g" if gecti else ""}"><div class="tk-s">{t_:%H:%M}<small>{ULKE_BAYRAK.get(e["ulke"], "")} {HB.ULKE_AD.get(e["ulke"], e["ulke"])}</small></div>'
            f'<div class="tk-i"><b>{_veri_tr(e["baslik"], e["ulke"])}</b><div class="vb-e">{e["baslik"]}</div>'
            f'<div class="tk-k">{kutu}</div>'
            f'<div class="cipler">{durum}{"".join(tep)}</div>'
            f'{f"<div class=vb-e>Geçmişte açıklamadan sonraki 1 saatteki ortalama hareket ({len(x)} açıklama)</div>" if tep else ""}</div></div>')


def haber_karti(a):
    import html as _h
    try: z = pd.Timestamp(a["zaman"]).tz_convert("Europe/Istanbul")
    except Exception: z = None
    jeo = a["tur"].startswith("Jeopolitik")
    renk = "#E8B84A" if jeo else "#22C55E" if a["yon"] > 0 else "#EF4444"
    etki = HB.etki_ad(a)
    var = []
    for v in a.get("varliklar") or []:
        ad = HB.VARLIK_AD.get(v["kod"], v["kod"]); ok = "▲" if v["isaret"] > 0 else "▼"
        r = v.get("tepki") or {}; dg = r.get("degisim")
        rk = "#4ADE80" if v["isaret"] > 0 else "#F87171"
        var.append(f'<span class="cip" title="{_h.escape(v.get("gerekce", ""))}"><b style="color:{rk}">{ok}</b> {ad}'
                   f'{(" · " + br.yz(dg)) if dg not in (None, 0) else ""}</span>')
    yildiz = "●" * int(a.get("onem") or 1)
    link = f'<a href="{_h.escape(a["link"])}" target="_blank" rel="noopener" class="hb-l">Habere git ›</a>' if a.get("link") else ""
    return (f'<div class="hb" style="--v:{renk}"><div class="hb-u"><span class="cip" style="color:{renk};border-color:{renk}55">{_h.escape(a["tur"])}</span>'
            f'<span class="vb-e">{z:%d.%m %H:%M} · {_h.escape(a.get("kaynak") or "")} <span style="color:#E8B84A">{yildiz}</span></span></div>'
            f'<div class="hb-b">{_h.escape(a["baslik"])}</div>'
            f'<div class="hb-e" style="color:{renk}">{etki}</div>'
            f'<div class="cipler">{"".join(var)}</div>{link}</div>')


@st.cache_data(ttl=600, show_spinner=False)
def bist_ozet(zaman):
    import requests
    r = requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/bist/ozet.csv?t={zaman}", timeout=20)
    return pd.read_csv(io.BytesIO(r.content)).set_index("Kod") if r.status_code == 200 else None


@st.cache_data(ttl=900, show_spinner=False)
def tarama_tablosu(piyasa, zaman):
    import requests
    r = requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/tarama/{piyasa}.csv?t={zaman}", timeout=20)
    return pd.read_csv(io.BytesIO(r.content)) if r.status_code == 200 else None


KATEGORI = {"Tümü": None, "Kripto": "kripto", "ABD ve dünya": "dunya", "Emtia": "emtia", "Enerji": "enerji"}
PV_KAT = {"Platin": "emtia", "Bakır": "emtia", "DAX": "dunya", "FTSE 100": "dunya", "Nikkei 225": "dunya", "Hang Seng": "dunya", "EUR/USD": "dunya", "VIX": "dunya", "Dow Jones": "dunya", "S&P 500": "dunya", "Nasdaq": "dunya", "BIST 100": "dunya", "BIST 100 ($)": "dunya",
          "Dolar endeksi": "dunya", "ABD 10Y faiz": "dunya", "USD/TRY": "dunya", "EUR/TRY": "dunya",
          "Bitcoin": "kripto", "Ethereum": "kripto", "Gram altın": "emtia", "Ons altın": "emtia", "Gümüş": "emtia",
          "Brent petrol": "enerji", "WTI petrol": "enerji", "Doğal gaz": "enerji"}
KISA_AD = {"Dow Jones": "DJI", "S&P 500": "US500", "Nikkei 225": "Nikkei", "FTSE 100": "FTSE", "Hang Seng": "HSI"}
# Öne çıkanlar "Önerilenler" listesi: (piyasa, kod) — kategoriye göre
ONERI = {None: [("kripto", "BTC/USDT"), ("kripto", "ETH/USDT"), ("abd", "NVDA.US"), ("abd", "TSLA.US"), ("bist", "THYAO"), ("bist", "ASELS"),
                ("emtia", "GRAMALTIN"), ("emtia", "BRENT")],
         "kripto": [("kripto", k) for k in ("BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "BNB/USDT", "DOGE/USDT")],
         "dunya": [("abd", k) for k in ("NVDA.US", "AAPL.US", "MSFT.US", "TSLA.US", "AMZN.US")] + [("bist", k) for k in ("THYAO", "ASELS", "GARAN")],
         "emtia": [("emtia", k) for k in ("GRAMALTIN", "GRAMGUMUS", "ALTIN", "GUMUS", "PLATIN", "BAKIR")],
         "enerji": [("emtia", k) for k in ("BRENT", "WTI", "DOGALGAZ")]}
KAT_PZ = {None: ["bist", "kripto", "abd", "emtia"], "kripto": ["kripto"], "dunya": ["abd", "bist"], "emtia": ["emtia"], "enerji": ["emtia"]}
ENERJI = {"BRENT", "WTI", "DOGALGAZ"}
TUR_ISTEK = {"bist": "Hisse", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia"}


@st.cache_data(ttl=1800, show_spinner=False)
def seri_toplu(semboller, zaman):
    """Öne çıkanlar satırlarındaki mini grafikler için son 3 ayın günlük kapanışları (Yahoo, tek istek)."""
    import yfinance as yf
    out = {}
    try:
        d = yf.download(list(semboller), period="3mo", interval="1d", auto_adjust=True, progress=False, group_by="ticker", threads=True)
        for s in semboller:
            try: out[s] = (d[s]["Close"] if len(semboller) > 1 else d["Close"]).dropna()
            except Exception: pass
    except Exception:
        pass
    return out


@st.cache_data(ttl=120, show_spinner=False)
def canli_fiyatlar(dakika):
    """PWA ile aynı canlı kaynak: canli/<pz>.json (BIST/ABD/emtia, 15 dk'da bir) + kripto Binance anlık. {kod: (fiyat, değişim)}"""
    import requests
    out = {}
    for pz in ("bist", "abd", "emtia"):
        try:
            r = requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/canli/{pz}.json?t={dakika}", timeout=12)
            if r.status_code == 200:
                for k, v in (r.json().get("fiyat") or {}).items():
                    if v and v[0] is not None: out[k] = (float(v[0]), float(v[1]) if v[1] is not None else None)
        except Exception:
            pass
    try:
        t = requests.get("https://data-api.binance.vision/api/v3/ticker/24hr?type=MINI", timeout=12).json()
        for x in t:
            if x["symbol"].endswith("USDT") and float(x["openPrice"] or 0):
                out[x["symbol"][:-4] + "/USDT"] = (float(x["lastPrice"]), float(x["lastPrice"]) / float(x["openPrice"]) - 1)
    except Exception:
        pass
    return out


def ana_satirlar(kat, liste):
    """Öne çıkanlar: kategori + liste türüne göre satırlar (tarama tablolarından; BIST resmi kapanış dahil)."""
    fav = [x for x in st.query_params.get("takip", "").split(",") if x]
    tablo = {}
    for pz in KAT_PZ[kat]:
        df = tarama_tablosu(pz, ZAMAN)
        if df is not None and len(df):
            df = df.set_index("Kod")
            if pz == "emtia":
                df = df[df.index.isin(ENERJI)] if kat == "enerji" else df[~df.index.isin(ENERJI)] if kat == "emtia" else df
            tablo[pz] = df
    if liste.endswith("Önerilenler"):
        secim = [(pz, k) for pz, k in ONERI[kat] if pz in tablo and k in tablo[pz].index]
    elif liste == "Favorilerim":
        secim = [("bist", k) for k in fav if "bist" in tablo and k in tablo["bist"].index]
    else:
        hepsi = []
        for pz, df in tablo.items():
            h = pd.to_numeric(df.get("Hacim"), errors="coerce"); d_ = df[h >= h.quantile(0.6)] if h.notna().any() else df
            hepsi += [(pz, k, float(v)) for k, v in d_["Değişim"].dropna().items()]
        hepsi.sort(key=lambda x: x[2], reverse=(liste == "Yükselenler"))
        secim = [(pz, k) for pz, k, _ in hepsi[:8]]
    sat = []
    for pz, k in secim[:8]:
        r = tablo[pz].loc[k]
        sat.append({"kod": k, "pz": pz, "fiyat": float(r["Fiyat"]), "deg": float(r["Değişim"]) if pd.notna(r["Değişim"]) else None,
                    "ad": str(r.get("Ad") or "")[:28], "alt": str(r.get("Genel") or "")})
    # tarama günlük kapanıştır → PWA ile aynı canlı fiyatlar üstüne yazılır (tam uygulamada fiyatlar bayat kalmasın)
    try:
        CF = canli_fiyatlar(dt.datetime.now().strftime("%Y%m%d%H%M")[:-1])
        for x in sat:
            c_ = CF.get(x["kod"])
            if c_:
                x["fiyat"] = c_[0]
                if c_[1] is not None: x["deg"] = c_[1]
                x["canli"] = True
    except Exception:
        pass
    # emtia satırları: tarama günlük kapanıştır; piyasa panelinde anlık (PAXG / OKX / Bitget 7/24) fiyat varsa onu göster
    try:
        PV_ = piyasa_verisi(ZAMAN)
        ES = {"ALTIN": "Ons altın", "GRAMALTIN": "Gram altın", "GRAMGUMUS": "Gram gümüş", "GUMUS": "Gümüş", "PLATIN": "Platin", "BAKIR": "Bakır", "WTI": "WTI petrol",
              "DOGALGAZ": "Doğal gaz", "BRENT": "Brent petrol"}
        for x in sat:
            v_ = PV_.get(ES.get(x["kod"], "")) if x["pz"] == "emtia" and not x.get("canli") else None
            if v_ and v_.get("deger"):
                x["fiyat"] = float(v_["deger"])
                if v_.get("d1G") is not None: x["deg"] = float(v_["d1G"])
    except Exception:
        pass
    return sat


def satir_html(x, seri=None):
    import logolar as LG
    d = x["deg"] or 0
    renk = "#4ADE80" if d > 0 else "#F87171" if d < 0 else "#A1A1AA"
    zem = "rgba(34,197,94,.16)" if d > 0 else "rgba(239,68,68,.16)" if d < 0 else "rgba(255,255,255,.06)"
    kis = x["kod"].replace(".US", "").replace("/USDT", "")
    lg_u = LG.logo_url(x["kod"], x["pz"]) if x["pz"] in ("bist", "abd", "kripto") else None
    EM_IK = {"GRAMALTIN": "🥇", "GRAMGUMUS": "🥈", "ALTIN": "🥇", "GUMUS": "🥈", "PLATIN": "⚪", "PALADYUM": "⚪", "BAKIR": "🟠", "BRENT": "🛢️", "WTI": "🛢️",
             "DOGALGAZ": "🔥", "BUGDAY": "🌾", "MISIR": "🌽", "SOYA": "🫘", "KAHVE": "☕", "KAKAO": "🍫", "SEKER": "🍬", "PAMUK": "☁️"}
    lg = (f'<img src="{lg_u}" alt="" class="oc-l">' if lg_u else
          f'<span class="oc-h" style="font-size:1.3rem">{EM_IK[x["kod"]]}</span>' if x["kod"] in EM_IK else f'<span class="oc-h">{kis[:4]}</span>')
    ok = f'<u style="color:{renk};text-decoration:none;font-size:.7rem;margin-left:4px">{"▲" if d > 0 else "▼" if d < 0 else ""}</u>'
    sp = spark_svg(seri, "#22C55E" if d >= 0 else "#EF4444", 96, 24) if seri is not None and len(seri) > 5 else ""
    istek = f"{x['kod']}|{TUR_ISTEK[x['pz']]}"
    ik_a = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/></svg>'
    ik_s = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M5 20v-6M10 20V9M15 20v-9M20 20V5"/></svg>'
    return (f'<div class="oc" role="button" data-kk="{istek}|seviye|">{lg}<div class="oc-a"><b>{kis}</b>{ok}<div>{x["ad"]}{(" · " + x["alt"]) if x["alt"] and x["alt"] != "nan" else ""}</div>'
            f'<div class="oc-sp">{sp}</div></div>'
            f'<div class="oc-f"><b>{TK.sayi(x["fiyat"])}</b><br><span class="oc-p" style="color:{renk};background:{zem}">{br.yz(x["deg"]) if x["deg"] is not None else "–"}</span></div>'
            f'<div class="oc-d2"><span class="oc-t" role="button" data-kk="{istek}|rapor|">{ik_a}<i>Analiz</i></span>'
            f'<span class="oc-t oc-t2" role="button" data-kk="{istek}|harita|">{ik_s}<i>Harita</i></span></div></div>')


def akilli_uyari():
    """Üstten düşen bildirimler (referanstaki gibi): tetiklenmiş iğne uyarıları + son 3 saatin önemli alarmları (en yeni önce, en çok 5).
    Sayfaya gizli liste olarak basılır; tarayıcı tarafı (kkBildirim) bu cihazda henüz görülmemiş olanları sırayla üstten kaydırarak
    gösterir, her biri birkaç saniye kalır, yenisi gelince yerini alır, sonra kalkar. Görülen bildirim bir daha düşmez."""
    import hashlib, html as _h, re as _re
    oge = []
    simdi_u = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    try:
        ig = [x for x in (json_oku("alarm/igne.json", ZAMAN) or []) if x.get("bitis", "") > simdi_u]
    except Exception:
        ig = []
    for x in sorted(ig, key=lambda x: x.get("zaman", ""), reverse=True):
        try:   # seviyelerin hepsi süpürüldüyse (fiyat en uzak seviyeyi geçtiyse) uyarı işini yaptı: gösterme
            p_ = float(piyasa_verisi(ZAMAN)[{"BTC": "Bitcoin", "ETH": "Ethereum"}[x["kod"]]]["deger"])
            if (p_ - x["seviyeler"][-1]) * x["yon"] >= 0: continue
            metin = _re.sub(r"Şu an [\d.,]+", f"Şu an {TK.sayi(p_) if p_ < 1000 else br.ond(p_, 0)}", x["metin"])
        except Exception:
            metin = x["metin"]
        t_ = dt.datetime.fromisoformat(x["zaman"]).astimezone(ZoneInfo("Europe/Istanbul"))
        oge.append((t_, True, x["baslik"], metin, hashlib.md5((x["zaman"] + x["kod"]).encode()).hexdigest()[:10], 14000))
    son_al, _ = alarm_son(ZAMAN)
    simdi = dt.datetime.now(ZoneInfo("Europe/Istanbul"))
    for x in son_al[:40]:
        try: t = dt.datetime.strptime(x["zaman"], "%d.%m.%Y %H:%M").replace(tzinfo=ZoneInfo("Europe/Istanbul"))
        except Exception: continue
        if simdi - t > dt.timedelta(hours=3): break
        m = _re.sub(r"⟦(.+?)⟧$", "", x["mesaj"]).strip()
        if m[:1] not in ("⚡", "🔴", "🟢", "💼", "🗓"): continue
        kirmizi = m[:1] in ("🔴", "💼") or "-%" in m or "−" in m
        bas, _, gov = m[1:].strip().partition(":")
        if not gov.strip():   # "ASELS bugün +%5,4 hareket etti" → başlık varlık kodu, gövde mesajın kendisi (tekrar olmasın)
            bas, gov = m[1:].strip().split()[0], m[1:].strip()
        oge.append((t, kirmizi, bas.strip(), gov.strip(), hashlib.md5((x["zaman"] + m).encode()).hexdigest()[:10], 9000))
    if not oge: return ""
    oge.sort(key=lambda o: o[0], reverse=True)
    return '<div class="kk-bild">' + "".join(
        f'<div class="kk-uyari{" kk-uyari-k" if k else ""}" data-id="{u}" data-sure="{s}" data-git="Takip|Alarmlar" style="--sure:{s}ms">'
        f'<span class="kk-x" data-kapat="{u}">×</span><b>⚡ {_h.escape(b)}</b><div>{_h.escape(g)} · {t:%H:%M}</div></div>'
        for t, k, b, g, u, s in oge[:5]) + "</div>"


def one_cikanlar(PV):
    import logolar as LG
    fav = [x for x in st.query_params.get("takip", "").split(",") if x] or ["THYAO", "ASELS", "GARAN", "BIMAS", "TUPRS", "KCHOL"]
    oz = bist_ozet(ZAMAN); satir = []
    def _sat(logo, kis, ad, fiyat, deg, alt="", istek=None):
        renk = "#4ADE80" if (deg or 0) > 0 else "#F87171" if (deg or 0) < 0 else "#A1A1AA"
        zem = "rgba(34,197,94,.16)" if (deg or 0) > 0 else "rgba(239,68,68,.16)" if (deg or 0) < 0 else "rgba(255,255,255,.06)"
        lg = f'<img src="{logo}" alt="" class="oc-l">' if logo else f'<span class="oc-h">{kis[:3]}</span>'
        return (f'<div class="oc">{lg}<div class="oc-a"><b>{kis}</b><div>{ad}{(" · " + alt) if alt else ""}</div></div>'
                f'<div class="oc-f"><b>{fiyat}</b><br><span class="oc-p" style="color:{renk};background:{zem}">{br.yz(deg) if deg is not None else "–"}</span></div>'
                + (f'<div class="oc-d"><span class="oc-b" role="button" data-kk="{istek}|rapor|">Analiz</span>'
                   f'<span class="oc-b oc-b2" role="button" data-kk="{istek}|seviye|">Seviye</span></div>' if istek else "") + '</div>')
    for k in fav[:8]:
        if oz is not None and k in oz.index:
            r = oz.loc[k]
            satir.append(_sat(LG.logo_url(k, "bist"), k, str(r.get("Ad", ""))[:30], TK.sayi(r["Fiyat"]), r.get("Değişim"), str(r.get("Genel", "")),
                              istek=f"{k}|Hisse"))
    for ad_, kis, pz in (("Bitcoin", "BTC", "kripto"), ("Ethereum", "ETH", "kripto"), ("Gram altın", "ALTIN", "emtia")):
        v = PV.get(ad_)
        if v: satir.append(_sat(LG.logo_url(kis, pz) if pz == "kripto" else None, kis if pz == "kripto" else "Gram", ad_,
                                 br.ond(v["deger"], 2 if v["deger"] < 10000 else 0), v.get("d1G"),
                                 istek=f"{kis}/USDT|Kripto" if pz == "kripto" else "GRAMALTIN|Emtia"))
    return "".join(satir)


@st.cache_data(ttl=600, show_spinner=False)
def gunun_firsatlari(zaman, n=8):
    """Tüm piyasalardaki son taramalardan taze fırsatlar, puana göre."""
    import requests
    out = []
    simdi = pd.Timestamp.now(tz="UTC")
    for pz in ("bist", "kripto", "abd", "emtia"):
        try:
            r = requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/firsat/{pz}/son.json?t={zaman}", timeout=15)
            son = r.json() if r.status_code == 200 else {}
        except Exception:
            son = {}
        for tf, x in (son or {}).items():
            try:
                z = pd.Timestamp(x["zaman"]); z = z if z.tzinfo else z.tz_localize("UTC")
                if simdi - z > pd.Timedelta(hours=30 if pz == "kripto" else 80): continue
            except Exception:
                continue
            for f in x.get("firsatlar", []): out.append({**f, "pz": pz})
    # son taramada yeni fırsat çıkmayan piyasalarda hâlâ açık (hedef/stop görmemiş) kurulumlar gösterilir
    for pz in ("bist", "kripto", "abd", "emtia"):
        if any(f["pz"] == pz for f in out): continue
        try:
            r = requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/firsat/{pz}/acik.json?t={zaman}", timeout=15)
            acik = r.json() if r.status_code == 200 else []
        except Exception:
            acik = []
        for k in acik:
            if k.get("durum", "açık") != "açık": continue
            out.append({"kod": k["kod"], "ad": k.get("ad"), "yon": k["yon"], "tf": k["tf"], "puan": k.get("puan", 0), "pz": pz,
                        "kurulum_ad": (k.get("kurulum") or "") + " · açık", "acik": True,
                        "plan": {"giris": k["giris"], "stop": k["stop"],
                                 "hedef": [{"fiyat": h, "r": r_} for h, r_ in zip(k.get("hedef") or [], k.get("r") or [])]}})
    # her piyasadan en iyi 3 (puana göre), sonra genel sıralama
    gruplar = {pz: sorted([f for f in out if f["pz"] == pz], key=lambda f: (f.get("acik", False), -f.get("puan", 0)))[:3]
               for pz in ("bist", "kripto", "abd", "emtia")}
    sec = []
    for i in range(3):                     # sırayla her piyasadan birer tane: BIST, kripto, ABD, emtia
        for pz in ("bist", "kripto", "abd", "emtia"):
            if i < len(gruplar[pz]): sec.append(gruplar[pz][i])
    return sec[:n + 4]


def firsat_satir(f):
    """Günün fırsatları listesinde tek satır (dikey liste; piyasa başlığı altında)."""
    import logolar as LG
    al = f["yon"] == 1; renk = "#22C55E" if al else "#EF4444"
    u = LG.logo_url(f["kod"], f["pz"]); lg = f'<img src="{u}" alt="" class="mk-l">' if u else ""
    p = f.get("plan") or {}; g = p.get("giris"); st_ = p.get("stop"); h1 = (p.get("hedef") or [{}])[0].get("fiyat")
    rr = (p.get("hedef") or [{}, {}])[1].get("r") if len(p.get("hedef") or []) > 1 else None
    puan = float(f.get("puan", 0))
    kis = str(f["kod"]).replace(".US", "").split("/")[0].split("@")[0]
    plan = f"Giriş {FR.fy(g)} · Stop {FR.fy(st_)} · H1 {FR.fy(h1)}" if g else ""
    return (f'<div class="fl" style="--v:{renk}"><div class="fl-u"><b>{lg}{kis}</b>'
            f'<span class="fl-k">{TK.TF_AD.get(f["tf"], f["tf"])} · {f.get("kurulum_ad", "")[:30]}</span>'
            f'<span class="fk-e" style="background:{renk}">{"AL" if al else "SAT"}</span></div>'
            f'<div class="fl-a"><span class="fl-p">{plan}</span><span class="fl-n">{puan:.0f}'
            f'{f" · 1:{rr:.1f}".replace(".", ",") if rr else ""}</span></div>'
            f'<div class="fk-c"><div style="width:{min(puan, 100):.0f}%"></div></div></div>')


def firsat_mini(f):
    import logolar as LG
    al = f["yon"] == 1; renk = "#22C55E" if al else "#EF4444"
    pz_ad = {"bist": "BIST", "kripto": "Kripto", "abd": "ABD", "emtia": "Emtia"}[f["pz"]]
    u = LG.logo_url(f["kod"], f["pz"]); lg = f'<img src="{u}" alt="" class="mk-l">' if u else ""
    p = f.get("plan") or {}; g = p.get("giris"); st_ = p.get("stop"); h1 = (p.get("hedef") or [{}])[0].get("fiyat")
    rr = (p.get("hedef") or [{}, {}])[1].get("r") if len(p.get("hedef") or []) > 1 else None
    plan = f"giriş {FR.fy(g)} · stop {FR.fy(st_)} · H1 {FR.fy(h1)}" if g else ""
    puan = float(f.get("puan", 0))
    kis = str(f["kod"]).replace(".US", "").split("/")[0].split("@")[0]
    return (f'<div class="fk" style="--v:{renk}"><div class="fk-u"><b>{lg}{kis}</b>'
            f'<span class="fk-e" style="background:{renk}">{"AL" if al else "SAT"}</span></div>'
            f'<div class="fk-s">{pz_ad} · {TK.TF_AD.get(f["tf"], f["tf"])} · {f.get("kurulum_ad", "")[:34]}</div>'
            f'<div class="fk-c"><div style="width:{min(puan, 100):.0f}%"></div></div>'
            f'<div class="fk-s"><span>Puan {puan:.0f}/100</span>{f" · K/R 1:{rr:.1f}".replace(".", ",") if rr else ""}</div>'
            f'<div class="fk-p">{plan}</div></div>')


@st.cache_data(ttl=600, show_spinner=False)
def gorsel_oku(yol, zaman):
    import requests
    try:
        r = requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/{yol}?t={zaman}", timeout=20)
        return r.content if r.status_code == 200 else None
    except Exception:
        return None


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def ilk_cek(kodlar, gun, surum):
    return EV.ilk_islemler(list(kodlar))


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def resmi_ilk_cek(gun, surum):
    try: return BB.ilk_islem()
    except Exception: return {}


@st.cache_data(ttl=15 * 60, show_spinner=False, max_entries=20)
def portfoy_analiz(metin, zaman, surum):
    p = PF.analiz(PF.ayristir(metin))
    yol = os.path.join(tempfile.mkdtemp(), f"Portfoy_Analizi_{dt.date.today():%Y%m%d}.pdf"); PF.pdf(p, yol)
    with open(yol, "rb") as f: pdf = f.read()
    t = p["tablo"].copy()
    return {"pdf": pdf, "dosya": os.path.basename(yol), "tablo": t.to_dict("records"), "ozet": PF.ozet(p), "baslik": PF.baslik(p),
            "toplam": p["toplam"], "vol": p["vol"], "getiri": p["getiri"], "getiri_usd": p["getiri_usd"], "var95_tl": p["var95_tl"], "beta": p["beta"],
            "max_dd": p["max_dd"], "hata": p["hata"], "g_deger": PF.g_deger(p).getvalue(), "g_agirlik": PF.g_agirlik(p).getvalue(),
            "g_kor": PF.g_korelasyon(p).getvalue()}


@st.cache_data(ttl=5 * 60, show_spinner=False)
def alarm_son(zaman):
    import requests
    try:
        s = requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/alarm/son.json?t={zaman}", timeout=15).json()
        k = requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/alarm/son_kontrol.json?t={zaman}", timeout=15).json()
        return s, k
    except Exception:
        return [], {}


def radar_png(S):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt, numpy as np, io as _io
    kat = list(next(iter(S.values()))["saglik"].keys())
    if not kat: return None
    ac = np.linspace(0, 2 * np.pi, len(kat), endpoint=False).tolist(); ac += ac[:1]
    fig = plt.figure(figsize=(5.2, 4.6), dpi=130, facecolor="#0B0B0C"); ax = fig.add_subplot(111, polar=True, facecolor="#17181B")
    ax.tick_params(colors="#D4D4D8"); ax.spines["polar"].set_color("#2A2B30"); ax.grid(color="#2A2B30", lw=.6)
    renk = ["#E8B84A", "#60A5FA", "#22C55E"]
    for (k, r), c in zip(S.items(), renk):
        v = [float(r["saglik"].get(x) or 0) for x in kat]; v += v[:1]
        ax.plot(ac, v, color=c, lw=2, label=k); ax.fill(ac, v, color=c, alpha=0.12)
    ax.set_xticks(ac[:-1]); ax.set_xticklabels(kat, fontsize=8); ax.set_ylim(0, 5); ax.set_yticks([1, 2, 3, 4, 5]); ax.tick_params(axis="y", labelsize=6)
    ax.legend(loc="upper right", bbox_to_anchor=(1.25, 1.12), fontsize=8, frameon=False, labelcolor="#F4F4F5")
    b = _io.BytesIO(); fig.tight_layout(); fig.savefig(b, format="png", facecolor=fig.get_facecolor()); plt.close(fig)
    return b.getvalue()


# Dört ana bölüm: Ana Sayfa · Keşfet · Portföy · Takip (şeritleri gizli). Alttaki 6'lı menü bunların alt sekmelerine gider.
ana_b, kesfet_b, portfoy_b, takip_b = st.tabs([":material/home: Ana Sayfa", ":material/explore: Keşfet",
                                               ":material/account_balance_wallet: Portföy", ":material/star: Takip"])
with ana_b:
    tab_p, tab_h, tab_tk, tab_ek = st.tabs([":material/dashboard: Piyasalar", ":material/newspaper: Haberler", ":material/event: Takvim",
                                            ":material/public: Ekonomi"])
with kesfet_b:
    tab_f, tab_g, tab_r, tab_x, tab_t, tab_d, tab_v, tab_b, tab_k = st.tabs(
        [":material/my_location: Fırsatlar", ":material/show_chart: Grafik", ":material/description: Hisse", ":material/candlestick_chart: Teknik",
         ":material/manage_search: Tarayıcı", ":material/public: Dünya", ":material/currency_bitcoin: Emtia & Kripto", ":material/school: Bebek",
         ":material/balance: Karşılaştır"])
@st.cache_data(ttl=300, show_spinner=False)
def anlik_fiyat(kod, zaman):
    import alarm as _AL
    return _AL.anlik(kod)[0]


def _sanal_tur(kod):
    k = kod.upper().strip()
    if k in V.VARLIKLAR and V.VARLIKLAR[k][2] == "emtia": return "emtia", ("TL" if k in ("GRAMALTIN", "GRAMGUMUS") else "USD")
    if "/" in k or k.endswith("-USD"): return "kripto", ("TL" if k.endswith("/TRY") else "USD")
    if k.endswith(".US"): return "abd", "USD"
    return "bist", "TL"


def _sanal_kaydet():
    st.session_state["sanal_kirli"] = True


def sanal_islem_sekmesi():
    import sanal as SN
    if not st.session_state.get("sanal_yuklendi"):
        _bil.html("""<script>(function(){const P=window.parent; let n=0;
          const iv=setInterval(function(){ n++; try{
            const v=P.localStorage.getItem("katkay_sanal")||"BOS";
            const inp=P.document.querySelector(".st-key-kk_gizli2 input");
            if(inp && inp.value!==v){
              const set=Object.getOwnPropertyDescriptor(P.HTMLInputElement.prototype,"value").set;
              inp.focus({preventScroll:true}); set.call(inp, v); inp.dispatchEvent(new Event("input",{bubbles:true}));
              inp.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",code:"Enter",keyCode:13,which:13,bubbles:true})); inp.blur();
            } else if(inp && n%6===0){ inp.focus({preventScroll:true}); inp.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",code:"Enter",keyCode:13,which:13,bubbles:true})); inp.blur(); }
          }catch(e){} if(n>60) clearInterval(iv); },500); })()</script>""", height=0)
        st.caption("Sanal defter bu cihazdan yükleniyor…"); return
    d = st.session_state.setdefault("sanal", SN.bos_defter())
    if st.session_state.pop("sanal_kirli", False):
        _bil.html("<script>try{window.parent.localStorage.setItem('katkay_sanal'," + json.dumps(json.dumps(d, ensure_ascii=False)) + ")}catch(e){}</script>", height=0)
    st.markdown('<div class="kn" style="border-left:3px solid #E8B84A;padding:10px 14px"><b style="color:#E8B84A">SANAL PORTFÖY</b> · '
                'Gerçek para kullanılmaz; gerçek portföyünüzden (Varlıklarım) tamamen ayrıdır. Kayıtlar yalnızca bu cihazda saklanır.</div>',
                unsafe_allow_html=True)
    try: kur = float(piyasa_verisi(ZAMAN)["USD/TRY"]["deger"])
    except Exception: kur = 1.0
    v = SN.degerle(d, lambda k: anlik_fiyat(k, ZAMAN), kur)
    c1, c2 = st.columns(2)
    kart(c1, "ÖZKAYNAK", f"{br.ond(v['ozkaynak_tl'], 0)} TL", f"başlangıç {br.ond(d['baslangic'], 0)} TL · {br.yz(v['getiri'])}",
         "#22C55E" if v["getiri"] > 0 else "#EF4444" if v["getiri"] < 0 else None)
    kart(c2, "AÇIK / GERÇEKLEŞEN", f"{br.ond(v['acik_kz_tl'], 0)} / {br.ond(v['gerceklesen_tl'], 0)} TL",
         f"{v['islem_sayisi']} kapanmış işlem" + (f" · kazanma %{v['kazanma'] * 100:.0f}" if v["kazanma"] is not None else "")
         + (f" · ort. {v['ort_R']:+.2f}R" if v["ort_R"] is not None else ""))
    sig = SN.dusus_sigortasi(d, v["ozkaynak_tl"])
    if sig["aktif"]:
        st.markdown('<div class="kk-uyari kk-uyari-k" style="margin:8px 0"><b>🛡 Düşüş sigortası devrede</b><div>'
                    + "; ".join(sig["neden"]).capitalize() + ". Yeni işlemden önce ara ver, son işlemlerini günlükte değerlendir; "
                    "devam edersen pozisyonları küçült.</div></div>", unsafe_allow_html=True)
    # ---- yeni işlem
    on = st.session_state.pop("sanal_on", None)
    if on and on.get("plan"): st.session_state["sn_plan"] = on.pop("plan")
    if on:
        for k_, v_ in on.items(): st.session_state[f"sn_{k_}"] = v_
    with st.expander(":material/add: Yeni sanal işlem", expanded=bool(on)):
        kod = st.text_input("Kod", key="sn_kod", placeholder="THYAO, AAPL.US, BTC/USDT, GRAMALTIN").strip().upper()
        pz, para = _sanal_tur(kod) if kod else ("bist", "TL")
        yon = st.radio("Yön", ["AL", "SAT (yalnız kripto vadeli)"], horizontal=True, key="sn_yon")
        c1, c2 = st.columns(2)
        fiyat = c1.number_input(f"Fiyat ({para})", min_value=0.0, key="sn_fiyat", format="%g")
        if kod and c2.button("Güncel fiyatı getir", key="sn_getir"):
            try:
                st.session_state["sanal_on"] = {"kod": kod, "fiyat": float(anlik_fiyat(kod, ZAMAN))}; st.rerun()
            except Exception as ex:
                st.warning(f"Fiyat alınamadı: {ex}")
        c1, c2 = st.columns(2)
        stop = c1.number_input("Stop (isteğe bağlı)", min_value=0.0, key="sn_stop", format="%g")
        hedef = c2.number_input("Hedef (isteğe bağlı)", min_value=0.0, key="sn_hedef", format="%g")
        c1, c2 = st.columns(2)
        adet = c1.number_input("Adet", min_value=0.0, key="sn_adet", format="%g")
        kom = c2.number_input("Komisyon (binde)", min_value=0.0, value=st.session_state.get("sn_kom", 2.0), key="sn_kom", format="%g")
        if fiyat and stop:
            try:
                oneri = SN.pozisyon_boyutu(v["ozkaynak_tl"] / (kur if para == "USD" else 1), 0.01, fiyat, stop, 1 if yon == "AL" else -1,
                                           kom / 1000, 0.001, pz)
                st.caption(f"%1 risk kuralına göre önerilen adet: **{SN._yuvarla_asagi(oneri['adet'], SN.LOT.get(pz, 1)):g}** "
                           f"(pozisyon {br.ond(oneri['pozisyon'], 0)} {para}, portföyün %{oneri['pay'] * 100:.0f}'i)")
            except Exception:
                pass
        aciklama = st.text_input("Neden bu işlem? (zorunlu, günlüğe yazılır)", key="sn_not", placeholder="ör. BIST günlük fırsat, harmonik dönüş")
        # ---- işlem öncesi kontrol listesi (Aşama 10c)
        kl = None; esnet = False
        if kod and fiyat and adet:
            try: _rj = json_oku(f"rejim/{pz}.json", ZAMAN) if pz in ("bist", "abd") else None
            except Exception: _rj = None
            kl = SN.kontrol_listesi(d, v, kod, pz, 1 if yon == "AL" else -1, fiyat, stop or None, hedef or None, adet, kur, para,
                                    rejim=_rj, plan_giris=st.session_state.get("sn_plan"), neden=aciklama)
            _ik = {"ok": ("✓", "#22C55E"), "uyari": ("!", "#E8B84A"), "hata": ("✕", "#EF4444")}
            st.markdown(f'<div class="kl"><div class="kl-b"><b>İşlem öncesi kontrol listesi</b><span>puan {kl["puan"]}/100</span></div>' + "".join(
                f'<div class="kl-m"><i style="background:{_ik[m["durum"]][1]}">{_ik[m["durum"]][0]}</i><div><b>{m["ad"]}</b><span>{m["aciklama"]}</span></div></div>'
                for m in kl["maddeler"]) + "</div>", unsafe_allow_html=True)
            sert = [m for m in kl["maddeler"] if m["durum"] == "hata" and m["ad"] in ("Stop belirlendi", "Nedeni yazdım")]
            if kl["engel"] and not sert:
                esnet = st.checkbox("Kırmızı maddeleri okudum; kuralı bilerek esnetiyorum (günlüğe not düşülür)", key="sn_esnet")
        acilabilir = bool(kod and fiyat and adet and kl and (not kl["engel"] or esnet)
                          and not any(m["durum"] == "hata" and m["ad"] in ("Stop belirlendi", "Nedeni yazdım") for m in kl["maddeler"]))
        if st.button(":material/check: Sanal işlemi aç", type="primary", key="sn_ac", disabled=not acilabilir):
            try:
                SN.islem_ac(d, kod, pz, 1 if yon == "AL" else -1, adet, fiyat, kom / 1000, stop or None, hedef or None, para,
                            st.session_state.get("sn_kaynak", "elle"), aciklama + (" [kural esnetildi]" if esnet else ""), kontrol=kl)
                st.session_state.pop("sn_plan", None)
                _sanal_kaydet(); st.success("Sanal işlem açıldı."); st.rerun()
            except ValueError as ex:
                st.error(str(ex))
    # ---- açık pozisyonlar
    st.markdown(TS.bb(f"Açık pozisyonlar ({len(v['pozisyonlar'])})"), unsafe_allow_html=True)
    import logolar as LG
    for p in v["pozisyonlar"]:
        renk = "#22C55E" if (p["kz"] or 0) > 0 else "#EF4444" if (p["kz"] or 0) < 0 else "#E8B84A"
        lg = LG.logo_url(p["kod"], p["piyasa"]) if p["piyasa"] in ("bist", "abd", "kripto") else None
        st.markdown(
            f'<div class="hb" style="--v:{renk}"><div class="hb-u"><b>' + (f'<img src="{lg}" style="width:20px;height:20px;border-radius:5px;vertical-align:-4px;margin-right:7px">' if lg else "")
            + f'{p["kod"]} · {"AL" if p["yon"] == 1 else "SAT"}</b><span class="cip" style="color:{renk}">{br.yz(p["kz_oran"]) if p["kz_oran"] is not None else "–"}</span></div>'
            f'<div style="font-size:.82rem;color:#A1A1AA;margin-top:6px">{p["kalan"]:g} adet · giriş {TK.sayi(p["fiyat"])} · son {TK.sayi(p["son"]) if p["son"] else "–"} {p["para"]}'
            f' · K/Z {br.ond(p["kz"], 2) if p["kz"] is not None else "–"} {p["para"]}'
            + (f' · stop {TK.sayi(p["stop"])}' if p.get("stop") else "") + (f' · hedef {TK.sayi(p["hedef"])}' if p.get("hedef") else "")
            + (f'<br><b style="color:#E8B84A">⚠ {p["uyari"]}</b>' if p["uyari"] else "") + "</div></div>", unsafe_allow_html=True)
        with st.expander(f"Kapat · {TK.sayi(p['son']) if p['son'] else 'fiyat yok'} (işlem günlüğüyle)"):
            ka = st.number_input("Kapatılacak adet", min_value=0.0, max_value=float(p["kalan"]), value=float(p["kalan"]), key=f"sn_ka_{p['id']}", format="%g")
            c1, c2 = st.columns(2)
            seb = c1.selectbox("Neden kapatıyorsun?", SN.KAPANIS_SEBEP, key=f"sn_sb_{p['id']}")
            duy = c2.selectbox("Duygu durumun", SN.DUYGULAR, key=f"sn_dy_{p['id']}")
            uy = st.radio("Plana uydun mu?", ["Evet", "Hayır"], horizontal=True, key=f"sn_uy_{p['id']}")
            ders = st.text_input("Ders / not (isteğe bağlı)", key=f"sn_ds_{p['id']}", placeholder="ör. hedefe yakın sabırsızlıkla çıktım")
            c1, c2 = st.columns([3, 1])
            if c1.button("Kapat ve günlüğe yaz", type="primary", key=f"sn_kp_{p['id']}", disabled=not p["son"]):
                SN.islem_kapat(d, p["id"], p["son"], ka, sebep=seb)
                if ka >= p["kalan"] - 1e-12: SN.gunluk_ekle(d, p["id"], uy == "Evet", duy, ders, seb)
                _sanal_kaydet(); st.rerun()
            if c2.button("İptal", key=f"sn_ip_{p['id']}", help="Yanlış girilen işlemi geçersiz sayar; kayıt silinmez, geçmişte görünür."):
                SN.iptal(d, p["id"], "yanlış giriş"); _sanal_kaydet(); st.rerun()
    if not v["pozisyonlar"]: st.caption("Açık sanal pozisyon yok. Fırsat kartlarındaki \"Sanal işlem aç\" düğmesiyle ya da yukarıdan ekleyebilirsiniz.")
    # ---- geçmiş
    GN = SN.gunlukler(d)
    # ---- haftalık performans özeti (Aşama 10c)
    hz = SN.haftalik_ozet(d, kur)
    if hz["kapanan"] or hz["acilan"]:
        st.markdown(TS.bb("Bu haftanın özeti"), unsafe_allow_html=True)
        yz_ = lambda x: f"%{x * 100:.0f}" if x is not None else "–"
        hucre = [(hz["kapanan"], "kapanan işlem"), (yz_(hz["kazanma"]), "kazanma"),
                 (f"{hz['ort_R']:+.2f}R" if hz["ort_R"] is not None else "–", "ortalama R"), (br.ond(hz["kz_tl"], 0), "K/Z (TL)"),
                 (yz_(hz["plana_uyum"]), "plana uyum"),
                 (f"{hz['kontrol_puani']:.0f}" if hz["kontrol_puani"] is not None else hz["acilan"], "kontrol puanı" if hz["kontrol_puani"] is not None else "açılan işlem")]
        st.markdown('<div class="kl"><div class="kl-g">' + "".join(f"<div><b>{x}</b><span>{y}</span></div>" for x, y in hucre) + "</div>"
                    + "".join(f'<div class="kl-o">• {x}</div>' for x in hz["oneri"]) + "</div>", unsafe_allow_html=True)
        st.caption("Sanal defter yalnız bu cihazda tutulduğu için haftalık özet Telegram'a gönderilmez; burada görünür.")
    if v["kapananlar"]:
        bekleyen = [a for a in v["kapananlar"] if a["id"] not in GN]
        if bekleyen:
            with st.expander(f":material/edit_note: Değerlendirilmemiş {len(bekleyen)} işlem (işlem günlüğü)"):
                for a in bekleyen[-5:]:
                    st.markdown(f"**{a['kod']}** · {'AL' if a['yon'] == 1 else 'SAT'} · K/Z {br.ond(a['gerceklesen'], 2)} {a['para']}"
                                + (f" · {a['R']:+.2f}R" if a.get("R") is not None else ""))
                    c1, c2 = st.columns(2)
                    duy = c1.selectbox("Duygu", SN.DUYGULAR, key=f"sn_gd_{a['id']}")
                    uy = c2.radio("Plana uydun mu?", ["Evet", "Hayır"], horizontal=True, key=f"sn_gu_{a['id']}")
                    ders = st.text_input("Ders", key=f"sn_gt_{a['id']}")
                    if st.button("Günlüğe yaz", key=f"sn_gb_{a['id']}"):
                        SN.gunluk_ekle(d, a["id"], uy == "Evet", duy, ders, a["kapanis"][-1].get("sebep")); _sanal_kaydet(); st.rerun()
        st.markdown(TS.bb("Kapanan işlemler"), unsafe_allow_html=True)
        st.dataframe(pd.DataFrame([{"Kod": a["kod"], "Yön": "AL" if a["yon"] == 1 else "SAT", "Adet": a["adet"], "Giriş": a["fiyat"],
                                    "Çıkış": sum(k["fiyat"] * k["adet"] for k in a["kapanis"]) / a["adet"],
                                    "K/Z": a["gerceklesen"], "Para": a["para"], "R": a["R"],
                                    "Sebep": a["kapanis"][-1].get("sebep", ""), "Plan": {True: "uydu", False: "uymadı"}.get((GN.get(a["id"]) or {}).get("plana_uydum"), "–"),
                                    "Duygu": (GN.get(a["id"]) or {}).get("duygu") or "–", "Ders": (GN.get(a["id"]) or {}).get("ders") or "",
                                    "Kontrol": (a.get("kontrol") or {}).get("puan"),
                                    "Açılış": a["t"][:10], "Kapanış": a["kapanis"][-1]["t"][:10]} for a in v["kapananlar"]]),
                     hide_index=True, use_container_width=True,
                     column_config={"Giriş": st.column_config.NumberColumn(format="%.2f"), "Çıkış": st.column_config.NumberColumn(format="%.2f"),
                                    "K/Z": st.column_config.NumberColumn(format="%+.2f"), "R": st.column_config.NumberColumn(format="%+.2f")})
    with st.expander(":material/history: Tüm kayıtlar (denetim izi), yedek ve ayarlar"):
        st.caption("Kayıtlar silinmez; iptal edilen işlemler de burada görünür.")
        st.dataframe(pd.DataFrame([{"Zaman": o["t"].replace("T", " ")[:16], "Tür": {"ac": "açılış", "kapat": "kapanış", "iptal": "iptal", "not": "not"}[o["tip"]],
                                    "Kod": o.get("kod", ""), "Fiyat": o.get("fiyat"), "Adet": o.get("adet"), "Açıklama": o.get("aciklama") or o.get("sebep", ""),
                                    "Kimlik": o["id"], "Bağlı": o.get("ref", "")} for o in reversed(d["olaylar"])]), hide_index=True, use_container_width=True)
        st.download_button(":material/download: Yedeği indir (JSON)", json.dumps(d, ensure_ascii=False, indent=1), "katkay_sanal_defter.json",
                           "application/json", key="sn_yedek")
        yuk = st.file_uploader("Yedekten geri yükle", type=["json"], key="sn_yukle")
        if yuk is not None and st.button("Yedeği yükle (mevcut defterin yerine geçer)", key="sn_yukle_btn"):
            try:
                st.session_state["sanal"] = SN.dogrula(json.loads(yuk.getvalue().decode("utf-8"))); _sanal_kaydet(); st.success("Yedek yüklendi."); st.rerun()
            except Exception as ex:
                st.error(f"Yedek okunamadı: {ex}")
        st.markdown("**Disiplin ayarları**")
        _A = SN.ayarlar(d); c1, c2, c3 = st.columns(3)
        a1 = c1.number_input("Sigorta: tepeden düşüş %", 2.0, 50.0, _A["sigorta_dd"] * 100, 1.0, key="sn_a1", format="%g")
        a2 = c2.number_input("Sigorta: ardışık zarar", 2, 10, int(_A["sigorta_ardisik"]), key="sn_a2")
        a3 = c3.number_input("İşlem başına en çok risk %", 0.25, 10.0, _A["maks_risk"] * 100, 0.25, key="sn_a3", format="%g")
        if (a1 / 100, a2, a3 / 100) != (_A["sigorta_dd"], _A["sigorta_ardisik"], _A["maks_risk"]) and st.button("Ayarları kaydet", key="sn_a_btn"):
            d["ayar"] = {**(d.get("ayar") or {}), "sigorta_dd": a1 / 100, "sigorta_ardisik": int(a2), "maks_risk": a3 / 100}; _sanal_kaydet(); st.rerun()
        if not d["olaylar"]:
            b0 = st.number_input("Başlangıç bakiyesi (TL)", min_value=1000.0, value=float(d["baslangic"]), step=10000.0, key="sn_bas", format="%g")
            if b0 != d["baslangic"] and st.button("Bakiyeyi ayarla", key="sn_bas_btn"):
                d["baslangic"] = float(b0); _sanal_kaydet(); st.rerun()


def risk_hesaplayici(on=None, anahtar="rh"):
    """Pozisyon büyüklüğü: risk tutarı = portföy × risk %; adet = risk tutarı / (stop mesafesi + maliyetler)."""
    import sanal as SN
    on = on or {}
    c1, c2 = st.columns(2)
    pf = c1.number_input("Portföy değeri", min_value=0.0, value=float(on.get("portfoy", 100_000.0)), step=10_000.0, key=f"{anahtar}_pf", format="%g")
    rk = c2.number_input("İşlem başına risk (%)", min_value=0.1, max_value=10.0, value=float(on.get("risk", 1.0)), step=0.25, key=f"{anahtar}_rk", format="%g")
    yon = st.radio("Yön", ["AL", "SAT"], horizontal=True, key=f"{anahtar}_yon")
    c1, c2 = st.columns(2)
    gi = c1.number_input("Giriş", min_value=0.0, value=float(on.get("giris", 0.0)), key=f"{anahtar}_gi", format="%g")
    sto = c2.number_input("Stop", min_value=0.0, value=float(on.get("stop", 0.0)), key=f"{anahtar}_st", format="%g")
    if on.get("atr") and gi:
        st.caption(f"ATR {TK.sayi(on['atr'])} → 1,5 ATR stop: {TK.sayi(SN.atr_stop(gi, on['atr'], 1.5, 1 if yon == 'AL' else -1))} · "
                   f"2 ATR: {TK.sayi(SN.atr_stop(gi, on['atr'], 2, 1 if yon == 'AL' else -1))}")
    c1, c2, c3 = st.columns(3)
    kom = c1.number_input("Komisyon (binde)", min_value=0.0, value=2.0, key=f"{anahtar}_kom", format="%g")
    kay = c2.number_input("Kayma/spread (binde)", min_value=0.0, value=1.0, key=f"{anahtar}_kay", format="%g")
    pz = c3.selectbox("Piyasa", ["bist", "abd", "kripto", "emtia"], index=["bist", "abd", "kripto", "emtia"].index(on.get("piyasa", "bist")), key=f"{anahtar}_pz",
                      format_func=lambda x: {"bist": "BIST", "abd": "ABD", "kripto": "Kripto", "emtia": "Emtia"}[x])
    hed = st.text_input("Hedefler (virgülle, isteğe bağlı)", value=on.get("hedefler", ""), key=f"{anahtar}_hd", placeholder="ör. 330, 345")
    if not (pf and gi and sto): st.caption("Portföy, giriş ve stop girin."); return
    try:
        hl = [float(x.replace(",", ".")) for x in hed.replace(";", " ").replace(" ", ",").split(",") if x.strip()] if hed else []
    except ValueError:
        hl = []
    try:
        r = SN.pozisyon_boyutu(pf, rk / 100, gi, sto, 1 if yon == "AL" else -1, kom / 1000, kay / 1000, pz, hedefler=hl)
    except ValueError as ex:
        st.error(str(ex)); return
    c1, c2 = st.columns(2)
    kart(c1, "ALINACAK ADET", f"{r['adet']:g}", f"pozisyon {br.ond(r['pozisyon'], 0)} · portföyün %{r['pay'] * 100:.0f}'i")
    kart(c2, "RİSK", f"{br.ond(r['gercek_risk'], 0)}", f"portföyün %{r['gercek_risk_orani'] * 100:.2f}'i · stop mesafesi %{r['stop_mesafe'] * 100:.1f}", "#EF4444")
    if r["hedef"]:
        st.markdown("".join(f'<div class="hb" style="--v:#22C55E;padding:9px 12px;margin-bottom:6px"><div class="hb-u"><b>H{i + 1} · {TK.sayi(h["fiyat"])}</b>'
                            f'<span class="cip" style="color:#22C55E">{h["r"]:+.2f}R</span></div><div style="font-size:.8rem;color:#A1A1AA">'
                            f'tahmini kâr {br.ond(h["kazanc"], 0)} (maliyetler düşülmüş) · fiyat hareketi {br.yz(h["getiri"])}</div></div>'
                            for i, h in enumerate(r["hedef"])), unsafe_allow_html=True)
    for u in r["uyari"]: st.warning(u)
    st.caption(f"Birim başına toplam risk {TK.sayi(r['birim_risk'])} (stop mesafesi + alış/satış komisyonu + kayma). "
               "Hedef ve stoplar sonuç garantisi değildir; boşluklu açılışlarda kayıp stop mesafesini aşabilir.")


with portfoy_b:
    tab_pf, tab_pr, tab_sn, tab_rh = st.tabs([":material/pie_chart: Varlıklarım", ":material/insights: Performans",
                                              ":material/science: Sanal işlem", ":material/calculate: Risk hesaplayıcı"])
with takip_b:
    tab_w, tab_al = st.tabs([":material/bookmark: Favoriler", ":material/notifications_active: Alarmlar"])


import makro_tr as MT
import veri_kalite as VK
_MAKRO = json_oku("makro/tr_makro.json", dt.datetime.now().strftime("%Y%m%d%H"))
_ENF_TCMB = (_MAKRO or {}).get("tufe", {}).get("seri", [{}])[0].get("yillik") if _MAKRO else None
with takip_b:
  with st.expander(":material/tune: Ayarlar ve varsayımlar"):
      if st.button(":material/refresh: Verileri yenile (önbelleği temizle)", key="yenile"):
          st.cache_data.clear()
          for k_ in ("sonuc", "v_sonuc", "v_tablo", "tarama", "kars", "bebek", "bebek_derin", "tk_sonuc", "pf"):
              st.session_state.pop(k_, None)
          st.rerun()
      c1, c2 = st.columns(2)
      rf = c1.number_input("Risksiz faiz (TR 10Y)", value=0.366, step=0.01, format="%.4f")
      _enf_v = OTO.get("enflasyon") or (round(_ENF_TCMB / 100, 4) if _ENF_TCMB else 0.2977)
      enf = c2.number_input("Yıllık enflasyon" + (" (EVDS)" if "enflasyon" in OTO else " (TCMB)" if _ENF_TCMB else ""), value=float(_enf_v),
                            step=0.01, format="%.4f")
      erp = c1.number_input("Hisse risk primi", value=0.07, step=0.005, format="%.3f")
      g = c2.number_input("DCF uç büyüme", value=0.15, step=0.01, format="%.3f")
      st.caption("Enflasyon her sabah TCMB'nin sitesinden otomatik alınır (EVDS anahtarı varsa o öncelikli); diğerleri Kasım 2026 piyasa verilerine göre ayarlıdır.")
      yeni_k = st.text_input("TCMB EVDS API anahtarı (isteğe bağlı)", value="", type="password",
                             help="evds3.tcmb.gov.tr → Benim Sayfam → API anahtarı. Kalıcı olması için Streamlit Secrets'a EVDS_KEY olarak ekleyin.")
      if yeni_k:
          st.session_state["evds_key"] = yeni_k
with takip_b:
  with st.expander(":material/database: Veri kaynakları ve gecikmeler"):
      st.markdown("".join(
          f'<div class="hb" style="--v:#E8B84A"><div class="hb-u"><b>{alan}</b><span class="cip">{gec}</span></div>'
          f'<div style="font-size:.8rem;margin-top:6px;line-height:1.45">Birincil: {bir}<br>Yedek: {yed}' + (f'<br><span style="color:#A1A1AA">{not_}</span>' if not_ else "") + '</div></div>'
          for alan, bir, yed, gec, not_ in VK.KAYNAKLAR), unsafe_allow_html=True)
      st.caption("Kartlardaki etiketler: anlık (yeşil) · gecikmeli (altın, ~15 dk) · kapanış (gri, piyasa kapalı) · bayat (kırmızı, veri beklenenden eski).")
PRM = dict(rf=rf, enflasyon=enf, erp=erp, terminal_g=g)
GUN = dt.date.today().isoformat()
_s = dt.datetime.now()
ZAMAN = _s.strftime("%Y%m%d%H") + str(_s.minute // 15)   # fiyatlı analizler en fazla 15 dk önbellekte kalır
SAAT2 = _s.strftime("%Y%m%d") + str(_s.hour // 2)        # taramalar en fazla 2 saat
import streamlit.components.v1 as _bil
try:
    _pv_ust = piyasa_verisi(ZAMAN)
except Exception:
    _pv_ust = None
# Sanal işlem defteri: yalnızca bu cihazın tarayıcı deposunda (localStorage) tutulur; ilk açılışta gizli kutuya aktarılır
with st.container(key="kk_gizli2"):
    st.text_input("sanal", key="kk_sanal", label_visibility="collapsed")
if not st.session_state.get("sanal_yuklendi"):
    _sv = st.session_state.get("kk_sanal") or ""
    if _sv:
        import sanal as _SN
        try:
            st.session_state["sanal"] = _SN.dogrula(json.loads(_sv)) if _sv != "BOS" else _SN.bos_defter()
        except Exception:
            st.session_state["sanal"] = _SN.bos_defter()
        st.session_state["sanal_yuklendi"] = True


# Ana sayfadaki satır düğmeleri (Analiz / Seviye) bu gizli kutuya "KOD|TÜR|BÖLÜM|zaman" yazar (uygulama_stil.CANLI_JS → kkIstek)
# Aşama 15: PWA'dan gelen derin bağlantı (?kk=KOD|Tür|bölüm|) → aynı gizli istek yolu; parametre bir kez okunup silinir
_kk_qp = st.query_params.get("kk", "")
if _kk_qp and st.session_state.get("_kk_qp_ok") != _kk_qp:   # her yeni derin bağlantı bir kez işlenir
    st.session_state["_kk_qp_ok"] = _kk_qp
    _q = (_kk_qp.split("|") + ["", "", ""])[:3]
    st.session_state["kk_istek"] = f"{_q[0].strip().upper()[:20]}|{_q[1]}|{_q[2]}|{dt.datetime.now().timestamp():.0f}"
    if _q[2] != "rapor": st.session_state["_kk_git"] = True
    st.query_params.pop("kk", None)
with st.container(key="kk_gizli"):
    st.text_input("istek", key="kk_istek", label_visibility="collapsed")
_ist = st.session_state.get("kk_istek") or ""
if _ist and _ist != st.session_state.get("_kk_son"):
    st.session_state["_kk_son"] = _ist
    _p = (_ist.split("|") + ["", "", ""])[:3]
    if _p[0] and _p[2] == "rapor":      # Analiz düğmesi → Keşfet › Hisse (araştırma raporu)
        _rt = {"Hisse": "BIST", "ABD": "ABD", "Kripto": "Kripto", "Emtia": "Emtia"}.get(_p[1], "BIST")
        st.session_state["r_tur"] = _rt
        st.session_state["_kk_rapor"] = (_p[0], _rt)
    elif _p[0] and _p[2] == "harita":   # Harita düğmesi → yalnız grafik (Keşfet › Grafik), analiz yapılmaz
        st.session_state["gr_kod"] = _p[0]; st.session_state["gr_tur"] = _p[1] or None
    elif _p[0]:                         # Seviye düğmesi ve arama → Keşfet › Teknik
        st.session_state["tk_tur"] = _p[1] if _p[1] in ("Hisse", "ABD", "Emtia", "Kripto") else "Hisse"
        st.session_state["_kk_analiz"] = (_p[0], _p[2])
with _ust_yer.container():
    try:   # tetiklenmiş bildirim (iğne / önemli alarm): referanstaki gibi en üstte; yoksa hiç görünmez
        _uy = akilli_uyari()
        if _uy: st.markdown(_uy, unsafe_allow_html=True)
    except Exception:
        pass
    try: _hb_ust = json_oku("haber/son.json", ZAMAN) or []
    except Exception: _hb_ust = []
    _bil.html(TS.ust_kompakt_sayfa(_pv_ust, _hb_ust), height=160)




EVREN, HARZ, EVREN_NOT = evren_cek(GUN, br.SURUM)
try:
    bv.guncelle({r["Kod"]: r.get("Ad") for _, r in EVREN.iterrows()})
except Exception:
    pass






























# ================= RAPOR =================


with tab_r:
    r_tur = st.radio("Piyasa", ["BIST", "ABD", "Kripto", "Emtia"], horizontal=True, key="r_tur")
    if st.session_state.get("_kk_rapor"):
        _rk, _rt = st.session_state.pop("_kk_rapor")
        try:
            with st.status(f"{_rk} araştırma raporu hazırlanıyor… (30–60 sn)") as s_:
                if _rt in ("Kripto", "Emtia"):
                    st.session_state.rv_sonuc = varlik_analiz(_rk, tuple(PRM.items()), ZAMAN, br.SURUM)
                else:
                    st.session_state.sonuc = analiz(_rk, "", tuple(PRM.items()), ZAMAN, br.SURUM)
                s_.update(label="Hazır ✓", state="complete", expanded=False)
            _bil.html("<script>setTimeout(function(){try{window.parent.kkSekmeGit && window.parent.kkSekmeGit('Hisse','.vb')}catch(e){}},600)</script>", height=0)
        except Exception as e:
            st.error(f"{_rk} raporu hazırlanamadı: {e}")
    if r_tur in ("Kripto", "Emtia"):
        if r_tur == "Kripto":
            r_vk = kripto_sec("r_k"); r_vs = r_vk
        else:
            r_vs = st.selectbox("Emtia", [f"{k} — {v[1]}" for k, v in V.VARLIKLAR.items() if v[2] == "emtia"], index=None,
                                placeholder="Örn. Altın, Brent, Gümüş", key="r_vsec")
            r_vk = r_vs.split(" — ")[0] if r_vs else ""
        if st.button(":material/description: Rapor Oluştur", type="primary", disabled=not r_vk, key="r_vbtn"):
            try:
                with st.status(f"{r_vs} analiz ediliyor…") as s_:
                    st.session_state.rv_sonuc = varlik_analiz(r_vk, tuple(PRM.items()), ZAMAN, br.SURUM)
                    s_.update(label="Hazır ✓", state="complete", expanded=False)
            except Exception as e:
                st.error(f"Analiz yapılamadı: {e}")
        if "rv_sonuc" in st.session_state: varlik_goster(st.session_state.rv_sonuc, "rv")
    else:
        kod = hisse_sec("Hisse", "r_kod") if r_tur == "BIST" else abd_sec("r_abd", endeks=False)
        if r_tur != "BIST": st.caption("Endeksler (S&P 500, Nasdaq, Dow Jones, VIX) şirket olmadığı için bilanço raporu çıkmaz; onlar için **Teknik** sekmesini kullanın.")
        with st.expander("Emsal hisseler (isteğe bağlı)"):
            emsal = st.text_input("Virgülle ayırın; boş bırakılırsa sektör grubu otomatik seçilir", "", key="r_emsal")
        if st.button(":material/description: Rapor Oluştur", type="primary", disabled=not kod, key="r_btn"):
            try:
                with st.status(f"{kod} analiz ediliyor… (30–60 sn)") as s:
                    st.session_state.sonuc = analiz(kod, emsal, tuple(PRM.items()), ZAMAN, br.SURUM)
                    s.update(label="Rapor hazır ✓", state="complete", expanded=False)
            except Exception as e:
                st.error(f"Rapor oluşturulamadı: {e}\n\nKodu kontrol edin veya biraz sonra tekrar deneyin.")

        if "sonuc" in st.session_state:
            r = st.session_state.sonuc; o = r["ozet"]
            st.markdown(baslik_seridi(o["Kod"], o["Şirket"], "abd" if str(o["Kod"]).endswith(".US") else "bist"), unsafe_allow_html=True)
            st.caption("📚 Finansal veri kaynağı: " + (r.get("kaynak") or "Yahoo Finance"))
            st.caption(f"🕒 Fiyat zamanı: {r.get('fiyat_zamani')} (Yahoo, ~15 dk gecikmeli) · Rapor üretimi: {r.get('uretim')}")
            if r.get("veri_eski"): st.warning("Veri uyarısı: " + r["veri_eski"])
            if r.get("kaynak_hata"): st.caption("⚠️ " + r["kaynak_hata"])
            if r.get("kur_notu"): st.caption("ⓘ " + r["kur_notu"])
            c1, c2 = st.columns(2)
            kart(c1, "SON FİYAT", f"{br.tl(o['Fiyat'])} {r.get('pb', 'TL')}", f"F/K {br.kat(o['F/K'])} · PD/DD {br.kat(o['PD/DD'])}")
            kart(c2, "ADİL DEĞER", f"{br.tl(o['Adil değer'])} {r.get('pb', 'TL')}" if o["Adil değer"] else "–",
                 f"Güven: {r['guven']}" + (" · sınırlandı" if r.get("sinirlandi") else ""), "#E8B84A")
            c1, c2 = st.columns(2)
            kart(c1, "POTANSİYEL", br.yz(o["Potansiyel"]), o["Görüş"], renk_pot(o["Potansiyel"]))
            kart(c2, "SAĞLIK SKORU", f"{br.ond(o['Sağlık skoru'], 2)}/5" if o["Sağlık skoru"] else "–", r["skor_etiket"],
                 renk_skor(o["Sağlık skoru"]))
            st.download_button(":material/download: PDF Raporu İndir", data=r["pdf"], file_name=r["dosya"], mime="application/pdf", type="primary")
            v = r.get("veri") or {}
            if v:
                st.caption(f"Veri kalitesi {v.get('puan')}/100 · son finansal dönem "
                           f"{v['son_donem']:%d.%m.%Y}" if v.get("son_donem") is not None else f"Veri kalitesi {v.get('puan')}/100")
            a1, a4, a5, a2, a3 = st.tabs(["Özet", "Para Akışı", "Haberler", "Grafikler", "Değerleme"])
            with a5:
                hb = r.get("haber") or {}
                if hb.get("liste"):
                    st.markdown(f"**Genel ton: {hb['ozet']}** · son 30 gün")
                    for x in hb["liste"]:
                        isaret = "🟢" if x["ton"] > 0 else "🔴" if x["ton"] < 0 else "⚪"
                        tarih = f"{x['tarih']:%d.%m}" if x.get("tarih") else ""
                        st.markdown(f"{isaret} [{x['baslik']}]({x['link']})  \n<small>{tarih} · {x['kaynak']}</small>", unsafe_allow_html=True)
                    st.caption("Ton, başlıktaki kelimelere dayalı basit bir sınıflandırmadır.")
                else:
                    st.info("Son 30 günde haber bulunamadı." + (f" ({hb.get('hata')})" if hb.get("hata") else ""))
            with a4:
                if r.get("akis_ozet"):
                    kart(st, "PARA AKIŞI GÖRÜNÜMÜ", r["akis_ozet"],
                         f"Yabancı payı %{br.ond(r['yabanci'], 2)}" if r.get("yabanci") is not None else "",
                         "#1E8E5A" if "GİRİŞ" in r["akis_ozet"] else "#C0392B" if "ÇIKIŞ" in r["akis_ozet"] else "#D9A21B")
                for x in r.get("akis_yorum") or []:
                    st.markdown("- " + x.replace("<b>", "**").replace("</b>", "**"))
                if "akis" in r["grafik"]:
                    st.image(r["grafik"]["akis"], use_container_width=True)
                st.caption("Takas ve aracı kurum dağılımı lisanslı veri olduğundan kullanılmaz; analiz fiyat-hacim verisi ve "
                           "kamuya açık yabancı payına dayanır.")
            with a1:
                sv = r.get("seviye") or {}; u = r.get("usd") or {}
                c1, c2 = st.columns(2)
                if sv.get("destek"): kart(c1, "EN YAKIN DESTEK", f"{br.tl(sv['destek'][0][0])} {r.get('pb', 'TL')}", br.yz(sv["destek"][0][0] / o["Fiyat"] - 1), "#1E8E5A")
                if sv.get("direnc"): kart(c2, "EN YAKIN DİRENÇ", f"{br.tl(sv['direnc'][0][0])} {r.get('pb', 'TL')}", br.yz(sv["direnc"][0][0] / o["Fiyat"] - 1), "#C0392B")
                if u.get("r"):
                    c1, c2 = st.columns(2)
                    kart(c1, "DOLAR FİYAT", f"${br.ond(u['fiyat_usd'], 2)}", f"Kur {br.ond(u['kur'], 2)}", "#E8B84A")
                    kart(c2, "1Y GETİRİ ($)", br.yz(u["r"].get("1Y")), f"TL reel: {br.yz(br.reel(o['1Y getiri']))}",
                         "#1E8E5A" if (u["r"].get("1Y") or 0) > 0 else "#C0392B")
                if r.get("baslik"):
                    ozet_goster(r["baslik"], r["gorus"], r["ozet_kisa"], r["ozet_tam"], r["tez"], r["katalizor"], r["risk"], r.get("senaryo"))
                    ekip_goster(r.get("ekip"), "hs")
                if r.get("teknik"):
                    cols = st.columns(3)
                    for c_, tf in zip(cols, ("G", "H", "A")):
                        if tf in r["teknik"]:
                            e_, p_ = r["teknik"][tf]
                            kart(c_, f"TEKNİK · {TK.TF_AD[tf].upper()}", e_, f"Puan {p_:.0f}/100", ETK_RENK.get(e_))
                if r.get("tek"):
                    st.markdown("**Temel göstergeler karnesi**")
                    for soru, cevap, durum in r["tek"]:
                        st.markdown(f"{DURUM_EMOJI.get(durum, '⚪')} **{soru}**  \n{cevap}")
                ileri_goster(r.get("ileri"))
                with st.expander(":material/receipt_long: Başlıklar itibarıyla değerlendirme", expanded=False):
                    for bas, metin in r.get("genel") or []:
                        st.markdown(f"**{bas}.** {metin}")
                if r["guclu"]: st.markdown("**Analist notları – olumlu**\n" + "\n".join(f"- 🟢 {x}" for x in r["guclu"]))
                if r["zayif"]: st.markdown("**Analist notları – dikkat**\n" + "\n".join(f"- 🔴 {x}" for x in r["zayif"]))
            with a2:
                gr = r["grafik"]
                for ad_ in ("saglik", "fiyat", "goreli", "finansal"):
                    if ad_ in gr: st.image(gr[ad_], use_container_width=True)
            with a3:
                if "degerleme" in r["grafik"]: st.image(r["grafik"]["degerleme"], use_container_width=True)
                dfv = pd.DataFrame(r["yontemler"])
                if not dfv.empty:
                    st.dataframe(dfv, hide_index=True, use_container_width=True,
                                 column_config={"Değer": st.column_config.NumberColumn(format="%.2f"),
                                                "Ağırlık": st.column_config.NumberColumn(format="%.2f")})

# ================= TEKNİK ANALİZ =================
REPO = "erhankatkay-glitch/bist-rapor"




# ================= GRAFİK (yalnız grafik; analiz yapılmaz) =================
@st.cache_data(ttl=300, show_spinner=False, max_entries=40)
def grafik_verisi(kod, tf, zaman):
    """Mum verisi: 1S/4S saatlik kaynaktan, G/H/A günlük kaynaktan. [(t, o, h, l, c, v)]"""
    if tf in ("1S", "4S"):
        _, tur = TK.yahoo_sembol(kod)
        tur = "kripto" if TK._kripto(kod) else tur
        h = TK.saatlik_veri(kod, tur)
        if tf == "4S": h = TK.yeniden_ornekle(h, "4S", {"endeks": "hisse"}.get(tur, tur))
        h = h.iloc[-1500:]
    else:
        h, tur = TK.gunluk_veri(kod)
        if tf != "G": h = TK.yeniden_ornekle(h, tf, tur)
        h = h.iloc[-{"G": 1500, "H": 700, "A": 400}[tf]:]
    gun = tf not in ("1S", "4S")
    out = []
    h = h[~h.index.duplicated(keep="last")].sort_index()
    for t, r in h.iterrows():
        t = pd.Timestamp(t)
        if t.tzinfo is not None: t = t.tz_localize(None)
        z = t.strftime("%Y-%m-%d") if gun else int((t - pd.Timestamp("1970-01-01")).total_seconds())   # yerel saat, grafikte olduğu gibi görünür
        if gun and out and out[-1][0] == z: out.pop()
        out.append([z, float(r["Open"]), float(r["High"]), float(r["Low"]), float(r["Close"]), float(r.get("Volume") or 0)])
    return out


def grafik_html(veri, baslik, yuksek=520):
    import json as _j
    return f"""<div id="kk-gr" style="width:100%;height:{yuksek}px;position:relative;background:#0B0B0C;border-radius:12px;overflow:hidden"></div>
<div id="kk-lej" style="position:absolute;top:8px;left:12px;z-index:5;font:600 12px system-ui;color:#E4E4E7;pointer-events:none"></div>
<script src="https://cdn.jsdelivr.net/npm/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"></script>
<script>
const V={_j.dumps(veri)}, BAS={_j.dumps(baslik).replace("<", "\\u003c").replace(">", "\\u003e")}, el=document.getElementById("kk-gr");
const esc=t=>String(t).replace(/[&<>"]/g,c=>({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}})[c]);
const ch=LightweightCharts.createChart(el,{{width:el.clientWidth,height:{yuksek},layout:{{background:{{color:"#0B0B0C"}},textColor:"#A1A1AA",fontSize:11}},
  grid:{{vertLines:{{color:"#1C1C1F"}},horzLines:{{color:"#1C1C1F"}}}},rightPriceScale:{{borderColor:"#27272A"}},
  timeScale:{{borderColor:"#27272A",timeVisible:typeof V[0][0]==="number",rightOffset:6}},crosshair:{{mode:0}},localization:{{locale:"tr-TR"}}}});
const m=ch.addCandlestickSeries({{upColor:"#22C55E",downColor:"#EF4444",wickUpColor:"#22C55E",wickDownColor:"#EF4444",borderVisible:false}});
m.setData(V.map(x=>({{time:x[0],open:x[1],high:x[2],low:x[3],close:x[4]}})));
const hv=ch.addHistogramSeries({{priceScaleId:"hc",priceFormat:{{type:"volume"}}}});
ch.priceScale("hc").applyOptions({{scaleMargins:{{top:.82,bottom:0}}}});
hv.setData(V.map(x=>({{time:x[0],value:x[5],color:x[4]>=x[1]?"rgba(34,197,94,.35)":"rgba(239,68,68,.35)"}})));
function ema(n){{const k=2/(n+1);let e=null;return V.map(x=>{{e=e==null?x[4]:x[4]*k+e*(1-k);return {{time:x[0],value:e}};}});}}
[[20,"#E8B84A"],[50,"#60A5FA"],[200,"#C084FC"]].forEach(([n,c])=>{{if(V.length>n) ch.addLineSeries({{color:c,lineWidth:1,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false}}).setData(ema(n));}});
const lej=document.getElementById("kk-lej"), son=V[V.length-1], fm=v=>v.toLocaleString("tr-TR",{{maximumFractionDigits:v<1?5:2}});
const yaz=x=>{{const d=x[4]/x[1]-1; lej.innerHTML=`${{esc(BAS)}} · A ${{fm(x[1])}} Y ${{fm(x[2])}} D ${{fm(x[3])}} K <b style="color:${{x[4]>=x[1]?"#4ADE80":"#F87171"}}">${{fm(x[4])}}</b><br><span style="color:#E8B84A">EMA20</span> <span style="color:#60A5FA">EMA50</span> <span style="color:#C084FC">EMA200</span>`;}};
yaz(son);
ch.subscribeCrosshairMove(p=>{{const i=p&&p.time!=null?V.findIndex(x=>x[0]===p.time):-1; yaz(i>=0?V[i]:son);}});
ch.timeScale().setVisibleLogicalRange({{from:Math.max(0,V.length-120),to:V.length+6}});
new ResizeObserver(()=>ch.applyOptions({{width:el.clientWidth}})).observe(el);
</script>"""


with tab_g:
    _hiz = [("XU100", "BIST 100"), ("XU030", "BIST 30"), ("XU100USD", "BIST 100 $"), ("GRAMALTIN", "Gram altın"), ("ALTIN", "Ons altın"),
            ("BTCUSDT", "BTC"), ("ETHUSDT", "ETH"), ("SP500", "S&P 500"), ("NDX", "Nasdaq")]
    if "gr_kod" not in st.session_state: st.session_state["gr_kod"] = "XU100"
    _hiz_ad = dict(_hiz)
    def _gr_sec():
        k_ = st.session_state.get("gr_hiz")
        if k_: st.session_state["gr_kod"] = k_; st.session_state["gr_tur"] = None
    if hasattr(st, "pills"):   # telefonda tek satır, yana kayan kısayollar (sütunlar telefonda alt alta diziliyordu)
        st.pills("Kısayol", [k for k, _ in _hiz], format_func=lambda k: _hiz_ad[k], key="gr_hiz", on_change=_gr_sec, label_visibility="collapsed")
    else:
        st.selectbox("Kısayol", [k for k, _ in _hiz], format_func=lambda k: _hiz_ad[k], index=None, key="gr_hiz", on_change=_gr_sec,
                     placeholder="Kısayol: BIST 100, altın, BTC…", label_visibility="collapsed")
    c1_, c2_ = st.columns([3, 2])
    gr_kod = c1_.text_input("Sembol", key="gr_kod", placeholder="XU100, THYAO, BTC/USDT, NVDA.US, GRAMALTIN…",
                            on_change=lambda: st.session_state.update(gr_tur=None)).strip().upper()
    import re as _re_g
    gr_kod = _re_g.sub(r"[^A-Z0-9./&_^=\-ÇĞİÖŞÜ]", "", gr_kod)[:24]   # yalnız sembol karakterleri (bağlantıdan gelen kod da)
    gr_mod = c2_.radio("Görünüm", ["FiboAyna grafiği", "Basit grafik"], horizontal=True, key="gr_mod", label_visibility="collapsed")
    if gr_kod:
        import urllib.parse as _up
        _tur = st.session_state.get("gr_tur") or ("ABD" if gr_kod.endswith(".US") else "Kripto" if "/" in gr_kod or gr_kod.endswith(("USDT", "TRY")) else "Hisse")
        _pk = gr_kod if not (_tur == "ABD" and "." not in gr_kod and gr_kod not in ("SP500", "NDX", "DOW", "RUT", "VIX")) else gr_kod + ".US"
        if gr_mod == "FiboAyna grafiği":
            # telefondaki uygulamanın grafik sayfası birebir (TradingView tarzı, FiboAyna çizimi, HO tablosu, göstergeler)
            _bil.iframe(f"{PWA_URL}?gomulu=1#g/{_up.quote(_pk, safe='')}", height=900, scrolling=True)
            st.caption("Telefondaki uygulamanın grafiğiyle aynıdır: FiboAyna çizimi, VIDYA, Boğa Çizgisi, HO tablosu ve alt paneller. "
                       "Göstergeleri grafiğin üstündeki listeden açıp kapatabilirsiniz. BIST verisi ~15 dk gecikmelidir. Yatırım tavsiyesi değildir.")
        else:
            gr_tf = st.selectbox("Periyot", ["Günlük", "4 saat", "1 saat", "Haftalık", "Aylık"], key="gr_tf")
            tf_ = {"Günlük": "G", "4 saat": "4S", "1 saat": "1S", "Haftalık": "H", "Aylık": "A"}[gr_tf]
            try:
                with st.spinner(f"{gr_kod} grafiği yükleniyor…"):
                    v_ = grafik_verisi(gr_kod.replace("USDT", "/USDT") if gr_kod.endswith("USDT") and "/" not in gr_kod else gr_kod, tf_, ZAMAN)
                if not v_: raise ValueError("veri yok")
                _bil.html(grafik_html(v_, f"{gr_kod} · {gr_tf}"), height=530)
                st.caption("Basit mum grafiği (EMA 20/50/200, hacim). FiboAyna çizimi için 'FiboAyna grafiği'. Yatırım tavsiyesi değildir.")
            except Exception as e_:
                st.warning(f"{gr_kod} grafiği alınamadı ({str(e_)[:80]}). Kodu kontrol edin: BIST için THYAO, ABD için NVDA.US, kripto için BTC/USDT.")
        def _gr_analiz(k_, t_):
            st.session_state["kk_istek"] = f"{k_}|{t_}||{dt.datetime.now().timestamp():.0f}"; st.session_state["_kk_git"] = True
        st.button(":material/insights: Bu varlığın ayrıntılı teknik analizi", key="gr_analiz", on_click=_gr_analiz,
                  args=(gr_kod, {"Grafik": "Hisse"}.get(_tur, _tur)), use_container_width=True)

with tab_x:
    st.caption("Günlük, haftalık ve aylık kapanışlara göre 30'a yakın gösterge, mum formasyonları, grafik formasyonları "
               "(ikili tepe/dip, OBO/TOBO, üçgen, kama, bayrak, kanal), price action, Fibonacci, pivot ve uyumsuzluk analizi.")
    tk_tur = st.radio("Varlık türü", ["Hisse", "ABD", "Emtia", "Kripto"], horizontal=True, key="tk_tur")
    if tk_tur == "Hisse":
        tk_kod = hisse_sec("Hisse (endeks için XU100 yazabilirsiniz)", "tk_kod")
    elif tk_tur == "ABD":
        tk_kod = abd_sec("tk_abd")
    elif tk_tur == "Kripto":
        tk_kod = kripto_sec("tk_k")
    else:
        tk_s = st.selectbox("Emtia", [f"{k} — {v[1]}" for k, v in V.VARLIKLAR.items() if v[2] == "emtia"], index=None, key="tk_v",
                            placeholder="Seçin")
        tk_kod = tk_s.split(" — ")[0] if tk_s else ""
    st.checkbox("Kısa vade dahil (1 saatlik ve 4 saatlik grafikler)", key="tk_kisa")
    if st.session_state.get("_kk_analiz"):
        _kk, _bo = st.session_state.pop("_kk_analiz")
        try:
            with st.status(f"{_kk} teknik analizi yapılıyor… (15–40 sn)") as s_:
                st.session_state.tk_sonuc = teknik_analiz(_kk, ZAMAN, br.SURUM, False)
                s_.update(label="Hazır ✓", state="complete", expanded=False)
        except Exception as e:
            st.error(f"Teknik analiz yapılamadı: {e}")
    if st.button(":material/candlestick_chart: Teknik analiz yap", type="primary", disabled=not tk_kod, key="tk_btn"):
        try:
            with st.status(f"{tk_kod} teknik analizi yapılıyor… (15–40 sn)") as s_:
                st.session_state.tk_sonuc = teknik_analiz(tk_kod, ZAMAN, br.SURUM, st.session_state.get("tk_kisa", False))
                s_.update(label="Hazır ✓", state="complete", expanded=False)
        except Exception as e:
            st.error(f"Teknik analiz yapılamadı: {e}")
    if "tk_sonuc" in st.session_state:
        r = st.session_state.tk_sonuc
        _pz = {"Hisse": "bist", "ABD": "abd", "Kripto": "kripto", "Emtia": "emtia"}.get(st.session_state.get("tk_tur"), "bist")
        try:
            st.markdown(varlik_baslik(r, _pz), unsafe_allow_html=True)
            kart(st, "GENEL TEKNİK GÖRÜNÜM", r["etiket"], f"Puan {r['puan']:.0f}/100 (günlük %30, haftalık %40, aylık %30)", ETK_RENK.get(r["etiket"]))
            st.markdown(seviye_karti(r), unsafe_allow_html=True)
            st.markdown(katkay_notu(r), unsafe_allow_html=True)
        except Exception as ex:
            st.markdown(f"### {r['ad']} ({r['kod']})"); st.caption(f"Görünüm kartı çizilemedi: {ex}")
        ekip_goster(r.get("ekip"), "tk")
        if r["tf"].get("1S") or r["tf"].get("4S"):
            cols = st.columns(2)
            for c_, tf in zip(cols, ("1S", "4S")):
                x = r["tf"].get(tf)
                if x: kart(c_, TK.TF_AD[tf].upper(), x["etiket"], f"{x['puan']:.0f} · Al {x['sayim']['AL']} / Sat {x['sayim']['SAT']}", ETK_RENK.get(x["etiket"]))
        st.download_button(":material/download: Teknik PDF raporu", data=r["pdf"], file_name=r["dosya"], mime="application/pdf", type="primary", key="tk_dl")
        ileri_goster(r.get("ileri"))
        with st.expander(":material/calculate: Pozisyon büyüklüğü hesapla (risk yönetimi)"):
            _g = r["tf"].get("G") or {}
            _ds = [v_ for v_, _ in (_g.get("destek") or []) if r.get("fiyat") and v_ < r["fiyat"]]
            _tur_pz = {"Hisse": "bist", "ABD": "abd", "Kripto": "kripto", "Emtia": "emtia"}.get(st.session_state.get("tk_tur"), "bist")
            risk_hesaplayici({"giris": r.get("fiyat") or 0.0, "stop": float(_ds[0]) if _ds else 0.0, "atr": _g.get("atr"), "piyasa": _tur_pz,
                              "hedefler": ", ".join(f"{v_:.2f}" for v_, _ in (_g.get("direnc") or [])[:2])}, f"tkrh_{r['kod']}")
        sira = [t for t in ("1S", "4S", "G", "H", "A") if t in r["tf"]]
        sek = st.tabs([TK.TF_AD[t] for t in sira])
        for sk, tf in zip(sek, sira):
            with sk:
                x = r["tf"][tf]
                _ha = st.radio("Mum tipi", ["Normal mum", "Heikin Ashi"], horizontal=True, key=f"tk_ha_{tf}", label_visibility="collapsed")
                _gr = (r.get("graf_ha") or {}).get(tf) if _ha == "Heikin Ashi" else r["graf"].get(tf)
                if _gr: st.image(_gr, use_container_width=True)
                if _ha == "Heikin Ashi": st.caption("Heikin Ashi mumları trendi yumuşatır; gösterilen fiyatlar ortalamadır. Seviyeler gerçek fiyattır.")
                st.markdown(f"**Ortalamalar:** {x['ma']} · **Osilatörler:** {x['osc']} · **Yapı:** {x['yapi']}")
                smc = []
                for b in x.get("bloklar", [])[:3]:
                    smc.append(f'<span class="cip" style="border-color:{"#22C55E" if b["yon"] > 0 else "#EF4444"}66">{b["ad"]} · {TK.sayi(b["alt"])}–{TK.sayi(b["ust"])} · {b["durum"]}</span>')
                for f in x.get("harm", [])[:2]:
                    smc.append(f'<span class="cip" style="border-color:#E8B84A88">{f["ad"]} · {f["durum"]} · PRZ {TK.sayi(f["bolge"][0])}–{TK.sayi(f["bolge"][1])}</span>')
                for ad_l, tip_l, v_l in x.get("likidite", [])[:2]:
                    smc.append(f'<span class="cip">{ad_l} · {TK.sayi(v_l)}</span>')
                if x.get("bolge"): smc.append(f'<span class="cip">Bölge: {x["bolge"]["bolge"]} (%{x["bolge"]["oran"] * 100:.0f})</span>')
                if smc:
                    st.markdown(TS.bb("Akıllı para (SMC) ve harmonik"), unsafe_allow_html=True)
                    st.markdown('<div class="cipler" style="display:flex;flex-wrap:wrap;gap:6px">' + "".join(smc) + "</div>", unsafe_allow_html=True)
                d_ = " · ".join(TK.sayi(v) for v, _ in x["destek"][:3]) or "–"; r_ = " · ".join(TK.sayi(v) for v, _ in x["direnc"][:3]) or "–"
                st.markdown(f"🟢 **Destek:** {d_}  \n🔴 **Direnç:** {r_}  \n⚖️ **Pivot:** P {TK.sayi(x['pivot']['P'])} · R1 {TK.sayi(x['pivot']['R1'])} · S1 {TK.sayi(x['pivot']['S1'])}")
                if x["sinyal"]: st.markdown(TS.bb("Sinyaller"), unsafe_allow_html=True)
                st.markdown("".join(
                    f'<div class="hb" style="--v:{"#22C55E" if y_ > 0 else "#EF4444" if y_ < 0 else "#E8B84A"};padding:9px 12px;margin-bottom:7px">'
                    f'<div class="hb-b" style="margin:0 0 3px">{ad_}</div><div style="font-size:.8rem;color:#A1A1AA">{ac}</div></div>'
                    for ad_, y_, ac in x["sinyal"]), unsafe_allow_html=True)
                if not x["sinyal"]: st.caption("Bu zaman diliminde belirgin bir formasyon veya sinyal yok.")

    st.divider()
    st.markdown(TS.bb("Kapanış bültenleri"), unsafe_allow_html=True)
    st.caption("Otomatik üretilir: BIST 19:07, emtia 02:07, kripto (USDT ve TL pariteleri) 04:07 TSİ — kapanıştan yaklaşık 1 saat sonra. Tüm BIST hisseleri ile Binance ve OKX'teki tüm coinler taranır.")
    b_p = st.radio("Bülten", ["BIST", "ABD", "Kripto USDT", "Kripto TL", "Emtia"], horizontal=True, key="bul_p")
    try:
        B = bulten_oku({"BIST": "bist", "ABD": "abd", "Kripto USDT": "kripto", "Kripto TL": "kripto_tl", "Emtia": "emtia"}[b_p], ZAMAN)
    except Exception as e:
        B = None; st.caption(f"Bülten okunamadı: {e}")
    if not B:
        st.info("Bu piyasa için henüz bülten yok. İlk bülten bir sonraki kapanıştan sonra burada görünecek.")
    else:
        mt = B["meta"]
        st.markdown(f"**{mt['baslik']}** · kapanış {mt['kapanis']} · üretim {mt['uretim']} · {mt['adet']} varlık")
        if mt.get("endeks"): st.caption(f"{mt['endeks']['ad']}: {mt['endeks']['etiket']} ({mt['endeks']['puan']:.0f}/100)")
        if B.get("kart"): st.image(B["kart"], use_container_width=True)
        st.download_button(":material/download: Bülten PDF", data=B["pdf"], file_name=f"{mt['piyasa']}_bulten_{mt['kapanis']}.pdf", mime="application/pdf", key="bul_dl")
        oz = B["ozet"].sort_values("Teknik puan", ascending=False)
        st.dataframe(oz[["Kod", "Teknik puan", "Genel", "Günlük", "Haftalık", "Aylık", "RSI", "Formasyon +", "Formasyon −"]].head(25),
                     hide_index=True, use_container_width=True,
                     column_config={"Teknik puan": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
                                    "RSI": st.column_config.NumberColumn(format="%.0f")})
        with st.expander("Grafikler"):
            for g_ in mt.get("grafikler", []):
                if g_["kod"] in B["graf"]:
                    st.image(B["graf"][g_["kod"]], use_container_width=True); st.caption(g_["yorum"])
        if B["rapor"]:
            with st.expander("Takip listesi teknik raporları"):
                for ad_, b_ in B["rapor"].items():
                    st.download_button(f":material/download: {ad_}", data=b_, file_name=ad_, mime="application/pdf", key=f"bul_{ad_}")

# ================= EMTİA & KRİPTO =================


# ================= FIRSATLAR =================




with tab_f:
    st.caption("Kapanan her mumda (4 saatlik, günlük, haftalık, aylık) taze oluşan işlem kurulumları; giriş, stop, 3 hedef, "
               "geçmiş başarı ve balina izleriyle. Aynı içerik Telegram'a sessiz gönderilir ve süresi dolunca oradan silinir; burada kalır.")
    fp = st.radio("Piyasa", ["BIST", "ABD", "Kripto", "Emtia"], horizontal=True, key="fr_p")
    fk = {"BIST": "bist", "ABD": "abd", "Kripto": "kripto", "Emtia": "emtia"}[fp]
    if fk in ("bist", "abd"):
        _rk = rejim_paneli(fk, kisa=True)
        if _rk: st.markdown(_rk.replace('<div class="rj-k"', '<div class="rj-k" role="button" data-git="Ana Sayfa|Ekonomi"'), unsafe_allow_html=True)
    with st.spinner("Fırsatlar yükleniyor…"):
        FD = firsat_oku(fk, ZAMAN)
    son = FD.get("son") or {}
    if not son:
        st.info("Bu piyasa için henüz fırsat taraması yayınlanmadı. Tarama kapanışlardan ~30 dk sonra otomatik çalışır.")
    with st.expander(":material/fact_check: Gerçeklik raporu (geçmiş testte beklenen ↔ canlıda gerçekleşen)"):
        try:
            import requests as _rq
            _g = _rq.get(f"https://raw.githubusercontent.com/{REPO}/bulten/gerceklik/rapor.json?t={ZAMAN}", timeout=20).json()
        except Exception:
            _g = None
        if not _g:
            st.caption("Rapor henüz oluşmadı; her akşam 20:40'tan sonra güncellenir.")
        else:
            st.caption("En az 10 canlı işlem olmadan karar verilmez; beklenenin 0,5R'den fazla altında kalan 'sapıyor' sayılır.")
            st.dataframe(pd.DataFrame([{"Piyasa": x["pz"].upper(), "Strateji": x["ad"], "Beklenen R": x.get("beklenen_R"), "Canlı işlem": x["canli_n"],
                                        "Canlı R": x.get("canli_R"), "Karar": x["karar"]} for x in _g.get("fibo", [])]), hide_index=True, use_container_width=True)
            st.dataframe(pd.DataFrame([{"Piyasa": x["pz"].upper(), "Dilim": x["tf"], "Kurulum": x["kurulum"], "Beklenen R": x.get("beklenen_R"),
                                        "Canlı işlem": x["canli_n"], "Canlı R": x.get("canli_R"), "Karar": x["karar"]} for x in _g.get("firsat", [])]), hide_index=True, use_container_width=True)
    f1, f2, f3, f4 = st.tabs(["Son fırsatlar", "Açık kurulumlar", "Performans karnesi", "Kurulum istatistikleri"])
    with f1:
        for tf in ("4S", "G", "H", "A"):
            x = son.get(tf)
            if not x: continue
            z = pd.Timestamp(x["zaman"]).tz_convert("Europe/Istanbul") if pd.Timestamp(x["zaman"]).tzinfo else pd.Timestamp(x["zaman"])
            st.markdown(TS.bb(f"{TK.TF_AD[tf]} · {len(x['firsatlar'])} fırsat"), unsafe_allow_html=True)
            st.caption(f"Tarama: {z:%d.%m.%Y %H:%M} TSİ · {x.get('taranan', 0)} likit varlık")
            if not x["firsatlar"]:
                st.write("Bu turda eşiği (puan ≥ 65) geçen yeni kurulum çıkmadı.")
            for f in x["firsatlar"]:
                with st.container(border=True):
                    if (tf, f["kod"]) in FD["graf"]:
                        st.image(FD["graf"][(tf, f["kod"])], use_container_width=True)
                        if f.get("zm"):
                            import zaman_makinesi as ZM
                            st.caption("🔮 Olasılık (H1): " + ZM.cumle(f["zm"], f["zm"].get("birim", "mum")))
                    else:
                        try: st.markdown(_md(FR.firsat_metni(f)))
                        except Exception as ex: st.write(f.get("kod"), ex)
                    def _sanal_firsat(f_=f):
                        p_ = f_["plan"]
                        st.session_state["sanal_on"] = {"kod": f_["kod"], "fiyat": float(p_["giris"]), "stop": float(p_["stop"]),
                                                        "hedef": float(p_["hedef"][0]["fiyat"]) if p_.get("hedef") else 0.0,
                                                        "yon": "AL" if f_["yon"] == 1 else "SAT (yalnız kripto vadeli)",
                                                        "not": f"{f_.get('kurulum_ad', '')[:60]} · puan {f_.get('puan', 0):.0f}", "kaynak": "fırsat",
                                                        "plan": float(p_["giris"])}
                    st.button(":material/science: Sanal işlem aç", key=f"sn_f_{tf}_{f['kod']}", on_click=_sanal_firsat,
                              help="İşlem planını Portföy › Sanal işlem'e aktarır; adet %1 risk kuralıyla önerilir.")
                    with st.expander("Kurulum açıklaması ve tüm ayrıntılar"):
                        try: st.markdown(_md(FR.firsat_metni(f)))
                        except Exception: pass
                        st.write(f.get("aciklama", ""))
                        for b in f.get("balina", []): st.markdown(f"🐋 **{b[0]}** — {b[2]}")
            if x.get("adaylar"):
                with st.expander(f"Eşik altında kalan adaylar ({len(x['adaylar'])})"):
                    st.dataframe(pd.DataFrame(x["adaylar"]).rename(columns={"kod": "Kod", "yon": "Yön", "kurulum": "Kurulum", "puan": "Puan"}),
                                 hide_index=True, use_container_width=True)
        ol = FD.get("olaylar") or []
        if ol:
            st.markdown(TS.bb("Son takip olayları"), unsafe_allow_html=True)
            for o in reversed(ol[-15:]):
                z = pd.Timestamp(o["zaman"]).tz_convert("Europe/Istanbul")
                st.markdown(f"`{z:%d.%m %H:%M}` " + _md(o["metin"]))
    with f2:
        ac = FD.get("acik") or []
        if not ac: st.info("Açık kurulum yok.")
        else:
            import logolar as LG
            st.dataframe(pd.DataFrame([{**({"": LG.logo_url(k["kod"], fk)} if fk != "emtia" else {}), "Kod": k["kod"], "Dilim": TK.TF_AD[k["tf"]], "Yön": "AL" if k["yon"] == 1 else "SAT", "Kurulum": k["kurulum"],
                                        "Giriş": FR.fy(k["giris"]), "Stop": FR.fy(k["stop"]) + (" (girişte)" if k["asama"] else ""),
                                        "H1": FR.fy(k["hedef"][0]), "H2": FR.fy(k["hedef"][1]), "H3": FR.fy(k["hedef"][2]),
                                        "Görülen hedef": k["asama"], "Son fiyat": FR.fy(k.get("son_fiyat")),
                                        "Getiri": FR.yz((k.get("son_fiyat", k["giris"]) - k["giris"]) / k["giris"] * k["yon"]),
                                        "Bitiş": str(k["bitis"])[:16].replace("T", " ")} for k in ac]), hide_index=True, use_container_width=True,
                         column_config={"": st.column_config.ImageColumn("", width="small")} if fk != "emtia" else None)
    with f3:
        gc = FD.get("gecmis") or []
        pf = FR.performans(gc)
        if not pf: st.info("Henüz kapanmış kurulum yok. Karne, kurulumlar kapandıkça burada oluşur.")
        else:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Kapanan", pf["n"]); c2.metric("H1 başarı", f"%{pf['h1'] * 100:.0f}")
            c3.metric("Kazanan", f"%{pf['kazanc'] * 100:.0f}"); c4.metric("Ort. sonuç", FR.rrs(pf["ort_R"]))
            st.caption(f"Toplam {FR.rrs(pf['top_R'])} · işlem başına ortalama getiri {FR.yz(pf['ort_getiri'])}. "
                       "R = stop mesafesi kadar risk; +1R, riske edilen tutar kadar kazanç demektir.")
            df = pd.DataFrame(gc)
            grp = []
            for (tf, ku), g in df.groupby(["tf", "kurulum"]):
                p_ = FR.performans(g.to_dict("records"))
                grp.append({"Dilim": TK.TF_AD.get(tf, tf), "Kurulum": ku, "Adet": p_["n"], "H1 %": round(p_["h1"] * 100), "Kazanan %": round(p_["kazanc"] * 100),
                            "Ort. R": round(p_["ort_R"], 2)})
            st.dataframe(pd.DataFrame(grp).sort_values("Adet", ascending=False), hide_index=True, use_container_width=True)
            st.markdown("**Son kapananlar**")
            for k in reversed(gc[-15:]): st.markdown("- " + _md(FR.kapanis_satiri(k)))
    with f4:
        ist = FD.get("istatistik") or {}
        sat = []
        for tf, d in ist.items():
            for anahtar, v in d.items():
                ku, yon, _ = anahtar.split("|")
                if v.get("n", 0) < 20: continue
                ad_ = FR.KURULUM.get(ku, (ku, ku))[0 if yon == "1" else 1]
                sat.append({"Dilim": TK.TF_AD.get(tf, tf), "Kurulum": ad_, "Örnek": v["n"], "1R'ye ulaşma %": round(v["p1"] * 100),
                            "2R'ye ulaşma %": round(v["p2"] * 100), "Ort. R": round(v["ort_R"], 2)})
        if sat:
            st.caption("Son taramadaki tüm likit varlıkların geçmişinde aynı kuralların sonucu (stoptan önce 1R/2R hedefe ulaşma, "
                       "H1'de yarısı kapatılıp stop girişe çekilerek ortalama sonuç). Puanlamada bu oranlar kullanılır.")
            st.dataframe(pd.DataFrame(sat).sort_values(["Dilim", "Ort. R"], ascending=[True, False]), hide_index=True, use_container_width=True)
        else:
            st.info("İstatistik ilk taramadan sonra oluşur.")
    with st.expander("ℹ️ Fırsatlar nasıl seçiliyor?"):
        st.markdown(
            "- **Taze sinyal:** Yalnızca az önce kapanan mumda oluşan kurulumlar: hacimli kırılım, trend içi geri çekilme, sıkışma kırılımı, "
            "uyumsuzluklu dönüş, likidite avı dönüşü, SuperTrend dönüşü, formasyon (ikili dip/tepe, OBO/TOBO, üçgen, kama, bayrak, trend çizgisi) kırılımı.\n"
            "- **Akıllı para ve harmonik (Aşama 7):** emir bloğu geri testi, kırıcı blok geri testi, harmonik dönüş (Gartley, Bat, Butterfly, Crab, "
            "Deep Crab, Shark, Cypher, AB=CD). Yalnızca geçmiş testte hem eski hem yeni dönemde kâr getiren piyasa/zaman dilimlerinde açıktır: "
            "BIST günlük ve 4 saatlik, ABD günlük ve haftalık, kripto günlük (harmonik SAT).\n"
            "- **WaveTrend ve Stokastik RSI kurulumları (Aşama 17):** WaveTrend dip dönüşü, trend içi WaveTrend dönüşü, trend içi Stokastik RSI dönüşü; "
            "yalnız sınamayı geçtikleri yerlerde açık (ABD günlük, BIST 4 saatlik ve haftalık, emtia günlük, kripto günlük SAT). Her fırsatta WaveTrend ve Stokastik RSI teyidi gösterilir.\n"
            "- **Stop:** Kurulumu bozan yapı seviyesi + ATR payı (en az 1, en fazla 3,5 ATR).\n"
            "- **Hedefler:** Direnç/destek, aşılmamış önceki tepeler, Fibonacci seviye ve uzantıları, pivotlar ve formasyonun ölçtüğü hedef; "
            "her biri R (risk katı) ile. H1'de yarısı, H2'de %30'u, H3'te kalanı kapatılır; H1 sonrası stop girişe çekilir.\n"
            "- **Geçmiş testi:** Aynı kural ve aynı stop/hedef mesafeleriyle o varlığın geçmişinde ve tüm piyasada stoptan önce hedefe ulaşma oranı.\n"
            "- **Puan (0–100):** geçmiş başarı, üst zaman dilimi teyidi, hacim ve balina izleri, trend gücü, kurulum kalitesi; "
            "aşırı alım, yakın direnç, yaklaşan bilanço gibi riskler puanı düşürür. Veri modelinin sınamayı geçtiği yerlerde (BIST 4 saatlik, kripto günlük) "
            "puan, geçmiş olaylarla kurulan modelden gelir (WaveTrend ve Stokastik RSI dahil). 65 altı gönderilmez, her piyasa ve dilimde en fazla 5 fırsat.\n"
            "- **Strateji fabrikası (Aşama 18):** Her piyasa ve zaman dilimi (4 saatlik, günlük, haftalık, aylık) ayrı sınanır; ileri yürüyen sınamayı geçen "
            "yerlerde (BIST 4 saatlik ve günlük, kripto günlük AL) yalnız seçilen kurulum + teyit birleşimleri fırsat sayılır. Her ay yenilenir.\n"
            "- **Olasılık (Zaman Makinesi):** Varlığın kendi geçmiş mumlarından 10.000 senaryo: önce H1, önce stop, ikisi de değil.\n"
            "- **Balina:** Hacmin 20 mumluk medyanın 3 katını aşıp yönün net olduğu mumlar (kriptoda gerçek agresif alış/satış oranıyla), "
            "yüksek hacimli emilim fitilleri, fiyat yatayken tek yönlü hacim akışı (sessiz birikim/dağıtım); kriptoda ayrıca canlı büyük işlemler.\n"
            "- **Kripto SAT:** Vadeli/kaldıraçlı işlem içindir; spot piyasada açığa satış yapılamaz.")

# ================= HABERLER =================


with tab_h:
    st.markdown('<span role="button" data-git="Ana Sayfa|Piyasalar" class="kk-geri">‹ Ana sayfa</span>', unsafe_allow_html=True)
    st.caption("Piyasayı etkileyebilecek haberler 30 dakikada bir taranır: türü ve yönü sınıflandırılır, etkilenecek varlıklar "
               "gerekçesiyle gösterilir, haberden bu yana fiyat/hacim tepkisi ve teknik durum eklenir.")
    HD = haber_oku(ZAMAN)
    tkv = (HD.get("takvim") or {}).get("liste") or []
    simdi_ = pd.Timestamp.now(tz="Europe/Istanbul")
    yaklasan = [e for e in tkv if pd.Timestamp(e["zaman"]) >= simdi_ - pd.Timedelta(hours=2)]
    if yaklasan:
        st.markdown(TS.bb("Yaklaşan veriler"), unsafe_allow_html=True)
        st.markdown('<div class="serit-k">' + "".join(takvim_mini(e) for e in yaklasan[:12]) + "</div>", unsafe_allow_html=True)
    st.markdown(TS.bb("Haber akışı"), unsafe_allow_html=True)
    son_h = HD.get("son") or []
    if not son_h:
        st.info("Henüz analiz edilmiş haber yok. İlk tarama alarm kontrolüyle birlikte yapılır.")
    tur_sec = st.multiselect("Haber türü", sorted({x["tur"] for x in son_h}), key="hb_tur", placeholder="Tümü")
    st.markdown("".join(haber_karti(a) for a in son_h[:60] if not tur_sec or a["tur"] in tur_sec), unsafe_allow_html=True)

# ================= TAKVİM =================


with tab_tk:
    st.markdown('<span role="button" data-git="Ana Sayfa|Piyasalar" class="kk-geri">‹ Ana sayfa</span>', unsafe_allow_html=True)
    st.caption("Bu haftanın yüksek etkili ekonomik verileri (ABD, Euro Bölgesi, Çin, İngiltere, Japonya). Saatler Türkiye saatidir. "
               "Geçmiş tepki, aynı veri daha önce açıklandığında altın, S&P 500 vadeli, Bitcoin ve dolar/TL'nin ilk 1 saatteki ortalama hareketidir.")
    tkv = (json_oku("haber/takvim.json", ZAMAN) or {}).get("liste") or []
    arsiv = json_oku("haber/takvim_arsiv.json", ZAMAN) or []
    if not tkv:
        st.info("Takvim verisi henüz yok; her sabah 07:00'den sonra güncellenir.")
    simdi_ = pd.Timestamp.now(tz="Europe/Istanbul")
    gunler_ = {}
    for e in tkv:
        t_ = pd.Timestamp(e["zaman"])
        if t_ < simdi_ - pd.Timedelta(days=7): continue   # bu haftanın açıklanmış verileri de (soluk) görünür
        gunler_.setdefault(t_.strftime("%d.%m.%Y %A"), []).append((t_, e))
    if tkv and not any(pd.Timestamp(e["zaman"]) >= simdi_ for e in tkv):
        st.info("Bu hafta açıklanacak yüksek etkili veri kalmadı; yeni haftanın takvimi pazartesi sabahı gelir. Bu haftanın açıklanmış verileri aşağıda.")
    GUN_TR = {"Monday": "Pazartesi", "Tuesday": "Salı", "Wednesday": "Çarşamba", "Thursday": "Perşembe", "Friday": "Cuma", "Saturday": "Cumartesi", "Sunday": "Pazar"}
    for g_, liste_ in gunler_.items():
        tarih_, gun_ = g_.split(" ")
        st.markdown(TS.bb(f"{GUN_TR.get(gun_, gun_)} · {tarih_}"), unsafe_allow_html=True)
        st.markdown("".join(takvim_karti(t_, e, arsiv, simdi_) for t_, e in liste_), unsafe_allow_html=True)
    st.caption("Kural: beklentiden güçlü ABD verisi genellikle doları ve faiz beklentisini yükseltir, altın ve kripto üzerinde baskı yaratır; zayıf veri tersini yapar.")

# ================= PERFORMANS =================
with tab_pr:
    st.caption("Sistemin gönderdiği fırsatların gerçek sonuçları. Her kurulum giriş fiyatından izlenir; H1'de yarısı, H2'de %30'u, H3'te kalanı "
               "kapatılır, H1 sonrası stop girişe çekilir. R: stop mesafesi kadar risk birimi (+1R = riske edilen kadar kazanç).")
    tum, acik_t = [], []
    for pz, ad_ in (("bist", "BIST"), ("abd", "ABD"), ("kripto", "Kripto"), ("emtia", "Emtia")):
        for k in json_oku(f"firsat/{pz}/gecmis.json", ZAMAN) or []: tum.append({**k, "Piyasa": ad_})
        for k in json_oku(f"firsat/{pz}/acik.json", ZAMAN) or []: acik_t.append({**k, "Piyasa": ad_})
    pf_ = FR.performans(tum)
    c1, c2, c3, c4 = st.columns(4)
    if pf_:
        kart(c1, "KAPANAN", f"{pf_['n']}", f"açık {len(acik_t)}")
        kart(c2, "İLK HEDEF", f"%{pf_['h1'] * 100:.0f}", "stoptan önce", "#22C55E" if pf_["h1"] >= 0.5 else "#E8B84A")
        kart(c3, "KAZANAN", f"%{pf_['kazanc'] * 100:.0f}", "R > 0", "#22C55E" if pf_["kazanc"] >= 0.5 else "#E8B84A")
        kart(c4, "ORT. SONUÇ", FR.rrs(pf_["ort_R"]), f"toplam {FR.rrs(pf_['top_R'])}", "#1E8E5A" if pf_["ort_R"] > 0 else "#C0392B")
        df_ = pd.DataFrame(tum)
        df_["kapanis_t"] = pd.to_datetime(df_["kapanis"].astype(str).str[:19], errors="coerce")
        df_ = df_.sort_values("kapanis_t")
        st.markdown("**Birikimli sonuç (R)**")
        st.line_chart(df_.set_index("kapanis_t")["R"].cumsum().rename("Toplam R"), height=220)
        df_["Ay"] = df_["kapanis_t"].dt.strftime("%Y-%m")
        tablolar = []
        for ad_, grp in (("Piyasa", "Piyasa"), ("Zaman dilimi", "tf"), ("Kurulum", "kurulum"), ("Ay", "Ay")):
            t_ = []
            for kk, g in df_.groupby(grp):
                p_ = FR.performans(g.to_dict("records"))
                t_.append({ad_: TK.TF_AD.get(kk, kk) if grp == "tf" else kk, "Adet": p_["n"], "İlk hedef %": round(p_["h1"] * 100),
                           "Kazanan %": round(p_["kazanc"] * 100), "Ort. R": round(p_["ort_R"], 2), "Toplam R": round(p_["top_R"], 1)})
            tablolar.append((ad_, pd.DataFrame(t_)))
        for ad_, t_ in tablolar:
            with st.expander({"Piyasa": "Piyasaya göre", "Zaman dilimi": "Zaman dilimine göre", "Kurulum": "Kurulum türüne göre", "Ay": "Aylara göre"}[ad_],
                             expanded=ad_ == "Piyasa"):
                st.dataframe(t_.sort_values("Adet", ascending=False), hide_index=True, use_container_width=True,
                             column_config={"Ort. R": st.column_config.NumberColumn(format="%+.2f")})
        st.markdown("**Kapanan kurulumlar** (en yeniden eskiye)")
        import logolar as LG
        _sebep = {"stop": "Stop", "tüm hedefler": "Tüm hedefler", "süre doldu": "Süre doldu"}
        st.dataframe(pd.DataFrame([{
            "": LG.logo_url(r.kod, {"BIST": "bist", "ABD": "abd", "Kripto": "kripto"}.get(r.Piyasa, "")),
            "Kapanış": r.kapanis_t.strftime("%d.%m %H:%M") if pd.notna(r.kapanis_t) else "", "Piyasa": r.Piyasa,
            "Varlık": FR.gorunen(r.kod, r.ad), "Dilim": TK.TF_AD.get(r.tf, r.tf), "Yön": "AL" if r.yon == 1 else "SAT",
            "Kurulum": r.kurulum, "Giriş": r.giris, "Çıkış": r.cikis, "Sonuç": _sebep.get(r.sebep, str(r.sebep).capitalize()),
            "R": r.R, "Açılış": str(r.olusma)[:16].replace("T", " ")} for r in df_.iloc[::-1].itertuples()]),
            hide_index=True, use_container_width=True,
            column_config={"": st.column_config.ImageColumn("", width="small"), "R": st.column_config.NumberColumn(format="%+.2f"), "Giriş": st.column_config.NumberColumn(format="%.4g"),
                           "Çıkış": st.column_config.NumberColumn(format="%.4g")})
        en_ = df_.nlargest(3, "R"); kt_ = df_.nsmallest(3, "R")
        c1, c2 = st.columns(2)
        c1.markdown("**En iyi sonuçlar**\n" + "\n".join(f"- {FR.gorunen(r.kod, r.ad)} {FR.rrs(r.R)}" for r in en_.itertuples()))
        c2.markdown("**En kötü sonuçlar**\n" + "\n".join(f"- {FR.gorunen(r.kod, r.ad)} {FR.rrs(r.R)}" for r in kt_.itertuples()))
    else:
        kart(c1, "KAPANAN", "0", f"açık {len(acik_t)}")
        st.info("Henüz kapanmış kurulum yok. Kurulumlar hedefe, stopa ya da süre sonuna ulaştıkça bu sayfa dolacak; anlamlı bir tablo için 1–2 hafta gerekir.")
    if acik_t:
        st.markdown("**Açık kurulumlar**")
        st.dataframe(pd.DataFrame([{"Piyasa": k["Piyasa"], "Kod": FR.gorunen(k["kod"], k.get("ad")), "Dilim": TK.TF_AD[k["tf"]],
                                    "Yön": "AL" if k["yon"] == 1 else "SAT", "Getiri": round((k.get("son_fiyat", k["giris"]) / k["giris"] - 1) * k["yon"] * 100, 1),
                                    "Görülen hedef": k["asama"]} for k in acik_t]), hide_index=True, use_container_width=True,
                     column_config={"Getiri": st.column_config.NumberColumn(format="%+.1f%%")})
    st.markdown("**Geçmiş testi (tüm piyasa, aynı kurallar)**")
    sat_ = []
    for pz, ad_ in (("bist", "BIST"), ("abd", "ABD"), ("kripto", "Kripto"), ("emtia", "Emtia")):
        for tf, d in (json_oku(f"firsat/{pz}/istatistik.json", ZAMAN) or {}).items():
            for an_, v in d.items():
                ku, yon, _ = an_.split("|")
                if v.get("n", 0) < 50: continue
                sat_.append({"Piyasa": ad_, "Dilim": TK.TF_AD.get(tf, tf), "Kurulum": FR.KURULUM.get(ku, (ku, ku))[0 if yon == "1" else 1],
                             "Örnek": v["n"], "1R %": round(v["p1"] * 100), "Ort. R": round(v["ort_R"], 2)})
    if sat_:
        st.dataframe(pd.DataFrame(sat_).sort_values("Ort. R", ascending=False), hide_index=True, use_container_width=True,
                     column_config={"Ort. R": st.column_config.NumberColumn(format="%+.2f")})
        st.caption("Son taramadaki likit varlıkların geçmişinde aynı kurulumların sonucu. Ort. R sıfırın üzerindeyse kural geçmişte kazandırmış.")

with tab_d:
    try: dunya_sekmesi()
    except Exception as ex: st.caption(f"Dünya verisi okunamadı: {ex}")

with tab_v:
    st.caption("Altın, gümüş, petrol, tarım ürünleri ve önde gelen kripto paralar. Bilançosu olmayan bu varlıklar için analiz "
               "trend, momentum, risk, para akışı, mevsimsellik ve piyasa verilerine dayanır.")
    v_tur = st.radio("Tür", ["Kripto", "Emtia"], horizontal=True, key="v_tur")
    if v_tur == "Kripto":
        try: opsiyon_bolumu()
        except Exception as ex: st.caption(f"Opsiyon verisi okunamadı: {ex}")
        v_kod = kripto_sec("v_k"); v_sec = v_kod
    else:
        v_sec = st.selectbox("Emtia", [f"{k} — {v[1]}" for k, v in V.VARLIKLAR.items() if v[2] == "emtia"], index=None,
                             placeholder="Örn. Altın, Brent, Gümüş", key="v_sec")
        v_kod = v_sec.split(" — ")[0] if v_sec else ""
    if st.button(":material/description: Analiz Et", type="primary", disabled=not v_kod, key="v_btn"):
        try:
            with st.status(f"{v_sec} analiz ediliyor…") as s:
                st.session_state.v_sonuc = varlik_analiz(v_kod, tuple(PRM.items()), ZAMAN, br.SURUM)
                s.update(label="Hazır ✓", state="complete", expanded=False)
        except Exception as e:
            st.error(f"Analiz yapılamadı: {e}")
    if "v_sonuc" in st.session_state: varlik_goster(st.session_state.v_sonuc, "v")
    with st.expander(":material/bar_chart: Tüm emtia ve kriptoları karşılaştır"):
        n_k = st.select_slider("Kripto sayısı (hacme göre)", options=[25, 50, 100, 200, 400], value=50, key="v_n")
        if st.button("Karşılaştırmayı oluştur", key="v_tara"):
            with st.spinner(f"16 emtia + {n_k} kripto taranıyor… (birkaç dakika)"):
                st.session_state.v_tablo = varlik_tarama(SAAT2, br.SURUM, n_k)
        if "v_tablo" in st.session_state:
            sat, hat = st.session_state.v_tablo
            if sat:
                dfv = pd.DataFrame(sat).sort_values("Skor", ascending=False)
                for c in ("1A $", "YBB $", "1Y $", "1Y TL reel", "Volatilite"):
                    dfv[c] = dfv[c].apply(lambda x: None if x is None or pd.isna(x) else round(x * 100, 1))
                dfv["Bant farkı"] = dfv["Bant farkı"].apply(lambda x: None if x is None or pd.isna(x) else round(x * 100, 1))
                st.dataframe(dfv[["Kod", "Ad", "Skor", "Görünüm", "Bant farkı", "1A $", "YBB $", "1Y $", "1Y TL reel", "Volatilite", "Sharpe", "RSI", "Para akışı"]],
                             hide_index=True, use_container_width=True,
                             column_config={"Skor": st.column_config.ProgressColumn(min_value=0, max_value=5, format="%.1f"),
                                            "RSI": st.column_config.NumberColumn(format="%.0f"),
                                            "Sharpe": st.column_config.NumberColumn(format="%.2f")})
                st.caption("Bant farkı: model değer bandının ortasına uzaklık (pozitif = ucuz bölge). Getiri ve volatilite sütunları yüzde olarak gösterilir. Sıralama teknik model çıktısıdır, tavsiye değildir.")
            if hat: st.caption("Alınamayanlar: " + ", ".join(hat))

# ================= PİYASA =================







with tab_p:
    if st.session_state.pop("_kk_git", None):
        _bil.html(f"<script>try{{window.parent.kkTeknikGit && window.parent.kkTeknikGit('')}}catch(e){{}}</script>", height=0)
    if st.session_state.pop("_kk_gr", None):   # aramadan seçilen varlık → Keşfet › Grafik
        _bil.html("<script>try{window.parent.kkGitAlt && window.parent.kkGitAlt('Keşfet|Grafik')}catch(e){}</script>", height=0)
    try:
        PV = piyasa_verisi(ZAMAN)
    except Exception as e:
        PV = {}; st.caption(f"Piyasa verisi alınamadı: {e}")
    sira = ["VIX", "Dow Jones", "S&P 500", "Nasdaq", "DAX", "FTSE 100", "Nikkei 225", "Hang Seng", "EUR/USD", "BIST 100", "Bitcoin", "Ethereum", "USD/TRY", "Gram altın", "Ons altın", "Gümüş", "Platin", "Bakır",
            "Brent petrol", "WTI petrol", "Doğal gaz", "EUR/TRY", "Dolar endeksi", "ABD 10Y faiz", "BIST 100 ($)"]
    st.selectbox("Varlık ara", list(ARAMA_SECENEK), index=None, key="ana_ara", on_change=_ara_sec, label_visibility="collapsed",
                 placeholder="🔍 Herhangi bir varlığı ara: THYAO, NVDA, BTC, altın…")
    try:   # Ana göstergeler: telefondaki uygulamayla aynı kutular; dokununca FiboAyna grafiği
        _ag = ana_gosterge_html(ana_gostergeler(dt.datetime.now().strftime("%Y%m%d%H%M")))
        if _ag:
            st.markdown(TS.bb("Ana göstergeler"), unsafe_allow_html=True)
            st.markdown('<style>.ag-b{font:700 12px system-ui;letter-spacing:.12em;color:#A1A1AA;margin:10px 2px 4px;text-transform:uppercase}'
                        '.ag-k{cursor:pointer}</style>' + _ag, unsafe_allow_html=True)
            st.caption("Kutuya dokunun: TradingView tarzı FiboAyna grafiği açılır. Kripto canlı (Binance), diğerleri ~15 dk gecikmeli.")
    except Exception as ex:
        st.caption(f"Ana göstergeler okunamadı: {ex}")
    st.markdown(TS.bb("Piyasalar"), unsafe_allow_html=True)
    _kart_yer = st.empty()
    kat_ad = st.radio("Kategori", list(KATEGORI), horizontal=True, key="ana_kat", label_visibility="collapsed")
    KAT = KATEGORI[kat_ad]
    goster = [x for x in sira if x in PV and (KAT is None or PV_KAT.get(x) == KAT)] or [x for x in sira if x in PV]
    _kart_yer.markdown('<div class="serit-k serit-mk">' + "".join(mini_kart(ad_, PV[ad_]) for ad_ in goster) + "</div>", unsafe_allow_html=True)
    # ---- hızlı erişim kutuları
    _ik = {"e": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.2 3 14.8 0 18M12 3c-3 3.2-3 14.8 0 18"/>',
           "b": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7"/>',
           "i": '<path d="M3 13l3-8h12l3 8v6H3z"/><path d="M3 13h5l1 3h6l1-3h5"/>',
           "h": '<path d="M4 5h13a2 2 0 0 1 2 2v12H6a2 2 0 0 1-2-2z"/><path d="M19 9h1a1 1 0 0 1 1 1v8a1 1 0 0 1-2 0"/><path d="M8 9h7M8 13h7M8 17h4"/>',
           "t": '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
           "p": '<rect x="3" y="7" width="18" height="13" rx="2.5"/><path d="M8.5 7V5.5A1.5 1.5 0 0 1 10 4h4a1.5 1.5 0 0 1 1.5 1.5V7M3 12h18"/>',
           "a": '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 20a2 2 0 0 0 4 0"/>'}
    st.markdown('<div class="kk-kutu">' + "".join(
        f'<span role="button" data-git="{g}"><svg viewBox="0 0 24 24" fill="none" stroke="#E8B84A" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{_ik[k]}</svg><b>{ad}</b></span>'
        for k, ad, g in (("e", "Ekonomi", "Ana Sayfa|Ekonomi"), ("t", "Takvim", "Ana Sayfa|Takvim"),
                         ("b", "Benim", "Portföy|Varlıklarım"), ("i", "Bildirimler", "Takip|Alarmlar"))) + "</div>", unsafe_allow_html=True)
    # ---- Öne çıkanlar (yeni tasarım)
    try:
        st.markdown(TS.bb("Öne çıkanlar"), unsafe_allow_html=True)
        c1_, c2_ = st.columns([3, 2], vertical_alignment="center")
        c1_.markdown('<div class="kk-alt kk-alt2">Bir varlığa dokunun, haritası açılsın 👇 '
                     '<span role="button" data-git="Takip|Favoriler" class="kk-kalem" title="Listeyi düzenle">✎</span></div>', unsafe_allow_html=True)
        liste = c2_.selectbox("Liste", ["⭐ Önerilenler", "Favorilerim", "Yükselenler", "Düşenler"], key="ana_liste", label_visibility="collapsed")
        _sat = ana_satirlar(KAT, liste)
        import bist_teknik as _T
        _sem = tuple(dict.fromkeys(_T.yahoo_sembol(x["kod"])[0] for x in _sat))
        _seri = seri_toplu(_sem, ZAMAN[:-1]) if _sem else {}
        st.markdown("".join(satir_html(x, _seri.get(_T.yahoo_sembol(x["kod"])[0])) for x in _sat) or
                    '<div class="kk-alt">Bu listede gösterilecek varlık yok. Favorilerinizi Takip › Favoriler\'den ekleyebilirsiniz.</div>',
                    unsafe_allow_html=True)
        st.caption("Fiyatlar son kapanış taramasından (BIST resmi kapanış dahil); kripto taraması günlük. Anlık fiyatlar yukarıdaki kartlarda.")
    except Exception as ex:
        st.caption(f"Öne çıkanlar okunamadı: {ex}")
    # ---- Günün fırsatları (tüm piyasalar, puana göre)
    try:
        _gf = gunun_firsatlari(ZAMAN)
        if _gf:
            st.markdown(TS.bb("Günün fırsatları"), unsafe_allow_html=True)
            _rjk = "".join(rejim_paneli(p_, kisa=True) for p_ in ("bist", "abd"))
            if _rjk: st.markdown(_rjk.replace('<div class="rj-k"', '<div class="rj-k" role="button" data-git="Ana Sayfa|Ekonomi"'), unsafe_allow_html=True)
            _pa = {"bist": "BIST hisseleri", "kripto": "Kripto", "abd": "ABD hisseleri", "emtia": "Emtia"}
            st.markdown("".join(
                f'<div class="fl-b">{_pa[pz]}<span>{sum(f["pz"] == pz for f in _gf)} fırsat</span></div>'
                + "".join(firsat_satir(f) for f in _gf if f["pz"] == pz)
                for pz in _pa if any(f["pz"] == pz for f in _gf)), unsafe_allow_html=True)
            st.caption("Sağdaki sayı puan (100 üzerinden) · K/R oranı. Ayrıntılar: Seçki sekmesi. Puan, işlem planı ve teyitler Telegram kartlarında da var.")
    except Exception as ex:
        st.caption(f"Fırsatlar okunamadı: {ex}")
    sabah_k = gorsel_oku("sabah/kart.png", ZAMAN)
    if sabah_k:
        with st.expander(":material/wb_sunny: Bugünün sabah özeti (kart + sesli)", expanded=False):
            st.image(sabah_k, use_container_width=True)
            ses = gorsel_oku("sabah/ozet.mp3", ZAMAN)
            if ses: st.audio(ses, format="audio/mp3")
    with st.expander(":material/view_agenda: Piyasa kartları (büyük görünüm)"):
        for i in range(0, len(goster), 2):
            cols = st.columns(2)
            for c, ad_ in zip(cols, goster[i:i + 2]):
                c.markdown(piyasa_karti(ad_, PV[ad_]), unsafe_allow_html=True)
    with tab_ek:
        st.markdown('<span role="button" data-git="Ana Sayfa|Piyasalar" class="kk-geri">‹ Ana sayfa</span> &nbsp; '
                    '<span role="button" data-git="Ana Sayfa|Haberler" class="kk-geri">Haberler ›</span>', unsafe_allow_html=True)
        # ---- Piyasa rejimi (Aşama 10c)
        _rj = [rejim_paneli(p_) for p_ in ("bist", "abd")]
        if any(_rj):
            st.markdown(TS.bb("Piyasa rejimi"), unsafe_allow_html=True)
            st.markdown("".join(x for x in _rj if x), unsafe_allow_html=True)
        try: korelasyon_bolumu()
        except Exception as ex: st.caption(f"İlişkiler okunamadı: {ex}")
        # ---- Yabancı yatırımcı akışı (TCMB haftalık)
        try:
            import yabanci_akis as YA
            _ya = json_oku("yabanci/akis.json", ZAMAN)
            _yo = YA.ozet(_ya) if _ya else None
        except Exception:
            _yo = None
        if _yo:
            st.markdown(TS.bb("Yabancı yatırımcı akışı"), unsafe_allow_html=True)
            _s = _yo["seri"]; _mx = max(abs(x["net"]) for x in _s) or 1; _w = 300; _h = 90; _bw = _w / len(_s)
            _bar = "".join(
                f'<rect x="{i * _bw + 3:.1f}" y="{(_h / 2 - x["net"] / _mx * (_h / 2 - 4)) if x["net"] > 0 else _h / 2:.1f}" width="{_bw - 6:.1f}" '
                f'height="{abs(x["net"]) / _mx * (_h / 2 - 4):.1f}" rx="2" fill="{"#22C55E" if x["net"] > 0 else "#EF4444"}"/>' for i, x in enumerate(_s))
            _svg = (f'<svg width="100%" viewBox="0 0 {_w} {_h}" preserveAspectRatio="none" style="height:90px">'
                    f'<line x1="0" y1="{_h / 2}" x2="{_w}" y2="{_h / 2}" stroke="rgba(255,255,255,.15)"/>{_bar}</svg>')
            _r = lambda v: ("y" if (v or 0) > 0 else "k" if (v or 0) < 0 else "n")
            st.markdown(
                f'<div class="pk" style="display:block"><div class="pk-ad">{YA._gun(_yo["tarih"])} haftası · net hisse alımı</div>'
                f'<div class="pk-d">{YA.mn(_yo["hafta"])}</div>'
                f'<span class="rozet {_r(_yo["dort"])}">4 hafta {YA.mn(_yo["dort"])}</span> '
                f'<span class="rozet {_r(_yo["onuc"])}">13 hafta {YA.mn(_yo["onuc"]) if _yo["onuc"] is not None else "birikiyor"}</span>'
                f'<div style="margin-top:10px">{_svg}</div>'
                f'<div class="pk-alt">{YA.cumle(_yo)} Kaynak: TCMB Haftalık Menkul Kıymet İstatistikleri (her perşembe 14:30). '
                f'Hisse bazında değil, tüm BIST için toplamdır.</div></div>', unsafe_allow_html=True)
        if _MAKRO and _MAKRO.get("tufe"):
            st.markdown(TS.bb("Türkiye makro"), unsafe_allow_html=True)
            st.markdown(makro_karti(_MAKRO), unsafe_allow_html=True)
        for d_, ad_ in (("haftalik", "Haftalık"), ("aylik", "Aylık")):
            k_ = gorsel_oku(f"donem/{d_}.png", ZAMAN)
            if k_:
                with st.expander(f":material/calendar_month: {ad_} durum raporu (10 ana varlık)"):
                    st.image(k_, use_container_width=True)
                    p_ = gorsel_oku(f"donem/{d_}.pdf", ZAMAN)
                    if p_: st.download_button(f":material/download: {ad_} durum raporu (PDF)", data=p_, file_name=f"KATKAY_{ad_}_Durum.pdf",
                                              mime="application/pdf", key=f"donem_{d_}")
        for pz, ad_ in (("bist", "BIST"), ("abd", "ABD"), ("kripto", "Kripto")):
            k_ = gorsel_oku(f"{pz}/kapanis_karti.png", ZAMAN)
            if k_:
                with st.expander(f":material/bar_chart: {ad_} son kapanış özeti"):
                    st.image(k_, use_container_width=True)
        if EVDS:
            st.markdown("**TCMB (EVDS)**")
            for ad_, v in EVDS.items():
                st.markdown(f"- {ad_}: **{br.ond(v['deger'], 2)}** ({v['tarih']:%m.%Y})")
            if OTO: st.caption("Model varsayımlarındaki enflasyon EVDS'den otomatik alındı.")
            if EVDS_HATA: st.caption("Okunamayan seriler: " + "; ".join(f"{k} ({h})" for k, h in EVDS_HATA.items()))

    st.divider()
    st.markdown(TS.bb("Günlük tarama ve fırsat listeleri"), unsafe_allow_html=True)
    st.caption("Tüm listedeki hisseler her iş günü sabahı otomatik taranır. Listeler model sıralamasıdır; yatırım tavsiyesi değildir.")
    tarama_dosya = "raporlar/tarama.csv"
    P_SATIR = None
    if os.path.exists(tarama_dosya):
        _df = pd.read_csv(tarama_dosya)
        P_SATIR = _df.drop(columns=["tarih"]).to_dict("records")
        st.caption(f"Son tarama: {_df['tarih'].iloc[0]} · {len(_df)} hisse")
        try:
            if (pd.Timestamp.today() - pd.Timestamp(str(_df["tarih"].iloc[0])[:10])).days > 3:
                st.warning("Otomatik tarama 3 günden eski. Güncel liste için aşağıdaki Tarayıcı sekmesini kullanın veya GitHub Actions'ı kontrol edin.")
        except Exception:
            pass
    elif "p_tarama" in st.session_state:
        P_SATIR = st.session_state.p_tarama
    else:
        st.info("İlk otomatik tarama bir sonraki iş günü sabahı hazır olacak. İsterseniz şimdi elle başlatabilirsiniz (tüm BIST, 15–30 dakika).")
        if st.button(":material/public: Tüm piyasayı şimdi tara", key="p_btn"):
            with st.spinner(f"{len(EVREN)} hisse taranıyor (15–30 dk)… Ekranı kapatmayın."):
                st.session_state.p_tarama = tarama(tuple(sorted(EVREN["Kod"])), tuple(PRM.items()), SAAT2, br.SURUM)[0]
            st.rerun()
    if P_SATIR:
        for baslik, liste in br.kategoriler(P_SATIR).items():
            with st.expander(baslik, expanded=baslik.startswith("⭐")):
                dfk = pd.DataFrame(liste)
                dfk["Potansiyel %"] = (dfk["Potansiyel"] * 100).round(1)
                kol = [c for c in ["Kod", "Şirket", "Fırsat skoru", "Sağlık skoru", "Potansiyel %", "Gerekçe"] if c in dfk]
                st.dataframe(dfk[kol], hide_index=True, use_container_width=True,
                             column_config={"Fırsat skoru": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
                                            "Sağlık skoru": st.column_config.NumberColumn(format="%.2f")})
        st.caption("Fırsat skoru: sağlık skoru (%35), potansiyel (%30), 6 aylık göreli güç (%20) ve para akışının (%15) "
                   "taranan hisseler içindeki yüzdelik sıralamasıdır. Bir hisse hakkında karar vermeden önce tam raporunu inceleyin.")

        st.divider()
        st.markdown(TS.bb("Sektör ısı haritası"), unsafe_allow_html=True)
        so = br.sektor_ozet(P_SATIR)
        if not so.empty:
            yesil = [c for c in ["Sağlık skoru", "Potansiyel %", "1Y getiri %", "6A göreli %", "Para girişi oranı %"] if c in so]
            kirmizi = [c for c in ["F/K", "PD/DD"] if c in so]
            try:
                sty = so.style.format("{:.1f}", subset=[c for c in so.columns if c != "Hisse"])
                sty = sty.background_gradient(cmap="RdYlGn", subset=yesil, axis=0).background_gradient(cmap="RdYlGn_r", subset=kirmizi, axis=0)
                st.dataframe(sty, use_container_width=True)
            except Exception:
                st.dataframe(so, use_container_width=True)
            st.caption("Değerler sektördeki hisselerin medyanıdır. Yeşil olumlu, kırmızı olumsuz (F/K ve PD/DD'de düşük değer yeşil).")

    st.divider()
    st.markdown(TS.bb("Skorun geçmiş testi"), unsafe_allow_html=True)
    if os.path.exists("raporlar/backtest.json"):
        bt_ = json.load(open("raporlar/backtest.json", encoding="utf-8"))
        oz = bt_["ozet"]
        c1, c2 = st.columns(2)
        kart(c1, "YÜKSEK – DÜŞÜK SKOR FARKI", br.yz(oz["ort_fark"]), "3 aylık dönem ortalaması",
             "#1E8E5A" if oz["ort_fark"] > 0 else "#C0392B")
        kart(c2, "İSABET ORANI", br.yz(oz["isabet"], 0), f"{oz['donem_sayisi']} dönem",
             "#1E8E5A" if oz["isabet"] >= 0.6 else "#D9A21B" if oz["isabet"] >= 0.5 else "#C0392B")
        st.markdown(oz["yorum"])
        if os.path.exists("raporlar/backtest.png"): st.image("raporlar/backtest.png", use_container_width=True)
        st.caption(f"Güncelleme: {oz['uretim']}. Test, sağlık skorunun geçmişe uygulanabilen sadeleştirilmiş hâlini kullanır "
                   "(ROE, büyüme, kâr verimi, defter değeri/piyasa değeri, momentum). Bugün listede olan hisselerle yapıldığı için "
                   "hayatta kalma yanlılığı içerir ve işlem maliyetleri dahil değildir. Geçmiş performans geleceğin garantisi değildir.")
    else:
        st.info("Backtest her Pazar sabahı otomatik çalışır; ilk sonuç ilk Pazar günü burada görünecek.")

# ================= TARAYICI =================
def _sablonlar():
    import tarayici as TRY
    return TRY.coz(st.query_params.get("tarama", "")) or {}


def teknik_tarayici():
    import tarayici as TRY, logolar as LG
    pz = st.radio("Piyasa", ["BIST", "ABD", "Kripto", "Emtia"], horizontal=True, key="tt_pz")
    p = {"BIST": "bist", "ABD": "abd", "Kripto": "kripto", "Emtia": "emtia"}[pz]
    df = tarama_tablosu(p, ZAMAN)
    if df is None or not len(df):
        st.info("Bu piyasanın tarama tablosu bir sonraki kapanış bülteninde oluşacak."); return
    st.caption(f"{len(df)} varlık · veri: son kapanış ({df['Veri zamanı'].max()}) · günlük mumlar. "
               "Tablo her kapanışta otomatik yenilenir; koşulları kurup **Uygula**'ya basın.")
    kayitli = _sablonlar()
    secenek = ["— Boş (kendin kur) —"] + [f"Hazır: {k}" for k in TRY.HAZIR] + [f"Kayıtlı: {k}" for k in kayitli]
    sec = st.selectbox("Şablon", secenek, key="tt_sablon")
    if st.session_state.get("_tt_son") != sec:
        st.session_state["_tt_son"] = sec
        kos = TRY.HAZIR.get(sec[7:], []) if sec.startswith("Hazır: ") else kayitli.get(sec[9:], []) if sec.startswith("Kayıtlı: ") else []
        st.session_state["tt_alanlar"] = [k["alan"] for k in kos if k["alan"] in df.columns]
        for k in kos:
            for x in ("min", "max", "deger"):
                st.session_state.pop(f"tt_{x}_{k['alan']}", None)
            if "min" in k: st.session_state[f"tt_min_{k['alan']}"] = float(k["min"])
            if "max" in k: st.session_state[f"tt_max_{k['alan']}"] = float(k["max"])
            if isinstance(k.get("deger"), list): st.session_state[f"tt_deger_{k['alan']}"] = k["deger"]
        st.session_state["tt_uyg"] = kos   # hazır/kayıtlı şablon seçilince hemen uygulanır
    mevcut = [a for a in TRY.ALANLAR if a in df.columns]
    alanlar = st.multiselect("Koşullar (hepsi birlikte sağlanmalı)", mevcut, key="tt_alanlar",
                             format_func=lambda a: TRY.ALANLAR[a][0], placeholder="Filtre ekleyin: RSI, RVOL, harmonik, sinyal yaşı…")
    kosullar = []
    for a in alanlar:
        et, tur, carp = TRY.ALANLAR[a]
        if tur == "sayi":
            c1, c2 = st.columns(2)
            kw = lambda k_: {} if k_ in st.session_state else {"value": None}
            mn = c1.number_input(f"{et} · en az", key=f"tt_min_{a}", placeholder="sınır yok", format="%g", **kw(f"tt_min_{a}"))
            mx = c2.number_input(f"{et} · en çok", key=f"tt_max_{a}", placeholder="sınır yok", format="%g", **kw(f"tt_max_{a}"))
            kosullar.append({"alan": a, **({"min": mn} if mn is not None else {}), **({"max": mx} if mx is not None else {})})
        elif tur == "secim":
            ops = sorted(x for x in df[a].dropna().astype(str).unique() if x and x != "–")
            if f"tt_deger_{a}" in st.session_state:
                st.session_state[f"tt_deger_{a}"] = [x for x in st.session_state[f"tt_deger_{a}"] if x in ops]
            dg = st.multiselect(et, ops, key=f"tt_deger_{a}")
            kosullar.append({"alan": a, "deger": dg})
        else:
            st.caption(f"✓ {et}"); kosullar.append({"alan": a, "deger": True})
    uyg = st.session_state.get("tt_uyg", [])
    degisti = json.dumps(kosullar, sort_keys=True, default=str) != json.dumps(uyg, sort_keys=True, default=str)
    if st.button(":material/filter_alt: Uygula" + (" · değişiklik var" if degisti else ""), type="primary" if degisti else "secondary",
                 key="tt_uygula", use_container_width=True):
        st.session_state["tt_uyg"] = uyg = kosullar
    sonuc = TRY.uygula(df, uyg)
    sira = st.selectbox("Sırala", ["Teknik puan", "Sinyal yaşı", "RVOL", "RS", "Değişim", "Hacim", "RSI"], key="tt_sira")
    if sira in sonuc.columns:
        sonuc = sonuc.sort_values(sira, ascending=(sira in ("Sinyal yaşı", "RSI")), na_position="last")
    st.markdown(TS.bb(f"{len(sonuc)} sonuç"), unsafe_allow_html=True)
    if len(sonuc):
        g = sonuc.copy()
        lp = {"BIST": "bist", "ABD": "abd", "Kripto": "kripto"}.get(pz)
        g.insert(0, "Logo", [LG.logo_url(k, lp) if lp else None for k in g["Kod"]])
        for c in [a for a, v in TRY.ALANLAR.items() if v[1] == "sayi" and v[2] == 100]:
            if c in g: g[c] = pd.to_numeric(g[c], errors="coerce") * 100
        _temel = ("Logo", "Kod", "Ad", "Fiyat", "Değişim", "Hacim", "RVOL", "RSI", "ATR %", "Trend", "Teknik puan", "RS")
        goster = [c for c in _temel if c in g] + [k["alan"] for k in uyg if k["alan"] in g and k["alan"] not in _temel] + \
                 [c for c in ("Sinyal yönü", "Sinyal", "Sinyal tarihi", "Sinyal fiyatı", "Sinyal yaşı", "Sinyalden beri",
                              "Harmonik", "Emir bloğu içinde", "Veri zamanı") if c in g and c not in [k["alan"] for k in uyg]]
        sec_ = st.dataframe(g[goster], hide_index=True, use_container_width=True, on_select="rerun", selection_mode="single-row", key="tt_tablo",
                            column_config={"Logo": st.column_config.ImageColumn("", width="small"),
                                           "Fiyat": st.column_config.NumberColumn(format="%.2f"),
                                           "Değişim": st.column_config.NumberColumn("Gün %", format="%+.1f"),
                                           "Hacim": st.column_config.NumberColumn("Hacim", format="compact"),
                                           "RVOL": st.column_config.NumberColumn(format="%.1fx"), "RSI": st.column_config.NumberColumn(format="%.0f"),
                                           "ATR %": st.column_config.NumberColumn(format="%.1f"),
                                           "Teknik puan": st.column_config.ProgressColumn("Puan", min_value=0, max_value=100, format="%.0f"),
                                           "RS": st.column_config.NumberColumn(format="%.0f"),
                                           "Sinyal fiyatı": st.column_config.NumberColumn(format="%.2f"),
                                           "Sinyal yaşı": st.column_config.NumberColumn("Yaş (mum)", format="%d"),
                                           "Sinyalden beri": st.column_config.NumberColumn("Sinyalden %", format="%+.1f")})
        st.caption("Satıra dokunup teknik analizini açabilirsiniz. Sinyal: fırsat motorunun son 60 mumdaki en yeni kurulumu "
                   "(BIST, ABD ve emtiada SAT sinyalleri geçmişte kârsızdı; bilgi amaçlıdır).")
        try:
            rows = sec_.selection.rows
        except Exception:
            rows = []
        if rows:
            kod_s = str(g.iloc[rows[0]]["Kod"])
            tur_s = {"BIST": "Hisse", "ABD": "ABD", "Kripto": "Kripto", "Emtia": "Emtia"}[pz]
            def _tt_ac(k_, t_):
                st.session_state["kk_istek"] = f"{k_}|{t_}|teknik|{dt.datetime.now().timestamp():.0f}"
                st.session_state["_kk_git"] = True
            st.button(f":material/candlestick_chart: {kod_s} teknik analizini aç", type="primary", key="tt_ac", on_click=_tt_ac, args=(kod_s, tur_s))
    with st.expander(":material/bookmark_add: Bu taramayı şablon olarak kaydet"):
        ad_s = st.text_input("Şablon adı", key="tt_ad", placeholder="ör. Benim kırılım taramam")
        if st.button("Kaydet", key="tt_kaydet", disabled=not (ad_s and kosullar)):
            k_ = dict(kayitli); k_[ad_s.strip()[:40]] = [{x: (float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v)
                                                       for x, v in k.items()} for k in kosullar]
            st.query_params["tarama"] = TRY.kodla(k_)
            st.success("Kaydedildi. Şablonlar sayfa adresinde saklanır: bu sayfayı yer imlerine ekleyin ya da ana ekrana yeniden ekleyin.")
        if kayitli:
            sil = st.selectbox("Kayıtlı şablonu sil", ["—"] + list(kayitli), key="tt_sil")
            if sil != "—" and st.button("Sil", key="tt_sil_btn"):
                k_ = dict(kayitli); k_.pop(sil, None)
                if k_: st.query_params["tarama"] = TRY.kodla(k_)
                else: st.query_params.pop("tarama", None)
                st.rerun()


with tab_t:
  t_mod = st.radio("Tarama türü", ["Teknik tarama (kendi filtren)", "Temel tarama (sağlık skoru)"], horizontal=True, key="t_mod")
  if t_mod.startswith("Teknik"):
    teknik_tarayici()
  else:
      st.caption(f"Hisse evreni: {len(EVREN)} BIST hissesi ({EVREN_NOT}). Seçtiğiniz gruptaki hisseleri tarar; sağlık skoru ve potansiyele göre sıralar. "
                 "Hisse sayısına göre 1–5 dakika sürebilir; sonuç en fazla 2 saat saklanır.")
      gruplar = {"Büyük hisseler (30)": bv.BUYUK_HISSELER}
      gruplar.update({f"Sektör: {k}": v for k, v in br.SEKTOR_GRUPLARI.items()})
      gruplar["Bebek şirketler (BIST Halka Arz Endeksi)"] = sorted(HARZ) if HARZ else []
      gruplar[f"Tüm BIST ({len(EVREN)} hisse – 15–30 dk)"] = sorted(EVREN["Kod"])
      gruplar = {k: v for k, v in gruplar.items() if v}
      secim = st.selectbox("Evren", list(gruplar), key="t_grup")
      sirala = st.selectbox("Sırala", ["Sağlık skoru", "Potansiyel", "F/K", "PD/DD", "Temettü verimi", "1Y getiri"], key="t_sira")
      if st.button(":material/search: Taramayı Başlat", type="primary", key="t_btn"):
          with st.spinner(f"{len(gruplar[secim])} hisse taranıyor… Ekranı kapatmayın."):
              try:
                  satirlar, hatalar = tarama(tuple(gruplar[secim]), tuple(PRM.items()), SAAT2, br.SURUM)
                  st.session_state.tarama = (secim, satirlar, hatalar)
              except Exception as e:
                  st.error(f"Tarama yapılamadı: {e}")
      if "tarama" in st.session_state:
          ad_, satirlar, hatalar = st.session_state.tarama
          st.markdown(f"**{ad_}** – {len(satirlar)} hisse")
          tablo_goster(satirlar, sirala)
          if hatalar:
              st.caption("Veri alınamayanlar: " + ", ".join(hatalar))

# ================= BEBEK ŞİRKETLER =================



with tab_b:
    b_mod = st.radio("Kapsam", ["Resmi bebekler", "Genç şirketler", "Küçük şirketler"], horizontal=True, key="b_mod",
                     help="Resmi: son 2 yılda halka arz olup BIST Halka Arz Endeksi'nde (XHARZ) yer alanlar. "
                          "Genç: tüm BIST'te son 5 yılda halka arz olanlar. Küçük: tüm BIST'te piyasa değeri 5 milyar TL altındakiler.")
    MOD = {"Resmi bebekler": "resmi", "Genç şirketler": "genc", "Küçük şirketler": "kucuk"}[b_mod]
    st.caption({"resmi": "Borsa İstanbul'un resmi tanımı: halka arz edilip işlem görmeye başladığı günden itibaren 2 yıl boyunca "
                         "BIST Halka Arz Endeksi'nde (XHARZ) yer alan şirketler.",
                "genc": "Tüm BIST hisseleri içinden son 5 yılda halka arz olan şirketler (resmi bebekler dahil).",
                "kucuk": "Tüm BIST hisseleri içinden piyasa değeri 5 milyar TL'nin altındaki şirketler; yaşına bakılmaz."}[MOD])
    if st.button(":material/school: Şirketleri getir", type="primary", key="b_btn"):
        with st.spinner("Halka arz endeksi, ilk işlem tarihleri ve piyasa değerleri alınıyor…"):
            hedef = list(HARZ) if (HARZ and MOD == "resmi") else list(EVREN["Kod"])
            ilk = ilk_cek(tuple(sorted(hedef)), GUN, br.SURUM) if MOD != "kucuk" else {}
            liste, resmi = EV.bebekler(EVREN, ilk, set(HARZ), resmi_ilk=resmi_ilk_cek(GUN, br.SURUM), mod=MOD)
            st.session_state.bebek = (liste, resmi, len(EVREN), MOD); st.session_state.pop("bebek_derin", None)
    if "bebek" in st.session_state and st.session_state.bebek[3] == MOD:
        liste, resmi, n_ev, _ = st.session_state.bebek
        st.markdown(f"**{len(liste)} şirket** ({n_ev} BIST hissesi içinden)")
        if MOD == "resmi":
            st.caption("Kaynak: " + ("Borsa İstanbul resmi XHARZ bileşen listesi." if resmi else
                       "Resmi liste bu sefer alınamadı; ilk işlem tarihi 2 yıldan yeni olan hisseler seçildi (Yahoo).") + f" Hisse evreni: {EVREN_NOT}")
        if liste:
            dfb = pd.DataFrame(liste)
            for c in ("İlk işlemden getiri", "Zirveden uzaklık"):
                dfb[c] = dfb[c].apply(lambda x: None if x is None or pd.isna(x) else round(x * 100, 1))
            if MOD != "resmi": dfb = dfb.drop(columns=[c for c in ("Endekste kalan (ay)",) if c in dfb])
            st.dataframe(dfb, hide_index=True, use_container_width=True,
                         column_config={"Halka açıklık %": st.column_config.NumberColumn(format="%.1f"),
                                        "İlk işlemden getiri": st.column_config.NumberColumn("İlk işlemden getiri %", format="%.1f"),
                                        "Zirveden uzaklık": st.column_config.NumberColumn("Zirveden %", format="%.1f")})
            st.caption("İlk işlem tarihi ve ilk gün kapanışı Borsa İstanbul'un resmi listesinden alınır (ilk gün kapanışı düzeltilmemiş fiyattır). "
                       "'İlk işlemden getiri' bedelsiz/bölünme düzeltilmiş Yahoo verisinden hesaplanır.")
            n_derin = min(len(liste), 80)
            if len(liste) > n_derin:
                st.caption(f"Derin analiz süre sınırı nedeniyle listedeki ilk {n_derin} şirketi kapsar (resmi/genç: en yeni halka arzlar, küçük: en büyükleri).")
            if st.button(f":material/biotech: Derin analiz: büyüme modeli ve bebek skoru ({n_derin} şirket, {max(2, n_derin // 10)}–{max(4, n_derin // 6)} dk)", key="b_derin"):
                with st.spinner("Şirketlerin finansalları taranıyor ve büyüme modeli kuruluyor… Ekranı kapatmayın."):
                    kodlar = tuple(x["Kod"] for x in liste[:n_derin])
                    sat, hat = tarama(kodlar, tuple(PRM.items()), SAAT2, br.SURUM)
                    sat = EV.bebek_skoru([dict(x) for x in sat])
                    ek = {x["Kod"]: x for x in liste}
                    for x in sat:
                        x.update({k: v for k, v in ek.get(x["Kod"], {}).items() if k not in x})
                        x["Risk notu"] = EV.risk_notlari(x)
                    st.session_state.bebek_derin = (sat, hat)
        if "bebek_derin" in st.session_state:
            sat, hat = st.session_state.bebek_derin
            if sat:
                dfd = pd.DataFrame(sat).sort_values("Bebek skoru", ascending=False, na_position="last")
                for c in ("Reel büyüme", "Çeyrek büyüme (reel)", "Büyüme potansiyeli", "ROE"):
                    if c in dfd: dfd[c] = dfd[c].apply(lambda x: None if x is None or pd.isna(x) else round(x * 100, 1))
                kol = [c for c in ["Kod", "Şirket", "Bebek skoru", "Neden", "Fiyat", "Büyüme adil değeri", "Büyüme potansiyeli",
                                   "Model güveni", "Reel büyüme", "Çeyrek büyüme (reel)", "PEG (reel)", "FD/Satış", "F/K", "Sağlık skoru", "ROE",
                                   "Para akışı", "Borsadaki süre (ay)", "Endekste kalan (ay)", "Risk notu", "Büyüme modeli"] if c in dfd]
                st.markdown(TS.bolum("Bebek skoru sıralaması"), unsafe_allow_html=True)
                st.dataframe(dfd[kol], hide_index=True, use_container_width=True,
                             column_config={"Bebek skoru": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
                                            "Fiyat": st.column_config.NumberColumn(format="%.2f"),
                                            "Büyüme adil değeri": st.column_config.NumberColumn("Büyüme adil değeri", format="%.2f"),
                                            "Büyüme potansiyeli": st.column_config.NumberColumn("Büyüme potansiyeli %", format="%+.1f"),
                                            "Reel büyüme": st.column_config.NumberColumn("Reel büyüme %", format="%+.1f"),
                                            "Çeyrek büyüme (reel)": st.column_config.NumberColumn("Çeyrek reel %", format="%+.1f"),
                                            "PEG (reel)": st.column_config.NumberColumn(format="%.2f"),
                                            "FD/Satış": st.column_config.NumberColumn(format="%.2f"),
                                            "Sağlık skoru": st.column_config.NumberColumn(format="%.2f"),
                                            "F/K": st.column_config.NumberColumn(format="%.1f"),
                                            "ROE": st.column_config.NumberColumn("ROE %", format="%.1f")})
                with st.expander(":material/school: Büyüme şirketi modeli nasıl çalışıyor?"):
                    st.markdown(
                        "Genç ve küçük şirketler çoğu zaman bugünkü kârıyla değil **büyümesiyle** değerlenir. Bu yüzden bu sekmede klasik "
                        "değerleme yerine büyüme şirketlerine uygun üç yöntem birlikte kullanılır. Hepsi **reel** (enflasyondan arındırılmış) "
                        "rakamlarla çalışır; böylece TL'deki yüksek enflasyon büyümeyi olduğundan büyük göstermez.\n\n"
                        "1. **Büyüme İNA (%45):** Son 12 ayın hasılatı 5 yıl boyunca şirketin reel büyümesiyle büyütülür; büyüme her yıl yavaşlayarak "
                        "uzun vadede %2'ye iner. Kâr marjı ölçek büyüdükçe sektör ortalamasına yaklaşır. Büyümek için gereken yatırım düşülür ve "
                        "bugüne indirgenir.\n"
                        "2. **Büyüme ayarlı FD/Satış (%35):** Benzer şirketlerin satışlarına göre değeri, şirketin onlardan ne kadar hızlı ya da yavaş "
                        "büyüdüğüne göre yukarı ya da aşağı düzeltilir.\n"
                        "3. **PEG (%20):** 'Büyüme kadar F/K' kuralı. Kârı reel olarak %20 büyüyen bir şirket için 20x F/K makul sayılır. "
                        "**PEG 1'in altındaysa** şirket büyümesine göre ucuz demektir.\n\n"
                        "**Model güveni:** üç yöntem birbirine yakın sonuç veriyorsa YÜKSEK, aralarında büyük fark varsa ya da sonuçlar uç olduğu için "
                        "sınırlandıysa DÜŞÜK yazar. Düşük güvenli potansiyele temkinli yaklaşın.\n\n"
                        "**Bebek skoru:** reel hasılat büyümesi (%30), sağlık skoru (%25), büyüme potansiyeli (%20), son çeyrek büyümesi (%15) ve "
                        "para akışının (%10), listedeki şirketler içindeki sırasıdır.")
                st.caption("Ayrıntılı rapor için kodu Hisse sekmesine yazın. Genç şirketlerin geçmiş verisi kısa olduğundan tahminler daha belirsizdir. "
                           "Yatırım tavsiyesi değildir.")
            if hat: st.caption("Verisi alınamayanlar: " + ", ".join(hat))

# ================= PORTFÖY =================
import portfoy as PF
PF = importlib.reload(PF)



with tab_sn:
    sanal_islem_sekmesi()

with tab_rh:
    st.caption("İşlem başına ne kadar risk alacağınıza göre kaç adet almanız gerektiğini hesaplar.")
    risk_hesaplayici(st.session_state.get("rh_on"), "rh")


def _ekstre_aktar(varsayilan):
    """Aşama 16: yüklenen ekstredeki BIST hisseleri portföy kutusuna (BIST dışı satırlar korunur)."""
    import ekstre as EK
    d = st.session_state.get("pf_ekstre")
    if d is None: return
    kodlar = {v[0] for v in ARAMA_SECENEK.values() if v[1] == "Hisse"}
    try:
        liste, nasil = EK.coz(d.getvalue(), d.name, kodlar)
    except Exception as e:
        st.session_state["_ekstre_not"] = f"⚠️ Dosya okunamadı: {e}"; return
    if not liste:
        st.session_state["_ekstre_not"] = ("⚠️ Dosyada tanınan bir BIST hissesi bulunamadı. Ekstrenin 'portföy / varlık' sayfasını "
                                           "Excel olarak indirmeyi dene; olmazsa hisseleri kutuya elle yaz.")
        return
    eski = st.session_state.get("pf_metin", varsayilan)
    kalan = [x for x in eski.splitlines() if x.strip() and x.split()[0].upper() not in kodlar]
    st.session_state["pf_metin"] = EK.satirlar(liste) + ("\n" + "\n".join(kalan) if kalan else "")
    st.session_state["_ekstre_not"] = (f"✓ {len(liste)} hisse aktarıldı ({nasil}): " + ", ".join(k for k, _, _ in liste)
                                       + ". Adetleri ekstreyle karşılaştır.")


@st.cache_data(ttl=600, show_spinner=False)
def model_oku(ufuk, zaman):
    import requests
    try: return requests.get(f"https://raw.githubusercontent.com/{REPO}/bulten/model/{ufuk}.json?t={zaman}", timeout=20).json()
    except Exception: return None


with tab_pf:
    with st.expander(":material/donut_large: Model portföyler (ekibin günlük · haftalık · aylık · yıllık portföyleri ve performansı)", expanded=False):
        _pz = st.radio("Piyasa", ["Karma", "BIST", "ABD", "Kripto", "Emtia"], horizontal=True, key="mp_pz")
        _u = st.radio("Ufuk", ["Günlük", "Haftalık", "Aylık", "Yıllık"], index=1, horizontal=True, key="mp_u")
        _d = model_oku({"Günlük": "gunluk", "Haftalık": "haftalik", "Aylık": "aylik", "Yıllık": "yillik"}[_u]
                       + ("" if _pz == "Karma" else "_" + {"BIST": "bist", "ABD": "abd", "Kripto": "kripto", "Emtia": "emtia"}[_pz]), ZAMAN)
        if not _d or not _d.get("aktif"):
            st.info("Model portföy henüz oluşturulmadı; her akşam 20:40'ta güncellenir.")
        else:
            _P = _d["aktif"]; _oz = _d.get("ozet") or {}
            c1, c2, c3 = st.columns(3)
            c1.metric("Getiri (kuruluştan beri, TL)", f"%{(_P.get('getiri') or 0) * 100:+.2f}".replace(".", ","), f"kıyas %{(_P.get('kiyas') or 0) * 100:+.2f}".replace(".", ","))
            c2.metric("Nakit", f"%{_P['nakit'] * 100:.0f}"); c3.metric("Tahmini oynaklık", f"%{(_P.get('vol') or 0) * 100:.0f}")
            st.caption(f"Kuruluş {_P['kurulus'][:10]} · " + " · ".join(f"{k.upper()} %{v * 100:.0f}" for k, v in (_P.get('piyasa') or {}).items() if v))
            st.dataframe(pd.DataFrame([{"Varlık": str(x["kod"]).replace(".US", ""), "Piyasa": x["pz"].upper(), "Ağırlık %": round(x["agirlik"] * 100, 1),
                                        "Nakitsiz %": round((x.get("tam_agirlik") or x["agirlik"]) * 100, 1), "Giriş": x.get("giris"), "Stop": x.get("stop"), "Hedef": x.get("hedef"),
                                        "Getiri %": None if x.get("getiri") is None else round(x["getiri"] * 100, 1), "Neden": x.get("neden")} for x in _P["pozisyonlar"]]),
                         hide_index=True, use_container_width=True)
            for r_ in _P.get("ekip", []):
                st.markdown(f"**{r_['rol']}**: " + " ".join(r_["bulgular"]))
            if _oz.get("donem"):
                st.caption(f"Geçmiş: {_oz['donem']} dönem · toplam %{(_oz.get('toplam') or 0) * 100:+.1f} · kıyas %{(_oz.get('kiyas_toplam') or 0) * 100:+.1f} · "
                           f"kıyası yendiği dönem oranı %{(_oz.get('yenen') or 0) * 100:.0f}")
            st.caption("Ekibin model portföyüdür, yatırım tavsiyesi değildir.")
    st.caption("Elinizdeki hisse, kripto ve emtiaları yazın; portföyün TL değeri, dağılımı, riski (oynaklık, VaR), korelasyonları, "
               "risk katkıları ve teknik görünümü hesaplanır. Her satıra: KOD MİKTAR (isteğe bağlı @ maliyet).")
    varsayilan = st.query_params.get("p", "").replace(";", "\n") or "THYAO 100\nASELS 50\nBTC/TRY 0,01\nGRAMALTIN 10"
    with st.expander(":material/upload_file: Banka / aracı kurum ekstresinden aktar (Excel, CSV, PDF)"):
        st.caption("Bankanın yatırım ekranından indirdiğin portföy ekstresini seç: hisseler ve adetler (varsa ortalama maliyet) okunup "
                   "aşağıdaki kutuya yazılır. Kutudaki kripto ve emtia satırları korunur. Dosya yalnız bu oturumda okunur; "
                   "hiçbir yere kaydedilmez. Aktardıktan sonra kontrol edip **Portföyü analiz et**'e bas.")
        st.file_uploader("Ekstre", type=["xlsx", "xls", "csv", "txt", "pdf"], key="pf_ekstre", label_visibility="collapsed",
                         on_change=_ekstre_aktar, args=(varsayilan,))
        if st.session_state.get("_ekstre_not"): st.caption(st.session_state["_ekstre_not"])
    if "pf_metin" not in st.session_state: st.session_state["pf_metin"] = varsayilan
    pf_metin = st.text_area("Portföy", height=160, key="pf_metin",
                            help="Örnekler: THYAO 1000 @ 280 · BTC/TRY 0,05 · ETH/USDT 1,2 · GRAMALTIN 50 (gram) · ALTIN 2 (ons)")
    if st.button(":material/work: Portföyü analiz et", type="primary", key="pf_btn"):
        try:
            with st.status("Portföy analiz ediliyor… (her varlık için veri çekilir)") as s_:
                st.session_state.pf = portfoy_analiz(pf_metin.strip(), ZAMAN, br.SURUM)
                st.query_params["p"] = ";".join(x.strip() for x in pf_metin.strip().splitlines() if x.strip())
                s_.update(label="Hazır ✓", state="complete", expanded=False)
        except Exception as e:
            st.error(f"Portföy analiz edilemedi: {e}")
    with st.expander(":material/push_pin: Telegram'da kişisel portföy uyarıları"):
        st.caption("Kaydettiğiniz portföy için 30 dakikada bir kontrol yapılır: ters (satış) sinyal, teknik görünümün SAT'a dönmesi, "
                   "destek kırılması, sert düşüş, maliyete göre −%8 zarar / +%15 kâr; kapanışlarda SAT yönlü kurulum ve ilgili haberler "
                   "💼 işaretiyle Telegram'a gelir.")
        try:
            import requests as _rq
            _kay = _rq.get(f"https://raw.githubusercontent.com/{REPO}/main/portfoy.txt?t={ZAMAN}", timeout=15).text
            _kay = "\n".join(x for x in _kay.splitlines() if x.strip() and not x.startswith("#"))
        except Exception:
            _kay = ""
        st.markdown("**Şu an takip edilen:** " + (", ".join(x.split()[0] for x in _kay.splitlines()) if _kay else "henüz yok"))
        try: gh = st.secrets.get("GH_TOKEN", "")
        except Exception: gh = ""
        if gh:
            if st.button(":material/push_pin: Yukarıdaki portföyü Telegram takibine al", key="pf_kaydet"):
                import requests, base64
                u = f"https://api.github.com/repos/{REPO}/contents/portfoy.txt"; hd = {"Authorization": f"Bearer {gh}", "Accept": "application/vnd.github+json"}
                j = requests.get(u, headers=hd, timeout=20).json()
                bas = "\n".join(x for x in base64.b64decode(j["content"]).decode("utf-8").splitlines() if x.startswith("#"))
                yeni = bas + "\n" + pf_metin.strip() + "\n"
                r_ = requests.put(u, headers=hd, json={"message": "Portföy takibi güncellendi", "content": base64.b64encode(yeni.encode()).decode(),
                                                       "sha": j["sha"]}, timeout=20)
                st.success("Kaydedildi; uyarılar en geç 30 dk içinde başlar.") if r_.status_code in (200, 201) else st.error(f"Kaydedilemedi: {r_.text[:200]}")
        else:
            st.info("Uygulamadan kaydetmek için Streamlit ayarlarına GH_TOKEN eklenmeli. O zamana kadar portföyünüzü sohbette yazmanız yeterli.")
    if "pf" in st.session_state:
        r = st.session_state.pf
        c1, c2 = st.columns(2)
        kart(c1, "TOPLAM DEĞER", f"{br.tl(r['toplam'])} TL", f"Getiri: {br.yz(r['getiri'])} · $: {br.yz(r['getiri_usd'])}")
        kart(c2, "YILLIK OYNAKLIK", br.yz(r["vol"]), f"Günlük VaR %95: {br.tl(r['var95_tl'])} TL",
             "#22C55E" if r["vol"] < 0.2 else "#E8B84A" if r["vol"] < 0.35 else "#EF4444")
        st.markdown(f'<div class="kn"><div class="sv-b">PORTFÖY ÖZETİ</div><div class="kn-t">{r["baslik"]}</div>'
                    f'<div class="kn-y">{r["ozet"]}</div></div>', unsafe_allow_html=True)
        st.download_button(":material/download: Portföy PDF raporu", data=r["pdf"], file_name=r["dosya"], mime="application/pdf", type="primary", key="pf_dl")
        t = pd.DataFrame(r["tablo"])
        for c in ("Ağırlık", "Risk katkısı", "Volatilite", "K/Z"):
            t[c] = t[c].apply(lambda x: None if x is None or pd.isna(x) else round(x * 100, 1))
        st.dataframe(t[["Kod", "Tür", "Değer (TL)", "Ağırlık", "Risk katkısı", "Volatilite", "K/Z", "Teknik"]], hide_index=True, use_container_width=True,
                     column_config={"Değer (TL)": st.column_config.NumberColumn(format="%.0f")})
        st.caption("Ağırlık, risk katkısı, volatilite ve K/Z yüzde olarak gösterilir.")
        for g_ in ("g_deger", "g_agirlik", "g_kor"): st.image(r[g_], use_container_width=True)
        if r["hata"]: st.caption("Verisi alınamayanlar: " + ", ".join(r["hata"]))
        # Portföy dengeleme (hızlı uygulamadaki ile aynı kural)
        st.markdown(TS.bb("Portföy dengeleme"), unsafe_allow_html=True)
        st.caption("Satırın sonuna hedef ağırlık yaz (ör. THYAO 1000 @ 280 %30); yazmazsan eşit ağırlık varsayılır. "
                   "Hedefinden bant kadar sapan varlıklar hedefe çekilir; satışlar alımları karşılar. Vergi ve komisyon dahil değildir; öneridir, emir değildir.")
        _bant = st.radio("Bant", ["±3 puan", "±5 puan", "±10 puan"], index=1, horizontal=True, key="pf_bant")
        _sat = [{"kod": x["Kod"], "deger": float(x["Değer (TL)"] or 0), "fiyat": float(x.get("Fiyat (TL)") or 0)} for x in r["tablo"] if x.get("Değer (TL)")]
        if len(_sat) >= 2:
            _D = PF.dengele(_sat, PF.hedefler(pf_metin), bant=int(_bant.split()[0][1:]) / 100)
            st.dataframe(pd.DataFrame([{"Varlık": x["kod"], "Şimdi %": round(x["simdi"] * 100, 1), "Hedef %": round(x["hedef"] * 100, 1),
                                        "Sapma (puan)": round(x["sapma"] * 100, 1), "Öneri": x["yon"] or "–",
                                        "Adet": None if not x["yon"] else round(x["adet"], 4 if x["adet"] < 10 else 0),
                                        "Tutar (TL)": None if not x["yon"] else round(abs(x["islem_tl"]))} for x in _D]),
                         hide_index=True, use_container_width=True)
            if not any(x["yon"] for x in _D): st.caption("Tüm varlıklar hedef bandında: dengelemeye gerek yok.")

# ================= ALARM =================

with tab_al:
    st.caption("Alarmlar 30 dakikada bir otomatik kontrol edilir; tetiklenince Telegram'a bildirim gider (Telegram kuruluysa). "
               "Son tetiklenen alarmlar aşağıda da görünür.")
    son_al, kontrol = alarm_son(ZAMAN)
    if kontrol: st.caption(f"Son kontrol: {kontrol.get('kontrol')} · {kontrol.get('kural')} kural")
    st.markdown(TS.bb("Son alarmlar"), unsafe_allow_html=True)
    if son_al:
        import re as _re, html as _h
        _kart = []
        _ara = st.text_input("Geçmişte ara (kod ya da kelime)", key="al_ara", placeholder="ör. THYAO, harmonik, KAP").strip().upper()
        _liste = [x for x in son_al if not _ara or _ara in x["mesaj"].upper()]
        st.caption(f"Son {len(son_al)} alarm saklanır · {len(_liste)} kayıt gösteriliyor")
        for x in _liste[:60]:
            m_ = x["mesaj"]; link = _re.search(r"⟦(.+?)⟧$", m_); m_ = _re.sub(r"⟦(.+?)⟧$", "", m_).strip()
            ik = m_[:1]; renk = "#22C55E" if ("+" in m_ and "%" in m_) or ik == "🟢" else "#EF4444" if ik in ("🔴", "⛔") or "-%" in m_ else "#E8B84A"
            _kart.append(f'<div class="hb" style="--v:{renk}"><div class="hb-u"><span class="vb-e">{_h.escape(x["zaman"])}</span></div>'
                         f'<div class="hb-b" style="font-size:.9rem">{_h.escape(m_)}</div>'
                         + (f'<a class="hb-l" href="{_h.escape(link.group(1))}" target="_blank" rel="noopener">Habere git ›</a>' if link else "") + "</div>")
        st.markdown("".join(_kart), unsafe_allow_html=True)
    else:
        st.info("Henüz tetiklenen alarm yok.")
    st.markdown(TS.bb("Kurallarım"), unsafe_allow_html=True)
    mevcut = open("alarmlar.txt", encoding="utf-8").read() if os.path.exists("alarmlar.txt") else ""
    import alarm as _AL
    _K = _AL.kurallar(mevcut)
    TUR_AD = {"fiyat": "Fiyat seviyesi", "yuzde": "Günlük % hareket", "rsi": "RSI", "puan": "Teknik puan", "formasyon": "Formasyon / kırılım",
              "kap": "KAP haberi", "otomatik": "Takip listesi (otomatik)", "ema": "EMA kesişimi", "hacim": "Göreli hacim", "fib": "Fibonacci seviyesi",
              "destek": "Destek kırılımı", "direnc": "Direnç kırılımı", "kirilim": "Destek/direnç kırılımı", "fvg": "FVG oluşumu",
              "bos": "BOS / CHoCH", "choch": "CHoCH", "harmonik": "Harmonik formasyon", "sinyal": "Yeni fırsat kurulumu",
              "temel": "Yeni finansal tablo", "takvim": "Ekonomik olay (75 dk önce)", "pfrisk": "Portföy riski"}
    _say = {}
    for k_ in _K: _say[TUR_AD.get(k_["tip"], k_["tip"])] = _say.get(TUR_AD.get(k_["tip"], k_["tip"]), 0) + 1
    st.markdown('<div style="display:flex;flex-wrap:wrap;gap:6px">' + "".join(f'<span class="cip">{t} · {n}</span>' for t, n in _say.items()) + "</div>",
                unsafe_allow_html=True)
    with st.expander(f"Tüm kurallar ({len(_K)})"):
        st.code("\n".join(s for s in mevcut.splitlines() if s.strip() and not s.startswith("#")) or "(kural yok)")
    with st.expander(":material/add: Yeni alarm ekle", expanded=False):
        SECENEK = {
            "Fiyat üstüne çıkınca": ("{k} > {d}", "Fiyat"), "Fiyat altına inince": ("{k} < {d}", "Fiyat"),
            "Günlük % hareket": ("{k} %{d}", "Yüzde (ör. 3)"), "RSI altına inince": ("{k} RSI < {d}", "RSI (ör. 30)"),
            "RSI üstüne çıkınca": ("{k} RSI > {d}", "RSI (ör. 70)"), "Teknik puan üstüne çıkınca": ("{k} PUAN > {d}", "Puan (ör. 70)"),
            "EMA kesişimi": ("{k} EMA {d}", "Hızlı/yavaş (ör. 20/50)"), "Göreli hacim (RVOL)": ("{k} HACIM > {d}", "Kat (ör. 2)"),
            "Fibonacci seviyesine gelince": ("{k} FIB {d}", "Oran (ör. 0.618)"),
            "Destek kırılımı (aşağı)": ("{k} DESTEK", None), "Direnç kırılımı (yukarı)": ("{k} DIRENC", None),
            "Destek veya direnç kırılımı": ("{k} KIRILIM", None), "FVG oluşumu": ("{k} FVG", None), "BOS / CHoCH (yapı kırılımı)": ("{k} BOS", None),
            "Harmonik formasyon tamamlanınca": ("{k} HARMONIK", None), "Yeni fırsat kurulumu (sinyal)": ("{k} SINYAL", None),
            "Yeni formasyon / kırılım": ("{k} FORMASYON", None), "KAP haberi": ("{k} KAP", None),
            "Yeni finansal tablo (temel analiz)": ("{k} TEMEL", None),
            "Ekonomik olay (açıklamadan 75 dk önce)": ("TAKVIM {k}", "Ülke kodu boş = hepsi (ör. USD, TRY)"),
            "Portföy riski (toplam zarar)": ("PORTFOY RISK {d}", "Zarar eşiği % (ör. 10)"),
        }
        tip = st.selectbox("Alarm türü", list(SECENEK), key="al_tip",
                           help="Teknik alarmlar günlük mumla değerlendirilir; mum kapanmadan oluşan durumlar 'kapanış teyidi bekleniyor' notuyla gelir. "
                                "Aynı sinyal aynı gün tekrar gönderilmez.")
        sablon, deger_et = SECENEK[tip]
        kodsuz = tip.startswith("Portföy")
        kod_a = "" if kodsuz else st.text_input("Kod (ör. THYAO, NVDA.US, BTC/USDT, ALTIN, XU100)" if not tip.startswith("Ekonomik") else "Ülke (isteğe bağlı)",
                                                key="al_kod").strip().upper()
        deger = st.text_input(deger_et, key="al_deger").strip().replace(",", ".") if deger_et and not tip.startswith("Ekonomik") else ""
        kural = sablon.format(k=kod_a, d=deger).replace("TAKVIM ", "TAKVIM ").strip()
        gecerli = bool(_AL.kurallar(kural)) and (kodsuz or kod_a or tip.startswith("Ekonomik")) and (not deger_et or deger or tip.startswith("Ekonomik"))
        if kod_a or kodsuz or tip.startswith("Ekonomik"):
            st.code(kural); 
            if not gecerli: st.caption("Kural eksik ya da hatalı; değeri kontrol edin.")
        try: gh = st.secrets.get("GH_TOKEN", "")
        except Exception: gh = ""
        if gh:
            if st.button("Kaydet", disabled=not gecerli, key="al_kaydet", type="primary"):
                import requests, base64
                u = f"https://api.github.com/repos/{REPO}/contents/alarmlar.txt"; hd = {"Authorization": f"Bearer {gh}", "Accept": "application/vnd.github+json"}
                j = requests.get(u, headers=hd, timeout=20).json()
                yeni = base64.b64decode(j["content"]).decode("utf-8").rstrip("\n") + "\n" + kural + "\n"
                r_ = requests.put(u, headers=hd, json={"message": f"Alarm eklendi: {kural}", "content": base64.b64encode(yeni.encode()).decode(), "sha": j["sha"]}, timeout=20)
                st.success("Alarm eklendi; bir sonraki kontrolde (en geç 30 dk) devreye girer.") if r_.status_code in (200, 201) else st.error(f"Kaydedilemedi: {r_.text[:200]}")
        else:
            st.info("Uygulamadan doğrudan kaydetmek için Streamlit ayarlarına GH_TOKEN eklenmeli. Şimdilik yukarıdaki satırı kopyalayıp GitHub'da "
                    "alarmlar.txt dosyasına ekleyebilirsiniz.")

# ================= KARŞILAŞTIR =================


with tab_k:
    st.caption("BIST ve ABD hisselerini (karışık da olabilir) değerleme, kârlılık, büyüme, teknik ve risk açısından yan yana koyar; "
               "her kriterde öne çıkanı işaretler ve sade bir sonuç yazar.")
    _abd = abd_listesi_cek(GUN)
    secenek = bv.arama_secenekleri() + [f"{r.Sembol} — {r.Ad} (ABD)" for r in _abd.itertuples()]
    try:
        secili = st.multiselect("2–3 hisse seçin", secenek, max_selections=3, key="k_sec", accept_new_options=True,
                                placeholder="Şirket adı veya kodu (örn. THYAO, Nvidia)")
    except TypeError:
        secili = st.multiselect("2–3 hisse seçin", secenek, max_selections=3, key="k_sec")
    import bist_abd as _AB
    kodlar = [(_AB.kod_yap(x.split(" — ")[0]) if x.endswith("(ABD)") else bv.secimden_kod(x)) for x in secili]
    if st.button(":material/balance: Karşılaştır", type="primary", disabled=len(kodlar) < 2, key="k_btn"):
        sonuc = {}
        with st.status("Hisseler analiz ediliyor… (hisse başına 30–60 sn)") as s:
            for k in kodlar:
                try:
                    r_ = analiz(k, "", tuple(PRM.items()), ZAMAN, br.SURUM); sonuc[r_["ozet"]["Kod"]] = r_
                except Exception as e:
                    st.warning(f"{k}: {e}")
            s.update(label="Hazır ✓", state="complete", expanded=False)
        st.session_state.kars = sonuc
    if "kars" in st.session_state and len(st.session_state.kars) >= 2:
        S = st.session_state.kars
        cols = st.columns(len(S))
        for c_, (k, r) in zip(cols, S.items()):
            o = r["ozet"]; pt = o.get("Potansiyel")
            kart(c_, k, f"{br.tl(o['Fiyat'])} {r.get('pb', 'TL')}", f"Adil {br.tl(o['Adil değer'])} · {br.yz(pt)}",
                 "#22C55E" if (pt or 0) > 0.1 else "#EF4444" if (pt or 0) < -0.1 else "#E8B84A")
        kriter = [("Potansiyel (adil değere göre)", "Potansiyel", 1, br.yz), ("Finansal sağlık (1–5)", "Sağlık skoru", 1, lambda x: br.ond(x, 2)),
                  ("F/K (düşük = ucuz)", "F/K", -1, br.kat), ("PD/DD (düşük = ucuz)", "PD/DD", -1, br.kat),
                  ("Özkaynak kârlılığı (ROE)", "ROE", 1, br.yz), ("Temettü verimi", "Temettü verimi", 1, br.yz),
                  ("1 yıllık getiri", "1Y getiri", 1, br.yz), ("Teknik puan (günlük)", "_tek", 1, lambda x: f"{x:.0f}")]
        def deger_(r, alan):
            if alan == "_tek": return ((r.get("teknik") or {}).get("G") or (None, None))[1]
            return r["ozet"].get(alan)
        kazan = {k: 0 for k in S}; satirlar_ = {}
        for ad_, alan, yon, fmt in kriter:
            v = {k: deger_(r, alan) for k, r in S.items()}
            gecerli = {k: x for k, x in v.items() if x is not None and (alan not in ("F/K", "PD/DD") or x > 0)}
            en = (max if yon > 0 else min)(gecerli, key=gecerli.get) if len(gecerli) >= 2 else None
            if en: kazan[en] += 1
            satirlar_[ad_] = {k: ("🏆 " if k == en else "") + (fmt(x) if x is not None else "–") for k, x in v.items()}
        satirlar_["Model görüşü"] = {k: r["ozet"].get("Görüş") or "–" for k, r in S.items()}
        satirlar_["Teknik görünüm"] = {k: r["ozet"].get("Teknik") or "–" for k, r in S.items()}
        st.dataframe(pd.DataFrame(satirlar_).T, use_container_width=True)
        # sade sonuç
        sira_ = sorted(kazan.items(), key=lambda x: -x[1])
        def en_iyi(alan, yon):
            v = {k: deger_(r, alan) for k, r in S.items() if deger_(r, alan) is not None and (alan not in ("F/K",) or deger_(r, alan) > 0)}
            return (max if yon > 0 else min)(v, key=v.get) if len(v) >= 2 else None
        c_ = []
        e = en_iyi("Potansiyel", 1)
        if e: c_.append(f"**Değerleme:** modele göre en fazla yukarı potansiyel {e}'de ({br.yz(S[e]['ozet']['Potansiyel'])}).")
        e = en_iyi("ROE", 1)
        if e: c_.append(f"**Kârlılık:** özkaynak kârlılığı en yüksek {e} ({br.yz(S[e]['ozet']['ROE'])}).")
        e = en_iyi("Sağlık skoru", 1)
        if e: c_.append(f"**Finansal sağlık:** en güçlü bilanço ve nakit akışı {e} ({br.ond(S[e]['ozet']['Sağlık skoru'], 2)}/5).")
        e = en_iyi("_tek", 1)
        if e: c_.append(f"**Teknik:** grafikte en güçlü görünüm {e} (puan {deger_(S[e], '_tek'):.0f}).")
        c_.append(f"**Genel:** {sira_[0][0]} {len(kriter)} kriterin {sira_[0][1]} tanesinde önde"
                  + (f"; {sira_[1][0]} {sira_[1][1]} kriterde öne çıkıyor." if len(sira_) > 1 else "."))
        import re as _re
        _sat = ["<div class='kn-s'>• " + _re.sub(r"[*][*](.+?)[*][*]", r"<b>\1</b>", x) + "</div>" for x in c_]
        st.markdown('<div class="kn"><div class="sv-b">SADE SONUÇ</div>' + "".join(_sat) + "</div>", unsafe_allow_html=True)
        st.caption("Karşılaştırma modelin göstergelerine dayanır; şirketlerin farklı sektör ve para biriminde olması kıyası etkileyebilir.")
        rp = radar_png(S)
        if rp:
            st.markdown("**Finansal sağlık profili**"); st.image(rp, use_container_width=True)
        fy = pd.DataFrame({k: r["fiyat"] / r["fiyat"].iloc[0] * 100 for k, r in S.items()}).dropna(how="all")
        st.markdown("**Son 12 ay performans (100 baz)**")
        st.line_chart(fy, height=240)
        for k, r in S.items():
            st.download_button(f":material/download: {k} raporu (PDF)", data=r["pdf"], file_name=r["dosya"], mime="application/pdf", key=f"k_dl_{k}")

# ================= TAKİP =================
with tab_w:
    qp = st.query_params.get("takip", "")
    liste = [x for x in qp.split(",") if x] if qp else []
    st.caption("Takip listeniz sayfa adresinde saklanır. Listeyi değiştirdikten sonra simgeyi ana ekrana "
               "yeniden eklerseniz liste kalıcı olur.")
    yeni = hisse_sec("Listeye ekle", "w_ekle")
    if st.button(":material/add: Listeye Ekle", disabled=not yeni, key="w_btn"):
        if yeni not in liste:
            liste.append(yeni); st.query_params["takip"] = ",".join(liste); st.rerun()
    def _cikar(k):
        yeni_liste = [x for x in liste if x != k]
        st.query_params["takip"] = ",".join(yeni_liste)
    if liste:
        st.markdown("**Takip listeniz** (çıkarmak için dokunun):")
        sutun = st.columns(4)
        for i, k in enumerate(liste):
            sutun[i % 4].button(f":material/close: {k}", key=f"rm_{k}", on_click=_cikar, args=(k,))
        if st.button(":material/refresh: Listeyi Güncelle", type="primary", key="w_tara"):
            with st.spinner("Takip listesi taranıyor…"):
                st.session_state.takip = tarama(tuple(liste), tuple(PRM.items()), SAAT2, br.SURUM)
        if "takip" in st.session_state:
            tablo_goster(st.session_state.takip[0], "Potansiyel")
    else:
        st.info("Henüz takip ettiğiniz hisse yok.")

    st.divider()
    st.markdown(TS.bb("Sabah raporları"), unsafe_allow_html=True)
    klasorler = sorted(glob.glob("raporlar/20*"), reverse=True)
    if klasorler:
        son = klasorler[0]
        st.caption(f"Son üretim: {os.path.basename(son)} · Liste: takip_listesi.txt")
        ozet_dosya = os.path.join(son, "ozet.csv")
        if os.path.exists(ozet_dosya):
            tablo_goster(pd.read_csv(ozet_dosya).to_dict("records"), "Potansiyel")
        for f in sorted(glob.glob(os.path.join(son, "*.pdf"))):
            with open(f, "rb") as fh:
                st.download_button(f":material/download: {os.path.basename(f)}", data=fh.read(), file_name=os.path.basename(f),
                                   mime="application/pdf", key=f"s_{f}")
    else:
        st.caption("Hafta içi her sabah 08:17'de takip_listesi.txt'deki hisseler için raporlar otomatik hazırlanır. "
                   "İlk raporlar oluşunca burada görünecek.")

st.divider()
st.markdown(f'<div class="alt-not">Veriler Yahoo Finance, Binance ve OKX kaynaklıdır, gecikmeli olabilir.<br>Gösterge bazlı otomatik analizdir, yatırım tavsiyesi değildir · Sürüm {br.SURUM}</div>', unsafe_allow_html=True)
