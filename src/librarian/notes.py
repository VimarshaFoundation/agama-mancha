"""A member's own notes and commentary on the works they study: on a passage (optionally on words they
selected in it), or on a whole work. The plan's "repeated study" layer.

- Private by default: only the writer sees a note. The writer may share a note with the team (shown
  with their name and date) and make it private again. Nobody else can change or delete it.
- Never part of the library: notes are not mixed with an edition's text or its commentaries, not
  searched as library text, and not cited by the study chat. They are the reader's own.
- Claude sees a member's notes only when that member chooses to include them with a question
  (study.post with include_notes), and only their own.
- Kept on the server (data/library/notes/<member>.json), in its encrypted backup; never synced to the
  team's shared drive, never in git.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path

from amocr.catalog import data_dir

_LOCK = threading.Lock()
MAX_TEXT = 20000
LOCAL = "me"                  # the one person at a local (not hosted) viewer


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def notes_dir() -> Path:
    return data_dir() / "library" / "notes"


def _file(who: str) -> Path:
    safe = re.sub(r"[^\w.-]+", "_", who or LOCAL)[:80] or LOCAL
    return notes_dir() / f"{safe}.json"


def _load(who: str) -> dict:
    f = _file(who)
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, ValueError):
        return {}


def _save(who: str, d: dict) -> None:
    f = _file(who)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def _clean_text(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise ValueError("a note needs some text")
    if len(text) > MAX_TEXT:
        raise ValueError(f"a note is at most {MAX_TEXT:,} characters")
    return text


def add(who: str, work: str, text: str, unit: str | None = None, quote: str | None = None, shared: bool = False) -> dict:
    """A new note by `who` on a passage (unit) or, without one, on the whole work."""
    from . import store

    if unit:
        u = store.get(unit, context=0)
        if not u:
            raise LookupError("no such passage")
        work = u["work"]
    elif not work or not any(w["id"] == work for w in store.catalog()):
        raise LookupError("no such work")
    n = {"id": f"{int(datetime.now().timestamp() * 1000):x}{secrets.token_hex(2)}", "author": who or LOCAL, "work": work,
         "unit": unit or None, "text": _clean_text(text), "shared": bool(shared), "created": _now(), "updated": _now()}
    q = (quote or "").strip()[:6000]
    if q:
        n["quote"] = q
    with _LOCK:
        d = _load(who)
        d[n["id"]] = n
        _save(who, d)
    return n


def update(who: str, nid: str, text: str | None = None, shared: bool | None = None) -> dict:
    """The writer changes their own note's text, or shares it / makes it private again."""
    with _LOCK:
        d = _load(who)
        n = d.get(nid)
        if not n:
            raise LookupError("no such note of yours")
        if text is not None:
            new = _clean_text(text)
            if n.get("source") == "claude" and new != n["text"]:
                n["edited"] = True                         # no longer Claude's words alone: the label says so
            n["text"] = new
        if shared is not None:
            n["shared"] = bool(shared)
        n["updated"] = _now()
        _save(who, d)
        return n


def delete(who: str, nid: str) -> None:
    with _LOCK:
        d = _load(who)
        if nid not in d:
            raise LookupError("no such note of yours")
        del d[nid]
        _save(who, d)


def mine(who: str, work: str | None = None, unit: str | None = None) -> list[dict]:
    """The writer's own notes (all, a work's, or a passage's), oldest first."""
    ns = [n for n in _load(who).values() if (not work or n["work"] == work) and (not unit or n.get("unit") == unit)]
    return sorted(ns, key=lambda n: n["created"])


def shared(work: str | None = None, unit: str | None = None, but: str | None = None) -> list[dict]:
    """Notes others chose to share (not `but`'s own), on a work or a passage, oldest first."""
    out = []
    for f in sorted(notes_dir().glob("*.json")) if notes_dir().exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for n in d.values():
            if n.get("shared") and n.get("author") != (but or LOCAL) and (not work or n["work"] == work) and (not unit or n.get("unit") == unit):
                out.append(n)
    return sorted(out, key=lambda n: n["created"])


def counts(who: str, work: str) -> dict[str, dict]:
    """{passage id: {"mine": n, "shared": n}} for a work, for the reader's markers."""
    out: dict[str, dict] = {}
    for n in mine(who, work):
        out.setdefault(n.get("unit") or "", {"mine": 0, "shared": 0})["mine"] += 1
    for n in shared(work, but=who):
        out.setdefault(n.get("unit") or "", {"mine": 0, "shared": 0})["shared"] += 1
    return out


