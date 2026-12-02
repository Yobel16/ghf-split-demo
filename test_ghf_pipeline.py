"""Synthetic-scan tests. Fake OCR reads the PDF text layer, so tesseract is not needed.
Run: python -m pytest test_ghf_pipeline.py"""
import json, pathlib, sys
import pymupdf, pytest

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import ghf_pipeline as g

COLORS = {"white": (1, 1, 1), "pink": (1, 0.8, 0.85), "green": (0.8, 1, 0.8)}


def fake_ocr(page, region=(0, 0, 1, 1), digits=False):
    t = page.get_text()
    return " ".join(GH for GH in g.GH_RE.findall(t)) if digits else t


def add(doc, text, tint="white", landscape=False):
    p = doc.new_page(width=842 if landscape else 595, height=595 if landscape else 842)
    p.draw_rect(p.rect, color=None, fill=COLORS[tint])
    p.insert_text((60, 80), text, fontsize=11)
    return p


def make_batch(tmp_path, bw=False):
    b = tmp_path / "17OCT2026"; b.mkdir()
    d = pymupdf.open()
    for gh, wo, atl in (("900001", "20269999-0001 RP-C9001", "80001"), ("900002", "", "")):
        for tint in ("white", "pink", "green"):
            add(d, f"GROUND HANDLING FORM {gh}", "white" if bw else tint)
        if wo:
            add(d, f"MAINTENANCE JOB CARD {wo}")
            add(d, f"TECHNICAL LOG SERIES NO. {atl}", "green", landscape=True)
    d.save(b / "AAA-GH-TEST-1.pdf")
    return b


def test_filename_matches_documented_example():
    d = {"gh_no": "900001", "tail_reg": "RP-C9001", "work_order": "20269999-0001", "atl_seq": "80001", "comp_date": "28SEP2026"}
    assert g.build_filename(d) == "900001_RP-C9001_20269999-0001_ATL#80001_28SEP2026.pdf"
    assert g.build_filename({"gh_no": "1", "comp_date": "01JAN2026"}) == "1_01JAN2026.pdf"


@pytest.mark.parametrize("bw", [False, True])
def test_packets_split_on_gh_no_even_without_color(tmp_path, bw):
    b = make_batch(tmp_path, bw)
    assert g.cmd_detect(b, fake_ocr) == 0
    m = json.loads((b / "review" / "manifest.json").read_text())
    assert [(p["gh_no"], p["start"], p["end"], p["ghf_pages"]) for p in m] == [("900001", 1, 5, 3), ("900002", 6, 8, 3)]
    assert m[0]["work_order"] == "20269999-0001" and m[0]["atl_seq"] == "80001" and m[0]["tail_reg"] == "RP-C9001"
    assert (b / "review" / "packet_001.png").exists()


def test_first_page_not_ghf_stops():
    with pytest.raises(ValueError):
        g.build_packets("x.pdf", [{"kind": "OTHER", "tint": "white", "gh_no": ""}])


def test_duplicate_gh_no_is_error(tmp_path):
    b = tmp_path / "B"; b.mkdir(); d = pymupdf.open()
    for _ in range(2):
        for _ in range(3):
            add(d, "GROUND HANDLING FORM 900001")
        add(d, "GROUND HANDLING FORM 999999")  # forces a second packet boundary
    d.save(b / "BBB-1.pdf")
    assert g.cmd_detect(b, fake_ocr) == 2


def test_full_flow_split_file_verify(tmp_path):
    b = make_batch(tmp_path)
    g.cmd_detect(b, fake_ocr)
    assert g.cmd_split(b) == 1  # nothing confirmed yet
    assert g.cmd_confirm(b) == 1  # dates empty -> refused
    mp = b / "review" / "manifest.json"
    m = json.loads(mp.read_text()); m[0]["comp_date"] = "28SEP2026"; m[1]["comp_date"] = "23SEP2026"; m[1]["tail_reg"] = "RP-C9002"
    mp.write_text(json.dumps(m))
    assert g.cmd_confirm(b) == 0
    assert g.cmd_split(b) == 0
    assert g.cmd_split(b) == 1  # refuses to overwrite
    assert g.cmd_verify(b) == 0
    assert g.cmd_file(b) == 1  # no station/customer from lookup yet
    m = json.loads(mp.read_text())
    for p, c in zip(m, ("ALPHA AIR", "BETA AIR")):
        p["station"], p["customer"] = "AAA", c
    mp.write_text(json.dumps(m))
    assert g.cmd_file(b) == 0
    assert (b / "FILED" / "AAA" / "ALPHA AIR" / "RP-C9001" / "SEP2026" / "900001_RP-C9001_20269999-0001_ATL#80001_28SEP2026.pdf").exists()
    assert [d.name for d in (b / "FILED").iterdir()] == ["AAA"]
    assert g.cmd_file(b) == 1  # name clash stops
    # skip_existing: all present -> nothing to do; delete one -> only that one is copied back, others untouched
    assert g.cmd_file(b, skip_existing=True) == 0
    f1 = b / "FILED" / "AAA" / "ALPHA AIR" / "RP-C9001" / "SEP2026" / "900001_RP-C9001_20269999-0001_ATL#80001_28SEP2026.pdf"
    other = next(p for p in (b / "FILED").rglob("*.pdf") if p != f1)
    stamp = other.stat().st_mtime_ns
    f1.unlink()
    assert g.cmd_file(b) == 1  # plain run still refuses on the remaining clash
    assert g.cmd_file(b, skip_existing=True) == 0 and f1.exists()
    assert other.stat().st_mtime_ns == stamp
    (b / "SPLIT" / f1.name).unlink()
    f1.unlink()
    assert g.cmd_file(b, skip_existing=True) == 1  # missing source is still an error


