"""Projects: named sets of the Library's PDFs (Haṭha Yoga, the Trika tantras ...), to follow their progress
together. A project changes nothing about who may work on what: it is a view of the Library.

A project holds its books (by the PDF's sha1, so a moved or renamed file stays in) and folders (every PDF
whose path starts with one, including PDFs added there later), a description, and who is on it (for
show). Stored on the server in data/hosted/projects.json, so the members backup covers it.
Coordinators and admins edit projects; everyone sees them.
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
from datetime import datetime, timezone

from .catalog import data_dir

_LOCK = threading.Lock()
SHA1 = re.compile(r"[0-9a-f]{40}")


def _path():
    return data_dir() / "hosted" / "projects.json"


def load() -> dict:
    p = _path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"projects": {}}


def _write(d: dict) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60] or "project"


def _clean(b: dict, old: dict | None) -> dict:
    name = str(b.get("name") or (old or {}).get("name") or "").strip()
    if not name or len(name) > 80:
        raise ValueError("a project needs a name (up to 80 characters)")
    p = dict(old or {})
    p["name"] = name
    if "description" in b:
        p["description"] = str(b.get("description") or "").strip()[:600]
    if "members" in b:
        p["members"] = sorted({str(m).strip()[:80] for m in (b.get("members") or []) if str(m).strip()})[:100]
    if "folders" in b:
        fs = {str(f).strip().strip("/") for f in (b.get("folders") or []) if str(f).strip().strip("/")}
        if any(len(f) > 300 for f in fs):
            raise ValueError("a folder path is too long")
        p["folders"] = sorted(fs)[:50]
    if "books" in b:
        bs = [str(x).lower() for x in (b.get("books") or [])]
        if not all(SHA1.fullmatch(x) for x in bs):
            raise ValueError("books are given by their PDF's sha1")
        p["books"] = sorted(set(bs))[:5000]
    for k, empty in (("description", ""), ("members", []), ("folders", []), ("books", [])):
        p.setdefault(k, empty)
    return p


def save(b: dict, who: str | None) -> dict:
    """Create a project, or change one (`id` given): name, description, members, folders, books."""
    with _LOCK:
        d = load()
        pid = str(b.get("id") or "")
        if pid and pid not in d["projects"]:
            raise ValueError(f"no project {pid!r}")
        p = _clean(b, d["projects"].get(pid))
        if not pid:
            pid = base = slug(p["name"])
            n = 2
            while pid in d["projects"]:
                pid, n = f"{base}-{n}", n + 1
            p["created_by"], p["created"] = who, datetime.now(timezone.utc).isoformat(timespec="seconds")
        p["updated_by"], p["updated"] = who, datetime.now(timezone.utc).isoformat(timespec="seconds")
        d["projects"][pid] = p
        _write(d)
        return {"id": pid} | p


def books(pid: str, add: list[str] = (), remove: list[str] = (), who: str | None = None) -> dict:
    with _LOCK:
        d = load()
        if pid not in d["projects"]:
            raise ValueError(f"no project {pid!r}")
        p = d["projects"][pid]
        cur = set(p.get("books", []))
        for x in list(add) + list(remove):
            if not SHA1.fullmatch(str(x)):
                raise ValueError("books are given by their PDF's sha1")
        p["books"] = sorted((cur | set(add)) - set(remove))
        p["updated_by"], p["updated"] = who, datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write(d)
        return {"id": pid} | p


def delete(pid: str) -> bool:
    with _LOCK:
        d = load()
        gone = d["projects"].pop(pid, None) is not None
        _write(d)
        return gone


def includes(p: dict, entry: dict) -> bool:
    """Is a Library entry in the project: its book, or under one of its folders."""
    if entry.get("sha1") in set(p.get("books", [])):
        return True
    path = str(entry.get("path") or "")
    return any(path == f or path.startswith(f + "/") for f in p.get("folders", []))
