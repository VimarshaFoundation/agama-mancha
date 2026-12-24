"""ByT5-Sanskrit: a small model that reads a Sanskrit line in context and splits it into words and compound
members, with each one's lemma and grammar. Used by the word lookup (lookup.py) to decide where words and
members divide; the meanings still come only from the dictionaries.

Model: chronbmm/sanskrit5-multitask, from "One Model is All You Need: ByT5-Sanskrit, a Unified Model for
Sanskrit NLP Tasks" (Nehrdich, Hellwig, Keutzer, Findings of EMNLP 2024), released under the Apache license
2.0 (the paper, §1; github.com/sebastian-nehrdich/byt5-sanskrit-analyzers). Trained on the Digital Corpus of
Sanskrit. byt5_tags.tsv, its tag table, comes from that repository. It runs here, on the machine (the GPU when
there is one): nothing is sent anywhere, so it is used for restricted books too.

Optional: `AMOCR_SEGMENTER=on` and the `segmenter` extra (torch, transformers). The model loads in the
background (2.3 GB, downloaded once); until it is ready, or if it can't load, the lookup works without it.
Measured against the Vijñānabhairava's word readings: its splits with the dictionary's headwords got 76% of
the readings' lemmas (81% of its own right), against 68%/74% for the rule-based lookup alone.
"""

from __future__ import annotations

import importlib.util
import os
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path

MODEL = os.environ.get("AMOCR_SEGMENTER_MODEL", "chronbmm/sanskrit5-multitask")
_lock = threading.Lock()
_state: dict = {"model": None, "tok": None, "dev": None, "error": None, "loading": False, "loaded_at": None}
_cache: OrderedDict[str, list[tuple[str, str, str]]] = OrderedDict()
CHUNK = 150                     # bytes of input per call: the output (word_lemma_tag) is ~3x longer


def enabled() -> bool:
    return os.environ.get("AMOCR_SEGMENTER", "off").strip().lower() in ("on", "1", "yes", "true")


def installed() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in ("torch", "transformers"))


def status() -> dict:
    return {"enabled": enabled(), "installed": installed(), "ready": _state["model"] is not None,
            "loading": _state["loading"], "error": _state["error"], "model": MODEL}


def _load() -> None:
    if _state["model"] is not None or _state["loading"]:
        return
    _state["loading"] = True
    try:
        import torch
        from transformers import AutoTokenizer, T5ForConditionalGeneration

        dev = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
        tok = AutoTokenizer.from_pretrained(MODEL)
        model = T5ForConditionalGeneration.from_pretrained(MODEL).to(dev).eval()
        _state.update(model=model, tok=tok, dev=dev, error=None, loaded_at=time.time())
    except Exception as e:  # noqa: BLE001 - the lookup carries on without it, and says why in status()
        _state["error"] = f"{type(e).__name__}: {e}"[:300]
    finally:
        _state["loading"] = False


def preload() -> None:
    """Start loading in the background (the server calls this at start when it is enabled)."""
    if enabled() and installed() and _state["model"] is None and not _state["loading"]:
        threading.Thread(target=_load, daemon=True, name="byt5-load").start()


def available() -> bool:
    """Ready to answer now; if it isn't loaded yet, loading starts and the caller goes on without it."""
    if not (enabled() and installed()) or _state["error"]:
        return False
    if _state["model"] is None:
        preload()
        return False
    return True


def _chunks(text: str) -> list[str]:
    """The line cut where the text pauses (daṇḍas, slashes) and, if still long, between words."""
    out = []
    for part in re.split(r"[|/।॥]+", text):
        words, cur = part.split(), ""
        for w in words:
            if cur and len((cur + " " + w).encode()) > CHUNK:
                out.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        if cur:
            out.append(cur)
    return out


def _run(chunk: str) -> list[tuple[str, str, str]]:
    if chunk in _cache:
        _cache.move_to_end(chunk)
        return _cache[chunk]
    import torch

    tok, model = _state["tok"], _state["model"]
    with _lock:                                    # one generation at a time on the GPU
        x = tok(["SLM " + chunk], return_tensors="pt").to(_state["dev"])
        with torch.no_grad():
            y = model.generate(**x, max_length=1024)
        raw = tok.decode(y[0], skip_special_tokens=True)
    toks = []
    for item in raw.split():
        bits = item.split("_")
        if len(bits) >= 2 and bits[0]:
            toks.append((bits[0], bits[1] or bits[0], bits[2] if len(bits) > 2 else ""))
    _cache[chunk] = toks
    while len(_cache) > 4000:
        _cache.popitem(last=False)
    return toks


def analyse_text(text: str) -> list[tuple[str, str, str]] | None:
    """(surface, lemma, tag) for every word and compound member of the text, in order; None if the model
    isn't ready (the caller then reads without it). Text in IAST (or Devanagari, converted)."""
    if not available():
        return None
    from . import dictionary, lookup

    if re.search(r"[ऀ-ॿ]", text):
        text = " ".join(dictionary.to_iast(lookup.to_slp1(w)) for w in text.split())
    text = re.sub(r"\[[^\]]*\]|\d+|[०-९]+|[=@]", " ", text)          # footnote marks, verse numbers, editors' signs
    try:
        return [t for c in _chunks(text) for t in _run(c)]
    except Exception as e:  # noqa: BLE001 - a failed generation falls back to the rule-based reading
        _state["error"] = f"{type(e).__name__}: {e}"[:300]
        return None


