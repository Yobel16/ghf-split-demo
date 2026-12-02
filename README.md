# ghf-split

[![ci](https://github.com/Yobel16/ghf-split-demo/actions/workflows/ci.yml/badge.svg)](https://github.com/Yobel16/ghf-split-demo/actions/workflows/ci.yml)

**Turns one big scan of aircraft maintenance paperwork into one correctly named PDF per job, and checks that no page went missing.**

## The problem

After each aircraft visit, the line maintenance crew signs a stack of paper forms: a ground handling form, a job card and a technical log page. The stack is scanned in batches, so one PDF holds the pages of many jobs, mixed together. Each job's pages must be found, cut out, named with its reference numbers and filed with the right customer record. By hand, a batch takes a long time, and a missed page or a typo in a file name is easy to make and hard to find later.

## What this tool does

1. `detect` reads every page with OCR (tesseract). It groups pages into one packet per ground handling form number and picks out the registration, job card number and log number.
2. It draws one contact sheet per packet (below): the form, a crop of the handwritten completion date, and the log page.
3. `confirm` accepts a packet only when it has a valid completion date. A wrong date in a maintenance record is worse than one extra check, so the tool never guesses handwriting. It shows the crop and takes the date as input.
4. `split` writes one PDF per packet and never overwrites a file. The source scans are not modified.
5. `verify` checks that the file count and the page totals add up.

Everything except the handwritten date is automatic, and a packet with a missing or invalid date is blocked before any file is written.

I built it with Claude Code. It is a working tool I use at work. This public copy runs on sample documents I made for it, so no company record is included.

![ghf-split overview: before and after, the contact sheet, the split and verify output, and the five steps](docs/overview.png)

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
