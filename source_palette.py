"""Generate interface suggestions from equal-weighted inspiration image populations."""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from itertools import combinations, product
from math import dist, fsum, sqrt

from coloraide import Color
from PIL import Image

from design_palette import contrast
from palette import HUES, distance, paint
from regional_palette import FINE_SIZE

VERSION = 5
JOINT_VERSION = 4
LEGACY_VERSION = 3
SAMPLE_SIZE = (112, 112)
POPULATION_COUNT = 24
HUE_BAND = 25
CHROMATIC = 0.022


@dataclass(frozen=True)
class Swatch:
    hex: str
    coverage: float
    lightness: float
    chroma: float
    hue: float


@dataclass(frozen=True)
class Family:
    source: Swatch
    coverage: float
    chroma: float
    members: tuple[Swatch, ...]

    def supported(self, minimum):
        return self.coverage >= minimum and sqrt(self.coverage) * self.chroma >= 0.012


def sample_populations(jpeg):
    """Sample the same normalized image representation for uploads and reanalysis."""
    with Image.open(BytesIO(jpeg), formats=["JPEG"]) as image:
        image.draft("RGB", (512, 512))
        grid = image.convert("RGB").resize(SAMPLE_SIZE, Image.Resampling.BOX)
    result = grid.quantize(colors=POPULATION_COUNT, method=Image.Quantize.MEDIANCUT)
    colors = result.getpalette()
    return sorted(
        [
            ["#{:02x}{:02x}{:02x}".format(*colors[index * 3:index * 3 + 3]), count]
            for count, index in result.getcolors()
        ],
        key=lambda entry: (-entry[1], entry[0]),
    )


def combine_populations(groups):
    contributions = defaultdict(list)
    for group in groups:
        total = sum(count for _, count in group)
        for value, count in group:
            contributions[value].append(count / total / len(groups))
    return sorted(
        [
            Swatch(value, fsum(fractions), *Color(value).convert("oklch").coords(nans=False))
            for value, fractions in contributions.items()
        ],
        key=lambda swatch: (-swatch.coverage, swatch.hex),
    )


def collect_families(swatches):
    remaining = [point for point in swatches if point.chroma >= CHROMATIC]
    families = []
    while remaining:
        neighborhoods = (
            (seed, [point for point in remaining if distance(point.hue, seed.hue) <= HUE_BAND])
            for seed in remaining
        )
        source, band = max(
            neighborhoods,
            key=lambda pair: (fsum(point.coverage for point in pair[1]), pair[0].coverage, pair[0].chroma),
        )
        coverage = fsum(point.coverage for point in band)
        chroma = fsum(point.coverage * point.chroma for point in band) / coverage
        families.append(Family(source, coverage, chroma, tuple(band)))
        selected = {point.hex for point in band}
        remaining = [point for point in remaining if point.hex not in selected]
    return families


def tone_anchor(swatches, quantile):
    by_tone = sorted(swatches, key=lambda point: (point.lightness, point.hex))
    total = fsum(point.coverage for point in by_tone)
    cumulative = 0
    for point in by_tone:
        cumulative += point.coverage
        if cumulative >= quantile * total:
            return point
    return by_tone[-1]


def selection_canvas(background, accent):
    return Color(background).mix(accent, 34 / 255, space="srgb")


def readable(lightness, chroma, hue, canvases, dark, *, selection_base=None):
    def at(tone):
        return paint(tone, chroma, hue)

    def passes(value):
        return all(contrast(value, canvas) >= 4.5 for canvas in canvases) and (
            selection_base is None or contrast(value, selection_canvas(selection_base, value)) >= 4.5
        )

    value = at(lightness)
    if passes(value):
        return value

    failing, passing = lightness, float(dark)
    for _ in range(10):
        midpoint = (failing + passing) / 2
        if passes(at(midpoint)):
            passing = midpoint
        else:
            failing = midpoint
    return at(passing)


