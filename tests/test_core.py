import hashlib
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from datetime import UTC
from pathlib import Path
from unittest.mock import patch

from steam_saver.audio import analyze, automatic_threshold, columns, review_pauses, silence
from steam_saver.discovery import iso_duration, parse_recording, read_vdf
from steam_saver.edit import Edit, Layout, Section, merge_ranges, timecode
from steam_saver.media import (
    ExportSettings,
    MediaError,
    Playlist,
    Runner,
    export_file_version,
    export_video,
    ffprobe,
    handle_frame,
    inspect_recording,
    prepare_playback_window,
    quality_sample,
)


class PauseTests(unittest.TestCase):
    def test_split_and_shared_context(self):
        peaks = [8000] * 100 + [50] * 150 + [8000] * 60 + [50] * 160
        kept = [(0, 2.34), (2.34, 8.7)]
        pauses = list(review_pauses(peaks, -35, 0.6, 9.4, kept))
        self.assertEqual(len(pauses), 2)
        a, b = pauses
        self.assertEqual(a.preview('only'), [(2.5, 4.5)])
        self.assertEqual(a.preview('context'), [(0.5, 6.2)])
        self.assertEqual(a.preview('cut'), [(0.5, 2.5), (4.5, 6.2)])
        self.assertEqual(b.preview('only'), [(6.7, 8.2)])
        self.assertEqual(b.preview('cut'), [(5, 6.7), (8.2, 8.7)])

    def test_short_pauses_and_repeated_removal(self):
        peaks = [0] * 50 + [8000] * 50 + [0] * 150
        edit = Edit(5)
        edit.split(3.2)

        def detect():
            return list(review_pauses(peaks, -35, 0.6, 5, edit.kept()))

        (pause,) = detect()
        self.assertEqual(pause.preview('only'), [(2.5, 4.5)])
        edit.remove_ranges(pause.preview('only'))
        self.assertEqual(edit.kept(), [(0, 2.5), (4.5, 5)])
        self.assertFalse(detect())
        self.assertFalse(list(review_pauses(peaks, -35, 0.6, 5, [(2, 2.9)])))

    def test_minimum_after_intersection_and_no_reordered_join(self):
        peaks = [0] * 250
        for kept in [[(0, 0.3), (1, 3), (4.5, 5)], [(2, 3), (0, 2)]]:
            rows = list(review_pauses(peaks, -35, 0.6, 5, kept, padding=0))
            expected = [(1, 3)] if kept[0][0] == 0 else [(0, 2), (2, 3)]
            self.assertEqual([p.preview('only')[0] for p in rows], expected)
            self.assertFalse(any(p.preview('cut') for p in rows))


