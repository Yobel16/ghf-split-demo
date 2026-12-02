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


def page(doc, texts, tint="white", landscape=False):
    p = doc.new_page(width=842 if landscape else 595, height=595 if landscape else 842)
    p.draw_rect(p.rect, color=None, fill=TINT[tint])
    for xy, text, size in texts:
        p.insert_text(xy, text, fontsize=size)


def build_batch():
    shutil.rmtree(ROOT, ignore_errors=True)
    BATCH.mkdir(parents=True)
    d = pymupdf.open()
    # (GH No., job card number, registration, ATL series no.)
    for gh, wo, reg, atl in (("900001", "20269999-0001", "RP-C9001", "80001"), ("900002", "", "", "")):
        for tint in ("white", "pink", "green"):
            page(d, [((60, 60), "GROUND HANDLING FORM", 18), ((380, 70), gh, 28)], tint)
        if wo:
            page(d, [((60, 60), "MAINTENANCE JOB CARD", 18), ((190, 120), wo, 26), ((60, 300), f"AIRCRAFT {reg}", 14)])
            page(d, [((60, 60), "TECHNICAL LOG", 18), ((60, 100), f"SERIES NO. {atl}", 20)], "green", landscape=True)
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
