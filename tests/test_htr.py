"""The manuscript-hand model's plumbing: pairing transcribed lines with line images, the Newa to
Devanagari table, the line finder, and readings saved like an engine's. Kraken itself isn't needed: the
worker is replaced by a stand-in."""

import json

import pytest

from amocr import htr


def test_text_lines_leave_out_folios_margins_and_lines_with_gaps():
    saved = "[1v]\nॐ नमः शिवाय ॥\n[margin: श्री]\nप्रात⟨रु⟩त्थाय\nविधि [3] स्नानं\n\n[2r]\nसन्ध्या […]\nततः ॥ १२ ॥\n१०\n"
    assert htr.text_lines(saved) == ["ॐ नमः शिवाय ॥", "प्रातरुत्थाय", None, None, "ततः ॥ १२ ॥"]


def test_newa_letters_become_devanagari():
    w = pytest.importorskip("amocr.htr_worker")
    t = w.newa_to_devanagari()
    newa = "\U0001140e\U00011442\U00011422\U00011435\U0001144b\U0001144c"     # ka, virama, dha, aa, danda, double danda
    assert newa.translate(t) == "क्धा।॥"
    assert "\U00011423".translate(t) == "न" and "\U00011424".translate(t) == "न्ह"      # na; Newar nha written out


def _leaves(n_top, n_bottom, w=2400):
    """A synthetic exposure: two light leaves on a dark ground, each with n lines of 'letters'."""
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(1)
    im = np.full((900, w), 60, np.uint8)
    for top, n in ((60, n_top), (500, n_bottom)):
        im[top:top + 340] = 215
        for k in range(n):
            y = top + 40 + k * 60
            x = 150
            while x < w - 150:
                cw = int(rng.integers(18, 34))
                im[y:y + 34, x:x + cw] = 40                     # a letter
                im[y:y + 4, x:x + cw + 6] = 40                  # its headline-ish top
                x += cw + int(rng.integers(6, 16))
    return im


def test_line_finder_finds_each_line_and_not_the_leaf_edges():
    w = pytest.importorskip("amocr.htr_worker")
    boxes = w.find_lines(_leaves(5, 4))
    assert len(boxes) == 9
    assert all(b[1] < b[3] and b[0] < b[2] for b in boxes) and boxes == sorted(boxes, key=lambda b: b[1])


@pytest.fixture
def book(tmp_path, monkeypatch):
    import pymupdf

    from amocr.book import add
    from amocr.cli import main

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path / "data"))
    main(["init", "--operator", "Test"])
    doc = pymupdf.open()
    for _ in range(3):
        doc.new_page(width=400, height=150)
    pdf = tmp_path / "Leaves.pdf"
    doc.save(pdf)
    w = add(pdf, title="A manuscript")
    w.gt_dir.mkdir(parents=True, exist_ok=True)
    (w.gt_dir / "p0001.txt").write_text("[1v]\nएकम्\nद्वे\nत्रीणि [3]\n", encoding="utf-8")
    (w.gt_dir / "p0002.txt").write_text("[2r]\nचत्वारि\nपञ्च\n", encoding="utf-8")
    return w


def test_lines_are_paired_only_when_the_counts_agree(book, monkeypatch, tmp_path):
    calls = []

    def fake_worker(cmd, *args, timeout=None):
        jobs = json.loads(open(args[-1], encoding="utf-8").read())
        calls.append((cmd, jobs))
        if cmd == "segment":                                   # page 1: 3 lines on the image; page 2: 3 (two transcribed)
            return {"pages": [{"image": j["image"], "lines": [[0, 10 * k, 100, 10 * k + 9] for k in range(3)]} for j in jobs]}
        if cmd == "crop":
            return {"lines": sum(len(j["lines"]) for j in jobs)}
        raise AssertionError(cmd)

    monkeypatch.setattr(htr, "worker", fake_worker)
    r = htr.make_lines(book, lambda p: tmp_path / f"p{p}.png")
    assert r["paired"] == [1] and r["mismatched"] == {2: {"transcribed": 2, "on_image": 3}}
    crop = [j for c, j in calls if c == "crop"][0][0]["lines"]
    assert [(ln["name"], ln["text"]) for ln in crop] == [("p0001-01", "एकम्"), ("p0001-02", "द्वे")]   # the line with a gap: left out
    assert r["lines"] == 2 and r["skipped_lines"] == 1


