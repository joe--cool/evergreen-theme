import json
import sqlite3
from io import BytesIO
from itertools import combinations
from math import dist
from pathlib import Path

from coloraide import Color
from PIL import Image, ImageDraw
from test_access import USERS, instance, sign_in
from test_app import create, token

from app import photo_data
from design_palette import contrast
from palette import PREVIEW_ROLES, distance, generate, paint
from regional_palette import regional_colors
from source_palette import (
    JOINT_VERSION,
    LEGACY_VERSION,
    VERSION,
    sample_populations,
    source_suggestions,
)


def populations(base, size=(640, 480), overlay=None):
    image = Image.new("RGB", size, base)
    if overlay:
        portion, value = overlay
        image.paste(value, (0, 0, round(size[0] * portion), size[1]))
    jpeg = BytesIO()
    image.save(jpeg, "JPEG", quality=94)
    return sample_populations(jpeg.getvalue())


def oklch(value):
    return Color(value).convert("oklch").coords(nans=False)


def test_population_attenuates_tiny_saturated_outlier_and_keeps_observed_hue():
    groups = [populations("#848f9e", (1000, 600), (0.01, "#279747"))]
    swatches, (balanced, muted, vivid, varied), analysis = source_suggestions(groups)
    assert sum(count for _, count in groups[0]) == 112**2
    assert len(analysis["families"]) == 1
    assert analysis["families"][0]["coverage"] > 0.95
    assert balanced["sources"]["accent"] == analysis["families"][0]["color"] == swatches[0]
    assert balanced["provenance"]["green"] == "tonal substitute"
    assert balanced["sources"]["green"] == balanced["sources"]["accent"]
    for mode in ("light", "dark"):
        _, chroma, hue = oklch(balanced[mode]["accent"])
        assert distance(hue, 253) < 10
        assert oklch(muted[mode]["accent"])[1] < chroma < oklch(vivid[mode]["accent"])[1]
        assert distance(oklch(varied[mode]["accent"])[2], hue) < 12


def test_neutral_tints_are_small_and_keep_measured_temperature():
    for value, expected in (("#9198a1", 255), ("#a19e97", 87), ("#929292", None)):
        _, recipes, analysis = source_suggestions([populations(value)])
        assert analysis["neutral"]
        assert analysis["families"] == []
        for recipe in recipes:
            for mode in ("light", "dark"):
                for role in ("background", "surface", "foreground", "muted", "accent"):
                    _, chroma, hue = oklch(recipe[mode][role])
                    assert chroma < 0.015
                    if expected is None:
                        assert chroma < 0.0001 and recipe["role_sources"][mode][role] == value
                    else:
                        assert distance(hue, expected) < 22
            assert set(recipe["provenance"]) == set(PREVIEW_ROLES)


def test_opposing_inputs_do_not_average_to_an_unobserved_hue():
    groups = [populations("#4e8883", overlay=(0.55, "#aa7460"))]
    _, (balanced, _, _, varied), analysis = source_suggestions(groups)
    assert [round(item["coverage"], 1) for item in analysis["families"]] == [0.5, 0.4]
    assert distance(oklch(balanced["dark"]["accent"])[2], 40) < 10
    assert distance(oklch(varied["dark"]["accent"])[2], 188) < 10

    distant_sizes = [populations("#db4140", (640, 480)), populations("#327ac9", (26, 30))]
    result = source_suggestions(distant_sizes)
    assert result == source_suggestions(distant_sizes[::-1])
    assert [family["coverage"] for family in result[2]["families"]] == [0.5, 0.5]

    magenta_edge, red_edge = paint(0.5, 0.13, 352), paint(0.5, 0.13, 8)
    _, recipes, summary = source_suggestions([[[magenta_edge, 550], [red_edge, 450]]])
    assert len(summary["families"]) == 1 and summary["families"][0]["coverage"] == 1
    assert distance(oklch(recipes[0]["dark"]["accent"])[2], 5) < 30
    assert recipes[0]["sources"]["red"] == red_edge


