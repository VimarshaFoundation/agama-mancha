from amocr.cli import parse_pages
from amocr.engines.tesseract import lines_to_text, parse_tsv
from amocr.metrics import cer, normalize
from amocr.pages import native_dpi
from amocr.textcheck import classify


def test_classify():
    assert classify("") == "none"
    assert classify("ब्रह्मादीनां प्रयच्छन्ति स्वबलेन समं फलम् । " * 3) == "devanagari"
    assert classify("brahmādīnāṃ prayacchanti svabalena samaṃ phalam " * 3) == "iast"
    # Kruti Dev style legacy-font junk: Latin letters, no diacritics
    assert classify("czãknhuka iz;PNfUr Locysu lea Qye~ " * 3) == "suspect"


def test_normalize_and_cer():
    assert normalize("फलम् || ३९ ||") == normalize("फलम् ॥ ३९ ॥")
    assert cer("फलम्", "फलम्") == 0.0
    assert cer("फलम", "फलम्") == 1 / 4
    assert cer("a b", "ab", ignore_space=True) == 0.0


def test_parse_pages():
    assert parse_pages("1,5,10-12", 20) == [1, 5, 10, 11, 12]
    assert parse_pages(None, 3) == [1, 2, 3]


def test_native_dpi_rotated():
    row = {"image_px": [2892, 1830], "rotation": 270, "width_pt": 439.0}
    assert native_dpi(row) == 300


def test_parse_tsv():
    hdr = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    rows = [
        "5\t1\t1\t1\t1\t1\t10\t10\t50\t20\t90\tफलम्",
        "5\t1\t1\t1\t1\t2\t70\t10\t10\t20\t80\t।",
        "5\t1\t2\t1\t1\t1\t10\t50\t50\t20\t60\tइसी",
    ]
    lines = parse_tsv(hdr + "\n".join(rows) + "\n")
    assert [ln["text"] for ln in lines] == ["फलम् ।", "इसी"]
    assert lines[0]["conf"] == 85.0
    assert lines_to_text(lines) == "फलम् ।\n\nइसी\n"
    assert parse_tsv("") == []


def test_parse_tsv_rejects_plain_text():
    import pytest

    # What Tesseract prints when the "tsv" config isn't found: plain text, not TSV.
    with pytest.raises(RuntimeError):
        parse_tsv("फलम् ।\n")


def test_claude_validate():
    import pytest

    from amocr.catalog import Work
    from amocr.claude_session import to_text, validate

    w = Work(id="SL-0001", title="t", languages=["san"], sha256="x")
    res = {"work": "SL-0001", "page": 5, "mode": "direct",
           "regions": [{"type": "verse", "verse": "1", "lines": ["क ।", "ख ॥ १ ॥"]}]}
    assert validate(res, w, 5, None) == []
    assert to_text(res) == "क ।\nख ॥ १ ॥\n"
    assert any("dropped" in x for x in validate(res, w, 5, "a\nb\nc\nd\ne\n"))
    with pytest.raises(ValueError):
        validate(res | {"page": 6}, w, 5, None)
    with pytest.raises(ValueError):
        validate(res | {"regions": [{"type": "bogus", "lines": []}]}, w, 5, None)


def test_model_checksums_match_git_blob_ids():
    from amocr.setup import _git_blob_id

    assert _git_blob_id(b"") == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"  # git's empty blob


def test_surya_html_to_lines():
    from amocr.engines.surya import html_to_lines

    h = "<p>क ख ग<sup>१</sup> ।<br/>घ ङ ॥ १ ॥</p>"
    assert html_to_lines(h) == ["क ख ग१ ।", "घ ङ ॥ १ ॥"]
    assert html_to_lines("<p>a &amp; b</p><p>c</p>") == ["a & b", "c"]


def test_surya_split_like():
    from amocr.engines.surya import split_like

    # Re-flowed paragraph split back along three printed lines of similar length.
    text = "अ आ इ ई उ ऊ ए ऐ ओ"
    assert split_like(text, ["अ आ इ", "ई उ ऊ", "ए ऐ ओ"]) == ["अ आ इ", "ई उ ऊ", "ए ऐ ओ"]
    # Breaks follow line lengths, not exact words, so a misread word in a target line is harmless.
    assert split_like(text, ["अ आ इ", "ईई उ ऊ", "ए ऐ ओ"])[0] == "अ आ इ"
    assert split_like("एक", ["x", "y"]) == ["एक", ""]
    # Garbled target lines (as Tesseract's often are) must not move a break by a word.
    text = "वर्णन प्रसङ्ग में सर्व प्रथम ध्यान की बात कही गयी है । अपना शरीर ही"
    targets = ["वर्णन प्रसद्ध में सवं प्रथम ध्यान की", "बात कही गयी है। अपना शरीर ही"]
    assert split_like(text, targets) == ["वर्णन प्रसङ्ग में सर्व प्रथम ध्यान की", "बात कही गयी है । अपना शरीर ही"]
    assert split_like("एक दो", ["only one line"]) == ["एक दो"]


def test_surya_place_lines():
    from amocr.engines import surya

    def place_lines(texts, box, tess):
        return surya.place_lines(texts, box, surya.printed_lines(surya.share_out([(box, " ".join(texts))], tess)[0]))

    def tl(text, box, words):
        return {"text": text, "bbox": box, "words": [{"text": t, "bbox": b} for t, b in words]}

    tess = [tl("क ख", [10, 10, 100, 30], [("क", [10, 10, 40, 30]), ("ख", [60, 10, 100, 30])]),
            tl("ग घ", [10, 40, 100, 60], [("ग", [10, 40, 40, 60]), ("घ", [60, 40, 100, 60])]),
            tl("elsewhere", [10, 500, 100, 520], [("elsewhere", [10, 500, 100, 520])])]
    out = place_lines(["क ख ग घ"], [0, 0, 120, 70], tess)
    assert [(x["text"], x["bbox"], x["box"]) for x in out] == [("क ख", [10, 10, 100, 30], "tesseract"), ("ग घ", [10, 40, 100, 60], "tesseract")]
    assert [w["bbox"] for w in out[1]["words"]] == [[10, 40, 40, 60], [60, 40, 100, 60]]
    # A Tesseract line that runs across two blocks (page number + running title) is cut at the block edge.
    head = [tl("१९८ श्रीमालिनी", [10, 10, 500, 40], [("१९८", [10, 10, 60, 40]), ("श्रीमालिनी", [300, 10, 500, 40])])]
    assert place_lines(["१९८"], [0, 0, 100, 50], head)[0]["bbox"] == [10, 10, 60, 40]
    assert place_lines(["श्रीमालिनी"], [250, 0, 520, 50], head)[0]["bbox"] == [300, 10, 500, 40]
    # Line counts that can't be matched: the block is shared out evenly, and marked as estimated.
    est = place_lines(["a", "b"], [0, 0, 100, 40], [])
    assert [(x["bbox"], x["box"]) for x in est] == [([0, 0, 100, 20], "estimated"), ([0, 20, 100, 40], "estimated")]
    assert est[0]["words"][0]["box"] == "estimated"


def test_surya_word_boxes():
    from amocr.engines.surya import word_boxes

    tw = [{"text": "स्वदेहं", "bbox": [0, 0, 100, 30]}, {"text": "चिन्तयेत्", "bbox": [120, 0, 260, 30]},
          {"text": "कष्णं", "bbox": [280, 0, 360, 30]}]  # Tesseract misread कृष्णं
    out = word_boxes("स्वदेहं चिन्तयेत्कृष्णं", [0, 0, 360, 30], tw)
    assert [w["text"] for w in out] == ["स्वदेहं", "चिन्तयेत्कृष्णं"]
    assert out[0]["bbox"] == [0, 0, 100, 30] and out[1]["bbox"] == [120, 0, 360, 30]  # one Surya word over two Tesseract words
    assert all(w["box"] == "tesseract" for w in out)
    assert word_boxes("एक दो", [0, 0, 100, 20], [])[1]["box"] == "estimated"


def _review_base():
    return [{"text": "शीर्षक", "bbox": [0, 0, 10, 10], "block": 1, "label": "PageHeader"},
            {"text": "क ख ।", "bbox": [0, 20, 10, 30], "block": 2, "label": "Text"},
            {"text": "ग घ ॥ १ ॥", "bbox": [0, 40, 10, 50], "block": 2, "label": "Text"},
            {"text": "टीका", "bbox": [0, 60, 10, 70], "block": 3, "label": "Text"}]


def test_review_apply():
    from amocr.claude_review import apply_review, regions

    res = {"changes": [{"line": 2, "to": "क ग ।", "why": "misread"}, {"line": 4, "to": "टीका", "why": "unchanged"}],
           "insert": [{"after": 3, "text": "ङ च ॥ २ ॥", "why": "missed"}],
           "delete": [{"line": 1, "why": "smudge"}],
           "block_types": {"2": "verse", "3": "commentary"}}
    lines, changes, warnings = apply_review(res, _review_base())
    assert [ln["text"] for ln in lines] == ["क ग ।", "ग घ ॥ १ ॥", "ङ च ॥ २ ॥", "टीका"]
    assert lines[2]["bbox"] == [0, 40, 10, 50] and lines[2]["type"] == "verse"
    assert [c["to"] for c in changes] == ["", "क ग ।", "ङ च ॥ २ ॥"]  # an unchanged "change" isn't recorded
    assert any("deleted" in w for w in warnings)
    assert [(r["type"], len(r["lines"])) for r in regions(lines)] == [("verse", 3), ("commentary", 1)]
    # Nothing to correct is a valid answer.
    lines, changes, _ = apply_review({"changes": []}, _review_base())
    assert len(lines) == 4 and changes == [] and lines[0]["type"] == "header"


def test_review_apply_rejects_bad_edits():
    import pytest

    from amocr.claude_review import apply_review

    for bad in ({"changes": [{"line": 9, "to": "x"}]}, {"changes": [{"line": 2, "to": ""}]},
                {"changes": [{"line": 2, "to": "a"}, {"line": 2, "to": "b"}]}, {"insert": [{"after": 7, "text": "x"}]},
                {"block_types": {"2": "poem"}}):
        with pytest.raises(ValueError):
            apply_review(bad, _review_base())


def test_review_sheets(tmp_path):
    from PIL import Image

    from amocr.claude_review import MAX_PIXELS, MAX_W, build_sheets

    page = tmp_path / "page.png"
    Image.new("L", (1830, 2900), 255).save(page)
    lines = [{"bbox": [100, 100 + 60 * i, 1700, 145 + 60 * i]} for i in range(30)]
    sheets = build_sheets(page, lines, tmp_path)
    assert len(sheets) >= 2
    for s in sheets:
        im = Image.open(s)
        assert im.width <= MAX_W and im.width * im.height <= MAX_PIXELS


