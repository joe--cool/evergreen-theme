"""Classify saved theme accents for Library browsing."""

from coloraide import Color

from catalog import matches_theme_text
from design_palette import contrast
from palette import HUES, PREVIEW_ROLES, distance

_HUE_FAMILIES = {"teal" if name == "cyan" else name: hue for name, hue in HUES.items()}
_HUE_FAMILIES["pink"] = 350
COLOR_FAMILIES = (*_HUE_FAMILIES, "neutral")
WARMTHS = ("warm", "cool", "mixed", "neutral")
LIBRARY_ACCENT_ROLES = tuple(HUES)
_WARM_FAMILIES = {"red", "orange", "yellow", "pink"}


def classify_accent(value):
    _, chroma, hue = Color(value).convert("oklch").coords(nans=False)
    if chroma < 0.022:
        return "neutral", "neutral"
    family = min(_HUE_FAMILIES, key=lambda key: distance(hue, _HUE_FAMILIES[key]))
    return family, "warm" if family in _WARM_FAMILIES else "cool"


def palette_accents(colors, selected_roles):
    """List the primary accent and distinct chromatic families chosen by the author."""
    accents = {}
    temperatures = set()
    for role in ("accent", *selected_roles):
        value = colors[role]
        family, warmth = classify_accent(value)
        if role != "accent" and family == "neutral":
            continue
        accents.setdefault(family, value)
        if warmth != "neutral":
            temperatures.add(warmth)
    warmth = "mixed" if len(temperatures) == 2 else next(iter(temperatures), "neutral")
    return accents, warmth


def card_colors(colors):
    surface = colors["surface"]
    foreground = colors["foreground"]
    if contrast(foreground, surface) < 4.5:
        foreground = max(("#000000", "#ffffff"), key=lambda ink: contrast(ink, surface))
    muted = colors["muted"] if contrast(colors["muted"], surface) >= 4.5 else foreground
    strip = {role: colors[role] for role in PREVIEW_ROLES}
    edge_colors = (surface, strip[PREVIEW_ROLES[0]], strip[PREVIEW_ROLES[-1]])
    strip_colors = tuple(dict.fromkeys(strip.values()))
    swatches = {value.lower() for value in colors.values()}
    accent = Color(colors["accent"])
    candidates = [
        accent.mix(neutral, amount, space="srgb", out_space="srgb").to_string(hex=True)
        for amount in (0.18, 0.36, 0.58, 0.78)
        for neutral in ("#000000", "#ffffff")
    ]
    candidates.extend(f"#{level:02x}{level:02x}{level:02x}" for level in range(0, 256, 17))
    outline = max(
        (candidate for candidate in candidates if candidate.lower() not in swatches),
        key=lambda candidate: (
            min(contrast(candidate, value) for value in edge_colors),
            min(contrast(candidate, value) for value in strip_colors),
        ),
    )
    return {"ink": foreground, "muted": muted, "strip": strip, "outline": outline}


def matching_cards(themes, appearance, filters):
    name = filters.get("name", "")
    query = filters.get("q", "")
    colors = set(filters.get("color", ()))
    warmths = set(filters.get("warmth", ()))
    for theme in themes:
        if not matches_theme_text(theme, name, query):
            continue
        accents, warmth = palette_accents(theme[appearance], theme.get("library_accents", ()))
        if (not colors or not colors.isdisjoint(accents)) and (not warmths or warmth in warmths):
            yield {
                **theme,
                "accent_swatches": accents,
                "accent_warmth": warmth,
                "card_colors": card_colors(theme[appearance]),
            }