def semantic_sources(families):
    matches = {}
    for family in families:
        points = defaultdict(list)
        for source in family.members:
            role = min(HUES, key=lambda key: distance(source.hue, HUES[key]))
            if distance(source.hue, HUES[role]) <= 27:
                points[role].append(source)
        for role, members in points.items():
            coverage = fsum(point.coverage for point in members)
            chroma = fsum(point.coverage * point.chroma for point in members) / coverage
            candidate = Family(members[0], coverage, chroma, tuple(members))
            if candidate.supported(0.02) and (role not in matches or coverage > matches[role].coverage):
                matches[role] = candidate
    return matches


# Keep the appearance usable while letting the observed tonal distribution move each role.
TONES = {
    "light": {
        "background": (0.88, 0.955, 0.996),
        "surface": (0.68, 0.885, 0.948),
        "foreground": (0.13, 0.165, 0.297),
        "muted": (0.34, 0.382, 0.535),
        "accent": (0.45, 0.385, 0.525),
    },
    "dark": {
        "background": (0.16, 0.145, 0.235),
        "surface": (0.34, 0.235, 0.333),
        "foreground": (0.87, 0.88, 0.968),
        "muted": (0.66, 0.65, 0.772),
        "accent": (0.55, 0.724, 0.835),
    },
}
CORE_CHROMA = {"background": 0.014, "surface": 0.023, "foreground": 0.023, "muted": 0.034}


def role_tone(point, band):
    _, lower, upper = band
    return lower + (upper - lower) * point.lightness


def role_chroma(point, maximum, slope=1):
    # Hue is unstable below this level in 8-bit sRGB.
    return min(point.chroma * slope, maximum) if point.chroma >= 0.003 else 0


def quiet_semantic_candidates(swatches):
    # A quiet color can support its nearest slot without becoming a theme accent.
    by_role = defaultdict(list)
    for point in swatches:
        role = min(HUES, key=lambda key: distance(point.hue, HUES[key]))
        if point.chroma >= 0.020 and distance(point.hue, HUES[role]) <= 27:
            by_role[role].append(point)
    options = defaultdict(list)
    for role, members in by_role.items():
        for seed in members:
            if seed.coverage < 0.006 or seed.chroma < CHROMATIC:
                continue
            neighbors = tuple(point for point in members if distance(point.hue, seed.hue) <= 12)
            coverage = fsum(point.coverage for point in neighbors)
            if coverage >= 0.02:
                options[role].append(Family(seed, coverage, seed.chroma, neighbors))
    return options


STATUS_ROLES = ("green", "yellow", "red")
STATUS_PAIRS = tuple(combinations(range(len(STATUS_ROLES)), 2))


def fit_semantic(mode, recipe, role, point, colors, substitute, chromatic=True):
    dark = mode == "dark"
    background, surface, accent = (colors[role] for role in ("background", "surface", "accent"))
    canvases = (background, surface, selection_canvas(background, accent))
    index = tuple(HUES).index(role)
    lightness = role_tone(point, TONES[mode]["accent"]) + (index - 3) * (0.006 if substitute else 0.003)
    chroma_limit = 0.18 if chromatic else 0.018
    return readable(
        lightness, role_chroma(point, chroma_limit, 0.63 if recipe == "Muted" else 0.92),
        point.hue, canvases, dark,
    )