def test_screen_check_packet(tmp_path):
    import json
    from types import SimpleNamespace

    import pytest
    from PIL import Image

    from amocr.claude_review import prep_check, screen_text

    work = SimpleNamespace(id="B-x")
    lines = [{"text": f"पंक्ति {i}", "bbox": [10, 10 + 50 * i, 900, 50 + 50 * i], "block": 1, "label": "Text",
              "tess": "भिन्न" if i == 4 else None} for i in range(1, 7)]
    (tmp_path / "lines.json").write_text(json.dumps({"base": "surya-2.5-x", "lines": lines}, ensure_ascii=False), encoding="utf-8")
    assert "  3  पंक्ति 3" in screen_text(9, lines) and "T:" not in screen_text(9, lines)
    page = tmp_path / "page.png"
    Image.new("L", (1000, 400), 255).save(page)
    (tmp_path / "flags.json").write_text(json.dumps({"work": "B-x", "page": 9, "flags": [{"line": 2, "why": "non-word"}]}), encoding="utf-8")
    by_claude, by_tess = prep_check(work, 9, page, tmp_path)
    assert (by_claude, by_tess) == ([2], [4])
    check = (tmp_path / "check.txt").read_text(encoding="utf-8")
    assert "  2  पंक्ति 2" in check and "flagged: non-word" in check and "T: भिन्न" in check and "  3  " not in check
    assert list(tmp_path.glob("check*.png"))
    (tmp_path / "flags.json").write_text(json.dumps({"work": "B-x", "page": 9, "flags": [{"line": 7}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        prep_check(work, 9, page, tmp_path)


def test_surya_classify():
    from amocr.engines.surya import classify

    verse = ["स्वदेहं चिन्तयेत्कृष्णं वृत्तं १षट्बिन्दुलाञ्छितम् ।", "चलं सचूचूशब्दं च वायवीं धारणां श्रितः ॥ ३४ ॥",
             "चलत्वं कफजव्याधिविच्छेदाद्वायुवद्भवेत् ।", "षण्मासमभ्यसेद्योगी२ तद्गतेनान्तरात्मना ॥ ३५ ॥", "पश्यते वायुतत्त्वेशानशुद्धानखिलानपि ।"]
    out = classify("Text", verse)
    assert [x["type"] for x in out] == ["verse"] * 5
    assert [x.get("verse") for x in out] == ["34", "34", "35", "35", None]  # last line continues on the next page
    prose = ["यहाँ से वायवी धारणा का वर्णन किया जा रहा है । वायवी धारणा भी", "योगियों की महत्त्वपूर्ण धारणा है ।",
             "होते थे । आजकल इसका प्रचार नहीं के बराबर है । शास्त्र", "तक इस धारणा की धृति से साधक ॥ ३५-३६ ॥"]
    assert classify("Text", prose)[0] == {"type": "commentary", "explains": "35-36"}
    assert classify("PageHeader", ["१९७"]) == [{"type": "header"}]
    assert classify("Footnote", ["१. क० पु० पाठः"]) == [{"type": "footnote"}]
    assert classify("Text", ["१. श्रीत० ८।३४४"]) == [{"type": "footnote"}]
    assert classify("Text", ["मा० वि०—३"]) == [{"type": "signature"}]
    # Hindi lines that happen to end in daṇḍas are still commentary.
    hindi = ["इस प्रक्रिया में सिद्ध हो जाने पर उपलब्धि हो जाती है ।", "साधक इसी क्रम में प्राप्त कर लेता है ।",
             "का ध्यान करने पर तेज की पराकाष्ठा को प्राप्त कर लेता है ॥ ४१-४२ ॥"]
    assert {x["type"] for x in classify("Text", hindi)} == {"commentary"}


def test_patterns_mining_and_matching():
    from amocr.patterns import _matches, fragment, word_pairs

    base = "जो रङ्ग भाता है, वह भी योगमागियों के लिये ।"
    fixed = "जो रङ्ग आता है, वह भी योगमार्गियों के लिये ।"
    assert word_pairs(base, fixed) == [("भाता", "आता"), ("योगमागियों", "योगमार्गियों")]
    assert fragment("अग्निमन्त्रेश्वरस्व", "अग्निमन्त्रेश्वरत्व") == ("रस्", "रत्")
    assert fragment("भाता", "आता") == ("भात", "आत")  # would also hit भात (rice): fragment rules start off
    word = {"kind": "word", "from": "भाता", "to": "आता"}
    assert [m[:2] for m in _matches(word, "भाता है। अभाता भाता।")] == [(0, 4), (15, 19)]  # whole words only, not अभाता
    frag = {"kind": "fragment", "from": "रस्व", "to": "रत्व"}
    assert [m[2] for m in _matches(frag, "मन्त्रेश्वरस्व की")] == ["रत्व"]
    rx = {"kind": "regex", "from": r"(\S+)स्व\b", "to": r"\1त्व"}
    assert list(_matches(rx, "महेश्वरस्व"))[0][2] == "महेश्वरत्व"


def test_chat_round_trip(tmp_path, monkeypatch):
    import json

    import pytest

    from amocr import chat
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-chat", title="t", languages=["san"], sha256="x")
    ocr = w.page_dir(7) / "ocr"
    ocr.mkdir(parents=True)
    rec = {"text": "शीर्षक\n\nजो रङ्ग भाता है ।\nदूसरी पंक्ति ।\n",
           "lines": [{"text": "शीर्षक", "bbox": [0, 0, 10, 10]}, {"text": "जो रङ्ग भाता है ।", "bbox": [0, 20, 10, 30]},
                     {"text": "दूसरी पंक्ति ।", "bbox": [0, 40, 10, 50]}]}
    (ocr / "surya-2.5-0.24.0.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")

    q = chat.post(w, "user", "line 2 looks wrong", page=7, n=2)
    assert [m["id"] for m in chat.pending(w)] == [q["id"]]
    assert chat.line_context(w, 7, 2)["text"] == "जो रङ्ग भाता है ।"  # n counts lines of text, not blank lines
    act = chat.check_action(w, {"type": "line", "page": "7", "n": "2", "to": "जो रङ्ग आता है ।"})
    assert act["from"] == "जो रङ्ग भाता है ।"
    with pytest.raises(ValueError):
        chat.check_action(w, {"type": "rule", "id": "nope"})
    r = chat.post(w, "claude", "It reads आता.", reply_to=q["id"], actions=[act])
    assert chat.pending(w) == []
    assert chat.apply(w, r["id"], 0) == {"page": 7, "n": 2}
    assert (w.gt_dir / "p0007.txt").read_text(encoding="utf-8").split("\n")[2] == "जो रङ्ग आता है ।"
    meta = json.loads((w.gt_dir / "p0007.meta.json").read_text(encoding="utf-8"))
    assert meta["verified"] is False and meta["chat_fixes_applied"] == 1
    assert f"{r['id']}:0" in chat.applied(w)
    with pytest.raises(ValueError):
        chat.apply(w, r["id"], 0)  # only once
    # A fix proposed against text that has since changed is refused.
    stale = chat.post(w, "claude", "x", reply_to=q["id"], actions=[{"type": "line", "page": 7, "n": 3, "from": "old", "to": "new"}])
    with pytest.raises(ValueError):
        chat.apply(w, stale["id"], 0)
    assert not chat.listening(w)
    chat.heartbeat(w)
    assert chat.listening(w)


def test_draft_starts_from_claude_then_surya(tmp_path, monkeypatch):
    import json

    from amocr import patterns as pat
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-d", title="t", languages=["san"], sha256="x")
    ocr = w.page_dir(3) / "ocr"
    ocr.mkdir(parents=True)

    def put(name, text):
        (ocr / f"{name}.json").write_text(json.dumps({"text": text, "lines": [{"text": text.strip(), "bbox": [0, 0, 9, 9]}]},
                                                     ensure_ascii=False), encoding="utf-8")

    put("tesseract-san+hin-psm3-5.5.4", "t\n")
    assert pat.draft(w, 3)["source"].startswith("tesseract")
    put("surya-2.5-0.24.0", "s\n")
    assert pat.draft(w, 3)["text"] == "s\n"
    put("claude-code-review-claude-opus-5-5", "c\n")
    assert pat.draft(w, 3)["text"] == "c\n"  # what Proofread starts from
    assert pat.base_result(w, 3)[0].startswith("surya")  # mining still compares against the engine


def test_chat_check_range(tmp_path, monkeypatch):
    import json

    import pytest
    from PIL import Image

    from amocr import chat
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-rng", title="t", languages=["san"], sha256="x")
    ocr = w.page_dir(2) / "ocr"
    ocr.mkdir(parents=True)
    Image.new("L", (400, 300), 255).save(w.page_dir(2) / "image.png")
    lines = [{"text": f"पंक्ति {i}", "bbox": [10, 10 + 40 * i, 300, 40 + 40 * i]} for i in range(5)]
    (ocr / "surya-2.5-0.24.0.json").write_text(json.dumps({"text": "\n".join(x["text"] for x in lines) + "\n", "lines": lines},
                                                          ensure_ascii=False), encoding="utf-8")
    m = chat.post(w, "user", "Check lines 2–4", page=2, n=2, n2=4, kind="check")
    assert m["kind"] == "check" and m["n2"] == 4
    ctx = chat.range_context(w, 2, 2, 4)
    assert [x["n"] for x in ctx["lines"]] == [2, 3, 4] and ctx["image"].endswith("p0002-l02-04.png")
    assert Image.open(ctx["image"]).size == (310, 130)  # the three lines' boxes, plus a margin
    assert "n2" not in chat.post(w, "user", "one line", page=2, n=3, n2=3)
    with pytest.raises(ValueError):
        chat.post(w, "user", "backwards", page=2, n=4, n2=2)


def test_suspects_signals():
    from collections import Counter

    from amocr.suspects import CharModel, lookalikes, syllables

    assert syllables("स्वदेहं चिन्तयेत्कृष्णं वृत्तं १षट्बिन्दुलाञ्छितम् ।") == 16
    assert syllables("चलं सचूचूशब्दं च वायवीं धारणां श्रितः ॥ ३४ ॥") == 16
    rules = [["ो", "ी", "shape"], ["^भा", "आ", "shape"], ["+र्", "", "reph"]]
    got = {v for v, _ in lookalikes("देवो", rules)}
    assert "देवी" in got
    assert ("आता", "shape") in lookalikes("भाता", rules)
    assert "अमरार्चित" in {v for v, _ in lookalikes("अमराचित", rules)}
    assert lookalikes("देवो", []) == []  # nothing is built in: a book without a profile gets no look-alikes
    lm = CharModel(Counter({"मालिनी": 50, "देवी": 40, "उसी": 30, "विजय": 20}))
    assert lm.score("मालिनीविजय") > lm.score("मालिनोविजय")


def test_context_fixes_only_in_context(tmp_path, monkeypatch):
    import json
    import re

    from amocr import suspects as sus
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-ctx", title="t", languages=["hin"], sha256="x", extra={"profile": {"lookalikes": [["ो", "ी", "shape"]]}})
    text = ("उस की तरह है । " * 30 + "राम को दिया । " * 30 + "उस को तरह है । " * 2 + "\n")
    ocr = w.page_dir(1) / "ocr"
    ocr.mkdir(parents=True)
    (ocr / "surya-2.5-0.24.0.json").write_text(json.dumps({"text": text, "lines": [{"text": text.strip(), "bbox": [0, 0, 9, 9]}]},
                                                          ensure_ascii=False), encoding="utf-8")
    fixes = sus.context_fixes(w)
    assert [(f["from"], f["next"], f["to"]) for f in fixes] == [("को", "तरह", "की")]
    rx = re.compile(sus.context_regex(fixes[0]))
    assert rx.search("उस को तरह है") and not rx.search("राम को दिया")  # को stays को where it belongs


def test_material_setting(tmp_path, monkeypatch):
    import pytest

    from amocr import book, config

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    config.path().write_text('operator = "x"\nproton_root = "/shared-with-me/L"\nmirror = "/shared-with-me/M"\n', encoding="utf-8")
    assert config.load().material == "/shared-with-me/M"  # the old name still works
    config.save(config.Config(proton_root="/shared-with-me/L"))
    with pytest.raises(SystemExit, match="material folder not set"):
        book._mirror("/shared-with-me/L/T/B.pdf", config.load())  # never write into the library by default


def test_library_merge():
    from amocr.library import merge

    a = {"path": "T/a.pdf", "name": "a.pdf", "folder": "T", "size": 10, "modified": "", "sha1": "x", "added_by": None}
    b = {"path": "T/b.pdf", "name": "b.pdf", "folder": "T", "size": 20, "modified": "", "sha1": "y", "added_by": None}
    e1, c1 = merge([], [a, b], "t1")
    assert c1["added"] == ["T/a.pdf", "T/b.pdf"] and all(e["state"] == "new" for e in e1)
    moved = a | {"path": "S/a.pdf", "folder": "S"}
    e2, c2 = merge(e1, [moved], "t2")
    assert c2["moved"] == ["T/a.pdf -> S/a.pdf"] and c2["gone"] == ["T/b.pdf"]
    assert next(e for e in e2 if e["path"] == "S/a.pdf")["moved_from"] == ["T/a.pdf"]
    e3, c3 = merge(e2, [moved | {"sha1": "z"}], "t3")
    assert c3["changed"] == ["S/a.pdf"] and any(e["state"] == "gone" for e in e3)  # gone entries are kept


def test_library_page_marks_books_on_this_machine(tmp_path, monkeypatch):
    import json

    from amocr import library, server
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    entries, _ = library.merge([], [
        {"path": "T/a.pdf", "name": "a.pdf", "folder": "T", "size": 1, "modified": "", "sha1": "x", "added_by": None},
        {"path": "T/b.pdf", "name": "b.pdf", "folder": "T", "size": 2, "modified": "", "sha1": "y", "added_by": None},
    ], "t1")
    library.save({"root": "/shared-with-me/L/", "refreshed_at": "2026-11-25T00:00:00+00:00", "count": 2, "entries": entries})
    w = Work(id="B-1", title="A", languages=["san"], sha256="0", remote="/shared-with-me/L/T/a.pdf")
    out = server._library({"B-1": w})
    assert out["count"] == 2 and not out["refresh"]["running"]
    assert {e["path"]: e.get("book") for e in out["entries"]} == {"T/a.pdf": "B-1", "T/b.pdf": None}
    json.dumps(out)  # the page gets it as JSON


def test_library_names_with_slashes_and_unreadable_folders():
    from amocr.library import _seg, merge, split_path
    from amocr.proton import ProtonError

    assert _seg("Durga/ Shakta") == "Durga\\/ Shakta"
    assert split_path("Texts/Durga\\/ Shakta/b.pdf") == ["Texts", "Durga/ Shakta", "b.pdf"]

    a = {"path": "T/X/a.pdf", "name": "a.pdf", "folder": "T", "size": 1, "modified": "", "sha1": "x", "added_by": None}
    e1, _ = merge([], [a], "t1")
    e2, c2 = merge(e1, [], "t2", unread=["T/X"])  # T/X couldn't be listed this time
    assert c2["gone"] == [] and e2[0]["path"] == "T/X/a.pdf" and e2[0]["state"] != "gone"
    assert issubclass(ProtonError, Exception)


def test_inventory_facts(tmp_path):
    import pymupdf

    from amocr import inventory

    pdf = tmp_path / "t.pdf"
    doc = pymupdf.open()
    for _ in range(3):
        doc.new_page().insert_text((72, 72), "The study of the Tantra and the history of its schools is old. " * 3)
    doc.save(pdf)
    f = inventory.summarize(pdf)
    assert f["verdict"] == "text" and f["kinds"] == {"latin": 3} and f["pages"] == 3

    blank = tmp_path / "b.pdf"
    d2 = pymupdf.open()
    d2.new_page()
    d2.save(blank)
    assert inventory.summarize(blank)["verdict"] == "ocr"

    stub = tmp_path / "s.pdf"
    stub.write_bytes(b"bplist00\x00\x01")
    assert inventory.summarize(stub)["why"].startswith("a macOS placeholder")
    html = tmp_path / "h.pdf"
    html.write_text("<!DOCTYPE html><html><body>blocked</body></html>")
    assert inventory.summarize(html)["verdict"] == "notpdf"
    assert inventory.page_kind("dk;Z djrs gS vkSj ;g ,d iqLrd gS " * 5) == "suspect"  # legacy-font Hindi


def test_inventory_judges_text_layers():
    from amocr import inventory as inv

    real = inv.screen(["स्वदेहं चिन्तयेत्कृष्णं ध्यायेद्देवीं परां शिवाम् । " * 20])
    junk = inv.screen(["भथतानलर्िखाीं स " * 30])
    assert real["deva_broken"] == 0 and not inv.garbled(real)
    assert inv.garbled(junk)
    assert not inv.garbled(inv.screen(["bhagavān śivaḥ kṛṣṇaṁ ēkaṁ vadati " * 40]))  # IAST and ISO 15919
    assert inv.garbled(inv.screen(["bhagavËn ÝivaÆ kÎÌÆa vadati µ " * 40]))  # legacy-font leftovers

    same = inv.compare("śivaḥ paramaḥ sūkṣmaḥ " * 10, "sūkṣmaḥ śivaḥ paramaḥ " * 10)
    assert same["precision"] == 1.0 and inv.grade(same) == "good"  # order doesn't matter
    lost = inv.compare("sivah paramah suksmah " * 10, "śivaḥ paramaḥ sūkṣmaḥ " * 10)
    assert inv.grade(lost) == "poor"  # diacritics lost

    base = {"verdict": "text", "layer": "ocr"}
    assert inv.effective(base) == "layer-unchecked"
    assert inv.effective(base | {"quality": {"grade": "poor"}}) == "layer-poor"
    assert inv.effective(base | {"quality": {"grade": "good"}}) == "text"
    assert inv.effective({"verdict": "text", "layer": "digital", "screen": junk}) == "garbled"


def test_assemble_units(tmp_path, monkeypatch):
    """Two streams: verses close at their number, commentary at the number it explains, across pages;
    footnotes per page; the chapter from the running header; a colophon ends the chapter."""
    import json

    from amocr import assemble
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-test000001", title="t", languages=["san", "hin"], sha256="0" * 64)
    w.workdir.mkdir(parents=True)
    (w.workdir / "inventory.jsonl").write_text('{"page": 1}\n' * 4)
    pages = {   # invented lines in the edition's shape (no book text in the repo)
        1: ["विषयक्रमः", "भूमिका और अनुक्रमणिका यहाँ है ।"],
        2: ["अथ त्रयोदशोऽधिकारः", "१९७",
            "रामः वनं गच्छति सीता अपि गच्छति ।", "लक्ष्मणः अनुगच्छति भरतः तिष्ठति ॥ ३४ ॥",
            "नदी वहति पर्वतः तिष्ठति सदा ।", "वृक्षः फलति२ पक्षी उड्डयते नभः ॥ ३५ ॥",
            "यहाँ से वन यात्रा का वर्णन किया जा रहा है । यह कथा-", "मानी जाती है ॥ ३४ ॥",
            "इस श्लोक में नदी और पर्वत की तुलना की गयी है और यह बताया",
            "१. क० पु० वहतीति पाठः ;"],
        3: ["१९८", "श्रीपरीक्षातन्त्रम्",
            "चन्द्रः प्रकाशते रात्रौ सूर्यः दिवा ॥ ३६ ॥",
            "है । पाठक इसे सरलता से समझ जाता है ॥ ३५-३६३ ॥",
            "इति श्रीपरीक्षातन्त्रे त्रयोदशोऽधिकारः ॥ १३ ॥",
            "परीक्षा नामक तेरहवाँ अधिकार परिपूर्ण ॥ १३ ॥"],
        4: ["अनुक्रमणिका", "रामः वनं ३०२"],
    }
    w.gt_dir.mkdir()
    for p, lines in pages.items():
        (w.gt_dir / f"p{p:04d}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (w.gt_dir / "p0003.meta.json").write_text(json.dumps({"verified": True}))

    r = assemble.assemble(w, commentary_layer="hindi-mishra")
    units = {u["id"]: u for u in map(json.loads, open(f"{r['path']}/units.jsonl", encoding="utf-8"))}
    assert r["new"] and r["chapters"] == {"13": 2} and r["front_pages"] == [1] and r["skipped_after_colophon"] == [4]
    assert list(units) == [
        "B-test000001/13/34/mula", "B-test000001/13/35/mula", "B-test000001/13/34/hindi-mishra",
        "B-test000001/13/p2/footnote-1", "B-test000001/13/36/mula", "B-test000001/13/35-36/hindi-mishra",
        "B-test000001/13/colophon/mula", "B-test000001/13/colophon/hindi-mishra"]
    v = units["B-test000001/13/34/mula"]
    assert v["iast"].startswith("rāmaḥ vanaṃ gacchati") and v["lines"] == [{"page": 2, "n": 3}, {"page": 2, "n": 4}]
    c = units["B-test000001/13/34/hindi-mishra"]
    assert "कथामानी" in c["text"] and c["explains"] == ["B-test000001/13/34/mula"]    # hyphen rejoined
    c = units["B-test000001/13/35-36/hindi-mishra"]   # runs on across the page; footnote marker 3 dropped
    assert c["pages"] == [2, 3] and c["explains"][-1] == "B-test000001/13/36/mula" and c["status"] == "draft"
    assert units["B-test000001/13/36/mula"]["status"] == "proofread"     # saved as verified before the ladder
    assert r["numbering"]["13"] == {"last": 36, "missing": list(range(1, 34)), "twice": []}  # sample starts at 34
    assert assemble.assemble(w)["new"] is False        # unchanged text: no new build
    assert assemble.chapter_of("अथ एकविशतितमोऽधिकारः") == 21 and assemble.chapter_of("सप्तमोऽधिकारः") == 7
    assert assemble.chapter_of("प्रथमोऽधिकारःपृष्ठाङ्काः१.") is None      # a contents line isn't a heading


def test_merge_duplicate_books(tmp_path, monkeypatch):
    """Same PDF under two ids: copy what's missing, never overwrite, block on differing ground truth,
    trash the duplicate, and keep its id as an alias."""
    import json

    import pytest

    from amocr import dedupe
    from amocr.catalog import Work, load_works, resolve

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    sha = "a" * 64
    keep = Work(id="B-aaaaaaaaaa", title="t", languages=["san"], sha256=sha)
    dup = Work(id="B-old0000001", title="t", languages=["san"], sha256=sha)
    for w in (keep, dup):
        w.save()

    def put(w, rel, text):
        f = w.workdir / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")

    put(keep, "pages/0001/ocr/surya.json", json.dumps({"text": "क", "work": keep.id}))
    put(dup, "pages/0001/ocr/surya.json", json.dumps({"text": "क", "work": dup.id}))   # same reading
    put(dup, "pages/0001/ocr/tess.json", json.dumps({"text": "ख"}))                     # missing in keep
    put(dup, "groundtruth/p0001.txt", "मेरा पाठ\n")                                      # a person's work
    put(keep, "groundtruth/p0001.txt", "दूसरा पाठ\n")
    assert [[w.id for w in g] for g in dedupe.duplicates()] == [["B-aaaaaaaaaa", "B-old0000001"]]

    r = dedupe.merge(dup, keep)                                   # ground truth differs: nothing happens
    assert r["conflicts"] == ["groundtruth/p0001.txt"] and not r["done"] and dup.workdir.exists()

    (dup.workdir / "groundtruth/p0001.txt").unlink()
    r = dedupe.merge(dup, keep)
    assert r["done"] and r["copy"] == ["pages/0001/ocr/tess.json"] and r["same"] == 1
    assert (keep.workdir / "pages/0001/ocr/tess.json").exists() and not dup.workdir.exists()
    assert (tmp_path / r["trash"]).exists() if not r["trash"].startswith("/") else True
    works = load_works()
    assert "B-old0000001" not in works and resolve(works, "B-old0000001") == "B-aaaaaaaaaa"
    assert (keep.workdir / "groundtruth/p0001.txt").read_text(encoding="utf-8") == "दूसरा पाठ\n"
    with pytest.raises(SystemExit):
        dedupe.merge(Work(id="B-x", title="t", languages=["san"], sha256="b" * 64), keep)   # different PDFs


def test_page_structure_for_proofreading(tmp_path, monkeypatch):
    """The proofreader sees each line's type and number, and warnings for a number the assembler can't use."""
    from amocr import assemble
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-test000002", title="t", languages=["san", "hin"], sha256="0" * 64)
    text = "\n".join(["अथ त्रयोदशोऽधिकारः", "१९७",
                      "रामः वनं गच्छति सीता अपि गच्छति ।", "लक्ष्मणः अनुगच्छति भरतः तिष्ठति ॥ ३४ ॥",
                      "नदी वहति पर्वतः तिष्ठति सदा ।", "वृक्षः फलति पक्षी उड्डयते नभः ॥ ३५ ।",
                      "चन्द्रः प्रकाशते रात्रौ सूर्यः दिवा ।", "तारा दृश्यते आकाशे सदा ॥ ३६ ॥",
                      "यहाँ से वन यात्रा का वर्णन किया जा रहा है ॥ ३४ ॥", "१. क० पु० वहतीति पाठः ;"])
    r = assemble.page_structure(w, 5, text)
    assert r["chapter"] == 13 and r["printed_page"] == "197" and r["verses"] == ["34", "36"]
    assert [t["type"] for t in r["lines"]][:4] == ["header", "header", "verse", "verse"]
    assert r["lines"][3]["verse"] == "34" and r["lines"][8]["explains"] == "34" and r["lines"][9]["note"] == "1"
    assert r["warnings"][0] == {"line": 6, "text": "verse number not between ॥ … ॥: «॥ ३५ ।»"}
    assert any(w_["line"] == 8 and "after verse 34" in w_["text"] for w_ in r["warnings"])


def test_viewer_has_no_book_specific_code():
    """Proofread is one standard view (CLAUDE.md): no branch, style or text tied to a particular book."""
    import re
    from importlib.resources import files

    for name in ("viewer.html", "theme.css", "library.html", "librarian.html"):
        src = files("amocr").joinpath(name).read_text(encoding="utf-8")
        assert not re.search(r"\b(B-[0-9a-f]{10}|SL-\d{4})\b", src), f"{name} mentions a specific book"


def test_reference_cross_check(tmp_path, monkeypatch):
    """A reference e-text flags verse lines that differ in reading, not in spelling (spaces, nasals)."""
    from amocr import assemble, reference
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-test000003", title="t", languages=["san", "hin"], sha256="0" * 64)
    w.workdir.mkdir(parents=True)
    src = tmp_path / "ref.txt"     # invented verses in GRETIL's plain-text shape
    src.write_text("13.1ab: rāmo vanaṃ gacchati sītā api gacchati 13.1cd: nadī vahati parvataḥ tiṣṭhati sadā\n", encoding="utf-8")
    m = reference.add(w, src, "TEST")
    assert m["segments"] == 2 and m["chapters"] == [13]
    text = "अथ त्रयोदशोऽधिकारः\nरामो वनं गच्छति सीता अपि गच्छति ।\nनदो वहति पर्वतः तिष्ठति सदा ॥ १ ॥"
    st = assemble.page_structure(w, 5, text)
    assert st["reference"] == "TEST" and st["lines"][1]["ref"] == "13.1ab" and st["lines"][2]["ref"] == "13.1cd"
    ref_w = [x for x in st["warnings"] if x.get("kind") == "reference"]
    assert len(ref_w) == 1 and ref_w[0]["line"] == 3
    assert ref_w[0]["diffs"] == [{"ours": "नदो", "ref": "नदी"}]          # the words, in Devanagari
    assert reference.deva("muhūrtād akhedataḥ") == "मुहूर्ताद् अखेदतः"
    assert reference.strip_markers("योगी२ तद्गते १षट्बिन्दु क० पु०") == "योगी तद्गते षट्बिन्दु क० पु०"
    assert reference.norm("vanaṃ gacchati") == reference.norm("vanam gacchati") == reference.norm("vanaṅgacchati")


def test_status_ladder():
    """Draft → proofread → validated by a second person; problem needs a note; old pages read sensibly."""
    import pytest

    from amocr import ladder

    assert ladder.of(None) == "none" and ladder.of({"verified": True}) == "proofread" and ladder.of({"verified": False}) == "draft"
    m = ladder.change(None, "draft", "anna", now="t1")
    assert m["status"] == "draft" and m["verified"] is False
    with pytest.raises(ValueError, match="only a proofread page"):
        ladder.change(m, "validated", "bala")
    m = ladder.change(m, "proofread", "anna", now="t2")
    assert m["proofread_by"] == "anna" and m["verified"] is True
    with pytest.raises(ValueError, match="second person"):
        ladder.change(m, "validated", "anna")
    assert ladder.can_validate(m, "anna")[0] is False and ladder.can_validate(m, "bala") == (True, "")
    v = ladder.change(m, "validated", "bala", now="t3")
    assert v["status"] == "validated" and v["validated_by"] == "bala" and v["proofread_by"] == "anna"
    assert [h["status"] for h in v["history"]] == ["draft", "proofread", "validated"]
    back = ladder.change(v, "proofread", "chandra", now="t4")         # text changed: validate again
    assert "validated_by" not in back and back["proofread_by"] == "chandra"
    with pytest.raises(ValueError, match="note"):
        ladder.change(None, "problem", "anna")
    assert ladder.change(None, "problem", "anna", note="verse 36 torn")["status"] == "problem"
    old = {"reviewer": "anna", "verified": True}                       # saved before the ladder
    with pytest.raises(ValueError, match="second person"):
        ladder.change(old, "validated", "anna")
    assert ladder.change(old, "validated", "bala")["proofread_by"] == "anna"


def test_page_grid(tmp_path, monkeypatch):
    """Every page with its status; groups from the latest build; warnings only on the text's own pages."""
    import json

    from amocr import grid
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-test000004", title="t", languages=["san", "hin"], sha256="0" * 64)
    w.workdir.mkdir(parents=True)
    (w.workdir / "inventory.jsonl").write_text('{"page": 1}\n' * 6)
    w.gt_dir.mkdir()
    for p, meta in ((2, {"status": "proofread", "proofread_by": "anna"}), (3, {"verified": False}), (6, {"status": "blank"})):
        (w.gt_dir / f"p{p:04d}.txt").write_text("अथ त्रयोदशोऽधिकारः\n" if p == 2 else "x\n", encoding="utf-8")
        (w.gt_dir / f"p{p:04d}.meta.json").write_text(json.dumps(meta))
    b = w.workdir / "units" / "v001"
    b.mkdir(parents=True)
    (b / "units.jsonl").write_text("")
    (b / "build.json").write_text(json.dumps({"chapters": {"13": 2}, "skipped_after_colophon": [5, 6]}))
    g = grid.pages(w)
    assert [r["status"] for r in g["pages"]] == ["none", "proofread", "draft", "none", "none", "blank"]
    assert g["groups"] == [{"name": "Before chapter 1", "from": 1, "to": 1}, {"name": "Chapter 13", "from": 2, "to": 4},
                           {"name": "After the text", "from": 5, "to": 6}]
    assert g["done"] == 1 and g["counts"]["proofread"] == 1 and g["pages"][1]["proofread_by"] == "anna"
    ws = grid.warnings(w)
    assert set(ws) == {2, 3, 4} and ws[4] == {"structure": 0, "reference": 0}    # chapter pages only


def test_save_history(tmp_path, monkeypatch):
    """Every save is kept; a page's text from before history is kept first; the base reading is found."""
    import json

    from amocr import history, ladder
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-test000005", title="t", languages=["san"], sha256="0" * 64)
    ocr = w.page_dir(3) / "ocr"
    ocr.mkdir(parents=True)
    (ocr / "surya-2.5-0.24.0.json").write_text(json.dumps({"text": "रामो वनं\n"}), encoding="utf-8")
    w.gt_dir.mkdir(parents=True)
    (w.gt_dir / "p0003.txt").write_text("रामः वनं\n", encoding="utf-8")                  # saved before history
    (w.gt_dir / "p0003.meta.json").write_text(json.dumps({"reviewer": "anna", "verified": False, "saved": "t0"}))
    meta = ladder.change(json.loads((w.gt_dir / "p0003.meta.json").read_text()), "proofread", "anna", now="t1")
    assert history.record(w, 3, "रामः वनं गच्छति\n", meta, "save") == 1
    vs = history.load(w, 3)
    assert [(v["v"], v["how"], v["text"]) for v in vs] == [(0, "before history", "रामः वनं\n"), (1, "save", "रामः वनं गच्छति\n")]
    assert vs[1]["status"] == "proofread" and vs[1]["by"] == "anna"
    assert history.base_text(w, 3) == ("surya-2.5-0.24.0", "रामो वनं\n")


def test_chat_fix_quotes_are_not_text():
    """A --fix written as '231:7:"…"' must not put the quotes into the proposed line."""
    from amocr.chat import _unquote

    assert _unquote('"योजनानां शतं गत्वा ।"') == "योजनानां शतं गत्वा ।"
    assert _unquote("“योजनानां ।”") == "योजनानां ।"
    assert _unquote("'मातृचक्र' का अर्थ") == "'मातृचक्र' का अर्थ"     # quotes inside a printed line stay


def test_etext_parse_patterns():
    """GRETIL's ways of marking structure: ids, pāda references, verse numbers, vṛtti, sūtra refs, prose."""
    import pytest

    pytest.importorskip("lancedb")
    from librarian.etext import parse
    from librarian.index import fold

    xml = """<TEI><text><body>
    <lg xml:id="AbhT_1.1"><l>vimalakalāśrayābhinava /</l><l>sṛṣṭimahā jananī //</l></lg>
    <p>2.1ab: athaiṣām eva tattvānāṃ 2.1cd: prapañcaḥ kathyate leśāt</p>
    <lg><l>jāgradādi vibhede 'pi</l><l>nivartate nijān naiva || 3 ||</l></lg>
    <p>Ipv: kevalam asya svasaṃvedanasiddhasya</p>
    <l>jñānaṃ bandhaḥ // SivS_1.2 //</l>
    <p>* [&lt;śivasūtravārtika:&gt; / * ajñānam iti tatrādyaṃ || SivSV_1.2:1 ||</p>
    <p>iha jñānaṃ mokṣakāraṇaṃ bandhanimittasya ajñānasya</p>
    </body></text></TEI>"""
    rows = parse(xml)
    got = [(r["chapter"], r["verse"], r["layer"]) for r in rows]
    assert got == [("1", "1", "mula"), ("2", "1", "mula"), ("2", "3", "mula"), ("2", "3", "vrtti"),
                   ("1", "2", "mula"), ("1", "2:1", "varttika"), ("1", "p1", "mula")]
    assert rows[1]["iast"] == "athaiṣām eva tattvānāṃ / prapañcaḥ kathyate leśāt"
    assert rows[5]["explains"] == "2" and rows[4]["iast"] == "jñānaṃ bandhaḥ"
    assert fold("Spanda-kārikā") == fold("spanda kArikA".replace("A", "a")) == "spanda karika"
    assert fold("स्पन्दः") == "spandah"


def test_study_chat(tmp_path, monkeypatch):
    """Questions carry the passage in focus; answers must cite units that exist in the library."""
    import pytest

    pytest.importorskip("lancedb")
    from librarian import etext, store, study

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    src = tmp_path / "sa_test.xml"
    src.write_text('<TEI><text><body><lg xml:id="T_1.1"><l>caitanyam ātmā</l></lg></body></text></TEI>', encoding="utf-8")
    m = etext.ingest(src)
    store.reload()
    uid = f"{m['id']}/1/1/mula"
    q = study.post("user", "What does this sūtra mean?", unit=uid, by="anna")
    assert study.pending() == [q] and q["unit"] == uid
    with pytest.raises(ValueError, match="no such unit"):
        study.post("claude", "…", reply_to=q["id"], cites=["ET-9999/1/1/mula"])
    a = study.post("claude", "Consciousness is the self.", reply_to=q["id"], cites=[uid])
    assert study.pending() == [] and a["cites"] == [uid]
    store.reload()


def test_gretil_catalogue_and_upload_checks():
    """GRETIL's catalogue page → titles and TEI paths; only GRETIL TEI paths download; uploads must be TEI."""
    import pytest

    pytest.importorskip("lancedb")
    from librarian import gretil, importer

    page = """<ul><li>Vasugupta: Spandakarika, with commentary by Ksemaraja <span>(..)</span>
      <a href="gretil/corpustei/sa_vasugupta-spandakArikA-comm.xml">TEI</a></li>
      <li><a href="gretil/corpustei/sa_vijJAnabhairava.xml">TEI-conformant XML</a></li>
      <li>No TEI here <a href="gretil/1_sanskr/x.htm">html</a></li></ul>"""
    items = gretil.parse(page)
    assert items == [{"title": "Vasugupta: Spandakarika, with commentary by Ksemaraja", "path": "gretil/corpustei/sa_vasugupta-spandakArikA-comm.xml"},
                     {"title": "Vijñānabhairava", "path": "gretil/corpustei/sa_vijJAnabhairava.xml"}]
    with pytest.raises(ValueError, match="only GRETIL TEI"):
        gretil.download("https://example.org/evil.xml")
    with pytest.raises(ValueError, match="TEI XML"):
        importer.from_upload("notes.txt", "just some text")


def test_hosted_members_only(tmp_path, monkeypatch):
    """Hosted mode: an invite sets the password; sign in with name and password (a session cookie);
    wrong passwords refused and locked out after five; pages without a session go to the login page;
    sign out ends the session; a listener token works as Bearer; only hashes are stored."""
    import json
    import socket
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer

    import pytest

    from amocr import members, server

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    with pytest.raises(SystemExit, match="without --hosted"):
        server.serve(port=1, open_browser=False, host="0.0.0.0", hosted=False)
    with pytest.raises(SystemExit, match="needs members"):
        server.serve(port=1, open_browser=False, host="0.0.0.0", hosted=True)
    code = members.add("Anna", "proofreader")
    members.add("Bala", "reader")

    server.Handler.hosted, server.Handler.works = True, {}
    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(NoRedirect)

    def req(path, body=None, cookie=None, token=None):
        h = {"Content-Type": "application/json"}
        if cookie:
            h["Cookie"] = cookie
        if token:
            h["Authorization"] = f"Bearer {token}"
        r = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers=h)
        try:
            resp = opener.open(r, timeout=10)
            return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()
    try:
        code_, hdr, _ = req("/library")
        assert code_ == 303 and hdr["Location"] == "/login?next=%2Flibrary"
        assert req("/api/works")[0] == 401 and req("/login")[0] == 200 and req("/theme.css")[0] == 200
        st, _, page = req("/about")                      # what it is and who it's for: open to anyone
        assert st == 200 and b"Vimarsha Foundation" in page and b"invitation only" in page
        assert req("/about/x")[0] == 303 and req("/api/about")[0] == 401         # only /about itself is open
        assert req("/api/auth/invite", {"code": code, "password": "short"})[0] == 400          # too short
        st, hdr, _ = req("/api/auth/invite", {"code": code, "password": "a long passphrase"})
        assert st == 200 and "am_session=" in hdr["Set-Cookie"] and "HttpOnly" in hdr["Set-Cookie"]
        assert req("/api/auth/invite", {"code": code, "password": "another passphrase"})[0] == 400   # used up
        assert req("/api/auth/login", {"name": "Anna", "password": "wrong password!"})[0] == 401
        st, hdr, _ = req("/api/auth/login", {"name": "Anna", "password": "a long passphrase"})
        cookie = hdr["Set-Cookie"].split(";")[0]
        assert st == 200 and req("/api/works", cookie=cookie)[0] == 200
        assert json.loads(req("/api/me", cookie=cookie)[2]) == {"hosted": True, "name": "Anna", "role": "proofreader"}
        tok = json.loads(req("/api/auth/token", {}, cookie=cookie)[2])["token"]
        assert req("/api/works", token=tok)[0] == 200 and req("/api/works", token="am_wrong")[0] == 401
        assert req("/api/auth/logout", {}, cookie=cookie)[0] == 200 and req("/api/works", cookie=cookie)[0] == 401
        for _ in range(5):
            req("/api/auth/login", {"name": "Bala", "password": "not the password"})
        assert req("/api/auth/login", {"name": "Bala", "password": "not the password"})[0] == 429      # locked out
    finally:
        httpd.shutdown()
        server.Handler.hosted = False
    stored = (tmp_path / "hosted" / "members.json").read_text() + (tmp_path / "hosted" / "sessions.json").read_text()
    assert "a long passphrase" not in stored and tok not in stored and code not in stored and cookie.split("=")[1] not in stored

    pytest.importorskip("lancedb")
    from librarian import study
    study.post("user", "Anna's question", by="Anna")
    study.post("user", "Bala's question", by="Bala")
    assert [m["text"] for m in study.thread("Anna")] == ["Anna's question"]
    assert [m["text"] for m in study.pending("Bala")] == ["Bala's question"] and len(study.thread(None)) == 2

def test_windows_scripts_parse():
    """The Windows serve/redeploy scripts are at least valid PowerShell (checked on the Windows CI runner)."""
    import shutil
    import subprocess
    from pathlib import Path

    import pytest

    here = Path(__file__).parent.parent / "scripts" / "windows"
    for c in sorted(here.glob("*.cmd")):                # each wrapper runs its own script, with a one-off bypass
        body = c.read_text(encoding="utf-8")
        assert f'"%~dp0{c.stem}.ps1"' in body and "-ExecutionPolicy Bypass" in body and (here / f"{c.stem}.ps1").exists()
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        pytest.skip("no PowerShell here (the Windows CI runner has it)")
    for f in sorted((Path(__file__).parent.parent / "scripts" / "windows").glob("*.ps1")):
        cmd = ("$e=$null; [System.Management.Automation.Language.Parser]::ParseFile('%s',[ref]$null,[ref]$e) | Out-Null; "
               "if ($e) { $e | ForEach-Object { $_.ToString() }; exit 1 }" % str(f).replace("'", "''"))
        r = subprocess.run([ps, "-NoProfile", "-Command", cmd], capture_output=True, text=True)
        assert r.returncode == 0, f"{f.name}: {r.stdout}{r.stderr}"


def test_home_is_the_library():
    """/ opens the Library; old /#book/page links still reach the viewer, now at /proofread."""
    from amocr import server

    assert b"location.hash ? '/proofread' + location.hash : '/library'" in server.HOME
    from importlib.resources import files
    for name in ("library.html", "viewer.html", "librarian.html"):
        src = files("amocr").joinpath(name).read_text(encoding="utf-8")
        assert 'href="/"' not in src and 'href="/#' not in src and '<a href="/proofread' in src


def test_hosted_config_file(tmp_path, monkeypatch):
    """The private file supplies server and token only with --hosted; the env and flags win; own address caught."""
    import pytest

    pytest.importorskip("lancedb")
    from librarian import remote

    monkeypatch.delenv("AGAMA_SERVER", raising=False)
    monkeypatch.delenv("AGAMA_TOKEN", raising=False)
    cfg = tmp_path / "hosted.env"
    cfg.write_text('AGAMA_SERVER=http://10.0.0.5:8770/\nAGAMA_TOKEN="am_secret"\n# comment\nOTHER=x\n', encoding="utf-8")
    monkeypatch.setattr(remote, "CONFIG", cfg)
    assert remote.server() is None                                  # local by default
    assert remote.server(hosted=True) == "http://10.0.0.5:8770"
    assert remote._token() == "am_secret"
    assert remote.server("http://other:1", hosted=True) == "http://other:1"
    monkeypatch.setenv("AGAMA_SERVER", "http://env:2")
    assert remote.server(hosted=True) == "http://env:2"
    assert "own address" in remote.check("http://127.0.0.1:8770")


def _queue_book(tmp_path, pages=3):
    import json

    from amocr.catalog import Work
    from PIL import Image

    w = Work(id="B-test000006", title="t", languages=["san"], sha256="0" * 64)
    w.save()
    (w.workdir / "inventory.jsonl").write_text(
        "".join(json.dumps({"page": p, "text_layer": "text" if p == 2 else "none"}) + "\n" for p in range(1, pages + 1)))
    for p in range(1, pages + 1):
        w.page_dir(p).mkdir(parents=True, exist_ok=True)
        Image.new("L", (40, 20), 255).save(w.page_dir(p) / "image.png")
    return w


def test_ocr_queue(tmp_path, monkeypatch):
    """Queue the pages that need an engine; lease to one worker; save the reading; retries, then set aside."""
    import json

    import pytest

    from amocr import ocrqueue

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = _queue_book(tmp_path)
    assert ocrqueue.unread(w, "tesseract")
    assert ocrqueue.add(w, "tesseract") == 2                          # p2 has a usable text layer
    assert ocrqueue.add(w, "tesseract") == 0                          # already queued
    assert not ocrqueue.unread(w, "tesseract") and ocrqueue.unread(w, "surya")
    got = ocrqueue.lease("anna", ["tesseract"], n=5, host="mac")
    assert [j["page"] for j in got] == [1, 3] and ocrqueue.lease("bala", ["tesseract"]) == []
    with pytest.raises(ValueError, match="isn't leased to you"):
        ocrqueue.complete({w.id: w}, "bala", got[0]["job"], got[0]["key"], "tesseract-san+hin-psm3-5.5.4", {"text": "x"})
    with pytest.raises(ValueError, match="wants tesseract"):
        ocrqueue.complete({w.id: w}, "anna", got[0]["job"], got[0]["key"], "surya-2.5-0.24.0", {"text": "x"})
    ocrqueue.complete({w.id: w}, "anna", got[0]["job"], got[0]["key"], "tesseract-san+hin-psm3-5.5.4", {"text": "क\n", "lines": []})
    saved = json.loads((w.page_dir(1) / "ocr" / "tesseract-san+hin-psm3-5.5.4.json").read_text(encoding="utf-8"))
    assert saved["text"] == "क\n" and saved["operator"] == "anna" and saved["worker"] == "mac"
    for _ in range(3):                                                # fails three times: set aside
        j = got[1] if _ == 0 else ocrqueue.lease("anna", ["tesseract"])[0]
        ocrqueue.release("anna", j["job"], j["key"], "boom")
    st = ocrqueue.status()["books"][f"{w.id} · tesseract"]
    assert st == {"queued": 0, "leased": 0, "done": 1, "failed": 1}
    assert ocrqueue.unread(w, "tesseract")                            # set aside: it can be tried again


def test_ocr_worker_end_to_end(tmp_path, monkeypatch):
    """A worker leases pages over HTTP from a hosted server, reads them with its engine, returns the readings."""
    import json
    import socket
    import threading
    from http.server import ThreadingHTTPServer

    import pytest

    pytest.importorskip("lancedb")
    from amocr import members, ocrqueue, server, worker
    from amocr.catalog import load_works
    from amocr.engines.base import Engine, OcrResult

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = _queue_book(tmp_path)
    members.add("Anna", "proofreader")
    tok = members.issue_token("Anna")
    ocrqueue.add(w, "tesseract")

    class Fake(Engine):
        name, label = "tesseract", "tesseract-fake"
        def version(self): return "1.0"
        def config(self): return {}
        def run(self, image):
            assert image.read_bytes()[:4] == b"\x89PNG"             # the page image came over HTTP
            return OcrResult(text="पठितम्\n", confidence=90.0, engine="tesseract", engine_version="1.0", config={})
    monkeypatch.setattr(worker, "available", lambda wanted=None: {"tesseract": Fake()})

    server.Handler.hosted, server.Handler.works = True, load_works()
    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert worker.run(f"http://127.0.0.1:{port}", tok, once=True, log=lambda *a: None) == 2
    finally:
        httpd.shutdown()
        server.Handler.hosted = False
    for p in (1, 3):
        rec = json.loads((w.page_dir(p) / "ocr" / "tesseract-fake-1.0.json").read_text(encoding="utf-8"))
        assert rec["text"] == "पठितम्\n" and rec["operator"] == "Anna" and rec["via"] == "ocr-worker"
    assert ocrqueue.status()["books"][f"{w.id} · tesseract"]["done"] == 2


def test_hosted_proofreading_chat(tmp_path, monkeypatch):
    """Per-member proofreading chat: a member's question reaches only their listener (over HTTP, with the
    line image), the reply's fix is checked on the server, and restricted books are never handed out."""
    import json
    import socket
    import threading
    from http.server import ThreadingHTTPServer

    import pytest

    pytest.importorskip("lancedb")
    from amocr import chat, members, server
    from amocr.catalog import load_works
    from librarian import remote

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = _queue_book(tmp_path)
    (w.page_dir(1) / "ocr").mkdir(parents=True, exist_ok=True)
    (w.page_dir(1) / "ocr" / "surya-2.5-0.24.0.json").write_text(json.dumps(
        {"text": "रामो वनं\n", "lines": [{"text": "रामो वनं", "bbox": [2, 2, 30, 15]}]}), encoding="utf-8")
    members.add("Anna", "proofreader"); members.add("Bala", "proofreader")
    anna, bala = members.issue_token("Anna"), members.issue_token("Bala")
    chat.post(w, "user", "Is this रामः?", page=1, n=1, by="Anna")

    server.Handler.hosted, server.Handler.works = True, load_works()
    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        assert remote.call(base, "/api/chat/next", bala, query={"timeout": 1})["message"] is None    # not Bala's
        r = remote.call(base, "/api/chat/next", anna, query={"timeout": 1})
        assert r["work"] == w.id and r["message"]["text"] == "Is this रामः?" and r["context"]["text"] == "रामो वनं"
        assert remote.fetch(base, r["context"]["image_url"], anna)[:4] == b"\x89PNG"
        with pytest.raises(SystemExit, match="no such question of yours"):
            remote.call(base, f"/api/{w.id}/chat/reply", bala, body={"msg": r["message"]["id"], "text": "x"})
        rep = remote.call(base, f"/api/{w.id}/chat/reply", anna,
                          body={"msg": r["message"]["id"], "text": "Printed रामः.", "fixes": [{"page": 1, "n": 1, "to": "रामः वनं"}]})
        assert rep["actions"][0]["to"] == "रामः वनं" and rep["actions"][0]["from"] == "रामो वनं"
        assert remote.call(base, "/api/chat/next", anna, query={"timeout": 1})["message"] is None      # answered
        w.restricted = True; w.save(); server.Handler.works = load_works()
        chat.post(w, "user", "and this?", page=1, n=1, by="Anna")
        assert remote.call(base, "/api/chat/next", anna, query={"timeout": 1})["message"] is None      # restricted
    finally:
        httpd.shutdown()
        server.Handler.hosted = False


def _helper_server(tmp_path, monkeypatch):
    """A hosted test server with one book whose page 1 has a line, two members and a question from Anna."""
    import json
    import socket
    import threading
    from http.server import ThreadingHTTPServer

    from amocr import chat, members, server
    from amocr.catalog import load_works

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = _queue_book(tmp_path)
    (w.page_dir(1) / "ocr").mkdir(parents=True, exist_ok=True)
    (w.page_dir(1) / "ocr" / "surya-2.5-0.24.0.json").write_text(json.dumps(
        {"text": "rama vanam\n", "lines": [{"text": "rama vanam", "bbox": [2, 2, 30, 15]}]}), encoding="utf-8")
    members.add("Anna", "proofreader"); members.add("Bala", "proofreader")
    q = chat.post(w, "user", "Is this right?", page=1, n=1, by="Anna")
    server.Handler.hosted, server.Handler.works = True, load_works()
    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return w, q, httpd, f"http://127.0.0.1:{port}"


def test_claude_helper_tasks(tmp_path, monkeypatch):
    """The helper's server side: a separate helper token, the member's own question as a complete task
    (rules, the line, its image), the answer checked and posted with its fix, the download filled in."""
    import pytest

    from amocr import chat, members, server
    from librarian import remote

    w, q, httpd, base = _helper_server(tmp_path, monkeypatch)
    try:
        listener = members.issue_token("Anna")
        helper_tok = members.issue_token("Anna", "helper")
        assert members.check(listener) == ("Anna", "proofreader") == members.check(helper_tok)   # both work
        bala = members.issue_token("Bala", "helper")
        assert remote.call(base, "/api/helper/next", bala, query={"timeout": 1})["task"] is None   # not Bala's
        t = remote.call(base, "/api/helper/next", helper_tok, query={"timeout": 1})["task"]
        assert t["kind"] == "proofread" and t["id"] == q["id"] and "page 1 line 1: rama vanam" in t["prompt"]
        assert "{IMAGE1}" in t["prompt"] and remote.fetch(base, t["images"][0], helper_tok)[:4] == b"\x89PNG"
        assert "Transcribe what is printed" in t["prompt"] and t["schema"]["required"] == ["answer", "fixes"]
        assert chat.listening(w, "Anna") and not chat.listening(w, "Chitra")      # Chitra has no helper running
        with pytest.raises(SystemExit, match="no such question of yours"):
            remote.call(base, "/api/helper/answer", bala, body={"kind": "proofread", "work": w.id, "id": q["id"], "answer": "x"})
        r = remote.call(base, "/api/helper/answer", helper_tok, body={"kind": "proofread", "work": w.id, "id": q["id"],
                        "answer": "Printed rāma vanaṃ.", "fixes": [{"page": 1, "line": 1, "to": "rama vanam."}]})
        assert r["reply_to"] == q["id"] and r["actions"][0]["to"] == "rama vanam."
        assert remote.call(base, "/api/helper/next", helper_tok, query={"timeout": 1})["task"] is None   # answered
        from amocr import helper

        f = helper.download(base, helper_tok).decode()
        assert f.startswith("@echo off\r\n") and f'$Server = "{base}"' in f and f'$Token = "{helper_tok}"' in f
        assert "__TOKEN__" not in f and "\r\n" in f and "\n" not in f.replace("\r\n", "")
    finally:
        httpd.shutdown()
        server.Handler.hosted = False


def test_claude_helper_runs_on_windows(tmp_path, monkeypatch):
    """The downloaded helper file itself, in Windows PowerShell, against a test server, with a stand-in
    `claude` that answers the way Claude Code does (-p --output-format json --json-schema)."""
    import os
    import subprocess
    import sys
    import time

    import pytest

    if sys.platform != "win32":
        pytest.skip("the helper is a Windows file")
    from amocr import chat, helper, members, server

    w, q, httpd, base = _helper_server(tmp_path, monkeypatch)
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "claude.cmd").write_text(
        "@echo off\r\n"
        'if "%1"=="auth" (echo Login: Claude Pro& echo Email: someone@example.org& exit /b 0)\r\n'
        'more > "%~dp0prompt.txt"\r\n'
        'echo {"type":"result","is_error":false,"result":"","structured_output":'
        '{"answer":"Printed with a danda.","fixes":[{"page":1,"line":1,"to":"rama vanam |"}]}}\r\n', encoding="ascii")
    f = tmp_path / "Agama Mancha Claude helper.cmd"
    f.write_bytes(helper.download(base, members.issue_token("Anna", "helper")))
    env = dict(os.environ, PATH=f"{fake};{os.environ['PATH']}")
    p = subprocess.Popen(["cmd", "/c", str(f)], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        end = time.time() + 90
        while time.time() < end:
            got = [m for m in chat.load(w) if m.get("reply_to") == q["id"]]
            if got:
                break
            time.sleep(1)
        else:
            p.kill()
            pytest.fail("no answer from the helper:\n" + p.communicate(timeout=10)[0].decode(errors="replace"))
        assert got[0]["text"] == "Printed with a danda." and got[0]["actions"][0]["to"] == "rama vanam |"
        prompt = (fake / "prompt.txt").read_text(encoding="utf-8", errors="replace")
        assert "rama vanam" in prompt and "image1.png" in prompt and "{IMAGE1}" not in prompt
    finally:
        p.kill()
        httpd.shutdown()
        server.Handler.hosted = False


def test_fix_with_local_ai(tmp_path, monkeypatch):
    """An instruction goes to the local AI worker only (never to Claude); its edits come back as proposals
    limited to the selected lines, labelled local AI, and apply like Claude's."""
    import json
    import socket
    import threading
    from http.server import ThreadingHTTPServer

    from amocr import chat, fixer, helper, server
    from amocr.catalog import load_works

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = _queue_book(tmp_path)
    (w.page_dir(1) / "ocr").mkdir(parents=True, exist_ok=True)
    (w.page_dir(1) / "ocr" / "surya-2.5-0.24.0.json").write_text(json.dumps(
        {"text": "षण्माससभ्यसेद्योगी१\nद्वितीया\n", "lines": [{"text": "षण्माससभ्यसेद्योगी१", "bbox": [2, 2, 30, 9]},
                                                    {"text": "द्वितीया", "bbox": [2, 10, 30, 18]}]}), encoding="utf-8")
    q = chat.post(w, "user", "षण्माससभ्यसेद् should be षण्मासमभ्यसेद्, and the marker is २", page=1, n=1, kind="fix")
    works = load_works()
    assert chat.pending(w) == [] and helper.next_task(works, None, timeout=0) is None      # Claude never gets it
    t = fixer.next_task(works, timeout=0)
    assert t["id"] == q["id"] and t["lines"] == [{"n": 1, "text": "षण्माससभ्यसेद्योगी१"}]
    assert fixer.next_task(works, timeout=0) is None                                        # claimed by that worker
    assert fixer.active()

    def fake_edit(task, model, ollama=None):
        return {"edits": [{"line": 1, "to": "षण्मासमभ्यसेद्योगी२"}, {"line": 2, "to": "not selected"}], "note": ""}
    monkeypatch.setattr(fixer, "edit", fake_edit)
    fixer._CLAIMS.clear()
    server.Handler.hosted, server.Handler.works = False, works
    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        assert fixer.run(f"http://127.0.0.1:{port}", "local", "test-model", once=True, log=lambda *_: None) == 1
    finally:
        httpd.shutdown()
    a = [m for m in chat.load(w) if m.get("reply_to") == q["id"]][0]
    assert a["role"] == "ai" and a["model"] == "test-model" and "outside the selected lines" in a["text"]
    assert [(x["n"], x["from"], x["to"]) for x in a["actions"]] == [(1, "षण्माससभ्यसेद्योगी१", "षण्मासमभ्यसेद्योगी२")]
    assert chat.pending(w, fixes=True) == []
    chat.apply(w, a["id"], 0)
    assert chat.line_context(w, 1, 1)["text"] == "षण्मासमभ्यसेद्योगी२"

    import pytest

    # "delete this line": the edit says delete, the proposal shows it, Apply removes the line itself
    q2 = chat.post(w, "user", "delete this line", page=1, n=2, kind="fix")
    monkeypatch.setattr(fixer, "edit", lambda task, model, ollama=None: {"edits": [{"line": 2, "to": "", "delete": True}], "note": ""})
    a2 = fixer.submit(works, {"work": w.id, "id": q2["id"], **fixer.edit({}, "m")})
    assert [(x["n"], x["from"], x.get("delete")) for x in a2["actions"]] == [(2, "द्वितीया", True)]
    chat.apply(w, a2["id"], 0)
    from amocr import patterns as pat

    assert pat.draft(w, 1)["text"].strip() == "षण्मासमभ्यसेद्योगी२"
    with pytest.raises(ValueError, match="whole new line"):
        chat.check_action(w, {"type": "line", "page": 1, "n": 1, "to": ""})            # empty without delete: refused


def test_version_is_public_and_names_the_commit():
    """Redeploy checks which code the server runs: /api/version is open even on a hosted server."""
    from amocr import server

    assert "/api/version" in server.Handler.PUBLIC
    assert server.CODE_VERSION == "" or len(server.CODE_VERSION) == 40


def test_no_crosstalk_between_members(tmp_path, monkeypatch):
    """Two members on one page: each sees the other; a save from an outdated version is refused with the
    other's name; only the person who asked can apply an answer's fix."""
    import json
    import socket
    import threading
    from http.server import ThreadingHTTPServer

    import pytest

    from amocr import chat, members, server
    from amocr.catalog import load_works
    from librarian import remote

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = _queue_book(tmp_path)
    (w.page_dir(1) / "ocr").mkdir(parents=True, exist_ok=True)
    (w.page_dir(1) / "ocr" / "surya-2.5-0.24.0.json").write_text(json.dumps(
        {"text": "रामो वनं\n", "lines": [{"text": "रामो वनं", "bbox": [2, 2, 30, 15]}]}), encoding="utf-8")
    members.add("Anna", "proofreader"); members.add("Bala", "proofreader")
    anna, bala = members.issue_token("Anna"), members.issue_token("Bala")
    server.Handler.hosted, server.Handler.works = True, load_works()
    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        a = remote.call(base, f"/api/{w.id}/1", anna)
        b = remote.call(base, f"/api/{w.id}/1", bala)
        assert a["rev"] == b["rev"] == "" and b["others"] == ["Anna"]
        assert remote.call(base, f"/api/{w.id}/1/presence", anna)["others"] == ["Bala"]
        assert remote.call(base, f"/api/{w.id}/grid", anna)["busy"] == {"1": ["Bala"]}
        r = remote.call(base, f"/api/{w.id}/1/groundtruth", anna, body={"text": "रामः वनं", "status": "draft", "rev": a["rev"]})
        assert r["rev"]
        with pytest.raises(SystemExit, match="Anna saved this page"):           # Bala's version is out of date
            remote.call(base, f"/api/{w.id}/1/groundtruth", bala, body={"text": "रामो वनम्", "status": "draft", "rev": b["rev"]})
        assert (w.gt_dir / "p0001.txt").read_text(encoding="utf-8") == "रामः वनं\n"
        b = remote.call(base, f"/api/{w.id}/1", bala)                              # reload, then save
        remote.call(base, f"/api/{w.id}/1/groundtruth", bala, body={"text": "रामः वनम्", "status": "draft", "rev": b["rev"]})
        q = chat.post(w, "user", "check", page=1, n=1, by="Anna")
        ans = chat.post(w, "claude", "fix", reply_to=q["id"],
                        actions=[chat.check_action(w, {"type": "line", "page": 1, "n": 1, "to": "रामः वनम्।"})])
        with pytest.raises(SystemExit, match="no such suggestion"):               # not Bala's question
            remote.call(base, f"/api/{w.id}/chat/apply", bala, body={"msg": ans["id"], "index": 0})
        assert remote.call(base, f"/api/{w.id}/chat/apply", anna, body={"msg": ans["id"], "index": 0})["n"] == 1
    finally:
        httpd.shutdown()
        server.Handler.hosted = False


def test_windows_scripts_parse():
    """The Windows server scripts and the helper are valid PowerShell (checked on the Windows CI machine)."""
    import subprocess
    import sys
    from pathlib import Path

    import pytest

    if sys.platform != "win32":
        pytest.skip("PowerShell's parser is checked on Windows")
    root = Path(__file__).resolve().parents[1]
    files = sorted(root.glob("scripts/windows/*.ps1")) + [root / "src/amocr/helper.ps1"]
    for f in files:
        cmd = ("$e = $null; [System.Management.Automation.Language.Parser]::ParseFile('%s', [ref]$null, [ref]$e) | Out-Null; "
               "if ($e) { $e | ForEach-Object { $_.ToString() }; exit 1 }") % str(f).replace("'", "''")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True)
        assert r.returncode == 0, f"{f.name}: {r.stdout}{r.stderr}"


def test_page_suspects_score_the_text_being_edited(tmp_path, monkeypatch):
    import json

    from amocr import suspects as sus
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-sus", title="t", languages=["hin"], sha256="x", extra={"profile": {"lookalikes": [["ो", "ी", "shape"]]}})
    text = "उसी तरह है ।\n" * 40
    ocr = w.page_dir(1) / "ocr"
    ocr.mkdir(parents=True)
    (ocr / "surya-2.5-0.24.0.json").write_text(json.dumps({"text": text, "lines": [{"text": text.strip(), "bbox": [0, 0, 9, 9]}]},
                                                          ensure_ascii=False), encoding="utf-8")
    got = sus.page_suspects(w, 1, "उसी तरह है ।\n\nउसो तरह है ।\n")
    assert [x["line"] for x in got] == [2]  # line numbers count lines of text, as in Proofread
    assert got[0]["words"] == ["उसो"] and got[0]["score"] >= 3 and "उसो → उसी" in got[0]["notes"][0]
    assert sus.page_suspects(w, 1, "उसी तरह है ।\n") == []


def test_page_fixes_on_the_page_being_edited(tmp_path, monkeypatch):
    from amocr import patterns as pat
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-fix", title="t", languages=["hin"], sha256="x")
    w.workdir.mkdir(parents=True, exist_ok=True)
    pat.add_rule(w, "word", "उसो", "उसी", source="scorer")
    pat.add_rule(w, "regex", r"उसो(?= तरह)", "उसी", source="scorer")  # a second rule for the same place
    text = "उसो तरह है ।\n\nयह उसी का है ।\n"
    fx = pat.page_fixes(w, 7, text)
    assert [(f["n"], f["from"], f["to"]) for f in fx] == [(1, "उसो", "उसी")]  # one fix, shown once
    pat.decide(w, fx[0], accept=False)  # Reject: not suggested on this line again
    assert pat.page_fixes(w, 7, text) == []
    assert len(pat.page_fixes(w, 7, "उसो दिन ।\n")) == 1  # elsewhere it still is


def test_book_languages(tmp_path, monkeypatch):
    """A book's languages pick its Tesseract models, everywhere: suggested from the inventory, set by
    hand, carried by queue jobs to workers."""
    import pytest

    from amocr import languages, ocrqueue, worker
    from amocr.catalog import Work, load_works
    from amocr.cli import main

    assert languages.normalize(["sa", "hi", "English", "san"]) == ["san", "hin", "eng"]
    with pytest.raises(ValueError):
        languages.normalize(["san; rm -rf /"])
    assert languages.tesseract_langs(Work(id="B-x", title="t", languages=[], sha256="0")) == "san+hin"   # the default
    assert languages.suggest({"scripts_seen": {"Devanagari": 3}}) == ["san", "hin"]
    assert languages.suggest({"scripts_seen": {"Latin": 3}}) == ["eng"]
    assert languages.suggest({"script": "Latin (IAST)"}) == ["eng"]
    assert languages.suggest({"scripts_seen": {"Devanagari": 2, "Latin": 1}}) == ["san", "hin", "eng"]
    assert languages.suggest({"scripts_seen": {"Devanagari": 3}}, "Tantraloka, with English translation") == ["san", "hin", "eng"]

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = _queue_book(tmp_path)
    main(["languages", w.id, "san", "hin", "eng"])
    w = load_works()[w.id]
    assert w.languages == ["san", "hin", "eng"] and w.extra.get("languages_set")
    assert ocrqueue.add(w, "tesseract") == 2
    job = ocrqueue.lease("anna", ["tesseract"], n=1)[0]
    assert job["langs"] == "san+hin+eng"

    class Tess:            # stands in for Tesseract (not installed on CI)
        def __init__(self, langs="san+hin", **_):
            self.langs = langs
    monkeypatch.setattr("amocr.engines.get_engine", lambda name, **kw: Tess(**kw))
    engs = {"tesseract": Tess()}  # what `available()` gives a worker: the default models
    assert worker._for_book(engs, {"engine": "tesseract", "langs": "san+hin"}) is engs["tesseract"]
    other = worker._for_book(engs, job)
    assert other is not engs["tesseract"] and other.langs == "san+hin+eng"
    assert worker._for_book(engs, job) is other  # made once per set of models


def test_english_needs_the_english_model(tmp_path):
    """Why per-book languages: an English line read with the Sanskrit and Hindi models comes out wrong."""
    import shutil

    import pytest
    from PIL import Image, ImageDraw, ImageFont

    from amocr.engines.tesseract import Tesseract
    from amocr.metrics import cer

    if not shutil.which("tesseract"):
        pytest.skip("Tesseract not installed")
    try:
        Tesseract(langs="eng").version()
    except SystemExit:
        pytest.skip("no eng model")
    text = "The commentary explains the meaning of this verse"
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 40)
    except OSError:
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 40)
        except OSError:
            pytest.skip("no font to draw with")
    img = Image.new("L", (1300, 120), 255)
    ImageDraw.Draw(img).text((20, 30), text, fill=0, font=font)
    img.save(tmp_path / "line.png")
    eng = Tesseract(langs="eng").run(tmp_path / "line.png").text.strip()
    mixed = Tesseract(langs="san+hin+eng").run(tmp_path / "line.png").text.strip()
    assert cer(eng, text) < 0.05 and cer(mixed, text) < 0.1


def test_ocr_queue_report(tmp_path, monkeypatch):
    """What the Library page and Pages map show: progress per book, speed, time left, set-aside pages."""
    import json
    from datetime import datetime, timedelta, timezone

    from amocr import ocrqueue

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    now = datetime.now(timezone.utc)
    at = lambda m: (now - timedelta(minutes=m)).isoformat(timespec="seconds")
    jobs = {}
    for p in range(1, 7):        # book A: 4 read in the last 20 min, 1 waiting, 1 set aside
        st = "done" if p <= 4 else "queued" if p == 5 else "failed"
        jobs[f"A-{p}"] = {"book": "B-a", "page": p, "engine": "surya", "state": st, "queued_at": at(60),
                          **({"done_at": at(20 - 5 * p)} if st == "done" else {}), **({"last_error": "boom"} if st == "failed" else {})}
    for p in range(1, 4):        # book B, behind A in line: 3 waiting
        jobs[f"B-{p}"] = {"book": "B-b", "page": p, "engine": "surya", "state": "queued", "queued_at": at(30)}
    ocrqueue.path().parent.mkdir(parents=True, exist_ok=True)
    ocrqueue.path().write_text(json.dumps({"jobs": jobs}), encoding="utf-8")

    q = {r["book"]: r for r in ocrqueue.status()["queue"]}
    a, b = q["B-a"], q["B-b"]
    assert (a["total"], a["done"], a["left"], a["failed"]) == (6, 4, 1, 1)
    assert a["failed_pages"] == [{"page": 6, "error": "boom"}]
    assert a["per_hour"] and a["eta_minutes"] is not None
    assert b["eta_minutes"] > a["eta_minutes"]      # B waits for A's pages first
    assert ocrqueue.book_pages("B-a")[5] == {"surya": "queued"} and ocrqueue.book_pages("B-a")[6] == {"surya": "failed"}


def test_listen_returns_the_first_question_from_either_chat(monkeypatch, capsys):
    """`amocr listen`: one wait for both chats; whichever question comes first is printed."""
    import threading

    import pytest
    from librarian import remote

    from amocr.cli import main

    never = threading.Event()

    def call_waiting(srv, path, token, query=None, timeout=60, **kw):
        if path == "/api/librarian/study/next":
            return {"message": {"id": "s1", "text": "What is spanda here?", "by": "Vijay", "unit": "u1"},
                    "context": {"id": "u1", "title": "Spandakārikā", "status": "edition", "text": "…", "neighbours": []}}
        never.wait(5)                       # the proofreading chat has nothing
        return {}

    monkeypatch.setattr(remote, "server", lambda s=None, hosted=False: "http://srv")
    monkeypatch.setattr(remote, "call_waiting", call_waiting)
    main(["listen", "--hosted", "--timeout", "3"])
    out = capsys.readouterr().out
    assert "STUDY question" in out and "question s1" in out and "librarian --hosted study reply s1" in out

    monkeypatch.setattr(remote, "call_waiting", lambda *a, **k: (never.wait(5), {})[1])
    with pytest.raises(SystemExit) as e:
        main(["listen", "--timeout", "0.5"])
    assert e.value.code == 3


def test_helpers_offers_what_this_machine_can_run(monkeypatch, capsys):
    """`amocr helpers`: the OCR worker and the local AI in one process, only what's available here."""
    import io
    import json as _json
    import urllib.request

    from librarian import remote

    from amocr import fixer, worker
    from amocr.cli import main

    ran = []
    monkeypatch.setattr(remote, "server", lambda s=None, hosted=False: "http://srv")
    monkeypatch.setattr(worker, "available", lambda wanted=None: {"surya": object()})
    monkeypatch.setattr(worker, "run", lambda *a, stop=None, **k: ran.append("ocr"))
    monkeypatch.setattr(fixer, "run", lambda *a, stop=None, **k: ran.append("local AI"))
    tags = {"models": [{"name": fixer.MODEL}]}
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(_json.dumps(tags).encode()))
    main(["helpers"])
    assert sorted(ran) == ["local AI", "ocr"] and "helping http://srv with: ocr, local AI" in capsys.readouterr().out

    ran.clear()
    tags = {"models": []}                                 # the model isn't pulled: only OCR
    main(["helpers"])
    out = capsys.readouterr().out
    assert ran == ["ocr"] and "no local AI model in Ollama (ollama pull muse-glimmer" in out


