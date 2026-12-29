"""Draws the Windows installer's window (setup-100.bmp … setup-200.bmp, one per display scale).

Run from this folder after changing the look:  python art.py   (needs playwright and Pillow)
"""
import base64
import io
import os
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
FONT = HERE.parents[2] / "web/node_modules/@fontsource-variable/schibsted-grotesk/files/schibsted-grotesk-latin-wght-normal.woff2"
MARK = '<path d="M16 6.5A9.5 9.5 0 0 0 6.5 16h4.7a4.8 4.8 0 0 1 4.8-4.8h9.5V6.5z"/><path d="M16 25.5A9.5 9.5 0 0 0 25.5 16h-4.7a4.8 4.8 0 0 1-4.8 4.8H6.5v4.7z"/>'
HTML = f"""<style>
@font-face {{ font-family: S; src: url(data:font/woff2;base64,{base64.b64encode(FONT.read_bytes()).decode()}); font-weight: 400 900 }}
* {{ margin: 0 }}
body {{ width: 400px; height: 280px; overflow: hidden; text-align: center; font-family: S; color: #faf9f5;
  background: radial-gradient(280px 180px at 50% 0, #22382f, #262624) }}
svg {{ width: 72px; margin-top: 44px }}
h1 {{ font-size: 21px; font-weight: 640; letter-spacing: -.2px; margin-top: 18px }}
p {{ font-size: 13.5px; color: #b8b5ab; margin-top: 7px }}
</style><svg viewBox="0 0 32 32"><defs><radialGradient id="sg" gradientUnits="userSpaceOnUse" cx="13.8" cy="12.8" r="27.7"><stop stop-color="#35af88"/><stop offset=".28" stop-color="#2fa982"/><stop offset=".58" stop-color="#259f78"/><stop offset="1" stop-color="#1e9871"/></radialGradient></defs><rect width="32" height="32" rx="8" fill="url(#sg)"/><g fill="#f8f7ec">{MARK}</g></svg>
<h1>Installing Saker</h1><p>It opens by itself when it's ready.</p>"""

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.getenv("E2E_CHROME_PATH") or None, args=["--no-sandbox"])
    for percent in (100, 125, 150, 175, 200):
        page = browser.new_page(viewport={"width": 400, "height": 280}, device_scale_factor=percent / 100)
        page.set_content(HTML)
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(200)
        Image.open(io.BytesIO(page.screenshot())).convert("RGB").save(HERE / f"setup-{percent}.bmp")
    browser.close()
