"""Source-time placement for timeline copies and whole-section moves."""

from bisect import bisect_left
from copy import deepcopy
from dataclasses import dataclass

from .edit import Section


def allowed_offsets(low, high, blocked):
    """Subtract open collision intervals. Touching edges are legal, even in an exact fit."""
    cursor = low
    result = []
    for a, b in sorted(blocked):
        if b <= cursor or a >= high:
            continue
        if a >= cursor - 1e-9:
            result.append((cursor, max(cursor, a)))
        cursor = max(cursor, b)
        if cursor > high + 1e-9:
            break
    if cursor <= high + 1e-9:
        result.append((min(cursor, high), high))
    return result


def closest_offset(ranges, desired):
    candidates = (max(low, min(high, desired)) for low, high in ranges)
    return min(candidates, key=lambda x: (abs(x - desired), abs(x)), default=None)


def section_offsets(moving, stationary, duration):
    """All translations that keep the full shape of a section group intact."""
    low = -min(a for a, _ in moving)
    high = duration - max(b for _, b in moving)
    blocked = ((left - b, right - a) for a, b in moving for left, right in stationary)
    return allowed_offsets(low, high, blocked)


def shifted_bounds(moving, stationary, duration, delta):
    # Snap roundoff at shared edges so sessions never contain overlapping sections.
    edges = sorted({0, duration, *(v for bounds in stationary for v in bounds)})

    def shift(value):
        target = value + delta
        i = bisect_left(edges, target)
        for edge in edges[max(0, i - 1) : i + 1]:
            if abs(edge - target) < 1e-9:
                return edge
        return target

    return [(shift(a), shift(b)) for a, b in moving]


def section_position(spaces, length, point, *, trim=False):
    """Choose a legal start nearest the requested start. Only copies may shrink."""
    candidates = []
    for left, right in spaces:
        if not trim and right - left < length - 1e-8:
            continue
        start = max(left, min(point, right - length))
        end = min(right, start + length)
        # When copying into a short gap, prefer the gap under the pointer.
        distance = max(left - point, point - right, 0) if trim else 0
        candidates.append((distance, abs(point - start), start, end))
    if candidates:
        return min(candidates)[2:]


def adjacent_position(spaces, section):
    length = section.end - section.start
    before = None
    for left, right in spaces:
        if left == section.end:
            return left, min(right, left + length)
        if right == section.start:
            before = max(left, right - length), right
    return before


def place_section(edit, source, bounds):
    start, end = bounds
    # Trim in the original coordinates before translating the animation.
    clip = source
    if end - start < source.end - source.start - 1e-8:
        clip = source.piece(source.start, source.start + (end - start))
    copy = clip.piece(start, end, fork=True, move=True)
    index = next((i + 1 for i, s in enumerate(edit.sections) if s.uid == source.uid), len(edit.sections))
    edit.sections.insert(index, copy)
    if not edit.manual:
        edit.sections.sort(key=lambda s: s.start)
    return edit.sections.index(copy)


@dataclass(frozen=True)
class SectionGroup:
    clips: tuple[Section, ...]

    def locate(self, edit, point):
        moving = [s.bounds for s in self.clips]
        first = min(a for a, _ in moving)
        if point is None:
            point = max(b for _, b in moving)
        stationary = edit.kept()
        offsets = section_offsets(moving, stationary, edit.duration)
        delta = closest_offset(offsets, point - first)
        if delta is not None:
            return shifted_bounds(moving, stationary, edit.duration, delta)

    def insert(self, edit, bounds):
        copies = [s.piece(a, b, move=True, fork=True) for s, (a, b) in zip(self.clips, bounds)]
        sources = {s.uid for s in self.clips}
        index = max(
            (i + 1 for i, s in enumerate(edit.sections) if s.uid in sources), default=len(edit.sections)
        )
        edit.sections[index:index] = copies
        if not edit.manual:
            edit.sections.sort(key=lambda s: s.start)
        ids = {s.uid for s in copies}
        return {i for i, s in enumerate(edit.sections) if s.uid in ids}


@dataclass(frozen=True)
class KeyGroup:
    keys: tuple

    @property
    def span(self):
        return self.keys[-1][0] - self.keys[0][0]

    def times(self, start):
        return tuple(start + (t - self.keys[0][0]) for t, _, _ in self.keys)

    def insert(self, clip, start):
        times = self.times(start)
        for t, (_, frame, _) in zip(times, self.keys):
            clip.put_key(t, frame)
        # Apply the copied outgoing curves after all insertion indices are final.
        curves = dict(zip(times, (curve for _, _, curve in self.keys)))
        for i, key in enumerate(clip.keys[:-1]):
            if key[0] in curves:
                clip.curves[i] = curves[key[0]]
        return [(clip.uid, t) for t in times]


def copy_item(edit, selected, active, rows=()):
    if selected:
        keys = sorted(
            (key[0], key[1:], clip.curve(i))
            for clip in edit.sections
            for i, key in enumerate(clip.keys)
            if (clip.uid, key[0]) in selected
        )
        return KeyGroup(tuple(keys)) if keys else None
    if len(rows) > 1:
        return SectionGroup(tuple(deepcopy(edit.sections[i]) for i in sorted(rows)))
    if 0 <= active < len(edit.sections):
        return deepcopy(edit.sections[active])


def key_position(sections, group, point, frame, frames=()):
    """Find a free slot for the group, preserving its internal key timing."""

    def nearby(t):
        # Use the actual frame grid when the playback window is indexed.
        if frames and frames[0] - frame < t < frames[-1] + 1.5 * frame:
            i = min(len(frames) - 1, bisect_left(frames, t))
            if i and t - frames[i - 1] <= frames[i] - t:
                i -= 1
            prev = frames[i - 1] if i else frames[i] - frame
            following = frames[i + 1] if i + 1 < len(frames) else frames[i]
            return frames[i], following, prev
        i = round(t / frame)
        return i * frame, (i + 1) * frame, (i - 1) * frame

    best = None
    offsets = group.times(0)
    for clip in sections:
        low = clip.start
        limit = clip.end - group.span
        if limit <= low + 1e-8:
            continue
        # The nearest free position is either under the pointer, at a section
        # edge, or just outside the space occupied by another key.
        occupied = set()
        choices = {low, *nearby(low), *nearby(limit), *nearby(point)}
        for t, *_ in clip.keys:
            for offset in offsets:
                slot, after, before = nearby(t - offset)
                occupied.add(slot)
                choices.update((after, before))
        for start in choices:
            if not low <= start < limit - 1e-8 or nearby(start)[0] in occupied:
                continue
            # At equal distance prefer the later frame, even with fractional FPS.
            rank = round(abs(start - point), 9), -start
            if best is None or rank < best[0]:
                best = rank, clip, start
    if best:
        return best[1:]
