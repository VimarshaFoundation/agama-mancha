"""A recognition model for a scribe's hand, trained on what people transcribed (handwritten text recognition).

No OCR engine reads an old manuscript hand, so its first pages are transcribed by people. This module
turns those pages into training data, trains a model for that hand, and reads the remaining pages with
it, as a machine reading that Proofreading shows like any engine's (`htr-vNNN`):

1. **lines**: each page's text lines are found on the image (htr_worker.find_lines) and paired, in
   order, with the saved transcription's lines: folio marks ([1v]) and marginal additions are not
   lines of the main text, and a line with a gap ([…], [3]) teaches nothing reliable, so it is left out.
   A page whose count of lines differs from the image's is reported and skipped, never guessed.
2. **base** (once per machine): the Pracalit ground truth (O'Neill and Hill 2022, Nepalese manuscripts,
   CC BY 4.0) converted to Devanagari, for a model that already knows the script family.
3. **train**: fine-tune the base (or train from scratch) on the book's lines; whole pages are held out
   for validation, and the character error rate on them is measured and kept with the model.
4. **read**: the pages nobody has saved yet, read with the book's latest model.

Kraken (Apache-2.0) runs in its own environment (`uv run --isolated --with kraken==…`), so its pinned
dependencies never change the project's. Models and line images are derived from the texts: they stay
in data/ (never in git), like everything else made from them.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .assemble import FOLIO
from .catalog import Work, data_dir
from .engines.base import Engine, OcrResult
from .patterns import gt_paths

KRAKEN = "kraken==7.3"
PYTHON = "3.12"
WORKER = Path(__file__).with_name("htr_worker.py")
PRACALIT = {"url": "https://zenodo.org/api/records/6967421/files/export_job_3435367.zip/content",
            "md5": "76d464a6b656482b7c0594c0cb37fb18", "doi": "10.5281/zenodo.6967421",
            "credit": "O'Neill, A. (2022). OCR model for Pracalit for Sanskrit and Newar MSS 16th to 19th C., "
                      "Ground Truth. Zenodo. CC BY 4.0."}
GAP = re.compile(r"\[\s*(?:…|\.\.\.|\d+)\s*\]")
NUMERAL_ONLY = re.compile(r"^\s*[०-९0-9][०-९0-9.\s]*$")       # a folio number in the margin, not "॥"


def htr_dir() -> Path:
    return data_dir() / "htr"


def book_dir(work: Work) -> Path:
    return work.workdir / "htr"


def worker(*args: str, timeout: int | None = None) -> dict:
    """Run a worker command in Kraken's own environment; its last stdout line is the JSON result."""
    cmd = ["uv", "run", "--quiet", "--isolated", "--no-project", "--python", PYTHON, "--with", KRAKEN,
           "python", "-I", str(WORKER), *args]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           env=os.environ | {"PYTHONWARNINGS": "ignore"})
    finally:
        for a in args:                                     # the job files made for this call
            if a.endswith(".json") and Path(a).name.startswith("amocr-htr-"):
                Path(a).unlink(missing_ok=True)
    last = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
    if p.returncode != 0 or not last:
        tail = "\n".join((p.stderr or p.stdout).strip().splitlines()[-12:])
        raise SystemExit(f"the recognition worker failed ({args[0]}):\n{tail}")
    return json.loads(last[-1])


