import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest
from test_access import USERS, instance, sign_in, template_context
from test_app import create

from design_palette import contrast
from library import card_colors, classify_accent
from palette import PREVIEW_ROLES, paint


@pytest.mark.parametrize(
    ("chroma", "hue", "expected"),
    [
        (0.021, 40, ("neutral", "neutral")),
        (0.024, 40, ("orange", "warm")),
        (0.1, 25, ("red", "warm")),
        (0.1, 92, ("yellow", "warm")),
        (0.1, 145, ("green", "cool")),
        (0.1, 195, ("teal", "cool")),
        (0.1, 255, ("blue", "cool")),
        (0.1, 310, ("purple", "cool")),
        (0.1, 350, ("pink", "warm")),
    ],
)
def test_classify_accent(chroma, hue, expected):
    assert classify_accent(paint(0.54, chroma, hue)) == expected


def test_library_uses_themes_accessible_to_viewer_and_selected_appearance(tmp_path):
    app = instance(tmp_path, EVERGREEN_USERS=USERS)
    visitor = app.test_client()
    owner = sign_in(app.test_client(), "alice")
    unrelated = sign_in(app.test_client(), "bob")
    admin = sign_in(app.test_client(), "admin")
    meadow = create(owner, "Alpine Meadow")
    fog = create(owner, "Alpine Fog")
    draft = create(owner, "Alpine Draft")
    meadow_path = f"/themes/{meadow['slug']}"
    draft_path = f"/themes/{draft['slug']}"
    assert (
        owner.patch(
            meadow_path,
            json={
                "light": {"accent": "#bc4328"},
                "dark": {"accent": "#536bcc"},
                "domain": "alpine.test",
                "publication_action": "publish",
            },
        ).status_code
        == 200
    )
    assert (
        owner.patch(
            f"/themes/{fog['slug']}",
            json={
                "light": {"accent": "#888888"},
                "dark": {"accent": "#bbbbbb"},
                "publication_action": "publish",
            },
        ).status_code
        == 200
    )
    assert (
        owner.patch(draft_path, json={"dark": {"accent": "#536bcc"}}).status_code == 200
    )

    with template_context(app) as contexts:
        result = visitor.get("/")
        assert result.status_code == 200
        assert b"/downloads" not in result.data and b"/design" not in result.data
        assert [card["slug"] for card in contexts[-1]["cards"]] == [
            "evergreen",
            "rialto",
            fog["slug"],
            meadow["slug"],
        ]
        sample_color = next(iter(contexts[-1]["cards"][0]["accent_swatches"]))
        visitor.get("/", query_string={"name": "everGREEN", "color": sample_color})
        assert [card["slug"] for card in contexts[-1]["cards"]] == ["evergreen"]

        query = {"name": "  ALPINE ", "color": "red", "warmth": "warm"}
        light = visitor.get("/", query_string=query)
        assert [card["slug"] for card in contexts[-1]["cards"]] == [meadow["slug"]]
        assert b"Red primary accent" in light.data and b"Warm" in light.data
        match = re.search(
            rb'<a class="appearance-toggle" href="([^"]+)" aria-label="Switch to dark mode"', light.data
        )
        dark_link = urlsplit(unescape(match[1].decode()))
        assert dark_link.fragment == "library"
        assert parse_qs(dark_link.query) == {
            "appearance": ["dark"],
            "remember_appearance": ["1"],
            "name": ["ALPINE"],
            "color": ["red"],
            "warmth": ["warm"],
        }
        empty = visitor.get(f"/?{dark_link.query}",follow_redirects=True)
        assert b"No themes match these filters." in empty.data
        assert b'href="/?appearance=dark#library">Clear filters' in empty.data
        cleared = visitor.get("/?appearance=dark#library")
        assert b'name="appearance" value="dark"' in cleared.data
        assert b'data-appearance="dark"' in cleared.data
        assert [card["slug"] for card in contexts[-1]["cards"]] == [
            "evergreen",
            "rialto",
            fog["slug"],
            meadow["slug"],
        ]

        for client in (visitor, owner, unrelated, admin):
            found = client.get(
                "/",
                query_string=[
                    ("name", "alpine"),
                    ("color", "blue"),
                    ("color", "green"),
                    ("warmth", "cool"),
                    ("warmth", "mixed"),
                    ("appearance", "dark"),
                ],
            )
            can_edit = client in (owner, admin)
            assert [card["slug"] for card in contexts[-1]["cards"]] == (
                [draft["slug"], meadow["slug"]] if can_edit else [meadow["slug"]]
            )
            preview = f"/preview/{meadow['slug']}?mode=dark"
            assert f'href="{preview}"'.encode() in found.data
            studio_link = f'href="{meadow_path}?mode=dark"'.encode()
            assert studio_link not in found.data
            assert (draft["photos"][0]["thumbnail"].encode() in found.data) == can_edit
            assert (meadow["photos"][0]["thumbnail"].encode() in found.data) == can_edit
            detail = client.get(preview)
            assert detail.status_code == 200
            assert (studio_link in detail.data) == can_edit
            assert client.get(f"/preview/{draft['slug']}").status_code == (
                200 if can_edit else 404
            )

        visitor.get(
            "/",
            query_string={"name": "alpine", "color": "neutral", "warmth": "neutral"},
        )
        assert [card["slug"] for card in contexts[-1]["cards"]] == [fog["slug"]]
        mapped = visitor.get(
            "/?name=Draft&color=blue&color=green&warmth=cool&warmth=mixed",
            base_url="https://alpine.test",
        )
        assert mapped.status_code == 200 and b"Alpine Meadow" in mapped.data
        assert (
            b"Alpine Draft" not in mapped.data and b"library-filters" not in mapped.data
        )


