"""Reading a verse word by word: the slow-study layer (docs/plan.md, "Purpose").

For each verse of a text, a reading:

  words    every word as it stands in the verse (`surface`, with sandhi), its own form before
           sandhi (`word`), its stem or dictionary form (`lemma`), its root (`root`, a dhātu, for
           words that have one) and what the root means (`root_sense`), the part of speech and the
           grammatical form (`pos`, `form`), a word-by-word gloss; a compound also lists its members
           (`parts`)
  anvaya   the words in prose order, the way a teacher reads a verse out
  literal  a close, literal rendering (not a polished translation)
  notes    what a careful reader should notice; `uncertain` lists what isn't sure

A reading never changes the text, and it must account for every letter: the surfaces, joined,
spell the verse exactly (spaces and punctuation aside). Claude drafts readings in a volunteer's
own session (`librarian words next/import`); each is marked an AI reading, unchecked, until a
person checks it.

The verse's scansion (light and heavy syllables, and so its metre) is worked out by the code from
the text itself, never by the AI.

Storage: data/library/words/<work>.json, {unit id: reading}. Not in git: the readings derive from
the texts, whose licences (GRETIL: CC BY-NC-SA) travel with them.
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from amocr.catalog import data_dir

_LOCK = threading.Lock()
STATUSES = ("ai", "checked")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def words_dir() -> Path:
    return data_dir() / "library" / "words"


def _path(work: str) -> Path:
    if not re.fullmatch(r"[A-Za-z]{2}-\d{4}", work):
        raise ValueError(f"not a work id: {work!r}")
    return words_dir() / f"{work}.json"


def _load(work: str) -> dict:
    p = _path(work)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _save(work: str, d: dict) -> None:
    p = _path(work)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


# ---- the text itself ------------------------------------------------------------------------------

PUNCT = re.compile(r"[|/।॥,.;:!?\"“”‘’()\[\]{}0-9०-९\s-]")


def letters(iast: str) -> str:
    """The verse's letters only: what a reading's surfaces must spell, joined."""
    s = unicodedata.normalize("NFC", iast).lower().replace("'", "").replace("’", "")
    return PUNCT.sub("", s)


def root_key(root: str) -> str:
    """√bhū, bhū, BHŪ- → bhū (one key per root in the index)."""
    return unicodedata.normalize("NFC", str(root or "")).strip().lower().lstrip("√").strip(" -").strip()


# ---- scansion (light ⏑ and heavy – syllables), from IAST -------------------------------------------

LONG = {"ā", "ī", "ū", "ṝ", "e", "o", "ai", "au"}
VOWELS = ["ai", "au", "a", "ā", "i", "ī", "u", "ū", "ṛ", "ṝ", "ḷ", "ḹ", "e", "o"]
ASP = {"k", "g", "c", "j", "ṭ", "ḍ", "t", "d", "p", "b"}


def _phonemes(s: str) -> list[tuple[str, str]]:
    """(kind, text): kind V vowel, C consonant, M anusvāra/visarga."""
    s = unicodedata.normalize("NFC", s).lower()
    out, i = [], 0
    while i < len(s):
        ch = s[i]
        two = s[i:i + 2]
        if two in ("ai", "au"):
            out.append(("V", two)); i += 2; continue
        if ch in "aāiīuūṛṝḷḹeo":
            out.append(("V", ch)); i += 1; continue
        if ch in "ṃḥ" or two == "m̐":
            out.append(("M", ch)); i += 2 if two == "m̐" else 1; continue
        if ch.isalpha() or unicodedata.category(ch).startswith("L"):
            if ch in ASP and s[i + 1:i + 2] == "h":
                out.append(("C", ch + "h")); i += 2; continue
            out.append(("C", ch)); i += 1; continue
        i += 1                                     # combining marks on their own, anything else
    return out


def scan_line(line: str) -> list[dict]:
    """Syllables of one line of verse, each {text, heavy}. A syllable is heavy if its vowel is long,
    or it ends in anusvāra/visarga, or two or more consonants follow before the next vowel (word
    boundaries don't count: the verse is read continuously)."""
    ph = _phonemes(letters(line))
    vi = [k for k, (kind, _) in enumerate(ph) if kind == "V"]
    out = []
    for n, k in enumerate(vi):
        end = vi[n + 1] if n + 1 < len(vi) else len(ph)
        after = [ph[j] for j in range(k + 1, end)]
        n_cons = sum(1 for kind, _ in after if kind == "C")
        last = n + 1 == len(vi)
        heavy = ph[k][1] in LONG or bool(after and after[0][0] == "M") or n_cons >= 2 or (last and n_cons >= 1)
        out.append({"heavy": heavy})
    # the text of each syllable: onset consonants + vowel (+ anusvāra/visarga); trailing consonants
    # of the line go with the last syllable
    texts, cur, seen_v = [], "", False
    for kind, t in ph:
        if kind == "V" and seen_v:
            # split pending consonants: the last one starts the new syllable, the rest close the old
            m = re.match(r"^(.*?)((?:[kgcjṭḍtdpb]h|[^aāiīuūṛṝḷḹeoṃḥ])?)$", cur)
            texts.append(m.group(1) if m else cur)
            cur = (m.group(2) if m else "") + t
        else:
            cur += t
            seen_v = seen_v or kind == "V"
    if cur:
        texts.append(cur)
    for s_, t in zip(out, texts):
        s_["text"] = t
    return out


def scan(iast: str) -> dict:
    """The verse's scansion: its half-verses (split at | or /), each with syllables, light ⏑ and
    heavy –; the metre's name where the shape is plain (a śloka: two halves of 16 syllables)."""
    halves = [h.strip() for h in re.split(r"\s*[|/।॥]+\s*", iast) if letters(h)]
    lines = []
    for h in halves:
        syl = scan_line(h)
        lines.append({"text": h, "syllables": syl, "pattern": "".join("–" if s["heavy"] else "⏑" for s in syl)})
    counts = [len(x["syllables"]) for x in lines]
    metre = "anuṣṭubh (śloka)" if counts and all(c == 16 for c in counts) else None
    return {"lines": lines, "counts": counts, "metre": metre}


# ---- readings -------------------------------------------------------------------------------------

def validate(unit: dict, r: dict) -> dict:
    """Check a drafted reading against its verse; return it cleaned, or raise ValueError saying why."""
    if not isinstance(r, dict) or not isinstance(r.get("words"), list) or not r["words"]:
        raise ValueError("a reading needs its words")
    words = []
    for i, w in enumerate(r["words"]):
        if not isinstance(w, dict) or not str(w.get("surface", "")).strip() or not str(w.get("gloss", "")).strip():
            raise ValueError(f"word {i + 1}: needs at least `surface` and `gloss`")
        keep = {k: str(w[k]).strip() for k in ("surface", "word", "lemma", "root", "root_sense", "pos", "form", "gloss")
                if w.get(k) not in (None, "")}
        if keep.get("root"):
            keep["root"] = root_key(keep["root"])
        parts = w.get("parts") or []
        if parts:
            keep["parts"] = [{k: (root_key(p[k]) if k == "root" else str(p[k]).strip()) for k in ("word", "lemma", "root", "root_sense", "gloss")
                              if isinstance(p, dict) and p.get(k) not in (None, "")} for p in parts]
        words.append(keep)
    got, want = letters("".join(w["surface"] for w in words)), letters(unit.get("iast") or "")
    if got != want:
        n = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
        raise ValueError(f"the words don't spell the verse: they differ at letter {n + 1} "
                         f"(verse …{want[max(0, n - 12):n + 12]}…, words …{got[max(0, n - 12):n + 12]}…)")
    out = {"words": words}
    for k in ("anvaya", "literal", "notes"):
        if str(r.get(k) or "").strip():
            out[k] = str(r[k]).strip()
    if r.get("uncertain"):
        out["uncertain"] = [str(x).strip() for x in r["uncertain"] if str(x).strip()]
    return out


def put(unit: dict, reading: dict, by: str, status: str = "ai") -> dict:
    """Store a reading for a verse (replacing an older one). AI readings start unchecked."""
    if status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    rec = validate(unit, reading) | {"unit": unit["id"], "text": unit.get("iast", ""), "by": by, "at": _now(), "status": status}
    with _LOCK:
        d = _load(unit["work"])
        d[unit["id"]] = rec
        _save(unit["work"], d)
    return rec


def check(work: str, uid: str, who: str) -> dict:
    """A person has gone through the reading word by word and agrees with it (or corrected it first)."""
    with _LOCK:
        d = _load(work)
        if uid not in d:
            raise LookupError("no reading for that verse yet")
        d[uid].update(status="checked", checked_by=who, checked_at=_now())
        _save(work, d)
        return d[uid]


def get(work: str, uid: str) -> dict | None:
    return _load(work).get(uid)


def of_work(work: str) -> dict:
    return _load(work)


def stale(rec: dict, unit: dict) -> bool:
    """The verse's text changed after the reading was made (a new edition, a correction)."""
    return letters(rec.get("text", "")) != letters(unit.get("iast", ""))


def root_index() -> dict[str, list[dict]]:
    """Every root, with where its words occur across all read verses (words and compound members)."""
    out: dict[str, list[dict]] = {}
    if not words_dir().exists():
        return out
    for p in sorted(words_dir().glob("*.json")):
        for uid, rec in json.loads(p.read_text(encoding="utf-8")).items():
            for w in rec.get("words", []):
                for x in [w, *w.get("parts", [])]:
                    if x.get("root"):
                        out.setdefault(x["root"], []).append({"unit": uid, "surface": w.get("surface"), "word": x.get("word") or w.get("word"),
                                                              "form": w.get("form") if x is w else "member of a compound",
                                                              "gloss": x.get("gloss"), "sense": x.get("root_sense"), "status": rec.get("status")})
    return out


# ---- bringing readings together (another machine, the server, Proton) ---------------------------------

def _same(a: dict, b: dict) -> bool:
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def merge(work: str, incoming: dict, units: dict | None = None) -> dict:
    """Bring readings of a work made elsewhere into this machine's, verse by verse:
    - a verse with no reading here takes the incoming one;
    - a checked reading is never replaced by an unchecked one; an incoming checked one replaces an
      unchecked one here;
    - two unchecked readings: the newer wins;
    - two different checked readings: this machine's stays, and the verse is reported as a conflict.
    With `units` ({id: unit}), every incoming reading must still spell its verse; one that doesn't is
    left out and reported. Returns {added, updated, kept, conflicts: [ids], invalid: [ids]}."""
    out = {"added": 0, "updated": 0, "kept": 0, "conflicts": [], "invalid": []}
    with _LOCK:
        d = _load(work)
        for uid, rec in (incoming or {}).items():
            if not isinstance(rec, dict) or rec.get("status") not in STATUSES:
                out["invalid"].append(uid)
                continue
            if units is not None:
                u = units.get(uid)
                try:
                    if not u:
                        raise ValueError("no such verse here")
                    validate(u, rec)
                except ValueError:
                    out["invalid"].append(uid)
                    continue
            cur = d.get(uid)
            if cur is None:
                d[uid] = rec
                out["added"] += 1
            elif _same(cur, rec):
                continue
            elif cur.get("status") == "checked" and rec.get("status") != "checked":
                out["kept"] += 1
            elif rec.get("status") == "checked" and cur.get("status") != "checked":
                d[uid] = rec
                out["updated"] += 1
            elif cur.get("status") == "checked":
                out["kept"] += 1
                if not _same({k: cur.get(k) for k in ("words", "anvaya", "literal")}, {k: rec.get(k) for k in ("words", "anvaya", "literal")}):
                    out["conflicts"].append(uid)
            elif str(rec.get("at", "")) > str(cur.get("at", "")):
                d[uid] = rec
                out["updated"] += 1
            else:
                out["kept"] += 1
        if out["added"] or out["updated"]:
            _save(work, d)
    return out


def works_read() -> list[str]:
    """The works that have readings on this machine."""
    return sorted(p.stem for p in words_dir().glob("*.json")) if words_dir().exists() else []
