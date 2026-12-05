# Görsel denetim: Piyasa › Uzman ekibi › Eğitim ve ekiplerin karnesi (iPhone boyutu)
import subprocess, sys, os, asyncio, time
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=True)
subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "chromium"], check=True)
from playwright.async_api import async_playwright
PWA = "https://erhankatkay-glitch.github.io/bist-rapor/index.html"
os.makedirs("denetim", exist_ok=True)
async def main():
    async with async_playwright() as p:
        br = await p.chromium.launch()
        pg = await (await br.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)).new_page(); pg.on("pageerror", lambda e: print("HATA", e))
        for dene in range(10):
            await pg.goto(PWA + "?v=" + str(time.time()) + "#piyasa/ekip10", timeout=90000)
            await pg.evaluate("localStorage.setItem('kk_ek10_pz', JSON.stringify('kripto'))")
            await pg.reload(); await pg.wait_for_timeout(8000)
            d = pg.locator("details:has-text('Süpürme kurulumları')")
            if await d.count(): break
            print("bekleniyor", dene); await pg.wait_for_timeout(30000)
        await d.first.locator("summary").click(); await pg.wait_for_timeout(600); await d.first.scroll_into_view_if_needed()
        await d.first.screenshot(path="denetim/kurulum_kripto.png"); print("KURULUM", (await d.first.inner_text())[:600].replace("\n", " | "))
        e = pg.locator("details:has-text('Eğitim ve ekiplerin karnesi')"); await e.first.locator("summary").click(); await pg.wait_for_timeout(600)
        await e.first.screenshot(path="denetim/egitim_kripto.png"); print("EGITIM", (await e.first.inner_text())[:900].replace("\n", " | "))
        await pg.goto(PWA + "?v=" + str(time.time()) + "#v/BTC%2FUSDT", timeout=90000); await pg.wait_for_timeout(9000)
        u = pg.locator("details:has-text('uzmanın puanları')")
        if await u.count():
            await u.first.locator("summary").click(); await pg.wait_for_timeout(500); await u.first.scroll_into_view_if_needed()
            await u.first.screenshot(path="denetim/btc_uzman.png"); print("BTC", (await u.first.inner_text())[:900].replace("\n", " | "))
        await br.close()
asyncio.run(main())
print("bitti")
