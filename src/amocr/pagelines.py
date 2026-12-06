"""Line positions a person has confirmed on a page image: where each written line is, top to bottom.

A manuscript's lines are found by a machine (the ink profile, or the book's own line model, amocr.htr),
and a person checks them in Proofread (Lines): accepts them, or moves, adds, deletes, splits or joins
boxes. Confirmed lines are what the box beside the text follows, what transcriptions are paired with to
train the reading model, and what the book's line model is trained on.

Stored in data/works/<book>/pages/NNNN/lines.json as {"lines": [[x0, y0, x1, y1], ...], "by", "at"},
in the page image's pixels; every earlier version is kept in lines-history.jsonl beside it.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .catalog import Work

MAX_LINES = 200


def path(work: Work, page: int) -> Path:
    return work.page_dir(page) / "lines.json"


def load(work: Work, page: int) -> dict | None:
    p = path(work, page)
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, json.JSONDecodeError):
        return None


def confirmed(work: Work, page: int) -> list[list[int]] | None:
    d = load(work, page)
    return [list(b) for b in d["lines"]] if d and d.get("lines") else None


def clean(lines) -> list[list[int]]:
    """Boxes as four whole numbers each, with width and height, top to bottom; anything else refused."""
    if not isinstance(lines, list) or len(lines) > MAX_LINES:
        raise ValueError(f"lines must be a list of at most {MAX_LINES} boxes")
    out = []
    for b in lines:
        if not (isinstance(b, (list, tuple)) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b)):
            raise ValueError("each line is [x0, y0, x1, y1]")
        x0, y0, x1, y1 = (int(round(v)) for v in b)
        if x1 - x0 < 4 or y1 - y0 < 4 or min(x0, y0) < 0:
            raise ValueError(f"line {b} has no width or height")
        out.append([x0, y0, x1, y1])
    return sorted(out, key=lambda b: (b[1] + b[3]) / 2)


def save(work: Work, page: int, lines, who: str | None) -> dict:
    rec = {"lines": clean(lines), "by": who or "unknown", "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    p = path(work, page)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():                                   # the earlier version, kept
        with (p.parent / "lines-history.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(p.read_text(encoding="utf-8").replace("\n", " ").strip() + "\n")
    p.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    return rec


def pages_with_lines(work: Work) -> list[int]:
    d = work.workdir / "pages"
    return sorted(int(f.parent.name) for f in d.glob("[0-9][0-9][0-9][0-9]/lines.json")) if d.exists() else []
