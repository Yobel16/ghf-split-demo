"""Draw the made-up job card header used by the OCR test (barcode stripes + card number). No real record."""
import pathlib, random
from PIL import Image, ImageDraw, ImageFont

W, H = 1430, 334  # same aspect as the WO_BOX crop on a 596 x 836 pt page
img = Image.new("RGB", (W, H), "white")
d = ImageDraw.Draw(img)
random.seed(7)
x = 120
while x < W - 120:
    w = random.choice((3, 5, 8))
    d.rectangle([x, 20, x + w, 170], fill="black")
    x += w + random.choice((4, 6, 9))
font = ImageFont.truetype("arial.ttf", 64)
d.text((W // 2, 250), "20269999-0001", fill="black", font=font, anchor="mm")
out = pathlib.Path(__file__).parent / "fixtures" / "jobcard_demo_header.png"
img.save(out)
print(out)
