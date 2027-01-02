"""Surya 2.5 (Datalab), a local OCR model with Devanagari support. Optional: `uv sync --extra surya`.

Surya reads the whole page in one call and returns blocks (header, text, footnote ...) in reading
order. Verse blocks keep their printed line breaks; prose paragraphs come back re-flowed as one
line. The proofreading conventions want one printed line per line, and the viewer needs a box on
the scan per line, so each block is split again along Tesseract's line boxes inside that block.
Tesseract cuts a tilted line into pieces at different heights; they are joined first (printed_lines).
A table is matched column by column, and comes out as its printed lines, the cells in order (place_table).

Licence: the code is Apache-2.0, but the model weights use a modified AI Pubs Open RAIL-M licence
(attribution, share-alike on Output, limits above $5M revenue/funding). See docs/engines.md.
"""

from __future__ import annotations

import html as htmllib
import re
import time
from functools import cache
from pathlib import Path
from statistics import median

from .base import Engine, OcrResult

MODEL = "surya-ocr-2.5"
SKIP_LABELS = {"Picture", "Figure", "Diagram"}


def html_to_lines(h: str) -> list[str]:
    """Surya block HTML to printed lines: <br/> breaks lines, <sup>३</sup> becomes a plain marker."""
    h = re.sub(r"<sup>\s*(.*?)\s*</sup>", r"\1", h, flags=re.S)
    h = re.sub(r"</t[dh]>", " ", h)
    h = re.sub(r"<br\s*/?>|</tr>|</p>\s*<p[^>]*>|</li>\s*<li[^>]*>", "\n", h)
    t = htmllib.unescape(re.sub(r"<[^>]+>", "", h))
    return [re.sub(r"[ \t]+", " ", ln).strip() for ln in t.split("\n") if ln.strip()]


def split_like(text: str, targets: list[str]) -> list[str]:
    """Split one re-flowed paragraph into len(targets) lines, breaking where the targets break.

    The two readings are aligned character by character (Levenshtein), each target line end
    is mapped into `text` and snapped to the nearest space. Misread characters in either
    reading barely move a break, unlike splitting by length.
    """
    words = text.split()
    if len(targets) <= 1 or not words:
        return [text] if text else []
    from rapidfuzz.distance import Levenshtein

    text = " ".join(words)
    joined = "\n".join(targets)
    ends = [i for i, ch in enumerate(joined) if ch == "\n"]
    ops = Levenshtein.opcodes(joined, text)

    def mapped(p: int) -> int:
        for op in ops:
            if op.src_start <= p < op.src_end:
                if op.tag == "equal":
                    return op.dest_start + (p - op.src_start)
                span = max(1, op.src_end - op.src_start)
                return op.dest_start + round((p - op.src_start) * (op.dest_end - op.dest_start) / span)
        return len(text)

    spaces = [i for i, ch in enumerate(text) if ch == " "]
    cuts, last = [], -1
    for e in ends:
        m = mapped(e)
        options = [s for s in spaces if s > last] or [len(text)]
        c = min(options, key=lambda s: abs(s - m))
        cuts.append(c)
        last = c
    out, start = [], 0
    for c in cuts:
        out.append(text[start:c].strip())
        start = c + 1
    out.append(text[start:].strip())
    return out


def split_by_length(text: str, targets: list[str]) -> list[str]:
    """Fallback split in proportion to the targets' lengths (each word goes where its midpoint falls)."""
    words = text.split()
    if len(targets) <= 1 or not words:
        return [text] if text else []
    weights = [max(1, len(t.replace(" ", ""))) for t in targets]
    total_t, total_s = sum(weights), sum(len(w) for w in words)
    bounds, acc = [], 0
    for w in weights:
        acc += w
        bounds.append(acc / total_t)
    out: list[list[str]] = [[] for _ in targets]
    done, i = 0, 0
    for w in words:
        mid = (done + len(w) / 2) / total_s
        while i < len(bounds) - 1 and mid > bounds[i]:
            i += 1
        out[i].append(w)
        done += len(w)
    return [" ".join(x) for x in out]


