"""librarian ingest | build | search | get | works | mcp"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="librarian", description="The Agama Mancha librarian: library, index, MCP tool.")
    ap.add_argument("--server", help="a hosted Agama Mancha (or AGAMA_SERVER): search, get and study go to it")
    ap.add_argument("--token", help="your member token for the hosted server (or AGAMA_TOKEN)")
    ap.add_argument("--hosted", action="store_true",
                    help="use the hosted server and token from ~/.config/agama-mancha/hosted.env")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest", help="GRETIL TEI files → library works (ET- ids) with units")
    p.add_argument("files", nargs="+")
    sub.add_parser("build", help="rebuild the search index from the library (a new build, swapped in when done)")
    p = sub.add_parser("search", help="hybrid search; prints passages")
    p.add_argument("query")
    p.add_argument("-k", type=int, default=8)
    p.add_argument("--work")
    p.add_argument("--layer")
    p = sub.add_parser("get", help="one passage, with its commentary")
    p.add_argument("id")
    sub.add_parser("works", help="the works in the library")
    p = sub.add_parser("eval", help="run the evaluation questions against the current index")
    p.add_argument("--approved", action="store_true", help="only the questions the owner approved")
    sub.add_parser("mcp", help="run the MCP tool (stdio), for Claude Code")
    p = sub.add_parser("hosted", help="a hosted server: check that this machine can reach it with your token")
    p.add_argument("action", choices=["check"])
    p = sub.add_parser("gretil", help="GRETIL's catalogue: search it, or import a text into the library")
    p.add_argument("action", choices=["search", "import"])
    p.add_argument("what", help="search: words of the title; import: the TEI path (gretil/corpustei/sa_….xml)")
    p = sub.add_parser("muktabodha", help="the Muktabodha digital library: search it, preview a text's split, import it")
    p.add_argument("action", choices=["search", "preview", "import"])
    p.add_argument("what", help="search: words of the title or a catalogue number; preview/import: a catalogue number (M00038) or file name")
    p.add_argument("--plain", action="store_true", help="no root/commentary split: every stanza and paragraph in order")
    p = sub.add_parser("study", help="the reader's study chat, from Claude's side: wait, reply, show")
    p.add_argument("action", choices=["wait", "reply", "show"])
    p.add_argument("msg", nargs="?", help="reply: the message id that `study wait` printed")
    p.add_argument("--text")
    p.add_argument("--cite", action="append", help="reply: a unit id the answer relies on (repeatable)")
    p.add_argument("--timeout", type=float, default=1800)
    p = sub.add_parser("words", help="the slow-study layer: Claude reads verses word by word (next, import), show, check, roots")
    p.add_argument("action", choices=["next", "import", "push", "show", "check", "roots"])
    p.add_argument("what", nargs="?", help="next/import: a work id (ET-0002); show/check: a unit id; roots: a root (optional)")
    p.add_argument("-n", type=int, default=10, help="next: how many verses")
    p = sub.add_parser("judge", help="the evaluation, by judging passages: next (packets for Claude to draft judgments), import, compare")
    p.add_argument("action", choices=["next", "import", "compare"])
    p.add_argument("--builds", default="current", help="the index builds to pool or compare: current,build-… (librarian judge compare lists them)")
    p.add_argument("-n", type=int, default=40, help="next: how many passages")
    p = sub.add_parser("audio", help="verses read aloud by a local AI voice: todo (for scripts/voice/read_aloud.py), push, status")
    p.add_argument("action", choices=["todo", "push", "status", "serve"])
    p.add_argument("what", nargs="?", help="a work id (ET-0002); push: optional")
    p.add_argument("-n", type=int, default=1000, help="todo: at most this many verses")
    p = sub.add_parser("dictionary", help="Monier-Williams (Cologne, CC BY-NC-SA 3.0): fetch it to this machine, or look a word up")
    p.add_argument("action", choices=["fetch", "show", "root", "word"])
    p.add_argument("word", nargs="?", help="show/root: a word or root in IAST (śakti, gam)")
    a = ap.parse_args(argv)
    from . import remote

    srv = remote.server(a.server, hosted=a.hosted or a.cmd == "hosted")
    if a.cmd == "hosted":
        print(remote.check(srv, a.token))
        return
    if srv and a.cmd in ("search", "get", "study"):
        return _remote(a, srv)
    if a.cmd == "words":
        return _words(a, srv)
    if a.cmd == "judge":
        return _judge(a, srv)
    if a.cmd == "audio":
        return _audio(a, srv)
    if a.cmd == "dictionary":
        import re as _re

        from . import dictionary
        if a.action == "fetch":
            dictionary.fetch()
            print(dictionary.CREDIT)
            from . import lookup

            lookup.fetch_kosha()                  # vidyut's word forms, for looking up a word as printed
            from . import apte

            apte.fetch()                          # Apte's concise senses, beside MW's
            print(apte.CREDIT)
            return
        if not dictionary.available():
            raise SystemExit("no dictionary here yet: uv run librarian dictionary fetch")
        if a.action == "word":                    # a word as printed: its possible readings, then the entries
            from . import lookup

            for r in lookup.analyse(a.word or "")["readings"] or [{"how": "not found", "parts": []}]:
                print(f"{r['how']}: " + " + ".join(("√" if p.get("verb") else "") + p["head"] for p in r["parts"]))
            return
        es = dictionary.root(a.word or "") if a.action == "root" else dictionary.lookup(a.word or "")
        for e in es:
            text = lambda h: _re.sub(r"<[^>]+>", "", h).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
            print(f"[MW p. {e['page']}] {text(e['html'])}")
            for s_ in e["senses"]:
                print("   " + text(s_))
        if not es:
            print(f"not in Monier-Williams as a headword{' root' if a.action == 'root' else ''}: {a.word}")
        return

    if a.cmd == "ingest":
        from . import etext

        for f in a.files:
            m = etext.ingest(Path(f))
            print(f"{m['id']}  {m['title']}: {m['units']} units, layers {', '.join(m['layers'])}")
    elif a.cmd == "build":
        from . import index

        print(json.dumps(index.build(who=os.environ.get("USER") or "someone", cli=True), indent=1))
    elif a.cmd == "search":
        from . import index, store

        for h in index.search(a.query, k=a.k, work=a.work, layer=a.layer):
            u = store.get(h["id"], context=0)
            how = ", ".join(f"{x} #{h[x]}" for x in ("keyword", "meaning") if x in h)
            print(f"{u['id']}  [{u['title']}, {u['status']}; {how}]\n   {u['text'][:160]}\n   {(u.get('iast') or '')[:160]}")
    elif a.cmd == "get":
        from . import store

        print(json.dumps(store.get(a.id), ensure_ascii=False, indent=1))
    elif a.cmd == "works":
        from . import store

        for w in store.catalog():
            print(f"{w['id']:10} {w['units']:6}  {w['title']}  {w['author']}")
    elif a.cmd == "eval":
        from . import evals

        r = evals.run(only_approved=a.approved)
        print(f"{r['hits']}/{r['scored']} with a correct passage in the top {r['k']} (build {r['build']})")
        for t, v in r["by_type"].items():
            print(f"  {evals.TYPES.get(t, t)}: {v['hits']}/{v['n']}")
        for row in r["rows"]:
            if row["scored"] and not row["rank"]:
                print(f"  miss {row['id']}: top {', '.join(row['top'])}")
    elif a.cmd == "gretil":
        from . import gretil, importer

        if a.action == "search":
            for x in gretil.search(a.what):
                print(f"{x['path']}\n   {x['title']}")
        else:
            importer.from_gretil(a.what)
            import time

            while importer.JOB["state"] == "running":
                time.sleep(1)
            print("\n".join(importer.JOB["log"]))
            if importer.JOB["error"]:
                raise SystemExit(importer.JOB["error"])
    elif a.cmd == "muktabodha":
        import time

        from . import importer, muktabodha

        if a.action == "search":
            for x in muktabodha.search(a.what):
                print(f"{x['code']:8} {x['title']}")
            return
        hits = [x for x in muktabodha.catalogue() if a.what in (x["code"], x["file"])]
        if len(hits) != 1:
            raise SystemExit(f"{len(hits)} Muktabodha e-texts match {a.what!r}: give a catalogue number from `librarian muktabodha search`")
        file = hits[0]["file"]
        if a.action == "preview":
            p = muktabodha.preview(file, plain=a.plain)
            print(f"{p['header'].get('main_title') or p['header'].get('uniform_title')} ({p['header'].get('catalog_number')}): "
                  f"{p['passages']} passages {p['layers']}, {len(p['chapters'])} chapters")
            if p["check"].get("warning"):
                print(f"WARNING: {p['check']['warning']}; consider --plain")
            elif p["check"].get("in_sequence") is not None:
                print(f"{round(100 * p['check']['in_sequence'])}% of the root verses follow on from the one before")
            for r in p["samples"]:
                print(f"  [{r['layer']} {r['chapter']}.{r['verse']}] {r['iast'][:120]}")
            return
        importer.from_muktabodha(file, plain=a.plain)
        while importer.JOB["state"] == "running":
            time.sleep(1)
        print("\n".join(importer.JOB["log"]))
        if importer.JOB["error"]:
            raise SystemExit(importer.JOB["error"])
    elif a.cmd == "study":
        from amocr import config as cfgmod

        from . import store, study

        if a.action == "wait":
            m = study.wait(a.timeout)
            if not m:
                print("no question yet (timed out); wait again")
                raise SystemExit(3)
            print(f"question {m['id']}{' about ' + m['unit'] if m.get('unit') else ''}:\n  {m['text']}\n")
            if m.get("quote"):
                print(f"the words they selected (the question is about these):\n  «{m['quote']}»\n")
            for n in m.get("notes") or []:
                print("their own note on this passage (theirs, shared by their choice; not library text, never cite it):\n  "
                      + (f"on «{n['quote']}»: " if n.get("quote") else "") + n["text"] + "\n")
            if m.get("unit"):
                u = store.get(m["unit"], context=2)
                if u:
                    print(f"the passage: {u['id']} ({u['title']}, {u['status']})\n  {u['text']}\n  {u.get('iast') or ''}")
                    for c in u.get("commentary", [])[:4]:
                        print(f"  commentary {c['id']}: {c['text'][:300]}")
                    print(f"  neighbours: {', '.join(u.get('neighbours', []))}")
            recent = [x for x in study.load() if x["id"] != m["id"]][-6:]
            if recent:
                print("\nearlier in this conversation:")
                for x in recent:
                    print(f"  {x['role']}: {x['text'][:200]}")
            print("\nAnswer only from the library: read what you need (librarian get/search, or the agama-librarian "
                  "tool), quote the original with a translation, and cite every passage you rely on:\n"
                  f"  uv run librarian study reply {m['id']} --text \"...\" --cite <unit id> [--cite ...]\nthen wait again.")
        elif a.action == "reply":
            if not (a.msg and a.text):
                raise SystemExit("reply needs the message id and --text")
            r = study.post("claude", a.text, reply_to=a.msg, cites=a.cite or [], by="claude")
            print(f"replied ({r['id']}) citing {len(r.get('cites', []))} passage(s)")
        else:
            for x in study.load()[-20:]:
                print(f"{x['at'][11:16]} {x['role']}{' [' + x['unit'] + ']' if x.get('unit') else ''}: {x['text'][:300]}")
    elif a.cmd == "mcp":
        from .mcp_server import main as run

        run()


WORDS_HOWTO = """Read each verse word by word, as a careful teacher would, and write result.json next to its
verse.json. The schema (src/librarian/words.py):
  {"words": [{"surface": "śrutaṃ", "word": "śrutam", "lemma": "śruta", "root": "śru", "root_sense": "to hear",
              "pos": "participle", "form": "past passive participle, nom./acc. sg. neuter", "gloss": "heard",
              "parts": [ … members of a compound, each {word, lemma, root, root_sense, gloss} … ]}, …],
   "anvaya": "the words in prose order", "literal": "a close, literal rendering",
   "notes": "what a careful reader should notice", "uncertain": ["anything not sure"]}
