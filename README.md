<p align="center">
  <img src="steam_saver/assets/icon.svg" width="96" height="96" alt="">
</p>

<h1 align="center">Steam Recording Studio</h1>

<p align="center">
  Turn a Steam game recording into a highlight reel, a vertical clip or an MP4 that fits a chat upload.
</p>

<p align="center">
  <a href="https://github.com/MathiasLui/steam-recording-studio/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/MathiasLui/steam-recording-studio?label=release&amp;color=257d88"></a>
  <a href="https://github.com/MathiasLui/steam-recording-studio/releases"><img alt="GitHub release asset downloads" src="https://img.shields.io/github/downloads/MathiasLui/steam-recording-studio/total?label=release%20downloads&amp;color=257d88"></a>
  <a href="https://github.com/MathiasLui/steam-recording-studio/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/MathiasLui/steam-recording-studio?style=flat&amp;color=257d88"></a>
</p>

<p align="center">
  <strong><a href="https://github.com/MathiasLui/steam-recording-studio/releases/latest">Download for Windows or Linux</a></strong>
  &nbsp; | &nbsp; <a href="#make-your-first-clip">Quick start</a>
  &nbsp; | &nbsp; <a href="docs/guide.md">Editor guide</a>
  &nbsp; | &nbsp; <a href="docs/guide.md#shortcuts">Shortcuts</a>
</p>

[![Steam Recording Studio editing a Make Way recording with four kept sections, a waveform and Discord export settings](docs/images/editor.png)](docs/images/editor.png)

Open Steam’s background recordings directly. Keep the good moments, cut quiet stretches and rearrange clips without changing the original files. Editing and MP4 export work offline. Posting a finished clip to Discord or Fluxer is optional.

