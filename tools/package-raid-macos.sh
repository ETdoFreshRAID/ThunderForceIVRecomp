#!/bin/sh
# Package the R.A.I.D.-style macOS release: the recomp-ui launcher build as a
# self-contained, ad-hoc signed .app (configure with -DTF4_LAUNCHER=ON
# -DTF4_MACOS_BUNDLE=ON), following segagenesisrecomp RELEASING.md:
#
#   ThunderForceIVRecomp-v<version>-macos-arm64.zip
#     ThunderForceIVRecomp-v<version>-macos-arm64/
#       ThunderForceIVRecomp.app   runner (SDL 2.28.5 linked in, macOS 13+), launcher assets
#       README.txt                 bring-your-own-ROM, controls, widescreen, license, source
#       LICENSE                    PolyForm Noncommercial 1.0.0 (the engine's project license)
#       THIRD-PARTY-LICENSES.md    the engine's notices
#       notices/                   recomp-ui, Dear ImGui, launcher fonts and art, SDL
#
# Staging is an explicit allowlist. Every staged file is screened with the
# engine packager's forbidden list (ROMs, dumps, saves, logs, evidence), and
# the finished zip is listed and screened again. ditto keeps the bundle's
# symlinks and signature intact. No game data is ever packaged.
#   sh tools/package-raid-macos.sh OUTDIR [build-dir] [version]
set -eu
cd "$(dirname "$0")/.."
OUT=${1:?usage: package-raid-macos.sh OUTDIR [build-dir] [version]}
BUILD=${2:-build/mac-raid}
VERSION=${3:-0.1.16}
APP="$BUILD/ThunderForceIVRecomp.app"
NAME="ThunderForceIVRecomp-v$VERSION-macos-$(uname -m)"
[ -d "$APP" ] || { echo "no $APP: build with -DTF4_LAUNCHER=ON -DTF4_MACOS_BUNDLE=ON" >&2; exit 1; }
codesign --verify --deep --strict "$APP"
if otool -L "$APP/Contents/MacOS/ThunderForceIVRecomp" | grep -E '/opt/homebrew|/usr/local' >/dev/null; then
  echo "the app still links outside its bundle" >&2; exit 1
fi

STAGE="$OUT/$NAME"
rm -rf "$STAGE" "$OUT/$NAME.zip"
mkdir -p "$STAGE/notices"
ditto --norsrc "$APP" "$STAGE/ThunderForceIVRecomp.app"
cp release/README.txt "$STAGE/README.txt"
cp segagenesisrecomp/LICENSE.md "$STAGE/LICENSE"
cp segagenesisrecomp/THIRD-PARTY-LICENSES.md segagenesisrecomp/PERMISSIONS.md "$STAGE/"
cp recomp-ui/LICENSE "$STAGE/notices/recomp-ui-LICENSE.txt"
cp recomp-ui/src/third_party/imgui/LICENSE.txt "$STAGE/notices/dear-imgui-LICENSE.txt"
cp recomp-ui/assets/common/fonts/NOTICE.md "$STAGE/notices/launcher-fonts-NOTICE.md"
cp recomp-ui/assets/common/img/NOTICE.md "$STAGE/notices/launcher-images-NOTICE.md"
if [ -d "$APP/Contents/Frameworks" ]; then   # a Homebrew sdl2-compat build embeds SDL2 + SDL3
  cp "$(brew --prefix sdl2-compat)/LICENSE.txt" "$STAGE/notices/sdl2-compat-LICENSE.txt"
  cp "$(brew --prefix sdl3)/LICENSE.txt" "$STAGE/notices/SDL3-LICENSE.txt"
else                                         # the release build links SDL 2.28.5 statically
  cp segagenesisrecomp/runner/external/SDL2/SDL2-2.28.5/COPYING.txt "$STAGE/notices/SDL2-LICENSE.txt"
fi

# RELEASING.md item 2: the project license must be PolyForm Noncommercial, never AGPL.
grep -q "PolyForm Noncommercial" "$STAGE/LICENSE"
! grep -qi "Affero General Public License" "$STAGE/LICENSE"

SCREEN='
import importlib.util, sys
spec = importlib.util.spec_from_file_location("pr", "segagenesisrecomp/tools/package_release.py")
pr = importlib.util.module_from_spec(spec); spec.loader.exec_module(pr)
names = [l.strip() for l in sys.stdin if l.strip()]
if not names: sys.exit("nothing to screen")
bad = [n for n in names if pr.is_forbidden(n)]
if bad: sys.exit("forbidden files (ROM/dump/save/log/evidence):\n  " + "\n  ".join(bad))
print(len(names), "entries screened, none forbidden")
'
screen() { python3 -I -c "$SCREEN"; }
xattr -cr "$STAGE"
(cd "$STAGE" && find . -type f -o -type l) | screen
codesign --verify --deep --strict "$STAGE/ThunderForceIVRecomp.app"
(cd "$OUT" && ditto -c -k --norsrc --keepParent "$NAME" "$NAME.zip")
unzip -Z1 "$OUT/$NAME.zip" | screen || { rm -f "$OUT/$NAME.zip"; exit 1; }
echo "wrote $OUT/$NAME.zip"
