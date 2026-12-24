"""Look up a word as printed: from an inflected, sandhi-joined form to Monier-Williams entries, without AI.

1. A checked or drafted word-by-word reading of the verse, if it has one, says what the word is
   (shown first, with whether a person checked it).
2. vidyut's Kosha (MIT, ambuda-org/vidyut; every form the Pāṇinian grammar generates) recognises an
   inflected form exactly: its stem and grammar (genitive singular masculine), or for a verb its root,
   prefixes, tense, person and number. Pronouns come from a table.
3. Otherwise the word is split over Monier-Williams' own main headwords: compounds, vowel sandhi at the
   joins undone, stems in their compound forms (brahma- ← brahman, cid- ← cit, antaḥ- ← antar), particles
   (api, eva, ca …) and the negative a-/an-; the last piece's case ending is taken off by stem class.
   Fewest pieces first; between candidates, the headword with the larger dictionary entry (a reader's
   choice too: ātman over ātmanā). A second reading is shown when nearly as good.

Everything shown is the dictionary's own entry for a candidate headword: the split is a guess (said so),
the grammar is vidyut's; the entries are what a reader checks it against. A word that can't be reduced
is said to be not found, never filled in. Measured against the Vijñānabhairava's word-by-word readings
(docs/librarian.md, "Look up a word").
"""

from __future__ import annotations

import math
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

from . import dictionary

MAX_LEN = 60

# Case endings (SLP1) and what to add to what is left to make the stem, by stem class.
ENDINGS: list[tuple[str, tuple[str, ...]]] = [
    # a-stems (m., n.)
    ("H", ("", "s")), ("m", ("",)), ("ena", ("a",)), ("Aya", ("a",)), ("At", ("a",)), ("asya", ("a",)),
    ("e", ("a", "", "A")), ("O", ("a", "i", "u", "")), ("AH", ("a", "A", "")), ("An", ("a", "at")),
    ("EH", ("a",)), ("eByaH", ("a",)), ("AnAm", ("a", "A", "an")), ("ezu", ("a",)), ("Ani", ("a", "an")),
    ("AByAm", ("a", "A")),
    # ā-stems (f.)
    ("A", ("", "an", "as", "f")), ("ayA", ("A",)), ("AyE", ("A",)), ("AyAH", ("A",)), ("AyAm", ("A",)),
    ("Am", ("A", "")), ("ABiH", ("A",)), ("Asu", ("A",)), ("AsAm", ("A",)),
    # i-, ī-stems
    ("iH", ("i",)), ("im", ("i",)), ("inA", ("i", "in")), ("aye", ("i",)), ("eH", ("i",)), ("ayaH", ("i",)),
    ("In", ("i",)), ("iBiH", ("i", "in")), ("InAm", ("i", "I")), ("izu", ("i",)), ("yA", ("i", "I")),
    ("yE", ("i", "I")), ("yAH", ("i", "I")), ("yAm", ("i", "I")), ("I", ("I", "in", "i")), ("Im", ("I",)),
    # u-stems
    ("uH", ("u", "f")), ("um", ("u",)), ("unA", ("u",)), ("ave", ("u",)), ("oH", ("u",)), ("avaH", ("u",)),
    ("Un", ("u",)), ("UnAm", ("u",)), ("uzu", ("u",)),
    # an-, in-, as-, at-, ṛ-stems and other consonant stems
    ("anA", ("an",)), ("ane", ("an",)), ("anaH", ("an",)), ("ani", ("an",)), ("AnaH", ("an",)), ("Anam", ("an",)),
    ("aBiH", ("an", "as")), ("inam", ("in",)), ("inaH", ("in",)), ("ine", ("in",)), ("ini", ("in",)),
    ("inAm", ("in",)), ("asA", ("as",)), ("ase", ("as",)), ("asaH", ("as",)), ("asi", ("as",)), ("AMsi", ("as",)),
    ("oBiH", ("as",)), ("atA", ("at",)), ("ate", ("at",)), ("ataH", ("at",)), ("ati", ("at",)), ("antam", ("at",)),
    ("antaH", ("at",)), ("adBiH", ("at",)), ("AraH", ("f",)), ("Aram", ("f",)), ("aH", ("", "as")), ("am", ("",)),
    ("i", ("",)), ("BiH", ("",)), ("su", ("",)),
]
# A long vowel or diphthong at a join: (end of the left piece, start of the right piece).
FUSED = {"A": [("a", "a"), ("a", "A"), ("A", "a"), ("A", "A")], "I": [("i", "i"), ("i", "I"), ("I", "i")],
         "U": [("u", "u"), ("u", "U"), ("U", "u")], "e": [("a", "i"), ("a", "I"), ("A", "i")],
         "o": [("a", "u"), ("a", "U"), ("A", "u"), ("as", "")], "E": [("a", "e"), ("a", "E")],
         "O": [("a", "o"), ("a", "O")], "y": [("i", ""), ("I", "")], "v": [("u", ""), ("U", "")]}
