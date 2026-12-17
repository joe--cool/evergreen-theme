import ast
import json
import re
from html import unescape

import pytest
from coloraide import Color
from test_app import create, image

from design_palette import design_palette, text_pair_example
from palette import PREVIEW_ROLES, generate

pytest_plugins = ("test_app",)


@pytest.mark.parametrize(
    "groups", [[["#60754a"]], [["#de4412"], ["#0075d2"]], [["#cccccc"]]]
)
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_derived_ramps_and_charts(groups, mode):
    _, recipes = generate(groups)
    theme = {"name": "A grove", "slug": "a-grove", **recipes[0]}
    palette = design_palette(theme, mode)
    assert design_palette(theme, mode) == palette
    assert palette["roles"] == theme[mode]
    assert palette["roles"] is not theme[mode]
    for stops in palette["ramps"].values():
        assert [item["step"] for item in stops] == list(range(100, 1000, 100))
        levels = [Color(item["color"]).convert("oklch")[0] for item in stops]
        assert levels == sorted(set(levels), reverse=True)
        for item in stops:
            assert (
                Color(item["color"]).contrast(item["ink"]) == item["ink_ratio"] >= 4.5
            )
    for role, step in palette["neutral_roles"].items():
        lightness = Color(theme[mode][role]).convert("oklch")[0]
        closest = min(
            palette["ramps"]["neutral"],
            key=lambda item: abs(Color(item["color"]).convert("oklch")[0] - lightness),
        )
        assert closest["step"] == step

    charts = palette["charts"]
    assert {family: len(items) for family, items in charts.items()} == {
        "categorical": 6,
        "categorical_extended": 12,
        "sequential": 5,
        "diverging": 7,
    }
    assert charts["categorical_extended"][:6] == charts["categorical"]
    background = palette["roles"]["background"]
    for items in charts.values():
        assert len({item["color"] for item in items}) == len(items)
        for item in items:
            assert item["canvas_ratio"] == Color(background).contrast(item["color"])
            assert item["canvas_passes"] == (item["canvas_ratio"] >= 3)
    sequential = [item["canvas_ratio"] for item in charts["sequential"]]
    assert sequential == sorted(sequential)
    diverging = [item["canvas_ratio"] for item in charts["diverging"]]
    assert diverging[:4] == sorted(diverging[:4], reverse=True)
    assert diverging[3:] == sorted(diverging[3:])


def test_manual_gray_edits_keep_exact_values_and_contrast_status():
    _, recipes = generate([["#ffffff"]])
    colors = dict.fromkeys(recipes[0]["dark"], "#777777")
    colors["background"] = "#070707"
    theme = {"name": "Shadows", "slug": "shadows", "dark": colors}
    palette = design_palette(theme, "dark")
    assert palette["roles"] == colors
    body_text = palette["contrast"][0]
    assert body_text["ratio"] == pytest.approx(4.4983480864)
    assert round(body_text["ratio"], 2) == body_text["minimum"] == 4.5
    assert not body_text["passes"]
    assert len({item["color"] for item in palette["charts"]["categorical"]}) == 6
    assert design_palette(theme, "dark") == palette
    theme["dark"]["background"] = "#777777"
    charts = design_palette(theme, "dark")["charts"]
    sequential = [item["canvas_ratio"] for item in charts["sequential"]]
    assert sequential == sorted(sequential)
    assert all(item["canvas_passes"] for item in charts["categorical_extended"])


