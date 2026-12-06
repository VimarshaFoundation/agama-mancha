"""E-texts from the Muktabodha digital library (Muktabodha Indological Research Institute, MIRI).

Licence (https://muktabodha-digital-library.org/about): the e-texts are under Creative Commons BY-NC 4.0:
shared and adapted for non-commercial use, with credit to MIRI (and to the Institut Français de
Pondichéry for catalogue numbers I000##), stating the version used (the download date). The
non-commercial condition also covers AI use. Like every e-text, they stay in data/, never in the repo.

The files are plain UTF-8 text in IAST: a header between lines of #### (catalogue number, titles,
author, commentator, editor, source), then the text, ending "END OF FILE". Texts mark their structure
in different ways, so the parser reads them in this order of evidence:

  sections        a line "|| mūla ||", "|| ṭīkā ||", "|| bhāṣā ||" switches the layer (Haṭhayogapradīpikā)
  labels          a paragraph starting "vṛti:", "ṭippaṇī:", "vivṛti:" … belongs to that commentary (Spandakārikā)
  verse numbers   a stanza ending "|| 12 ||", "|| 1-12 ||", "|| 1.12 ||" or "|| 3/1 (28) ||"; verses that
                  continue the root text's numbering are the root text (mūla); other numbered verses (a
                  commentator's opening stanzas, quotations) and unnumbered prose between root verses are
                  the commentary on the root verse before them, when the header names a commentator
  chapters        from chapter-verse numbers, or a heading "prathamo'dhikāraḥ", "dvitīyaḥ paṭalaḥ" …, or
                  the root numbering starting again at 1
  pages           "p. 73a)" or "(p. 80)" are page or folio references: kept beside the passage, not in it

Every import is previewed first (counts per chapter and layer, with samples), because no rule fits
every text; a person checks the split before the work goes into the library.
"""

from __future__ import annotations

import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from amocr.catalog import data_dir

BASE = "https://muktalib7.com/DL_CATALOG_ROOT/MUKTABODHA-LIBRARY-IAST/"
LIST = BASE + "UTF8-TITLE-LINK-LIST.html"
UA = {"User-Agent": "agama-mancha (Vimarsha Foundation; non-commercial study library)"}
LICENCE = "Creative Commons BY-NC 4.0 (https://creativecommons.org/licenses/by-nc/4.0/)"
CREDIT = "Muktabodha Indological Research Institute (Muktabodha digital library)"
PROSE_WORDS = 400

# ---- the catalogue -------------------------------------------------------------------------------------

def _get(url: str, timeout: int) -> bytes:
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()
    except OSError as e:                              # URLError, timeouts: say so in the page, not as a crash
        raise RuntimeError(f"can't reach the Muktabodha library ({getattr(e, 'reason', e)}); try again later") from None


def _dir() -> Path:
    return data_dir() / "etexts" / "muktabodha"


def catalogue(refresh: bool = False) -> list[dict]:
    """[{title, file, code}] from the library's IAST list, cached for a week."""
    import json

    cache = _dir() / "catalogue.json"
    if cache.exists() and not refresh and time.time() - cache.stat().st_mtime < 7 * 86400:
        return json.loads(cache.read_text(encoding="utf-8"))
    html = _get(LIST, 60).decode("utf-8", "replace")
    items = []
    for href, label in re.findall(r'<a[^>]+href="([^"]+\.txt)"[^>]*>(.*?)</a>', html, re.S | re.I):
        file = urllib.parse.unquote(href.split("/")[-1])
        code = (re.search(r"-([A-Za-z]\d{3,6})-IAST\.txt$", file) or [None, ""])[1]
        title = re.sub(r"<[^>]+>|\s+", " ", label).strip()
        items.append({"title": title, "file": file, "code": code.upper()})
    _dir().mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(items, ensure_ascii=False, indent=0), encoding="utf-8")
    return items


def search(q: str, limit: int = 60) -> list[dict]:
    import unicodedata

    def fold(s: str) -> str:
        return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")

    q = fold(q.strip())
    items = catalogue()
    return [x for x in items if not q or q in fold(x["title"]) or q in x["code"].lower()][:limit]


