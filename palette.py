"""Build paired palettes from equally weighted, quantized inspiration photos."""

from itertools import zip_longest
from math import atan2, cos, degrees, radians, sin
from typing import NamedTuple

from coloraide import Color
from PIL import Image

HUES = {
    "red": 25,
    "orange": 52,
    "yellow": 92,
    "green": 145,
    "cyan": 195,
    "blue": 255,
    "purple": 310,
}
PREVIEW_ROLES = (
    "background", "surface", "foreground", "muted", "accent",
    "blue", "green", "cyan", "yellow", "orange", "red", "purple",
)


def samples(image):
    # Quantize each photo separately so resolution and aspect ratio don't set its weight.
    result = image.resize((112, 112), Image.Resampling.BOX).quantize(colors=8)
    palette = result.getpalette()
    return [
        "#{:02x}{:02x}{:02x}".format(*tuple(palette[i * 3 : i * 3 + 3]))
        for count, i in sorted(result.getcolors(), reverse=True)
        if count
    ]


def paint(l, c, h):
    return Color("oklch", [l, c, h]).convert("srgb").fit().to_string(hex=True)


def distance(a, b):
    return abs((a - b + 180) % 360 - 180)


class Anchor(NamedTuple):
    score: tuple
    value: str
    lightness: float
    chroma: float
    hue: float


def anchors(groups):
    """Assign each chromatic swatch to its closest semantic role, at most once."""
    best = {}
    vectors = []
    for group in groups:
        weights = [1 / (i + 1) for i in range(len(group))]
        for value, weight in zip(group, weights):
            lightness, chroma, hue = Color(value).convert("oklch").coords(nans=False)
            if chroma < 0.022:
                continue  # Hue is unstable near the neutral axis.
            vectors.append((chroma * weight / sum(weights), radians(hue)))
            role = min(HUES, key=lambda key: distance(hue, HUES[key]))
            gap = distance(hue, HUES[role])
            if gap > 27:
                continue
            # Favor a close match, breaking ties with prominence and chroma.
            score = (gap, -weight, -chroma, value)
            if role not in best or score < best[role].score:
                best[role] = Anchor(score, value, lightness, chroma, hue)
    return best, vectors


def scheme(hue, saturation, dark, matches):
    bg, surface, fg, muted, ink = (
        (0.205, 0.27, 0.94, 0.73, 0.79) if dark else (0.982, 0.94, 0.235, 0.49, 0.466)
    )
    colors = {
        "background": paint(bg, 0.014, hue),
        "surface": paint(surface, 0.022, hue),
        "foreground": paint(fg, 0.021, hue),
        "muted": paint(muted, 0.034, hue),
        "accent": paint(ink, saturation, hue),
    }
    for key, target in HUES.items():
        if key in matches:
            anchor = matches[key]
            # Preserve the sampled hue, with bounded tonal variation for text.
            tone = ink + 0.035 * (anchor.lightness - 0.5)
            strength = saturation * 0.6 + min(anchor.chroma, 0.22) * 0.4
            colors[key] = paint(tone, strength, anchor.hue)
        else:
            shift = ((hue - target + 180) % 360 - 180) * 0.058
            colors[key] = paint(ink, saturation, target + shift)
    return colors


def generate(groups):
    swatches = list(dict.fromkeys(x for row in zip_longest(*groups) for x in row if x))
    # Weight the most common colors in each source more heavily. Average in
    # Cartesian space to handle hues straddling 0 degrees without a discontinuity.
    matches, vectors = anchors(groups)
    sources = {role: item.value for role, item in matches.items()}
    x = sum(c * cos(h) for c, h in vectors)
    y = sum(c * sin(h) for c, h in vectors)
    hue = degrees(atan2(y, x)) if abs(x) + abs(y) > 0.0001 else 162
    vivid = degrees(max(vectors)[1]) if vectors else hue
    choices = []
    for name, angle, chroma in (
        ("Balanced", hue, 0.13),
        ("Vivid", vivid, 0.19),
        ("Analogous", hue + 42, 0.105),
        ("Complementary", hue + 180, 0.15),
    ):
        choices.append(
            {
                "name": name,
                "sources": sources,
                "light": scheme(angle, chroma, False, matches),
                "dark": scheme(angle, chroma, True, matches),
            }
        )
    return swatches, choices