def test_help_requests(tmp_path, monkeypatch):
    """Ask someone: a question about a line, for named people; they see it, answer on the line; the
    person who asked sees the answer and closes it."""
    import pytest

    from amocr import help as hlp
    from amocr.catalog import Work

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-help", title="Mālinī", languages=["san"], sha256="0" * 64)
    w.save()
    works = {w.id: w}
    with pytest.raises(ValueError, match="at least one other"):
        hlp.ask(w, 5, 3, "ी or ो?", "Anna", ["Anna"])
    with pytest.raises(ValueError, match="not members"):
        hlp.ask(w, 5, 3, "ी or ो?", "Anna", ["Nobody"], members={"Anna", "Bala"})
    q = hlp.ask(w, 5, 3, "ी or ो in the third word?", "Anna", ["Bala", "Chitra"], line="उसो तरह", members={"Anna", "Bala", "Chitra"})
    assert [r["id"] for r in hlp.for_person(works, "Bala")["asked"]] == [q["id"]]
    assert hlp.for_person(works, "Anna") == {"asked": [], "answered": []}

    hlp.answer(w, q["id"], "Bala", "The print has ी; the type makes it look like ो.", "उसी तरह")
    assert hlp.for_person(works, "Bala")["asked"] == []                 # answered: off Bala's list
    assert [r["id"] for r in hlp.for_person(works, "Chitra")["asked"]] == [q["id"]]   # Chitra hasn't answered
    assert hlp.for_person(works, "Anna")["answered"][0]["answers"] == 1  # Anna is told
    hlp.seen(w, q["id"], "Anna")
    assert hlp.for_person(works, "Anna")["answered"] == []
    assert hlp.on_page(w, 5)[0]["answers"][0]["reading"] == "उसी तरह"

    with pytest.raises(PermissionError):
        hlp.close(w, q["id"], "Bala")                                    # only the person who asked
    hlp.close(w, q["id"], "Anna")
    assert hlp.on_page(w, 5) == [] and hlp.for_person(works, "Chitra")["asked"] == []


