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
    (book.gt_dir / "p0001.meta.json").write_text(json.dumps({"status": "blank"}), encoding="utf-8")
    assert htr.make_lines(book, lambda p: tmp_path / f"p{p}.png")["paired"] == []   # a page marked "no text": not training data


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


def test_confirmed_lines_are_checked_kept_and_used_first(book, monkeypatch, tmp_path):
    from amocr import pagelines

    with pytest.raises(ValueError):
        pagelines.save(book, 1, [[0, 0, 2, 2]], "Test")                 # no width or height
    with pytest.raises(ValueError):
        pagelines.save(book, 1, "not a list", "Test")
    rec = pagelines.save(book, 1, [[10, 60, 900, 110], [10, 5, 900, 50.4]], "Test")
    assert rec["lines"] == [[10, 5, 900, 50], [10, 60, 900, 110]] and rec["by"] == "Test"   # top to bottom
    pagelines.save(book, 1, [[10, 5, 900, 50]], "Other")
    assert len((book.page_dir(1) / "lines-history.jsonl").read_text(encoding="utf-8").splitlines()) == 1
    assert pagelines.pages_with_lines(book) == [1]
    image_of = lambda p: tmp_path / f"p{p}.png"                          # noqa: E731
    assert htr.page_job(book, 1, image_of) == {"image": str(tmp_path / "p1.png"), "lines": [[10, 5, 900, 50]]}
    assert htr.page_job(book, 2, image_of) == {"image": str(tmp_path / "p2.png")}      # the ink profile
    v = htr.line_models_dir(book) / "v001"
    v.mkdir(parents=True)
    (v / "model.safetensors").write_bytes(b"x")
    assert htr.page_job(book, 2, image_of)["segmodel"].endswith("model.safetensors")  # the book's line model
    assert "segmodel" not in htr.page_job(book, 1, image_of)                          # confirmed lines still first
    with pytest.raises(SystemExit, match="confirm at least 5"):
        htr.segtrain(book, image_of)


def test_confirmed_lines_travel_with_the_book(book, tmp_path):
    from amocr import pagelines
    from amocr.book import export, merge_in
    from amocr.sync import fingerprint

    before = fingerprint(book)
    pagelines.save(book, 2, [[0, 0, 100, 20]], "Test")
    assert fingerprint(book) != before                                   # the sync pushes it
    out = export(book)
    assert (out / "lines" / "p0002.json").exists()
    (book.page_dir(2) / "lines.json").unlink()
    assert merge_in(book, out)["lines"] == 1 and pagelines.confirmed(book, 2) == [[0, 0, 100, 20]]


def test_the_server_saves_confirmed_lines(book):
    import threading
    import urllib.request

    from amocr import server
    from amocr.catalog import load_works

    server.Handler.works = load_works()
    srv = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/api/{book.id}/3"
        body = json.dumps({"lines": [[5, 40, 300, 70], [5, 5, 300, 35]]}).encode()
        req = urllib.request.Request(url + "/lines", data=body, headers={"Content-Type": "application/json"}, method="POST")
        rec = json.loads(urllib.request.urlopen(req).read())
        assert rec["lines"][0] == [5, 5, 300, 35]
        got = json.loads(urllib.request.urlopen(url).read())
        assert got["lines"]["lines"] == rec["lines"]
    finally:
        srv.shutdown()


def _slanted_leaves(counts=(5, 4), slope=0.03, w=2400):
    """Like _leaves, but each leaf's lines drift down to the right (a leaf lying askew on the film)."""
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(2)
    im = np.full((1000, w), 60, np.uint8)
    truth = []
    for top, n in zip((60, 540), counts):
        for x in range(w):                                   # the leaf, slanted like its lines
            y = top + int(slope * x)
            im[y:y + 360, x] = 215
        for k in range(n):
            y0 = top + 40 + k * 60
            truth.append(y0 + 17)                             # the line's middle at x = 0
            x = 150
            while x < w - 150:
                cw = int(rng.integers(18, 34))
                for xx in range(x, x + cw):
                    y = y0 + int(slope * xx)
                    im[y:y + 34, xx] = 40
                x += cw + int(rng.integers(6, 16))
    return im, truth


def test_counted_lines_are_ruled_along_the_slant():
    w = pytest.importorskip("amocr.htr_worker")
    im, truth = _slanted_leaves()
    boxes = w.rule_lines(im, [5, 4])
    assert len(boxes) == 9
    for b, mid in zip(boxes, truth):
        assert len(b) == 5 and abs(b[4] - 0.03 * (b[2] - b[0])) < 0.012 * (b[2] - b[0])   # slanted with the leaf
        at = (b[1] + b[3]) / 2 - 0.03 * b[0]                                              # its middle, back at x = 0
        assert abs(at - mid) < 20, (b, mid)
    level = w.rule_lines(_leaves(5, 4), [5, 4])
    assert len(level) == 9 and all(len(b) == 4 for b in level)                            # level leaves, level boxes


def test_a_slanted_line_is_cut_out_level():
    w = pytest.importorskip("amocr.htr_worker")
    np = pytest.importorskip("numpy")
    from PIL import Image, ImageDraw

    im = Image.new("L", (400, 200), 255)
    ImageDraw.Draw(im).line((20, 60, 380, 120), fill=0, width=6)
    li = np.asarray(w.line_image(im, [20, 40, 380, 80, 60]))
    assert li.shape == (40, 360)
    dark_rows = {int(np.argmin(li[:, x])) for x in range(10, 350, 20)}
    assert max(dark_rows) - min(dark_rows) <= 2                          # the line runs level in its image
    xml = w._pagexml("p.png", (400, 200), [[20, 40, 380, 80, 60], [20, 100, 380, 140]])
    assert 'points="20,40 380,100 380,140 20,80"' in xml and 'Baseline points="20,70 380,130"' in xml


