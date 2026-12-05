# Görsel denetim: iPhone Safari (WebKit) ile ana ekran kripto fiyatları ve oto hesap canlı akışı
import subprocess, sys, os, asyncio, time
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=True)
subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "webkit", "chromium"], check=True)
from playwright.async_api import async_playwright
PWA = "https://erhankatkay-glitch.github.io/bist-rapor/index.html"
os.makedirs("denetim", exist_ok=True)
async def main():
    async with async_playwright() as p:
        for ad, tur in (("webkit", p.webkit), ("chromium", p.chromium)):
            br = await tur.launch()
            ctx = await br.new_context(**p.devices["iPhone 13"]) if ad == "webkit" else await br.new_context(viewport={"width": 390, "height": 844})
            pg = await ctx.new_page()
            pg.on("pageerror", lambda e, ad=ad: print(ad, "HATA", e))
            pg.on("console", lambda m, ad=ad: print(ad, "KONSOL", m.type, m.text[:200]) if m.type == "error" else None)
            await pg.goto(PWA + "?v=" + str(time.time()), timeout=90000); await pg.wait_for_timeout(15000)
            await pg.screenshot(path=f"denetim/ana_{ad}.png")
            try:
                await pg.locator("button:has-text('Kripto')").first.click(); await pg.wait_for_timeout(4000)
            except Exception as x: print(ad, "kripto çipi yok", x)
            t = await pg.locator("body").inner_text()
            i = t.find("ANA GÖSTERGELER"); print(ad, "ANA", t[i:i + 400].replace("\n", " | "))
            await pg.wait_for_timeout(8000); t = await pg.locator("body").inner_text(); i = t.find("ANA GÖSTERGELER"); print(ad, "ANA2", t[i:i + 400].replace("\n", " | "))
            await pg.goto(PWA + "?v=" + str(time.time()) + "#portfoy/oto", timeout=90000); await pg.wait_for_timeout(8000)
            await pg.locator("button:has-text('Oto hesap')").first.click(); await pg.wait_for_timeout(4000)
            d = pg.locator("details:has-text('Kripto vadeli')")
            if await d.count():
                await d.first.locator("summary").click(); await pg.wait_for_timeout(2000)
                a = (await d.first.inner_text())[300:600].replace("\n", " | "); await pg.wait_for_timeout(10000)
                b = (await d.first.inner_text())[300:600].replace("\n", " | ")
                print(ad, "OTO1", a); print(ad, "OTO2", b)
                await d.first.screenshot(path=f"denetim/oto_{ad}.png")
            await br.close()
asyncio.run(main())
print("bitti")
