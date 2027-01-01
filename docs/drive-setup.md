# Drive setup for the folder owner

For whoever owns the team's Proton Drive folders. It's the short technical
version: what the tool does, what it needs from the drive, the trust model,
and the decisions that are the owner's. The [coordinator guide](coordinator-guide.md)
covers day-to-day running; the [developer guide](developer-guide.md) covers the code.

## What it is

`amocr` is a Python tool (uv, pymupdf, Tesseract). It runs on the team's server and on members'
computers, and treats Proton Drive as the shared store. The server keeps its working copy in step with
the material folder (`amocr sync`); a member who OCRs a book on their own computer uses:

```
fetch   proton-drive download <library>/<path>/book.pdf -> data/sources/<id>.pdf
        id = "B-" + sha256[:10], so the same PDF gets the same id everywhere
ocr     Tesseract (san+hin by default) per page -> text, line confidences, bboxes
claude  the volunteer's Claude Code session reads page images in batches of 10
        and writes structured results (regions, changes vs Tesseract, uncertain);
        no API keys, it runs on the volunteer's own Claude plan
push    exports <id>/ -> <material folder>/<same path>/<book>.amocr/ via proton-drive upload
pull    merges results others pushed; local files are never overwritten
serve   the viewer: on a member's computer (127.0.0.1), or the members-only server (--hosted)
sync    on the server: pull from and push to the material folder, books and study readings
```

What the material folder holds is in [material-folder.md](material-folder.md). It sits next to the
team's ocrmypdf PDFs and replaces nothing.

Proton access goes through the official CLI (`ProtonDriveApps/sdk`, tested
against 0.9.0). The CLI has no way to open public share links: volunteers
must be invited by email, and the folders appear under
`/shared-with-me/<share>/`.

## Trust model

The risk is a member's Claude session, which has shell access and the member's Proton credentials,
doing something destructive on the drive (the server's Proton login carries the same risk, without
Claude).
The defences, strongest first:

1. **Proton permissions (the folder owner's part).** Volunteers get viewer access to the
   library and editor access only to the material folder. Nothing client-side can get
   past a viewer role.
2. **`src/amocr/proton.py`.** The only code path to Proton. It allow-lists
   `version`, `filesystem info|list|download`, `filesystem create-folder` and
   `filesystem upload`. Writes are confined to the material folder, which must
   already exist; the tool never creates it. Uploads use
   `--file-conflict-strategy create-new-revision`, so revision history is kept,
   never trash-and-replace. Every call is logged to `data/proton.log`.
3. **A Claude Code PreToolUse hook** (`.claude/hooks/guard_proton.py`, wired in
   `.claude/settings.json`). It blocks `proton-drive` invocations other than
   read-only ones, scripts written to disk that call Proton write or delete
   operations, and edits to `proton.py`, the hook or the settings unless
   `AMOCR_DEV=1`. It's regex-based, so a backstop, not a boundary.
4. **Tests.** `tests/test_safety.py` covers the allow-list, path confinement
   (including `..` tricks) and the hook. `tests/test_volunteer_flow.py` runs two
   volunteers through fetch, work, push and fetch against a fake CLI backed by
   a temp folder.

## What to set up on the drive

1. **A material folder, writable, apart from the library.** This is where
   Agama Mancha's material goes (see [material-folder.md](material-folder.md)).
   It must be shared with volunteers as **Editor** through its own share, never
   be writable through the library's share, and never contain the originals.
   Proton has an `inherited` role, so a folder nested inside the library share
   would follow the library's permissions: keep it out of the library.
   The team's `[OCR Mirror]` (their ocrmypdf PDFs) is a separate share already,
   so a subfolder of it, `[OCR Mirror]/Agama Mancha`, qualifies; so does a new
   share of its own.
2. **Roles** (CLI roles: `viewer`, `editor`, `admin`; the CLI defaults to
   `viewer`):
   ```sh
   proton-drive sharing invite --user <email> --role viewer "/my-files/<library>"
   proton-drive sharing invite --user <email> --role editor "/my-files/<material folder>"
   proton-drive sharing status "/my-files/<library>"      # audit members and links
   ```
   Downgrade anyone who has editor on the library and doesn't add books.
3. **Backup** of the library outside Proton, refreshed when books are added.
   Proton's trash and revisions cover small accidents only.
4. **Public links:** review them with `sharing status`. Anyone holding a link
   and its password can open the folder, and the tool can't use links anyway.

Run these in a terminal of your own, not through Claude in this repo: the guard
hook blocks Proton write commands there by design.

Volunteers then configure:

```sh
uv run amocr init --operator "Name" --proton-root "/shared-with-me/<library>" --material "/shared-with-me/[OCR Mirror]/Agama Mancha"
uv run amocr doctor      # checks Tesseract langs, CLI, login, both folders
```

## A folder of your own

Someone who can't add books to the team library can have the Library list a second folder, from their own
Proton Drive, beside the team's. On the server (signed in to Proton as an account that can see the folder):

```sh
uv run amocr init --own-folder "/my-files/My Books" --own-name "Bala's texts"
uv run amocr doctor            # "your own folder reachable"
uv run amocr catalog refresh   # or Refresh on the Library page
```

- **Every member sees its books**, under that name in the folder filter: keep only books meant for the team in it.
- **The tool only reads it.** Readings and proofread text go to the material folder, under the same name.
- **On members' own computers** the books are listed but can't be downloaded, unless the folder is shared with
  them (viewer) and they set `--own-folder "/shared-with-me/My Books"` with the **same** `--own-name`.
  Refreshing from a computer without the setting leaves these books as they are.
- **Everyone who refreshes needs this version or later**: an older one marks these books *gone* in the shared
  catalog, until the next refresh on the server.
- Choose the name once: under a new name the books are listed again, beside the old entries.
- It can't overlap the team folder or the material folder, or share a name with a folder of the team library.
  `--own-folder ""` removes the setting; books already listed stay in the catalog.

## Decisions for the folder owner

1. **Restricted works.** Claude-processed pages go to Anthropic. A book marked restricted
   (`amocr fetch --restricted`) makes every Claude step refuse to run for it. A list kept on the drive
   that the tool enforces everywhere would be a small change.
2. **Locking.** Proton has no locks. Claims (one book, one holder, on the Library page) keep two people
   off the same book; page results are append-only and merge safely; `book.json` and `book.txt` are
   regenerated on push, so the last push wins for those. On the server, a save made after someone else's
   is refused with their name.
3. **Who uses Claude.** A paid Claude plan (Pro or higher) per member who uses it. The local engines,
   the free checks, the Local AI and proofreading cost nothing.

## Notes

- **Tesseract on Macs:** on Apple Silicon, Homebrew's tessdata is `/opt/homebrew/share/tessdata`, not
  `/usr/local/share/tessdata` (the Intel location older instructions give). `amocr setup-models` puts
  the pinned models in `data/tessdata` instead, with no admin rights.
- **Proton on a Mac over SSH** may need the keychain unlocked first
  (`security unlock-keychain ~/Library/Keychains/login.keychain-db`).
- **Not yet tried:** Proton on the Windows server (sync is tested against a fake drive only).

## Checklist

- [ ] The material folder exists, outside the library, in a share of its own
- [ ] Volunteers: viewer on the library, editor on the material folder; links reviewed
- [ ] Backup of the library outside Proton
- [ ] Restricted works decided and marked restricted
- [ ] Members pointed to the [proofreading guide](proofreading-guide.md) or the
      [volunteer guide](volunteer-guide.md)
