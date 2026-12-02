# ghf-split

A command-line tool that splits batch scans of aircraft line maintenance paperwork into one PDF per work package. It names each file from the fields it reads and flags missing or mismatched pages. A person confirms the handwritten completion date before any file is written.

I built it with Claude Code. It is a working tool I use at work. This public copy runs on sample documents I made for it, so no company record is included.

## What it does

1. `detect` reads each page of the scanned PDFs with OCR (tesseract) and groups pages into packets, one per ground handling form number.
2. It draws a contact sheet image per packet (see below) so a person can read the handwritten date.
3. The person types the date into `review/manifest.json`. `confirm` refuses packets with a missing or invalid date.
4. `split` writes one PDF per packet and never overwrites a file. Source PDFs are not modified.
5. `verify` checks the file count and that the page counts add up.

The date step is manual on purpose. The tool does not guess handwriting.

![ghf-split overview: the contact sheet a person reviews, the split and verify output, and the five steps](docs/overview.png)

## Run the demo

```
pip install -r requirements.txt
python demo.py
```

`demo.py` builds a sample batch in `demo-scans/`, runs detect, confirm, split and verify, and prints the output file names:

```
900001_RP-C9001_20269999-0001_ATL#80001_28SEP2026.pdf
900002_RP-C9002_28SEP2026.pdf
verify OK 2 files, 8/8 pages
```

Needs Python 3.10 or later and the [tesseract](https://github.com/tesseract-ocr/tesseract) binary on your PATH.

## Tests

```
python -m pytest -q
```

Ten tests cover the packet rules, file naming, the split and verify flow, and an OCR read of a made-up job card header (`fixtures/jobcard_demo_header.png`, drawn by `make_fixture.py`).

## Use on real scans

```
python ghf_pipeline.py detect 17OCT2026     # folder name under GHF_SCANS_ROOT, or an absolute path
python ghf_pipeline.py confirm 17OCT2026
python ghf_pipeline.py split 17OCT2026
python ghf_pipeline.py verify 17OCT2026
```

`atl`, `lookup` and `file` are optional steps for re-reading ATL numbers, looking up station and customer in a workbook, and copying files into a folder tree. `lookup` needs the `excelcli` command and a detached copy of the workbook.

## Limits

Page layout boxes (`WO_BOX`, `ATL_BOX`) and the form wording are tuned to one document family. A different form needs those changed. Aircraft registrations, form numbers and customers in this repository are made up.
