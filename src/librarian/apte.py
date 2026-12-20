"""Apte, The Practical Sanskrit-English Dictionary (1890), from the Cologne Digital Sanskrit Dictionaries:
concise senses beside Monier-Williams in a word's lookup (lookup.py).

Licence: the digital edition (Dr. Sampada Savardekar Thomas; Cologne Digital Sanskrit Dictionaries) is under
Creative Commons Attribution-NonCommercial-ShareAlike 3.0 (ap90header.xml in the download), as MW is. So it
is never put in this public repository: each machine fetches it (`librarian dictionary fetch`) into
data/library/dictionaries/, and the pages that show it credit it (CREDIT).

The source is ap90.txt: records <L>n<pc>page-col<k1>headword<k2>…, then the body, then <LEND>. Headwords
are given as Apte prints them, mostly in the nominative (DarmaH, jYAnam): `stem` reduces them to the stem
lookup.py finds. Sanskrit in the body is {#SLP1#}; {%…%} italic; {@…@} bold (the sense numbers).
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

from .dictionary import to_iast

URL = "https://www.sanskrit-lexicon.uni-koeln.de/scans/AP90Scan/2020/downloads/ap90txt.zip"
SCAN = "https://www.sanskrit-lexicon.uni-koeln.de/scans/AP90Scan/2020/web/webtc/servepdf.php?page={page}"
CREDIT = ("Apte, The Practical Sanskrit-English Dictionary (1890), digital edition by Sampada Savardekar Thomas, "
          "Cologne Digital Sanskrit Dictionaries (CC BY-NC-SA 3.0)")
LICENCE_URL = "https://creativecommons.org/licenses/by-nc-sa/3.0/"
REC = re.compile(r"<L>([\d.]+)<pc>([^<]*)<k1>([^<]*)<k2>([^\n]*)\n(.*?)\n<LEND>", re.S)


def path() -> Path:
    return data_dir() / "library" / "dictionaries" / "apte.sqlite"


def available() -> bool:
    return path().exists()


def stem(k1: str, cls: str = "") -> str:
    """Apte's headword (often a nominative) as a stem: DarmaH → Darma, jYAnam → jYAna, karman stays; an
    indeclinable keeps its spelling (evaM is not eva, punaH not puna)."""
    if "ind" in cls:
        return k1
    if k1.endswith("H") and len(k1) > 2:
        return k1[:-1]
    if (k1.endswith("M") or k1.endswith("m")) and len(k1) > 3 and k1[-2] == "a":
        return k1[:-1]
    return k1


def build(text: str, out: Path | None = None) -> int:
    out = out or path()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.execute("create table e (seq integer primary key, k1 text, stem text, page text, body text)")
    n = 0
    for m in REC.finditer(text):
        _l, pc, k1, _k2, body = m.groups()
        k1 = k1.strip()
        n += 1
        db.execute("insert into e values (?,?,?,?,?)", (n, k1, stem(k1, word_class(body, k1)), pc, body))
    db.execute("create index e_stem on e (stem, seq)")
    db.commit()
    db.close()
    tmp.replace(out)
    return n


def fetch(log=print) -> int:
    """Download Apte's digital edition and index it here. Nothing goes into git."""
    log(f"downloading {URL}")
    req = urllib.request.Request(URL, headers={"User-Agent": "agama-mancha (dictionary fetch)"})
    raw = urllib.request.urlopen(req, timeout=600).read()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = next(n for n in z.namelist() if n.endswith("ap90.txt"))
        header = next((n for n in z.namelist() if n.endswith("ap90header.xml")), None)
        if header and "by-nc-sa" not in z.read(header).decode("utf-8", "replace"):
            log("note: the licence in ap90header.xml has changed; read it before using the dictionary")
        text = z.read(name).decode("utf-8")
    n = build(text)
    log(f"Apte: {n:,} entries in {path()}")
    return n