def test_slanted_and_proposed_lines(book, tmp_path, monkeypatch):
    from amocr import pagelines
    from amocr.book import export, merge_in

    rec = pagelines.save(book, 1, [[10, 60, 900, 110, 0], [10, 5, 900, 50, 40]], "Test")
    assert rec["lines"] == [[10, 5, 900, 50, 40], [10, 60, 900, 110]]          # a slant of 0 is left out
    assert pagelines.enclosing([10, 5, 900, 50, -40]) == [10, -35, 900, 50]
    with pytest.raises(ValueError, match="45"):
        pagelines.save(book, 1, [[10, 500, 100, 550, 200]], "Test")
    with pytest.raises(ValueError):
        pagelines.save(book, 1, [[10, 5, 900, 50, True]], "Test")

    assert htr.parse_counts("3-5:5+5, 4:5+4 9:1+0") == {3: [5, 5], 4: [5, 4], 5: [5, 5], 9: [1, 0]}
    for bad in ("3-1:5+5", "3:0+0", "3:5,5", "x:1"):
        with pytest.raises(ValueError):
            htr.parse_counts(bad)
    jobs = []

    def fake_worker(cmd, path):
        assert cmd == "rule"
        js = json.loads(open(path, encoding="utf-8").read())
        jobs.extend(js)
        return {"pages": [{"image": j["image"], "lines": [[0, 10 * k, 100, 10 * k + 8, 4] for k in range(sum(j["counts"]))]} for j in js]}

    monkeypatch.setattr(htr, "worker", fake_worker)
    r = htr.propose(book, lambda p: tmp_path / f"p{p}.png", {1: [5, 5], 2: [1, 2]}, log=lambda *_: None)
    assert r == {"proposed": {2: 3}, "skipped_confirmed": [1]}             # confirmed lines are left alone
    assert [j["counts"] for j in jobs] == [[1, 2]]
    prop = pagelines.load_proposed(book, 2)
    assert prop["by"] == "Claude" and len(prop["lines"]) == 3 and "1+2" in prop["note"]
    assert pagelines.confirmed(book, 2) is None and htr.page_job(book, 2, lambda p: "x") == {"image": "x"}   # never used as confirmed
    out = export(book)
    assert (out / "lines" / "p0002.proposed.json").exists()
    (book.page_dir(2) / "lines-proposed.json").unlink()
    merge_in(book, out)
    assert pagelines.load_proposed(book, 2)["lines"] == prop["lines"] and not (book.page_dir(2) / "lines.json").exists()


def test_manuscript_model_jobs_run_on_their_own_and_report_how_they_ended(book, monkeypatch, tmp_path):
    import os
    import subprocess
    import sys
    import time

    from amocr import htrjobs, pagelines

    with pytest.raises(ValueError, match="manuscript"):
        htrjobs.start(book, "segtrain", "Test")
    book.extra["kind"] = "manuscript"
    with pytest.raises(ValueError, match="at least 5"):
        htrjobs.start(book, "segtrain", "Test")
    with pytest.raises(ValueError, match="no base model"):
        htrjobs.start(book, "read", "Test", model="base")
    with pytest.raises(ValueError, match="no trained model"):
        htrjobs.start(book, "read", "Test", model="latest")
    st = htrjobs.status(book)
    assert st["manuscript"] and st["confirmed"] == 0 and st["job"] is None and not st["base"]

    # a real job, in a process of its own: the server claims a base model, the job finds none and says so
    monkeypatch.setattr(htr, "base_model", lambda: tmp_path / "base.safetensors")
    job = htrjobs.start(book, "read", "Coordinator", model="base")
    assert job["argv"] == ["htr", book.id, "read", "--model", "base"] and job["status"] == "running"
    for _ in range(200):
        if htrjobs.current()["status"] != "running":
            break
        time.sleep(0.1)
    st = htrjobs.status(book)
    assert st["job"]["status"] == "failed" and st["job"]["by"] == "Coordinator" and st["job"]["this_book"]
    assert any("no base model" in ln for ln in st["job"]["tail"])

    # a job whose process is gone without an outcome was stopped: interrupted
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    htrjobs._write(st["job"] | {"status": "running", "pid": dead.pid, "ended": None})
    assert htrjobs.current()["status"] == "interrupted"
    htrjobs._write(st["job"] | {"status": "running", "pid": os.getpid()})
    with pytest.raises(RuntimeError, match="already busy"):
        htrjobs.start(book, "read", "Test", model="base")
    htrjobs._write(st["job"])
    for p in range(1, 4):
        pagelines.save_proposed(book, p, [[0, 0, 100, 20]], "Claude")
    assert htrjobs.status(book)["proposed"] == 3


def test_the_pages_view_offers_manuscript_models_to_coordinators(book):
    import threading
    import urllib.error
    import urllib.request

    from amocr import server
    from amocr.catalog import load_works

    works = load_works()
    works[book.id].extra["kind"] = "manuscript"
    server.Handler.works = works
    srv = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/api/{book.id}"
        assert json.loads(urllib.request.urlopen(url + "/grid").read())["manuscript"] is True
        st = json.loads(urllib.request.urlopen(url + "/htr").read())
        assert st["can_run"] and st["confirmed"] == 0 and st["line_model"] is None      # local: the one person may run
        req = urllib.request.Request(url + "/htr", data=json.dumps({"action": "segtrain"}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 400 and "at least 5" in json.loads(e.value.read())["error"]
    finally:
        srv.shutdown()
