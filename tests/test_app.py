import json
import re
import tomllib
from io import BytesIO
from zipfile import ZipFile

import pytest
from coloraide import Color
from PIL import Image

from app import create_app
from palette import generate


def image(color="red"):
    stream = BytesIO()
    exif = Image.Exif()
    exif[315] = "hidden photographer"
    Image.new("RGB", (80, 120), color).save(stream, "PNG", exif=exif)
    stream.seek(0)
    return stream, "private-IMG999.png"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return create_app(
        {
            "TESTING": True,
            "DATA_DIR": tmp_path_factory.mktemp("library"),
            "EVERGREEN_USERS": {"author": "test"},
            "AUTHOR_HOST": "localhost",
        }
    )


def token(client, page="/"):
    response = client.get(page)
    assert response.status_code == 200
    return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()


@pytest.fixture
def author(app):
    client = app.test_client()
    response = client.post(
        "/login",
        data={"username": "author", "password": "test", "csrf_token": token(client, "/login")},
    )
    assert response.status_code == 302
    client.environ_base["HTTP_X_CSRF_TOKEN"] = token(client)
    client.environ_base["HTTP_ACCEPT"] = "application/json"
    return client


def create(client, name):
    response = client.post("/themes", data={"name": name, "photos": [image(), image("blue")]})
    assert response.status_code == 200, response.data
    return response.json