def test_help_requests_over_http(tmp_path, monkeypatch):
    """The same through a hosted server, as two members."""
    import json
    import socket
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    from amocr import members, server
    from amocr.catalog import load_works

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = _queue_book(tmp_path)
    members.add("Anna", "proofreader"); members.add("Bala", "validator")
    tok = {n: members.issue_token(n) for n in ("Anna", "Bala")}
    server.Handler.hosted, server.Handler.works = True, load_works()
    with socket.socket() as s_:
        s_.bind(("127.0.0.1", 0)); port = s_.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(who, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", None if body is None else json.dumps(body).encode(),
                                     {"Authorization": f"Bearer {tok[who]}", "Content-Type": "application/json"})
        try:
            return json.load(urllib.request.urlopen(req, timeout=10))
        except urllib.error.HTTPError as e:
            return {"status": e.code, **json.load(e)}
    try:
        assert call("Anna", "/api/members/names") == ["Anna", "Bala"]
        q = call("Anna", f"/api/{w.id}/help", {"page": 1, "n": 2, "question": "Is this २ or र?", "to": ["Bala"], "line": "x"})
        assert q["by"] == "Anna" and q["to"] == ["Bala"]
        assert call("Bala", "/api/help/mine")["asked"][0]["question"] == "Is this २ or र?"
        call("Bala", f"/api/{w.id}/help/{q['id']}/answer", {"text": "र, a letter", "reading": "x र"})
        assert call("Anna", "/api/help/mine")["answered"][0]["id"] == q["id"]
        assert call("Bala", f"/api/{w.id}/help/{q['id']}/close", {})["status"] == 403
        assert call("Anna", f"/api/{w.id}/help?page=1")[0]["answers"][0]["by"] == "Bala"
        call("Anna", f"/api/{w.id}/help/{q['id']}/close", {})
        assert call("Anna", f"/api/{w.id}/help?page=1") == []
    finally:
        httpd.shutdown()
        server.Handler.hosted = False


