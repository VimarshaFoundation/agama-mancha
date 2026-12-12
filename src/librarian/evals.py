"""The evaluation set (design doc, "Evaluation"): questions with known answer passages, run after every
index rebuild. Measure: is a correct unit in the top 10? Per question type, so a change that helps one
kind of question and hurts another shows up. Questions are drafted by Claude and become the yardstick
only once the owner approves them (status "approved"): only a scholar can say which passage is right.

Stored in data/library/eval/questions.json (they quote and cite the library, so never in the repo);
every run is appended to data/library/eval/runs.jsonl with the index build it measured.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from amocr.catalog import data_dir

TYPES = {"lookup": "Verse and passage lookup", "concept": "Concept questions", "cross": "Cross-language",
         "commentary": "Commentary comparison", "absent": "Not in the library"}


def eval_dir() -> Path:
    return data_dir() / "library" / "eval"


def load() -> list[dict]:
    f = eval_dir() / "questions.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def save(qs: list[dict]) -> None:
    eval_dir().mkdir(parents=True, exist_ok=True)
    (eval_dir() / "questions.json").write_text(json.dumps(qs, ensure_ascii=False, indent=1), encoding="utf-8")


def update(qid: str, changes: dict, by: str) -> dict:
    """The owner's corrections: expected units, status (draft / approved / dropped), note."""
    qs = load()
    q = next((x for x in qs if x["id"] == qid), None)
    if not q:
        raise LookupError(f"no question {qid}")
    if "expected" in changes:
        q["expected"] = [str(x).strip() for x in changes["expected"] if str(x).strip()]
    if changes.get("status") in ("draft", "approved", "dropped"):
        q["status"] = changes["status"]
    if "note" in changes:
        q["note"] = str(changes["note"])[:1000]
    if "question" in changes and str(changes["question"]).strip():
        q["question"] = str(changes["question"]).strip()[:500]
    q["edited_by"], q["edited_at"] = by, datetime.now(timezone.utc).isoformat(timespec="seconds")
    save(qs)
    return q


