"""Compose docs/overview.png for the README from the demo's real outputs. Run demo.py first."""
import pathlib
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = pathlib.Path(__file__).parent
BATCH = HERE / "demo-scans" / "17OCT2026"
W, H = 1600, 840


def font(names, size):
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            pass
    return ImageFont.load_default()


UI = ("segoeui.ttf", "arial.ttf")
UIB = ("segoeuib.ttf", "arialbd.ttf")
MONO = ("consola.ttf", "cour.ttf")

img = Image.new("RGB", (W, H), (240, 242, 246))
d = ImageDraw.Draw(img)
d.rectangle([0, 0, W, 96], fill=(18, 32, 61))
d.text((48, 26), "ghf-split", font=font(UIB, 38), fill="white")
d.text((250, 38), "scanned maintenance packets in, one named PDF per work package out", font=font(UI, 22), fill=(186, 200, 226))


def card(box, title):
    x0, y0, x1, y1 = box
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([x0 + 4, y0 + 8, x1 + 4, y1 + 8], 14, fill=(0, 0, 0, 55))
    img.paste(shadow.filter(ImageFilter.GaussianBlur(10)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(10)))
    d.rounded_rectangle(box, 14, fill="white", outline=(214, 218, 228))
    d.text((x0 + 24, y0 + 16), title, font=font(UIB, 22), fill=(18, 32, 61))


# left: the contact sheet a person reads to type the handwritten date
card((48, 130, 928, 800), "1  Review: contact sheet for packet GH 900001")
sheet = Image.open(HERE / "docs" / "contact-sheet.png").convert("RGB")
sw = 832
sheet = sheet.resize((sw, int(sheet.height * sw / sheet.width)), Image.LANCZOS)
img.paste(sheet, (72, 180))
d.rectangle([72, 180, 72 + sw, 180 + sheet.height], outline=(190, 196, 210))

# right top: terminal with the real output file names
card((968, 130, 1552, 430), "2  Split and verify")
d.rounded_rectangle([992, 184, 1528, 406], 8, fill=(22, 27, 38))
mono = font(MONO, 17)
out = sorted(p.name for p in (BATCH / "SPLIT").glob("*.pdf"))
lines = [("$ python ghf_pipeline.py split 17OCT2026", (140, 200, 255))]
lines += [("OK " + n, (150, 230, 160)) for n in out]
lines += [("$ python ghf_pipeline.py verify 17OCT2026", (140, 200, 255)), (f"verify OK {len(out)} files, 8/8 pages", (150, 230, 160))]
y = 204
for t, c in lines:
    while len(t) > 52:
        d.text((1008, y), t[:52], font=mono, fill=c); t = "  " + t[52:]; y += 26
    d.text((1008, y), t, font=mono, fill=c); y += 30

# right bottom: the flow
card((968, 458, 1552, 800), "How it runs")
steps = [("detect", "OCR each page, group packets"), ("review", "person types the handwritten date"),
         ("confirm", "refuses a missing or invalid date"), ("split", "one PDF per packet, never overwrites"),
         ("verify", "file count and page totals add up")]
for i, (a, b) in enumerate(steps):
    y = 524 + i * 54
    d.ellipse([996, y, 1030, y + 34], fill=(18, 32, 61))
    d.text((1013, y + 17), str(i + 1), font=font(UIB, 18), fill="white", anchor="mm")
    d.text((1050, y + 2), a, font=font(UIB, 20), fill=(18, 32, 61))
    d.text((1150, y + 4), b, font=font(UI, 18), fill=(80, 88, 104))

out_png = HERE / "docs" / "overview.png"
img.save(out_png)
print(out_png)
