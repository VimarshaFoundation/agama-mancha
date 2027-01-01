"""Volunteer operations: add/fetch a book, export results, push to and pull from Proton Drive.

Shared-drive layout in the material folder, next to the originals' tree:

  <material folder>/<path of the original>/<book>.amocr/
    book.json                 id, source fingerprint, per-page status and credits
    book.txt                  best text of every page, in order
    pages/p0231/<result>.json one file per engine result (text, regions, confidence, operator)
    pages/p0231/<result>.txt
    groundtruth/p0231.txt     human-verified page text, if any
"""

from __future__ import annotations

import json
import os
import posixpath
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from . import config as cfgmod
from .catalog import Work, book_id, data_dir, load_works, sha256_of
from .pages import inventory, read_jsonl, write_jsonl
from .proton import Proton, ProtonError, mirror_dir, results_root

# Which result stands for a page in book.txt, best first.
PREFERENCE = ["groundtruth", "claude-code-correct", "claude-code-direct", "tesseract-"]  # any Tesseract models


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def add(pdf: Path, title: str | None = None, remote: str | None = None, restricted: bool = False,
        languages: list[str] | None = None, move: bool = False) -> Work:
    """Register a PDF. The id comes from its checksum, so every volunteer gets the same id."""
    sha = sha256_of(pdf)
    wid = book_id(sha)
    existing = load_works().get(wid)
    work = existing or Work(id=wid, title=title or pdf.stem, languages=languages or ["san", "hin"], sha256=sha,
                            source_name=pdf.name, remote=remote, restricted=restricted)
    if existing and remote and not existing.remote:
        work.remote = remote
    if restricted:
        work.restricted = True
    work.source.parent.mkdir(parents=True, exist_ok=True)
    if not work.source.exists():
        (shutil.move if move else shutil.copy2)(pdf, work.source)
    if work.origin == "book":
        work.save()
    inv = work.workdir / "inventory.jsonl"
    if not inv.exists():
        write_jsonl(inventory(work.source), inv)
    return work


def best_label(page_dir: Path, has_gt: bool) -> str | None:
    if has_gt:
        return "groundtruth"
    labels = sorted(f.stem for f in (page_dir / "ocr").glob("*.json"))
    for pref in PREFERENCE[1:]:
        for label in labels:
            if label.startswith(pref):
                return label
    return labels[0] if labels else None


def page_status(work: Work) -> dict[int, dict]:
    n = len(read_jsonl(work.workdir / "inventory.jsonl"))
    out = {}
    for p in range(1, n + 1):
        d = work.page_dir(p)
        results = []
        for f in sorted((d / "ocr").glob("*.json")):
            rec = json.loads(f.read_text(encoding="utf-8"))
            results.append({"label": f.stem, "operator": rec.get("operator", ""), "created": rec.get("created", "")})
        gt = (work.gt_dir / f"p{p:04d}.txt").exists()
        meta = work.gt_dir / f"p{p:04d}.meta.json"
        review = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else None
        out[p] = {"results": results, "groundtruth": gt, "review": review, "best": best_label(d, gt)}
    return out