def as_markdown(who: str, work: str | None = None) -> str:
    """The writer's notes as Markdown, by work and passage, with the words they selected (an export)."""
    from . import store

    lines = ["# My notes", ""]
    cur = None
    for n in sorted(mine(who, work), key=lambda n: (n["work"], n.get("unit") or "", n["created"])):
        if n["work"] != cur:
            cur = n["work"]
            lines += [f"## {store.work(cur).get('title') or cur} ({cur})", ""]
        where = f"**{n['unit']}**" if n.get("unit") else "**On the whole work**"
        lines += [f"{where} · {n['created'][:10]}" + (" · shared" if n.get("shared") else ""), ""]
        u = store.get(n["unit"], context=0) if n.get("unit") else None
        if u:                                                   # the passage itself, so the notes read with it
            lines += [f"> {u.get('text', '')}" + (f"  \n> *{u['iast']}*" if u.get("iast") and u.get("iast") != u.get("text") else ""), ""]
        if n.get("source") == "claude":
            lines += [f"*Claude's reading (Study with Claude, {(n.get('answered') or n['created'])[:10]})*"
                      + (f", asked: “{n['question']}”" if n.get("question") else ""), ""]
        if n.get("quote"):
            lines += [f"On «{n['quote']}»:", ""]
        lines += [n["text"], ""]
    return "\n".join(lines).rstrip() + "\n"


def _primary(u: dict) -> bool:
    """A passage of the work itself (a verse or its prose), not a commentary or a footnote on it."""
    return not u.get("explains") and not str(u.get("layer", "")).startswith("footnote")


def reading(who: str, work: str, only_noted: bool = False) -> dict:
    """A work read straight through with the writer's own notes: its verses in reading order, each with
    the notes on it, and any commented passage a note is on; notes on the whole work first. With
    only_noted, just the passages that have a note. Only `who`'s notes: this is their commentary."""
    from . import store

    by_id, order, _, works = store._load()
    if work not in works:
        raise LookupError("no such work")
    mine_ = mine(who, work)
    on: dict[str, list[dict]] = {}
    for n in mine_:
        if n.get("unit"):
            on.setdefault(n["unit"], []).append(n)
    units = sorted((u for u in by_id.values() if u["work"] == work), key=lambda u: order[u["id"]])
    rows = [{"id": u["id"], "chapter": str(u.get("chapter")), "verse": u.get("verse"), "layer": u.get("layer"),
             "text": u.get("text"), "iast": u.get("iast"), "notes": on.get(u["id"], [])}
            for u in units if (u["id"] in on) or (not only_noted and _primary(u))]
    lost = [n for uid, ns in on.items() if uid not in by_id for n in ns]       # a passage that has since gone
    w = works[work]
    return {"work": {"id": work, "title": w.get("title") or work, "author": w.get("author")},
            "work_notes": [n for n in mine_ if not n.get("unit")], "rows": rows, "orphans": lost,
            "noted": len(on), "notes": len(mine_)}


def from_answer(who: str, message_id: str, thread_of: str | None) -> dict:
    """Keep one of Claude's answers from the study chat as the asker's own private note on the passage it is
    about (marked as Claude's, with the question and the words they had selected). Only an answer in their
    own thread (`thread_of`: the member on a hosted server, None locally). Saving it again returns the same note."""
    from . import study

    msgs = {m["id"]: m for m in study.thread(thread_of)}
    a = msgs.get(message_id)
    if not a or a.get("role") != "claude":
        raise LookupError("no such answer in your study chat")
    q = msgs.get(a.get("reply_to") or "", {})
    for n in mine(who):
        if n.get("from_message") == message_id:
            return n
    unit = q.get("unit") or next(iter(a.get("cites") or []), None)
    if not unit:
        raise ValueError("this answer is not about a passage, so it can't be kept on one")
    n = add(who, "", a["text"], unit=unit, quote=q.get("quote"))
    extra = {"source": "claude", "from_message": message_id, "question": (q.get("text") or "")[:2000],
             "cites": a.get("cites") or [], "answered": a.get("at")}
    with _LOCK:
        d = _load(who)
        d[n["id"]] |= extra
        _save(who, d)
        return d[n["id"]]
