# Developer guide

## Layout

```
src/amocr/
  cli.py             all commands (argparse); `uv run amocr --help`
  catalog.py         Work (a book), ids from sha256, data/ layout, works.toml + book.json, merged ids
  config.py          per-machine settings in data/config.toml (operator, Proton paths, material)
  setup.py           downloads: the Proton CLI, pinned Tesseract models
  pages.py           PDF page inventory and page rendering (pymupdf)
  textcheck.py       is an existing text layer real Devanagari/IAST or legacy-font junk?
  engines/           OCR engines: tesseract.py (TSV → lines with confidence + bbox), surya.py
  claude_session.py  Claude as an engine inside Claude Code: packets, result.json schema, import
  claude_review.py   review and screen modes: numbered line sheets, apply corrections
  patterns.py        rules learned from corrections (on every save); fixes suggested on their pages in Proofread
  linematch.py       which box on the scan each line of text is in, matched by text (viewer.html, alignLines, does the same)
  suspects.py        lines worth a second look, scored from the text alone
  brief.py           the book's brief and glossary
  chat.py            the viewer's chat panel, answered from a Claude Code session
  fixer.py           Local AI: a local model (Ollama) makes the edits a proofreader describes
  helper.py          the Claude helper a member downloads to answer their own panel questions
  assemble.py        page texts → units (work/chapter/verse/layer); the structure Proofread shows
  reference.py       another edition's e-text (GRETIL) compared with verse lines
  library.py         the catalog of every PDF in the library, with safe refresh
  board.py           claims, stages and progress, one file per person on the drive
  inventory.py       which PDFs need OCR: text layers measured and graded
  dedupe.py          the same book under two ids on one machine: merge
  ladder.py          a page's status: draft, proofread, validated (second person), problem, no text
  grid.py            the Pages view: every page's status, grouped by chapter, with warning counts
  history.py         every save of a page's text (groundtruth/pNNNN.history.jsonl)
  members.py         hosted members: passwords (scrypt), invites, sessions, listener tokens
  presence.py        who has which page open (hosted), so two people don't proofread one page
  help.py            Ask someone: questions about a line for named members, answered on the line
  ocrqueue.py        hosted OCR queue: pages leased to workers, readings saved back, progress and time left
  worker.py          `amocr worker` (and `amocr helpers`): a member's machine reading queued pages
  languages.py       a book's languages: the Tesseract models every reading of it uses
  sync.py            `amocr sync`: a server's books in step with the material folder on Proton
  book.py            volunteer ops: add, fetch, export, merge results, push, pull
  proton.py          wrapper around the official proton-drive CLI
  metrics.py         normalisation + character error rate
  server.py          the app's API: local (127.0.0.1) or hosted (--hosted: members only); viewer.html, library.html, librarian.html, theme.css
src/librarian/       the Librarian (docs/librarian.md): etext/gretil/importer (works), index and store (search,
                     reading), study (the study chat), evals, words (word-by-word readings, scansion, roots),
                     audio (recordings), remote (calls to a hosted server), mcp_server (the librarian tool)
src/vimarsha/        the Foundation's member site (docs/vimarsha-site.md): courses (the format, lessons in order), store
                     (members, grants, progress), server, cli; app.html, app.js, app.css
scripts/voice/       read_aloud.py: verses read aloud by the local voice, in its own environment
scripts/windows/     a server at home on Windows: serve, redeploy, sync, their scheduled tasks (docs/hosted-server.md)
scripts/linux/       a VPS: deploy.sh, systemd units, Caddy/nginx examples (docs/deploy-vps.md)
scripts/macos/       the team's server (a Mac): launchd jobs, deploy.sh, Cloudflare Tunnel config (docs/deploy-mac.md)
.github/workflows/   tests.yml (pull requests and main, three OSes); deploy.yml (merges to main → the server, after the tests)
tests/               pytest; fake_proton.py stands in for the Proton CLI
.claude/skills/      setup (new machine), ocr-book (volunteer flow), ocr-view (viewer, chat)
CLAUDE.md            reading rules every Claude session follows
```

## Data (never committed)

```
data/config.toml
data/sources/<id>.pdf
data/works/<id>/book.json           books added with add/fetch (not in works.toml)
data/works/<id>/inventory.jsonl
data/works/<id>/pages/0231/image.png
data/works/<id>/pages/0231/ocr/<label>.{json,txt}
data/works/<id>/claude/p0231/       packet: band0-2.png, tesseract.txt, result.json
data/works/<id>/groundtruth/p0231.{txt,meta.json}
data/works/<id>/export/<stem>.amocr/  what push uploads
data/works/<id>/units/v001/         assembled builds (units.jsonl, build.json)
data/works/<id>/reference/          another edition's e-text (reference.json, segments.jsonl)
data/works/<id>/brief.md, glossary.json, patterns.json, chat.jsonl
data/library/                       catalog.json, board/, inventory/ (local copies of the shared ones);
                                    texts/, index/ (the Librarian's works and index); study/, eval/;
                                    words/<work>.json, audio/<work>/ (study readings, recordings)
data/vimarsha/                      the member site: site.db (members, courses, progress), media/ (recordings)
data/hosted/                        on a server: members, sessions, tokens (hashes only), the OCR queue
data/sync.log, data/works/<id>/sync.json   what amocr sync did, and what it last pushed
data/merged.json, data/trash/       books merged into another (amocr merge)
```

