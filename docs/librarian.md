# The Librarian

The Librarian is where the library is read and studied: the team's assembled books and published
e-texts, searched together, read in context, and studied slowly, verse by verse, with every answer
traced to its source.

## What it holds

| Part | What it is |
|---|---|
| **Works** | the team's assembled books (`SL-` ids; Mālinī `SL-0001` with Miśra's Hindi commentary, status `draft` until validated) and published e-texts (`ET-` ids, status `edition`) |
| **Units** | passages `work/chapter/verse/layer`, in Devanagari with IAST: verses, sūtras, and each commentary as its own layer linked to what it explains; prose split near 400 words |
| **Index** | keyword search on IAST folded to plain letters, plus meaning search (bge-m3, through a local Ollama), merged by rank; ids and search text only: passages are always read from the library |
| **The librarian tool** | an MCP tool for Claude (`search`, `get_unit` with the commentary on a unit, `list_works`), whose instructions are the librarian's rules |

The e-texts on the team's server (December 2026); GRETIL's are licensed CC BY-NC-SA, Muktabodha's
CC BY-NC 4.0 (both non-commercial; internal use is fine). **Librarian → Works** always has the current list:

| Id | Work | Units |
|---|---|---|
| ET-0001 | Mālinīvijayottaratantra | 1,292 |
| ET-0002 | Vijñānabhairava | 174 |
| ET-0003 | Śivasūtra with Bhāskara's Vārttika | 833 |
| ET-0004 | Spandakārikā | 57 |
| ET-0005 | Tantrasāra | 46 (prose passages) |
| ET-0006 | Tantrāloka with Jayaratha's commentary | 5,901 |
| ET-0007 | Pratyabhijñāhṛdaya | 167 |
| ET-0008 | Īśvarapratyabhijñākārikā with Vṛtti | 372 |
| ET-0009 | Paramārthasāra | 105 |
| ET-0010 | Svacchandatantra | 3,680 |
| ET-0011 | Bodhapañcadaśikā | 17 |
| ET-0012 | Netratantra with Kṣemarāja's commentary (Muktabodha) | 2,441 |
| ET-0013 | Haṭhayogapradīpikā with the Jyotsnā (Muktabodha) | 1,215 |
| ET-0014 | Śivasaṃhitā (Muktabodha) | 526 |

