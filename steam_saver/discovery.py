"""Read local Steam settings and DASH manifests without changing Steam files."""

from __future__ import annotations

import json
import math
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path


# Valve KeyValues text parser. Never evaluates config values as code.
def read_vdf(path: Path):
    try:
        raw = path.read_text(encoding='utf-8-sig', errors='replace')
    except OSError:
        return {}
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|[{}]|[^\s{}"]+', re.sub(r'(?m)^\s*//.*$', '', raw))
    i = 0

    def value(token):
        if token.startswith('"'):
            return re.sub(r'\\([\\"])', r'\1', token[1:-1])
        return token

    def block():
        nonlocal i
        data = {}
        while i < len(tokens):
            key = tokens[i]
            i += 1
            if key == '}':
                break
            if i >= len(tokens):
                break
            val = tokens[i]
            i += 1
            data[value(key)] = block() if val == '{' else value(val)
        return data

    return block()


def values_named(data, name):
    for key, val in data.items():
        if key.casefold() == name.casefold() and isinstance(val, str):
            yield val
        elif isinstance(val, dict):
            yield from values_named(val, name)


def steam_paths():
    home = Path.home()
    candidates = [
        home / '.local/share/Steam',
        home / '.steam/steam',
        home / '.steam/root',
        home / '.var/app/com.valvesoftware.Steam/.local/share/Steam',
        home / '.var/app/com.valvesoftware.Steam/data/Steam',
        home / 'snap/steam/common/.local/share/Steam',
    ]
    if os.environ.get('STEAM_PATH'):
        candidates.insert(0, Path(os.environ['STEAM_PATH']))
    if os.name == 'nt':
        for key in ('PROGRAMFILES(X86)', 'PROGRAMFILES'):
            if os.environ.get(key):
                candidates.append(Path(os.environ[key]) / 'Steam')
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
                candidates.insert(0, Path(winreg.QueryValueEx(key, 'SteamPath')[0]))
        except (ImportError, OSError):
            pass
    return list(dict.fromkeys(p.resolve() for p in candidates if p.is_dir()))


def recording_roots(steams, extra=()):
    paths = [Path(p).expanduser() for p in extra]
    for steam in steams:
        paths.append(steam / 'gamerecordings')
        for config in (steam / 'userdata').glob('*/config/localconfig.vdf'):
            paths.append(config.parent.parent / 'gamerecordings')
            for key in ('BackgroundRecordPath', 'GameRecordingPath', 'RecordingPath'):
                paths.extend(Path(p).expanduser() for p in values_named(read_vdf(config), key) if p)
    return list(dict.fromkeys(p.resolve() for p in paths if p.is_dir()))


def game_names(steams):
    names = {}
    for steam in steams:
        libraries = [steam]
        libraries.extend(
            Path(p) for p in values_named(read_vdf(steam / 'steamapps/libraryfolders.vdf'), 'path')
        )
        for library in libraries:
            for manifest in (library / 'steamapps').glob('appmanifest_*.acf'):
                state = read_vdf(manifest).get('AppState', {})
                if isinstance(state, dict) and state.get('appid') and state.get('name'):
                    names[state['appid']] = state['name']
    return names


def iso_duration(text):
    match = re.fullmatch(
        r'P(?:(\d+(?:\.\d+)?)D)?(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?)?',
        text or '',
    )
    return sum(float(v or 0) * m for v, m in zip(match.groups(), [86400, 3600, 60, 1])) if match else 0


def local_name(tag):
    return tag.rsplit('}', 1)[-1]


def child(element, name):
    return next((e for e in element if local_name(e.tag) == name), None)


def template_name(pattern, rep, number=0, tick=0):
    pattern = pattern.replace('$RepresentationID$', rep).replace('$$', '\0')
    pattern = re.sub(
        r'\$(Number|Time)(?:%0(\d+)d)?\$',
        lambda m: str(number if m[1] == 'Number' else tick).zfill(int(m[2] or 0)),
        pattern,
    )
    return pattern.replace('\0', '$')


@dataclass
class Segment:
    path: Path
    start: float
    duration: float


@dataclass
class Track:
    id: str
    kind: str
    codec: str
    init: Path
    segments: list[Segment]
    width: int = 0
    height: int = 0
    bandwidth: int = 0


@dataclass
class Recording:
    manifest: Path
    appid: str
    game: str
    date: datetime
    kind: str
    tracks: list[Track]
    duration: float
    source_offset: float
    size: int
    markers: list[tuple[float, str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    fps: float = 60

    @property
    def video(self):
        return next(t for t in self.tracks if t.kind == 'video')

    @property
    def key(self):
        return str(self.manifest)


def parse_recording(manifest: Path, names=None):
    manifest = manifest.resolve()
    root = ET.parse(manifest).getroot()
    periods = [e for e in root if local_name(e.tag) == 'Period']
    if len(periods) != 1:
        raise ValueError('Expected a single-period Steam recording')
    period = periods[0]
    total = iso_duration(root.get('mediaPresentationDuration'))
    tracks = []
    warnings = []
    for adaptation in period:
        if local_name(adaptation.tag) != 'AdaptationSet':
            continue
        for rep in adaptation:
            if local_name(rep.tag) != 'Representation':
                continue
            template = child(rep, 'SegmentTemplate')
            if template is None:
                template = child(adaptation, 'SegmentTemplate')
            if template is None:
                continue
            rep_id = rep.get('id', '0')
            kind = adaptation.get('contentType', rep.get('mimeType', '').split('/')[0])
            if kind not in ('video', 'audio'):
                continue
            scale = int(template.get('timescale', '1'))
            number = int(template.get('startNumber', '1'))
            init = manifest.parent / template_name(template.get('initialization', ''), rep_id)
            media = template.get('media', '')
            if not media or not init.is_file():
                raise ValueError(f'Missing initialization fragment for track {rep_id}')

            # Resolve only local paths inside this recording; no network manifests.
            def safe_path(name):
                path = (manifest.parent / name).resolve()
                if not path.is_relative_to(manifest.parent):
                    raise ValueError('Manifest refers outside its recording directory')
                return path

            init = safe_path(str(init.relative_to(manifest.parent)))
            timeline = child(template, 'SegmentTimeline')
            specs = []
            if timeline is not None:
                tick = 0
                entries = list(timeline)
                for idx, entry in enumerate(entries):
                    tick = int(entry.get('t', tick))
                    d = int(entry.get('d', '0'))
                    if d <= 0:
                        raise ValueError('Invalid DASH segment duration')
                    repeat = int(entry.get('r', '0'))
                    if repeat < 0:
                        limit = (
                            int(entries[idx + 1].get('t', total * scale))
                            if idx + 1 < len(entries)
                            else total * scale
                        )
                        repeat = max(0, math.ceil((limit - tick) / d) - 1)
                    if repeat > 100000:
                        raise ValueError('Manifest contains too many segments')
                    for _ in range(repeat + 1):
                        specs.append((number, tick, d / scale))
                        number += 1
                        tick += d
            else:
                d = int(template.get('duration', '0'))
                if d <= 0:
                    raise ValueError('Unsupported DASH segment template')
                # Enumerate files, rather than trusting a stale MPD duration or startNumber.
                escaped = re.escape(media.replace('$RepresentationID$', rep_id))
                escaped = re.sub(r'\\\$Number(?:%0\d+d)?\\\$', lambda _: r'(\d+)', escaped)
                matcher = re.compile('^' + escaped + '$')
                found = []
                for path in manifest.parent.iterdir():
                    m = matcher.fullmatch(path.name)
                    if m and path.is_file():
                        n = int(m[1])
                        found.append(n)
                specs = [(n, (n - 1) * d, d / scale) for n in sorted(found) if n >= number]
            segments = []
            for n, tick, duration in specs:
                path = safe_path(template_name(media, rep_id, n, tick))
                if path.is_file() and path.stat().st_size:
                    segments.append(Segment(path, tick / scale, duration))
            if not segments:
                raise ValueError(f'No surviving fragments in track {rep_id}')
            tracks.append(
                Track(
                    rep_id,
                    kind,
                    rep.get('codecs', ''),
                    init,
                    segments,
                    int(rep.get('width', 0)),
                    int(rep.get('height', 0)),
                    int(rep.get('bandwidth', 0)),
                )
            )
    video = next((t for t in tracks if t.kind == 'video'), None)
    if not video:
        raise ValueError('No playable video track')
    # All tracks use the same surviving time window. Refuse internal holes rather than silently desync.
    start = max(t.segments[0].start for t in tracks)
    end = min(t.segments[-1].start + t.segments[-1].duration for t in tracks)
    for track in tracks:
        track.segments = [s for s in track.segments if s.start >= start - 0.05 and s.start < end - 0.05]
        for a, b in zip(track.segments, track.segments[1:]):
            if b.start - (a.start + a.duration) > 0.1:
                raise ValueError('Recording has missing fragments in its middle; cannot safely join it')
        if not track.segments:
            raise ValueError('Audio and video have no overlapping footage')
    if start > 0:
        warnings.append(
            f'First {start:.1f}s no longer stored by Steam; timeline starts at surviving footage.'
        )
    match = re.search(r'(bg|fg|clip)_(\d+)_(\d{8})_(\d{6})', str(manifest.parent))
    appid = match[2] if match else 'unknown'
    # Steam stores UTC timestamps in recording folder names.
    if match:
        date = datetime.strptime(match[3] + match[4], '%Y%m%d%H%M%S').replace(tzinfo=UTC).astimezone()
    else:
        date = datetime.fromtimestamp(manifest.stat().st_mtime, tz=UTC).astimezone()
    kind = (
        'Saved clip'
        if 'clips' in manifest.parts or (match and match[1] == 'clip')
        else 'Background'
        if match and match[1] == 'bg'
        else 'Manual'
    )
    size = sum(p.stat().st_size for t in tracks for p in [t.init, *(s.path for s in t.segments)])
    record = Recording(
        manifest,
        appid,
        (names or {}).get(appid, f'Steam app {appid}'),
        date,
        kind,
        tracks,
        end - start,
        start,
        size,
        warnings=warnings,
    )
    record.markers = read_markers(record)
    return record


def read_markers(record):
    """Rescan only timeline metadata. Steam can rewrite a file while we read it."""
    markers = set()
    incomplete = False
    for parent in record.manifest.parents:
        directory = parent / 'timelines'
        if not directory.is_dir():
            continue
        # Steam often appends the UTC date directly to the app ID. Match
        # exactly eight digits to avoid taking events from a longer app ID.
        prefix = f'timeline_{record.appid}'
        for path in directory.glob(prefix + '*.json'):
            if not re.fullmatch(r'(?:_.*|[0-9]{8}_[0-9]{6})', path.stem[len(prefix) :]):
                continue
            try:
                data = json.loads(path.read_text(encoding='utf-8-sig'))
                origin = float(data['daterecorded']) - record.date.timestamp() - record.source_offset
                entries = data.get('entries', [])
                if not isinstance(entries, list):
                    raise TypeError('Timeline still being written')
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                incomplete = True
                continue
            for event in entries:
                try:
                    t = origin + float(event['time']) / 1000
                except (KeyError, TypeError, ValueError):
                    continue
                if 0 <= t <= record.duration:
                    shot = 'screenshot' in f'{event.get("type")} {event.get("icon")}'.lower()
                    kind = 'Screenshot' if shot else 'Marker'
                    label = event.get('title') or event.get('description') or kind
                    markers.add((t, kind, str(label)))
        break
    if incomplete:
        markers.update(record.markers)
    return sorted(markers)


def discover(extra=()):
    steams = steam_paths()
    roots = recording_roots(steams, extra)
    names = game_names(steams)
    recordings, errors, seen = [], [], set()
    for root in roots:
        for path in root.rglob('*.mpd'):
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                recordings.append(parse_recording(resolved, names))
            except (OSError, ValueError, ET.ParseError) as error:
                errors.append(f'{path}: {error}')
    return sorted(recordings, key=lambda r: r.date, reverse=True), steams, roots, errors
