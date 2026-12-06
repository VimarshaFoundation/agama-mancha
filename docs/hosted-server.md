# The hosted server

Agama Mancha runs as one members-only server that the team uses from a browser: the Library,
Proofreading and the Librarian. Members' machines connect **out** to it to help: they read pages for
OCR, make the Local AI edits, read verses aloud, and answer each member's own questions with that
member's own Claude. The server never connects to anyone's machine. Proton Drive stays the team's store;
the server keeps its working copy in step with it.

The team's server is **https://agamamancha.org**: a Mac, in an account of its own, reached through a
Cloudflare Tunnel and deployed from GitHub on every merge ([deploy-mac.md](deploy-mac.md)). This guide
covers what is the same on any server (members, sync, members' machines), and how to run one on a
Windows machine on a home network; on a Linux VPS, see [deploy-vps.md](deploy-vps.md).

## The server, on Windows

In PowerShell:

```powershell
# 1. Tools: git, uv, Ollama (with the embedding model the library's search uses)
winget install --id Git.Git -e
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
winget install --id Ollama.Ollama -e
ollama pull bge-m3

# 2. The code
cd $HOME
git clone https://github.com/VimarshaFoundation/agama-mancha.git
cd agama-mancha
uv sync --extra librarian

# 3. The data: copy data\ from the machine that has it (the library, its index, the books)

# 4. Yourself as the first member: it prints a one-time invite link to choose your password
uv run amocr member add "Your name" --role admin

# 5. Start it in the background (it logs to data\serve.log)
scripts\windows\serve.cmd
```

When Windows asks whether to allow it through the firewall, allow it on **private networks** only, or
allow the port once, which survives updates (as administrator):

```powershell
New-NetFirewallRule -DisplayName "Agama Mancha 8770" -Direction Inbound -Protocol TCP -LocalPort 8770 -Action Allow -Profile Private
```

Open the invite link with `HOST` replaced by `localhost` (or the machine's address, from `ipconfig`,
on another device), and choose a password of 10 characters or more; the link works once, for 7 days.
From then on `http://<address>:8770` shows the sign-in page until you sign in. Your name in the title
band opens **Account**: change your password, issue a listener token, download your Claude helper.

The `.cmd` files run the `.ps1` scripts with a one-off bypass of Windows' script policy. Type the
`.cmd`: in PowerShell, `scripts\windows\redeploy` without it picks the `.ps1`, which the policy blocks.

### Updates

**Redeploy** stops the server, pulls `main`, updates the dependencies and starts it again. `data\`
isn't in git and is never touched; local edits to the code make it stop rather than overwrite them.

```powershell
scripts\windows\redeploy.cmd          # only if main changed
scripts\windows\redeploy.cmd -Force   # restart anyway
scripts\windows\auto-redeploy.cmd     # a scheduled task: every 15 minutes, redeploy when main changed
```

The scheduled tasks run in your desktop session, so their windows flash briefly. If the server isn't
answering after an update (`curl.exe -s http://127.0.0.1:8770/api/version` prints nothing), run
`scripts\windows\redeploy.cmd -Force`; `data\serve.log` and `data\redeploy.log` say what happened.

## Members

| Command (on the server) | What it does |
|---|---|
| `uv run amocr member add "Anna" --role proofreader` | adds Anna; prints her invite link to send her |
| `uv run amocr member invite "Anna"` | a new invite link, for a forgotten password |
| `uv run amocr member token "Anna"` | a new listener token for her own machine (or she issues one under *Account*) |
| `uv run amocr member list` / `remove "Anna"` | who's there, and whether they've set a password; remove (signs them out) |

Roles: **reader** (reads and studies), **proofreader**, **validator** (checks someone else's proofread
pages), **coordinator** (also queues books for OCR), **admin** (everything).

Every page, scan and API call needs a signed-in session or a member's token; pages without one go to
the sign-in page. Five wrong passwords lock a name for a minute; sessions last 30 days. Passwords,
sessions and tokens are kept only as hashes, in `data\hosted\` on the server, never in GitHub or a
chat. `amocr sync` backs that folder up daily to Proton, encrypted to the admin's key
([deploy-mac.md](deploy-mac.md), "Backups").

## Keeping the server in step with Proton Drive

The server works on its own copy of each book (`data\works\`); Proton stays the team's store.
**`amocr sync`** brings the two together:

- **Books:** pulls new readings and saved pages that others pushed, never overwriting the server's
  files (a different copy on Proton is reported); pushes the server's readings, saved text, history and
  status when something changed since the last push. A book added from a file rather than the library
  (a manuscript from a microfilm, say) is backed up the same way, under `<material folder>/Added from
  files/`, with its PDF uploaded there once, since the library on Proton has no copy of it.
- **Study readings** (`<material folder>/library/words/`): merged verse by verse; a checked reading is
  never replaced by an unchecked one, and each must still spell its verse.
- **Recordings** (`<material folder>/library/audio/`): one a person listened to is never replaced by an
  unlistened copy.

Once, on the server: sign in to Proton (in your own browser; never share the password), and tell amocr
where the folders are and the name to credit:

```powershell
uv run amocr setup-proton
proton-drive auth login                  # or the full path setup-proton printed
uv run amocr init --operator "Agama Mancha server" --proton-root "/shared-with-me/<team folder>" --material "/shared-with-me/[OCR Mirror]/Agama Mancha"
uv run amocr doctor                      # the Proton lines should say ok
scripts\windows\sync.cmd                 # once, now
scripts\windows\auto-sync.cmd            # every 30 minutes from now on
```

Each run adds a line per book to `data\sync.log`; one sync runs at a time, and a book that fails
doesn't stop the others.

## Members' machines

### Connecting

Each helping machine keeps the server's address and the member's token in a private file. In the
member's own terminal:

```sh
mkdir -p ~/.config/agama-mancha
nano ~/.config/agama-mancha/hosted.env     # AGAMA_SERVER=https://agamamancha.org  and  AGAMA_TOKEN=am_…
chmod 600 ~/.config/agama-mancha/hosted.env
uv run librarian hosted check              # never prints the token
```

| It says | Meaning |
|---|---|
| `connected to … as <name>` | ready |
| `… is this machine's own address` | the file has this machine's address; use the server's |
| `can't reach …` | the address is wrong, or the server isn't running (for a server at home: the machines aren't on the same network, or a firewall blocks port 8770) |
| `reached …, but it refused` | the token is wrong or was re-issued |

