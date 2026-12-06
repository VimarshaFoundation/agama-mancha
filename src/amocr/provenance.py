"""Where a passage of an assembled book comes from, for the reader: the build it was assembled in, the
pages and lines it was read from, how far each page has come (draft, proofread, validated) and who
took it there, whether a page has changed since the build, and how many logged corrections touch its
lines (amocr.corrections). Worked out from the page files each time; nothing is stored.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .catalog import Work


def _meta(work: Work, page: int) -> dict:
    m = work.gt_dir / f"p{page:04d}.meta.json"
    try:
        return json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}
    except (OSError, ValueError):
        return {}


def _last_saved(work: Work, page: int) -> str | None:
    from . import history

    vs = history.load(work, page)
    return vs[-1].get("at") if vs else _meta(work, page).get("saved")


@lru_cache(maxsize=64)
def _build_info(path: str, mtime: float) -> dict:
    try:
        return json.loads((Path(path) / "build.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def for_units(work: Work, units: list[dict], build_dir: Path | None = None) -> tuple[dict | None, dict[str, dict]]:
    """(the build, {unit id: its provenance}) for units of one assembled book: of the given build, else
    the latest."""
    from . import corrections, ladder
    from .assemble import latest_build

    b = Path(build_dir) if build_dir else latest_build(work)
    build = None
    if b:
        info = _build_info(str(b), (b / "build.json").stat().st_mtime if (b / "build.json").exists() else 0)
        build = {"name": b.name, "date": info.get("date"), "by": info.get("by")}
    built = (build or {}).get("date") or ""
    touched: dict[tuple[int, int], int] = {}
    for e in corrections.entries(work):
        if e.get("n") and e.get("kind") != "status":
            touched[(e["page"], e["n"])] = touched.get((e["page"], e["n"]), 0) + 1
    pages: dict[int, dict] = {}
    out = {}
    for u in units:
        lines = [ln for ln in (u.get("lines") or []) if ln.get("page")]
        by_page: dict[int, list[int]] = {}
        for ln in lines:
            by_page.setdefault(int(ln["page"]), []).append(int(ln["n"]) if ln.get("n") else 0)
        for p in u.get("pages") or []:
            by_page.setdefault(int(p), [])
        rows = []
        for p, ns in sorted(by_page.items()):
            if p not in pages:
                m = _meta(work, p)
                last = _last_saved(work, p)
                pages[p] = {"status": ladder.of(m) if m else "none", "saved_by": m.get("reviewer"),
                            "proofread_by": m.get("proofread_by"), "validated_by": m.get("validated_by"),
                            "changed": bool(built and last and last > built)}
            rows.append({"page": p, "lines": sorted(n for n in ns if n)} | pages[p])
        out[u["id"]] = {"pages": rows,
                        "corrections": sum(touched.get((r["page"], n), 0) for r in rows for n in r["lines"])}
    return build, out