# ---- its grammar tags, in English ------------------------------------------------------------------

def _tags() -> dict[str, str]:
    if not hasattr(_tags, "t"):
        t = {}
        for line in (Path(__file__).parent / "byt5_tags.tsv").read_text(encoding="utf-8").splitlines():
            if "\t" in line:
                k, v = line.split("\t", 1)
                t[k.strip()] = v.strip()
        _tags.t = t                                # type: ignore[attr-defined]
    return _tags.t                                 # type: ignore[attr-defined]


def features(tag: str) -> dict[str, str]:
    return dict(kv.split("=", 1) for kv in _tags().get(tag, "").split("|") if "=" in kv)


_EN = {"Case": {"Nom": "nominative", "Acc": "accusative", "Ins": "instrumental", "Dat": "dative", "Abl": "ablative",
                "Gen": "genitive", "Loc": "locative", "Voc": "vocative"},
       "Gender": {"Masc": "masculine", "Fem": "feminine", "Neut": "neuter"},
       "Number": {"Sing": "singular", "Dual": "dual", "Plur": "plural"},
       "Tense": {"Pres": "present", "Past": "past", "Impf": "imperfect", "Fut": "future", "Plp": "pluperfect"},
       "Mood": {"Ind": "", "Opt": "optative", "Imp": "imperative", "Sub": "subjunctive", "Jus": "injunctive",
                "Cond": "conditional", "Con": "conditional"},
       "Voice": {"Pass": "passive"},
       "Person": {"1": "1st person", "2": "2nd person", "3": "3rd person"}}
_VF = {"Part": "participle", "Gdv": "gerundive", "Conv": "gerund (absolutive)", "Inf": "infinitive"}


def english(tag: str) -> str:
    """'SNNeGd' → 'nominative singular neuter (gerundive)'; 'SPr3InPv' → 'present passive 3rd person singular'."""
    f = features(tag)
    if not f:
        return ""
    if f.get("Case") == "Cpd":
        return "compound member"
    g = lambda k: _EN.get(k, {}).get(f.get(k, ""), "")
    if f.get("Tense") or f.get("Mood") or f.get("Person"):
        words = [g("Tense"), g("Mood"), g("Voice"), g("Person"), g("Number")]
    else:
        words = [g("Case"), g("Number"), g("Gender")]
    s = " ".join(w for w in words if w)
    vf = _VF.get(f.get("VerbForm", ""))
    return (f"{s} ({vf})" if s else vf) if vf else s


def is_verb(tag: str) -> bool:
    f = features(tag)
    return bool(f.get("Tense") or f.get("Person") or f.get("VerbForm") in ("Conv", "Inf"))


# ---- its tokens, put back on the words as printed --------------------------------------------------

_VOICED = str.maketrans("gjqdbGJQDBNYRnm", "kcwtpKCWTPnnnnn")


def _skel(slp1: str) -> str:
    """A word's consonants, which sandhi at the edges and between members leaves mostly alone."""
    s = re.sub(r"[MHmrsSzyvtd]+$", "", slp1)        # the last letters sandhi changes (-ḥ/-r/-s/-ś/-ṣ, -m/-ṃ, -t/-d, -y/-v)
    # y and v too: sandhi makes them between members (kṣity-ādi = kṣiti + ādi), on both sides alike
    return re.sub(r"[aAiIuUfFxXeEoO'MHyv]", "", s).translate(_VOICED).replace("S", "s").replace("z", "s")


def _close(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < 3 or abs(len(a) - len(b)) > 1:
        return False
    prev = list(range(len(b) + 1))                  # edit distance ≤ 1
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] <= 1


_SPELL = str.maketrans({"A": "a", "I": "i", "U": "u", "F": "f", "E": "ai", "O": "au", "e": "ai", "o": "au"})


def _sim(a: str, b: str) -> float:
    """How alike two words are, with vowel length ignored and the diphthongs spelled out (caiva = ca + eva)."""
    from difflib import SequenceMatcher

    return SequenceMatcher(None, a.translate(_SPELL), b.translate(_SPELL)).ratio()


def align(words: list[str], tokens: list[tuple[str, str, str]]) -> list[list[tuple[str, str, str]]] | None:
    """The model's tokens grouped by printed word (a compound's members, a word and the particle sandhi joined
    to it). None when they can't be matched up: the caller then reads each word without the model."""
    from .lookup import to_slp1

    out, i = [], 0
    for w in words:
        target = _skel(to_slp1(w))
        grp, acc = [], ""
        while i < len(tokens) and (not grp or len(_skel(acc)) < len(target)):
            grp.append(tokens[i])
            acc += to_slp1(tokens[i][0])
            i += 1
        word = to_slp1(w)                          # then take what still belongs to it (śakrajāla + vat, ca + eva)
        while i < len(tokens) and _sim(acc + to_slp1(tokens[i][0]), word) > _sim(acc, word):
            grp.append(tokens[i])
            acc += to_slp1(tokens[i][0])
            i += 1
        if not grp or not _close(_skel(acc), target):
            return None
        out.append(grp)
    return out if i == len(tokens) else None


def groups(text: str, words: list[str]) -> list[list[tuple[str, str, str]]] | None:
    """The model's reading of `text`, one group of tokens per word in `words` (the text's words in order)."""
    toks = analyse_text(text)
    return align(words, toks) if toks else None
