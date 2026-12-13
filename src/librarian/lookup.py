"""Look up a word as printed: from an inflected, sandhi-joined form to Monier-Williams entries, without AI.

1. A checked or drafted word-by-word reading of the verse, if it has one, says what the word is
   (shown first, with whether a person checked it).
2. vidyut's Kosha (MIT, ambuda-org/vidyut; generated from the Pāṇinian grammar) recognises a single
   inflected form: its stem, or for a verb its root.
3. Otherwise the word is split over Monier-Williams' own headwords (compounds, vowel sandhi at the
   joins, stems in -an/-in/-at in their compound forms), fewest and longest pieces first; the last piece
   may carry a case ending.

Everything shown is the dictionary's own entry for a candidate headword: the split is a guess (said so),
never an analysis; the entries are what a reader checks it against. Words that can't be split are
said to be not found, never filled in.
"""

from __future__ import annotations

import re
import sqlite3
from functools import lru_cache
from pathlib import Path

from . import dictionary

MAX_LEN = 60
# Case and verb endings stripped from the last piece to find its stem (SLP1), longest first.
ENDINGS = sorted(["H", "m", "M", "s", "t", "d", "n", "ena", "Aya", "At", "asya", "e", "O", "Ani", "AnAm", "eBya", "eBiH",
                  "Es", "EH", "ezu", "AH", "As", "A", "AyAH", "AyAs", "AyAm", "AyE", "Aye", "AsAm", "ABiH", "Asu", "I", "yAH",
                  "yAs", "yAm", "yE", "iH", "is", "uH", "us", "ayaH", "ayas", "eH", "es", "oH", "os", "Im", "Um", "i", "u",
                  "IH", "Is", "yaH", "ByAm", "BiH", "Byas", "Su", "zu", "aH", "as", "am", "AH", "ataH", "ate", "ati",
                  "anti", "asi", "Ami", "ante", "ete", "Ate", "itum", "tum", "tvA", "ya", "taH", "tas", "vAn", "mAna",
                  "Am", "nAm", "InAm", "UnAm", "inaH", "inA", "ine", "inam", "inI", "inAm", "atA", "ate", "atAm"],
                 key=len, reverse=True)
# A long vowel or diphthong at a join: (end of the left piece, start of the right piece).
FUSED = {"A": [("a", "a"), ("a", "A"), ("A", "a"), ("A", "A")], "I": [("i", "i"), ("i", "I"), ("I", "i")],
         "U": [("u", "u"), ("u", "U"), ("U", "u")], "e": [("a", "i"), ("a", "I"), ("A", "i")],
         "o": [("a", "u"), ("a", "U"), ("A", "u"), ("as", "")], "E": [("a", "e"), ("a", "E")],
         "O": [("a", "o"), ("a", "O")], "y": [("i", ""), ("I", "")], "v": [("u", ""), ("U", "")]}
VOICED = {"d": "t", "g": "k", "q": "w", "b": "p", "j": "c"}      # cid- → cit, vAg- → vAc
# Verb prefixes (upasarga), longest first, for a finite verb vidyut knows only without its prefix.
PREFIXES = sorted(["pra", "parA", "apa", "sam", "anu", "ava", "nis", "nir", "niz", "dus", "dur", "vi", "A", "ni", "aDi",
                   "api", "ati", "su", "ud", "ut", "aBi", "prati", "pari", "upa", "pratyA", "samA", "vyA", "aByA", "upA"],
                  key=len, reverse=True)
SHORT_OK = {"ca", "na", "vA", "hi", "tu", "iti", "api", "eva", "yaTA", "taTA", "tat", "yat", "sa", "sA", "ka"}


def available() -> bool:
    return dictionary.available()


@lru_cache(maxsize=1)
def _heads() -> frozenset[str]:
    db = sqlite3.connect(dictionary.path())
    try:
        # main entries only (level 1, 2, 3 …): those dictionary.lookup shows; sub-entries have no page of their own
        return frozenset(r[0] for r in db.execute("select distinct k1 from e where level not glob '*[^0-9]*'"))
    finally:
        db.close()


def kosha_dir() -> Path:
    return dictionary.path().parent / "vidyut" / "kosha"


@lru_cache(maxsize=1)
def _kosha():
    try:
        from vidyut.kosha import Kosha
    except ImportError:
        return None
    return Kosha(str(kosha_dir())) if kosha_dir().exists() else None


def fetch_kosha(log=print) -> None:
    """vidyut's data (≈77 MB, MIT) beside the dictionary: `librarian dictionary fetch`."""
    from vidyut import download_data

    out = kosha_dir().parent
    out.mkdir(parents=True, exist_ok=True)
    download_data(str(out))
    log(f"vidyut data in {out}")