`AMOCR_DATA` overrides the data folder (the tests use it).

Results are append-only: a result file is never overwritten unless `--force`
is given, and `merge_in` never replaces a local file with a remote one. That
is what makes two volunteers pushing the same book safe for page results.
`book.json` and `book.txt` in the export are regenerated on every push, so
the last push wins for those summary files only.

## Result record

Every `pages/NNNN/ocr/<label>.json` has at least: `text`, `confidence`
(0–100 or null), `engine`, `engine_version`, `config`, `lines`, `work`,
`page`, `operator`, `amocr_version`, `created`. Tesseract lines carry
`conf` and `bbox` (image pixels); Claude lines carry `type` and `verse`, and
the record adds `regions`, `changes`, `uncertain`, `warnings`. Labels encode
engine, config and version, e.g. `tesseract-san+hin-psm3-5.5.4`,
`claude-code-correct-claude-opus-5-5`.

## Adding an OCR engine

1. Subclass `engines.base.Engine`: `version()`, `config()`, `run(image) -> OcrResult`,
   and a `label` that encodes config. Set `paid = True` and
   `price_per_page_usd` for paid engines. Override `close()` if the engine
   starts something that must be stopped (Surya's local inference server).
2. Register it in `engines/__init__.py`.
3. Wire it into `cmd_ocr`. Paid engines must pass `amocr estimate` (budget cap)
   before running.
4. Run it on validated pages and compare with `amocr eval`.

Surya is in (`engines/surya.py`, optional; see [engines.md](engines.md)).
A Google/Azure engine is the obvious next candidate.

## Proton Drive

`proton.py` shells out to `proton-drive` (official CLI, tested with 0.9.0):
`filesystem info|create-folder|download|upload`, with
`--file-conflict-strategy create-new-revision --folder-conflict-strategy merge` for
uploads. The CLI can't open public share links; folders must be shared to
the user's account and appear under `/shared-with-me/<share>/`. If the CLI's
arguments change, update `proton.py` and `tests/fake_proton.py` together.

## Safety rails (don't weaken without review)

- `proton.py` allow-lists CLI operations (read ops + create-folder + upload),
  confines writes to the material folder, requires that folder to exist, uploads
  with `create-new-revision`, and logs to `data/proton.log`.
- `.claude/hooks/guard_proton.py` (wired in `.claude/settings.json`) blocks
  Claude from running proton-drive writes/deletes, writing scripts that would,
  and editing `proton.py`, the hook or the settings. Start Claude with
  `AMOCR_DEV=1` to change those files deliberately.
- `test_safety.py` covers both. The hook is regex-based and bypassable by a
  determined user; the Proton permission split (viewer on originals) is the
  real boundary.

## Working together

`main` is protected, so several people can work at once without stepping on
each other:

1. Branch from an up-to-date `main`: `git switch -c <your-name>/<topic>`.
2. Push the branch and open a pull request (`gh pr create`).
3. CI runs the tests on Linux, Windows and macOS. All three must pass.
4. Another developer approves it. Changes to the safety rails (files listed in
   `.github/CODEOWNERS`) need the maintainer's approval.
5. Resolve review comments, then **squash and merge**. The branch is deleted
   automatically.

Nobody can push straight to `main`, force-push it or delete it. If `main`
moved while you worked, merge or rebase it into your branch; GitHub shows
when that's needed. Keep pull requests small and about one thing, so two
people rarely touch the same lines.

If you use Claude Code, ask it to work on a branch and open a pull request;
it shouldn't push to `main`.

## Tests

```sh
uv run pytest -q
```

`test_volunteer_flow.py` runs two volunteers through fetch → work → push →
fetch against a fake drive in a temp folder. No network, no Proton account.

## Conventions

- Keep the scans, book text and answer keys out of git; only code and docs (the repo is public).
- Never bind the viewer beyond 127.0.0.1 without `--hosted` (members only); a member's own viewer is
  reached remotely through `ssh -L`.
- Anything that sends pages off the machine must check `work.restricted`.
- Every AI output is labelled and checked by people; the code never lets an AI mark its own output
  checked (CLAUDE.md, "Rules that never bend").
- Proofread is one standard view for every book: no book-specific branches in the viewer.