E-texts and everything derived from them live in `data/` (and the team's shared drive), never in the
repository. Citations name the e-text's edition, which is not the team's printed copy.

### E-texts from the Muktabodha digital library

The Muktabodha Indological Research Institute (MIRI) publishes ~500 e-texts (Netratantra, Kubjikātantra,
Svacchandapaddhati, the Vijñānabhairava with the Kaumudī, the Haṭhayogapradīpikā with the Jyotsnā, the
Śivasaṃhitā …), many with their commentaries. **Licence:** Creative Commons BY-NC 4.0, non-commercial,
credit to MIRI (and to the Institut Français de Pondichéry for catalogue numbers I000##), and the version
used stated; the non-commercial condition covers AI use too ([their terms](https://muktabodha-digital-library.org/about)).
Each imported work records all of this, with the download date.

**Librarian → Works → Import e-texts → From the Muktabodha digital library:** search the catalogue,
**Preview** a text (how it splits: chapters, root verses and commentary passages, samples, and a check of
how far the root verses follow on from each other), then import it **with root text and commentary** or
**as plain passages**. The files are plain text whose structure differs from text to text, so the split
follows the text's own marks: `|| mūla ||` / `|| ṭīkā ||` sections, labelled paragraphs (`vṛti:`),
chapter-verse numbers (`|| 1-12 ||`), or the root text's running numbering, with chapter headings
(*prathamo'dhikāraḥ*, *dvitīyopadeśaḥ* …); page and folio marks are kept beside the passages. When the
check warns that the split looks unreliable (the Spandakārikā with three commentaries, the Vijñānabhairava
with the Kaumudī), import as plain passages: every stanza and paragraph in order, searchable and citable.
Many texts (often from a single manuscript) don't number their verses at all, only end them in `||`; the
preview says when a split would keep less than half the text, and a plain import then takes every stanza
as a passage numbered `q1`, `q2` … within its chapter, with the manuscript's folio marks beside them.
From a terminal: `uv run librarian muktabodha search netra`, `… preview M00038`, `… import M00038 [--plain]`.

## In the app

The **Librarian** page (in the title band, next to Library and Proofreading) has three tabs.

- **Works** lists every work with its id, kind, number of passages, source edition and licence; **Read**
  opens it. **Import e-texts** browses GRETIL's catalogue (about 800 TEI e-texts; search by title, in
  IAST or plain letters) with an *Import* button on each, or takes a TEI file you upload: it reads the
  file's structure into passages, adds the work and indexes its passages, in seconds. An imported e-text
  is a pinned snapshot, never edited: its checksum and fetch date are recorded, so citations stay
  stable, and an update at the source becomes a new import. Passage ids follow how a file marks its
  verses; unnumbered verses get placeholder ids (`q7`).
- **Search** finds passages in any language or script, filtered by work or layer, each with its work,
  id, status (`edition` or `draft`), printed pages and how it was found. *Context* opens the commentary
  on it and its neighbours; *Cite* gives its citation, pinned to its build (below).
  With hundreds of works, results show **at most 2 passages from one work**, so a few very large works
  (the Merutantra has 15,868 passages) don't fill the list; a search within one work has no limit. A
  question that **names a work** by title or author ("the Mālinīvijayottara", "Utpaladeva's vṛtti") is
  also searched within that work, whose passages may then take up to 5 places. On the 18 scored
  evaluation questions (drafts, December 2026): 11 found before the big import (14 works), 10 after it
  (513 works), 12 with these two changes.
- **Evaluation** is the yardstick for search: questions across the kinds people ask (lookup, concept,
  cross-language, commentary, not in the library), each with the passages that answer it. The owner
  corrects and approves the expected passages and runs the evaluation after each rebuild. The first
  baseline, on draft answers: 11 of 18 scored questions had a correct passage in the top 10 (lookup
  5/5, concept 3/5, cross-language 2/5, commentary 1/3).
  **Judge and compare** (at its top) evaluates without fixing answers in advance, as search engines are
  evaluated: the top results of the builds being compared are pooled, and each passage is judged once,
  blind (never which build found it): it **answers** the question (in any edition or work), is
  **related**, or **not** (keys 1, 2, 3). Judgments accumulate, so a new build or search change only needs
  its new passages judged. **Compare** scores each build on everything judged so far: questions with an
  answering passage in the top 10, nDCG (1 is the best possible order; answers count 2, related 1), how
  much of its top 10 is judged (below about 80%, judge more first), and which build did better on each
  question. Validators, coordinators and admins judge; a member's Claude can draft judgments (`uv run
  librarian [--hosted] judge next`, then `judge import`), shown as *AI draft* for a person to confirm or
  change, and counted or not (the *count AI drafts* switch). A person's judgment always wins over an AI
  one. A question's expected passages count as answering it. `librarian judge compare --builds
  current,build-…` prints the comparison.

### Reading

**Read in context** (on every passage) opens the whole chapter with the passage outlined and the
commentary where the edition puts it, and the previous and next chapters. The way back to the source:
for the team's printed books, *scan p. N* opens that page with the cited lines outlined on the scan; for
e-texts, the edition, its licence and a link to the source file. A reading can be shared as a link:
`/librarian#read=<passage id>`.

**Cite** (on every passage, in the reader and in search results) gives the citation as plain text and as
BibTeX, each with a Copy button: work, chapter and verse, pages, the passage id, **the build** it was
read in and its status then, the edition (for a manuscript, its repository and shelfmark), the link, and
the date. Builds are written once and never changed, so the link, `/librarian#read=<passage id>@v002`,
opens exactly the text that was cited, even after later builds; the reader then says which build it is
showing and links to the current one. E-texts are cited by their pinned copy (the start of its sha256).

**Look up a word, a phrase or a verse:** double-click any Sanskrit word (Devanagari or IAST) in the reader,
or in *Read with my notes*. To look up several words at once, select them (a *Look up these words* button
appears by the selection), or press **Look up words** under a passage for all of it: a list gives each word
as it reads, its grammar and the dictionaries' first two senses (in their order: the dictionary can't know
which the verse means), and the verse's own word-by-word reading where there is one; click a word for its
full entries. On a phone or tablet, press and hold a word (or drag the selection over several): *Look up this word* and
*Read with Claude* appear at the bottom of the screen.
Nothing is generated in advance: each lookup is made when it is asked for. A panel shows:

1. **The verse's own word-by-word reading** of that word, if it has one, and whether a person checked it.
2. **What the word is.** For an inflected form, its exact grammar from Pāṇini's rules (*jñānam*: nominative
   or accusative singular neuter of *jñāna*; *bhuñjīthāḥ*: optative middle 2nd person singular of √bhuj;
   *vyapadeṣṭum*: infinitive of vi + apa + √diś), keeping only the genders the dictionary gives the word.
   A compound is split into its members, undoing the sandhi at the joins (*cakrārūḍham* → cakra + ārūḍha);
   particles and pronouns joined by sandhi are separated (*cāsau* → ca + asau); a *cvi* form before √bhū
   or √kṛ reads as its stem (*antarmukhībhāvena* → antarmukha + bhāva, "by turning inward"); suffixes such
   as *-vat* and *-maya* stand as members (*śakrajālavat* → śakrajāla + vat). When a word can be read two
   ways, both are shown, the likelier first.
3. **Its meaning, from the dictionaries.** Each member with **Apte**'s numbered senses (concise, the
   classical usage), and **Monier-Williams**' full entries in a fold below; each links to its printed page.
   Where a dictionary has several entries spelled the same, the one whose word class fits the form comes
   first: *eva* as printed is the particle (*ind.* "just, only"), not the Vedic adjective *eva* "going";
   Apte's entries of another class are folded away as "other entries spelled …", and when Apte has none
   that fits (the particle *ca*), the panel says so and opens Monier-Williams instead.

**How the split is made.** Where the server runs it, **ByT5-Sanskrit** reads the word in its sentence (a
double-clicked word in its passage, a selection or verse as a whole) and says where words and compound
members divide, with each one's lemma and grammar: *vyapadeṣṭum* is the infinitive of vi-apa √diś,
*aśakyāsāv* is aśakya + asau, *kṣityādi* is kṣiti + ādi. It is a small model (0.6B parameters; Nehrdich,
Hellwig and Keutzer, EMNLP 2024, Apache-2.0) trained on the Digital Corpus of Sanskrit, and it runs on the
server itself: nothing is sent anywhere, so restricted books are read with it too. The panel labels its
reading *Read in its sentence (ByT5-Sanskrit)*. Each member it finds is then given the dictionary's own
headword, so a participle keeps its entry (*vijñeya*, "from √jñā"). Every meaning shown is still the
dictionaries' own: the model splits, it never says what a word means.

Beside it, and wherever ByT5 isn't running, the rule-based reading: forms and grammar from
[vidyut](https://github.com/ambuda-org/vidyut) (MIT), which generates Sanskrit by Pāṇini's rules, and a split
over Monier-Williams' own headwords, preferring the candidate with the larger entry (*ātman* over *ātmanā*).
Either split is a guess to check against the entries; a word that can't be reduced is said to be not found.

How well it does, on the 237 dictionary forms (compound members counted one by one) of the 18
Vijñānabhairava verses read word by word: with ByT5 reading in context, 78% of the readings' forms are found,
and 84% of the forms it gives are right; the rule-based reading alone finds 68% and gets 74% right. Most of
what remains is convention (whether *nādabindu* is one word or two) rather than error. The rules were tuned
on those same verses, so take the rule-based figure as an upper bound. Large general models were tested on
the same task in November and December 2026 (Qwen 3.x, Gemma 4, Qwen4): they invent roots and misread
exactly the hard words (*parāyāḥ* for *parāyana*), so they are not used here.

**Where each passage comes from.** Every passage carries its status: *draft* (machine reading or a first
transcription, not yet proofread), *proofread* (read against the scan by one person), *validated* (by two),
or *edition* (a published e-text, kept as fetched). For the team's books, a line under the passage gives
its pages and lines, who proofread and validated each page, whether a page was saved again after the
build the reader shows (the next build carries it), and a link to that page's **corrections** (every
change, who made it and how: Proofread → Corrections). The chapter's heading names the build.

### Study with Claude

**Study with Claude** (a button in the reader) opens a panel beside the text. The outlined passage is
the one a question is about (click another to move it), or select words to ask about exactly those; the
panel says which. Ask anything about it: a translation, a term, what the commentary says, where else the
idea appears. Your own Claude answers (through the Claude helper or Claude Code, on your plan; see the
[proofreading guide](proofreading-guide.md), "Working with Claude"), only from the library, quoting the
original with a translation and saying when it relies on unproofread text or when sources disagree.
Every passage it cites is a link that opens in the reader. It explains; it is not an authoritative
translation or a ruling on practice.

Your own notes on the passage go with a question only if you tick **include my notes on it**; otherwise
Claude never sees them.

**Read with Claude:** select a sūtra and its commentary (or any passage) and press **Read with Claude**
beside the selection, or in a *Look up words* list: the study panel opens on your selection with a request
filled in (word by word, compounds split, grammar and sense in context, then what the passage says and how
its argument runs). Change it if you like and ask. The answer is your own Claude's, made when you ask.
**Save to my notes**, under any of Claude's answers, keeps it as your private note on that passage, marked
*Claude's reading* with the question you asked (*edited* once you change it), so *Read with my notes* shows
the text and your kept readings together. The local AI was tried on the same request (Pratyabhijñāhṛdaya 15
with Kṣemarāja's commentary, December 2026): fluent, but it misread the key words (*ātmasāt* as *ātman + sat*,
a perfect tense; the covering *submerged* read as an immersion *into* it) and invented doctrine, so it is
not offered for this.

### Your notes and commentary

**✎ Notes** under any passage opens your notes on it; select words in the passage first to write about
exactly those (the note shows them). **Notes on this work**, beside the reader's title, holds notes on the
whole work. A number on the button says how many notes a passage has: yours, then `+` others' shared ones.

- **Private unless you share it.** A new note is seen by you alone. *Share with the team* shows it to
  other members under the passage, with your name and date; *Make private* takes it back. Only you can
  edit or delete your notes.
- **Never library text.** Notes sit beside a passage, marked as a member's note; they are not mixed with
  an edition or its commentaries, not searched, and not cited by Study with Claude.
- **Read with my notes** (in *My notes*, and in *Notes on this work*) shows a whole work as your
  commentary on it: the verses in order, chapter by chapter, with your notes under each and your notes on
  the whole work first, so you can check that it holds together. Add or edit notes there; tick *only
  passages with my notes* for just your commentary; **Print** it, or download it.
- **My notes** (a tab) lists all your notes by work, each linked to its passage, and **Download all**
  saves them as Markdown, each note with the verse it is on (the reader's *Notes on this work* downloads
  one work's).
- Notes live on the server in `data/library/notes/<member>.json` and in its encrypted backup; never in
  Proton's shared folder, never in git. On a viewer on your own computer they are in the same place
  there.

### Words: reading a verse slowly

Every Sanskrit verse has a **Words** button:

- **The scansion**, always there: each syllable light (⏑) or heavy (–), the syllables per half-verse,
  and the metre where its shape is plain (*anuṣṭubh (śloka)*). It is worked out by the code from the
  text itself, never by an AI.
- **The reading**, once a verse has been read: every word as printed (with sandhi), its form before
  sandhi, its stem, its **root** (dhātu) and what the root means, its grammar and its meaning; a
  compound's members on their own rows; the words in prose order (anvaya); a literal rendering; notes;
  and what isn't sure.
- **Roots** link to a page with every word from that root in the verses read so far, across texts
  (`#root=bhid`), each linked to its verse in context, under the root's entries in **Monier-Williams**.
- **MW** under a word's meaning opens Monier-Williams' entry for its lemma, with a link to the printed
  page: the dictionary's own words beside the reading, so a checker can compare them.
- A link straight to a verse's words: `#read=<passage id>&words`.

**Who reads them.** Claude drafts readings in a member's own Claude Code session ("read the next verses
of ET-0002 word by word"; `librarian words next`, then `import`). A reading must spell its verse letter
for letter (spaces and punctuation aside), or it is refused: nothing can be dropped, added or
"corrected". Every reading shows as an **AI reading** until people have checked it, with two pairs of
eyes as for pages:

- **Review** (validators, coordinators, admins): go through it word by word against the verse. If it's
  right as it stands, press **Reviewed: right as it is**; if not, **Edit** it (each word's form, stem,
  root and its sense, part of speech and form, meaning; a compound's members; the prose order, literal
  rendering, notes): it must still spell the verse letter for letter, and saving makes it *reviewed by
  you*.
- **Approve**: a second person, not the one who reviewed or edited it, goes through it again and presses
  **Approve**; it is then *checked*. Editing a checked reading sends it back to *reviewed*.
- **Comments** (anyone but readers), on the whole reading or one word ("devy: say it is devī before a
  vowel"); **ask Claude to redraft** sends the verse back to Claude with the comments (the next `words
  next` offers it first), and the redraft goes through review again. An AI draft never replaces a reading
  a person has reviewed unless a redraft was asked for, and every earlier version is kept.

**Librarian → Review** lists, per work, readings to review and to approve, redrafts asked for, and
recordings not yet listened to or flagged; a work opens its waiting verses, and **Next to review** opens
the first with its words and recording. Local models and a rule-based analyser were measured
for this and are not reliable enough ([engines](engines.md)).

### Listen: verses read aloud

Verses with a recording have **▶ Listen** beside **Words**. **▶ Listen to this chapter**, above the text,
plays every recorded verse in order, highlighting the one being read (in green) and keeping it in view;
**repeat each verse** (1×, 2×, 3×) is for absorbing the sound, with a short pause between readings.
Pause, Resume and Stop stay at the top while you scroll, and a verse's own ▶ Listen jumps there. On a phone,
one tap plays the whole chapter; a call pauses it, and Resume goes on from the same place. The voice is local: **AI4Bharat Indic
Parler-TTS** (Apache-2.0; Sanskrit is one of its languages), voice **"Aryan, slow"**, chosen by
listening. It runs on a member's computer (on the Mac Studio about 8 s a verse, 60 KB as AAC); nothing
is sent anywhere. It is an AI voice, not a teacher's recitation, and the reader says so. In the Words
panel, a validator (coordinator, admin) who has listened presses **Sounds right**; anyone but readers
can **Flag** it and say what's wrong. A recording can't be edited, so a flagged one gets **Record again**
(validators and up): the verse is read again with its work's next *Read aloud* run, and the new take
waits to be listened to like any other.

**Word starts** (in the reader's bar) puts the first part of each word in bold, as an anchor for the
eye: about 40% of the letters in IAST and English, the first syllable in Devanagari. It is a personal
choice, kept in your browser, and changes only how the text looks: copying, citing and selecting words
for *Study with Claude* use the text as it is. Some readers find it helps (people with ADHD or dyslexia
often say so); studies haven't found it makes reading faster on average, so it is off unless you turn
it on.

**From the app:** above a work in the Librarian, *Recorded by the AI voice: N of M verses*. Coordinators
and admins press **Read aloud** to have every verse without a recording read by the server's voice service
(docs/deploy-mac.md, "Reading aloud on the server's Mac"); the bar shows *reading now* and the time left,
and the recordings appear as they are made. The service writes them on the server, so no push is needed,
and `amocr sync` backs them up to Proton.

Making recordings on your own computer instead (the model, ~3.5 GB, downloads once from Hugging Face, after
accepting its terms on the model's page and signing in with `uvx --from huggingface_hub hf auth login`):

```sh
uv run librarian audio todo ET-0002            # the verses without a recording
uv run scripts/voice/read_aloud.py data/library/audio/todo/ET-0002.json   # its own environment
uv run librarian --hosted audio push           # to the team's server
uv run librarian audio status ET-0002
```

### Where readings and recordings live

Readings in `data/library/words/<work>.json`; recordings in `data/library/audio/<work>/` (an `.m4a` and a
`.json` per verse: voice, model, text, whether a person listened). Never in git: they derive from texts
whose licences travel with them. Made on a member's computer, they reach the server with
`librarian --hosted words push` / `audio push`, and Proton through the server's `amocr sync`, merged
verse by verse: a checked reading, or a recording a person listened to, is never replaced by an
unchecked copy; of two unchecked readings the newer wins.

## Running it

```sh
uv sync --extra librarian                  # LanceDB and the MCP library
ollama pull bge-m3                         # the meaning-search model (local)
uv run librarian ingest data/etexts/gretil/*.xml
uv run librarian build                     # the index (about 10 minutes for 15,000 units); or in the app below
uv run librarian search "spanda"           # or Devanagari, or English
uv run librarian get ET-0003/1/1/mula      # a sūtra with the vārttika on it
uv run --extra librarian amocr serve       # the app, with the Librarian page
```

**The dictionary.** Monier-Williams' *Sanskrit-English Dictionary* (1899), from the Cologne Digital
Sanskrit Dictionaries: digital edition © 2014 The Sanskrit Library and Thomas Malten, under CC BY-NC-SA 3.0
(non-commercial, credit, share-alike). It is not in this repository: each machine fetches it (about 10 MB,
indexed in a second into `data/library/dictionaries/mw.sqlite`):

```sh
uv run librarian dictionary fetch          # also Apte (CC BY-NC-SA, as MW) and vidyut's word forms (≈77 MB, MIT)
# ByT5-Sanskrit (optional, reads words in context): AMOCR_SEGMENTER=on and the segmenter extra
#   uv sync --extra librarian --extra segmenter   # torch + transformers; the model (2.3 GB) downloads once
uv run librarian dictionary show śakti     # or: dictionary root gam
uv run librarian dictionary word cakrārūḍham   # a word as printed: its possible splits
```

**Rebuilding the search index from the app:** Librarian → **Works** shows when the index was built, how
many passages and works it holds, and any works added since. Coordinators and admins press **Rebuild search
index**; the line shows the progress, and search keeps working on the old index until the new one is
complete (about 10 minutes for 15,000 passages; nearly two hours for the 456,000 of December 2026). An
imported e-text is added to the index by itself; a rebuild is for after proofread text is assembled, or a
change of model. Only one rebuild runs at a time, however it was started: while `librarian build` runs on
the server, the line shows it (with who started it and how far it has got) and the button refuses.

**The embedding model** (meaning search). Measured in December 2026 on the evaluation questions, by
meaning alone over 11,650 passages (the works holding the answers and 6,000 others), correct passage in
the top 10 / top 50: bge-m3 6/18 / 9/18 (80 passages a second); EmbeddingGemma 7/18 / 7/18;
Qwen3-Embedding 8B 10/18 / 12/18 (5 a second); **Qwen3-Embedding 4B 10/18 / 13/18 (8 a second, 2.5 GB)**,
chosen. Qwen3-Embedding gets a one-line instruction before each question (`index.PREFIXES`); passages are
embedded as they are. A full rebuild with it takes about 16 hours on the server.

**Changing the embedding model**: vectors from two models can't be compared,
so a new model takes effect only through a full rebuild. Set `AMOCR_EMBED_MODEL=<model>` in the server's
`server.env`, pull the model into Ollama, restart, and rebuild the index. Until the new build is swapped in,
searches and imported e-texts keep using the model the index in use was built with (its `build.json`
records it), so search keeps working; keep the old model in Ollama until then.

`librarian gretil search|import` imports from the command line. In Claude Code in this folder, the
`agama-librarian` MCP tool (`.mcp.json`) gives Claude `search`, `get_unit` and `list_works`; approve it
once when asked.

## Not there yet

- Work cards and a shared concept glossary (cross-language questions lean on meaning search until then).
- Sandhi splitting and lemmas in the search fields.
- Mapping verse numbers between GRETIL's Mālinī and the printed edition, so the Hindi commentary links
  to the GRETIL mūla.
- Passages to return to, and what a reader studied and how often ([plan](plan.md), "The study layers").
  Notes are there (above, "Your notes and commentary").