def test_photo_uploads_repeat_the_extended_palette(author):
    first = create(author, "Same photos first")
    second = create(author, "Same photos again")
    different = author.post(
        "/themes", data={"name": "Different photos", "photos": [image("green"), image("yellow")]}
    )
    assert different.status_code == 200

    def exported(theme, mode):
        result = author.get(f"/themes/{theme['slug']}/export/design-json?mode={mode}")
        assert result.status_code == 200
        payload = result.json
        del payload["theme"]
        return payload

    for mode in ("light", "dark"):
        palette = exported(first, mode)
        assert exported(second, mode) == palette
        assert exported(different.json, mode)["ramps"] != palette["ramps"]


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_bundled_design_files_and_page_use_same_tokens(app, mode):
    guest = app.test_client()
    path = "/themes/rialto"

    def download(kind, extension):
        response = guest.get(f"{path}/export/{kind}?mode={mode}")
        assert response.status_code == 200
        assert response.headers["Content-Disposition"] == (
            f"attachment; filename=rialto-{mode}-{kind}.{extension}"
        )
        assert response.cache_control.no_store
        return response

    palette = download("design-json", "json").json
    assert palette["schema_version"] == 1
    assert palette["mode"] == mode
    assert palette["theme"]["slug"] == "rialto"
    assert "photos" not in palette
    css = download("design-css", "css").get_data(as_text=True)
    assert palette["roles"] == json.loads(download("json", "json").data)
    expected = dict(palette["roles"])
    for kind, families in (("ramp", palette["ramps"]), ("chart", palette["charts"])):
        for family, items in families.items():
            css_family = family.replace("_", "-")
            expected.update(
                {f"{kind}-{css_family}-{item['step']}": item["color"] for item in items}
            )
            if kind == "ramp":
                expected.update(
                    {f"ramp-{css_family}-{item['step']}-ink": item["ink"] for item in items}
                )
    assert dict(re.findall(r"--evergreen-([\w-]+): (#[\da-f]{6});", css)) == expected

    spec = download("design-vega", "vl.json").json
    python = download("design-plotly", "py").get_data(as_text=True)
    tree = ast.parse(python)
    example = next(
        ast.literal_eval(statement.value)
        for statement in tree.body
        if isinstance(statement, ast.Assign) and statement.targets[0].id == "EXAMPLE"
    )
    for chart, family in zip(
        spec["vconcat"],
        ("categorical", "sequential", "diverging", "categorical_extended"),
        strict=True,
    ):
        colors = [item["color"] for item in palette["charts"][family]]
        assert chart["encoding"]["color"]["scale"]["range"] == colors
        assert example["palettes"][family] == colors
        assert chart["data"]["values"]
    assert (
        spec["vconcat"][3]["data"]["values"][:6] == spec["vconcat"][0]["data"]["values"]
    )
    assert len(example["categories_extended"]) == 12

    page = guest.get(f"{path}/design?mode={mode}&format=json")
    assert page.status_code == 200
    assert f'data-appearance="{mode}"'.encode() in page.data
    assert f'href="{path}/export/design-json?mode={mode}"'.encode() in page.data
    excerpt = re.search(rb'<pre tabindex="0"[^>]*><code>(.*?)</code></pre>', page.data, re.DOTALL)[1]
    assert json.loads(unescape(excerpt.decode())) == palette
    for color in expected.values():
        assert color.encode() in page.data


def test_design_scope_follows_downloads(app, author):
    theme = create(author, 'Design "Sample" <Test> 🌲')
    slug = theme["slug"]
    base = f"/themes/{slug}"
    paths = [
        f"{base}/design",
        f"{base}/design?format=plotly",
        *[f"{base}/export/design-{kind}" for kind in ("css", "json", "vega", "plotly")],
    ]
    guest = app.test_client()
    host = "https://design.example"
    assert (
        author.patch(
            base, json={"domain": "design.example", "dark": {"accent": "#123456"}}
        ).status_code
        == 200
    )
    for path in paths:
        assert (
            guest.get(path).status_code
            == guest.get(path, base_url=host).status_code
            == 404
        )
        response = author.get(path)
        assert response.status_code == 200
        assert b"private-IMG999" not in response.data
        assert b"hidden photographer" not in response.data
        assert theme["photos"][0]["url"].encode() not in response.data
        assert author.get(path + ("&" if "?" in path else "?") + "mode=invalid").status_code == 404
    result = author.get(f"{base}/export/design-json?mode=dark").json
    assert result["roles"]["accent"] == "#123456"
    assert result["theme"]["name"] == theme["name"]

    assert author.patch(base, json={"published": True}).status_code == 200
    assert guest.get("/design", base_url=host).status_code == 200
    mapped = guest.get("/design?mode=dark&format=plotly", base_url=host)
    assert mapped.status_code == 200
    assert b'/design?mode=light&amp;format=plotly' in mapped.data
    assert f'{base}/export/design-plotly?mode=dark'.encode() in mapped.data
    assert guest.get("/design", base_url="https://unknown.example").status_code == 404
    assert guest.get("/themes/evergreen/design", base_url=host).status_code == 404
    assert (
        guest.get("/themes/evergreen/export/design-json", base_url=host).status_code
        == 404
    )
    assert guest.get("/login", base_url=host).status_code == 404
    for path in paths:
        assert (
            guest.get(path).status_code
            == guest.get(path, base_url=host).status_code
            == 200
        )
    assert author.patch(base, json={"published": False}).status_code == 200
    assert guest.get("/design", base_url=host).status_code == 404
    assert all(guest.get(path).status_code == 404 for path in paths)


