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
        for dene in range(4):
            await pg.goto(PWA + "?v=" + str(time.time()) + "#portfoy/oto", timeout=90000)
            await pg.evaluate("localStorage.setItem('kk_oto_kaynak', JSON.stringify('firsat'))")
            await pg.reload(); await pg.wait_for_timeout(9000)
            await pg.locator("button:has-text('Oto hesap')").first.click(); await pg.wait_for_timeout(5000)
            d = pg.locator("details:has-text('ABD · 1.000')")
            if await d.count() and "cp-mark" in (await d.first.inner_html()): break
            print("bekleniyor", dene, (await pg.locator("main, body").first.inner_text())[:300].replace("\n", " | "))
            await pg.screenshot(path="denetim/sayfa.png"); await pg.wait_for_timeout(20000)
        await d.first.locator("summary").click(); await pg.wait_for_timeout(1000)
        b = pg.locator("details:has-text('BIST · 100.000')"); await b.first.scroll_into_view_if_needed(); await b.first.screenshot(path="denetim/bist_canli.png"); print("BIST", (await b.first.inner_text())[:500].replace("\n", " | "))
        a1 = (await d.first.inner_text())[:400].replace("\n", " | "); await pg.wait_for_timeout(12000)
        await d.first.scroll_into_view_if_needed(); print("ONCE", a1)
        await d.first.screenshot(path="denetim/canli_kart.png"); print("VADELI", (await d.first.inner_text())[:900].replace("\n", " | "))
        await br.close()
asyncio.run(main())
print("bitti")
