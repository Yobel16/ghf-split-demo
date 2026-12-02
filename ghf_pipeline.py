"""Split and rename scanned GHF batches. Developing tool: expect rule changes as more scans arrive.

Batch folder: ghf-scans/<DDMMMYYYY>/*.pdf (override root with env GHF_SCANS_ROOT, or pass a path).
Flow: detect -> lookup -> (review contact sheets, fix review/manifest.json) -> confirm -> split -> file -> verify.
Source PDFs are never modified.
"""
import argparse, datetime, json, os, pathlib, re, shutil, subprocess, sys, tempfile
import pymupdf

ROOT = pathlib.Path(os.environ.get("GHF_SCANS_ROOT", pathlib.Path(__file__).resolve().parent / "ghf-scans"))
TESS = shutil.which("tesseract") or "tesseract"
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
DATE_PATTERN = re.compile(r"^\d{2}[A-Za-z]{3}\d{4}$")
SERIAL_REG = {"10001": "RP-C9001", "10002": "RP-C9002", "10003": "PK-ZZZ"}  # aircraft serial -> registration
REG_RE = re.compile(r"\b(RP-?\s?C\s?\d{4}|PK-?\s?[A-Z]{3})\b")
WO_RE = re.compile(r"\b\d{8}-\d{4}\b")
ATL_BOX = (0.27, 0.10, 0.41, 0.17)  # SERIES NO. box on an upright ATL page (fractions)
ATL_RE = re.compile(r"SERIES\s*NO\.?\D{0,10}(\d{5})")
WO_BOX = (0.2, 0.1, 0.8, 0.2)  # barcode + card number under "MAINTENANCE JOB CARD" (fractions)
GH_RE =re.compile(r"\b\d{6}\b")
FIELDS = ("gh_no", "tail_reg", "work_order", "atl_seq", "comp_date")


# ---------- naming (same rules as pdf_renamer_v1_12.py; copied, not imported: that module loads customtkinter) ----------
def sanitize(value):
    return re.sub(r'[\/:*?"<>|]', "", value.strip()).rstrip(". ")


def build_filename(d):
    """Fixed order, only filled fields, upper case, `_` separated. No task description in this workflow."""
    parts = [sanitize(d[k]).upper() for k in ("gh_no", "tail_reg", "work_order") if d.get(k)]
    if d.get("atl_seq"):
        parts.append("ATL#" + sanitize(d["atl_seq"]).upper())
    if d.get("comp_date"):
        parts.append(sanitize(d["comp_date"]).upper())
    return "_".join(parts) + ".pdf"


def validate_fields(d):
    errors = []
    if not d.get("gh_no"):
        errors.append("GH No. is required")
    if not d.get("comp_date"):
        errors.append("Compliance Date is required")
    elif not DATE_PATTERN.match(d["comp_date"].strip()):
        errors.append("Date must be DDMMMYYYY")
    else:
        c = d["comp_date"].strip()
        try:
            datetime.date(int(c[5:]), MONTHS.index(c[2:5].upper()) + 1, int(c[:2]))
        except ValueError:
            errors.append("Invalid date")
    if any("_" in str(d.get(k, "")) for k in FIELDS):
        errors.append("Underscore not allowed in fields")
    return errors