@pytest.mark.parametrize("mode", ("light", "dark"))
def test_design_format_choices_keep_appearance_and_show_one_download(app, mode):
    guest = app.test_client()
    formats = {
        "css": ("CSS tokens", "css"),
        "json": ("Extended palette JSON", "json"),
        "vega": ("Vega-Lite chart", "vl.json"),
        "plotly": ("Plotly for Python", "py"),
    }
    design_path = "/themes/rialto/design"
    other = "dark" if mode == "light" else "light"
    href = f'{design_path}?mode={mode}&amp;format='
    downloads = guest.get(f"/themes/rialto/downloads?mode={mode}")
    assert f'{design_path}?mode={mode}#design-files'.encode() in downloads.data

    initial = guest.get(f"{design_path}?mode={mode}")
    overview = guest.get(f"{design_path}?mode={mode}&format=unknown")
    initial_nav = re.search(rb'<nav class="design-file-grid"[^>]*>(.*?)</nav>', initial.data, re.DOTALL)[1]
    neutral_nav = re.search(rb'<nav class="design-file-grid"[^>]*>(.*?)</nav>', overview.data, re.DOTALL)[1]
    assert initial_nav.count(b'aria-current="true"') == 1
    assert f'{href}css#design-files" aria-current="true" data-file-choice>CSS tokens</a>'.encode() in initial_nav
    css_download = guest.get(f"/themes/rialto/export/design-css?mode={mode}")
    initial_source = re.search(rb'<pre tabindex="0"[^>]*><code>(.*?)</code></pre>', initial.data, re.DOTALL)[1]
    assert unescape(initial_source.decode()) == css_download.get_data(as_text=True)
    assert b"aria-current" not in neutral_nav and b"design-file-panel" not in overview.data
    for key, (name, _) in formats.items():
        assert f'{href}{key}#design-files" data-file-choice>{name}</a>'.encode() in neutral_nav

    for key, (name, extension) in formats.items():
        page = guest.get(f"{design_path}?mode={mode}&format={key}")
        assert page.status_code == 200
        assert f'{href}{key}#design-files" aria-current="true" data-file-choice>{name}</a>'.encode() in page.data
        assert f'{design_path}?mode={other}&amp;format={key}'.encode() in page.data
        downloads = re.findall(rb'<a class="button primary" href="([^"]+)">Download (.*?)</a>', page.data)
        target = f"/themes/rialto/export/design-{key}?mode={mode}"
        assert downloads == [(target.encode(), name.encode())]
        attachment = guest.get(target)
        filename = f"rialto-{mode}-design-{key}.{extension}"
        assert attachment.headers["Content-Disposition"] == f"attachment; filename={filename}"
        if key == "css":
            excerpt = re.search(rb'<pre tabindex="0"[^>]*><code>(.*?)</code></pre>', page.data, re.DOTALL)[1]
            assert unescape(excerpt.decode()) == attachment.get_data(as_text=True)
        if key == "plotly":
            assert f"python {filename}".encode() in page.data


def test_contrast_walkthrough_has_static_saved_values_and_a_readable_fix(app, author):
    theme = create(author, "First contrast lesson")
    path = f"/themes/{theme['slug']}"
    palette = dict.fromkeys(PREVIEW_ROLES, "#777777")
    palette["background"] = "#070707"
    assert author.patch(path, json={"dark": palette}).status_code == 200

    example = text_pair_example(palette)
    assert example["background"] == "#070707"
    assert 4.49 < example["weak"]["ratio"] < 4.5
    assert example["strong"]["role"] == "white"
    assert example["strong"]["ratio"] >= 4.5

    page = author.get(f"{path}/design?mode=dark")
    assert b"Trail conditions is a fictional example" in page.data
    assert b'Text color</label>' in page.data and b'Color behind the text</label>' in page.data
    assert "Hard to read</strong> · 4.49:1".encode() in page.data
    assert b"Below 4.5:1 for regular text." in page.data
    assert b"Meets 4.5:1 for regular text." in page.data
    assert b"swap the text color to White" in page.data
    assert b"<caption>Common role pairings</caption>" in page.data
    assert b"data-pair-checker hidden" in page.data
