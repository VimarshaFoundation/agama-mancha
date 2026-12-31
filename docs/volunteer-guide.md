# Volunteer guide: helping with a computer

For anyone helping the team, no programming needed. There are three ways to help:

| Way | Needs | Guide |
|---|---|---|
| **Proofread or validate pages** | a browser and an invite to the team's server | [proofreading guide](proofreading-guide.md) |
| **Lend a computer to the server**: read scans (OCR), make the Local AI edits, read verses aloud, draft word-by-word readings, answer your own questions with your Claude | this repository set up, and a member's token | this guide, sections 1–3 |
| **OCR a book on your own computer** and upload it to the team's drive | this repository set up, Proton Drive access, a Claude plan | this guide, sections 1, 2 and 4 |

If a step fails, [troubleshooting](#troubleshooting) at the end covers the common problems, and
`uv run amocr doctor` always tells you what's missing.

## Keeping the shared drive safe

You can't damage the original books: you have read-only access to them. The tool only adds files to the
team's **material folder**; it has no way to delete, move or rename anything, and Claude is blocked from
running Proton commands that change the drive. Please don't work around those blocks, and don't use
other Proton tools on the team folders while a Claude session is running.

## 1. What you need

- A Mac (Apple Silicon or Intel), a Windows PC, or Linux. A Mac with Apple silicon (or a PC with an
  NVIDIA GPU) can run Surya, the better OCR engine, and the reading-aloud voice.
- A **Claude** subscription (Pro or higher), for Claude Code: it sets up your computer, and does the
  careful reading (page review, word-by-word readings, your own questions).
- To lend your computer to the server: a **member's token** from the server (*Account* → issue a
  listener token, or ask the coordinator).
- To OCR a book on your own computer: a **Proton account** the coordinator has invited to the library
  (viewer) and the material folder (editor). A shared *link* is not enough: ask for an invitation.

## 2. Setup with Claude

1. **Install Claude Code** and sign in with your Claude account: https://claude.com/claude-code (one
   command to paste into Terminal on a Mac, or PowerShell on Windows).
2. **Get this repository and start Claude in it.** In Terminal (Mac, Linux) or PowerShell (Windows):
   ```sh
   git clone https://github.com/VimarshaFoundation/agama-mancha.git
   cd agama-mancha
   claude
   ```
   If your Mac asks to install "command line developer tools" for `git`, say yes and run the commands
   again. Always start Claude from this folder: that's what loads the project's rules and safety checks.
3. **Say:**
   > Set me up

   Claude checks what's missing and installs it (the reading models, the Proton Drive tool), and asks
   you for permission before it runs commands, your **Proton sign-in** if you'll use the drive (a link
   to open in your browser), your **name** as it should appear on your work, and the shared folders.
   Anything that needs your computer's password, Claude gives you as a command to type yourself,
   starting with `!`. Claude never asks for passwords. It finishes with `uv run amocr doctor`.

From now on, start Claude from inside the `agama-mancha` folder: `cd ~/agama-mancha`, then `claude`.

## 3. Lending your computer to the server

**Connect it**, once: put the server's address and your token in a private file (in your own terminal,
not in a chat):

```sh
mkdir -p ~/.config/agama-mancha
nano ~/.config/agama-mancha/hosted.env     # AGAMA_SERVER=https://agamamancha.org  and  AGAMA_TOKEN=am_…
chmod 600 ~/.config/agama-mancha/hosted.env
uv run librarian hosted check              # "connected to … as <your name>"
```

Then, whichever you like:

- **OCR and the Local AI**, for everyone: `uv run --extra surya amocr helpers --engines surya`. It
  reads queued pages and makes the Local AI edits proofreaders ask for, until you press Ctrl-C. (Surya
  needs `uv sync --extra surya`; the Local AI needs Ollama with its model.)
- **Your own questions**, answered by your Claude: in Claude Code, say *"listen to the chats on the
  hosted server"*.
