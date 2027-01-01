# The material folder

Everything Agama Mancha produces collects in the **material folder** on the team's Proton Drive: the
catalog and who is working on what, every book's readings and proofread text, the assembled units, and
the study readings and recordings. **Everything in it is for Vimarsha's internal use**; nothing is
published. The server keeps its working copy in step with it (`amocr sync`); members' computers push to
it directly when they OCR a book themselves.

## Where it lives

`[OCR Mirror]/Agama Mancha`: a folder members can write to, in a share of its own, separate from the
library of originals (which stays view-only for them). The team's `[OCR Mirror]` share also holds its
ocrmypdf PDFs, which stay as they are; Proton gives one role for a whole share, so editors of it could
change those too, but the tool only ever writes inside the material folder. The owner is the team, not
one member.

The tool never creates the folder and refuses to run without the setting:
`amocr init --material "/shared-with-me/[OCR Mirror]/Agama Mancha"`.

## Layout: legible names, like the library

Each book's material sits at the same path as its PDF in the library, in a folder named after the PDF,
so anyone can find a book's text by its name:

```
Agama Mancha/
├── catalog/
│   ├── catalog.json               every PDF in the library (amocr catalog refresh)
│   ├── changes.jsonl              what each refresh found new, moved, changed or gone
│   ├── board/<person>.json        each person's claims and their books' progress
│   └── inventory/<person>.json    each person's text-layer measurements (amocr catalog inventory)
├── library/
│   ├── words/<work>.json          word-by-word readings of verses, per work (docs/librarian.md)
│   └── audio/<work>/              verses read aloud: <verse>.m4a, and a .json beside each
└── Texts/Agamas/Shri Malini Vijayottara Tantra/
    └── Shri Malini Vijayottara Tantra (Hindi, Paramhansa Mishra).amocr/
        ├── book.json              the book's record and page status
        ├── book.txt               every page's best text, one after another
        ├── pages/
        │   └── p0231/             every reading of page 231: engine, version, confidence,
        │                          lines with positions and type; never overwritten
        ├── groundtruth/
        │   ├── p0231.txt, .meta.json   the proofread text, its status (draft / proofread /
        │   │                           validated / problem / no text), who proofread and validated it
        │   └── p0231.history.jsonl     every earlier save: text, status, who, when, how
        ├── lines/                 where each written line is on the image (manuscripts):
        │   ├── p0012.json             confirmed by a person in Proofread → Lines
        │   ├── p0012.history.jsonl    every earlier version
        │   └── p0012.proposed.json    proposed (counted by Claude, placed by machine), not confirmed
        └── units/
            └── v002/              one build of the units, never changed after it's written
                ├── units.jsonl    one unit per line (below)
                └── build.json     date, tool version, chapters, verse numbers to check
```

`book.txt` is the file most people want: one section per page, the proofread text where it exists,
else the best machine reading. Folder names follow the library and may change when it is reorganised;
units and citations use the permanent work id (`SL-0001`), never the path.

## `units.jsonl`: what the Librarian cites

```json
{"id": "SL-0001/13/34/mula", "work": "SL-0001", "chapter": 13, "verse": "34", "layer": "mula",
 "lang": "san", "text": "स्वदेहं चिन्तयेत्कृष्णं … ॥ ३४ ॥", "iast": "svadehaṃ cintayetkṛṣṇaṃ … || 34 ||",
 "pages": [231], "lines": [{"page": 231, "n": 3, "bbox": [404, 435, 1278, 503]}, …],
 "status": "validated", "source": ["groundtruth"], "types": "guessed"}
{"id": "SL-0001/13/34/hindi-mishra", "layer": "hindi-mishra", "explains": ["SL-0001/13/34/mula"], "lang": "hin", …}
```

- **Ids** are work/chapter/verse/layer. The root verse is `mula`; each commentary is its own layer,
  named for its author. A commentary passage covering verses 35–36 is `…/35-36/hindi-mishra` and links to both.
- **Positions** point back to the page image, so any quotation can be shown on the scan.
- **Status** comes from the pages: `validated` if every page it's on was validated (checked by two
  people), `proofread` if checked by one, otherwise `draft`, which the Librarian can search but flags.
- **Text** is NFC Devanagari, IAST generated from it; running headers, page numbers and signature marks
  are left out; words broken across lines with a hyphen are rejoined (the build counts them).
- **Line types** are worked out from the text (`types: "guessed"`), except where a person set them in Proofread
  (`line_types` in the page's `.meta.json`); `types: "set"` means a person set every line of the unit.

## Planned

| Part | What it adds |
|---|---|
| `work.json` | the catalog record: permanent work id, title, authors of the root text and of each commentary layer, lineage, period, languages, script, edition (publisher, year, editor), source file (library path, checksum, `B-…` id), access tier (open / restricted), rights notes, status |
| `card.md` | the work card, starting from the book brief (`amocr brief`) |
| a shared glossary | concept ids with Devanagari, IAST, English and Hindi forms, shared across works |
| editions | a validated book or chapter released as TEI and pinned ([plan](plan.md)) |

Open: who assigns `SL-…` numbers; rights notes per work; which works are restricted (carried into
`work.json` and the units); commentary layer names (`hindi-mishra` for Paramahaṃsa Miśra's commentary).
