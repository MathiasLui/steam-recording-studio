"""Timeline placement is in source time even when the export order is manual."""

import unittest

from steam_saver.edit import Edit, Section
from steam_saver.placement import (
    adjacent_position,
    copy_item,
    key_position,
    place_section,
    section_position,
)


class PlacementTests(unittest.TestCase):
    def test_group_fits_between_fixed_sections_and_can_be_pasted_after_cut(self):
        edit = Edit(30)
        edit.sections = [Section(a, b) for a, b in [(0, 5), (10, 15), (20, 25)]]
        group = copy_item(edit, set(), 0, {0, 1})
        self.assertEqual(group.locate(edit, 7), [(5, 10), (15, 20)])
        edit.sections = edit.sections[2:]
        positions = group.locate(edit, 12)
        self.assertEqual(positions, [(15, 20), (25, 30)])
        rows = group.insert(edit, positions)
        self.assertEqual(rows, {0, 2})
        self.assertEqual(edit.kept(), [(15, 20), (20, 25), (25, 30)])

    def test_duplicate_prefers_right_then_left_and_never_overlaps(self):
        edit = Edit(20, 6, 12)
        original = edit.sections[0]
        self.assertEqual(adjacent_position(edit.excluded(), original), (12, 18))
        edit.add(14, 20)
        self.assertEqual(adjacent_position(edit.excluded(), original), (12, 14))
        edit.add(12, 14)
        self.assertEqual(adjacent_position(edit.excluded(), original), (0, 6))
        edit.add(0, 4)
        self.assertEqual(adjacent_position(edit.excluded(), original), (4, 6))
        edit.add(4, 6)
        self.assertIsNone(adjacent_position(edit.excluded(), original))
        self.assertIsNone(section_position(edit.excluded(), 6, 6, trim=True))

    def test_crossing_neighbors_preserves_length_unless_copying(self):
        spaces = [(0, 5), (10, 11), (20, 26)]
        self.assertEqual(section_position(spaces, 4, 0), (0, 4))
        self.assertEqual(section_position(spaces, 4, 10), (1, 5))
        self.assertEqual(section_position(spaces, 4, 10, trim=True), (10, 11))
        self.assertEqual(section_position(spaces, 4, 16), (20, 24))
        self.assertEqual(section_position(spaces, 4, 25), (22, 26))

    def test_copy_shifts_and_truncates_key_path_and_keeps_settings(self):
        edit = Edit(20, 4, 10)
        clip = edit.sections[0]
        clip.speed, clip.fps = 0.5, 15
        clip.colors = {'Gamma': 110}
        clip.keys = [(4, 0.1, 0.5, 1), (9, 0.6, 0.5, 0.5)]
        clip.change_curve(0, 'both', 1.65)
        item = copy_item(edit, set(), 0)
        index = place_section(edit, item, (1, 4))
        copy = edit.sections[index]
        self.assertEqual(index, 0)
        self.assertNotEqual(copy.uid, clip.uid)
        self.assertEqual([k[0] for k in copy.keys], [1, 4])
        self.assertAlmostEqual(copy.framing(2, None)[0], clip.framing(5, None)[0])
        self.assertEqual((copy.speed, copy.fps), (0.5, 15))
        copy.colors['Gamma'] = 95
        self.assertEqual(clip.colors['Gamma'], 110)
        self.assertEqual(Edit.from_dict(20, edit.to_dict()).kept(), [(1, 4), (4, 10)])
        edit.manual = True
        self.assertEqual(place_section(edit, item, (13, 19)), 2)
        self.assertEqual(place_section(edit, item, (10, 13)), 2)

    def test_key_insert_before_between_after_and_no_space(self):
        for point, expected in [(0, 0), (1, 1.1), (1.7, 1.7), (3, 2.9)]:
            edit = Edit(3)
            clip = edit.sections[0]
            clip.keys = [(1, 0.3, 0.5, 0.6), (2, 0.8, 0.6, 1)]
            clip.change_curve(0, 'out', 1.4)
            keys = copy_item(edit, {(clip.uid, 1)}, 0)
            target, start = key_position([clip], keys, point, 0.1)
            self.assertAlmostEqual(start, expected)
            keys.insert(target, start)
            times = [k[0] for k in clip.keys]
            self.assertEqual(times, sorted([1, 2, start]))
            self.assertEqual(clip.keys[times.index(start)][1:], (0.3, 0.5, 0.6))
            self.assertEqual(len(clip.curves), 2)
            if start < 2:
                self.assertEqual(clip.curve(times.index(start)), ('out', 0, 1, 1.4))
        full = Section(0, 0.2, keys=[(0, 0.5, 0.5, 1), (0.1, 0.4, 0.2, 1)])
        self.assertIsNone(key_position([full], keys, 0, 0.1))

    def test_key_placement_uses_actual_irregular_timestamps(self):
        edit = Edit(0.2)
        clip = edit.sections[0]
        clip.keys = [(0.052, 0.3, 0.5, 0.6)]
        keys = copy_item(edit, {(clip.uid, 0.052)}, 0)
        frames = (0, 0.052, 0.094, 0.148)
        self.assertEqual(key_position([clip], keys, 0.09, 0.05, frames)[1], 0.094)
        self.assertEqual(key_position([clip], keys, 0.19, 0.05, frames)[1], 0.148)

    def test_group_paste_finds_nearest_kept_section_and_preserves_spacing(self):
        edit = Edit(10, cuts=[(3, 7)])
        clip, other = edit.sections
        clip.keys = [(1, 0.5, 0.5, 1), (1.5, 0.7, 0.5, 1)]
        group = copy_item(edit, {(clip.uid, 1), (clip.uid, 1.5)}, 0)
        clip.keys.clear()
        target, start = key_position(edit.sections, group, 6, 0.1)
        self.assertIs(target, other)
        self.assertEqual(group.insert(target, start), [(other.uid, 7), (other.uid, 7.5)])
        self.assertEqual(len(target.keys), 2)
