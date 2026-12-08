# Copyright 2026 emkay-voice
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""The screens, drawn as SVG: the plan with its steps, a countdown, a
break and the feelings to choose from.

Calm on purpose: a dark background, one thing large at a time, the steps
done ticked off and greyed, nothing that blinks. The pictures are Twemoji's
(CC BY 4.0) from ovos-teacher-data-pictures.
"""
import gzip
import math
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

W, H = 1280, 800
BG = "#0e141c"
CARD = "#18212c"
LINE = "#2c3846"
TEXT = "#ffffff"
SOFT = "#c7d0dc"
DIM = "#6b7685"
ACCENT = "#E6B422"            # the skill's colour
GREEN = "#3ecf8e"
FONT = 'font-family="Nunito, Ubuntu, Arial, sans-serif"'
#: the feelings, in the order they are shown, and their pictures
FEELINGS = (("happy", "grinning face"), ("sad", "crying face"), ("angry", "angry face"),
            ("scared", "fearful face"), ("tired", "sleepy face"), ("calm", "relieved face"))


@lru_cache(maxsize=1)
def _all_pictures():
    """name -> the inside of its SVG (viewBox 0 0 36 36). Empty without the data."""
    try:
        from ovos_teacher_data_pictures import DATA
        rows = gzip.decompress((Path(DATA["path"]) / "pictures.tsv.gz").read_bytes()).decode("utf-8")
    except Exception:
        return {}
    pictures = {}
    for row in rows.splitlines():
        parts = row.split("\t")
        if len(parts) >= 4 and 'viewBox="0 0 36 36"' in parts[3]:
            svg = parts[3]
            pictures[parts[0]] = svg[svg.index(">") + 1:svg.rindex("</svg>")]
    return pictures


def has_picture(name):
    return bool(name) and name in _all_pictures()


def picture(name, x, y, size, fallback=""):
    """A picture with its top left corner at (x, y), `size` wide; without
    it, a circle with `fallback` (a step's number) in it."""
    inner = _all_pictures().get(name or "")
    if inner:
        return f'<g transform="translate({x:.0f} {y:.0f}) scale({size / 36:.4f})">{inner}</g>'
    r = size / 2
    return (f'<circle cx="{x + r:.0f}" cy="{y + r:.0f}" r="{r * 0.8:.0f}" fill="{CARD}" stroke="{LINE}" stroke-width="4"/>'
            f'<text x="{x + r:.0f}" y="{y + r + size * 0.14:.0f}" font-size="{size * 0.4:.0f}" fill="{SOFT}" '
            f'text-anchor="middle" {FONT}>{escape(str(fallback))}</text>')


def wrap(text, width):
    """Text in lines of at most `width` characters, broken between words."""
    lines, line = [], ""
    for word in str(text).split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    return lines or [""]


def _text(x, y, text, size, color=TEXT, anchor="start", weight="normal", width=None, gap=1.2):
    lines = wrap(text, width) if width else [str(text)]
    return "".join(
        f'<text x="{x:.0f}" y="{y + i * size * gap:.0f}" font-size="{size:.0f}" fill="{color}" '
        f'text-anchor="{anchor}" font-weight="{weight}" {FONT}>{escape(line)}</text>'
        for i, line in enumerate(lines))


def _ring(cx, cy, r, part, color=ACCENT, width=18):
    """A ring, the part of it still left drawn in colour (part 1.0 = full)."""
    out = f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{LINE}" stroke-width="{width}"/>'
    part = max(0.0, min(1.0, part))
    if part >= 0.999:
        out += f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="{width}"/>'
    elif part > 0.001:
        a = 2 * math.pi * part
        x, y = cx + r * math.sin(a), cy - r * math.cos(a)
        large = 1 if part > 0.5 else 0
        out += (f'<path d="M{cx} {cy - r} A{r} {r} 0 {large} 1 {x:.1f} {y:.1f}" fill="none" '
                f'stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>')
    return out


def _tick(x, y, size):
    return (f'<circle cx="{x}" cy="{y}" r="{size}" fill="{GREEN}"/>'
            f'<path d="M{x - size * 0.45:.0f} {y:.0f} l{size * 0.3:.0f} {size * 0.32:.0f} l{size * 0.6:.0f} {-size * 0.62:.0f}" '
            f'fill="none" stroke="#fff" stroke-width="{size * 0.22:.0f}" stroke-linecap="round" stroke-linejoin="round"/>')


def _svg(*parts):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
            f'<rect width="{W}" height="{H}" fill="{BG}"/>{"".join(parts)}</svg>')


