"""Compose docs/overview.png for the README from the demo's real outputs. Run demo.py first."""
import pathlib
from PIL import Image, ImageDraw, ImageFont, ImageFilter

HERE = pathlib.Path(__file__).parent
BATCH = HERE / "demo-scans" / "17OCT2026"
W, H = 1600, 1040
OFF = 200  # height of the before/after band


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
d.text((250, 38), "scanned maintenance packets in, one named, verified PDF per job out", font=font(UI, 22), fill=(186, 200, 226))


def card(box, title):
    x0, y0, x1, y1 = box
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([x0 + 4, y0 + 8, x1 + 4, y1 + 8], 14, fill=(0, 0, 0, 55))
    img.paste(shadow.filter(ImageFilter.GaussianBlur(10)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(10)))
    d.rounded_rectangle(box, 14, fill="white", outline=(214, 218, 228))
    d.text((x0 + 24, y0 + 16), title, font=font(UIB, 22), fill=(18, 32, 61))


out_names = sorted(p.name for p in (BATCH / "SPLIT").glob("*.pdf"))
# before / after band
card((48, 124, 1552, 124 + OFF - 24), "Before and after")
TINTS = {"w": (255, 255, 255), "p": (255, 204, 217), "g": (204, 255, 204)}
pages = [("w", 1), ("p", 1), ("g", 1), ("w", 1), ("g", 2), ("w", 3), ("p", 3), ("g", 3)]
x = 80
d.text((80, 190), "One scan, 8 pages, two jobs mixed together", font=font(UI, 18), fill=(80, 88, 104))
for t, job in pages:
    wide = job == 2
    w, h = (56, 40) if wide else (34, 48)
    d.rectangle([x, 222 + (48 - h), x + w, 270], fill=TINTS[t], outline=(130, 136, 150))
    x += w + 8
d.polygon([(470, 232), (520, 232), (520, 218), (556, 245), (520, 272), (520, 258), (470, 258)], fill=(18, 32, 61))
d.text((590, 190), "Two files, named from the fields on the forms and checked", font=font(UI, 18), fill=(80, 88, 104))
for i, n in enumerate(out_names):
    d.rounded_rectangle([590, 218 + i * 36, 1500, 248 + i * 36], 6, fill=(232, 240, 255), outline=(170, 190, 225))
    d.text((606, 233 + i * 36), n, font=font(MONO, 16), fill=(18, 32, 61), anchor="lm")

# left: the contact sheet a person reads to type the handwritten date
card((48, 130 + OFF, 928, 800 + OFF), "1  Confirm: the contact sheet for packet GH 900001")
sheet = Image.open(HERE / "demo-scans" / "17OCT2026" / "review" / "packet_001.png").convert("RGB")
sw = 832
sheet = sheet.resize((sw, int(sheet.height * sw / sheet.width)), Image.LANCZOS)
img.paste(sheet, (72, 180 + OFF))
d.rectangle([72, 180 + OFF, 72 + sw, 180 + OFF + sheet.height], outline=(190, 196, 210))

# right top: terminal with the real output file names
card((968, 130 + OFF, 1552, 430 + OFF), "2  Split and verify")
d.rounded_rectangle([992, 184 + OFF, 1528, 406 + OFF], 8, fill=(22, 27, 38))
mono = font(MONO, 17)
out = sorted(p.name for p in (BATCH / "SPLIT").glob("*.pdf"))
lines = [("$ python ghf_pipeline.py split 17OCT2026", (140, 200, 255))]
lines += [("OK " + n, (150, 230, 160)) for n in out]
lines += [("$ python ghf_pipeline.py verify 17OCT2026", (140, 200, 255)), (f"verify OK {len(out)} files, 8/8 pages", (150, 230, 160))]
y = 204 + OFF
for t, c in lines:
    while len(t) > 52:
        d.text((1008, y), t[:52], font=mono, fill=c); t = "  " + t[52:]; y += 26
    d.text((1008, y), t, font=mono, fill=c); y += 30

# right bottom: the flow
card((968, 458 + OFF, 1552, 800 + OFF), "How it runs")
steps = [("detect", "OCR each page, group packets"), ("check", "confirm the handwritten date"),
         ("gate", "blocks any packet without a valid date"), ("split", "one PDF per packet, never overwrites"),
         ("verify", "file count and page totals add up")]
for i, (a, b) in enumerate(steps):
    y = 524 + OFF + i * 54
    d.ellipse([996, y, 1030, y + 34], fill=(18, 32, 61))
    d.text((1013, y + 17), str(i + 1), font=font(UIB, 18), fill="white", anchor="mm")
    d.text((1050, y + 2), a, font=font(UIB, 20), fill=(18, 32, 61))
    d.text((1150, y + 4), b, font=font(UI, 18), fill=(80, 88, 104))

out_png = HERE / "docs" / "overview.png"
img.save(out_png)
print(out_png)
