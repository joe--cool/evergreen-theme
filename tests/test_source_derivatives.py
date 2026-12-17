from coloraide import Color

from design_palette import design_palette
from palette import distance
from source_palette import source_suggestions


def coords(value):
    return Color(value).convert("oklch").coords(nans=False)


def themed(sources, recipe=0):
    _, generated, _ = source_suggestions([sources])
    return {"name": "Derived", "slug": "derived", "palette_version": 3,
            **{mode: generated[recipe][mode] for mode in ("light", "dark")}}


def test_saved_source_version_controls_derivation_without_public_schema_change():
    record = themed([["#929292", 12544]])
    for mode in ("light", "dark"):
        source = design_palette(record, mode)
        old = design_palette({**record, "palette_version": 2}, mode)
        absent = design_palette({key: value for key, value in record.items() if key != "palette_version"}, mode)
        assert old == absent
        assert source.keys() == old.keys()
        assert source["roles"] == old["roles"] == record[mode]
        assert source["schema_version"] == old["schema_version"]
        assert all(coords(swatch["color"])[1] < 1e-6 for ramp in source["ramps"].values() for swatch in ramp)
        assert all(coords(swatch["color"])[1] < 1e-6 for group in source["charts"].values() for swatch in group)
        assert any(coords(swatch["color"])[1] > 0.05 for swatch in old["charts"]["categorical"])
        assert [len(source["charts"][family]) for family in
                ("categorical", "categorical_extended", "sequential", "diverging")] == [6, 12, 5, 7]


def test_derived_tones_remain_in_a_saved_color_family_and_keep_measured_contrast():
    for photo in (
        [["#ad392e", 12544]], [["#a19e97", 12544]],
        [["#ab7460", 6800], ["#4d8882", 5744]], [["#1a5a84", 7600], ["#81b67d", 4944]],
    ):
        record = themed(photo)
        for mode in ("light", "dark"):
            result = design_palette(record, mode)
            seeds = [coords(value) for value in result["roles"].values()]
            for ramp in result["ramps"].values():
                values = [coords(item["color"])[0] for item in ramp]
                assert values == sorted(values, reverse=True)
            for collection in (*result["ramps"].values(), *result["charts"].values()):
                for item in collection:
                    _, chroma, hue = coords(item["color"])
                    if chroma >= 0.025:
                        assert any(distance(hue, other_hue) <= 15 and chroma <= other_chroma + 0.009
                                   for _, other_chroma, other_hue in seeds)
            assert result["charts"]["categorical"] == result["charts"]["categorical_extended"][:6]
            assert all(item["canvas_passes"] for group in result["charts"].values() for item in group)
            assert len({item["color"] for item in result["charts"]["categorical_extended"]}) == 12


def test_equal_saved_roles_keep_truthful_tonal_ramps_and_labeled_chart_slots():
    record = themed([["#929292", 12544]])
    for mode in ("light", "dark"):
        record[mode] = dict.fromkeys(record[mode], "#929292")
        result = design_palette(record, mode)
        for ramp in result["ramps"].values():
            assert {item["color"] for item in ramp} == {"#929292"}
        assert {len(result["charts"][key]) for key in ("sequential", "diverging")} == {5, 7}
        assert all(item["canvas_passes"] for group in result["charts"].values() for item in group)
