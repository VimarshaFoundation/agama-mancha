"""Reading passages from the library (never from the index): a unit, what explains it, its neighbours."""

from __future__ import annotations

import json
from functools import lru_cache

from . import etext
from .index import all_units


@lru_cache(maxsize=1)
def _load() -> tuple[dict, dict, dict, dict]:
    units = all_units()
    by_id = {u["id"]: u for u in units}
    order = {u["id"]: i for i, u in enumerate(units)}
    explained: dict[str, list[str]] = {}
    for u in units:
        for target in u.get("explains") or []:
            explained.setdefault(target, []).append(u["id"])
    works = {w["id"]: w for w in etext.works()}
    from amocr.catalog import load_works

    for w in load_works(include_merged=True).values():          # OCR'd books cited by their SL- id
        if w.origin == "repo":
            works.setdefault(w.id, {"id": w.id, "title": w.title, "kind": "ocr", "source": w.extra.get("commentary", "")})
        elif (w.extra or {}).get("kind") == "manuscript" and (w.workdir / "units").exists() and not w.restricted:   # assembled transcription
            ms = w.extra.get("manuscript", {})
            works.setdefault(w.id, {"id": w.id, "title": w.title, "kind": "manuscript",
                                    "source": ", ".join(ms[k] for k in ("repository", "shelfmark", "film") if ms.get(k))})
    return by_id, order, explained, works


def reload() -> None:
    _load.cache_clear()


def work(wid: str) -> dict:
    return _load()[3].get(wid, {"id": wid, "title": wid})


def cite(u: dict) -> dict:
    """What a citation needs: id, work title, edition/source, position, status, and the text."""
    w = work(u["work"])
    out = {"id": u["id"], "work": u["work"], "title": w.get("title"), "chapter": u.get("chapter"), "verse": u.get("verse"),
           "layer": u.get("layer"), "lang": u.get("lang"), "status": u.get("status"),
           "edition": w.get("source", "")[:200] or w.get("kind", ""), "text": u.get("text"), "iast": u.get("iast")}
    if u.get("pages"):
        out["pages"] = u["pages"]                                # printed-book units: where on the scans
    if u.get("explains"):
        out["explains"] = u["explains"]
    return out


def get(uid: str, context: int = 1) -> dict | None:
    by_id, order, explained, _ = _load()
    u = by_id.get(uid)
    if not u:
        return None
    ids = list(by_id)
    i = order[uid]
    near = [ids[j] for j in range(max(0, i - context), min(len(ids), i + context + 1)) if j != i and by_id[ids[j]]["work"] == u["work"]]
    return cite(u) | {"commentary": [cite(by_id[c]) for c in explained.get(uid, [])][:6], "neighbours": near}


def catalog() -> list[dict]:
    by_id, _, _, works = _load()
    counts: dict[str, int] = {}
    for u in by_id.values():
        counts[u["work"]] = counts.get(u["work"], 0) + 1
    first = {}
    for u in by_id.values():
        first.setdefault(u["work"], u["id"])
    return [{"id": w, "title": works.get(w, {}).get("title", w), "author": works.get(w, {}).get("author", ""),
             "kind": works.get(w, {}).get("kind", ""), "units": n, "first": first.get(w),
             "source": (works.get(w, {}).get("source") or "")[:160], "licence": (works.get(w, {}).get("licence") or "")[:120],
             "url": source_link(works.get(w, {})), "origin": works.get(w, {}).get("origin", ""),
             "added": (works.get(w, {}).get("added") or "")[:10]} for w, n in sorted(counts.items())]


def _book_of(wid: str) -> str | None:
    """The local book (B-…) holding a printed work's pages, for links to its scans."""
    from amocr.catalog import load_works, resolve

    works = load_works()
    b = resolve(works, wid)
    if b in works:
        return b
    sha = next((w.sha256 for w in load_works(include_merged=True).values() if w.id == wid), None)
    return next((w.id for w in works.values() if sha and w.sha256 == sha and w.id != wid), None)


def source_link(w: dict) -> str | None:
    """Where an e-text came from, on the web."""
    if w.get("kind") == "etext" and w.get("file") and w.get("origin", "GRETIL") == "GRETIL":
        return "https://gretil.sub.uni-goettingen.de/gretil/corpustei/" + w["file"]
    if w.get("kind") == "etext" and w.get("file") and w.get("origin") == "Muktabodha":
        import urllib.parse

        from .muktabodha import BASE
        return BASE + urllib.parse.quote(w["file"])
    return None


def _book_dir(wid: str):
    """The book folder holding an assembled work's builds, unless it's restricted."""
    from amocr.catalog import load_works

    from .index import restricted_books

    b = _book_of(wid) or wid
    w = load_works().get(b)
    if not w or b in restricted_books() or w.restricted:
        return None
    return w


