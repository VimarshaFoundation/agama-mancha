# Accuracy, cost and time: how we trade them

Every part of Agama Mancha balances three things: **accuracy** (the text exactly as printed; study aids
that don't teach wrongly), **cost** (money: Claude plans, servers) and **time** (people's hours above
all, then machines'). This document records the decisions and the evidence behind them, so they can be
revisited when the evidence changes. The measurements are in [engines.md](engines.md).

## The principles

1. **Accuracy is not traded away.** A reliable source is the first aim ([plan](plan.md)); a faster or
   cheaper method is only adopted if it doesn't lower the accuracy of what reaches the reader. Every
   page is checked by two people before it counts as done, whatever produced it.
2. **People's time is the scarcest resource.** Proofreaders and scholars are few. Machines and money
   are spent to point people at the lines that need them, never to replace their check.
3. **The cheapest reliable tool does each job.** In this order: plain code (exact, instant, free),
   local engines and models (free, on members' computers), Claude (on members' own plans), people.
   A job moves up the ladder only when the tool below it was measured and found not reliable enough.
4. **An AI's output is a proposal, labelled as AI and checked by people.** It is never used as if
   checked: not as the text, not as a reading, not to score another engine.
5. **Measure before deciding, and decide on validated text.** Agreement between two machines is not
   accuracy. Decisions below say what they rest on and when to measure again.
6. **Cost falls where it can't surprise anyone.** No shared API bills: each member's Claude runs on
   their own plan, and only for their own questions; shared work runs on local engines.

## Who does which job

| Job | Done by | Why not something cheaper | Why not something more expensive |
|---|---|---|---|
| Reading every page | **Surya**, on members' computers (Tesseract alongside) | Tesseract alone is much weaker on Sanskrit verses and conjuncts | Claude reading whole pages costs far more per page; Surya is close on the pages measured |
| Checking every line against the scan | **Claude** (review mode), in members' sessions | local vision models make the text worse (below) | people still check every line afterwards; Claude finds what they'd otherwise have to |
| Saying where to look | **plain code**: suspect scores, learned fixes, another edition | | Claude's screen mode reads only flagged lines, but misses valid-looking misreadings |
| Edits a proofreader describes | **Local AI** (`muse-glimmer-1.5:30b-nvfp4`, else `qwen4:35b-a3b-nvfp4` or `qwen3.8:27b-mlx`) | | Claude would cost a member's plan for a mechanical edit the local model gets right |
| Reading a manuscript | **people** type its first pages; **Kraken**, trained on them, reads the rest | no engine reads an old hand; the published Nepal Script model read nothing recognisable | |
| Where a manuscript's lines are | **Claude** counts them per leaf, **code** places them, **people** confirm; then the book's own line model | Kraken's ready-made line model missed palm-leaf lines | |
| The final word on every line | **two people** | | |
| Scansion and metre | **plain code** | | no AI: the syllables follow from the text exactly |
| Word-by-word readings | **Claude**, checked by people | local models and vidyut teach wrong roots (below) | |
| Reading aloud | **a local voice** (Parler-TTS) | | a person's recitation is the goal, recorded later; the AI voice is labelled meanwhile |
| Study answers | **each member's own Claude**, only from the library | a local model can't be trusted to quote and cite exactly | |

## The decisions

### Reading the scans

- **Surya is the reading proofreaders start from.** On p231, against Claude's reading, Tesseract
  differs by 6.4% of characters and Surya by 1.1%; Surya takes ~11 s a page on a Mac with Apple silicon
  (~1.5 h a 460-page book) and costs nothing. *Gave up:* Surya needs a GPU, so it runs on a few
  members' computers, and its model licence limits the text to Vimarsha's internal use (engines.md,
  "Licence"). *Revisit* before anything is published outside Vimarsha.
- **Tesseract still runs on every page**, though weaker: it places Surya's lines on the scan, its
  unsure lines are a signal, and it disagrees with Surya exactly where mistakes tend to be.
- **A book's Tesseract languages are only those it has.** Adding English to a Devanagari book reads
  worse (character errors 0.145 against 0.125) and 50% slower; leaving it out of an English book reads
  nothing right. *Cost:* a coordinator checks each book's languages before queuing it.
- **Members' computers (and the server's own Mac) do the OCR, not rented GPUs.** Free, and capacity grows with the team; pages are
  leased in batches so a stopped computer loses nothing. *Gave up:* speed depends on who is online.
  *Revisit* with a GPU rented by the hour, running the same worker, if the queue grows faster than members
  can read it.

### Checking the lines

