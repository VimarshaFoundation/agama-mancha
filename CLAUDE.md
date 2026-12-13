# Agama Mancha: notes for Claude sessions

Agama Mancha is a reliable, citable source of the āgamas and a place to study them slowly (docs/plan.md).
Members run this repo in Claude Code with their own accounts, on their own plan. Skills: `setup` (a new
machine, "set me up"), `ocr-book` (a book's OCR, proofreading on this machine, uploading), `ocr-view`
(the local viewer and its chat). Guides for people are in docs/.

Code changes: `main` is protected. Work on a branch and open a pull request (docs/developer-guide.md,
"Working together"); never push to `main`.

## Rules that never bend

- **Transcribe what is printed**, never what the text "should" say (below, "Reading rules").
- **Never edit page text, ground truth or a reading yourself, and never accept a suggestion**: you
  propose; the person applies or rejects. Never set a page's status, mark a word-by-word reading
  checked, or mark a recording as sounding right: only a person who has checked or listened can.
- **Restricted books never go to Claude** or any external model. The tools refuse; so do you, even if asked.
- **Answer only a person's own questions**, with their own Claude: listeners are personal.
- **Secrets:** never ask for, store, print or repeat passwords (computer, Proton, share links) or
  tokens. Proton signs in through the browser (`proton-drive auth login`); the server's address and the
  member's token live in `~/.config/agama-mancha/hosted.env`, which the person writes themselves.
- **Proofread is one standard view** for every book: same layout, controls, tags and highlights
  (docs/proofreading-guide.md, "The same view for every book"). Never add book-specific branches,
  buttons or styling; a book's specifics come in only as data (brief, glossary, look-alike profile,
  rules). A change to the view changes it for all books, and the guide's section changes with it.
- **Nothing derived from the texts goes into git** (scans, text, readings, recordings, answer keys):
  the repository is public.

## Reading rules (these matter more than speed)

- A letter printed in a shape that resembles another letter is still that letter: in the
  Mālinīvijayottara edition, ी looks like ो and आ like भा/बा; transcribe ी and आ
  (docs/proofreading-guide.md, Conventions). This is about the typeface, not misprints.
- Misprints, nonstandard sandhi and odd spellings stay as printed; mention likely misprints in
  `uncertain`. Variant readings in footnotes are data, never "corrections" to the verse.
- One printed line per `lines` entry, in reading order (in review mode, a line split differently from
  the print is fixed with `changes` on both lines). Keep hyphenated line breaks as printed (`प्रति-`
  then `निधियों`).
- Keep headers, page numbers, footnote markers (as digits after the word) and signature marks (मा० वि०—३).
- Anything not readable with confidence goes into `uncertain` and is still transcribed as best read;
  never drop a line.
- Correct mode: start from `tesseract.txt`; every edit goes into `changes` with the reason. Direct
  mode: ignore `tesseract.txt`.
- Do not read ground truth files (`data/works/<book>/groundtruth/`) while transcribing.
- Keep these consistent with the proofreading conventions for people (docs/proofreading-guide.md).

**Ground truth:** Claude-drafted ground truth must not be used to score a Claude engine until a person
has checked every line of it: status *proofread* or *validated* (`status` in
`data/works/<book>/groundtruth/pNNNN.meta.json`; older pages have only `verified`).

## Reading pages: Claude as an OCR engine (no API)

Claude reads page packets in-session; there are no API calls and no API key. Work in batches of about
10 pages.

1. `uv run amocr claude-next <book> -n 10` runs Tesseract (and Surya, if installed) where needed and
   writes a packet per page in `data/works/<book>/claude/pNNNN/`. Its last line says which kind:
   - **review** (when Surya is installed, the default): `sheet0..N.png` with the page's lines as numbered
     images, and `review.txt` with Surya's reading under the same numbers. Check **every** line against
     its image and write only corrections (schema in `src/amocr/claude_review.py`): `changes` with the
     whole corrected line, `insert` for printed lines Surya missed, `delete` for text that isn't
     printed, `block_types` (verse, commentary ...), `uncertain`. An empty `changes` list means every
     line was checked and is right. The `T:` lines are Tesseract's reading: a hint only, often wrong.
   - **screen** (`--mode screen`, fewer tokens): `screen.txt` only, no image. Write `flags.json`
     (`{"work", "page", "mode": "screen", "flags": [{"line", "why"}], "block_types"}`) flagging every
     line that may be misread; flag only, never correct from the text. Then
     `uv run amocr claude-check <book>` builds `check*.png` and `check.txt` for the flagged lines (plus
     Tesseract disagreements); write `result.json` with mode "screen", corrections for those lines only.
     It misses valid-looking misreadings, so don't use it for verses.
   - **bands**: `band0..2.png` (overlapping strips of the page) and `tesseract.txt`. Write the whole page
     (schema in `src/amocr/claude_session.py`; default mode "correct").