def builds(wid: str) -> list[dict]:
    """An assembled work's builds, oldest first: [{name, date}]. Each was written once and never changed."""
    from amocr.assemble import builds_dir

    w = _book_dir(wid)
    d = builds_dir(w) if w else None
    out = []
    for b in sorted(d.glob("v[0-9][0-9][0-9]")) if d and d.exists() else []:
        try:
            info = json.loads((b / "build.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
        if (b / "units.jsonl").exists():
            out.append({"name": b.name, "date": info.get("date")})
    return out


@lru_cache(maxsize=16)
def _build_units(path: str, mtime: float) -> dict:
    lines = open(path, encoding="utf-8").read().splitlines()
    return {u["id"]: u for u in (json.loads(ln) for ln in lines if ln.strip())}


def _pinned(uid: str, build: str) -> tuple[dict, object] | None:
    """The units of one build of the work a passage id names ({id: unit}, its folder), or None."""
    import re

    from amocr.assemble import builds_dir

    if not re.fullmatch(r"v\d{3}", build or ""):
        return None
    w = _book_dir(uid.split("/")[0])
    if not w:
        return None
    f = builds_dir(w) / build / "units.jsonl"
    if not f.exists():
        return None
    return _build_units(str(f), f.stat().st_mtime), f.parent


def context(uid: str, chapter: str | None = None, build: str | None = None) -> dict | None:
    """The whole chapter a unit is in (or another chapter of its work), in reading order, with the
    commentary where the edition puts it: what a reader needs around a citation. With a build (v002),
    the chapter as that build has it, so a citation opens exactly the text it cited."""
    by_id, order, _, works = _load()
    pinned = None
    if build:
        got = _pinned(uid, build)
        if not got:
            return None
        by_id, pinned = got
    u = by_id.get(uid)
    if not u:
        return None
    wid = u["work"]
    ch = chapter or u.get("chapter")
    in_work = [x for x in by_id.values() if x["work"] == wid]
    chapters: list[str] = []
    for x in in_work:
        c = str(x.get("chapter"))
        if c not in chapters:
            chapters.append(c)
    units = [cite(x) for x in in_work if str(x.get("chapter")) == str(ch)]
    w = works.get(wid, {"id": wid, "title": wid})
    i = chapters.index(str(ch)) if str(ch) in chapters else -1
    out = {"work": {k: w.get(k) for k in ("id", "title", "author", "kind", "source", "licence", "origin", "added", "sha256")},
           "source_url": source_link(w), "chapter": str(ch), "chapters": chapters,
           "prev": chapters[i - 1] if i > 0 else None, "next": chapters[i + 1] if 0 <= i < len(chapters) - 1 else None,
           "target": uid if str(u.get("chapter")) == str(ch) else None, "units": units}
    if any(x.get("pages") for x in units):
        out["book"] = _book_of(wid)
        raws = [y for y in in_work if str(y.get("chapter")) == str(ch)]
        for x, raw in zip(units, raws):
            if raw.get("lines"):
                x["lines"] = raw["lines"]
        _provenance(out, units, raws, pinned)
        bs = builds(wid)
        out["latest_build"] = bs[-1]["name"] if bs else None
    return out


def citation(uid: str, build: str | None = None, base: str = "") -> dict | None:
    """How to cite a passage, so that anyone can open exactly the text cited: for the team's books the
    build (which never changes) and the status it had; for e-texts the pinned copy (its sha256)."""
    import re
    import urllib.parse
    from datetime import date

    c = context(uid, build=build) if build else context(uid)
    if not c:
        return None
    u = next((x for x in c["units"] if x["id"] == uid), None)
    if not u:
        return None
    w = c["work"]
    title = w.get("title") or w.get("id")
    where = f"{u.get('chapter')}.{u.get('verse')}" if u.get("chapter") not in (None, "") and u.get("verse") not in (None, "") else str(u.get("verse") or u.get("chapter") or "")
    layer = u.get("layer") or ""
    b = (c.get("build") or {}).get("name") if c.get("build") else None
    today = date.today().isoformat()
    if b:
        bdate = ((c.get("build") or {}).get("date") or "")[:10]
        pin = f"build {b}" + (f" ({bdate})" if bdate else "")
        edition = {"manuscript": "the team's transcription of the manuscript", "ocr": "the team's copy of the printed edition"}.get(
            w.get("kind") or "", "the team's copy")
        if w.get("source"):
            edition += f", {w['source']}"
        pages = ", ".join(f"p. {p}" for p in u.get("pages") or [])
        frag = f"read={urllib.parse.quote(uid)}@{b}"
    else:
        sha = (w.get("sha256") or "")[:12]
        pin = f"pinned copy {sha}" if sha else "pinned copy"
        edition = (w.get("source") or "published e-text") + (f" ({w['licence']})" if w.get("licence") else "")
        pages = ""
        frag = f"read={urllib.parse.quote(uid)}"
    url = f"{base.rstrip('/')}/librarian#{frag}" if base else f"/librarian#{frag}"
    status = u.get("status") or ""
    plain = (f"{title}, {where}{f' ({layer})' if layer and layer != 'mula' else ''}{f', {pages}' if pages else ''}. "
             f"Agama Mancha, passage {uid}, {pin}, {status}. Edition: {edition}. {url} (accessed {today}).")
    key = "am-" + re.sub(r"[^A-Za-z0-9]+", "-", uid).strip("-")
    esc = lambda t: str(t).replace("{", "\\{").replace("}", "\\}")      # noqa: E731
    bib = "\n".join([f"@misc{{{key},", f"  title = {{{esc(title)}, {esc(where)}{', ' + esc(layer) if layer and layer != 'mula' else ''}}},",
                      f"  howpublished = {{Agama Mancha, passage {esc(uid)}, {esc(pin)}}},",
                      f"  note = {{{esc(status)}; edition: {esc(edition)}{'; ' + esc(pages) if pages else ''}}},",
                      f"  url = {{{url}}},", f"  urldate = {{{today}}}", "}"])
    return {"id": uid, "build": b, "status": status, "url": url, "plain": plain, "bibtex": bib}


def _provenance(out: dict, units: list[dict], raws: list[dict], build_dir=None) -> None:
    """Where each passage comes from (amocr.provenance): its build, pages, who checked them."""
    from amocr import provenance
    from amocr.catalog import load_works

    book = load_works().get(out.get("book") or "")
    if not book or book.restricted:
        return
    out["build"], prov = provenance.for_units(book, raws, build_dir)
    for x in units:
        if x["id"] in prov:
            x["provenance"] = prov[x["id"]]

