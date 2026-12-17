"""Derive design tokens and chart palettes from one saved theme appearance."""

from math import dist

from coloraide import Color

from palette import HUES, distance, paint

RAMP_LIGHTNESS = (0.95, 0.87, 0.78, 0.69, 0.60, 0.51, 0.42, 0.33, 0.24)
PAIRINGS = (
    ("Body text", "foreground", "background", 4.5),
    ("Text on a surface", "foreground", "surface", 4.5),
    ("Muted text", "muted", "background", 4.5),
    ("Muted text on a surface", "muted", "surface", 4.5),
    ("Accent text", "accent", "background", 4.5),
    ("Accent text on a surface", "accent", "surface", 4.5),
    ("Text on an accent fill", "background", "accent", 4.5),
    ("Focus ring on the canvas", "accent", "background", 3.0),
    ("Focus ring on a surface", "accent", "surface", 3.0),
    *((f"{role.title()} text on a surface", role, "surface", 4.5) for role in HUES),
)


def contrast(a, b):
    return Color(a).contrast(b, method="wcag21")


def pairing(roles, label, foreground_role, background_role, minimum):
    foreground, background = roles[foreground_role], roles[background_role]
    ratio = contrast(foreground, background)
    return {
        "label": label,
        "foreground_role": foreground_role,
        "background_role": background_role,
        "foreground": foreground,
        "background": background,
        "ratio": ratio,
        "minimum": minimum,
        "passes": ratio >= minimum,
    }


def swatch(step, color):
    black, white = contrast(color, "#000000"), contrast(color, "#ffffff")
    ink, ratio = ("#000000", black) if black >= white else ("#ffffff", white)
    return {"step": step, "color": color, "ink": ink, "ink_ratio": ratio}


def text_pair_example(roles):
    background = roles["background"]
    weak_role = "surface" if contrast(roles["surface"], background) < 4.5 else "background"
    role = "foreground"
    if contrast(roles[role], background) < 4.5:
        role = max(roles, key=lambda item: contrast(roles[item], background))
    ink = roles[role]
    ratio = contrast(ink, background)
    if ratio < 4.5:
        fallback = swatch(0, background)
        ink, ratio = fallback["ink"], fallback["ink_ratio"]
        role = "black" if ink == "#000000" else "white"
    return {
        "background": background,
        "weak": {
            "role": weak_role,
            "color": roles[weak_role],
            "ratio": contrast(roles[weak_role], background),
        },
        "strong": {"role": role, "color": ink, "ratio": ratio},
    }


def theme_chrome(roles):
    def readable(candidate, background, fallback, minimum=4.5):
        return candidate if contrast(candidate, background) >= minimum else fallback

    chrome = {}
    for scope, key in (("page", "background"), ("panel", "surface")):
        background = roles[key]
        ink = readable(roles["foreground"], background, swatch(0, background)["ink"])
        chrome[f"{scope}-ink"] = ink
        chrome[f"{scope}-quiet"] = readable(roles["muted"], background, ink)
        chrome[f"{scope}-edge"] = readable(roles["accent"], background, ink, 3)
    accent = roles["accent"]
    chrome["action-ink"] = readable(roles["background"], accent, swatch(0, accent)["ink"])
    for role in ("accent", "green", "purple"):
        chrome[f"code-{role}"] = readable(roles[role], roles["surface"], chrome["panel-ink"])
    return chrome


def chart_swatches(colors, canvas):
    values = []
    for index, color in enumerate(colors, 1):
        ratio = contrast(color, canvas)
        values.append(
            {**swatch(index, color), "canvas_ratio": ratio, "canvas_passes": ratio >= 3}
        )
    return values


def accent_coordinates(value, fallback):
    _, chroma, hue = Color(value).convert("oklch").coords(nans=False)
    return chroma, hue if chroma >= 0.022 else fallback


def ramps(roles):
    accent_chroma, accent_hue = accent_coordinates(roles["accent"], 162)
    chroma, hue = accent_coordinates(roles["surface"], accent_hue)
    palettes = {
        "neutral": (min(chroma, 0.035), hue),
        "accent": (accent_chroma, accent_hue),
    }
    palettes.update(
        {role: accent_coordinates(roles[role], target) for role, target in HUES.items()}
    )
    return {
        family: [
            swatch(step, paint(lightness, chroma, hue))
            for step, lightness in zip(range(100, 1000, 100), RAMP_LIGHTNESS)
        ]
        for family, (chroma, hue) in palettes.items()
    }


