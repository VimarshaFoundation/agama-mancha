"""A line's type (verse, commentary …) is guessed from the text; a person can set it in Proofread."""

import json
import socket
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from amocr import assemble, history, server
from amocr.catalog import Work

# Invented lines: the second is a quoted half-verse, which ends in a quotation mark and not a daṇḍa.
LINES = ["अथ त्रयोदशोऽधिकारः", "“रामः वनं गच्छति सीता अपि गच्छति”", "यहाँ से वन यात्रा का वर्णन किया जा रहा है ।",
         "चन्द्रः प्रकाशते रात्रौ सूर्यः दिवा ॥ १ ॥", "यह कथा सब को ज्ञात है ॥ १ ॥"]
QUOTE = {"n": 2, "type": "verse", "text": LINES[1]}


@pytest.fixture
def work(tmp_path, monkeypatch):
    monkeypatch.setenv("AMOCR_DATA", str(tmp_path))
    w = Work(id="B-test00000a", title="t", languages=["san", "hin"], sha256="0" * 64)
    w.gt_dir.mkdir(parents=True)
    return w


def test_a_set_type_comes_before_the_guess(work):
    text = "\n".join(LINES)
    st = assemble.page_structure(work, 1, text)
    assert st["lines"][1] == {"type": "commentary"} and st["types"] == []
    st = assemble.page_structure(work, 1, text, [QUOTE])
    assert st["lines"][1] == {"type": "verse", "set": True} and st["types"] == [QUOTE]
    assert "set" not in st["lines"][2]


def test_a_set_type_stays_with_its_line():
    place = assemble.place_types
    assert place(["new", *LINES], [QUOTE]) == [QUOTE | {"n": 3}]                     # a line added above
    fixed = LINES[1].replace("सीता", "सीतः")
    assert place([LINES[0], fixed, *LINES[2:]], [QUOTE]) == [QUOTE | {"text": fixed}]  # the line corrected
    assert place([LINES[0], *LINES[2:]], [QUOTE]) == []                              # the line deleted
    twice = ["क ख", "ग", "क ख"]                                                      # the same line printed twice
    assert [x["n"] for x in place(twice, [{"n": 3, "type": "verse", "text": "क ख"}])] == [3]
    both = [{"n": n, "type": "verse", "text": "क ख"} for n in (1, 3)]
    assert place(twice, both) == both
    for bad in ("x", [{"n": 1, "type": "poem", "text": "a"}], [{"n": "1", "type": "verse", "text": "a"}], [{"type": "verse"}]):
        with pytest.raises(ValueError):
            assemble.check_types(bad)


def test_units_use_the_set_types(work):
    (work.workdir / "inventory.jsonl").write_text('{"page": 1}\n')
    (work.gt_dir / "p0001.txt").write_text("\n".join(LINES) + "\n", encoding="utf-8")
    units = lambda: {u["layer"]: u for u in map(json.loads, open(f"{assemble.assemble(work)['path']}/units.jsonl", encoding="utf-8"))}
    u = units()
    assert LINES[1] in u["commentary"]["text"] and u["mula"]["types"] == "guessed"
    (work.gt_dir / "p0001.meta.json").write_text(json.dumps({"line_types": [QUOTE]}), encoding="utf-8")
    u = units()
    assert LINES[1] in u["mula"]["text"] and LINES[1] not in u["commentary"]["text"]
    assert u["mula"]["types"] == "guessed"                                           # only one of its two lines was set
    (work.gt_dir / "p0001.meta.json").write_text(json.dumps({"line_types": [QUOTE, {"n": 4, "type": "verse", "text": LINES[3]}]}), encoding="utf-8")
    assert units()["mula"]["types"] == "set"


def test_saved_with_the_page(work, monkeypatch):
    monkeypatch.setenv("AMOCR_OPERATOR", "Anna")
    monkeypatch.setattr(server.members, "who", lambda: "Anna")
    monkeypatch.setattr(server.Handler, "hosted", False)
    monkeypatch.setattr(server.Handler, "works", {work.id: work}, raising=False)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/{work.id}/{path}", json.dumps(body).encode() if body else None,
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    meta = lambda: json.loads((work.gt_dir / "p0001.meta.json").read_text(encoding="utf-8"))
    try:
        text = "\n".join(LINES)
        call("1/groundtruth", {"text": text, "status": "draft", "types": [QUOTE]})
        assert meta()["line_types"] == [QUOTE] and call("1")["types"] == [QUOTE]
        assert history.load(work, 1)[-1]["line_types"] == [QUOTE]
        assert call("structure", {"page": 1, "text": text})["lines"][1]["type"] == "verse"            # the saved ones
        assert call("structure", {"page": 1, "text": text, "types": []})["lines"][1]["type"] == "commentary"
        call("1/groundtruth", {"text": "नया\n" + text, "status": "draft"})                            # an older viewer
        assert meta()["line_types"] == [QUOTE | {"n": 3}]
        with pytest.raises(urllib.error.HTTPError):
            call("1/groundtruth", {"text": text, "status": "draft", "types": [{"n": 1, "type": "poem", "text": "x"}]})
        assert meta()["line_types"] == [QUOTE | {"n": 3}]                                             # refused: nothing changed
        call("1/groundtruth", {"text": text, "status": "draft", "types": []})
        assert "line_types" not in meta()
    finally:
        httpd.shutdown()