def joint_status_sources(options, matches, balanced):
    # Keep the same measured anchors in Light/Dark. Pre-fit at most six candidates
    # per slot, then compare the actual hexadecimal colors users will see.
    fitted = []
    for role in STATUS_ROLES:
        incumbent = matches.get(role)
        candidates = [incumbent]
        if incumbent:
            candidates.extend(option for option in options.get(role, ())[:5] if option.source != incumbent.source)
        fitted.append([
            (candidate, tuple(
                Color(
                    fit_semantic(mode, "Balanced", role, candidate.source, colors, False)
                    if index else colors[role]
                ).convert("oklab").coords()
                for mode, colors in balanced.items()
            ))
            for index, candidate in enumerate(candidates)
        ])

    def measure(choice):
        return [
            [dist(choice[left][1][mode], choice[right][1][mode]) for left, right in STATUS_PAIRS]
            for mode in range(len(balanced))
        ]

    incumbent = tuple(candidates[0] for candidates in fitted)
    floors = [min(min(values), 0.04) for values in measure(incumbent)]

    def score(choice):
        modes = measure(choice)
        minima = [min(min(values), 0.04) for values in modes]
        if any(candidate < baseline for candidate, baseline in zip(minima, floors, strict=True)):
            return 0, 0
        combined = [value for distances in modes for value in distances]
        return min(minima), min(fsum(combined) / len(combined), 0.075)

    best = max(product(*fitted), key=score)
    return {**matches, **{role: match for role, (match, _) in zip(STATUS_ROLES, best, strict=True) if match}}


def render_roles(mode, recipe, swatches, main, secondary, matches, substitutes, balanced_accent, *, emphasize=False):
    bands = TONES[mode]
    dark = mode == "dark"
    muted = recipe == "Muted"
    vivid = recipe == "Vivid"
    varied = recipe == "Varied"
    anchors = {role: tone_anchor(swatches, band[0]) for role, band in bands.items()}
    if main:
        anchors["accent"] = main.source
    if varied and secondary:
        anchors["accent"] = secondary.source
    core_scale = 0.55 if muted else 0.84
    colors = {}
    for role in ("background", "surface"):
        point = anchors[role]
        lightness = role_tone(point, bands[role])
        if varied and role == "surface":
            if emphasize and secondary:
                lightness += 0.035 if dark else -0.03
            else:
                lightness += 0.018 if dark else -0.012
        limit = CORE_CHROMA[role] if main else 0.012
        colors[role] = paint(lightness, role_chroma(point, limit, core_scale), point.hue)
    canvases = tuple(colors.values())

    point = anchors["accent"]
    accent_tone = role_tone(point, bands["accent"])
    if muted:
        accent_tone += -0.02 if dark else 0.012
    elif vivid:
        accent_tone += (0.045 if emphasize else 0.018) * (1 if dark else -1)
    elif varied and not secondary:
        accent_tone += 0.032 if dark else -0.028
    chroma_limit = 0.21 if main else 0.012
    accent_chroma = role_chroma(point, chroma_limit, 0.55 if muted else 1 if vivid else 0.84)
    if muted:
        fitted = Color(balanced_accent).convert("oklch").coords(nans=False)[1]
        accent_chroma = min(accent_chroma, fitted * 0.78)
    accent = readable(accent_tone, accent_chroma, point.hue, canvases, dark, selection_base=canvases[0])
    if vivid and main:
        options = [accent, balanced_accent]
        options.extend(
            readable(accent_tone + shift, accent_chroma, point.hue, canvases, dark, selection_base=canvases[0])
            for shift in (-0.02, 0.02)
        )
        if emphasize:
            base_tone, base_chroma, _ = Color(balanced_accent).convert("oklch").coords(nans=False)

            def emphasis(value):
                lightness, chroma, _ = Color(value).convert("oklch").coords(nans=False)
                # Prefer a bolder tone when gamut clips chroma. Keep the source's
                # character by only gently trading chroma for that extra tonal weight.
                direction = (lightness - base_tone) * (1 if dark else -1)
                return chroma + max(0, direction) * 0.62 if chroma >= base_chroma * 0.82 else 0

            accent = max(options, key=emphasis)
        else:
            accent = max(options, key=lambda value: Color(value).convert("oklch").coords(nans=False)[1])
    colors["accent"] = accent
    text_canvases = (*canvases, selection_canvas(canvases[0], accent))
    for role in ("foreground", "muted"):
        point = anchors[role]
        limit = CORE_CHROMA[role] if main else 0.012
        colors[role] = readable(
            role_tone(point, bands[role]), role_chroma(point, limit, core_scale),
            point.hue, text_canvases, dark,
        )

    for index, role in enumerate(HUES):
        match = matches.get(role)
        if role in substitutes:
            point = substitutes[role]
        elif match:
            point = match.source
        else:
            # A quiet image has no evidence for a role hue. Use another observed tone.
            portion = 0.2 + index * 0.1
            point = tone_anchor(swatches, portion if dark else 1 - portion)
            substitutes[role] = point
        anchors[role] = point
        colors[role] = fit_semantic(
            mode, recipe, role, point, colors, role in substitutes, chromatic=bool(main or match),
        )
    sources = {role: point.hex for role, point in anchors.items()}
    provenance = {
        role: "tonal substitute" if role in substitutes else "sampled" if value == sources[role] else "adapted"
        for role, value in colors.items()
    }
    ordered = ("background", "surface", "foreground", "muted", "accent", *HUES)
    return {role: colors[role] for role in ordered}, sources, provenance