def _jobs_file(obj) -> str:
    fd, path = tempfile.mkstemp(prefix="amocr-htr-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)
    return path


# --- 1. Training lines from transcribed pages -------------------------------------------------------

def text_lines(saved: str) -> list[str] | None:
    """The main text's lines of a saved page, in order, as they will be paired with line images: folio
    marks and marginal additions left out, ⟨unclear⟩ letters kept without their brackets. None for a line
    with a gap (the page can still be paired; that line is then not used)."""
    out: list[str | None] = []
    for raw in saved.splitlines():
        t = raw.strip()
        if not t or FOLIO.match(t) or t.startswith("[margin:") or NUMERAL_ONLY.match(t):
            continue                                       # folio marks, margins, a folio number on its own
        out.append(None if GAP.search(t) else re.sub(r"\s+", " ", t.replace("⟨", "").replace("⟩", "")).strip())
    return out


def _saved_pages(work: Work) -> list[int]:
    return sorted(int(p.stem[1:]) for p in work.gt_dir.glob("p[0-9][0-9][0-9][0-9].txt")) if work.gt_dir.exists() else []


def line_models_dir(work: Work) -> Path:
    return book_dir(work) / "linemodels"


def latest_line_model(work: Work) -> tuple[str, Path] | None:
    d = line_models_dir(work)
    vs = sorted(v for v in d.glob("v[0-9][0-9][0-9]") if _model_file(v)) if d.exists() else []
    return (vs[-1].name, _model_file(vs[-1])) if vs else None


def page_job(work: Work, page: int, image_of) -> dict:
    """What the worker needs to find a page's lines: the lines a person confirmed, else the book's line
    model, else (neither given) the ink profile."""
    from . import pagelines

    job = {"image": str(image_of(page))}
    confirmed = pagelines.confirmed(work, page)
    if confirmed:
        job["lines"] = confirmed
    else:
        lm = latest_line_model(work)
        if lm:
            job["segmodel"] = str(lm[1])
    return job


def make_lines(work: Work, image_of, log=print) -> dict:
    """Line images and transcriptions for every saved page whose lines can be paired one to one."""
    pages = _saved_pages(work)
    out = book_dir(work) / "lines"
    if out.exists():
        shutil.rmtree(out)                                 # rebuilt from the current saved text, every time
    out.mkdir(parents=True)
    if not pages:
        return {"pages": 0, "paired": [], "mismatched": {}, "lines": 0, "skipped_lines": 0}
    jobs_in = {p: page_job(work, p, image_of) for p in pages}
    images = {p: j["image"] for p, j in jobs_in.items()}
    found = {r["image"]: r["lines"] for r in worker("segment", _jobs_file(list(jobs_in.values())))["pages"]}
    jobs, paired, mismatched, skipped = [], [], {}, 0
    for p in pages:
        gt, meta = gt_paths(work, p)
        if meta.exists() and json.loads(meta.read_text(encoding="utf-8")).get("status") in ("problem", "notext"):
            continue
        texts = text_lines(gt.read_text(encoding="utf-8"))
        boxes = found[images[p]]
        if not texts:
            continue
        if len(texts) != len(boxes):
            mismatched[p] = {"transcribed": len(texts), "on_image": len(boxes)}
            continue
        lines = [{"bbox": b, "text": t, "name": f"p{p:04d}-{i + 1:02d}"} for i, (b, t) in enumerate(zip(boxes, texts)) if t]
        skipped += sum(t is None for t in texts)
        jobs.append({"image": images[p], "out_dir": str(out), "lines": lines})
        paired.append(p)
    n = worker("crop", _jobs_file(jobs))["lines"] if jobs else 0
    rep = {"pages": len(pages), "paired": paired, "mismatched": mismatched, "lines": n, "skipped_lines": skipped}
    (book_dir(work) / "lines.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return rep


# --- 2. The base model (once per machine) -----------------------------------------------------------

def _download(url: str, dest: Path, md5: str, log=print) -> None:
    if dest.exists() and hashlib.md5(dest.read_bytes()).hexdigest() == md5:
        return
    log(f"downloading {url} …")
    tmp = dest.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": f"agama-mancha/{__version__}"})
    with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as fh:
        shutil.copyfileobj(r, fh, 1 << 20)
    if hashlib.md5(tmp.read_bytes()).hexdigest() != md5:
        tmp.unlink()
        raise SystemExit(f"{url}: the download doesn't match its checksum; try again")
    tmp.replace(dest)


def _model_file(d: Path) -> Path | None:
    """The trained model in a model folder (model.safetensors, or model.mlmodel); model.json is its record."""
    m = [f for f in sorted(d.glob("model.*")) if f.suffix in (".safetensors", ".mlmodel")] if d.exists() else []
    return m[0] if m else None


def base_model() -> Path | None:
    return _model_file(htr_dir() / "base")


def train_base(epochs: int | None = None, log=print) -> dict:
    """The Pracalit ground truth → Devanagari lines → a base model (hours on a Mac; once per machine)."""
    root = htr_dir() / "pracalit"
    root.mkdir(parents=True, exist_ok=True)
    z = root / "pracalit.zip"
    _download(PRACALIT["url"], z, PRACALIT["md5"], log)
    src = root / "pages"
    if not src.exists():
        with zipfile.ZipFile(z) as zf:
            for m in zf.namelist():                        # only plain relative paths
                if m.startswith("/") or ".." in Path(m).parts:
                    raise SystemExit(f"unexpected path in the archive: {m}")
            zf.extractall(src)
    lines = root / "lines"
    if not any(lines.glob("*.png")):
        r = worker("pracalit", str(src), str(lines))
        log(f"Pracalit: {r['lines']} lines from {r['pages']} pages, in Devanagari")
    out = htr_dir() / "base"
    res = worker("train", _jobs_file({"lines": [str(p) for p in sorted(lines.glob("*.png"))], "out": str(out),
                                      "val_share": 0.1, **({"epochs": epochs} if epochs else {})}))
    if not res.get("ok"):
        raise SystemExit(res.get("error", "training failed") + "\n" + "\n".join(res.get("log", [])))
    info = res | {"date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "data": PRACALIT, "kraken": KRAKEN}
    (out / "model.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


# --- 3. The book's model --------------------------------------------------------------------------------

def models_dir(work: Work) -> Path:
    return book_dir(work) / "models"


def latest_model(work: Work) -> tuple[str, Path] | None:
    """('v003', path to the model file) for the book's newest trained model."""
    vs = sorted(d for d in models_dir(work).glob("v[0-9][0-9][0-9]") if _model_file(d)) if models_dir(work).exists() else []
    return (vs[-1].name, _model_file(vs[-1])) if vs else None


def train(work: Work, image_of, base: bool = True, epochs: int | None = None, log=print) -> dict:
    rep = make_lines(work, image_of, log)
    if rep["lines"] < 20:
        raise SystemExit(f"{work.id}: {rep['lines']} lines can be paired so far (from {len(rep['paired'])} pages); "
                         "transcribe a few more pages first (about 100 lines is a useful start)"
                         + (f"; pages whose line count differs from the image: {sorted(rep['mismatched'])}" if rep["mismatched"] else ""))
    bm = base_model() if base else None
    prev = latest_model(work)
    out = models_dir(work) / f"v{int(prev[0][1:]) + 1 if prev else 1:03d}"
    lines = sorted(str(p) for p in (book_dir(work) / "lines").glob("*.png"))
    res = worker("train", _jobs_file({"lines": lines, "out": str(out), "val_share": 0.15,
                                      **({"base": str(bm)} if bm else {}), **({"epochs": epochs} if epochs else {})}))
    if not res.get("ok"):
        raise SystemExit(res.get("error", "training failed") + "\n" + "\n".join(res.get("log", [])))
    info = res | {"version": out.name, "book": work.id, "base": str(bm) if bm else None, "pages": rep["paired"],
                  "mismatched": rep["mismatched"], "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "kraken": KRAKEN}
    (out / "model.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


# --- 4. Reading pages: an engine like the others --------------------------------------------------------

def pick_model(work: Work, which: str | None = None) -> tuple[str, Path]:
    """('v003', path) for the book's latest model (or a given vNNN), or ('base', path) for the base model
    for Nepalese hands, which reads a manuscript before any of it has been trained on."""
    if which == "base":
        bm = base_model()
        if not bm:
            raise SystemExit("no base model on this machine: `amocr htr-base` (hours), or copy data/htr/base from a machine that has one")
        return "base", bm
    if which:
        f = _model_file(models_dir(work) / which)
        if not f:
            raise SystemExit(f"{work.id} has no model {which}; trained: "
                             + (", ".join(sorted(d.name for d in models_dir(work).glob('v*'))) or "none"))
        return which, f
    got = latest_model(work)
    if not got:
        raise SystemExit(f"{work.id} has no trained model yet: `amocr htr {work.id} train`, or read with the base "
                         f"model: `amocr htr {work.id} read --model base`")
    return got


def check(work: Work, image_of, which: str | None = None, log=print) -> dict:
    """How well a model reads this book: its character error rate on every line people have transcribed
    (paired as for training). For a book model, its training lines are included, so the figure flatters
    it; the error rate on unseen pages is the one printed at training."""
    rep = make_lines(work, image_of, log)
    lines = sorted(str(p) for p in (book_dir(work) / "lines").glob("*.png"))
    if not lines:
        raise SystemExit(f"{work.id}: no transcribed lines can be paired yet"
                         + (f" (pages whose line count differs from the image: {sorted(rep['mismatched'])})" if rep["mismatched"] else ""))
    version, model = pick_model(work, which)
    trained_on = set()
    if version != "base":
        info = json.loads((model.parent / "model.json").read_text(encoding="utf-8"))
        trained_on = {f"p{p:04d}" for p in info.get("pages", [])} - set(info.get("val_pages", []))
    unseen = [p for p in lines if Path(p).name.split("-")[0] not in trained_on]
    res = worker("evaluate", str(model), _jobs_file(unseen or lines))
    return res | {"model": version, "pages": rep["paired"], "mismatched": rep["mismatched"],
                  "unseen_only": bool(unseen), "all_lines": len(lines)}


def parse_counts(spec: str) -> dict[int, list[int]]:
    """Lines per leaf, by page: "3-22:5+5, 23:5+4, 92:1+3, 94:1+0" (a range of pages, then each leaf's
    count, top to bottom) -> {3: [5, 5], ..., 23: [5, 4], ...}. A later entry overrides an earlier one."""
    out: dict[int, list[int]] = {}
    for part in re.split(r"[,\s]+", spec.strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?:(\d+(?:\+\d+)*)", part)
        if not m:
            raise ValueError(f"{part!r}: write PAGE:COUNT+COUNT or FIRST-LAST:COUNT+COUNT, e.g. 3-22:5+5")
        a, b = int(m[1]), int(m[2] or m[1])
        if b < a:
            raise ValueError(f"{part!r}: the range runs backwards")
        counts = [int(x) for x in m[3].split("+")]
        if not any(counts) or max(counts) > 40:
            raise ValueError(f"{part!r}: counts must be lines per leaf (1 to 40)")
        for pg in range(a, b + 1):
            out[pg] = counts
    return out


def propose(work: Work, image_of, counts: dict[int, list[int]], who: str = "Claude", log=print) -> dict:
    """Proposed lines for pages whose lines per leaf were counted: placed by even ruling (htr_worker.
    rule_lines), saved as lines-proposed.json for a person to check in Proofread → Lines. Pages whose
    lines a person has already confirmed are left alone."""
    from . import pagelines

    todo = [p for p in sorted(counts) if not pagelines.confirmed(work, p)]
    skipped = sorted(set(counts) - set(todo))
    jobs = [{"image": str(image_of(p)), "counts": counts[p]} for p in todo]
    done = {}
    for i in range(0, len(jobs), 10):
        res = worker("rule", _jobs_file(jobs[i:i + 10]))["pages"]
        for p, pg in zip(todo[i:i + 10], res):
            note = "lines per leaf counted by " + who + ": " + "+".join(map(str, counts[p]))
            pagelines.save_proposed(work, p, pg["lines"], who, note)
            done[p] = len(pg["lines"])
            log(f"p{p}: {len(pg['lines'])} lines proposed ({'+'.join(map(str, counts[p]))}), "
                f"{sum(len(b) > 4 for b in pg['lines'])} slanted")
    return {"proposed": done, "skipped_confirmed": skipped}


def segtrain(work: Work, image_of, epochs: int | None = None, log=print) -> dict:
    """The book's own line model, from the pages whose lines a person confirmed (Proofread → Lines)."""
    from . import pagelines

    pages = pagelines.pages_with_lines(work)
    if len(pages) < 5:
        raise SystemExit(f"{work.id}: lines confirmed on {len(pages)} pages so far; confirm at least 5 "
                         "(10 to 20 is better) in Proofread → Lines, then train the line model")
    prev = latest_line_model(work)
    out = line_models_dir(work) / f"v{int(prev[0][1:]) + 1 if prev else 1:03d}"
    jobs = [{"image": str(image_of(p)), "lines": pagelines.confirmed(work, p)} for p in pages]
    res = worker("segtrain", _jobs_file({"pages": jobs, "out": str(out), **({"epochs": epochs} if epochs else {})}))
    if not res.get("ok"):
        raise SystemExit(res.get("error", "training failed") + "\n" + "\n".join(res.get("log", [])))
    info = res | {"version": out.name, "book": work.id, "pages": pages, "kraken": KRAKEN,
                  "date": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (out / "model.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


class HTR(Engine):
    """A model run on page images (the book's own, or the base model); lines found as for training."""

    name = "htr"

    def __init__(self, work: Work, which: str | None = None):
        self.model_version, self.model = pick_model(work, which)
        meta = self.model.parent / "model.json"
        self.info = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}

    def version(self) -> str:
        return self.model_version

    def config(self) -> dict:
        return {"model": self.model_version, "cer": self.info.get("cer"), "kraken": KRAKEN,
                "base": "pracalit" if self.info.get("base") else None}

    def run(self, image: Path) -> OcrResult:
        return self.run_many([image])[0]

    def run_many(self, images: list[Path]) -> list[OcrResult]:
        return self.read_jobs([{"image": str(i)} for i in images])

    def read_pages(self, work: Work, pages: list[int], image_of) -> list[OcrResult]:
        """Pages of the book, each with its lines found the best way it has (page_job)."""
        return self.read_jobs([page_job(work, p, image_of) for p in pages])

    def read_jobs(self, jobs: list[dict]) -> list[OcrResult]:
        import time

        t0 = time.time()
        res = worker("read", str(self.model), _jobs_file(jobs))["pages"]
        per = round((time.time() - t0) / max(1, len(jobs)), 1)
        out = []
        for pg in res:
            lines = pg["lines"]
            confs = [ln["conf"] for ln in lines if ln.get("conf") is not None]
            out.append(OcrResult(text="\n".join(ln["text"] for ln in lines), confidence=round(sum(confs) / len(confs), 1) if confs else None,
                                 engine=self.name, engine_version=self.model_version, config=self.config(), lines=lines, seconds=per))
        return out
