"""One peak per 20 ms of selected source audio, shared by the timeline and silence review."""

import math
import subprocess
import sys
from array import array

from .runtime import executable, subprocess_flags, tool_environment

BINS = 50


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