# These labels have adjacent use in syntax, text diagnostics and terminal palettes.
REGIONAL_ROLES = ("yellow", "orange", "green")
REGIONAL_PAIRS = tuple(combinations(REGIONAL_ROLES, 2))
CO_USE_PAIRS = (*REGIONAL_PAIRS, *(("red", role) for role in REGIONAL_ROLES),
                *(("green", role) for role in ("cyan", "blue", "purple", "foreground")))
VISIONS = (None, "protan", "deutan", "tritan")
DISTINCTION_TARGET = 0.04


def regional_options(regional_groups):
    # Each normalized photo contributes the same total grid area.
    counts = defaultdict(lambda: defaultdict(int))
    for photo in regional_groups:
        for role in REGIONAL_ROLES:
            for value, size in photo.get(role, ()):
                counts[role][value] += size
    area = len(regional_groups) * FINE_SIZE ** 2
    return {
        role: [
            Swatch(value, count / area, *Color(value).convert("oklch").coords(nans=False))
            for value, count in sorted(points.items(), key=lambda pair: (-pair[1], pair[0]))
        ]
        for role, points in counts.items()
    }


def refine_roles(recipe, observed):
    modes = ("light", "dark")
    baseline = {mode: recipe[mode].copy() for mode in modes}

    @lru_cache(maxsize=512)
    def perceptual(value, vision):
        color = Color(value)
        if vision:
            color.filter(vision, 1, method="machado", in_place=True).convert("srgb", in_place=True).clip()
        return color.convert("oklab").coords(nans=False)

    def delta(first, second, vision=None):
        return dist(perceptual(first, vision), perceptual(second, vision))

    def nearby_guard(role_colors):
        for mode in modes:
            previous = baseline[mode]
            current = {**previous, **role_colors[mode]}
            for left, right in CO_USE_PAIRS:
                for vision in VISIONS:
                    old = delta(previous[left], previous[right], vision)
                    if old < 0.04 and old - delta(current[left], current[right], vision) > 0.01:
                        return False
        return True

    def pair_distances(role_colors, mode):
        return [delta(role_colors[mode][left], role_colors[mode][right]) for left, right in REGIONAL_PAIRS]

    def score(role_colors):
        distances = [value for mode in modes for value in pair_distances(role_colors, mode)]
        return sum(min(DISTINCTION_TARGET, value) for value in distances), min(distances)

    def adjusted_color(value, mode, tone_shift, chroma_reduction=0):
        lightness, chroma, hue = Color(value).convert("oklch").coords(nans=False)
        fitted = paint(lightness + tone_shift, max(0, chroma - chroma_reduction), hue)
        _, fitted_chroma, fitted_hue = Color(fitted).convert("oklch").coords(nans=False)
        colors = baseline[mode]
        canvases = (colors["background"], colors["surface"],
                    selection_canvas(colors["background"], colors["accent"]))
        if (any(contrast(fitted, swatch) < 4.5 for swatch in canvases)
                or abs(fitted_chroma - chroma) > 0.012
                or (chroma >= CHROMATIC and distance(fitted_hue, hue) > 5)):
            return None
        return fitted

    candidates = []
    for role in REGIONAL_ROLES:
        starting = {mode: baseline[mode][role] for mode in modes}
        prior_hex = recipe["role_sources"]["light"][role]
        substitute = recipe["role_provenance"]["light"][role] == "tonal substitute"
        _, _, prior_hue = Color(prior_hex).convert("oklch").coords(nans=False)
        pool = [(prior_hex, substitute, False, starting)]
        for point in observed.get(role, ())[:8]:
            if point.hex == prior_hex:
                continue
            if not substitute and distance(point.hue, HUES[role]) > distance(prior_hue, HUES[role]) + 6:
                continue
            values = {mode: fit_semantic(mode, recipe["name"], role, point, baseline[mode], False) for mode in modes}
            pool.append((point.hex, False, True, values))
        candidates.append(pool[:6])

    def palette(choice):
        return {mode: {role: entry[3][mode] for role, entry in zip(REGIONAL_ROLES, choice, strict=True)}
                for mode in modes}

    def direct_grade(choice):
        colors = palette(choice)
        if not nearby_guard(colors):
            return (-1, -1, -1, -1, -1, -1)
        accurate = sum(not entry[1] for entry in choice)
        spread, closest = score(colors)
        improvement = 0
        for role, entry in zip(REGIONAL_ROLES, choice, strict=True):
            if not entry[2]:
                continue
            gains = [Color(colors[mode][role]).convert("oklch")[1] -
                     Color(baseline[mode][role]).convert("oklch")[1] for mode in modes]
            if min(gains) >= 0.015:
                improvement += min(min(gains), 0.035)
        retained = sum(not entry[2] for entry in choice)
        source_deviation = sum(
            delta(entry[0], entry[3][mode])
            for entry in choice for mode in modes
        )
        return accurate, spread, min(closest, DISTINCTION_TARGET), improvement, retained, -source_deviation

    chosen = max(product(*candidates), key=direct_grade)
    direct = palette(chosen)
    current = direct
    spread, closest = score(current)
    measured = any(entry[2] for entry in chosen)

    # Keep the source hue and chroma. Only try a few small changes from the fitted tone,
    # and choose the smallest qualifying move once the pair target is reached.
    if measured and closest < DISTINCTION_TARGET:
        offsets = (0.012, -0.012, 0.024, -0.024)
        if recipe["name"] in ("Vivid", "Varied"):
            offsets += (0.036, -0.036)
        best = (spread, -1e-12)
        strongest = current
        for role in REGIONAL_ROLES:
            for mode in modes:
                for shift in offsets:
                    fitted = adjusted_color(current[mode][role], mode, shift)
                    if not fitted:
                        continue
                    revised = {**current, mode: {**current[mode], role: fitted}}
                    grade = (score(revised)[0], -abs(shift))
                    if grade > best and nearby_guard(revised):
                        best = grade
                        strongest = revised
        current = strongest

        # An appearance that already clears the target stays as fitted. Try the
        # smallest passing change from the existing warm or cool substitute before
        # making a new shade from another source color.
        for mode in modes:
            if min(pair_distances(current, mode)) >= DISTINCTION_TARGET:
                continue
            previous = {**baseline[mode], **current[mode]}
            unresolved = [
                (left, right) for left, right in REGIONAL_PAIRS
                if delta(previous[left], previous[right]) < DISTINCTION_TARGET
            ]

            def repair(moves, mode=mode, previous=previous, current=current):
                fitted = {}
                for role, shift, reduction in moves:
                    value = adjusted_color(direct[mode][role], mode, shift, reduction)
                    if not value:
                        return None
                    fitted[role] = value
                revision = {**current, mode: {**current[mode], **fitted}}
                if min(pair_distances(revision, mode)) < DISTINCTION_TARGET or not nearby_guard(revision):
                    return None
                repaired = {**previous, **fitted}
                for left, right in CO_USE_PAIRS:
                    for vision in VISIONS:
                        before = delta(previous[left], previous[right], vision)
                        after = delta(repaired[left], repaired[right], vision)
                        if after < DISTINCTION_TARGET and before - after > 0.01:
                            return None
                movement = sum(delta(previous[role], value) for role, value in fitted.items())
                return movement, tuple(sorted(fitted.items())), revision

            endpoints = tuple(dict.fromkeys(role for pair in unresolved for role in pair))
            attempts = [[((role, shift, 0),) for role in endpoints for shift in offsets],
                        [((left, shift, 0), (right, -shift, 0))
                         for left, right in unresolved for shift in (-0.012, 0.012)],
                        [((role, shift, 0.005),) for role in endpoints for shift in (0, *offsets)]]
            for moves in attempts:
                passing = [result for move in moves if (result := repair(move))]
                if passing:
                    current = min(passing, key=lambda option: option[:2])[2]
                    break

    for role, (hex_value, substitute, from_region, _) in zip(REGIONAL_ROLES, chosen, strict=True):
        for mode in modes:
            recipe[mode][role] = current[mode][role]
            if from_region:
                recipe["role_sources"][mode][role] = hex_value
                recipe["role_provenance"][mode][role] = "regional sample" if current[mode][role] == hex_value else "regional adaptation"
            elif not substitute and current[mode][role] != baseline[mode][role]:
                recipe["role_provenance"][mode][role] = "adapted"
    return recipe


