"""Keep a server's books in step with the material folder on Proton Drive (`amocr sync`).

The server works on its own copy (data/works/<id>/): the viewer reads and saves there on every
page view. Proton stays the team's store: a scheduled `amocr sync` brings down what volunteers and
OCR workers pushed, then pushes the server's proofreading back up.

  pull   new readings and pages from the material folder; never overwrites the server's files
         (a page saved on the server stays as saved; a differing copy on Proton is reported)
  push   the book's export folder (readings, saved text, history, status), only when something
         changed since the last push: a 460-page book isn't uploaded every half hour for nothing

It does the same for the slow-study readings (librarian/words.py): every work's readings go to
<material folder>/library/words/<work>.json; ones from Proton are merged verse by verse (a checked
reading is never replaced by an unchecked one; each must still spell its verse here).

What never goes to Proton: members, passwords, sessions and tokens (data/hosted/), and the
server's settings. They aren't part of a book's export.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from .catalog import Work, data_dir, load_works

STALE_LOCK = 2 * 3600  # seconds: a sync that died leaves its lock; after this, the next one goes ahead


def _state_path(work: Work) -> Path:
    return work.workdir / "sync.json"


def _state(work: Work) -> dict:
    p = _state_path(work)
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def fingerprint(work: Work) -> str:
    """What a push would carry: every reading, saved page (with its history) and assembled build,
    by path, size and modification time. Changes when anything that goes to Proton changes."""
    h = hashlib.sha256()
    roots = [work.workdir / "pages", work.gt_dir, work.workdir / "units"]
    for root in roots:
        if not root.exists():
            continue
        for f in sorted(root.rglob("*")):
            if f.is_file() and (root != work.workdir / "pages" or (f.parent.name == "ocr" and f.suffix in (".json", ".txt"))
                                or f.name in ("lines.json", "lines-history.jsonl", "lines-proposed.json")):   # line positions
                st = f.stat()
                h.update(f"{f.relative_to(work.workdir).as_posix()}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
    return h.hexdigest()


class Locked(Exception):
    pass


class _Lock:
    """One sync at a time on this machine (a scheduled one and a manual one, say)."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and time.time() - self.path.stat().st_mtime > STALE_LOCK:
            self.path.unlink(missing_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise Locked(f"another sync is running ({self.path}); try again later") from None
        os.write(fd, f"{os.getpid()} {datetime.now(timezone.utc).isoformat(timespec='seconds')}\n".encode())
        os.close(fd)
        return self

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)