On a Mac, macOS may block Python from reaching other machines on the home network; the tools notice and
make their calls through `curl` instead (the token passes on curl's standard input, never the command
line). Allowing the terminal app under System Settings → Privacy & Security → Local Network also works.

### Helping: OCR and the Local AI

```sh
uv run --extra surya amocr helpers --engines surya     # the OCR worker and the Local AI together
```

`amocr helpers` runs what the machine can: the **OCR worker** if it has an engine (Surya, Tesseract),
and the **Local AI** (the edits proofreaders describe) if Ollama answers with its model. A server whose
own machine runs Ollama with that model makes these edits itself, so there no helper is needed for them. `--no-ocr` or
`--no-local-ai` leaves one out. Ctrl-C stops both: the page being read finishes, and pages still leased
go back to the queue. Both serve everyone's work; Claude is never a worker.

**The queue.** A coordinator queues a book on the server (`uv run amocr queue <book> --engine tesseract`,
then `--engine surya`; [coordinator guide](coordinator-guide.md)). A worker leases 10 pages at a time;
a lease lasts 15 minutes, so a stopped worker's pages go back to the queue; a page that fails three
times is set aside. Each reading is saved like a local one, never over an existing one, and credited to
the member. Each page carries its book's Tesseract models ([engines](engines.md)); workers need them
installed (`uv run amocr setup-models`). The **Library** page shows each queued book's progress and time
left, and which workers are online; a book's **Pages** map marks queued pages.

### Answering a member's own questions: Claude

Each member's questions (the Proofread chat, *Check with Claude*, *Study with Claude*) are answered by
**their own Claude**, on their own plan, never shared.

- **In Claude Code** on their machine, say *"listen to the chats on the hosted server"*. Claude runs
  `uv run amocr listen --hosted` in the background, which waits for the member's next question from
  either chat, answers it, and waits again. While it waits, the panels show *Claude is listening*.
- **Without a terminal (Windows):** **Account → Download my Claude helper** gives a file with the
  server's address and a personal helper token inside. Double-clicking it installs Claude Code the
  first time and opens the Claude sign-in (a paid plan, Pro or higher); from then on it answers the
  member's questions while its window is open. The server builds each task, so improving the prompts
  reaches every helper without a new download. If Windows shows *Windows protected your PC*, choose
  *More info* → *Run anyway*.

Restricted books are never handed to any Claude.

### Study readings and recordings

Word-by-word readings and verses read aloud are made on members' machines and sent to the server:
`uv run librarian --hosted words push` and `uv run librarian --hosted audio push` ([librarian](librarian.md)).

## Not there yet

Data stays in files, not a database. The website has no gate in front of the app's own sign-in yet
([plan](plan.md), "A gate in front of the server"). A server at home speaks plain HTTP, which is fine
on a home network only; on the internet it sits behind HTTPS (the Cloudflare Tunnel, or a VPS's).