def test_each_recipe_uses_readable_opaque_roles_after_gamut_fit():
    for value in ("#ff0000", "#0000ff", "#ff6e1a", "#0aeeee", "#6a23d0", "#ffee17", "#929292"):
        _, recipes, _ = source_suggestions([populations(value)])
        assert [recipe["name"] for recipe in recipes] == ["Balanced", "Muted", "Vivid", "Varied"]
        for recipe in recipes:
            for mode in ("light", "dark"):
                colors = recipe[mode]
                assert set(colors) == set(PREVIEW_ROLES)
                assert all(len(hex_value) == 7 for hex_value in colors.values())
                for canvas in ("background", "surface"):
                    assert all(
                        contrast(colors[role], colors[canvas]) >= 4.5
                        for role in PREVIEW_ROLES if role not in ("background", "surface")
                    )
        for mode in ("light", "dark"):
            balanced_tone, balanced_chroma, _ = oklch(recipes[0][mode]["accent"])
            muted_chroma = oklch(recipes[1][mode]["accent"])[1]
            vivid_tone, vivid_chroma, _ = oklch(recipes[2][mode]["accent"])
            assert muted_chroma <= balanced_chroma + 1e-12
            if vivid_chroma < balanced_chroma - 1e-12:
                assert vivid_chroma >= 0.82 * balanced_chroma
                assert (vivid_tone - balanced_tone) * (1 if mode == "dark" else -1) > 0


def test_reanalysis_is_authorized_additive_and_preserves_saved_public_bytes(tmp_path):
    app = instance(
        tmp_path, EVERGREEN_USERS=USERS, EVERGREEN_PUBLICATION="admin-approval",
        EVERGREEN_API_HOST="localhost", EVERGREEN_API_LIMIT_STORAGE="memory://",
    )
    alice = sign_in(app.test_client(), "alice")
    bob = sign_in(app.test_client(), "bob")
    visitor = app.test_client()
    theme = create(alice, "Source Provenance")
    slug = theme["slug"]
    action = f"/themes/{slug}/suggestions"
    public = f"/api/v1/themes/{slug}"
    download = f"/themes/{slug}/export/design-css?mode=light"

    # Model a saved legacy palette that has an approved public state and manual colors.
    with sqlite3.connect(tmp_path / "evergreen.sqlite3") as database:
        theme = json.loads(database.execute("SELECT body FROM themes WHERE slug=?", (slug,)).fetchone()[0])
        theme.pop("source_analysis")
        theme.pop("palette_version")
        for photo in theme["photos"]:
            photo.pop("sample_populations")
        theme["samples"], theme["suggestions"] = generate([photo["samples"] for photo in theme["photos"]])
        theme["light"]["accent"] = "#7e1b44"
        theme["dark"]["accent"] = "#e5b595"
        theme["published"] = True
        theme["publication_status"] = "published"
        database.execute("UPDATE themes SET body=? WHERE slug=?", (json.dumps(theme), slug))

    prior = visitor.get(download)
    assert prior.status_code == 200
    assert alice.get(action).status_code == 405
    assert visitor.post(action).status_code == 403
    assert bob.post(action).status_code == 404
    assert alice.post(action, headers={"X-CSRF-Token": "bad"}).status_code == 403
    assert alice.post(action, base_url="https://unrecognized.invalid").status_code == 404
    result = alice.post(action)
    assert result.status_code == 200
    assert set(result.json) == {"samples", "suggestions", "source_analysis"}
    assert result.json["source_analysis"]["method"] == "normalized"
    assert [recipe["name"] for recipe in result.json["suggestions"]] == ["Balanced", "Muted", "Vivid", "Varied"]

    after = visitor.get(download)
    assert after.status_code == prior.status_code
    assert after.data == prior.data
    assert after.headers["Content-Disposition"] == prior.headers["Content-Disposition"]
    public_result = visitor.get(public)
    assert public_result.status_code == 200
    for key in (b'"source_analysis"', b'"sample_populations"', b'"regional_samples"', b'"suggestions"', b'"provenance"'):
        assert key not in public_result.data
        assert key not in after.data

    with sqlite3.connect(tmp_path / "evergreen.sqlite3") as database:
        current = json.loads(database.execute("SELECT body FROM themes WHERE slug=?", (slug,)).fetchone()[0])
        for key in ("light", "dark", "published", "publication_status", "owner"):
            assert current[key] == theme[key]
        assert "palette_version" not in current

    native = app.test_client()
    sign_in(native, "alice")
    native.environ_base.pop("HTTP_ACCEPT")
    redirect = native.post(f"{action}?mode=dark&appearance=light", data={"csrf_token": token(native, "/login")})
    assert redirect.status_code == 303
    assert redirect.location == f"/themes/{slug}?mode=dark&appearance=light#palettes"

    editor = f"/themes/{slug}"
    wrong = alice.patch(editor, json={"palette_recipe": "Vivid"})
    assert wrong.status_code == 409
    assert visitor.get(download).data == prior.data
    recipe = result.json["suggestions"][0]
    applied = alice.patch(editor, json={"palette_recipe": recipe["name"], "light": recipe["light"], "dark": recipe["dark"]})
    assert applied.status_code == 200
    assert applied.json["palette_version"] == VERSION
    assert applied.json["light"] == recipe["light"] and applied.json["dark"] == recipe["dark"]


