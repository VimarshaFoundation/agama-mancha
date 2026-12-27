"""The member site's database (SQLite, data/vimarsha/site.db): members, what they may open, their progress.

These accounts are the Foundation's members, not Agama Mancha's: a member here gets nothing there. Passwords,
sessions and invites follow amocr/members.py: scrypt hashes, session ids and invite codes stored as hashes only.

A **grant** is one thing a member may open, perhaps until a date: `plan` (the yearly plan), `initiate`,
or `course:<slug>`. Whatever takes payments later only has to add and end grants.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from amocr.catalog import data_dir

from . import courses

SESSION_DAYS, INVITE_DAYS, MIN_PASSWORD = 30, 7, 10
_PLAIN = "abcdefghijkmnpqrstuvwxyz23456789"          # no look-alikes; chat apps don't break it (amocr/members.py)
_SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
_FAILS: dict[str, list[float]] = {}

_SCHEMA = """
create table if not exists members(id integer primary key, name text not null, email text not null unique collate nocase,
  salt text, password text, invite text, invite_until real, added real not null);
create table if not exists sessions(id text primary key, member integer not null references members(id) on delete cascade, until real not null);
create table if not exists grants(member integer not null references members(id) on delete cascade, what text not null, until real,
  primary key(member, what));
create table if not exists courses(slug text primary key, pos integer not null, doc text not null);
create table if not exists done(member integer not null references members(id) on delete cascade, course text not null, step text not null,
  at real not null, primary key(member, course, step));
create table if not exists place(member integer not null references members(id) on delete cascade, course text not null, step text not null,
  at real not null, primary key(member, course));
create table if not exists playback(member integer not null references members(id) on delete cascade, course text not null, step text not null,
  block integer not null, seconds real not null, primary key(member, course, step, block));
