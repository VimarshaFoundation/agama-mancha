"""The member site's server: one page (app.html), its JSON API, and lesson media for those who may open them.

It listens on this machine only; the tunnel or proxy in front adds HTTPS (docs/deploy-mac.md). Access is decided
here on every request (store.may_open, courses.locked), never in the browser.
"""

from __future__ import annotations

import json
import math
import mimetypes
import re
import socket
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from importlib.resources import files
from urllib.parse import unquote, urlparse

from amocr.server import Server

from . import courses, store

STATIC = {"/app.js": ("app.js", "text/javascript"), "/app.css": ("app.css", "text/css"),
          "/icon.svg": ("icon.svg", "image/svg+xml"), "/manifest.json": ("manifest.json", "application/manifest+json")}
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; frame-src " + " ".join("https://" + h for h in courses.EMBED_HOSTS)
       + "; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
MAX_BODY = 64 * 1024


class Refused(Exception):
    def __init__(self, status: HTTPStatus, msg: str):
        super().__init__(msg)
        self.status = status


def _card(c: dict, me: dict | None, prog: dict) -> dict:
    """A course as the catalogue shows it."""
    p = prog.get(c["slug"])
    ids = [s["id"] for s in courses.steps(c)]
    done = (p["done"] if p else set()) & set(ids)
    out = {k: c.get(k) for k in ("slug", "title", "teacher", "language", "topic", "access", "price")}
    out |= {"in_plan": bool(c.get("in_plan")), "steps": len(ids), "open": store.may_open(me, c), "started": p is not None,
            "done": len(done), "at": p["at"] if p else None}
    if out["open"]:
        nxt = courses.next_step(c, done, p["last"] if p else None)
        out["next"] = next(({"id": s["id"], "title": s["title"]} for s in courses.steps(c) if s["id"] == nxt), None)
    return out


def _outline(c: dict, me: dict | None, prog: dict) -> dict:
    """The course page: its lesson titles too, except an initiates' course to anyone else."""
    out = _card(c, me, prog)
    if c["access"] == "initiates" and not out["open"]:
        return out | {"about": None, "sections": []}
    done = prog.get(c["slug"], {}).get("done", set())
    shut = courses.locked(c, done)
    return out | {"about": c.get("about"), "sections": [{"title": s["title"], "steps": [
        {"id": st["id"], "title": st["title"], "done": st["id"] in done, "locked": st["id"] in shut,
         "kinds": sorted({b["type"] for b in st["blocks"]})} for st in s["steps"]]} for s in c["sections"]]}


