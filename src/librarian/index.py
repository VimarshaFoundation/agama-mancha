"""The index: a derived, disposable search store over the library (design doc, "Index design").

It holds unit ids and searchable text only, never the canonical text: a search returns ids, and the
passage is then read from the library. Hybrid retrieval: keyword search (BM25 on IAST folded to plain
letters, so 'spanda', 'spanda' with diacritics and Devanagari all match) plus vector search (bge-m3
embeddings from the local Ollama), merged by reciprocal rank fusion. Each build is written to its own
folder under data/library/index/ and swapped in only when complete; build.json records the model.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import unicodedata
import urllib.request
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from amocr.catalog import data_dir

OLLAMA = __import__("os").environ.get("AMOCR_OLLAMA", "http://127.0.0.1:11435")   # Ollama's own default is 11434
# The embedding model new builds use. Vectors from different models can't be compared, so a change takes
# effect only through a full rebuild: until the new build is swapped in, searches and imports keep using
# the model the index in use was built with (built_with()), never this one.
MODEL = __import__("os").environ.get("AMOCR_EMBED_MODEL", "bge-m3")
RRF_K = 60


def index_dir() -> Path:
    return data_dir() / "library" / "index"


def fold(text: str) -> str:
    """IAST or Devanagari → plain lower-case Latin letters for keyword search (ā→a, ś→s, ṃ→m …)."""
    from amocr.assemble import iast

    if re.search(r"[ऀ-ॿ]", text):
        text = iast(text)
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# What a model wants before a question and before a passage (by the start of its name), as its makers
# recommend: Qwen3-Embedding needs a one-line instruction on questions (measured: without it, it matches
# worse); EmbeddingGemma prefixes both; bge-m3 takes the text as it is.
PREFIXES = {
    "qwen3-embedding": ("Instruct: Given a question about Sanskrit Śaiva and Śākta texts, retrieve the passages that answer it\nQuery: ", ""),
    "embeddinggemma": ("task: search result | query: ", "title: none | text: "),
}


def _prefix(model: str, kind: int) -> str:
    return next((v[kind] for k, v in PREFIXES.items() if model.startswith(k)), "")


def embed_query(text: str, model: str) -> list[float]:
    """A question's vector, with the instruction its model expects."""
    return embed([_prefix(model, 0) + text], model)[0]


def embed_passages(texts: list[str], model: str) -> list[list[float]]:
    return embed([_prefix(model, 1) + t for t in texts], model)


def embed(texts: list[str], model: str | None = None) -> list[list[float]]:
    # Only the model and input: never num_ctx or keep_alive (they reload the model).
    req = urllib.request.Request(f"{OLLAMA}/api/embed", json.dumps({"model": model or MODEL, "input": texts}).encode(),
                                 {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=900))["embeddings"]


def restricted_books() -> set[str]:
    """Book folders whose text must never reach Claude (`amocr add --restricted`, or restricted = true in
    works.toml); their assembled passages are kept out of the library, so out of search, the reader, the
    study chat and the MCP tools."""
    from amocr.catalog import load_works

    works = load_works(include_merged=True)
    flagged = {w.sha256 for w in works.values() if w.restricted or (w.extra or {}).get("restricted")}
    return {w.id for w in works.values() if w.restricted or (w.extra or {}).get("restricted") or (w.sha256 and w.sha256 in flagged)}