def _inside(line_box: list[float], block_box: list[float], margin: float = 8) -> bool:
    cx, cy = (line_box[0] + line_box[2]) / 2, (line_box[1] + line_box[3]) / 2
    return block_box[0] - margin <= cx <= block_box[2] + margin and block_box[1] - margin <= cy <= block_box[3] + margin


def _union(boxes: list[list[float]]) -> list[int]:
    return [round(min(b[0] for b in boxes)), round(min(b[1] for b in boxes)), round(max(b[2] for b in boxes)), round(max(b[3] for b in boxes))]


def _middle(w: dict) -> tuple[float, float]:
    b = w["bbox"]
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def tilt(tess_lines: list[dict]) -> float:
    """How far the page's lines climb or fall per pixel across (0 for a straight scan), from its longer lines."""
    slopes = []
    for t in tess_lines:
        ws = t.get("words") or []
        if len(ws) < 3:
            continue
        (x0, y0), (x1, y1) = _middle(ws[0]), _middle(ws[-1])
        if x1 - x0 > 5 * (ws[0]["bbox"][3] - ws[0]["bbox"][1]):
            slopes.append((y1 - y0) / (x1 - x0))
    return max(-0.2, min(0.2, median(slopes))) if slopes else 0.0


def share_out(blocks: list[tuple[list[float], str]], tess_lines: list[dict]) -> list[list[dict]]:
    """Tesseract's lines for each block (box, text): the words inside it, so a line that runs across two blocks,
    like a page number and a running title, is cut in two. On a tilted page the boxes of blocks overlap: words
    inside two go to the one whose text has them. A dark edge read as a word as tall as the page is left out."""
    from rapidfuzz import fuzz

    lines = [t["words"] if t.get("words") else [{"text": t["text"], "bbox": t["bbox"]}] for t in tess_lines]
    heights = [w["bbox"][3] - w["bbox"][1] for ws in lines for w in ws]
    tallest = 6 * median(heights) if heights else 0
    out: list[list[dict]] = [[] for _ in blocks]
    for ws in lines:
        groups: dict[tuple, list[dict]] = {}
        for w in ws:
            if w["bbox"][3] - w["bbox"][1] <= tallest:
                groups.setdefault(tuple(i for i, (box, _) in enumerate(blocks) if _inside(w["bbox"], box)), []).append(w)
        for among, words in groups.items():
            if not among:
                continue
            text = " ".join(w["text"] for w in words)
            best = max(among, key=lambda i: fuzz.partial_ratio(text, blocks[i][1])) if len(among) > 1 else among[0]
            out[best].append({"text": text, "bbox": _union([w["bbox"] for w in words]), "words": words})
    return out


def printed_lines(pieces: list[dict], slope: float = 0.0) -> list[dict]:
    """The printed lines of a block, top to bottom. Tesseract may read one printed line as two or more pieces
    (a wide gap, a tilted or curved page): pieces side by side at the same height, allowing for the tilt, are one."""
    level = lambda w: _middle(w)[1] - slope * _middle(w)[0]
    rows: list[list[dict]] = []
    for p in sorted(pieces, key=lambda p: p["bbox"][0]):
        ws = sorted(p["words"], key=lambda w: w["bbox"][0])
        tall = median([w["bbox"][3] - w["bbox"][1] for w in ws])
        near = []
        for r in rows:
            gap = abs(median([level(w) for w in r[-3:]]) - median([level(w) for w in ws[:3]]))
            r_tall = median([w["bbox"][3] - w["bbox"][1] for w in r])
            if r[-1]["bbox"][2] <= ws[0]["bbox"][0] + tall / 2 and gap < 0.5 * max(tall, r_tall):
                near.append((gap, r))
        if near:
            min(near, key=lambda x: x[0])[1].extend(ws)
        else:
            rows.append(list(ws))
    if any(any(ch.isalnum() for ch in w["text"]) for r in rows for w in r):      # a speck read as ">" is no line
        rows = [r for r in rows if any(ch.isalnum() for w in r for ch in w["text"])]
    rows.sort(key=lambda r: median([level(w) for w in r]))
    return [{"text": " ".join(w["text"] for w in r), "bbox": _union([w["bbox"] for w in r]), "words": r} for r in rows]