def sync_book(work: Work, push_unchanged: bool = False) -> dict:
    """Pull, then push if the book changed since its last push. Returns what happened."""
    from . import book

    out = {"book": work.id}
    out["pulled"] = book.pull(work)
    fp = fingerprint(work)
    st = _state(work)
    if not work.remote and st.get("source_sha256") != work.sha256:    # added from a file: its PDF, once
        out["source"] = book.push_source(work)
        st.update(source_sha256=work.sha256)
        _state_path(work).write_text(json.dumps(st, indent=1), encoding="utf-8")
    if fp == st.get("pushed") and not push_unchanged:
        out["pushed"] = "unchanged"
    else:
        out["pushed"] = book.push(work, full=push_unchanged)
        st.update(pushed=fingerprint(work), pushed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        _state_path(work).write_text(json.dumps(st, indent=1), encoding="utf-8")
    return out


def _unreachable() -> str | None:
    """Can this machine reach the material folder at all? The Proton tool answers "no" both when a
    folder is missing and when it can't open its sign-in (a locked keychain, a launchd job outside the
    desktop session), and the pull would then read "nothing on Proton yet". The material folder always
    exists, so not seeing it means Proton isn't reachable: say so, with what to do."""
    from . import book
    from .proton import results_root

    try:
        pd, cfg = book._proton()
    except SystemExit as e:
        return str(e)
    if pd.exists(results_root(cfg.proton_root, cfg.material)):
        return None
    return ("can't reach the material folder on Proton: the Proton sign-in can't be opened here (a locked "
            "keychain, or a background job: amocr init --proton-store pass, docs/deploy-mac.md) or the folder "
            "isn't shared with this Proton account")


def sync(ids: list[str] | None = None, push_unchanged: bool = False, log=print) -> int:
    """Sync the named books, or every book with a Proton path. One book failing doesn't stop the
    others. Returns the number of books that failed."""
    works = load_works()
    # Books from the library on Proton, and books added from a file (their PDF is here); not other works.
    chosen = [works[i] for i in ids] if ids else [w for w in works.values() if w.remote or w.source.exists()]
    failed = 0
    with _Lock(data_dir() / "sync.lock"):
        why = _unreachable()
        if why:                       # every part fails, saying why: never "nothing on Proton yet"
            names = [w.id for w in chosen] + ([] if ids else ["study readings", "recordings", "server backup"])
            for name in names:
                r = {"book": name, "failed": why}
                _record(r)
                log(_line(r))
            return len(names)
        for w in chosen:
            try:
                r = sync_book(w, push_unchanged)
            except (SystemExit, Exception) as e:  # noqa: BLE001 - report, carry on with the next book
                failed += 1
                r = {"book": w.id, "failed": str(e)[:300]}
            _record(r)
            log(_line(r))
        if not ids:                                    # a full sync also brings the study readings together
            from .backup import backup

            for name, fn in (("study readings", sync_words), ("recordings", sync_audio),
                             ("server backup", lambda _unused: backup())):
                try:
                    r = fn(push_unchanged)
                except (SystemExit, Exception) as e:  # noqa: BLE001
                    failed += 1
                    r = {"book": name, "failed": str(e)[:300]}
                _record(r)
                log(_line(r))
    return failed


def _words_fingerprint(d: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(d.glob("*.json")) if d.exists() else []:
        st = f.stat()
        h.update(f"{f.name}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
    return h.hexdigest()


def sync_words(push_unchanged: bool = False) -> dict:
    """The study readings: pull from the material folder and merge, then push what changed."""
    import posixpath
    import tempfile

    try:
        from librarian import store, words
    except ImportError:
        return {"book": "study readings", "skipped": "the librarian isn't installed here"}
    from . import book
    from .proton import results_root

    pd, cfg = book._proton()
    remote = posixpath.join(results_root(cfg.proton_root, cfg.material), "library", "words")
    out = {"book": "study readings", "pulled": {}}
    if pd.exists(remote):
        tmp = Path(tempfile.mkdtemp(dir=data_dir()))
        try:
            pd.download(remote, tmp)
            for f in sorted((tmp / "words").glob("*.json")):
                try:
                    recs = json.loads(f.read_text(encoding="utf-8"))
                    units = {uid: u for uid in recs if (u := store.get(uid, context=0)) and u["work"] == f.stem}
                    out["pulled"][f.stem] = words.merge(f.stem, recs, units)
                except (ValueError, json.JSONDecodeError) as e:
                    out["pulled"][f.stem] = {"error": str(e)[:200]}
        finally:
            import shutil

            shutil.rmtree(tmp, ignore_errors=True)
    state = data_dir() / "library" / "words-sync.json"
    fp = _words_fingerprint(words.words_dir())
    last = json.loads(state.read_text(encoding="utf-8")).get("pushed") if state.exists() else None
    files = sorted(words.words_dir().glob("*.json")) if words.words_dir().exists() else []
    if files and (fp != last or push_unchanged):
        pd.mkdir_p(remote)
        for f in files:
            pd.upload(f, remote)
        state.write_text(json.dumps({"pushed": _words_fingerprint(words.words_dir()),
                                     "pushed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}), encoding="utf-8")
        out["pushed"] = f"{len(files)} work(s) to {remote}"
    else:
        out["pushed"] = "unchanged"
    return out


def sync_audio(push_unchanged: bool = False) -> dict:
    """Verses read aloud: pull recordings this machine lacks (or that someone listened to there), push what changed."""
    import posixpath
    import shutil
    import tempfile

    try:
        from librarian import audio
    except ImportError:
        return {"book": "recordings", "skipped": "the librarian isn't installed here"}
    from . import book
    from .proton import results_root

    pd, cfg = book._proton()
    remote = posixpath.join(results_root(cfg.proton_root, cfg.material), "library", "audio")
    got = 0
    if pd.exists(remote):
        tmp = Path(tempfile.mkdtemp(dir=data_dir()))
        try:
            pd.download(remote, tmp)
            for side in sorted((tmp / "audio").glob("*/*.json")):
                rec = side.with_suffix(".m4a")
                if not rec.exists() or not re.fullmatch(r"[A-Za-z]{2}-\d{4}", side.parent.name):
                    continue
                try:
                    m = json.loads(side.read_text(encoding="utf-8"))
                    mine = audio.meta(m["unit"])
                except (ValueError, KeyError, json.JSONDecodeError):
                    continue
                if mine is None or (mine.get("status") == "ai" and m.get("status") in ("checked", "flagged")):
                    dest_rec, dest_side = audio.paths(m["unit"])
                    dest_rec.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(rec, dest_rec)
                    shutil.copy2(side, dest_side)
                    got += 1
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    state = data_dir() / "library" / "audio-sync.json"
    works = audio.works_recorded()
    h = hashlib.sha256()
    for w in works:
        h.update(_words_fingerprint(audio.audio_dir() / w).encode())
        for f in sorted((audio.audio_dir() / w).glob("*.m4a")):
            st = f.stat()
            h.update(f"{f.name}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
    fp = h.hexdigest()
    last = json.loads(state.read_text(encoding="utf-8")).get("pushed") if state.exists() else None
    out = {"book": "recordings", "pulled": got}
    if works and (fp != last or push_unchanged):
        pd.mkdir_p(remote)
        for w in works:
            pd.upload(audio.audio_dir() / w, remote)
        state.write_text(json.dumps({"pushed": fp, "pushed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}), encoding="utf-8")
        out["pushed"] = f"{len(works)} work(s) to {remote}"
    else:
        out["pushed"] = "unchanged"
    return out


def _line(r: dict) -> str:
    if "failed" in r:
        return f"{r['book']}: FAILED: {r['failed']}"
    if "skipped" in r:
        return f"{r['book']}: skipped, {r['skipped']}"
    if r["book"] == "server backup":
        return f"server backup: {r['pushed']}"
    if r["book"] == "recordings":
        return (f"recordings: {r['pulled']} pulled; "
                + ("nothing new to push" if r["pushed"] == "unchanged" else f"pushed {r['pushed']}"))
    if r["book"] == "study readings":
        got = "; ".join(f"{w}: " + (x["error"] if "error" in x else f"{x['added']} added, {x['updated']} updated"
                                     + (f", conflicts {', '.join(x['conflicts'])}" if x["conflicts"] else "")
                                     + (f", refused {', '.join(x['invalid'])}" if x["invalid"] else ""))
                        for w, x in r["pulled"].items()) or "nothing on Proton yet"
        return f"study readings: {got}; " + ("nothing new to push" if r["pushed"] == "unchanged" else f"pushed {r['pushed']}")
    p = r["pulled"]
    pulled = "nothing on Proton yet" if p.get("remote") == "none yet" else "unchanged on Proton" if p.get("unchanged") else (
        f"{p.get('results', 0)} readings, {p.get('groundtruth', 0)} saved pages pulled"
        + (f"; {p['kept_local']} files differ on Proton, the server's kept" if p.get("kept_local") else ""))
    pushed = "nothing new to push" if r["pushed"] == "unchanged" else f"pushed to {r['pushed']}"
    source = f"; its PDF backed up to {r['source']}" if r.get("source") else ""
    return f"{r['book']}: {pulled}; {pushed}{source}"


def _record(r: dict) -> None:
    """Append to data/sync.log, one JSON line per book per run."""
    try:
        with (data_dir() / "sync.log").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds")} | r, ensure_ascii=False) + "\n")
    except OSError:
        pass


def health(stale_hours: float = 2) -> dict:
    """How the backup to Proton stands, from data/sync.log: each part's latest result, and whether any
    is failing or hasn't succeeded for stale_hours (the job runs every 30 minutes). The Library shows a
    warning from this, so a sync that silently fails (a locked keychain, folders not set) is seen."""
    p = data_dir() / "sync.log"
    if not p.exists():
        return {"parts": {}, "ok": None}
    last: dict[str, dict] = {}
    good: dict[str, str] = {}
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()[-2000:]
    for line in lines:
        if not line.startswith("{"):
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        name = str(r.get("book", ""))
        name = {"members backup": "server backup"}.get(name, name)    # its name before it covered more
        last[name] = r
        if "failed" not in r:
            good[name] = r.get("at", "")
    now = datetime.now(timezone.utc)
    parts, problems = {}, []
    for name, r in last.items():
        ok_at = good.get(name)
        try:
            age = (now - datetime.fromisoformat(ok_at)).total_seconds() / 3600 if ok_at else None
        except ValueError:
            age = None
        failing = "failed" in r
        stale = age is None or age > stale_hours
        parts[name] = {"last_ok": ok_at, "failing": r.get("failed") if failing else None, "hours_since_ok": age}
        if failing or stale:
            problems.append(name)
    return {"parts": parts, "ok": not problems, "problems": problems}
