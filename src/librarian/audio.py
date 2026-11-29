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
import re
from datetime import datetime, timezone
from pathlib import Path

from amocr.catalog import data_dir

from .words import letters

VOICE = "Aryan, slow"
MODEL = "ai4bharat/indic-parler-tts"
DESCRIPTION = ("Aryan speaks in a slow, calm and clear voice, reciting with a steady rhythm. "
               "The recording is very close, with no background noise.")
STATUSES = ("ai", "checked", "flagged")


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


def stale(m: dict, unit: dict) -> bool:
    """The verse's text changed after it was recorded."""
    return letters(m.get("text", "")) != letters(unit.get("iast", ""))


def works_recorded() -> list[str]:
    return sorted(p.name for p in audio_dir().iterdir() if p.is_dir() and re.fullmatch(r"[A-Za-z]{2}-\d{4}", p.name)) \
        if audio_dir().exists() else []
