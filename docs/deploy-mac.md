# Hosting Agama Mancha on a Mac, through Cloudflare

Agama Mancha can run on a Mac (the Mac Studio) in an account of its own, reached from anywhere at an
HTTPS address through a **Cloudflare Tunnel**: `cloudflared` on the Mac connects *out* to Cloudflare,
so no port is opened on the router and the app itself listens on 127.0.0.1 only.

Four launchd jobs run as that account, as system daemons, so they keep running after a restart and
whether or not anyone is signed in to it (`scripts/macos/install.sh`):

| Job | What it does | Log (in `data/`) |
|---|---|---|
| `org.agamamancha.server` | the app (`amocr serve --hosted`), members only, on 127.0.0.1:8770; restarted if it stops | `serve.log` |
| `org.agamamancha.tunnel` | `cloudflared`: `https://agama.<your domain>` → 127.0.0.1:8770 | `tunnel.log` |
| `org.agamamancha.deploy` | every 5 minutes: when `main` changed, pull it, `uv sync`, restart the server | `redeploy.log` |
| `org.agamamancha.sync` | every 30 minutes: `amocr sync` with Proton Drive | `sync.log` |

**Releases** come from `main`, as on the VPS: merge a pull request and the Mac runs it within
5 minutes. GitHub never connects to the Mac (the `deploy` workflow's `VPS_DEPLOY` stays off).

Below, *the account* is the one the server runs in (here `vimarsha`), and *an administrator* is an
account that can use `sudo`. The account needs no administrator rights.

## 1. As an administrator, once

```sh
brew install cloudflared          # into /opt/homebrew/bin, usable by every account
```

**Ollama.** The server uses this Mac's Ollama with `bge-m3` for the library's search, at
`http://127.0.0.1:11435` (the port the Mac Studio's Ollama listens on). It must be running for search
to work; if it runs in another account's login session, that account must stay signed in (or run
Ollama headless). A different address goes in the account's `~/.config/agama-mancha/server.env`
as `AMOCR_OLLAMA=http://127.0.0.1:<port>`.

**Remote Login** (System Settings → General → Sharing) lets you copy the data in over SSH (step 2);
the account must be allowed under *Allow access for*.

## 2. As the account, once

Sign in to the account (or `ssh vimarsha@<mac>.local`), then:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh          # uv, into ~/.local/bin
git clone https://github.com/vmkonda/agama-mancha.git ~/agama-mancha
cd ~/agama-mancha && ~/.local/bin/uv sync --extra librarian
```

**The data.** Copy the current server's `data\` folder (library, search index, books, members,
proofreading) to `~/agama-mancha/data/`, once, while that server is stopped so nothing changes
during the copy. From the Windows machine:

```powershell
scp -r data vimarsha@<mac>.local:agama-mancha/
```

`data/hosted/` holds the members, password hashes, sessions and tokens: it goes from machine to
machine directly, never through Proton or GitHub. Starting fresh instead: `uv run amocr member add
"Your name" --role admin` prints an invite link.

**Proton Drive, for `amocr sync`:** `uv run amocr setup-proton`, then sign in with the Proton tool's
`auth login` in a browser (the person who owns the Proton account does this; the password is never
shared), then:

```sh
uv run amocr init --operator "Agama Mancha server" --proton-root "/shared-with-me/<team folder>" --material "/shared-with-me/[OCR Mirror]/Agama Mancha"
uv run amocr doctor          # the Proton lines should say ok
```

**The tunnel.** The domain must be on Cloudflare (its DNS managed there). Then:

```sh
cloudflared tunnel login                          # a browser: choose the domain; saves ~/.cloudflared/cert.pem
cloudflared tunnel create agama-mancha            # prints the tunnel's id; saves ~/.cloudflared/<id>.json
cloudflared tunnel route dns agama-mancha agama.<your domain>
cp scripts/macos/cloudflared-config.yml.example ~/.cloudflared/config.yml
nano ~/.cloudflared/config.yml                    # the id (twice), the account name, the host name
```

`~/.cloudflared/` holds the tunnel's credentials: keep it private to the account, never in git.

## 3. As an administrator: start it

```sh
sudo /Users/vimarsha/agama-mancha/scripts/macos/install.sh vimarsha
sudo launchctl list | grep agamamancha          # a pid for server and tunnel; deploy and sync run on a timer
curl -s http://127.0.0.1:8770/api/version       # {"code": "<commit>"}
```

Then open `https://agama.<your domain>`: the sign-in page. Running `install.sh` again replaces the
jobs (do that after adding the tunnel's config, or if the jobs themselves change in a pull request);
`sudo …/install.sh vimarsha --remove` stops and removes them.

Cloudflare passes `X-Forwarded-Proto: https`, so the sign-in cookie is marked Secure. Requests may
stay open for up to 100 seconds there, which covers the listeners' 55-second waits. Don't put
Cloudflare Access in front of the whole site: helpers and listeners sign in with their tokens, not
through a browser.

## 4. Switching the team over

1. Stop the Windows server and remove its scheduled tasks
   (`Unregister-ScheduledTask -TaskName "Agama Mancha redeploy","Agama Mancha sync" -Confirm:$false`),
   so only the Mac writes to Proton from then on.
2. Copy `data\` to the Mac (above), install the jobs, check the sign-in page.
3. On each member's machine, set `AGAMA_SERVER=https://agama.<your domain>` in
   `~/.config/agama-mancha/hosted.env` (the token stays the same: it's in `data/hosted/`), then
   `uv run librarian hosted check`.
4. Restart the helpers and listener (`amocr helpers`, `amocr listen --hosted`) so they use the new
   address; on the Mac Studio itself they run in the members' own accounts, not the server's.

## Day to day

| | |
|---|---|
| release | merge a pull request into `main` (live within 5 minutes) |
| update now | as the account: `scripts/macos/deploy.sh` (`--force` restarts anyway) |
| roll back | revert the pull request; in an emergency `touch data/deploy.paused` then `scripts/macos/deploy.sh <commit>`; `rm data/deploy.paused` to resume |
| logs | `tail -f data/serve.log`; also `tunnel.log`, `redeploy.log`, `sync.log` |
| restart | `scripts/macos/deploy.sh --force` (or `sudo launchctl kickstart -k system/org.agamamancha.server`) |
| members | `uv run amocr member add "Name" --role proofreader` (prints an invite link) |
| backups | `data/hosted/` (members) privately, e.g. nightly to another machine; the books are on Proton through sync |

If `sync.log` says the Proton tool isn't signed in although `uv run amocr doctor` is fine when you're
signed in to the account, the Proton sign-in isn't readable without a login session: sign in to the
account once after each restart of the Mac (fast user switching keeps it signed in).
