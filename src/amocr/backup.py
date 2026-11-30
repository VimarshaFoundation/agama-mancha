"""Encrypted backups of the server's members (data/hosted/) to the material folder on Proton Drive.

data/hosted/ holds the members, their password and token hashes and their sessions. The material
folder is shared with the team, so the folder is never uploaded as it is: it is packed and encrypted
with `age` (https://age-encryption.org) to a public key, AMOCR_BACKUP_RECIPIENT (in the server's
~/.config/agama-mancha/server.env). Only the matching private key opens a backup, and it is never on
the server: the admin keeps it (a password manager, and a copy offline). The unencrypted archive is
never written to disk; tar streams straight into age.

  amocr backup          one backup now, if the last is a day old or more (`amocr sync` runs this too)
  amocr backup --now    one backup now, whatever the age of the last

Backups go to <material folder>/backups/hosted/hosted-<UTC time>.tar.gz.age, one a day; the last
7 stay in data/backups/ as well. Restoring is docs/deploy-mac.md, "Backups".
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .catalog import data_dir

EVERY = timedelta(hours=23)          # daily, with room for a sync that runs a little early
KEEP_LOCAL = 7
HEADER = b"age-encryption.org/v1\n"
RECIPIENT = re.compile(r"age1[02-9ac-hj-np-z]{58}")


def _age() -> str | None:
    return shutil.which("age") or next((p for p in ("/opt/homebrew/bin/age", "/usr/local/bin/age", "/usr/bin/age")
                                         if Path(p).exists()), None)


def _state() -> Path:
    return data_dir() / "backups" / "state.json"


def last() -> datetime | None:
    try:
        return datetime.fromisoformat(json.loads(_state().read_text(encoding="utf-8"))["uploaded_at"])
    except (OSError, ValueError, KeyError):
        return None


def make(recipient: str, out_dir: Path | None = None, now: datetime | None = None) -> Path:
    """Pack data/hosted/ and encrypt it to recipient. Returns the .age file; nothing unencrypted is written."""
    if not RECIPIENT.fullmatch(recipient):
        raise SystemExit("AMOCR_BACKUP_RECIPIENT isn't an age public key (age1… from `age-keygen`)")
    age = _age()
    if not age:
        raise SystemExit("age isn't installed (an administrator: `brew install age`)")
    hosted = data_dir() / "hosted"
    if not hosted.is_dir():
        raise SystemExit(f"nothing to back up: no {hosted}")
    out_dir = out_dir or data_dir() / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M%SZ")
    out = out_dir / f"hosted-{stamp}.tar.gz.age"
    tar = subprocess.Popen(["tar", "-czf", "-", "-C", str(data_dir()), "hosted"], stdout=subprocess.PIPE)
    enc = subprocess.run([age, "-r", recipient, "-o", str(out)], stdin=tar.stdout, capture_output=True)
    tar.stdout.close()
    if tar.wait() != 0 or enc.returncode != 0:
        out.unlink(missing_ok=True)
        raise SystemExit(f"backup failed: {enc.stderr.decode(errors='replace').strip() or 'tar failed'}")
    with out.open("rb") as f:
        if f.read(len(HEADER)) != HEADER:      # never upload anything that isn't an age file
            out.unlink(missing_ok=True)
            raise SystemExit("backup failed: the output isn't age-encrypted")
    os.chmod(out, 0o600)
    return out


def _prune(d: Path) -> None:
    for f in sorted(d.glob("hosted-*.tar.gz.age"))[:-KEEP_LOCAL]:
        f.unlink(missing_ok=True)


def backup(force: bool = False) -> dict:
    """One encrypted backup, uploaded to the material folder, if one is due (or force)."""
    recipient = os.environ.get("AMOCR_BACKUP_RECIPIENT", "").strip()
    if not recipient:
        return {"book": "members backup", "skipped": "no AMOCR_BACKUP_RECIPIENT (docs/deploy-mac.md, Backups)"}
    if not (data_dir() / "hosted").is_dir():
        return {"book": "members backup", "skipped": "this machine has no members (data/hosted)"}
    prev = last()
    if not force and prev and datetime.now(timezone.utc) - prev < EVERY:
        return {"book": "members backup", "skipped": f"done {prev.isoformat(timespec='minutes')}"}
    from . import book
    from .proton import results_root

    out = make(recipient)
    pd, cfg = book._proton()
    remote = posixpath.join(results_root(cfg.proton_root, cfg.material), "backups", "hosted")
    pd.mkdir_p(remote)
    pd.upload(out, remote)
    _state().write_text(json.dumps({"uploaded": out.name,
                                    "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}),
                        encoding="utf-8")
    _prune(out.parent)
    return {"book": "members backup", "pushed": f"{out.name} ({out.stat().st_size // 1024 + 1} KB, encrypted) to {remote}"}
