#!/bin/bash
# Inside WSL: release build of the app -> unsigned mobile/ios/dist/VaidyaSahayak.ipa (for SideStore, which re-signs it).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
bash "$HERE/wsl-build.sh" VaidyaSahayak build -c release
mkdir -p "$HERE/../dist"
python3 "$HERE/make-ipa.py" "$HOME/vaidya-sahayak-ios/VaidyaSahayak/xtool/VaidyaSahayak.app" "$HERE/../dist/VaidyaSahayak.ipa"