def _even_slices(box: list[float], n: int) -> list[list[int]]:
    h = (box[3] - box[1]) / max(1, n)
    return [[round(box[0]), round(box[1] + i * h), round(box[2]), round(box[1] + (i + 1) * h)] for i in range(n)]


def word_boxes(text: str, line_box: list[int], tess_words: list[dict]) -> list[dict]:
    """A box for every word of `text`: from the Tesseract words its characters align with,
    else by its position along the line."""
    words = text.split()
    if not words:
        return []
    spans, pos = [], 0
    for w in words:
        i = text.find(w, pos)
        spans.append((i, i + len(w)))
        pos = i + len(w)

    def estimate(i0: int, i1: int) -> list[int]:
        x0, x1 = line_box[0], line_box[2]
        n = max(1, len(text))
        return [round(x0 + (x1 - x0) * i0 / n), line_box[1], round(x0 + (x1 - x0) * i1 / n), line_box[3]]

    if not tess_words:
        return [{"text": w, "bbox": estimate(a, b), "box": "estimated"} for w, (a, b) in zip(words, spans)]
    from rapidfuzz.distance import Levenshtein

    tess_words = sorted(tess_words, key=lambda w: w["bbox"][0])
    joined, owner = "", []
    for k, w in enumerate(tess_words):
        if joined:
            joined += " "
            owner.append(None)
        joined += w["text"]
        owner += [k] * len(w["text"])
    ops = Levenshtein.opcodes(text, joined)

    def to_tess(p: int) -> int | None:
        for op in ops:
            if op.src_start <= p < op.src_end and op.dest_end > op.dest_start:
                q = op.dest_start + (p - op.src_start if op.tag == "equal" else
                                     round((p - op.src_start) * (op.dest_end - op.dest_start) / max(1, op.src_end - op.src_start)))
                q = min(q, len(owner) - 1)
                for d in range(len(owner)):  # nearest character that belongs to a word
                    for c in (q - d, q + d):
                        if 0 <= c < len(owner) and owner[c] is not None:
                            return owner[c]
        return None

    out = []
    for w, (a, b) in zip(words, spans):
        hits = {k for k in (to_tess(p) for p in range(a, b)) if k is not None}
        if hits:
            out.append({"text": w, "bbox": _union([tess_words[k]["bbox"] for k in hits]), "box": "tesseract"})
        else:
            out.append({"text": w, "bbox": estimate(a, b), "box": "estimated"})
    return out


def table_rows(h: str) -> list[list[str]]:
    """A table's rows of cells, all as long as the longest; text beside the table is a row of its own."""
    one = lambda x: " ".join(html_to_lines(x))
    rows = []
    for part in re.split(r"(<tr\b.*?</tr>)", h, flags=re.S):
        cells = re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", part, flags=re.S) if part.startswith("<tr") else []
        row = [one(c) for c in cells] or [one(part)]
        if any(row):
            rows.append(row)
    wide = max((len(r) for r in rows), default=0)
    return [r + [""] * (wide - len(r)) for r in rows]


def _columns(rows: list[list[str]], subs: list[dict], slope: float) -> list[int]:
    """Which column each of the block's words is in (words in the order of subs): the cuts across the page that
    make each strip of Tesseract's words read most like that column of the table."""
    from rapidfuzz.distance import Levenshtein

    words = [w for t in subs for w in t["words"]]
    n = len(rows[0])
    if n == 1:
        return [0] * len(words)
    at = [_middle(w)[0] + slope * _middle(w)[1] for w in words]
    xs = sorted(set(at))
    cuts = [xs[0] - 1, *sorted({(xs[i - 1] + xs[i]) / 2 for i in (round(k * len(xs) / 48) for k in range(1, 48)) if 0 < i < len(xs)}), xs[-1] + 1]
    want = ["".join("".join(r[c].split()) for r in rows) for c in range(n)]
    strip = lambda a, b: "".join(w["text"] for w, x in zip(words, at) if cuts[a] <= x < cuts[b])
    strips = {(a, b): strip(a, b) for a in range(len(cuts)) for b in range(a, len(cuts))}
    best = {0: (0, [0])}
    for c in range(n):
        new = {}
        for a, (cost, path) in best.items():
            for b in ([len(cuts) - 1] if c == n - 1 else range(a, len(cuts))):
                total = cost + Levenshtein.distance(want[c], strips[a, b])
                if b not in new or total < new[b][0]:
                    new[b] = (total, [*path, b])
        best = new
    path = best[len(cuts) - 1][1]
    return [next(c for c in range(n) if x < cuts[path[c + 1]] or c == n - 1) for x in at]