def export(work: Work) -> Path:
    """Build the shareable folder for this book under data/works/<id>/export/<stem>.amocr."""
    out = work.workdir / "export" / f"{work.stem}.amocr"
    if out.exists():
        shutil.rmtree(out)
    (out / "pages").mkdir(parents=True)
    status = page_status(work)
    parts = []
    for p, st in status.items():
        src = work.page_dir(p) / "ocr"
        if st["results"]:
            dst = out / "pages" / f"p{p:04d}"
            dst.mkdir()
            for f in src.glob("*.*"):
                if f.suffix in (".json", ".txt"):
                    shutil.copy2(f, dst / f.name)
        for name, ext in (("lines.json", "json"), ("lines-history.jsonl", "history.jsonl"),   # confirmed line positions
                          ("lines-proposed.json", "proposed.json")):                       # and proposed ones
            f = work.page_dir(p) / name
            if f.exists():
                (out / "lines").mkdir(exist_ok=True)
                shutil.copy2(f, out / "lines" / f"p{p:04d}.{ext}")
        gt = work.gt_dir / f"p{p:04d}.txt"
        if gt.exists():
            (out / "groundtruth").mkdir(exist_ok=True)
            for f in work.gt_dir.glob(f"p{p:04d}.*"):
                shutil.copy2(f, out / "groundtruth" / f.name)
        best = st["best"]
        if best == "groundtruth":
            text = gt.read_text(encoding="utf-8")
        elif best:
            text = (src / f"{best}.txt").read_text(encoding="utf-8")
        else:
            text = "[not yet OCR'd]\n"
        parts.append(f"=== page {p} ({best or 'none'}) ===\n{text.rstrip()}\n")
    (out / "book.txt").write_text("\n".join(parts), encoding="utf-8")
    units = work.workdir / "units"
    if units.exists():      # assembled builds (amocr assemble); each is written once and never changed
        shutil.copytree(units, out / "units")
    meta = {
        "id": work.id, "title": work.title, "sha256": work.sha256, "source_name": work.source_name,
        "remote": work.remote, "languages": work.languages, "restricted": work.restricted,
        "amocr_version": __version__, "updated": now(), "updated_by": cfgmod.load().operator,
        "pages_total": len(status),
        "pages_done": {
            "any": sum(1 for s in status.values() if s["results"]),
            "claude": sum(1 for s in status.values() if any(r["label"].startswith("claude") for r in s["results"])),
            "groundtruth": sum(1 for s in status.values() if s["groundtruth"]),
        },
        "pages": {str(p): s for p, s in status.items() if s["results"] or s["groundtruth"]},
    }
    (out / "book.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def merge_in(work: Work, folder: Path) -> dict[str, int]:
    """Copy results from a downloaded .amocr folder into local storage. Never overwrites local files."""
    counts = {"results": 0, "groundtruth": 0, "kept_local": 0, "lines": 0}
    for f in sorted((folder / "pages").glob("p*/*.*")):
        page = int(f.parent.name[1:])
        dst = work.page_dir(page) / "ocr" / f.name
        if dst.exists():
            counts["kept_local"] += f.suffix == ".json" and dst.read_bytes() != f.read_bytes()
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        counts["results"] += f.suffix == ".json"
    for f in sorted((folder / "groundtruth").glob("p*.*")):
        dst = work.gt_dir / f.name
        if dst.exists():
            counts["kept_local"] += dst.read_bytes() != f.read_bytes()
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        counts["groundtruth"] += f.suffix == ".txt"
    for f in sorted((folder / "lines").glob("p[0-9]*.*")):               # confirmed line positions
        page = int(f.name[1:5])
        name = ("lines-proposed.json" if f.name.endswith(".proposed.json") else "lines-history.jsonl"
                if f.name.endswith(".history.jsonl") else "lines.json")
        dst = work.page_dir(page) / name
        if dst.exists():
            counts["kept_local"] += dst.read_bytes() != f.read_bytes()
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        counts["lines"] += dst.name == "lines.json"
    return counts


def _proton() -> tuple[Proton, cfgmod.Config]:
    cfg = cfgmod.load()
    if not cfg.proton_root:
        raise SystemExit("team folder not set; run `amocr init --proton-root \"/shared-with-me/<team folder>\"`")
    _need_material(cfg)
    cfgmod.apply_proton_store(cfg)
    try:
        return Proton(cfg.proton_bin, write_root=results_root(cfg.proton_root, cfg.material)), cfg
    except ProtonError as e:
        raise SystemExit(str(e)) from None


LOCAL_FOLDER = "Added from files"


def remote_results(work: Work) -> str:
    """The book's folder in the material folder: beside its PDF's place in the library tree, or, for a
    book added from a file (a manuscript from a microfilm, say), under "Added from files", so its
    transcriptions are backed up like any other book's."""
    if not work.remote:
        cfg = cfgmod.load()
        _need_material(cfg)
        # Named like the book's export folder (export() → <stem>.amocr), which is what an upload creates.
        return posixpath.join(results_root(cfg.proton_root, cfg.material), LOCAL_FOLDER, f"{work.stem}.amocr")
    return _mirror(work.remote, cfgmod.load())


def push_source(work: Work) -> str | None:
    """A book added from a file has no copy of its PDF on Proton: upload it once, beside the book's
    folder, under its original name. Returns where, or None when there was nothing to do."""
    if work.remote or not work.source.exists():
        return None
    pd, _ = _proton()
    parent = posixpath.dirname(remote_results(work))
    tmp = Path(tempfile.mkdtemp(dir=work.workdir))
    try:
        pdf = tmp / (Path(work.source_name).name if work.source_name else f"{work.id}.pdf")
        try:
            os.link(work.source, pdf)                    # no copy of a large PDF when a hard link will do
        except OSError:
            shutil.copy2(work.source, pdf)
        pd.mkdir_p(parent)
        pd.upload(pdf, parent)
    except ProtonError as e:
        raise SystemExit(str(e)) from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return posixpath.join(parent, pdf.name)


def _need_material(cfg: cfgmod.Config) -> None:
    # Without it the write root would be the library itself; never guess.
    if not cfg.material.strip():
        raise SystemExit('material folder not set; run `amocr init --material "/shared-with-me/<material folder>"` '
                         "(ask the coordinator which folder; see docs/drive-setup.md)")


def _mirror(remote_pdf: str, cfg: cfgmod.Config) -> str:
    _need_material(cfg)
    try:
        if cfg.own_folder and remote_pdf.startswith(cfg.own_folder + "/"):   # its results go under its name
            return mirror_dir(remote_pdf, cfg.own_folder, posixpath.join(results_root(cfg.proton_root, cfg.material), cfg.own_name))
        return mirror_dir(remote_pdf, cfg.proton_root, cfg.material)
    except ValueError as e:
        raise SystemExit(str(e)) from None


def fetch(remote_pdf: str, title: str | None = None, restricted: bool = False) -> tuple[Work, dict]:
    pd, cfg = _proton()
    _mirror(remote_pdf, cfg)  # fail early if outside the team folder
    tmp = Path(tempfile.mkdtemp(dir=data_dir()))
    try:
        pd.download(remote_pdf, tmp)
        got = tmp / posixpath.basename(remote_pdf)
        if not got.exists():
            raise SystemExit(f"download of {remote_pdf} produced no file")
        work = add(got, title=title, remote=remote_pdf, restricted=restricted, move=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return work, pull(work)


def _seen_path(work: Work) -> Path:
    return work.workdir / "proton-seen.json"


def _seen(work: Work) -> str | None:
    try:
        return json.loads(_seen_path(work).read_text(encoding="utf-8")).get("book_json")
    except (OSError, ValueError):
        return None


def _mark_seen(work: Work, book_json: Path) -> None:
    import hashlib

    _seen_path(work).write_text(json.dumps({"book_json": hashlib.sha256(book_json.read_bytes()).hexdigest(),
                                            "at": now()}), encoding="utf-8")


def pull(work: Work) -> dict:
    """Bring down results other volunteers already pushed for this book. Every push rewrites the
    folder's book.json (its "updated" time), so only that small file is fetched first: if it is the one
    this machine last pushed or pulled, nobody else has pushed and the whole folder (~1,900 files, about
    ten minutes for the Proton tool) isn't downloaded again."""
    import hashlib

    pd, _ = _proton()
    remote = remote_results(work)
    if not pd.exists(remote):
        return {"remote": "none yet"}
    tmp = Path(tempfile.mkdtemp(dir=data_dir()))
    try:
        seen = _seen(work)
        if seen:
            try:
                pd.download(posixpath.join(remote, "book.json"), tmp / "head")
                head = next((tmp / "head").rglob("book.json"), None)
            except ProtonError:
                head = None                          # can't tell: download the whole folder, as before
            if head and hashlib.sha256(head.read_bytes()).hexdigest() == seen:
                return {"results": 0, "groundtruth": 0, "kept_local": 0, "unchanged": True}
        pd.download(remote, tmp / "all")
        folder = tmp / "all" / posixpath.basename(remote)
        out = merge_in(work, folder)
        if (folder / "book.json").exists():
            _mark_seen(work, folder / "book.json")
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _manifest_path(work: Work) -> Path:
    return work.workdir / "pushed.json"


def _digests(folder: Path) -> dict[str, str]:
    import hashlib

    return {f.relative_to(folder).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(folder.rglob("*")) if f.is_file()}


def push(work: Work, full: bool = False) -> str:
    """Upload this book's folder to the material folder. Only files that changed since this machine's
    last push go up (into the same folder, merged; nothing is deleted on Proton): a first push sends
    ~1,900 files of a 460-page book, one by one, which takes the Proton tool tens of minutes, while a
    day's proofreading changes a few dozen. `full` sends everything again."""
    pd, _ = _proton()
    if not cfgmod.load().operator:
        raise SystemExit("set your name first so pages are credited: `amocr init --operator \"Your Name\"`")
    remote = remote_results(work)
    local = export(work)
    parent = posixpath.dirname(remote)
    now = _digests(local)
    try:
        before = {} if full else json.loads(_manifest_path(work).read_text(encoding="utf-8")).get("files", {})
    except (OSError, ValueError):
        before = {}
    changed = [rel for rel, h in now.items() if before.get(rel) != h]
    if not changed:
        return f"{remote} (nothing changed)"
    tmp = Path(tempfile.mkdtemp(dir=work.workdir))
    try:
        if before:                                  # only the changed files, laid out as in the full folder
            up = tmp / local.name
            for rel in changed:
                (up / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(local / rel, up / rel)
        else:
            up = local
        pd.mkdir_p(parent)
        pd.upload(up, parent)
    except ProtonError as e:
        raise SystemExit(str(e)) from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _manifest_path(work).write_text(json.dumps({"remote": remote, "files": now}, indent=0), encoding="utf-8")
    _mark_seen(work, local / "book.json")             # Proton now has this book.json: the next pull can skip
    return f"{remote} ({len(changed)} of {len(now)} files)"