def test_training_refuses_with_too_few_lines(book, monkeypatch, tmp_path):
    monkeypatch.setattr(htr, "make_lines", lambda w, i, log=print: {"lines": 4, "paired": [1], "mismatched": {2: {}}})
    with pytest.raises(SystemExit, match="transcribe a few more pages"):
        htr.train(book, lambda p: tmp_path / "x.png")


def test_readings_are_saved_like_an_engines(book, monkeypatch, capsys):
    from amocr.cli import main

    v = htr.models_dir(book) / "v001"
    v.mkdir(parents=True)
    (v / "model.safetensors").write_bytes(b"x")
    (v / "model.json").write_text(json.dumps({"cer": 0.08, "base": "x"}), encoding="utf-8")

    def fake_worker(cmd, *args, timeout=None):
        assert cmd == "read" and args[0].endswith("model.safetensors")
        jobs = json.loads(open(args[1], encoding="utf-8").read())
        return {"pages": [{"image": j["image"], "lines": [{"text": "ॐ नमः", "conf": 91.0, "bbox": [0, 0, 9, 9]},
                                                          {"text": "शिवाय", "conf": 85.0, "bbox": [0, 10, 9, 19]}]} for j in jobs]}

    monkeypatch.setattr(htr, "worker", fake_worker)
    main(["htr", book.id, "read"])                             # pages 1 and 2 are saved: only page 3 is read
    out = capsys.readouterr().out
    assert "reading 1 pages with model v001" in out
    rec = json.loads((book.page_dir(3) / "ocr" / "htr-v001.json").read_text(encoding="utf-8"))
    assert rec["text"] == "ॐ नमः\nशिवाय" and rec["confidence"] == 88.0 and rec["engine"] == "htr" and rec["page"] == 3
    from amocr import server
    from amocr.catalog import load_works

    assert server._pages(load_works()[book.id])[2]["engines"] == ["htr-v001"]


def test_check_measures_the_base_model_and_read_can_use_it(book, monkeypatch, tmp_path, capsys):
    from amocr.cli import main

    base = htr.htr_dir() / "base"
    base.mkdir(parents=True)
    (base / "model.safetensors").write_bytes(b"x")
    (base / "model.json").write_text(json.dumps({"cer": 0.153}), encoding="utf-8")
    seen = {}

    def fake_worker(cmd, *args, timeout=None):
        jobs = json.loads(open(args[-1], encoding="utf-8").read())
        if cmd == "segment":
            return {"pages": [{"image": j["image"], "lines": [[0, 10 * k, 100, 10 * k + 9] for k in range(3)]} for j in jobs]}
        if cmd == "crop":
            from pathlib import Path

            for j in jobs:
                for ln in j["lines"]:
                    (Path(j["out_dir"]) / f"{ln['name']}.png").write_bytes(b"")
            return {"lines": sum(len(j["lines"]) for j in jobs)}
        if cmd == "evaluate":
            seen["model"], seen["lines"] = args[0], jobs
            return {"cer": 0.31, "lines": len(jobs), "samples": [], "worst": [{"line": "p0001-01", "cer": 0.5, "truth": "एकम्", "read": "एकं"}]}
        if cmd == "read":
            seen["read"] = args[0]
            return {"pages": [{"image": j["image"], "lines": [{"text": "ॐ", "conf": 50.0, "bbox": [0, 0, 9, 9]}]} for j in jobs]}
        raise AssertionError(cmd)

    monkeypatch.setattr(htr, "worker", fake_worker)
    main(["htr", book.id, "check", "--model", "base"])
    out = capsys.readouterr().out
    from pathlib import Path

    assert Path(seen["model"]).parts[-2:] == ("base", "model.safetensors") and len(seen["lines"]) == 2
    assert "model base: character error rate 31.0% on 2 transcribed lines" in out and "too many errors to start from" in out
    main(["htr", book.id, "read", "--model", "base"])
    assert Path(seen["read"]).parts[-2:] == ("base", "model.safetensors")
    assert (book.page_dir(3) / "ocr" / "htr-base.json").exists()
    with pytest.raises(SystemExit, match="no trained model yet"):
        main(["htr", book.id, "read"])                        # no book model: says how to use the base one