def source_suggestions(groups, method="normalized", *, version=VERSION, regions=()):
    swatches = combine_populations(groups)
    families = collect_families(swatches)
    supported = [family for family in families if family.supported(0.02)]
    chromatic_coverage = fsum(family.coverage for family in supported)
    credible = [family for family in supported if family.coverage >= (0.04 if chromatic_coverage >= 0.3 else 0.08)]
    dominant = credible[0] if credible else None
    alternate = next(
        (family for family in credible[1:] if distance(family.source.hue, dominant.source.hue) >= 35),
        None,
    )
    quiet = [point for point in swatches if point.chroma < CHROMATIC]
    tonal_swatches = swatches if dominant or not quiet else quiet
    anchors = semantic_sources(families)
    substitutes = {
        role: min(supported, key=lambda family: distance(family.source.hue, target)).source
        for role, target in HUES.items()
        if role not in anchors and dominant
    }
    if version >= JOINT_VERSION and method == "normalized":
        options = quiet_semantic_candidates(swatches)
        for role, candidates in options.items():
            if candidates and role not in anchors:
                anchors[role] = candidates[0]
                substitutes.pop(role, None)
        balanced = {
            mode: render_roles(
                mode, "Balanced", tonal_swatches, dominant, alternate, anchors, substitutes.copy(), None,
            )[0]
            for mode in TONES
        }
        anchors = joint_status_sources(options, anchors, balanced)
    choices = []
    for name in ("Balanced", "Muted", "Vivid", "Varied"):
        values = {}
        sources = {}
        provenance = {}
        for mode in ("light", "dark"):
            values[mode], sources[mode], provenance[mode] = render_roles(
                mode, name, tonal_swatches, dominant, alternate, anchors, substitutes.copy(),
                choices[0][mode]["accent"] if choices else None, emphasize=version >= JOINT_VERSION and method == "normalized",
            )
        choices.append({
            "name": name,
            "sources": sources["light"],
            "provenance": provenance["light"],
            "role_sources": sources,
            "role_provenance": provenance,
            **values,
        })
    if version >= VERSION and method == "normalized" and dominant and regions:
        observed = regional_options(regions)
        if observed:
            choices = [refine_roles(recipe, observed) for recipe in choices]
    return [point.hex for point in swatches[:POPULATION_COUNT]], choices, {
        "version": version,
        "method": method,
        "neutral": dominant is None,
        "families": [
            {"color": family.source.hex,
             "coverage": round(family.coverage, 5) if method == "normalized" else None}
            for family in credible
        ],
    }