def test_reanalysis_labels_legacy_rank_fallback_when_normalized_image_is_missing(tmp_path):
    app = instance(tmp_path, EVERGREEN_ACCESS="open")
    guest = app.test_client()
    guest.get("/create")
    with guest.session_transaction() as session:
        csrf = session["csrf"]
    guest.environ_base.update(HTTP_X_CSRF_TOKEN=csrf, HTTP_ACCEPT="application/json")
    created = create(guest, "Ranked Fallback")
    slug = created["slug"]

    with sqlite3.connect(tmp_path / "evergreen.sqlite3") as database:
        database.execute("DELETE FROM media WHERE theme=? AND photo=?", (slug, created["photos"][0]["slug"]))

    mixed = guest.post(f"/themes/{slug}/suggestions")
    assert mixed.status_code == 200
    assert mixed.json["source_analysis"]["method"] == "mixed"
    assert all(family["coverage"] is None for family in mixed.json["source_analysis"]["families"])

    with sqlite3.connect(tmp_path / "evergreen.sqlite3") as database:
        database.execute("DELETE FROM media WHERE theme=?", (slug,))

    result = guest.post(f"/themes/{slug}/suggestions")
    assert result.status_code == 200
    assert result.json["source_analysis"]["method"] == "ranked"
    assert all(family["coverage"] is None for family in result.json["source_analysis"]["families"])
    with sqlite3.connect(tmp_path / "evergreen.sqlite3") as database:
        record = json.loads(database.execute("SELECT body FROM themes WHERE slug=?", (slug,)).fetchone()[0])
        assert record["light"] == created["light"]
        assert record["dark"] == created["dark"]



def test_tone_variation_comes_from_source_instead_of_a_fixed_gray_palette():
    gray, pale = ("#929292", "#cdcdcd")
    gray_choices = source_suggestions([[[gray, 10]]])[1]
    pale_choices = source_suggestions([[[pale, 10]]])[1]
    assert gray_choices == source_suggestions([[[gray, 10]]])[1]
    for previous, next_choice in zip(gray_choices, pale_choices, strict=True):
        for mode in ("light", "dark"):
            assert set(previous["role_sources"][mode].values()) == {gray}
            assert set(next_choice["role_sources"][mode].values()) == {pale}
            assert all(previous[mode][role] != next_choice[mode][role] for role in PREVIEW_ROLES)
            assert all(oklch(value)[1] < 0.0001 for value in previous[mode].values())
            assert previous["role_provenance"][mode]["green"] == "tonal substitute"


def test_monochrome_source_cannot_create_unobserved_semantic_hues():
    _, recipes, _ = source_suggestions([populations("#bf3138")])
    for recipe in recipes:
        for mode in ("light", "dark"):
            anchor = recipe["role_sources"][mode]["accent"]
            for role in ("green", "cyan", "blue", "purple"):
                assert recipe["role_sources"][mode][role] == anchor
                assert recipe["role_provenance"][mode][role] == "tonal substitute"
                assert distance(oklch(anchor)[2], oklch(recipe[mode][role])[2]) < 10


def test_normalized_preset_has_two_distinct_measured_status_anchors():
    image_path = Path(__file__).resolve().parents[1] / "static/photos/reflecting-rainier.jpg"
    normalized, _, _ = photo_data(image_path)
    groups = [sample_populations(normalized)]
    _, previous, _ = source_suggestions(groups, version=LEGACY_VERSION)
    _, current, analysis = source_suggestions(groups)

    assert analysis["version"] == VERSION
    for mode in ("light", "dark"):
        old, new = previous[0][mode], current[0][mode]
        sources = current[0]["role_sources"][mode]
        assert (sources["green"], sources["yellow"]) == ("#697466", "#baa980")
        assert new["accent"] == old["accent"]
        assert dist(*(Color(new[role]).convert("oklab").coords() for role in ("green", "yellow"))) >= 0.04
        assert min(contrast(new[role], new[panel])
                   for role in ("green", "yellow", "red") for panel in ("surface", "background")) >= 4.5