def _strip(label, part):
    """The band at the foot of the screen: a warning running beside the plan."""
    return (f'<rect x="40" y="{H - 96}" width="{W - 80}" height="64" rx="32" fill="{CARD}"/>'
            f'<rect x="40" y="{H - 96}" width="{max(64, (W - 80) * max(0.0, min(1.0, part))):.0f}" height="64" rx="32" '
            f'fill="{ACCENT}" opacity="0.25"/>' + _text(W / 2, H - 53, label, 30, SOFT, "middle"))


def plan_screen(title, steps, current, left=None, total=None, label="", strip=None, paused_label=""):
    """The plan: its steps down the left, done ones ticked, the current one
    large on the right with its picture - and, for a step with minutes, a
    ring that empties as the time goes.

    steps: [{"text", "picture"}], current: the index of the step now (len for
    all done), left/total: seconds of the current step, label: the time as
    text ("1:45 left"), strip: (text, part) for a warning beside it."""
    parts = [_text(48, 78, title, 44, TEXT, weight="bold")]
    # the list: a window of seven around the step now
    first = max(0, min(current - 2, len(steps) - 7))
    for row, i in enumerate(range(first, min(len(steps), first + 7))):
        y = 128 + row * 84
        step = steps[i]
        now = i == current
        if now:
            parts.append(f'<rect x="32" y="{y - 6}" width="520" height="76" rx="18" fill="{CARD}" stroke="{ACCENT}" stroke-width="3"/>')
        parts.append(picture(step.get("picture"), 48, y + 2, 60, i + 1))
        color = TEXT if now else DIM if i < current else SOFT
        parts.append(_text(126, y + 44, wrap(step["text"], 26)[0], 30, color, weight="bold" if now else "normal"))
        if i < current:
            parts.append(_tick(520, y + 32, 20))
    # the step now, large
    cx, cy = 912, 330
    if current >= len(steps):
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="170" fill="{CARD}"/>' + _tick(cx, cy, 110))
        parts.append(_text(cx, 600, label, 52, TEXT, "middle", "bold", width=24))
    else:
        step = steps[current]
        if left is not None and total:
            parts.append(_ring(cx, cy, 200, left / total, GREEN if left > 60 else ACCENT))
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="176" fill="{CARD}"/>')
        parts.append(picture(step.get("picture"), cx - 130, cy - 130, 260, current + 1))
        parts.append(_text(cx, 590, step["text"], 50, TEXT, "middle", "bold", width=24, gap=1.15))
        if label:
            parts.append(_text(cx, 708 if strip is None else 690, label, 34, SOFT, "middle"))
        if paused_label:
            parts.append(f'<rect x="{cx - 150}" y="{cy - 40}" width="300" height="80" rx="40" fill="{BG}" opacity="0.85"/>'
                         + _text(cx, cy + 14, paused_label, 40, ACCENT, "middle", "bold"))
    if strip:
        parts.append(_strip(*strip))
    return _svg(*parts)


def countdown_screen(what, left, total, label, pic=None):
    """A warning before a change: what comes, and a ring that empties."""
    cx, cy = W / 2, 340
    return _svg(
        _ring(int(cx), cy, 230, left / total if total else 0, GREEN if left > 60 else ACCENT, 26),
        f'<circle cx="{cx:.0f}" cy="{cy}" r="200" fill="{CARD}"/>',
        picture(pic or "hourglass not done", cx - 110, cy - 150, 220),
        _text(cx, cy + 150, label, 56, TEXT, "middle", "bold"),
        _text(cx, 680, what, 52, SOFT, "middle", width=36))


def break_screen(label, left, total, title):
    """A break, when the hygge skill is not there to show the fish: calm,
    and how long is left."""
    cx, cy = W / 2, 360
    return _svg(
        _ring(int(cx), cy, 240, left / total if total else 0, "#5b8def", 14),
        picture("relieved face", cx - 120, cy - 170, 240),
        _text(cx, cy + 150, label, 52, SOFT, "middle"),
        _text(cx, 110, title, 56, TEXT, "middle", "bold"))


def feelings_screen(title, names):
    """The feelings to choose from, each with its face and its name."""
    parts = [_text(W / 2, 100, title, 56, TEXT, "middle", "bold")]
    for i, (key, pic) in enumerate(FEELINGS):
        col, row = i % 3, i // 3
        x, y = 240 + col * 400, 170 + row * 310
        parts.append(f'<rect x="{x - 160}" y="{y}" width="320" height="280" rx="30" fill="{CARD}"/>')
        parts.append(picture(pic, x - 90, y + 24, 180))
        parts.append(_text(x, y + 252, names.get(key, key), 40, TEXT, "middle", "bold"))
    return _svg(*parts)