def categorical(accent, candidates, tone, extended_tone, canvas):
    """Pick ordered categories by minimum separation in final sRGB-derived OKLab."""
    # Add another hue only when the saved role colors crowd one another.
    accent_chroma, accent_hue = accent
    seed = paint(tone, max(0.095, accent_chroma), accent_hue)
    theme_colors = [
        paint(tone, chroma, hue) for chroma, hue in candidates if chroma >= 0.022
    ]
    fallback = [paint(tone, 0.16, accent_hue + offset) for offset in range(25, 360, 30)]
    coords = {
        value: Color(value).convert("oklab").coords()
        for value in dict.fromkeys([seed, *theme_colors, *fallback])
    }
    selected = [seed]

    def separation(value):
        return min(dist(coords[value], coords[chosen]) for chosen in selected)

    while len(selected) < 6:
        remaining = [color for color in coords if color not in selected]
        visible = [color for color in remaining if contrast(color, canvas) >= 3]
        choices = visible or remaining
        anchored = [
            color
            for color in choices
            if color in theme_colors and separation(color) >= 0.075
        ]
        selected.append(max(anchored or choices, key=separation))
    # The extended chart retains the familiar six, then adds a second lightness tier.
    for offset in range(10, 360, 20):
        value = paint(extended_tone, 0.14, accent_hue + offset)
        coords[value] = Color(value).convert("oklab").coords()
    while len(selected) < 12:
        remaining = [color for color in coords if color not in selected]
        visible = [color for color in remaining if contrast(color, canvas) >= 3]
        selected.append(max(visible or remaining, key=separation))
    return selected


def chart_palettes(roles):
    canvas = roles["background"]
    accent = accent_coordinates(roles["accent"], 162)
    candidates = [accent_coordinates(roles[role], hue) for role, hue in HUES.items()]
    chroma, hue = accent
    # Reverse visual emphasis for light canvases, including manually edited themes.
    dark_canvas = contrast(canvas, "#ffffff") >= contrast(canvas, "#000000")
    canvas_lightness = Color(canvas).convert("oklch")[0]
    if dark_canvas:
        near, far = max(0.53, canvas_lightness + 0.07), 0.87
    else:
        near, far = min(0.81, canvas_lightness - 0.07), 0.33
    tones = [near + (far - near) * index / 4 for index in range(5)]
    categorical_tone = 0.77 if dark_canvas else 0.46
    # Leave a small luminance margin for chromatic swatches at the chosen tone.
    while contrast(paint(categorical_tone, 0, hue), canvas) < 3.5:
        categorical_tone += 0.02 if dark_canvas else -0.02
    extended_tone = (
        min(0.97, categorical_tone + 0.11)
        if dark_canvas
        else max(0.22, categorical_tone - 0.13)
    )
    discrete = categorical(accent, candidates, categorical_tone, extended_tone, canvas)
    sequential = [
        paint(tone, max(chroma, 0.10) * strength, hue)
        for tone, strength in zip(tones, (0.28, 0.46, 0.64, 0.82, 1))
    ]
    center = paint(tones[0], 0.02, hue)
    opposing_hue = (hue + 180) % 360
    other_chroma, other_hue = max(
        candidates,
        key=lambda pair: distance(pair[1], hue) if pair[0] >= 0.05 else -1,
    )
    if other_chroma < 0.05 or distance(other_hue, hue) < 105:
        other_chroma, other_hue = chroma, opposing_hue
    wings = tones[2:]
    negative = [
        paint(tone, max(other_chroma, 0.13) * strength, other_hue)
        for tone, strength in zip(wings, (0.5, 0.75, 1))
    ]
    positive = [
        paint(tone, max(chroma, 0.13) * strength, hue)
        for tone, strength in zip(wings, (0.5, 0.75, 1))
    ]
    return {
        family: chart_swatches(colors, canvas)
        for family, colors in {
            "categorical": discrete[:6],
            "categorical_extended": discrete,
            "sequential": sequential,
            "diverging": [*reversed(negative), center, *positive],
        }.items()
    }


def coordinates(value):
    return Color(value).convert("oklch").coords(nans=False)


def with_tone(value, lightness):
    _, chroma, hue = coordinates(value)
    return paint(lightness, chroma, hue)


