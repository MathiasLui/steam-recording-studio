<!-- Release v0.6.0 -->

Keep a match at 60 FPS, drop a replay to 24 FPS and export just the highlight. You can now do all three without changing the speed of the footage or losing the rest of your edit.

## Features

- **Choose a frame rate.** Pick a preset or type a value in **Export → Project FPS**. Select a kept section and use **Section FPS** to give it a lower rate. Preview the result as you play, including in slow motion and fullscreen. Undo and redo work for both settings.
- **Snap to cuts.** Hold **Ctrl** while scrubbing to snap to nearby section edges, including in fullscreen. **Ctrl+Left** and **Ctrl+Right** pause at the previous or next edge.
- **Select the full recording.** Press **Ctrl+A**, or use **Ctrl+I** to extend only the start and **Ctrl+O** to extend only the end.
- **Duplicate sections and crop keys.** Press **Ctrl+D**, then click to place the copy or right-click to cancel. **Ctrl+C** and **Ctrl+V** paste directly at the nearest open spot. Drag sections past their neighbors to move them into another gap.
- **Resize from the center.** Hold **Alt** while dragging a handle on the timeline zoom bar, a selection, a section or a crop box. Release **Alt** mid-drag to switch back instantly.
- **Shape the motion between crop keys.** Select either end of a move or several keys together. Press **T** and choose **1–5** for an easing mode. Adjust **Strength** and watch the curves change. A yellow line links identical neighboring keys. Light blue pins now mark Steam events.
- **Crop to any shape.** Draw a freehand frame, choose a preset or type a custom ratio. Preview and export respect the game’s stretch settings.
- **Export a selection.** Turn on **Selection only** to export the kept footage inside the cyan range. Excluded gaps stay out. The export controls stay visible across **Export**, **Crop** and **Color**.
- **Replace a previous export.** Enter the same filename and confirm **Replace**. Canceling or failing the export leaves the old MP4 intact.
- **Check a clip before sharing.** Hover over **Platforms**, then a destination, for guidance on YouTube Shorts, TikTok, Instagram Reels and X. Checks use the selected footage, its frame rates, crop and duration after speed changes.
- **Set up sharing in advance.** Manage Discord and Fluxer webhooks in **Settings** before exporting.
- **Keep shortcuts handy.** Leave **Shortcuts** open beside the editor. Press **M** to mute playback and right-click a zoomed picture to fit it. Playback controls are centered and selection actions sit together beneath the timeline.

## Bug fixes

- Frame stepping with **Q** and **E** now lands on exact keyframe times. Editing a crop hides its old connecting line until you save or discard the change.
- Fixed missing Linux launcher icons after an upgrade. Look for the new layered play icon.
- Added visible window controls on desktops that omit title bars.
- Made mute and crop states easier to see, restored hover highlights in preset menus and aligned the upload limit with the other export fields.
- Added consistent spacing between icons and button labels, including **Platforms** and the crop layout controls.
- Fixed the clipped percentage in the FFmpeg download window. The progress bar now includes an estimated time remaining.