def download(file: str) -> Path:
    """The file, saved under data/etexts/muktabodha/ (only names from the catalogue's pattern)."""
    # M00002a: one volume of a work; saundaryalaharI--IAST.txt: a text the catalogue gives no number
    if not re.fullmatch(r"[^/\\]{1,200}-(?:[A-Za-z]\d{3,6}[a-z]?)?-IAST\.txt", file):
        raise ValueError(f"not a Muktabodha e-text file name: {file!r}")
    out = _dir() / file
    out.parent.mkdir(parents=True, exist_ok=True)
    data = _get(BASE + urllib.parse.quote(file), 180)
    if b"MUKTABODHA" not in data[:2000]:
        raise RuntimeError(f"{file}: the download isn't a Muktabodha e-text")
    out.write_bytes(data)
    return out


# ---- reading a file -----------------------------------------------------------------------------------

HEADER_KEYS = {"catalog number": "catalog_number", "uniform title": "uniform_title", "main title": "main_title",
               "secondary title": "secondary_title", "author": "author", "commentator": "commentator",
               "editor": "editor", "manuscript": "manuscript", "publisher": "publisher",
               "publication year": "publication_year", "publication city": "publication_city", "notes": "notes"}
PAGE = re.compile(r"^\s*\(?p\.\s*([0-9]+[ab]?)\)\s*")
VERSE_END = re.compile(r"\|\|?\s*(?:(\d+)\s*[-./]\s*)?(\d+)(?:\s*\((\d+)\))?\s*\|?\|\s*(?:\((?:yugalakam|[^)]{0,20})\))?\s*$")
SECTION = re.compile(r"^\s*\|\|\s*(mūla|mūlam|ṭīkā|ṭikā|bhāṣā|vyākhyā|vṛttiḥ|vṛtti)\s*\|\|\s*$")
LABEL = re.compile(r"^\s*(vṛti|vṛtti|ṭippaṇī|ṭippaṇi|vivṛti|vivṛtiḥ|ṭīkā|bhāṣya)\s*:\s*")
ORDINALS = ("prathama", "dvitīya", "tṛtīya", "caturtha", "pañcama", "ṣaṣṭha", "saptama", "aṣṭama", "navama", "daśama",
            "ekādaśa", "dvādaśa", "trayodaśa", "caturdaśa", "pañcadaśa", "ṣoḍaśa", "saptadaśa", "aṣṭādaśa",
            "ekonaviṃśa", "viṃśa", "ekaviṃśa", "dvāviṃśa")
# Sandhi joins the ordinal and the word: prathama + upadeśaḥ = prathamopadeśaḥ, prathamaḥ + adhikāraḥ =
# prathamo'dhikāraḥ; so the ordinal's last a may be gone, and the word's first vowel too.
STEMS = tuple(o[:-1] for o in ORDINALS)
CHAPTER_WORDS = r"(?:a?dhikāra|paṭala|u?padeśa|niḥ?ṣyanda|prakāśa|u?llāsa|āhnika|a?dhyāya|pariccheda|sarga|khaṇḍa)"
HEADING = re.compile(r"^\s*(?:atha\s+)?(" + "|".join(STEMS) + r")(?:aḥ|a|o|ā)?\s*'?\s*" + CHAPTER_WORDS + r"\w*\s*[|।]?\s*$")
LAYER_NAMES = {"mūla": "mula", "mūlam": "mula", "ṭīkā": "tika", "ṭikā": "tika", "bhāṣā": "bhasha", "vyākhyā": "vyakhya",
               "vṛttiḥ": "vrtti", "vṛtti": "vrtti", "vṛti": "vrtti", "ṭippaṇī": "tippani", "ṭippaṇi": "tippani",
               "vivṛti": "vivrti", "vivṛtiḥ": "vivrti", "bhāṣya": "bhashya"}


def header(text: str) -> dict:
    """The fields between the #### lines."""
    m = re.search(r"#{10,}(.*?)#{10,}", text, re.S)
    out = {}
    for line in (m.group(1) if m else "").splitlines():
        k, sep, v = line.partition(":")
        key = HEADER_KEYS.get(k.strip().lower())
        if sep and key and v.strip():
            out[key] = re.sub(r"\s+", " ", v).strip()
    return out


def _body(text: str) -> str:
    m = re.search(r"#{10,}.*?#{10,}", text, re.S)
    body = text[m.end():] if m else text
    return re.split(r"#{5,}\s*END OF FILE", body)[0]


