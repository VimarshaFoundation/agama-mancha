#!/bin/bash
# Bring the Mac's Agama Mancha up to date with GitHub's main and restart it (docs/deploy-mac.md).
# launchd runs it every 5 minutes (run.sh deploy); by hand, as the account that owns the checkout:
#   scripts/macos/deploy.sh            # only if main changed (or the server runs older code)
#   scripts/macos/deploy.sh --force    # restart anyway
#   scripts/macos/deploy.sh <commit>   # an earlier commit of main (to roll back; the next run moves
#                                      # forward again unless deploys are paused: touch data/deploy.paused)
# data/ (library, index, members, proofreading) is not in git and is never touched.
# Local edits to the code make it stop rather than overwrite them.
# The body is a function, read whole before it runs, so the pull can rewrite this file safely.
main() {
  set -euo pipefail
  export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
  local branch="${AMOCR_DEPLOY_BRANCH:-main}" port="${AMOCR_PORT:-8770}"
  cd "$(dirname "$0")/../.."
  say() { echo "$(date '+%Y-%m-%d %H:%M')  $*"; }
  serving() { curl -fsS -m 3 "http://127.0.0.1:$port/api/version" 2>/dev/null | sed -n 's/.*"code": *"\([0-9a-f]*\)".*/\1/p' || true; }

  local force="" want=""
  case "${1:-}" in
    "") ;;
    --force) force=1 ;;
    *) [[ "$1" =~ ^[0-9a-f]{7,40}$ ]] || { say "usage: deploy.sh [--force | <commit of $branch>]"; exit 2; }
       want="$1" ;;
  esac
  if [ -z "$want" ] && [ -z "$force" ] && [ -e data/deploy.paused ]; then exit 0; fi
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
    exit 0                                   # up to date and running: nothing to do (and no log line)
  fi

  if [ "$before" != "$target" ]; then
    say "updating ${before:0:7} -> ${target:0:7}"
    git log --oneline "$before..$target" 2>/dev/null | head -20 || true
    git checkout --quiet -B "$branch" "origin/$branch"
    git reset --quiet --hard "$target"
    uv sync --quiet --extra librarian
  else
    say "restarting ${target:0:7} (it answered '$(serving | cut -c1-7)')"
  fi

  # Stop the server; launchd (KeepAlive) starts it again with the new code within ~10 s.
  local pid=""
  [ -f data/serve.pid ] && pid=$(cat data/serve.pid)
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then kill "$pid" 2>/dev/null || true; fi
  for _ in $(seq 1 10); do [ -z "$(lsof -ti "tcp:$port" -sTCP:LISTEN 2>/dev/null)" ] && break; sleep 1; done
  # Whatever of ours still holds the port (a child uv didn't stop): stop it too.
  for p in $(lsof -ti "tcp:$port" -sTCP:LISTEN -u "$(id -u)" 2>/dev/null); do kill "$p" 2>/dev/null || true; done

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
  say "running ${target:0:7} (was ${before:0:7})"
}
main "$@"; exit
