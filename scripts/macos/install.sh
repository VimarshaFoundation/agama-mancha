#!/bin/bash
# Install (or remove) Agama Mancha's launchd jobs on a Mac, as system daemons that run as one account
# (UserName), so they keep running whether or not anyone is signed in to that account.
# Run by an administrator (docs/deploy-mac.md):
#   sudo scripts/macos/install.sh <account>             # checkout in ~<account>/agama-mancha
#   sudo scripts/macos/install.sh <account> --remove    # stop and remove them
# Jobs (each runs scripts/macos/run.sh <job> as <account>, logging to data/<job>.log):
#   org.agamamancha.server   the app, on 127.0.0.1:8770, restarted if it stops
#   org.agamamancha.tunnel   cloudflared, only if ~<account>/.cloudflared/config.yml exists
#   org.agamamancha.sync     every 30 minutes: amocr sync with Proton Drive
#   org.agamamancha.ocr      OCR workers (Surya), only if ~<account>/.config/agama-mancha/server.env has AMOCR_OCR=on
#   org.agamamancha.voice    the AI voice reading works aloud, only if server.env has AMOCR_VOICE=on
set -euo pipefail
account="${1:-}"; action="${2:-install}"
[ "$(id -u)" = 0 ] || { echo "run with sudo: sudo $0 <account>"; exit 1; }
[ -n "$account" ] && id "$account" >/dev/null 2>&1 || { echo "usage: sudo $0 <account> [--remove]"; exit 2; }
home=$(dscl . -read "/Users/$account" NFSHomeDirectory | awk '{print $2}')
repo="$home/agama-mancha"
dir=/Library/LaunchDaemons
jobs=(server tunnel sync ocr voice)

for job in "${jobs[@]}"; do
  label="org.agamamancha.$job"
  launchctl bootout "system/$label" 2>/dev/null || true
  rm -f "$dir/$label.plist"
done
if [ "$action" = "--remove" ]; then echo "removed: ${jobs[*]/#/org.agamamancha.}"; exit 0; fi

[ -f "$repo/scripts/macos/run.sh" ] || { echo "no checkout at $repo (clone it as $account first)"; exit 1; }
[ -f "$repo/data/hosted/members.json" ] || echo "warning: no members in $repo/data/hosted/ yet: the server won't start until there are"

plist() {   # plist <job> <extra keys>
  local label="org.agamamancha.$1"
  cat >"$dir/$label.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>UserName</key><string>$account</string>
  <key>GroupName</key><string>staff</string>
  <key>WorkingDirectory</key><string>$repo</string>
  <key>EnvironmentVariables</key>
  <dict><key>HOME</key><string>$home</string></dict>
  <key>ProgramArguments</key>
  <array><string>/bin/bash</string><string>$repo/scripts/macos/run.sh</string><string>$1</string></array>
  <key>StandardOutPath</key><string>/dev/null</string>
  <key>StandardErrorPath</key><string>/dev/null</string>
$2
</dict>
</plist>
EOF
  chown root:wheel "$dir/$label.plist"; chmod 644 "$dir/$label.plist"
  launchctl bootstrap system "$dir/$label.plist"
  echo "installed $label"
}

keep='  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>'
plist server "$keep"
if [ -f "$home/.cloudflared/config.yml" ]; then
  plist tunnel "$keep"
else
  echo "skipped org.agamamancha.tunnel: no $home/.cloudflared/config.yml yet (run this again once it's there)"
fi
plist sync '  <key>StartInterval</key><integer>1800</integer>'
if grep -qs '^AMOCR_OCR=on' "$home/.config/agama-mancha/server.env"; then
  plist ocr "$keep"
else
  echo "skipped org.agamamancha.ocr: AMOCR_OCR=on isn't in $home/.config/agama-mancha/server.env"
fi
if grep -qs '^AMOCR_VOICE=on' "$home/.config/agama-mancha/server.env"; then
  plist voice "$keep"
else
  echo "skipped org.agamamancha.voice: AMOCR_VOICE=on isn't in $home/.config/agama-mancha/server.env"
fi
echo "logs: $repo/data/{serve,tunnel,sync,ocr,voice,redeploy}.log   status: sudo launchctl list | grep agamamancha"
