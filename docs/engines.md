# Engines: reading the scans, and the AI the project uses

What reads the scans, what checks and helps, and what was measured and set aside. Every reading is kept
side by side (`pages/NNNN/ocr/<engine>.json`), so engines can be compared in the viewer and scored
against validated pages with `amocr eval`. Measurements below are on the Mālinīvijayottara (Hindi
commentary edition) unless they say otherwise. Why each job is done by the tool that does it:
[tradeoffs.md](tradeoffs.md).

| | Runs | Cost | Speed (Mac Studio, M4 Max) | Role |
|---|---|---|---|---|
| **Tesseract** | anywhere | free | ~1 s a page | the baseline reading; its line boxes place Surya's lines |
| **Surya 2.5** | members' computers (a GPU) | free (see its licence) | ~11 s a page | the reading proofreaders start from |
| **Claude** (review) | a member's own Claude Code session | the member's Claude plan | minutes a page, in batches of ~10 | checks every line of Surya's reading against its image |
| **Free checks** | the server | free | instant | suspect lines, learned fixes, another edition |
| **Kraken** (HTR) | the server's Mac, or a member's computer | free | | a manuscript's own models: where its lines are, and a first reading |
| **Local AI** (`muse-glimmer-1.5:30b-nvfp4`, else `qwen4:35b-a3b-nvfp4` or `qwen3.8:27b-mlx`) | the server's Mac, or a member's computer (Ollama) | free | ~2 s an edit | makes the edits a proofreader describes |
| **Claude** (words, study) | a member's own session | the member's plan | | word-by-word readings; study answers |
| **Local voice** (Indic Parler-TTS) | a member's computer | free | ~8 s a verse | reads verses aloud |

On p231, against Claude's reading: Tesseract differs by 6.4% of characters, Surya by 1.1% (Claude's
reading isn't validated, so these aren't error rates; measure on validated pages before relying on them).

## Claude review mode

When Surya is installed, `amocr claude-next` prepares **review** packets by
default: the page's lines as numbered images, plus Surya's reading under the
same numbers. Claude checks every line against its image and writes only the
corrections, instead of transcribing the whole page again. The import applies
them to Surya's lines, so the result keeps a box on the scan for every line.

Measured on p231 of the Mālinī: review mode made 5 corrections (footnote markers, one consonant, two
words) and used about half the tokens of a whole-page reading, almost all of it in what Claude writes.
`--mode bands` reads the page as overlapping strips and writes the whole page instead.

### Screen mode

`--mode screen` goes further: Claude first reads only Surya's text and flags
lines that may be misread, then `amocr claude-check` builds images of just those
lines (plus lines where Tesseract disagrees a lot) for Claude to correct.

Compared with a full review on pages 232–235 of the Mālinī (Claude did both; measured against Claude's
own full review, not yet validated text):

| | Full review | Screen |
|---|---|---|
| Lines checked against an image | 120 of 120 | 52 of 120 (41 flagged from the text, 11 by Tesseract) |
| Corrections found | 30 | 28 |
| Image tokens, 4 pages | ~17,700 | ~8,400 |
| Text read | each page once | each page once, plus the check list |

The two misses are the expected blind spot, readings that look valid as text:
a dropped द in a verse (तद्वद्वादश for printed तद्वद्द्वादश) and सांचा for
printed साँचा. In total, screen mode used roughly a quarter fewer tokens per page
than a full review. It isn't the default: verses need every line checked.

In this typeface ी often looks like ो (भो, सकतो, शरोर). Surya sometimes reads
the intended ी and sometimes the shape; proofreaders should expect this.

Surya-derived text is still Surya output for licence purposes (see below).

## Suspect lines: what to check first (free)

`amocr suspects <book>` scores every line from the text alone, with no Claude and no
tokens:

