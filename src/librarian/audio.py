"""Listening to a verse: recordings read by a local AI voice (the sound layer, before any human recordings).

Each verse can have a recording, made on a member's machine by scripts/voice/read_aloud.py (AI4Bharat
Indic Parler-TTS, the voice "Aryan, slow", chosen by listening; runs locally, nothing is sent anywhere).
A recording is an AAC file with a small sidecar saying what read it and from which text:

  data/library/audio/<work>/<verse id with / as _>.m4a
  data/library/audio/<work>/<verse id with / as _>.json   {unit, voice, model, at, text, status}

Recordings are an AI voice, not a teacher's recitation: the reader says so. A member can mark one as
listened to and right, or flag it. Never in git; on the team's server through `librarian --hosted audio
push`, and on Proton through `amocr sync`, like the readings.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from amocr.catalog import data_dir

from .words import letters

VOICE = "Aryan, slow"
MODEL = "ai4bharat/indic-parler-tts"
DESCRIPTION = ("Aryan speaks in a slow, calm and clear voice, reciting with a steady rhythm. "
               "The recording is very close, with no background noise.")
STATUSES = ("ai", "checked", "flagged", "redo")      # redo: a new take asked for (Record again)


def audio_dir() -> Path:
    return data_dir() / "library" / "audio"


def _safe(uid: str) -> str:
    if not re.fullmatch(r"[A-Za-z]{2}-\d{4}(/[\w.-]+)+", uid or ""):
        raise ValueError(f"not a passage id: {uid!r}")
    return uid.replace("/", "_")


def paths(uid: str) -> tuple[Path, Path]:
    """(the recording, its sidecar) for a verse."""
    work = uid.split("/")[0]
    base = audio_dir() / work / _safe(uid)
    return base.with_suffix(".m4a"), base.with_suffix(".json")


def spoken_text(devanagari: str) -> str:
    """What the voice is given: the verse in Devanagari, with GRETIL's ASCII bars and doubled daṇḍas
    made into one daṇḍa between half-verses and a double daṇḍa at the end."""
    t = re.sub(r"\s*\|\s*", " ", devanagari or "")
    t = re.sub(r"(\s*।\s*)+", " । ", t).strip(" ।")
    t = re.sub(r"\s*॥\s*$", "", t)
    return re.sub(r"\s+", " ", t).strip() + " ॥"


def meta(uid: str) -> dict | None:
    _, side = paths(uid)
    return json.loads(side.read_text(encoding="utf-8")) if side.exists() else None


def of_work(work: str) -> dict:
    """{verse id: sidecar} for every recording of a work."""
    d = audio_dir() / work
    out = {}
    for side in sorted(d.glob("*.json")) if d.exists() else []:
        try:
            m = json.loads(side.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if side.with_suffix(".m4a").exists() and m.get("unit"):
            out[m["unit"]] = m
    return out


def put(unit: dict, data: bytes, m: dict) -> dict:
    """Store a recording for a verse (from the voice script on this machine, or pushed from another)."""
    if not data or data[4:8] != b"ftyp":
        raise ValueError("a recording is an .m4a (AAC) file")
    if len(data) > 5_000_000:
        raise ValueError("recording too large")
    rec, side = paths(unit["id"])
    rec.parent.mkdir(parents=True, exist_ok=True)
    clean = {"unit": unit["id"], "voice": str(m.get("voice") or VOICE)[:80], "model": str(m.get("model") or MODEL)[:120],
             "at": str(m.get("at") or datetime.now(timezone.utc).isoformat(timespec="seconds"))[:40],
             "text": unit.get("iast", ""), "status": m.get("status") if m.get("status") in STATUSES else "ai"}
    for k in ("checked_by", "checked_at", "note"):
        if m.get(k):
            clean[k] = str(m[k])[:300]
    rec.write_bytes(data)
    side.write_text(json.dumps(clean, ensure_ascii=False, indent=1), encoding="utf-8")
    return clean


def mark(uid: str, status: str, who: str, note: str = "") -> dict:
    """A member listened: right ("checked"), or wrong somewhere ("flagged", with a note saying where)."""
    if status not in ("checked", "flagged"):
        raise ValueError("status: checked or flagged")
    m = meta(uid)
    if not m:
        raise LookupError("no recording for that verse")
    m.update(status=status, checked_by=who, checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if note:
        m["note"] = note[:300]
    paths(uid)[1].write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    return m


def rerecord(uid: str, who: str, note: str = "") -> dict:
    """Ask the voice for a new take of a verse (a recording can't be edited): it is read again with the
    next "Read aloud" run, and the new take waits to be listened to like any other."""
    m = meta(uid)
    if not m:
        raise LookupError("no recording for that verse")
    m.update(status="redo", redo_by=who, redo_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if note:
        m["note"] = note[:300]
    paths(uid)[1].write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    return m


def stale(m: dict, unit: dict) -> bool:
    """The verse's text changed after it was recorded."""
    return letters(m.get("text", "")) != letters(unit.get("iast", ""))


def works_recorded() -> list[str]:
    return sorted(p.name for p in audio_dir().iterdir() if p.is_dir() and re.fullmatch(r"[A-Za-z]{2}-\d{4}", p.name)) \
        if audio_dir().exists() else []


# ---- reading aloud on the server's machine: a queue of works, and the service that reads them ---------
# A coordinator presses "Read aloud" on a work (POST /api/librarian/audio/queue); `librarian audio serve`
# (the launchd job org.agamamancha.voice on the Mac, AMOCR_VOICE=on) reads its verses without a recording
# with scripts/voice/read_aloud.py, straight into audio_dir(), where the server reads them.

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SERVICE_FRESH = 120          # seconds: the service is "on" if it said so this recently
BATCH = 40                   # verses per run of the voice (the model loads once per run, ~15 s)


def verses(work: str) -> list[dict]:
    """Every Sanskrit root-text verse of a work, in reading order: what the voice can read."""
    from . import store

    first = next((w["first"] for w in store.catalog() if w["id"] == work), None)
    if not first:
        raise ValueError(f"no work {work!r} in the library")
    c = store.context(first)
    units = [u for ch in c["chapters"] for u in store.context(c["units"][0]["id"], ch)["units"]] if c else []
    return [u for u in units if u["layer"] == "mula" and u.get("lang") == "san" and u.get("iast") and letters(u["iast"])]


def to_read(work: str) -> list[dict]:
    """Verses to record: none yet, the text changed, or a new take was asked for."""
    have = of_work(work)
    return [u for u in verses(work) if u["id"] not in have or stale(have[u["id"]], u) or have[u["id"]].get("status") == "redo"]


def _queue_path() -> Path:
    return audio_dir() / "queue.json"


def _queue() -> dict:
    p = _queue_path()
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"works": {}, "service": {}}


