"""Local playlists, bounded lossless playback windows, and accurate FFmpeg export."""

from __future__ import annotations

import itertools
import json
import math
import os
import shutil
import stat
import subprocess
import tempfile
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path

from .discovery import Recording
from .edit import Layout, Section, eased, output_width, portrait_box, sections_duration
from .runtime import executable, subprocess_flags, tool_environment

# A whole frame below this rate can add more than 83 ms to a short clip.
# Use finer timestamps and trim the final packet for these exports.
PARTIAL_FRAME_FPS = 12


class MediaError(RuntimeError):
    pass


def ffprobe(args):
    result = subprocess.run(
        [executable('ffprobe'), '-v', 'error', *args, '-of', 'json'],
        creationflags=subprocess_flags,
        env=tool_environment(),
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise MediaError(result.stderr[-3000:])
    return json.loads(result.stdout)


def inspect_recording(recording):
    """Read only first/last fragments, not two hours of footage."""
    fps = 60.0
    for track in recording.tracks:

        def fragment_probe(segment, entries, track=track):
            # A small temporary fragment avoids concat-protocol special characters in user paths.
            with tempfile.TemporaryDirectory() as work:
                fragment = Path(work) / 'probe.mp4'
                with fragment.open('wb') as temp:
                    for path in (track.init, segment.path):
                        with path.open('rb') as source:
                            shutil.copyfileobj(source, temp)
                return ffprobe(['-show_entries', entries, str(fragment)])

        try:
            if track.kind == 'video':
                data = fragment_probe(
                    track.segments[0], 'stream=r_frame_rate,avg_frame_rate,width,height'
                )
                stream = data['streams'][0]
                track.width = track.width or stream.get('width', 0)
                track.height = track.height or stream.get('height', 0)
                rate = stream.get('avg_frame_rate', '60/1').split('/')
                fps = float(rate[0]) / float(rate[1]) if float(rate[1]) else 60
            segment = track.segments[-1]
            data = fragment_probe(segment, 'packet=pts_time,duration_time')
            packets = data.get('packets', [])
            last = max(
                float(p['pts_time']) + float(p.get('duration_time', 0))
                for p in packets
                if 'pts_time' in p
            )
            # Steam timeline uses zero-based fragment timestamps. Last chunks can be partial.
            if 0 < last - segment.start <= segment.duration + 0.2:
                segment.duration = min(segment.duration, last - segment.start)
        except (MediaError, subprocess.TimeoutExpired, ValueError, KeyError, IndexError, OSError):
            recording.warnings.append(
                f'Could not verify final fragment of {track.kind}; duration is approximate.'
            )
    recording.duration = (
        min(t.segments[-1].start + t.segments[-1].duration for t in recording.tracks)
        - recording.source_offset
    )
    recording.fps = fps if 1 <= fps <= 500 else 60
    return recording.fps


class Playlist:
    """Tiny local playlists point straight at Steam's existing fragments."""

    def __init__(self, recording: Recording, directory: Path, audio=0):
        directory.mkdir(parents=True, exist_ok=True)
        self.recording = recording
        self.path = directory / 'playback.m3u8'
        tracks = [recording.video]
        audios = [t for t in recording.tracks if t.kind == 'audio']
        if audio >= 0 and audio < len(audios):
            tracks.append(audios[audio])
        self.tracks = tracks
        for idx, track in enumerate(tracks):
            lines = [
                '#EXTM3U',
                '#EXT-X-VERSION:7',
                f'#EXT-X-TARGETDURATION:{math.ceil(max(s.duration for s in track.segments))}',
                '#EXT-X-MEDIA-SEQUENCE:0',
                '#EXT-X-PLAYLIST-TYPE:VOD',
                f'#EXT-X-MAP:URI="{track.init.as_posix()}"',
            ]
            for segment in track.segments:
                duration = min(
                    segment.duration, recording.source_offset + recording.duration - segment.start
                )
                if duration <= 0:
                    continue
                lines.extend([f'#EXTINF:{duration:.6f},', segment.path.as_posix()])
            lines.append('#EXT-X-ENDLIST')
            (directory / f'track-{idx}.m3u8').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        video = recording.video
        lines = ['#EXTM3U', '#EXT-X-VERSION:7']
        if len(tracks) > 1:
            lines.append(
                '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio",NAME="Game audio",DEFAULT=YES,AUTOSELECT=YES,URI="track-1.m3u8"'
            )
        codecs = ','.join(t.codec for t in tracks)
        variant = f'#EXT-X-STREAM-INF:BANDWIDTH={max(1000000, sum(t.bandwidth for t in tracks))},RESOLUTION={video.width}x{video.height}'
        if codecs:
            variant += f',CODECS="{codecs}"'
        if len(tracks) > 1:
            variant += ',AUDIO="audio"'
        lines.extend([variant, 'track-0.m3u8'])
        self.path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        self.has_audio = len(tracks) > 1

    def slice(self, directory, start, end):
        """Start on a fragment boundary. FFmpeg 6 can corrupt fMP4 on input-side HLS seeks."""
        record = self.recording
        tracks = []
        for track in self.tracks:
            segments = [
                s
                for s in track.segments
                if s.start + s.duration > record.source_offset + start
                and s.start < record.source_offset + end
            ]
            if not segments:
                raise MediaError('No fragments available for this position')
            tracks.append(replace(track, segments=segments))
        first = min(t.segments[0].start for t in tracks)
        last = min(t.segments[-1].start + t.segments[-1].duration for t in tracks)
        return Playlist(
            replace(record, tracks=tracks, source_offset=first, duration=last - first), directory
        )

    def range_input(self, directory, start, duration, offset=0):
        # Read a little extra at each edge, then trim decoded frames exactly.
        source = self
        if start > 9:
            source = self.slice(directory, start - 3, start + duration + 3)
        offset += start - (source.recording.source_offset - self.recording.source_offset)
        return ['-protocol_whitelist', 'file,crypto,data', '-i', source.path], offset


@dataclass(frozen=True)
class ExportSettings:
    height: int = 0  # 0 = source, never upscale
    crf: int = 20
    bitrate_mbps: float = 0  # 0 = constant quality
    preset: str = 'fast'

    brightness: int = 0
    contrast: int = 100
    gamma: int = 100

    limit_mb: float = 0
    audio_kbps: int = 192
    # (start, end, brightness, contrast, gamma) frozen at export time.
    overrides: tuple[tuple[float, float, int, int, int], ...] = ()

    sections: tuple[Section, ...] = ()
    clip: Section | None = None
    aspect: float = 0
    portrait: bool = False
    crop_aspect: float = 9 / 16
    crop: tuple = (0.5, 0.5, 1.0)

    layout: Layout = field(default_factory=Layout)
    fps: float | None = None

    def output_fps(self, source_fps):
        project = self.fps or source_fps
        return self.clip.output_fps(project) if self.clip else project

    def fps_range(self, source_fps):
        project = self.fps or source_fps
        rates = [section.output_fps(project) for section in self.sections] or [project]
        return min(rates), max(rates)

    @property
    def composition(self):
        return self.clip.layout if self.clip and self.clip.layout else self.layout

    def display_width(self, record):
        return output_width(record.video.height, self.aspect) if self.aspect else record.video.width

    @property
    def duration(self):
        return sections_duration(self.sections)

    def dimensions(self, record):
        height = record.video.height
        width = self.display_width(record)
        if not width or not height:
            return 0, 0
        h = min(self.height or height, height)
        ratio = self.crop_aspect if self.portrait else self.aspect or width / height
        if self.portrait:
            h = min(h, width / ratio)
        h = max(2, int(h + 1e-8) // 2 * 2)
        return output_width(h, ratio), h

    def framing_filter(self, record, start):
        aspect = self.composition.main_aspect(self.crop_aspect)
        width, height = self.display_width(record), record.video.height
        keys = self.clip.keys if self.clip else []
        if len(keys) < 2:
            frame = self.clip.framing(start, self.crop) if self.clip else self.crop
            x, y, w, h = portrait_box(width, height, frame, aspect)
            return f'crop={max(1, round(w))}:{max(1, round(h))}:{round(x)}:{round(y)}:exact=1'

        # perspective counts input frames from 1. Convert to source time after retiming.
        first = math.ceil(start * record.fps - 1e-5) / record.fps
        clock = f'({first:.10f}+(in-1)*{self.speed / self.output_fps(record.fps):.12f})'

        def weight(i, t, end):
            mode, lo, hi, strength = self.clip.curve(i)
            # Adjacent frame keys are a cut, including in slow motion.
            if mode == 'hold' or (end - t) * record.fps <= 1.0001:
                return f'gte({clock},{end - 1e-7:.10f})'
            p = f'clip(({clock}-{t:.10f})/{end - t:.10f},0,1)'
            if mode == 'linear':
                return p
            x = f'({lo}+{hi - lo}*{p})'

            def shape(v):
                if mode == 'in':
                    return f'pow({v},2)'
                if mode == 'out':
                    return f'({v}*(2-{v}))'
                return f'(pow({v},2)*(3-2*{v}))'

            # Mirror edit.eased before normalizing the surviving part of a cut.
            expr = shape(x)
            if strength < 1:
                expr = f'({1 - strength}*{x}+{strength}*{expr})'
            elif strength > 1:
                expr = f'({2 - strength}*{expr}+{strength - 1}*{shape(expr)})'
            a, b = eased(mode, lo, strength), eased(mode, hi, strength)
            return f'(({expr}-{a})/{b - a})' if b > a else p

        def curve(column):
            values = [(t, v[column]) for t, *v in keys]
            return str(values[0][1]) + ''.join(
                f'+({b - a:.10f})*{weight(i, t, end)}'
                for i, ((t, a), (end, b)) in enumerate(itertools.pairwise(values))
                if end > t and a != b
            )

        h = f'({min(height, width / aspect)}*({curve(2)}))'
        w = f'({h}*{aspect})'
        x = f'clip(W*({curve(0)})-{w}/2,0,W-{w})'
        y = f'clip(H*({curve(1)})-{h}/2,0,H-{h})'
        points = [x, y, f'{x}+{w}', y, x, f'{y}+{h}', f'{x}+{w}', f'{y}+{h}']
        return 'perspective=' + ':'.join(f"'{p}'" for p in points) + ':eval=frame'

    @property
    def speed(self):
        return self.clip.speed if self.clip else 1

    def audio_filter(self, trim):
        chain = [f'atrim={trim}', 'asetpts=PTS-STARTPTS', 'aresample=48000:async=1:first_pts=0']
        if self.clip and self.clip.sound == 'mute':
            chain.append('volume=0')
        elif self.clip and self.clip.sound == 'pitch':
            chain.extend([f'asetrate={round(48000 * self.speed)}', 'aresample=48000'])
        else:
            factor = self.speed
            while factor != 1:
                step = max(0.5, min(2, factor))
                chain.append(f'atempo={step}')
                factor /= step
        return ','.join([*chain, 'apad'])

    def at(self, position):
        clip = next((c for c in self.sections if c.start <= position < c.end), None)
        if clip:
            return replace(self, clip=clip, **{name.lower(): v for name, v in clip.colors.items()})
        for a, b, brightness, contrast, gamma in self.overrides:
            if a <= position < b:
                return replace(self, brightness=brightness, contrast=contrast, gamma=gamma)
        return self

    def budget(self, duration, audio, count):
        """Reserve space for MP4 headers, sample tables, AAC and rate variation."""
        if not self.limit_mb:
            return self
        if duration <= 0:
            raise MediaError('Keep a section to calculate the upload size.')
        available = (self.limit_mb * 0.975 - 0.004 * count) * 8 / duration
        sound = (192 if available >= 2 else 128 if available >= 0.6 else 64) if audio else 0
        video = available - sound / 1000 - 0.012
        if video < 0.05:
            raise MediaError('Size limit too small. Shorten the edit, remove audio or raise the limit.')
        return replace(self, bitrate_mbps=min(200, video), audio_kbps=sound)

    def estimate_mb(self, duration, audio):
        return duration * (self.bitrate_mbps + (self.audio_kbps / 1000 if audio else 0) + 0.012) / 8

    def color_filter(self):
        if (self.brightness, self.contrast, self.gamma) == (0, 100, 100):
            return ''
        # Keep this curve in sync with the viewer's 8-bit transfer table.
        expr = (
            f'255*pow(clip((val/255-0.5)*{self.contrast / 100}+0.5'
            f'+({self.brightness / 100}),0,1),{100 / self.gamma})'
        )
        return 'lutrgb=' + ':'.join(f"{c}='{expr}'" for c in 'rgb')

    def composite_filter(self, record, framing, width, height):
        layout = self.composition
        # Split once after retiming so the views always share timestamps.
        layers = layout.layers
        labels = ''.join(f'[src{i}]' for i in range(len(layers)))
        graph = [f'split={1 + len(layers)}[base]{labels}']
        main_h = height
        current = 'main'
        for i, layer in enumerate(layers):
            region, (left, top, w, h) = layer.detail(
                self.display_width(record), record.video.height, self.crop_aspect
            )
            x, y, rw, rh = map(round, region)
            ew, eh = max(2, 2 * round(w * width / 2)), max(2, 2 * round(h * height / 2))
            graph.append(
                f'[src{i}]crop={max(1, rw)}:{max(1, rh)}:{x}:{y}:exact=1,'
                f'scale={ew}:{eh}:flags=lanczos,setsar=1[detail{i}]'
            )
            if layer.stacked:
                main_h = height - eh
                order = f'[detail{i}][{current}]' if layer.above else f'[{current}][detail{i}]'
                operation = order + 'vstack=inputs=2'
            else:
                dx = min(width - ew, 2 * round(left * width / 2))
                dy = min(height - eh, 2 * round(top * height / 2))
                operation = f'[{current}][detail{i}]overlay={dx}:{dy}:shortest=1'
            current = f'view{i}'
            graph.append(operation + (f'[{current}]' if i + 1 < len(layers) else ''))
        graph.insert(1, f'[base]{framing},scale={width}:{main_h}:flags=lanczos,setsar=1[main]')
        return ';'.join(graph)

    def video_args(self, record, start, trim):
        source_height = record.video.height
        args = ['-c:v', 'libx264', '-preset', self.preset, '-pix_fmt', 'yuv420p', '-threads', '4']
        if self.bitrate_mbps:
            args.extend(
                [
                    '-b:v',
                    f'{self.bitrate_mbps:g}M',
                    '-maxrate',
                    f'{self.bitrate_mbps * 1.5:g}M',
                    '-bufsize',
                    f'{self.bitrate_mbps * 2:g}M',
                ]
            )
        else:
            args.extend(['-crf', str(self.crf)])
        height = min(self.height, source_height) if self.height and source_height else self.height
        scale = (
            f'scale=-2:{height - height % 2}:flags=lanczos'
            if height
            else 'scale=trunc(iw/2)*2:trunc(ih/2)*2'
        )
        filters = [f'trim={trim}', 'settb=AVTB', f'setpts=(PTS-STARTPTS)/{self.speed}']
        fps = self.output_fps(record.fps)
        # Sample at the start of each output interval, even for very short cuts.
        rounding = ':round=up' if fps < record.fps else ''
        filters.append(f'fps={fps:.8f}{rounding}')
        if self.aspect:
            h = int(height or source_height) // 2 * 2
            scale = f'scale={output_width(h, self.aspect)}:{h}:flags=lanczos'
            if self.portrait:
                filters.extend(
                    [f'scale={self.display_width(record)}:{source_height}:flags=lanczos', 'setsar=1']
                )
        if self.portrait:
            framing = self.framing_filter(record, start)
            w, h = self.dimensions(record)
            if self.composition.mode == 'single':
                filters.append(framing)
                scale = f'scale={w}:{h}:flags=lanczos'
            else:
                filters.append(self.composite_filter(record, framing, w, h))
                scale = ''
        filters.extend([self.color_filter(), scale, 'setsar=1'])
        if fps < PARTIAL_FRAME_FPS:
            filters.append('settb=AVTB')
        args.extend(['-vf', ','.join(filter(None, filters))])
        return args


class Runner:
    def __init__(self):
        self.cancelled = threading.Event()
        self.stage = lambda title, ratio: None
        self.part_start = 0
        self.written = 0
        self.part = ''
        self.attempt = ''

    def cancel(self):
        self.cancelled.set()

    def run(self, args, duration=0, progress=lambda value: None):
        # Animated paths can exceed the Windows command line size.
        if '-vf' in args and len(args[args.index('-vf') + 1]) > 12000:
            with tempfile.TemporaryDirectory() as work:
                graph = Path(work) / 'video.txt'
                i = args.index('-vf')
                graph.write_text(args[i + 1], encoding='utf-8')
                return self._run(
                    [*args[:i], '-filter_script:v', graph, *args[i + 2 :]], duration, progress
                )
        return self._run(args, duration, progress)

    def _run(self, args, duration, progress):
        if self.cancelled.is_set():
            raise MediaError('Cancelled')
        with tempfile.TemporaryFile() as log:
            process = subprocess.Popen(
                [
                    executable('ffmpeg'),
                    '-hide_banner',
                    '-loglevel',
                    'warning',
                    '-nostdin',
                    '-y',
                    '-progress',
                    'pipe:1',
                    '-nostats',
                    *map(str, args),
                ],
                creationflags=subprocess_flags,
                env=tool_environment(),
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
            )

            def cancel_watch():
                while process.poll() is None:
                    if self.cancelled.wait(0.2):
                        try:
                            process.terminate()
                            process.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            process.kill()
                        except ProcessLookupError:
                            pass
                        break

            watcher = threading.Thread(target=cancel_watch, daemon=True)
            watcher.start()
            try:
                for line in process.stdout:
                    if line.startswith('out_time_us=') and duration:
                        try:
                            progress(min(1, max(0, int(line.split('=')[1]) / 1e6 / duration)))
                        except ValueError:
                            pass
                code = process.wait()
            finally:
                if process.poll() is None:
                    process.kill()
                process.stdout.close()
                watcher.join(timeout=4)
            if self.cancelled.is_set():
                raise MediaError('Cancelled')
            if code:
                log.seek(0, 2)
                size = log.tell()
                log.seek(max(0, size - 5000))
                raise MediaError(
                    log.read().decode('utf-8', errors='replace') or f'FFmpeg exited with status {code}'
                )


def encode_range(runner, playlist, start, duration, target, settings, progress=lambda value: None):
    args, offset = playlist.range_input(target.parent / 'input', start, duration)
    trim = f'start={offset:.6f}:duration={duration:.6f}'
    duration /= settings.speed
    args.extend(['-filter_threads', '3', '-t', f'{duration:.6f}', '-map', '0:v:0'])
    args.extend(settings.video_args(playlist.recording, start, trim))
    low, high = settings.fps_range(playlist.recording.fps)
    fps = settings.output_fps(playlist.recording.fps)
    slow = fps < PARTIAL_FRAME_FPS
    if low != high or slow:
        # Stream-copy concatenation needs identical MP4 time bases. Avoid
        # reordering delays that differ across the two sides of a rate change.
        args.extend(['-bf', '0'])
    if slow:
        # Keep the last partial frame instead of rounding a cut to whole seconds at 1 fps.
        args.extend(['-enc_time_base:v', '1:1000000', '-fps_mode:v', 'passthrough'])

    def report(pass_number, ratio):
        title = f'Pass {pass_number} of 2' if settings.limit_mb else 'Encoding'
        # A first pass gathers statistics without producing output footage.
        runner.written = runner.part_start + (
            0 if settings.limit_mb and pass_number == 1 else duration * ratio
        )
        runner.stage(runner.attempt + runner.part + title, ratio)
        progress(
            (0.4 * ratio if pass_number == 1 else 0.4 + 0.6 * ratio) if settings.limit_mb else ratio
        )

    if settings.limit_mb:
        # Keep each pass log beside the temporary part, including on Windows.
        args.extend(['-passlogfile', str(target.with_suffix('.stats'))])
        runner.run(
            [*args, '-pass', '1', '-an', '-f', 'null', os.devnull],
            duration,
            lambda ratio: report(1, ratio),
        )
        args.extend(['-pass', '2'])
    if playlist.has_audio:
        args.extend(
            [
                '-map',
                '0:a:0',
                '-c:a',
                'aac',
                '-b:a',
                f'{settings.audio_kbps}k',
                '-af',
                settings.audio_filter(trim),
            ]
        )
    if low != high or slow:
        args.extend(['-video_track_timescale', '1000000'])
    if slow:
        # FFmpeg 6 can supply a zero packet duration here. Cap the last
        # frame using the same sample rate as the fps filter instead.
        interval = f'round(1/{fps:.8f}/TB)'
        args.extend(['-bsf:v', f"setts=duration='min({interval},round({duration:.6f}/TB)-PTS)'"])
    args.extend(['-map_metadata', '-1', '-movflags', '+faststart', target])
    runner.run(args, duration, lambda r: report(2, r))


def _encode_parts(runner, playlist, ranges, settings, temp, total, progress):
    parts = []
    done = 0
    for idx, (a, b) in enumerate(ranges):
        runner.part_start = done
        runner.part = f'{idx + 1}/{len(ranges)} · ' if len(ranges) > 1 else ''
        part = temp / f'part-{idx:05}.mp4'
        local = settings.at(a)
        length = (b - a) / local.speed
        encode_range(
            runner,
            playlist,
            a,
            b - a,
            part,
            local,
            lambda ratio, offset=done, length=length: progress(0.95 * (offset + ratio * length) / total),
        )
        parts.append((part, length))
        done += length
        runner.written = done
    if len(parts) == 1:
        return parts[0][0]

    def joining(ratio):
        runner.stage('Joining sections', ratio)
        progress(0.95 + 0.04 * ratio)

    final = temp / 'complete.mp4'
    listing = temp / 'concat.txt'
    # Anchor each cut to its requested duration instead of accumulating
    # a rounded video frame or AAC padding at each join.
    listing.write_text(
        ''.join(f"file '{p.name}'\nduration {length:.9f}\n" for p, length in parts), encoding='utf-8'
    )
    runner.run(
        [
            '-f',
            'concat',
            '-safe',
            '1',
            '-i',
            listing,
            '-map',
            '0',
            '-c',
            'copy',
            '-movflags',
            '+faststart',
            final,
        ],
        total,
        joining,
    )
    return final


def export_file_version(target):
    """Identify the file the user saw when confirming replacement."""
    try:
        info = target.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise MediaError('That name is used by a folder, link or special file. Choose a new filename.')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def publish_file(final, target, replace_version=None):
    if replace_version is not None:
        if export_file_version(target) != replace_version:
            raise MediaError('The destination changed during export. Check the file and try again.')
        # Only the validated, complete MP4 ever replaces the existing file.
        final.replace(target)
        return
    try:
        os.link(final, target)
    except FileExistsError:
        raise MediaError('The destination already exists. Choose a new filename.')
    except OSError:
        # FAT and some network shares cannot create hard links.
        with target.open('xb') as output:
            try:
                with final.open('rb') as source:
                    shutil.copyfileobj(source, output)
                output.flush()
            except BaseException:
                output.close()
                target.unlink(missing_ok=True)
                raise


def export_video(
    runner,
    playlist,
    ranges,
    target: Path,
    settings,
    progress=lambda value: None,
    *,
    replace_version=None,
):
    if not ranges:
        raise MediaError('There are no kept regions to export.')
    if export_file_version(target) != replace_version:
        raise MediaError(
            'The destination has changed or already exists. Confirm replacement or choose a new filename.'
        )
    if any(
        not math.isfinite(a)
        or not math.isfinite(b)
        or a < 0
        or b <= a
        or b > playlist.recording.duration + 0.05
        for a, b in ranges
    ):
        raise MediaError('Invalid export range')
    total = sum((b - a) / settings.at(a).speed for a, b in ranges)
    # Temp files live beside the destination so atomic publication works across filesystems.
    with tempfile.TemporaryDirectory(prefix='.steam-studio-', dir=target.parent) as temp:
        temp = Path(temp)
        settings = settings.budget(total, playlist.has_audio, len(ranges))
        limit = int(settings.limit_mb * 1_000_000)
        for attempt in range(3):
            runner.attempt = f'Retry {attempt} · ' if attempt else ''
            final = _encode_parts(runner, playlist, ranges, settings, temp, total, progress)
            size = final.stat().st_size
            if not limit or size < limit:
                break
            # Re-budget from the actual overshoot, keeping audio fixed.
            lower = settings.bitrate_mbps - (size - limit) * 8 / total / 1e6
            if attempt == 2 or lower < 0.05:
                raise MediaError('Could not fit the size limit. Try a shorter edit or a larger limit.')
            settings = replace(settings, bitrate_mbps=lower * 0.94)
            progress(0)
        runner.stage('Checking MP4', 1)
        data = ffprobe(['-show_entries', 'format=duration:stream=codec_type', str(final)])
        kinds = {s.get('codec_type') for s in data.get('streams', [])}
        if 'video' not in kinds or (playlist.has_audio and 'audio' not in kinds):
            raise MediaError('FFmpeg did not produce all expected video/audio streams')
        actual = float(data.get('format', {}).get('duration', 0))
        if abs(actual - total) > max(0.25, 0.06 * len(ranges)):
            raise MediaError(
                f'Export length validation failed: expected {total:.3f}s, got {actual:.3f}s'
            )
        if runner.cancelled.is_set():
            raise MediaError('Cancelled')
        publish_file(final, target, replace_version)
        progress(1)
    return target


def quality_sample(runner, playlist, position, settings, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    # Keep the sample on the same side of each color change as the playhead.
    lower, upper = 0, playlist.recording.duration
    for a, b, *_ in (*settings.overrides, *(s.bounds for s in settings.sections)):
        if a <= position < b:
            lower, upper = a, b
            break
        if b <= position:
            lower = max(lower, b)
        elif a > position:
            upper = min(upper, a)
    settings = settings.at(position)
    start = max(lower, min(position - settings.speed, upper - 3 * settings.speed))
    duration = min(3 * settings.speed, upper - start)
    target = directory / 'quality-sample.mp4'
    encode_range(runner, playlist, start, duration, target, settings)
    fps = settings.output_fps(playlist.recording.fps)
    offset = min(
        max(0, position - start) / settings.speed, max(0, duration / settings.speed - 1.6 / fps)
    )
    offset = math.floor(offset * fps) / fps
    source = directory / 'original.png'
    encoded = directory / 'encoded.png'
    source_args, seek = playlist.range_input(directory / 'input', start, duration)
    original = replace(settings, brightness=0, contrast=100, gamma=100, height=0)
    trim = f'start={seek:.6f}:duration={duration:.6f}'
    filters = original.video_args(playlist.recording, start, trim)[-1]
    runner.run(
        [
            *source_args,
            '-vf',
            filters,
            '-filter_threads',
            '3',
            '-ss',
            f'{offset:.6f}',
            '-map',
            '0:v:0',
            '-frames:v',
            '1',
            '-threads',
            '2',
            source,
        ]
    )
    runner.run(
        [
            '-ss',
            f'{offset:.6f}',
            '-i',
            target,
            '-frames:v',
            '1',
            '-threads',
            '2',
            encoded,
        ]
    )
    if not all(p.is_file() and p.stat().st_size for p in (source, encoded, target)):
        raise MediaError('Could not decode a frame at that position. Try a nearby frame.')
    return source, encoded, target


@dataclass
class PlaybackWindow:
    path: Path
    start: float
    end: float
    block: int
    frames: tuple[float, ...] = ()


def prepare_playback_window(playlist, position, directory, runner=None):
    """Losslessly remux a bounded window for accurate native MP4 seeking.

    Direct HLS seeking skips a GOP in several FFmpeg/Qt releases. A small MP4
    index avoids that bug without converting or duplicating the whole session.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    block = int(max(0, position) // 60)
    target = directory / f'window-{block:06}.mp4'
    record = playlist.recording
    start = max(0, block * 60 - 3)
    end = min(record.duration, (block + 1) * 60 + 3)
    with tempfile.TemporaryDirectory(prefix='prepare-', dir=directory) as temp:
        temp = Path(temp)
        local = playlist.slice(temp, start, end)
        window_record = local.recording
        start = window_record.source_offset - record.source_offset
        end = start + window_record.duration
        if not target.exists():
            partial = temp / 'window.mp4'
            args = ['-protocol_whitelist', 'file,crypto,data', '-i', local.path, '-map', '0:v:0']
            if local.has_audio:
                args.extend(['-map', '0:a:0'])
            args.extend(['-c', 'copy', '-movflags', '+faststart', partial])
            (runner or Runner()).run(args, window_record.duration)
            if not partial.stat().st_size:
                raise MediaError('Could not prepare playback window')
            partial.rename(target)
    # Stream-copy windows preserve the source's variable frame times. Index only
    # this minute, off the UI thread, so stepping can use the next real PTS.
    try:
        packets = ffprobe(['-select_streams', 'v:0', '-show_entries', 'packet=pts_time', str(target)])
        frames = sorted(start + float(p['pts_time']) for p in packets['packets'] if 'pts_time' in p)
    except (MediaError, OSError, subprocess.TimeoutExpired, KeyError, ValueError):
        frames = []
    return PlaybackWindow(target, start, end, block, tuple(frames))


def handle_frame(recording, position):
    """Decode a thumbnail from just the self-contained Steam video fragment."""
    t = position + recording.source_offset
    track = recording.video
    segment = next((s for s in track.segments if s.start + s.duration > t), track.segments[-1])
    offset = max(0, min(t - segment.start, segment.duration - 0.035))
    data = track.init.read_bytes() + segment.path.read_bytes()
    result = subprocess.run(
        [
            executable('ffmpeg'),
            '-v',
            'error',
            '-threads',
            '3',
            '-i',
            'pipe:0',
            '-ss',
            f'{offset:.6f}',
            '-an',
            '-vf',
            'scale=240:-2:flags=fast_bilinear',
            '-frames:v',
            '1',
            '-threads',
            '1',
            '-f',
            'image2pipe',
            '-vcodec',
            'mjpeg',
            'pipe:1',
        ],
        check=False,
        input=data,
        creationflags=subprocess_flags,
        env=tool_environment(),
        capture_output=True,
        timeout=6,
    )
    return result.stdout
