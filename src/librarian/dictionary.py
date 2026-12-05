"""Monier-Williams, Sanskrit-English Dictionary (1899), from the Cologne Digital Sanskrit Dictionaries:
the entry for a root on its root page, and for each word's lemma in a verse's Words.

Licence: the digital edition is Copyright (c) 2014 The Sanskrit Library and Thomas Malten, under
Creative Commons Attribution-NonCommercial-ShareAlike 3.0 (mwheader.xml in the download). So it is
never put in this public repository: each machine downloads it (`librarian dictionary fetch`) into
data/library/dictionaries/, and the pages that show it credit it (CREDIT).

The source is mw.txt: records <L>lnum<pc>page,col<k1>headword<k2>...<h>homonym<e>level, then the body,
then <LEND>. Sanskrit is in SLP1 inside <s>…</s>; a root's own entry gives its class (<ab>cl.</ab> 1.);
other entries point to their root with √.
"""

from __future__ import annotations

import html
import io
import re
import sqlite3
import urllib.request
import zipfile
from pathlib import Path

from amocr.catalog import data_dir

URL = "https://www.sanskrit-lexicon.uni-koeln.de/scans/MWScan/2020/downloads/mwtxt.zip"
SCAN = "https://www.sanskrit-lexicon.uni-koeln.de/scans/MWScan/2020/web/webtc/servepdf.php?page={page}"
CREDIT = ("Monier-Williams, A Sanskrit-English Dictionary (1899), digital edition © 2014 The Sanskrit Library "
          "and Thomas Malten, Cologne Digital Sanskrit Dictionaries (CC BY-NC-SA 3.0)")
LICENCE_URL = "https://creativecommons.org/licenses/by-nc-sa/3.0/"

# ---- SLP1 <-> IAST -----------------------------------------------------------------------------------

_SLP1 = {"a": "a", "A": "ā", "i": "i", "I": "ī", "u": "u", "U": "ū", "f": "ṛ", "F": "ṝ", "x": "ḷ", "X": "ḹ",
         "e": "e", "E": "ai", "o": "o", "O": "au", "M": "ṃ", "H": "ḥ", "~": "m̐",
         "k": "k", "K": "kh", "g": "g", "G": "gh", "N": "ṅ", "c": "c", "C": "ch", "j": "j", "J": "jh", "Y": "ñ",
         "w": "ṭ", "W": "ṭh", "q": "ḍ", "Q": "ḍh", "R": "ṇ", "t": "t", "T": "th", "d": "d", "D": "dh", "n": "n",
         "p": "p", "P": "ph", "b": "b", "B": "bh", "m": "m", "y": "y", "r": "r", "l": "l", "v": "v",
         "S": "ś", "z": "ṣ", "s": "s", "h": "h", "'": "'"}
_IAST = sorted(((v, k) for k, v in _SLP1.items() if k not in "~'"), key=lambda kv: -len(kv[0])) + [("ṁ", "M")]


def to_iast(slp1: str) -> str:
    """SLP1 to IAST; accent marks (/ ^ \\) and the editors' compound dashes are dropped."""
    s = re.sub(r"[/\\^]", "", slp1).replace("—", "")
    return "".join(_SLP1.get(c, c) for c in s)


def to_slp1(iast: str) -> str:
    s, out, i = iast.lower().strip().lstrip("√").strip(" -"), [], 0
    while i < len(s):
        for a, b in _IAST:
            if s.startswith(a, i):
                out.append(b)
                i += len(a)
                break
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


# ---- the local copy ----------------------------------------------------------------------------------

def path() -> Path:
    return data_dir() / "library" / "dictionaries" / "mw.sqlite"


def available() -> bool:
    return path().exists()


REC = re.compile(r"<L>([\d.]+)<pc>([^<]*)<k1>([^<]*)<k2>([^<]*)(?:<h>([^<]*))?<e>([^\n]*)\n(.*?)\n<LEND>", re.S)


