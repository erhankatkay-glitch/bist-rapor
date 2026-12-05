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
            await pg.goto(PWA + "?v=" + str(time.time()) + "#piyasa/radar", timeout=90000)
            await pg.evaluate("localStorage.setItem('kk_rd_pz', JSON.stringify('abd'))")
            await pg.reload(); await pg.wait_for_timeout(9000)
            if await pg.locator("h2:has-text('Bölge radarı')").count(): break
            print("bekleniyor", dene); await pg.wait_for_timeout(30000)
        await pg.screenshot(path="denetim/radar_abd.png")
        print("RADAR", (await pg.locator("#py-ic").inner_text())[:700].replace("\n", " | "))
        d = pg.locator("details:has-text('geçmiş testi')")
        if await d.count():
            await d.first.locator("summary").click(); await pg.wait_for_timeout(500); await d.first.scroll_into_view_if_needed()
            await d.first.screenshot(path="denetim/radar_test.png"); print("TEST", (await d.first.inner_text())[:600].replace("\n", " | "))
        await br.close()
asyncio.run(main())
print("bitti")
