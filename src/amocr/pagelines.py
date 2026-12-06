"""Line positions a person has confirmed on a page image: where each written line is, top to bottom.

A manuscript's lines are found by a machine (the ink profile, or the book's own line model, amocr.htr),
and a person checks them in Proofread (Lines): accepts them, or moves, adds, deletes, splits or joins
boxes. Confirmed lines are what the box beside the text follows, what transcriptions are paired with to
train the reading model, and what the book's line model is trained on.

Stored in data/works/<book>/pages/NNNN/lines.json as {"lines": [[x0, y0, x1, y1], ...], "by", "at"},
in the page image's pixels; every earlier version is kept in lines-history.jsonl beside it.

A line written (or photographed) at a slant has a fifth number, [x0, y0, x1, y1, dy]: its box runs from
y0..y1 at its left end to y0+dy..y1+dy at its right end (dy > 0: the right end is lower), so the box is
a parallelogram that follows the line. Without it (or with 0) the box is level.

Lines proposed by Claude (counted on the image, placed by machine) wait in lines-proposed.json beside
it, in the same form with "by" and "note": Lines opens with them until a person confirms. Proposed
lines are never used as confirmed ones (training, pairing), since nobody has checked them.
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


def slant(b) -> int:
    """How far a box's right end sits below its left end (0 for a level box)."""
    return int(b[4]) if len(b) > 4 else 0


def enclosing(b) -> list[int]:
    """The level box around a (possibly slanted) line box."""
    d = slant(b)
    return [b[0], b[1] + min(0, d), b[2], b[3] + max(0, d)]


def middle(b) -> float:
    """The height of a box's middle, halfway along it (what orders lines top to bottom)."""
    return (b[1] + b[3]) / 2 + slant(b) / 2


def clean(lines) -> list[list[int]]:
    """Boxes as four whole numbers each (five for a slanted line), with width and height, top to bottom;
    anything else refused. A slant of 0 is left out."""
    if not isinstance(lines, list) or len(lines) > MAX_LINES:
        raise ValueError(f"lines must be a list of at most {MAX_LINES} boxes")
    out = []
    for b in lines:
        if not (isinstance(b, (list, tuple)) and len(b) in (4, 5) and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in b)):
            raise ValueError("each line is [x0, y0, x1, y1] or, slanted, [x0, y0, x1, y1, dy]")
        x0, y0, x1, y1 = (int(round(v)) for v in b[:4])
        dy = int(round(b[4])) if len(b) == 5 else 0
        if x1 - x0 < 4 or y1 - y0 < 4 or min(x0, y0, y0 + dy) < 0:
            raise ValueError(f"line {b} has no width or height")
        if abs(dy) > x1 - x0:
            raise ValueError(f"line {b} slants more than 45°")
        out.append([x0, y0, x1, y1] + ([dy] if dy else []))
    return sorted(out, key=middle)


def save(work: Work, page: int, lines, who: str | None) -> dict:
    rec = {"lines": clean(lines), "by": who or "unknown", "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    p = path(work, page)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():                                   # the earlier version, kept
        with (p.parent / "lines-history.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(p.read_text(encoding="utf-8").replace("\n", " ").strip() + "\n")
    p.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    return rec


def proposed_path(work: Work, page: int) -> Path:
    return work.page_dir(page) / "lines-proposed.json"


def load_proposed(work: Work, page: int) -> dict | None:
    p = proposed_path(work, page)
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, json.JSONDecodeError):
        return None


def save_proposed(work: Work, page: int, lines, who: str, note: str = "") -> dict:
    """Lines proposed for a person to check (replacing any earlier proposal); never confirmed ones."""
    rec = {"lines": clean(lines), "by": who, "note": note, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    p = proposed_path(work, page)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
    return rec


def pages_with_lines(work: Work) -> list[int]:
    d = work.workdir / "pages"
    return sorted(int(f.parent.name) for f in d.glob("[0-9][0-9][0-9][0-9]/lines.json")) if d.exists() else []