def _cells_to_lines(cells: list[str], lines: list[str]) -> list[tuple[int, int]]:
    """For each cell of a column, its printed lines (from, to): in order, as alike as they can be. A line may
    belong to none (noise), a cell may have none (Tesseract missed it)."""
    from rapidfuzz.distance import Levenshtein

    bare = lambda t: "".join(t.split())
    cells, lines = [bare(c) for c in cells], [bare(t) for t in lines]
    m, n = len(cells), len(lines)
    cost = [[float("inf")] * (n + 1) for _ in range(m + 1)]
    back: list[list] = [[None] * (n + 1) for _ in range(m + 1)]
    cost[0][0] = 0
    for i in range(m + 1):
        for j in range(n + 1):
            if j and cost[i][j - 1] + len(lines[j - 1]) < cost[i][j]:
                cost[i][j], back[i][j] = cost[i][j - 1] + len(lines[j - 1]), (i, j - 1)
            if i == m or cost[i][j] == float("inf"):
                continue
            text = ""
            for k in range(j, n + 1):
                if k > j:
                    text += lines[k - 1]
                    if len(text) > 2 * len(cells[i]) + 20:
                        break
                c = cost[i][j] + Levenshtein.distance(cells[i], text)
                if c < cost[i + 1][k]:
                    cost[i + 1][k], back[i + 1][k] = c, (i, j)
    spans, i, j = [(0, 0)] * m, m, n
    while i or j:
        pi, pj = back[i][j]
        if pi < i:
            spans[pi] = (pj, j)
        i, j = pi, pj
    return spans


def place_table(rows: list[list[str]], block_box: list[float], subs: list[dict], slope: float = 0.0) -> list[dict]:
    """A table as its printed lines: on each, what is printed there of every cell, left to right."""
    if not rows:
        return []
    if not subs:
        return _entries([(" ".join(c for c in r if c), box, [], "estimated") for r, box in zip(rows, _even_slices(block_box, len(rows)))])
    column = _columns(rows, subs, slope)
    here: dict[tuple[int, int], list[dict]] = {}                 # (printed line, column) -> its words
    k = 0
    for ln, t in enumerate(subs):
        for w in t["words"]:
            here.setdefault((ln, column[k]), []).append(w)
            k += 1
    parts: list[dict[int, dict[int, str]]] = [{} for _ in rows]  # table row -> printed line -> column -> text
    missed = []
    for c in range(len(rows[0])):
        at = [ln for ln in range(len(subs)) if (ln, c) in here]
        lines = [" ".join(w["text"] for w in here[ln, c]) for ln in at]
        for r, (a, b) in enumerate(_cells_to_lines([row[c] for row in rows], lines)):
            if rows[r][c] and a == b:
                missed.append((r, c))
            elif rows[r][c]:
                for ln, text in zip(at[a:b], split_like(rows[r][c], lines[a:b])):
                    if text:
                        parts[r].setdefault(ln, {})[c] = text
    for r, c in missed:                                          # beside the rest of its row, on its first line
        parts[r].setdefault(min(parts[r], default=-1), {})[c] = rows[r][c]
    out = []
    for r, row in enumerate(parts):
        for ln in sorted(row):
            words = [w for c in sorted(row[ln]) for w in here.get((ln, c), [])]
            text = " ".join(row[ln][c] for c in sorted(row[ln]))
            if words:
                out.append((text, _union([w["bbox"] for w in words]), words, "tesseract"))
            else:                                                # nothing of this row was found: between its neighbours
                slices = _even_slices(block_box, len(rows))
                out.append((text, slices[r], [], "estimated"))
    return _entries(out)