def parse(text: str, plain: bool = False) -> tuple[dict, list[dict]]:
    """A Muktabodha file → (header, rows [{chapter, verse, layer, iast, page?, explains?}] in reading order).
    plain: no root/commentary split (for texts whose split is unreliable): every numbered stanza is a
    passage with its own number, prose between them numbered passages, all in one layer."""
    head = header(text)
    has_commentary = bool(head.get("commentator")) and not plain
    lines = _body(text).splitlines()
    # A text numbered "chapter-verse" (1-12) numbers only its root verses that way; plain numbers are then
    # the commentator's own stanzas or quotations (Netratantra with Kṣemarāja's Uddyota).
    marks = [m_ for x in lines if (m_ := VERSE_END.search(x))]
    n_cv = sum(1 for m_ in marks if m_.group(1))
    cv = not plain and n_cv >= 3 and n_cv >= 0.3 * len(marks)
    # A text with chapter headings takes its chapters from them, not from the numbering starting again.
    headed = any(HEADING.match(x.strip()) for x in lines)
    rows: list[dict] = []
    chapter, chapter_from_numbers, last_root, last_root_n = "1", False, None, 0
    page = None
    section = None                 # an explicit "|| ṭīkā ||" section, until the next marker
    label = None                   # a labelled commentary paragraph, until a verse or a blank line
    started = False                # front matter (a title page) before the first root verse is skipped
    buf: list[str] = []
    prose: dict[str, int] = {}

    def flush_prose(layer: str):
        nonlocal buf
        words = " ".join(buf).split()
        buf = []
        if not words or not started:
            return
        key = f"{chapter}/{layer}"
        for k in range(0, len(words), PROSE_WORDS):
            prose[key] = prose.get(key, 0) + 1
            r = {"chapter": chapter, "verse": f"{last_root or '0'}.c{prose[key]}" if last_root else f"p{prose[key]}",
                 "layer": layer, "iast": " ".join(words[k:k + PROSE_WORDS])}
            if last_root and layer != "mula":
                r["explains"] = last_root
            if page:
                r["page"] = page
            rows.append(r)

    def commentary_layer() -> str:
        return label or (section if section and section != "mula" else ("comm" if has_commentary else "mula"))

    stanza: list[str] = []
    for raw in lines + [""]:
        pm = PAGE.match(raw)
        if pm:
            page = pm.group(1)
            raw = raw[pm.end():]
        line = raw.strip()
        sm = None if plain else SECTION.match(line)
        if sm:
            buf += [x for x, _ in stanza]                     # lines not ending in a verse: prose of the section ending
            flush_prose(commentary_layer())
            section, label, stanza = LAYER_NAMES[sm.group(1)], None, []
            continue
        hm = HEADING.match(line)
        if hm and not chapter_from_numbers:
            buf += [x for x, _ in stanza]
            flush_prose(commentary_layer())
            chapter = str(STEMS.index(hm.group(1)) + 1)
            last_root, last_root_n, stanza, label = None, 0, [], None
            prose.clear()
            continue
        if not line:
            if not stanza:
                label = None if label and buf else label
            continue
        lm = None if plain else LABEL.match(line)
        if lm:
            flush_prose(commentary_layer())
            label = LAYER_NAMES[lm.group(1)]
            line = line[lm.end():]
        line = re.sub(r"\(p\.\s*[0-9]+[ab]?\)\s*", "", line)          # a page number inside a line
        indent = raw[: len(raw) - len(raw.lstrip())]
        stanza.append((line, indent))
        vm = VERSE_END.search(line)
        if not vm:
            if len(stanza) > 6:                                        # prose, not a stanza: move it to the buffer
                buf += [x for x, _ in stanza]
                stanza = []
            continue
        ch_n, v_n, run_n = vm.group(1), int(vm.group(2)), vm.group(3)
        # The verse is its last line and the lines just before it that belong to it: a half-verse ending
        # in a single danda, or indented like its last line. Earlier lines are prose (commentary, or front
        # matter) that ran up to the verse without a blank line.
        # Only where something else can be running up to it: a commentary, or front matter before the
        # first verse. A half-verse may end in | or || (Haṭhayogapradīpikā), but never in a verse number.
        k = len(stanza) - 1
        while k > 0 and len(stanza) - k < 4 and (has_commentary or not started):
            prev, ind = stanza[k - 1]
            first_half = not has_commentary and k == len(stanza) - 1 and not VERSE_END.search(prev)
            if first_half or (re.search(r"\|\s*$", prev) and not VERSE_END.search(prev)) or (indent and ind == indent):
                k -= 1                                    # (with no commentary, the line before is the verse's first half)
            else:
                break
        if not (has_commentary or not started):
            k = 0
        if k:
            buf += [x for x, _ in stanza[:k]]
            stanza = stanza[k:]
        lines_ = [x for x, _ in stanza]
        verse_text = " / ".join(s for s in (VERSE_END.sub("", x).strip(" |") if i == len(lines_) - 1 else x.strip(" |")
                                            for i, x in enumerate(lines_)) if s)
        stanza = []
        # Is this the root text? A section says so; else its number continues the root sequence.
        if section and section != "mula":
            is_root = False
        elif label:
            is_root = False
        elif section == "mula":
            is_root = True
        elif ch_n:                                                      # "1-12": chapter-verse numbering is the root text's
            is_root = True
        elif cv:
            is_root = False
        else:
            is_root = v_n == last_root_n + 1 or (v_n == 1 and (not started or last_root_n > 3)) or (not has_commentary)
        if is_root:
            flush_prose(commentary_layer())
            if ch_n and ch_n != chapter:
                chapter, chapter_from_numbers = ch_n, True
                prose.clear()
            elif (not ch_n and started and not chapter_from_numbers and not headed
                  and v_n < last_root_n - 3 and chapter.isdigit()):
                chapter = str(int(chapter) + 1)                                   # numbering starts again: a new part
                prose.clear()
            started = True
            v = f"{v_n}" if not run_n else f"{v_n}"
            r = {"chapter": chapter, "verse": v, "layer": "mula", "iast": verse_text}
            if page:
                r["page"] = page
            rows.append(r)
            last_root, last_root_n = v, v_n
        else:
            buf.append(verse_text + f" || {v_n} ||")                     # the commentary's own or quoted verse
            flush_prose(commentary_layer())
    buf += [x for x, _ in stanza]                                         # lines after the last verse
    flush_prose(commentary_layer())
    if plain and coverage(lines, rows) < MIN_COVERAGE:
        rows = _stanzas(lines)                     # verses not numbered: every stanza and paragraph, in order
    return head, rows