VOICED = {"d": ("t",), "g": ("k", "c", "j", "S"), "q": ("w",), "b": ("p",), "j": ("c",), "k": ("S", "c", "j")}
# Verb prefixes (upasarga), longest first.
PREFIXES = sorted(["pra", "parA", "apa", "sam", "anu", "ava", "nis", "nir", "niz", "dus", "dur", "vi", "A", "ni", "aDi",
                   "api", "ati", "su", "ud", "ut", "aBi", "prati", "pari", "upa", "pratyA", "samA", "vyA", "aByA", "upA",
                   "vyapa", "vyava", "samud", "aDyA", "anvA", "paryA"], key=len, reverse=True)
SHORT_OK = {"ca", "na", "vA", "hi", "tu", "iti", "api", "eva", "iva", "yaTA", "taTA", "tat", "yat", "sa", "sA", "ka", "a"}
# Suffixes that end a word as a member of their own (śakrajāla-vat "like Indra's net", nāda-maya "made of
# sound"): small dictionary entries, but a natural last piece, so their size doesn't count against them.
SUFFIXES = {"vat", "mat", "maya", "tva", "tA", "tara", "tama"}
PARTICLES = {"api", "eva", "ca", "vA", "iti", "iva", "hi", "tu", "adas", "svid", "cit", "cana"}
# Pronoun forms (SLP1) → MW headword: a closed set, given exactly.
PRONOUNS: dict[str, list[str]] = {}
for _head, _forms in {
    "mad": "aham mAm mA mayA mahyam mat mama me", "asmad": "vayam asmAn asmABiH asmaByam asmat asmAkam asmAsu naH nO",
    "tvad": "tvam tvAm tvA tvayA tuByam tvat tava te", "yuzmad": "yUyam yuzmAn yuzmABiH yuzmaByam yuzmAkam yuzmAsu vaH vAm",
    "tad": "saH sa sA tat tad tam tAm tena tayA tasmE tasyE tasmAt tasyAH tasya tasmin tasyAm tO tE te tAH tAn tAni tEH "
           "tABiH teByaH tAByaH tezAm tAsAm tezu tAsu",
    "etad": "ezaH eza ezA etA etat etad etam etAm etena etayA etasmE etasmAt etasya etasyAH etasmin etasyAm ete etAH etAn "
            "etAni etO etE etezAm etAsAm",
    "idam": "ayam iyam idam imam imAm anena anayA asmE asyE asmAt asyAH asya asmin asyAm ime imAH imAn imAni eBiH "
            "ABiH ezAm AsAm ezu Asu",
    "adas": "asO amum amUm amunA amuzmE amuzmAt amuzya amuzmin amI amUH amUn amUni",
    "yad": "yaH yA yat yad yam yAm yena yayA yasmE yasyE yasmAt yasyAH yasya yasmin yasyAm ye yAH yAn yAni yEH yezAm "
           "yAsAm yezu",
    "kim": "kaH kA kim kam kAm kena kayA kasmE kasmAt kasya kasyAH kasmin ke kAH kAn kAni kezAm",
}.items():
    for _f in _forms.split():
        PRONOUNS.setdefault(_f, []).append(_head)
# Pronouns that sandhi joins to the word before (na cāsau, aśakyāsau): the rest only as words of their own.
JOINED_PRONOUNS = {"asO", "ezaH", "ezA"}

# vidyut's grammar names (SLP1) in English.
VIBHAKTI = {"praTamA": "nominative", "dvitIyA": "accusative", "tftIyA": "instrumental", "caturTI": "dative",
            "paYcamI": "ablative", "zazWI": "genitive", "saptamI": "locative", "samboDana": "vocative",
            "samboDanam": "vocative"}
LINGA = {"puM": "masculine", "strI": "feminine", "napuMsaka": "neuter"}
VACANA = {"eka": "singular", "dvi": "dual", "bahu": "plural"}
PURUSHA = {"praTama": "3rd person", "maDyama": "2nd person", "uttama": "1st person"}
PRAYOGA = {"kartari": "", "karmaRi": "passive", "BAve": "impersonal"}
# Middle (ātmanepada) personal endings: vidyut gives the voice (kartari) but not the pada, the ending does.
MIDDLE = ("ante", "ate", "te", "se", "mahe", "vahe", "mahi", "vahi", "Dve", "Dvam", "sva", "TAH", "Ita", "Iran",
          "AtAm", "ATAm", "ete", "eTe", "Ate", "ATe", "tAm")
LAKARA = {"la~w": "present", "li~w": "perfect", "lu~w": "periphrastic future", "lf~w": "future", "le~w": "subjunctive",
          "lo~w": "imperative", "la~N": "imperfect", "vidhi-li~N": "optative", "viDili~N": "optative", "li~N": "optative",
          "ASIr-li~N": "benedictive", "ASIrli~N": "benedictive", "lu~N": "aorist", "lf~N": "conditional"}
KRT = {"tumu~n": "infinitive", "ktvA": "gerund (-tvā)", "lyap": "gerund (-ya)", "kta": "past passive participle",
       "ktavatu~": "past active participle", "Satf~": "present participle", "SAnac": "present participle (middle)",
       "anIyar": "gerundive", "tavyat": "gerundive", "tavya": "gerundive", "yat": "gerundive", "Ryat": "gerundive",
       "kyap": "gerundive"}