def _entries(pairs: list[tuple]) -> list[dict]:
    return [{"text": t, "bbox": [round(v) for v in box], "box": how, "words": word_boxes(t, [round(v) for v in box], tw)}
            for t, box, tw, how in pairs if t]


def place_lines(texts: list[str], block_box: list[float], subs: list[dict]) -> list[dict]:
    """One entry per printed line of the block, each with its own line box and word boxes. subs: printed_lines."""
    if len(texts) == 1 and len(subs) > 1:
        texts = split_like(texts[0], [t["text"] for t in subs])
        for i in range(1, len(texts)):        # a daṇḍa is never a printed line by itself: it closes the one above
            if texts[i] and not any(ch.isalnum() for ch in texts[i]):
                k = next((j for j in range(i - 1, -1, -1) if texts[j]), None)
                if k is not None:
                    texts[k], texts[i] = f"{texts[k]} {texts[i]}", ""
    if len(texts) == len(subs):
        pairs = [(t, sub["bbox"], sub["words"], "tesseract") for t, sub in zip(texts, subs)]
    else:  # can't match Tesseract's lines: share the block out evenly, top to bottom
        pairs = [(t, box, [w for w in (x for s in subs for x in s["words"]) if _inside(w["bbox"], box, 0)], "estimated")
                 for t, box in zip(texts, _even_slices(block_box, len(texts)))]
    return _entries(pairs)


def place_block(h: str, box: list[float], pieces: list[dict], slope: float = 0.0) -> list[dict]:
    """A block's printed lines with their boxes: h is Surya's HTML, pieces what Tesseract read inside it."""
    subs = printed_lines(pieces, slope)
    return place_table(table_rows(h), box, subs, slope) if "<tr" in h else place_lines(html_to_lines(h), box, subs)


DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
VERSE_END = re.compile(r"॥\s*([०-९0-9]+(?:\s*[-–]\s*[०-९0-9]+)?[^॥]{0,3})\s*॥\s*$")
LINE_END = re.compile(r"(।|॥\s*[०-९0-9][^॥]{0,8}॥)\s*$")
LABEL_TYPES = {"PageHeader": "header", "Footnote": "footnote", "PageFooter": "signature", "Caption": "other",
               "Picture": "other", "Table": "other"}


def _num(s: str) -> str:
    return re.sub(r"\s+", "", s.translate(DIGITS))


FOOTNOTE = re.compile(r"^\s*[०-९0-9]+\s*[.,]\s")
SIGNATURE = re.compile(r"^\s*\S{1,3}०\s*\S{1,3}०\s*[—–-]+\s*[०-९0-9]+\s*$")
HINDI = {"है", "हैं", "के", "की", "का", "में", "से", "को", "और", "यह", "वह", "भी", "हो", "जाता", "जाती", "करना", "कि,"}


def classify(label: str, lines: list[str]) -> list[dict]:
    """Structure for one block: its type, and for each line the verse it belongs to (verse)
    or the verses the block explains (commentary)."""
    if label in LABEL_TYPES:
        return [{"type": LABEL_TYPES[label]} for _ in lines]
    if lines and all(SIGNATURE.match(ln) for ln in lines):
        return [{"type": "signature"} for _ in lines]
    if lines and FOOTNOTE.match(lines[0]):
        return [{"type": "footnote"} for _ in lines]
    ended = sum(1 for ln in lines if LINE_END.search(ln))
    hindi = sum(1 for ln in lines for w in ln.split() if w in HINDI)  # Hindi function words: commentary, never verse
    if lines and ended / len(lines) >= 0.6 and hindi < len(lines):
        out, pending = [], []
        for ln in lines:
            pending.append({"type": "verse"})
            m = VERSE_END.search(ln)
            if m:
                for x in pending:
                    x["verse"] = _num(m.group(1))
                out += pending
                pending = []
        return out + pending  # a half-verse at the end of the block continues on the next page
    explains = None
    for ln in reversed(lines):
        m = VERSE_END.search(ln)
        if m:
            explains = _num(m.group(1))
            break
    return [{"type": "commentary"} | ({"explains": explains} if explains else {}) for _ in lines]


