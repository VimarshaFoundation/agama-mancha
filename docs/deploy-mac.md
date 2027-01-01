# Hosting Agama Mancha on a Mac, through Cloudflare

The team's server runs this way, at https://agamamancha.org: on a Mac in an account of its own,
reached from anywhere at an HTTPS address through a **Cloudflare Tunnel**: `cloudflared` on the Mac connects *out* to Cloudflare,
so no port is opened on the router and the app itself listens on 127.0.0.1 only.

Three launchd jobs run as that account, as system daemons, so they keep running after a restart and
whether or not anyone is signed in to it (`scripts/macos/install.sh`):

| Job | What it does | Log (in `data/`) |
|---|---|---|
| `org.agamamancha.server` | the app (`amocr serve --hosted`), members only, on 127.0.0.1:8770; restarted if it stops | `serve.log` |
| `org.agamamancha.tunnel` | `cloudflared`: `https://agamamancha.org` → 127.0.0.1:8770, and SSH for deploys | `tunnel.log` |
| `org.agamamancha.sync` | every 30 minutes: `amocr sync` with Proton Drive | `sync.log` |
| `org.agamamancha.ocr` | optional: OCR workers reading the server's queue with Surya (OCR, below) | `ocr.log` |
| `org.agamamancha.voice` | optional: the AI voice reading works aloud (Reading aloud, below) | `voice.log` |

**Releases** come from `main`, as on the VPS: when a pull request is merged, GitHub Actions runs
the tests, then connects to the Mac over SSH **through the tunnel**, and runs
`scripts/macos/deploy.sh`, which pulls `main`, updates the dependencies and restarts the server
(log: `redeploy.log`, and the workflow's log on GitHub). Two locks keep that SSH door shut to
everyone else: Cloudflare Access lets through only GitHub's service token, and the key GitHub holds
can run nothing but the deploy script. The Mac still opens no port to the internet.

Below, *the account* is the one the server runs in (written `<account>` below), and *an administrator* is an
account that can use `sudo`. The account needs no administrator rights.

## 1. As an administrator, once

```sh
brew install cloudflared          # into /opt/homebrew/bin, usable by every account
```

**Ollama.** The server uses this Mac's Ollama with `bge-m3` for the library's search, at
the library's default Ollama address (`src/librarian/index.py`). It must be running for search
to work; if it runs in another account's login session, that account must stay signed in (or run
Ollama headless). A different address goes in the account's `~/.config/agama-mancha/server.env`
as `AMOCR_OLLAMA=http://127.0.0.1:<port>`. With a Local AI model there too (`muse-glimmer-1.5:30b-nvfp4`, which
needs Ollama 0.40.25 or newer; else `qwen4:35b-a3b-nvfp4` or `qwen3.8:27b-mlx`; the server uses the first it finds),
the server makes the edits proofreaders describe itself; no helper is needed for them
(`AMOCR_LOCAL_AI=off` in `server.env` leaves them to helpers).

**Remote Login** (System Settings → General → Sharing): on, with the account allowed under *Allow
access for*. GitHub's deploys come in through it (via the tunnel), and you can copy the data in
over it (step 2). For SSH, turn off password sign-in so only keys work: in
`/etc/ssh/sshd_config.d/100-agama.conf` put `PasswordAuthentication no` and
`KbdInteractiveAuthentication no`, then turn Remote Login off and on again.

## 2. As the account, once

Sign in to the account (or `ssh <account>@<mac>.local`), then:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh          # uv, into ~/.local/bin
git clone https://github.com/VimarshaFoundation/agama-mancha.git ~/agama-mancha
cd ~/agama-mancha && ~/.local/bin/uv sync --extra librarian
```

**The data.** Copy the current server's `data\` folder (library, search index, books, members,
proofreading) to `~/agama-mancha/data/`, once, while that server is stopped so nothing changes
during the copy. From the Windows machine:

```powershell
scp -r data <account>@<mac>.local:agama-mancha/
```

**The site's address**, for the invite links `amocr member add` prints: in
`~/.config/agama-mancha/server.env`, `AMOCR_PUBLIC_URL=https://agamamancha.org`.

`data/hosted/` holds the members, password hashes, sessions and tokens: it goes from machine to
machine directly, never through GitHub, and to Proton only encrypted (Backups, below). Starting fresh instead: `uv run amocr member add
"Your name" --role admin` prints an invite link.

**Proton Drive, for `amocr sync`** (Proton for the server, below):

