"""A manuscript's models, run from the viewer (Pages → Manuscript models): train the book's line model,
read the pages nobody has saved. The same as `amocr htr <book> segtrain` / `read` on the command line,
started by a coordinator (or the one person at a local viewer) and run on the server itself.

One job at a time per server (Kraken takes the machine's memory and cores). A job runs as a process of
its own, which records its own outcome when it ends, so a restart of the server (a deploy) neither
stops it nor loses its result; a job whose process is gone without an outcome was killed and is shown
as interrupted. State: data/htr/job.json (the current or last job) and data/htr/jobs/<id>.log (its output).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from .catalog import Work

ACTIONS = ("segtrain", "read")
_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dir() -> Path:
    from .htr import htr_dir

    return htr_dir()


def _job_path() -> Path:
    return _dir() / "job.json"


def _read() -> dict | None:
    try:
        return json.loads(_job_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(job: dict) -> None:
    p = _job_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _alive(pid: int | None) -> bool:
    """Whether the process is still running. (On Windows os.kill would end it, so ask the system.)"""
    if not pid:
        return False
    if os.name == "nt":
        import ctypes

        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259          # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                                # a finished child of this server, not yet reaped
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True


def current() -> dict | None:
    """The current or last job, with its state brought up to date (running / done / failed / interrupted)."""
    job = _read()
    if job and job.get("status") == "running" and not _alive(job.get("pid")):
        job = _read() or job                            # it may have just written its outcome
        if job.get("status") == "running":
            job |= {"status": "interrupted", "ended": _now()}
            _write(job)
    return job


def _tail(job: dict, n: int = 12) -> list[str]:
    try:
        text = Path(job["log"]).read_text(encoding="utf-8", errors="replace")
    except (OSError, KeyError):
        return []
    lines = [ln.rstrip() for ln in text.replace("\r", "\n").splitlines() if ln.strip()]
    return lines[-n:]


def status(work: Work) -> dict:
    """What the panel shows for a book: its lines, its models, and the server's job."""
    from . import htr, pagelines

    confirmed = pagelines.pages_with_lines(work)
    pages = work.workdir / "pages"
    proposed = len(list(pages.glob("[0-9][0-9][0-9][0-9]/lines-proposed.json"))) if pages.exists() else 0
    lm = htr.latest_line_model(work)
    lm_info = _model_info(lm[1]) if lm else {}
    bm = htr.latest_model(work)
    bm_info = _model_info(bm[1]) if bm else {}
    job = current()
    return {
        "manuscript": work.extra.get("kind") == "manuscript",
        "confirmed": len(confirmed), "proposed": proposed, "min_confirmed": 5,
        "line_model": {"version": lm[0], "recall": lm_info.get("recall"), "found": lm_info.get("found"),
                       "val_lines": lm_info.get("val_lines"), "pages": len(lm_info.get("pages") or []),
                       "date": lm_info.get("date")} if lm else None,
        "model": {"version": bm[0], "cer": bm_info.get("cer"), "date": bm_info.get("date")} if bm else None,
        "base": htr.base_model() is not None,
        "job": job and (job | {"tail": _tail(job), "this_book": job.get("book") == work.id}),
    }


def _model_info(model: Path) -> dict:
    try:
        return json.loads((model.parent / "model.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        try:
            return json.loads((model.parent.parent / "model.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}


def start(work: Work, action: str, who: str, model: str = "", force: bool = False) -> dict:
    """Start a job, unless one is running (on any book: one at a time per server)."""
    from . import htr, pagelines

    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    if work.extra.get("kind") != "manuscript":
        raise ValueError(f"{work.id} isn't marked as a manuscript (amocr manuscript {work.id})")
    argv = ["htr", work.id, action]
    if action == "segtrain":
        n = len(pagelines.pages_with_lines(work))
        if n < 5:
            raise ValueError(f"lines are confirmed on {n} pages so far; confirm at least 5 (10 to 20 is better) in Lines first")
    else:
        if model not in ("base", "latest"):
            raise ValueError("read with the base model or the book's latest model")
        if model == "base" and not htr.base_model():
            raise ValueError("this server has no base model (amocr htr-base)")
        if model == "latest" and not htr.latest_model(work):
            raise ValueError(f"{work.id} has no trained model yet: read with the base model")
        if model == "base":
            argv += ["--model", "base"]
        if force:
            argv.append("--force")
    with _LOCK:
        job = current()
        if job and job.get("status") == "running":
            raise RuntimeError(f"the server is already busy: {job['action']} on {job['book']}, started by {job.get('by')}; "
                               "one job at a time")
        jid = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        log = _dir() / "jobs" / f"{jid}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        job = {"id": jid, "book": work.id, "action": action, "model": model or None, "force": bool(force),
               "argv": argv, "by": who, "started": _now(), "status": "running", "log": str(log)}
        _write(job)
        with log.open("w", encoding="utf-8") as fh:
            p = subprocess.Popen([sys.executable, "-c", "from amocr.htrjobs import _child; _child()"],
                                 stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                 start_new_session=True, env=os.environ | {"PYTHONUNBUFFERED": "1"})
        job["pid"] = p.pid
        cur = _read() or {}
        if cur.get("id") == jid and cur.get("status") == "running":   # unless it has already finished
            _write(job)
    return job


def _child() -> None:
    """The job's own process: run the command, then record how it ended."""
    from .cli import main

    job = _read() or {}
    code, err = 0, None
    try:
        main(job["argv"])
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        err = None if isinstance(e.code, int) or e.code is None else str(e.code)
    except Exception as e:                              # noqa: BLE001 - recorded for the panel
        code, err = 1, f"{type(e).__name__}: {e}"
    if err:
        print(err, flush=True)
    cur = _read() or job
    if cur.get("id") == job.get("id"):
        _write(cur | {"status": "done" if code == 0 else "failed", "exit": code, "ended": _now(), "pid": os.getpid()})
