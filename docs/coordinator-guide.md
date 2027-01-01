# Coordinator guide

For whoever runs the work: protecting the drive, members and roles, which books to work on, the OCR
queue, restricted texts, assembly and quality. The server itself is set up in
[hosted-server.md](hosted-server.md); the drive in [drive-setup.md](drive-setup.md).

## Protect the drive first

Members' computers run Claude with their own Proton login. If that login can edit the originals, a
mistake can damage them. Set Proton up so it can't:

1. **Two separate shares**, neither inside the other: the library of original PDFs, shared as
   **Viewer**; the **material folder** (`[OCR Mirror]/Agama Mancha`), shared as **Editor**. With viewer
   rights, nothing a member's computer does can change an original, whatever the software or Claude
   does. This is the protection that matters most.
2. **Create the material folder yourself.** The tool never creates it and refuses to write anywhere else.
3. **Keep an offline backup of the originals** (an external disk or an account members can't reach),
   refreshed when books are added. Proton's trash and versions help with accidents; a backup is the real undo.
4. **No admin roles for members**, and don't share your own top-level "My files".

What the software adds (enforced in code and tested): `amocr` can only read, list, download, create
folders and upload; it writes only inside the material folder; re-uploading adds a new version and
nothing is trashed; every Proton call is logged on the member's computer (`data/proton.log`); and a
Claude Code guard blocks Claude from running Proton write or delete commands, writing scripts that
would, or editing these rules. It is a strong backstop, not a guarantee, which is why step 1 matters.

## Members and roles

Most of the team works in the browser on the server. On the server:

| Job | Command |
|---|---|
| Add someone (prints a one-time invite link to send them) | `uv run amocr member add "Name" --role proofreader` |
| A new link for a forgotten password | `uv run amocr member invite "Name"` |
| Who's there; remove someone (signs them out) | `uv run amocr member list` / `uv run amocr member remove "Name"` |

Roles: **reader** (reads and studies), **proofreader**, **validator** (checks someone else's proofread
pages), **coordinator** (also queues books for OCR and works to be read aloud, edits projects, rebuilds
the search index, and trains and runs a manuscript's models), **admin** (everything). Over the network
only a coordinator or admin can do those; the commands here run on the server itself, so whoever can
sign in to that machine can run them. On the team's Mac, run them as its account with
`uv run --no-sync amocr …` (a plain `uv run` removes the extras the server runs with;
[deploy-mac.md](deploy-mac.md), "Day to day").

Members who also OCR on their own computer need a Proton invitation: **Viewer** on the library and
**Editor** on the material folder (Share → invite by email in the web app, or
`proton-drive sharing invite --user <email> --role editor "<folder>"`; the CLI's default role is viewer).
Share links work in a browser but not with the tool. The GitHub repository is public: code and
documentation only, never book scans or text.

## Which books: the Library page

The **Library** page lists every PDF in the team library, with search and folder filters.

- **The catalog** (`amocr catalog refresh`, or *Refresh* on the page; it refreshes itself when more
  than a day old) reads the library and updates `<material folder>/catalog/catalog.json`. Refreshing is
  safe to repeat: new PDFs are added; removed ones are marked *gone*, never deleted; moved or renamed
  ones are matched by name and size (or checksum) and keep their history; changed ones are flagged.
  Each refresh appends to `catalog/changes.jsonl`. A second folder, from someone's own Proton Drive, can be
  listed beside the team's ([drive setup](drive-setup.md#a-folder-of-your-own)).
- **Which need OCR** (`amocr catalog inventory [--limit N] [--folder Texts]`, resumable, smallest PDFs
  first): each PDF's text layer is measured, and not trusted just for being in the right script. Text
  over a full-page scan is someone's OCR; a garbled layer (vowel signs with no consonant, legacy-font
  leftovers) is unusable; an OCR layer is graded by reading three of its pages afresh. The page shows
  only the books that need OCR by default. Some PDFs are placeholders (cloud stubs, saved "blocked
  download" pages), and some texts are set in a legacy font (Sanskrit99) that a font map could convert.
- **Claims:** *Work on this* claims a book (and downloads it on a member's own computer); *Release*
  hands it back. Claims are whole books, keyed by the PDF's checksum so they survive reorganising the
  library. Each person's claims and progress are one small file in `<material folder>/catalog/board/`,
  so nobody overwrites anyone; the earliest claim wins. A claim with no activity for 14 days shows as
  stale, and anyone may release it, recorded with their name.
- **Stages:** listed → inventoried → read → reviewed → proofreading → verified → assembled, updated as
  people work. A book is *verified* only when every page is validated or has no text.

## Projects: following a set of books together

A **project** is a named set of the Library's books (Haṭha Yoga, the Trika tantras …), to follow their
progress together. It changes nothing about who may work on what; anyone can still work on any book.

- **Library → the project menu** (first on the bar) shows only the project's books, with a summary:
  books, pages validated, proofread and read by OCR (with a bar), pages in the OCR queue, the books'
  stages, and who is working on them. *Link to this project* gives a link to share (`/library#project=…`).
- **Coordinators and admins** create one with **＋ New project…** (a name, a description, who is on it,
  and optionally whole folders such as `Texts/Agamas`, whose later PDFs join too), then tick its books
  under **Add or remove books**. Books are matched by their file's contents, so the same PDF filed in
  two folders shows twice, and a moved or renamed PDF stays in.
- Projects are kept on the server (`data/hosted/projects.json`), in the members' daily encrypted backup.

## The OCR queue

Members' computers read the scans for the server ([hosted-server.md](hosted-server.md), "Members'
machines"). For each book:

1. **Check its languages**, which decide the Tesseract models every reading uses: `uv run amocr
   languages <book>`. A book with English (a translation, a commentary) needs `eng` too:
   `uv run amocr languages <book> san hin eng` ([engines](engines.md)).
2. **Queue it:** on the server's Library page, once the book is downloaded (*Work on this*), press
   **Start OCR** on its row: it queues the book for Surya. Coordinators and admins see the button, while
   the book has pages to read; **Retry OCR** queues pages that were set aside. By hand, on the server:
   `uv run amocr queue <book> --engine surya` (or `--engine tesseract`). Only pages with no usable text
   layer and no reading from that engine are queued.
3. **Follow it** on the Library page: each queued book's row shows how far it has got and roughly how
   long is left, and the status line names the workers online, or says none is. `uv run amocr queue`
   prints the same, with any pages set aside and why.

Then Claude's review (by members, in their sessions), proofreading and validation follow on the pages.

## Restricted texts

Pages processed with Claude are sent to Anthropic. A work restricted by lineage or initiation is marked
restricted (*Work on this* asks before it downloads a book; by hand, `amocr fetch --restricted`); every Claude step then refuses to run for it, and only the local
engines and people read it. Deciding which works are restricted is the coordinator's call.

## Assembling a book

`uv run amocr assemble <book> [--commentary-layer hindi-mishra] [--chapter-at PAGE=CH] [--push]` turns
the book's pages into citable units, written as a numbered build (`units/v001/`, never changed; an
unchanged result makes no new build) in the material folder ([material-folder.md](material-folder.md)).

- Each page's best text: the saved text, else Claude's reading, else a manuscript's model, else
  Surya's, else Tesseract's.
- Lines are classed from the text: running header, verse (ends in a daṇḍa, numbered ॥ ३४ ॥),
  commentary (Hindi words), footnote, colophon.
- **Two streams:** a verse is complete at its number; a commentary passage at the number of the
  verse(s) it explains (॥ ३५-३६ ॥), and runs on across pages while the next verses are printed above it.
- Chapters come from the running header (ordinal + अधिकारः/पटलः/अध्यायः); pages before chapter 1 and
  after the last colophon are left out.
- A unit is *validated* or *proofread* only if all its pages are; otherwise *draft*.
- `build.json` lists, per chapter, verse numbers missing or seen twice: places for a proofreader to look.

### Manuscripts: a model for the scribe's hand

No engine reads an old hand, so a manuscript's first pages are typed by people (Start transcribing).
Once a few are saved, a model trained on them gives a first reading of the rest, which transcribers
correct instead of typing from nothing (docs/engines.md, "Manuscripts").

1. **Once per machine** (hours; downloads 500 MB): `uv run amocr htr-base` trains the base model for
   Nepalese hands from the Pracalit ground truth (CC BY 4.0).
2. **Lines first.** In Proofread, **Lines** shows the boxes found on each exposure; people correct and
   confirm them (docs/proofreading-guide.md). To give them a better start, Claude can count the lines
   on each leaf from contact sheets, and `uv run amocr htr <book> propose --counts '3-22:5+5,23:5+4'`
   (pages, then each leaf's count, top to bottom) places that many lines per leaf by even ruling, slanted
   with the leaf, as *proposed* lines that Lines opens with until someone confirms them. Leave out odd
   leaves (title cards, colophons, a later hand): people draw those. After 5 or more exposures (10 to 20 is better; an
   exposure takes a minute or two), `uv run amocr htr <book> segtrain` trains the book's own **line
   model** (Kraken's, fine-tuned; about 6 minutes for 7 pages) and prints how many lines it finds on
   confirmed pages it never saw. From then on every page without confirmed lines gets its lines from
   that model instead of the ink profile, in every step below; confirmed lines always come first.
   Train it again as more exposures are confirmed.
   **From the viewer:** on a manuscript, **Pages** shows coordinators (and the one person at a local
   viewer) a **Manuscript models** panel: how many pages have confirmed (and proposed) lines, the line
   model and how well it did, **Train line model** (from 5 confirmed pages) and **Read pages** (with the
   base model or the book's latest, optionally again where already read). Each runs on the server as
   the commands above do, one job at a time per server, in the background; the panel shows who started
   it, how long it has run and its last lines of output. A deploy or restart doesn't stop a job.
3. **Check the pairing:** `uv run amocr htr <book> lines` finds the lines on each saved page's image and
   pairs them, in order, with the transcription's lines (folio marks and `[margin: …]` aren't lines of
   the main text; a line with `[…]` is left out). A page whose counts differ is listed and not used:
   usually a line break typed differently from the leaf, or a mark the line finder took for a line.
4. **Measure the base model first:** `uv run amocr htr <book> check --model base` reads every paired line
   and prints its character error rate on this manuscript, with the hardest lines. Under about 20%, it
   can already give the untranscribed pages a starting text: `uv run amocr htr <book> read --model base`
   (the reading `htr-base`). Above that, its mistakes would cost more than typing: train first.
5. **Train:** `uv run amocr htr <book> train` fine-tunes the base on the book's lines (about 100 lines,
   5 to 10 exposures, is a useful start; it refuses below 20). It holds whole pages back, reads them,
   and prints the **character error rate** with a few examples, kept with the model as `vNNN`.
6. **Read the rest:** `uv run amocr htr <book> read [--pages 20-40]` gives every page nobody has saved a
   reading `htr-vNNN`, shown in Proofreading like any engine's, as the starting text.
7. **Repeat:** each corrected page is more training data (`check` measures the latest model on pages it
   wasn't trained on). Train again after every 10 or so pages, and
   read again: the newer model's reading (`htr-v002` …) becomes the starting text, beside the older one.

A reading at 10% error still saves most of the typing, but its mistakes look plausible: check every
letter against the leaf, as with any machine reading.

### Manuscripts: passages and exports

A manuscript is transcribed by hand (docs/proofreading-guide.md, "Manuscripts"), so it is assembled
differently. Describe it once, which also marks it as a manuscript:

```
uv run amocr manuscript <book> --repository "National Archives" --settlement Kathmandu \
  --shelfmark 3-384 --film "NGMPP A 41/11" --material "palm leaf" --script Newari
```

(`--size`, `--folios`, `--date` and `--note` too; run it again to change a field. On the team's server,
restart it afterwards, since it reads the books when it starts: [deploy-mac.md](deploy-mac.md), "Day to
day".) Then:

- `uv run amocr assemble <book> [--push]` makes passages from the **saved** pages only (never from an
  engine's reading): a passage ends at a numbered verse (॥ १२ ॥), or at a ॥ once prose reaches about
  50 words; a chapter heading or a colophon (इति …) is its own passage and starts the next chapter. Each
  passage keeps its **folios** (from the `[1v]` marks), pages, lines and status, and the text as typed.
  The Librarian lists the work as *manuscript (transcribed)*, its passages marked with their folios, and
  searches them once the index is rebuilt.
- `uv run amocr export <book> [--format txt|tei|both] [--out DIR]` writes the transcription as plain
  text and as **TEI XML** (`data/works/<book>/exports/`): diplomatic, from the saved pages as typed, with
  the description in the TEI header, folio marks as milestones, `[…]`/`[3]` as gaps, `⟨ ⟩` as unclear,
  `[margin: …]` as additions, and each page's status and who transcribed and checked it. Exports are
  derived from the text: share them within the team, never put them in the repository.

## Quality: what to watch

- **Validation is the gate:** a page is done only when a second person has checked every line.
- **Measure on validated pages:** `uv run amocr eval <book>` reports each engine's character error
  rate against them. Ask a scholar to validate about 10 pages spread across each new kind of book.
- **Claude's main risk** is a smooth, plausible text that differs from the print, for example by
  "correcting" toward a familiar reading. Its output lists what it changed and what it was unsure of;
  proofreading and validation catch the rest.
- **Cost:** Claude runs on each member's own plan; a 460-page book is many sessions. The free checks,
  learned fixes and Local AI keep Claude for the lines that need it.

## The same book twice on one machine

If a book appears twice (the same PDF under two ids, e.g. an old `SL-…` entry and its `B-…` id), merge them:

```
uv run amocr duplicates                       # books that are the same PDF
uv run amocr merge <old id> <id to keep> --dry-run
uv run amocr merge <old id> <id to keep>
```

The merge copies everything the kept book doesn't have and never overwrites. If a person's work differs
between the two (saved text, rules, glossary, brief), nothing changes and the files are listed, so
someone can choose. The duplicate moves to `data/trash/`; its old id keeps working. Only this machine
changes; nothing on Proton Drive is deleted.
