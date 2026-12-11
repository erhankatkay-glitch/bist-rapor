# -*- coding: utf-8 -*-
"""Uygulamanın grafiklerini gerçek tarayıcıda açıp ekran görüntüsü alır (yalnız denetim). FiboAyna şifresi FIBO_SIFRE'den
tarayıcıya verilir; görüntüler fibo_yukle ile ŞİFRELENİP yayınlanır (açık depoda düz görüntü kalmaz).
Kullanım: python araclar/grafik_goruntu.py <cikti_klasoru> <hash> [<hash> ...]   ör. "v/SOL/USDT" "v/THYAO" "g/XU100" """
import asyncio, json, os, sys
from playwright.async_api import async_playwright


async def main(cikti, hashler):
    os.makedirs(cikti, exist_ok=True); log = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c = await b.new_context(service_workers="block", viewport={"width": 390, "height": 844}, device_scale_factor=2)
        sif = os.environ.get("FIBO_SIFRE", "")
        await c.add_init_script(f"try{{localStorage.setItem('kk_fibo_sifre', {json.dumps(json.dumps(sif))});localStorage.setItem('kk_grafik_tf','\"G\"')}}catch(e){{}}")
        pg = await c.new_page()
        pg.on("pageerror", lambda e: log.append("PAGEERR " + str(e)[:300]))
        pg.on("console", lambda m: m.type in ("error", "warning") and log.append(m.type.upper() + " " + m.text[:200]))
        for i, h in enumerate(hashler):
            await pg.goto("http://localhost:8765/#" + h); await pg.wait_for_timeout(14000)
            await pg.screenshot(path=os.path.join(cikti, f"{i:02d}_{h.replace('/', '_')}.png"), full_page=True)
            try:
                el = await pg.query_selector("#tv-sar")
                if el: await el.screenshot(path=os.path.join(cikti, f"{i:02d}_{h.replace('/', '_')}_grafik.png"))
            except Exception as x: log.append("grafik " + str(x)[:100])
        await b.close()
    open(os.path.join(cikti, "log.txt"), "w").write("\n".join(log) or "hata yok")
    print("\n".join(log) or "hata yok")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2:]))