def test_quiet_role_recovers_adjacent_populations_but_does_not_promote_noise():
    for size in ((400, 300), (1600, 1200), (130, 510), (112, 112)):
        width, height = size
        image = Image.new("RGB", size, "#596e90")
        draw = ImageDraw.Draw(image)
        draw.rectangle((width * .15, height * .34, width * .30, height * .54), fill="#697466")
        draw.rectangle((width * .57, height * .58, width * .77, height * .78), fill="#baa980")
        stream = BytesIO()
        image.save(stream, "PNG")
        normalized, _, _ = photo_data(BytesIO(stream.getvalue()))
        _, recipes, _ = source_suggestions([sample_populations(normalized)])
        assert distance(oklch(recipes[0]["sources"]["green"])[2], 139) <= 8

    locations = (
        [(x, y) for x in range(20, 40) for y in range(20, 40)],
        [(x, y) for x in range(1, 101, 5) for y in range(1, 101, 5)],
    )
    recovered = []
    for pixels in locations:
        image = Image.new("RGB", (112, 112), "#637d92")
        ImageDraw.Draw(image).point(pixels, fill="#586c54")
        jpeg = BytesIO()
        image.save(jpeg, "JPEG", quality=94)
        _, choices, _ = source_suggestions([sample_populations(jpeg.getvalue())])
        recovered.append(choices[0]["provenance"]["green"])
    assert recovered == ["adapted", "tonal substitute"]

    groups = [[("#848f9e", 12419), ("#10c431", 125)]]
    assert source_suggestions(groups)[1][0] == source_suggestions(groups, version=LEGACY_VERSION)[1][0]
    # Estimated coverage from rank is unsuitable for the relaxed semantic gate.
    groups = [[("#848f9e", 99), ("#697466", 3)]]
    assert source_suggestions(groups, "ranked")[1] == source_suggestions(groups, "ranked", version=LEGACY_VERSION)[1]


def test_bolder_source_tone_is_visible_in_both_appearances_without_a_new_hue():
    image_path = Path(__file__).resolve().parents[1] / "static/photos/reflecting-rainier.jpg"
    normalized, _, _ = photo_data(image_path)
    _, (balanced, muted, vivid, varied), _ = source_suggestions([sample_populations(normalized)])
    for mode in ("light", "dark"):
        old, bold = [recipe[mode]["accent"] for recipe in (balanced, vivid)]
        assert dist(Color(old).convert("oklab").coords(), Color(bold).convert("oklab").coords()) >= 0.04
        assert oklch(muted[mode]["accent"])[1] < oklch(old)[1]
        assert distance(oklch(old)[2], oklch(bold)[2]) < 4
        assert distance(oklch(old)[2], oklch(varied[mode]["accent"])[2]) >= 35


def test_recipe_emphasis_retains_existing_close_pairs_on_weak_sources():
    def appearance(hex_value, simulation):
        color = Color(hex_value)
        if simulation:
            color.filter(simulation, 1, method="machado", in_place=True).convert("srgb", in_place=True).clip()
        return color.convert("oklab").coords()

    for color, index, pair in (
        ("#b9b0a1", 2, ("yellow", "red")),
        ("#9aa8af", 3, ("green", "purple")),
    ):
        groups = [populations(color, size=(112, 112))]
        _, previous, _ = source_suggestions(groups, version=LEGACY_VERSION)
        _, current, _ = source_suggestions(groups)
        for mode in ("light", "dark"):
            for sim in (None, "protan", "deutan", "tritan"):
                old, new = (dist(*(appearance(recipe[index][mode][role], sim) for role in pair))
                            for recipe in (previous, current))
                assert old >= 0.04 or new >= old - 0.01


