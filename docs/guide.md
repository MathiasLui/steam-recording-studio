# Steam Recording Studio guide

[Back to the README](../README.md) | [Editing](#edit-sections) | [Silence](#review-silence) | [Export](#export-a-selection) | [Sharing](#share-an-export) | [Cropping](#choose-a-crop) | [Shortcuts](#shortcuts) | [Troubleshooting](#storage-and-troubleshooting)

## Make a clip

On first launch, **Quick tour** highlights six parts of the editor. Use **Back** and **Next** or the arrow keys to navigate. Choose **Skip tour** or press Esc to leave at any point. Click **Quick tour** at the top to replay it.

1. Choose a recording. If the library is empty, click **+** above the search box and select a recording directory. The app looks for Steam DASH manifests and their matching audio and video fragments.
2. Scrub on the blue track. Press **I** at the start of a moment and **O** at the end, or Shift+drag a range. The cyan bar shows your selection.
3. Choose **Keep only** for your first clip. Select another moment and choose **Add section**. **Remove section** cuts out the selected time. The green track shows kept footage in source order. The **Kept** list sets the export order.
4. Click a green section to reveal its grips. Drag its body to move it, or drag either grip to trim it. Hold Shift for finer control. Hold **Alt** to trim both ends equally. The inner edge marks the boundary. A thumbnail appears while you drag.
5. Use **Play edit** to check the joins. The **Excluded** tab lets you preview a join or restore a gap. **Reset edit** asks for confirmation before restoring the entire recording. You can undo it.
6. Choose the export settings, check the destination and filename under **Save to**, then click **Export MP4**. If the filename already exists, choose **Replace** or **Cancel**. The old file stays in place until the new MP4 passes validation.

Steam can reclaim older footage while background recording is active. Stop the game before exporting important footage. Saving an edit does not preserve the underlying video.

## Edit sections

The recording starts fully kept. Press **C** inside a green section to split it at the playhead. To rename a section, double-click it in the list or timeline, use its right-click menu, or select it and press **F2**.

- **Add section** fills only uncovered time. If you already kept 10–20 seconds and select 15–30, the new section covers 20–30. Touching sections stay separate and cannot overlap.
- Hold **Shift** to change the button to **Extend section**. In the example above this gives one section from 10–30. Extending across a gap merges the sections on both sides. You can also right-click a section to merge it with a neighbor. If settings differ, choose which to keep.
- Drag items in **Kept** to rearrange playback and export. Sections stay in chronological order until you reorder the list. After that, new sections go at the end and duplicates follow their originals in the list.
- Select a kept section and use the speed and audio menus below the list. Scroll over either speed control to adjust it. **Keep pitch**, **Shift pitch** and **Mute** apply to that section. At 0.5×, ten seconds take twenty seconds in the export. Regular playback follows each section’s speed, frame rate and audio settings. The speed under the player is a temporary override until the next section. Click the checkmark beside the speed to apply it to the section under the playhead. **Play edit** starts with the saved speeds. Pitch changes in live playback depend on Qt support.
- **Undo** and **Redo** cover range edits, names, order, framing, section speed and silence cuts.

### Move, copy or cut on the timeline

**Shift-click** to select a range of green sections or **Ctrl-click** to toggle individual sections. This also works in **Kept**. Drag any selected section on the timeline to move the group. Durations, gaps and crop keys move together. Drag past a neighbor to move to the other side when there’s room.

- **Ctrl+D** previews a duplicate of the selected sections or crop keys. Move the pointer along the timeline and click to place the copy. Right-click or press **Esc** to cancel.
- **Ctrl+C** copies selected sections or keys. **Ctrl+X** cuts them. Point at the timeline and press **Ctrl+V** to paste immediately at the nearest available position in this recording. You can undo the paste and the cut separately.
- A single section duplicate starts in the gap immediately to the right, or to the left if the right is blocked. If neither side has room, use copy and paste to target another gap. A single copy shortens to fit a smaller gap. Groups need space for all their sections. Each copy applies the original’s settings and crop animation to the footage at the new location.
- Keyframe copies keep their framing, relative timing and outgoing easing. The editor finds free frames inside a kept section and leaves existing keys in place.

### Review silence

Choose an audio track and wait for its waveform to appear in the scrub lane. **Silence** lists quiet stretches in kept footage. Start with **Balanced**. It compares quiet and loud parts of the kept audio to suggest a threshold for this recording. Use **Only clear pauses** if soft speech gets picked up, or **Include quieter sounds** to catch more pauses. **Manual threshold** lets you set the cutoff in dB. A higher threshold includes louder sounds. Choose a minimum length and click a result or use the arrows to jump.

The detector measures volume in 20 ms intervals, so quiet speech and background sound can qualify. A continuous pause across a split appears once if the two parts still play back to back in source order. The minimum length applies to the detected quiet audio within kept footage.

**Keep on each side** leaves 0.5 seconds of quiet audio on either side of a cut by default. A three-second pause loses only its middle two seconds. Pauses of one second or less stay intact. Set the value to zero to remove the full pause. The listed times, totals and gold region reflect the actual cut.

Gold marks the proposed removal on the waveform. The white line follows playback at source speed.

- **Play pause only** plays the gold interval. Double-click a row or press Space to listen. Press Space again to stop.
- **Play with context** includes up to 1.5 seconds on each side, stopping at neighboring pauses and breaks in the kept footage. Two pauses close together can share the same spoken words as context.
- **Preview cut** plays that surrounding audio and skips the gold interval. At the start or end of a clip you may hear just one side.

Use Ctrl or Shift to select several rows. Playback follows the current row. **Remove selected** and **Remove all** update the edit immediately. The window stays open. Use Ctrl+Z to undo, or Ctrl+Shift+Z or Ctrl+Y to redo. These shortcuts share the main editor’s history. **Done** closes the window.

## Export a selection

Below **Compare export quality**, turn on **Selection only** to export the kept parts of the cyan range. Green sections are clipped at the selection boundaries and any gaps stay excluded. For example, with 10–20 and 25–40 seconds kept, selecting 15–30 exports 15–20 and 25–30. Their order in **Kept**, speed, sound, framing and color still apply. The saved edit stays intact. Turn the switch off to export all kept footage. Opening another recording resets the switch.

## Choose the export frame rate

Use **Export → Project FPS** to match the source, choose a preset, or type a value from 1 to 240 with up to three decimal places. Press Enter to apply it or Esc to cancel typing. A higher rate can repeat frames. Changing FPS keeps the same playback speed and audio timing.

To lower the rate for one section, select it under **Kept** and set **Section FPS** below the speed and audio menus. Choose **Project** to remove that limit. The section always uses the lower of the two rates. Both settings are saved with the edit and support Ctrl+Z and Ctrl+Shift+Z.

For example, set the project to 60 FPS and one section to 24 FPS. The MP4 uses 24 FPS for that section and 60 FPS elsewhere. The footer shows **24–60 fps**. Turn on **Selection only** and select just the 24 FPS section to export at 24 FPS throughout.

Press **Space**, **Play selection** or **Play edit** to preview the frame rate, including in fullscreen. If a section plays at half speed with a 10 FPS cap, playback still takes twice as long and shows up to ten different frames per second. Higher rates cannot create new motion beyond the source frames. Display refresh rate and hardware performance can also limit live preview.

Pause to scrub or step through the original frames for precise cuts. Use **Compare export quality** to see an encoded sample at the chosen rate.

## Check a clip

The bottom of the inspector stays visible while you scroll **Export**, **Crop** or **Color**. It shows the output size and planned duration after cuts and speed changes. **Selection only** updates both the export and the checks.

Hover over **Platforms**, then move to a row for details. A green check means the available checks pass. An orange warning can flag an upload limit or a recommendation.

| Destination | What the editor checks |
| --- | --- |
| [YouTube Shorts](https://support.google.com/youtube/answer/15424877?hl=en) | Square or vertical video up to 3 minutes |
| [TikTok app](https://support.tiktok.com/en/using-tiktok/creating-videos/camera-tools) | Uploads up to 60 minutes, with 9:16 recommended to fill the screen |
| [Instagram Reels](https://help.instagram.com/1038071743007909) | 9:16 through 1.91:1, a 720 px short side and 30 fps. [Up to 20 minutes](https://www.facebook.com/help/instagram/2720958398006062), with 3 minutes recommended to reach new viewers |
| [X standard web upload](https://help.x.com/en/using-x/x-videos) | Up to 140 seconds and 40 fps, plus dimensions, aspect ratio and, when available, target bitrate and estimated file size |

For mixed frame rates, the editor checks the fastest included section against maximums and the slowest against minimums. Checks run locally. Account limits can vary and services can change their rules. Allow a little room for rounding near duration limits. Constant quality has no fixed target bitrate or predictable final size. A checkmark cannot guarantee acceptance.

## Fit an upload limit

For a 20 MB upload, select **Rate control → File size limit** and enter **20.00 MB**. The editor counts only footage included in the export and reserves room for audio and MP4 overhead. It uses two-pass H.264 encoding for each section, checks the finished file against 20,000,000 bytes, and retries up to twice at lower bitrates if necessary. It reports an error if it can't stay below the limit.

During export, the time counter shows the video duration encoded so far and the total duration after speed changes. The first pass analyzes footage, so its progress bar advances while the encoded time stays still. Remaining time is approximate and resets if the encoder needs another attempt.

Choose **Platform** and **File preset** for [Discord upload targets](https://support.discord.com/hc/en-us/articles/25444343291031-File-Attachments-FAQ), [Nitro Classic](https://support.discord.com/hc/en-us/articles/115000435108-What-are-Nitro-Nitro-Basic), older Discord limits, or [Fluxer Free and Plutonium](https://fluxer.app/plutonium). You can type a custom limit. Below 1 MB the wheel adjusts it by 0.1 MB. Channel, webhook and self-hosted limits may differ from account limits.

Choose a slower encoder preset if you can spare the time. For longer clips, a lower resolution can reduce visible compression artifacts. Shortening the edit gives each remaining second more of the available bitrate.

| Rate control | What to expect |
| --- | --- |
| Constant quality | Lower CRF preserves more detail. Compare export quality to estimate the full size from a short sample. Motion elsewhere can change that estimate substantially. |
| Target bitrate | Set the video rate in Mb/s. The size estimate includes the selected audio track. Actual size can vary. |
| File size limit | Set a strict cap in decimal MB. The editor calculates a video rate and adjusts AAC to 64, 128 or 192 kb/s if audio is enabled. |

The editor exports one audio track or silent video. Resolution presets cap the output height at the source height. Zooming a crop enlarges the selected detail. Joining several sections can temporarily require about twice the final file size in the destination folder.

## Share an export

Drag the MP4 from the completion window into a chat, choose **Copy file** and paste it, or open its folder. Clipboard support varies by desktop and chat client.

Click **Settings** beside **Quick tour** to set up a channel before exporting. You can also expand **Post to Discord or Fluxer** after export. Choose a service and paste the channel’s HTTPS webhook URL. Settings never sends a message. **Paste for this session** keeps it in memory until you quit. **Save as** gives it a name and makes it selectable on later launches. You can rename or forget saved destinations. Forgetting a destination removes the local copy. To revoke access, delete the webhook on its server.

Saved URLs use [Windows Credential Manager](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credwritew) or the desktop Secret Service via [secret-tool](https://manpages.debian.org/testing/libsecret-tools/secret-tool.1.en.html) on Linux. Only names, service labels and lookup IDs go into `destinations.json`. If the keyring is unavailable, you can still paste a URL for the session.

Check the hostname, especially for self-hosted Fluxer. **Review and post…** contacts that server to retrieve the webhook name and channel ID. Verify the destination, file and size before approving each upload. The exported MP4 stays on disk even if the transfer fails. If the connection drops, check the channel before trying again.

Webhook URLs grant posting access. Keep them out of screenshots and issue reports. See the [Discord webhook reference](https://docs.discord.com/developers/resources/webhook) and [Fluxer HTTP API](https://docs.fluxer.com/http-api/).

## Picture and preview

Move the pointer over the video and click the bottom-right fullscreen button, or press **F** or **F11**. Move the mouse to reveal the fullscreen scrubber. Click or drag to seek across the recording, or hold Shift while dragging for finer control. The controls hide after two seconds of inactivity. Press **Esc** to return to the editor.

Open **Color** and select **Entire recording** or a numbered section. Brightness, contrast and gamma apply to playback and export. A section inherits every global setting you haven't changed locally. Cyan values identify overrides. **Use global settings** clears them for that section.

Use **Stretch** above the player to change the shape of the whole picture. For example, choose **16:9** to stretch a 4:3 recording across a widescreen display, or **4:3** to reverse that stretch. Turn it off to return to the source ratio. The editor remembers the switch and ratio per game. Preview and export apply Stretch before cropping.

### Choose a crop

In **Crop**, click **Crop off** to turn cropping on or choose an **Export shape**. Fixed ratios include 9:16, 4:5, 1:1, 4:3 and 16:9. Choose **Custom…** to enter a ratio such as `3:2`. Choose **Freehand** to drag a new rectangle outside the current frame or hold Alt and drag inside the frame, away from its grips. Drag an edge to change its width or height independently.

One MP4 has one shape. Changing the ratio affects every section, even when a section is selected. Use **Entire recording** to set the default framing, or choose a section to override its position, zoom and layout. In **Edit mode**, drag the box to move it. Shift locks movement to one axis. Drag a grip or use the zoom slider to resize. Hold **Alt** while dragging a grip to keep the center fixed. This also works on detail boxes and overlays. **Center** repositions the frame. **Full size** fits the largest crop for the current layout.

### Show a second detail

Open **Layout** to see the source and output side by side. The cyan outline follows the main crop and its keyframes.

- **Single crop** is the default.
- **Overlay** lets you draw a rectangle around a detail such as an ammo counter. Move and resize the gold box on the source to change what you see. Drag it in the output preview to place or scale it.
- **Stacked** fills a second panel with the detail. Drag the divider to adjust the split, or move the panel above or below the main shot. Each panel crops to fill its space without stretching.
- **Both** combines a stacked panel with a floating overlay. Choose **Stacked panel** or **Floating overlay** to edit each region independently. The main shot still follows your crop keyframes.

**Apply layout** saves the arrangement as one undoable change. All views play the same frame. Each detail stays in a fixed source position within the section. Use **Edit mode** to reframe the main shot, or **Use global layout** to remove a section's layout override.

### Reuse a crop

With cropping on, click **Save…**, choose this game or **All games**, and name the preset. It stores the frame at the playhead and the layout as proportions of the image, so they work across resolutions. Presets include the output shape. Older presets open as 9:16. Animation stays with the original edit.

Choose the recording or section to change, then pick a name from **Crop presets**. The editor asks before replacing a section’s animation. Undo restores the previous framing. Deleting a preset leaves existing edits intact.

### Animate a crop

1. Place the playhead in a kept section, frame the first shot and click **Add key** beside the yellow diamond. Even with **Entire recording** selected, animation keys belong to the section under the playhead.
2. Move to another frame, adjust the crop and click **Add key** again. At an existing key, edits stay in preview until you click **Update key** beside the blue diamond. Undo and redo work on individual drags. Once you update the key, a single undo restores its previous framing. Moving away or ending framing discards an unapplied change.
3. Click a yellow diamond to revisit a key. **Q** and **E** step onto its exact time. Drag past another diamond to change the order. The framing and outgoing easing move with the key. Hold Shift for finer control. A yellow line joins neighboring keys with identical framing. Keys stay inside their section and move with it.
4. Shift-click to select a range or Ctrl-click to toggle individual keys. Drag a selected key to move the group. X or Delete removes selected keys. The minus button removes the key at the playhead.
5. Press **T** to open the easing menu at the pointer or right-click a diamond. Choose **1** Linear, **2** Ease in, **3** Ease out, **4** Ease in/out or **5** Hold then jump. The number keys work while the menu is open.
6. Click **Exit edit mode** to see the result. **Use global crop** removes the selected section's crop path. Undo restores it. A split, trim or silence cut preserves the remaining camera movement. At a split, the section on the right owns the editable key. The left section retains the interpolation needed for its final frames.

#### Adjust motion between keys

For a move from A to B, select A and choose **After**, or select B and choose **Before**. These edit the same transition. **Both** affects motion arriving at and leaving a key. Selecting adjacent keys defaults to **Between**, which changes only transitions with both endpoints selected. No transition crosses a section cut.

The graph shows time from left to right and progress from bottom to top. Steeper parts move faster. When the selection has different curves, the graph overlays them. Drag **Strength** to adjust the selected eased transitions together. **0%** moves at constant speed, **100%** uses the standard curve and **200%** exaggerates it. Linear and Hold ignore strength. Keys on consecutive frames jump directly. One undo reverses a whole slider drag.

**Compare export quality** opens fullscreen and encodes a temporary sample near the playhead. Drag the divider to compare frames, or play the encoded sample. Press **F** or **F11** to switch between fullscreen and windowed mode. **Esc** cancels preparation or closes the comparison. Zoom and pan affect only the view.

## Shortcuts

Press **F1** to search the full list by action or key. You can leave it open beside the editor. Click back in the editor to try a shortcut.

| Action | Keys or gesture |
| --- | --- |
| Play or pause | Space or K |
| Mute or unmute playback without changing the export | M |
| Toggle fullscreen / return to editor | F or F11 / Esc |
| Step one frame backward or forward | Q / E |
| Jump five seconds | Left / Right |
| Jump to the previous or next kept section boundary | Ctrl+Left / Ctrl+Right |
| Snap to nearby section edges while scrubbing | Hold Ctrl and drag |
| Previous or next highlight | Shift+Left / Shift+Right |
| Change speed | [ / ], − / + or Ctrl+wheel over the video |
| Select a range of keys or sections / toggle one | Shift+click / Ctrl+click |
| Duplicate selected sections or keys | Ctrl+D, then click to place or right-click to cancel |
| Cut / copy / paste at the timeline pointer | Ctrl+X / Ctrl+C / Ctrl+V |
| Choose crop easing, then pick a mode | T, then 1–5 |
| Set selection start or end | I / O |
| Select the entire recording | Ctrl+A |
| Set In to the recording start or Out to the recording end | Ctrl+I / Ctrl+O |
| Keep only / add | Ctrl+K / A |
| Delete selected keys or remove selected time | X or Delete |
| Split at playhead / rename | C / F2 |
| Extend or merge | Shift+A |
| Play selection or edit | P / Shift+P |
| Undo or redo | Ctrl+Z / Ctrl+Shift+Z or Ctrl+Y |
| Fit sections | Shift+F |
| Zoom or pan the timeline | Wheel / Shift+wheel |
| Zoom, pan, fit the picture | Wheel, drag, right-click or double-click |
| Compare quality or export | Ctrl+P / Ctrl+E |

Light blue pins mark Steam events. Violet cameras mark screenshots. Click either symbol in the timeline or fullscreen scrub bar to jump and pause. The purple camera button switches between **Screenshots off** and **Screenshots on** for the skip arrows and keyboard shortcuts. Both kinds of events stay visible. Hold Shift during a scrub, move or trim for fine control and roll the wheel while holding Shift to adjust precision.

Middle-click a section in the list or choose **Zoom to section** from its context menu to fit that section with a little room on either side.

Hold **Ctrl** while dragging the playhead in the editor or fullscreen to snap to a nearby kept section start or end. **Ctrl+Left** and **Ctrl+Right** pause at the previous or next boundary in recording order. A shared cut counts once, even if you rearranged the sections.

Hold **Alt** while dragging a handle on the selection, a section, a crop box or the timeline zoom bar. Both sides move equally until one reaches a boundary. Release **Alt** before the mouse button to return to a one-sided resize at the current pointer position.

The slim bar above the ruler shows which part of the recording is visible. Scroll over it to zoom around the pointer. Point outside the visible range to move the view there as you zoom. Drag its ends to zoom, drag its middle to pan, or right-click or double-click to fit the full recording. Middle-drag also pans the timeline and zoomed picture.

## Storage and troubleshooting

The Linux editor has been exercised on Fedora under Wayland. The release workflow checks the Windows installer on a Windows runner. Playback recovery with real recordings on Windows still needs wider testing. If playback stalls, try pressing **Play** again and report the game, OS version and steps that reproduce the problem.

The editor searches common native, Flatpak and Snap Steam locations on Linux, and the Steam registry entry and common install folders on Windows. Set `STEAM_PATH` to point to a different Steam installation. Use `--folder` to add a recording directory, `--list` to inspect discovery results, or `--check` to check dependencies.

Edits and settings are JSON files in `$XDG_CONFIG_HOME/steam-recording-studio` (usually `~/.config/steam-recording-studio`) on Linux and `%APPDATA%\steam-recording-studio` on Windows. Use `--state-dir` to choose another location. Undo history is local to the open recording. When you reopen a recording, choose whether to resume the saved edit or start with the entire recording. **Use full recording** clears the saved edit. You can reopen an unedited recording without a prompt until you make another edit. Resume restores the playhead paused, selection, zoom, audio track, sections and settings. If Steam only appended footage, the new material appears as a final section.

The editor compares the timeline origin and fragment names, start times, sizes, file IDs and timestamps for every track. This metadata check avoids rereading gigabytes of video. If footage was removed, replaced or cannot be verified, the editor opens without applying old cuts. Older saves without fragment metadata are also treated as unverified. Look for an `.unverified-*.json` backup alongside the edit.

The editor checks the open recording for new Steam markers and screenshots every four seconds. Steam may wait until a game exits to write the timeline. On a failed first load, the editor reads the recording manifest again and retries once with a fresh playback cache.

For seeking, the editor temporarily remuxes about a minute of source fragments at a time without re-encoding them. The editor prepares the next minute ahead of time. A large jump or a switch between minutes can still cause a short pause. If frames stop arriving during playback, the player tries to resume and then reloads the current minute. If recovery fails, press **Play** to retry. Frame stepping uses presentation timestamps when available. If Steam has deleted fragments in the middle of a recording, the editor reports the gap and skips that recording.
