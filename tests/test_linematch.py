"""Finding each line of text on the scan (amocr/linematch.py)."""

import json

from amocr import chat, linematch
from amocr import patterns as pat
from amocr.catalog import Work

A, B, C = "स्वदेहं चिन्तयेत्कृष्णं वृत्तं", "चलं सचूचूशब्दं च वायवीं", "योजनानां शतं गत्वा मुहूर्ता"


def box(text, y, x0=0, x1=100):
    return {"text": text, "bbox": [x0, y, x1, y + 10]}


HEAD = [box("त्रयोदशोऽधिकारः", 0, 40, 60), box("१९७", 1, 90, 99)]          # one printed line, cut in two
PAGE = HEAD + [box(A, 20), box(B, 40), box(C, 60)]


def test_a_heading_cut_in_two_does_not_shift_the_lines_below():
    assert linematch.match(["त्रयोदशोऽधिकारः १९७", A, B, C], PAGE) == [[40, 0, 99, 11]] + [x["bbox"] for x in PAGE[2:]]
    # typed as two lines, each has its own box
    assert linematch.match(["त्रयोदशोऽधिकारः", "१९७", A, B, C], PAGE) == [x["bbox"] for x in PAGE]


def test_lines_missing_on_either_side():
    assert linematch.match([A, C], PAGE[2:]) == [PAGE[2]["bbox"], PAGE[4]["bbox"]]                  # B not in the text
    assert linematch.match([A, B, C], [PAGE[2], PAGE[4]]) == [PAGE[2]["bbox"], None, PAGE[4]["bbox"]]  # B missed by the engine
    assert linematch.match(["[1v]", A], [PAGE[2]]) == [None, PAGE[2]["bbox"]]                       # a folio mark isn't on a line
    assert linematch.match([A], []) == [None]


def test_with_nothing_to_go_by_lines_are_counted():
    blank = [{**b, "text": ""} for b in PAGE[2:]]
    assert linematch.match(["[1v]", A, B], blank) == [None, blank[0]["bbox"], blank[1]["bbox"]]
    # an engine that can't read the hand at all: its readings are chance, so the count decides
    junk = [{**b, "text": t} for b, t in zip(PAGE[2:], ("कखगघ", "टठडढ", "पफबभ"))]
    assert linematch.match([A, B, C], junk) == [b["bbox"] for b in junk]


def test_claude_is_shown_the_line_asked_about(tmp_path, monkeypatch):
    from PIL import Image

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-boxes", title="t", languages=["san"], sha256="x")
    ocr = w.page_dir(1) / "ocr"
    ocr.mkdir(parents=True)
    (ocr / "surya-2.5-0.24.0.json").write_text(json.dumps({"text": "\n".join(b["text"] for b in PAGE), "lines": PAGE}), encoding="utf-8")
    Image.new("L", (120, 100), 255).save(w.page_dir(1) / "image.png")
    w.gt_dir.mkdir(parents=True)
    (w.gt_dir / "p0001.txt").write_text(f"त्रयोदशोऽधिकारः १९७\n\n{A}\n{B}\n{C}\n", encoding="utf-8")
    assert chat.line_context(w, 1, 3)["bbox"] == PAGE[3]["bbox"]            # B, not the box counted third (A)
    assert chat.line_context(w, 1, 3)["text"] == B
    assert len(pat.draft(w, 1)["boxes"]) == 4