def _lesson(me: dict | None, slug: str, step: str) -> tuple[dict, dict, set[str]]:
    """(course, step, done) when this member may open the step now; else Refused."""
    c = store.course(slug)
    st = next((s for s in courses.steps(c) if s["id"] == step), None) if c else None
    if not me:
        raise Refused(HTTPStatus.UNAUTHORIZED, "sign in to open lessons")
    if c and not store.may_open(me, c):
        raise Refused(HTTPStatus.FORBIDDEN, "this course isn't open to you yet")
    if not st:
        raise Refused(HTTPStatus.NOT_FOUND, "no such lesson")
    done = store.progress(me["id"]).get(slug, {}).get("done", set())
    if step in courses.locked(c, done):
        raise Refused(HTTPStatus.FORBIDDEN, "finish the lessons before this one first")
    return c, st, done


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    # ---- replies
    def _head(self, status, ctype: str, length: int, **headers) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        for k, v in ({"Cache-Control": "no-store"} | {k.replace("_", "-"): v for k, v in headers.items()}).items():
            self.send_header(k, v)
        self.end_headers()

    def _json(self, obj, status=HTTPStatus.OK, **headers) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode()
        self._head(status, "application/json; charset=utf-8", len(body), **headers)
        self.wfile.write(body)

    def _file(self, name: str, ctype: str, **headers) -> None:
        body = (files("vimarsha") / name).read_bytes()
        self._head(HTTPStatus.OK, ctype + "; charset=utf-8", len(body), **headers)
        self.wfile.write(body)

    # ---- who is asking
    def _sid(self) -> str | None:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "vf_session":
                return v
        return None

    def _cookie(self, sid: str | None) -> str:
        https = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower() == "https"
        # Lax, not Strict: a lesson link in an email or from Agama Mancha must arrive signed in.
        flags = "HttpOnly; SameSite=Lax; Path=/" + ("; Secure" if https else "")
        return f"vf_session={sid or ''}; {flags}; Max-Age={store.SESSION_DAYS * 86400 if sid else 0}"

    def _body(self) -> dict:
        # Only JSON: another site's form can't send it, so a member's browser can't be made to post here.
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            raise Refused(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "send JSON")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= MAX_BODY:
                raise Refused(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "too long")
            b = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise Refused(HTTPStatus.BAD_REQUEST, "that isn't JSON") from None
        if not isinstance(b, dict):
            raise Refused(HTTPStatus.BAD_REQUEST, "send a JSON object")
        return b

    def _run(self, fn) -> None:
        try:
            url = urlparse(self.path)
            fn(url.path, [unquote(p) for p in url.path.strip("/").split("/")])
        except Refused as e:
            self._json({"error": str(e)}, e.status)
        except PermissionError as e:
            self._json({"error": str(e)}, HTTPStatus.TOO_MANY_REQUESTS)
        except ValueError as e:
            self._json({"error": str(e)}, HTTPStatus.BAD_REQUEST)
        except (BrokenPipeError, ConnectionResetError):     # a player that seeks drops its old request
            self.close_connection = True

    def do_GET(self):
        self._run(self._get)

    def do_POST(self):
        self._run(self._post)

    # ---- GET
    def _get(self, path: str, parts: list[str]) -> None:
        if path in STATIC:
            return self._file(*STATIC[path])
        if path == "/theme.css":                              # the look shared with Agama Mancha
            body = (files("amocr") / "theme.css").read_bytes()
            self._head(HTTPStatus.OK, "text/css; charset=utf-8", len(body))
            return self.wfile.write(body)
        if parts[0] == "media":
            return self._media(parts[1:])
        if parts[0] != "api":                                 # every page is the app; it reads the address
            return self._file("app.html", "text/html", Content_Security_Policy=CSP)
        me = store.session(self._sid())
        prog = store.progress(me["id"]) if me else {}
        if parts == ["api", "me"]:
            return self._json({"me": {"name": me["name"], "email": me["email"], "grants": sorted(me["grants"])} if me else None})
        if parts == ["api", "courses"]:
            return self._json({"courses": [_card(c, me, prog) for c in store.all_courses()]})
        if len(parts) == 3 and parts[1] == "courses":
            c = store.course(parts[2])
            if not c:
                raise Refused(HTTPStatus.NOT_FOUND, "no such course")
            return self._json(_outline(c, me, prog))
        if len(parts) == 5 and parts[1] == "courses" and parts[3] == "steps":
            c, st, _ = _lesson(me, parts[2], parts[4])
            at = store.playback(me["id"], c["slug"], st["id"])
            blocks = []
            for i, b in enumerate(st["blocks"]):
                if b["type"] in ("video", "audio"):           # an address on this server, not the file's name
                    src = f"/media/{c['slug']}/{st['id']}/{i}"
                    b = {"type": b["type"], "title": b["title"], "src": src, "at": at.get(i, 0),
                         "captions": {lang: f"{src}/{lang}" for lang in b.get("captions", {})}}
                blocks.append(b)
            return self._json({"id": st["id"], "title": st["title"], "blocks": blocks, "course": _outline(c, me, prog)})
        raise Refused(HTTPStatus.NOT_FOUND, "not found")

    def _media(self, parts: list[str]) -> None:
        """/media/<course>/<step>/<block>[/<caption language>], with ranges (players seek, iPhones insist)."""
        if len(parts) not in (3, 4) or not re.fullmatch(r"\d{1,3}", parts[2]):
            raise Refused(HTTPStatus.NOT_FOUND, "not found")
        _, st, _ = _lesson(store.session(self._sid()), parts[0], parts[1])
        b = st["blocks"][int(parts[2])] if int(parts[2]) < len(st["blocks"]) else {}
        name = b.get("captions", {}).get(parts[3]) if len(parts) == 4 else b.get("file")
        f = store.media() / name if name else None
        if not f or not f.is_file():
            raise Refused(HTTPStatus.NOT_FOUND, "this recording isn't here yet")
        size = f.stat().st_size
        ctype = "text/vtt" if len(parts) == 4 else mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        start, end, status, extra = 0, size - 1, HTTPStatus.OK, {}
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m[1] or m[2]):
            if m[1]:
                start, end = int(m[1]), min(int(m[2]), size - 1) if m[2] else size - 1
            else:
                start = max(0, size - int(m[2]))
            if start > end:
                return self._head(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE, ctype, 0, Content_Range=f"bytes */{size}")
            status, extra = HTTPStatus.PARTIAL_CONTENT, {"Content_Range": f"bytes {start}-{end}/{size}"}
        left = end - start + 1
        self._head(status, ctype, left, Accept_Ranges="bytes", **extra)
        with f.open("rb") as fh:
            fh.seek(start)
            while left > 0 and (chunk := fh.read(min(left, 256 * 1024))):
                self.wfile.write(chunk)
                left -= len(chunk)

    # ---- POST
    def _post(self, path: str, parts: list[str]) -> None:
        b = self._body()
        if path in ("/api/login", "/api/invite"):
            if path == "/api/login":
                who = store.verify(str(b.get("email", "")), str(b.get("password", "")))
                if who is None:
                    raise Refused(HTTPStatus.UNAUTHORIZED, "wrong email or password")
            else:
                who = store.use_invite(str(b.get("code", "")), str(b.get("password", "")))
            return self._json({"ok": True}, Set_Cookie=self._cookie(store.new_session(who)))
        if path == "/api/logout":
            store.end_session(self._sid())
            return self._json({"ok": True}, Set_Cookie=self._cookie(None))
        if len(parts) == 6 and parts[:2] == ["api", "courses"] and parts[3] == "steps":
            me = store.session(self._sid())
            c, st, _ = _lesson(me, parts[2], parts[4])
            if parts[5] == "open":
                store.set_place(me["id"], c["slug"], st["id"])
                return self._json({"ok": True})
            if parts[5] == "done":
                store.set_done(me["id"], c["slug"], st["id"], b.get("done") is not False)
                return self._json(_outline(c, me, store.progress(me["id"])))
            if parts[5] == "at":
                n, t = b.get("block"), b.get("seconds")
                if type(n) is not int or not 0 <= n < len(st["blocks"]) or type(t) not in (int, float) or not math.isfinite(t) or t < 0:
                    raise ValueError("needs a block and seconds")
                store.set_playback(me["id"], c["slug"], st["id"], n, t)
                return self._json({"ok": True})
        raise Refused(HTTPStatus.NOT_FOUND, "not found")


def serve(port: int = 8793) -> None:
    store.init()
    with socket.socket() as probe:                            # as amocr serve: macOS would let two share a port
        probe.settimeout(0.5)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            raise SystemExit(f"port {port} is already in use by another process; pass --port")
    print(f"Vimarsha member site at http://127.0.0.1:{port}/  (Ctrl-C to stop)", flush=True)
    try:
        Server(("127.0.0.1", port), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
