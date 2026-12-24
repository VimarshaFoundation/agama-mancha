#!/bin/bash
# What the Mac's launchd jobs run (installed by install.sh; docs/deploy-mac.md), as the account that
# owns the checkout. Each job logs to data/<job>.log. Deploys come from GitHub (scripts/macos/deploy.sh).
#   run.sh server   Agama Mancha, hosted (members only), on 127.0.0.1:8770; launchd restarts it if it stops
#   run.sh tunnel   the Cloudflare Tunnel that gives it its HTTPS address (~/.cloudflared/config.yml)
#   run.sh sync     one `amocr sync` with the material folder on Proton Drive
#   run.sh ocr      OCR workers reading the server's queue with Surya (AMOCR_OCR=on; docs/deploy-mac.md)
#   run.sh voice    the AI voice reading queued works aloud (AMOCR_VOICE=on; docs/deploy-mac.md)
# The body is a function, read whole before it runs, so a deploy that rewrites this file can't trip it.
main() {
  set -uo pipefail
  export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
  export LANG="${LANG:-en_US.UTF-8}"
  # Settings such as AMOCR_OLLAMA (Ollama with bge-m3, for the library's search; default in
  # src/librarian/index.py) go in ~/.config/agama-mancha/server.env.
  if [ -f "$HOME/.config/agama-mancha/server.env" ]; then set -a; . "$HOME/.config/agama-mancha/server.env"; set +a; fi
  local port="${AMOCR_PORT:-8770}"
  # uv keeps only the extras it is asked for, so every job asks for the same ones: with OCR on, Surya too.
  local extras=(--extra librarian)
  [ "${AMOCR_OCR:-off}" = on ] && extras+=(--extra surya)
  [ "${AMOCR_SEGMENTER:-off}" = on ] && extras+=(--extra segmenter)   # ByT5-Sanskrit for the word lookup
  cd "$(dirname "$0")/../.." || exit 1
  mkdir -p data
  local job="${1:-}"
  case "$job" in
    server)
      exec >>data/serve.log 2>&1
      echo "$(date '+%Y-%m-%d %H:%M')  starting ($(git rev-parse --short HEAD))"
      echo $$ >data/serve.pid          # exec keeps this pid: deploy.sh stops the server through it
      exec uv run "${extras[@]}" amocr serve --hosted --host 127.0.0.1 --port "$port" --no-browser ;;
    tunnel)
      exec >>data/tunnel.log 2>&1
      exec cloudflared tunnel --no-autoupdate --config "$HOME/.cloudflared/config.yml" run ;;
    sync)
      exec >>data/sync.log 2>&1
      echo "$(date '+%Y-%m-%d %H:%M')  sync"
      exec uv run "${extras[@]}" amocr sync ;;
    ocr)
      # AMOCR_OCR_WORKERS workers (default 1), each reading one page at a time. They sign in to the
      # server on this Mac with ~/.config/agama-mancha/hosted.env (AGAMA_SERVER, AGAMA_TOKEN), like a
      # member's helper. launchd starts them again if they stop; deploy.sh restarts them on new code.
      exec >>data/ocr.log 2>&1
      [ "${AMOCR_OCR:-off}" = on ] || { echo "AMOCR_OCR isn't on in server.env"; sleep 3600; exit 0; }
      local n="${AMOCR_OCR_WORKERS:-1}" i
      echo "$(date '+%Y-%m-%d %H:%M')  starting $n OCR worker(s) ($(git rev-parse --short HEAD))"
      # Surya runs the model in llama-server: Homebrew's llama.cpp, or the one inside the Ollama app.
      export PATH="$PATH:/Applications/Ollama.app/Contents/Resources"
      command -v llama-server >/dev/null || { echo "no llama-server: brew install llama.cpp (or install Ollama)"; sleep 3600; exit 1; }
      uv sync --quiet "${extras[@]}" || exit 1
      for i in $(seq 1 "$n"); do uv run --no-sync "${extras[@]}" amocr worker --engines surya & done
      wait ;;
    voice)
      # Works a coordinator asked to be read aloud (Librarian -> Read aloud), read by the local voice
      # (scripts/voice/read_aloud.py, its own environment) straight into data/library/audio/, where the
      # server reads them; amocr sync backs them up to Proton. The model must be in this account's
      # Hugging Face cache (docs/deploy-mac.md); it is used offline.
      exec >>data/voice.log 2>&1
      [ "${AMOCR_VOICE:-off}" = on ] || { echo "AMOCR_VOICE isn't on in server.env"; sleep 3600; exit 0; }
      echo "$(date '+%Y-%m-%d %H:%M')  starting the voice service ($(git rev-parse --short HEAD))"
      export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"
      exec uv run --no-sync "${extras[@]}" librarian audio serve ;;
    *) echo "usage: run.sh server|tunnel|sync|ocr|voice" >&2; exit 2 ;;
  esac
}
main "$@"; exit
