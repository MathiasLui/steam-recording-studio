"""Match a saved timeline against the surviving Steam fragments."""

import hashlib
import math

from .edit import Edit, Section


def fingerprint(recording):
    def identify(path, start):
        info = path.stat()
        fields = (path.name, start, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino)
        return hashlib.sha256(repr(fields).encode()).hexdigest()[:32]

    return [
        [
            identify(track.init, (track.kind, track.id, recording.source_offset)),
            *(identify(segment.path, segment.start) for segment in track.segments),
        ]
        for track in recording.tracks
    ]


def restore(saved, stamp, duration):
    old = saved.get('fragments', [])
    length = float(saved['duration'])
    if (
        not 0 < length <= duration
        or not old
        or len(old) != len(stamp)
        or any(len(a) < 2 or a != b[: len(a)] for a, b in zip(old, stamp))
    ):
        raise ValueError('Recording changed')
    edit = Edit.from_dict(length, saved)
    uncut = edit.pristine
    edit.duration = duration
    if uncut:
        edit.sections[0].end = duration
    elif duration - length >= 0.001:
        edit.sections.append(Section(length, duration, name='New footage'))
    state = saved['view']
    a, b = state['selection']
    if not (
        0 <= a <= b <= length
        and 0 <= state['position'] <= length
        and -1 <= state['active'] < len(saved['sections'])
        and all(isinstance(state[k], int) for k in ('active', 'track'))
        and math.isfinite(state['zoom'])
        and math.isfinite(state['offset'])
    ):
        raise ValueError('Invalid view')
    if uncut and (a, b) == (0, length):
        state = dict(state, selection=(0, duration))
    return edit, state
