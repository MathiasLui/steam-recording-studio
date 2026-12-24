#!/usr/bin/env bash
# The build appends a tar archive to this script.
set -euo pipefail
data=${XDG_DATA_HOME:-"$HOME/.local/share"}
name=steam-recording-studio
default="$data/$name"
location="$default/install-location"
desktop="$data/applications/$name.desktop"
theme="$data/icons/hicolor"
icon="$theme/scalable/apps/$name.svg"
png="$theme/256x256/apps/$name.png"

fail() { echo "$*" >&2; exit 1; }

refresh_launcher() {
    for updater in gtk-update-icon-cache gtk4-update-icon-cache; do
        if command -v "$updater" >/dev/null && "$updater" -ft "$theme"; then
            break
        fi
    done
    if command -v update-desktop-database >/dev/null; then
        update-desktop-database "$data/applications" || true
    fi
}

absolute_dir() {
    [[ $1 == /* && $1 != *[[:cntrl:]]* ]] || fail "Expected an absolute installation path."
    realpath -m -- "$1"
}

check_root() {
    local dir=$1 path
    [[ $dir != / ]] || fail "Choose a dedicated folder, not the drive root."
    for path in "$dir/app" "$dir/media-tools" "$dir/media-tools/1.1.0"; do
        [[ ! -L "$path" ]] || fail "Cannot install through a symbolic link at $path"
    done
    if [[ -e "$dir/app" && ! -f "$dir/app/$name" ]]; then
        fail "An unrelated folder already exists at $dir/app"
    fi
}

# Only remove files installed by Studio. Leave settings, edits and other files alone.
remove_install() {
    local dir=$1 tools="$1/media-tools/1.1.0"
    if [[ -f "$dir/app/$name" ]]; then
        rm -rf -- "$dir/app"
    fi
    rm -f -- "$tools"/{ffmpeg,ffprobe,LICENSE,README.txt,GPLv3.txt,readme.txt}
    rmdir -- "$tools" "$dir/media-tools" "$dir" 2>/dev/null || true
}

[[ $data == /* && $data != *[[:cntrl:]]* ]] || fail "Expected an absolute data directory."
previous=$default
if [[ -f "$location" ]]; then
    IFS= read -r previous < "$location" || fail "Cannot read $location"
fi
previous=$(absolute_dir "$previous")
check_root "$previous"
root=$previous
case "$#:${1:-}" in
    0:)
        if [[ -t 0 ]]; then
            read -r -p "Installation folder [$previous]: " choice
            root=${choice:-$previous}
        fi
        ;;
    2:--install-dir) root=$2 ;;
    1:--uninstall)
        if [[ -f "$location" && ! -d "$previous" ]]; then
            fail "Installation folder unavailable: $previous. Mount the drive and try again."
        fi
        if [[ -f "$previous/app/$name" || -f "$location" ]]; then
            remove_install "$previous"
        fi
        rm -f -- "$desktop" "$icon" "$png" "$location"
        rmdir -- "$default" 2>/dev/null || true
        refresh_launcher
        echo 'Steam Recording Studio removed. Edits and settings preserved.'
        exit 0
        ;;
    *) fail "Usage: bash $0 [--install-dir /absolute/path | --uninstall]" ;;
esac
if [[ $root == '~/'* ]]; then root="$HOME/${root:2}"; fi
root=$(absolute_dir "$root")
check_root "$root"
if [[ -f "$location" && ! -d "$previous" && $root == "$previous" ]]; then
    fail "Installation folder unavailable: $previous. Mount the drive and try again."
fi
if [[ $root != "$previous" ]]; then
    [[ $root != "$previous/app/"* && $root != "$previous/media-tools/"* &&
       $root != "$previous/app" && $root != "$previous/media-tools" ]] ||
        fail "Choose a folder outside the previous application files."
    [[ ! -e "$root/app" && ! -e "$root/media-tools" ]] ||
        fail "Choose a dedicated folder without an existing app or media-tools directory."
fi
mkdir -p -- "$root" "$default" "$(dirname "$desktop")" "$(dirname "$icon")"
stage=$(mktemp -d "$root/.install.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
line=$(awk '/^__ARCHIVE__$/ {print NR+1; exit}' "$0")
tail -n +"$line" -- "$0" | tar -xz -C "$stage"
"$stage/app/$name" --version

# Stage a cross-drive copy before switching the launcher or removing the old install.
tools="$previous/media-tools/1.1.0"
if [[ $root != "$previous" && -f "$previous/app/$name" && -d "$tools" ]]; then
    mkdir -p "$stage/media-tools/1.1.0"
    for file in "$tools"/{ffmpeg,ffprobe,LICENSE,README.txt,GPLv3.txt,readme.txt}; do
        if [[ -f "$file" && ! -L "$file" ]]; then
            cp -p -- "$file" "$stage/media-tools/1.1.0/"
        fi
    done
fi
if [[ -d "$root/app" ]]; then
    mv -- "$root/app" "$stage/previous"
fi
if ! mv -- "$stage/app" "$root/app"; then
    if [[ -d "$stage/previous" ]]; then mv -- "$stage/previous" "$root/app"; fi
    exit 1
fi
if [[ -d "$stage/media-tools" ]]; then
    mv -- "$stage/media-tools" "$root/media-tools"
fi
install -m 644 "$root/app/icon.svg" "$icon"
install -Dm 644 "$root/app/icon.png" "$png"
icon_path=$(printf '%s' "$root/app/icon.png" | sed 's/\\/\\\\/g')
# Exec has a second level of escaping inside double quotes.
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
record=$(mktemp "$default/.location.XXXXXXXX")
printf '%s\n' "$root" > "$record"
mv -fT -- "$record" "$location"
if [[ $root != "$previous" && -f "$previous/app/$name" ]]; then
    remove_install "$previous"
fi
refresh_launcher
echo "Installed in $root. Open Steam Recording Studio from your applications menu."
exit 0
__ARCHIVE__
