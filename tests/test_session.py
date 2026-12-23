import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from steam_saver.discovery import Segment, Track
from steam_saver.edit import Edit
from steam_saver.session import fingerprint, restore


class SessionTest(unittest.TestCase):
    def test_full_recording_stays_uncut_when_steam_appends(self):
        view = {'selection': (0, 10), 'position': 3, 'active': 0, 'track': 0, 'zoom': 1, 'offset': 0}
        edit = Edit(10)
        saved = dict(edit.to_dict(), fragments=[['init', 'a']], view=view)
        restored, state = restore(saved, [['init', 'a', 'b']], 15)
        self.assertTrue(restored.pristine)
        self.assertEqual(restored.kept(), [(0, 15)])
        self.assertEqual(state['selection'], (0, 15))
        restored.sections[0].name = 'Highlight'
        self.assertFalse(restored.pristine)
        edit.portrait = True
        self.assertFalse(edit.pristine)

    def test_fragment_prefix(self):
        with TemporaryDirectory() as root:
            init, first, last = (Path(root) / f for f in ('init', 'first', 'last'))
            for path in (init, first, last):
                path.write_bytes(b'abc')
            track = Track('1', 'video', 'avc', init, [Segment(first, 0, 10)])
            source = SimpleNamespace(tracks=[track], source_offset=0)
            view = {'selection': (2, 4), 'position': 3, 'active': 0, 'track': -1, 'zoom': 2, 'offset': 1}
            saved = Edit(10, 2, 4).to_dict()
            saved.update(fragments=fingerprint(source), view=view)
            self.assertEqual(restore(saved, fingerprint(source), 10)[1], view)
            self.assertRaises(ValueError, restore, saved, fingerprint(source), 9)
            track.segments.append(Segment(last, 10, 5))
            self.assertEqual(restore(saved, fingerprint(source), 15)[0].kept(), [(2, 4), (10, 15)])
            last.replace(first)
            track.segments.pop()
            self.assertRaises(ValueError, restore, saved, fingerprint(source), 10)
            first.unlink()
            self.assertRaises(FileNotFoundError, fingerprint, source)
