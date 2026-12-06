# Agama Mancha · आगम मञ्च

A reliable, citable source of the āgamas (the Sarvāmnāya literature), and a place to study them
slowly: their sound as well as their meaning, in layers, down to the Sanskrit roots, across texts.
For the Vimarsha Foundation's internal use. See [the plan](docs/plan.md) for the purpose and the road ahead.

## How it works

- **The library** of scanned books lives on the team's Proton Drive. The **Library** page lists every
  PDF, which ones need OCR, who is working on what, and how far each book has got. **Projects**
  (Haṭha Yoga, the Trika tantras …) group books to follow their progress together.
- **Reading the scans:** Tesseract and Surya read every page, free, on members' machines; Claude, in a
  member's own Claude Code session, checks every line of Surya's reading against its image.
- **Manuscripts** (palm leaf and paper, from microfilm) are transcribed by people; a model for the
  scribe's hand, trained on their pages, then gives a first reading of the rest.
- **Proofreading:** in the browser, the scan beside the text, one standard view for every book. A page
  counts as done only when a second person has validated it. Free checks point at likely mistakes;
  fixes learned from corrections are suggested on every page; members can ask Claude, the Local AI or a
  named person about a line. Every change to every line is logged: who made it, when and how.
- **Assembly** turns the pages into citable units (work/chapter/verse/layer), each marked draft,
  proofread or validated, with each commentary linked to its verses and every unit traceable to its place
  on the scan. Builds never change, so a citation names its build and opens exactly that text.
- **The Librarian** reads and searches the team's books and published e-texts (GRETIL, Muktabodha) in context.
  For slow study, every verse has its scansion, a word-by-word reading (roots, forms, meaning, prose
  order) and a recitation by a local AI voice; *Study with Claude* answers only from the library, with
  every passage cited.
- **A members-only server** is where the team works, from a browser. Members' machines connect out to it
  to do the OCR, the Local AI edits and the recordings, and to answer each member's questions with their
  own Claude. Proton stays the team's store; the server keeps in step with it.

## Which guide is for you

| You are… | Read |
|---|---|
| Proofreading or validating pages (scholars, paṇḍitas, volunteers) | [Proofreading guide](docs/proofreading-guide.md) |
| Reading and studying the library | [Librarian](docs/librarian.md) |
| Helping with OCR, or running a helping machine | [Volunteer guide](docs/volunteer-guide.md) |
| Coordinating: members, books, OCR queue, restricted texts, quality | [Coordinator guide](docs/coordinator-guide.md) |
| Running the server: at home, on a Mac, or on the VPS | [Hosted server](docs/hosted-server.md), [Mac + Cloudflare](docs/deploy-mac.md), [VPS deployment](docs/deploy-vps.md) |
| Owner of the team's Proton Drive folders | [Drive setup](docs/drive-setup.md) |
| Why each job is done the way it is: accuracy, cost and time | [Trade-offs](docs/tradeoffs.md) |
| Choosing or checking an engine (OCR, Claude, local AI), with measurements and licences | [Engines](docs/engines.md) |
| What the material folder holds, and the units' format | [Material folder](docs/material-folder.md) |
| Working on the code | [Developer guide](docs/developer-guide.md) |

## The short version

**To proofread or study:** ask the coordinator for an invite link, choose a password, and work in the
browser. Nothing to install.

**To help with a machine** (OCR, Local AI, recordings, or your own Claude for your questions):

```sh
git clone https://github.com/VimarshaFoundation/agama-mancha.git
cd agama-mancha
claude          # then say: "Set me up"
```

Claude installs what's missing and walks you through the rest. Everything is also available as plain
commands: `uv run amocr --help`, `uv run librarian --help`.

## Ground rules

- No book scans or text in git (`data/` is ignored); books live on Proton Drive, and nothing derived from
  the texts (readings, recordings) is committed either: the repository is public.
- Restricted texts never go to Claude or any external model.
- Transcribe what is printed. Variants stay in footnotes. Misprints stay, with a note.
- Every AI output (a reading, a recording, a proposed fix) is labelled as such and checked by people.
- On a member's own machine the viewer listens on 127.0.0.1 only; the server serves members only, and
  on the internet only behind HTTPS.

## License

MIT, see [LICENSE](LICENSE). The license covers the code and documentation only; the books processed
with it keep their own copyright.
