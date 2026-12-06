"""A book's correction log: every change to every line, oldest first, with who made it and how.

Nothing is stored for it: it is worked out from each page's history (groundtruth/pNNNN.history.jsonl,
every save kept), comparing each version with the one before; a page's first version is compared with
the machine reading it started from (or with nothing, for a page transcribed from scratch). So it can't
drift from the texts, and its counts are the texts' counts.

Each change says how it was made, which is its evidence:
  save         typed in Proofread (against the scan) by the person who saved
  suggestions  a rule's fix ("ी for ो …"), accepted by the person, with the rule when recorded
  chat         a fix proposed in the chat (by Claude or the local AI), applied by the person
  status       no change of text: the page was marked proofread or validated (by someone else than
               the one who saved it, on the ladder)
Members see it (Pages → Corrections) and can download it (CSV or JSON). It is derived from the texts,
so like them it stays on the server and in the book's material folder, never in git.
"""

from __future__ import annotations

import csv
import difflib
import io
import json
from functools import lru_cache
from pathlib import Path

from .catalog import Work

HOW = {"save": "typed in Proofread", "suggestions": "rule fix accepted", "chat": "chat fix applied",
       "before history": "text from before history began", "status": "status changed"}
FIELDS = ("page", "v", "n", "kind", "before", "after", "at", "by", "how", "rule", "proposed_by", "status", "against")


def _nonblank(text: str) -> list[str]:
    return [ln for ln in text.split("\n") if ln.strip()]


def _segments(a: str, b: str) -> list[list[str]]:
    """Letter-level differences between two lines: [["=", same], ["-", removed], ["+", added], ...]."""
    out: list[list[str]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            out.append(["=", a[i1:i2]])
        else:
            if i2 > i1:
                out.append(["-", a[i1:i2]])
            if j2 > j1:
                out.append(["+", b[j1:j2]])
    return out


def _line_changes(old: str, new: str) -> list[dict]:
    """The lines that differ (numbered as the viewer numbers them: the nth line with text)."""
    a, b = _nonblank(old), _nonblank(new)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        k = 0
        while i1 + k < i2 or j1 + k < j2:              # pair replaced lines one to one; the rest added or removed
            x = a[i1 + k] if i1 + k < i2 else None
            y = b[j1 + k] if j1 + k < j2 else None
            if x is not None and y is not None:
                kind = "spacing" if x.split() == y.split() else "changed"
                out.append({"n": j1 + k + 1, "kind": kind, "before": x, "after": y, "segments": _segments(x, y)})
            elif y is not None:
                out.append({"n": j1 + k + 1, "kind": "added", "before": "", "after": y})
            else:
                out.append({"n": j1 + 1 if j1 < len(b) else len(b), "kind": "removed", "before": x, "after": "", "was_n": i1 + k + 1})
            k += 1
    return out


@lru_cache(maxsize=4096)
def _page(path: str, mtime: float, base: str | None, base_label: str | None, page: int) -> tuple:
    versions = [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]
    out = []
    prev_text, prev_status, against = base or "", None, f"machine reading {base_label}" if base_label else "nothing (transcribed)"
    for v in versions:
        text = v.get("text") or ""
        common = {"page": page, "v": v.get("v"), "at": v.get("at"), "by": v.get("by"), "how": v.get("how"),
                  "status": v.get("status"), "rule": None, "proposed_by": None, "against": against}
        det = v.get("detail") or {}
        if det.get("rule"):
            common["rule"] = det["rule"] + (f": {det['note']}" if det.get("note") else "")
        if det.get("proposed_by"):
            common["proposed_by"] = det["proposed_by"]
        lines = _line_changes(prev_text, text)
        out += [common | c for c in lines]
        if not lines and prev_status is not None and v.get("status") != prev_status:
            out.append(common | {"n": None, "kind": "status", "before": prev_status or "", "after": v.get("status") or "",
                                 "how": "status"})
        prev_text, prev_status, against = text, v.get("status"), f"version {v.get('v')}"
    return tuple(out)


def entries(work: Work, page: int | None = None) -> list[dict]:
    """Every change in the book (or on one page), oldest first by page and version."""
    from . import history

    if not work.gt_dir.exists():
        return []
    files = sorted(work.gt_dir.glob("p[0-9][0-9][0-9][0-9].history.jsonl"))
    out: list[dict] = []
    for f in files:
        p = int(f.name[1:5])
        if page is not None and p != page:
            continue
        base = history.base_text(work, p)                # what the first version started from
        label, text = base if base else (None, None)
        out += _page(str(f), f.stat().st_mtime, text, label, p)
    return out


def query(work: Work, page: int | None = None, by: str | None = None, how: str | None = None,
          kind: str | None = None, rule: str | None = None, offset: int = 0, limit: int = 200) -> dict:
    """A filtered page of the log, newest first, with counts over the whole book."""
    allx = entries(work)
    counts = {"total": len(allx), "how": {}, "kind": {}, "by": {}, "pages": len({e["page"] for e in allx})}
    for e in allx:
        for k in ("how", "kind", "by"):
            key = e.get(k) or "?"
            counts[k][key] = counts[k].get(key, 0) + 1
    sel = [e for e in allx if (page is None or e["page"] == page) and (not by or e.get("by") == by)
           and (not how or e.get("how") == how) and (not kind or e.get("kind") == kind)
           and (not rule or (e.get("rule") or "").startswith(rule))]
    sel.sort(key=lambda e: (e.get("at") or "", e["page"], e.get("v") or 0, e.get("n") or 0), reverse=True)
    return {"entries": sel[offset:offset + limit], "matching": len(sel), "counts": counts}


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in FIELDS})
    return buf.getvalue()