"""


def folder() -> Path:
    return data_dir() / "vimarsha"


def media() -> Path:
    return folder() / "media"


@contextmanager
def db():
    folder().mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(folder() / "site.db", timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("pragma foreign_keys = on")
    try:
        with con:
            yield con
    finally:
        con.close()


def init() -> None:
    with db() as con:
        con.execute("pragma journal_mode = wal")
        con.executescript(_SCHEMA)


def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


# ---- members ------------------------------------------------------------------------------------

def add_member(name: str, email: str) -> str:
    """Add a member; returns a one-time invite code to choose a password."""
    name, email = name.strip(), email.strip()
    if not name or len(name) > 80:
        raise ValueError("a member needs a name (up to 80 characters)")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("that isn't an email address")
    try:
        with db() as con:
            con.execute("insert into members(name, email, added) values(?, ?, ?)", (name, email, time.time()))
    except sqlite3.IntegrityError:
        raise ValueError("there is already a member with that email") from None
    return invite(email)


def _id(con, email: str) -> int:
    r = con.execute("select id from members where email = ?", (email.strip(),)).fetchone()
    if not r:
        raise ValueError("no member with that email")
    return r["id"]


def invite(email: str) -> str:
    """A new one-time code (7 days) to choose or reset a password."""
    code = "inv" + "".join(secrets.choice(_PLAIN) for _ in range(32))
    with db() as con:
        con.execute("update members set invite = ?, invite_until = ? where id = ?",
                    (_h(code), time.time() + INVITE_DAYS * 86400, _id(con, email)))
    return code


def _scrypt(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, dklen=32, maxmem=64 * 1024 * 1024, **_SCRYPT).hex()


def use_invite(code: str, password: str) -> int:
    """Set the password with a valid invite, which is used up; older sessions end. Returns the member."""
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"a password needs at least {MIN_PASSWORD} characters")
    salt = secrets.token_bytes(16)
    pw = _scrypt(password, salt)
    with db() as con:
        r = con.execute("update members set salt = ?, password = ?, invite = null, invite_until = null "
                        "where invite = ? and invite_until > ? returning id", (salt.hex(), pw, _h(code), time.time())).fetchone()
        if not r:
            raise ValueError("this link has expired or was already used: ask for a new one")
        con.execute("delete from sessions where member = ?", (r["id"],))
        return r["id"]


def verify(email: str, password: str) -> int | None:
    """The member, when the password is right. Five wrong tries lock the email for a minute."""
    key = email.strip().lower()
    recent = [t for t in _FAILS.get(key, []) if time.time() - t < 60]
    if len(recent) >= 5:
        raise PermissionError("too many wrong passwords: wait a minute and try again")
    with db() as con:
        r = con.execute("select id, salt, password from members where email = ?", (key,)).fetchone()
    known = r is not None and r["password"] is not None
    got = _scrypt(password, bytes.fromhex(r["salt"]) if known else b"0" * 16)      # same time either way
    if known and hmac.compare_digest(got, r["password"]):
        _FAILS.pop(key, None)
        return r["id"]
    if len(_FAILS) > 10000:                                                       # never grows without end
        _FAILS.clear()
    _FAILS[key] = recent + [time.time()]
    return None


def new_session(member: int) -> str:
    sid = secrets.token_urlsafe(32)
    with db() as con:
        con.execute("delete from sessions where until < ?", (time.time(),))
        con.execute("insert into sessions values(?, ?, ?)", (_h(sid), member, time.time() + SESSION_DAYS * 86400))
    return sid


def session(sid: str | None) -> dict | None:
    """The signed-in member with their grants, or None."""
    if not sid:
        return None
    with db() as con:
        r = con.execute("select m.id, m.name, m.email from sessions s join members m on m.id = s.member "
                        "where s.id = ? and s.until > ?", (_h(sid), time.time())).fetchone()
        if not r:
            return None
        g = con.execute("select what from grants where member = ? and (until is null or until > ?)", (r["id"], time.time()))
        return {**dict(r), "grants": {x["what"] for x in g}}


def end_session(sid: str | None) -> None:
    if sid:
        with db() as con:
            con.execute("delete from sessions where id = ?", (_h(sid),))


# ---- grants -------------------------------------------------------------------------------------

def grant(email: str, what: str, days: int | None = None) -> None:
    with db() as con:
        if what.startswith("course:"):
            if not con.execute("select 1 from courses where slug = ?", (what[7:],)).fetchone():
                raise ValueError(f"no course {what[7:]!r}")
        elif what not in ("plan", "initiate"):
            raise ValueError("a grant is plan, initiate or course:<slug>")
        con.execute("insert or replace into grants values(?, ?, ?)",
                    (_id(con, email), what, time.time() + days * 86400 if days else None))


def revoke(email: str, what: str) -> None:
    with db() as con:
        con.execute("delete from grants where member = ? and what = ?", (_id(con, email), what))


def may_open(member: dict | None, c: dict) -> bool:
    """The one rule for what a member may open. Every lesson and media request asks it."""
    if not member:
        return False
    g = member["grants"]
    if c["access"] == "free":
        return True
    if c["access"] == "paid":
        return f"course:{c['slug']}" in g or (bool(c.get("in_plan")) and "plan" in g)
    return c["access"] == "initiates" and "initiate" in g


# ---- courses and progress -----------------------------------------------------------------------

def put_course(c: dict) -> None:
    """Add a course, or replace it (keeping its place in the list and everyone's progress)."""
    courses.check(c)
    with db() as con:
        con.execute("insert into courses values(?, (select coalesce(max(pos), 0) + 1 from courses), ?) "
                    "on conflict(slug) do update set doc = excluded.doc", (c["slug"], json.dumps(c, ensure_ascii=False)))


def all_courses() -> list[dict]:
    with db() as con:
        return [json.loads(r["doc"]) for r in con.execute("select doc from courses order by pos")]


def course(slug: str) -> dict | None:
    with db() as con:
        r = con.execute("select doc from courses where slug = ?", (slug,)).fetchone()
    return json.loads(r["doc"]) if r else None


def progress(member: int) -> dict[str, dict]:
    """{course: {"done": {step}, "last": step, "at": when last opened}} for the courses this member has started."""
    out: dict[str, dict] = {}
    with db() as con:
        for r in con.execute("select course, step, at from place where member = ?", (member,)):
            out[r["course"]] = {"done": set(), "last": r["step"], "at": r["at"]}
        for r in con.execute("select course, step, at from done where member = ?", (member,)):
            p = out.setdefault(r["course"], {"done": set(), "last": None, "at": r["at"]})
            p["done"].add(r["step"])
    return out


def set_done(member: int, slug: str, step: str, done: bool) -> None:
    with db() as con:
        if done:
            con.execute("insert or ignore into done values(?, ?, ?, ?)", (member, slug, step, time.time()))
        else:
            con.execute("delete from done where member = ? and course = ? and step = ?", (member, slug, step))


def set_place(member: int, slug: str, step: str) -> None:
    with db() as con:
        con.execute("insert or replace into place values(?, ?, ?, ?)", (member, slug, step, time.time()))


def set_playback(member: int, slug: str, step: str, block: int, seconds: float) -> None:
    with db() as con:
        con.execute("insert or replace into playback values(?, ?, ?, ?, ?)", (member, slug, step, block, seconds))


def playback(member: int, slug: str, step: str) -> dict[int, float]:
    with db() as con:
        return {r["block"]: r["seconds"] for r in con.execute(
            "select block, seconds from playback where member = ? and course = ? and step = ?", (member, slug, step))}