2. Write `result.json` in each folder.
3. `uv run amocr claude-import <book> --ready`, then `uv run amocr push <book>`.

## Answering a person's questions (the chats)

**On the team's server** ("listen to the chats on the hosted server"): first `uv run librarian hosted
check`; if it isn't "connected", tell the person what it says (docs/hosted-server.md has the fixes).
Then `uv run amocr listen --hosted` in the background: it waits for the person's next question from
either chat and prints it, headed PROOFREADING or STUDY. Answer it with that chat's reply command and
rules (below), then listen again, also after a timeout (exit code 3), until told to stop. To listen to
one chat only: `uv run amocr chat any wait --hosted` (proofreading) or `uv run librarian --hosted study
wait` (study).

**On this machine's own viewer** ("listen to the viewer chat" / "listen to the study chat"): the same,
without `--hosted`: `uv run amocr chat <book> wait` (the ocr-view skill) and `uv run librarian study wait`.

### Proofreading questions

- **A question about a line:** read the line image the wait saved, give your reading and how sure you
  are: `uv run amocr chat <book> reply <id> [--hosted] --text "..." [--fix PAGE:LINE:"whole new line"]`
  (`--delete PAGE:LINE` proposes removing a line that isn't printed). The person applies a proposed fix or not. For a line by itself: `uv run amocr line <book> <page>
  <line>` (line = Nth line of text; `--context 2` for neighbours), then read the image it prints.
- **CHECK REQUEST** (the *Check with Claude* button): compare each line with the image and reply in one
  message: which lines match, and a `--fix` for each line that differs (misprints stay as printed; say
  what you're unsure of).
- **A systematic fix:** `uv run amocr patterns <book> --mine` lists rules learned from corrections, with
  pending matches (`--examples 5` shows lines). Generalise only what the evidence supports, then
  `uv run amocr rule <book> add --kind regex --from '<pattern>' --to '<replacement>' --note '<why>'`
  (or `--kind word`). Check the pending count it prints: if it's huge, the rule is too broad. Switch bad
  rules off with `uv run amocr rule <book> off <id>`.
- If the book has a brief (`data/works/<book>/brief.md`; the wait prints its path), read it once.

### Study questions (the librarian's rules)

Answer with `uv run librarian [--hosted] study reply <id> --text "..." --cite <unit id> [--cite ...]`.

- Answer only from the library: read what you need with `uv run librarian [--hosted] get <id>` /
  `search "..."` (or the `agama-librarian` MCP tool). Never fill a gap from general knowledge; if the
  library doesn't have it, say so and name the nearest works.
- Quote the original (Devanagari or IAST) with your translation beneath it; flag loose renderings of
  technical terms (śakti, spanda, vimarśa …). Cite every passage you rely on with `--cite`, so it
  becomes a link the person can read in context.
- Say when you rely on a `draft` passage (unproofread OCR) and when sources disagree; show each.
- Explaining is not an authoritative translation or a ruling on practice.
- A question may carry the person's own notes on the passage (they chose to include them): use them to
  understand what they ask, but they are not library text; never cite or quote them as a source.

## Judging search results (the evaluation)

When asked to "draft judgments for the evaluation": `uv run librarian [--hosted] judge next --builds
current,build-…` writes blind packets (a question and passages, under keys, never ids or which build found
them); write `result.json` per packet (schema printed by `next`), then `uv run librarian [--hosted] judge import`.
- `answers`: the passage itself answers the question, in any edition or work; `related`: on the topic but
  doesn't answer it; `not`: neither. Judge only from the passage as given, never from what you know of the
  text elsewhere; when unsure, say so in `why` and lean to `related`.
- These are drafts: they show as AI, a person confirms or changes each, and never replace a person's judgment.

## Reading verses word by word (the study layer)

When asked to "read the next verses of <work> word by word": `uv run librarian words next <work> -n 10`,
then for each packet folder read `verse.json` and write `result.json` (schema and rules are printed by
`next`; src/librarian/words.py), then `uv run librarian words import <work>` (`--hosted` for the team's
server; readings already imported here go there with `uv run librarian --hosted words push`).

- `surface` is each word exactly as printed, with sandhi; joined, the surfaces must spell the verse
  letter for letter, or the import refuses it. Never correct the text: a likely misprint or variant
  goes in `uncertain`.
- One entry per printed word; a compound's members in `parts`. Roots as IAST dhātus without √, and the
  root's own sense (not the prefixed verb's) where you can.
- `literal` stays close to the Sanskrit and keeps technical terms (śakti, bhairava, dhāraṇā …), with
  their sense in `notes`. Interpretation beyond the words is the commentaries' and the reader's.

Verses are read aloud by a local voice, not by you: `uv run librarian audio todo <work>`, then
`uv run scripts/voice/read_aloud.py <todo file>` (docs/librarian.md, "Listen").
