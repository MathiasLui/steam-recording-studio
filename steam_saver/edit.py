"""Non-destructive range operations; times are seconds from surviving footage."""

import itertools
import math
from copy import deepcopy
from dataclasses import asdict, dataclass, field, replace
from uuid import uuid4

CHANNELS = {'Brightness': (-75, 75, 0), 'Contrast': (0, 250, 100), 'Gamma': (25, 300, 100)}
ASPECTS = {
    '16:9': 16 / 9,
    '4:3': 4 / 3,
    '16:10': 16 / 10,
    '5:4': 5 / 4,
    '21:9': 21 / 9,
    '32:9': 32 / 9,
    '1:1': 1.0,
}


CROP_ASPECTS = {'9:16': 9 / 16, '4:5': 4 / 5, '2:3': 2 / 3, '3:4': 3 / 4, **ASPECTS}


def crop_ratio(value):
    ratio = float(value)
    if not 0.1 <= ratio <= 10:
        raise ValueError('Invalid crop aspect ratio')
    return ratio


def frame_rate(value):
    """None inherits the source or project rate."""
    if value is None:
        return None
    if type(value) not in (int, float) or not 1 <= value <= 240:
        raise ValueError('Enter an FPS value from 1 to 240.')
    return float(value)


def sections_duration(sections):
    return sum((s.end - s.start) / s.speed for s in sections)


def output_width(height, aspect):
    return max(2, 2 * round(height * aspect / 2))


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


def gaps(ranges, start, end):
    cursor = start
    for a, b in sorted(ranges):
        if b <= cursor:
            continue
        if a >= end:
            break
        if a - cursor >= 0.001:
            yield cursor, a
        cursor = max(cursor, b)
    if end - cursor >= 0.001:
        yield cursor, end


EASING = {
    'linear': 'Linear',
    'in': 'Ease in',
    'out': 'Ease out',
    'both': 'Ease in/out',
    'hold': 'Hold then jump',
}
LINEAR = ('linear', 0.0, 1.0, 1.0)
ADJUSTABLE = {'in', 'out', 'both'}


def _shape(mode, x):
    if mode == 'in':
        return x * x
    if mode == 'out':
        return x * (2 - x)
    if mode == 'both':
        return x * x * (3 - 2 * x)
    if mode == 'hold':
        return float(x >= 1)
    return x


def eased(mode, x, strength=1.0):
    """Blend linear, original and twice-applied easing without overshooting the frame."""
    base = _shape(mode, x)
    if strength == 1 or mode not in ADJUSTABLE:
        return base
    if strength < 1:
        return x + strength * (base - x)
    return base + (strength - 1) * (_shape(mode, base) - base)


def interpolate(curve, progress):
    mode, a, b, strength = curve
    low, high = eased(mode, a, strength), eased(mode, b, strength)
    if high == low:
        return progress
    return (eased(mode, a + progress * (b - a), strength) - low) / (high - low)


@dataclass(frozen=True)
class Layout:
    """Portrait views from the same frame. Coordinates are fractions of each image."""

    mode: str = 'single'
    region: tuple = (0.03, 0.63, 0.29, 0.32)
    inset: tuple = (0.05, 0.05, 0.46)
    share: float = 1 / 3
    above: bool = False
    # In a combined layout the first region fills a panel and the second floats.
    second: tuple = (0.68, 0.74, 0.29, 0.20)

    def with_mode(self, mode):
        if (self.mode == 'overlay') != (mode == 'overlay'):
            return replace(self, mode=mode, region=self.second, second=self.region)
        return replace(self, mode=mode)

    @property
    def layers(self):
        if self.mode == 'combined':
            return (self.with_mode('stack'), self.with_mode('overlay'))
        return () if self.mode == 'single' else (self,)

    @property
    def stacked(self):
        return self.mode in ('stack', 'combined')

    @classmethod
    def read(cls, data):
        result = cls(**data)

        def region(values):
            x, y, w, h = map(float, values)
            if not (0 <= x < x + w <= 1.000001 and 0 <= y < y + h <= 1.000001):
                raise ValueError('Invalid portrait region')
            return x, y, w, h

        left, top, size = map(float, result.inset)
        if not (
            result.mode in ('single', 'overlay', 'stack', 'combined')
            and 0 <= left <= 1
            and 0 <= top <= 1
            and 0.05 <= size <= 1
            and 0.15 <= result.share <= 0.8
            and isinstance(result.above, bool)
        ):
            raise ValueError('Invalid portrait layout')
        return cls(
            result.mode,
            region(result.region),
            (left, top, size),
            result.share,
            result.above,
            region(result.second),
        )

    def main_aspect(self, aspect):
        return aspect / (1 - self.share) if self.stacked else aspect

    def detail(self, width, height, canvas_aspect=9 / 16):
        """Return the sampled pixel rectangle and its destination on a unit portrait canvas."""
        x, y, w, h = self.region
        x, y, w, h = x * width, y * height, w * width, h * height
        if self.stacked:
            aspect = canvas_aspect / self.share
            cw, ch = min(w, h * aspect), min(h, w / aspect)
            return (x + (w - cw) / 2, y + (h - ch) / 2, cw, ch), (
                0,
                0 if self.above else 1 - self.share,
                1,
                self.share,
            )
        left, top, size = self.inset
        ratio = canvas_aspect * h / w
        dw = min(size, 1 / ratio)
        dh = dw * ratio
        return (x, y, w, h), (min(left, 1 - dw), min(top, 1 - dh), dw, dh)

    def main_rect(self):
        if not self.stacked:
            return (0, 0, 1, 1)
        return (0, self.share if self.above else 0, 1, 1 - self.share)


