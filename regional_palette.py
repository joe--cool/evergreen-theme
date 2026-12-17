"""Find repeatable local colors in normalized inspiration images."""

from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from statistics import median

from coloraide import Color
from PIL import Image

from palette import HUES, distance

COARSE_SIZE = 84
FINE_SIZE = 112


def components(points):
    """Split a hue mask into four-neighbor connected regions."""
    remaining = set(points)
    for start in points:
        if start not in remaining:
            continue
        frontier = [start]
        region = []
        remaining.remove(start)
        while frontier:
            x, y = frontier.pop()
            region.append((x, y))
            for neighbor in ((x, y - 1), (x - 1, y), (x + 1, y), (x, y + 1)):
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    frontier.append(neighbor)
        yield region


def regional_colors(jpeg):
    """Return role candidates as observed hex/count pairs, with no stored position."""
    @lru_cache(maxsize=24000)
    def coordinates(rgb):
        color = Color("srgb", [channel / 255 for channel in rgb]).convert("oklch")
        return color.coords(nans=False)

    def masks(image, size):
        result = defaultdict(dict)
        pixels = image.resize((size, size), Image.Resampling.BOX).get_flattened_data()
        for index, rgb in enumerate(pixels):
            if max(rgb) - min(rgb) < 7:
                continue
            lightness, chroma, hue = coordinates(rgb)
            if chroma < 0.027 or lightness < 0.19:
                continue
            role = min(HUES, key=lambda key: distance(hue, HUES[key]))
            if distance(hue, HUES[role]) <= 24:
                result[role][index % size, index // size] = (rgb, lightness, chroma, hue)
        return result

    with Image.open(BytesIO(jpeg), formats=["JPEG"]) as image:
        image.draft("RGB", (512, 512))
        image = image.convert("RGB")
        coarse = masks(image, COARSE_SIZE)
        fine = masks(image, FINE_SIZE)

    def coherent(role, chroma_cut):
        coarse_mask = {point: value for point, value in coarse[role].items() if value[2] >= chroma_cut}
        fine_mask = {point: value for point, value in fine[role].items() if value[2] >= chroma_cut}
        coarse_regions = [set(region) for region in components(coarse_mask) if len(region) >= 4]
        fine_regions = sorted(components(fine_mask), key=len, reverse=True)
        found = []
        for region in fine_regions:
            if len(region) < 8:
                break
            if len({x for x, _ in region}) < 2 or len({y for _, y in region}) < 2:
                continue
            projected = [
                (int((x + 0.5) * COARSE_SIZE / FINE_SIZE), int((y + 0.5) * COARSE_SIZE / FINE_SIZE))
                for x, y in region
            ]
            if not any(sum(point in mask for point in projected) * 4 >= len(region) for mask in coarse_regions):
                continue
            samples = [fine_mask[point] for point in region]
            tones, chromas, hues = (median(value[index] for value in samples) for index in (1, 2, 3))

            def proximity(sample, tones=tones, chromas=chromas, hues=hues):
                rgb, lightness, chroma, hue = sample
                return (lightness - tones) ** 2 + (chroma - chromas) ** 2 + (distance(hue, hues) / 360) ** 2, rgb

            observed = min(samples, key=proximity)
            found.append(("#{:02x}{:02x}{:02x}".format(*observed[0]), len(region)))
            stronger = [sample for sample in samples if sample[2] >= chromas + 0.012]
            if len(stronger) >= max(2, len(samples) // 5):
                # Select a supported typical stronger color, never the most saturated pixel.
                strong_chroma = median(sample[2] for sample in stronger)
                stronger_sample = min(stronger, key=lambda item: (abs(item[2] - strong_chroma), proximity(item)))
                found.append(("#{:02x}{:02x}{:02x}".format(*stronger_sample[0]), len(region)))
            if len(found) >= 3:
                break
        return found

    result = {}
    for role in fine:
        candidates = {}
        for hex_value, size in (*coherent(role, 0.027), *coherent(role, 0.065)):
            candidates[hex_value] = max(candidates.get(hex_value, 0), size)
        if candidates:
            result[role] = [[hex_value, size] for hex_value, size in candidates.items()]
    return result
