# Görsel denetim: Binance'e ulaşılamayan telefon (istekler askıda) — ana ekran kripto OKX yedeğiyle dolmalı
import subprocess, sys, os, asyncio, time
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=True)
subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "webkit"], check=True)
from playwright.async_api import async_playwright
PWA = "https://erhankatkay-glitch.github.io/bist-rapor/index.html"
os.makedirs("denetim", exist_ok=True)
async def main():
    async with async_playwright() as p:
        br = await p.webkit.launch(); ctx = await br.new_context(**p.devices["iPhone 13"], service_workers="block")
        askida = []
        async def as_(route): askida.append(route)          # yanıt verme: istek askıda kalsın
        await ctx.route("**/*binance*/**", as_)
        pg = await ctx.new_page(); pg.on("pageerror", lambda e: print("HATA", e))
        for dene in range(8):
            await pg.goto(PWA + "?v=" + str(time.time()), timeout=90000, wait_until="domcontentloaded"); await pg.wait_for_timeout(6000)
            if "v100" in (await pg.locator("#tani-surum").inner_text() if await pg.locator("#tani-surum").count() else ""): break
            print("bekleniyor", dene); await pg.wait_for_timeout(30000)
        await pg.locator("button:has-text('Kripto')").first.click(); await pg.wait_for_timeout(15000)
        t = await pg.locator("body").inner_text(); i = t.find("ANA GÖSTERGELER"); print("ANA", t[i:i + 300].replace("\n", " | "))
        await pg.wait_for_timeout(8000); t = await pg.locator("body").inner_text(); i = t.find("ANA GÖSTERGELER"); print("ANA2", t[i:i + 300].replace("\n", " | "))
        print("askıda kalan binance isteği:", len(askida))
        await pg.screenshot(path="denetim/ana_engelli.png")
        await br.close()
asyncio.run(main())
print("bitti")