def build(mw_txt: str, out: Path | None = None) -> int:
    """Index mw.txt (its text) into SQLite: every record, by headword; roots are the records whose
    body gives a class (<ab>cl.</ab>). Returns the number of records."""
    out = out or path()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    # seq keeps the dictionary's order; lnum is the record's own number (1, 1.1 ...); level 1/2/3 is a main
    # entry (root, derivative, compound), 1A/2B ... its further senses, which follow it.
    db.execute("create table e (seq integer primary key, lnum text, k1 text, hom text, level text, page text, root integer, body text)")
    n = 0
    for m in REC.finditer(mw_txt):
        lnum, pc, k1, _k2, hom, level, body = m.groups()
        n += 1
        db.execute("insert into e values (?,?,?,?,?,?,?,?)",
                   (n, lnum, k1, hom or "", level.strip(), pc, int("<ab>cl.</ab>" in body[:200]), body))
    db.execute("create index e_k1 on e (k1, seq)")
    db.commit()
    db.close()
    tmp.replace(out)
    return n


def fetch(log=print) -> int:
    """Download the digital edition and index it here. Nothing goes into git."""
    log(f"downloading {URL}")
    req = urllib.request.Request(URL, headers={"User-Agent": "agama-mancha (dictionary fetch)"})
    raw = urllib.request.urlopen(req, timeout=600).read()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = next(n for n in z.namelist() if n.endswith("/mw.txt") or n == "mw.txt")
        header = next((n for n in z.namelist() if n.endswith("mwheader.xml")), None)
        if header and "by-nc-sa" not in z.read(header).decode("utf-8", "replace"):
            log("note: the licence in mwheader.xml has changed; read it before using the dictionary")
        text = z.read(name).decode("utf-8")
    n = build(text)
    log(f"Monier-Williams: {n:,} entries in {path()}")
    return n


# ---- reading entries ----------------------------------------------------------------------------------

def body_html(body: str) -> str:
    """An entry's body as safe HTML: Sanskrit in IAST (<i lang=sa-Latn>), everything else as text."""
    body = re.sub(r"<info[^>]*/>", "", body)
    parts = re.split(r"(<s>.*?</s>)", body, flags=re.S)
    out = []
    for p in parts:
        if p.startswith("<s>"):        # <srs/> marks a long vowel from sandhi (prā<srs/>s): the editors' mark only
            out.append(f'<i lang="sa-Latn">{html.escape(to_iast(re.sub(r"<[^>]+>", "", p[3:-4])))}</i>')
        else:
            t = re.sub(r"<[^>]+>", "", p).replace("¦", "—")
            out.append(html.escape(t))
    return re.sub(r"\s+", " ", "".join(out)).strip()


def lookup(word: str, roots_only: bool = False, limit: int = 4, senses: int = 12) -> list[dict]:
    """A headword's main entries (given in IAST), each with the further senses that follow it; with
    roots_only, only the root entries (those giving a class)."""
    if not available():
        return []
    db = sqlite3.connect(path())
    try:
        k1 = to_slp1(word)
        rows = db.execute("select seq, lnum, hom, level, page, root, body from e where k1 = ? order by seq", (k1,)).fetchall()
        out: list[dict] = []
        cur = None                                    # the main entry the following senses belong to
        for seq, lnum, hom, level, page, root, body in rows:
            main = level.isdigit()
            if main:
                if (roots_only and not root) or len(out) >= limit:
                    cur = None
                    continue
                cur = {"head": to_iast(k1), "hom": hom, "root": bool(root), "page": page,
                       "scan": SCAN.format(page=page.split(",")[0]), "html": body_html(body), "senses": [], "id": lnum}
                out.append(cur)
            elif cur is not None and len(cur["senses"]) < senses:
                cur["senses"].append(body_html(body))
        return out
    finally:
        db.close()


def root(r: str) -> list[dict]:
    """A root's own entries, every homonym (√div: 1. to lament; 2. to shine, to play ...)."""
    return lookup(r, roots_only=True, limit=8)
