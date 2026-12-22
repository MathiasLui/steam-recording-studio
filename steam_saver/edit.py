"""Non-destructive range operations; times are seconds from surviving footage."""

import itertools
import math
from dataclasses import dataclass, field

CHANNELS = {'Brightness': (-75, 75, 0), 'Contrast': (0, 250, 100), 'Gamma': (25, 300, 100)}
DEFAULTS = {name: bounds[2] for name, bounds in CHANNELS.items()}


def read_colors(values):
    if not isinstance(values, dict):
        return {}
    return {
        key: max(low, min(high, values[key]))
        for key, (low, high, _) in CHANNELS.items()
        if isinstance(values.get(key), int)
    }


def merge_ranges(ranges, duration):
    result = []
    clean = sorted(
        (max(0.0, float(a)), min(duration, float(b)))
        for a, b in ranges
        if math.isfinite(a) and math.isfinite(b)
    )
    for a, b in clean:
        if b - a < 0.001:
            continue
        if result and a <= result[-1][1] + 0.001:
            result[-1] = (result[-1][0], max(b, result[-1][1]))
        else:
            result.append((a, b))
    return result


@dataclass
class Edit:
    duration: float
    start: float = 0
    end: float | None = None
    cuts: list[tuple[float, float]] = field(default_factory=list)

    adjustments: dict[str, int] = field(default_factory=DEFAULTS.copy)
    overrides: dict[tuple[float, float], dict[str, int]] = field(default_factory=dict)

    def __post_init__(self):
        self.end = self.duration if self.end is None else self.end

    def kept(self):
        cursor = self.start
        result = []
        for a, b in merge_ranges(self.cuts, self.duration):
            if b <= cursor or a >= self.end:
                continue
            if a > cursor:
                result.append((cursor, min(a, self.end)))
            cursor = max(cursor, b)
        if cursor < self.end - 0.001:
            result.append((cursor, self.end))
        return result

    def replace_kept(self, sections, moved=None):
        """Store the union as bounds plus gaps, compatible with saved edits."""
        kept = merge_ranges(sections, self.duration)
        # Splits inherit from their parent. On a merge prefer the moved section,
        # then the section contributing the most footage.
        if self.overrides:
            previous = self.kept()
            inherited = {}
            for a, b in kept:
                if moved and a <= moved[1][0] and b >= moved[1][1]:
                    parent = previous[moved[0]]
                else:

                    def overlap(section, a=a, b=b):
                        return min(b, section[1]) - max(a, section[0])

                    parent = max(previous, key=overlap)
                    if overlap(parent) <= 0:
                        continue
                if parent in self.overrides:
                    inherited[a, b] = self.overrides[parent].copy()
            self.overrides = inherited
        self.start = kept[0][0] if kept else 0
        self.end = kept[-1][1] if kept else 0
        self.cuts = [(left[1], right[0]) for left, right in itertools.pairwise(kept)]

    def colors_at(self, position):
        for (start, end), values in self.overrides.items():
            if start <= position < end:
                return self.adjustments | values
        return self.adjustments

    def to_dict(self):
        return {
            'start': self.start,
            'end': self.end,
            'cuts': self.cuts,
            'adjustments': self.adjustments,
            'overrides': [[a, b, values] for (a, b), values in self.overrides.items()],
        }

    @classmethod
    def from_dict(cls, duration, saved):
        start = max(0, min(float(saved.get('start', 0)), duration))
        end = max(start, min(float(saved.get('end', duration)), duration))
        edit = cls(duration, start, end, merge_ranges(saved.get('cuts', []), duration))
        edit.adjustments.update(read_colors(saved.get('adjustments')))
        sections = set(edit.kept())
        for a, b, values in saved.get('overrides', []):
            if (a, b) in sections and (colors := read_colors(values)):
                edit.overrides[a, b] = colors
        return edit

    def excluded(self):
        return Edit(self.duration, cuts=self.kept()).kept()

    def subtract(self, section):
        self.replace_kept(Edit(self.duration, cuts=[*self.excluded(), section]).kept())

    @property
    def output_duration(self):
        return sum(b - a for a, b in self.kept())


def timecode(seconds, milliseconds=False):
    ms = max(0, round(seconds * 1000))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    secs, ms = divmod(ms, 1000)
    base = f'{hours:02}:{minutes:02}:{secs:02}'
    return f'{base}.{ms:03}' if milliseconds else base
