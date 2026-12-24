"""Edit crop framing in source coordinates, independently of inspection zoom."""

from bisect import bisect_right
from dataclasses import asdict
from fractions import Fraction

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from .composition import MODES, LayoutDialog
from .easing import MotionEditor, default_side, transitions
from .edit import ADJUSTABLE, CROP_ASPECTS, Layout, crop_ratio, output_width, portrait_box
from .widgets import ActionButton, Choice, icon, tool


class CropPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        canvas = window.video.canvas
        canvas.cropStart.connect(self.begin)
        self.draft = None
        self.draft_location = None
        canvas.cropChange.connect(self.set_frame)
        canvas.freeFrame.connect(self.set_frame)
        window.timeline.keyPicked.connect(self.pick_key)
        window.timeline.keyMenu.connect(self.key_menu)
        window.timeline.keysMoved.connect(self.move_keys)
        window.timeline.keySelectionChanged.connect(lambda: self.sync(window.cursor_time()))
        canvas.cropEnd.connect(window.end_change)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.presets = QPushButton('Crop presets')
        self.preset_menu = QMenu(self.presets)
        self.preset_menu.aboutToShow.connect(self.populate_presets)
        self.presets.setMenu(self.preset_menu)
        self.presets.setToolTip('Apply a saved frame and layout to the selected scope')
        self.save_preset_button = QPushButton('Save…')
        self.save_preset_button.setToolTip('Save the current frame and layout without animation')
        self.save_menu = QMenu(self.save_preset_button)
        self.save_menu.aboutToShow.connect(self.populate_save_menu)
        self.save_preset_button.setMenu(self.save_menu)
        row.addWidget(self.presets, 1)
        row.addWidget(self.save_preset_button)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.enabled = ActionButton('Crop off', 'crop')
        self.enabled.setCheckable(True)
        self.enabled.setObjectName('toggle')
        self.enabled.setToolTip('Use one crop ratio for the entire export')
        self.enabled.toggled.connect(self.toggle)
        row.addWidget(self.enabled)
        self.editing = QPushButton('Edit mode')
        self.editing.setCheckable(True)
        self.editing.toggled.connect(self.toggle_edit)
        row.addWidget(self.editing)
        layout.addLayout(row)
        self.ratio = Choice()
        self.ratio.setAccessibleName('Crop ratio for the entire export')
        for title, aspect in CROP_ASPECTS.items():
            self.ratio.addItem(title, aspect)
        self.custom_index = self.ratio.count()
        self.ratio.addItem('Custom…', 'custom')
        self.ratio.addItem('Freehand', None)
        self.ratio.activated.connect(self.choose_ratio)
        row = QHBoxLayout()
        row.addWidget(QLabel('Export shape'))
        row.addWidget(self.ratio, 1)
        layout.addLayout(row)
        self.layout_button = ActionButton('')
        self.layout_button.clicked.connect(self.open_layout)
        layout.addWidget(self.layout_button)
        self.inherit = QPushButton('Use global layout')
        self.inherit.clicked.connect(lambda: self.apply_layout(None))
        layout.addWidget(self.inherit)
        self.options = QWidget()
        layout.addWidget(self.options)
        options = QVBoxLayout(self.options)
        options.setContentsMargins(0, 0, 0, 0)
        self.hint = QLabel('Drag in the video to pan the crop.')
        self.hint.setWordWrap(True)
        self.hint.setObjectName('subtitle')
        options.addWidget(self.hint)
        row = QHBoxLayout()
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(100, 1000)
        self.zoom.setAccessibleName('Crop zoom')
        self.zoom.sliderPressed.connect(self.begin)
        self.zoom.sliderReleased.connect(window.end_change)
        self.zoom.valueChanged.connect(self.change_zoom)
        row.addWidget(self.zoom, 1)
        self.readout = QLabel()
        row.addWidget(self.readout)
        options.addLayout(row)
        row = QHBoxLayout()
        for title, fn in [('Center', self.center), ('Full size', self.full_size)]:
            control = QPushButton(title)
            control.clicked.connect(fn)
            row.addWidget(control)
        self.center_button = row.itemAt(0).widget()
        self.size_button = row.itemAt(1).widget()
        options.addLayout(row)
        self.keys = QWidget()
        options.addWidget(self.keys)
        row = QHBoxLayout(self.keys)
        row.setContentsMargins(0, 0, 0, 0)
        self.previous = tool('left', 'Previous keyframe', lambda: self.navigate(-1))
        self.next = tool('right', 'Next keyframe', lambda: self.navigate(1))
        self.add_icon = icon('diamond', '#ffdb42')
        self.update_icon = icon('diamond', '#55adff')
        self.key = ActionButton('Add key')
        self.key.setIcon(self.add_icon)
        self.key.clicked.connect(self.toggle_key)
        for w in self.previous, self.key, self.next:
            row.addWidget(w)
        self.delete = tool('minus', 'Remove key at playhead', self.delete_key)
        row.addWidget(self.delete)
        self.key_info = QLabel()
        self.key_info.setObjectName('subtitle')
        self.key_info.setWordWrap(True)
        options.addWidget(self.key_info)
        self.motion = MotionEditor(self)
        options.addWidget(self.motion)
        self.discard = QPushButton('Discard change')
        self.discard.clicked.connect(self.cancel_draft)
        options.addWidget(self.discard)
        self.reset = QPushButton()
        self.reset.clicked.connect(self.clear)
        options.addWidget(self.reset)

    def preset_groups(self):
        record = self.window.recording
        if record and record.appid != 'unknown':
            yield record.appid, record.game
        yield '*', 'All games'

    def populate_save_menu(self):
        self.save_menu.clear()
        for key, title in self.preset_groups():
            action = self.save_menu.addAction('Save for ' + title.replace('&', '&&') + '…')
            action.triggered.connect(lambda _, k=key: self.save_preset(k))

    def populate_presets(self):
        menu = self.preset_menu
        menu.clear()
        presets = self.window.config.get('crop_presets', {})
        items = []
        for key, title in self.preset_groups():
            entries = presets.get(key, {})
            if not entries:
                continue
            menu.addSection(title.replace('&', '&&'))
            for name in sorted(entries, key=str.casefold):
                data = entries[name]
                mode = data.get('layout', {}).get('mode', 'single')
                if mode not in MODES:
                    continue
                action = menu.addAction(icon(mode), name.replace('&', '&&'))
                action.setToolTip(MODES[mode])
                action.triggered.connect(lambda _, d=data: self.apply_preset(d))
                items.append((key, title, name))
        if not items:
            menu.addAction('No saved crops yet').setEnabled(False)
            menu.addAction('Enable cropping and choose Save…').setEnabled(False)
            return
        menu.addSeparator()
        remove = menu.addMenu('Delete preset')
        for key, title, name in items:
            action = remove.addAction(f'{name} ({title})'.replace('&', '&&'))
            action.triggered.connect(lambda _, k=key, n=name: self.delete_preset(k, n))

    def save_preset(self, key):
        w = self.window
        if not w.edit or not w.edit.portrait:
            return
        w.player.pause()
        frame = self.window.video.canvas.crop
        layout = self.window.video.canvas.composition
        name, ok = QInputDialog.getText(self, 'Save crop preset', 'Name for this frame and layout')
        name = name.strip()
        if not ok or not name:
            return
        group = w.config.setdefault('crop_presets', {}).setdefault(key, {})
        if (
            name in group
            and QMessageBox.question(
                self,
                'Replace preset',
                'Replace the existing crop preset?',
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        group[name] = {
            'frame': frame,
            'layout': asdict(layout),
            'crop_aspect': w.video.canvas.crop_aspect,
            'free_crop': w.edit.free_crop,
        }
        w.save_settings()
        w.statusBar().showMessage(f'Saved crop preset “{name}”', 3000)

    def delete_preset(self, key, name):
        if (
            QMessageBox.question(
                self,
                'Delete preset',
                'Delete this saved preset? Existing edits will stay unchanged.',
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.window.config['crop_presets'][key].pop(name, None)
            self.window.save_settings()

    def apply_preset(self, data):
        w = self.window
        try:
            x, y, size = map(float, data['frame'])
            if not (0 <= x <= 1 and 0 <= y <= 1 and 0.1 <= size <= 1):
                raise ValueError('Invalid framing')
            layout = Layout.read(data['layout'])
            ratio = crop_ratio(data.get('crop_aspect', 9 / 16))
        except (TypeError, KeyError, ValueError, OverflowError):
            w.show_error('This crop preset could not be read.')
            return
        w.player.pause()
        clip = self.target()
        if (
            clip
            and clip.keys
            and QMessageBox.question(
                self,
                'Replace crop animation',
                'Replace the crop keys in this section with the saved frame?',
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        with w.changing():
            self.forget_draft()
            w.edit.portrait = True
            w.edit.crop_aspect = ratio
            w.edit.free_crop = bool(data.get('free_crop'))
            target = clip or w.edit
            if clip:
                clip.keys.clear()
                clip.curves.clear()
            target.crop = (x, y, size)
            target.layout = layout
            self.editing.setChecked(False)
            self.changed()

    def open_layout(self):
        w = self.window
        if w.switching or w.seek_timer.isActive():
            w.statusBar().showMessage('Wait for a video frame before setting the layout.', 3500)
            return
        w.player.pause()
        image = w.video.canvas.image
        if image.isNull():
            w.statusBar().showMessage('Move the playhead to a video frame first.', 3500)
            return
        target = self.target()
        value = target.layout if target and target.layout else w.edit.layout
        if w.video.canvas.aspect:
            image = image.scaled(
                output_width(image.height(), w.video.canvas.aspect),
                image.height(),
                Qt.IgnoreAspectRatio,
                Qt.SmoothTransformation,
            )
        dialog = LayoutDialog(
            w, image, w.video.canvas.crop, value, w.scope.currentText(), w.video.canvas.crop_aspect
        )
        if dialog.exec():
            self.apply_layout(dialog.value)
            if not self.draft:
                self.editing.setChecked(False)
        dialog.deleteLater()

    def apply_layout(self, value):
        w = self.window
        with w.changing():
            target = self.target() or w.edit
            target.layout = value
            self.changed()

    def center(self):
        self.set_frame(0.5, 0.5, self.window.video.canvas.crop[2])

    def full_size(self):
        self.set_frame(*self.window.video.canvas.crop[:2], 1.0)

    def forget_draft(self):
        if self.draft_location is not None:
            self.draft = None
            self.draft_location = None
            self.window.drop_draft_steps()

    def cancel_draft(self):
        self.forget_draft()
        self.sync(self.window.cursor_time())

    def target(self):
        w = self.window
        i = w.scope.currentIndex() - 1
        return w.edit.sections[i] if w.edit and 0 <= i < len(w.edit.sections) else None

    def toggle(self, value):
        w = self.window
        if w.edit:
            with w.changing():
                w.edit.portrait = value
                self.editing.setChecked(value)
                self.changed()

    def choose_ratio(self, index):
        w = self.window
        if not w.edit:
            return
        aspect = self.ratio.itemData(index)
        if aspect == 'custom':
            w.player.pause()
            value, ok = QInputDialog.getText(self, 'Custom crop', 'Width:height (for example 3:2)')
            if not ok:
                self.sync(w.cursor_time())
                return
            try:
                width, height = (int(n) for n in value.split(':'))
                if min(width, height) <= 0 or max(width, height) > 10000:
                    raise ValueError
                aspect = crop_ratio(width / height)
            except ValueError:
                w.show_error('Use two positive integers up to 10000, with a ratio from 1:10 to 10:1.')
                self.sync(w.cursor_time())
                return
        with w.changing():
            self.forget_draft()
            w.edit.portrait = True
            w.edit.free_crop = aspect is None
            if aspect:
                w.edit.crop_aspect = aspect
            self.editing.setChecked(True)
            self.changed()

    def toggle_edit(self, value):
        w = self.window
        if value:
            w.player.pause()
            w.preview_mode = None
            clip = self.target()
            if clip and not clip.start <= w.cursor_time() < clip.end:
                w.jump(clip.start)
        self.sync(w.cursor_time())

    def begin(self):
        self.window.player.pause()
        self.window.begin_change()

    def frame_time(self, t):
        w = self.window
        frames = w.current_window.frames if w.current_window and not w.switching else ()
        i = bisect_right(frames, t + 0.0006) - 1
        if i >= 0 and t - frames[i] < 1.5 / w.fps:
            return frames[i]
        return max(0, int(t * w.fps + 0.001) / w.fps)

    def context(self, t):
        w = self.window
        clip = w.edit.at(t)
        if not clip:
            return None, t, None
        # Resolve explicit jumps before rounding the player position to a frame.
        keys = clip.editable_keys
        frame = max(clip.start, self.frame_time(t))
        key = min(keys, key=lambda k: abs(k[0] - t), default=None)
        if key and abs(key[0] - t) < 1e-6:
            return clip, key[0], key
        key = min(keys, key=lambda k: abs(k[0] - frame), default=None)
        if key and abs(key[0] - frame) < 1e-6:
            return clip, key[0], key
        return clip, frame, None

    def neighbor(self, t, direction):
        keys = self.window.timeline.keys
        order = keys if direction > 0 else reversed(keys)
        return next((k for k in order if (k[1] - t) * direction > 1e-7), None)

    def navigate(self, direction):
        w = self.window
        key = self.neighbor(self.context(w.cursor_time())[1], direction)
        if key:
            w.timeline.selected_keys = {key}
            w.timeline.key_anchor = key
            self.pick_key(key, Qt.NoModifier)

    def pick_key(self, key, modifiers):
        w = self.window
        i = next((i for i, c in enumerate(w.edit.sections) if c.uid == key[0]), None)
        if i is None:
            return
        w.timeline.key_mode = True
        w.timeline.active = i
        w.tabs.setCurrentIndex(0)
        w.cuts_list.setCurrentRow(i)
        w.scope.setCurrentIndex(i + 1)
        w.inspector.setCurrentIndex(1)
        w.jump_highlight(key[1])
        self.editing.setChecked(True)
        self.sync(key[1])
        if self.motion.targets:
            w.sidebar.ensureWidgetVisible(self.motion)

    def move_keys(self, mapping, anchor):
        w = self.window
        with w.changing():
            self.forget_draft()
            for clip in w.edit.sections:
                clip.keys = [
                    (mapping.get((clip.uid, k[0]), (clip.uid, k[0]))[1], *k[1:]) for k in clip.keys
                ]
            w.timeline.key_anchor = mapping[anchor]
            w.timeline.selected_keys = set(mapping.values())
            w.jump_highlight(mapping[anchor][1])
            self.changed()

    def motion_shortcut(self):
        w = self.window
        point = QCursor.pos()
        if not w.edit or not w.edit.portrait or w.timeline.drag:
            return
        selected = w.timeline.selected_keys
        key = w.timeline.key_anchor if w.timeline.key_anchor in selected else next(iter(selected), None)
        if not key:
            local = w.timeline.mapFromGlobal(point)
            key = w.timeline.key_at(local.x(), local.y())
            if not key:
                clip, t, current = self.context(w.cursor_time())
                if current:
                    key = (clip.uid, t)
            if not key:
                QToolTip.showText(point, 'Select a crop keyframe to edit its easing.', w.timeline)
                return
            w.timeline.selected_keys = {key}
            w.timeline.key_anchor = key
            w.timeline.key_mode = True
            w.timeline.update()
        self.key_menu(key, point, remove=False)

    def key_menu(self, key, point, *, remove=True):
        w = self.window
        selection = w.timeline.selected_keys.copy()
        if not self.options.isVisible() or all(abs(w.cursor_time() - t) > 1e-6 for _, t in selection):
            self.pick_key(key, Qt.NoModifier)
        else:
            self.sync(w.cursor_time())
        if self.motion.targets:
            w.sidebar.ensureWidgetVisible(self.motion)
        self.motion.popup(point, remove=remove)

    def apply_easing(self, mode=None, selection=None, *, strength=None):
        w = self.window
        if not w.edit:
            return
        if selection is None:
            selection = self.motion.selection
        groups = transitions(w.edit.sections, selection)
        side = (
            self.motion.side
            if selection == self.motion.selection
            else default_side(groups, len(selection))
        )
        with w.changing():
            for clip, i in groups.get(side, []):
                if mode is not None or clip.curve(i)[0] in ADJUSTABLE:
                    clip.change_curve(i, mode, strength)
            self.motion.sync(selection)
            w.save_timer.start()

    def sync(self, t):
        w = self.window
        edit = w.edit
        canvas = w.video.canvas
        enabled = bool(edit and edit.portrait)
        editing = (
            enabled
            and self.editing.isChecked()
            and w.inspector.currentIndex() == 1
            and not w.preview_mode
        )
        with QSignalBlocker(self.enabled):
            self.enabled.setChecked(enabled)
            self.enabled.setText('Crop on' if enabled else 'Crop off')
        canvas.free_crop = bool(edit and edit.free_crop)
        ratio = edit.crop_aspect if edit else 9 / 16
        index = self.ratio.count() - 1 if canvas.free_crop else self.ratio.findData(ratio)
        if index < 0:
            fraction = Fraction(ratio).limit_denominator(10000)
            self.ratio.setItemText(
                self.custom_index, f'{fraction.numerator}:{fraction.denominator} (custom)'
            )
            index = self.custom_index
        elif self.ratio.itemText(self.custom_index) != 'Custom…':
            self.ratio.setItemText(self.custom_index, 'Custom…')
        self.ratio.setCurrentIndex(index)
        self.save_preset_button.setEnabled(enabled)
        self.layout_button.setVisible(enabled)
        target = self.target()
        self.inherit.setVisible(bool(enabled and target and target.layout))
        self.editing.setEnabled(enabled)
        self.editing.setText('Exit edit mode' if editing else 'Edit mode')
        self.options.setVisible(bool(editing))
        frame = None
        if enabled:
            clip = edit.at(t)
            layout = target.layout if target and target.layout else edit.layout
            if self.layout_button.property('mode') != layout.mode:
                self.layout_button.setProperty('mode', layout.mode)
                self.layout_button.setIcon(icon(layout.mode))
                self.layout_button.setText('Layout: ' + MODES[layout.mode] + '…')
            composition = clip.layout if clip and clip.layout else edit.layout
            if canvas.composition != composition:
                canvas.composition = composition
                canvas.update()
            frame = clip.framing(t, edit.crop) if clip else edit.crop
        if editing:
            clip, t, key = self.context(t)
            inside = not target or bool(clip)
            # Navigation remains available even when the playhead is in a gap.
            for control in self.zoom, self.center_button, self.size_button:
                control.setEnabled(inside)
            if clip:
                frame = clip.framing(t, edit.crop)
            if self.draft_location is not None and (not clip or self.draft_location != (clip.uid, t)):
                self.forget_draft()
            if self.draft:
                frame, ratio = self.draft[2:]
            self.hint.setText(
                'Draw outside the box or Alt+drag inside. Alt+drag an edge to resize from the center.'
                if inside and canvas.free_crop
                else 'Alt+drag a grip to resize from the center. Shift locks movement to one axis.'
                if inside
                else 'Move the playhead inside this section.'
            )
            with QSignalBlocker(self.zoom):
                self.zoom.setValue(round(100 / frame[2]))
            self.readout.setText(f'{1 / frame[2]:.2f}×')
            self.reset.setText('Use global crop' if target else 'Reset global crop')
            updating = key and self.draft
            self.key.setText('Update key' if updating else 'Key saved' if key else 'Add key')
            badge = self.update_icon if updating else self.add_icon
            if self.key.icon().cacheKey() != badge.cacheKey():
                self.key.setIcon(badge)
            self.key.setEnabled(bool(clip and (not key or self.draft)))
            self.delete.setEnabled(bool(key))
            self.discard.setVisible(bool(self.draft))
            self.previous.setEnabled(self.neighbor(t, -1) is not None)
            self.next.setEnabled(self.neighbor(t, 1) is not None)
            selected = w.timeline.selected_keys or ({(clip.uid, key[0])} if key else set())
            self.motion.sync(selected)
            if len(selected) > 1:
                count = len({uid for uid, _ in selected})
                info = f'{len(selected)} keys selected in {count} ' + (
                    'sections' if count > 1 else 'section'
                )
            elif clip:
                title = w.section_title(edit.sections.index(clip))
                info = f'{title}  ({len(clip.editable_keys)} keys)'
            else:
                info = 'Move to kept footage to add a key.'
            if self.draft:
                info += '\nUnsaved framing. Apply before moving away.'
            self.key_info.setText(info)
        else:
            self.forget_draft()
        draft_key = self.draft[:2] if self.draft else None
        if w.timeline.key_draft != draft_key:
            w.timeline.key_draft = draft_key
            w.timeline.update()
        if canvas.crop_aspect != ratio:
            canvas.crop_aspect = ratio
            canvas.update()
        switch = bool(canvas.crop) != enabled
        if canvas.crop != frame or canvas.edit_crop != editing:
            canvas.crop = frame
            canvas.edit_crop = editing
            if switch:
                w.video.sync()
            canvas.update()

    def changed(self):
        w = self.window
        w.timeline.set_keys(w.edit.sections if w.edit.portrait else [])
        self.sync(w.cursor_time())
        w.save_timer.start()
        w.settings_changed()

    def set_frame(self, x, y, size, ratio=None):
        w = self.window
        clip, t, _ = self.context(w.cursor_time())
        if self.target() and not clip:
            return
        ratio = ratio or w.video.canvas.crop_aspect
        width, height = w.recording.video.width, w.recording.video.height
        if w.video.canvas.aspect:
            width = output_width(height, w.video.canvas.aspect)
        size = max(0.1, min(1.0, size))
        left, top, bw, bh = portrait_box(
            width, height, (x, y, size), w.video.canvas.composition.main_aspect(ratio)
        )
        frame = ((left + bw / 2) / width, (top + bh / 2) / height, size)
        if clip and (clip.keys or (not self.target() and clip.crop)):
            with w.changing():
                self.draft_location = (clip.uid, t)
                w.draft_touched = True
                self.draft = (clip.uid, t, frame, ratio)
                self.sync(w.cursor_time())
            return
        with w.changing():
            if w.edit.crop_aspect != ratio:
                w.edit.crop_aspect = ratio
                w.update_estimate(w.export_settings())
            if self.target():
                clip.crop = frame
            else:
                w.edit.crop = frame
            self.sync(w.cursor_time())
            w.save_timer.start()

    def move_frame(self, dx, dy):
        x, y, size = self.window.video.canvas.crop
        self.set_frame(x + dx, y + dy, size)

    def change_zoom(self, value):
        x, y, _ = self.window.video.canvas.crop
        self.set_frame(x, y, 100 / value)

    def toggle_key(self):
        w = self.window
        clip, t, _ = self.context(w.cursor_time())
        if not clip:
            return
        with w.changing():
            if self.draft and self.draft[:2] == (clip.uid, t):
                frame, w.edit.crop_aspect = self.draft[2:]
            else:
                frame = clip.framing(t, w.edit.crop)
            clip.put_key(t, frame)
            self.forget_draft()
            w.timeline.key_mode = True
            w.timeline.selected_keys = {(clip.uid, t)}
            w.timeline.key_anchor = (clip.uid, t)
            self.changed()

    def delete_key(self):
        clip, t, key = self.context(self.window.cursor_time())
        if key:
            self.remove({(clip.uid, t)})

    def remove(self, selection):
        w = self.window
        with w.changing():
            for clip in w.edit.sections:
                for i in reversed(range(len(clip.keys))):
                    if (clip.uid, clip.keys[i][0]) in selection:
                        clip.remove_key(i)
            self.forget_draft()
            self.changed()

    def clear(self):
        with self.window.changing():
            clip = self.target()
            if clip:
                clip.keys.clear()
                clip.curves.clear()
                clip.crop = None
            else:
                self.window.edit.crop = (0.5, 0.5, 1.0)
            self.forget_draft()
            self.changed()
