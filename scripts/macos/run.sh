#!/bin/bash
# What the Mac's launchd jobs run (installed by install.sh; docs/deploy-mac.md), as the account that
# owns the checkout. Each job logs to data/<job>.log.
#   run.sh server   Agama Mancha, hosted (members only), on 127.0.0.1:8770; launchd restarts it if it stops
#   run.sh tunnel   the Cloudflare Tunnel that gives it its HTTPS address (~/.cloudflared/config.yml)
#   run.sh deploy   update from GitHub's main and restart the server when main has changed
#   run.sh sync     one `amocr sync` with the material folder on Proton Drive
# The body is a function, read whole before it runs, so a deploy that rewrites this file can't trip it.
main() {
  set -uo pipefail
  export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
  export LANG="${LANG:-en_US.UTF-8}"
  # This Mac's Ollama (with bge-m3, for the library's search). Override in ~/.config/agama-mancha/server.env.
  export AMOCR_OLLAMA="${AMOCR_OLLAMA:-http://127.0.0.1:11435}"
  if [ -f "$HOME/.config/agama-mancha/server.env" ]; then set -a; . "$HOME/.config/agama-mancha/server.env"; set +a; fi
  local port="${AMOCR_PORT:-8770}"
  cd "$(dirname "$0")/../.." || exit 1
  mkdir -p data
  local job="${1:-}"
  case "$job" in
    server)
      exec >>data/serve.log 2>&1
      echo "$(date '+%Y-%m-%d %H:%M')  starting ($(git rev-parse --short HEAD))"
      echo $$ >data/serve.pid          # exec keeps this pid: deploy.sh stops the server through it
      exec uv run --extra librarian amocr serve --hosted --host 127.0.0.1 --port "$port" --no-browser ;;
    tunnel)
      exec >>data/tunnel.log 2>&1
      exec cloudflared tunnel --no-autoupdate --config "$HOME/.cloudflared/config.yml" run ;;
    deploy)
      exec >>data/redeploy.log 2>&1
      exec /bin/bash scripts/macos/deploy.sh ;;
    sync)
      exec >>data/sync.log 2>&1
      echo "$(date '+%Y-%m-%d %H:%M')  sync"
      exec uv run --extra librarian amocr sync ;;
    *) echo "usage: run.sh server|tunnel|deploy|sync" >&2; exit 2 ;;
  esac
}
main "$@"; exit
