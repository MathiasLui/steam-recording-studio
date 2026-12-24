#!/usr/bin/env bash
# The build appends a tar archive to this script.
set -euo pipefail
data=${XDG_DATA_HOME:-"$HOME/.local/share"}
name=steam-recording-studio
root="$data/$name"
desktop="$data/applications/$name.desktop"
theme="$data/icons/hicolor"
icon="$theme/scalable/apps/$name.svg"
png="$theme/256x256/apps/$name.png"

refresh_launcher() {
    # The desktop entry uses an absolute path even if no cache tool is installed.
    for updater in gtk-update-icon-cache gtk4-update-icon-cache; do
        if command -v "$updater" >/dev/null && "$updater" -ft "$theme"; then
            break
        fi
    done
    if command -v update-desktop-database >/dev/null; then
        update-desktop-database "$data/applications" || true
    fi
}
if [[ $data != /* || $data == *$'\n'* ]]; then
    echo "Expected an absolute data directory." >&2
    exit 1
fi
if [[ -e "$root/app" && ! -f "$root/app/$name" ]]; then
    echo "An unrelated folder already exists at $root/app" >&2
    exit 1
fi
if [[ ${1:-} == --uninstall ]]; then
    rm -f -- "$desktop" "$icon" "$png"
    refresh_launcher
    rm -rf -- "$root/app" "$root/media-tools/1.1.0"
    rmdir -- "$root/media-tools" "$root" 2>/dev/null || true
    echo 'Steam Recording Studio removed. Edits and settings preserved.'
    exit 0
fi
if [[ $# != 0 ]]; then
    echo "Usage: bash $0 [--uninstall]" >&2
    exit 1
fi
mkdir -p -- "$root" "$(dirname "$desktop")" "$(dirname "$icon")"
stage=$(mktemp -d "$root/.install.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
line=$(awk '/^__ARCHIVE__$/ {print NR+1; exit}' "$0")
tail -n +"$line" -- "$0" | tar -xz -C "$stage"
"$stage/app/$name" --version
if [[ -d "$root/app" ]]; then
    mv -- "$root/app" "$stage/previous"
fi
if ! mv -- "$stage/app" "$root/app"; then
    if [[ -d "$stage/previous" ]]; then mv -- "$stage/previous" "$root/app"; fi
    exit 1
fi
install -m 644 "$root/app/icon.svg" "$icon"
install -Dm 644 "$root/app/icon.png" "$png"
icon_path=$(printf '%s' "$root/app/icon.png" | sed 's/\\/\\\\/g')
# Quote the path for the desktop entry's Exec field.
exe=$(printf '%s' "$root/app/$name" | sed 's/[\\"$`]/\\&/g; s/\\/\\\\/g; s/%/%%/g')
cat > "$desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Steam Recording Studio
Exec="$exe"
Icon=$icon_path
Terminal=false
Categories=AudioVideo;Video;AudioVideoEditing;
EOF
refresh_launcher
echo 'Installed. Open Steam Recording Studio from your applications menu.'
exit 0
__ARCHIVE__