| Signal | What it looks for |
|---|---|
| look-alike | a word that is rare in this book while a look-alike of it is common (देवो/देवी, बादि/आदि, अमराचित/अमरार्चित), whole words first, then a character model trained on the book's own text (catches compounds) |
| metre | a verse line with the wrong syllable count |
| context | a common word whose look-alike is also common (को/की, हो/ही, भो/भी): the next word decides, e.g. "की तरह" is far more usual in the book than "को तरह" |
| verse number | a verse number out of sequence |
| Tesseract | Tesseract reads the same line differently |
| rare | a word that occurs once and looks unusual for this book |

**Which letters look alike depends on the typeface**, so nothing is built in. Each
book has a profile (`amocr profile <book>`) with its look-alike pairs and metre,
and pairs people correct at least twice are learned automatically. A new book
starts with the general signals only.

Measured on 10 corrected pages of the Mālinī (283 lines, 47 corrections): score ≥ 2 flags 177 lines and
catches 42 of the 47; score ≥ 3 (look-alike, context, verse number) flags far fewer but catches only
about a third. The misses are valid-looking words (सौफ for सौंफ, सांचा for साँचा, कलाशों for कलाओं, बाब for
आज, योगमागियों for योगमार्गियों) and footnote markers. So the confident look-alikes make good suggested
fixes (`--add-rules`; they show on their pages in Proofread), score ≥ 2 marks where to look first, and
nothing replaces reading every line. Measure again on each new book (`amocr suspects <book> --eval`).

**In Proofread** the same scores are shown as you type (the `structure` call scores the
text being edited): lines scoring 2 or more are orange, darker at 4 and 6, with the score
beside the line's tag, the suspect words underlined and the reasons for the current line
under the text. The book's word counts are reused for five minutes, so a page scores in
milliseconds. Tesseract's reading is compared only while the page's lines still match the
engine's line for line.

## Another edition as a free cross-check

When another edition of a book's root text exists as an e-text (GRETIL, Muktabodha …),
`amocr reference <book> add <file> --name GRETIL --url … --licence …` stores it with the book
(`data/works/<book>/reference/`, never in the repo: these texts have their own licences). From
then on Proofread compares every verse line with the closest half-verse of the reference,
letter by letter, ignoring what is only spelling (spaces, sandhi spacing, punctuation, one
sign for all nasals), and lists the differences with the other warnings. `amocr reference
<book> check [--pages]` lists them for a range. No Claude, no tokens.

On the Mālinī (GRETIL: Vasudeva's critical edition for chapters 1–4, 7, 11–17, the 1922 Kashmir
Series edition for the rest), pp. 231–235: of the 12 verse lines Opus corrected, the cross-check
flagged 11; it also flagged two lines Opus left wrong (इन्द्रनोल for इन्द्रनील, the typeface's
ो-for-ी). Other flags are real differences between editions (अशुद्धान् / āśugān). A difference
is a place to look at the print, never a correction: the book is transcribed as printed, and
where the print itself is probably a misprint (मुहूर्तादित्य for मुहूर्तादेत्य), that goes in
the page note.

## Book brief and glossary

`amocr brief <book> --sources --pages …` collects, cheaply, what Claude needs to
write a short brief of a book: its structure found from the text (front matter,
contents, chapter starts and colophons, indexes), its most frequent words, and the
text of the pages you choose (title pages, introduction, contents). Claude reads
that once (about 15,000 tokens for the Mālinī, against 300,000+ to read the
whole book) and writes `data/works/<book>/brief.md` and `glossary.json`.

- `amocr chat wait` points Claude to the brief before it checks lines.
- Glossary terms count as well-known words in `amocr suspects`.
- The viewer's chat panel links to the brief for proofreaders.

Both files quote the book, so they live in `data/` and are never committed.

## A book's languages: which Tesseract models read it

Each book records its languages, and every Tesseract reading of it uses those models: `amocr
ocr`, `amocr claude-next`, and OCR workers taking its pages from a server's queue (each job carries
them). Surya reads any script by itself, but it places its lines with Tesseract's boxes, read with the
same models. The models are in the reading's label (`tesseract-san+hin+eng-psm3-…`).

