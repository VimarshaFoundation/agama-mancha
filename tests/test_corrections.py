"""The correction log: every change to every line, worked out from page history, with who and how."""

import json

import pytest


@pytest.fixture
def book(tmp_path, monkeypatch):
    import pymupdf

    from amocr.book import add
    from amocr.cli import main

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path / "data"))
    main(["init", "--operator", "Test"])
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page(width=400, height=150)
    pdf = tmp_path / "Book.pdf"
    doc.save(pdf)
    w = add(pdf, title="A book")
    ocr = w.page_dir(1) / "ocr"
    ocr.mkdir(parents=True, exist_ok=True)
    (ocr / "htr-base.json").write_text(json.dumps({"text": "धर्मक्षेत्रे कुरुक्षेत्रे\nसमवेता युयुत्सवः\n"}), encoding="utf-8")
    return w


def _save(w, page, text, who, status="draft", how="save", detail=None):
    from amocr import history

    meta = {"saved": f"2026-12-0{page}T10:0{len(history.load(w, page))}:00+00:00", "reviewer": who, "status": status,
            "verified": status == "validated"}
    history.record(w, page, text, meta, how, detail)
    w.gt_dir.mkdir(parents=True, exist_ok=True)
    (w.gt_dir / f"p{page:04d}.txt").write_text(text, encoding="utf-8")
    (w.gt_dir / f"p{page:04d}.meta.json").write_text(json.dumps(meta), encoding="utf-8")


def test_every_line_change_is_logged_with_who_and_how(book):
    from amocr import corrections

    _save(book, 1, "धर्मक्षेत्रे कुरुक्षेत्रे\nसमवेता युयुत्सवः\n", "Asha")                     # same as the machine: nothing
    assert corrections.entries(book) == []
    _save(book, 1, "धर्मक्षेत्रे कुरुक्षेत्रे\nसमवेता  युयुत्सवः ।\nमामकाः\n", "Asha")
    _save(book, 1, "धर्मक्षेत्रे कुरुक्षेत्रे\nसमवेता  युयुत्सवः ।\nमामकाः पाण्डवाः\n", "Ravi", how="suggestions",
          detail={"rule": "r7", "note": "missing word"})
    _save(book, 1, "धर्मक्षेत्रे कुरुक्षेत्रे\nसमवेता  युयुत्सवः ।\nमामकाः पाण्डवाः\n", "Gita", status="proofread")
    _save(book, 2, "एकम्\nद्वे\n", "Ravi", how="chat", detail={"proposed_by": "Claude", "message": "m1"})
    es = corrections.entries(book)
    p1 = [e for e in es if e["page"] == 1]
    assert [(e["v"], e["n"], e["kind"]) for e in p1] == [(2, 2, "changed"), (2, 3, "added"), (3, 3, "changed"), (4, None, "status")]
    ch = p1[0]
    assert ch["before"] == "समवेता युयुत्सवः" and ch["after"] == "समवेता  युयुत्सवः ।" and ch["by"] == "Asha" and ch["how"] == "save"
    assert ["+", " ।"] in ch["segments"] and p1[1]["against"] == "version 1"
    assert p1[2]["rule"] == "r7: missing word" and p1[2]["by"] == "Ravi"
    assert p1[3]["before"] == "draft" and p1[3]["after"] == "proofread" and p1[3]["by"] == "Gita"
    p2 = [e for e in es if e["page"] == 2]
    assert len(p2) == 2 and all(e["kind"] == "added" and e["proposed_by"] == "Claude" for e in p2)
    assert p2[0]["against"] == "nothing (transcribed)"

    q = corrections.query(book, by="Ravi")
    assert q["matching"] == 3 and q["counts"]["total"] == 6 and q["counts"]["pages"] == 2
    assert q["entries"][0]["page"] == 2                                     # newest first
    assert corrections.query(book, how="suggestions")["matching"] == 1
    assert corrections.query(book, page=1, kind="status")["matching"] == 1
    csv = corrections.to_csv(es)
    assert csv.splitlines()[0].startswith("page,v,n,kind,before,after") and "r7: missing word" in csv


def test_rule_and_chat_fixes_record_where_they_came_from(book):
    from amocr import chat, history, patterns

    _save(book, 1, "धर्मक्षेत्रे कुरुक्षेत्रे\nसमवेता युयुत्सवो\n", "Asha")
    r = patterns.add_rule(book, "word", "युयुत्सवो", "युयुत्सवः", note="visarga")
    occ = next(o for o in patterns.suggest(book) if o["rule"] == r["id"])
    patterns.decide(book, occ, True)
    assert history.load(book, 1)[-1]["detail"] == {"rule": r["id"], "note": "visarga"}

    q = chat.post(book, "user", "line 2?", page=1, n=2)
    a = chat.post(book, "ai", "a word is missing", reply_to=q["id"], model="qwen",
                  actions=[{"type": "line", "page": 1, "n": 2, "from": "समवेता युयुत्सवः", "to": "समवेता युयुत्सवः ।"}])
    chat.apply(book, a["id"], 0)
    assert history.load(book, 1)[-1]["detail"] == {"proposed_by": "local AI (qwen)", "message": a["id"]}


def test_the_viewer_serves_the_log_and_its_downloads(book):
    import threading
    import urllib.request

    from amocr import server
    from amocr.catalog import load_works

    _save(book, 1, "धर्मक्षेत्रे कुरुक्षेत्रे\nसमवेता युयुत्सवाः\n", "Asha")
    server.Handler.works = load_works()
    srv = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_address[1]}/api/{book.id}/corrections"
        d = json.loads(urllib.request.urlopen(url + "?by=Asha").read())
        assert d["matching"] == 1 and d["entries"][0]["after"] == "समवेता युयुत्सवाः"
        r = urllib.request.urlopen(url + ".csv")
        assert "attachment" in r.headers["Content-Disposition"] and "युयुत्सवाः" in r.read().decode("utf-8-sig")
        assert json.loads(urllib.request.urlopen(url + ".json?page=2").read()) == []
    finally:
        srv.shutdown()
