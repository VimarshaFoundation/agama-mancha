# Agama Mancha: purpose and roadmap

## Purpose

The āgamas are hard to understand because their meaning lies both in **what they say** and in **how
they sound**, and neither is obvious. A proper study uncovers meaning in layers, by repeated study:
absorbing how a text sounds, and working out what it means by **triangulating** a sādhaka's regular
practice, the sound and the meaning across different āgamas.

Agama Mancha has two aims:

1. **A reliable source of all the āgamas:** the text exactly as printed, checked line by line by two
   people, citable, and always traceable to the scan. Study is only as good as the text, so this
   comes first.
2. **A place to study them slowly and rigorously:** their sound and their meaning, in layers, down to
   the Sanskrit roots (dhātus), across texts.

Everything is for Vimarsha's internal use. The team library holds 976 PDFs (32.8 GB).

## What exists

### The text: from scan to validated, citable units

| Step | How | Guide |
|---|---|---|
| **Catalog** | every PDF in the library, refreshed safely (new, moved, changed, gone); the **Library** page | [coordinator guide](coordinator-guide.md) |
| **Claims and progress** | *Work on this* / *Release*; stages from listed to assembled; one file per person on the drive | [coordinator guide](coordinator-guide.md) |
| **Projects** | named sets of books (Haṭha Yoga …) with their progress in one place: pages validated, proofread, read by OCR; who is working | [coordinator guide](coordinator-guide.md#projects-following-a-set-of-books-together) |
| **Inventory** | which PDFs need OCR: text layers measured and graded, script detected | [coordinator guide](coordinator-guide.md) |
| **OCR** | Tesseract (each book's languages) and Surya, on members' machines through the server's queue | [engines](engines.md), [hosted server](hosted-server.md) |
| **Claude review** | Claude checks every line of Surya's reading against its image, in a member's own session | [engines](engines.md) |
| **Proofreading** | one standard view for every book; draft → proofread → validated by a second person; every save kept | [proofreading guide](proofreading-guide.md) |
| **Free checks** | suspect-line scores, fixes learned from corrections, verses compared with another edition | [engines](engines.md) |
| **Help** | *Check with Claude* and the chat (each member's own Claude), Local AI edits, *Ask someone* | [proofreading guide](proofreading-guide.md) |
| **Manuscripts** | transcribed by people; line positions counted by Claude, placed by code, confirmed in Lines; a model for the scribe's hand (Kraken) reads the rest | [coordinator guide](coordinator-guide.md), [engines](engines.md) |
| **Corrections** | every change to every line, with who made it, when and how, worked out from page history; CSV and JSON | [proofreading guide](proofreading-guide.md) |
| **Assembly** | units work/chapter/verse/layer, commentary linked to its verses, versioned builds that never change | [material folder](material-folder.md) |

### The library: reading and study

| Part | How | Guide |
|---|---|---|
| **Works** | the team's assembled books, and published e-texts (GRETIL, Muktabodha), imported in seconds | [librarian](librarian.md) |
| **Provenance and citing** | every passage shows its status, pages and lines, who checked them, and its corrections; *Cite* pins the build, so the link opens exactly the cited text | [librarian](librarian.md) |
| **Search and reading** | keyword and meaning search; read in context with commentary and the scan | [librarian](librarian.md) |
| **Study with Claude** | answers only from the library, original quoted with a translation, every passage cited | [librarian](librarian.md) |
| **Words** | each verse word by word (roots, forms, meaning, prose order), drafted by Claude, checked by people; root pages across texts; the scansion | [librarian](librarian.md) |
| **Listen** | verses read aloud by a local AI voice (Indic Parler-TTS, "Aryan, slow") | [librarian](librarian.md) |

### The server

A members-only server (sign-in, roles, invites) where the team works from a browser. Members'
machines connect out to it to help: OCR workers and the shared Local AI (`amocr helpers`), and each
member's own Claude (`amocr listen`, or the Claude helper). Proton Drive stays the team's store; the
server keeps its working copy in step with it (`amocr sync`). It runs at https://agamamancha.org on a Mac
Studio, in an account of its own, reached through a Cloudflare Tunnel (no open ports), and every merge to
`main` deploys it after the tests: [deploy-mac.md](deploy-mac.md). The same server can run at home
([hosted server](hosted-server.md)) or on a VPS ([deploy-vps.md](deploy-vps.md)).

## The study layers

| Layer | What it means | Today | Next |
|---|---|---|---|
| **Sound** | metre and syllable pattern, words separated (padapāṭha), recitation; mantras and bījas, where sound carries most | scansion for every verse; words separated in each reading; every verse of the Vijñānabhairava read aloud by the local voice | members listen and mark recordings; pacing from the scansion (heavy syllables held longer) if needed; recordings by a teacher |
| **Words and roots** | every word linked to its root and form; a root opens every passage where its words occur | readings of the Vijñānabhairava's opening (Claude, unchecked); root pages | read and check the whole Vijñānabhairava; vidyut as a free cross-check of roots; each root's entry in the Dhātupāṭha on its page |
| **Meaning, in layers** | plain sense, commentary, further commentaries and teachers, shown or hidden as layers; never one flattened translation | commentary linked to its verses, shown in context | layers chosen per reader; more commentaries imported |
| **Triangulation** | parallel passages, the same term in different works, each tradition's reading side by side | search across works; root pages across texts; verses compared with another edition | parallels between works; a shared concept glossary |
| **Repeated study** | a reader's own notes, passages to return to, what they studied and how often | notes: private by default, shareable per note, never library text ([librarian.md](librarian.md), "Your notes and commentary"); returns not started | returns per reader |
| **Practice** | personal and often given by a teacher | restricted texts never go to an external model | only the reader's own private notes, never interpreted by the site |

*Study with Claude* is a companion to this study, not a substitute for a teacher or for the text.

## The path forward

1. **Done:** the server is on the internet, at https://agamamancha.org (a Mac through Cloudflare,
   [deploy-mac.md](deploy-mac.md)), deployed from `main`, syncing with Proton every 30 minutes.
2. **Finish the Mālinīvijayottara end to end:** every page validated, assembled, and released as the
   team's first edition (below).
3. **Study the Vijñānabhairava completely:** every verse read word by word and checked, every recording
   listened to; the first text studied in every layer.
4. **Repeated study:** private notes (done), passages to return to.
5. **Grow the library:** queue more books for OCR on members' machines; import the e-texts each study
   needs; commentaries as their own layers.
6. **Harden the server:** a gate in front (below), backups of the members' data, then a database if the
   files no longer suffice.

### Releasing a book as an edition

During proofreading a book lives in the library as live units (draft, proofread, validated). When a book
or a chapter is fully validated, the team releases an **edition**:

- **TEI** (GRETIL's format), keeping what makes the team's text richer: every passage's page, line and
  box on the scan; verse numbers; each commentary as its own layer linked to its verses; footnotes and
  variants with their markers; per-passage status and who validated it; the printed copy's checksum.
- **Pinned** like an imported e-text: never edited, with version, date and checksum, so citations to
  "Mālinī, team edition v1" stay stable while corrections go on towards v2.
- **The team's output:** archived, shared with scholars, or contributed to GRETIL or Muktabodha if the
  rights allow (the modern commentary's copyright checked first).

### A gate in front of the server

Today the server opens no inbound ports (a Cloudflare Tunnel) and everything but the About and sign-in
pages needs a member's sign-in or token; Cloudflare Access guards only the deploys' SSH, since helpers
and listeners sign in with tokens, not a browser ([deploy-mac.md](deploy-mac.md)). A gate in front of
the website itself would mean that nothing (pages, API, scans) can be reached without proving
membership first:

| | Cloudflare Tunnel + Access | Tailscale |
|---|---|---|
| How | the server opens no inbound ports; Cloudflare admits a request only after the person proves an allowed email | the server isn't on the internet; members join a private network by invitation |
| Members install | nothing | the Tailscale app on each device |
| Listeners and helpers | a per-person service token | work as they are |
| A claude.ai connector later | possible (OAuth on the MCP endpoint) | not possible |

Recommended: Cloudflare Access (the tunnel is already there), with per-person service tokens for
listeners and helpers.

### More ways to reach each person's Claude

Today each member's own Claude answers through a listener (Claude Code) or the Claude helper, on their
Claude plan; the server never sees their credentials. Two more routes are possible: **an API key of
their own** (the server calls Claude with it, billed per use; nothing to install), and **a connector**
in claude.ai or Claude Desktop that saves cited answers to their study thread.

## Standing decisions

How each job trades accuracy, cost and time, with the evidence, is in [tradeoffs.md](tradeoffs.md).


- **Proton Drive is the team's store.** The server works on its own copy and syncs with the material
  folder; members, passwords and tokens never go to Proton.
- **Everything is for Vimarsha's internal use.** Licences travel with each work (GRETIL: CC BY-NC-SA);
  nothing derived from the texts goes into the public repository.
- **Restricted works never go to an external model**, by any route; the tool enforces it.
- **Each member's Claude is personal:** it answers only that member's questions, on their plan.
  **Local AI may be shared:** a member's machine can serve everyone's OCR and Local AI edits.
- **Claude reads, local AI speaks.** Word-by-word readings are Claude's (local models and the rule-based
  analyser were measured and are not reliable enough; [engines](engines.md)); reading aloud is the local
  voice. Every AI output is labelled and checked by people.
- **Proofread is one standard view** for every book; a book brings only data.
- **Claims are whole books;** a claim with no activity for 14 days may be released by anyone, recorded
  with their name.
- **The material folder** is `[OCR Mirror]/Agama Mancha`, with the library's legible names.
- **Deploys come from `main`**, after the tests (switched on for the Mac).

## Open decisions

1. **The gate:** whether to put Cloudflare Access in front of the website too (above), and who keeps
   the member list.
2. **Who gets accounts:** the team only, or scholars too (and then, which works).
3. **Which more Claude routes** to offer: an own API key, a connector, or neither.
4. **Workers:** any member may run one, or only those the coordinator approves.
5. **Roots and grammar sources:** which dictionaries and analysers to use, after checking each licence.
6. **Recordings:** whether the team will record a teacher's recitations; who recites; their rights.
7. **Work ids:** who assigns `SL-…` numbers; rights notes per work; commentary layer names.
