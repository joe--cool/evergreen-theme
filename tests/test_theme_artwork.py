import re
from html import unescape
from json import loads
from urllib.parse import unquote

import pytest
from test_app import create

from design_palette import contrast
from palette import PREVIEW_ROLES

pytest_plugins = ("test_app",)


def assert_brand(response, roles):
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    mark = re.search(r'<svg class="brand-tree"[^>]+>', body)[0]
    icon_href = re.search(r'<link rel="icon" href="([^"]+)"', body)[1]
    icon = unquote(unescape(icon_href)).removeprefix("data:image/svg+xml,")
    assert icon.startswith(mark)
    for role in ("surface", "green", "orange", "foreground"):
        assert f"--p-{role}:{roles[role]};" in mark
    return body


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_theme_and_entry_brand_use_their_selected_palettes(app, mode):
    visitor = app.test_client()
    evergreen = loads(visitor.get(f"/themes/evergreen/export/json?mode={mode}").data)
    rialto = loads(visitor.get(f"/themes/rialto/export/json?mode={mode}").data)
    home = assert_brand(visitor.get(f"/?appearance={mode}"), evergreen)
    assert_brand(visitor.get(f"/login?appearance={mode}"), evergreen)
    assert home.count('data-artwork="mountains"') == 1
    card = re.search(
        rf'<a class="theme-card" href="/preview/rialto\?mode={mode}"[^>]*>(.*?)</a>',
        home,
        re.DOTALL,
    )[1]
    assert 'src="/media/rialto/rialto/thumb.jpg"' in card
    assert "Rialto" in card

    preview = assert_brand(visitor.get(f"/preview/rialto?mode={mode}"), rialto)
    assert f'href="/themes/rialto/downloads?mode={mode}" data-theme-mode' in preview
    assert f'href="/themes/rialto/design?mode={mode}" data-theme-mode' in preview
    code, artwork = (
        preview.index('class="preview-copy"'),
        preview.rindex('class="landscape"'),
    )
    assert code < artwork
    assert 'aria-hidden="true"' in preview[artwork : preview.index(">", artwork)]
    assert preview.count('data-artwork="tidal-glass"') == 2
    assert "home-hero" not in preview
    for endpoint in ("downloads", "design"):
        destination = assert_brand(
            visitor.get(f"/themes/rialto/{endpoint}?mode={mode}"), rialto
        )
        assert destination.count('data-artwork="tidal-glass"') == 1
    evergreen_preview = assert_brand(
        visitor.get(f"/preview/evergreen?mode={mode}"), evergreen
    )
    assert evergreen_preview.count('data-artwork="mountains"') == 2
    assert 'fill="var(--p-yellow)"' in evergreen_preview


def test_studio_and_mapped_theme_brand_follow_the_saved_palette(app, author):
    theme = create(author, "Theme-specific mark")
    slug = theme["slug"]
    path = f"/themes/{slug}"
    saved = author.patch(
        path,
        json={
            "domain": "artwork.example",
            "published": True,
            "dark": {"green": "#5affe7", "surface": "#543211", "yellow": "#fff059"},
        },
    ).json
    author.get("/?appearance=light")
    studio = assert_brand(author.get(f"{path}?mode=dark"), saved["dark"])
    assert 'class="entry-theme studio-shell" data-appearance="light"' in studio

    visitor = app.test_client()
    for endpoint in ("/", "/downloads", "/design"):
        assert_brand(
            visitor.get(f"{endpoint}?mode=dark", base_url="https://artwork.example"),
            saved["dark"],
        )
    assert (
        visitor.get(
            "/themes/rialto/design", base_url="https://artwork.example"
        ).status_code
        == 404
    )


@pytest.mark.parametrize(
    "artwork",
    [
        "after-hours-stage",
        "center-court",
        "ceramic-still-life",
        "city-lights",
        "orbital-station",
        "printed-geometry",
        "tidal-glass",
        "workshop-bench",
        "woven-study",
    ],
)
def test_scene_paint_references_are_local_and_unique_on_preview(app, author, artwork):
    theme = create(author, "Paint scope")
    slug = theme["slug"]
    assert author.patch(
        f"/themes/{slug}",
        json={"art": artwork, "publication_action": "publish"},
    ).status_code == 200
    body = app.test_client().get(f"/preview/{slug}").get_data(as_text=True)
    scenes = re.findall(rf'<svg [^>]*data-artwork="{artwork}"[^>]*>.*?</svg>', body, re.DOTALL)
    assert len(scenes) == 2
    id_sets = []
    for scene in scenes:
        ids = re.findall(r'\bid="([^"]+)"', scene)
        assert len(ids) == len(set(ids))
        assert set(re.findall(r'url\(#([^)]*)\)', scene)) <= set(ids)
        id_sets.append(set(ids))
    assert id_sets[0].isdisjoint(id_sets[1])


def test_theme_pages_use_saved_colors_and_safe_control_ink(app, author):
    fixture = create(author, "A theme with difficult contrast")
    slug = fixture["slug"]
    palette = dict.fromkeys(PREVIEW_ROLES, "#777777")
    palette.update(background="#070707", surface="#eeeeee")
    assert author.patch(
        f"/themes/{slug}",
        json={"domain": "difficult.example", "dark": palette},
    ).status_code == 200
    paths = (f"/preview/{slug}", f"/themes/{slug}/downloads", f"/themes/{slug}/design")
    guest = app.test_client()
    author.get("/?appearance=light")
    for path in paths:
        assert guest.get(f"{path}?mode=dark").status_code == 404
        response = author.get(f"{path}?mode=dark")
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        body = re.search(r"<body[^>]*>", html)[0]
        styles = dict(re.findall(r"--([a-z-]+):(#[a-f0-9]{6});", body))
        assert 'content="#070707"' in html
        assert styles["p-background"] == "#070707" and styles["p-surface"] == "#eeeeee"
        assert styles["p-foreground"] == "#777777"
        assert contrast(styles["chrome-page-ink"], palette["background"]) >= 4.5
        assert contrast(styles["chrome-panel-ink"], palette["surface"]) >= 4.5
        assert contrast(styles["chrome-action-ink"], palette["accent"]) >= 4.5
        assert contrast(styles["chrome-page-edge"], palette["background"]) >= 3
        assert contrast(styles["chrome-panel-edge"], palette["surface"]) >= 3
        assert "evergreen_appearance=" not in response.headers.get("Set-Cookie", "")
    studio = author.get(f"/themes/{slug}?mode=dark").get_data(as_text=True)
    assert 'data-appearance="light"' in studio
    assert 'data-preview-mode="dark"' in studio
    assert "theme-scoped" not in studio
    assert b'data-appearance="light"' in author.get("/").data

    assert author.patch(f"/themes/{slug}", json={"publication_action": "publish"}).status_code == 200
    preview = guest.get("/?mode=dark", base_url="https://difficult.example")
    assert b'href="/?mode=light&amp;remember_appearance=1"' in preview.data
    assert b"theme-scoped" in preview.data
    assert guest.get("/themes/evergreen/design", base_url="https://difficult.example").status_code == 404
