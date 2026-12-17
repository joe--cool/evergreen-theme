from coloraide import Color
from PIL import Image

from palette import HUES, distance, generate, samples


def hue(value):
    return Color(value).convert("oklch")["h"]


def test_independent_hue_anchors_across_photos():
    # A small blue photo should still inform blue when the other source is large and red.
    red = samples(Image.new("RGB", (640, 480), "#db4140"))
    blue = samples(Image.new("RGB", (32, 32), "#327ac9"))
    _, paired = generate([red, blue])
    _, red_only = generate([red])
    _, blue_only = generate([blue])
    for pair, warm, cool in zip(paired, red_only, blue_only):
        assert pair["sources"] == {"red": red[0], "blue": blue[0]}
        for mode in ("light", "dark"):
            assert pair[mode]["red"] == warm[mode]["red"]
            assert pair[mode]["blue"] == cool[mode]["blue"]
            for role, source in pair["sources"].items():
                assert distance(hue(pair[mode][role]), hue(source)) < 6
            for role in HUES:
                assert Color(pair[mode][role]).contrast(pair[mode]["surface"]) >= 4.5


def test_grayscale_uses_deliberate_fallbacks():
    _, choices = generate([["#ffffff", "#888888", "#141414"]])
    balanced, vivid = choices[:2]
    for pair in choices:
        assert not pair["sources"]
    for mode in ("light", "dark"):
        for pair in (balanced, vivid):
            assert distance(hue(pair[mode]["accent"]), 162) < 6
        for role, target in HUES.items():
            assert distance(hue(balanced[mode][role]), target) < 16


def test_unmatched_hues_do_not_replace_semantic_roles():
    _, choices = generate([["#f6aabc", "#929391"]])
    for pair in choices:
        assert "green" not in pair["sources"]
        for mode in ("light", "dark"):
            assert distance(hue(pair[mode]["green"]), HUES["green"]) < 15
