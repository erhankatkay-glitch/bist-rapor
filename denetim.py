# Görsel denetim: Binance ve OKX engelli telefon (istekler anında başarısız) — iPhone Safari
import subprocess, sys, os, asyncio, time
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=True)
subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "webkit"], check=True)
from playwright.async_api import async_playwright
PWA = "https://erhankatkay-glitch.github.io/bist-rapor/index.html"
os.makedirs("denetim", exist_ok=True)
async def main():
    async with async_playwright() as p:
        br = await p.webkit.launch(); ctx = await br.new_context(**p.devices["iPhone 13"], service_workers="block")
        await ctx.route(lambda u: not any(h in u for h in ("github.io", "githubusercontent.com", "jsdelivr")), lambda r: r.abort())
        import re as _re
        try:
            async def wsk(ws): await ws.close()
            await ctx.route_web_socket(_re.compile(".*"), wsk); print("WS engeli etkin")
        except Exception as x: print("WS engeli yok", x)
        pg = await ctx.new_page(); pg.on("pageerror", lambda e: print("HATA", e))
        for dene in range(8):
            await pg.goto(PWA + "?v=" + str(time.time()), timeout=90000, wait_until="domcontentloaded"); await pg.wait_for_timeout(6000)
            if "v103" in (await pg.locator("#tani-surum").inner_text() if await pg.locator("#tani-surum").count() else ""): break
            print("bekleniyor", dene); await pg.wait_for_timeout(30000)
        await pg.locator("button:has-text('Kripto')").first.click(); await pg.wait_for_timeout(25000)
        t = await pg.locator("body").inner_text(); i = t.find("ANA GÖSTERGELER"); print("ANA", t[i:i + 260].replace("\n", " | "))
        await pg.locator("#tani-btn").click(); await pg.wait_for_timeout(30000)
        print("TANI", (await pg.locator("#tani-ic").inner_text()).replace("\n", " | ")[:1500])
        await pg.goto(PWA + "?v=" + str(time.time()) + "#g/BTCUSDT", timeout=90000); await pg.wait_for_timeout(15000)
        await pg.screenshot(path="denetim/grafik_engelli.png")
        print("GRAFIK", (await pg.locator("body").inner_text())[:300].replace("\n", " | "))
        await pg.goto(PWA + "?v=" + str(time.time()) + "#portfoy/oto", timeout=90000); await pg.wait_for_timeout(8000)
        await pg.locator("button:has-text('Oto hesap')").first.click(); await pg.wait_for_timeout(4000)
        d = pg.locator("details:has-text('Kripto vadeli')"); await d.first.locator("summary").click(); await pg.wait_for_timeout(12000)
        print("OTO", (await d.first.inner_text())[300:700].replace("\n", " | "))
        await br.close()
asyncio.run(main())
print("bitti")
