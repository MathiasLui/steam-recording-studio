#!/usr/bin/env bash
# Build both installers locally, or run the same stages separately on GitLab.
set -euo pipefail
cd "$(dirname "$0")/.."
target=${1:-container}
version=$(python3 -c 'from steam_saver import __version__; print(__version__)')
base="Steam-Recording-Studio-v$version"
if [[ ! $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ || ${CI_COMMIT_TAG:-v$version} != "v$version" ]]; then
    echo "Expected a numeric release version and tag v$version" >&2
    exit 1
fi

if [[ $target == container || $target == native || $target == bundle ]]; then
    if [[ -n $(git status --porcelain --untracked-files=normal) ]]; then
        echo 'Commit or set aside local changes so the installers match the source archive.' >&2
        exit 1
    fi
    commit=$(git rev-parse HEAD)
fi

mkdir -p dist
case $target in
    container)
        # Only tracked files enter the build. No credentials, working tree or home mount.
        work=$(mktemp -d)
        trap 'rm -rf -- "$work"' EXIT
        git archive "$commit" | tar -x -C "$work"
        podman build --layers -t localhost/steam-recording-studio-builder "$work/packaging"
        mkdir -p build/downloads
        podman run --rm -v "$work:/src:Z" -v "$PWD/build/downloads:/downloads:Z" \
            -e WINDOWS_CACHE=/downloads -w /src localhost/steam-recording-studio-builder \
            bash -ec 'pulseaudio --start --exit-idle-time=-1; bash packaging/release.sh linux; bash packaging/release.sh windows'
        cp "$work/dist/$base-linux-x86_64.run" "$work/dist/$base-windows-x64.exe" dist/
        ;;
    native)
        bash packaging/release.sh linux
        bash packaging/release.sh windows
        ;;
    linux)
        export QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME=none
        export XDG_DATA_HOME
        XDG_DATA_HOME=$(mktemp -d)
        trap 'rm -rf -- "$XDG_DATA_HOME"' EXIT
        python3 -m steam_saver --check
        python3 -m unittest discover -s tests -v
        python3 tests/smoke_ui.py
        python3 packaging/build.py linux
        installer="dist/$base-linux-x86_64.run"
        bash "$installer" </dev/null
        desktop-file-validate "$XDG_DATA_HOME/applications/steam-recording-studio.desktop"
        "$XDG_DATA_HOME/steam-recording-studio/app/steam-recording-studio" --check
        bash "$installer" --uninstall
        test ! -d "$XDG_DATA_HOME/steam-recording-studio/app"
        exit 0
        ;;
    windows)
        python3 packaging/build.py windows --cache "${WINDOWS_CACHE:-build/downloads}"
        exit 0
        ;;
    bundle) ;;
    *) echo 'Usage: bash packaging/release.sh [container|native|linux|windows|bundle]' >&2; exit 2 ;;
esac

git archive --format=zip --prefix="$base/" -o "dist/$base-source.zip" "$commit"
cd dist
sha256sum "$base-linux-x86_64.run" "$base-windows-x64.exe" "$base-source.zip" > "$base-SHA256SUMS"
sha256sum -c "$base-SHA256SUMS"
echo "Release v$version for $commit is in dist/"
