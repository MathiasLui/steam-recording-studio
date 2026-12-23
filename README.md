# Steam Recording Studio

A desktop editor for Steam Game Recording. Open a background recording, pick the moments worth saving, and export them as one MP4. Editing and export work offline. You can optionally post a finished clip to Discord or Fluxer. The editor reads Steam's original files and keeps edits separately.

**This project is 100% vibe coded.** It was built with Codex. It's an independent project with no affiliation with Valve.

## Install

Choose the installer for your platform from **Releases**. Both installers include private copies of Python and Qt. They install for the current user without changing PATH. Close the app before upgrading or uninstalling it.

### Windows x64

Run `Steam-Recording-Studio-v0.6.0-windows-x64.exe`. Launch it again from the Start menu. The installer is unsigned.

The application and its runtime live in `%LOCALAPPDATA%\Programs\SteamRecordingStudio`. To remove them, use **Settings → Apps → Installed apps → Steam Recording Studio → Uninstall**.

### Linux x86-64

On a recent glibc-based desktop Linux distribution, open a terminal in the download directory and run the installer once.

```sh
bash Steam-Recording-Studio-v0.6.0-linux-x86_64.run
```

Open **Steam Recording Studio** from your applications menu. The program, desktop entry and icon live under `$XDG_DATA_HOME`, normally `~/.local/share`. To uninstall, run the same file with `--uninstall`.

### First launch

The app checks for FFmpeg with libx264 and AAC, and for ffprobe. If they're missing or incompatible, choose **Download and install**. The download is about 91 MB on Windows or 60 MB on Linux. You can cancel it. The editor checks the size and SHA-256 digest before extracting the two tools and their notices from [ffmpeg-binaries 1.1.0](https://pypi.org/project/ffmpeg-binaries/1.1.0/). The download requires internet access. Editing works offline.

The downloaded tools live under `steam-recording-studio/media-tools/1.1.0` in the user's local data directory. Uninstalling removes the private runtime and downloaded tools. Settings and saved edits remain available for reinstalls. Keep your exports outside the application directory.

For an offline installation, provide compatible `ffmpeg` and `ffprobe` commands on PATH before launching. The app leaves those copies alone. Use recordings from sources you trust.

## Tested environments

- **Linux** — Fedora Linux 44 on Wayland, Python 3.14, PySide6 6.11 and FFmpeg 8.1. Playback and export have been exercised with real Steam recordings. The release build runs in a Debian Bookworm container with Python 3.13 and PySide6 6.10.2. The 0.4.3 checks used generated footage, including audio with known pauses. The installer checks covered an upgrade from 0.4.2 in a temporary data directory, desktop entry and icon validation, and uninstall.
- **Windows x64 build** — Tested under Wine on Linux with embedded Python 3.13, Qt 6.10.2 and generated video. The release workflow includes a native Windows runner. A Windows tester played real Steam recordings in 0.4.3 and reported intermittent stalls. The recovery changes in 0.5.2 still need verification on a Windows desktop.

## Make a clip

On first launch, **Quick tour** highlights six parts of the editor. Use **Back** and **Next** or the arrow keys to navigate. Choose **Skip tour** or press Esc to leave at any point. Click **Quick tour** at the top to replay it.

1. Choose a recording. If the library is empty, click **+** above the search box and select a recording directory. The app looks for Steam DASH manifests and their matching audio and video fragments.
2. Scrub on the blue track. Press **I** at the start of a moment and **O** at the end, or Shift+drag a range. The cyan bar shows your selection.
3. Choose **Keep only** for your first clip. Select another moment and choose **Add section**. **Remove section** cuts out the selected time. The green track shows kept footage in source order. The **Kept** list sets the export order.
4. Click a green section to reveal its grips. Drag its body to move it, or drag either grip to trim it. Hold Shift for finer control. The inner edge marks the boundary. A thumbnail appears while you drag.
5. Use **Play edit** to check the joins. The **Excluded** tab lets you preview a join or restore a gap. **Reset edit** asks for confirmation before restoring the entire recording. You can undo it.
6. Choose the export settings, check the destination and filename under **Save to**, then click **Export MP4**. Existing files are never overwritten.

Steam can reclaim older footage while background recording is active. Stop the game before exporting important footage. Saving an edit does not preserve the underlying video.

## Edit sections

The recording starts fully kept. Press **C** inside a green section to split it at the playhead. To rename a section, double-click it in the list or timeline, use its right-click menu, or select it and press **F2**.