def run(k: int = 10, only_approved: bool = False) -> dict:
    """Search every question; a hit when an expected unit is in the top k. Absent questions can't be
    scored by retrieval alone (the librarian must say 'not found'), so they're listed, not scored."""
    from . import index

    qs = [q for q in load() if q.get("status") != "dropped" and (q.get("status") == "approved" or not only_approved)]
    rows, by_type = [], {}
    for q in qs:
        hits = [h["id"] for h in index.search(q["question"], k=k)]
        if q["type"] == "absent" or not q.get("expected"):
            rows.append({"id": q["id"], "type": q["type"], "scored": False, "top": hits[:3]})
            continue
        rank = next((i + 1 for i, h in enumerate(hits) if h in q["expected"]), None)
        rows.append({"id": q["id"], "type": q["type"], "scored": True, "rank": rank, "top": hits[:3]})
        t = by_type.setdefault(q["type"], {"hits": 0, "n": 0})
        t["n"] += 1
        t["hits"] += rank is not None
    cur = index.index_dir() / "current"
    res = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "k": k,
           "build": cur.read_text().strip() if cur.exists() else None, "only_approved": only_approved,
           "by_type": by_type, "hits": sum(t["hits"] for t in by_type.values()), "scored": sum(t["n"] for t in by_type.values()),
           "rows": rows}
    eval_dir().mkdir(parents=True, exist_ok=True)
    with (eval_dir() / "runs.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({x: res[x] for x in res if x != "rows"}, ensure_ascii=False) + "\n")
    (eval_dir() / "last_run.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def last_run() -> dict | None:
    f = eval_dir() / "last_run.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


# ---- judging passages instead of fixing answers in advance (pooled relevance, as search engines are
# evaluated): for each question, the top results of the versions being compared are pooled, and each
# passage is judged once: it answers the question, is related, or not. Judgments accumulate, so a new
# version only needs its new passages judged, and a passage from another edition or work that answers
# the question counts. People judge (validators and up); Claude may draft judgments, shown as AI, which a
# person confirms or changes; a person's judgment is never replaced by an AI one. A question's expected
# passages (the older key) count as answering it. Judged blind: who found a passage is never shown.

GRADES = ("answers", "related", "not")
GAIN = {"answers": 2, "related": 1, "not": 0}


def _jpath() -> Path:
    return eval_dir() / "judgments.json"


def judgments() -> dict:
    """{question id: {passage id: {grade, by, at, ai: bool, ai_grade?}}}"""
    f = _jpath()
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def judge(qid: str, uid: str, grade: str, who: str, ai: bool = False, why: str = "") -> dict:
    """Record a judgment. A person's replaces an AI draft (which is kept as ai_grade); an AI draft never
    replaces a person's."""
    if grade not in GRADES:
        raise ValueError(f"grade: one of {', '.join(GRADES)}")
    if not any(q["id"] == qid for q in load()):
        raise LookupError(f"no question {qid}")
    if not re.fullmatch(r"[\w./:~-]{3,200}", uid):
        raise ValueError("not a passage id")
    j = judgments()
    cur = j.setdefault(qid, {}).get(uid)
    if ai and cur and not cur.get("ai"):
        return cur                                          # a person already judged it
    rec = {"grade": grade, "by": who, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "ai": ai}
    if why:
        rec["why"] = why[:500]
    if not ai and cur and cur.get("ai"):
        rec["ai_grade"] = cur["grade"]                      # what the AI draft had said
    j[qid][uid] = rec
    eval_dir().mkdir(parents=True, exist_ok=True)
    tmp = _jpath().with_suffix(".tmp")
    tmp.write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(_jpath())
    return rec


def _questions() -> list[dict]:
    return [q for q in load() if q.get("status") != "dropped" and q.get("type") != "absent"]


def grade_of(q: dict, uid: str, j: dict, include_ai: bool = True) -> str | None:
    if uid in (q.get("expected") or []):
        return "answers"                                    # the older answer key
    r = j.get(q["id"], {}).get(uid)
    if not r or (r.get("ai") and not include_ai):
        return None
    return r["grade"]


def pool(builds: list[str | None], k: int = 10) -> dict:
    """{question id: [passage ids in the pooled top k of these builds (None: the one in use) that no person
    has judged yet]}, each list in a shuffled order (judging stays blind)."""
    import random

    from . import index

    j, out = judgments(), {}
    for q in _questions():
        seen: list[str] = []
        for b in builds:
            for h in index.search(q["question"], k=k, build=b):
                if h["id"] not in seen:
                    seen.append(h["id"])
        todo = [u for u in seen if grade_of(q, u, j, include_ai=False) is None]
        random.Random(f"{q['id']}").shuffle(todo)
        if todo:
            out[q["id"]] = todo
    return out


def _dcg(gains: list[int]) -> float:
    import math

    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def score(build: str | None, k: int = 10, include_ai: bool = True) -> dict:
    """How a build does on the judged passages: questions with a passage that answers them in the top k,
    nDCG@k (answers 2, related 1; the ideal is the best ordering of everything judged for the question),
    and how much of its top k is judged at all (a low share means judge more before trusting the score)."""
    from . import index

    j, rows, by_type = judgments(), [], {}
    for q in _questions():
        ids = [h["id"] for h in index.search(q["question"], k=k, build=build)]
        grades = [grade_of(q, u, j, include_ai) for u in ids]
        known = sorted((GAIN[g] for u in set(j.get(q["id"], {})) | set(q.get("expected") or [])
                        if (g := grade_of(q, u, j, include_ai))), reverse=True)[:k]
        ideal = _dcg(known)
        nd = _dcg([GAIN.get(g, 0) if g else 0 for g in grades]) / ideal if ideal else None
        ans = "answers" in grades
        rows.append({"id": q["id"], "type": q["type"], "answered": ans, "ndcg": nd,
                     "judged": sum(g is not None for g in grades), "top": ids})
        t = by_type.setdefault(q["type"], {"answered": 0, "n": 0})
        t["n"] += 1
        t["answered"] += ans
    nds = [r["ndcg"] for r in rows if r["ndcg"] is not None]
    return {"build": build or "current", "k": k, "include_ai": include_ai, "questions": len(rows),
            "answered": sum(r["answered"] for r in rows), "ndcg": round(sum(nds) / len(nds), 3) if nds else None,
            "judged_share": round(sum(r["judged"] for r in rows) / max(1, k * len(rows)), 3), "by_type": by_type, "rows": rows}


def compare(builds: list[str | None], k: int = 10, include_ai: bool = True) -> dict:
    """Each build's score, and per question which did better (by nDCG; ties when equal)."""
    scores = [score(b, k, include_ai) for b in builds]
    wins = {s["build"]: 0 for s in scores} | {"tie": 0}
    for rows in zip(*(s["rows"] for s in scores)):
        vals = [r["ndcg"] or 0 for r in rows]
        best = max(vals)
        if vals.count(best) > 1:
            wins["tie"] += 1
        else:
            wins[scores[vals.index(best)]["build"]] += 1
    return {"scores": [{x: s[x] for x in s if x != "rows"} for s in scores], "wins": wins}