```sh
uv run amocr setup-proton
uv run amocr init --operator "Agama Mancha server" --proton-root "/shared-with-me/<team folder>" --material "/shared-with-me/[OCR Mirror]/Agama Mancha"
scripts/macos/proton-pass-setup.sh        # the sign-in, kept where the background jobs can read it
```

**The tunnel.** The site is `https://agamamancha.org`; the domain's DNS must be managed by
Cloudflare. GitHub's deploys use a second host name on it, `<ssh host>` below: pick a subdomain that
says nothing about what it is, and keep it out of the repository (it goes only in GitHub's secrets
and Cloudflare). Then:

```sh
cloudflared tunnel login                          # a browser: choose the domain; saves ~/.cloudflared/cert.pem
cloudflared tunnel create agama-mancha            # prints the tunnel's id; saves ~/.cloudflared/<id>.json
cloudflared tunnel route dns agama-mancha agamamancha.org
cloudflared tunnel route dns agama-mancha <ssh host>      # for GitHub's deploys
cp scripts/macos/cloudflared-config.yml.example ~/.cloudflared/config.yml
nano ~/.cloudflared/config.yml                    # the id (twice), the account name, the host names
```

`~/.cloudflared/` holds the tunnel's credentials: keep it private to the account, never in git.

## 3. As an administrator: start it

```sh
sudo /Users/<account>/agama-mancha/scripts/macos/install.sh <account>
sudo launchctl list | grep agamamancha          # a pid for server and tunnel; deploy and sync run on a timer
curl -s http://127.0.0.1:8770/api/version       # {"code": "<commit>"}
```

Then open `https://agamamancha.org`: the sign-in page. Running `install.sh` again replaces the
jobs (do that after adding the tunnel's config, after changing it, or if the jobs themselves change
in a pull request); `sudo …/install.sh <account> --remove` stops and removes them.

Cloudflare passes `X-Forwarded-Proto: https`, so the sign-in cookie is marked Secure. Requests may
stay open for up to 100 seconds there, which covers the listeners' 55-second waits. Don't put
Cloudflare Access in front of the website: helpers and listeners sign in with their tokens, not
through a browser. Access goes only in front of `<ssh host>` (next).

## 4. Deploys from GitHub

**Cloudflare Access** (Cloudflare dashboard → Zero Trust; the free plan is enough):

1. **Access → Service Auth → Service Tokens → Create**, named `github-deploy`. Copy its *Client ID*
   and *Client Secret* straight into GitHub (below); Cloudflare shows the secret only once.
2. **Access → Applications → Add → Self-hosted**: domain `<ssh host>`, one policy
   with action **Service Auth** that includes only the service token `github-deploy`. Nothing else
   gets through, not even a browser.

**The deploy key.** On your own machine, a key used for nothing else:

```sh
ssh-keygen -t ed25519 -f agama-deploy -N "" -C "github-actions deploy"
```

As the account, in `~/.ssh/authorized_keys` (create `~/.ssh` with `mkdir -m 700 ~/.ssh`), add the
public key **restricted to the deploy script**, so this key can do nothing else, whatever it's asked:

```
command="/Users/<account>/agama-mancha/scripts/macos/deploy.sh",restrict ssh-ed25519 AAAA… github-actions deploy
```

The script reads what the workflow sends only as `deploy` or `deploy <commit>`, and deploys a commit
only if it is on `main`; anything else is refused.

**The Mac's host key**, for GitHub to pin (on the Mac):

```sh
echo "<ssh host> $(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)"
```

**GitHub:** **Settings → Environments → New environment → `production`**, with these
**environment secrets**:

| Secret | Value |
|---|---|
| `VPS_HOST` | `<ssh host>` |
| `VPS_USER` | `<account>` |
| `VPS_SSH_KEY` | the **private** key (`agama-deploy`, the whole file) |
| `VPS_KNOWN_HOSTS` | the host-key line above |
| `CF_ACCESS_CLIENT_ID` | the service token's Client ID |
| `CF_ACCESS_CLIENT_SECRET` | the service token's Client Secret |

(The names say VPS for history; they mean the server, wherever it runs.) Under the environment, set
**Deployment branches → `main` only**, and if you want each deploy to wait for a click, **Required
reviewers**. Then delete the private key from your machine: GitHub has the only copy it needs.

