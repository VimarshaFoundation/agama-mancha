"""The Agama Mancha app: library, proofreading viewer, librarian.

By default it binds to 127.0.0.1 only: the scans and text are copyrighted and for Vimarsha's internal
use. Hosted mode (`--hosted`) serves members only: every request must carry a member's token (a
sign-in cookie or `Authorization: Bearer`), see members.py; it refuses to start without members.
"""

from __future__ import annotations

import difflib
import getpass
import json
import os
import threading
import re
import time
import urllib.parse
from pathlib import Path
import socket
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from urllib.parse import parse_qs, urlparse

from . import config as cfgmod
from . import members
from .catalog import Work, load_works
from .metrics import cer, normalize
from .pages import native_dpi, read_jsonl, render

GT = "groundtruth"


def _gt_path(work: Work, page: int):
    return work.gt_dir / f"p{page:04d}.txt"


def _rev(work: Work, page: int) -> str:
    """A version stamp of a page's saved text and status: a save must name the version it started from,
    so nobody overwrites a page someone else saved meanwhile without knowing."""
    import hashlib

    t = _gt_path(work, page)
    if not t.exists():
        return ""
    m = t.with_suffix(".meta.json")
    return hashlib.sha256(t.read_bytes() + (m.read_bytes() if m.exists() else b"")).hexdigest()[:16]


def _results(work: Work, page: int) -> dict[str, dict]:
    out = {}
    for f in sorted((work.page_dir(page) / "ocr").glob("*.json")):
        rec = json.loads(f.read_text(encoding="utf-8"))
        out[f.stem] = {
            k: rec.get(k)
            for k in ("text", "confidence", "engine", "engine_version", "config", "lines", "changes", "uncertain", "warnings", "created")
        }
    gt = _gt_path(work, page)
    if gt.exists():
        meta = gt.with_suffix(".meta.json")
        m = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
        out[GT] = {"text": gt.read_text(encoding="utf-8"), "engine": GT, "lines": None, "review": m}
    return out


def _code_version() -> str:
    """The git commit this server was started from (the code on disk may be newer until a restart)."""
    import subprocess

    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parent, capture_output=True,
                              text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


CODE_VERSION = _code_version()


def _pages(work: Work) -> list[dict]:
    """Every page of the book, with the readings it has: a page no engine could read (a manuscript in
    an old script, a damaged page) is still there, to be transcribed by hand."""
    inv = work.workdir / "inventory.jsonl"
    n = len(read_jsonl(inv)) if inv.exists() else 0
    rows = []
    for p in range(1, n + 1):
        d = work.page_dir(p)
        engines = sorted(f.stem for f in (d / "ocr").glob("*.json")) if d.exists() else []
        rows.append({"page": p, "engines": engines, "groundtruth": _gt_path(work, p).exists()})
    return rows


def _diff(a: str, b: str) -> list[list[str]]:
    """Character-level diff of normalized texts: [[op, a_part, b_part], ...]."""
    a, b = normalize(a), normalize(b)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return [[op, a[i1:i2], b[j1:j2]] for op, i1, i2, j1, j2 in sm.get_opcodes()]


def _crop(work: Work, page: int, b: list[int], pad: int = 8) -> bytes:
    import io

    from PIL import Image

    img = work.page_dir(page) / "image.png"
    with Image.open(img) as im:
        c = im.crop((max(0, b[0] - pad), max(0, b[1] - pad), min(im.width, b[2] + pad), min(im.height, b[3] + pad)))
        buf = io.BytesIO()
        c.save(buf, format="PNG")
    return buf.getvalue()


# ---- the Library page: the shared catalog (docs/plan.md, phase A) -------------------

_refresh = {"running": False, "started": None, "result": None, "error": None}
_job = {"running": False, "what": None, "started": None, "result": None, "error": None}  # claim / release / fetch