MIN_COVERAGE = 0.5
FOLIO = re.compile(r"^\s*\(?(\d+[abrv]?)\)\s*$")          # a manuscript's folio on a line of its own: "1b)"
STANZA_END = re.compile(r"(\|\||॥)\s*$")


def _letters(t: str) -> int:
    return sum(1 for c in t if c.isalpha())


def coverage(lines: list[str] | str, rows: list[dict]) -> float:
    """How much of the text's body (its letters) the rows hold: a split that keeps little of a text
    (its verses aren't numbered, so most of it looked like front matter) is not to be trusted."""
    body = _body(lines) if isinstance(lines, str) else "\n".join(lines)
    total = _letters(body)
    return min(1.0, sum(_letters(r["iast"]) for r in rows) / total) if total else 0.0


def _stanzas(lines: list[str]) -> list[dict]:
    """A text whose verses aren't numbered (they end in a bare ||): each stanza (up to its ||) and each
    paragraph (up to a blank line, or 400 words) is a passage, numbered q1, q2 … within its chapter;
    chapter headings start a new chapter, folio and page marks go with the passages after them."""
    rows: list[dict] = []
    chapter, n, page, buf = "1", 0, None, []

    def flush():
        nonlocal buf, n
        words = " / ".join(x for x in (b.strip(" |॥।") for b in buf) if x).split()   # as numbered verses: | between halves
        buf = []
        for k in range(0, len(words), PROSE_WORDS):
            n += 1
            r = {"chapter": chapter, "verse": f"q{n}", "layer": "mula", "iast": " ".join(words[k:k + PROSE_WORDS])}
            if page:
                r["page"] = page
            rows.append(r)

    for raw in lines + [""]:
        pm = PAGE.match(raw) or FOLIO.match(raw)
        if pm:
            flush()
            page = pm.group(1)
            raw = raw[pm.end():]
        line = raw.strip()
        if not line:
            flush()
            continue
        hm = HEADING.match(line)
        if hm:
            flush()
            chapter, n = str(STEMS.index(hm.group(1)) + 1), 0
            continue
        buf.append(line)
        if STANZA_END.search(line) or len(" ".join(buf).split()) >= PROSE_WORDS:
            flush()
    return rows


