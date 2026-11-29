# The librarian: first end-to-end slice

The design doc's five layers, built thinly over the Trika core from published e-texts, so the whole
idea can be tested before the OCR of any book is finished. Everything runs on this machine; the only
Claude use is the session that asks the questions.

| Layer | What exists now |
|---|---|
| Library | 10 GRETIL e-texts as works `ET-0001`…`ET-0010` (provisional ids until the team's `SL-` list), units `work/chapter/verse/layer` in Devanagari with IAST, status `edition`; plus the assembled units of OCR'd books (Mālinī `SL-0001`, with Miśra's Hindi commentary, status `draft`) |
| Preprocessing | units from the editions' own structure: verses, sūtras, Bhāskara's vārttika and Utpala's vṛtti linked to what they explain, prose split near 400 words |
| Index | LanceDB: keyword search on IAST folded to plain letters plus bge-m3 meaning search (local Ollama), merged by rank fusion. Ids and search text only; passages are read from the library |
| Curation | not yet (work cards, concept glossary): the design builds it after the index |
| Librarian | an MCP tool for Claude Code: `search`, `get_unit` (with the commentary on a unit), `list_works`, with the design's grounding rules as its instructions |

## The Trika core

| Id | Work | Units |
|---|---|---|
| ET-0001 | Mālinīvijayottaratantra | 1,292 |
| ET-0002 | Vijñānabhairava | 174 |
| ET-0003 | Śivasūtra with Bhāskara's Vārttika | 833 |
| ET-0004 | Spandakārikā | 57 |
| ET-0005 | Tantrasāra | 46 (prose passages) |
| ET-0006 | Tantrāloka | 5,901 |
| ET-0007 | Pratyabhijñāhṛdaya | 167 |
| ET-0008 | Īśvarapratyabhijñākārikā with Vṛtti | 372 |
| ET-0009 | Paramārthasāra | 105 |
| ET-0010 | Svacchandatantra | 3,680 |

GRETIL's e-texts are licensed CC BY-NC-SA (non-commercial; internal use is fine); they live in
`data/etexts/` and `data/library/`, never in the repo. Citations name GRETIL's edition, which is not
the team's printed copy.

## Using it

```sh
uv sync --extra librarian                  # LanceDB and the MCP library
ollama pull bge-m3                         # the embedding model (local)
uv run librarian ingest data/etexts/gretil/*.xml
uv run librarian build                     # about 10 minutes for 15,000 units
uv run librarian search "spanda"           # or Devanagari, or English
uv run librarian get ET-0003/1/1/mula      # a sūtra with the vārttika on it
```

In Claude Code in this folder, the `agama-librarian` MCP tool (`.mcp.json`) gives Claude `search`,
`get_unit` and `list_works`; approve it once when asked. Ask a question and Claude answers from the
retrieved passages only, with citations.

## In the app

The **Librarian** page (next to Library and Proofreading; `amocr serve` started with
`uv run --extra librarian amocr serve`) has three tabs. (The **Library** page lists the team's PDFs on
the drive; the works the librarian can search, e-texts included, are under **Librarian → Works**.)

- **Works → Import e-texts** browses GRETIL's catalogue (about 800 TEI e-texts; search by title, in
  IAST or plain letters) with an *Import* button on each, or takes a TEI XML file you upload. An import
  downloads the file, reads its structure into passages, adds the work (`ET-` id) and indexes just its
  passages, in seconds (the Bodhapañcadaśikā: 2 s). `librarian gretil search|import` does the same.
  Passage ids depend on how a file marks its verses: unnumbered verses get placeholder ids (`q7`).
- **External texts stay external.** An imported e-text is a pinned snapshot of the source, never
  edited: its checksum and fetch date are recorded, the reader says where and when it came from, and
  it lives only in `data/` on this machine (never on the shared drive, never redistributed). The local
  copy is what keeps citations stable and lets the librarian work offline; an update at the source
  becomes a new import, so old citations still point at the words they cited.
- **Works → In the library** lists every work in the library (e-texts and OCR'd books) with its id, kind, number of
  passages, source edition and licence; **Read** opens it at the first chapter.

- **Search** reads passages in any language or script, filtered by work or layer, each with its
  work, id, status (`edition` or `draft`), printed pages, and how it was found; *Context* opens the
  commentary on it and its neighbours; *Copy citation* copies the passage with its id. Asking a
  question and getting a cited answer happens in Claude Code, through the MCP tool.
- **Read in context** (on every passage) opens the whole chapter with the cited passage outlined and
  the commentary where the edition puts it, with the previous and next chapters. The way back to the
  source: for the team's printed books, *scan p. N* opens that page in the viewer with the cited lines
  outlined on the scan; for e-texts, the edition and licence, and a link to the GRETIL file. A reading
  can be shared as a link: `/librarian#read=<unit id>`.
- **Study with Claude** (a button in the reader) opens a panel beside the text. The outlined passage
  is the one a question is about (on arrival, the cited one; click another to move the outline), or
  select words with the mouse to ask about exactly those; the panel says which, in words. Ask about it (a translation, a term, what the commentary says, where else the
  idea appears), and Claude answers from the library only, quoting the original with a translation;
  every passage it cites is a link that opens in the reader. As with the proofreading chat, the app
  can't call Claude: a Claude Code session in the project answers, after being asked to "listen to the
  study chat" (`librarian study wait` / `reply`; conversations in `data/library/study/`).
- **Evaluation** is the yardstick: 20 questions Claude drafted across the design's types (lookup,
  concept, cross-language, commentary, not in the library), each with the passages it thinks answer
  it. The owner corrects the expected unit ids (or *adds* one from the top results), approves or drops
  each question, and runs the evaluation after every rebuild (`uv run librarian eval` does the same).
  Questions and runs are in `data/library/eval/`.

First baseline (2026-11-25, unreviewed draft answers): 11 of 18 scored questions have a correct
passage in the top 10 (lookup 5/5, concept 3/5, cross-language 2/5, commentary 1/3). Some misses are
the draft answers being too narrow: for the vāyavī dhāraṇā the top result is Miśra's commentary on
13.34, a good answer the draft didn't list.

## Words: reading a verse slowly

For slow study (docs/plan.md, "Purpose"), every Sanskrit verse in the reader has a **Words** button:

- **The scansion**, always there: each syllable light (⏑) or heavy (–), the syllables per half-verse,
  and the metre where its shape is plain (*anuṣṭubh (śloka)*). It is worked out by the code from the
  text itself, never by the AI.
- **The reading**, once a verse has been read: every word as printed (with sandhi), its form before
  sandhi, its stem, its **root** (dhātu) and what the root means, its grammar, and its meaning; a
  compound's members on their own rows; the words **in prose order** (anvaya); a **literal** rendering;
  notes; and what isn't sure.
- **Roots** link to a page with every word from that root in the verses read so far, across texts
  (`#root=bhid`). In the Vijñānabhairava's opening questions, √bhid (to split, divide) is the commonest
  root: the Devī's doubt is about division and the partless.
- A link straight to a verse's words: `#read=<passage id>&words`.

**Who reads them.** Claude drafts readings in a volunteer's own Claude Code session, verse by verse:
`uv run librarian words next ET-0002 -n 10` writes a packet per verse, Claude writes its reading, and
`uv run librarian words import ET-0002` stores them (`--hosted` sends them to the team's server).
Readings made on a member's machine reach the team's server with `uv run librarian --hosted words push`
(every work they have read, or name one). The server keeps them in step with Proton through `amocr sync`:
they live in `<material folder>/library/words/<work>.json`, merged verse by verse, so a reading made on
one machine and checked on another comes together. A checked reading is never replaced by an unchecked
one; of two unchecked ones the newer wins; two different checked ones keep the server's and are
reported. A reading must spell its verse letter for letter (spaces and punctuation aside), or it is refused:
nothing can be dropped, added or "corrected". Every reading shows as **AI reading, unchecked** until a
member goes through it word by word and presses **Mark checked**. Readings are kept in
`data/library/words/<work>.json`, never in git: they derive from the texts, whose licences (GRETIL:
CC BY-NC-SA) travel with them.

Started 2026-11-28 with the Vijñānabhairava (ET-0002): the Devī's questions (p1, 1–6, p2) read.

## Listen: verses read aloud

Verses with a recording have **▶ Listen** beside **Words**. The voice is local AI: **AI4Bharat Indic
Parler-TTS** (Apache-2.0; Sanskrit is one of its languages), voice **"Aryan, slow"**, chosen by listening
to verse 1 of the Vijñānabhairava against other voices (the Mac's Hindi voice; other described voices),
which were not usable. It runs on a member's machine (the Mac Studio: about 8 s a verse, 60 KB as AAC);
nothing is sent anywhere. It is an AI voice, not a teacher's recitation, and the reader says so. In the
Words panel, a member who has listened can press **Sounds right**, or **Flag** and say what's wrong.

Making recordings (the model, ~3.5 GB, downloads once from Hugging Face: sign in with
`uvx --from huggingface_hub hf auth login` after accepting the model's terms on its page):

```sh
uv run librarian audio todo ET-0002            # the verses without a recording (or -n 50)
uv run scripts/voice/read_aloud.py data/library/audio/todo/ET-0002.json   # its own environment
uv run librarian --hosted audio push           # to the team's server
uv run librarian audio status ET-0002
```

Recordings are `data/library/audio/<work>/<verse>.m4a` with a `.json` beside each (voice, model, text,
whether a person listened); never in git; on Proton through `amocr sync` like the readings (one a person
listened to is never replaced by an unlistened copy).

## Not yet

- Work cards and the concept glossary (cross-language questions lean on meaning search until then).
- Sandhi splitting and lemmas in the search fields.
- The owner's review of the evaluation set (the answers are Claude's drafts until approved).
- Mapping verse numbers between GRETIL's Mālinī and the printed edition, so the Hindi commentary links
  to the GRETIL mūla.
