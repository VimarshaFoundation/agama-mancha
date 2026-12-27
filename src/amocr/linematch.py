"""Which box on the scan each line of a page's text is in.

Counting (the nth line is in the nth box) goes wrong for the rest of the page once an engine cuts one printed
line into two boxes (a heading and its page number) or misses a line. So lines are matched, in order, to the
boxes' own readings; where there is nothing to go by (boxes without text) they are counted. The viewer does the
same in the browser (viewer.html, alignLines): change both together.
"""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

SKIP = 0.6                      # what leaving a line or a box unmatched costs; a match costs 1 - likeness
CHANCE = 0.4                    # a likeness below this is chance, and the count decides
_DROP = re.compile(r"[\s।॥|.,;:'\"’‘“”\-–—]")
# A folio mark ([1v]), a [margin: ...] addition or a number on its own: may have no box of its own.
_MARK = re.compile(r"^\s*(\[\s*\d+\s*[rvRV]?\s*\]|\[margin:.*\]|[०-९0-9][०-९0-9.\s]*)\s*$")


@lru_cache(maxsize=8192)
def _bigrams(text: str) -> Counter:
    c = _DROP.sub("", text)
    return Counter(c[i:i + 2] for i in range(len(c) - 1))


def likeness(a: str, b: str) -> float:
    x, y = _bigrams(a), _bigrams(b)
    if not x or not y:
        return float("".join(a.split()) == "".join(b.split()))
    d = 2 * sum(min(n, y[g]) for g, n in x.items()) / (x.total() + y.total())
    return 0.0 if d < CHANCE else d


def _pair(a: dict, b: dict) -> dict | None:
    """Two boxes side by side on one printed line, as one."""
    p, q = a["bbox"], b["bbox"]
    if min(p[3], q[3]) - max(p[1], q[1]) <= 0.5 * min(p[3] - p[1], q[3] - q[1]) or not (p[2] <= q[0] or q[2] <= p[0]):
        return None
    if p[0] > q[0]:
        a, b, p, q = b, a, q, p
    return {"text": f"{a['text']} {b['text']}", "bbox": [p[0], min(p[1], q[1]), q[2], max(p[3], q[3])]}


def match(texts: list[str], boxes: list[dict]) -> list[list | None]:
    """For each line of text (non-blank lines, top to bottom), its box, or None when no place was found.
    boxes: an engine's lines, {"text", "bbox"}."""
    boxes = [{"text": b.get("text") or "", "bbox": b["bbox"]} for b in boxes if b.get("bbox")]
    mark = [bool(_MARK.match(t)) for t in texts]
    if not any(b["text"] for b in boxes):
        rest = iter(boxes)
        return [None if off else (next(rest, None) or {}).get("bbox") for off in mark]
    if len(texts) == len(boxes) and all(likeness(t, b["text"]) for t, b in zip(texts, boxes)):
        return [b["bbox"] for b in boxes]                       # the usual page, line for line
    n, m = len(texts), len(boxes)
    pairs = [_pair(boxes[j], boxes[j + 1]) for j in range(m - 1)] + [None]
    cost = [[0.0] * (m + 1) for _ in range(n + 1)]
    way = [[3] * (m + 1) for _ in range(n + 1)]
    cost[n] = [(m - j) * SKIP for j in range(m + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m, -1, -1):
            options = []                                        # in order of preference when they cost the same
            if j < m:
                options.append((1 - likeness(texts[i], boxes[j]["text"]) + cost[i + 1][j + 1], 1))
                if pairs[j]:
                    options.append((1 - likeness(texts[i], pairs[j]["text"]) + cost[i + 1][j + 2], 2))
                options.append((SKIP + cost[i][j + 1], 3))
            options.append(((0 if mark[i] else SKIP) + cost[i + 1][j], 4))
            best = options[0]
            for o in options[1:]:
                if o[0] < best[0] - 1e-9:
                    best = o
            cost[i][j], way[i][j] = best
    out, i, j = [], 0, 0
    while i < n:
        w = way[i][j]
        if w == 1:
            out.append(boxes[j]["bbox"]); i += 1; j += 1
        elif w == 2:
            out.append(pairs[j]["bbox"]); i += 1; j += 2
        elif w == 3:
            j += 1
        else:
            out.append(None); i += 1
    return out