**Switch deploys on** last: **Settings → Secrets and variables → Actions → Variables → New repository
variable**, `VPS_DEPLOY` = `on`. Then **Actions → deploy → Run workflow** (empty commit) for the first
deploy; its log ends with `running <commit> (was <commit>)`. If the server doesn't answer with the new
commit within two minutes, the job fails and shows the server's last log lines; the previous code
isn't restored automatically: run the workflow with the last good commit.

## 5. Switching the team over

1. Stop the Windows server and remove its scheduled tasks
   (`Unregister-ScheduledTask -TaskName "Agama Mancha redeploy","Agama Mancha sync" -Confirm:$false`),
   so only the Mac writes to Proton from then on.
2. Copy `data\` to the Mac (above), install the jobs, check the sign-in page.
3. On each member's machine, set `AGAMA_SERVER=https://agamamancha.org` in
   `~/.config/agama-mancha/hosted.env` (the token stays the same: it's in `data/hosted/`), then
   `uv run librarian hosted check`.
4. Restart the helpers and listener (`amocr helpers`, `amocr listen --hosted`) so they use the new
   address; on the server's Mac itself they run in the members' own accounts, not the server's.

## Day to day

| | |
|---|---|
| release | merge a pull request into `main` (or Actions → deploy → Run workflow) |
| roll back | revert the pull request; in an emergency, Run workflow with an earlier commit of `main` |
| pause deploys | set `VPS_DEPLOY` to anything but `on` |
| update by hand | as the account: `scripts/macos/deploy.sh` (`--force` restarts anyway) |
| logs | `tail -f data/serve.log`; also `tunnel.log`, `redeploy.log`, `sync.log` |
| is it up? | GitHub checks the site every 15 minutes (`.github/workflows/uptime.yml`) and emails a failed check; Actions -> uptime shows the history |
| revoke GitHub's access | delete the service token in Cloudflare, or the key's line in `~/.ssh/authorized_keys` |
| restart | `scripts/macos/deploy.sh --force` (or `sudo launchctl kickstart -k system/org.agamamancha.server`) |
| commands | as the account, always `uv run --no-sync amocr …`: a plain `uv run` re-syncs the environment and removes the extras (Librarian, Surya) the server runs with |
| members | `uv run --no-sync amocr member add "Name" --role proofreader` (prints an invite link) |
| a book's record changed by hand | (`amocr manuscript`, `amocr add`, a title): restart, since the server reads the books when it starts |
| backups | what only the server has (members, projects, chats, questions, rules): four a day, encrypted, by sync (Backups, below); the books, study readings and recordings through sync itself; the Library warns if it fails |

## OCR on the server's Mac

The Mac can read the OCR queue itself, as a service beside the server, instead of a helper in someone's
session. Members' helpers elsewhere still read in parallel. Once, as the account:

```sh
echo 'AMOCR_OCR=on' >> ~/.config/agama-mancha/server.env
cd ~/agama-mancha && uv sync --extra librarian --extra surya     # Surya; its models download on first use
```

The workers sign in like a member's helper: a member of their own (role proofreader), with its token in
`~/.config/agama-mancha/hosted.env` as `AGAMA_SERVER=http://127.0.0.1:8770` and `AGAMA_TOKEN=…`
(`uv run amocr member add "OCR (Mac Studio)" --role proofreader`, then `uv run amocr member token "OCR (Mac Studio)"`;
the readings are credited to it). Surya runs its model in `llama-server`: Homebrew's `llama.cpp`, or
the one inside the Ollama app, which the job finds. Then an administrator runs `install.sh` again.

One worker hands Surya 4 pages at a time. Measured on the Mac Studio (M4 Max) on 12 pages: one page at a
time 296 pages an hour; 4 together 439, with identical text; 8 together 446; 2 workers 339, 3 workers 389.
So one worker is the default; `AMOCR_OCR_WORKERS=2` in `server.env` runs more. A deploy restarts the
workers on the new code; a page being read goes back to the queue when its lease runs out.

## Reading words in context (ByT5-Sanskrit)

The word lookup splits words and compounds better when ByT5-Sanskrit reads them in their sentence
(docs/librarian.md, "Look up a word"). It runs inside the server, on the Mac's GPU. Once, as the account:

```sh
echo 'AMOCR_SEGMENTER=on' >> ~/.config/agama-mancha/server.env
cd ~/agama-mancha && uv sync --extra librarian --extra segmenter    # torch, transformers
```

Then deploy (or restart the server). The model (chronbmm/sanskrit5-multitask, 2.3 GB) downloads into the
account's Hugging Face cache the first time and loads in the background at each start (about 15 s); until it
is ready, lookups use the rule-based reading. `GET /api/librarian/lookup/status` says whether it is ready,
and why not if it failed. It needs about 3 GB of memory.

## Reading aloud on the server's Mac

The Librarian's **Read aloud** button (coordinators and admins) queues a work; the voice service reads its
verses without a recording with the local voice (`scripts/voice/read_aloud.py`, AI4Bharat Indic
Parler-TTS, "Aryan, slow"; about 8 s a verse on the M4 Max, plus ~10 s to load per batch of 40) straight
into `data/library/audio/`, which `amocr sync` backs up to Proton. Once, as the account:

```sh
echo 'AMOCR_VOICE=on' >> ~/.config/agama-mancha/server.env
```

The model (~3.5 GB) must be in the account's Hugging Face cache (`~/.cache/huggingface`): sign in once
with `uvx --from huggingface_hub hf auth login` (a Hugging Face account that has accepted the model's
terms) and run the voice once, or copy the cache from a member's account that has it. The service then
runs offline (`HF_HUB_OFFLINE=1`). Then an administrator runs `install.sh` again
(`org.agamamancha.voice`, log `voice.log`). It shares the GPU with Surya and the Local AI.

## Backups

What only the server has is backed up four times a day by the sync job: `data/hosted/` (members,
password and token hashes, sessions, projects, the OCR queue), each book's proofreading chat, questions
to people, learned fix rules and decisions, brief and glossary, the study chat, the evaluation
questions and members' own notes (only ever here, never synced in the clear). (The books' pages and readings, study readings and recordings go to Proton through the sync
itself.) It goes to `<material folder>/backups/hosted/` on Proton, **encrypted** with
[age](https://age-encryption.org): the material folder is shared with the team, and only the admin's
private key opens a backup. The server holds only the public key, so it can make backups but can't
open them. The last 7 also stay in `data/backups/` on the Mac. Once:

1. **The key, on the admin's own machine (not the server):**
   ```sh
   brew install age            # or the age release for Windows/Linux
   age-keygen -o ~/.config/agama-mancha/backup-key.txt && chmod 600 ~/.config/agama-mancha/backup-key.txt
   age-keygen -y ~/.config/agama-mancha/backup-key.txt      # the public key, age1…
   ```
   Keep a copy of `backup-key.txt` in a password manager: without it, no backup can be opened.
2. **The server:** an administrator installs `age` (`brew install age`); as the account, add the
   public key to `~/.config/agama-mancha/server.env` as `AMOCR_BACKUP_RECIPIENT=age1…`, then
   `uv run amocr backup --now` (it prints the file it uploaded). From then on sync does it every
   6 hours (`server backup:` in `sync.log`).

**Restoring** (on the server, with the server stopped, using the key from the admin's machine):

```sh
age -d -i backup-key.txt hosted-<date>.tar.gz.age | tar -xzf - -C ~/agama-mancha/data
```

Prefer a copy from `data/backups/` on the Mac, or one downloaded from Proton that you have checked
(`… | tar -tzvf -` lists it): anyone who knows the public key could put a file of their own in the
shared folder.

## Proton for the server

The Proton tool keeps its sign-in in the macOS keychain by default, and a launchd job can't open a
keychain, even while the account is signed in at the screen. So the server keeps it with **`pass`**
instead (the tool's `PROTON_DRIVE_CREDENTIALS_STORE`; `proton_store = "pass"` in `data/config.toml`):
a file encrypted with a GPG key of the account, with no passphrase, because the job must use it
unattended. Whoever controls the account can act as that Proton account, so it is **the server's own
Proton account**, not a person's: share `[OCR Mirror]/Agama Mancha` with it as editor and the archive
as viewer, nothing else. Once, as the account (an administrator first: `brew install gnupg pass`):

```sh
~/agama-mancha/scripts/macos/proton-pass-setup.sh     # makes the key and store, then the browser sign-in
```

`uv run amocr doctor` shows where the sign-in is kept and whether the folders are reachable. If Proton
can't be reached, the sync fails every part saying so (never "nothing on Proton yet"), and the Library
shows **Backup to Proton isn't working** until it succeeds again.

Pushes send only the files that changed since the last push (`data/works/<id>/pushed.json`);
`uv run amocr sync --push-all` sends everything again.