- **Add section** fills only uncovered time. If you already kept 10–20 seconds and select 15–30, the new section covers 20–30. Touching sections stay separate and cannot overlap.
- Hold **Shift** to change the button to **Extend section**. In the example above this gives one section from 10–30. Extending across a gap merges the sections on both sides. You can also right-click a section to merge it with a neighbor. If settings differ, choose which to keep.
- Drag items in **Kept** to rearrange playback and export. New sections start in chronological order until you reorder the list. Further additions go at the end.
- Select a kept section and use the speed and audio menus below the list. Scroll over either speed control to adjust it. **Keep pitch**, **Shift pitch** and **Mute** apply to that section. At 0.5×, ten seconds take twenty seconds in the export. Regular playback follows each section's speed and audio settings. The speed under the player is a temporary override until the next section. Click the checkmark beside the speed to apply it to the section under the playhead. **Play edit** starts with the saved speeds. Pitch changes in live playback depend on Qt support.
- **Undo** and **Redo** cover range edits, names, order, framing, section speed and silence cuts.

### Review silence

Choose an audio track and wait for its waveform to appear in the scrub lane. **Silence** lists quiet stretches in kept footage. Start with **Balanced**. It compares quiet and loud parts of the kept audio to suggest a threshold for this recording. Use **Only clear pauses** if soft speech gets picked up, or **Include quieter sounds** to catch more pauses. **Manual threshold** lets you set the cutoff in dB. A higher threshold includes louder sounds. Choose a minimum length and click a result or use the arrows to jump.

The detector measures volume in 20 ms intervals, so quiet speech and background sound can qualify. A continuous pause across a split appears once if the two parts still play back to back in source order. The minimum length applies to the detected quiet audio within kept footage.

**Keep on each side** leaves 0.5 seconds of quiet audio on either side of a cut by default. A three-second pause loses only its middle two seconds. Pauses of one second or less stay intact. Set the value to zero to remove the full pause. The listed times, totals and gold region reflect the actual cut.

Gold marks the proposed removal on the waveform. The white line follows playback at source speed.

- **Play pause only** plays the gold interval. Double-click a row or press Space to listen. Press Space again to stop.
- **Play with context** includes up to 1.5 seconds on each side, stopping at neighboring pauses and breaks in the kept footage. Two pauses close together can share the same spoken words as context.
- **Preview cut** plays that surrounding audio and skips the gold interval. At the start or end of a clip you may hear just one side.

Use Ctrl or Shift to select several rows. Playback follows the current row. **Remove selected** and **Remove all** update the edit immediately. The window stays open. Use Ctrl+Z to undo, or Ctrl+Shift+Z or Ctrl+Y to redo. These shortcuts share the main editor’s history. **Done** closes the window.

## Fit an upload limit

For a 20 MB upload, select **Rate control → File size limit** and enter **20.00 MB**. The editor counts only kept footage and reserves room for audio and MP4 overhead. It uses two-pass H.264 encoding for each section, checks the finished file against 20,000,000 bytes, and retries up to twice at lower bitrates if necessary. It reports an error if it can't stay below the limit.

During export, the time counter shows the video duration encoded so far and the total duration after speed changes. The first pass analyzes footage, so its progress bar advances while the encoded time stays still. Remaining time is approximate and resets if the encoder needs another attempt.