def test_word_study_scansion():
    """The metre is worked out from the text: Vijñānabhairava 1, a śloka (anuṣṭubh)."""
    from librarian import words

    s = words.scan("śrutaṃ deva mayā sarvaṃ rudrayāmalasambhavam | / trikabhedam aśeṣeṇa sārāt sāravibhāgaśaḥ")
    assert s["metre"] == "anuṣṭubh (śloka)" and s["counts"] == [16, 16]
    assert s["lines"][0]["pattern"] == "⏑––⏑⏑–––" + "–⏑–⏑⏑–⏑–"      # checked by hand
    assert [x["text"] for x in s["lines"][0]["syllables"][:4]] == ["śru", "taṃ", "de", "va"]
    assert words.scan_line("kṛṣṇa")[0]["heavy"] and not words.scan_line("kṛta")[0]["heavy"]   # by position; short vowel


def test_word_study_readings(tmp_path, monkeypatch):
    """A reading must spell its verse exactly; it starts as an AI reading; roots are indexed."""
    import pytest

    from librarian import words

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    unit = {"id": "ET-0099/1/1/mula", "work": "ET-0099", "iast": "śrī devy uvāca |"}
    good = {"words": [{"surface": "śrī", "gloss": "revered"},
                      {"surface": "devy", "word": "devī", "root": "√div", "gloss": "the Goddess"},
                      {"surface": "uvāca", "root": "vac", "root_sense": "to speak", "gloss": "said"}],
            "literal": "The revered Goddess said:"}
    rec = words.put(unit, good, "Claude (test)")
    assert rec["status"] == "ai" and rec["words"][1]["root"] == "div"          # √ dropped: one key per root
    with pytest.raises(ValueError, match="don't spell the verse"):
        words.put(unit, {"words": [{"surface": "śrī", "gloss": "x"}, {"surface": "devī", "gloss": "x"},
                                   {"surface": "uvāca", "gloss": "x"}]}, "Claude")   # devī for printed devy
    with pytest.raises(ValueError, match="don't spell the verse"):
        words.put(unit, {"words": [{"surface": "śrī", "gloss": "x"}, {"surface": "uvāca", "gloss": "x"}]}, "Claude")  # a word dropped
    assert words.get("ET-0099", unit["id"])["words"][0]["surface"] == "śrī"     # the refused ones didn't replace it
    assert words.check("ET-0099", unit["id"], "Anna")["status"] == "reviewed"       # one pair of eyes
    assert words.check("ET-0099", unit["id"], "Bala")["status"] == "checked"        # the second
    assert [o["unit"] for o in words.root_index()["vac"]] == [unit["id"]]
    assert words.stale(rec, unit | {"iast": "śrī devī uvāca |"})                 # the text changed after the reading


def _m4a(n=64):
    return b"\x00\x00\x00\x20ftypM4A " + bytes(n)        # just enough of an AAC file's header


def test_audio_recordings(tmp_path, monkeypatch):
    """A verse's recording: what the voice is given, storage, the listener's mark, a stale text."""
    import pytest

    from librarian import audio

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    assert audio.spoken_text("श्रुतं देव मया सर्वं रुद्रयामलसम्भवम् | । त्रिकभेदम् अशेषेण सारात् सारविभागशः") == \
        "श्रुतं देव मया सर्वं रुद्रयामलसम्भवम् । त्रिकभेदम् अशेषेण सारात् सारविभागशः ॥"
    unit = {"id": "ET-0002/1/1/mula", "work": "ET-0002", "iast": "śrutaṃ deva"}
    with pytest.raises(ValueError):
        audio.put(unit, b"not audio", {})
    m = audio.put(unit, _m4a(), {"voice": "Aryan, slow"})
    assert m["status"] == "ai" and list(audio.of_work("ET-0002")) == [unit["id"]]
    assert audio.mark(unit["id"], "flagged", "Anna", "deva sounds like dev")["note"] == "deva sounds like dev"
    assert audio.stale(m, unit | {"iast": "śrutaṃ devā"})
    with pytest.raises(ValueError):
        audio.paths("../../etc/passwd")


def test_requests_to_the_server_say_what_they_are(monkeypatch):
    """Cloudflare in front of the server refuses Python's default User-Agent (403, error 1010)."""
    import io
    import urllib.request

    from librarian import remote

    seen = []

    def urlopen(req, timeout=0):
        seen.append(req.get_header("User-agent"))
        return io.BytesIO(b"{}")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    remote.call("https://example.org", "/api/me", token="am_x")
    remote.fetch("https://example.org", "/img/B-x/1", token="am_x")
    assert len(seen) == 2 and all(ua and ua.startswith("agama-mancha/") and "Python" not in ua for ua in seen)


def test_invite_link_uses_the_servers_address(tmp_path, monkeypatch, capsys):
    """member add prints a link to send as it is: AMOCR_PUBLIC_URL from the env or server.env."""
    from amocr import cli

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))      # Windows' home
    monkeypatch.delenv("AMOCR_PUBLIC_URL", raising=False)
    cli.main(["member", "add", "Anna"])
    assert "http://HOST:8770/invite?code=" in capsys.readouterr().out          # nothing set: as before
    env = tmp_path / ".config" / "agama-mancha"
    env.mkdir(parents=True)
    (env / "server.env").write_text("AMOCR_BACKUP_RECIPIENT=age1x\nAMOCR_PUBLIC_URL=https://agamamancha.org/\n")
    cli.main(["member", "invite", "Anna"])
    out = capsys.readouterr().out
    assert "https://agamamancha.org/invite?code=" in out and "HOST" not in out


def test_server_makes_local_ai_edits_itself(monkeypatch):
    """With Ollama on the server's machine, the server answers fix requests without a helper."""
    import threading

    from amocr import fixer

    stop, sent = threading.Event(), []
    task = {"work": "B-x", "id": "m1", "page": 3, "instruction": "२ not 2", "lines": [{"n": 1, "text": "योगी 2"}]}
    tasks = [task]
    monkeypatch.setattr(fixer, "installed", lambda ollama=None: {"qwen3.8:27b-mlx", "bge-m3:latest"})   # a smaller machine
    monkeypatch.setattr(fixer, "next_task", lambda works, timeout=25: tasks.pop() if tasks else stop.set())
    monkeypatch.setattr(fixer, "edit", lambda t, model=None: {"edits": [{"line": 1, "to": "योगी २"}], "note": ""})
    monkeypatch.setattr(fixer, "submit", lambda works, body: sent.append(body))
    fixer.serve_locally({}, stop=stop, log=lambda m: None)
    assert sent and sent[0]["id"] == "m1" and sent[0]["edits"][0]["to"] == "योगी २"
    assert sent[0]["model"] == "qwen3.8:27b-mlx"                           # the others aren't here: the fallback


def test_local_ai_takes_the_best_model_ollama_has(monkeypatch):
    from amocr import fixer

    monkeypatch.setattr(fixer, "PINNED", None)
    assert fixer.choose({"muse-glimmer-1.5:30b-nvfp4", "qwen4:35b-a3b-nvfp4", "qwen3.8:27b-mlx"}) == "muse-glimmer-1.5:30b-nvfp4"
    assert fixer.choose({"qwen4:35b-a3b-nvfp4", "qwen3.8:27b-mlx"}) == "qwen4:35b-a3b-nvfp4"
    assert fixer.choose({"qwen3.8:27b-mlx", "bge-m3:latest"}) == "qwen3.8:27b-mlx"
    assert fixer.choose({"bge-m3:latest"}) is None and fixer.choose(None) is None
    monkeypatch.setattr(fixer, "PINNED", "gemma4:31b-mlx")                 # AMOCR_FIX_MODEL pins one
    assert fixer.choose({"gemma4:31b-mlx", "qwen4:35b-a3b-nvfp4"}) == "gemma4:31b-mlx"
    assert fixer.choose({"qwen4:35b-a3b-nvfp4"}) is None


def test_helpers_ride_out_a_restart_behind_cloudflare(monkeypatch):
    """A 502 from the proxy while the server restarts is 'try again', not a refusal that ends the helper."""
    import io
    import urllib.error
    import urllib.request

    import pytest

    from librarian import remote

    def boom(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 502, "Bad Gateway", {}, io.BytesIO(b""))

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(remote.Unreachable):
        remote.call("https://example.org", "/api/fix/next", token="am_x")
def test_invite_codes_survive_chat_apps(tmp_path, monkeypatch):
    """No _ or - in an invite code: WhatsApp/Slack turn _x_ into italics, and some apps end links at -."""
    import re

    from amocr import members

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    codes = [members.add(f"M{i}", "reader") for i in range(20)]
    assert all(re.fullmatch(r"inv[a-z2-9]{32}", c) for c in codes) and len(set(codes)) == 20
    assert members.use_invite(codes[0], "a long passphrase") == "M0"


def test_server_has_room_for_many_connections_at_once():
    """Python's default listen backlog (5) turned members away when a few browsers opened pages at once."""
    from amocr import server

    assert server.Server.request_queue_size >= 64 and server.Server.daemon_threads


def test_worker_hands_pages_to_the_engine_together():
    """Up to TOGETHER pages of the same engine and languages go to the engine in one call."""
    from amocr import worker

    jobs = [{"engine": "surya", "langs": "san+hin", "n": i} for i in range(6)] + [{"engine": "tesseract", "langs": "eng", "n": 9}]
    groups = worker._groups(jobs, {})
    assert [len(g) for g in groups] == [worker.TOGETHER, 6 - worker.TOGETHER, 1]
    assert groups[-1][0]["engine"] == "tesseract"


def test_monier_williams_lookup(tmp_path, monkeypatch):
    """Entries come out in IAST, escaped, with their senses, roots and printed page; nothing raw."""
    from librarian import dictionary as d

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    sample = ("<L>63409<pc>346,3<k1>gam<k2>gam<h>1<e>1\n<hom>1.</hom> <s>gam</s> ¦ <ab>cl.</ab> 1. <ab>P.</ab> <s>ga/cCati</s>, to go\n<LEND>\n"
              "<L>210902<pc>1044,2<k1>Sakti<k2>Sa/kti<e>2\n<s>Sa/kti</s> ¦ <lex>f.</lex> power <b>&</b> <s>prA<srs/>s</s>\n<LEND>\n"
              "<L>210903<pc>1044,2<k1>Sakti<k2>Sa/kti<e>2A\n¦ effectiveness <script>x</script>\n<LEND>\n")
    assert d.build(sample) == 3
    assert d.to_slp1("śakti") == "Sakti" and d.to_iast("gacCati") == "gacchati"
    (g,) = d.root("gam")
    assert g["root"] and "gacchati" in g["html"] and g["page"] == "346,3" and "page=346" in g["scan"]
    (s,) = d.lookup("śakti")
    assert "power" in s["html"] and "prās" in s["html"] and "&amp;" in s["html"] and "<srs" not in s["html"]
    assert s["senses"] and "effectiveness" in s["senses"][0] and "<script>" not in s["senses"][0]
    assert d.root("śakti") == [] and d.lookup("nothing") == []


def test_projects(tmp_path, monkeypatch):
    """A project: books by sha1 and whole folders; coordinators edit, it's only a view of the Library."""
    import pytest

    from amocr import projects

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    a, b = "a" * 40, "b" * 40
    p = projects.save({"name": "Haṭha Yoga", "description": "the haṭha texts", "members": ["Jayant", " "], "folders": ["Texts/Yoga/"]}, "Vijay")
    assert p["id"] == "hatha-yoga" and p["members"] == ["Jayant"] and p["folders"] == ["Texts/Yoga"]
    p = projects.books("hatha-yoga", add=[a, b], remove=[b], who="Vijay")
    assert p["books"] == [a]
    assert projects.includes(p, {"sha1": a, "path": "Elsewhere/x.pdf"})
    assert projects.includes(p, {"sha1": "c" * 40, "path": "Texts/Yoga/Gheranda Samhita.pdf"})
    assert not projects.includes(p, {"sha1": "c" * 40, "path": "Texts/Yogavasistha/x.pdf"})
    assert projects.save({"name": "Haṭha Yoga"}, "Vijay")["id"] == "hatha-yoga-2"          # a second, not a merge
    with pytest.raises(ValueError):
        projects.books("hatha-yoga", add=["not-a-sha1"])
    with pytest.raises(ValueError):
        projects.save({"name": ""}, "Vijay")
    assert projects.delete("hatha-yoga-2") and set(projects.load()["projects"]) == {"hatha-yoga"}


