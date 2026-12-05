# Görsel denetim: iPhone Safari (WebKit) bağlantı testi ekranı
import subprocess, sys, os, asyncio, time
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=True)
subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "webkit"], check=True)
from playwright.async_api import async_playwright
PWA = "https://erhankatkay-glitch.github.io/bist-rapor/index.html"
os.makedirs("denetim", exist_ok=True)
async def main():
    async with async_playwright() as p:
        br = await p.webkit.launch(); pg = await (await br.new_context(**p.devices["iPhone 13"])).new_page()
        pg.on("pageerror", lambda e: print("HATA", e))
        for dene in range(8):
            await pg.goto(PWA + "?v=" + str(time.time()), timeout=90000); await pg.wait_for_timeout(8000)
            if await pg.locator("#tani-btn").count(): break
            print("bekleniyor", dene); await pg.wait_for_timeout(30000)
        await pg.locator("#tani-btn").click(); await pg.wait_for_timeout(25000)
        print("TANI", (await pg.locator("#tani-ic").inner_text()).replace("\n", " | "))
        await pg.screenshot(path="denetim/tani.png")
        await br.close()
asyncio.run(main())
print("bitti")
