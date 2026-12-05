#!/usr/bin/env bash
# Builds dist/Bloodborne-bbport-x86_64.AppImage: the port's current build (run build.sh first),
# its scripts and the launcher, bundled with their Nix closure (nix-appimage: the AppImage mounts
# its /nix/store with user namespaces, available on SteamOS and most desktops).
# Running it opens the launcher; `--play` starts the game with the launcher's saved settings.
# Data (generated files, saves, bbport.ini): ~/.local/share/bbport (BB_DATA_DIR).
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
[[ -f out/bb-probe && -f out/gpu/libbbgpu.so ]] || { echo 'Build first: bash build.sh' >&2; exit 1; }
root=$PWD
# Seamless co-op's engine, built in its own tree (BB_SEAMLESS_OUT=<that tree>/out), goes in beside the normal
# one (out/seamless-engine -> bin/seamless); BBSC's program is out/seamless (scripts/fetch_yharnam.py).
if [[ -n ${BB_SEAMLESS_OUT:-} ]]; then
    rm -rf out/seamless-engine
    mkdir -p out/seamless-engine/gpu
    cp "$BB_SEAMLESS_OUT/bb-probe" "$BB_SEAMLESS_OUT/bb-gpu-capabilities" out/seamless-engine/
    cp "$BB_SEAMLESS_OUT/gpu/libbbgpu.so" out/seamless-engine/gpu/
fi
if [[ -f out/seamless-engine/bb-probe && -f out/seamless/tools/party_boss_events.py ]]; then
    echo 'Seamless co-op: packaged (out/seamless-engine, out/seamless)'
else
    echo 'Seamless co-op: not packaged (needs out/seamless-engine and out/seamless)'
fi
# The libraries' store paths (RUNPATH entries and their closures come along).
{
    echo '['
    for elf in out/bb-probe out/gpu/libbbgpu.so out/seamless-engine/bb-probe out/seamless-engine/gpu/libbbgpu.so; do
        [[ -f $elf ]] || continue
        readelf -d "$elf" | sed -n 's/.*\[\(.*\)\]/\1/p' | tr ':' '\n'
    done | grep -o '^/nix/store/[^/]*' | sort -u | grep -v -- '-nix-shell$' | sed 's/.*/  "&"/'
    echo ']'
} > packaging/runtime-paths.nix
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
(cd "$work" && nix bundle --impure --bundler github:ralismark/nix-appimage \
    --expr "import $root/packaging {}")
mkdir -p dist
install -m755 "$work/bbport.AppImage" dist/Bloodborne-bbport-x86_64.AppImage
ls -lh dist/Bloodborne-bbport-x86_64.AppImage
