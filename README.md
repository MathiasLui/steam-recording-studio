# Steam Recording Studio

A desktop editor for Steam Game Recording. Open a background recording, pick the moments worth saving, and export them as one MP4. Everything runs locally. The editor reads Steam's original files and keeps edits separately.

**This project is 100% vibe coded.** It was built with Codex. It's an independent project with no affiliation with Valve.

## Install

Choose the installer for your platform from **Releases**. Both installers include private copies of Python and Qt. They install for the current user without changing PATH. Close the app before upgrading or uninstalling it.

### Windows x64

Run `Steam-Recording-Studio-v0.2.0-windows-x64.exe`. Launch it again from the Start menu. The installer is unsigned.

The application and its runtime live in `%LOCALAPPDATA%\Programs\SteamRecordingStudio`. To remove them, use **Settings → Apps → Installed apps → Steam Recording Studio → Uninstall**.

### Linux x86-64

On a recent glibc-based desktop Linux distribution, open a terminal in the download directory and run the installer once.

```sh
bash Steam-Recording-Studio-v0.2.0-linux-x86_64.run
```

Open **Steam Recording Studio** from your applications menu. The program, desktop entry and icon live under `$XDG_DATA_HOME`, normally `~/.local/share`. To uninstall, run the same file with `--uninstall`.

### First launch

The app checks for FFmpeg with libx264 and AAC, and for ffprobe. If they're missing or incompatible, choose **Download and install**. The download is about 91 MB on Windows or 60 MB on Linux. You can cancel it. The editor checks the size and SHA-256 digest before extracting the two tools and their notices from [ffmpeg-binaries 1.1.0](https://pypi.org/project/ffmpeg-binaries/1.1.0/). The download requires internet access. Editing works offline.

The downloaded tools live under `steam-recording-studio/media-tools/1.1.0` in the user's local data directory. Uninstalling removes the private runtime and downloaded tools. Settings and saved edits remain available for reinstalls. Keep your exports outside the application directory.

For an offline installation, provide compatible `ffmpeg` and `ffprobe` commands on PATH before launching. The app leaves those copies alone. Use recordings from sources you trust.

## Tested environments

- **Linux** — Fedora Linux 44 on Wayland, Python 3.14, PySide6 6.11 and FFmpeg 8.1. Playback and export have been exercised with real Steam recordings. Automated tests also cover PySide6 6.10.2 and the downloadable FFmpeg 6.0.
- **Windows x64 build** — Tested under Wine on Linux with embedded Python 3.13, Qt 6.10.2 and generated video. The release workflow includes a native Windows runner. Testing on a Windows desktop with a real Steam library is still needed.

## Make a clip

1. Choose a recording. If the library is empty, click **+** above the search box and select a recording directory. The app looks for Steam DASH manifests and their matching audio and video fragments.
2. Scrub on the blue track. Press **I** at the start of a moment and **O** at the end, or Shift+drag a range. The cyan bar shows your selection.
3. Choose **Keep only** for your first clip. Select another moment and choose **Add section**. **Remove section** cuts out the selected time. The green track shows exactly what will be exported, in chronological order.
4. Click a green section to reveal its grips. Drag its body to move it, or drag either grip to trim it. Hold Shift for finer control. The inner edge marks the boundary. A thumbnail appears while you drag.
5. Use **Play edit** to check the joins. The **Excluded** tab lets you preview a join or restore a gap. **Reset edit** asks for confirmation before restoring the entire recording. You can undo it.
6. Choose the export settings, check the destination and filename under **Save to**, then click **Export MP4**. Existing files are never overwritten.

Steam can reclaim older footage while background recording is active. Stop the game before exporting important footage. Saving an edit does not preserve the underlying video.

## Fit an upload limit

For a 20 MB upload, select **Rate control → File size limit** and enter **20.00 MB**. The editor counts only kept footage and reserves room for audio and MP4 overhead. It uses two-pass H.264 encoding for each section, checks the finished file against 20,000,000 bytes, and retries up to twice at lower bitrates if necessary. It reports an error if it can't stay below the limit.

Choose a slower encoder preset if you can spare the time. For longer clips, a lower resolution can reduce visible compression artifacts. Shortening the edit gives each remaining second more of the available bitrate.

| Rate control | What to expect |
| --- | --- |
| Constant quality | Lower CRF preserves more detail. Compare export quality to estimate the full size from a short sample. Motion elsewhere can change that estimate substantially. |
| Target bitrate | Set the video rate in Mb/s. The size estimate includes the selected audio track. Actual size can vary. |
| File size limit | Set a strict cap in decimal MB. The editor calculates a video rate and adjusts AAC to 64, 128 or 192 kb/s if audio is enabled. |

The editor exports one audio track or silent video. Resolution presets preserve aspect ratio and never upscale. Joining several sections can temporarily require about twice the final file size in the destination folder.

## Picture and preview

Open **Image adjustments** and select **Entire recording** or a numbered section. Brightness, contrast and gamma apply to playback and export. A section inherits every global setting you haven't changed locally. Cyan values identify overrides. **Use global settings** clears them for that section.

Overrides follow a section when you move or trim it. Splitting a section copies its settings to both halves. Overlapping sections merge. A dragged section takes priority when merging, otherwise the section with the most overlap supplies the settings.