def test_regional_yellow_recovers_connected_evidence_and_preserves_green_fidelity():
    folder = Path(__file__).resolve().parents[1] / "static/photos"
    targets = (
        ("reflecting-rainier.jpg", "#b6a54e", ("#525c4f", "#b2bdaf"), .08),
        ("rialto-afterglow.jpg", "#f1d471", ("#884938", "#f1a995"), .08),
    )
    for filename, yellow, saved_green, green_yellow_minimum in targets:
        normalized, _, _ = photo_data(folder / filename)
        samples = [sample_populations(normalized)]
        evidence = regional_colors(normalized)
        assert evidence == regional_colors(normalized)
        assert any(value == yellow for value, _ in evidence["yellow"])
        _, old, _ = source_suggestions(samples, version=JOINT_VERSION)
        _, current, _ = source_suggestions(samples, regions=[evidence])
        assert current == source_suggestions(samples, regions=[evidence])[1]
        for mode, green in zip(("light", "dark"), saved_green, strict=True):
            assert current[0]["role_sources"][mode]["yellow"] == yellow
            assert current[0]["role_provenance"][mode]["yellow"] == "regional adaptation"
            assert current[0][mode]["green"] == green
            assert current[0][mode]["accent"] == old[0][mode]["accent"]
            a, b = (current[0][mode][role] for role in ("green", "yellow"))
            assert dist(Color(a).convert("oklab").coords(), Color(b).convert("oklab").coords()) >= green_yellow_minimum
        if filename == "rialto-afterglow.jpg":
            assert not evidence.get("green")
            assert current[0]["role_provenance"]["light"]["green"] == "tonal substitute"


def test_regional_mask_requires_coherence_across_two_sampling_scales():
    original = Image.new("RGB", (112, 112), "#53617a")
    masks = (
        [(x, y) for x in range(24, 31) for y in range(32, 39)],
        [(x, y) for x in range(10, 101, 15) for y in range(10, 101, 15)],
    )
    for quality in (70, 85, 94):
        measured = []
        for points in masks:
            image = original.copy()
            ImageDraw.Draw(image).point(points, fill="#f4d471")
            jpeg = BytesIO()
            image.save(jpeg, "JPEG", quality=quality)
            measured.append(regional_colors(jpeg.getvalue()))
        assert measured[0].get("yellow")
        assert not measured[1].get("yellow")


def test_equal_regional_inputs_preserve_main_accent_and_order_independence():
    groups = [[("#5a6e91", 12000), ("#a19e97", 544)], [("#80434c", 51), ("#aa6a70", 49)]]
    regions = [{"yellow": [["#f1d471", 8]]}, {"orange": [["#ebb082", 24]]}]
    _, normal, _ = source_suggestions(groups)
    _, new, _ = source_suggestions(groups, regions=regions)
    assert source_suggestions(groups, regions=regions) == source_suggestions(groups[::-1], regions=regions[::-1])
    assert all(choice[mode]["accent"] == other[mode]["accent"]
               for choice, other in zip(new, normal, strict=True) for mode in ("light", "dark"))
    assert source_suggestions(groups, "mixed", regions=regions) == source_suggestions(groups, "mixed")



def test_rialto_tonal_fallback_meets_the_co_use_target_without_inventing_green():
    image_path = Path(__file__).resolve().parents[1] / "static/photos/rialto-afterglow.jpg"
    jpeg, _, _ = photo_data(image_path)
    evidence = regional_colors(jpeg)
    assert "green" not in evidence
    _, choices, _ = source_suggestions([sample_populations(jpeg)], regions=[evidence])
    for recipe in choices:
        for mode in ("light", "dark"):
            roles = recipe[mode]
            assert recipe["role_provenance"][mode]["green"] == "tonal substitute"
            source = recipe["role_sources"][mode]["green"]
            assert distance(oklch(roles["green"])[2], oklch(source)[2]) < 5
            for left, right in combinations(("green", "yellow", "orange"), 2):
                assert dist(*(Color(roles[role]).convert("oklab").coords() for role in (left, right))) >= 0.04
                for simulation in ("protan", "deutan", "tritan"):
                    projected = [Color(roles[role]).filter(simulation, 1, method="machado")
                                 .convert("srgb").clip().convert("oklab").coords()
                                 for role in (left, right)]
                    assert dist(*projected) >= 0.02


def test_unrepresented_roles_can_remain_close_on_single_hue_sources():
    image = Image.new("RGB", (112, 112), "#a74436")
    jpeg = BytesIO()
    image.save(jpeg, "JPEG", quality=94)
    groups = [sample_populations(jpeg.getvalue())]
    evidence = regional_colors(jpeg.getvalue())
    assert "green" not in evidence
    assert source_suggestions(groups, regions=[evidence]) == source_suggestions(groups)