class Surya(Engine):
    name = "surya"

    def __init__(self, split_with_tesseract: bool = True, tesseract_langs: str = "san+hin"):
        try:
            import surya  # noqa: F401
        except ImportError:
            raise SystemExit("Surya is not installed. Run `uv sync --extra surya` (it also needs llama-server: "
                             "it comes with Ollama, or `brew install llama.cpp`). See docs/engines.md.") from None
        self._manager = None
        self._predictor = None
        self._tess = None
        if split_with_tesseract:
            import shutil

            from .tesseract import Tesseract
            # the book's languages (amocr.languages): its lines are placed with Tesseract's boxes
            self._tess = Tesseract(langs=tesseract_langs) if shutil.which("tesseract") else None

    @cache
    def version(self) -> str:
        from importlib.metadata import version

        return version("surya-ocr")

    def config(self) -> dict:
        return {"model": MODEL, "mode": "full_page", "positions": "line and word boxes from tesseract words, else estimated" if self._tess else "block boxes only",
                "weights_license": "modified AI Pubs Open RAIL-M (Datalab)"}

    @property
    def label(self) -> str:
        return "surya-2.5"

    def _ready(self):
        if self._predictor is None:
            from surya import RecognitionPredictor, SuryaInferenceManager

            self._manager = SuryaInferenceManager()
            self._predictor = RecognitionPredictor(self._manager)
            self._predictor.disable_tqdm = True
        return self._predictor

    def _predict(self, image: Path):
        from PIL import Image

        with Image.open(image) as im:
            return self._ready()([im.convert("RGB")])[0]

    def run(self, image: Path) -> OcrResult:
        t0 = time.monotonic()
        return self._result(self._predict(image), image, t0)

    def run_many(self, images: list[Path]) -> list[OcrResult]:
        """Pages handed to the model together: on the Mac Studio 4 pages together read ~1.5x as many pages
        an hour as one at a time, with identical text (measured on pp. 231-242 of the Malinivijayottara)."""
        from PIL import Image

        t0 = time.monotonic()
        ims = []
        for p in images:
            with Image.open(p) as im:
                ims.append(im.convert("RGB"))
        pages = self._ready()(ims)
        share = (time.monotonic() - t0) / max(len(images), 1)
        return [self._result(pg, img, time.monotonic() - share) for pg, img in zip(pages, images)]

    def _result(self, page, image: Path, t0: float) -> OcrResult:
        tess_lines = self._tess.run(image).lines if self._tess else []
        lines, confs = [], []
        blocks = sorted((b for b in page.blocks if b.label not in SKIP_LABELS and not getattr(b, "skipped", False)),
                        key=lambda b: b.reading_order)
        slope = tilt(tess_lines)
        pieces = share_out([(list(b.bbox), " ".join(html_to_lines(b.html or ""))) for b in blocks], tess_lines)
        for n, b in enumerate(blocks, 1):
            conf = round(100 * b.confidence, 2) if b.confidence is not None else None
            if conf is not None:
                confs.append(conf)
            placed = place_block(b.html or "", list(b.bbox), pieces[n - 1], slope)
            for ln, meta in zip(placed, classify(b.label, [x["text"] for x in placed])):
                lines.append(ln | meta | {"conf": conf, "block": n, "par": 1, "label": b.label})
        from .tesseract import lines_to_text

        return OcrResult(
            text=lines_to_text(lines) if lines else "\n",
            confidence=round(sum(confs) / len(confs), 2) if confs else None,
            engine=self.name,
            engine_version=self.version(),
            config=self.config(),
            lines=lines,
            seconds=round(time.monotonic() - t0, 2),
        )

    def close(self) -> None:
        if self._manager is not None:
            self._manager.stop()
            self._manager = self._predictor = None
