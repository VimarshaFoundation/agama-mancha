"""What a course is: a JSON document of sections, steps and blocks, checked before it is stored.

    {"slug", "title", "teacher", "language", "topic", "about", "access", "in_plan", "price",
     "sections": [{"title", "ordered", "steps": [{"id", "title", "blocks": [...]}]}]}

- `access`: "free" (any member), "paid" (a grant for the course, or the yearly plan when `in_plan`),
  "initiates" (an initiate grant; others see that it exists, never what is in it).
- `ordered`: each step of the section opens when the ones before it in the section are done.
- step `id`s are stable names: a member's progress is kept under them when a course is imported again.
- blocks: {"type": "text", "text"}, {"type": "heading", "text"}, {"type": "link", "url", "label"},
  {"type": "video"|"audio", "title", "file", "captions": {"en": "x.vtt"}} (a file in the media folder),
  {"type": "embed", "title", "url"} (a video on YouTube or Vimeo).
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

ACCESS = ("free", "paid", "initiates")
EMBED_HOSTS = ("www.youtube-nocookie.com", "player.vimeo.com")
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,79}")
_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}")
_LANG = re.compile(r"[a-z]{2,3}(-[A-Za-z]{2,4})?")


def _need(ok, msg: str) -> None:
    if not ok:
        raise ValueError(msg)


def _text(d: dict, key: str, where: str, required: bool = True) -> None:
    v = d.get(key)
    _need((isinstance(v, str) and v.strip()) or (v is None and not required), f"{where}: needs {key!r} as text")


def _check_block(b: dict, where: str) -> None:
    _need(isinstance(b, dict), f"{where}: a block is an object")
    kind = b.get("type")
    if kind in ("text", "heading"):
        _text(b, "text", where)
    elif kind == "link":
        _text(b, "label", where)
        u = urlparse(str(b.get("url", "")))
        _need(u.scheme == "https" and u.netloc, f"{where}: a link needs an https address")
    elif kind == "embed":
        _text(b, "title", where)
        u = urlparse(str(b.get("url", "")))
        _need(u.scheme == "https" and u.netloc in EMBED_HOSTS, f"{where}: videos are embedded from {', '.join(EMBED_HOSTS)} only")
    elif kind in ("video", "audio"):
        _text(b, "title", where)
        _need(_FILE.fullmatch(str(b.get("file", ""))), f"{where}: 'file' is a plain file name in the media folder")
        caps = b.get("captions", {})
        _need(isinstance(caps, dict), f"{where}: captions are {{language: file}}")
        for lang, f in caps.items():
            _need(_LANG.fullmatch(lang) and _FILE.fullmatch(str(f)) and str(f).endswith(".vtt"),
                  f"{where}: captions are {{language: file.vtt}}")
    else:
        raise ValueError(f"{where}: unknown block type {kind!r}")


def check(c: dict) -> dict:
    """The course, if it is well formed; else ValueError saying where it isn't."""
    _need(isinstance(c, dict), "a course is a JSON object")
    _need(_ID.fullmatch(str(c.get("slug", ""))), "slug: lower-case letters, digits and hyphens")
    where = c["slug"]
    _text(c, "title", where)
    for k in ("teacher", "language", "topic", "about", "price"):
        _text(c, k, where, required=False)
    _need(c.get("access") in ACCESS, f"{where}: access is one of {', '.join(ACCESS)}")
    _need(isinstance(c.get("in_plan", False), bool), f"{where}: in_plan is true or false")
    _need(isinstance(c.get("sections"), list) and c["sections"], f"{where}: needs sections")
    seen: set[str] = set()
    for i, s in enumerate(c["sections"], 1):
        at = f"{where}, section {i}"
        _need(isinstance(s, dict), f"{at}: a section is an object")
        _text(s, "title", at)
        _need(isinstance(s.get("ordered", False), bool), f"{at}: ordered is true or false")
        _need(isinstance(s.get("steps"), list) and s["steps"], f"{at}: needs steps")
        for st in s["steps"]:
            _need(isinstance(st, dict) and _ID.fullmatch(str(st.get("id", ""))), f"{at}: every step needs an id")
            _need(st["id"] not in seen, f"{at}: the id {st['id']!r} is used twice")
            seen.add(st["id"])
            _text(st, "title", f"{at}, {st['id']}")
            _need(isinstance(st.get("blocks"), list), f"{at}, {st['id']}: needs blocks (a list)")
            for n, b in enumerate(st["blocks"], 1):
                _check_block(b, f"{at}, {st['id']}, block {n}")
    return c


def steps(c: dict) -> list[dict]:
    return [st for s in c["sections"] for st in s["steps"]]


def locked(c: dict, done: set[str]) -> set[str]:
    """The steps not open yet: in an ordered section, those after the first one not done."""
    out: set[str] = set()
    for s in c["sections"]:
        if s.get("ordered"):
            ids = [st["id"] for st in s["steps"]]
            first = next((i for i, x in enumerate(ids) if x not in done), len(ids))
            out.update(x for x in ids[first + 1:] if x not in done)
    return out


def next_step(c: dict, done: set[str], last: str | None) -> str | None:
    """Where to continue: the step last opened if it isn't done, else the next open one after it."""
    ids, shut = [st["id"] for st in steps(c)], locked(c, done)
    start = ids.index(last) if last in ids else 0
    return next((x for x in ids[start:] + ids[:start] if x not in done and x not in shut), None)