def all_units() -> list[dict]:
    """Every unit in the library: e-texts, plus assembled builds of OCR'd books (their latest build),
    except restricted books'."""
    from . import etext

    out = list(etext.units())
    skip = restricted_books()
    for b in sorted((data_dir() / "works").glob("*/units")):
        if b.parent.name in skip:
            continue
        builds = sorted(b.glob("v[0-9][0-9][0-9]"))
        if builds:
            out += [json.loads(ln) for ln in (builds[-1] / "units.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    return out


# One rebuild at a time, however it was started (the Librarian's button runs it inside the server, the
# command line `librarian build` in a process of its own): a lock file beside the index says who is
# rebuilding, since when, and how far it has got. A lock whose process is gone is stale and cleared.

def _lock_path() -> Path:
    return index_dir() / "building.json"


def building() -> dict | None:
    """The rebuild in progress (its lock), or None."""
    from amocr.htrjobs import _alive

    p = _lock_path()
    try:
        lk = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not _alive(lk.get("pid")):
        p.unlink(missing_ok=True)                    # its process stopped without finishing: stale
        return None
    return lk


def _busy(lk: dict) -> str:
    return (f"the search index is already being rebuilt (started by {lk.get('by') or 'someone'}"
            f"{' from the command line' if lk.get('cli') else ''} at {lk.get('started', '?')}; "
            f"{lk.get('progress') or 'starting'}): wait for it to finish")


def _acquire(who: str | None, cli: bool) -> None:
    index_dir().mkdir(parents=True, exist_ok=True)
    rec = {"pid": os.getpid(), "by": who, "cli": cli, "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "progress": "starting"}
    for _ in range(2):
        try:
            fd = os.open(_lock_path(), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            lk = building()
            if lk:
                raise ValueError(_busy(lk))
            continue                                 # it was stale and is gone: try again
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(rec, fh)
        return
    raise ValueError("couldn't take the index lock (data/library/index/building.json)")


def _progress(msg: str) -> None:
    p = _lock_path()
    try:
        lk = json.loads(p.read_text(encoding="utf-8"))
        if lk.get("pid") == os.getpid():
            p.write_text(json.dumps(lk | {"progress": msg.strip()}), encoding="utf-8")
    except (OSError, ValueError):
        pass


def build(batch: int = 64, log=print, who: str | None = None, cli: bool = False) -> dict:
    """The whole index again, from every unit in the library: a new build, swapped in when complete.
    Refuses while another rebuild is running (anywhere on this machine)."""
    _acquire(who, cli)
    try:
        return _build(batch, log)
    finally:
        lk = building()
        if lk and lk.get("pid") == os.getpid():
            _lock_path().unlink(missing_ok=True)


def _build(batch: int, log) -> dict:
    import lancedb
    import pyarrow as pa

    def say(msg: str) -> None:
        log(msg)
        _progress(msg)

    units = [u for u in all_units() if (u.get("text") or "").strip()]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = index_dir() / f"build-{stamp}"
    target.mkdir(parents=True)
    t0 = time.time()
    vecs: list[list[float]] = []
    for k in range(0, len(units), batch):
        vecs += embed_passages([u["text"][:4000] for u in units[k:k + batch]], MODEL)
        if (k // batch) % 20 == 0:
            say(f"  embedded {min(k + batch, len(units))}/{len(units)} ({time.time() - t0:.0f} s)")
    rows = [{"id": u["id"], "work": u["work"], "layer": u["layer"], "lang": u.get("lang", "san"),
             "status": u.get("status", ""), "search": fold(u.get("iast") or u["text"]), "vector": v}
            for u, v in zip(units, vecs)]
    db = lancedb.connect(str(target))
    schema = pa.schema([("id", pa.string()), ("work", pa.string()), ("layer", pa.string()), ("lang", pa.string()),
                        ("status", pa.string()), ("search", pa.string()), ("vector", pa.list_(pa.float32(), len(vecs[0])))])
    tbl = db.create_table("units", data=rows, schema=schema)
    tbl.create_fts_index("search")
    info = {"build": target.name, "date": stamp, "model": MODEL, "units": len(rows), "seconds": round(time.time() - t0),
            "works": sorted({u["work"] for u in units})}
    (target / "build.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    (index_dir() / "current").write_text(target.name, encoding="utf-8")       # swap in only when complete
    _table.cache_clear()
    return info


def add_work(wid: str, batch: int = 64, log=print) -> dict:
    """Put one work's units into the current index (replacing any it had): an import doesn't need a full
    rebuild. The build records what was added after it was made."""
    from . import etext

    tbl = _table()
    model = built_with()                          # the index's own model, so the new vectors match it
    units = [u for u in etext.units(wid) if (u.get("text") or "").strip()]
    vecs: list[list[float]] = []
    for k in range(0, len(units), batch):
        vecs += embed_passages([u["text"][:4000] for u in units[k:k + batch]], model)
        log(f"  embedded {min(k + batch, len(units))}/{len(units)}")
    if re.fullmatch(r"[\w.-]+", wid):
        tbl.delete(f"work = '{wid}'")
    tbl.add([{"id": u["id"], "work": u["work"], "layer": u["layer"], "lang": u.get("lang", "san"), "status": u.get("status", ""),
              "search": fold(u.get("iast") or u["text"]), "vector": v} for u, v in zip(units, vecs)])
    tbl.create_fts_index("search", replace=True)
    cur = index_dir() / (index_dir() / "current").read_text().strip()
    info = json.loads((cur / "build.json").read_text(encoding="utf-8"))
    info.setdefault("added", []).append({"work": wid, "units": len(units), "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    (cur / "build.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return {"work": wid, "units": len(units)}


@lru_cache(maxsize=4)
def _open(build: str):
    """A stored build's table, by name (build-…), for comparing builds (the evaluation)."""
    import lancedb

    if not re.fullmatch(r"build-[\w]+", build) or not (index_dir() / build / "build.json").exists():
        raise LookupError(f"no complete index build {build!r}")
    return lancedb.connect(str(index_dir() / build)).open_table("units")


def builds() -> list[dict]:
    """The complete builds on this machine, newest first, with their model and size; `current` marks the one in use."""
    cur = (index_dir() / "current").read_text().strip() if (index_dir() / "current").exists() else None
    out = []
    for d in sorted(index_dir().glob("build-*"), reverse=True) if index_dir().exists() else []:
        try:
            info = json.loads((d / "build.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue                                   # still being built, or abandoned
        out.append({"build": d.name, "model": info.get("model") or "bge-m3", "units": info.get("units"), "current": d.name == cur})
    return out


@lru_cache(maxsize=1)
def _table():
    import lancedb

    cur = index_dir() / "current"
    if not cur.exists():
        raise RuntimeError("no index yet: run `librarian build`")
    return lancedb.connect(str(index_dir() / cur.read_text().strip())).open_table("units")


# At most this many results from one work (unless the search is within one work): with hundreds of works,
# a few very large ones (the Merutantra, 15,868 passages) otherwise fill every list. A work the question
# names may show more (a verse and its commentary, neighbouring verses).
PER_WORK = 2
PER_NAMED_WORK = 5


# Words too general to name a work ("the tantra", "a commentary"): never matched as a work's name.
GENERIC = {"tantra", "tantram", "agama", "agamah", "sutra", "sutram", "samhita", "commentary", "commentaries", "edited",
           "vrtti", "vrttih", "karika", "karikah", "stotra", "stotram", "paddhati", "volume", "chapters", "kalpa",
           "upanisad", "upanisat", "sastra", "sastram", "vyakhya", "tika", "bhasya", "vivarana", "prakasa", "sangraha",
           "samgraha", "with", "called", "text", "version", "rescension", "recension", "purvabhaga", "uttarabhaga"}


def works_named(query: str, limit: int = 4) -> list[str]:
    """The works a question names, by title or author ("the Mālinīvijayottara", "Utpaladeva's vṛtti"):
    a word of the question (7 letters or more) that begins, or is begun by, a distinctive word of a
    work's title or its author's name. Title matches come first; at most `limit` works."""
    from . import store

    words = [w for w in fold(query).split() if len(w) >= 7 and w not in GENERIC]
    if not words:
        return []
    by_title, by_author = [], []
    for wid, w in store._load()[3].items():
        tw = [x for x in fold(w.get("title") or "").split() if len(x) >= 7 and x not in GENERIC]
        aw = [x for x in fold(w.get("author") or "").split() if len(x) >= 7 and x not in GENERIC]
        hit = lambda xs: any(x.startswith(q) or q.startswith(x) for x in xs for q in words)    # noqa: E731
        if hit(tw):
            by_title.append(wid)
        elif hit(aw):
            by_author.append(wid)
    return (by_title + by_author)[:limit]


def search(query: str, k: int = 10, work: str | None = None, layer: str | None = None, per_work: int | None = PER_WORK,
           named: bool = True, build: str | None = None) -> list[dict]:
    """Hybrid search: ids with their rank in each list and the fused score; no more than `per_work`
    results from any one work (None: no limit; a search within one work has none). A question that names
    works (works_named) also searches within each of them, and those ranks count too, so the passage in
    the work asked about can outrank look-alikes elsewhere."""
    if build:                                          # a stored build, with the model it was built with
        tbl = _open(build)
        model = next((b["model"] for b in builds() if b["build"] == build), "bge-m3")
    else:
        tbl, model = _table(), built_with()
    where = " AND ".join(f"{c} = '{v}'" for c, v in (("work", work), ("layer", layer)) if v and re.fullmatch(r"[\w.-]+", v))
    pool = max(50, k * 5)
    folded = fold(query)
    qvec = embed_query(query, model)

    def lists(cond: str, n: int) -> list[list[str]]:
        out = []
        if folded:
            q = tbl.search(folded, query_type="fts").limit(n)
            out.append([r["id"] for r in (q.where(cond, prefilter=True) if cond else q).to_list()])
        qv = tbl.search(qvec, vector_column_name="vector").limit(n)
        out.append([r["id"] for r in (qv.where(cond, prefilter=True) if cond else qv).to_list()])
        return out

    runs = list(zip(("keyword", "meaning"), lists(where, pool))) if folded else [("meaning", lists(where, pool)[0])]
    asked = works_named(query) if named and not work else []
    if asked:
        for wid in asked:
            if re.fullmatch(r"[\w.-]+", wid):
                cond = f"work = '{wid}'" + (f" AND layer = '{layer}'" if layer and re.fullmatch(r"[\w.-]+", layer) else "")
                runs += [("named", ids) for ids in lists(cond, 20)]
    scores: dict[str, dict] = {}
    for name, ids in runs:
        for rank, uid in enumerate(ids, 1):
            s = scores.setdefault(uid, {"id": uid, "score": 0.0})
            s["score"] += 1 / (RRF_K + rank)
            s[name] = min(s.get(name, rank), rank)
    ranked = sorted(scores.values(), key=lambda x: -x["score"])
    if not per_work or work:
        return ranked[:k]
    out, seen = [], {}
    for x in ranked:
        w = x["id"].split("/", 1)[0]
        if seen.get(w, 0) < (max(per_work, PER_NAMED_WORK) if w in asked else per_work):
            seen[w] = seen.get(w, 0) + 1
            out.append(x)
            if len(out) == k:
                break
    return out


# ---- rebuilding from the app (Librarian -> Works: "Rebuild search index", coordinators and admins) ----
# A build takes ~10 minutes for 15,000 passages and swaps in only when complete, so search keeps
# working on the old index meanwhile. One at a time, in a thread of the server.

_JOB: dict = {"running": False}


def built_with() -> str:
    """The embedding model the index in use was built with (bge-m3 for builds that didn't record one)."""
    return current().get("model") or "bge-m3"


def current() -> dict:
    """The index in use: its build.json (date, model, passages, works, works added since)."""
    cur = index_dir() / "current"
    if not cur.exists():
        return {}
    try:
        return json.loads((index_dir() / cur.read_text().strip() / "build.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def status() -> dict:
    job = dict(_JOB)
    lk = building()
    if lk and not job.get("running"):                # a rebuild started elsewhere (the command line)
        job = {"running": True, "by": (lk.get("by") or "someone") + (" (command line)" if lk.get("cli") else ""),
               "started": lk.get("started"), "progress": lk.get("progress")}
    return {"current": current(), "job": job}


def rebuild_async(who: str | None) -> dict:
    import threading

    if _JOB.get("running"):
        raise ValueError("the search index is already being rebuilt")
    lk = building()
    if lk:
        raise ValueError(_busy(lk))
    _JOB.clear()
    _JOB.update(running=True, by=who, started=datetime.now(timezone.utc).isoformat(timespec="seconds"), progress="starting")

    def run():
        try:
            info = build(log=lambda m: _JOB.update(progress=m.strip()), who=who)
            _JOB.update(result={"units": info["units"], "seconds": info["seconds"], "build": info["build"]})
        except Exception as e:  # noqa: BLE001 - shown on the page (Ollama not running, say)
            _JOB.update(error=str(e)[:300])
        finally:
            _JOB.update(running=False, finished=datetime.now(timezone.utc).isoformat(timespec="seconds"))

    threading.Thread(target=run, name="index rebuild", daemon=True).start()
    return status()