def _queue_write(d: dict) -> None:
    p = _queue_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def queue_add(work: str, who: str) -> dict:
    """Ask for a work to be read aloud: its verses without a recording (or with an outdated one)."""
    left = len(to_read(work))
    d = _queue()
    if left:
        d.setdefault("works", {})[work] = {"by": who, "at": _now()}
        _queue_write(d)
    return queue_status(work) | {"added": bool(left)}


def queue_status(work: str | None = None) -> dict:
    d = _queue()
    sv = d.get("service") or {}
    try:
        ago = (datetime.now(timezone.utc) - datetime.fromisoformat(sv["seen"])).total_seconds()
    except (KeyError, ValueError):
        ago = None
    out = {"service_on": ago is not None and ago < SERVICE_FRESH, "reading": sv.get("reading") if ago is not None and ago < SERVICE_FRESH else None,
           "seconds_per_verse": sv.get("seconds_per_verse"), "queued": sorted(d.get("works", {}))}
    if work:
        vs = verses(work)
        have = of_work(work)
        out |= {"work": work, "verses": len(vs), "recorded": sum(1 for u in vs if u["id"] in have and not stale(have[u["id"]], u)),
                "in_queue": work in d.get("works", {})}
    return out


def _heartbeat(reading: str | None = None, seconds_per_verse: float | None = None) -> None:
    d = _queue()
    sv = d.setdefault("service", {})
    sv["seen"], sv["reading"] = _now(), reading
    if seconds_per_verse:
        sv["seconds_per_verse"] = round(seconds_per_verse, 1)
    _queue_write(d)


def serve(script: Path, log=print, stop=None, once: bool = False) -> None:
    """Read queued works aloud, verse by verse, until stopped. The voice runs in its own environment
    (scripts/voice/read_aloud.py through `uv run`), a batch at a time."""
    import subprocess
    import time

    log(f"reading aloud: queued works from {_queue_path()} with {script.name}")
    while not (stop and stop.is_set()):
        _heartbeat()
        works = list(_queue().get("works", {}))
        if not works:
            if once:
                return
            (stop.wait(20) if stop else time.sleep(20))
            continue
        work = works[0]
        try:
            todo = to_read(work)
        except ValueError as e:                     # the work is gone from the library
            todo, _ = [], log(f"{work}: {e}; taken off the queue")
        if not todo:
            d = _queue()
            d.get("works", {}).pop(work, None)
            _queue_write(d)
            log(f"{work}: every verse has a recording")
            continue
        batch = todo[:BATCH]
        f = audio_dir() / "todo" / f"{work}.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"audio_dir": str(audio_dir()), "verses": [
            {"id": u["id"], "work": u["work"], "iast": u["iast"], "speak": spoken_text(u["text"])} for u in batch]},
            ensure_ascii=False, indent=1), encoding="utf-8")
        _heartbeat(work)
        t0 = time.time()
        log(f"{work}: reading {len(batch)} of {len(todo)} verse(s) left")
        env = dict(os.environ, TOKENIZERS_PARALLELISM="false")
        p = subprocess.Popen(["uv", "run", "--quiet", str(script), str(f)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        for line in p.stdout:                       # the voice prints a line per verse: keep the heartbeat fresh
            line = line.rstrip()
            if line.startswith("[") or " loaded in " in line or re.search(r"Error|Traceback|error:", line):
                log("  " + line)                    # the verses and any error, not the model's settings
            _heartbeat(work)
        if p.wait() != 0:
            if once:                                # a single run reports the failure; it never loops
                raise RuntimeError(f"{work}: the voice stopped with an error (exit {p.returncode})")
            log(f"{work}: the voice stopped with an error (exit {p.returncode}); trying again in a minute")
            (stop.wait(60) if stop else time.sleep(60))
            continue
        _heartbeat(None, (time.time() - t0) / len(batch))
        if once:
            return
