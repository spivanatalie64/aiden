#!/usr/bin/env bash
set -euo pipefail
# install.sh — put Aiden's local pieces on this machine.
# Why a script and not instructions: the applet, app, icon and panel
# entry are four installs that must happen together or the dropdown
# shows a broken icon / missing app. Idempotent: safe to re-run after
# every pull. The ssh-us helper (aiden_nvidia.py) is NOT installed
# here — it lives on ssh-us next to the token; copy it with scp and
# the command at the end reminds you how.

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
APPLET_SRC="$ROOT/cinnamon-applets/aiden@acreetionos"
APPLET_DST="$HOME/.local/share/cinnamon/applets/aiden@acreetionos"

mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications" \
         "$HOME/.local/share/icons/hicolor/scalable/apps" "$APPLET_DST"

cp -f "$HERE/aiden-chat" "$HOME/.local/bin/aiden-chat"
chmod +x "$HOME/.local/bin/aiden-chat"

cp -f "$HERE/aiden.svg" "$HOME/.local/share/icons/hicolor/scalable/apps/aiden.svg"
gtk-update-icon-cache -f "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

cp -f "$HERE/aiden.desktop" "$HOME/.local/share/applications/aiden.desktop"
cp -f "$APPLET_SRC/applet.js" "$APPLET_DST/applet.js"
cp -f "$APPLET_SRC/metadata.json" "$APPLET_DST/metadata.json"

# Panel entry: append the applet to the top panel's right side only if
# it isn't there already. Instance 18 because 16/17 are taken by the
# existing AcreetionOS applets and left-side order must not change.
CURRENT="$(gsettings get org.cinnamon enabled-applets)"
if [[ "$CURRENT" != *"aiden@acreetionos"* ]]; then
  TRIMMED="${CURRENT%]}"
  gsettings set org.cinnamon enabled-applets "${TRIMMED}, 'panel1:right:7:aiden@acreetionos:18']"
  echo "applet added to top panel (restart the panel if it does not appear: right-click panel -> Troubleshoot -> Restart panel)"
else
  echo "applet already in panel config"
fi

echo "installed: aiden-chat, aiden icon, aiden.desktop, aiden@acreetionos applet"
echo "ssh-us helper (once, or after edits):"
echo "  scp -P 2400 desktop/aiden_nvidia.py natalie@us.iso.acreetionos.org:~/.tools/aiden/aiden_nvidia.py"
echo "verify headlessly:  aiden-chat --probe"
