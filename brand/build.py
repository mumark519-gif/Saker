"""Builds every Saker logo file (web, desktop, Store, Chrome, Android, email) from the one drawing below.

Run after changing the logo:  python brand/build.py   (needs rsvg-convert and Pillow)
Browsers keep icons for a year: when the look changes, raise VERSION and update the paths that use it
(git grep saker-v3). The Windows installer's window has its own script: code/apps/desktop/src-tauri/installer/art.py.
"""
import io
import shutil
import subprocess
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
VERSION = "v3"
CREAM = "#f8f7ec"
GREEN = "#239e77"  # one flat green, where a gradient can't be used
S = ('<path d="M16 6.5A9.5 9.5 0 0 0 6.5 16h4.7a4.8 4.8 0 0 1 4.8-4.8h9.5V6.5z"/>'
     '<path d="M16 25.5A9.5 9.5 0 0 0 25.5 16h-4.7a4.8 4.8 0 0 1-4.8 4.8H6.5v4.7z"/>')
GRADIENT = ('<radialGradient id="g" gradientUnits="userSpaceOnUse" cx="13.8" cy="12.8" r="27.7">'
            '<stop stop-color="#35af88"/><stop offset=".28" stop-color="#2fa982"/><stop offset=".58" stop-color="#259f78"/>'
            '<stop offset="1" stop-color="#1e9871"/></radialGradient>')


def logo(share=19 / 32, radius=8.0, pad=0.0, flat=False) -> str:
    """The S on its green tile. share: how much of the tile the S fills; radius: corners (0 = square);
    pad: empty space around the tile, as a share of the picture."""
    k = share * 32 / 19
    box = 32 / (1 - 2 * pad)
    off = (32 - box) / 2
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{off:g} {off:g} {box:g} {box:g}">'
            + ("" if flat else f"<defs>{GRADIENT}</defs>")
            + f'<rect width="32" height="32" rx="{radius:g}" fill="{GREEN if flat else "url(#g)"}"/>'
            f'<g fill="{CREAM}" transform="translate(16 16) scale({k:.4f}) translate(-16 -16)">{S}</g></svg>')


def mark(color: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="6.5 6.5 19 19"><g fill="{color}">{S}</g></svg>'


def png(svg: str, size: int, opaque=False) -> Image.Image:
    out = subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size)], input=svg.encode(), capture_output=True, check=True)
    return Image.open(io.BytesIO(out.stdout)).convert("RGB" if opaque else "RGBA")


def tile(size: int, pad=0.0) -> Image.Image:
    """Small icons get a bigger S so it stays readable."""
    return png(logo(19 / 32 if size <= 64 else 0.54, pad=pad), size)


def save(image: Image.Image, path: str, **options) -> None:
    target = ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, **options)


def ico(path: str, sizes: list[int], pad=0.0) -> None:
    images = [tile(s, pad) for s in sizes]
    save(images[-1], path, format="ICO", sizes=[(s, s) for s in sizes], append_images=images[:-1])


def main() -> None:
    # Master files, for people: hand these to anyone who needs the logo.
    (HERE / "saker-logo.svg").write_text(logo(0.41, 0) + "\n")
    (HERE / "saker-app-icon.svg").write_text(logo(0.54) + "\n")
    (HERE / "saker-mark-cream.svg").write_text(mark(CREAM) + "\n")
    (HERE / "saker-mark-green.svg").write_text(mark(GREEN) + "\n")
    save(png(logo(0.41, 0), 1024, opaque=True), "brand/saker-logo-1024.png")

    for web in ("work/frontend/public", "code/apps/web/public"):
        square = png(logo(0.54, 0), 180, opaque=True)
        for prefix in (f"{web}/brand/saker-{VERSION}-", f"{web}/"):
            (ROOT / f"{prefix}favicon.svg").write_text(logo() + "\n")
            ico(f"{prefix}favicon.ico", [16, 32, 48])
            for size in (32, 48, 96):
                save(tile(size), f"{prefix}favicon-{size}.png")
            for size in (192, 512):
                save(tile(size), f"{prefix}icon-{size}.png")
            save(square, f"{prefix}apple-touch-icon.png")
        save(png(logo(0.5, 0), 512, opaque=True), f"{web}/brand/saker-{VERSION}-icon-maskable-512.png")
        # Emails sent before the logo changed still point here.
        save(tile(192), f"{web}/brand/saker-v2-icon-192.png")

    brand = "code/apps/web/public/brand"
    shutil.copy(HERE / "saker-logo-1024.png", ROOT / brand / "saker-email-avatar.png")
    (ROOT / brand / "saker-bimi.svg").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" version="1.2" baseProfile="tiny-ps" viewBox="-6 -6 44 44" width="96" height="96">\n'
        "  <title>Saker</title>\n  <desc>Saker logo: two cream curved shapes that make an S, on green</desc>\n"
        f'  <rect x="-6" y="-6" width="44" height="44" fill="{GREEN}"/>\n'
        f'  <g fill="{CREAM}">{S}</g>\n</svg>\n')

    desktop = "code/apps/desktop/src-tauri/icons"
    for path in sorted((ROOT / desktop).glob("*.png")):
        save(tile(Image.open(path).width, pad=1 / 16), str(path.relative_to(ROOT)))
    ico(f"{desktop}/icon.ico", [16, 24, 32, 48, 64, 256], pad=1 / 32)
    # Two sizes share 1024 px art; Pillow writes the rest of the sizes itself.
    save(tile(1024, pad=1 / 16), f"{desktop}/icon.icns", append_images=[tile(s, pad=1 / 16) for s in (16, 32, 64, 128, 256, 512)])

    for path in sorted((ROOT / "code/apps/desktop/msix/Assets").glob("*.png")):
        width, height = Image.open(path).size
        if width == height:
            save(tile(width, pad=1 / 16), str(path.relative_to(ROOT)))
        else:
            wide = Image.new("RGBA", (width, height), "#262624")
            icon = tile(84)
            wide.alpha_composite(icon, ((width - 84) // 2, (height - 84) // 2))
            save(wide, str(path.relative_to(ROOT)))

    for size in (16, 32, 48, 128):
        save(tile(size), f"work/chrome-extension/icons/icon-{size}.png")
    res = "android/app/src/main/res"
    for name, size in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192)):
        save(tile(size), f"{res}/mipmap-{name}/ic_launcher.png")
    save(tile(512), "android/store/icon-512.png")


if __name__ == "__main__":
    main()
