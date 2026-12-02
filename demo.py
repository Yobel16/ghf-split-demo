"""End-to-end demo on made-up documents: build a sample scan batch, detect, review, split, verify.

Run: python demo.py
Needs PyMuPDF and the tesseract binary on PATH. Everything is written under ./demo-scans/.
The real workflow stops at the review step so a person reads the handwritten date; here a fixed
date stands in for that person.
"""
import json, pathlib, shutil
import pymupdf
import ghf_pipeline as g

ROOT = pathlib.Path(__file__).parent / "demo-scans"
BATCH = ROOT / "17OCT2026"
TINT = {"white": (1, 1, 1), "pink": (1, 0.8, 0.85), "green": (0.8, 1, 0.8)}


INK = (0.1, 0.12, 0.2)
PEN = (0.1, 0.2, 0.62)
STAMP = (0.75, 0.1, 0.1)
HAND = next((f for f in ("C:/Windows/Fonts/inkfree.ttf", "C:/Windows/Fonts/segoesc.ttf") if pathlib.Path(f).exists()), None)


def pen(p, xy, text, size):
    """Handwriting stand-in: a script font when the machine has one, else Times italic."""
    if HAND:
        p.insert_text(xy, text, fontsize=size, fontname="hand", fontfile=HAND, color=PEN)
    else:
        p.insert_text(xy, text, fontsize=size, fontname="tiit", color=PEN)


def grid(p, x0, y0, x1, y1, rows):
    step = (y1 - y0) / rows
    for i in range(rows + 1):
        p.draw_line((x0, y0 + i * step), (x1, y0 + i * step), color=(0.7, 0.72, 0.78), width=0.6)
    p.draw_rect(pymupdf.Rect(x0, y0, x1, y1), color=(0.45, 0.48, 0.55), width=0.9)


def page(doc, kind, tint="white", **f):
    land = kind == "atl"
    p = doc.new_page(width=842 if land else 595, height=595 if land else 842)
    p.draw_rect(p.rect, color=None, fill=TINT[tint])
    W, H = p.rect.width, p.rect.height
    p.draw_rect(pymupdf.Rect(0, 0, W, 14), color=None, fill=(0.12, 0.2, 0.38))
    if kind == "ghf":
        p.insert_text((60, 60), "GROUND HANDLING FORM", fontsize=18, fontname="hebo", color=INK)
        p.insert_text((60, 78), "SAMPLE JET LINE MAINTENANCE  /  STATION AAA", fontsize=8, color=(0.4, 0.42, 0.5))
        p.insert_text((380, 70), f["gh"], fontsize=28, fontname="hebo", color=STAMP)
        grid(p, 40, 110, W - 40, 470, 12)
        for i, label in enumerate(("Aircraft registration", "Flight no.", "Arrival", "Departure", "Fuel uplift", "Oil uplift")):
            p.insert_text((50, 128 + i * 60), label, fontsize=8, color=(0.45, 0.48, 0.55))
        for x in (60, 330):
            p.draw_line((x, 760), (x + 190, 760), color=(0.55, 0.57, 0.62), width=0.7)
        p.insert_text((60, 774), "Completion date", fontsize=8, color=(0.45, 0.48, 0.55))
        p.insert_text((330, 774), "Mechanic signature", fontsize=8, color=(0.45, 0.48, 0.55))
        if f.get("reg"):
            pen(p, (220, 132), f["reg"], 15)
        pen(p, (70, 755), f["date"], 17)
        pen(p, (345, 752), "R. Santos", 15)
    elif kind == "job":
        p.insert_text((60, 60), "MAINTENANCE JOB CARD", fontsize=18, fontname="hebo", color=INK)
        p.insert_text((190, 120), f["wo"], fontsize=26, color=INK)
        grid(p, 40, 230, W - 40, 600, 10)
        p.insert_text((60, 205), f"AIRCRAFT {f['reg']}", fontsize=14, color=INK)
        pen(p, (60, 640), "Task complete. Checked and released.", 14)
    else:
        p.insert_text((60, 60), "TECHNICAL LOG", fontsize=18, fontname="hebo", color=INK)
        p.insert_text((60, 100), f"SERIES NO. {f['atl']}", fontsize=20, color=INK)
        grid(p, 40, 130, W - 40, 520, 9)
        pen(p, (70, 170), "No defects reported", 14)


def build_batch():
    shutil.rmtree(ROOT, ignore_errors=True)
    BATCH.mkdir(parents=True)
    d = pymupdf.open()
    # (GH No., job card number, registration, ATL series no.)
    for gh, wo, reg, atl in (("900001", "20269999-0001", "RP-C9001", "80001"), ("900002", "", "", "")):
        for tint in ("white", "pink", "green"):
            page(d, "ghf", tint, gh=gh, reg=reg, date="28 Sep 2026")
        if wo:
            page(d, "job", wo=wo, reg=reg)
            page(d, "atl", "green", atl=atl)
    d.save(BATCH / "SAMPLE-1.pdf")


def main():
    build_batch()
    assert g.cmd_detect(BATCH) == 0
    mp = BATCH / "review" / "manifest.json"
    m = json.loads(mp.read_text(encoding="utf-8"))
    for pk in m:  # the human Review Step: read the contact sheet, type the handwritten date
        pk["comp_date"] = "28SEP2026"
        if not pk["tail_reg"]:
            pk["tail_reg"] = "RP-C9002"
    mp.write_text(json.dumps(m, indent=1), encoding="utf-8")
    shutil.copy(BATCH / "review" / "packet_001.png", pathlib.Path(__file__).parent / "docs" / "contact-sheet.png")
    assert g.cmd_confirm(BATCH) == 0
    assert g.cmd_split(BATCH) == 0
    assert g.cmd_verify(BATCH) == 0


if __name__ == "__main__":
    main()