def _library(works: dict[str, Work], can_queue: bool = False) -> dict:
    """The catalog as the Library page shows it. can_queue: this person may start a book's OCR here, so
    say which of the server's books still have pages to read."""
    from . import board, inventory, library, ocrqueue
    from . import config as cfgmod

    cat = library.load()
    cfg = cfgmod.load()
    facts = inventory.merged()
    root = cat.get("root", "").rstrip("/")
    here = {w.remote: w.id for w in works.values() if w.remote}
    me = members.who()
    b = board.merge(board.load_all())
    jobs = ocrqueue._load()["jobs"] if can_queue else {}
    entries = []
    for e in cat.get("entries", []):
        e = dict(e)
        remote = library.remote_of(e, root, cfg)
        if remote in here:
            e["book"] = here[remote]
            e["restricted"] = works[e["book"]].restricted
            if can_queue:
                e["unread"] = ocrqueue.unread(works[e["book"]], "surya", jobs)
        inv = inventory.short(facts.get(e.get("sha1") or ""))
        if inv:
            e["inv"] = inv
        x = b.get(e.get("sha1") or "")
        if x:
            p = x.get("progress") or {}
            e["board"] = {"holder": x.get("holder"), "since": x.get("since"), "stale": x.get("stale", False),
                          "stage": x["stage"], "stage_label": board.STAGE_LABEL[x["stage"]], "by": x.get("by"),
                          "progress": {k: p.get(k) for k in ("pages", "read", "claude", "proofread", "checked", "validated", "blank", "problem", "verified")}}
        entries.append(e)
    last = None
    log = library.local_dir() / "changes.jsonl"
    if log.exists():
        lines = [ln for ln in log.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if lines:
            last = {k: v for k, v in json.loads(lines[-1]).items() if k != "details"}
    age = library.age_hours(cat)
    return {"root": root, "refreshed_at": cat.get("refreshed_at"), "refreshed_by": cat.get("refreshed_by"),
            "age_hours": age, "count": cat.get("count", 0), "entries": entries, "last_change": last, "me": me,
            "stale_days": board.STALE_DAYS, "inventory": inventory.stats(cat, facts), "refresh": dict(_refresh), "job": dict(_job)}


def _background(state: dict, fn, **info) -> dict:
    import threading

    if state["running"]:
        return dict(state)

    def run():
        try:
            state["result"] = fn()
            state["error"] = None
        except BaseException as e:  # SystemExit from the Proton wrapper carries the reason
            state["error"] = str(e) or e.__class__.__name__
        finally:
            state["running"] = False

    state.update(running=True, started=datetime.now(timezone.utc).isoformat(timespec="seconds"), error=None,
                 result=None, **info)
    threading.Thread(target=run, daemon=True).start()
    return dict(state)


def _start_refresh() -> dict:
    from . import library

    def go():
        return {k: v for k, v in library.refresh().items() if k != "details"}

    return _background(_refresh, go)


def _start_job(action: str, key: str, handler, restricted: bool | None = None) -> dict:
    """Claim (and fetch the PDF if it isn't here), release, or sync the board, in the background.
    A book not here yet needs `restricted` said either way: a restricted one must never reach Claude."""
    from . import board, book, library

    if action == "claim":
        cat = library.load()
        entry = next((e for e in cat.get("entries", []) if e.get("sha1") == key and e.get("state") != "gone"), None)
        remote = library.remote_for(cat, key)
        if entry and not remote:
            raise ValueError(library.not_readable_here(entry))
        if entry and not isinstance(restricted, bool) and not any(w.remote == remote for w in handler.works.values()):
            raise ValueError("say whether this book is restricted (reload the page if it didn't ask)")

    def work_on():
        r = board.claim(key)
        if not r["ok"]:
            return r
        remote = library.remote_for(library.load(), key)
        if not remote:
            raise ValueError(library.not_readable_here(r["entry"]))
        if not any(w.remote == remote for w in handler.works.values()):
            w, _ = book.fetch(remote, restricted=bool(restricted))
            handler.works = load_works()
            r["fetched"] = w.id
        board.refresh_board()
        return r

    fns = {"claim": work_on, "release": lambda: board.release(key), "sync": lambda: (board.refresh_board(), {"ok": True})[1]}
    if action not in fns:
        raise LookupError("not found")
    return _background(_job, lambda: {k: v for k, v in fns[action]().items() if k != "entry"}, what=f"{action} {key}".strip())


class Handler(BaseHTTPRequestHandler):
    works: dict[str, Work] = {}

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    def _send(self, body: bytes, ctype: str, status=HTTPStatus.OK):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status=HTTPStatus.OK):
        self._send(json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def _err(self, msg, status=HTTPStatus.BAD_REQUEST):
        self._json({"error": msg}, status)

    def _work_page(self, parts):
        work = self.works.get(parts[0]) if parts else None
        if not work:
            raise LookupError("unknown work")
        page = int(parts[1]) if len(parts) > 1 and re.fullmatch(r"\d{1,5}", parts[1]) else None
        return work, page

    hosted = False

    PUBLIC = {"/about", "/login", "/invite", "/theme.css", "/manifest.json", "/icon-180.png", "/icon-512.png", "/api/auth/login", "/api/auth/invite", "/api/version"}

    def _cookie(self, name: str) -> str | None:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def _bearer(self) -> str | None:
        auth = self.headers.get("Authorization", "")
        return auth[7:].strip() if auth.startswith("Bearer ") else None

    def _gate(self) -> bool:
        """Hosted mode: admit members only (a browser session, or a listener's token) and remember who
        this request is for. The sign-in pages are open. True = go ahead."""
        self._member = None
        if not self.hosted:
            return True
        url = urlparse(self.path)
        who = members.check_session(self._cookie("am_session")) or members.check(self._bearer())
        if who:
            self._member = who
            return True
        if url.path in self.PUBLIC:
            return True
        if url.path.startswith("/api/"):
            self._err("members only: sign in", HTTPStatus.UNAUTHORIZED)
        else:                                          # a page: to the sign-in page, then back here
            nxt = urllib.parse.quote(url.path + (("?" + url.query) if url.query else ""), safe="")
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", f"/login?next={nxt}")
            self.send_header("Content-Length", "0")
            self.end_headers()
        return False

    def _chat_next(self, q: dict) -> dict:
        """Wait (up to ~25 s) for this member's next unanswered proofreading question, in one book or any;
        never from a restricted book. With the line(s) as they stand and an image of them on the scan."""
        from . import chat

        who = members.who() if self.hosted else None
        only = (q.get("work") or [""])[0]
        timeout = min(float((q.get("timeout") or ["25"])[0] or 25), 55)
        end = time.time() + timeout
        while True:
            if who:
                chat.polled(who)
            for wid, work in self.works.items():
                if (only and wid != only) or work.restricted or not chat.path(work).exists():
                    continue
                todo = chat.pending(work, who)
                if not todo:
                    continue
                m = todo[0]
                ctx = None
                try:
                    if m.get("kind") == "check" and m.get("page") and m.get("n"):
                        ctx = chat.range_context(work, m["page"], m["n"], m.get("n2") or m["n"])
                    elif m.get("page") and m.get("n"):
                        ctx = chat.line_context(work, m["page"], m["n"])
                except ValueError as e:
                    ctx = {"error": str(e)}
                if ctx and ctx.get("image"):
                    ctx["image_url"] = f"/api/{wid}/chat/image/{Path(ctx.pop('image')).name}"
                from . import brief as briefmod
                return {"work": wid, "message": m, "context": ctx,
                        "brief_url": f"/brief/{wid}" if briefmod.brief_path(work).exists() else None}
            if time.time() >= end:
                return {"message": None}
            time.sleep(2)

    def _role(self) -> str:
        """The member's role; on a local (not hosted) server, the one person there can do everything."""
        return self._member[1] if self._member else ("admin" if not self.hosted else "")

    def _ocr_post(self, parts: list[str]) -> None:
        """OCR queue: coordinators queue books; workers (any member but a reader) lease, return, release."""
        from . import ocrqueue

        try:
            b = self._body()
            who = members.who() or "worker"
            if parts == ["queue"]:
                if self._role() not in ("coordinator", "admin"):
                    return self._err("only a coordinator queues books for OCR", HTTPStatus.FORBIDDEN)
                work, _ = self._work_page([str(b.get("book", ""))])
                pages = [int(x) for x in b.get("pages") or []] or None
                return self._json({"added": ocrqueue.add(work, str(b.get("engine", "")), pages)})
            if self._role() == "reader":
                return self._err("readers don't run OCR workers", HTTPStatus.FORBIDDEN)
            if parts == ["lease"]:
                return self._json({"jobs": ocrqueue.lease(who, [str(e) for e in b.get("engines") or []],
                                                          int(b.get("n") or 10), str(b.get("host") or ""))})
            if parts == ["result"]:
                return self._json(ocrqueue.complete(self.works, who, str(b.get("job")), str(b.get("key")),
                                                    str(b.get("label")), b.get("record") or {}))
            if parts == ["release"]:
                return self._json(ocrqueue.release(who, str(b.get("job")), str(b.get("key")), str(b.get("error") or "")))
        except LookupError as e:
            return self._err(str(e), HTTPStatus.NOT_FOUND)
        except (ValueError, TypeError, json.JSONDecodeError) as e:
            return self._err(str(e))
        self._err("not found", HTTPStatus.NOT_FOUND)

    def _session_cookie(self, sid: str | None) -> str:
        # Behind an HTTPS proxy (the VPS), the browser must never send the session over plain HTTP.
        https = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower() == "https"
        flags = "HttpOnly; SameSite=Strict; Path=/" + ("; Secure" if https else "")
        if not sid:
            return f"am_session=; {flags}; Max-Age=0"
        return f"am_session={sid}; {flags}; Max-Age={members.SESSION_DAYS * 86400}"

    def _auth_post(self, parts: list[str]) -> None:
        """Sign in, set a password from an invite, sign out, change password, issue a listener token."""
        try:
            b = self._body()
        except (ValueError, json.JSONDecodeError) as e:
            return self._err(str(e))
        act = parts[2] if len(parts) == 3 else ""
        try:
            if act in ("login", "invite"):
                if act == "login":
                    who = members.verify(str(b.get("name", "")).strip(), str(b.get("password", "")))
                    if not who:
                        return self._err("wrong name or password", HTTPStatus.UNAUTHORIZED)
                    name = who[0]
                else:
                    name = members.use_invite(str(b.get("code", "")), str(b.get("password", "")))
                body = json.dumps({"ok": True, "name": name}).encode()
                self.send_response(HTTPStatus.OK)
                self.send_header("Set-Cookie", self._session_cookie(members.new_session(name)))
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if not self._member:
                return self._err("members only: sign in", HTTPStatus.UNAUTHORIZED)
            name = self._member[0]
            if act == "logout":
                members.end_session(self._cookie("am_session"))
                body = b'{"ok": true}'
                self.send_response(HTTPStatus.OK)
                self.send_header("Set-Cookie", self._session_cookie(None))
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if act == "password":
                if not members.verify(name, str(b.get("current", ""))):
                    return self._err("the current password isn't right", HTTPStatus.UNAUTHORIZED)
                members.set_password(name, str(b.get("new", "")))
                return self._json({"ok": True})
            if act == "token":
                return self._json({"token": members.issue_token(name)})
            if act == "helper":                       # the member's Claude helper, with a fresh helper token inside
                from . import helper

                proto = (self.headers.get("X-Forwarded-Proto") or "http").split(",")[0].strip()
                base = f"{proto}://{self.headers.get('Host')}"
                body = helper.download(base, members.issue_token(name, "helper"))
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="Agama Mancha Claude helper.cmd"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
        except PermissionError as e:
            return self._err(str(e), HTTPStatus.TOO_MANY_REQUESTS)
        except ValueError as e:
            return self._err(str(e))
        self._err("not found", HTTPStatus.NOT_FOUND)

    def do_GET(self):
        if not self._gate():
            return
        tok = members.set_current((self._member or (None,))[0])
        try:
            self._do_get()
        finally:
            members.reset_current(tok)

    def do_POST(self):
        if not self._gate():
            return
        tok = members.set_current((self._member or (None,))[0])
        try:
            self._do_post()
        finally:
            members.reset_current(tok)

    def _do_get(self):
        url = urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        try:
            if not parts:
                # The home page is the Library. Old links to the viewer (/#book/page…) still work: the
                # part after # never reaches the server, so a tiny page forwards it to /proofread.
                return self._send(HOME, "text/html; charset=utf-8")
            if parts == ["about"]:                       # what Agama Mancha is, for anyone: open without signing in
                return self._send(files("amocr").joinpath("about.html").read_bytes(), "text/html; charset=utf-8")
            if parts in (["login"], ["invite"], ["account"]):
                return self._send(files("amocr").joinpath("signin.html").read_bytes(), "text/html; charset=utf-8")
            if parts == ["api", "sync", "health"]:      # is the backup to Proton working (the Library warns if not)
                from . import sync

                return self._json(sync.health())
            if parts == ["api", "projects"]:           # the Library's projects; coordinators and admins edit them
                from . import projects

                d = projects.load()["projects"]
                return self._json({"projects": [{"id": k} | v for k, v in sorted(d.items(), key=lambda kv: kv[1]["name"].lower())],
                                   "can_edit": self._role() in ("coordinator", "admin")})
            if parts == ["api", "ocr", "queue"]:
                from . import ocrqueue

                return self._json(ocrqueue.status(self.works))
            if parts == ["api", "version"]:              # which code this server is running (redeploy checks it)
                return self._json({"code": CODE_VERSION})
            if parts == ["api", "me"]:
                m = self._member
                return self._json({"hosted": self.hosted, "name": m[0] if m else None, "role": m[1] if m else None})
            if parts == ["api", "help", "mine"]:          # the title band: asked of me, answers to my questions
                from . import help as hlp

                return self._json(hlp.for_person(self.works, members.who()))
            if parts == ["api", "members", "names"]:      # whom a question can go to
                return self._json(sorted(members.load()["members"]) if self.hosted else [])
            if parts == ["proofread"]:
                return self._send(files("amocr").joinpath("viewer.html").read_bytes(), "text/html; charset=utf-8")
            if parts == ["library"]:
                return self._send(files("amocr").joinpath("library.html").read_bytes(), "text/html; charset=utf-8")
            if parts == ["librarian"]:
                return self._send(files("amocr").joinpath("librarian.html").read_bytes(), "text/html; charset=utf-8")
            if parts[:2] == ["api", "librarian"]:
                return self._json(_librarian_get(parts[2:], parse_qs(url.query)))
            if len(parts) == 3 and parts[0] == "audio":      # a verse read aloud: /audio/<work>/<verse file>.m4a
                from librarian import audio

                if not re.fullmatch(r"[A-Za-z]{2}-\d{4}", parts[1]) or not re.fullmatch(r"[\w.-]+\.m4a", parts[2]):
                    raise LookupError("no such recording")
                f = audio.audio_dir() / parts[1] / parts[2]
                if not f.is_file():
                    raise LookupError("no such recording")
                return self._send(f.read_bytes(), "audio/mp4")
            if parts == ["me.js"]:
                return self._send(files("amocr").joinpath("me.js").read_bytes(), "text/javascript; charset=utf-8")
            if parts == ["theme.css"]:
                return self._send(files("amocr").joinpath("theme.css").read_bytes(), "text/css; charset=utf-8")
            if parts == ["manifest.json"]:               # added to a phone's Home Screen, the site opens like an app
                return self._json({"name": "Agama Mancha", "short_name": "Agama Mancha", "start_url": "/library", "scope": "/", "display": "standalone",
                                   "background_color": "#f8f2ee", "theme_color": "#812911",
                                   "icons": [{"src": f"/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png"} for n in (180, 512)]})
            if parts in (["icon-180.png"], ["icon-512.png"]):
                return self._send(files("amocr").joinpath(parts[0]).read_bytes(), "image/png")
            if parts == ["api", "catalog"]:
                return self._json(_library(self.works, self.hosted and self._role() in ("coordinator", "admin")))
            if parts == ["api", "works"]:
                return self._json([{"id": w.id, "title": w.title} for w in self.works.values()])
            if parts[0] == "api" and len(parts) == 3 and parts[2] == "pages":
                work, _ = self._work_page(parts[1:])
                return self._json(_pages(work))
            if parts[0] == "api" and len(parts) == 3 and parts[2] == "chat":
                from . import chat

                from . import fixer

                work, _ = self._work_page(parts[1:2])
                me = members.who() if self.hosted else None
                return self._json({"messages": chat.thread(work, me)[-200:], "listening": chat.listening(work, me),
                                   "applied": sorted(chat.applied(work)), "me": me, "fixer": fixer.active()})
            if parts[:3] == ["api", "fix", "next"]:     # the local AI worker: the next instruction from anyone
                from . import fixer

                if self.hosted and self._role() == "reader":
                    return self._err("readers don't run workers", HTTPStatus.FORBIDDEN)
                q = parse_qs(url.query)
                return self._json({"task": fixer.next_task(self.works, timeout=min(float((q.get("timeout") or ["25"])[0] or 25), 55))})
            if parts[:3] == ["api", "helper", "next"]:  # a member's Claude helper: their next question, as a task
                from . import helper

                q = parse_qs(url.query)
                t = helper.next_task(self.works, members.who() if self.hosted else None,
                                     timeout=min(float((q.get("timeout") or ["25"])[0] or 25), 55))
                return self._json({"task": t})
            if parts[:3] == ["api", "chat", "next"]:   # a member's listener, long-polling for their proofreading questions
                return self._json(self._chat_next(parse_qs(url.query)))
            if parts[0] == "api" and len(parts) == 5 and parts[2:4] == ["chat", "image"]:
                work, _ = self._work_page(parts[1:2])
                if not re.fullmatch(r"p\d{4}-l\d{2}(-\d{2})?\.png", parts[4]):
                    raise ValueError("bad image name")
                img = work.workdir / "claude" / "ask" / parts[4]
                if not img.exists():
                    raise LookupError("no such image")
                return self._send(img.read_bytes(), "image/png")
            if parts[0] == "api" and len(parts) in (3, 4) and parts[2] == "grid":
                from . import grid

                work, _ = self._work_page(parts[1:2])
                if len(parts) == 4 and parts[3] == "warnings":
                    return self._json({str(k): v for k, v in grid.warnings(work).items()})
                from . import presence

                from . import ocrqueue

                return self._json(grid.pages(work) | {"busy": {str(k): v for k, v in presence.busy(work.id, members.who()).items()},
                                                      "ocr": {str(k): v for k, v in ocrqueue.book_pages(work.id).items()}})
            if parts[0] == "api" and len(parts) == 3 and parts[2] in ("corrections", "corrections.csv", "corrections.json"):
                from . import corrections                     # Corrections: every change to every line

                work, _ = self._work_page(parts[1:2])
                q = {k: v[0] for k, v in parse_qs(url.query).items() if v and v[0]}
                if parts[2] != "corrections":                 # the whole log (or one page's), to download
                    rows = corrections.entries(work, int(q["page"]) if q.get("page") else None)
                    name = f"{work.id}-corrections"
                    if parts[2].endswith(".csv"):
                        body, ctype = corrections.to_csv(rows).encode("utf-8-sig"), "text/csv; charset=utf-8"
                    else:
                        body, ctype = json.dumps(rows, ensure_ascii=False, indent=1).encode(), "application/json; charset=utf-8"
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Disposition", f'attachment; filename="{name}{parts[2][11:]}"')
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                return self._json(corrections.query(work, page=int(q["page"]) if q.get("page") else None, by=q.get("by"),
                                                    how=q.get("how"), kind=q.get("kind"), rule=q.get("rule"),
                                                    offset=max(0, int(q.get("offset", 0))), limit=min(500, max(1, int(q.get("limit", 200))))))
            if parts[0] == "api" and len(parts) == 3 and parts[2] == "htr":     # Pages → Manuscript models
                from . import htrjobs

                work, _ = self._work_page(parts[1:2])
                return self._json(htrjobs.status(work) | {"can_run": self._role() in ("coordinator", "admin")})
            if parts[0] == "api" and len(parts) == 3 and parts[2] == "patterns":
                from . import patterns as pat

                work, _ = self._work_page(parts[1:2])
                data, n = pat.load(work), pat.counts(work)
                return self._json({"rules": [r | {"pending": n.get(r["id"], 0)} for r in data["rules"]],
                                   "decided": len(data["decisions"])})
            if parts[0] == "api" and len(parts) == 3 and parts[2] == "help":      # questions on a page, for Proofread
                from . import help as hlp

                work, _ = self._work_page(parts[1:2])
                return self._json(hlp.on_page(work, int(parse_qs(url.query).get("page", ["0"])[0] or 0)))
            if parts[0] == "api" and len(parts) == 3 and parts[2] == "suggestions":
                from . import patterns as pat

                work, _ = self._work_page(parts[1:2])
                rule = parse_qs(url.query).get("rule", [None])[0] or None
                return self._json(pat.suggest(work, rule, limit=300))
            if parts[0] == "api" and len(parts) == 3:
                work, page = self._work_page(parts[1:])
                res = _results(work, page)
                ref = res.get(GT, {}).get("text")
                for label, r in res.items():
                    if ref is not None and label != GT:
                        r["cer"] = round(cer(r["text"], ref), 4)
                from . import ladder

                meta_path = _gt_path(work, page).with_suffix(".meta.json")
                meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else None
                me = members.who()
                ok, why = ladder.can_validate(meta, me)
                from . import presence

                presence.touch(work.id, page, me)
                from . import assemble, pagelines

                saved = [ln.strip() for ln in res.get(GT, {}).get("text", "").split("\n") if ln.strip()]
                return self._json({"page": page, "results": res, "rev": _rev(work, page),
                                   "types": assemble.place_types(saved, (meta or {}).get("line_types") or []),
                                   "lines": pagelines.load(work, page),
                                   "proposed": pagelines.load_proposed(work, page),
                                   "others": presence.others(work.id, page, me),
                                   "ladder": {"status": ladder.of(meta) if GT in res else "none", "me": me,
                                              "can_validate": ok, "why_not": why,
                                              "proofread_by": (meta or {}).get("proofread_by"),
                                              "validated_by": (meta or {}).get("validated_by")}})
            if parts[0] == "api" and len(parts) == 4 and parts[3] == "presence":   # the viewer, every 15 s
                from . import presence

                work, page = self._work_page(parts[1:3])
                presence.touch(work.id, page, members.who())
                return self._json({"others": presence.others(work.id, page, members.who()), "rev": _rev(work, page)})
            if parts[0] == "api" and len(parts) in (4, 5) and parts[3] == "history":
                from . import history

                work, page = self._work_page(parts[1:3])
                versions = history.load(work, page)
                base = history.base_text(work, page)
                if len(parts) == 4:
                    return self._json({"versions": [{k: v for k, v in x.items() if k != "text"} for x in versions],
                                       "base": base[0] if base else None})
                if parts[4] != "diff":
                    raise LookupError("not found")
                q = parse_qs(url.query)
                texts = {str(x["v"]): x["text"] for x in versions}
                if base:
                    texts["ocr"] = base[1]
                gt = work.gt_dir / f"p{page:04d}.txt"
                if versions:
                    texts["current"] = versions[-1]["text"]
                elif gt.exists():                                   # saved before history began
                    texts["current"] = gt.read_text(encoding="utf-8")
                a, b = q.get("a", [""])[0], q.get("b", [""])[0]
                if a not in texts or b not in texts:
                    return self._err("unknown version")
                return self._json({"ops": _diff(texts[a], texts[b]), "cer": round(cer(texts[a], texts[b]), 4)})
            if parts[0] == "api" and len(parts) == 4 and parts[3] == "diff":
                work, page = self._work_page(parts[1:3])
                q = parse_qs(url.query)
                res = _results(work, page)
                a, b = q.get("a", [""])[0], q.get("b", [""])[0]
                if a not in res or b not in res:
                    return self._err("unknown result label")
                return self._json({"ops": _diff(res[a]["text"], res[b]["text"]), "cer": round(cer(res[a]["text"], res[b]["text"]), 4)})
            if parts[0] == "brief" and len(parts) == 2:
                from . import brief

                work, _ = self._work_page(parts[1:2])
                p = brief.brief_path(work)
                body = p.read_text(encoding="utf-8") if p.exists() else f"No brief yet. In Claude Code: amocr brief {work.id} --sources"
                return self._send(body.encode(), "text/plain; charset=utf-8")
            if parts[0] == "crop" and len(parts) == 3:
                work, page = self._work_page(parts[1:])
                b = [int(float(x)) for x in parse_qs(url.query).get("b", [""])[0].split(",")]
                if len(b) != 4:
                    raise ValueError("b=x0,y0,x1,y1")
                return self._send(_crop(work, page, b), "image/png")
            if parts[0] == "img" and len(parts) == 3:
                work, page = self._work_page(parts[1:])
                img = work.page_dir(page) / "image.png"
                if not img.exists():
                    rows = read_jsonl(work.workdir / "inventory.jsonl")
                    render(work.source, page, img, native_dpi(rows[page - 1]))
                return self._send(img.read_bytes(), "image/png")
        except LookupError as e:
            return self._err(str(e), HTTPStatus.NOT_FOUND)
        except (ValueError, IndexError, FileNotFoundError, RuntimeError) as e:
            return self._err(str(e))
        self._err("not found", HTTPStatus.NOT_FOUND)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length", 0))
        if n > 2_000_000:
            raise ValueError("too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def _post_patterns(self, parts) -> None:
        """POST /api/<work>/patterns/mine | patterns/<rule>/enabled | suggestions/decide | chat | chat/apply"""
        from . import patterns as pat

        work, _ = self._work_page(parts[1:2])
        body = self._body()
        if parts[2:] == ["structure"]:      # the assembler's view of a page being proofread (read-only)
            from . import assemble

            text = body.get("text")
            if not isinstance(text, str) or len(text) > 200_000:
                raise ValueError("text: the page's text")
            page = int(body.get("page") or 0)
            st = assemble.page_structure(work, page, text, assemble.check_types(body["types"]) if "types" in body else None)
            try:  # lines worth a second look, from the text alone (a place to look, never a correction)
                from . import suspects

                st["suspects"] = suspects.page_suspects(work, page, text, [ln.get("type") or "other" for ln in st.get("lines") or []])
            except Exception as e:  # never let the scorer break Proofread
                st["suspects"], st["suspects_error"] = [], str(e)[:200]
            try:  # the book's suggested fixes, on the page they belong to
                st["fixes"] = pat.page_fixes(work, page, text) if page else []
            except Exception as e:
                st["fixes"], st["fixes_error"] = [], str(e)[:200]
            return self._json(st)
        if parts[2:] == ["patterns", "mine"]:
            data = pat.merge_mined(work, include_claude=bool(body.get("include_claude")))
            return self._json({"rules": len(data["rules"])})
        if len(parts) == 5 and parts[2] == "patterns" and parts[4] == "enabled":
            pat.set_enabled(work, parts[3], bool(body.get("enabled")))
            return self._json({"ok": True})
        if parts[2:] == ["chat"]:
            from . import chat

            page, n, n2 = body.get("page"), body.get("n"), body.get("n2")
            m = chat.post(work, "user", str(body.get("text", "")), page=int(page) if page else None, n=int(n) if n else None,
                          n2=int(n2) if n2 else None, kind=body.get("kind") if body.get("kind") in ("check", "fix") else None,
                          by=members.who() if Handler.hosted else None)
            return self._json(m)
        if parts[2:] == ["chat", "reply"]:                 # a listener's answer, with proposed fixes
            from . import chat

            if work.restricted:
                raise ValueError(f"{work.id} is restricted: Claude doesn't answer about it")
            q = next((m for m in chat.load(work) if m["id"] == str(body.get("msg")) and m["role"] == "user"), None)
            if not q or (Handler.hosted and q.get("by") != members.who()):
                raise ValueError("no such question of yours")
            actions = [chat.check_action(work, {"type": "line", "page": f.get("page"), "n": f.get("n"), "to": f.get("to") or "",
                                                **({"delete": True} if f.get("delete") is True else {})})
                       for f in body.get("fixes") or []]
            actions += [chat.check_action(work, {"type": "rule", "id": r}) for r in body.get("rules") or []]
            return self._json(chat.post(work, "claude", str(body.get("text", "")), reply_to=q["id"], actions=actions or None))
        if parts[2:] == ["chat", "apply"]:
            from . import chat

            return self._json(chat.apply(work, str(body.get("msg", "")), int(body.get("index", -1)),
                                         who=members.who() if Handler.hosted else None))
        if parts[2] == "help":
            from . import help as hlp

            who = members.who()
            if len(parts) == 3:                          # ask: {page, n, question, to: [names], line}
                known = set(members.load()["members"]) if Handler.hosted else None
                return self._json(hlp.ask(work, int(body.get("page") or 0), int(body.get("n") or 0), str(body.get("question", "")),
                                          who, list(body.get("to") or []), str(body.get("line", "")), known))
            if len(parts) == 5 and parts[4] == "answer":
                return self._json(hlp.answer(work, parts[3], who, str(body.get("text", "")), str(body.get("reading", ""))))
            if len(parts) == 5 and parts[4] == "close":
                return self._json(hlp.close(work, parts[3], who))
            if len(parts) == 5 and parts[4] == "seen":
                hlp.seen(work, parts[3], who)
                return self._json({"ok": True})
            raise LookupError("not found")
        if parts[2:] == ["suggestions", "decide"]:
            items = body.get("items") or []
            if not isinstance(items, list) or not items or len(items) > 500:
                raise ValueError("items: 1-500 suggestions")
            done = [pat.decide(work, it, bool(body.get("accept"))) for it in items]
            return self._json({"done": len(done)})
        raise LookupError("not found")

    def _do_post(self):
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        if parts[:2] == ["api", "ocr"]:
            return self._ocr_post(parts[2:])
        if parts[:2] == ["api", "projects"]:
            from . import projects

            if self._role() not in ("coordinator", "admin"):
                return self._err("only a coordinator or admin edits projects", HTTPStatus.FORBIDDEN)
            try:
                b = self._body()
                if parts == ["api", "projects"]:                                   # create, or change (with id)
                    return self._json(projects.save(b, members.who()))
                if len(parts) == 4 and parts[3] == "books":                       # add / remove books
                    return self._json(projects.books(parts[2], b.get("add") or [], b.get("remove") or [], members.who()))
                if len(parts) == 4 and parts[3] == "delete":
                    return self._json({"deleted": projects.delete(parts[2])})
                return self._err("not found", HTTPStatus.NOT_FOUND)
            except (ValueError, TypeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts == ["api", "fix", "answer"]:             # the local AI worker's edits, as proposals to apply
            from . import fixer

            if self.hosted and self._role() == "reader":
                return self._err("readers don't run workers", HTTPStatus.FORBIDDEN)
            try:
                return self._json(fixer.submit(self.works, self._body()))
            except (ValueError, LookupError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts == ["api", "helper", "answer"]:          # a member's Claude helper, answering their question
            from . import helper

            try:
                return self._json(helper.submit(self.works, members.who() if self.hosted else None, self._body()))
            except (ValueError, LookupError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts[:2] == ["api", "auth"]:
            if not self.hosted:
                return self._err("signing in is only for a hosted server", HTTPStatus.NOT_FOUND)
            return self._auth_post(parts)
        if parts == ["api", "librarian", "index", "rebuild"]:
            try:
                _librarian()
                from librarian import index

                if self._role() not in ("coordinator", "admin"):
                    return self._err("only a coordinator or admin rebuilds the search index", HTTPStatus.FORBIDDEN)
                return self._json(index.rebuild_async(members.who()))
            except (ValueError, RuntimeError) as e:
                return self._err(str(e))
        if parts == ["api", "librarian", "import"]:
            try:
                _librarian()
                from librarian import importer

                n = int(self.headers.get("Content-Length", 0))
                if n > importer.MAX_UPLOAD + 100_000:
                    raise ValueError("file too large (20 MB at most)")
                b = json.loads(self.rfile.read(n) or b"{}")
                if b.get("gretil"):
                    return self._json(importer.from_gretil(str(b["gretil"]), str(b.get("title") or "") or None))
                if b.get("muktabodha"):
                    return self._json(importer.from_muktabodha(str(b["muktabodha"]), bool(b.get("plain"))))
                up = b.get("upload") or {}
                if up.get("text"):
                    return self._json(importer.from_upload(str(up.get("name") or "upload.xml"), str(up["text"]),
                                                           *(str(up.get(k) or "") for k in ("title", "author", "licence", "source"))))
                raise ValueError("say what to import: a GRETIL file or an uploaded TEI file")
            except (ValueError, RuntimeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts == ["api", "librarian", "study", "reply"]:     # a listener's answer
            try:
                from librarian import study

                b = self._body()
                q = next((m for m in study.load() if m["id"] == str(b.get("reply_to"))), None)
                if not q or (Handler.hosted and q.get("by") != members.who()):
                    raise ValueError("no such question of yours")
                return self._json(study.post("claude", str(b.get("text", "")), reply_to=q["id"],
                                             cites=[str(c) for c in b.get("cites") or []], by="claude"))
            except (ValueError, RuntimeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts[:3] == ["api", "librarian", "audio"]:          # a recording pushed from a member's machine, or marked
            try:
                _, _, store = _librarian()
                from librarian import audio

                if Handler.hosted and self._role() == "reader":
                    raise ValueError("readers don't add or mark recordings")
                b = self._body()
                if parts[3:] == ["queue"]:                    # "Read aloud": coordinators queue a whole work
                    if self._role() not in ("coordinator", "admin"):
                        raise ValueError("only a coordinator or admin asks for a work to be read aloud")
                    return self._json(audio.queue_add(str(b.get("work", "")), members.who() or "someone"))
                u = store.get(str(b.get("unit", "")), context=0)
                if not u:
                    raise LookupError("no such passage")
                reviewer = not Handler.hosted or self._role() in ("validator", "coordinator", "admin")
                if parts[3:] == ["mark"]:                     # "Sounds right" (validators and up) or "Flag" (anyone but readers)
                    if str(b.get("status")) == "checked" and not reviewer:
                        raise PermissionError("validators, coordinators and admins approve recordings; you can flag one")
                    return self._json(audio.mark(u["id"], str(b.get("status", "")), members.who() or "someone", str(b.get("note", ""))))
                if parts[3:] == ["rerecord"]:                 # "Record again": a new take, read with the work's next run
                    if not reviewer:
                        raise PermissionError("validators, coordinators and admins ask for a new take")
                    m = audio.rerecord(u["id"], members.who() or "someone", str(b.get("note", "")))
                    return self._json(m | {"queue": audio.queue_add(u["work"], members.who() or "someone")})
                if parts[3:] == []:
                    import base64

                    have, m = audio.meta(u["id"]), b.get("meta") or {}
                    if have and have.get("status") not in ("ai", "redo") and m.get("status", "ai") == "ai":
                        return self._json(have | {"kept": True})   # listened to here: an AI-only copy doesn't replace it
                    return self._json(audio.put(u, base64.b64decode(str(b.get("data", ""))), m))
                raise LookupError("not found")
            except LookupError as e:
                return self._err(str(e), HTTPStatus.NOT_FOUND)
            except PermissionError as e:
                return self._err(str(e), HTTPStatus.FORBIDDEN)
            except (ValueError, RuntimeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts[:3] == ["api", "librarian", "words"]:          # store a reading (from a volunteer's Claude), or check one
            try:
                _, _, store = _librarian()
                from librarian import words

                if Handler.hosted and self._role() == "reader":
                    raise ValueError("readers don't add or check readings")
                b = self._body()
                if parts[3:] == ["merge"]:                  # a machine's readings of a work, merged verse by verse
                    work, recs = str(b.get("work", "")), b.get("records") or {}
                    if not isinstance(recs, dict) or len(recs) > 20000:
                        raise ValueError("records: {verse id: reading}")
                    units = {uid: u for uid in recs if (u := store.get(uid, context=0)) and u["work"] == work}
                    return self._json(words.merge(work, recs, units))
                u = store.get(str(b.get("unit", "")), context=0)
                if not u:
                    raise LookupError("no such passage")
                who = members.who() or "someone"
                if parts[3:] == ["comment"]:                 # anyone but readers: a remark, or a redraft asked of Claude
                    w = b.get("word")
                    return self._json(words.comment(u["work"], u["id"], who, str(b.get("text", "")),
                                                    int(w) if w is not None else None, bool(b.get("redraft"))))
                if parts[3:] in (["check"], ["review"], ["approve"], ["edit"]):
                    if Handler.hosted and self._role() not in ("validator", "coordinator", "admin"):
                        raise PermissionError("validators, coordinators and admins review, edit and approve readings")
                    if parts[3:] == ["edit"]:
                        return self._json(words.edit(u, b.get("reading") or {}, who))
                    fn = {"check": words.check, "review": words.review, "approve": words.approve}[parts[3]]
                    return self._json(fn(u["work"], u["id"], who))
                if parts[3:] == []:
                    by = str(b.get("by") or "")[:120] or f"Claude (AI reading, for {members.who()})"
                    return self._json(words.put(u, b.get("reading") or {}, by))
                raise LookupError("not found")
            except LookupError as e:
                return self._err(str(e), HTTPStatus.NOT_FOUND)
            except PermissionError as e:
                return self._err(str(e), HTTPStatus.FORBIDDEN)
            except (ValueError, RuntimeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts[:3] == ["api", "librarian", "notes"]:            # write, change, share or delete one's own notes
            try:
                from librarian import notes

                b = self._body()
                me = (members.who() if Handler.hosted else None) or notes.LOCAL
                if parts[3:] == [] and b.get("from_message"):     # keep one of Claude's answers as one's own note
                    return self._json(notes.from_answer(me, str(b["from_message"]), members.who() if Handler.hosted else None))
                if parts[3:] == []:
                    return self._json(notes.add(me, str(b.get("work") or ""), str(b.get("text") or ""), str(b.get("unit") or "") or None,
                                                str(b.get("quote") or "") or None, bool(b.get("shared"))))
                if len(parts) == 4:
                    if b.get("delete"):
                        notes.delete(me, parts[3])
                        return self._json({"deleted": parts[3]})
                    return self._json(notes.update(me, parts[3], b.get("text") if "text" in b else None,
                                                   bool(b["shared"]) if "shared" in b else None))
                raise LookupError("not found")
            except LookupError as e:
                return self._err(str(e), HTTPStatus.NOT_FOUND)
            except (ValueError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts == ["api", "librarian", "study"]:
            try:
                _librarian()
                from librarian import study

                b = self._body()
                unit = str(b.get("unit") or "") or None
                mine = None
                if b.get("include_notes") and unit:                  # the asker's own notes on it, by their choice
                    from librarian import notes

                    mine = [{"text": n["text"], **({"quote": n["quote"]} if n.get("quote") else {})}
                            for n in notes.mine((members.who() if Handler.hosted else None) or notes.LOCAL, unit=unit)]
                return self._json(study.post("user", str(b.get("text", "")), unit=unit,
                                             quote=str(b.get("quote") or "") or None, by=members.who() or "", notes=mine or None))
            except (ValueError, RuntimeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts[:3] == ["api", "librarian", "eval"]:
            try:
                return self._json(_librarian_eval_post(parts[3:], self._body(), self._role() if Handler.hosted else "admin"))
            except PermissionError as e:
                return self._err(str(e), HTTPStatus.FORBIDDEN)
            except LookupError as e:
                return self._err(str(e), HTTPStatus.NOT_FOUND)
            except (ValueError, RuntimeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if parts == ["api", "catalog", "refresh"]:
            return self._json(_start_refresh())
        if len(parts) == 3 and parts[:2] == ["api", "board"]:
            try:
                b = self._body() if parts[2] != "sync" else {}
                key = str(b.get("key", ""))
                if parts[2] != "sync" and not re.fullmatch(r"[0-9a-f]{40}", key):
                    raise ValueError("key: the book's SHA-1")
                return self._json(_start_job(parts[2], key, type(self), b.get("restricted")))
            except LookupError as e:
                return self._err(str(e), HTTPStatus.NOT_FOUND)
            except (ValueError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if len(parts) >= 3 and parts[0] == "api" and parts[2] in ("patterns", "suggestions", "chat", "structure", "help"):
            try:
                return self._post_patterns(parts)
            except LookupError as e:
                return self._err(str(e), HTTPStatus.NOT_FOUND)
            except PermissionError as e:
                return self._err(str(e), HTTPStatus.FORBIDDEN)
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if len(parts) == 3 and parts[0] == "api" and parts[2] == "htr":        # Pages → Manuscript models: start a job
            from . import htrjobs

            if self._role() not in ("coordinator", "admin"):
                return self._err("only a coordinator or admin trains or runs a manuscript's models", HTTPStatus.FORBIDDEN)
            try:
                work, _ = self._work_page(parts[1:2])
                b = self._body()
                return self._json(htrjobs.start(work, str(b.get("action", "")), members.who() or "someone",
                                                model=str(b.get("model") or ""), force=bool(b.get("force"))))
            except RuntimeError as e:
                return self._err(str(e), HTTPStatus.CONFLICT)
            except LookupError as e:
                return self._err(str(e), HTTPStatus.NOT_FOUND)
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        if len(parts) == 4 and parts[0] == "api" and parts[3] == "lines":      # a person confirms the line positions
            from . import pagelines

            if self.hosted and self._role() == "reader":
                return self._err("readers don't change pages", HTTPStatus.FORBIDDEN)
            try:
                work, page = self._work_page(parts[1:3])
                if page is None:
                    raise ValueError("bad page")
                return self._json(pagelines.save(work, page, self._body().get("lines"), members.who()))
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as e:
                return self._err(str(e))
        # Otherwise only writes ground truth for a known work and page: POST /api/<work>/<page>/groundtruth
        if not (len(parts) == 4 and parts[0] == "api" and parts[3] == GT):
            return self._err("not found", HTTPStatus.NOT_FOUND)
        try:
            work, page = self._work_page(parts[1:3])
            if page is None:
                raise ValueError("bad page")
            n = int(self.headers.get("Content-Length", 0))
            if n > 2_000_000:
                raise ValueError("too large")
            body = json.loads(self.rfile.read(n))
            from . import ladder

            text = body["text"]
            if not isinstance(text, str):
                raise ValueError("text must be a string")
            # The page's status on the ladder (an older viewer sends only "verified").
            status = body.get("status") or ("proofread" if body.get("verified") else "draft")
            path = _gt_path(work, page)
            meta_path = path.with_suffix(".meta.json")
            old_meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
            # Saved by someone else since this person opened the page? Refuse rather than overwrite.
            if "rev" in body and str(body.get("rev") or "") != _rev(work, page):
                who_last = old_meta.get("saved_by") or old_meta.get("reviewer") or "someone"
                when = str(old_meta.get("saved", ""))[11:16]
                return self._err(f"{who_last} saved this page{(' at ' + when + ' UTC') if when else ''} after you opened it. "
                                 "Reload the page to see their changes (your edits are kept in this browser), then save again.",
                                 HTTPStatus.CONFLICT)
            # Check the step first (e.g. validating your own proofreading), so a refusal changes nothing.
            # Keep what's already recorded (the reading it started from, fixes applied).
            meta = ladder.change(old_meta, status, members.who(), str(body.get("note", ""))[:2000])
            if body.get("base") and not meta.get("base"):      # the reading the page started from
                meta["base"] = str(body["base"])[:200]
            from . import assemble

            # The types a person set on lines (an older viewer doesn't send them: those saved are kept).
            kept = assemble.check_types(body["types"]) if "types" in body else meta.get("line_types") or []
            meta["line_types"] = assemble.place_types([ln.strip() for ln in text.split("\n") if ln.strip()], kept)
            if not meta["line_types"]:
                del meta["line_types"]
            from . import history

            history.record(work, page, text, meta, "save")       # every version is kept
            path.parent.mkdir(parents=True, exist_ok=True)
            meta["saved_by"] = members.who()
            path.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            try:  # learn from this correction straight away: its fixes are suggested on the other pages
                from . import patterns as pat

                pat.merge_mined(work)
            except Exception:
                pass
            self._json({"saved": str(path), "status": meta["status"], "rev": _rev(work, page)})
        except LookupError as e:
            self._err(str(e), HTTPStatus.NOT_FOUND)
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            self._err(str(e))


HOME = (b"<!doctype html><meta charset=utf-8><title>Agama Mancha</title>"
        b"<script>location.replace(location.hash ? '/proofread' + location.hash : '/library')</script>"
        b"<noscript><a href='/library'>Agama Mancha: the Library</a></noscript>")


def _librarian():
    """The librarian is an optional extra; say how to install it rather than failing obscurely."""
    try:
        from librarian import evals, index, store
    except ImportError as e:
        raise RuntimeError(f"the librarian isn't installed here ({e.name}): run `uv sync --extra librarian`") from None
    return evals, index, store


def _librarian_get(parts: list[str], q: dict) -> object:
    evals, index, store = _librarian()
    one = lambda k, d="": (q.get(k) or [d])[0]
    if parts == ["works"]:
        return store.catalog()
    if parts == ["search"]:
        query = one("q").strip()
        if not query:
            raise ValueError("q: what to search for")
        hits = index.search(query, k=min(int(one("k", "10") or 10), 50), work=one("work") or None, layer=one("layer") or None)
        out = []
        for h in hits:
            u = store.get(h["id"], context=0)
            if u:
                u.pop("neighbours", None)
                out.append(u | {"found_by": {x: h[x] for x in ("keyword", "meaning") if x in h},
                                "n_commentary": len(u.pop("commentary", []))})
        return out
    if parts == ["unit"]:
        return store.get(one("id"), context=2) or {"error": "no such unit"}
    if parts == ["muktabodha"]:                        # the Muktabodha digital library's e-texts, searchable
        from librarian import etext, muktabodha

        have = {w.get("file"): w["id"] for w in etext.works() if w.get("origin") == "Muktabodha"}
        items = muktabodha.search(one("q"), limit=60)
        return {"total": len(muktabodha.catalogue()), "items": [x | {"imported": have.get(x["file"])} for x in items]}
    if parts == ["muktabodha", "preview"]:             # what an import would give: the split, counts, samples
        from librarian import muktabodha

        return muktabodha.preview(one("file"), plain=one("plain") in ("1", "true", "yes"))
    if parts == ["gretil"]:
        from librarian import etext, gretil

        have = {w.get("file"): w["id"] for w in etext.works()}
        q = one("q").strip()
        items = gretil.search(q, limit=60) if q else gretil.catalogue()[:60]
        return {"total": len(gretil.catalogue()), "items": [x | {"imported": have.get(Path(x["path"]).name)} for x in items]}
    if parts == ["import"]:
        from librarian import importer

        return importer.status()
    if parts == ["index"]:                             # the search index in use, and any rebuild under way
        from librarian import index

        return index.status()
    if parts == ["study"]:
        from librarian import study

        me = members.who() if Handler.hosted else None
        return {"messages": study.thread(me)[-120:], "listening": study.listening(me), "me": me}
    if parts == ["study", "next"]:                     # a member's listener, long-polling for their questions
        from librarian import study

        m = study.wait(timeout=min(float(one("timeout", "25") or 25), 55), who=members.who() if Handler.hosted else None)
        return {"message": m, "context": store.get(m["unit"], context=2) if m and m.get("unit") else None}
    if parts == ["read"]:                              # a chapter; with build=vNNN, as that build has it
        return store.context(one("id"), one("chapter") or None, one("build") or None) or {"error": "no such unit"}
    if parts == ["cite"]:                              # how to cite a passage (pinned to its build)
        return store.citation(one("id"), one("build") or None, one("base")[:200]) or {"error": "no such unit"}
    if parts == ["words"]:                             # the slow-study layer: a verse's reading and scansion
        from librarian import words

        if one("work"):                                # which verses of a work have a reading, and how far checked
            return {uid: {"status": r.get("status"), **({"redo": True} if r.get("redo") else {}),
                          **({"comments": len(r["comments"])} if r.get("comments") else {})}
                    for uid, r in words.of_work(one("work")).items()}
        u = store.get(one("id"), context=0)
        if not u:
            raise LookupError("no such passage")
        rec = words.get(u["work"], u["id"])
        return {"unit": u["id"], "iast": u.get("iast"), "scan": words.scan(u.get("iast") or ""), "reading": rec,
                "stale": bool(rec and words.stale(rec, u)), "dictionary": _dictionary_for(rec),
                "history": [{"at": h["at"], "why": h["why"], "status": h["reading"].get("status")} for h in words.history(u["work"], u["id"])]}
    if parts == ["review"]:                            # Review: per work, how far its AI readings and recordings are checked
        from librarian import audio, words

        out = []
        for w in sorted(set(words.works_read()) | set(audio.works_recorded())):
            rs, ms = words.of_work(w), audio.of_work(w)
            r = {k: sum(1 for x in rs.values() if x.get("status") == k) for k in words.STATUSES}
            r["redraft"] = sum(1 for x in rs.values() if x.get("redo"))
            m = {k: sum(1 for x in ms.values() if x.get("status") == k) for k in audio.STATUSES}
            out.append({"work": w, "title": store.work(w).get("title") or w, "readings": r, "recordings": m})
        return out
    if parts == ["audio"]:                             # which verses of a work have a recording, and their state
        from librarian import audio

        return audio.of_work(one("work"))
    if parts == ["audio", "queue"]:                    # reading aloud on the server: is it on, how far is a work
        from librarian import audio

        try:
            return audio.queue_status(one("work") or None)
        except ValueError as e:
            raise LookupError(str(e)) from None
    if parts == ["lookup", "status"]:                  # whether ByT5-Sanskrit is reading in context here
        from librarian import segmenter

        return segmenter.status()
    if parts == ["lookup"]:                            # a word as printed → MW entries (no AI); the verse's reading first
        from librarian import dictionary, lookup, words

        if not dictionary.available():
            raise LookupError("no dictionary on this server yet: librarian dictionary fetch")
        if one("text"):                                # a selected phrase or a whole verse, word by word, in brief
            uid = one("unit")
            rec = words.get(uid.split("/")[0], uid) if uid else None
            out = lookup.phrase(one("text")[:1500], rec)
            if rec:
                out["reading_status"] = rec.get("status", "ai")
            return out
        word = one("word").strip()[:80]
        uid = one("unit")
        grp = None
        if uid:                                        # read in its passage: the model sees the sentence
            from librarian import segmenter, store

            u = store.get(uid, context=0)
            if u and segmenter.available():
                ws = lookup.WORD.findall(u.get("iast") or u.get("text") or "")
                g = segmenter.groups(" ".join(ws), ws)
                key = lookup.to_slp1(word)
                k = next((i for i, w in enumerate(ws) if lookup.to_slp1(w) == key), None)
                grp = g[k] if g and k is not None else None
        out = lookup.analyse(word, grp)
        if uid:
            rec = words.get(uid.split("/")[0], uid)
            key = lookup.to_slp1(word)
            for w in (rec or {}).get("words", []):
                if lookup.to_slp1(w.get("surface", "")) == key:
                    out["reading"] = {"word": w, "status": rec.get("status", "ai")}
                    break
        return out
    if parts == ["root"]:                              # a root's words across every read verse
        from librarian import words

        r = words.root_key(one("r"))
        occ = words.root_index().get(r, [])
        for o in occ:
            u = store.get(o["unit"], context=0)
            o["title"], o["iast"] = (u["title"], u.get("iast")) if u else ("", "")
        from librarian import dictionary

        return {"root": r, "occurrences": occ, "dictionary": dictionary.root(r),
                "credit": dictionary.CREDIT if dictionary.available() else None, "licence": dictionary.LICENCE_URL}
    if parts == ["eval"]:
        return {"questions": evals.load(), "types": evals.TYPES, "last_run": evals.last_run()}
    if parts and parts[0] == "notes":                  # a member's own notes, and others' shared ones
        from librarian import notes

        me = (members.who() if Handler.hosted else None) or notes.LOCAL
        if parts == ["notes"]:
            return {"mine": notes.mine(me, one("work") or None, one("unit") or None),
                    "shared": notes.shared(one("work") or None, one("unit") or None, but=me)}
        if parts == ["notes", "counts"]:
            return notes.counts(me, one("work"))
        if parts == ["notes", "reading"]:                  # a work's verses with the member's own notes under them
            return notes.reading(me, one("work"), one("only") == "1")
        if parts == ["notes", "export"]:                   # the member's own notes as Markdown, to download
            return {"markdown": notes.as_markdown(me, one("work") or None)}
        raise LookupError("not found")
    if parts == ["eval", "builds"]:                    # the stored index builds that can be compared
        return index.builds()
    if parts == ["eval", "pool"]:                      # passages to judge for these builds (blind), with any AI draft
        return _pool_items(evals, store, _builds_arg(one("builds")), limit=min(500, int(one("limit", "200") or 200)))
    if parts == ["eval", "compare"]:                   # each build scored on all judgments so far, and who won where
        return evals.compare(_builds_arg(one("builds")), include_ai=one("ai", "1") != "0")
    raise LookupError("not found")


def _librarian_eval_post(parts: list[str], body: dict, role: str) -> object:
    """Evaluation: run it; the owner's corrections to a question; judging a passage. Validators and up
    change questions and judge; anyone but readers may send an AI judgment (labelled, never over a person's)."""
    evals, _, _ = _librarian()
    reviewer = role in ("validator", "coordinator", "admin")
    if parts == ["run"]:
        return evals.run(only_approved=bool(body.get("only_approved")))
    if parts == ["judge"]:
        ai = bool(body.get("ai"))
        if (ai and role == "reader") or (not ai and not reviewer):
            raise PermissionError("validators, coordinators and admins judge passages")
        by = members.who() or "unknown"
        if ai:
            by = str(body.get("by") or "")[:120] or f"Claude (AI judgment, for {by})"
        return evals.judge(str(body.get("question", "")), str(body.get("unit", "")), str(body.get("grade", "")), by, ai,
                           str(body.get("why", "")))
    if len(parts) == 1:
        if not reviewer:
            raise PermissionError("validators, coordinators and admins change the evaluation questions")
        return evals.update(parts[0], body, members.who() or "unknown")
    raise LookupError("not found")


def _builds_arg(v: str) -> list:
    """?builds=current,build-2026… → [None, 'build-2026…'] (the one in use, and stored builds)."""
    out = [None if b.strip() in ("", "current") else b.strip() for b in (v or "current").split(",")][:3]
    return out or [None]


def _pool_items(evals, store, builds: list, limit: int = 200) -> list[dict]:
    """The pooled passages nobody has judged yet, with the question and the passage (never which build
    found it), and any AI draft judgment."""
    j, qs, out = evals.judgments(), {q["id"]: q for q in evals.load()}, []
    for qid, uids in evals.pool(builds).items():
        for uid in uids:
            u = store.get(uid, context=0)
            if not u:
                continue
            d = j.get(qid, {}).get(uid)
            out.append({"question_id": qid, "question": qs[qid]["question"], "type": qs[qid].get("type"), "unit": uid,
                        "work": store.work(u["work"]).get("title") or u["work"], "text": u.get("text"), "iast": u.get("iast"),
                        "layer": u.get("layer"), "ai": {"grade": d["grade"], "why": d.get("why", "")} if d and d.get("ai") else None})
            if len(out) >= limit:
                return out
    return out


def _dictionary_for(rec: dict | None) -> dict:
    """Monier-Williams entries for a reading's lemmas (and compound members'), first entry each."""
    from librarian import dictionary

    if not rec or not dictionary.available():
        return {}
    out = {}
    for w in rec.get("words", []):
        for x in [w, *w.get("parts", [])]:
            lemma = str(x.get("lemma") or x.get("word") or "").split(" ")[0].strip("()")
            if lemma and lemma not in out:
                try:
                    es = dictionary.lookup(lemma, limit=1, senses=4)
                except Exception:  # noqa: BLE001 - a dictionary problem never breaks the reading itself
                    es = []
                if es:
                    out[lemma] = es[0]
    return {"entries": out, "credit": dictionary.CREDIT, "licence": dictionary.LICENCE_URL} if out else {}


class Server(ThreadingHTTPServer):
    """Python's default waiting line for new connections is 5: a browser opening a page makes several
    requests in parallel, so a few members at once overflowed it and were turned away ("connection
    reset"). 128 is the operating system's usual limit."""
    request_queue_size = 128
    daemon_threads = True


def serve(port: int = 8791, open_browser: bool = True, page: str | None = None,
          host: str = "127.0.0.1", hosted: bool = False) -> None:
    Handler.works = load_works()
    Handler.hosted = hosted
    from librarian import segmenter

    segmenter.preload()                                # ByT5-Sanskrit, when AMOCR_SEGMENTER=on: loads in the background
    if host not in ("127.0.0.1", "localhost", "::1") and not hosted:
        raise SystemExit("refusing to serve beyond this machine without --hosted (members only): "
                         "the scans and text are for Vimarsha's internal use")
    if hosted and not members.load()["members"]:
        raise SystemExit('hosted mode needs members first: amocr member add "<name>" --role admin')
    # macOS lets us bind 127.0.0.1:port even when another process holds *:port,
    # and requests may then reach that other process. Refuse instead.
    with socket.socket() as probe:
        probe.settimeout(0.5)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            raise SystemExit(f"port {port} is already in use by another process; pass --port")
    httpd = Server((host, port), Handler)
    if os.environ.get("AMOCR_LOCAL_AI", "auto") != "off":     # Ollama on this machine: the server edits itself
        from . import fixer

        threading.Thread(target=fixer.serve_locally, args=(Handler.works,), name="local AI", daemon=True).start()
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}/" + (f"proofread#{page}" if page else "")
    print(f"amocr viewer at {url}  (Ctrl-C to stop)", flush=True)
    if hosted:
        print(f"HOSTED, members only, listening on {host}:{port}. {len(members.load()['members'])} member(s). "
              "Plain HTTP: fine for a trial on a home network; a real deployment puts it behind HTTPS and a gate "
              "(docs/plan.md).", flush=True)
        open_browser = False
    elif os.environ.get("SSH_CONNECTION"):
        # Running over SSH: the browser is on the other machine. Never bind wider; tunnel instead.
        print(
            "SSH session detected. On the machine you're browsing from, run\n"
            f"  ssh -N -L {port}:127.0.0.1:{port} {getpass.getuser()}@{socket.gethostname()}\n"
            "(use whatever host name you normally ssh to), then open\n"
            f"  http://localhost:{port}/" + (f"proofread#{page}" if page else "") + "\n"
            f"Or add the tunnel to your open ssh session: press Enter, type ~C, then -L {port}:127.0.0.1:{port}",
            flush=True,
        )
        open_browser = False
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