@dataclass
class Section:
    start: float
    end: float
    name: str = ''
    colors: dict = field(default_factory=dict)
    uid: str = field(default_factory=lambda: uuid4().hex)
    speed: float = 1.0
    sound: str = 'preserve'
    # Framing is (horizontal center, vertical center, fraction of the largest crop).
    crop: tuple | None = None
    keys: list = field(default_factory=list)
    # Each outgoing interval keeps its portion of the easing curve through a cut.
    curves: list = field(default_factory=list)
    layout: Layout | None = None
    fps: float | None = None

    def output_fps(self, project):
        return min(project, self.fps) if self.fps else project

    @property
    def editable_keys(self):
        # The exclusive end can carry interpolation data for the final frames.
        # Only the section beginning at a cut owns the key at that time.
        return [k for k in self.keys if self.start - 1e-8 <= k[0] < self.end - 1e-8]

    def curve(self, i):
        return self.curves[i] if 0 <= i < len(self.curves) else LINEAR

    def change_curve(self, i, mode=None, strength=None):
        if not 0 <= i < len(self.keys) - 1:
            return
        current, lo, hi, amount = self.curve(i)
        if mode is not None:
            current, lo, hi = mode, 0.0, 1.0
        if current not in ADJUSTABLE:
            amount = 1.0
        elif strength is not None:
            amount = strength
        while len(self.curves) < len(self.keys) - 1:
            self.curves.append(LINEAR)
        self.curves[i] = (current, lo, hi, amount)

    def put_key(self, t, frame):
        from bisect import bisect_left

        i = bisect_left(self.keys, t, key=lambda k: k[0])
        if i < len(self.keys) and self.keys[i][0] == t:
            self.keys[i] = (t, *frame)
        else:
            if self.keys:
                self.curves = [self.curve(j) for j in range(len(self.keys) - 1)]
                self.curves.insert(min(i, len(self.curves)), LINEAR)
            self.keys.insert(i, (t, *frame))

    def move_keys(self, mapping):
        # The outgoing curve belongs to its left key, even when keys cross.
        moved = []
        for i, (t, *frame) in enumerate(self.keys):
            new_time = mapping.get((self.uid, t), (self.uid, t))[1]
            moved.append(((new_time, *frame), self.curve(i)))
        moved.sort(key=lambda pair: pair[0][0])
        self.keys = [key for key, _ in moved]
        self.curves = [curve for _, curve in moved[:-1]]

    def remove_key(self, i):
        key = self.keys.pop(i)
        if not self.editable_keys:
            self.keys.clear()
            self.curves.clear()
            self.crop = key[1:]
        if self.curves:
            self.curves.pop(min(i, len(self.curves) - 1))

    @property
    def bounds(self):
        return self.start, self.end

    def settings(self):
        return (
            self.colors,
            self.speed,
            self.sound,
            self.crop,
            self.keys,
            self.curves,
            self.layout,
            self.fps,
        )

    def framing(self, t, default):
        if not self.keys:
            return self.crop or default
        previous = self.keys[0]
        if t <= previous[0]:
            return previous[1:]
        for index, key in enumerate(self.keys[1:]):
            if t == key[0]:
                return key[1:]
            if t < key[0]:
                progress = interpolate(self.curve(index), (t - previous[0]) / (key[0] - previous[0]))
                return tuple(a + (b - a) * progress for a, b in zip(previous[1:], key[1:]))
            previous = key
        return previous[1:]

    def piece(self, a, b, *, move=False, fork=False):
        result = deepcopy(self)
        if fork:
            result.uid = uuid4().hex
        result.start, result.end = a, b
        if self.keys:
            if move:
                result.keys = [(a + (t - self.start), *v) for t, *v in self.keys]
            else:
                result.keys = [k for k in self.keys if a <= k[0] <= b]
                for edge in (a, b):
                    if self.keys[0][0] < edge < self.keys[-1][0] and not any(
                        k[0] == edge for k in result.keys
                    ):
                        result.keys.append((edge, *self.framing(edge, None)))
                if not result.editable_keys:
                    result.keys.clear()
                    result.crop = self.framing(a, None)
                result.keys.sort()
                result.curves = []
                for i, (left, right) in enumerate(itertools.pairwise(self.keys)):
                    t, u = left[0], right[0]
                    if t >= b or u <= a:
                        continue
                    mode, lo, hi, strength = self.curve(i)
                    if mode == 'hold' and b < u:
                        result.curves.append(LINEAR)
                    else:
                        scale = (hi - lo) / (u - t)
                        result.curves.append(
                            (mode, lo + max(0, a - t) * scale, hi - max(0, u - b) * scale, strength)
                        )
        return result