VERBAL = {"tumu~n", "ktvA", "lyap"}                   # forms with no stem of their own: shown as the verb


def available() -> bool:
    return dictionary.available()


@lru_cache(maxsize=1)
def _mw() -> tuple[frozenset[str], dict[str, int]]:
    """MW's main headwords (level 1, 2, 3 …: those dictionary.lookup shows) and each headword's size."""
    db = sqlite3.connect(dictionary.path())
    try:
        heads = frozenset(r[0] for r in db.execute("select distinct k1 from e where level not glob '*[^0-9]*'"))
        size = dict(db.execute("select k1, count(*) from e group by k1").fetchall())
        return heads, size
    finally:
        db.close()


def _heads() -> frozenset[str]:
    return _mw()[0]


_heads.cache_clear = _mw.cache_clear                  # type: ignore[attr-defined]


def _rich(k1: str) -> float:
    """0..1: how large the headword's entry is (1 record → 0, 1000 → 1)."""
    return min(math.log10(_mw()[1].get(k1, 1)), 3) / 3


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
    """The headword a compound member stands for: itself, or the stem its compound form comes from
    (brahma- ← brahman, yogi- ← yogin, cid- ← cit, dik- ← diś, antaḥ- ← antar, mano- by FUSED)."""
    H, size = _mw()
    if p.endswith("H"):                                      # antaH-, punaH-: the stem has r or s
        for q in (p[:-1] + "r", p[:-1] + "s"):
            if q in H:
                return q
    if p in H and size.get(p, 1) > 2:
        return p
    for alt in VOICED.get(p[-1:], ()):                      # dik- ← diś (the one-line headword dik yields)
        if p[:-1] + alt in H:
            return p[:-1] + alt
    if p in H:
        return p
    if len(p) > 2 and p.endswith("a") and p + "n" in H:
        return p + "n"
    if len(p) > 2 and p.endswith("i") and p[:-1] + "in" in H:
        return p[:-1] + "in"
    return None


def _finals(p: str) -> list[str]:
    """The word's last letters as they are before sandhi: -o for -aḥ, -r/-ś/-s/-ṣ for -ḥ, -ṃ for -m,
    -y/-v before a vowel for -ī/-i/-u, -āv for -au."""
    out = [p]
    if p.endswith("o"):
        out.append(p[:-1] + "aH")
    if p[-1:] in ("r", "S", "s", "z"):
        out.append(p[:-1] + "H")
    if p.endswith("M"):
        out.append(p[:-1] + "m")
    if p.endswith("A"):                                     # -āḥ before a voiced sound (bhuñjīthā mā)
        out.append(p + "H")
    if p.endswith("Av"):
        out.append(p[:-2] + "O")
    elif p.endswith("v"):
        out += [p[:-1] + "u", p[:-1] + "U"]
    if p.endswith("Ay"):
        out.append(p[:-2] + "E")
    elif p.endswith("y"):
        out += [p[:-1] + "I", p[:-1] + "i"]
    for q in list(out):                                     # an indeclinable in -as (tattvatas, punar → punas)
        if q.endswith("H"):
            out.insert(1, q[:-1] + "s")
    return out


def _gram(e, form: str = "") -> str:
    """vidyut's analysis of one form (as printed: `form`), in English."""
    def g(table, v):
        return table.get(str(v), str(v)) if v is not None else ""
    if hasattr(e, "lakara") and hasattr(e, "dhatu_entry"):                       # a finite verb
        d = e.dhatu_entry.dhatu
        san = " ".join({"Ric": "causative", "san": "desiderative", "yaN": "intensive"}.get(str(x), str(x)) for x in (d.sanadi or []))
        voice = g(PRAYOGA, e.prayoga) or ("middle" if form.endswith(MIDDLE + ("e",)) else "active")  # no active ending ends in -e
        return " ".join(x for x in (g(LAKARA, e.lakara), san, voice, g(PURUSHA, e.purusha), g(VACANA, e.vacana)) if x)
    pe = e.pratipadika_entry
    krt = KRT.get(str(pe.krt), "") if hasattr(pe, "krt") else ""
    if str(getattr(pe, "krt", "")) in VERBAL:
        return krt
    case = " ".join(x for x in (g(VIBHAKTI, e.vibhakti), g(VACANA, e.vacana), g(LINGA, e.linga)) if x)
    return (case + (f" ({krt})" if krt else "")).strip() or ("indeclinable" if e.is_avyaya else "")


def _root_of(de) -> tuple[list[str], str]:
    """A vidyut verb (DhatuEntry): its prefixes and the root without them, as MW has it."""
    pres = [str(x) for x in (de.dhatu.prefixes or [])]
    c = de.clean_text
    for p in pres:                                          # take each prefix off, as sandhi joined it
        for form in (p, p[:-1] + "y", p[:-1] + "v", p[:-1], p.replace("s", "z"), p.replace("s", "r"), p.replace("d", "t")):
            if form and c.startswith(form) and len(c) > len(form):
                c = c[len(form):]
                break
    if not dictionary.root(dictionary.to_iast(c)) and c.endswith("i") and dictionary.root(dictionary.to_iast(c[:-1])):
        c = c[:-1]                                          # kaTi (class 10, as the Dhātupāṭha cites it) → kaT
    if not dictionary.root(dictionary.to_iast(c)):
        for k in range(1, len(c) - 1):                      # the longest ending that is an MW root
            if dictionary.root(dictionary.to_iast(c[k:])):
                c = c[k:]
                break
    return pres, c