@pytest.mark.parametrize(
    ("appearance", "evergreen", "rialto"),
    [
        (
            "light",
            {"blue": "#495e72", "green": "#525c4f"},
            {"pink": "#644955", "orange": "#88572f"},
        ),
        (
            "dark",
            {"blue": "#a7bfd5", "green": "#b2bdaf"},
            {"pink": "#c9a9b7", "orange": "#eeb78d"},
        ),
    ],
)
def test_bundled_library_accents_match_saved_colors(
    tmp_path, appearance, evergreen, rialto
):
    app = instance(tmp_path)
    visitor = app.test_client()
    with template_context(app) as contexts:
        visitor.get("/", query_string={"appearance": appearance})
        first, second = contexts[-1]["cards"]
        assert (
            first["accent_swatches"] == evergreen and first["accent_warmth"] == "cool"
        )
        assert second["accent_swatches"] == rialto and second["accent_warmth"] == "warm"
        page = visitor.get("/", query_string={"color": "orange", "warmth": "warm"})
        assert b'name="color" value="orange" checked' in page.data
        assert b'name="warmth" value="warm" checked' in page.data
        assert b">1 theme</p>" in page.data
        assert [card["slug"] for card in contexts[-1]["cards"]] == ["rialto"]


def test_selected_library_accents_validate_persist_and_follow_each_appearance(tmp_path):
    app = instance(tmp_path, EVERGREEN_USERS=USERS)
    visitor = app.test_client()
    owner = sign_in(app.test_client(), "alice")
    theme = create(owner, "Accent role test")
    private = create(owner, "Accent role test draft")
    path = f"/themes/{theme['slug']}"
    draft_path = f"/themes/{private['slug']}"
    for invalid in (
        None,
        "green",
        ["accent"],
        ["foreground"],
        ["green", "green"],
        ["red", "green", "blue"],
        [{}],
    ):
        response = owner.patch(path, json={"library_accents": invalid})
        assert response.status_code == 400

    roles = ["green", "orange"]
    palette = {
        "library_accents": roles,
        "light": {"accent": "#bc4328", "green": "#2b6930", "orange": "#bc4328"},
        "dark": {"accent": "#7cc1ff", "green": "#8dcd8e", "orange": "#aaaaaa"},
    }
    assert owner.patch(draft_path, json=palette).status_code == 200
    saved = owner.patch(
        path, json={**palette, "publication_action": "publish", "domain": "accent.test"}
    )
    assert saved.status_code == 200 and saved.json["library_accents"] == roles
    assert theme["samples"] == saved.json["samples"]
    assert theme["suggestions"] == saved.json["suggestions"]
    studio = owner.get(f"{path}?mode=dark")
    assert b'name="library_accents"' in studio.data
    assert (
        b'value="green" selected' in studio.data
        and b'value="orange" selected' in studio.data
    )

    with template_context(app) as contexts:
        result = visitor.get(
            "/",
            query_string={
                "name": "Accent role test",
                "color": "green",
                "warmth": "mixed",
            },
        )
        (match,) = contexts[-1]["cards"]
        assert match["accent_swatches"] == {"red": "#bc4328", "green": "#2b6930"}
        assert match["accent_warmth"] == "mixed"
        assert (
            b"Red primary accent" in result.data
            and b"Green secondary accent" in result.data
        )
        assert private["photos"][0]["thumbnail"].encode() not in result.data
        visitor.get(
            "/",
            query_string={"name": "Accent role test", "color": "red", "warmth": "warm"},
        )
        assert contexts[-1]["cards"] == []
        visitor.get(
            "/",
            query_string={
                "name": "Accent role test",
                "color": "green",
                "warmth": "cool",
                "appearance": "dark",
            },
        )
        (match,) = contexts[-1]["cards"]
        assert match["accent_swatches"] == {"blue": "#7cc1ff", "green": "#8dcd8e"}
        assert match["accent_warmth"] == "cool"
        visit = visitor.get(
            "/?color=green&warmth=mixed", base_url="https://accent.test"
        )
        assert visit.status_code == 200 and b"library-filters" not in visit.data
        assert b"Accent role test draft" not in visit.data

    assert owner.patch(path, json={"dark": {"accent": "#888888"}}).status_code == 200
    neutral_primary = visitor.get(
        "/",
        query_string={
            "name": theme["name"],
            "color": "green",
            "warmth": "cool",
            "appearance": "dark",
        },
    )
    assert b"Neutral primary accent" in neutral_primary.data
    assert b"Green secondary accent" in neutral_primary.data

    restarted = instance(tmp_path, EVERGREEN_USERS=USERS)
    owner = sign_in(restarted.test_client(), "alice")
    saved = owner.patch(path, json={"description": "Unrelated edit"})
    assert saved.json["library_accents"] == roles
    assert owner.patch(path, json={"library_accents": []}).json["library_accents"] == []
    with template_context(restarted) as contexts:
        restarted.test_client().get(
            "/", query_string={"name": "Accent role test", "color": "green"}
        )
        assert contexts[-1]["cards"] == []