def summary(rows: list[dict]) -> dict:
    """What the preview shows: passages per layer, chapters with their root-verse range, samples."""
    layers: dict[str, int] = {}
    chapters: dict[str, dict] = {}
    for r in rows:
        layers[r["layer"]] = layers.get(r["layer"], 0) + 1
        c = chapters.setdefault(r["chapter"], {"mula": 0, "commentary": 0, "first": None, "last": None})
        if r["layer"] == "mula":
            c["mula"] += 1
            c["first"] = c["first"] or r["verse"]
            c["last"] = r["verse"]
        else:
            c["commentary"] += 1
    samples = []
    for layer in layers:
        samples += [r for r in rows if r["layer"] == layer][:2]
    return {"passages": len(rows), "layers": layers, "chapters": chapters, "samples": samples, "check": reliability(rows)}


def reliability(rows: list[dict]) -> dict:
    """How far the root verses follow on from each other (1, 2, 3 … within each chapter): a split that
    found the root text gives a high share; a low one means the preview should suggest plain passages."""
    roots = [r for r in rows if r["layer"] == "mula" and str(r["verse"]).isdigit()]
    if not roots:
        return {"in_sequence": 0.0, "roots": 0, "warning": "no numbered root verses found"}
    ok, prev = 0, {}
    for r in roots:
        p = prev.get(r["chapter"])
        ok += p is None or int(r["verse"]) == p + 1
        prev[r["chapter"]] = int(r["verse"])
    share = ok / len(roots)
    comm = sum(1 for r in rows if r["layer"] != "mula")
    warn = None
    if share < 0.85:
        warn = f"only {round(100 * share)}% of the root verses follow on from the one before: the split looks unreliable"
    elif comm > 4 * len(roots):
        warn = f"{comm} commentary passages for {len(roots)} root verses: root verses may have been taken for commentary"
    return {"in_sequence": round(share, 3), "roots": len(roots), "warning": warn}


# ---- into the library ---------------------------------------------------------------------------------

def _title(s: str) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s[:1].upper() + s[1:]


def meta_for(head: dict, file: str, downloaded: str) -> dict:
    """The work record: titles and people from the file's header, the credit and licence MIRI asks for,
    and the version used (the download date)."""
    code = head.get("catalog_number") or (re.search(r"-([A-Za-z]\d{3,6}[a-z]?)-IAST", file) or [None, ""])[1]
    title = _title(head.get("main_title") or head.get("uniform_title") or file)
    people = [p for p in (head.get("author"), (head.get("commentator") or "") and f"{head['commentator']} (commentary)",
                          (head.get("editor") or "") and f"ed. {head['editor']}") if p]
    pub = head.get("publisher") or ""
    basis = head.get("manuscript") and f"manuscript {head['manuscript']}" or ("" if "muktabodha" in pub.lower() else pub)
    credit = CREDIT + (" and the Institut Français de Pondichéry" if code.upper().startswith("I") else "")
    return {"title": title, "author": "; ".join(people), "file": file, "catalog_number": code,
            "source": f"Muktabodha digital library, {code}" + (f" ({basis})" if basis else "") + f"; e-text {credit}",
            "licence": f"{LICENCE}. Credit: {credit}. Version: downloaded {downloaded}.",
            "uniform_title": head.get("uniform_title", ""), "downloaded": downloaded}


def ingest(path: Path, plain: bool = False) -> dict:
    """A downloaded Muktabodha file → a library work (the same catalogue number keeps its ET id, so
    importing again, say as plain passages, replaces it)."""
    from datetime import datetime, timezone

    from . import etext

    text = path.read_text(encoding="utf-8")
    head, rows = parse(text, plain=plain)
    if plain:
        for r in rows:
            r["layer"] = "text"
            r.pop("explains", None)
    downloaded = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date().isoformat()
    meta = meta_for(head, path.name, downloaded) | {"split": "plain" if plain else "root and commentary"}
    code = meta["catalog_number"] or path.stem
    return etext.write_work(f"muktabodha-{code}", rows, meta, path.read_bytes(), "Muktabodha")


def preview(file: str, plain: bool = False) -> dict:
    """What an import would give, without importing: download (or reuse) the file, split it, summarise."""
    path = _dir() / file
    if not path.exists():
        path = download(file)
    text = path.read_text(encoding="utf-8")
    head, rows = parse(text, plain=plain)
    s = summary(rows)
    if plain:
        s["check"] = {"in_sequence": None, "roots": None, "warning": None}
    cov = coverage(text, rows)
    s["check"]["coverage"] = round(cov, 3)
    if not plain and cov < MIN_COVERAGE:
        s["check"]["warning"] = (f"the split keeps only {round(100 * cov)}% of the text (its verses may not be numbered): "
                                 "import it as plain passages")
    return {"file": file, "header": head, "plain": plain} | s