Choose **Platform** and **File preset** for [Discord upload targets](https://support.discord.com/hc/en-us/articles/25444343291031-File-Attachments-FAQ), [Nitro Classic](https://support.discord.com/hc/en-us/articles/115000435108-What-are-Nitro-Nitro-Basic), older Discord limits, or [Fluxer Free and Plutonium](https://fluxer.app/plutonium). You can type a custom limit. Below 1 MB the wheel adjusts it by 0.1 MB. Channel, webhook and self-hosted limits may differ from account limits.

Choose a slower encoder preset if you can spare the time. For longer clips, a lower resolution can reduce visible compression artifacts. Shortening the edit gives each remaining second more of the available bitrate.

| Rate control | What to expect |
| --- | --- |
| Constant quality | Lower CRF preserves more detail. Compare export quality to estimate the full size from a short sample. Motion elsewhere can change that estimate substantially. |
| Target bitrate | Set the video rate in Mb/s. The size estimate includes the selected audio track. Actual size can vary. |
| File size limit | Set a strict cap in decimal MB. The editor calculates a video rate and adjusts AAC to 64, 128 or 192 kb/s if audio is enabled. |

The editor exports one audio track or silent video. Resolution presets cap the output height at the source height. Zooming a portrait crop enlarges the selected detail. Joining several sections can temporarily require about twice the final file size in the destination folder.

## Share an export

Drag the MP4 from the completion window into a chat, choose **Copy file** and paste it, or open its folder. Clipboard support varies by desktop and chat client.

For a channel you manage, expand **Post to Discord or Fluxer**, choose the service and paste its HTTPS webhook URL. **Paste for this session** keeps it in memory until you quit. **Save as** gives it a name and makes it selectable on later launches. You can rename or forget saved destinations. Forgetting a destination removes the local copy. To revoke access, delete the webhook on its server.

Saved URLs use [Windows Credential Manager](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credwritew) or the desktop Secret Service via [secret-tool](https://manpages.debian.org/testing/libsecret-tools/secret-tool.1.en.html) on Linux. Only names, service labels and lookup IDs go into `destinations.json`. If the keyring is unavailable, you can still paste a URL for the session.

Check the hostname, especially for self-hosted Fluxer. **Review and post…** contacts that server to retrieve the webhook name and channel ID. Verify the destination, file and size before approving each upload. The exported MP4 stays on disk even if the transfer fails. If the connection drops, check the channel before trying again.

Webhook URLs grant posting access. Keep them out of screenshots and issue reports. See the [Discord webhook reference](https://docs.discord.com/developers/resources/webhook) and [Fluxer HTTP API](https://docs.fluxer.com/http-api/).

## Picture and preview

Move the pointer over the video and click the bottom-right fullscreen button, or press **F** or **F11**. Move the mouse to reveal the fullscreen scrubber. Click or drag to seek across the recording, or hold Shift while dragging for finer control. The controls hide after two seconds of inactivity. Press **Esc** to return to the editor.

Open **Color** and select **Entire recording** or a numbered section. Brightness, contrast and gamma apply to playback and export. A section inherits every global setting you haven't changed locally. Cyan values identify overrides. **Use global settings** clears them for that section.

Use **Stretch** above the player to change the shape of the whole picture. For example, choose **16:9** to stretch a 4:3 recording across a widescreen display, or **4:3** to reverse that stretch. Turn it off to return to the source ratio. The editor remembers the switch and ratio per game. Preview and export apply the stretch before any vertical crop.

Open **Crop** and enable **Vertical 9:16** for a single portrait canvas across the export. In **Frame crop**, drag the box to position it. Hold Shift to lock movement to one axis. Drag a corner or edge to resize it, or use the crop zoom slider. **Center** repositions the frame. **Full size** fits the largest crop for the current layout. Choose **Entire recording** to set the default or choose a section to override it.

Open **Layout** to see the source and portrait output side by side. The cyan outline follows the main crop and its keyframes.

- **Single crop** is the default.
- **Overlay** lets you draw a rectangle around a detail such as an ammo counter. Move and resize the gold box on the source to change what you see. Drag it in the portrait preview to place or scale it.
- **Stacked** fills a second panel with the detail. Drag the divider to adjust the split, or move the panel above or below the main shot. Each panel crops to fill its space without stretching.
- **Both** combines a stacked panel with a floating overlay. Choose **Stacked panel** or **Floating overlay** to edit each region independently. The main shot still follows your crop keyframes.

**Apply layout** saves the arrangement as one undoable change. All views play the same frame. Each detail stays in a fixed source position within the section. Use **Frame crop** to reframe the main shot, or **Use global layout** to remove a section's layout override.

### Reuse a crop

With **Vertical 9:16** on, click **Save…**, choose this game or **All games**, and name the preset. It stores the frame at the playhead and the layout as proportions of the image, so they work across resolutions. Animation stays with the original edit.

Choose the recording or section to change, then pick a name from **Crop presets**. The editor asks before replacing a section’s animation. Undo restores the previous framing. Deleting a preset leaves existing edits intact.

### Animate a crop

1. Place the playhead in a kept section, frame the first shot and click **Add key** beside the yellow diamond. Even with **Entire recording** selected, animation keys belong to the section under the playhead.
2. Move to another frame, adjust the crop and click **Add key** again. At an existing key, edits stay in preview until you click **Update key** beside the blue diamond. Undo and redo work on individual drags. Once you update the key, a single undo restores its previous framing. Moving away or ending framing discards an unapplied change.
3. Click a yellow diamond in the green track to revisit a key. Drag it to change the timing. Hold Shift while dragging for finer control. Keys stay inside their section and move with it. The motion menu applies from that key to the next. Choose linear motion, ease in, ease out, ease in/out or hold until the next key. Adjacent frames always jump directly.
4. Shift-click to select a range of keys or Ctrl-click to toggle individual keys. Right-click a diamond to change motion only between selected neighbors or remove selected keys. Drag a selected key to move the group. X or Delete removes selected keys. The minus button removes the key at the playhead.
5. Click **Done framing** to see the result. **Use global crop** removes the selected section's crop path. Undo restores it. A split, trim or silence cut preserves the remaining camera movement. At a split, the section on the right owns the editable key. The left section retains the interpolation needed for its final frames.

**Compare export quality** opens fullscreen and encodes a temporary sample near the playhead. Drag the divider to compare frames, or play the encoded sample. Press **F** or **F11** to switch between fullscreen and windowed mode. **Esc** cancels preparation or closes the comparison. Zoom and pan affect only the view.

## Shortcuts

Press **F1** to search the full list by action or key.

| Action | Keys or gesture |
| --- | --- |
| Play or pause | Space or K |
| Toggle fullscreen / return to editor | F or F11 / Esc |
| Step one frame backward or forward | Q / E |
| Jump five seconds | Left / Right |
| Previous or next highlight | Shift+Left / Shift+Right |
| Change speed | [ / ], − / + or Ctrl+wheel over the video |
| Set selection start or end | I / O |
| Keep only / add | Ctrl+K / A |
| Delete selected keys or remove selected time | X or Delete |
| Split at playhead / rename | C / F2 |
| Extend or merge | Shift+A |
| Play selection or edit | P / Shift+P |
| Undo or redo | Ctrl+Z / Ctrl+Shift+Z or Ctrl+Y |
| Fit all kept sections | Shift+F |
| Zoom or pan the timeline | Wheel / Shift+wheel |
| Zoom, pan, fit the picture | Wheel, drag, double-click |
| Compare quality or export | Ctrl+P / Ctrl+E |

Gold diamonds mark Steam events. Violet cameras mark screenshots. Click either symbol in the timeline or fullscreen scrub bar to jump and pause. The purple camera button switches between **Screenshots off** and **Screenshots on** for the skip arrows and keyboard shortcuts. Both kinds of events stay visible. Hold Shift during a scrub, move or trim for fine control and roll the wheel while holding Shift to adjust precision.

Middle-click a section in the list or choose **Zoom to section** from its context menu to fit that section with a little room on either side.

The slim bar above the ruler shows which part of the recording is visible. Drag its ends to zoom, drag its middle to pan, or right-click or double-click to fit the full recording. Middle-drag also pans the timeline and zoomed picture.

## Storage and troubleshooting

The editor searches common native, Flatpak and Snap Steam locations on Linux, and the Steam registry entry and common install folders on Windows. Set `STEAM_PATH` to point to a different Steam installation. Use `--folder` to add a recording directory, `--list` to inspect discovery results, or `--check` to check dependencies.

Edits and settings are JSON files in `$XDG_CONFIG_HOME/steam-recording-studio` (usually `~/.config/steam-recording-studio`) on Linux and `%APPDATA%\steam-recording-studio` on Windows. Use `--state-dir` to choose another location. Undo history is local to the open recording. When you reopen a recording, choose whether to resume the saved edit or start with the entire recording. **Use full recording** clears the saved edit. You can reopen an unedited recording without a prompt until you make another edit. Resume restores the playhead paused, selection, zoom, audio track, sections and settings. If Steam only appended footage, the new material appears as a final section.

The editor compares the timeline origin and fragment names, start times, sizes, file IDs and timestamps for every track. This metadata check avoids rereading gigabytes of video. If footage was removed, replaced or cannot be verified, the editor opens without applying old cuts. Older saves without fragment metadata are also treated as unverified. Look for an `.unverified-*.json` backup alongside the edit.

The editor checks the open recording for new Steam markers and screenshots every four seconds. Steam may wait until a game exits to write the timeline. On a failed first load, the editor reads the recording manifest again and retries once with a fresh playback cache.

For seeking, the editor temporarily remuxes about a minute of source fragments at a time without re-encoding them. The editor prepares the next minute ahead of time. A large jump or a switch between minutes can still cause a short pause. If frames stop arriving during playback, the player tries to resume and then reloads the current minute. If recovery fails, press **Play** to retry. Frame stepping uses presentation timestamps when available. If Steam has deleted fragments in the middle of a recording, the editor reports the gap and skips that recording.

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

The tests generate their own footage in temporary directories. The GUI smoke test exercises rapid paused seeks with an AAC audio track, playback, section editing, undo and redo, image adjustments, portrait keyframes, silence review, restoring sessions, fullscreen comparison and an actual capped export. Webhook tests use simulated responses. Qt Multimedia may require access to a desktop audio service even with muted playback.

To try the FFmpeg setup dialog from a source checkout, run `python tests/try_download.py`. It hides existing tools for this test alone. Choosing **Download and install** downloads the real package, verifies both executables and removes the temporary files. You can also cancel at the prompt.

When reporting an issue, include the operating system, Python, PySide6 and FFmpeg versions, and the steps to reproduce it. Review logs and screenshots for private paths or account identifiers before sharing them.

## Build and release

From a clean Git checkout on x86-64 Linux with Podman installed, run `bash packaging/release.sh`. Both installers, a source ZIP and SHA-256 checksums go into `dist/`.

On GitHub, push the commit and a matching version tag to publish a release. **Actions → Build installers → Run workflow** builds test artifacts without publishing. See [Releasing Steam Recording Studio](RELEASING.md) for the commands, single-platform builds and GitLab setup.