def test_parse_gh_rows_and_apply_lookup():
    aaa = g.parse_gh_rows("AAA GH", [[900001, 2026, "SEP", 28, "SEP", 28, "ALPHA AIR ", "RP-C9001"], ["23-Oct-", 0, 0, 0, 0, 0, "X", "Y"],
                                     [900003, 2026, "JAN", 1, "JAN", 2, "A", "RP-C9003"], [900003, 2026, "JAN", 1, "JAN", 2, "B", "RP-C9003"]])
    bbb = g.parse_gh_rows("BBB GH", [[900002.0, 2026, "SEP", 23, "SEP", 23, "BETA AIR", "RP-C9002"]])
    assert list(aaa) == ["900001", "900003"] and aaa["900001"][0]["customer"] == "ALPHA AIR" and len(aaa["900003"]) == 2
    assert bbb["900002"][0]["station"] == "BBB"
    base = {"flags": [], "comp_date": "28SEP2026", "tail_reg": "RP-C9001"}
    m = [dict(base, gh_no="900001"), dict(base, gh_no="900002"), dict(base, gh_no="900003"), dict(base, gh_no="1")]
    assert g.apply_lookup(m, {"AAA GH": aaa, "BBB GH": bbb}) == 2
    assert (m[0]["station"], m[0]["customer"], m[0]["wb_comp"]) == ("AAA", "ALPHA AIR", "28SEP") and m[0]["flags"] == []
    assert m[1]["station"] == "BBB" and any("tail_reg" in f for f in m[1]["flags"]) and any("comp date" in f for f in m[1]["flags"])
    assert m[2]["station"] == "" and any("duplicated" in f for f in m[2]["flags"])
    assert any("not in" in f for f in m[3]["flags"])


def test_portrait_technical_log_page_is_atl():
    d = pymupdf.open(); p = add(d, "x")
    info = g.analyze_page(p, lambda page, region=(0, 0, 1, 1), digits=False: "70001" if digits else "")
    assert (info["kind"], info["atl_seq"]) == ("ATL", "70001")


def test_job_card_without_card_number_is_flagged_and_fails_verify(tmp_path):
    jc = {"kind": "JOBCARD", "tint": "white", "gh_no": "", "work_order": "", "reg": "RP-C9002"}
    ghf = {"kind": "GHF", "tint": "white", "gh_no": "900004", "work_order": "", "reg": ""}
    pk = g.build_packets("x.pdf", [ghf, ghf, ghf, jc])[0]
    assert pk["jobcards"] == 1 and any("card number unreadable" in f for f in pk["flags"])
    # no job card: no flag
    assert not any("card number" in f for f in g.build_packets("x.pdf", [ghf, ghf, ghf])[0]["flags"])
    # verify: a packet with job card pages and an empty work_order fails; typing it in clears it
    b = make_batch(tmp_path)
    g.cmd_detect(b, fake_ocr)
    mp = b / "review" / "manifest.json"
    m = json.loads(mp.read_text()); m[0]["comp_date"] = "28SEP2026"; m[1]["comp_date"] = "23SEP2026"; m[1]["tail_reg"] = "RP-C9002"
    mp.write_text(json.dumps(m)); g.cmd_confirm(b); g.cmd_split(b)
    assert g.cmd_verify(b) == 0
    m = json.loads(mp.read_text()); m[0]["jobcards"] = 1; m[0]["work_order"] = ""; mp.write_text(json.dumps(m))
    assert g.cmd_verify(b) == 1


@pytest.mark.skipif(not pathlib.Path(g.TESS).exists(), reason="tesseract not installed")
def test_wo_box_reads_card_number_from_barcode_crop():
    # made-up job card header (barcode stripes + card number): the WO_BOX crop reads it
    page = pymupdf.open().new_page(width=596, height=836)
    # fixed where a job card header sits on the page: placing it by g.WO_BOX would make the crop trivially match
    page.insert_image(pymupdf.Rect(596 * 0.2, 836 * 0.1, 596 * 0.8, 836 * 0.2),
                      filename=str(pathlib.Path(__file__).parent / "fixtures" / "jobcard_demo_header.png"))
    b = g.WO_BOX
    # a full-page box is the pre-fix behaviour that dropped the number: WO_BOX must stay a tight crop
    assert (b[2] - b[0]) * (b[3] - b[1]) <= 0.25
    m = g.WO_RE.search(g.tesseract_ocr(page, g.WO_BOX).upper())
    assert m and m.group(0) == "20269999-0001"