def test_login_and_scope(app, author):
    guest = app.test_client()
    assert guest.post("/login", data={"username": "author", "password": "test"}).status_code == 403
    assert guest.post("/themes", data={"photos": image()}).status_code == 403
    assert guest.get("/themes/unknown").status_code == 302
    assert guest.get("/", base_url="https://unknown.test").status_code == 404
    assert author.post("/themes", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert author.post("/logout").status_code == 302
    assert author.post("/themes").status_code == 403


def test_entry_appearance_survives_login_and_navigation(app):
    visitor = app.test_client()
    for path in ("/", "/login"):
        assert b'data-appearance="light"' in visitor.get(path).data
    chosen = visitor.get("/?appearance=dark")
    assert b'data-appearance="dark"' in chosen.data
    assert not any(value.startswith("evergreen_appearance=") for value in chosen.headers.getlist("Set-Cookie"))
    stored = visitor.get("/?appearance=dark&remember_appearance=1")
    assert stored.status_code == 303 and stored.location == "/?appearance=dark"
    cookie = stored.headers.getlist("Set-Cookie")[0]
    assert cookie.startswith("evergreen_appearance=dark;")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Domain=" not in cookie
    assert b'data-appearance="dark"' in visitor.get("/login?appearance=invalid").data

    form = {"username": "author", "csrf_token": token(visitor, "/login")}
    invalid = visitor.post("/login", data={**form, "password": "bad"})
    assert invalid.status_code == 401
    assert b"Invalid credentials." in invalid.data
    assert b'data-appearance="dark"' in invalid.data
    signed_in = visitor.post(
        "/login", data={**form, "password": "test"}, follow_redirects=True
    )
    assert b'data-appearance="dark"' in signed_in.data
    assert b'id="create"' in signed_in.data

    assert b'data-appearance="light"' in visitor.get("/login?appearance=light").data
    assert b'data-appearance="dark"' in visitor.get("/").data
    assert visitor.get("/login?appearance=light&remember_appearance=1").status_code == 303
    assert b'data-appearance="light"' in visitor.get("/").data
    sample = visitor.get("/preview/evergreen?appearance=dark")
    assert b"data-public-theme" in sample.data and "Set-Cookie" not in sample.headers
    assert b'data-appearance="light"' in visitor.get("/").data


def test_public_preview_honors_theme_mode_without_changing_site_appearance(app):
    visitor = app.test_client()
    path = "/preview/rialto"
    assert b'data-appearance="light"' in visitor.get(path).data
    visitor.get("/?appearance=dark&remember_appearance=1")
    for query in ("", "?mode=unknown"):
        assert b'data-appearance="dark"' in visitor.get(path + query).data
    page = visitor.get(path + "?mode=light")
    assert b'data-appearance="light"' in page.data
    assert b'href="/themes/rialto/downloads?mode=light"' in page.data
    assert "Set-Cookie" not in page.headers
    assert b'data-appearance="dark"' in visitor.get("/").data


@pytest.mark.parametrize(
    ("path", "slug", "name"),
    (("/downloads", "evergreen", b"Evergreen"), ("/themes/rialto/downloads", "rialto", b"Rialto")),
)
def test_bundled_downloads(app, path, slug, name):
    visitor = app.test_client()
    assert b'data-appearance="light"' in visitor.get(path).data
    for preference, mode in (("light", "dark"), ("dark", "light")):
        visitor.get("/", query_string={"appearance": preference, "remember_appearance": "1"})
        assert f'data-appearance="{preference}"'.encode() in visitor.get(path).data
        page = visitor.get(path, query_string={"mode": mode, "appearance": mode})
        assert page.status_code == 200 and page.cache_control.no_store
        assert name in page.data
        assert f'data-appearance="{mode}"'.encode() in page.data
        shell_palette = visitor.get(f"/themes/{slug}/export/json?mode={mode}")
        shell = json.loads(shell_palette.data)["background"]
        assert f'<meta name="theme-color" content="{shell}">'.encode() in page.data
        assert f'--p-background:{shell};'.encode() in re.search(rb"<body[^>]+>", page.data)[0]
        assert f'href="{path}?mode={preference}&amp;remember_appearance=1" aria-label="Switch to {preference} mode"'.encode() in page.data
        back = f"/preview/{slug}?mode={mode}"
        assert f'href="{back}"'.encode() in page.data
        assert f'data-appearance="{mode}"'.encode() in visitor.get(back).data
        export = f"/themes/{slug}/export/json"
        assert f'{export}?mode={mode}'.encode() in page.data
        palette = json.loads(visitor.get(f"{export}?mode={mode}").data)
        swatch = f'--p-background:{palette["background"]};'.encode()
        for tag in (rb'<figure class="download-sample"[^>]+>', rb'<div class="downloads-catalog"[^>]+>'):
            assert swatch in re.search(tag, page.data)[0]
        assert visitor.get(export).data == visitor.get(f"{export}?mode=dark").data
        assert all(
            not cookie.startswith("evergreen_appearance=")
            for cookie in page.headers.getlist("Set-Cookie")
        )
        assert f'data-appearance="{preference}"'.encode() in visitor.get("/login").data
    assert visitor.get(path + "?mode=unknown").status_code == 404
    assert visitor.get(path + "?mode=").status_code == 404
    assert visitor.get("/themes/unknown/downloads").status_code == 404


def test_upload_and_reopen(app, author):
    theme = create(author, "Rainier’s Peak!")
    assert theme["slug"] == "rainiers-peak"
    assert create(author, "Rainier's Peak!")["slug"] == "rainiers-peak-2"
    assert [p["slug"] for p in theme["photos"]] == ["rainiers-peak", "rainiers-peak-2"]
    assert set(theme["samples"]) == {"#fe0000", "#0000fe"}
    assert len(theme["suggestions"]) == 4
    url = "/themes/" + theme["slug"]
    photo = theme["photos"][0]
    assert not Image.open(BytesIO(author.get(photo["url"]).data)).getexif()
    assert app.test_client().get(photo["url"]).status_code == 404
    assert app.test_client().get("/preview/" + theme["slug"]).status_code == 404
    guest = app.test_client()
    assert guest.get(url + "/downloads").status_code == 404
    assert guest.get(url + "/export/json").status_code == 404
    page = author.get(url + "/downloads")
    assert page.status_code == 200 and page.cache_control.no_store
    assert photo["url"].encode() not in page.data
    assert author.patch(url, json={"dark": {"accent": "red"}}).status_code == 400
    assert author.patch(url, json={"art": "../login.html"}).status_code == 400
    assert author.patch(url, json={"dark": {"accent": "#122345"}}).status_code == 200
    response = author.post(url + "/photos", data={"role": "wallpaper", "photos": image("orange")})
    assert response.json["suggestions"] == theme["suggestions"]
    response = author.post(url + "/photos", data={"role": "inspiration", "photos": image("green")})
    assert response.json["suggestions"] != theme["suggestions"]
    assert response.json["dark"]["accent"] == "#122345"
    author.get("/?appearance=dark&remember_appearance=1")
    editor = author.get(url)
    assert editor.status_code == 200
    assert b'data-appearance="dark"' in editor.data
    assert b'data-preview-mode="dark"' in editor.data
    editor = author.get(url + "?mode=light")
    assert b'data-appearance="dark"' in editor.data
    assert b'data-preview-mode="light"' in editor.data
    for link in ("/preview/rainiers-peak?mode=light", url + "/downloads?mode=light"):
        assert f'href="{link}"'.encode() in editor.data
    assert b"#122345" in author.get(url + "/export/json").data


def test_bad_batch_is_atomic(author):
    bad = (BytesIO(b"fake jpg"), "bad.jpg")
    assert (
        author.post("/themes", data={"name": "Atomic", "photos": [image(), bad]}).status_code == 400
    )
    assert create(author, "Atomic")["slug"] == "atomic"


def test_publish_revoke_and_isolate(app, author):
    theme = create(author, "Sky")
    one, two = theme["photos"]
    url = "/themes/sky"
    guest = app.test_client()
    host = "https://sky.test"
    photo = {"slug": one["slug"], "wallpaper": True}
    assert author.patch(url, json={"photos": [photo]}).status_code == 400
    photo["attribution"] = "Me"
    assert author.patch(url, json={"domain": "localhost"}).status_code == 400
    assert (
        author.patch(
            url, json={"domain": "sky.test", "published": True, "photos": [photo]}
        ).status_code
        == 200
    )
    other = create(author, "Sand")
    assert author.patch("/themes/sand", json={"domain": "sky.test"}).status_code == 409
    for path in (
        "/login",
        url,
        "/themes/sand/downloads",
        "/themes/evergreen/downloads",
        "/themes/sand/export/css",
        "/themes/evergreen/export/json",
        two["url"],
        two["thumbnail"],
        other["photos"][0]["url"],
    ):
        assert guest.get(path, base_url=host).status_code == 404
    for path in (one["url"], one["thumbnail"], url + "/export/json", "/"):
        assert guest.get(path, base_url=host).status_code == 200
    for path in ("/downloads", url + "/downloads"):
        downloads = guest.get(path + "?mode=dark", base_url=host)
        assert downloads.status_code == 200 and downloads.cache_control.no_store
        assert b'data-appearance="dark"' in downloads.data
        assert b'href="/?mode=dark"' in downloads.data
        assert b'data-appearance="light"' in guest.get(path, base_url=host).data
        assert b"Sky" in downloads.data and b"/themes/evergreen/export/" not in downloads.data
        assert one["url"].encode() in downloads.data and two["url"].encode() not in downloads.data
        assert b'"samples"' not in downloads.data and b'"suggestions"' not in downloads.data
    page = guest.get("/?mode=dark", base_url=host).data
    assert b'data-appearance="dark"' in page
    assert b'href="/themes/sky/downloads?mode=dark"' in page
    assert two["url"].encode() not in page
    assert b'"samples"' not in page and b'"suggestions"' not in page
    assert b"/#library" not in page
    for path in (two["url"], two["thumbnail"], two["url"] + "?download=1"):
        assert guest.get(path).status_code == 404
        private = author.get(path)
        assert private.status_code == 200 and private.cache_control.no_store
    download = guest.get(one["url"] + "?download=1", base_url=host)
    assert download.headers["Content-Disposition"] == "attachment; filename=sky.jpg"
    assert download.cache_control.no_store
    assert guest.get("/preview/sky").status_code == 200
    photo["wallpaper"] = False
    assert author.patch(url, json={"photos": [photo]}).status_code == 200
    assert guest.get(one["url"], base_url=host).status_code == 404
    assert author.patch(url, json={"published": False}).status_code == 200
    assert guest.get("/", base_url=host).status_code == 404
    assert guest.get("/downloads", base_url=host).status_code == 404
    assert guest.get(url + "/downloads").status_code == 404
    assert guest.get("/preview/sky").status_code == 404


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_export_files(author, mode):
    theme = create(author, 'A "quoted" name')
    colors = theme[mode]

    def export(kind, extension):
        path = f"/themes/{theme['slug']}/export/{kind}?mode={mode}"
        result = author.get(path)
        assert result.status_code == 200
        assert result.headers["Content-Disposition"] == (
            f"attachment; filename={theme['slug']}-{mode}-{kind}.{extension}"
        )
        assert result.cache_control.no_store
        return result.data

    assert json.loads(export("json", "json")) == colors
    assert json.loads(export("windows-terminal", "json"))["red"] == colors["red"]
    assert (
        tomllib.loads(export("alacritty", "toml").decode())["colors"]["normal"]["magenta"]
        == colors["purple"]
    )
    assert f"color1 {colors['red']}".encode() in export("kitty", "conf")
    assert f"--evergreen-accent: {colors['accent']}".encode() in export("css", "css")
    with ZipFile(BytesIO(export("vscode", "zip"))) as archive:
        package, source = archive.namelist()
        manifest = json.loads(archive.read(package))
        assert manifest["contributes"]["themes"][0]["path"] == "./theme.json"
        assert (
            json.loads(archive.read(source))["colors"]["editor.background"] == colors["background"]
        )


@pytest.mark.parametrize("sample", ["#ffffff", "#000000", "#ff00ff", "#22ff66", "#002366"])
def test_reproducible_pair_and_contrast(sample):
    result = generate([[sample]])
    assert generate([[sample]]) == result
    for choice in result[1]:
        for mode in ("light", "dark"):
            colors = choice[mode]
            for role in ("foreground", "muted", "accent", "red", "green", "blue"):
                assert Color(colors[role]).contrast(colors["surface"]) >= 4.5


def test_restart_and_password_only(author, app):
    created = create(author, "Saved theme")
    other = create_app(
        {
            "TESTING": True,
            "DATA_DIR": app.config["DATA_DIR"],
            "EVERGREEN_USERS": {},
            "EVERGREEN_PASSWORD": "new password",
            "AUTHOR_HOST": "localhost",
        }
    )
    viewer = other.test_client()
    assert viewer.get(created["photos"][0]["url"]).status_code == 404
    response = viewer.post(
        "/login", data={"password": "new password", "csrf_token": token(viewer, "/login")}
    )
    assert response.status_code == 302
    assert viewer.get(created["photos"][0]["url"]).mimetype == "image/jpeg"
    assert json.loads(viewer.get("/themes/saved-theme/export/json").data) == created["dark"]


def test_source_reproduction_and_selection(app, author):
    from pathlib import Path

    from app import PRESET_GENERATIONS, PRESETS, photo_data, slugify
    from regional_palette import regional_colors
    from source_palette import sample_populations, source_suggestions

    for name, filename, _ in PRESETS:
        path = Path(app.static_folder) / "photos" / filename
        full = photo_data(path)[0]
        sample = sample_populations(full)
        choices = source_suggestions([sample], version=PRESET_GENERATIONS[slugify(name)],
                                     regions=[regional_colors(full)])[1]
        for mode in ("light", "dark"):
            exported = author.get(f"/themes/{slugify(name)}/export/json?mode={mode}")
            assert json.loads(exported.data) == choices[0][mode]
            for choice in choices:
                c = choice[mode]
                selected = Color(
                    "srgb",
                    [
                        (a * 34 + b * 221) / 255
                        for a, b in zip(
                            Color(c["accent"]).coords(), Color(c["background"]).coords()
                        )
                    ],
                )
                for key, value in c.items():
                    if key not in ("surface", "background"):
                        assert Color(value).contrast(selected) >= 4.5


def test_header_switch_keeps_scope_filters_and_draft_appearance(app, author):
    visitor = app.test_client()
    library = visitor.get("/?appearance=dark&q=alpine&name=sky&color=blue&warmth=cool")
    assert b'aria-label="Switch to light mode"' in library.data
    assert b'appearance=light&amp;name=sky&amp;q=alpine&amp;color=blue&amp;warmth=cool&amp;remember_appearance=1#library' in library.data
    assert b'aria-label="Switch to dark mode"' in visitor.get("/login").data

    page = visitor.get("/themes/rialto/design?mode=light&format=json")
    assert b'/themes/rialto/design?mode=dark&amp;format=json&amp;remember_appearance=1#design-files' in page.data
    assert b'aria-label="Switch to dark mode"' in page.data
    assert b'data-appearance="light"' in visitor.get("/").data

    theme = create(author, "Header draft")
    url = f"/themes/{theme['slug']}"
    studio = author.get(f"{url}?appearance=light&mode=dark")
    assert b'data-appearance="light"' in studio.data
    assert b'data-preview-mode="dark"' in studio.data
    assert f'{url}?appearance=dark&amp;mode=dark'.encode() in studio.data
    assert b'aria-label="Preview appearance"' in studio.data
    studio_dark = author.get(f"{url}?appearance=dark&mode=light")
    assert b'data-appearance="dark"' in studio_dark.data
    assert b'data-preview-mode="light"' in studio_dark.data
    assert b'data-appearance="light"' in author.get("/").data



def test_site_and_public_appearance_explicit_manual_and_system_precedence(app):
    visitor = app.test_client()
    public = ("/preview/rialto", "/themes/rialto/design", "/themes/rialto/downloads")
    for path in ("/", *public):
        base = visitor.get(path)
        assert b'data-page-appearance="light" data-follow-system-appearance' in base.data
        inferred = visitor.get(path, query_string={"_scheme": "dark"})
        assert b'data-page-appearance="dark" data-follow-system-appearance' in inferred.data
        assert not any(value.startswith("evergreen_appearance=") for value in inferred.headers.getlist("Set-Cookie"))

    response = visitor.get(
        "/preview/rialto?mode=dark&remember_appearance=1",
        headers={"X-Evergreen-Appearance": "store", "Sec-Fetch-Site": "same-origin"},
    )
    assert response.status_code == 204 and response.headers["Set-Cookie"].startswith("evergreen_appearance=dark;")
    for path in ("/", *public):
        assert b'data-page-appearance="dark">' in visitor.get(path + "?_scheme=light").data
    explicit = visitor.get("/themes/rialto/downloads?mode=light&format=vscode")
    assert b'data-page-appearance="light">' in explicit.data and "Set-Cookie" not in explicit.headers
    cross_site = visitor.get("/?appearance=light&remember_appearance=1", headers={"Sec-Fetch-Site": "cross-site"})
    assert cross_site.status_code == 200 and "Set-Cookie" not in cross_site.headers
    assert b'data-page-appearance="dark">' in visitor.get("/").data
    assert visitor.get("/api/v1/themes?_scheme=light").status_code == 404


def test_system_appearance_survives_internal_links_and_explorer_fragments(app):
    visitor = app.test_client()
    home = visitor.get("/?_scheme=dark").data
    assert b'class="theme-card" href="/preview/rialto"' in home
    preview = visitor.get("/preview/rialto?_scheme=dark").data
    assert b'href="/themes/rialto/downloads" data-theme-mode' in preview
    downloads = visitor.get("/themes/rialto/downloads?_scheme=dark").data
    assert b'/themes/rialto/downloads?format=vscode&amp;file=theme.json#download-files' in downloads
    fragment = visitor.get(
        "/themes/rialto/downloads?format=vscode&file=theme.json",
        headers={"X-Evergreen-View": "files", "X-Evergreen-System-Appearance": "dark"},
    )
    assert b'data-filename="evergreen-rialto-dark/theme.json"' in fragment.data
    action = visitor.get("/themes/rialto/downloads?mode=dark&format=vscode&file=theme.json&remember_appearance=1")
    assert action.location == "/themes/rialto/downloads?mode=dark&format=vscode&file=theme.json"
    assert b'data-page-appearance="dark">' in visitor.get("/").data


def test_appearance_action_preserves_query_as_data(app):
    visitor = app.test_client()
    response = visitor.get(
        "/themes/rialto/design?mode=dark&color=blue&color=green"
        "&_external=yes&_anchor=abc&_method=POST&remember_appearance=1"
    )
    assert response.status_code == 303
    assert response.location == (
        "/themes/rialto/design?mode=dark&color=blue&color=green"
        "&_external=yes&_anchor=abc&_method=POST"
    )


def test_home_uses_evergreen_after_viewing_rialto(app):
    visitor = app.test_client()
    dark = json.loads(visitor.get("/themes/evergreen/export/json?mode=dark").data)
    light = json.loads(visitor.get("/themes/evergreen/export/json?mode=light").data)
    rialto = json.loads(visitor.get("/themes/rialto/export/json?mode=dark").data)
    assert dark["background"] != rialto["background"]

    def home_style(path):
        page = visitor.get(path)
        assert page.status_code == 200
        body = re.search(rb"<body[^>]*>", page.data)
        assert body is not None
        return body.group()

    assert visitor.get("/preview/rialto?mode=dark").status_code == 200
    assert f'--p-background:{light["background"]};'.encode() in home_style("/")
    assert visitor.get("/preview/rialto?mode=dark&remember_appearance=1").status_code == 303
    dark_home = home_style("/")
    assert b'data-appearance="dark"' in dark_home
    assert f'--p-background:{dark["background"]};'.encode() in dark_home
    assert f'--p-accent:{dark["accent"]};'.encode() in dark_home
    assert f'--p-background:{rialto["background"]};'.encode() not in dark_home
    assert f'--p-background:{light["background"]};'.encode() in home_style("/?appearance=light")
