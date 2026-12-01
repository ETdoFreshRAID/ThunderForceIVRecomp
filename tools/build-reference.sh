#!/bin/sh
# Build the standalone instrumented qualification core on macOS or Linux.
# The core is used only for fixture generation and verification.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
out=${1:?usage: tools/build-reference.sh NEW_OUTPUT_DIRECTORY}
pin=51348f65738b0c75f4b8b4488fbc67645e3769af
mkdir "$out"
git -C "$out" init --quiet
git -C "$out" fetch --depth=1 https://github.com/libretro/Genesis-Plus-GX.git "$pin"
git -C "$out" checkout --quiet --detach FETCH_HEAD
git -C "$out" apply "$root/tools/reference-probe/sound-dump.patch"
make -C "$out" -f Makefile.libretro -j "${JOBS:-4}"
case "$(uname -s)" in
    Darwin) suffix=dylib ;;
    Linux) suffix=so ;;
    *) exit 1 ;;
esac
printf 'Reference core: %s/genesis_plus_gx_libretro.%s\n' "$out" "$suffix"