_DEVA_V = dict(zip("अआइईउऊऋॠऌएऐओऔ", "aAiIuUfFxeEoO"))
_DEVA_M = dict(zip("ािीुूृॄॢेैोौ", "AiIuUfFxeEoO"))
_DEVA_C = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ", "kKgGNcCjJYwWqQRtTdDnpPbBmyrlvSzshL"))


def to_slp1(word: str) -> str:
    """A word as selected, in Devanagari or IAST, to SLP1 letters only."""
    if re.search(r"[ऀ-ॿ]", word):
        out, s = [], word
        for i, ch in enumerate(s):
            nxt = s[i + 1] if i + 1 < len(s) else ""
            if ch in _DEVA_C:
                out.append(_DEVA_C[ch] + ("" if nxt in _DEVA_M or nxt == "्" else "a"))
            elif ch in _DEVA_M:
                out.append(_DEVA_M[ch])
            elif ch in _DEVA_V:
                out.append(_DEVA_V[ch])
            elif ch == "ं":
                out.append("M")
            elif ch == "ः":
                out.append("H")
            elif ch == "ऽ":
                out.append("'")
        s = "".join(out)
    else:
        s = dictionary.to_slp1(word)
    s = s.replace("'", "a")                                   # avagraha: an elided a
    return re.sub(r"[^a-zA-Z]", "", s)[:MAX_LEN]


def _stem_ok(p: str) -> str | None:
    """The headword a compound member stands for: itself, or the -an/-in stem it comes from (brahma-, yogi-)."""
    H = _heads()
    if p in H:
        return p
    if p and p[-1] in VOICED and p[:-1] + VOICED[p[-1]] in H:
        return p[:-1] + VOICED[p[-1]]
    if len(p) > 2 and p.endswith("a") and p + "n" in H:
        return p + "n"
    if len(p) > 2 and p.endswith("i") and p[:-1] + "in" in H:
        return p[:-1] + "in"
    return None


def _finals(p: str) -> list[str]:
    """The word's last letters as they are before sandhi: -o for -aḥ, -r/-ś/-s/-ṣ for -ḥ, -ṃ for -m."""
    out = [p]
    if p.endswith("o"):
        out.append(p[:-1] + "aH")
    if p[-1:] in ("r", "S", "s", "z"):
        out.append(p[:-1] + "H")
    if p.endswith("M"):
        out.append(p[:-1] + "m")
    for q in list(out):                                     # an indeclinable in -as (tattvatas, punar → punas)
        if q.endswith("H"):
            out.insert(1, q[:-1] + "s")
    return out


def _kosha_stems(p: str) -> tuple[list[str], list[str]]:
    """vidyut Kosha: the MW headwords for a form's stem, and verb roots (for a finite verb)."""
    k = _kosha()
    stems, roots = [], []
    if k is None:
        return stems, roots
    for f in _finals(p):
        for e in k.get(f)[:6]:
            t = str(e)
            if "Tinanta" in t:
                roots += re.findall(r"clean_text='([^']+)'", t)[:1]
            else:
                for st in re.findall(r"pratipadika=Pratipadika\(text='([^']+)'", t)[:1]:
                    stems += [x for x in (st, st[:-1] + "a" if st.endswith("A") else None, st[:-1] if st.endswith("I") else None)
                              if x and x in _heads()][:1]
    return list(dict.fromkeys(stems)), list(dict.fromkeys(roots))


def _last(p: str) -> list[tuple[str, int]]:
    """Stems for the final piece (which carries the case ending), best first, each with how sure:
    0 the grammar or the dictionary knows the form as it is, 1 found by taking an ending off."""
    out: dict[str, int] = {}
    for f in _finals(p):
        st = _stem_ok(f)
        if st:
            out.setdefault(st, 0)
    for e in sorted(ENDINGS, key=len):                      # the shortest ending first: -am → -a, not -in
        for f in _finals(p):
            if f.endswith(e) and len(f) - len(e) >= 2:
                b = f[: -len(e)]
                for cand in (b, b + "a", b + "A", b + "i", b + "u", b + "an", b + "in", b + "at", b + "as"):
                    st = _stem_ok(cand)
                    if st:
                        out.setdefault(st, 1)
    for st in _kosha_stems(p)[0]:                           # irregular forms (asau → adas) the grammar knows
        out.setdefault(st, 1)
    return sorted(out.items(), key=lambda kv: kv[1])        # stable: in the order found


def _cost(printed: str, quality: int = 0, carry: str = "") -> float:
    """One piece: 1, more for a scrap of one or two letters, for an ending taken off, for a long-vowel start."""
    c = 1.0
    if len(printed) <= 2 and printed not in SHORT_OK:
        c += 0.7
    return c + 0.6 * quality + (0.05 if carry in ("A", "I", "U") else 0)