**Compare export quality** opens fullscreen and encodes a temporary sample near the playhead. Drag the divider to compare frames, or play the encoded sample. Press **F11** to switch between fullscreen and windowed mode. **Esc** cancels preparation or closes the comparison. Zoom and pan affect only the view.

## Shortcuts

Press **F1** to search the full list by action or key.

| Action | Keys or gesture |
| --- | --- |
| Play or pause | Space or K |
| Step one frame backward or forward | Q / E |
| Jump five seconds | Left / Right |
| Previous or next highlight | Shift+Left / Shift+Right |
| Change speed | [ / ] or Ctrl+wheel over the video |
| Set selection start or end | I / O |
| Keep only, add, remove | Ctrl+K / A / X |
| Play selection or edit | P / Shift+P |
| Undo or redo | Ctrl+Z / Ctrl+Shift+Z or Ctrl+Y |
| Zoom or pan the timeline | Wheel / Shift+wheel |
| Zoom, pan, fit the picture | Wheel, drag, double-click |
| Compare quality or export | Ctrl+P / Ctrl+E |

Gold diamonds mark Steam events. Violet cameras mark screenshots. Click either symbol or use the highlight arrows to jump and pause.

The slim bar above the ruler shows which part of the recording is visible. Drag its ends to zoom, drag its middle to pan, or right-click or double-click to fit the full recording. Middle-drag also pans the timeline and zoomed picture.

### Optional Blender controls

Press **F1**, enable **Blender controls** and choose left or right click for selection. The gold outline marks the active grip or section. Left-drag still scrubs the blue track.

- **G** grabs a selected grip or moves a whole section. **S** scales both ends around the center.
- Hold **Shift** for smaller steps. Click the left mouse button or press **Enter** to apply. Right-click or press **Esc** to cancel.
- **X** asks before removing the selected section or time range. The confirmation appears near the pointer. The window manager can affect its placement.

## Storage and troubleshooting

The editor searches common native, Flatpak and Snap Steam locations on Linux, and the Steam registry entry and common install folders on Windows. Set `STEAM_PATH` to point to a different Steam installation. Use `--folder` to add a recording directory, `--list` to inspect discovery results, or `--check` to check dependencies.

Edits and settings are JSON files in `$XDG_CONFIG_HOME/steam-recording-studio` (usually `~/.config/steam-recording-studio`) on Linux and `%APPDATA%\steam-recording-studio` on Windows. Use `--state-dir` to choose another location. Undo history is local to the open recording. Old edits are ignored if Steam removes footage from the beginning and the timeline origin changes.

For seeking, the editor temporarily remuxes about a minute of source fragments at a time without re-encoding them. Large jumps may take a moment. Frame stepping uses presentation timestamps when available. If Steam has deleted fragments in the middle of a recording, the editor reports the gap and skips that recording.

## Run from source

Source installs require Python 3.11 or newer. On Linux run `./setup.sh` and then `./run.sh`. Setup uses a compatible system PySide6 if present or creates a project-local virtual environment. On Windows run `setup.bat` once and launch with `run.bat`.

Alternatively, use an active virtual environment.

```sh
python -m pip install -e .
python -m steam_saver
```

## Development

Run the tests with PySide6 installed and FFmpeg and ffprobe on PATH.

```sh
python -m unittest discover -s tests -v
QT_QPA_PLATFORM=offscreen python tests/smoke_ui.py
```

The tests generate their own footage in temporary directories. The GUI smoke test exercises playback, section editing, undo and redo, image adjustments, and fullscreen comparison. Qt Multimedia may require access to a desktop audio service even with muted playback.

When reporting an issue, include the operating system, Python, PySide6 and FFmpeg versions, and the steps to reproduce it. Review logs and screenshots for private paths or account identifiers before sharing them.

## Build and release

- For a test build, open **Actions → Build installers → Run workflow**, select a branch and download the **installers** artifact after the checks pass. The workflow file must be on the default branch for manual runs. Manual builds do not publish a release.
- To publish, set `__version__` in `steam_saver/__init__.py`, commit it and push a matching version tag such as `v0.2.0`. A mismatched tag fails the build. After the Linux and Windows checks pass, the workflow creates a GitHub Release with both installers and SHA-256 checksums.

For local builds, use a Linux x86-64 build host with Python 3.13, NSIS and the desktop libraries listed in [the workflow](.github/workflows/release.yml). Build Linux packages on the oldest distribution you intend to support. The local build inherits the build host's glibc requirements.

```sh
python -m pip install PySide6==6.10.2 pyinstaller==6.19.0 Pillow
python packaging/build.py linux
python packaging/build.py windows
```

The installers are written to `dist/`. The Windows build verifies the hashes of the [Python embeddable distribution](https://docs.python.org/3.13/using/windows.html#the-embeddable-package) and the Windows Qt wheels before assembling the app.

See [third-party notices](packaging/notices/Third-party.txt) for bundled libraries. Qt Multimedia ships shared FFmpeg libraries. The optional command-line tools are separate GPLv3 downloads. Review [FFmpeg's licensing guidance](https://ffmpeg.org/legal.html) and the included notices before redistributing binaries.
