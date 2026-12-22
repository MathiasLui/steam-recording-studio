"""One peak per 20 ms of selected source audio, shared by the timeline and silence review."""

import math
import subprocess
import sys
from array import array
from dataclasses import dataclass

from .runtime import executable, subprocess_flags, tool_environment

BINS = 50
DEFAULT_PADDING = 0.5


def analyze(playlist, cancel):
    track = playlist.tracks[1]
    delay = track.segments[0].start - playlist.recording.source_offset
    peaks = array('H', [0]) * max(0, round(delay * BINS))
    args = [
        executable('ffmpeg'),
        '-nostdin',
        '-v',
        'error',
        '-xerror',
        '-protocol_whitelist',
        'file,crypto,data',
        '-i',
        str(playlist.path.parent / 'track-1.m3u8'),
        '-vn',
        '-ss',
        str(max(0, -delay)),
        '-ac',
        '1',
        '-ar',
        '8000',
        '-f',
        's16le',
        'pipe:1',
    ]
    with subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess_flags,
        env=tool_environment(),
    ) as process:
        try:
            while not cancel.is_set():
                raw = process.stdout.read(2 * 8000 // BINS)
                if not raw:
                    if process.wait():
                        raise ValueError('Could not decode this audio track')
                    return peaks
                samples = array('h', raw)
                if sys.byteorder != 'little':
                    samples.byteswap()
                peaks.append(max(max(samples), -min(samples)))
        finally:
            if process.poll() is None:
                process.kill()
    return None


def silence(peaks, db, minimum, duration):
    limit = 32768 * 10 ** (db / 20)
    start = None
    for i in range(len(peaks) + 1):
        if i < len(peaks) and peaks[i] <= limit:
            if start is None:
                start = i
        elif start is not None:
            end = min(duration, i / BINS)
            if end - start / BINS >= minimum - 1e-8:
                yield start / BINS, end
            start = None


@dataclass(frozen=True)
class Pause:
    start: float
    end: float
    left: float
    right: float

    def preview(self, mode):
        if mode == 'only':
            return [(self.start, self.end)]
        if mode == 'context':
            return [(self.left, self.right)]
        if mode == 'cut':
            return [
                (a, b) for a, b in ((self.left, self.start), (self.end, self.right)) if b - a >= 0.05
            ]
        raise ValueError('Unknown preview mode')


def review_pauses(peaks, db, minimum, duration, kept, padding=DEFAULT_PADDING):
    """Treat a split as continuous only if the two parts still play back to back."""
    runs = []
    for a, b in kept:
        if runs and abs(a - runs[-1][1]) < 1e-8:
            runs[-1] = runs[-1][0], b
        else:
            runs.append((a, b))
    runs.sort()
    candidates = []
    index = 0
    for a, b in silence(peaks, db, minimum, duration):
        while index < len(runs) and runs[index][1] <= a:
            index += 1
        j = index
        while j < len(runs) and runs[j][0] < b:
            left, right = runs[j]
            start, end = max(a, left), min(b, right)
            # Require at least one full analysis bin to remove after padding.
            if end - start >= max(minimum, 2 * padding + 1 / BINS) - 1e-8:
                candidates.append((start, end, left, right))
            j += 1

    # Limit the lead-in and tail to the sound between consecutive pauses.
    for i, (start, end, left, right) in enumerate(candidates):
        if i:
            left = max(left, candidates[i - 1][1])
        if i + 1 < len(candidates):
            right = min(right, candidates[i + 1][0])
        yield Pause(start + padding, end - padding, max(left, start - 1.5), min(right, end + 1.5))


def columns(peaks, offset, span, width):
    step = span * BINS / width
    for x in range(width):
        a = int(offset * BINS + x * step)
        b = max(a + 1, int(offset * BINS + (x + 1) * step))
        yield max(0.5, 11 * math.sqrt(max(peaks[a:b], default=0) / 32768))


def automatic_threshold(peaks, kept):
    # Compare quiet and typical loud bins in the selected material. A steady track
    # should never be classified as silent simply because its overall gain is low.
    levels = sorted(value for a, b in kept for value in peaks[int(a * BINS) : math.ceil(b * BINS)])
    if not levels or not levels[-1]:
        return -70

    def percentile(p):
        return 20 * math.log10(max(1, levels[int((len(levels) - 1) * p)]) / 32768)

    quiet = percentile(0.1)
    loud = max(percentile(0.90), percentile(0.99) - 10)
    gap = max(12, min(32, (loud - quiet) * 0.55))
    return max(-85, min(-15, round(loud - gap, 1)))