See the [release notes](https://github.com/MathiasLui/steam-recording-studio/releases) for what changed in each version and [upcoming changes](docs/releases/next.md) for work in progress.

## Table of contents

- [Install](#install)
- [Make your first clip](#make-your-first-clip)
- [Frame the action](#frame-the-action)
- [Run from source](#run-from-source)
- [Development](#development)
- [Build and release](#build-and-release)

## Install

Open the [latest release](https://github.com/MathiasLui/steam-recording-studio/releases/latest) and expand **Assets**. Both installers include Python and Qt and install for your user account. Close the app before upgrading.

| System | Download the file ending in | Start the app |
| --- | --- | --- |
| Windows x64 | `-windows-x64.exe` | Run the unsigned installer, choose a folder and launch from the Start menu. |
| Linux x86-64 | `-linux-x86_64.run` | On a recent glibc desktop, run the command below in the download folder. Enter an absolute path or press Enter to accept the suggested folder. Launch from the applications menu. |

```sh
bash Steam-Recording-Studio-v*-linux-x86_64.run
```

If you have several installers in the folder, replace the wildcard with the exact version. On first launch, choose **Download and install** if prompted for FFmpeg. For offline setup, put compatible `ffmpeg` and `ffprobe` commands on PATH.

**Short on disk space?** Choose a dedicated, writable folder on another drive. The installer remembers it for upgrades. To move an existing installation, close Studio, connect both drives and run the new installer with the new folder selected. It updates your shortcut and moves any private FFmpeg download. Settings, saved edits and exported clips stay where they are.

<details>
<summary>FFmpeg download, installation paths and uninstall</summary>

### First launch

The app checks for FFmpeg with libx264 and AAC, and for ffprobe. If they're missing or incompatible, choose **Download and install**. The download is about 91 MB on Windows or 60 MB on Linux. You can cancel it. The editor checks the size and SHA-256 digest before extracting the two tools and their notices from [ffmpeg-binaries 1.1.0](https://pypi.org/project/ffmpeg-binaries/1.1.0/). The download requires internet access. Editing works offline.

The installation folder contains `app` for the program and `media-tools/1.1.0` for the optional FFmpeg download. Keep your exports outside these folders. Uninstalling removes the app, its shortcut and private tools. Settings and saved edits remain available for reinstalls.

For an offline installation, provide compatible `ffmpeg` and `ffprobe` commands on PATH before launching. The app leaves those copies alone. Use recordings from sources you trust.

**Windows** defaults to `%LOCALAPPDATA%\Programs\SteamRecordingStudio`. To uninstall, open **Settings → Apps → Installed apps → Steam Recording Studio → Uninstall**.

**Linux** defaults to `$XDG_DATA_HOME/steam-recording-studio` (usually `~/.local/share/steam-recording-studio`). The launcher and a small record of the chosen folder stay in the standard user data directory. For a scripted install, pass `--install-dir` with an absolute path. Without a terminal or a path, the installer reuses the saved location or the default. To uninstall, run the installer with `--uninstall`.

```sh
bash Steam-Recording-Studio-v*-linux-x86_64.run --install-dir "/mnt/games/Steam Recording Studio"
```

</details>

## Make your first clip

1. **Find a recording.** Choose a game in the library. If it’s missing, click **+** and select its recording folder.
2. **Mark the moment.** Press <kbd>I</kbd> at the start and <kbd>O</kbd> at the end, or hold <kbd>Shift</kbd> and drag on the timeline.
3. **Choose what stays.** Click **Keep only** for your first clip. Mark another range and click **Add section**. Drag items in **Kept** to change the order.
4. **Watch it back.** Press <kbd>Shift</kbd> + <kbd>P</kbd> to play the edit. Use **Remove section** to cut the selected time.
5. **Save the MP4.** Pick a preset or [set an upload limit](docs/guide.md#fit-an-upload-limit), check the folder and filename, then click **Export MP4**.

> **Save important footage early.** Steam can reclaim old background recordings. The editor saves your cuts separately, so export a video before Steam removes the source.

## Frame the action

Keep gameplay in the main view and show a close-up of a map, timer or player in a second panel. In **Crop**, enable cropping, open **Layout** and choose **Stacked**. Draw around the detail on the left, then drag the gold divider on the right.

[![Stacked layout showing the main camera in cyan and a gold detail box, with the combined vertical preview on the right](docs/images/stacked-layout.png)](docs/images/stacked-layout.png)

| I want to… | Where to start |
| --- | --- |
| Move several sections together | [Select, move and paste on the timeline](docs/guide.md#move-copy-or-cut-on-the-timeline) |
| Follow a player across the frame | [Animate the crop with keyframes](docs/guide.md#animate-a-crop) |
| Save a layout for the next recording | [Reuse a crop](docs/guide.md#reuse-a-crop) |
| Trim pauses without cutting speech | [Review silence with surrounding audio](docs/guide.md#review-silence) |
| Change FPS for a whole clip or just one section | [Choose the export frame rate](docs/guide.md#choose-the-export-frame-rate) |
| Check a clip for Shorts, Reels, TikTok or X | [Hover over Platforms](docs/guide.md#check-a-clip) |
| Send a clip to a chat | [Copy the file or post via webhook](docs/guide.md#share-an-export) |
| Find missing recordings or saved edits | [Storage and troubleshooting](docs/guide.md#storage-and-troubleshooting) |

## Run from source

Source installs require Python 3.11 or newer. On Linux run `./setup.sh` and then `./run.sh`. Setup uses a compatible system PySide6 if present or creates a project-local virtual environment. On Windows run `setup.bat` once and launch with `run.bat`.

Alternatively, use an active virtual environment.

```sh
python -m pip install -e .
python -m steam_saver
```

<details>
<summary>Development, testing and releases</summary>

## Development

Run the tests with PySide6 installed and FFmpeg and ffprobe on PATH.

```sh
python -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen python tests/smoke_ui.py
```

The tests generate their own footage in temporary directories. The GUI smoke test exercises rapid paused seeks with an AAC audio track, playback, section editing, undo and redo, image adjustments, portrait keyframes, silence review, restoring sessions, fullscreen comparison and an actual capped export. Webhook tests use simulated responses. Qt Multimedia may require access to a desktop audio service even with muted playback.

To try the FFmpeg setup dialog from a source checkout, run `python tests/try_download.py`. It hides existing tools for this test alone. Choosing **Download and install** downloads the real package, verifies both executables and removes the temporary files. You can also cancel at the prompt.

When reporting an issue, include the operating system, Python, PySide6 and FFmpeg versions, and the steps to reproduce it. Review logs and screenshots for private paths or account identifiers before sharing them.

## Build and release

From a clean Git checkout on x86-64 Linux with Podman installed, run `bash packaging/release.sh`. Both installers, a source ZIP and SHA-256 checksums go into `dist/`.

For GitHub, edit [the release notes](docs/releases/next.md) and commit your changes. Preview a version bump with `bash release.sh minor` or `.\release.ps1 minor`. **Actions → Build installers → Run workflow** builds test artifacts without publishing. See [Releasing Steam Recording Studio](RELEASING.md) for the commands, single-platform builds and GitLab setup.

</details>

---

Steam Recording Studio is an independent project built entirely with Codex. It has no affiliation with Valve. The download badge counts [release asset downloads](https://shields.io/badges/git-hub-downloads-all-assets-all-releases), including repeat downloads and checksum files.