def _kosha_forms(p: str) -> list[dict]:
    """What vidyut's grammar says the form is: [{"stem"|"root", "prefixes", "verb_head", "grammar"}] (MW heads)."""
    k = _kosha()
    if k is None:
        return []
    out: dict[tuple, dict] = {}
    for f in _finals(p):
        for e in k.get(f):
            if hasattr(e, "lakara") and hasattr(e, "dhatu_entry"):
                pres, root = _root_of(e.dhatu_entry)
                rec = out.setdefault(("root", root, tuple(pres)),
                                     {"root": root, "prefixes": pres, "verb_head": e.dhatu_entry.clean_text, "grammar": []})
            elif hasattr(e, "pratipadika_entry"):
                pe = e.pratipadika_entry
                if hasattr(pe, "krt"):
                    if str(pe.krt) not in KRT:                 # root nouns (kvip …): too loose to show
                        continue
                    pres, root = _root_of(pe.dhatu_entry)
                    kind = "root" if str(pe.krt) in VERBAL else "participle"
                    rec = out.setdefault((kind, root, tuple(pres)),
                                         {kind: root, "root": root, "prefixes": pres, "verb_head": pe.dhatu_entry.clean_text,
                                          "grammar": []})
                else:
                    st = pe.pratipadika.text
                    st = next((x for x in (st, st[:-1] + "a" if st.endswith("A") else "", st[:-1] if st.endswith("I") else "")
                               if x and x in _heads()), None)
                    if not st:
                        continue
                    rec = out.setdefault(("stem", st), {"stem": st, "grammar": []})
            else:
                continue
            gr = _gram(e, p)
            if gr and gr not in rec["grammar"]:
                rec["grammar"].append(gr)
    return list(out.values())


def _last(p: str, whole: bool = True) -> list[tuple[str, float]]:
    """Stems for the final piece (which carries the case ending), best first, each with a cost:
    0 the dictionary has the form as printed, 0.3 the grammar recognises it, 1 an ending taken off;
    less for a headword with a larger entry; a pronoun's table form costs least."""
    cand: dict[str, float] = {}
    H = _heads()

    def add(st: str, q: float) -> None:
        c = q - 0.6 * _rich(st)
        if st not in cand or c < cand[st]:
            cand[st] = c

    for f in _finals(p):
        if whole or f in JOINED_PRONOUNS:
            for h in PRONOUNS.get(f, []):
                add(h, -0.5)
        st = _stem_ok(f)
        if st:
            add(st, 0.0 if _mw()[1].get(st, 1) > 2 else 0.6)  # a one-line headword (sārāt) yields to a real stem
    for r in _kosha_forms(p):
        if "stem" in r:                                     # a one-line headword (prakāśatā) counts for less,
            q = 0.3 if _mw()[1].get(r["stem"], 1) > 2 else 0.6
            if r["grammar"] and all("dual" in g for g in r["grammar"]):
                q += 0.3                                    # and a form that can only be a dual is rare
            add(r["stem"], q)
    for e, adds in ENDINGS:
        for f in _finals(p):
            if f.endswith(e) and len(f) - len(e) >= 2:
                b = f[: -len(e)]
                for a in adds:
                    if b + a in H:
                        add(b + a, 1.0)
    return sorted(cand.items(), key=lambda kv: kv[1])


def _cost(printed: str, head: str, carry: str = "") -> float:
    """One piece inside a word: 1; more for a scrap of one or two letters or a long-vowel start; less for a
    headword with a large entry."""
    c = 1.0 - 0.3 * _rich(head)
    if len(printed) <= 2 and printed not in SHORT_OK and head not in SHORT_OK:
        c += 0.7
    return c + (0.05 if carry in ("A", "I", "U") else 0)