- **Claude checks every line of Surya's reading against its image, writing only corrections**
  (review mode). Against reading the whole page, it uses about half the tokens and keeps every line's
  place on the scan. *Cost:* each page uses part of a member's plan; batches of 10 pages.
- **Screen mode is not the default.** Claude reads Surya's text first and looks only at lines it
  flags: about a quarter fewer tokens, and on pp. 232–235 it found 28 of the 30 corrections a full
  review found. The two it missed were readings that look valid as text (a dropped द; सांचा for साँचा),
  the hardest kind for people to catch too. *Rule:* never for verses, where every line must be seen.
- **Cheaper Claude models are not used.** Haiku found 7 of the 33 corrections Opus made; Sonnet 24,
  but also "corrected" spellings that were printed (मां → माँ). *Revisit* once those pages are validated.
- **Local vision models are not used for checking.** They broke 39 of 118 correct lines (Qwen 3.8) or
  "fixed" 7 of 26 correct lines while missing Surya's real mistakes (Qwen3-VL): plausible-looking wrong
  Sanskrit, the error proofreaders are least likely to catch.
- **Restricted works are never sent to Claude**, at the cost of a slower, people-only check for them.

### Pointing people at the right lines

- **Free checks run on every page before any paid one.** Suspect scores flag about 60% of lines and
  catch 42 of 47 known mistakes; the confident look-alikes become suggested fixes; verse lines are
  compared with another edition (it flagged 11 of 12 verse mistakes Claude found, and 2 Claude missed).
  *Gave up:* nothing; they never change the text, only say where to look. *Limit:* a wrong letter that
  makes a real word isn't caught, so every line is still read.
- **A fix made once is offered everywhere.** Every save teaches rules (उसो → उसी); each place is applied
  or rejected by a person, so a rule saves typing, not judgement. Risky rules start switched off.
- **The proofreader's hours go where the errors are:** the best reading to start from, orange lines
  and F2 to jump between them, fixes in one click, a question to Claude or to a named person on the line
  itself, and the Save bar always in reach. These came from measuring the work: five pages took half a day.

### Study

- **Scansion is code, not AI:** exact, instant, free, and checked by hand against verse 1.
- **Claude drafts word-by-word readings; people check them.** Local models agreed with only 14–23 of
  Claude's 31 roots and invented roots (√may, √mu) and meanings (anacka "blind"); the rule-based vidyut
  found 14 of 36 and read particles as verbs (vā "to blow"). On a site meant to teach roots, those
  errors do harm. *Cost:* Claude on a member's plan, about 10 verses a batch; every reading must spell
  its verse letter for letter or it's refused. *Next:* vidyut as a free cross-check, so checkers look
  first where it disagrees.
- **A local voice reads aloud, chosen by listening.** Parler-TTS "Aryan, slow" was right throughout the
  verse tested; the alternatives were not usable. Free, ~8 s a verse, 60 KB as AAC (a tenth of the raw
  audio). *Gave up:* a teacher's voice and the tradition's recitation, which remain the goal; the AI
  voice is labelled, and members mark each recording right or flag it.
- **Study answers come only from the library,** quoting and citing, on each member's own Claude: a
  slower, narrower answer than general knowledge, and a trustworthy one.

### The server

- **One server, members' computers help.** OCR, Local AI and recordings run where the hardware already
  is: on members' computers, and on the server's own Mac, which also trains and runs a manuscript's
  models (Pages → Manuscript models).
- **Simple first:** files, not a database; Python's own web server behind a Cloudflare Tunnel (HTTPS, no
  open ports); launchd jobs on the Mac. *Gave up:* scale and some robustness, not needed by a team this size. *Revisit* when
  many people save at once, or the files grow unwieldy.
- **Proton stays the store; the server syncs every 30 minutes, pushing only what changed.** An
  unchanged book isn't uploaded again. *Gave up:* up to half an hour before Proton has the latest save.
- **Deploys come from `main` after the tests.** Every merge restarts the server for a minute or two, so
  merges are batched while people are proofreading.
- **Members' passwords and tokens are ours for now;** a gate in front of the website (Cloudflare Access)
  comes before the server is opened wider ([plan](plan.md)).

## Costs, in one place

| | Who pays | Roughly |
|---|---|---|
| Claude (page review, word readings, each member's questions) | each member, on their own Claude plan (Pro or higher) | a batch of ~10 pages or verses a session |
| OCR, Local AI, the voice | nobody: members' computers | Surya ~11 s a page, Local AI 2–8 s an edit, the voice ~8 s a verse |
| Free checks, scansion, sync | nobody: the server | instant |
| The server | a Mac Studio already in use, on the free Cloudflare plan | its electricity, and the domain |
| People | the team | proofreading and validation of every page; checking every AI reading and recording |