def _html(t: str) -> str:
    """Apte's markup as safe HTML: Sanskrit in IAST italics, italics, bold sense numbers; the rest text."""
    t = re.sub(r"<lbinfo[^>]*/>", "", t)
    t = re.sub(r"\{\{[^{}|]*?->([^{}|]*?)\|\|[^{}]*\}\}", r"\1", t)   # an editor's correction: the corrected word
    t = re.sub(r"\{[vc][^{}]*?[vc]\}", "", t)             # the editors' class codes ({vI.v}, {c5c})
    t = re.sub(r"\[Page[^\]]*\]", "", t)
    out = []
    for p in re.split(r"(\{#.*?#\}|\{%.*?%\}|\{@.*?@\})", t, flags=re.S):
        if p.startswith("{#"):
            out.append(f'<i lang="sa-Latn">{html.escape(to_iast(re.sub(r"<[^>]+>", "", p[2:-2])))}</i>')
        elif p.startswith("{%"):
            inner = re.sub(r"\{#(.*?)#\}", lambda m: to_iast(m.group(1)), p[2:-2])
            out.append(f"<i>{html.escape(re.sub(r'<[^>]+>', '', inner))}</i>")
        elif p.startswith("{@"):
            out.append(f"<b>{html.escape(re.sub(r'<[^>]+>', '', p[2:-2]))}</b>")
        else:
            out.append(html.escape(re.sub(r"<[^>]+>", "", p).replace("¦", "—")))
    return re.sub(r"\s+", " ", "".join(out)).strip()


SUB = re.compile(r"\{#--|--Comp\.|\{#-[a-zA-Z]")      # where Apte's sub-entries (--vaH, Comp.) begin


def word_class(body: str, k1: str = "") -> str:
    """The class Apte gives the headword: 'ind.', 'a.', 'm.', 'f. n.' … as printed after it; else, for a noun
    he prints in the nominative, its gender from the ending (DarmaH m., jYAnam n., kanyA f.); '' if neither."""
    b = body.split("¦", 1)[1] if "¦" in body else body
    labs = re.findall(r"\{%<ab>([^<]+)</ab>%\}", b[:120])
    if labs:
        return " ".join(x.strip() for x in labs[:2])
    if re.search(r"aH$", k1):
        return "m."
    if re.search(r"a[Mm]$", k1):
        return "n."
    if re.search(r"[AI]$", k1):
        return "f."
    return ""


def senses(body: str, limit: int = 5, chars: int = 260) -> tuple[str, list[str]]:
    """The entry's head (grammar, etymology) and its first numbered senses, each cut to `chars` letters. Only
    the headword's own senses: Apte's sub-entries (a derived word such as --vaH, the compounds) start
    where those end. An entry without numbered senses (a particle) gives its text as its one sense."""
    body = body.split("¦", 1)[1] if "¦" in body else body
    m = SUB.search(body)
    if m:
        body = body[: m.start()]
    pieces = re.split(r"\{@-*\d+@\}", body)
    head, rest = pieces[0], pieces[1:]
    if not rest:                                            # no numbered senses: the class, then the text
        lab = re.match(r"\s*((?:\{%<ab>[^<]+</ab>%\}\s*|<ab>[^<]+</ab>\s*)*)(.*)", head, re.S)
        head, rest = (lab.group(1), [lab.group(2)]) if lab else (head, [])
    cut = lambda s: s if len(s) <= chars else s[:chars].rsplit(" ", 1)[0] + " …"
    plain = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>|\{[#%@]|[#%@]\}", "", s)).strip()
    return _html(cut_html(head, chars, plain)), [_html(cut_html(p, chars, plain)) for p in rest[:limit] if plain(p)]


def cut_html(t: str, chars: int, plain) -> str:
    """Cut Apte's marked-up text near `chars` visible letters, never inside a {…} mark."""
    if len(plain(t)) <= chars:
        return t
    out, seen = [], 0
    for p in re.split(r"(\{[#%@].*?[#%@]\})", t, flags=re.S):
        vis = len(plain(p))
        if seen + vis > chars and seen:
            out.append(" …")
            break
        out.append(p)
        seen += vis
    return "".join(out)


def lookup(head_slp1: str, limit: int = 2) -> list[dict]:
    """Apte's entries for a stem (SLP1): [{"head", "page", "scan", "summary", "senses"}]."""
    if not available():
        return []
    db = sqlite3.connect(path())
    try:
        rows = db.execute("select k1, page, body from e where stem = ? order by seq limit ?", (head_slp1, limit)).fetchall()
    finally:
        db.close()
    out = []
    for k1, page, body in rows:
        summary, ss = senses(body)
        out.append({"head": to_iast(k1), "page": page, "scan": SCAN.format(page=page.split("-")[0]),
                    "summary": summary, "senses": ss, "class": word_class(body, k1)})
    return out
