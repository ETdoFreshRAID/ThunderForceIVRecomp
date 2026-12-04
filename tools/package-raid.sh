#!/bin/sh
# Package the R.A.I.D.-style Windows or Linux release (a -DTF4_LAUNCHER=ON build)
# with the engine's allowlist packager, segagenesisrecomp/tools/package_release.py,
# as segagenesisrecomp RELEASING.md requires (macOS: tools/package-raid-macos.sh).
#
#   ThunderForceIVRecomp-v<version>-<win64|linux-x64>.zip
#     ThunderForceIVRecomp(.exe), SDL2.dll (Windows), assets/ (launcher fonts and art),
#     README.txt, LICENSE (PolyForm Noncommercial 1.0.0), THIRD-PARTY-LICENSES.md,
#     and the launcher's and SDL's license texts.
#
# The packager refuses ROMs, dumps, saves, logs and runtime evidence, and audits
# the finished zip. No game data is ever packaged.
#   sh tools/package-raid.sh win|linux BUILD_OUTPUT_DIR OUTDIR [version]
set -eu
cd "$(dirname "$0")/.."
PLATFORM=${1:?usage: package-raid.sh win|linux BUILD_OUTPUT_DIR OUTDIR [version]}
DIR=${2:?build output dir (holds the executable and assets/)}
OUT=${3:?output dir}
VERSION=${4:-0.1.24}
case "$PLATFORM" in
  win)   EXE="$DIR/ThunderForceIVRecomp.exe"; SUFFIX=win64; EXTRA="$DIR/SDL2.dll" ;;
  linux) EXE="$DIR/ThunderForceIVRecomp";     SUFFIX=linux-x64; EXTRA= ;;
  *) echo "platform must be win or linux" >&2; exit 2 ;;
esac
[ -d "$DIR/assets" ] || { echo "no $DIR/assets: build with -DTF4_LAUNCHER=ON" >&2; exit 1; }
NOTES=$(mktemp -d "${TMPDIR:-/tmp}/tf4-notices.XXXXXX")
trap 'rm -rf "$NOTES"' EXIT
cp recomp-ui/LICENSE "$NOTES/recomp-ui-LICENSE.txt"
cp recomp-ui/src/third_party/imgui/LICENSE.txt "$NOTES/dear-imgui-LICENSE.txt"
cp recomp-ui/assets/common/fonts/NOTICE.md "$NOTES/launcher-fonts-NOTICE.md"
cp recomp-ui/assets/common/img/NOTICE.md "$NOTES/launcher-images-NOTICE.md"
cp segagenesisrecomp/runner/external/SDL2/SDL2-2.28.5/COPYING.txt "$NOTES/SDL2-LICENSE.txt"
set -- --asset-dir "$DIR/assets"
if [ "$PLATFORM" = linux ]; then
    share="$NOTES/share"
    mkdir -p "$share/applications"
    cp assets/icon/ThunderForceIVRecomp.desktop "$share/applications/"
    for size in 16 24 32 48 64 128 256 512; do
        dest="$share/icons/hicolor/${size}x${size}/apps"
        mkdir -p "$dest"
        cp "assets/icon/icon-$size.png" "$dest/ThunderForceIVRecomp.png"
    done
    set -- "$@" "$share"
fi
mkdir -p "$OUT"
python3 -I segagenesisrecomp/tools/package_release.py \
  --exe "$EXE" \
  --extra $EXTRA "$NOTES"/*.txt "$NOTES"/*.md \
  "$@" \
  --license segagenesisrecomp/LICENSE.md \
  --notices segagenesisrecomp/THIRD-PARTY-LICENSES.md \
  --readme release/README.txt \
  --out "$OUT/ThunderForceIVRecomp-v$VERSION-$SUFFIX.zip"