def split(s: str, k: int = 2) -> list[list[tuple[str, str]]]:
    """Up to k ways to read the word as members over MW headwords, best first: [(as printed, headword)]."""
    n = len(s)

    def join(printed: str, st: str, rest: tuple, c: float) -> float:
        # a particle split off a word (adyāpi = adya + api, caiva = ca + eva) is cheaper than no split
        if len(rest) == 1 and rest[0][1] in PARTICLES and (len(printed) >= 3 or st in SHORT_OK):
            c -= 1.05
        return c

    @lru_cache(maxsize=None)
    def best(i: int, carry: str) -> tuple:
        found = []
        for j in range(n, i, -1):
            printed = s[i:j]
            seg = carry + printed
            if j == n:
                if len(printed) >= 2 or carry:
                    for st, q in _last(seg, whole=i == 0)[:1]:    # q already counts the entry's size
                        if i >= 3:                                 # a suffix after a stem of its own
                            sfx = [c for c, _ in _last(seg, whole=False) if c in SUFFIXES]
                            if sfx:
                                st, q = sfx[0], -0.3
                        c = 1.0 + q + (0.7 if len(printed) <= 2 and printed not in SHORT_OK and st not in SHORT_OK else 0)
                        found.append((c + (0.05 if carry in ("A", "I", "U") else 0), -len(seg) ** 2, ((printed, st),)))
                continue
            if len(printed) < 2 and not (i == 0 and printed == "a"):
                continue
            st = "a" if (i == 0 and printed == "a" and s[1:2] not in "aAiIuUeEoO") else _stem_ok(seg)
            if i == 0 and seg in PRONOUNS and len(seg) >= 3:     # kasya svid, yasya + …: the pronoun's headword
                st = PRONOUNS[seg][0]
            if not st and seg[-1:] in ("I", "U") and s[j:].startswith(CVI_NEXT):
                st = _cvi(seg)                              # antarmukhI-BAva: becoming antarmuKa (Pāṇ. 5.4.50)
            if st:
                extra = 0.3 if (st == "a" and i == 0 and printed == "a") else 0.0     # the negative a-
                for c, sq, rest in best(j, ""):
                    found.append((join(printed, st, rest, c + _cost(printed, st, carry) + extra), sq - len(seg) ** 2,
                                  ((printed, st),) + rest))
            ch = s[j - 1] if j - 1 >= i + 1 else ""
            for left_end, right_start in FUSED.get(ch, []):          # s[j-1] is the fused vowel of a join
                left = carry + s[i:j - 1] + left_end
                st = _stem_ok(left)
                if st:
                    for c, sq, rest in best(j, right_start if ch not in "yv" else ""):
                        found.append((join(printed, st, rest, c + _cost(printed, st, carry)), sq - len(left) ** 2,
                                      ((printed, st),) + rest))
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
    return [(r[0], [(dictionary.to_iast(a), dictionary.to_iast(b)) for a, b in r[2]]) for r in got if r[0] <= got[0][0] + 1.0]


GENDER = {"m": "masculine", "f": "feminine", "n": "neuter"}


def _classes(label: str) -> set[str]:
    """A dictionary's word class as a set: 'ind.' → {ind}; 'mfn.' or Apte's 'a.' (an adjective) → every gender;
    'm. n.' → {m, n}."""
    out: set[str] = set()
    for t in re.findall(r"\b(ind|mfn|mf|a|m|f|n)\.", label):
        out |= {"ind"} if t == "ind" else {"m", "f", "n", "adj"} if t in ("mfn", "mf", "a") else {t}
    return out


def _mw_classes(e: dict) -> set[str]:
    h = e.get("html", "")
    after = re.sub(r"<[^>]+>", "", h.split("—", 1)[1]) if "—" in h else ""
    after = re.sub(r"\([^)]*\)", "", after).strip()
    m = re.match(r"((?:(?:ind|mfn|mf|m|f|n)\.\s*)+)", after)
    return _classes(m.group(1)) if m else set()


# cvi (Pāṇini 5.4.50): before a form of √bhū, √kṛ or √as a stem's final a/i becomes ī, u becomes ū, "becoming
# what it was not": antarmuKa → antarmuKI-BAva "turning inward", ekI-kf "make one". Only before these.
CVI_NEXT = ("BU", "BA", "Bav", "Bv", "kf", "kar", "kAr", "kur", "kriy", "kftv", "syAt", "asti")


def _cvi(seg: str) -> str | None:
    """The stem behind a cvi form: antarmuKI → antarmuKa (also -i stems, and -U → -u)."""
    H = _heads()
    base = seg[:-1]
    for cand in ((base + "a", base + "i", base + "an") if seg.endswith("I") else (base + "u",)):
        if cand in H:
            return cand
    return None


CASES = ("nominative", "accusative", "instrumental", "dative", "ablative", "genitive", "locative", "vocative")


def _gram_order(g: str) -> tuple:
    """The commoner analyses first: singular, plural, dual; within a number, the cases in their usual
    order, the vocative last (an address is rarer in a text than a subject)."""
    num = 2 if "dual" in g else 1 if "plural" in g else 0
    case = next((i for i, c in enumerate(CASES) if c in g), len(CASES))
    return num, case


def _clash(st: str, grammar: list[str]) -> float:
    """0.6 when every gender the grammar allows the form is one the dictionary never gives the headword (kuru:
    the grammar can make it only neuter, MW's kuru is m., the Kurus): that reading is then unlikely."""
    genders = {k for k, v in GENDER.items() if any(v in x for x in grammar)}
    if not genders:
        return 0.0
    cls = set().union(*(_mw_classes(e) for e in dictionary.lookup(dictionary.to_iast(st), limit=4, senses=0)))
    return 0.6 if cls - {"ind"} and not genders & cls else 0.0


