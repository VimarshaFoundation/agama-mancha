"""Handwritten text recognition worker: runs inside its own environment with Kraken (amocr.htr starts it
with `uv run --isolated --with kraken==…`), so Kraken's pinned dependencies never touch the project's.

    segment  JOBS.json            find text lines on page images (palm leaves: long horizontal lines)
    rule     JOBS.json            place a counted number of lines per leaf on page images ([{image, counts}])
    crop     JOBS.json            cut line images out of pages and write them with their transcriptions
    pracalit SRC OUT              the Pracalit ground truth (PageXML, Newa script) as Devanagari line pairs
    train    SPEC.json            train or fine-tune a recognition model on line pairs (ketos train)
    read     MODEL JOBS.json      find lines on pages and read them with a model

Every command prints one JSON object on its last line of stdout. Nothing here reads anything but the
files it is given.
"""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

# --- Line finding ---------------------------------------------------------------------------------


def find_lines(gray: np.ndarray) -> list[list[int]]:
    """Text lines on a photographed leaf (or two leaves in one exposure), as [x0, y0, x1, y1] boxes, top
    to bottom. By the row profile of ink (pixels darker than their surroundings), at a quarter of the
    size: leaf edges and shadows (one long unbroken dark band) are not lines; lines that touch are cut
    at their thinnest row."""
    h, w = gray.shape
    s = 4
    ink = _ink(gray, s)
    cols = ink.mean(axis=0)
    xs = np.where(cols > 0.02)[0]
    x0, x1 = (int(xs.min()), int(xs.max())) if len(xs) else (0, ink.shape[1])
    prof = np.convolve(ink[:, x0:x1].mean(axis=1), np.ones(5) / 5, mode="same")
    on = prof > max(0.04, float(np.percentile(prof, 90)) * 0.35)
    runs, st = [], None
    for y, b in enumerate(list(on) + [False]):
        if b and st is None:
            st = y
        if not b and st is not None:
            runs.append((st, y))
            st = None
    if not runs:
        return []
    med = sorted(b - a for a, b in runs)[len(runs) // 2]

    def texty(a: int, b: int) -> bool:
        mid = ink[a + (b - a) // 3: b - (b - a) // 3, x0:x1]
        if mid.size == 0:
            return False
        col = (mid.mean(axis=0) > 0.15).astype(np.int8)
        return np.abs(np.diff(col)).sum() / max(1, col.size) > 0.04 and col.mean() < 0.85

    runs = [(a, b) for a, b in runs if b - a >= med * 0.4 and texty(a, b)]
    if not runs:
        return []
    med = sorted(b - a for a, b in runs)[len(runs) // 2]
    bands = []
    for a, b in runs:
        n = int(round((b - a) / med))
        if n >= 2:
            cuts, prev = [], a
            for k in range(1, n):
                c = a + (b - a) * k // n
                lo, hi = max(prev + 1, c - med // 3), min(b - 1, c + med // 3)
                cut = lo + int(np.argmin(prof[lo:hi])) if hi > lo else c
                cuts.append(cut)
                prev = cut
            edges = [a, *cuts, b]
            bands += list(zip(edges[:-1], edges[1:]))
        else:
            bands.append((a, b))
    pad = int(med * 0.25)
    out = []
    for a, b in bands:
        row = np.convolve(ink[a:b, x0:x1].mean(axis=0), np.ones(15) / 15, mode="same")
        on_x = np.where(row > 0.02)[0]
        lx0, lx1 = (x0 + int(on_x.min()), x0 + int(on_x.max())) if len(on_x) else (x0, x1)
        out.append([lx0 * s, max(0, a - pad) * s, min(w, lx1 * s), min(h, (b + pad) * s)])
    return out


def _ink(gray: np.ndarray, s: int) -> np.ndarray:
    """Pixels darker than their surroundings (ink), at 1/s of the size, as 0/1."""
    h, w = gray.shape
    small = np.asarray(Image.fromarray(gray).resize((max(1, w // s), max(1, h // s)), Image.BILINEAR), dtype=np.float32)
    bg = np.asarray(Image.fromarray(small.astype(np.uint8)).filter(ImageFilter.BoxBlur(25)), dtype=np.float32)
    dark = np.clip(bg - small, 0, None)
    return (dark > max(8.0, float(np.percentile(dark, 97)) * 0.45)).astype(np.float32)


def _sheared(bands: np.ndarray, centres: np.ndarray, xc: float, slope: float) -> np.ndarray:
    """Row profiles of vertical bands, each moved up by the slant at its place, summed: the profile of
    the leaf as if it lay level (rows measured at x = xc)."""
    n, h = bands.shape
    out = np.zeros(h, dtype=np.float32)
    for k in range(n):
        sh = int(round(slope * (centres[k] - xc)))
        if sh >= 0:
            out[:h - sh] += bands[k, sh:]
        else:
            out[-sh:] += bands[k, :h + sh]
    return out / n


def rule_lines(gray: np.ndarray, counts: list[int]) -> list[list[int]]:
    """Boxes for lines a person (or Claude) counted, per leaf top to bottom (e.g. [5, 5] for two leaves of
    five lines), as [x0, y0, x1, y1, dy] (dy: how far the right end is lower; left out when level).

    Each leaf is cut at the emptiest wide band between leaves; its slant is the one that makes its row
    profile sharpest; then the counted lines are ruled evenly (same height each) where the ink is, at
    the spacing and place that fit best: lines in the ink, gaps between them empty, no writing left
    above the first or below the last. Writing is told from a leaf edge or shadow by its many ink/no-ink
    changes along a row. Even ruling holds up on faint leaves where cutting at the thinnest rows drifts."""
    s = 4
    ink = _ink(gray, s)
    H, W = ink.shape
    xs = np.where(ink.mean(axis=0) > 0.02)[0]
    x0, x1 = (int(xs.min()), int(xs.max())) if len(xs) else (0, W)
    nb = 32
    edges = np.linspace(x0 + (x1 - x0) * 0.03, x1 - (x1 - x0) * 0.03, nb + 1).astype(int)
    centres = (edges[:-1] + edges[1:]) / 2.0
    xc = (x0 + x1) / 2.0
    dens = np.stack([ink[:, a:b].mean(axis=1) for a, b in zip(edges[:-1], edges[1:])])
    trans = np.stack([np.abs(np.diff(ink[:, a:b], axis=1)).mean(axis=1) for a, b in zip(edges[:-1], edges[1:])])
    t_all = np.convolve(trans.mean(axis=0), np.ones(3) / 3, mode="same")
    zones = [(0, H)]
    if len(counts) > 1:                                     # cut between leaves where there is least writing
        wnd = max(8, H // 20)
        sm = np.convolve(t_all, np.ones(wnd) / wnd, mode="same")
        cuts, lo = [], 0
        for k in range(1, len(counts)):
            c = H * k // len(counts)
            a, b = max(lo + 1, c - H // 6), min(H - 1, c + H // 6)
            cuts.append(a + int(np.argmin(sm[a:b])) if b > a else c)
            lo = cuts[-1]
        ends = [0, *cuts, H]
        zones = list(zip(ends[:-1], ends[1:]))
    out = []
    for (za, zb), n in zip(zones, counts):
        if n <= 0 or zb - za < 8:
            continue
        zd, zt = dens[:, za:zb], trans[:, za:zb]
        slope = max(np.arange(-0.06, 0.0601, 0.002),
                    key=lambda m: float(np.square(_sheared(zd, centres, xc, m)).sum()))
        d = np.convolve(_sheared(zd, centres, xc, slope), np.ones(3) / 3, mode="same")
        t = np.convolve(_sheared(zt, centres, xc, slope), np.ones(3) / 3, mode="same")
        if t.max() <= 0:
            continue
        d = np.where(t > 0.15 * t.max(), d, 0.0)            # ink only where there is writing
        txt = np.where(t > 0.3 * t.max())[0]
        ta, tb = int(txt.min()), int(txt.max()) + 1
        cs = np.concatenate([[0.0], np.cumsum(d)])
        h = len(d)

        def mean(a: float, b: float) -> float:
            a, b = max(0, int(a)), min(h, int(b))
            return (cs[b] - cs[a]) / (b - a) if b > a else 0.0

        best = None
        span = (tb - ta) / n                                 # line spacing: about the writing's height per line
        for p in range(max(4, int(span * 0.7)), int(span * 1.3) + 2):
            for a in range(max(0, ta - p // 2), min(h, tb + p // 2) - n * p + 1):
                sc = sum(mean(a + k * p + 0.2 * p, a + k * p + 0.8 * p) for k in range(n))
                sc -= sum(mean(a + k * p - 0.1 * p, a + k * p + 0.1 * p) for k in range(1, n))
                sc -= mean(a - 0.6 * p, a - 0.1 * p) + mean(a + n * p + 0.1 * p, a + n * p + 0.6 * p)
                if best is None or sc > best[0]:
                    best = (sc, a, p)
        if best is None:
            continue
        _, a, p = best
        cols = np.arange(x0, x1)
        for k in range(n):
            ya = za + a + k * p                              # the line's top and bottom at x = xc
            rows = (ya + slope * (cols - xc)).astype(int)
            col_ink = np.array([ink[max(0, r):max(0, r + p), c].mean() if 0 <= r + p and r < H else 0.0
                                for r, c in zip(rows, cols)])
            on = np.where(np.convolve(col_ink, np.ones(15) / 15, mode="same") > 0.06)[0]
            lx0, lx1 = (x0 + int(on.min()), x0 + int(on.max())) if len(on) else (x0, x1)
            y0 = ya + slope * (lx0 - xc)
            dy = slope * (lx1 - lx0)
            box = [lx0 * s, int(round(y0 * s)), lx1 * s, int(round((y0 + p) * s))]
            dy = int(round(dy * s))
            box[1], box[3] = max(0, box[1]), min(gray.shape[0], box[3])
            if abs(dy) >= 8:
                box.append(dy)
            out.append(box)
    return out


def rule(jobs: list[dict]) -> dict:
    return {"pages": [{"image": j["image"], "lines": rule_lines(_gray(j["image"]), j["counts"])} for j in jobs]}


def line_image(im: Image.Image, b: list[int]) -> Image.Image:
    """A line's image: its box, or for a slanted line its parallelogram sheared level."""
    x0, y0, x1, y1 = b[:4]
    dy = b[4] if len(b) > 4 else 0
    if not dy:
        return im.crop((x0, y0, x1, y1))
    w, h = x1 - x0, y1 - y0
    return im.transform((w, h), Image.AFFINE, (1, 0, x0, dy / w, 1, y0), resample=Image.BILINEAR, fillcolor=255)


def _gray(path: str) -> np.ndarray:
    return np.asarray(Image.open(path).convert("L"))


def _line_model(path: str | None):
    """The book's line model (or Kraken's default one, with path "default"), loaded once."""
    from kraken.configs import SegmentationInferenceConfig
    from kraken.tasks import SegmentationTaskModel

    net = SegmentationTaskModel.load_model(None if path == "default" else path)
    cfg = SegmentationInferenceConfig()
    return lambda im: net.predict(im, cfg)


def detect_lines(run, im: Image.Image) -> list[list[int]]:
    """Lines found by a line model, as boxes: its baselines, with the fragments of one written line (cut
    at a string hole or a column gap) joined, since they sit at the same height. A line whose baseline
    slants gets a slanted box ([x0, y0, x1, y1, dy])."""
    seg = run(im)
    W = im.width
    frags = []
    for ln in seg.lines:
        bl = np.array(ln.baseline, dtype=float)
        bd = np.array(ln.boundary, dtype=float) if ln.boundary else bl
        if len(bl) < 2 or np.ptp(bl[:, 0]) < W * 0.02:
            continue
        frags.append({"y": float(np.median(bl[:, 1])), "x0": bd[:, 0].min(), "x1": bd[:, 0].max(),
                      "y0": bd[:, 1].min(), "y1": bd[:, 1].max(), "w": float(np.ptp(bl[:, 0])), "bl": bl, "bd": bd})
    if not frags:
        return []
    frags.sort(key=lambda f: f["y"])
    tol = sorted(f["y1"] - f["y0"] for f in frags)[len(frags) // 2] * 0.45
    groups = [[frags[0]]]
    for f in frags[1:]:
        if abs(f["y"] - np.mean([g["y"] for g in groups[-1]])) < tol:
            groups[-1].append(f)
        else:
            groups.append([f])
    out = []
    for grp in groups:
        if sum(g["w"] for g in grp) < W * 0.08:
            continue
        x0, x1 = int(min(g["x0"] for g in grp)), int(max(g["x1"] for g in grp))
        bl = np.concatenate([g["bl"] for g in grp])
        bd = np.concatenate([g["bd"] for g in grp])
        slope = float(np.polyfit(bl[:, 0], bl[:, 1], 1)[0]) if np.ptp(bl[:, 0]) > 0 else 0.0
        dy = int(round(slope * (x1 - x0)))
        if abs(dy) < 8:                                    # level enough: the box around it
            out.append([x0, int(bd[:, 1].min()), x1, int(bd[:, 1].max())])
            continue
        rel = bd[:, 1] - slope * (bd[:, 0] - x0)           # heights as if the line lay level, at its left end
        out.append([x0, int(rel.min()), x1, int(rel.max()), dy])
    return out


def _finder(jobs: list[dict]):
    """How each page's lines are found: given (confirmed by a person), the book's line model, or the ink profile."""
    models = {}

    def lines_of(j: dict) -> list[list[int]]:
        if j.get("lines"):
            return j["lines"]
        if j.get("segmodel"):
            if j["segmodel"] not in models:
                models[j["segmodel"]] = _line_model(j["segmodel"])
            return detect_lines(models[j["segmodel"]], Image.open(j["image"]).convert("L"))
        return find_lines(_gray(j["image"]))
    return lines_of


def segment(jobs: list[dict]) -> dict:
    lines_of = _finder(jobs)
    return {"pages": [{"image": j["image"], "lines": lines_of(j)} for j in jobs]}


def crop(jobs: list[dict]) -> dict:
    """[{image, out_dir, lines: [{bbox, text, name}]}]: each line's image (grey) and its .gt.txt."""
    n = 0
    for j in jobs:
        im = Image.open(j["image"]).convert("L")
        out = Path(j["out_dir"])
        out.mkdir(parents=True, exist_ok=True)
        for ln in j["lines"]:
            line_image(im, ln["bbox"]).save(out / f"{ln['name']}.png")
            (out / f"{ln['name']}.gt.txt").write_text(ln["text"], encoding="utf-8")
            n += 1
    return {"lines": n}


# --- The Pracalit ground truth (O'Neill and Hill 2022, CC BY 4.0), in Devanagari --------------------

_NEWA_SPECIAL = {
    "NEWA DANDA": "।", "NEWA DOUBLE DANDA": "॥", "NEWA OM": "ॐ", "NEWA SIGN AVAGRAHA": "ऽ",
    "NEWA SIGN FINAL ANUSVARA": "ं", "NEWA LETTER VEDIC ANUSVARA": "ं", "NEWA COMMA": ",",
    "NEWA DOUBLE COMMA": ",", "NEWA ABBREVIATION SIGN": "॰", "NEWA SIDDHI": "꣼", "NEWA LETTER WA": "व",
    "NEWA LETTER NGHA": "ङ्ह", "NEWA LETTER NYHA": "ञ्ह", "NEWA LETTER NHA": "न्ह",
    "NEWA LETTER MHA": "म्ह", "NEWA LETTER LHA": "ल्ह",
    "NEWA SIGN JIHVAMULIYA": "ᳵ", "NEWA SIGN UPADHMANIYA": "ᳶ",
    "NEWA GAP FILLER": "", "NEWA PLACEHOLDER MARK": "", "NEWA INSERTION SIGN": "", "NEWA SANDHI MARK": "",
}


def newa_to_devanagari() -> dict[int, str]:
    """Newa → Devanagari, letter for letter, from the Unicode names (NEWA LETTER KA → DEVANAGARI LETTER KA)."""
    table: dict[int, str] = {}
    for cp in range(0x11400, 0x11480):
        try:
            name = unicodedata.name(chr(cp))
        except ValueError:
            continue
        if name in _NEWA_SPECIAL:
            table[cp] = _NEWA_SPECIAL[name]
            continue
        try:
            table[cp] = unicodedata.lookup(name.replace("NEWA", "DEVANAGARI", 1))
        except KeyError:
            table[cp] = ""
    return table


def pracalit(src: str, out: str) -> dict:
    """PageXML pages → line images and Devanagari transcriptions (lines with no text are skipped)."""
    import xml.etree.ElementTree as ET

    table = newa_to_devanagari()
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    n = pages = 0
    for xml in sorted(Path(src).rglob("*.xml")):
        if xml.parent.name != "page" or "__MACOSX" in xml.parts or xml.name.startswith("._"):
            continue                                       # Transkribus export: <document>/page/<image>.xml
        try:
            root = ET.parse(xml).getroot()
        except ET.ParseError:
            continue
        ns = {"p": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
        page = root.find("p:Page", ns) if ns else root.find("Page")
        if page is None:
            continue
        img_path = xml.parent.parent / page.get("imageFilename", "")
        if not img_path.exists():
            continue
        im = Image.open(img_path).convert("L")
        pages += 1
        for i, tl in enumerate(page.iter(f"{{{ns['p']}}}TextLine" if ns else "TextLine")):
            coords = tl.find("p:Coords", ns) if ns else tl.find("Coords")
            uni = tl.find("p:TextEquiv/p:Unicode", ns) if ns else tl.find("TextEquiv/Unicode")
            if coords is None or uni is None or not (uni.text or "").strip():
                continue
            pts = [tuple(int(float(v)) for v in p.split(",")) for p in coords.get("points", "").split()]
            if len(pts) < 2:
                continue
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            text = unicodedata.normalize("NFC", uni.text.strip().translate(table))
            text = re.sub(r"\s+", " ", text).strip()
            if not text or max(xs) - min(xs) < 20 or max(ys) - min(ys) < 8:
                continue
            name = f"{re.sub(r'[^A-Za-z0-9]+', '_', xml.stem)}-{i:03d}"
            im.crop((min(xs), min(ys), max(xs), max(ys))).save(out_dir / f"{name}.png")
            (out_dir / f"{name}.gt.txt").write_text(text, encoding="utf-8")
            n += 1
    return {"pages": pages, "lines": n}


# --- Training ---------------------------------------------------------------------------------------


def cer(a: str, b: str) -> float:
    """Character error rate of a reading `a` against the truth `b` (Levenshtein / len(b))."""
    if not b:
        return 0.0 if not a else 1.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] / len(b)


def _ketos() -> str:
    k = Path(sys.executable).parent / "ketos"
    return str(k) if k.exists() else "ketos"


def _best_model(out: Path) -> Path | None:
    """The model ketos saved as best (by validation accuracy), else the latest one."""
    found = sorted(out.rglob("*best*.safetensors")) + sorted(out.rglob("*best*.mlmodel"))
    if found:
        return found[-1]
    found = sorted(out.rglob("*.safetensors"), key=lambda p: p.stat().st_mtime) + sorted(out.rglob("*.mlmodel"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def _recogniser(model: str):
    """A loaded recognition model (Kraken 7: safetensors or the older mlmodel) and a function that reads the
    lines of a Segmentation on an image."""
    from kraken.configs import RecognitionInferenceConfig
    from kraken.tasks import RecognitionTaskModel

    net = RecognitionTaskModel.load_model(model)
    config = net.resolve_config(RecognitionInferenceConfig())
    return lambda im, seg: list(net.predict(im=im, segmentation=seg, config=config))


def recognise_lines(model: str, images: list[str]) -> list[tuple[str, float]]:
    """Read whole line images (each one line) with a model: [(text, mean confidence 0-100)]."""
    from kraken.containers import BBoxLine, Segmentation

    run = _recogniser(model)
    out = []
    for path in images:
        im = Image.open(path).convert("L")
        seg = Segmentation(type="bbox", imagename=path, text_direction="horizontal-lr", script_detection=False,
                           lines=[BBoxLine(id="l0", bbox=(0, 0, im.width, im.height))])
        rec = next(iter(run(im, seg)), None)
        text = unicodedata.normalize("NFC", rec.prediction) if rec else ""
        conf = round(100 * float(np.mean(rec.confidences)), 1) if rec and rec.confidences else None
        out.append((text, conf))
    return out


def train(spec: dict) -> dict:
    """spec: {lines: [png...], out, base?, val_share, seed, epochs?, device?, min_epochs?}. Splits the lines
    (by page when names say so) into training and validation, trains (fine-tunes from `base` when given),
    then measures the character error rate of the best model on the validation lines itself."""
    lines = sorted(spec["lines"])
    rnd = random.Random(spec.get("seed", 7))
    groups: dict[str, list[str]] = {}
    for p in lines:                                       # whole pages go to one side, so validation is unseen pages
        groups.setdefault(Path(p).name[: -len(".png")].rsplit("-", 1)[0], []).append(p)   # p0003-01 → p0003
    keys = sorted(groups)
    rnd.shuffle(keys)
    n_val = max(1, round(len(keys) * spec.get("val_share", 0.15))) if len(keys) > 1 else 0
    val = [p for k in keys[:n_val] for p in groups[k]]
    trn = [p for k in keys[n_val:] for p in groups[k]]
    if not val:                                           # one page only: hold out every seventh line
        val, trn = lines[::7], [p for i, p in enumerate(lines) if i % 7]
    out = Path(spec["out"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "train.txt").write_text("\n".join(trn) + "\n", encoding="utf-8")
    (out / "val.txt").write_text("\n".join(val) + "\n", encoding="utf-8")
    cmd = [_ketos(), "-d", spec.get("device", "auto"), "train", "-f", "path", "-o", str(out / "checkpoints"),
           "-t", str(out / "train.txt"), "-e", str(out / "val.txt"), "-u", "NFC", "--augment",
           "-B", str(spec.get("batch", 16)),
           "--min-epochs", str(spec.get("min_epochs", 5)), "--lag", str(spec.get("lag", 10)),
           "--min-delta", str(spec.get("min_delta", 0.002))]          # stop once gains are under 0.2 points
    if spec.get("epochs"):
        cmd += ["-q", "fixed", "-N", str(spec["epochs"])]
    if spec.get("base"):
        cmd += ["-i", spec["base"], "--resize", "union"]
    log = out / "train.log"
    with log.open("w", encoding="utf-8") as fh:
        rc = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT).returncode
    best = _best_model(out / "checkpoints")
    if rc != 0 or best is None:
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        return {"ok": False, "error": f"ketos train exited {rc}", "log": tail}
    model = out / ("model" + best.suffix)
    shutil.copy2(best, model)
    got = recognise_lines(str(model), val)
    truth = [Path(p[: -len(".png")] + ".gt.txt").read_text(encoding="utf-8").strip() for p in val]
    total = sum(len(t) for t in truth) or 1
    errors = sum(cer(g, t) * len(t) for (g, _), t in zip(got, truth))
    samples = [{"truth": t, "read": g} for (g, _), t in list(zip(got, truth))[:5]]
    return {"ok": True, "model": str(model), "train_lines": len(trn), "val_lines": len(val),
            "val_pages": keys[:n_val], "cer": round(errors / total, 4), "samples": samples}


def evaluate(model: str, lines: list[str]) -> dict:
    """A model's character error rate on line images whose transcription is known (<name>.gt.txt)."""
    got = recognise_lines(model, lines)
    truth = [Path(p[: -len(".png")] + ".gt.txt").read_text(encoding="utf-8").strip() for p in lines]
    total = sum(len(t) for t in truth) or 1
    per = [cer(g, t) for (g, _), t in zip(got, truth)]
    worst = sorted(zip(per, truth, [g for g, _ in got], lines), reverse=True)[:3]
    return {"cer": round(sum(c * len(t) for c, t in zip(per, truth)) / total, 4), "lines": len(lines),
            "samples": [{"truth": t, "read": g} for (g, _), t in list(zip(got, truth))[:3]],
            "worst": [{"line": Path(p).name[: -len(".png")], "cer": round(c, 3), "truth": t, "read": g} for c, t, g, p in worst]}


# --- The book's line model ------------------------------------------------------------------------------

def _pagexml(image: str, size: tuple[int, int], lines: list[list[int]]) -> str:
    """A page and its confirmed lines as PageXML, for ketos segtrain: each box as a line region (a
    parallelogram for a slanted line), its baseline three quarters of the way down (where the letters sit)."""
    from xml.sax.saxutils import quoteattr

    out = []
    for i, b in enumerate(lines):
        x0, y0, x1, y1 = b[:4]
        dy = b[4] if len(b) > 4 else 0
        by = int(y0 + 0.75 * (y1 - y0))
        out.append(f'<TextLine id="l{i}"><Coords points="{x0},{y0} {x1},{y0 + dy} {x1},{y1 + dy} {x0},{y1}"/>'
                   f'<Baseline points="{x0},{by} {x1},{by + dy}"/></TextLine>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<PcGts xmlns="http://schema.primaresearch.org/PAGE/gts/pagecontent/2019-07-15">'
            f'<Page imageFilename={quoteattr(image)} imageWidth="{size[0]}" imageHeight="{size[1]}">'
            f'<TextRegion id="r0"><Coords points="0,0 {size[0]},0 {size[0]},{size[1]} 0,{size[1]}"/>{"".join(out)}</TextRegion></Page></PcGts>\n')


def _match(found: list[list[int]], truth: list[list[int]]) -> tuple[int, int]:
    """(confirmed lines found, found lines matching nothing): a match overlaps by half its height and width
    (of the level boxes around slanted lines)."""
    def level(b):
        d = b[4] if len(b) > 4 else 0
        return [b[0], b[1] + min(0, d), b[2], b[3] + max(0, d)]
    found, truth = [level(b) for b in found], [level(b) for b in truth]

    def ok(a, b):
        h = min(a[3], b[3]) - max(a[1], b[1])
        w = min(a[2], b[2]) - max(a[0], b[0])
        return h > 0.5 * min(a[3] - a[1], b[3] - b[1]) and w > 0.5 * min(a[2] - a[0], b[2] - b[0])
    hit = sum(any(ok(f, t) for f in found) for t in truth)
    extra = sum(not any(ok(f, t) for t in truth) for f in found)
    return hit, extra


def segtrain(spec: dict) -> dict:
    """spec: {pages: [{image, lines}], out, epochs?}. Fine-tunes Kraken's line model on the confirmed
    pages (whole pages held out), then measures it on the held-out pages: lines found, extra lines."""
    import kraken.blla

    out = Path(spec["out"])
    (out / "xml").mkdir(parents=True, exist_ok=True)
    rnd = random.Random(spec.get("seed", 7))
    pages = list(spec["pages"])
    rnd.shuffle(pages)
    n_val = max(1, round(len(pages) * 0.2))
    val, trn = pages[:n_val], pages[n_val:]
    files = {}
    for k, pg in enumerate(pages):
        im = Image.open(pg["image"])
        f = out / "xml" / f"p{k:04d}.xml"
        f.write_text(_pagexml(str(Path(pg["image"]).resolve()), im.size, pg["lines"]), encoding="utf-8")
        files[id(pg)] = str(f)
    (out / "train.txt").write_text("\n".join(files[id(p)] for p in trn) + "\n", encoding="utf-8")
    (out / "val.txt").write_text("\n".join(files[id(p)] for p in val) + "\n", encoding="utf-8")
    base = Path(kraken.blla.__file__).with_name("blla.mlmodel")
    cmd = [_ketos(), "-d", spec.get("device", "auto"), "segtrain", "-f", "page", "-i", str(base), "--resize", "union",
           "-o", str(out / "checkpoints"), "-t", str(out / "train.txt"), "-e", str(out / "val.txt"),
           "-q", "early", "--min-epochs", "10", "--lag", "8", "--augment"]
    if spec.get("epochs"):
        cmd[cmd.index("-q") + 1] = "fixed"
        cmd += ["-N", str(spec["epochs"])]
    log = out / "train.log"
    with log.open("w", encoding="utf-8") as fh:
        rc = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT).returncode
    best = _best_model(out / "checkpoints")
    if best is None:
        ckpts = sorted((out / "checkpoints").glob("*.ckpt"), key=lambda p: p.stat().st_mtime)
        if ckpts:                                          # convert the newest checkpoint ourselves
            subprocess.run([_ketos(), "convert", "-o", str(out / "checkpoints" / "best.safetensors"), str(ckpts[-1])],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            best = _best_model(out / "checkpoints")
    if best is None:
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        return {"ok": False, "error": f"ketos segtrain exited {rc}", "log": tail}
    model = out / ("model" + best.suffix)
    shutil.copy2(best, model)
    run = _line_model(str(model))
    hit = total = extra = 0
    for pg in val:
        found = detect_lines(run, Image.open(pg["image"]).convert("L"))
        h, e = _match(found, pg["lines"])
        hit, extra, total = hit + h, extra + e, total + len(pg["lines"])
    return {"ok": True, "model": str(model), "train_pages": len(trn), "val_pages": len(val),
            "val_lines": total, "found": hit, "extra": extra, "recall": round(hit / max(1, total), 3)}


# --- Reading -----------------------------------------------------------------------------------------


def read(model: str, jobs: list[dict]) -> dict:
    """[{image, lines?}]: lines found (unless given) and read; per page [{text, conf, bbox}]."""
    from kraken.containers import BBoxLine, Segmentation

    run = _recogniser(model)
    lines_of = _finder(jobs)
    pages = []
    for j in jobs:
        im = Image.open(j["image"]).convert("L")
        boxes = lines_of(j)
        if any(len(b) > 4 for b in boxes):                 # slanted lines: each read from its image sheared level
            recs = []
            for b in boxes:
                li = line_image(im, b)
                one = Segmentation(type="bbox", imagename=j["image"], text_direction="horizontal-lr", script_detection=False,
                                   lines=[BBoxLine(id="l0", bbox=(0, 0, li.width, li.height))])
                recs.append(next(iter(run(li, one)), None))
        else:
            seg = Segmentation(type="bbox", imagename=j["image"], text_direction="horizontal-lr", script_detection=False,
                               lines=[BBoxLine(id=f"l{i}", bbox=tuple(b)) for i, b in enumerate(boxes)])
            recs = run(im, seg) if boxes else []
        lines = []
        for b, rec in zip(boxes, recs):
            if rec is None:
                continue
            conf = round(100 * float(np.mean(rec.confidences)), 1) if rec.confidences else None
            d = b[4] if len(b) > 4 else 0                  # bbox: the level box around it; line: the slanted box
            lines.append({"text": unicodedata.normalize("NFC", rec.prediction).strip(), "conf": conf,
                          "bbox": [b[0], b[1] + min(0, d), b[2], b[3] + max(0, d)], **({"line": list(b)} if d else {})})
        pages.append({"image": j["image"], "lines": lines})
    return {"pages": pages}


def main(argv: list[str]) -> None:
    cmd, args = argv[0], argv[1:]
    if cmd == "segment":
        res = segment(json.loads(Path(args[0]).read_text(encoding="utf-8")))
    elif cmd == "rule":
        res = rule(json.loads(Path(args[0]).read_text(encoding="utf-8")))
    elif cmd == "crop":
        res = crop(json.loads(Path(args[0]).read_text(encoding="utf-8")))
    elif cmd == "pracalit":
        res = pracalit(args[0], args[1])
    elif cmd == "train":
        res = train(json.loads(Path(args[0]).read_text(encoding="utf-8")))
    elif cmd == "read":
        res = read(args[0], json.loads(Path(args[1]).read_text(encoding="utf-8")))
    elif cmd == "segtrain":
        res = segtrain(json.loads(Path(args[0]).read_text(encoding="utf-8")))
    elif cmd == "evaluate":
        res = evaluate(args[0], json.loads(Path(args[1]).read_text(encoding="utf-8")))
    else:
        raise SystemExit(f"unknown command {cmd!r}")
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