@dataclass(init=False)
class Edit:
    duration: float
    sections: list[Section]
    adjustments: dict
    manual: bool
    fps: float | None
    portrait: bool  # Legacy session flag for cropping at any ratio.
    crop_aspect: float
    free_crop: bool
    crop: tuple
    layout: Layout

    def __init__(self, duration, start=0, end=None, cuts=()):
        self.duration = duration
        self.sections = [Section(a, b) for a, b in gaps(cuts, start, duration if end is None else end)]
        self.manual = False
        self.fps = None
        self.adjustments = DEFAULTS.copy()
        self.portrait = False
        self.crop_aspect = 9 / 16
        self.free_crop = False
        self.layout = Layout()
        self.crop = (0.5, 0.5, 1.0)

    @property
    def pristine(self):
        """Viewing and seeking do not create an edit worth prompting about."""
        return (
            len(self.sections) == 1
            and self.sections[0] == Section(0, self.duration, uid=self.sections[0].uid)
            and self.fps is None
            and self.adjustments == DEFAULTS
            and not self.portrait
            and self.crop == (0.5, 0.5, 1.0)
            and self.layout == Layout()
        )

    def kept(self):
        return [s.bounds for s in self.sections]

    def export_sections(self, selection=None):
        """Intersect in source time while retaining list order and section settings."""
        if selection is None:
            return self.sections
        start, end = selection
        result = []
        for section in self.sections:
            a, b = max(start, section.start), min(end, section.end)
            if b - a >= 0.001:
                result.append(section if (a, b) == section.bounds else section.piece(a, b))
        return result

    def excluded(self):
        return list(gaps(self.kept(), 0, self.duration))

    def at(self, t):
        return next((s for s in self.sections if s.start <= t < s.end), None)

    def colors_at(self, t):
        section = self.at(t)
        return self.adjustments | (section.colors if section else {})

    def add(self, a, b):
        new = [Section(x, y) for x, y in gaps(self.kept(), max(0, a), min(b, self.duration))]
        self.sections.extend(new)
        if not self.manual:
            self.sections.sort(key=lambda s: s.start)
        return self.sections.index(new[0]) if new else None

    def merge(self, indices, source, a, b):
        # Keep the first affected slot in export order, even after reordering.
        winner = self.sections[source]
        merged = winner.piece(
            min(a, *(self.sections[i].start for i in indices)),
            max(b, *(self.sections[i].end for i in indices)),
        )
        first = min(indices)
        self.sections = [s for i, s in enumerate(self.sections) if i not in indices]
        self.sections.insert(first, merged)
        return first

    def split(self, t, minimum=0.001):
        s = self.at(t)
        if not s or min(t - s.start, s.end - t) < minimum - 1e-8:
            return None
        i = self.sections.index(s)
        self.sections[i : i + 1] = [s.piece(s.start, t), s.piece(t, s.end, fork=True)]
        return i + 1

    def subtract(self, section):
        self.remove_ranges([section])

    def remove_ranges(self, cuts):
        keep = []
        cuts = merge_ranges(cuts, self.duration)
        for s in self.sections:
            for i, (a, b) in enumerate(gaps(cuts, s.start, s.end)):
                keep.append(s.piece(a, b, fork=i > 0) if (a, b) != s.bounds else s)
        self.sections = keep

    @property
    def output_duration(self):
        return sections_duration(self.sections)

    def to_dict(self):
        return {
            'version': 2,
            'duration': self.duration,
            'sections': [asdict(s) for s in self.sections],
            'manual': self.manual,
            'fps': self.fps,
            'adjustments': self.adjustments,
            'portrait': self.portrait,
            'crop_aspect': self.crop_aspect,
            'free_crop': self.free_crop,
            'crop': self.crop,
            'layout': asdict(self.layout),
        }

    @classmethod
    def from_dict(cls, duration, saved):
        edit = cls(duration)
        edit.adjustments.update(read_colors(saved.get('adjustments')))
        if 'sections' not in saved:
            active = cls(duration, saved.get('start', 0), saved.get('end'), saved.get('cuts', []))
            edit.sections = active.sections
            for a, b, colors in saved.get('overrides', []):
                s = edit.at(a)
                if s and s.bounds == (a, b):
                    s.colors = read_colors(colors)
            return edit

        def frame(v):
            x, y, size = map(float, v)
            if not (0 <= x <= 1 and 0 <= y <= 1 and 0.1 <= size <= 1):
                raise ValueError('Invalid crop')
            return x, y, size

        edit.manual = bool(saved.get('manual'))
        edit.fps = frame_rate(saved.get('fps'))
        edit.portrait = bool(saved.get('portrait'))
        edit.crop_aspect = crop_ratio(saved.get('crop_aspect', 9 / 16))
        edit.free_crop = bool(saved.get('free_crop'))
        edit.crop = frame(saved.get('crop', edit.crop))
        edit.layout = Layout.read(saved.get('layout', {}))
        edit.sections = []
        for data in saved['sections']:
            s = Section(**data)
            s.fps = frame_rate(s.fps)
            if not (
                0 <= s.start < s.end <= duration + 0.001
                and 0.1 <= s.speed <= 8
                and s.sound in ('preserve', 'pitch', 'mute')
                and isinstance(s.name, str)
            ):
                raise ValueError('Invalid section')
            if s.layout is not None:
                s.layout = Layout.read(s.layout)
            s.colors = read_colors(s.colors)
            if s.crop:
                s.crop = frame(s.crop)
            s.keys = sorted((float(t), *frame(v)) for t, *v in s.keys)
            if any(not s.start - 0.001 <= t <= s.end + 0.001 for t, *_ in s.keys):
                raise ValueError('Invalid key')
            if any(a[0] >= b[0] for a, b in itertools.pairwise(s.keys)):
                raise ValueError('Duplicate crop key')
            # Older sessions stored only the mode and normalized interval.
            curves = []
            for curve in s.curves:
                if len(curve) not in (3, 4):
                    raise ValueError('Invalid easing')
                mode, a, b = curve[:3]
                strength = float(curve[3]) if len(curve) == 4 else 1.0
                a, b = float(a), float(b)
                if mode not in EASING or not 0 <= a < b <= 1 or not 0 <= strength <= 2:
                    raise ValueError('Invalid easing')
                curves.append((mode, a, b, strength))
            if len(curves) > max(0, len(s.keys) - 1):
                raise ValueError('Invalid easing')
            s.curves = curves
            # Earlier edits could leave a lone key on the exclusive end of a cut.
            if s.keys and not s.editable_keys:
                s.crop = s.framing(s.start, None)
                s.keys.clear()
                s.curves.clear()
            edit.sections.append(s)
        ordered = sorted(edit.kept())
        if any(b > c for (_, b), (c, _) in itertools.pairwise(ordered)):
            raise ValueError('Sections overlap')
        return edit


def timecode(seconds, milliseconds=False):
    ms = max(0, round(seconds * 1000))
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    secs, ms = divmod(ms, 1000)
    base = f'{hours:02}:{minutes:02}:{secs:02}'
    return f'{base}.{ms:03}' if milliseconds else base


def portrait_box(width, height, frame, aspect=9 / 16):
    x, y, fraction = frame
    h = min(height, width / aspect) * fraction
    w = h * aspect
    return (max(0, min(width - w, width * x - w / 2)), max(0, min(height - h, height * y - h / 2)), w, h)