| Book | Languages | Tesseract |
|---|---|---|
| Devanagari only (the default) | `san hin` | `-l san+hin` |
| English, or Sanskrit in IAST | `eng` | `-l eng` |
| Devanagari with English commentary or translation | `san hin eng` | `-l san+hin+eng` |

A fetched book gets them from the scripts its inventory saw on sample pages, and from "English" or
"translation" in its title. Check or change them with `uv run amocr languages <book>` /
`uv run amocr languages <book> san hin eng`; on a server, queue the book again for new readings.

Why not always all three: on 7 proofread Devanagari pages of the Mālinī, `san+hin+eng` reads worse
than `san+hin` (mean CER 0.145 against 0.125) and takes half as long again (1.5 s a page against 1.0);
on an English line, `san+hin` reads nothing right (CER 1.00), while `eng` and `san+hin+eng` read it
perfectly. So English is added only where the book has it. The team's searchable PDFs, made with
`ocrmypdf -l iast+eng+san`, show the same effect on a Hindi-commentary page: 13.7% character errors
against 5.7% with `san+hin` (one page, so a signal), the `eng`/`iast` models turning Hindi words into
Latin junk. Those PDFs stay as they are; Agama Mancha's own readings sit beside them.

## Surya

### Install (optional)

```
uv sync --extra surya
```

Surya runs its model through a local inference server that it starts and stops
by itself for each run. Nothing is exposed to the network, and nobody else
connects to it.

- **Mac with Apple Silicon:** uses `llama-server` with Metal. It comes with
  Ollama, or `brew install llama.cpp`.
- **Linux with an NVIDIA GPU:** uses vLLM.
- **Windows with an NVIDIA GPU:** `llama-server` with CUDA (untested).
- **No usable GPU:** `llama-server` on the CPU works but is much slower.

The model (about 1.5 GB) downloads on first use into `~/.cache/huggingface`.

### Run

```
uv run amocr ocr <book> --engine surya              # every page
uv run amocr ocr <book> --engine surya --pages 51-60
```

On the team's server, Surya runs on members' computers through the OCR queue (`amocr helpers`;
[hosted-server.md](hosted-server.md)); nobody else needs Surya or a GPU.

### Positions and structure

Every Surya line has its own box on the scan, and every word has one too: they
come from Tesseract's word boxes, matched to Surya's words character by
character. Where Tesseract found nothing, the box is estimated and marked
`"box": "estimated"`. On six pages of the Mālinī, every line had its own Tesseract box, and 3 of
1,911 words were estimated.

Each line also says what it is: `header`, `verse` (with the `verse` number it
belongs to; a half-verse at the bottom of a page has none), `commentary` (with
the verses it `explains`, from its closing `॥ ३५-३६ ॥`), `footnote` or
`signature`. Surya labels headers and footnotes itself; verse versus commentary
is decided by rule: lines ending in daṇḍas and no Hindi words. Claude's review
can correct any of them.

### How the output is shaped

Surya reads the whole page and returns blocks (header, verses, commentary,
footnotes) in reading order, with footnote markers as plain digits. Verses keep
their printed line breaks; prose paragraphs come back as one long line, so
amocr splits each paragraph again along Tesseract's line boxes inside the same
block. That keeps one printed line per line (the proofreading convention) and
gives each line a box on the scan for the viewer. Where line counts can't be
matched, the block's height is shared out evenly among its lines.

On a tilted page Tesseract often reads one printed line as two pieces, the right one
higher or lower than the left. amocr measures the page's tilt and joins such pieces before it
matches them. A dark scan edge that Tesseract takes for a word as tall as the page is ignored.

