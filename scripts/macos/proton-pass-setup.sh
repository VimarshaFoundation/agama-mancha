#!/bin/bash
# Proton for the server's background jobs (docs/deploy-mac.md, "Proton for the server").
# Run once, as the server's account (e.g. `ssh vimarsha@<mac>.local`, or its Terminal):
#   ~/agama-mancha/scripts/macos/proton-pass-setup.sh
# A launchd job can't open a macOS keychain, so the Proton tool keeps its sign-in with `pass` instead:
# a file encrypted with a GPG key of this account, readable only by it. The key has no passphrase,
# because a background job must use it unattended; the files are protected by the account itself.
# Sign in as the server's own Proton account (not a person's), with only the material folder (editor)
# and the archive (viewer) shared to it.
set -euo pipefail
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/../.."
for t in gpg pass uv; do command -v "$t" >/dev/null || { echo "needs $t (an administrator: brew install gnupg pass)"; exit 1; }; done

uid="Agama Mancha server (Proton sign-in for pass)"
if ! gpg --list-secret-keys "$uid" >/dev/null 2>&1; then
  gpg --batch --pinentry-mode loopback --passphrase '' --quick-gen-key "$uid" future-default default never
  echo "made a GPG key for this account: $uid"
fi
fpr=$(gpg --list-secret-keys --with-colons "$uid" | awk -F: '/^fpr/ {print $10; exit}')
[ -f "$HOME/.password-store/.gpg-id" ] || pass init "$fpr"
chmod 700 "$HOME/.gnupg" "$HOME/.password-store"

uv run --quiet amocr init --proton-store pass >/dev/null
bin=$(uv run --quiet python -c 'from amocr import config; print(config.load().proton_bin)')
echo
echo "Now sign in to Proton as the SERVER's Proton account (a browser opens, or a link is printed to open"
echo "on any device). The sign-in is kept in pass, encrypted, readable only by $(whoami)."
PROTON_DRIVE_CREDENTIALS_STORE=pass "$bin" auth login
echo
uv run --quiet amocr doctor | grep -i -E "proton|team|material|sign-in" || true
echo "If the team folder and material folder lines say ok, the background sync can reach Proton."
