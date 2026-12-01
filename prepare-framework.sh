#!/bin/sh
# POSIX counterpart of prepare-framework.ps1: apply the pinned companion patches.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
apply() { repo=$1 rev=$2 name=$3
  [ "$(git -C "$repo" rev-parse HEAD)" = "$rev" ] || { echo "Initialize the pinned dependency for $name first" >&2; exit 1; }
  if git -C "$repo" apply --reverse --check --quiet "$here/patches/$name" 2>/dev/null; then return; fi
  git -C "$repo" apply --check "$here/patches/$name"
  git -C "$repo" apply "$here/patches/$name"
}
apply "$here/segagenesisrecomp/external/m68k-recomp-core" 6326f4f70d9f3b144fa9d39786da61f87c3ed172 genesis-control-flow.patch
apply "$here/segagenesisrecomp" de0309db14a4189b241cb0aa9bfe1c1cf95eb711 genesis-engine.patch