def test_read_aloud_queue_and_service(tmp_path, monkeypatch):
    """A queued work's verses without a recording go to the voice; the work leaves the queue when done."""
    import json as _j
    import sys as _s

    from librarian import audio

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    vs = [{"id": f"ET-0009/1/{i}/mula", "work": "ET-0009", "iast": f"śloka {i}", "text": f"श्लोक {i}", "layer": "mula", "lang": "san"} for i in (1, 2, 3)]
    monkeypatch.setattr(audio, "verses", lambda work: vs)
    # A stand-in voice: writes each verse's .json and .m4a where read_aloud.py would.
    fake = tmp_path / "fake_voice.py"
    fake.write_text(
        "import json, sys, pathlib\n"
        "t = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
        "for v in t['verses']:\n"
        "    b = pathlib.Path(t['audio_dir']) / v['work'] / v['id'].replace('/', '_')\n"
        "    b.parent.mkdir(parents=True, exist_ok=True)\n"
        "    b.with_suffix('.m4a').write_bytes(b'x')\n"
        "    b.with_suffix('.json').write_text(json.dumps({'unit': v['id'], 'text': v['iast'], 'status': 'ai'}))\n"
        "    print(v['id'], flush=True)\n", encoding="utf-8")
    monkeypatch.setattr(audio, "stale", lambda m, u: False)
    st = audio.queue_add("ET-0009", "Vijay")
    assert st["added"] and st["in_queue"] and st["recorded"] == 0 and st["verses"] == 3
    import subprocess as _sp
    real = _sp.Popen
    monkeypatch.setattr(_sp, "Popen", lambda args, **kw: real([_s.executable, args[-2], args[-1]], **kw))
    audio.serve(fake, log=lambda m: None, once=True)            # reads the batch
    assert audio.queue_status("ET-0009")["recorded"] == 3
    audio.serve(fake, log=lambda m: None, once=True)            # nothing left: off the queue
    st = audio.queue_status("ET-0009")
    assert not st["in_queue"] and st["service_on"] and not audio.queue_add("ET-0009", "Vijay")["added"]
    assert _j.loads((audio.audio_dir() / "queue.json").read_text())["works"] == {}
def test_push_sends_only_what_changed(tmp_path, monkeypatch):
    """A book's second push uploads only the changed files, laid out as in the full folder."""
    from amocr import book

    work_dir = tmp_path / "w"
    export_dir = work_dir / "export" / "Book.amocr"

    class W:
        workdir = work_dir

    sent = []

    class PD:
        def mkdir_p(self, p): pass
        def upload(self, local, parent):
            sent.append(sorted(f.relative_to(local).as_posix() for f in local.rglob("*") if f.is_file()))

    def export(work):
        return export_dir

    export_dir.mkdir(parents=True)
    (export_dir / "book.json").write_text("1")
    (export_dir / "groundtruth").mkdir()
    (export_dir / "groundtruth" / "p0001.txt").write_text("a")
    (export_dir / "groundtruth" / "p0002.txt").write_text("b")
    monkeypatch.setattr(book, "_proton", lambda: (PD(), None))
    monkeypatch.setattr(book.cfgmod, "load", lambda: type("C", (), {"operator": "test"})())
    monkeypatch.setattr(book, "remote_results", lambda w: "/m/Book.amocr")
    monkeypatch.setattr(book, "export", export)
    assert "3 of 3" in book.push(W())
    (export_dir / "groundtruth" / "p0002.txt").write_text("b, proofread")
    assert "1 of 3" in book.push(W()) and sent[-1] == ["groundtruth/p0002.txt"]
    assert "nothing changed" in book.push(W()) and len(sent) == 2
    assert "3 of 3" in book.push(W(), full=True)


def test_sync_health_warns_when_proton_backup_fails(tmp_path, monkeypatch):
    import json as _j
    from datetime import datetime, timedelta, timezone

    from amocr import sync

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    assert sync.health()["ok"] is None                        # never synced here: nothing to say
    now = datetime.now(timezone.utc)
    t = lambda h: (now - timedelta(hours=h)).isoformat(timespec="seconds")
    log = [{"at": t(5), "book": "B-x", "pushed": "/m"}, {"at": t(0.2), "book": "B-x", "failed": "can't open the Proton sign-in"},
           {"at": t(0.2), "book": "recordings", "pushed": "unchanged"}]
    (tmp_path / "sync.log").write_text("2026-12-04 03:15  sync\n" + "\n".join(_j.dumps(r) for r in log) + "\n", encoding="utf-8")
    h = sync.health()
    assert h["ok"] is False and h["problems"] == ["B-x"] and "sign-in" in h["parts"]["B-x"]["failing"]
    assert h["parts"]["recordings"]["failing"] is None


def test_sync_says_failed_when_proton_cannot_be_reached(tmp_path, monkeypatch):
    """Not 'nothing on Proton yet': an unreachable material folder fails every part, saying why."""
    from amocr import sync

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    monkeypatch.setattr(sync, "_unreachable", lambda: "can't reach the material folder on Proton")
    lines = []
    assert sync.sync(log=lines.append) == 3
    assert all("FAILED: can't reach" in x for x in lines)
    h = sync.health()
    assert h["ok"] is False and set(h["problems"]) == {"study readings", "recordings", "server backup"}


def test_sync_health_counts_the_old_backup_name_as_the_new(tmp_path, monkeypatch):
    import json as _j
    from datetime import datetime, timezone

    from amocr import sync

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    log = [{"at": now, "book": "members backup", "failed": "x"}, {"at": now, "book": "server backup", "pushed": "f.age"}]
    (tmp_path / "sync.log").write_text("\n".join(_j.dumps(r) for r in log) + "\n", encoding="utf-8")
    h = sync.health()
    assert h["ok"] is True and list(h["parts"]) == ["server backup"]


def test_claim_finds_a_book_filed_twice():
    """Two copies of the same PDF are one book: the lookup takes the first by path, not an error."""
    import pytest

    from amocr import board

    same = "8511d044b4dc3aef72c6c57b92762cfe2cc4f8ed"
    cat = {"entries": [{"sha1": same, "path": "Authors/A/Book (2).pdf"}, {"sha1": same, "path": "Authors/A/Book (1).pdf"},
                       {"sha1": "b" * 40, "path": "Authors/A/Other.pdf"}]}
    assert board.find(cat, same, {})["path"] == "Authors/A/Book (1).pdf"
    with pytest.raises(SystemExit, match="2 books"):          # different books with a shared name part still ask
        board.find({"entries": cat["entries"][1:]}, "Authors/A/", {})


def test_dictionary_lookup_when_the_first_match_is_a_continuation(tmp_path, monkeypatch):
    """A headword whose first record is a further sense (level 2A) must not crash the lookup."""
    from librarian import dictionary as d

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    d.build("<L>1<pc>1,1<k1>arTa<k2>arTa<e>2A\n¦ purpose\n<LEND>\n<L>2<pc>1,1<k1>arTa<k2>arTa<e>1\n<s>artha</s> ¦ aim\n<LEND>\n")
    (e,) = d.lookup("artha")
    assert "aim" in e["html"]


def test_rebuild_search_index_in_the_background(monkeypatch):
    """One rebuild at a time, in a thread; its progress, result or error are what the page shows."""
    import threading

    import pytest

    from librarian import index

    go = threading.Event()

    def slow_build(log=print, **kw):
        log("  embedded 64/100 (3 s)")
        go.wait(5)
        return {"units": 100, "seconds": 3, "build": "build-x"}

    monkeypatch.setattr(index, "build", slow_build)
    monkeypatch.setattr(index, "_JOB", {"running": False})
    s = index.rebuild_async("Vijay")
    assert s["job"]["running"] and s["job"]["by"] == "Vijay"
    with pytest.raises(ValueError, match="already"):
        index.rebuild_async("someone else")
    go.set()
    for _ in range(50):
        if not index.status()["job"]["running"]:
            break
        threading.Event().wait(0.05)
    j = index.status()["job"]
    assert not j["running"] and j["result"]["units"] == 100 and "embedded" in j["progress"]

    def broken(log=print, **kw):
        raise RuntimeError("Ollama isn't answering")

    monkeypatch.setattr(index, "build", broken)
    index.rebuild_async("Vijay")
    for _ in range(50):
        if not index.status()["job"]["running"]:
            break
        threading.Event().wait(0.05)
    assert "Ollama" in index.status()["job"]["error"]


MB_HEAD = """####################################################
MUKTABODHA INDOLOGICAL RESEARCH INSTITUTE
Use of this material (e-texts) is covered by Creative Commons license BY-NC 4.0
Catalog number: M09999
Uniform title: parīkṣātantra
Author : kaścit
{comm}Publication country : India
####################################################
"""


def test_muktabodha_chapter_verse_numbering_with_commentary():
    """Netratantra-like: root verses numbered 1-1 (tab-indented), the commentator's prose and his own
    numbered stanza after them; the opening stanza of the commentator is not root text."""
    from librarian import muktabodha as m

    text = MB_HEAD.format(comm="Commentator : ṭīkākāraḥ\n") + (
        "prathamo'dhikāraḥ\nmaṅgalaṃ padyam idam asti |\nṭīkākārasya stutiḥ iyam || 1 ||\n"
        "\tāha devo vākyam idaṃ prathamam |\n\tdvitīyaṃ pādam atra paṭhyate || 1-1 ||\n"
        "vyākhyā prathamasya ślokasya iha bhavati | yathā\n\t\"uddhṛtaṃ vacanam idam |\" (2-3)\n"
        "\tatha dvitīyaḥ śloko'yam |\n\tsamāptaḥ ca iha dṛśyate || 1-2 ||\n"
        "dvitīyo'dhikāraḥ\n\tanyaḥ adhikāraḥ ārabhyate |\n\tśloko'yam aparaḥ || 2-1 ||\n"
        "###########   END OF FILE  #######\n")
    head, rows = m.parse(text)
    roots = [r for r in rows if r["layer"] == "mula"]
    assert [(r["chapter"], r["verse"]) for r in roots] == [("1", "1"), ("1", "2"), ("2", "1")]
    assert roots[0]["iast"] == "āha devo vākyam idaṃ prathamam / dvitīyaṃ pādam atra paṭhyate"
    comm = [r for r in rows if r["layer"] == "comm"]
    assert comm and comm[0]["explains"] == "1" and "vyākhyā prathamasya" in comm[0]["iast"]
    assert not any("maṅgalaṃ" in r["iast"] for r in roots)                     # front matter, not root
    assert m.reliability(rows)["warning"] is None


def test_muktabodha_sections_headings_and_pages():
    """Haṭhayogapradīpikā-like: "|| mūla ||" / "|| ṭīkā ||" sections, half-verses ending in ||, headings
    joined by sandhi (prathamopadeśaḥ), page markers kept beside the text."""
    from librarian import muktabodha as m

    text = MB_HEAD.format(comm="Commentator : brahmānandaḥ\n") + (
        "sampādakasya nivedanam\nprathamopadeśaḥ |\n|| mūla ||\nprathamaḥ pādo'tra ||\ndvitīyo'tra pādaḥ || 1 ||\n"
        "|| ṭīkā ||\np. 2) vyākhyānam asya ślokasya bhavati ||\n|| mūla ||\naparaḥ śloka ihāsti |\nsamāptiḥ || 2 ||\n"
        "dvitīyopadeśaḥ\n|| mūla ||\nnavaḥ ślokaḥ |\nantaḥ || 1 ||\n")
    head, rows = m.parse(text)
    roots = [r for r in rows if r["layer"] == "mula"]
    assert [(r["chapter"], r["verse"]) for r in roots] == [("1", "1"), ("1", "2"), ("2", "1")]
    assert roots[0]["iast"].startswith("prathamaḥ pādo'tra")                       # the first half kept
    tika = next(r for r in rows if r["layer"] == "tika")
    assert tika["explains"] == "1" and tika["page"] == "2" and "p. 2)" not in tika["iast"]
    assert m.HEADING.match("prathamo niḥṣyandaḥ |") and m.HEADING.match("dvitīyaḥ paṭalaḥ") and not m.HEADING.match("haṭhavidyopadeśo mahat")


def test_muktabodha_unnumbered_verses_are_kept_as_plain_stanzas():
    """Kulasāra-like: verses end in a bare ||, never numbered. The numbered split finds nothing (all of it
    looks like front matter), the preview's coverage check says so, and a plain import keeps every stanza."""
    from librarian import muktabodha as m

    text = MB_HEAD.format(comm="") + (
        "oṃ namaḥ śivāyai ||\ndevadeva jagannātha sarvāgamaviśārada |\nśrotumicchāmi tattvena mataṃ vibho ||\n"
        "1b)\nkenopāyena deveśa vijayī bhavet |\nsurāvihīnās tridaśā balahīnā bhavanti hi ||\n"
        "dvitīyaḥ paṭalaḥ\nathāparaḥ ślokaḥ |\nantimaḥ pādaḥ ||\n")
    _, rows = m.parse(text)
    assert rows == [] or m.coverage(text, rows) < m.MIN_COVERAGE
    _, rows = m.parse(text, plain=True)
    assert [(r["chapter"], r["verse"]) for r in rows] == [("1", "q1"), ("1", "q2"), ("1", "q3"), ("2", "q1")]
    assert rows[1]["iast"] == "devadeva jagannātha sarvāgamaviśārada / śrotumicchāmi tattvena mataṃ vibho"
    assert rows[2]["page"] == "1b" and m.coverage(text, rows) > 0.85      # all but the heading and folio mark
    import re
    for name in ("ahirbudhnya saMhita Volume 1-M00002a-IAST.txt", "saundaryalaharI--IAST.txt"):
        assert re.fullmatch(r"[^/\\]{1,200}-(?:[A-Za-z]\d{3,6}[a-z]?)?-IAST\.txt", name)


def test_muktabodha_plain_import_meta_and_credit(tmp_path, monkeypatch):
    """A text without a commentary keeps whole stanzas; plain mode puts everything in one 'text' layer;
    the record carries MIRI's credit (and the IFP's for I-numbers), the licence and the download date."""
    import json

    import pytest

    from librarian import muktabodha as m

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    text = MB_HEAD.format(comm="") + "eka pādaḥ\ndvitīyaḥ pādaḥ || 1 ||\n\ntṛtīyaḥ |\ncaturthaḥ || 2 ||\nkiṃcid gadyam\n"
    head, rows = m.parse(text)
    assert [r["iast"] for r in rows if r["layer"] == "mula"][:2] == ["eka pādaḥ / dvitīyaḥ pādaḥ", "tṛtīyaḥ / caturthaḥ"]
    f = tmp_path / "parIkSAtantra-M09999-IAST.txt"
    f.write_text(text, encoding="utf-8")
    w = m.ingest(f, plain=True)
    units = [json.loads(x) for x in (tmp_path / "library/texts" / w["id"] / "units.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {u["layer"] for u in units} == {"text"} and w["split"] == "plain" and w["origin"] == "Muktabodha"
    assert w["catalog_number"] == "M09999" and "BY-NC 4.0" in w["licence"] and "downloaded 20" in w["licence"]
    assert "Muktabodha Indological Research Institute" in w["licence"] and "Pondichéry" not in w["licence"]
    assert "Pondichéry" in m.meta_for({"catalog_number": "I00012"}, "x-I00012-IAST.txt", "2026-12-05")["licence"]
    assert m.ingest(f)["id"] == w["id"]                                              # importing again replaces it
    with pytest.raises(ValueError):
        m.download("../../etc/passwd")


def test_pages_without_any_reading_are_listed_to_transcribe(tmp_path, monkeypatch):
    """A manuscript no engine can read: every page is listed (with no engines), so it can be transcribed."""
    import pymupdf

    from amocr import server
    from amocr.book import add
    from amocr.catalog import load_works

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path / "data"))
    doc = pymupdf.open()
    for _ in range(3):
        doc.new_page(width=400, height=150)
    pdf = tmp_path / "leaves.pdf"
    doc.save(pdf)
    w = add(pdf, title="A manuscript")
    rows = server._pages(load_works()[w.id])
    assert [r["page"] for r in rows] == [1, 2, 3] and all(r["engines"] == [] and not r["groundtruth"] for r in rows)


def _manuscript(tmp_path, monkeypatch, pages):
    import json
    import pymupdf

    from amocr.book import add
    from amocr.catalog import load_works
    from amocr.cli import main

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path / "data"))
    main(["init", "--operator", "Test"])
    doc = pymupdf.open()
    for _ in pages:
        doc.new_page(width=400, height=150)
    pdf = tmp_path / "Leaves.pdf"
    doc.save(pdf)
    w = add(pdf, title="A manuscript")
    main(["manuscript", w.id, "--repository", "National Archives", "--shelfmark", "3-384", "--film", "NGMPP A 41/11",
          "--material", "palm leaf", "--script", "Newari"])
    w = load_works()[w.id]
    w.gt_dir.mkdir(parents=True, exist_ok=True)
    for i, (text, status) in enumerate(pages, 1):
        (w.gt_dir / f"p{i:04d}.txt").write_text(text, encoding="utf-8")
        (w.gt_dir / f"p{i:04d}.meta.json").write_text(json.dumps({"status": status, "saved_by": "Test"}), encoding="utf-8")
    return w


def test_manuscript_assembles_into_passages_with_folios(tmp_path, monkeypatch):
    import json
    from pathlib import Path

    from amocr import assemble

    w = _manuscript(tmp_path, monkeypatch, [
        ("[1v]\nॐ नमः शिवाय ॥ अथ नित्याह्निकं वक्ष्ये\nशृणु देवि समाहिता ॥ १ ॥\n[2r]\nप्रातरुत्थाय ⟨वि⟩धिवत् [3] स्नानं ॥ २ ॥\n", "proofread"),
        ("[2v]\nइति नित्याह्निकतिलके प्रथमः पटलः ॥\nततः परं प्रवक्ष्यामि ॥ १ ॥\n", "draft"),
    ])
    r = assemble.assemble(w)
    units = [json.loads(ln) for ln in (Path(r["path"]) / "units.jsonl").read_text(encoding="utf-8").splitlines()]
    by = {u["id"].split("/", 1)[1]: u for u in units}
    assert by["1/1/mula"]["folios"] == ["1v"] and by["1/1/mula"]["text"].endswith("समाहिता ॥ १ ॥")
    assert by["1/2/mula"]["folios"] == ["2r"] and "⟨वि⟩" in by["1/2/mula"]["text"]       # as typed
    assert by["1/colophon/colophon"]["folios"] == ["2v"] and by["2/1/mula"]["status"] == "draft"
    assert by["1/1/mula"]["status"] == "proofread" and r["folios"] == ["1v", "2r", "2v"]
    assert "[1v]" not in "".join(u["text"] for u in units)                                # folio marks are structure


