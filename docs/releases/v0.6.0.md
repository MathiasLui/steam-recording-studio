<!-- Release v0.6.0 -->

Move several highlights together, fine-tune the camera motion and export just the part you want to share.

## Features

### Timeline editing

- **Move sections together.** Shift-click to select a range or Ctrl-click to toggle individual sections. Drag the group past other sections while keeping its spacing, duration and crop keys.
- **Cut, copy and paste.** Select sections or crop keys, press **Ctrl+X** or **Ctrl+C**, then point at the timeline and press **Ctrl+V**. To preview a duplicate, press **Ctrl+D**. Click to place it or right-click to cancel.
- **Zoom at the pointer.** Scroll over the timeline or the slim zoom bar above it. Scrolling outside the visible range moves the view there first.
- **Resize from the center.** Hold **Alt** while dragging a zoom, selection, section or crop handle. Release it mid-drag to return to one-sided resizing.
- **Snap to cuts.** Hold **Ctrl** while scrubbing, including in fullscreen. **Ctrl+Left** and **Ctrl+Right** jump to the previous or next section edge.
- **Select the full recording.** Press **Ctrl+A**, or extend just the start with **Ctrl+I** or the end with **Ctrl+O**.

### Crop and motion

- **Frame any shape.** Open **Crop → Edit mode** to draw a freehand crop, use a preset or enter a custom ratio. Preview and export respect stretch settings.
- **Reorder keyframes.** Drag a diamond past another to change the order. Yellow lines connect identical neighboring crops. Light blue pins mark Steam events.
- **Adjust easing from either end.** Select one or more keys, press **T** and choose a mode with **1–5**. Set **Strength** and watch the curves change on the graph.

### Playback, export and sharing

- **Choose a frame rate.** Pick a preset or type a value in **Export → Project FPS**. Use **Section FPS** for a lower rate on an individual section. Preview changes in regular playback, slow motion and fullscreen. Both settings support undo and redo.
- **Export a selection.** Turn on **Selection only** to export kept footage inside the cyan range. The export controls stay visible across **Export**, **Crop** and **Color**.
- **Replace a previous export.** Enter the same filename and confirm **Replace**. The original stays in place until the new MP4 passes validation.
- **Check a clip before sharing.** Hover over **Platforms**, then a destination, to check YouTube Shorts, TikTok, Instagram Reels and X. Checks use the exported duration, frame rates and crop.
- **Set up sharing in advance.** Manage Discord and Fluxer webhooks in **Settings** before exporting.
- **Keep shortcuts handy.** Leave **Shortcuts** open beside the editor. Press **M** to mute playback and right-click a zoomed picture to fit it. Playback controls are centered and selection actions sit together beneath the timeline.

## Bug fixes

- Frame stepping with **Q** and **E** now lands on exact keyframe times. Editing a crop hides its old connecting line until you save or discard the change.
- Fixed missing Linux launcher icons after an upgrade. Look for the new layered play icon.
- Added visible window controls on desktops that omit title bars.
- Made mute and crop states easier to see, restored hover highlights in preset menus and aligned the upload limit with the other export fields.
- Added consistent spacing between icons and button labels, including **Platforms** and the crop layout controls.
- Fixed the clipped percentage in the FFmpeg download window. The progress bar now includes an estimated time remaining.