def _fit_entries(p: dict, readings_parts: list[dict]) -> None:
    """Show first the dictionary entries whose word class fits the form, and only those from Apte (eva printed
    as is is the particle, ind., not Apte's Vedic adjective 'going'; ca is 'and', not Apte's 'seedless').
    The others go to p["apte_other"] / after MW's fitting ones, for the reader to see they exist."""
    from . import apte

    head = to_slp1(p["head"])
    printed = to_slp1(p.get("part") or p["head"])
    uninflected = printed == head or head in _finals(printed)
    mw_cls = [_mw_classes(e) for e in p.get("entries", [])]
    has_ind = any("ind" in c for c in mw_cls) or any("ind" in _classes(e.get("class", "")) for e in p.get("apte", []))
    only_ind = bool(mw_cls) and all(c <= {"ind"} for c in mw_cls) and any(mw_cls)
    alone = len([x for x in readings_parts if not x.get("prefix")]) == 1
    if has_ind and (only_ind or head in PARTICLES or (alone and uninflected)):
        others = [g for g in p.get("grammar", []) if g != "indeclinable"]
        p["grammar"], p["also"] = ["indeclinable"], ([] if only_ind else others[:3])
    gr = p.get("grammar") or []
    want = {"ind"} if gr[:1] == ["indeclinable"] else {k for k, v in GENDER.items() if any(v in g for g in gr)}
    ap = p.get("apte", [])
    if not want:
        p["apte"], p["apte_other"] = ap[:1], ap[1:]
        return
    fits = lambda cls: bool(cls & want)
    p["entries"] = sorted(p.get("entries", []), key=lambda e: not fits(_mw_classes(e)))
    good = [e for e in ap if fits(_classes(e.get("class", "")))]
    if not good and head.endswith("A") and want <= {"f", "m", "n"}:   # a feminine: Apte gives it under the a-stem
        good = [e for e in apte.lookup(head[:-1] + "a", limit=3) if fits(_classes(e.get("class", "")))]
    p["apte"], p["apte_other"] = good[:2], [e for e in ap if e not in good]


def _by_gender(grammar: list[str], entries: list[dict]) -> list[str]:
    """Keep the analyses whose gender MW gives the headword (jñāna n.: not 'masculine')."""
    allowed: set[str] = set()
    for e in entries:
        h = e.get("html", "")
        after = re.sub(r"<[^>]+>", "", h.split("—", 1)[1]) if "—" in h else ""
        after = re.sub(r"\([^)]*\)", "", after).strip()        # "(for 2. See col. 2) f." → "f."; "mf(ā)n." → "mfn."
        m = re.match(r"([mfn]+)\.", after)
        if m:
            allowed |= {GENDER[c] for c in m.group(1)}
    if not allowed:
        return grammar
    keep = [g for g in grammar if not any(x in g for x in GENDER.values()) or any(x in g for x in allowed)]
    return keep or grammar


def _verb_parts(word_iast: str, r: dict) -> list[dict]:
    """A verb vidyut recognises: its prefixes, then the root, with MW's entry for the prefixed verb when it
    has one (vyapadiś), else the root's."""
    parts = [{"part": dictionary.to_iast(p), "head": dictionary.to_iast(p), "prefix": True} for p in r["prefixes"]]
    parts.append({"part": word_iast, "head": dictionary.to_iast(r["root"]), "verb": True, "grammar": r["grammar"],
                  "with_prefixes": dictionary.to_iast(r["verb_head"]) if r["prefixes"] else None})
    return parts


def _split_root(lemma_slp1: str) -> tuple[list[str], str]:
    """A verb's lemma as the model gives it (vijYA, ātmasAtkf, kaTay) → its prefixes and a root MW has."""
    from . import dictionary as d

    if d.root(d.to_iast(lemma_slp1)):
        return [], lemma_slp1
    for pre in PREFIXES:
        rest = lemma_slp1[len(pre):]
        if lemma_slp1.startswith(pre) and rest and d.root(d.to_iast(rest)):
            return [pre], rest
    if lemma_slp1.endswith("ay") and d.root(d.to_iast(lemma_slp1[:-2])):      # causative / class 10 stem
        return [], lemma_slp1[:-2]
    return [], lemma_slp1


_PRONOUN_HEADS = {h for hs in PRONOUNS.values() for h in hs}


def _model_head(s: str, lemma: str, tag: str) -> str:
    """The dictionary headword for one of the model's tokens: a compound member as printed (its stem), else
    the printed form's own headword when MW has it (a participle such as śruta keeps its entry), else the
    model's lemma when MW has it, else the rule-based reading of the token."""
    from . import segmenter

    lem = to_slp1(lemma)
    if tag.startswith("C") or "Cpd" in segmenter.features(tag).get("Case", ""):
        st = _stem_ok(s)
        if st:
            return st
    c = _last(s, whole=lem in _PRONOUN_HEADS)          # the pronoun table only where the model says pronoun
    if c and segmenter.features(tag).get("VerbForm") in ("Part", "Gdv"):
        return c[0][0]                                 # a participle keeps its own entry (vijñeya, unmukta)
    if c and (c[0][0] == lem or c[0][1] <= 0.3 or not _stem_ok(lem)):
        return c[0][0]
    return _stem_ok(lem) or (c[0][0] if c else lem)