def test_manuscript_exports_text_and_tei(tmp_path, monkeypatch):
    import xml.etree.ElementTree as ET

    from amocr import export

    w = _manuscript(tmp_path, monkeypatch, [("[1v]\nॐ नमः [3] ⟨शि⟩वाय [margin: श्री] ॥ १ ॥\n[…] अ<ब>\n", "draft")])
    t = export.text(w)
    assert "shelfmark: 3-384" in t and "[1v]\nॐ नमः [3] ⟨शि⟩वाय" in t
    x = export.tei(w)
    root = ET.fromstring(x.encode("utf-8"))                                                # well-formed, with < escaped
    ns = {"t": "http://www.tei-c.org/ns/1.0"}
    assert root.find(".//t:msIdentifier/t:idno", ns).text == "3-384"
    assert root.find(".//t:altIdentifier/t:idno", ns).text == "NGMPP A 41/11"
    assert root.find(".//t:milestone", ns).get("n") == "1v"
    assert root.find(".//t:gap[@quantity='3']", ns) is not None and root.find(".//t:unclear", ns).text == "शि"
    assert root.find(".//t:add[@place='margin']", ns).text == "श्री" and "अ<ब>" in "".join(root.itertext())


def test_restricted_books_stay_out_of_the_librarian(tmp_path, monkeypatch):
    """A restricted book's assembled passages never reach the library (so never search, the reader, or Claude)."""
    from amocr import assemble
    from amocr.catalog import load_works
    from librarian import index, store

    w = _manuscript(tmp_path, monkeypatch, [("[1v]\nॐ नमः शिवाय ॥ १ ॥\n", "draft")])
    assemble.assemble(w)
    assert any(u["work"] == w.id for u in index.all_units())
    w.restricted = True
    w.save()
    assert w.id in index.restricted_books() and not any(u["work"] == w.id for u in index.all_units())
    store.reload()
    _, _, _, works = store._load()
    assert w.id not in works and load_works()[w.id].restricted


def test_one_index_rebuild_at_a_time_however_started(tmp_path, monkeypatch):
    """A rebuild from the command line holds a lock the Librarian's button respects (and the reverse);
    the status shows a rebuild started elsewhere; a lock left by a stopped process is cleared."""
    import json
    import os
    import subprocess
    import sys

    import pytest

    from librarian import index

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    index._acquire("Vijay", cli=True)                                     # as `librarian build` would
    index._progress("  embedded 64/100 (3 s)")
    with pytest.raises(ValueError, match="already being rebuilt.*Vijay from the command line.*64/100"):
        index.rebuild_async("Anna")
    with pytest.raises(ValueError, match="already being rebuilt"):
        index.build(who="Anna")
    job = index.status()["job"]
    assert job["running"] and job["by"] == "Vijay (command line)" and "64/100" in job["progress"]

    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    lk = json.loads(index._lock_path().read_text()) | {"pid": dead.pid}
    index._lock_path().write_text(json.dumps(lk))
    assert index.building() is None and not index._lock_path().exists()   # stale: cleared
    monkeypatch.setattr(index, "_build", lambda batch, log: {"build": "b", "units": 0, "seconds": 0})
    assert index.build(who="Anna")["build"] == "b" and not index._lock_path().exists()   # released when done
    assert os.getpid()                                                    # (the lock was this process's)


def test_local_ai_test_scores_exact_edits_only():
    """`amocr local-ai test`: a model that makes every expected edit passes; one that also touches a line
    it was not asked to, or acts on "fix it", fails those cases."""
    from amocr import local_ai_test as t

    right = {c[0]: c for c in t.CASES}

    def perfect(task, model):
        c = next(c for c in t.CASES if c[2] == task["instruction"]) if task["instruction"] != "change nothing" else None
        if not c:
            return {"edits": [], "note": ""}
        exp = c[3] if c[3] is not None else {1: "अथ वक्ष्ये परं"}
        return {"edits": [{"line": k, "to": "" if v is None else v, **({"delete": True} if v is None else {})} for k, v in exp.items()], "note": ""}

    r = t.run("fake", edit=perfect, log=lambda m: None)
    assert r["exact"] == r["cases"] == len(t.CASES) == 12

    def eager(task, model):                       # also "improves" a line nobody mentioned
        out = perfect(task, model)
        out["edits"].append({"line": 99, "to": "x"})
        return out

    assert t.run("eager", edit=eager, log=lambda m: None)["exact"] == 0
    assert not t.score(right["too vague"][3], {"edits": [{"line": 1, "to": "तत्त्वं वेत्ति सः योगवित् ।"}]})
    assert t.score(right["delete a line"][3], {"edits": [{"line": 2, "to": "", "delete": True}]})


def test_search_and_imports_embed_with_the_index_s_own_model(tmp_path, monkeypatch):
    """A new embedding model (AMOCR_EMBED_MODEL) takes effect only through a rebuild: until then queries
    and imports use the model the index in use was built with, so vectors always match."""
    import json

    from librarian import index

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    d = index.index_dir() / "build-1"
    d.mkdir(parents=True)
    (d / "build.json").write_text(json.dumps({"model": "bge-m3", "units": 1}))
    (index.index_dir() / "current").write_text("build-1")
    monkeypatch.setattr(index, "MODEL", "new-embedder")               # configured, not yet built with
    used = []
    monkeypatch.setattr(index, "embed", lambda texts, model=None: used.append(model) or [[0.0, 1.0]] * len(texts))

    class Q:
        def limit(self, n): return self
        def where(self, *a, **k): return self
        def to_list(self): return [{"id": "ET-1/1/1/mula"}]

    class T:
        def search(self, *a, **k): return Q()

    monkeypatch.setattr(index, "_table", lambda: T())
    assert index.built_with() == "bge-m3"
    assert index.search("spanda")[0]["id"] == "ET-1/1/1/mula" and used == ["bge-m3"]
    (d / "build.json").write_text(json.dumps({"units": 1}))           # an older build that didn't record it
    assert index.built_with() == "bge-m3"


def test_readings_take_two_pairs_of_eyes_and_keep_their_history(tmp_path, monkeypatch):
    """AI reading → reviewed (one person, who may correct it) → checked (a second person, not the reviewer
    or the last editor). Every version is kept; comments can send it back to Claude; an AI draft never
    replaces a reviewed reading unless a redraft was asked for."""
    import pytest

    from librarian import words

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    unit = {"id": "ET-0099/1/1/mula", "work": "ET-0099", "iast": "śrī devy uvāca |"}
    draft = {"words": [{"surface": "śrī", "gloss": "revered"}, {"surface": "devy", "gloss": "the Goddess"},
                       {"surface": "uvāca", "root": "vid", "gloss": "said"}]}
    words.put(unit, draft, "Claude")
    with pytest.raises(ValueError, match="only a reviewed reading"):
        words.approve("ET-0099", unit["id"], "Bala")
    fixed = {"words": draft["words"][:2] + [{"surface": "uvāca", "root": "vac", "gloss": "said"}]}
    with pytest.raises(ValueError, match="don't spell the verse"):
        words.edit(unit, {"words": draft["words"][:2]}, "Anna")                 # an edit must still spell the verse
    r = words.edit(unit, fixed, "Anna")
    assert r["status"] == "reviewed" and r["edited_by"] == "Anna" and r["words"][2]["root"] == "vac" and r["by"] == "Claude"
    with pytest.raises(ValueError, match="second person"):
        words.approve("ET-0099", unit["id"], "Anna")
    with pytest.raises(ValueError, match="redraft"):
        words.put(unit, draft, "Claude")                                       # no silent overwrite
    assert words.approve("ET-0099", unit["id"], "Bala")["status"] == "checked"
    assert [h["why"] for h in words.history("ET-0099", unit["id"])] == ["edited by Anna"]

    r = words.comment("ET-0099", unit["id"], "Chitra", "devy: say it is devī before a vowel", word=1, redraft=True)
    assert r["redo"]["by"] == "Chitra" and r["comments"][0]["word"] == 1
    with pytest.raises(ValueError):
        words.comment("ET-0099", unit["id"], "Chitra", "x", word=9)
    r = words.put(unit, fixed, "Claude")                                       # the redraft is allowed
    assert r["status"] == "ai" and not r.get("redo") and r["comments"][0]["by"] == "Chitra"
    assert [h["why"] for h in words.history("ET-0099", unit["id"])] == ["edited by Anna", "redrafted"]

    out = words.merge("ET-0099", {unit["id"]: r | {"status": "reviewed", "reviewed_by": "Dev", "at": "2000"}})
    assert out["updated"] == 1 and words.get("ET-0099", unit["id"])["status"] == "reviewed"   # the more checked wins
    assert words.merge("ET-0099", {unit["id"]: r | {"at": "2999"}})["kept"] == 1             # a newer AI copy doesn't


def test_flagged_recordings_can_be_recorded_again(tmp_path, monkeypatch):
    from librarian import audio

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    unit = {"id": "ET-0002/1/1/mula", "work": "ET-0002", "iast": "śrī devy uvāca |"}
    audio.put(unit, b"\x00\x00\x00\x20ftypM4A " + bytes(64), {})
    audio.mark(unit["id"], "flagged", "Anna", "uvāca sounds like uvāci")
    monkeypatch.setattr(audio, "verses", lambda work: [unit])
    assert audio.to_read("ET-0002") == []                                        # flagged alone: not read again
    m = audio.rerecord(unit["id"], "Bala", "please read again")
    assert m["status"] == "redo" and m["redo_by"] == "Bala"
    assert [u["id"] for u in audio.to_read("ET-0002")] == [unit["id"]]          # Record again: on the next run


def test_reviewing_readings_through_the_server(tmp_path, monkeypatch):
    """The Librarian's Review: the routes for review, edit, approve, comment, Record again, and the summary."""
    import json
    import threading
    import urllib.error
    import urllib.request

    import pytest

    pytest.importorskip("lancedb")
    from amocr import members, server
    from amocr.catalog import load_works
    from librarian import audio, etext, store, words

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    src = tmp_path / "sa_test.xml"
    src.write_text('<TEI><text><body><lg xml:id="T_1.1"><l>śrī devy uvāca</l></lg></body></text></TEI>', encoding="utf-8")
    m = etext.ingest(src)
    store.reload()
    uid = f"{m['id']}/1/1/mula"
    unit = store.get(uid, context=0)
    words.put(unit, {"words": [{"surface": "śrī", "gloss": "revered"}, {"surface": "devy", "gloss": "Goddess"},
                               {"surface": "uvāca", "gloss": "said"}]}, "Claude")
    audio.put(unit, b"\x00\x00\x00\x20ftypM4A " + bytes(64), {})
    who = iter(["Anna", "Anna", "Bala", "Bala", "Bala", "Bala"])
    monkeypatch.setattr(members, "who", lambda: next(who, "Bala"))
    server.Handler.works = load_works()
    srv = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/api/librarian"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
        return json.loads(urllib.request.urlopen(req).read())

    try:
        r = post("/words/edit", {"unit": uid, "reading": {"words": [{"surface": "śrī", "gloss": "revered"},
                 {"surface": "devy", "word": "devī", "gloss": "the Goddess"}, {"surface": "uvāca", "root": "vac", "gloss": "said"}]}})
        assert r["status"] == "reviewed" and r["edited_by"] == "Anna"
        with pytest.raises(urllib.error.HTTPError) as e:
            post("/words/approve", {"unit": uid})                     # Anna again: not the second pair of eyes
        assert e.value.code == 400
        assert post("/words/approve", {"unit": uid})["status"] == "checked"
        r = post("/words/comment", {"unit": uid, "text": "a note on devy", "word": 1})
        assert r["comments"][0]["word"] == 1
        assert post("/audio/mark", {"unit": uid, "status": "flagged", "note": "uvāca"})["status"] == "flagged"
        assert post("/audio/rerecord", {"unit": uid})["status"] == "redo"
        summary = json.loads(urllib.request.urlopen(base + "/review").read())
        row = next(x for x in summary if x["work"] == m["id"])
        assert row["readings"]["checked"] == 1 and row["recordings"]["redo"] == 1
        d = json.loads(urllib.request.urlopen(base + f"/words?id={uid}").read())
        assert [h["why"] for h in d["history"]] == ["edited by Anna"]
    finally:
        srv.shutdown()
        store.reload()


def test_only_validators_and_up_approve_readings_and_recordings(tmp_path, monkeypatch):
    """On the hosted server a proofreader comments and flags, but doesn't review, edit, approve or re-record."""
    import json
    import threading
    import urllib.error
    import urllib.request

    import pytest

    pytest.importorskip("lancedb")
    from amocr import members, server
    from amocr.catalog import load_works
    from librarian import audio, etext, store, words

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    src = tmp_path / "sa_test.xml"
    src.write_text('<TEI><text><body><lg xml:id="T_1.1"><l>śrī devy uvāca</l></lg></body></text></TEI>', encoding="utf-8")
    m = etext.ingest(src)
    store.reload()
    uid = f"{m['id']}/1/1/mula"
    unit = store.get(uid, context=0)
    words.put(unit, {"words": [{"surface": "śrī", "gloss": "x"}, {"surface": "devy", "gloss": "x"}, {"surface": "uvāca", "gloss": "x"}]}, "Claude")
    audio.put(unit, b"\x00\x00\x00\x20ftypM4A " + bytes(64), {})
    monkeypatch.setattr(members, "who", lambda: "Pia")
    monkeypatch.setattr(server.Handler, "hosted", True)
    monkeypatch.setattr(server.Handler, "_gate", lambda self: setattr(self, "_member", ("Pia", "proofreader")) or True)
    server.Handler.works = load_works()
    srv = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/api/librarian"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
        return json.loads(urllib.request.urlopen(req).read())

    try:
        for path, body in (("/words/review", {"unit": uid}), ("/words/approve", {"unit": uid}), ("/words/edit", {"unit": uid, "reading": {}}),
                           ("/audio/mark", {"unit": uid, "status": "checked"}), ("/audio/rerecord", {"unit": uid})):
            with pytest.raises(urllib.error.HTTPError) as e:
                post(path, body)
            assert e.value.code == 403, path
        assert post("/words/comment", {"unit": uid, "text": "devy?", "redraft": True})["redo"]["by"] == "Pia"
        assert post("/audio/mark", {"unit": uid, "status": "flagged", "note": "x"})["status"] == "flagged"
    finally:
        srv.shutdown()
        store.reload()


def test_search_caps_each_work_and_searches_within_works_a_question_names(tmp_path, monkeypatch):
    """With hundreds of works: at most 2 results from a work, unless the question names it (title or
    author), when the passages of that work are searched too and may take up to 5 places."""
    from librarian import index, store

    works = {"ET-0001": {"title": "Mālinīvijayottaratantra", "author": ""},
             "ET-0008": {"title": "Īśvarapratyabhijñākārikā with Vṛtti", "author": "Utpaladeva"},
             "ET-0369": {"title": "Merutantra with ṭippani", "author": ""}}
    monkeypatch.setattr(store, "_load", lambda: ({}, {}, {}, works))
    assert index.works_named("How does the Mālinīvijayottara define samāveśa?") == ["ET-0001"]
    assert index.works_named("How does Utpaladeva's vṛtti explain it?") == ["ET-0008"]
    assert index.works_named("What does the tantra say about the commentary?") == []          # generic words

    big = [f"ET-0369/1/{i}/mula" for i in range(1, 30)]
    mal = [f"ET-0001/2/{i}/mula" for i in range(1, 8)]

    class Q:
        def __init__(self, ids): self.ids = ids
        def limit(self, n): return Q(self.ids[:n])
        def where(self, cond, prefilter=True): return Q([i for i in self.ids if i.startswith(cond.split("'")[1])])
        def to_list(self): return [{"id": i} for i in self.ids]

    class T:
        def search(self, *a, **k): return Q(big + mal)

    monkeypatch.setattr(index, "_table", lambda: T())
    monkeypatch.setattr(index, "embed", lambda texts, model=None: [[0.0]])
    monkeypatch.setattr(index, "built_with", lambda: "bge-m3")
    plain = [h["id"].split("/")[0] for h in index.search("samāveśa", k=10)]
    assert plain.count("ET-0369") == 2                                              # capped
    named = [h["id"].split("/")[0] for h in index.search("samāveśa in the Mālinīvijayottara", k=10)]
    assert named.count("ET-0369") == 2 and named.count("ET-0001") == 5             # the work asked about: up to 5
    assert len(index.search("samāveśa", k=10, per_work=None)) == 10 and \
        {h["id"].split("/")[0] for h in index.search("samāveśa", k=10, per_work=None)} == {"ET-0369"}


def test_questions_and_passages_carry_what_their_embedding_model_expects(monkeypatch):
    from librarian import index

    sent = []
    monkeypatch.setattr(index, "embed", lambda texts, model=None: sent.append((model, texts)) or [[0.0]] * len(texts))
    index.embed_query("five acts of the Lord", "qwen3-embedding:4b")
    index.embed_query("five acts of the Lord", "bge-m3")
    index.embed_passages(["pañcakṛtya"], "qwen3-embedding:4b")
    index.embed_passages(["pañcakṛtya"], "embeddinggemma:latest")
    assert sent[0][1][0].startswith("Instruct: ") and sent[0][1][0].endswith("\nQuery: five acts of the Lord")
    assert sent[1][1] == ["five acts of the Lord"]                     # bge-m3: as it is
    assert sent[2][1] == ["pañcakṛtya"]                                # Qwen3: passages as they are
    assert sent[3][1] == ["title: none | text: pañcakṛtya"]


def test_pooled_judgments_score_and_compare_builds(tmp_path, monkeypatch):
    """Passages are judged once (answers / related / not); people's judgments win over AI drafts; any build
    is scored on everything judged so far, and two builds are compared question by question."""
    import pytest

    from librarian import evals, index

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    evals.save([{"id": "Q1", "type": "concept", "question": "five acts", "expected": ["ET-1/1/1/mula"], "status": "draft"},
                {"id": "Q2", "type": "cross", "question": "breath gap", "expected": [], "status": "draft"},
                {"id": "Q3", "type": "absent", "question": "not here", "expected": [], "status": "draft"}])
    results = {(None, "five acts"): ["ET-2/1/1/mula", "ET-1/1/1/mula"], ("build-new", "five acts"): ["ET-1/1/1/mula", "ET-3/1/1/mula"],
               (None, "breath gap"): ["ET-4/1/1/mula", "ET-5/1/1/mula"], ("build-new", "breath gap"): ["ET-5/1/1/mula", "ET-4/1/1/mula"]}
    monkeypatch.setattr(index, "search", lambda q, k=10, build=None, **kw: [{"id": u} for u in results[(build, q)][:k]])

    p = evals.pool([None, "build-new"])
    assert sorted(p["Q1"]) == ["ET-2/1/1/mula", "ET-3/1/1/mula"]            # the key's passage needs no judging
    assert sorted(p["Q2"]) == ["ET-4/1/1/mula", "ET-5/1/1/mula"] and "Q3" not in p
    evals.judge("Q2", "ET-5/1/1/mula", "answers", "Claude", ai=True)
    evals.judge("Q2", "ET-4/1/1/mula", "related", "Anna")
    assert evals.judge("Q2", "ET-4/1/1/mula", "answers", "Claude", ai=True)["by"] == "Anna"   # no AI over a person
    r = evals.judge("Q2", "ET-5/1/1/mula", "answers", "Bala")
    assert r["ai_grade"] == "answers" and not r["ai"]
    evals.judge("Q1", "ET-2/1/1/mula", "not", "Anna")
    with pytest.raises(ValueError):
        evals.judge("Q1", "ET-2/1/1/mula", "maybe", "Anna")
    assert evals.pool([None, "build-new"]) == {"Q1": ["ET-3/1/1/mula"]}       # only what nobody judged

    old, new = evals.score(None), evals.score("build-new")
    assert old["answered"] == 2 and new["answered"] == 2
    assert new["ndcg"] > old["ndcg"]                                          # answers ranked higher
    c = evals.compare([None, "build-new"])
    assert c["wins"]["build-new"] == 2 and c["wins"]["current"] == 0