def split(s: str, k: int = 2) -> list[list[tuple[str, str]]]:
    """Up to k ways to read the word as members over MW headwords, best first: [(as printed, headword)].
    Fewest pieces (scraps and stripped endings cost more), then the longest."""
    n = len(s)

    @lru_cache(maxsize=None)
    def best(i: int, carry: str) -> tuple:
        """Up to k (cost, -sum of squares, pieces) covering s[i:], the next piece starting with `carry`."""
        found = []
        for j in range(n, i, -1):
            if j - i < 2:                                   # no one-letter scraps as printed
                continue
            printed = s[i:j]
            seg = carry + printed
            if j == n:
                for st, q in _last(seg)[:1]:
                    found.append((_cost(printed, q, carry), -len(seg) ** 2, ((printed, st),)))
                continue
            st = _stem_ok(seg)
            if st:
                for c, sq, rest in best(j, ""):
                    found.append((c + _cost(printed, 0, carry), sq - len(seg) ** 2, ((printed, st),) + rest))
            ch = s[j - 1] if j - 1 > i + 1 else ""
            for left_end, right_start in FUSED.get(ch, []):          # s[j-1] is the fused vowel of a join
                left = carry + s[i:j - 1] + left_end
                st = _stem_ok(left)
                if st:
                    for c, sq, rest in best(j, right_start if ch not in "yv" else ""):
                        found.append((c + _cost(printed, 0, carry), sq - len(left) ** 2, ((printed, st),) + rest))
        out, seen = [], set()
        for f in sorted(found):
            key = tuple(h for _, h in f[2])
            if key not in seen:
                seen.add(key)
                out.append(f)
            if len(out) == k:
                break
        return tuple(out)

    got = best(0, "")
    # a second reading only when it is nearly as good as the first
    return [[(dictionary.to_iast(a), dictionary.to_iast(b)) for a, b in r[2]] for r in got if r[0] <= got[0][0] + 1.0]


def _root_parts(printed: str, r: str) -> list[dict]:
    """A root as vidyut gives it, which may carry its prefix (prakAS): [prefix?, √root] as MW has them."""
    if dictionary.root(dictionary.to_iast(r)):
        return [{"part": dictionary.to_iast(printed), "head": dictionary.to_iast(r), "verb": True}]
    for pre in PREFIXES:
        if r.startswith(pre) and dictionary.root(dictionary.to_iast(r[len(pre):])):
            return [{"part": dictionary.to_iast(pre), "head": dictionary.to_iast(pre), "prefix": True},
                    {"part": dictionary.to_iast(printed[len(pre):] if printed.startswith(pre) else printed),
                     "head": dictionary.to_iast(r[len(pre):]), "verb": True}]
    return []


def _verb(s: str) -> list[dict]:
    """A finite verb vidyut knows, as it is or after a prefix: [prefix?, √root]."""
    stems, roots = _kosha_stems(s)
    for r in roots:
        got = _root_parts(s, r)
        if got:
            return got
    for pre in PREFIXES:
        if s.startswith(pre) and len(s) - len(pre) >= 3:
            for r in _kosha_stems(s[len(pre):])[1]:
                got = _root_parts(s[len(pre):], r)
                if got:
                    return [{"part": dictionary.to_iast(pre), "head": dictionary.to_iast(pre), "prefix": True}] + got[-1:]
    return []


def analyse(word: str) -> dict:
    """Up to two ways to read a word as printed, each a list of parts {part, head, entries, verb?}, best first."""
    s = to_slp1(word)
    if not s:
        return {"word": word, "readings": [], "parts": [], "how": "empty"}
    readings: list[dict] = []
    v = _verb(s)                                            # a finite verb the grammar knows
    if v:
        readings.append({"how": "verb", "parts": v})
    stems = [st for st, q in _last(s) if q == 0]            # the whole word is a dictionary form
    if stems:
        readings.append({"how": "form", "parts": [{"part": dictionary.to_iast(s), "head": dictionary.to_iast(stems[0])}]})
    for sp in split(s):
        if len(readings) >= 2:
            break
        heads = [b for _, b in sp]
        if any([p["head"] for p in r["parts"]] == heads for r in readings):
            continue
        readings.append({"how": "whole" if len(sp) == 1 else "split", "parts": [{"part": a, "head": b} for a, b in sp]})
    for r in readings:
        for p in r["parts"]:
            p["entries"] = dictionary.root(p["head"]) if p.get("verb") else dictionary.lookup(p["head"], limit=2, senses=3)
            p["entries"] = [e for e in p["entries"] if e] if not p.get("prefix") else p["entries"][:1]
    first = readings[0] if readings else {"how": "not found", "parts": []}
    return {"word": word, "slp1": s, "how": first["how"], "parts": first["parts"], "readings": readings,
            "credit": dictionary.CREDIT, "licence": dictionary.LICENCE_URL}