class EditTests(unittest.TestCase):
    def test_frame_rate_sessions(self):
        edit = Edit(10)
        self.assertTrue(edit.pristine)
        edit.fps = 59.94
        self.assertFalse(edit.pristine)
        edit.sections[0].fps = 24
        edit.split(5)
        restored = Edit.from_dict(10, edit.to_dict())
        self.assertEqual(edit, restored)
        self.assertEqual([s.fps for s in restored.export_sections((3, 6))], [24, 24])
        restored.sections[0].fps = None
        self.assertNotEqual(restored.sections[0].settings(), restored.sections[1].settings())
        self.assertEqual(restored.sections[1].output_fps(15), 15)
        for value in (0, -2, 241, float('nan'), True, '30'):
            with self.assertRaises(ValueError):
                Edit.from_dict(10, dict(edit.to_dict(), fps=value))

    def test_crop_shape_sessions(self):
        edit = Edit(10)
        edit.portrait = True
        edit.free_crop = True
        edit.crop_aspect = 1.37
        saved = json.loads(json.dumps(edit.to_dict()))
        self.assertEqual(Edit.from_dict(10, saved), edit)
        with self.assertRaises(ValueError):
            Edit.from_dict(10, dict(saved, crop_aspect=0))
        del saved['free_crop'], saved['crop_aspect']
        legacy = Edit.from_dict(10, saved)
        self.assertEqual(legacy.crop_aspect, 9 / 16)
        self.assertFalse(legacy.free_crop)

    def test_selection_export_preserves_order_settings_and_curve(self):
        edit = Edit(30, cuts=[(10, 20)])
        edit.sections.reverse()
        first, last = edit.sections
        first.speed = 2
        first.sound = 'mute'
        last.colors = {'Gamma': 135}
        last.keys = [(0, 0.1, 0.5, 1), (9, 0.9, 0.5, 0.5)]
        last.change_curve(0, 'both')
        parts = edit.export_sections((5, 26))
        self.assertEqual([s.bounds for s in parts], [(20, 26), (5, 10)])
        self.assertEqual(ExportSettings(sections=tuple(parts)).duration, 8)
        self.assertEqual(parts[0].sound, 'mute')
        self.assertEqual(parts[1].colors, last.colors)
        self.assertAlmostEqual(parts[1].framing(7, None)[0], last.framing(7, None)[0])
        self.assertFalse(edit.export_sections((10, 20)))
        self.assertEqual(edit.kept(), [(20, 30), (0, 10)])

    def test_portrait_layout_sessions(self):
        edit = Edit(10)
        legacy = edit.to_dict()
        legacy.pop('layout')
        legacy['sections'][0].pop('layout')
        self.assertEqual(edit, Edit.from_dict(10, legacy))
        edit.layout = Layout('stack', above=True)
        edit.sections[0].layout = Layout('overlay', inset=(0.2, 0.2, 0.4))
        edit.split(4)
        self.assertEqual(edit.sections[1].layout, edit.sections[0].layout)
        saved = json.loads(json.dumps(edit.to_dict()))
        self.assertEqual(Edit.from_dict(10, saved), edit)
        saved['layout']['region'] = [0.6, 0.6, 0.7, 0.7]
        with self.assertRaises(ValueError):
            Edit.from_dict(10, saved)

    def test_overlapping_cuts_and_trim_intersection(self):
        edit = Edit(100, start=10, end=90, cuts=[(0, 15), (30, 50), (45, 60), (95, 100)])
        self.assertEqual(edit.kept(), [(15, 30), (60, 90)])
        self.assertEqual(edit.output_duration, 45)

    def test_all_excluded_and_invalid_intervals(self):
        self.assertEqual(Edit(10, cuts=[(0, 10)]).kept(), [])
        self.assertEqual(merge_ranges([(-4, 2), (2, 3), (7, 4), (9, 99)], 10), [(0, 3), (9, 10)])
        self.assertEqual(timecode(3661.125, True), '01:01:01.125')

    def test_section_union_removal_and_gaps(self):
        edit = Edit(100)
        edit.sections.clear()
        edit.add(60, 90)
        edit.add(10, 20)
        self.assertEqual(edit.kept(), [(10, 20), (60, 90)])
        self.assertEqual(edit.excluded(), [(0, 10), (20, 60), (90, 100)])
        edit.subtract((18, 75))
        self.assertEqual(edit.kept(), [(10, 18), (75, 90)])
        edit.subtract((0, 100))
        self.assertEqual(edit.kept(), [])
        self.assertEqual(edit.excluded(), [(0, 100)])
        edit.add(15, 18)
        self.assertEqual(edit.kept(), [(15, 18)])

    def test_override_inheritance_split_move_merge_and_reload(self):
        edit = Edit(90)
        edit.adjustments['Gamma'] = 85
        edit.sections[0].colors = {'Brightness': 15}
        edit.subtract((20, 60))
        edit.sections[1].colors['Brightness'] = 35
        self.assertEqual(edit.colors_at(10)['Brightness'], 15)
        self.assertEqual(edit.colors_at(20)['Brightness'], 0)
        edit.sections[1] = edit.sections[1].piece(25, 40)
        self.assertEqual(edit.colors_at(30)['Brightness'], 35)
        self.assertEqual(edit.colors_at(30)['Gamma'], 85)
        self.assertEqual(Edit.from_dict(90, json.loads(json.dumps(edit.to_dict()))), edit)
        edit.merge([0, 1], 1, 0, 40)
        self.assertEqual(edit.kept(), [(0, 40)])
        self.assertEqual(edit.sections[0].colors, {'Brightness': 35})
        edit.subtract((0, 90))
        self.assertFalse(edit.sections)

    def test_order_and_adjacent_sections(self):
        edit = Edit(100, 10, 20)
        edit.sections[0].name = 'First'
        edit.add(15, 30)
        self.assertEqual(edit.kept(), [(10, 20), (20, 30)])
        edit.sections.reverse()
        edit.manual = True
        edit.add(0, 40)
        self.assertEqual(edit.kept(), [(20, 30), (10, 20), (0, 10), (30, 40)])
        self.assertEqual(edit.excluded(), [(40, 100)])
        edit.merge([0, 1], 1, 10, 30)
        self.assertEqual(edit.sections[0].name, 'First')
        self.assertEqual(Edit.from_dict(100, json.loads(json.dumps(edit.to_dict()))), edit)

    def test_legacy_split_with_only_an_end_key(self):
        edit = Edit(10)
        edit.split(5)
        for section in edit.sections:
            section.put_key(5, (0.25, 0.6, 0.7))
        restored = Edit.from_dict(10, edit.to_dict())
        left, right = restored.sections
        self.assertEqual(left.crop, (0.25, 0.6, 0.7))
        self.assertFalse(left.keys)
        self.assertEqual(right.editable_keys, [(5, 0.25, 0.6, 0.7)])

    def test_easing_strength_and_legacy_curves(self):
        for mode in ('in', 'out', 'both'):
            edit = Edit(10)
            clip = edit.sections[0]
            clip.keys = [(0, 0, 0.5, 1), (9, 1, 0.5, 1)]
            clip.change_curve(0, mode)
            original = clip.framing(2.25, None)[0]
            saved = edit.to_dict()
            saved['sections'][0]['curves'] = [[mode, 0, 1]]
            legacy = Edit.from_dict(10, saved).sections[0]
            self.assertEqual(legacy.framing(2.25, None)[0], original)
            saved['sections'][0]['curves'] = [[mode, 0, 1, 2.1]]
            with self.assertRaises(ValueError):
                Edit.from_dict(10, saved)
            clip.change_curve(0, strength=0)
            self.assertEqual(clip.framing(2.25, None)[0], 0.25)
            clip.change_curve(0, strength=0.5)
            self.assertAlmostEqual(clip.framing(2.25, None)[0], (0.25 + original) / 2)
            clip.change_curve(0, strength=1.8)
            self.assertGreater(abs(clip.framing(2.25, None)[0] - 0.25), abs(original - 0.25))
            edit.split(5)
            copy = Edit.from_dict(10, json.loads(json.dumps(edit.to_dict())))
            for t in (0, 2.25, 4.9, 5, 6, 8.5, 9):
                self.assertAlmostEqual(copy.at(t).framing(t, None)[0], clip.framing(t, None)[0])

    def test_curves_survive_split_and_reload(self):
        for mode, expected in [
            ('linear', 0.25),
            ('in', 0.0625),
            ('out', 0.4375),
            ('both', 0.15625),
            ('hold', 0),
        ]:
            edit = Edit(10)
            section = edit.sections[0]
            section.put_key(0, (0, 0.5, 1))
            section.put_key(10, (1, 0.5, 0.5))
            section.change_curve(0, mode)
            self.assertAlmostEqual(section.framing(2.5, None)[0], expected)
            edit.split(6)
            copy = Edit.from_dict(10, json.loads(json.dumps(edit.to_dict())))
            for t in (0, 2.5, 5, 6, 6.1, 7.5, 9):
                self.assertAlmostEqual(copy.at(t).framing(t, None)[0], section.framing(t, None)[0])
            copy.sections[0].remove_key(1)
            self.assertFalse(copy.sections[0].curves)

    def test_cut_motion_and_speed(self):
        edit = Edit(10)
        edit.sections[0].keys = [(0, 0.2, 0.5, 1), (10, 0.8, 0.5, 0.5)]
        edit.split(6)
        edit.sections[1].speed = 0.5
        self.assertEqual(edit.output_duration, 14)
        edit.remove_ranges([(4, 7)])
        self.assertEqual(edit.kept(), [(0, 4), (7, 10)])
        self.assertAlmostEqual(edit.sections[0].keys[-1][1], 0.44)
        self.assertAlmostEqual(edit.sections[1].keys[0][1], 0.62)
        self.assertEqual(edit.output_duration, 10)

    def test_old_edit_and_budget(self):
        edit = Edit.from_dict(
            30, {'start': 2, 'end': 25, 'cuts': [[6, 10]], 'adjustments': {'Gamma': 130}}
        )
        self.assertEqual(edit.kept(), [(2, 6), (10, 25)])
        self.assertEqual(edit.colors_at(12)['Gamma'], 130)
        settings = ExportSettings(limit_mb=20)
        normal = settings.budget(60, True, 2)
        silent = settings.budget(60, False, 2)
        self.assertLess(normal.bitrate_mbps, silent.bitrate_mbps)
        self.assertLess(normal.estimate_mb(60, True), 20)
        self.assertLess(settings.budget(120, True, 2).bitrate_mbps, normal.bitrate_mbps)
        with self.assertRaises(MediaError):
            settings.budget(7200, True, 2)

    def test_vdf_windows_paths_and_nested_folders(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / 'settings.vdf'
            p.write_text(
                '"UserLocalConfigStore" { "GameRecording" { "BackgroundRecordPath" "D:\\recordings" } }'
            )
            self.assertEqual(
                read_vdf(p)['UserLocalConfigStore']['GameRecording']['BackgroundRecordPath'],
                r'D:\recordings',
            )
        self.assertAlmostEqual(iso_duration('PT1H59M57.443S'), 7197.443)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class MediaIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='studio-tests-')
        cls.root = Path(cls.temp.name)
        cls.folder = cls.root / 'with spaces' / 'video' / 'bg_123_20261026_120000'
        cls.folder.mkdir(parents=True)
        command = [
            'ffmpeg',
            '-v',
            'error',
            '-y',
            '-f',
            'lavfi',
            '-i',
            'color=red:s=320x180:r=20:d=6,drawbox=x=0:y=0:w=iw:h=ih:color=blue:t=fill:enable=gte(t\\,3)',
            '-f',
            'lavfi',
            '-i',
            'sine=frequency=440:sample_rate=48000:duration=6',
            '-c:v',
            'libx264',
            '-preset',
            'ultrafast',
            '-g',
            '20',
            '-keyint_min',
            '20',
            '-sc_threshold',
            '0',
            '-pix_fmt',
            'yuv420p',
            '-threads',
            '2',
            '-c:a',
            'aac',
            '-f',
            'dash',
            '-seg_duration',
            '1',
            '-use_timeline',
            '0',
            '-use_template',
            '1',
            '-init_seg_name',
            'init-stream$RepresentationID$.m4s',
            '-media_seg_name',
            'chunk-stream$RepresentationID$-$Number%05d$.m4s',
            'session.mpd',
        ]
        subprocess.run(command, check=True, capture_output=True, cwd=cls.folder)
        # Simulate Steam's rolling deletion: only the last four seconds remain.
        ns = '{urn:mpeg:dash:schema:mpd:2011}'
        tree = ET.parse(cls.folder / 'session.mpd')
        tree.getroot().find(ns + 'Period').set('start', 'PT2S')
        for template in tree.getroot().iter(ns + 'SegmentTemplate'):
            template.set('startNumber', '3')
        tree.write(cls.folder / 'session.mpd')
        for path in cls.folder.glob('chunk*'):
            if int(path.stem.rsplit('-', 1)[-1]) < 3:
                path.unlink()
        cls.source_hash = cls.fingerprint()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    @classmethod
    def fingerprint(cls):
        return {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in cls.folder.iterdir()
            if p.is_file()
        }

    def recording(self):
        r = parse_recording(self.folder / 'session.mpd', {'123': 'Example Game'})
        inspect_recording(r)
        return r

    def playlist(self, r, name):
        return Playlist(r, self.root / name)

    def pixel(self, path, time, filters='scale=1:1'):
        result = subprocess.run(
            [
                'ffmpeg',
                '-v',
                'error',
                '-ss',
                str(time),
                '-i',
                str(path),
                '-frames:v',
                '1',
                '-vf',
                filters,
                '-pix_fmt',
                'rgb24',
                '-f',
                'rawvideo',
                '-',
            ],
            capture_output=True,
            check=True,
        )
        return tuple(result.stdout[:3])

    def test_discovery_surviving_window(self):
        r = self.recording()
        self.assertEqual(r.game, 'Example Game')
        self.assertEqual(r.source_offset, 2)
        self.assertAlmostEqual(r.duration, 4, delta=0.06)
        self.assertTrue(r.warnings)

    def test_named_screenshot_and_marker(self):
        timeline = self.folder.parent.parent / 'timelines'
        timeline.mkdir(exist_ok=True)
        from datetime import datetime

        epoch = datetime(2026, 10, 26, 12, tzinfo=UTC).timestamp()
        (timeline / 'timeline_123_test.json').write_text(
            json.dumps(
                {
                    'daterecorded': epoch,
                    'entries': [
                        {'type': 'usermarker', 'time': 4000, 'title': 'Win'},
                        {'type': 'screenshot', 'time': 3000, 'title': 'Still'},
                    ],
                }
            )
        )
        self.assertEqual(self.recording().markers, [(1, 'Screenshot', 'Still'), (2, 'Marker', 'Win')])

    def test_steam_timeline_with_date_attached_to_appid(self):
        r = self.recording()
        folder = self.folder.parent.parent / 'timelines'
        folder.mkdir(exist_ok=True)
        for appid in ('123', '1234'):
            path = folder / f'timeline_{appid}20261026_120000.json'
            self.addCleanup(path.unlink, missing_ok=True)
            data = {
                'daterecorded': r.date.timestamp() - 19,
                'entries': [
                    {'type': 'usermarker', 'time': 21800, 'title': appid},
                    {'type': 'screenshot', 'time': 22200, 'title': 'shot' + appid},
                ],
            }
            path.write_text(json.dumps(data))
        hits = self.recording().markers
        self.assertIn((0.8, 'Marker', '123'), [(round(t, 1), k, n) for t, k, n in hits])
        self.assertIn('shot123', [m[2] for m in hits])
        self.assertFalse(any(m[2].endswith('1234') for m in hits))

    def test_markers_during_a_live_timeline_write(self):
        from steam_saver.discovery import read_markers

        r = self.recording()
        folder = self.folder.parent.parent / 'timelines'
        folder.mkdir(exist_ok=True)
        path = folder / 'timeline_123_live.json'
        self.addCleanup(path.unlink, missing_ok=True)
        data = {
            'daterecorded': r.date.timestamp(),
            'entries': [None, {'time': 'bad'}, {'time': 2500}, {'time': 2500}],
        }
        path.write_text(json.dumps(data))
        r.markers = read_markers(r)
        self.assertIn((0.5, 'Marker', 'Marker'), r.markers)
        path.write_text('{')
        self.assertEqual(read_markers(r), r.markers)
        data['entries'].append({'time': 3500, 'type': 'screenshot'})
        path.write_text(json.dumps(data))
        self.assertIn((1.5, 'Screenshot', 'Screenshot'), read_markers(r))

    def test_precise_multicut_export_has_expected_frames_and_audio(self):
        r = self.recording()
        p = self.playlist(r, 'export-playlist')
        out = self.root / 'joined.mp4'
        export_video(
            Runner(), p, [(0.25, 0.75), (1.25, 2.25)], out, ExportSettings(height=90, preset='ultrafast')
        )
        data = ffprobe(
            [
                '-show_entries',
                'format=duration:stream=codec_type,width,height,start_time,duration',
                str(out),
            ]
        )
        self.assertAlmostEqual(float(data['format']['duration']), 1.5, delta=0.08)
        self.assertEqual({s['codec_type'] for s in data['streams']}, {'video', 'audio'})
        self.assertEqual(next(s for s in data['streams'] if s['codec_type'] == 'video')['height'], 90)
        red = self.pixel(out, 0.1)
        blue = self.pixel(out, 0.8)
        self.assertGreater(red[0], red[2] + 150)
        self.assertGreater(blue[2], blue[0] + 150)
        self.assertEqual(self.fingerprint(), self.source_hash)
        with self.assertRaises(MediaError):
            export_video(Runner(), p, [(0, 1)], out, ExportSettings())

    def test_no_audio_export_and_quality_preview(self):
        r = self.recording()
        p = Playlist(r, self.root / 'silent-playlist', audio=-1)
        out = self.root / 'silent.mp4'
        export_video(Runner(), p, [(0, 0.6)], out, ExportSettings(height=90, preset='ultrafast'))
        data = ffprobe(['-show_entries', 'stream=codec_type', str(out)])
        self.assertEqual([s['codec_type'] for s in data['streams']], ['video'])
        source, encoded, sample = quality_sample(
            Runner(), p, 1.4, ExportSettings(height=90, preset='ultrafast'), self.root / 'sample'
        )
        self.assertTrue(all(path.stat().st_size > 0 for path in (source, encoded, sample)))

    def test_playback_window_is_lossless_and_seekable(self):
        r = self.recording()
        p = self.playlist(r, 'playback')
        window = prepare_playback_window(p, 1.4, self.root / 'windows')
        data = ffprobe(
            ['-show_entries', 'format=duration:stream=codec_type,width,height', str(window.path)]
        )
        self.assertEqual(next(s for s in data['streams'] if s['codec_type'] == 'video')['height'], 180)
        self.assertAlmostEqual(float(data['format']['duration']), 4, delta=0.1)
        self.assertGreater(len(window.frames), 70)
        self.assertEqual(window.frames, tuple(sorted(window.frames)))
        self.assertGreater(self.pixel(window.path, 0.2)[0], 200)
        self.assertGreater(self.pixel(window.path, 1.4)[2], 200)

    def test_confirmed_export_protects_the_previous_file(self):
        playlist = self.playlist(self.recording(), 'replacement')
        out = self.root / 'replace.mp4'
        out.write_bytes(b'old export')
        version = export_file_version(out)
        runner = Runner()
        settings = ExportSettings(height=90, preset='ultrafast')

        def render():
            export_video(runner, playlist, [(0, 0.6)], out, settings, replace_version=version)

        runner.stage = lambda title, ratio: runner.cancel() if title == 'Checking MP4' else None
        with self.assertRaisesRegex(MediaError, 'Cancelled'):
            render()
        self.assertEqual(out.read_bytes(), b'old export')
        runner = Runner()
        with (
            patch('steam_saver.media.ffprobe', return_value={'streams': []}),
            self.assertRaisesRegex(MediaError, 'expected video'),
        ):
            render()
        self.assertEqual(out.read_bytes(), b'old export')
        runner.stage = lambda title, ratio: (
            out.write_bytes(b'newer file') if title == 'Checking MP4' else None
        )
        with self.assertRaisesRegex(MediaError, 'changed during export'):
            render()
        self.assertEqual(out.read_bytes(), b'newer file')
        self.assertFalse(list(self.root.glob('.steam-studio-*')))

    def test_cancelled_export_publishes_nothing(self):
        r = self.recording()
        p = self.playlist(r, 'cancel')
        runner = Runner()
        runner.cancel()
        out = self.root / 'cancelled.mp4'
        with self.assertRaisesRegex(MediaError, 'Cancelled'):
            export_video(runner, p, [(0, 1)], out, ExportSettings())
        self.assertFalse(out.exists())
        self.assertFalse(list(self.root.glob('.steam-studio-*')))

    def test_adaptive_silence(self):
        for gain in [1, 10, 100]:
            peaks = [gain] * 50 + [gain * 200] * 50 + [30000] * 500
            threshold = automatic_threshold(peaks, [(0, 2)])
            self.assertEqual(list(silence(peaks, threshold, 0.6, 2)), [(0, 1)])
            self.assertEqual(
                list(
                    silence([gain * 200] * 50, automatic_threshold([gain * 200] * 50, [(0, 1)]), 0.6, 1)
                ),
                [],
            )

    def test_detect_pauses_in_decoded_audio(self):
        folder = self.root / 'quiet'
        folder.mkdir(exist_ok=True)
        subprocess.run(
            [
                'ffmpeg',
                '-v',
                'error',
                '-y',
                '-f',
                'lavfi',
                '-i',
                'color=s=160x90:r=20:d=6',
                '-f',
                'lavfi',
                '-i',
                "aevalsrc='sin(2*PI*440*t)*if(between(t,1,3)+gte(t,4),0.0001,0.3)':s=48000:d=6",
                '-c:v',
                'libx264',
                '-preset',
                'ultrafast',
                '-g',
                '20',
                '-c:a',
                'aac',
                '-f',
                'dash',
                '-seg_duration',
                '1',
                '-use_timeline',
                '0',
                'session.mpd',
            ],
            cwd=folder,
            check=True,
        )
        recording = parse_recording(folder / 'session.mpd')
        inspect_recording(recording)
        playlist = self.playlist(recording, 'pauses')
        peaks = analyze(playlist, threading.Event())
        kept = [(0, 1.25), (1.25, 5.5)]
        pauses = list(
            review_pauses(peaks, automatic_threshold(peaks, kept), 0.6, recording.duration, kept)
        )
        self.assertEqual(len(pauses), 2)
        for p, (start, end) in zip(pauses, [(1.5, 2.5), (4.5, 5)]):
            # Allow for AAC priming and the 20 ms peak bins.
            self.assertAlmostEqual(p.start, start, delta=0.06)
            self.assertAlmostEqual(p.end, end, delta=0.06)
        self.assertAlmostEqual(pauses[0].right, pauses[1].start - 0.5)
        self.assertAlmostEqual(pauses[1].left, pauses[0].end + 0.5)

    def test_audio_analysis(self):
        source = self.playlist(self.recording(), 'analysis')
        peaks = analyze(source, threading.Event())
        self.assertAlmostEqual(len(peaks), 200, delta=4)
        self.assertGreater(max(peaks), 1000)
        self.assertEqual(list(silence(peaks, -40, 0.5, 4)), [])
        peaks = [0] * 30 + [5000] * 20 + [1] * 50
        self.assertEqual(list(silence(peaks, -40, 0.6, 2)), [(0, 0.6), (1, 2)])
        self.assertEqual(len(list(columns(peaks, 0.25, 1, 400))), 400)

    def test_adjacent_keys_jump_without_an_intermediate_frame(self):
        record = self.recording()
        section = Section(0, 1, speed=0.5, keys=[(0, 0.2, 0.5, 1), (0.05, 0.8, 0.5, 1)])
        settings = ExportSettings(clip=section, portrait=True)
        target = self.root / 'jump.mp4'
        Runner().run(
            [
                '-f',
                'lavfi',
                '-i',
                'color=red:s=320x180:r=20:d=1,drawbox=x=160:y=0:w=160:h=180:color=blue:t=fill',
                *settings.video_args(record, 0, 'start=0:duration=1'),
                target,
            ]
        )
        self.assertGreater(self.pixel(target, 0.05)[0], 220)
        self.assertGreater(self.pixel(target, 0.10)[2], 220)

    def test_stretched_export_and_sample(self):
        source = self.playlist(self.recording(), 'stretched')
        settings = ExportSettings(aspect=4 / 3, height=90)
        original, encoded, sample = quality_sample(
            Runner(), source, 0.5, settings, self.root / 'stretch'
        )
        for path, expected in [(original, (240, 180)), (encoded, (120, 90)), (sample, (120, 90))]:
            video = ffprobe(
                ['-show_entries', 'stream=width,height', '-select_streams', 'v:0', str(path)]
            )['streams'][0]
            self.assertEqual((video['width'], video['height']), expected)

    def test_layout_pixels(self):
        record = self.recording()
        for mode, above in [('stack', False), ('stack', True), ('overlay', False), ('combined', False)]:
            layout = Layout(
                mode,
                region=(0.7, 0.2, 0.25, 0.4),
                inset=(0.25, 0.7, 0.5),
                above=above,
                second=(0.05, 0.2, 0.25, 0.4),
            )
            settings = ExportSettings(portrait=True, crop=(0.1, 0.5, 1), layout=layout)
            target = self.root / f'{mode}-{above}.mp4'
            Runner().run(
                [
                    '-f',
                    'lavfi',
                    '-i',
                    'color=red:s=320x180:r=20:d=1,drawbox=x=160:y=0:w=160:h=180:color=blue:t=fill',
                    *settings.video_args(record, 0, 'start=0:duration=1'),
                    target,
                ]
            )
            if mode == 'combined':
                # Main shot (red), panel (blue) and independent red inset on top.
                for x, y, channel in [(50, 20, 0), (4, 150, 2), (50, 150, 0)]:
                    self.assertGreater(self.pixel(target, 0.2, f'crop=4:4:{x}:{y}')[channel], 210)
                continue
            for y, channel in [(20, 2 if above else 0), (150, 0 if above else 2)]:
                self.assertGreater(self.pixel(target, 0.2, f'crop=4:4:50:{y}')[channel], 210)
            if mode == 'overlay':
                self.assertGreater(self.pixel(target, 0.2, 'crop=4:4:4:150')[0], 210)

    def test_selected_crops_with_stretch(self):
        source = self.playlist(self.recording(), 'selected-crops')
        edit = Edit(3, cuts=[(1, 1.5)])
        edit.sections[0].speed = 0.5
        edit.sections[1].layout = Layout('combined')
        parts = tuple(edit.export_sections((0.5, 2.5)))
        for ratio, expected in [(1, (180, 180)), (1.5, (240, 160)), (0.8, (144, 180))]:
            settings = ExportSettings(sections=parts, portrait=True, crop_aspect=ratio, aspect=4 / 3)
            target = self.root / f'crop-{ratio}.mp4'
            export_video(Runner(), source, [s.bounds for s in parts], target, settings)
            info = ffprobe(['-show_entries', 'stream=width,height:format=duration', str(target)])
            video = info['streams'][0]
            self.assertEqual((video['width'], video['height']), expected)
            self.assertAlmostEqual(float(info['format']['duration']), 2, delta=0.15)

    def test_portrait_path_and_sample(self):
        source = self.playlist(self.recording(), 'portrait')
        parts = (
            Section(0.1, 1.2, crop=(0.8, 0.4, 0.7)),
            Section(
                1.2, 2.4, speed=0.5, keys=[(1.2, 0.3, 0.5, 1), (2, 0.8, 0.35, 0.5), (2.4, 0.5, 0.5, 1)]
            ),
        )
        parts[1].change_curve(0, 'both', 1.75)
        parts[1].change_curve(1, 'out', 0.65)
        parts[0].layout = Layout('overlay')
        settings = ExportSettings(sections=parts, portrait=True, layout=Layout('combined'), aspect=4 / 3)
        out = self.root / 'vertical.mp4'
        export_video(Runner(), source, [s.bounds for s in parts], out, settings)
        original, encoded, sample = quality_sample(
            Runner(), source, 1.6, settings, self.root / 'vertical-sample'
        )
        for path in out, original, encoded, sample:
            video = ffprobe(['-show_entries', 'stream=width,height', str(path)])['streams'][0]
            self.assertEqual((video['width'], video['height']), (102, 180))

    def test_custom_fractional_rate(self):
        source = self.playlist(self.recording(), 'fractional')
        out = self.root / 'fractional.mp4'
        export_video(Runner(), source, [(0, 2)], out, ExportSettings(fps=29.97))
        stream = ffprobe(['-show_entries', 'stream=avg_frame_rate,nb_frames', str(out)])['streams'][0]
        self.assertEqual(stream['avg_frame_rate'], '2997/100')
        self.assertEqual(int(stream['nb_frames']), 60)

    def test_partial_frame_at_low_rate(self):
        source = self.playlist(self.recording(), 'low-fps')
        out = self.root / 'one-fps.mp4'
        export_video(Runner(), source, [(0, 0.2), (1, 2.3)], out, ExportSettings(fps=1))
        info = ffprobe(['-show_entries', 'stream=duration,nb_frames', str(out)])
        self.assertEqual(int(info['streams'][0]['nb_frames']), 3)
        for stream in info['streams']:
            self.assertAlmostEqual(float(stream['duration']), 1.5, delta=0.05)

    def test_fractional_rate_ends_on_cut(self):
        source = self.playlist(self.recording(), 'fractional-cut')
        out = self.root / 'fractional-cut.mp4'
        export_video(Runner(), source, [(1, 1.55)], out, ExportSettings(fps=2.5))
        info = ffprobe(['-select_streams', 'v', '-show_entries', 'packet=duration_time', str(out)])
        durations = [float(p['duration_time']) for p in info['packets']]
        self.assertEqual(len(durations), 2)
        self.assertAlmostEqual(durations[0], 0.4, places=5)
        self.assertAlmostEqual(durations[1], 0.15, places=5)

    def test_mixed_fps_and_sample(self):
        source = self.playlist(self.recording(), 'mixed-fps')
        parts = (Section(0, 1), Section(1, 1.5, speed=0.5, fps=10), Section(2, 3))
        settings = ExportSettings(sections=parts, fps=30, limit_mb=0.5)
        self.assertEqual(settings.fps_range(20), (10, 30))
        out = self.root / 'mixed-fps.mp4'
        export_video(Runner(), source, [s.bounds for s in parts], out, settings)
        info = ffprobe(['-show_entries', 'stream=duration', str(out)])
        for stream in info['streams']:
            self.assertAlmostEqual(float(stream['duration']), 3, delta=0.07)
        packets = ffprobe(['-select_streams', 'v', '-show_entries', 'packet=pts_time', str(out)])
        pts = [float(p['pts_time']) for p in packets['packets']]
        self.assertEqual(len(pts), 70)
        for index, fps in [(2, 30), (31, 10), (44, 30)]:
            self.assertAlmostEqual(pts[index + 1] - pts[index], 1 / fps, places=5)
        _, _, sample = quality_sample(
            Runner(), source, 1.1, settings.budget(3, True, 3), self.root / 'fps-sample'
        )
        stream = ffprobe(['-show_entries', 'stream=avg_frame_rate', str(sample)])['streams'][0]
        self.assertEqual(stream['avg_frame_rate'], '10/1')

    def test_retimed_sections(self):
        source = self.playlist(self.recording(), 'retime')
        parts = (
            Section(1.35, 2.35, speed=0.5),
            Section(0.2, 0.8, speed=2, sound='pitch'),
            Section(2.4, 3.4, sound='mute'),
        )
        out = self.root / 'retimed.mp4'
        runner = Runner()
        stages = []
        runner.stage = lambda title, value: stages.append(title)
        export_video(
            runner, source, [s.bounds for s in parts], out, ExportSettings(sections=parts, limit_mb=0.5)
        )
        self.assertIn('3/3 · Pass 2 of 2', stages)
        data = ffprobe(['-show_entries', 'stream=duration', str(out)])
        for stream in data['streams']:
            self.assertAlmostEqual(float(stream['duration']), 3.3, delta=0.12)
        self.assertGreater(self.pixel(out, 0.2)[2], 200)
        self.assertGreater(self.pixel(out, 2.18)[0], 200)

    def test_size_cap_colors_and_preview(self):
        playlist = self.playlist(self.recording(), 'limit-playlist')
        out = self.root / 'limited.mp4'
        settings = ExportSettings(limit_mb=0.12, overrides=((1.25, 2.25, 50, 100, 100),))
        export_video(Runner(), playlist, [(0.25, 0.75), (1.25, 2.25)], out, settings)
        self.assertLess(out.stat().st_size, 120000)
        self.assertLess(self.pixel(out, 0.1)[1], 15)
        self.assertGreater(self.pixel(out, 0.8)[1], 100)
        source, encoded, _ = quality_sample(
            Runner(), playlist, 1.5, settings.budget(1.5, True, 2), self.root / 'limit-preview'
        )
        self.assertLess(self.pixel(source, 0)[1], 15)
        self.assertGreater(self.pixel(encoded, 0)[1], 100)
        self.assertEqual(self.fingerprint(), self.source_hash)

    def test_oversized_attempts_are_never_published(self):
        playlist = self.playlist(self.recording(), 'oversize')
        out = self.root / 'oversize.mp4'
        rates = []

        def too_large(runner, playlist, ranges, settings, temp, total, progress):
            rates.append(settings.bitrate_mbps)
            file = temp / 'large.mp4'
            file.write_bytes(bytes(100000))
            return file

        with (
            patch('steam_saver.media._encode_parts', side_effect=too_large),
            self.assertRaisesRegex(MediaError, 'size limit'),
        ):
            export_video(Runner(), playlist, [(0, 1)], out, ExportSettings(limit_mb=0.1))
        self.assertFalse(out.exists())
        self.assertEqual(len(rates), 3)
        self.assertGreater(rates[0], rates[1])
        self.assertGreater(rates[1], rates[2])

    def test_destination_without_hard_links(self):
        from steam_saver.media import publish_file

        original = self.root / 'original.mp4'
        output = self.root / 'fallback.mp4'
        original.write_bytes(b'copy')
        with patch('steam_saver.media.os.link', side_effect=OSError):
            publish_file(original, output)
            original.write_bytes(b'changed')
            with self.assertRaises(FileExistsError):
                publish_file(original, output)
        self.assertEqual(output.read_bytes(), b'copy')

    def test_missing_middle_fragment_is_reported(self):
        folder = self.root / 'broken'
        shutil.copytree(self.folder, folder)
        (folder / 'chunk-stream0-00004.m4s').unlink()
        with self.assertRaisesRegex(ValueError, 'missing fragments'):
            parse_recording(folder / 'session.mpd')

    def test_adjusted_low_bitrate_comparison_and_thumbnail(self):
        r = self.recording()
        p = self.playlist(r, 'adjusted')
        options = ExportSettings(height=144, bitrate_mbps=0.15, brightness=25, contrast=90, gamma=125)
        original, encoded, video = quality_sample(
            Runner(), p, 1.6, options, self.root / 'adjusted-sample'
        )
        self.assertGreater(self.pixel(encoded, 0)[1], self.pixel(original, 0)[1] + 30)
        self.assertTrue(handle_frame(r, 1.6).startswith(b'\xff\xd8'))
        self.assertTrue(video.is_file())
        self.assertEqual(self.fingerprint(), self.source_hash)


if __name__ == '__main__':
    unittest.main()