def _model_reading(group: list[tuple[str, str, str]]) -> dict:
    """ByT5-Sanskrit's reading of one printed word, in its sentence, as parts with dictionary headwords."""
    from . import segmenter

    parts: list[dict] = []
    for surf, lemma, tag in group:
        s, lem = to_slp1(surf), to_slp1(lemma)
        gr = segmenter.english(tag)
        if segmenter.is_verb(tag):
            pres, root = _split_root(lem)
            parts += [{"part": dictionary.to_iast(x), "head": dictionary.to_iast(x), "prefix": True} for x in pres]
            parts.append({"part": surf, "head": dictionary.to_iast(root), "verb": True, "grammar": [gr] if gr else [],
                          "with_prefixes": dictionary.to_iast(lem) if pres else None})
            continue
        head = _model_head(s, lemma, tag)
        p = {"part": surf, "head": dictionary.to_iast(head), "grammar": [gr] if gr and gr != "compound member" else []}
        if segmenter.features(tag).get("VerbForm") in ("Part", "Gdv") and lem != head:
            p["note"] = f"from √{dictionary.to_iast(_split_root(lem)[1])}"
        parts.append(p)
    return {"how": "model", "parts": parts}


def analyse(word: str, model_group: list[tuple[str, str, str]] | None = None) -> dict:
    """Up to two ways to read a word as printed, each a list of parts {part, head, entries, verb?, grammar?},
    best first. With `model_group` (ByT5-Sanskrit's tokens for this word, read in its sentence: segmenter.py),
    that reading comes first and the rule-based one is the alternative."""
    s = to_slp1(word)
    if not s:
        return {"word": word, "readings": [], "parts": [], "how": "empty"}
    wi = dictionary.to_iast(s)
    scored: list[tuple[float, dict]] = []                   # (cost, reading): one scale for every kind
    for f in _finals(s):                                    # a pronoun: the table says exactly
        for h in PRONOUNS.get(f, []):
            scored.append((0.0, {"how": "pronoun", "parts": [{"part": wi, "head": dictionary.to_iast(h)}]}))
    forms = _kosha_forms(s)
    verbs = [r for r in forms if "root" in r and "participle" not in r]
    parts_ = [r for r in forms if "participle" in r]
    if not forms and len(s) > 4:                            # a verb the grammar knows only without its prefix
        for pre in PREFIXES:
            if s.startswith(pre):
                rs = [r for r in _kosha_forms(s[len(pre):]) if "root" in r and "participle" not in r]
                if rs:
                    verbs = [rs[0] | {"prefixes": [pre] + rs[0]["prefixes"], "verb_head": pre + rs[0]["verb_head"]}]
                    break
    if any(r["root"] == "vac" for r in verbs):            # Pāṇini 2.4.53: vac stands for brū outside the present
        verbs = [r for r in verbs if r["root"] != "brU"]
    common_noun = any(_mw()[1].get(r["stem"], 1) > 5 for r in forms if "stem" in r)
    for r in verbs:                                         # a verb: the more used root first
        scored.append((1.2 - (0 if common_noun else 0.3) - 0.6 * _rich(r["root"]) + 0.15 * len(r["prefixes"]), {"how": "verb", "parts": _verb_parts(wi, r)}))
    for r in parts_:                                        # a participle the grammar knows: its root and its form
        scored.append((1.4 - 0.6 * _rich(r["root"]), {"how": "participle", "parts": _verb_parts(wi, r)}))
    stems = {r["stem"]: r["grammar"] for r in forms if "stem" in r}
    for st, q in _last(s)[:1]:                              # the whole word, a form of one headword
        if st not in PRONOUNS.get(s, []) and not any(st in PRONOUNS.get(f, []) for f in _finals(s)):
            g = stems.get(st, [])
            q += _clash(st, g)
            scored.append((1.0 + q, {"how": "form", "parts": [{"part": wi, "head": dictionary.to_iast(st), "grammar": g}]}))
    for c, sp in split(s):
        parts = [{"part": a, "head": b} for a, b in sp]
        for x, nxt in zip(parts, parts[1:]):                # a cvi member: say why antarmukhī- is antarmukha
            pa, hd = to_slp1(x["part"]), to_slp1(x["head"])
            if pa[-1:] in ("I", "U") and hd[-1:] in ("a", "i", "u") and pa[:-1] == hd[:-1] and to_slp1(nxt["part"]).startswith(CVI_NEXT):
                x["note"] = f"{x['part']}- before a form of √bhū or √kṛ: becoming {x['head']} (cvi, Pāṇini 5.4.50)"
        last = to_slp1(parts[-1]["head"])
        parts[-1]["grammar"] = next((r["grammar"] for r in _kosha_forms(to_slp1(sp[-1][0])) if r.get("stem") == last), [])
        if len(sp) == 1:
            c += _clash(last, parts[-1]["grammar"])
        scored.append((c, {"how": "whole" if len(sp) == 1 else "split", "parts": parts}))
    readings: list[dict] = []
    for c, r in sorted(scored, key=lambda x: x[0]):
        heads = [p["head"] for p in r["parts"] if not p.get("prefix")]
        if any([p["head"] for p in x["parts"] if not p.get("prefix")] == heads for x in readings):
            continue
        if readings and c > best_c + 1.0:                   # a second reading only when nearly as good
            break
        if not readings:
            best_c = c
        readings.append(r)
    if model_group:                                          # the model, in context, first
        m = _model_reading(model_group)
        heads = [p["head"] for p in m["parts"] if not p.get("prefix")]
        readings = [m] + [x for x in readings if [p["head"] for p in x["parts"] if not p.get("prefix")] != heads]
    readings = readings[:2]
    from . import apte

    for r in readings:
        for p in r["parts"]:
            if not p.get("prefix"):                        # Apte's concise senses, beside MW's full entries
                p["apte"] = apte.lookup(to_slp1(p["head"]), limit=4)
            if p.get("verb"):
                es = dictionary.lookup(p["with_prefixes"], limit=2, senses=4) if p.get("with_prefixes") else []
                p["entries"] = es or dictionary.root(p["head"])
                p["entries_for"] = p["with_prefixes"] if es else "√" + p["head"]
            elif p.get("prefix"):
                p["entries"] = dictionary.lookup(p["head"], limit=1, senses=1)
            else:
                p["entries"] = dictionary.lookup(p["head"], limit=4, senses=3)
    for r in readings:
        for p in r["parts"]:
            if not p.get("verb") and not p.get("prefix"):
                _fit_entries(p, readings_parts=r["parts"])
            if p.get("grammar") and not p.get("verb") and len([x for x in r["parts"] if not x.get("prefix")]) == 1:
                p["grammar"] = _by_gender(p["grammar"], p["entries"])   # a compound's last member takes its noun's gender
            if p.get("grammar"):                            # the commoner analyses first: singular, plural, dual
                p["grammar"] = sorted(p["grammar"], key=_gram_order)[:4]
    first = readings[0] if readings else {"how": "not found", "parts": []}
    return {"word": word, "slp1": s, "how": first["how"], "parts": first["parts"], "readings": readings,
            "credit": dictionary.CREDIT, "licence": dictionary.LICENCE_URL,
            "apte_credit": apte.CREDIT if apte.available() else None, "apte_licence": apte.LICENCE_URL}