**Tables** (a word-by-word gloss, say) come out as their printed lines: on each, what is
printed there of every cell, left to right, with a space between. A meaning that runs on
is a line of its own. amocr works out which of Tesseract's words belong to which column by
comparing them with Surya's cells. Pages read before 1 January 2027 have their cells run
together; reading them again (`amocr ocr <book> --engine surya --pages … --force`) fixes them.

Known weak spots: occasional single-character misreads in
verses, and footnote markers that can be missing or misnumbered. Hyphenated
words broken across printed lines come back joined.

### Licence: read before using Surya on a book

Checked against the
[repository](https://github.com/datalab-to/surya) and its
[`MODEL_LICENSE`](https://github.com/datalab-to/surya/blob/master/MODEL_LICENSE).
This is a summary, not legal advice.

- **Code:** Apache-2.0. amocr only calls Surya as a separately installed
  optional package and doesn't copy or modify its code, which this repo's MIT
  licence is fine with.
- **Model weights:** "AI Pubs Open RAIL-M License (Modified)". It applies to
  whoever runs the model, and it has terms that matter for a library:
  - **Who may use it free:** the commercial limits apply to anyone (or their
    employer or affiliated entity) with more than $5M revenue or funding in
    the prior year, unless the use is limited to personal use or research. A
    volunteer library with no revenue is under that limit. It's unclear how
    "your employer" applies to volunteers who work for large companies.
  - **Competitors:** no use by anyone offering a product or service that
    competes with Datalab's (they sell OCR and document conversion).
  - **Attribution (section 7):** "in connection with any Output", give credit
    to the licensor, link to the model and include a copy of the licence.
  - **Share-alike (section 8):** the licence must be applied "to the Output and
    any derivatives, changes or improvements to or of the Output". Read
    literally, text that starts from Surya's reading, proofread or not, would
    have to be published under this licence, with its use restrictions.
  - **Output rights (section 6):** Datalab claims no rights in the output.

**Agama Mancha's material is for Vimarsha's internal use only.** Vimarsha is a non-profit, well under
the licence's $5M limits, and nothing is distributed, so Surya can be used. Keep the attribution (the `engine` and
`engine_version` recorded with every reading do that) and revisit this if the
material is ever to be shared outside Vimarsha.

**Background, should outside publication ever be considered:** the
share-alike clause may conflict with how the library wants to license its texts
(for example public domain or a Creative Commons licence). Options: accept the
licence for Surya-derived text, use Surya only as a private aid and publish
text proofread from another engine's reading, or ask Datalab
(hi@datalab.to) how the clauses apply to a non-commercial digital library.
Until then, Surya results stay internal to Vimarsha.

## Manuscripts: a model for the scribe's hand (Kraken)

No engine reads an old manuscript hand. Tesseract and Surya know printed Devanagari; the published
Nepal Script model (Nakarmi et al., LREC 2026) was tried on the *Nityāhnikatilaka* (NGMPP A 41/11) and
read nothing recognisable. So a manuscript gets **its own model**, trained on the pages people have
transcribed, which then gives a first reading of the rest (`htr-vNNN` in Proofreading).

- **Kraken** (Apache-2.0, the engine behind eScriptorium) trains and reads. It runs in its own
  environment (`uv run --isolated --with kraken==7.3`, started by `amocr`), so its pinned dependencies
  never change the project's; nothing to install by hand.
- **Lines:** in order of trust, the lines a person confirmed in Proofread (Lines); else the book's own
  **line model** (Kraken's line model fine-tuned on confirmed exposures, `amocr htr <book> segtrain`,
  its fragments of one line joined across string holes); else the ink profile (`amocr/htr_worker.py`).
  A line photographed at a slant (leaves often lie askew on the film, a line drifting by half a line
  to a whole line across the leaf) has a slanted box, `[x0, y0, x1, y1, dy]`; its image is sheared
  level before training or reading. Proposed lines (`amocr htr <book> propose`, from lines counted per
  leaf) are only a start for Lines and are never used until a person confirms them.
  Kraken's ready-made line model, trained mostly on European manuscripts, missed or misplaced many
  palm-leaf lines (2 of 8 on one exposure); fine-tuned on 7 pages of a Pracalit manuscript it found
  22 of 24 lines on pages it never saw.
- **The base model** starts from Alexander O'Neill's *Pracalit for Sanskrit and Newar MSS, 16th to
  19th C.* ground truth (SOAS, [Zenodo 10.5281/zenodo.6967421](https://doi.org/10.5281/zenodo.6967421),
  **CC BY 4.0**: credit the author), 3,182 lines converted from Newa to Devanagari letter for letter by
  their Unicode names. It already knows the script family; the book's model fine-tunes it.
- **Measured, not assumed:** each model is checked on whole pages it never saw, and its character
  error rate is kept with it (`model.json`) and printed when it reads.
- Models, line images and the Pracalit data stay in `data/htr/` and `data/works/<book>/htr/`, never in
  git. Everything runs on this machine: no page leaves it.

The steps are in [coordinator-guide.md](coordinator-guide.md), "Manuscripts: a model for the scribe's hand".

## Cheaper Claude models: tested, not used

Could Sonnet or Haiku, run as a subagent in the volunteer's own Claude Code session, check
lines more cheaply than Opus? Same task as review mode (numbered line sheets plus Surya's
reading), ten Mālinī pages (pp. 1, 8, 10, 11, 15 and 231–235), 284 lines:

| | Sonnet | Haiku |
|---|---|---|
| Lines Opus corrected on pp. 231–235 (33): same fix | 24 | 7 |
| Lines Opus left alone (118): changed anyway | 9 | 3 |
| Tokens per page in this test | ~12k | ~15k |

Agreement with Opus is not accuracy. Against the person-saved pages the models "broke"
many lines, but most of those were the saved text keeping Surya's ो-for-ी and बा-for-आ
look-alikes, so those pages (not yet verified) can't settle it. Provisional reading: Haiku
misses too much; Sonnet finds most of what Opus finds but also normalises spellings
(मां → माँ), so its output could only ever be suggestions. To be rescored once the pages
are verified.

## Local AI: what it does, and what it doesn't

**It makes edits a person describes.** In Proofread, a proofreader selects lines and says what to change
("the marker after योगी is २", "remove the quotes"); a local model (through Ollama on the server's Mac, or
on a member's computer shared through `amocr helpers`) returns the edited lines as proposals. It never
looks at the scan or decides what's right; Claude never receives these requests.

It uses the first of these that Ollama has (`AMOCR_FIX_MODEL` pins another), measured on 12
instructions (December 2026: footnote marker, quotes, a line to delete, a word, a Hindi instruction,
daṇḍas, Devanagari verse number, a line cut short, two lines at once, a printed misprint and an
anusvara to leave alone, and "fix it", which should change nothing), scored as exactly the expected
edits and nothing else. Each model was run three times on 31 December 2026 (M4 Max, Ollama 0.40.25):

| Model | Exact | Median per edit | Memory loaded | Licence |
|---|---|---|---|---|
| `muse-glimmer-1.5:30b-nvfp4` (Muse Glimmer 1.5; Ollama 0.40.25 or newer) | 12, 12, 12 / 12 | 2.3 s | 20 GB | Apache 2.0, with Meta's usage policy (not intended for under-18s) |
| `qwen4:35b-a3b-nvfp4` (Qwen4-35B-A3B, 3B active; NVFP4 runs on Apple Silicon through Ollama's MLX engine, Ollama 0.40.21 or newer) | 11, 12, 11 / 12 | 0.6 s | 26 GB | Apache 2.0 |
| `qwen3.8:27b-mlx` | 11, 12, 12 / 12 | 1.3 s | 24 GB | Apache 2.0 |

Qwen4's miss was leaving `||` unconverted when asked for proper daṇḍas; Qwen 3.8's was making a change when
told only "fix it". Both had made every edit exactly when first measured, so they stay as
fallbacks for machines without Muse; results can differ from run to run, so test a model more than once.

**Trying a new model** (models change often): `ollama pull <model>`, then
`uv run amocr local-ai test --model <model>` (repeat `--model` to compare; with none, it tests the listed
ones installed). It runs the 12 instructions (`amocr/local_ai_test.py`) through the Local AI's own prompt
and prints, per model, how many edits were exact and the median time. Only a model that makes every edit
exactly goes on the list (`fixer.PREFERRED`, in order of preference, by a pull request, with this table
updated); a machine then uses the first one on the list that its Ollama has.

**It doesn't read the scans.** As a checker of lines against their images, local vision models make the
text worse, replacing correct Sanskrit with plausible-looking wrong Sanskrit, the error proofreaders are
least likely to catch:

| Test | Model | Speed per line | Result |
|---|---|---|---|
| Line review like Claude's: each line's image, Surya's reading and the book's conventions (the 12 lines a proofreader fixed on pp. 1, 10, 11, and all of pp. 231–235) | Qwen 3.8 (27B) | ~2 s | made 9 of 45 needed fixes, broke 39 of 118 correct lines; character errors 0.86% → 2.24% |
| the same | Qwen3-VL 32B | 116–382 s | stopped after 2 lines: missed one fix, broke a correct footnote marker, replaced one misreading with another |
| Checking p231 line by line | Qwen3-VL 32B | ~80 s | "fixed" 7 of 26 correct lines (चूँ-चूँ → चं-चं, कृष्ण → कृण); of Surya's 5 real mistakes fixed none (3 wrong fixes, 2 missed); caught planted errors only where the word was a non-word |

So the scans are read by Surya, checked by Claude, and the text-only scorer chooses where to look.

## Word-by-word analysis: why Claude reads

Measured on the Vijñānabhairava's opening (p1, 1–6, p2), against Claude's readings (unchecked, so this is
agreement, not accuracy):

| | Spells the verse | Roots agreeing with Claude's | What goes wrong |
|---|---|---|---|
| `gemma4:31b` | 8 / 8 | 23 / 31 | invented roots (√may from -maya, √mu, "null"); √vid for bheda; anacka as "blind"; paratva as "inferiority" |
| `qwen3.8:27b` | 8 / 8 | 18 / 31 | √ad for adya, √mā for me, √ṛdh for ārūḍha; "full of the arrows of words" |
| `qwen3.6:35b` | 5 / 8 | 14 / 31 | drops or changes words |
| **vidyut** (rule-based; MIT, trained on the Digital Corpus of Sanskrit) | | 14 / 36 | vā as √vā "to blow", me as √mā; over-segments (rūpaṃ tattvato → rū upam tat tu at as); unknown tantric compounds |

Errors like these would teach roots wrongly, so Claude drafts the readings and people check them. vidyut
is still useful where it's right: as a free cross-check of Claude's roots (agreement raises confidence,
disagreement says where to look first) and for each root's entry in the Dhātupāṭha, which it carries.

## Reading aloud: the local voice

**AI4Bharat Indic Parler-TTS** (Apache-2.0; Sanskrit among its 18 languages), voice **"Aryan, slow"**
("Aryan speaks in a slow, calm and clear voice, reciting with a steady rhythm…"), run locally by
`scripts/voice/read_aloud.py` in its own environment. Chosen by listening to Vijñānabhairava 1: Aryan,
slow was right throughout; the Mac's Hindi voice (Lekha) and Parler's other described voices (a male
and a female voice reciting slowly) were not usable. Meta's MMS has no public Sanskrit voice;
AI4Bharat's IndicF5 has no Sanskrit. The model is gated on Hugging Face (accept its terms; free); the
script pins its code and overrides one dependency's protobuf cap, as tested.

