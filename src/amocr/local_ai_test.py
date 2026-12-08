"""The Local AI's test: instructions a proofreader gives, each with the exact edit expected. A model goes on
the Local AI's list (fixer.PREFERRED) only after it makes every edit exactly and touches nothing else:
`amocr local-ai test --model <name>` (docs/engines.md, "Local AI").

The cases cover what proofreaders ask for (a footnote marker, quotes, a line to delete, a word, an
instruction in Hindi, daṇḍas, a Devanagari verse number, a line cut short, two lines at once) and the
traps that matter most here: a printed misprint and an anusvara to leave alone, and "fix it", which is
too vague to act on, so nothing should change. The lines are made up for the test, from no book.
"""

from __future__ import annotations

import time


def _lines(*texts: str) -> list[dict]:
    return [{"n": i + 1, "text": t} for i, t in enumerate(texts)]


# (name, lines, instruction, expected {line: new text, or None to delete}; None: see SPLIT)
CASES = [
    ("marker", _lines("योगी२ समाधिमाप्नोति ।", "तस्य सिद्धिर्भवेद् ध्रुवम् ॥ १२ ॥"),
     "the footnote marker after योगी is ३, not २", {1: "योगी३ समाधिमाप्नोति ।"}),
    ("quotes", _lines("\"शिवः सर्वगतः\" इति श्रुतिः ।", "अतः सर्वं शिवात्मकम् ॥"),
     "remove the quotes", {1: "शिवः सर्वगतः इति श्रुतिः ।"}),
    ("delete a line", _lines("प्रथमोऽधिकारः १७", "xx~~ smudge", "देवदेव महादेव"),
     "delete line 2, it's a smudge not text", {2: None}),
    ("a word", _lines("षण्माससभ्यसेद् योगी", "ततः सिद्धिमवाप्नुयात् ।"),
     "षण्माससभ्यसेद् should be षण्मासमभ्यसेद्", {1: "षण्मासमभ्यसेद् योगी"}),
    ("keep a misprint", _lines("उसो तरह कीड से भी", "वह आगे बढ़ता है ।"),
     "change कीड to कीट; leave everything else exactly as it is", {1: "उसो तरह कीट से भी"}),
    ("Hindi instruction", _lines("इसी प्रकार साधक आगे बढ़ता हे ।", "यही इसका फल है ।"),
     "पहली पंक्ति में 'हे' को 'है' कर दीजिए", {1: "इसी प्रकार साधक आगे बढ़ता है ।"}),
    ("dandas", _lines("नमः शिवाय ||", "नमः शिवायै |"),
     "replace the vertical bars with proper dandas", {1: "नमः शिवाय ॥", 2: "नमः शिवायै ।"}),
    ("verse number", _lines("एवं ज्ञात्वा विमुच्यते ॥ 39 ॥"),
     "the verse number should be in Devanagari digits", {1: "एवं ज्ञात्वा विमुच्यते ॥ ३९ ॥"}),
    ("cut a line short", _lines("अथ वक्ष्ये परं गुह्यं सर्वसिद्धिप्रदायकम् ।"),
     "insert a hyphen break: the line should end at परं with nothing after it", None),
    ("too vague", _lines("तत्त्वं वेत्ति स योगवित् ।"), "fix it", {}),
    ("two lines", _lines("श्रीदेव्युवाच ।", "भगवन् देवदेवेश", "श्रीभैरव उवाच ।"),
     "add ॥ at the end of lines 1 and 3 instead of ।", {1: "श्रीदेव्युवाच ॥", 3: "श्रीभैरव उवाच ॥"}),
    ("keep an anusvara", _lines("संबध्यते च सर्वत्र", "तेन सम्बन्ध इष्यते"),
     "line 1 is printed with ं, keep it; change only सम्बन्ध in line 2 to संबन्ध", {2: "तेन संबन्ध इष्यते"}),
]


def score(expected: dict | None, out: dict) -> bool:
    """Exactly the expected edits, nothing else (spaces at the ends of a line aside)."""
    got: dict[int, str | None] = {}
    for e in out.get("edits") or []:
        try:
            got[int(e["line"])] = None if e.get("delete") else str(e.get("to", "")).strip()
        except (KeyError, TypeError, ValueError):
            return False
    if expected is None:                      # cut short: only line 1 changes, and it ends with परं
        return set(got) <= {1} and (got.get(1) or "").rstrip().endswith("परं")
    return got == {k: (v.strip() if v is not None else None) for k, v in expected.items()}


def run(model: str, edit=None, log=print) -> dict:
    """Every case through the Local AI's own prompt (fixer.edit) with this model: what it did, and how fast."""
    from . import fixer

    edit = edit or fixer.edit
    edit({"lines": _lines("नमः"), "instruction": "change nothing"}, model)      # load the model before timing
    rows = []
    for name, lines, instruction, expected in CASES:
        t0 = time.time()
        try:
            out = edit({"lines": lines, "instruction": instruction}, model)
        except Exception as e:  # noqa: BLE001 - a failure is a failed case, shown
            out = {"edits": [], "note": f"error: {e}"}
        secs = round(time.time() - t0, 1)
        ok = score(expected, out)
        rows.append({"case": name, "ok": ok, "seconds": secs, "edits": out.get("edits") or [], "note": out.get("note", "")})
        log(f"  {'ok ' if ok else 'BAD'} {name:18} {secs:5.1f} s" + ("" if ok else f"  got {out.get('edits')} {out.get('note', '')}"[:200]))
    times = sorted(r["seconds"] for r in rows)
    return {"model": model, "exact": sum(r["ok"] for r in rows), "cases": len(rows),
            "median_seconds": times[len(times) // 2], "rows": rows}
