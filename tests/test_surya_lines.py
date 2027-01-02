"""Surya's blocks as printed lines: tables keep their columns, and a tilted scan doesn't cut or swap lines."""

from amocr.engines import surya


def line(y, *words, slope=0.0, h=20):
    """A Tesseract line of (x, text) words, on a page whose lines climb by slope."""
    ws = [{"text": t, "bbox": [x, round(y + slope * x), x + 10 * len(t), round(y + slope * x) + h]} for x, t in words]
    return {"text": " ".join(t for _, t in words), "bbox": surya._union([w["bbox"] for w in ws]), "words": ws}


def texts(out):
    return [x["text"] for x in out]


TABLE = ("<table><tr><td>रामः</td><td><i>Ramah</i></td><td>: the prince of that city</td></tr>"
         "<tr><td>वनं</td><td><i>vanam</i></td><td>: forest</td></tr></table>")


def test_a_table_keeps_its_columns():
    assert surya.table_rows(TABLE) == [["रामः", "Ramah", ": the prince of that city"], ["वनं", "vanam", ": forest"]]
    assert surya.table_rows("<p>Words</p><table><tr><td>a</td><td></td></tr></table>") == [["Words", ""], ["a", ""]]
    # Tesseract reads the columns as lines of their own; the first meaning runs on to a second printed line.
    for slope in (0.0, -0.06):
        L = lambda y, *w: line(y, *w, slope=slope)
        tess = [L(100, (40, "रमः"), (150, "Ramah")), L(160, (40, "वनं"), (150, "vanam")),
                L(100, (400, "the"), (440, "prince")), L(130, (400, "of"), (430, "that"), (480, "city")), L(160, (400, "forest"))]
        out = surya.place_block(TABLE, [0, 40, 600, 200], tess, slope)
        assert texts(out) == ["रामः Ramah : the prince", "of that city", "वनं vanam : forest"]
        assert out[1]["bbox"] == tess[3]["bbox"] and out[2]["bbox"][0] == 40 and out[2]["bbox"][2] == 460


def test_no_cell_is_lost():
    want = sorted(" ".join(c for r in surya.table_rows(TABLE) for c in r).split())
    words = lambda out: sorted(" ".join(texts(out)).split())
    out = surya.place_block(TABLE, [0, 0, 600, 100], [])                     # Tesseract read nothing
    assert texts(out) == ["रामः Ramah : the prince of that city", "वनं vanam : forest"]
    assert [x["box"] for x in out] == ["estimated", "estimated"]
    assert words(surya.place_block(TABLE, [0, 0, 600, 200], [line(100, (40, "रामः"))])) == want
    assert words(surya.place_block(TABLE, [0, 0, 600, 200], [line(100, (150, "Ramah")), line(160, (400, "forest"))])) == want
    assert surya.place_block("<table><tr><td></td></tr></table>", [0, 0, 9, 9], []) == []


def test_a_tilted_line_cut_in_two_is_one_line():
    s = -0.06                                                                # the right half is printed higher
    left = [line(200, (0, "one"), (50, "two"), (100, "three"), (170, "four"), slope=s), line(230, (0, "nine"), (60, "ten"), (110, "eleven"), slope=s)]
    right = [line(200, (420, "five"), (480, "six"), (530, "seven"), slope=s), line(230, (420, "twelve"), (500, "more"), slope=s)]
    assert right[1]["bbox"][1] < left[1]["bbox"][1] and abs(surya.tilt(left + right) - s) < 0.01
    speck = {"text": ">", "bbox": [300, 260, 308, 268], "words": [{"text": ">", "bbox": [300, 260, 308, 268]}]}
    out = surya.place_block("<p>one two three four five six seven nine ten eleven twelve more</p>", [0, 150, 700, 260],
                            right + left + [speck], surya.tilt(left + right))
    assert texts(out) == ["one two three four five six seven", "nine ten eleven twelve more"]
    assert out[0]["bbox"][0] == 0 and out[0]["bbox"][2] == 580


def test_lines_go_to_their_own_block():
    edge = {"text": "id", "bbox": [0, 0, 1000, 1600], "words": [{"text": "id", "bbox": [0, 0, 1000, 1600]}]}    # a dark scan edge
    first, second = line(100, (0, "alpha"), (60, "beta")), line(130, (0, "gamma"), (60, "delta"))
    got = surya.share_out([([0, 90, 200, 160], "alpha beta"), ([0, 110, 200, 1000], "gamma delta")], [edge, first, second])
    assert [texts(g) for g in got] == [["alpha beta"], ["gamma delta"]]      # the second lies inside both boxes
    head = line(10, (0, "198"), (300, "title"))                              # one Tesseract line across two blocks
    assert [texts(g) for g in surya.share_out([([0, 0, 100, 40], "198"), ([250, 0, 500, 40], "title")], [head])] == [["198"], ["title"]]


def test_a_danda_is_not_a_line_by_itself():
    tess = [line(100, (0, "राम"), (60, "गच्छति"), (140, "१")), line(130, (0, "x")), line(160, (0, "वनं"), (60, "याति"))]   # x: noise
    out = surya.place_block("<p>राम गच्छति ॥ १ ॥ वनं याति</p>", [0, 90, 300, 190], tess)
    assert "॥" not in texts(out) and " ".join(texts(out)) == "राम गच्छति ॥ १ ॥ वनं याति"