def test_claude_drafts_judgments_blind_and_people_confirm(tmp_path, monkeypatch, capsys):
    """`librarian judge next` writes blind packets (keys, never passage ids); `import` stores the drafts as AI
    judgments; a person's later judgment replaces them."""
    import json

    from librarian import evals, store
    from librarian.cli import main

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    evals.save([{"id": "Q1", "type": "concept", "question": "five acts", "expected": [], "status": "draft"}])
    monkeypatch.setattr(evals, "pool", lambda builds, k=10: {"Q1": ["ET-1/1/1/mula", "ET-2/1/1/mula"]})
    monkeypatch.setattr(store, "get", lambda uid, context=0: {"id": uid, "work": uid.split("/")[0], "text": "पञ्चकृत्य", "iast": "pañcakṛtya", "layer": "mula"})
    monkeypatch.setattr(store, "work", lambda w: {"title": "A tantra"})
    main(["judge", "next"])
    d = evals.eval_dir() / "judge-todo" / "Q1"
    packet = json.loads((d / "packet.json").read_text(encoding="utf-8"))
    assert packet["question"] == "five acts" and len(packet["passages"]) == 2
    assert "ET-1" not in (d / "packet.json").read_text(encoding="utf-8")          # blind: keys only
    keys = [p["key"] for p in packet["passages"]]
    (d / "result.json").write_text(json.dumps({"judgments": [{"key": keys[0], "grade": "answers", "why": "names them"},
                                                             {"key": keys[1], "grade": "not"}]}), encoding="utf-8")
    main(["judge", "import"])
    j = evals.judgments()["Q1"]
    assert {r["grade"] for r in j.values()} == {"answers", "not"} and all(r["ai"] for r in j.values())
    assert not d.exists() and "2 AI judgment(s) imported" in capsys.readouterr().out


def test_judging_on_the_server_follows_roles(tmp_path, monkeypatch):
    """A proofreader can send an AI draft judgment but not judge or change questions; the pool and the
    comparison are served."""
    import json
    import threading
    import urllib.error
    import urllib.request

    import pytest

    from amocr import members, server
    from amocr.catalog import load_works
    from librarian import evals, index

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    evals.save([{"id": "Q1", "type": "concept", "question": "five acts", "expected": [], "status": "draft"}])
    monkeypatch.setattr(index, "search", lambda q, k=10, build=None, **kw: [{"id": "ET-1/1/1/mula"}])
    monkeypatch.setattr(members, "who", lambda: "Pia")
    monkeypatch.setattr(server.Handler, "hosted", True)
    monkeypatch.setattr(server.Handler, "_gate", lambda self: setattr(self, "_member", ("Pia", "proofreader")) or True)
    server.Handler.works = load_works()
    srv = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/api/librarian/eval"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
        return json.loads(urllib.request.urlopen(req).read())

    try:
        for path, body in (("/judge", {"question": "Q1", "unit": "ET-1/1/1/mula", "grade": "answers"}), ("/Q1", {"status": "approved"})):
            with pytest.raises(urllib.error.HTTPError) as e:
                post(path, body)
            assert e.value.code == 403
        assert post("/judge", {"question": "Q1", "unit": "ET-1/1/1/mula", "grade": "related", "ai": True})["ai"] is True
        c = json.loads(urllib.request.urlopen(base + "/compare?builds=current").read())
        assert c["scores"][0]["build"] == "current" and c["scores"][0]["questions"] == 1
    finally:
        srv.shutdown()


def test_member_notes(tmp_path, monkeypatch):
    """A member's notes are private until they share one; only the writer changes them; never library text;
    a question carries the asker's own notes only when they choose; notes go in the server's backup."""
    import pytest

    pytest.importorskip("lancedb")
    from amocr import backup
    from librarian import etext, notes, store, study

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    src = tmp_path / "sa_test.xml"
    src.write_text('<TEI><text><body><lg xml:id="T_1.1"><l>caitanyam ātmā</l></lg></body></text></TEI>', encoding="utf-8")
    m = etext.ingest(src)
    store.reload()
    uid, wid = f"{m['id']}/1/1/mula", m["id"]
    a = notes.add("anna", "", "Consciousness as the self, cf. IPK 1.1.", unit=uid, quote="caitanyam")
    assert a["work"] == wid and a["quote"] == "caitanyam" and not a["shared"]
    w = notes.add("anna", wid, "Read with Kṣemarāja.")                              # on the whole work
    with pytest.raises(LookupError):
        notes.add("anna", "", "x", unit=f"{wid}/9/9/mula")
    with pytest.raises(ValueError):
        notes.add("anna", wid, "   ")
    assert [n["id"] for n in notes.mine("anna", unit=uid)] == [a["id"]] and len(notes.mine("anna", wid)) == 2
    assert notes.shared(unit=uid, but="ben") == []                                   # private: others see nothing
    notes.update("anna", a["id"], shared=True)
    assert [n["author"] for n in notes.shared(unit=uid, but="ben")] == ["anna"]
    assert notes.shared(unit=uid, but="anna") == []                                   # one's own aren't "shared by others"
    with pytest.raises(LookupError):                                                  # nobody else changes or deletes it
        notes.update("ben", a["id"], text="mine now")
    with pytest.raises(LookupError):
        notes.delete("ben", a["id"])
    assert notes.counts("ben", wid) == {uid: {"mine": 0, "shared": 1}}
    md = notes.as_markdown("anna", wid)
    assert "On «caitanyam»" in md and "On the whole work" in md and "Read with Kṣemarāja." in md
    notes.update("anna", a["id"], shared=False)
    assert notes.shared(unit=uid, but="ben") == []
    r = notes.reading("anna", wid)                                  # the work read with her own notes
    assert [x["id"] for x in r["rows"]] == [uid] and r["rows"][0]["notes"][0]["id"] == a["id"]
    assert [n["id"] for n in r["work_notes"]] == [w["id"]] and notes.reading("ben", wid)["rows"][0]["notes"] == []
    assert notes.reading("ben", wid, only_noted=True)["rows"] == []
    assert "caitanyam ātmā" in notes.as_markdown("anna", wid)       # the export carries the verse itself
    notes.delete("anna", w["id"])
    assert len(notes.mine("anna")) == 1
    q = study.post("user", "What does it mean?", unit=uid, by="anna", notes=[{"text": a["text"], "quote": "caitanyam"}])
    assert q["notes"] == [{"text": a["text"], "quote": "caitanyam"}]
    assert "notes" not in study.post("user", "And this?", unit=uid, by="anna")
    assert "library/notes" in backup._what()
    store.reload()


def test_word_lookup_without_ai(tmp_path, monkeypatch):
    """A word as printed → Monier-Williams headwords: compounds and vowel sandhi split over the dictionary's own
    main entries, case endings and final sandhi undone; sub-entries never count; nothing found says so."""
    from librarian import dictionary as d
    from librarian import lookup

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    lookup._heads.cache_clear()
    monkeypatch.setattr(lookup, "_kosha", lambda: None)        # without vidyut's data: the split alone
    recs = [("cakra", "1", "wheel"), ("ArUQa", "1", "mounted"), ("Siva", "1", "auspicious"), ("Sakti", "1", "power"),
            ("samAveSa", "1", "entering"), ("brahman", "1", "the absolute"), ("tattvatas", "1", "in truth"),
            ("cakrA", "2A", "a sub-entry only"), ("cit", "1", "consciousness"), ("Ananda", "1", "bliss")]
    d.build("".join(f"<L>{i}<pc>1,1<k1>{k}<k2>{k}<e>{lv}\n{g}\n<LEND>\n" for i, (k, lv, g) in enumerate(recs, 1)))
    heads = lambda w, i=0: [p["head"] for p in lookup.analyse(w)["readings"][i]["parts"]]
    assert heads("cakrārūḍham") == ["cakra", "ārūḍha"]               # ā = a + ā at the join; -m taken off
    assert heads("शिवशक्तिसमावेशः") == ["śiva", "śakti", "samāveśa"]  # Devanagari, final visarga
    assert heads("cidānandaḥ") == ["cit", "ānanda"]                   # cid- is cit
    assert heads("tattvato") == ["tattvatas"]                         # -o for -aḥ before a voiced sound
    assert heads("brahmaśivaḥ") == ["brahman", "śiva"]                # brahma- is brahman
    assert all(p["entries"] for r in lookup.analyse("cakrārūḍham")["readings"] for p in r["parts"])
    assert lookup.analyse("xyzq")["readings"] == [] and lookup.analyse("xyzq")["how"] == "not found"
    lookup._heads.cache_clear()


def test_word_lookup_grammar_and_apte(tmp_path, monkeypatch):
    """Apte's nominative headwords reduce to stems and its senses come numbered; a form's grammar keeps only
    the genders MW gives the headword; pronouns come from the table."""
    from librarian import apte, lookup

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    assert (apte.stem("DarmaH"), apte.stem("jYAnam"), apte.stem("karman")) == ("Darma", "jYAna", "karman")
    apte.build("<L>1<pc>0518-b<k1>jYAnam<k2>jYAnam\n{#jYAnam#}¦ [{#jYA-BAve lyuw#}] {@1@} Knowing. {@--2@} "
               "Knowledge; {#buddhirjYAnena SuDyati#} Ms. 5. 109. {@--3@} {vI.v}Consciousness.\n<LEND>\n")
    (e,) = apte.lookup("jYAna")
    assert e["page"] == "0518-b" and e["senses"][:2] == ["Knowing.", 'Knowledge; <i lang="sa-Latn">buddhirjñānena śudhyati</i> Ms. 5. 109.']
    assert e["senses"][2] == "Consciousness." and "jñā-bhāve" in e["summary"]
    mw = [{"html": '<i lang="sa-Latn">jñāna</i> — n. knowing'}]
    assert lookup._by_gender(["accusative singular masculine", "nominative singular neuter"], mw) == ["nominative singular neuter"]
    fem = [{"html": '<i lang="sa-Latn">parā</i> — (for 2. See col. 2) f. of para'}]
    assert lookup._by_gender(["genitive singular masculine", "genitive singular feminine"], fem) == ["genitive singular feminine"]
    assert lookup.PRONOUNS["mayA"] == ["mad"] and set(lookup.PRONOUNS["te"]) == {"tvad", "tad"}


def test_word_lookup_shows_the_entry_that_fits(tmp_path, monkeypatch):
    """eva printed as is is the particle (ind.): it shows Apte's and MW's indeclinable entries first, not the
    Vedic adjective eva 'going'; ca shows no Apte entry rather than Apte's adjective ca 'seedless'; an
    indeclinable keeps its spelling in Apte (evaM is not eva); an editor's correction shows corrected."""
    from librarian import apte, lookup
    from librarian import dictionary as d

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    lookup._heads.cache_clear()
    monkeypatch.setattr(lookup, "_kosha", lambda: None)
    d.build("<L>1<pc>232,2<k1>eva<k2>eva<h>1<e>1\n<s>eva/</s> ¦ <lex>ind.</lex> so, just so, only\n<LEND>\n"
            "<L>2<pc>232,2<k1>eva<k2>eva<h>2<e>1\n<s>e/va</s> ¦ <lex>mfn.</lex> going, moving\n<LEND>\n"
            "<L>3<pc>380,1<k1>ca<k2>ca<h>2<e>1\n<s>ca</s> ¦ <lex>ind.</lex> and, both, also\n<LEND>\n")
    apte.build("<L>1<pc>0357-a<k1>eva<k2>eva\n{#eva#}¦ {%<ab>a.</ab>%} <ab>Ved.</ab> {@1@} Going, moving. {@--2@} Speedy. "
               "{#--vaH#} A course, way.\n<LEND>\n"
               "<L>2<pc>0357-a<k1>eva<k2>eva\n{#eva#}¦ {%<ab>ind.</ab>%} This particle is used to {{strenghten->strengthen||x}} "
               "the idea.\n<LEND>\n"
               "<L>3<pc>0357-b<k1>evaM<k2>evaM\n{#evaM#}¦ {%<ab>ind.</ab>%} {@1@} Thus, so.\n<LEND>\n"
               "<L>4<pc>0373-a<k1>ca<k2>ca\n{#ca#}¦ {%<ab>a.</ab>%} {@1@} Seedless.\n<LEND>\n")
    (p,) = lookup.analyse("eva")["readings"][0]["parts"]
    assert p["grammar"] == ["indeclinable"]
    assert [e["class"] for e in p["apte"]] == ["ind."] and [e["class"] for e in p["apte_other"]] == ["a."]
    assert p["apte"][0]["senses"] == ["This particle is used to strengthen the idea."]
    assert "ind." in p["entries"][0]["html"]                       # MW's particle first too
    assert apte.lookup("eva", limit=1)[0]["senses"] != [] and [e["head"] for e in apte.lookup("evaM")] == ["evaṃ"]
    adj = apte.lookup("eva", limit=1)[0]
    assert adj["senses"] == ["Going, moving.", "Speedy."]          # Apte's sub-entry --vaH is not a sense of eva
    ca = next(x for x in lookup.analyse("caiva")["readings"][0]["parts"] if x["head"] == "ca")
    assert ca["grammar"] == ["indeclinable"] and ca["apte"] == [] and [e["class"] for e in ca["apte_other"]] == ["a."]
    lookup._heads.cache_clear()


def test_word_lookup_phrase_and_cvi(tmp_path, monkeypatch):
    """A selected phrase is looked up word by word in brief (daṇḍas and numbers aside), each part with the
    dictionary's first senses; a cvi compound (antarmukhī-bhāva) reads as its stem before √bhū/√kṛ."""
    from librarian import apte, lookup
    from librarian import dictionary as d

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    lookup._heads.cache_clear()
    monkeypatch.setattr(lookup, "_kosha", lambda: None)
    d.build("<L>1<pc>44,1<k1>antarmuKa<k2>antar—muKa<e>3\n<s>antar—muKa</s> ¦ <lex>mfn.</lex> going into the mouth\n<LEND>\n"
            "<L>2<pc>44,1<k1>antarmuKa<k2>antar—muKa<e>3A\n¦ turned inwards, Mcar.\n<LEND>\n"
            "<L>3<pc>754,1<k1>BAva<k2>BAva<e>1\n<s>BAva</s> ¦ <lex>m.</lex> becoming, being\n<LEND>\n"
            "<L>4<pc>380,1<k1>ca<k2>ca<h>2<e>1\n<s>ca</s> ¦ <lex>ind.</lex> and, both\n<LEND>\n")
    apte.build("")
    heads = [p["head"] for p in lookup.analyse("अन्तर्मुखीभावेन")["readings"][0]["parts"]]
    assert heads == ["antarmukha", "bhāva"]
    first = lookup.analyse("antarmukhībhāvena")["readings"][0]["parts"][0]
    assert "cvi" in first["note"]
    r = lookup.phrase("antarmukhībhāvena ca | 12 ||", reading={"words": [{"surface": "ca", "gloss": "and"}]})
    assert [w["word"] for w in r["words"]] == ["antarmukhībhāvena", "ca"]
    assert r["words"][0]["label"] == "antarmukha + bhāva"
    assert r["words"][0]["parts"][0]["gloss"] == "going into the mouth; turned inwards, Mcar."    # MW's order, both senses
    assert r["words"][1]["grammar"] == "indeclinable" and r["words"][1]["reading"]["gloss"] == "and"
    lookup._heads.cache_clear()


def test_keep_claudes_answer_as_a_note(tmp_path, monkeypatch):
    """Save to my notes copies the answer from the asker's own study thread (never text the client sends),
    onto the passage asked about, marked as Claude's with the question; saving twice gives one note; another
    member can't keep it; an edit marks it edited."""
    import pytest

    pytest.importorskip("lancedb")
    from librarian import etext, notes, store, study

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    src = tmp_path / "sa_test.xml"
    src.write_text('<TEI><text><body><lg xml:id="T_1.1"><l>balalābhe viśvam ātmasātkaroti</l></lg></body></text></TEI>', encoding="utf-8")
    m = etext.ingest(src)
    store.reload()
    uid = f"{m['id']}/1/1/mula"
    q = study.post("user", "Read this word by word", unit=uid, by="anna", quote="balalābhe viśvam")
    a = study.post("claude", "bala-lābhe: **on gaining strength** …", reply_to=q["id"], cites=[uid])
    n = notes.from_answer("anna", a["id"], "anna")
    assert n["unit"] == uid and n["source"] == "claude" and n["text"].startswith("bala-lābhe")
    assert n["question"] == "Read this word by word" and n["quote"] == "balalābhe viśvam" and not n["shared"]
    assert notes.from_answer("anna", a["id"], "anna")["id"] == n["id"] and len(notes.mine("anna")) == 1
    with pytest.raises(LookupError):
        notes.from_answer("ben", a["id"], "ben")                    # not in ben's thread
    with pytest.raises(LookupError):
        notes.from_answer("anna", q["id"], "anna")                  # a question, not an answer
    assert notes.update("anna", n["id"], text="my own words")["edited"] is True
    assert "Claude's reading" in notes.as_markdown("anna")
    store.reload()


def test_byt5_segmenter_in_the_lookup(tmp_path, monkeypatch):
    """ByT5-Sanskrit's tokens (given here: CI has no torch) are put back on the printed words despite sandhi
    (kṣity-ādi, aparāyāś ca, ca + eva, śakrajāla + vat), mapped to dictionary headwords (a gerundive keeps its
    own entry, with its root noted), and read first; without the model the lookup reads as before."""
    from librarian import apte, lookup, segmenter
    from librarian import dictionary as d

    assert segmenter.english("SNNeGd") == "nominative singular neuter (gerundive)"
    assert segmenter.english("SPr3InPv") == "present passive 3rd person singular" and segmenter.english("Cp") == "compound member"
    toks = [("kṣiti", "kṣiti", "Cp"), ("ādi", "ādi", "Cp"), ("antam", "anta", "SANe"), ("aparāyāḥ", "apara", "SGF"),
            ("ca", "ca", ""), ("eva", "eva", ""), ("śakra", "śakra", "Cp"), ("jāla", "jāla", "Cp"), ("vat", "vat", "")]
    words = ["kṣityādyantaṃ", "aparāyāś", "caiva", "śakrajālavat"]
    g = segmenter.align(words, toks)
    assert [[t[0] for t in x] for x in g] == [["kṣiti", "ādi", "antam"], ["aparāyāḥ"], ["ca", "eva"], ["śakra", "jāla", "vat"]]
    assert segmenter.align(["kṣityādyantaṃ", "viśvam"], toks[:3]) is None          # tokens missing: no reading

    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    lookup._heads.cache_clear()
    monkeypatch.setattr(lookup, "_kosha", lambda: None)
    d.build("<L>1<pc>1,1<k1>vijYeya<k2>vijYeya<e>1\n<s>vijYeya</s> ¦ <lex>mfn.</lex> to be known\n<LEND>\n"
            "<L>2<pc>1,1<k1>jYA<k2>jYA<e>1\n<s>jYA</s> ¦ <ab>cl.</ab> 9. to know\n<LEND>\n"
            "<L>3<pc>1,1<k1>devI<k2>devI<e>1\n<s>devI</s> ¦ <lex>f.</lex> a goddess\n<LEND>\n")
    apte.build("")
    monkeypatch.setattr(segmenter, "available", lambda: True)
    monkeypatch.setattr(segmenter, "analyse_text", lambda text: [("devi", "devī", "SVF"), ("vijñeyam", "vijñā", "SNNeGd")])
    r = lookup.phrase("devi vijñeyaṃ")
    assert r["model"] and [w["how"] for w in r["words"]] == ["model", "model"]
    v = lookup.analyse("vijñeyaṃ", [("vijñeyam", "vijñā", "SNNeGd")])["readings"][0]
    assert v["how"] == "model" and v["parts"][0]["head"] == "vijñeya" and v["parts"][0]["note"] == "from √jñā"
    assert v["parts"][0]["grammar"] == ["nominative singular neuter (gerundive)"]
    monkeypatch.setattr(segmenter, "available", lambda: False)
    monkeypatch.setattr(segmenter, "analyse_text", lambda text: None)
    assert lookup.phrase("devi")["model"] is False                                   # without it: as before
    lookup._heads.cache_clear()
