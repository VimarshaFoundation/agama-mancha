#!/bin/bash
# Bring the Mac's Agama Mancha up to date with GitHub's main and restart it (docs/deploy-mac.md).
# Run by GitHub Actions over SSH, through the Cloudflare Tunnel (.github/workflows/deploy.yml), after
# every merge to main; or by hand, as the account that owns the checkout:
#   scripts/macos/deploy.sh                  # the latest main (restarts only if something changed)
#   scripts/macos/deploy.sh --force          # restart anyway
#   scripts/macos/deploy.sh deploy <commit>  # an earlier commit of main (to roll back)
# Over SSH the key is a forced command: what the workflow sent arrives in SSH_ORIGINAL_COMMAND and is
# only read as "deploy [commit]", the commit checked to be hex and on main. Nothing else runs.
# data/ (library, index, members, proofreading) is not in git and is never touched.
# Local edits to the code make it stop rather than overwrite them.
# The body is a function, read whole before it runs, so the pull can rewrite this file safely.
main() {
  set -euo pipefail
  export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
  if [ -f "$HOME/.config/agama-mancha/server.env" ]; then set -a; . "$HOME/.config/agama-mancha/server.env"; set +a; fi
  local branch="${AMOCR_DEPLOY_BRANCH:-main}" port="${AMOCR_PORT:-8770}"
  local extras=(--extra librarian)                 # the same extras as run.sh's jobs, or uv removes Surya
  [ "${AMOCR_OCR:-off}" = on ] && extras+=(--extra surya)
  [ "${AMOCR_SEGMENTER:-off}" = on ] && extras+=(--extra segmenter)   # ByT5-Sanskrit for the word lookup
  cd "$(dirname "$0")/../.."
  mkdir -p data
  exec > >(tee -a data/redeploy.log) 2>&1     # to whoever asked (GitHub's log) and to the Mac's log
  say() { echo "$(date '+%Y-%m-%d %H:%M')  $*"; }
  serving() { curl -fsS -m 3 "http://127.0.0.1:$port/api/version" 2>/dev/null | sed -n 's/.*"code": *"\([0-9a-f]*\)".*/\1/p' || true; }

  local request="${SSH_ORIGINAL_COMMAND-$*}" force="" want=""
  if [[ "$request" =~ ^deploy[[:space:]]+([0-9a-f]{7,40})$ ]]; then
    want="${BASH_REMATCH[1]}"
  elif [ "$request" = "--force" ] && [ -z "${SSH_ORIGINAL_COMMAND+set}" ]; then
    force=1                                  # by hand only
  elif [ -n "$request" ] && [ "$request" != "deploy" ]; then
    say "unknown request; only 'deploy' or 'deploy <commit>'"; exit 2
  fi
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    say "local changes to the code; not updating:"; git status --short; exit 1
  fi

  git fetch --quiet origin "$branch"
  local before target
  before=$(git rev-parse HEAD)
  target=$(git rev-parse "origin/$branch")
  if [ -n "$want" ]; then
    target=$(git rev-parse --verify --quiet "$want^{commit}") || { say "no commit $want here"; exit 2; }
    git merge-base --is-ancestor "$target" "origin/$branch" || { say "$want isn't on $branch; refusing"; exit 2; }
  fi
  if [ "$before" = "$target" ] && [ -z "$force" ] && [ "$(serving)" = "$target" ]; then
    say "up to date (${target:0:7}) and running"; exit 0
  fi

  if [ "$before" != "$target" ]; then
    say "updating ${before:0:7} -> ${target:0:7}"
    git log --oneline "$before..$target" 2>/dev/null | head -20 || true
    git checkout --quiet -B "$branch" "origin/$branch"
    git reset --quiet --hard "$target"
    uv sync --quiet "${extras[@]}"
  else
    say "restarting ${target:0:7} (it answered '$(serving | cut -c1-7)')"
  fi

  # Stop the server; launchd (KeepAlive) starts it again with the new code within ~10 s.
  local pid=""
  [ -f data/serve.pid ] && pid=$(cat data/serve.pid)
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then kill "$pid" 2>/dev/null || true; fi
  for _ in $(seq 1 10); do [ -z "$(lsof -ti "tcp:$port" -sTCP:LISTEN 2>/dev/null)" ] && break; sleep 1; done
  # Whatever of ours still holds the port (a child uv didn't stop): stop it too. -a makes lsof AND its
  # selections; without it they're OR'ed, and every process of this account would be stopped, the
  # tunnel and this deploy's own SSH session among them.
  for p in $(lsof -a -ti "tcp:$port" -sTCP:LISTEN -u "$(id -u)" 2>/dev/null); do kill "$p" 2>/dev/null || true; done

  local code=""
  for _ in $(seq 1 60); do
    code=$(serving)
    [ "$code" = "$target" ] && break
    sleep 2
  done
  if [ "$code" != "$target" ]; then
    say "the server isn't answering with ${target:0:7} (it says '${code:0:7}'). The last lines of data/serve.log:"
    tail -n 30 data/serve.log 2>/dev/null || true
    exit 1
  fi
  # The OCR workers (if any) pick up the new code too: stop them; launchd starts them again. A page
  # being read goes back to the queue when its lease runs out.
  if [ "$before" != "$target" ]; then
    pkill -u "$(id -u)" -f "amocr worker --engines surya" 2>/dev/null && say "OCR workers restarted" || true
    pkill -u "$(id -u)" -f "librarian audio serve" 2>/dev/null && say "voice service restarted" || true
  fi
  say "running ${target:0:7} (was ${before:0:7})"
}
main "$@"; exit
