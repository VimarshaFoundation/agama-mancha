# Agama Mancha · आगम मञ्च

The team's workbench for Agama Mancha, a library of the Sarvāmnāya literature
(Vimarsha Foundation, internal use). It catalogs every book in the library,
shows who is working on what, and turns scanned Sanskrit and Hindi books into
accurate, checkable text, page by page, assembled into citable units.

The aim is twofold: a **reliable source of all the āgamas**, exact to the print, and a place to
**study them slowly and rigorously**: their sound as well as their meaning, in layers, down to the
Sanskrit roots, across texts (see [the plan's Purpose](docs/plan.md#purpose-a-reliable-source-and-a-place-for-slow-study)).

- **Tesseract** and **Surya** (optional, local) read every page for free.
- **Claude**, run by each volunteer in Claude Code with their own account,
  re-reads pages: it fixes misreadings, labels verses, commentary and
  footnotes, and lists every change it made and everything it was unsure of.
- **Proofreaders** check pages against the print in a side-by-side viewer.
  Their verified pages measure the accuracy of every method.
- **Proton Drive** is the shared store: results go to the team's
  *material folder* for Agama Mancha, never to the originals, so anyone can continue a book.
- **Assembly** turns proofread pages into citable units (work/chapter/verse/layer), with
  commentary linked to its verses (`amocr assemble`).
- **Checks that cost nothing:** suspect-line scores, rules learned from corrections, and
  another edition's e-text (e.g. GRETIL) compared with every verse line (`amocr reference`), all
  shown on each page in Proofread.
- **The Librarian** searches and reads the library in context, and answers study questions from it
  with each reader's own Claude (docs/librarian.md).
- **A hosted server** (members only) lets the team work from a browser: a trial at home today, moving
  to a VPS deployed from `main` (docs/hosted-trial.md, docs/deploy-vps.md). Members' machines do the
  OCR (`amocr helpers`) and answer their own questions with their own Claude (`amocr listen`).

## Which guide is for you

| You are… | Read |
|---|---|
| A volunteer who wants to OCR books (no programming needed) | [Volunteer guide](docs/volunteer-guide.md) |
| A scholar or paṇḍita checking text against the print | [Proofreading guide](docs/proofreading-guide.md) |
| Owner of the team's Proton Drive folders: setup, trust model, decisions | [Drive setup](docs/drive-setup.md) |
| Coordinating the team: access, assigning books, restricted texts, the hosted server | [Coordinator guide](docs/coordinator-guide.md) |
| Running the hosted server: at home (trial), on the VPS | [Hosted trial](docs/hosted-trial.md), [VPS deployment](docs/deploy-vps.md) |
| Reading and studying the library | [Librarian](docs/librarian.md) |
| A developer working on the code | [Developer guide](docs/developer-guide.md) |
| Choosing or installing an OCR engine (Tesseract, Surya, Claude), and their licences | [Engines](docs/engines.md) |
| What the OCR produces for Agama Mancha, and where it goes on the drive | [Material folder](docs/material-folder.md) |

## The short version

```sh
git clone https://github.com/vmkonda/agama-mancha.git
cd agama-mancha
claude          # then say: "Set me up"
```

Claude installs what's missing, downloads the Proton Drive tool and the
pinned Sanskrit/Hindi models, walks you through the Proton sign-in, and saves
your name and folders. After that:

- "Start OCR on /shared-with-me/<library>/<path>/book.pdf"
- "Continue OCR on book <id>"
- "I want to proofread book <id>"

Everything is also available as plain commands (`uv run amocr --help`).

**The Library.** `uv run amocr start` opens the app; its *Library* page lists every
PDF in the team library, with search and folder filters, and marks the books
already on your machine. The catalog behind it refreshes itself when it is more
than a day old. Each book shows whether its PDF needs OCR (by default the page lists only those),
who is working on it and how far it has got;
*Work on this* claims a book and downloads it, *Release* hands it back. The page's *Refresh* button reads the library again at any
time (a few minutes; it only reads the library). The refreshed catalog is shared
with the team in the material folder's `catalog/`. `uv run amocr catalog refresh
--local` refreshes your copy only.

## Relation to the team's ocrmypdf method

The team's `ocrmypdf -l iast+eng+san` searchable PDFs stay as they are. This
tool adds per-page text with confidence, structure and credits, and measures
methods against proofread pages. On the first pilot page (Mālinīvijayottara
with Hindi commentary), `iast+eng+san` had 13.7% character errors and
`san+hin` 5.7%. That's one page and a draft answer key, so treat it as a
signal, not a result.

## Ground rules

- No book scans or text in git (`data/` is ignored); books live on Proton Drive.
- Restricted texts (`--restricted`) never go to Claude.
- On your own machine the viewer listens on 127.0.0.1 only (over SSH use a tunnel). A hosted server
  (`--hosted`) serves members only, and on the VPS only behind HTTPS.
- Transcribe what is printed. Variants stay in footnotes. Misprints stay, with a note.

## License

MIT, see [LICENSE](LICENSE). The license covers the code and documentation only; the books processed with it keep their own copyright.