def source_ramps(roles):
    tones = [coordinates(value)[0] for value in roles.values()]
    low, high = min(tones), max(tones)
    seeds = {"neutral": roles["surface"], "accent": roles["accent"], **{role: roles[role] for role in HUES}}
    return {
        family: [
            swatch(step, with_tone(seed, high + (low - high) * index / 8))
            for index, step in enumerate(range(100, 1000, 100))
        ]
        for family, seed in seeds.items()
    }


def tone_series(seed, canvas, far, extreme):
    near = coordinates(canvas)[0]
    colors = []

    def sample(endpoint):
        return list(dict.fromkeys(
            value
            for index in range(65)
            if contrast(value := with_tone(seed, near + (endpoint - near) * index / 64), canvas) >= 3
        ))

    if (far - near) * (extreme - near) > 0 and abs(far - near) >= 0.04:
        colors = sample(far)
    if len(colors) < 12:
        colors = sample(extreme)
    return sorted(
        colors,
        key=lambda value: abs(coordinates(value)[0] - near),
    )


def spaced(colors, count):
    return [colors[round(index * (len(colors) - 1) / (count - 1))] for index in range(count)]


def source_categories(seeds, series, canvas):
    # Prefer measured saved roles, adding contrast-safe tones from those roles as needed.
    original = [color for color in seeds if contrast(color, canvas) >= 3]
    tones = [color for values in series for color in spaced(values, 12)]
    pool = list(dict.fromkeys([*original, *tones]))
    coords = {color: Color(color).convert("oklab").coords(nans=False) for color in pool}
    chosen = [original[0] if original else pool[0]]
    while len(chosen) < min(12, len(pool)):
        available = [color for color in pool if color not in chosen]

        def separation(color, references):
            return min(dist(coords[color], coords[other]) for other in references)

        distinct = [color for color in available if color in original and separation(color, chosen) >= 0.075]
        chosen.append(max(distinct or available, key=lambda color: separation(color, chosen)))
    return chosen if len(chosen) == 12 else spaced(chosen, 12)


def source_chart_palettes(roles):
    canvas = roles["background"]
    accent = roles["accent"]
    seeds = list(dict.fromkeys([accent, *(roles[role] for role in HUES), roles["foreground"], roles["muted"]]))
    dark = contrast(canvas, "#ffffff") >= contrast(canvas, "#000000")
    extreme = 0.995 if dark else 0.005
    far = (max if dark else min)(coordinates(color)[0] for color in seeds)
    series = [tone_series(color, canvas, far, extreme) for color in seeds]
    discrete = source_categories(seeds, series, canvas)
    positive = series[0]
    _, accent_chroma, accent_hue = coordinates(accent)
    alternatives = [
        (index, distance(accent_hue, hue))
        for index, (_, chroma, hue) in enumerate((coordinates(color) for color in seeds[1:]), 1)
        if accent_chroma >= 0.022 and chroma >= 0.022 and distance(accent_hue, hue) >= 40
    ]
    if alternatives:
        other = series[max(alternatives, key=lambda item: item[1])[0]]
        center, *right = spaced(positive, 4)
        left = spaced(other, 4)[1:]
    else:
        center, *steps = spaced(positive, 7)
        left, right = steps[1::2], steps[::2]
    return {
        family: chart_swatches(values, canvas)
        for family, values in {
            "categorical": discrete[:6],
            "categorical_extended": discrete,
            "sequential": spaced(positive, 5),
            "diverging": [*reversed(left), center, *right],
        }.items()
    }


def uses_source_roles(theme):
    return theme.get("palette_version") in (3, 4, 5)


def design_palette(theme, mode):
    roles = theme[mode].copy()
    source_led = uses_source_roles(theme)
    tonal_ramps = source_ramps(roles) if source_led else ramps(roles)
    neutral_tones = {
        item["step"]: Color(item["color"]).convert("oklch")[0]
        for item in tonal_ramps["neutral"]
    }
    neutral_roles = {}
    for role in ("background", "surface", "muted", "foreground"):
        lightness = Color(roles[role]).convert("oklch")[0]
        neutral_roles[role] = min(
            neutral_tones, key=lambda step: abs(neutral_tones[step] - lightness)
        )
    return {
        "schema_version": 1,
        "theme": {key: theme[key] for key in ("name", "slug")},
        "mode": mode,
        "roles": roles,
        "ramps": tonal_ramps,
        "neutral_roles": neutral_roles,
        "contrast": [pairing(roles, *pair) for pair in PAIRINGS],
        "charts": source_chart_palettes(roles) if source_led else chart_palettes(roles),
    }