- **Word-by-word readings** of verses, drafted by your Claude: say *"read the next verses of ET-0002
  word by word"*, then `uv run librarian --hosted words push` ([librarian](librarian.md), "Words").
- **Verses read aloud** by the local voice: `uv run librarian audio todo ET-0002`, then
  `uv run scripts/voice/read_aloud.py data/library/audio/todo/ET-0002.json`, then
  `uv run librarian --hosted audio push` ([librarian](librarian.md), "Listen").

More on each in [hosted-server.md](hosted-server.md), "Members' machines".

## 4. OCR a book on your own computer

1. **Claim it.** On the app's **Library** page (`uv run amocr start`), find a book nobody is working on
   and press **Work on this**. It asks whether the text is
   restricted, tells the team the book is yours and downloads it. Or tell Claude
   > Start OCR on /shared-with-me/<library>/<path>/<book>.pdf

   and it claims, downloads and starts. Say if the book is restricted: restricted books are never sent
   to Claude, and the tool refuses if anyone tries. By hand: `uv run amocr fetch "<path>"` (add
   `--restricted` if it is). The book gets an id like `B-1a2b3c4d5e`, the same on everyone's computer.
2. **Let the computer read it**, free: `uv run amocr ocr B-1a2b3c4d5e` (Tesseract, about a second a
   page, with the book's languages), and `--engine surya` for Surya if you have it.
3. **Let Claude check it.** In Claude Code, say
   > Continue OCR on book B-1a2b3c4d5e

   Claude prepares the next 10 pages, checks every line against the scan, follows the reading rules in
   `CLAUDE.md` (transcribe what is printed, never "improve" the text, never drop a line, flag anything
   unclear), stores the results and uploads them. Each page uses part of your Claude plan; ten pages a
   session is a comfortable pace. Next time, say the same sentence and it continues.
4. **Upload** happens after each batch; by hand: `uv run amocr push B-1a2b3c4d5e`. Results appear in the
   material folder under the same path as the book, and the Library page shows your progress.
5. **Look at the result** (optional): `uv run amocr serve` opens the scan and text side by side.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `amocr doctor` says *team folder not reachable* | Run `proton-drive auth login` again. Check the folder name with `proton-drive filesystem list /shared-with-me`. If the folder isn't listed, ask the coordinator to invite your Proton account. |
| I only have a link and a password | The tool can't use links. Ask the coordinator to invite your Proton account to the folder. |
| Proton login fails over SSH on a Mac (Keychain errors) | Unlock the keychain first: `security unlock-keychain ~/Library/Keychains/login.keychain-db`, or sign in from a terminal on the Mac itself. |
| `tesseract language 'san'` or `'hin'` missing | Mac: `brew install tesseract-lang`. Windows: rerun the Tesseract installer and tick Sanskrit and Hindi. |
| `checksum mismatch` | The PDF changed since it was registered. Tell the coordinator; don't work on it until it's sorted out. |
| Claude says "finished pages not imported" | Run `uv run amocr claude-import <book> --ready`, then continue. |
| A warning says *possible dropped lines* | Open the page in the viewer and compare with the scan. Tell a proofreader if a line is missing. |
| Someone else uploaded pages for my book | Run `uv run amocr pull <book>` to bring them down. Your own files are never overwritten. |
| Claude limit reached | Stop. Push what's done (`uv run amocr push <book>`). Continue another day. |

---

## Manual setup

The same steps Claude does, for setting up without it or fixing something by hand.

### Mac

Open **Terminal** (press ⌘ + Space, type `terminal`, press Enter) and paste
these lines one at a time.

1. Install Homebrew, if you don't have it (it asks for your Mac password):
   ```sh
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```
2. Install the tools:
   ```sh
   brew install git uv tesseract tesseract-lang
   ```
3. Get the Proton Drive command-line tool and put it where your Mac finds it:
   ```sh
   mkdir -p ~/bin
   curl -sSLo ~/bin/proton-drive https://proton.me/download/drive/cli/0.9.0/darwin-arm64/proton-drive
   chmod +x ~/bin/proton-drive
   ```
   On an Intel Mac use `darwin-x64` instead of `darwin-arm64`. If a newer
   version is listed on https://proton.me/download/drive/cli/index.html, it
   should also work; this guide was tested with 0.9.0.
4. Install Claude Code: follow https://claude.com/claude-code, then run
   `claude` once and sign in with your own Claude account.
5. Get the repository and its Python packages:
   ```sh
   cd ~
   git clone https://github.com/VimarshaFoundation/agama-mancha.git
   cd agama-mancha
   uv sync
   ```

### Windows

Open **PowerShell** (Start menu, type `powershell`).

1. Install Git and uv:
   ```powershell
   winget install -e --id Git.Git
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
   Close and reopen PowerShell afterwards.
2. Install Tesseract from https://github.com/UB-Mannheim/tesseract/wiki. In the
   installer, under *Additional script data* tick **Devanagari**, and under
   *Additional language data* tick **Sanskrit** and **Hindi**. Then add
   `C:\Program Files\Tesseract-OCR` to your PATH (Start → "Edit the system
   environment variables" → Environment Variables → Path → New).
3. Download `proton-drive.exe` from
   https://proton.me/download/drive/cli/index.html (windows-x64) and save it
   in a folder such as `C:\Tools\`.
4. Install Claude Code (https://claude.com/claude-code) and sign in.
5. Get the repository:
   ```powershell
   cd ~
   git clone https://github.com/VimarshaFoundation/agama-mancha.git
   cd agama-mancha
   uv sync
   ```

### Linux (Debian/Ubuntu; other distributions have the same packages under similar names)

1. Install the tools:
   ```sh
   sudo apt install git curl tesseract-ocr tesseract-ocr-san tesseract-ocr-hin
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```
2. Get the Proton Drive CLI (`linux-arm64` on ARM machines):
   ```sh
   mkdir -p ~/bin
   curl -sSLo ~/bin/proton-drive https://proton.me/download/drive/cli/0.9.0/linux-x64/proton-drive
   chmod +x ~/bin/proton-drive
   ```
   It keeps your Proton sign-in in the system keyring (libsecret, e.g. GNOME
   Keyring). On a server without a desktop, set
   `PROTON_DRIVE_CREDENTIALS_STORE=pass` and set up `pass` instead.
3. Install Claude Code (https://claude.com/claude-code) and sign in.
4. Get the repository: same commands as for the Mac (step 5).

### All systems: Proton sign-in and settings

1. Sign in to Proton Drive (a browser window opens; if it doesn't, open the
   printed link on any device and keep the terminal open until it finishes):
   ```sh
   proton-drive auth login
   ```
   On Windows use the full path, e.g. `C:\Tools\proton-drive.exe auth login`.
2. Accept the team folder invitation, if you haven't in the browser:
   ```sh
   proton-drive invitation list
   proton-drive invitation accept <id from the list>
   ```
3. Find the exact folder names:
   ```sh
   proton-drive filesystem list /shared-with-me
   ```
4. Tell the tool your name (credited on every page you do), the library
   folder and the material folder:
   ```sh
   uv run amocr init --operator "Your Name" --proton-root "/shared-with-me/<library>" --material "/shared-with-me/[OCR Mirror]/Agama Mancha"
   ```
   Windows only, also: `uv run amocr init --proton-bin "C:\Tools\proton-drive.exe"`
5. Check everything:
   ```sh
   uv run amocr doctor
   ```
   Every line should say `ok`. Fix any `NO` line using the hint below it.

Optional on every system: `uv run amocr setup-models` downloads the exact
Sanskrit/Hindi models the rest of the team uses (pinned and checksum-verified),
and `uv run amocr setup-proton` downloads the Proton Drive tool for your
machine, so you don't need the downloads above.