Rules:
- `surface` is the word exactly as it stands in the verse, with sandhi (devy, not devī). Joined, the surfaces
  must spell the verse letter for letter (spaces and punctuation aside), or the import refuses it.
- One entry per word as printed; a compound is one word, with its members in `parts`.
- Roots as dhātus in IAST without √ (bhū, kṛ, vid); none for indeclinables and pronouns without one.
- Never correct the text. A likely misprint or variant goes in `uncertain`, never into a surface.
- `literal` stays close to the Sanskrit; technical terms (śakti, bhairava, dhāraṇā …) are kept, with the sense
  in `notes`. Interpretation beyond the words belongs to the commentaries, not here.
- A verse.json with `redraft` is a reading a reviewer sent back: read their `comments` (a `word` number is the
  word's place in `previous.words`, from 0), and write the whole reading again, taking each comment into
  account where the verse supports it; say in `notes` what changed and why, and if you disagree, say why.
Then: uv run librarian words import {work}"""


JUDGE_HOWTO = """For each packet.json, read the question and each passage, and write result.json beside it:
  {"judgments": [{"key": "<the passage's key>", "grade": "answers" | "related" | "not", "why": "one short line"}]}
- answers: the passage itself answers the question (says it, or is the verse or commentary asked about), in
  whatever edition or work; related: on the topic and useful to a reader, but doesn't answer it; not: neither.
- Judge only from the passage as given and the question; never from what you know the text says elsewhere.
- Some passages are from texts you won't know well (manuscript editions, rare tantras): when unsure, say so in
  `why` and lean to "related" rather than "answers". These are drafts: a person confirms or changes each one.
Then: uv run librarian [--hosted] judge import"""


def _judge(a, srv: str | None) -> None:
    """The evaluation by judging passages, from Claude's side: blind packets of pooled passages nobody has
    judged, the drafts' import (labelled AI), and the comparison of builds."""
    import secrets

    from amocr import config as cfgmod

    from . import evals, remote, store

    todo = evals.eval_dir() / "judge-todo"
    if a.action == "compare":
        r = remote.call(srv, "/api/librarian/eval/compare", a.token, query={"builds": a.builds}) if srv else \
            evals.compare([None if b in ("", "current") else b for b in a.builds.split(",")])
        for s in r["scores"]:
            print(f"{s['build']:28} answered {s['answered']}/{s['questions']}, nDCG@{s['k']} {s['ndcg']}, "
                  f"{round(100 * s['judged_share'])}% of its top {s['k']} judged")
        print("questions won:", r["wins"])
        return
    if a.action == "next":
        if srv:
            items = remote.call(srv, "/api/librarian/eval/pool", a.token, query={"builds": a.builds, "limit": a.n})
        else:
            from amocr.server import _pool_items

            items = _pool_items(evals, store, [None if b in ("", "current") else b for b in a.builds.split(",")], limit=a.n)
        items = [i for i in items if not i.get("ai")][: a.n]          # drafted already: left for a person
        if not items:
            print("nothing left to judge for these builds")
            return
        by_q: dict = {}
        for i in items:
            by_q.setdefault(i["question_id"], []).append(i)
        for qid, xs in by_q.items():
            d = todo / qid
            d.mkdir(parents=True, exist_ok=True)
            keys = {}
            passages = []
            for i in xs:
                k = secrets.token_hex(4)                        # never the passage id: the judgment stays blind
                keys[k] = i["unit"]
                passages.append({"key": k, "work": i["work"], "layer": i["layer"], "text": i["text"], "iast": i["iast"]})
            (d / "packet.json").write_text(json.dumps({"question": xs[0]["question"], "type": xs[0]["type"], "passages": passages},
                                                      ensure_ascii=False, indent=1), encoding="utf-8")
            (d / "keys.json").write_text(json.dumps({"question_id": qid, "keys": keys}), encoding="utf-8")
            print(d)
        print(f"\n{len(items)} passage(s) for {len(by_q)} question(s).\n\n{JUDGE_HOWTO}")
        return
    by = f"Claude (AI judgment, in {cfgmod.load().operator or 'a volunteer'}'s session)"
    ok = bad = 0
    for d in sorted(todo.glob("*")) if todo.exists() else []:
        res, kf = d / "result.json", d / "keys.json"
        if not res.exists():
            continue
        keys = json.loads(kf.read_text(encoding="utf-8"))
        try:
            for x in json.loads(res.read_text(encoding="utf-8"))["judgments"]:
                uid = keys["keys"][x["key"]]
                body = {"question": keys["question_id"], "unit": uid, "grade": x["grade"], "ai": True, "by": by, "why": x.get("why", "")}
                if srv:
                    remote.call(srv, "/api/librarian/eval/judge", a.token, body=body)
                else:
                    evals.judge(keys["question_id"], uid, x["grade"], by, ai=True, why=x.get("why", ""))
                ok += 1
            for f in d.iterdir():
                f.unlink()
            d.rmdir()
        except (KeyError, ValueError, json.JSONDecodeError, SystemExit) as e:
            bad += 1
            print(f"{d.name}: not imported: {e}")
    print(f"{ok} AI judgment(s) imported{' to ' + srv if srv else ''}" + (f"; {bad} packet(s) refused (fix result.json)" if bad else ""))


def _words(a, srv: str | None) -> None:
    """The slow-study layer from Claude's side: packets of verses to read, and their import."""
    from amocr import config as cfgmod

    from . import remote, store, words

    todo_root = words.words_dir() / "todo"
    if a.action == "next":
        if not a.what:
            raise SystemExit("which work? e.g. uv run librarian words next ET-0002")
        c = store.context(_first_unit(a.what))
        units = [u for ch in c["chapters"] for u in store.context(c["units"][0]["id"], ch)["units"]] if c else []
        # what the readings stand at (on the team's server with --hosted): a verse is read again when it has
        # no reading, its text changed, or a reviewer asked for a redraft (with their comments)
        done = remote.call(srv, "/api/librarian/words", a.token, query={"work": a.what}) if srv else words.of_work(a.what)
        verses = [u for u in units if u["layer"] == "mula" and u.get("iast") and words.letters(u["iast"])
                  and (u["id"] not in done or done[u["id"]].get("redo") or (not srv and words.stale(done[u["id"]], u)))]
        verses.sort(key=lambda u: not done.get(u["id"], {}).get("redo"))      # redrafts asked for come first
        if not verses:
            print(f"every verse of {a.what} has a reading")
            return
        out = todo_root / a.what
        for i, u in enumerate(verses[: a.n]):
            k = units.index(u)
            d = out / u["id"].replace("/", "_")
            d.mkdir(parents=True, exist_ok=True)
            packet = {
                "id": u["id"], "work": u["work"], "title": u["title"], "iast": u["iast"], "devanagari": u["text"],
                "before": [x["iast"] for x in units[max(0, k - 2):k] if x.get("iast")],
                "after": [x["iast"] for x in units[k + 1:k + 2] if x.get("iast")],
                "scan": words.scan(u["iast"])}
            if done.get(u["id"], {}).get("redo"):           # a redraft: the reading it replaces, and why
                prev = (remote.call(srv, "/api/librarian/words", a.token, query={"id": u["id"]}).get("reading") if srv
                        else words.get(u["work"], u["id"])) or {}
                packet["redraft"] = {"previous": {k: prev.get(k) for k in ("words", "anvaya", "literal", "notes") if prev.get(k)},
                                     "comments": prev.get("comments") or []}
            (d / "verse.json").write_text(json.dumps(packet, ensure_ascii=False, indent=1), encoding="utf-8")
            print(d)
        print(f"\n{min(a.n, len(verses))} verse(s) to read now; {len(verses)} in {a.what} still without a reading.\n")
        print(WORDS_HOWTO.replace("{work}", a.what))
    elif a.action == "import":
        if not a.what:
            raise SystemExit("which work? e.g. uv run librarian words import ET-0002")
        by = f"Claude (AI reading, in {cfgmod.load().operator or 'a volunteer'}'s session)"
        ok, bad = 0, 0
        for d in sorted((todo_root / a.what).glob("*")):
            res, vf = d / "result.json", d / "verse.json"
            if not res.exists():
                continue
            v = json.loads(vf.read_text(encoding="utf-8"))
            unit = {"id": v["id"], "work": v["work"], "iast": v["iast"]}
            try:
                reading = json.loads(res.read_text(encoding="utf-8"))
                if srv:
                    remote.call(srv, "/api/librarian/words", a.token, body={"unit": v["id"], "reading": reading, "by": by})
                else:
                    words.put(unit, reading, by)
                for f in d.iterdir():
                    f.unlink()
                d.rmdir()
                ok += 1
            except (ValueError, json.JSONDecodeError, SystemExit) as e:
                bad += 1
                print(f"{v['id']}: not imported: {e}")
        print(f"{ok} reading(s) imported{' to ' + srv if srv else ''}" + (f"; {bad} refused (fix result.json and import again)" if bad else ""))
    elif a.action == "push":                            # this machine's readings → the team's server
        if not srv:
            raise SystemExit("push sends readings to the team's server: uv run librarian --hosted words push [work]")
        for w in ([a.what] if a.what else words.works_read()):
            r = remote.call(srv, "/api/librarian/words/merge", a.token, body={"work": w, "records": words.of_work(w)})
            print(f"{w}: {r['added']} added, {r['updated']} updated, {r['kept']} kept on the server"
                  + (f"; differently checked there, kept as checked there: {', '.join(r['conflicts'])}" if r["conflicts"] else "")
                  + (f"; refused (don't spell the verse there): {', '.join(r['invalid'])}" if r["invalid"] else ""))
    elif a.action == "show":
        u = store.get(a.what or "", context=0)
        if not u:
            raise SystemExit("no such passage")
        print(json.dumps({"scan": words.scan(u.get("iast") or ""), "reading": words.get(u["work"], u["id"])}, ensure_ascii=False, indent=1))
    elif a.action == "check":
        u = store.get(a.what or "", context=0)
        if not u:
            raise SystemExit("no such passage")
        r = words.check(u["work"], u["id"], cfgmod.load().operator or "someone")
        print(f"{u['id']}: checked by {r['checked_by']}")
    else:
        idx = words.root_index()
        if a.what:
            for o in idx.get(words.root_key(a.what), []):
                print(f"{o['unit']}  {o['surface']}  ({o.get('form') or ''}) {o.get('gloss') or ''}")
        else:
            for r_, occ in sorted(idx.items(), key=lambda kv: -len(kv[1])):
                print(f"{r_:12} {len(occ):4}  {occ[0].get('sense') or ''}")


def _verses(work: str) -> list[dict]:
    """Every Sanskrit root-text verse of a work, in reading order."""
    from . import audio

    _first_unit(work)                                  # says which work is missing, in the command line's words
    return audio.verses(work)


def _audio(a, srv: str | None) -> None:
    """Recordings by the local AI voice: what's left to read, and sending them to the team's server."""
    import base64

    from . import audio, remote

    if a.action == "serve":                       # the server's voice service (launchd: org.agamamancha.voice)
        from pathlib import Path as _P

        script = _P(__file__).resolve().parents[2] / "scripts" / "voice" / "read_aloud.py"
        try:
            audio.serve(script, log=lambda m: print(m, flush=True))
        except KeyboardInterrupt:
            print("stopped")
        return
    if a.action == "todo":
        if not a.what:
            raise SystemExit("which work? e.g. uv run librarian audio todo ET-0002")
        have = audio.of_work(a.what)
        verses = [u for u in _verses(a.what) if u["id"] not in have or audio.stale(have[u["id"]], u)]
        todo = audio.audio_dir() / "todo" / f"{a.what}.json"
        todo.parent.mkdir(parents=True, exist_ok=True)
        todo.write_text(json.dumps({"audio_dir": str(audio.audio_dir()), "verses": [
            {"id": u["id"], "work": u["work"], "iast": u["iast"], "speak": audio.spoken_text(u["text"])} for u in verses[: a.n]]},
            ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{min(a.n, len(verses))} of {len(verses)} verse(s) of {a.what} without a recording listed in {todo}\n"
              f"Read them aloud (a local voice; its own environment, ~3.5 GB model the first time):\n"
              f"  uv run scripts/voice/read_aloud.py {todo}")
    elif a.action == "push":
        if not srv:
            raise SystemExit("push sends recordings to the team's server: uv run librarian --hosted audio push [work]")
        for w in ([a.what] if a.what else audio.works_recorded()):
            n = bad = 0
            for uid, m in audio.of_work(w).items():
                try:
                    remote.call(srv, "/api/librarian/audio", a.token, body={
                        "unit": uid, "meta": m, "data": base64.b64encode(audio.paths(uid)[0].read_bytes()).decode()})
                    n += 1
                except SystemExit as e:
                    bad += 1
                    print(f"{uid}: not sent ({e})")
            print(f"{w}: {n} recording(s) sent to {srv}" + (f", {bad} refused" if bad else ""))
    else:
        if not a.what:
            raise SystemExit("which work?")
        have, verses = audio.of_work(a.what), _verses(a.what)
        by = {}
        for m in have.values():
            by[m.get("status", "ai")] = by.get(m.get("status", "ai"), 0) + 1
        print(f"{a.what}: {len(have)} of {len(verses)} verses recorded ({', '.join(f'{v} {k}' for k, v in by.items()) or 'none'})")


def _first_unit(work: str) -> str:
    from . import store

    for w in store.catalog():
        if w["id"] == work:
            return w["first"]
    raise SystemExit(f"no work {work!r} in the library (uv run librarian works)")


def print_study_question(srv: str, r: dict) -> None:
    """Print a reader's study question from a hosted server (`study wait`, `amocr listen`), with its passage."""
    m = r["message"]
    print(f"question {m['id']}{' about ' + m['unit'] if m.get('unit') else ''} (from {m.get('by', '?')} on {srv}):\n  {m['text']}\n")
    if m.get("quote"):
        print(f"the words they selected (the question is about these):\n  «{m['quote']}»\n")
    for n in m.get("notes") or []:
        print("their own note on this passage (theirs, shared by their choice; not library text, never cite it):\n  "
              + (f"on «{n['quote']}»: " if n.get("quote") else "") + n["text"] + "\n")
    u = r.get("context")
    if u:
        print(f"the passage: {u['id']} ({u['title']}, {u['status']})\n  {u['text']}\n  {u.get('iast') or ''}")
        for c in u.get("commentary", [])[:4]:
            print(f"  commentary {c['id']}: {c['text'][:300]}")
        print(f"  neighbours: {', '.join(u.get('neighbours', []))}")
    print("\nAnswer only from the library (librarian --server … get/search), quote the original with a translation, "
          f"and cite every passage:\n  uv run librarian --hosted study reply {m['id']} --text \"...\" --cite <unit id> …\nthen wait again.")


def _remote(a, srv: str) -> None:
    """The same commands against a hosted server: every request goes out from this machine."""
    import time

    from . import remote

    if a.cmd == "search":
        q = {"q": a.query, "k": a.k, "work": a.work or "", "layer": a.layer or ""}
        for u in remote.call(srv, "/api/librarian/search", a.token, query=q):
            how = ", ".join(f"{x} #{v}" for x, v in (u.get("found_by") or {}).items())
            print(f"{u['id']}  [{u['title']}, {u['status']}; {how}]\n   {u['text'][:160]}\n   {(u.get('iast') or '')[:160]}")
    elif a.cmd == "get":
        print(json.dumps(remote.call(srv, "/api/librarian/unit", a.token, query={"id": a.id}), ensure_ascii=False, indent=1))
    elif a.action == "wait":
        end = time.time() + a.timeout
        while time.time() < end:
            r = remote.call_waiting(srv, "/api/librarian/study/next", a.token, query={"timeout": 25}, timeout=60)
            if not r.get("message"):
                continue
            return print_study_question(srv, r)
        print("no question yet (timed out); wait again")
        raise SystemExit(3)
    elif a.action == "reply":
        if not (a.msg and a.text):
            raise SystemExit("reply needs the message id and --text")
        r = remote.call(srv, "/api/librarian/study/reply", a.token, body={"reply_to": a.msg, "text": a.text, "cites": a.cite or []})
        print(f"replied ({r['id']}) to {srv}, citing {len(r.get('cites', []))} passage(s)")
    else:
        raise SystemExit("study show isn't available against a server; open the panel in the app")