def _plain(html_: str, n: int = 90) -> str:
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html_ or "")).replace("&amp;", "&").replace("&#x27;", "'").strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " …"


def gloss(p: dict) -> str:
    """A part's first senses, short, as the dictionary orders them (it can't know which one the verse means):
    Apte's first two numbered senses, else Monier-Williams' first two."""
    for e in p.get("apte") or []:
        if e.get("senses"):
            return "; ".join(_plain(x, 48) for x in e["senses"][:2])
    out = []
    for e in p.get("entries") or []:
        for h in [e.get("html", "")] + list(e.get("senses") or []):
            body = h.split("—", 1)[1] if "—" in h else h
            body = re.sub(r"^\s*(?:(?:ind|mfn|mf|m|f|n|cl)\.\s*)+", "", re.sub(r"<[^>]+>", "", re.sub(r"\([^)]*\)", "", body)).strip())
            if _plain(body) and not _plain(body).startswith("[") and len(out) < 2:   # not an etymology note
                out.append(_plain(body, 48))
        if len(out) >= 2:
            break
    return "; ".join(out)


WORD = re.compile(r"[^\s|।॥/,;:.!?()\[\]{}\"'“”‘’0-9०-९\-–—]+")


def phrase(text: str, reading: dict | None = None, limit: int = 40) -> dict:
    """Each word of a selected phrase or verse, looked up as `analyse` does, in brief: how it reads, its grammar,
    a short sense per part. With the verse's word-by-word reading, its word comes first, marked as such."""
    from . import segmenter

    by_surface = {to_slp1(w.get("surface", "")): w for w in (reading or {}).get("words", [])}
    words = WORD.findall(text or "")[:limit]
    grp = segmenter.groups(" ".join(words), words) if words else None     # the model reads the phrase as a whole
    out = []
    for k, w in enumerate(words):
        a = analyse(w, grp[k] if grp else None)
        r = a["readings"][0] if a["readings"] else None
        parts = [x for x in (r or {}).get("parts", []) if not x.get("prefix")]
        out.append({"word": w, "how": a["how"],
                    "label": " + ".join(("√" if x.get("verb") else "") + x["head"] for x in (r or {}).get("parts", [])
                                        if not x.get("prefix")) if r else "",
                    "prefixes": [x["head"] for x in (r or {}).get("parts", []) if x.get("prefix")],
                    "grammar": (parts[-1].get("grammar") or [""])[0] if parts else "",
                    "parts": [{"head": x["head"], "verb": bool(x.get("verb")), "gloss": gloss(x), "note": x.get("note")} for x in parts],
                    "more": len(a["readings"]) > 1,
                    "reading": by_surface.get(to_slp1(w))})
    return {"text": text, "words": out, "truncated": len(WORD.findall(text or "")) > limit, "model": bool(grp),
            "credit": dictionary.CREDIT, "licence": dictionary.LICENCE_URL}