def test_library_multi_select_uses_any_within_each_group(tmp_path):
    app = instance(tmp_path)
    visitor = app.test_client()

    with template_context(app) as contexts:
        page = visitor.get(
            "/?color=orange&color=green&color=orange&color=invalid"
            "&warmth=bad&warmth=cool&warmth=warm&warmth=cool&appearance=light"
        )
        assert page.status_code == 200
        assert [card["slug"] for card in contexts[-1]["cards"]] == [
            "evergreen",
            "rialto",
        ]
        assert contexts[-1]["filters"] == {
            "color": ["orange", "green"],
            "warmth": ["warm", "cool"],
        }
        assert b'aria-label="Accent color: Orange, Green"' in page.data
        assert b'aria-label="Warmth: Warm, Cool"' in page.data
        for group, values in (
            ("color", ("green", "orange")),
            ("warmth", ("cool", "warm")),
        ):
            for value in values:
                assert (
                    f'type="checkbox" name="{group}" value="{value}" checked'.encode()
                    in page.data
                )
        link = urlsplit(contexts[-1]["appearance_links"]["dark"])
        assert link.fragment == "library"
        assert parse_qs(link.query) == {
            "appearance": ["dark"],
            "remember_appearance": ["1"],
            "color": ["orange", "green"],
            "warmth": ["warm", "cool"],
        }

        page = visitor.get(f"/?{link.query}",follow_redirects=True)
        assert b'data-appearance="dark"' in page.data
        assert [card["slug"] for card in contexts[-1]["cards"]] == [
            "evergreen",
            "rialto",
        ]
        visitor.get("/?color=orange&color=green&warmth=warm")
        assert [card["slug"] for card in contexts[-1]["cards"]] == ["rialto"]
        visitor.get("/?color=orange&warmth=cool&warmth=neutral")
        assert contexts[-1]["cards"] == []
        visitor.get("/?name=Ever&color=orange&color=green&warmth=cool&warmth=warm")
        assert [card["slug"] for card in contexts[-1]["cards"]] == ["evergreen"]
        reset = visitor.get("/?appearance=dark#library")
        assert not contexts[-1]["filters"]
        assert b'aria-label="Accent color: Any"' in reset.data
        assert b'aria-label="Warmth: Any"' in reset.data
        assert b'type="reset">Clear filters' in reset.data
        assert b'<details class="library-filter-group" open' not in reset.data
        assert b'data-appearance="dark"' in reset.data
        visitor.get("/?color=unknown&color=&warmth=also-unknown")
        assert not contexts[-1]["filters"]
        assert [card["slug"] for card in contexts[-1]["cards"]] == [
            "evergreen",
            "rialto",
        ]