# ---------- page analysis ----------
def tesseract_ocr(page, region=(0, 0, 1, 1), digits=False):
    """OCR a fractional region of a page at 200 dpi. region = (x0, y0, x1, y1) as fractions."""
    r = page.rect
    clip = pymupdf.Rect(r.x0 + r.width * region[0], r.y0 + r.height * region[1],
                        r.x0 + r.width * region[2], r.y0 + r.height * region[3])
    png = page.get_pixmap(dpi=200, clip=clip, colorspace=pymupdf.csRGB).tobytes("png")
    with tempfile.TemporaryDirectory() as td:
        f = pathlib.Path(td) / "c.png"
        f.write_bytes(png)
        cmd = [TESS, str(f), "stdout", "--psm", "6"] + (["-c", "tessedit_char_whitelist=0123456789"] if digits else [])
        # utf-8 explicit: the Windows default cp1252 decode crashes on tesseract output
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def page_tint(page):
    """white / pink / green from mean RGB of the central half. A black-and-white scan always reads white."""
    pix = page.get_pixmap(dpi=40, colorspace=pymupdf.csRGB)
    w, h, s = pix.width, pix.height, pix.samples
    rs = gs = bs = n = 0
    for y in range(h // 4, 3 * h // 4, 2):
        for x in range(w // 4, 3 * w // 4, 2):
            i = (y * w + x) * 3
            rs += s[i]; gs += s[i + 1]; bs += s[i + 2]; n += 1
    r, g, b = rs / n, gs / n, bs / n
    return "pink" if r > g + 8 and b > g else "green" if g > r + 8 else "white"


def norm_reg(text):
    return re.sub(r"[\s]", "", text.upper()).replace("RPC", "RP-C").replace("PK", "PK-").replace("--", "-")


def analyze_page(page, ocr=tesseract_ocr):
    r = page.rect
    info = {"landscape": r.width > r.height, "tint": page_tint(page), "kind": "OTHER",
            "gh_no": "", "work_order": "", "atl_seq": "", "reg": ""}
    if info["landscape"]:
        info["kind"] = "ATL"
        m = ATL_RE.search(ocr(page, (0, 0, 1, 1)).upper())
        info["atl_seq"] = m.group(1) if m else ""
        return info
    top = ocr(page, (0, 0, 1, 0.15)).upper()
    if "GROUND HANDLING" in top:
        info["kind"] = "GHF"
        m = GH_RE.search(ocr(page, (0.55, 0, 1, 0.2), digits=True))
        info["gh_no"] = m.group(0) if m else ""
    elif "MAINTENANCE JOB CARD" in top:
        info["kind"] = "JOBCARD"
        full = ocr(page, (0, 0, 1, 1)).upper()
        # the card number under the barcode is small: full-page OCR often drops it, a tight crop reads it
        m = WO_RE.search(ocr(page, WO_BOX).upper()) or WO_RE.search(full)
        info["work_order"] = m.group(0) if m else ""
        m = REG_RE.search(full)
        info["reg"] = norm_reg(m.group(0)) if m else ""
    else:
        # img* scans: the ATL is a landscape form scanned sideways on a portrait page, turned either way and in
        # any copy colour (white copy prints the number grey). Read only the SERIES NO. box, upright top-left.
        cands = []  # (token count, hit): the right turn reads one clean token, the wrong turn reads noise
        for rot in (90, 270):
            page.set_rotation(rot)
            toks = ocr(page, ATL_BOX, digits=True).split()
            # box edge lines read as a stray 0/1 digit beside the number
            cands += [(len(toks), m.group(1)) for t in toks if (m := re.fullmatch(r"[01]?([78]\d{4})[01]?", t))]
        page.set_rotation(0)
        if cands:
            best = min(c[0] for c in cands)
            hits = {t for n, t in cands if n == best}
            if len(hits) == 1:
                info["kind"] = "ATL"; info["atl_seq"] = hits.pop()
    return info


# ---------- packets ----------
def build_packets(src_name, pages, serial_text=None):
    """pages: list of analyze_page dicts, one per page. Raises ValueError if the source does not start with a GHF.

    A packet starts at the first GHF page, then at each GHF page whose GH No. differs from the current packet's
    (the white/pink/green copies share one GH No., so this works on black-and-white scans too). A pink or green
    page never starts a packet. A GHF page with an unreadable GH No. continues the packet and is flagged."""
    if not pages or pages[0]["kind"] != "GHF":
        raise ValueError(f"{src_name}: first page is not a GHF. Stop and ask; do not drop pages.")
    packets = []
    for n, p in enumerate(pages, 1):
        if p["kind"] == "GHF":
            prev = packets[-1] if packets else None
            starts = prev is None or (p["gh_no"] and prev["gh_no"] and p["gh_no"] != prev["gh_no"] and p["tint"] == "white") \
                or (p["gh_no"] and not prev["gh_no"] and p["tint"] == "white" and prev["ghf_pages"] >= 3)
            if starts:
                packets.append({"src": src_name, "start": n, "end": n, "gh_no": p["gh_no"], "tail_reg": "", "work_order": "",
                                "atl_seq": "", "comp_date": "", "flags": [], "ghf_pages": 0, "jobcards": 0, "_jobs": [], "_atls": [], "_regs": []})
        cur = packets[-1]  # non-empty: pages[0] is a GHF and always starts a packet
        if p["kind"] == "GHF":
            if not p["gh_no"] and cur["start"] != n:
                cur["flags"].append(f"p{n}: GHF page with unreadable GH No. kept in this packet; check")
            elif p["gh_no"] and not cur["gh_no"]:
                cur["gh_no"] = p["gh_no"]
            cur["ghf_pages"] += 1
        elif p["kind"] == "JOBCARD":
            cur["jobcards"] += 1; cur["_jobs"].append(p["work_order"]); cur["_regs"].append(p["reg"])
        elif p["kind"] == "ATL":
            cur["_atls"].append(p["atl_seq"])
        cur["end"] = n
    for pk in packets:
        jobs, atls = [j for j in pk.pop("_jobs") if j], [a for a in pk.pop("_atls") if a]
        regs = [g for g in pk.pop("_regs") if g]
        pk["work_order"] = jobs[0] if jobs else ""
        pk["atl_seq"] = atls[-1] if atls else ""
        pk["tail_reg"] = regs[0] if regs else ""
        if pk["jobcards"] and not jobs:
            pk["flags"].append("job card present but card number unreadable: type work_order (printed under the barcode, p4 of the job card)")
        if len(jobs) > 1: pk["flags"].append(f"{len(jobs)} job cards: used first ({pk['work_order']})")
        if len(atls) > 1: pk["flags"].append(f"{len(atls)} ATLs: used last ({pk['atl_seq']})")
        if not regs and serial_text:
            for serial, reg in SERIAL_REG.items():
                if re.search(rf"\b{serial}\b", serial_text(pk)):
                    pk["tail_reg"] = reg; pk["flags"].append(f"reg {reg} guessed from serial {serial}"); break
        if not pk["tail_reg"]: pk["flags"].append("no registration found: type it (handwritten on GHF)")
        if not pk["gh_no"]: pk["flags"].append("GH No. unreadable: type it (red stamp, top right of GHF)")
        if pk["ghf_pages"] != 3: pk["flags"].append(f"{pk['ghf_pages']} GHF pages (expected 3 copies)")
        pk["flags"].append("date: handwritten, bottom-left of GHF wins; read the contact sheet and type DDMMMYYYY")
        pk["confirmed"] = False
    return packets


# ---------- contact sheet for the review step ----------
def contact_sheet(doc, pk, out_png):
    """One PNG per packet: GHF page, GHF bottom-left date crop, GHF top-right crop, ATL/job card thumbnails."""
    sheet = pymupdf.open(); pg = sheet.new_page(width=1400, height=1000)
    pg.draw_rect(pg.rect, color=None, fill=(0.94, 0.95, 0.97))
    def put(page, rect, clip=None, dpi=110):
        r = page.rect
        c = None if clip is None else pymupdf.Rect(r.x0 + r.width * clip[0], r.y0 + r.height * clip[1], r.x0 + r.width * clip[2], r.y0 + r.height * clip[3])
        pg.insert_image(pymupdf.Rect(*rect), pixmap=page.get_pixmap(dpi=dpi, clip=c, colorspace=pymupdf.csRGB))
        pg.draw_rect(pymupdf.Rect(*rect), color=(0.55, 0.58, 0.66), width=1)
    first = doc[pk["start"] - 1]
    put(first, (10, 10, 500, 700))
    put(first, (520, 10, 1390, 330), clip=(0, 0.8, 0.5, 1), dpi=200)   # date + mechanic signature
    put(first, (520, 340, 1390, 480), clip=(0.45, 0, 1, 0.25), dpi=200)  # GH stamp, registration, top date
    extra = [i for i in range(pk["start"] - 1, pk["end"]) if i != pk["start"] - 1 and doc[i].rect.width > doc[i].rect.height][:1]
    if extra:
        put(doc[extra[0]], (520, 490, 1390, 990), dpi=130)               # ATL
    pg.insert_text((15, 725), f"GH {pk['gh_no']}  {pk['src']} p{pk['start']}-{pk['end']}", fontsize=14)
    for i, f in enumerate(pk["flags"][:12]):
        pg.insert_text((15, 750 + i * 18), f[:78], fontsize=10)
    pg.get_pixmap(dpi=72).save(out_png)


# ---------- commands ----------
def batch_dir(arg):
    p = pathlib.Path(arg)
    return p if p.is_absolute() else ROOT / arg


def source_pdfs(b):
    return sorted(f for f in b.glob("*.pdf") if f.is_file())


def cmd_detect(b, ocr=tesseract_ocr):
    review = b / "review"; review.mkdir(exist_ok=True)
    packets, errors = [], []
    for pdf in source_pdfs(b):
        doc = pymupdf.open(pdf)
        pages = []
        for i, page in enumerate(doc.pages(), 1):
            pages.append(analyze_page(page, ocr))
            print(f"\r{pdf.name} {i}/{len(doc)}", end="", flush=True)
        print()
        try:
            def serial_text(pk, doc=doc):
                return ocr(doc[pk["start"] - 1], (0, 0, 1, 1))
            pks = build_packets(pdf.name, pages, serial_text)
        except ValueError as e:
            errors.append(str(e)); continue
        for pk in pks:
            pk["id"] = len(packets) + 1; packets.append(pk)
            contact_sheet(doc, pk, review / f"packet_{pk['id']:03d}.png")
    seen = {}
    for pk in packets:
        if pk["gh_no"]:
            if pk["gh_no"] in seen:
                errors.append(f"duplicate GH No. {pk['gh_no']}: packets {seen[pk['gh_no']]} and {pk['id']}. Stop and ask.")
            seen.setdefault(pk["gh_no"], pk["id"])
    (review / "manifest.json").write_text(json.dumps(packets, indent=1), encoding="utf-8")
    print(f"{len(packets)} packets -> {review / 'manifest.json'}; contact sheets packet_NNN.png beside it")
    for e in errors:
        print("ERROR", e)
    return 2 if errors else 0


def load(b):
    return json.loads((b / "review" / "manifest.json").read_text(encoding="utf-8"))


def cmd_confirm(b, only=None):
    m = load(b); bad = 0
    for pk in m:
        if only and pk["gh_no"] not in only:
            continue
        errs = validate_fields(pk)
        if errs:
            print("NOT CONFIRMED", pk["id"], pk["gh_no"], errs); bad += 1
        else:
            pk["confirmed"] = True
    (b / "review" / "manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    print(f"{sum(p['confirmed'] for p in m)}/{len(m)} confirmed")
    return 1 if bad else 0


def cmd_split(b):
    m = load(b); out = b / "SPLIT"
    todo = [p for p in m if not p["confirmed"]]
    if todo:
        print("unconfirmed packets:", [p["id"] for p in todo]); return 1
    names = [build_filename(p) for p in m]
    ghs = [p["gh_no"] for p in m]
    if len(set(names)) != len(names) or len(set(ghs)) != len(ghs):
        print("duplicate output names or GH numbers; stop and ask"); return 1
    out.mkdir(exist_ok=True)
    clash = [n for n in names if (out / n).exists()]
    if clash:
        print("target exists, stopping:", clash); return 1
    docs = {}
    for p, name in zip(m, names):
        src = docs.setdefault(p["src"], pymupdf.open(b / p["src"]))
        d = pymupdf.open()
        d.insert_pdf(src, from_page=p["start"] - 1, to_page=p["end"] - 1)  # manifest is 1-based inclusive
        d.save(out / name, garbage=3, deflate=True)
        print("OK", name, p["src"], p["start"], p["end"])
    return 0


def cmd_file(b, skip_existing=False):
    """Copy (never move) SPLIT/*.pdf into FILED/<station>/<customer>/<reg>/<MMMYYYY>/ for manual upload.
    skip_existing: leave files already in FILED alone and copy only the missing ones (still refuses a missing source).
    Station and customer come from `lookup` (workbook), never from the scan file name."""
    m = load(b); out = b / "SPLIT"; plan = []
    unresolved = [p["id"] for p in m if not p.get("station") or not p.get("customer")]
    if unresolved:
        print("no station/customer (run lookup, resolve flags) for packets:", unresolved); return 1
    for p in m:
        name = build_filename(p); date = p["comp_date"].upper()
        reg = p["tail_reg"] or "NOREG"
        plan.append((out / name, b / "FILED" / p["station"] / p["customer"] / reg / date[2:], name))
    clash = [str(d / n) for _, d, n in plan if (d / n).exists()]
    missing = [str(s) for s, _, _ in plan if not s.exists()]
    if missing or (clash and not skip_existing):
        print("name clash:", clash, "missing source:", missing); return 1
    if skip_existing:
        plan = [t for t in plan if not (t[1] / t[2]).exists()]
        print(f"skipped {len(clash)} existing")
    for s, d, n in plan:
        d.mkdir(parents=True, exist_ok=True); shutil.copy2(s, d / n)
    ok = sum((d / n).exists() and (d / n).stat().st_size == s.stat().st_size for s, d, n in plan)
    print(f"copied {ok}/{len(plan)}")
    return 0 if ok == len(plan) else 1


# ---------- workbook lookup (station + customer by GH number) ----------
LOOKUP_SHEETS = ("AAA GH", "BBB GH")
LIVE_DIR = os.environ.get("GHF_LIVE_DIR", "")  # optional: a folder the workbook must not come from


def parse_gh_rows(sheet, values):
    """values: rows A:H of a GH sheet (A GH NO., E/F compliance month/day, G customer, H registration).
    Returns {gh_no_str: [{"station","customer","reg","month","day"}, ...]}. Rows whose GH No. is not all digits are skipped."""
    out = {}
    for r in values:
        r = list(r) + [None] * (8 - len(r))
        gh = r[0]
        gh = str(int(gh)) if isinstance(gh, float) and gh == int(gh) else str(gh).strip() if gh is not None else ""
        if not gh.isdigit():
            continue
        day = r[5]
        out.setdefault(gh, []).append({
            "station": sheet[:3].upper(),
            "customer": sanitize(str(r[6] or "")).strip().upper(),
            "reg": str(r[7] or "").strip().upper(),
            "month": str(r[4] or "").strip().upper()[:3],
            "day": int(day) if isinstance(day, (int, float)) else None})
    return out


def read_workbook_gh(workbook):
    """Read-only excelcli session; never saves. Returns {sheet: parsed rows}."""
    if LIVE_DIR and str(workbook).lower().startswith(LIVE_DIR.lower()):
        raise SystemExit("refusing: workbook is under the live folder; use a detached copy")
    def ex(*args):
        r = subprocess.run(["excelcli", "-q", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
        j = json.loads(r.stdout)
        if not j.get("success"):
            raise SystemExit(f"excelcli {' '.join(args[:2])} failed: {r.stdout[:300]}")
        return j["data"]
    sid = ex("session", "open", str(workbook))["sessionId"]
    try:
        res = {}
        for sheet in LOOKUP_SHEETS:
            addr = ex("range", "get-used-range", "-s", sid, "--sheet-name", sheet)["rangeAddress"]
            end = int(addr.split(":")[1].split("$")[-1])
            res[sheet] = parse_gh_rows(sheet, ex("range", "get-values", "-s", sid, "--sheet-name", sheet,
                                                 "--range-address", f"A4:H{max(end, 4)}")["values"])
        return res
    finally:
        subprocess.run(["excelcli", "-q", "session", "close", "-s", sid], capture_output=True, text=True, encoding="utf-8", errors="replace")


def apply_lookup(m, sheets):
    """Set station/customer/wb_reg/wb_comp on each packet; lookup flags are prefixed `wb:` and replaced on rerun."""
    found = 0
    for pk in m:
        pk["flags"] = [f for f in pk["flags"] if not f.startswith("wb:")]
        pk["station"] = pk["customer"] = pk["wb_reg"] = pk["wb_comp"] = ""
        hits = {s: rows[pk["gh_no"]] for s, rows in sheets.items() if pk["gh_no"] in rows}
        if not hits:
            pk["flags"].append("wb: GH not in " + "/".join(LOOKUP_SHEETS)); continue
        if len(hits) > 1:
            pk["flags"].append("wb: GH in both sheets"); continue
        (sheet, rows), = hits.items()
        if len({r["customer"] for r in rows}) > 1:
            pk["flags"].append(f"wb: GH duplicated in {sheet} (customers differ: {sorted({r['customer'] for r in rows})})"); continue
        r = rows[0]
        pk["station"], pk["customer"], pk["wb_reg"] = r["station"], r["customer"], r["reg"]
        pk["wb_comp"] = f"{r['day']:02d}{r['month']}" if r["day"] is not None and r["month"] else ""
        if len(rows) > 1:
            pk["flags"].append(f"wb: GH duplicated in {sheet} (same customer)")
        if pk["tail_reg"] and not any(pk["tail_reg"].upper() == x["reg"] for x in rows):
            pk["flags"].append(f"wb: tail_reg {pk['tail_reg']} != workbook {r['reg']}")
        if pk["comp_date"] and pk["comp_date"].upper()[:5] != pk["wb_comp"]:
            pk["flags"].append(f"wb: comp date {pk['comp_date'][:5]} != workbook {pk['wb_comp']}")
        found += 1
    return found


def cmd_lookup(b, workbook):
    if not workbook:
        print("lookup needs --workbook"); return 2
    m = load(b); sheets = read_workbook_gh(workbook)
    (b / "review" / "gh_lookup.json").write_text(json.dumps(sheets, indent=1), encoding="utf-8")
    found = apply_lookup(m, sheets)
    (b / "review" / "manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    print(f"looked up {found}/{len(m)}")
    for pk in m:
        for f in pk["flags"]:
            if f.startswith("wb:"):
                print("FLAG", pk["id"], pk["gh_no"], f)
    return 0 if found == len(m) else 1


def cmd_atl(b, ocr=tesseract_ocr):
    """Re-read the ATL series number of every packet (pages start..end) into manifest.json; nothing else changes.
    atl_pages lists (page, number) for the human check."""
    m = load(b); docs = {}
    for pk in m:
        doc = docs.setdefault(pk["src"], pymupdf.open(b / pk["src"]))
        found = [(i + 1, a["atl_seq"]) for i in range(pk["start"] - 1, pk["end"])
                 if (a := analyze_page(doc[i], ocr))["kind"] == "ATL" and a["atl_seq"]]
        pk["flags"] = [f for f in pk["flags"] if not f.startswith("atl:")]
        pk["atl_pages"] = found
        pk["atl_seq"] = found[-1][1] if found else ""
        if len(found) > 1:
            pk["flags"].append(f"atl: {len(found)} ATLs, used last ({pk['atl_seq']})")
        print(f"{pk['id']}/{len(m)} GH {pk['gh_no']} ATL#{pk['atl_seq'] or '-'} pages {found}", flush=True)
    (b / "review" / "manifest.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
    print(f"ATL found {sum(bool(p['atl_seq']) for p in m)}/{len(m)}")
    return 0


def cmd_verify(b):
    m = load(b); out = b / "SPLIT"; bad = []
    files = {f.name: f for f in out.glob("*.pdf")}
    if len(files) != len(m):
        bad.append(f"{len(files)} files, {len(m)} packets")
    total_in = sum(len(pymupdf.open(b / s)) for s in {p["src"] for p in m})
    total_out = 0
    for p in m:
        f = files.get(build_filename(p))
        if not f:
            bad.append(f"missing {build_filename(p)}"); continue
        n = len(pymupdf.open(f)); total_out += n
        if n != p["end"] - p["start"] + 1:
            bad.append(f"{f.name}: {n} pages, expected {p['end'] - p['start'] + 1}")
    for p in m:  # a job card with no card number would be filed without it; old manifests lack "jobcards"
        if p.get("jobcards") and not p["work_order"]:
            bad.append(f"GH {p['gh_no']}: {p['jobcards']} job card page(s) but work_order empty")
    if total_in != total_out:
        bad.append(f"pages in {total_in} != pages out {total_out}")
    print("verify", "OK" if not bad else bad, f"{len(files)} files, {total_out}/{total_in} pages")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("command", choices=["detect", "atl", "lookup", "confirm", "split", "file", "verify"])
    ap.add_argument("batch", help="DDMMMYYYY folder name under the scans root, or an absolute path")
    ap.add_argument("--only", help="confirm: comma-separated GH numbers")
    ap.add_argument("--skip-existing", action="store_true", help="file: copy only files missing from FILED instead of refusing on a name clash")
    ap.add_argument("--workbook", help="lookup: detached GH workbook copy (never the live file)")
    a = ap.parse_args(argv)
    b = batch_dir(a.batch)
    if not b.is_dir():
        sys.exit(f"batch folder not found: {b}")
    if a.command == "atl":
        return cmd_atl(b)
    if a.command == "lookup":
        return cmd_lookup(b, a.workbook)
    if a.command == "file":
        return cmd_file(b, a.skip_existing)
    cmd = {"detect": cmd_detect, "split": cmd_split, "verify": cmd_verify}
    return cmd_confirm(b, a.only.split(",") if a.only else None) if a.command == "confirm" else cmd[a.command](b)


if __name__ == "__main__":
    sys.exit(main())
