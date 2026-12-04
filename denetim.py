# Görsel denetim: grafikte imleç bir mumun üstündeyken OHLC satırı (PWA, iPhone boyutu)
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
        for dene in range(12):   # GitHub Pages yeni sürümü yayınlayana dek bekle
            await pg.goto(PWA + "?v=" + str(time.time()) + "#g/XU100", timeout=90000); await pg.wait_for_timeout(9000)
            if await pg.locator(".tv-ohlc").count(): break
            print("ohlc yok, bekleniyor", dene); await pg.wait_for_timeout(30000)
        await pg.screenshot(path="denetim/ohlc_son.png")
        k = await pg.locator("#tv-kutu").bounding_box()
        await pg.mouse.move(k["x"] + k["width"] * 0.45, k["y"] + 200); await pg.wait_for_timeout(800)
        await pg.screenshot(path="denetim/ohlc_imlec.png")
        print("ohlc metni:", await pg.locator(".tv-ohlc").inner_text())
        await pg.goto(PWA + "?v=2#g/BTCUSDT", timeout=90000); await pg.wait_for_timeout(9000)
        k = await pg.locator("#tv-kutu").bounding_box()
        if k: await pg.mouse.move(k["x"] + k["width"] * 0.6, k["y"] + 180); await pg.wait_for_timeout(800)
        await pg.screenshot(path="denetim/ohlc_btc.png")
        await br.close()
asyncio.run(main())
print("bitti")