def test_library_filter_trigger_names_applied_values(tmp_path):
    visitor = instance(tmp_path).test_client()
    response = visitor.get("/?color=orange&warmth=warm")
    assert b'aria-label="Accent color: Orange"' in response.data
    assert b'aria-label="Warmth: Warm"' in response.data
    singleton_previews = re.findall(
        rb'<span class="library-filter-preview" aria-hidden="true">\s*'
        rb'<span class="library-key (library-key-[^"]+)"></span>\s*(\w+)\s*</span>',
        response.data,
    )
    assert singleton_previews == [
        (b"library-key-color-orange", b"Orange"),
        (b"library-key-warmth-warm", b"Warm"),
    ]
    assert response.data.count(b'data-facet-clear') == 2


def test_library_card_groups_title_state_warmth_and_actual_accents(tmp_path):
    visitor = instance(tmp_path).test_client()
    response = visitor.get("/?appearance=dark&name=evergreen")
    (card,) = re.findall(rb'<a class="theme-card"[^>]*>(.*?)</a>', response.data, re.DOTALL)
    assert b'<h3 class="card-title" id="library-title-evergreen">Evergreen</h3>' in card
    assert b'<span class="card-state">Sample theme</span>' in card
    assert b'class="library-key library-key-warmth-cool"' in card
    assert b'aria-label="Blue primary accent"' in card and b'--accent-swatch:#a7bfd5' in card
    assert b'aria-label="Green secondary accent"' in card and b'--accent-swatch:#b2bdaf' in card
    assert b'class="library-core-strip" role="img" aria-label="Core palette:' in card



def test_library_card_uses_safe_ink_and_distinct_outline_for_monochrome_palette():
    colors = dict.fromkeys(PREVIEW_ROLES, "#777777")
    card = card_colors(colors)
    assert contrast(card["ink"], colors["surface"]) >= 4.5
    assert contrast(card["muted"], colors["surface"]) >= 4.5
    assert list(card["strip"].items()) == [(role, "#777777") for role in PREVIEW_ROLES]
    assert card["outline"] not in colors.values()


def test_published_library_card_without_wallpaper_uses_palette_motif(tmp_path):
    app = instance(tmp_path, EVERGREEN_USERS=USERS)
    author = sign_in(app.test_client(), "alice")
    theme = create(author, "Paint Without Wallpaper")
    response = author.patch(
        f"/themes/{theme['slug']}",
        json={"publication_action": "publish"},
    )
    assert response.status_code == 200

    visitor = app.test_client()
    body = visitor.get("/?name=Paint+Without+Wallpaper").get_data(as_text=True)
    (card,) = re.findall(r'<a class="theme-card"[^>]*>(.*?)</a>', body, re.DOTALL)
    assert 'class="card-photo card-palette-preview" aria-hidden="true"' in card
    assert "img src" not in card
    assert "/media/" not in card


@pytest.mark.parametrize("slug", ("evergreen", "rialto"))
@pytest.mark.parametrize("appearance", ("light", "dark"))
def test_library_strip_shows_all_saved_roles_in_preview_order(tmp_path, slug, appearance):
    app = instance(tmp_path)
    visitor = app.test_client()
    with template_context(app) as contexts:
        page = visitor.get(f"/?appearance={appearance}&name={slug}")
        (card,) = contexts[-1]["cards"]
        palette = card[appearance]
        paint = card["card_colors"]
        expected = [(role.capitalize(), palette[role]) for role in PREVIEW_ROLES]
        strip = re.findall(
            rb'<span style="background:(#[a-f0-9]{6})" title="([A-Z][a-z]+) #[a-f0-9]{6}">',
            page.data,
        )
        assert [(label.decode(), value.decode()) for value, label in strip] == expected
        description = ", ".join(f"{role} {value}" for role, value in expected)
        assert f'aria-label="Core palette: {description}"'.encode() in page.data
        assert f'aria-labelledby="library-title-{slug}"'.encode() in page.data
        assert paint["outline"].lower() not in {color.lower() for color in palette.values()}
        assert card_colors(palette)["outline"] == paint["outline"]
        preview = visitor.get(f"/preview/{slug}?mode={appearance}")
        preview_roles = re.findall(rb'data-swatch-role="([a-z]+)"', preview.data)
        assert [role.decode() for role in preview_roles] == list(PREVIEW_ROLES)
