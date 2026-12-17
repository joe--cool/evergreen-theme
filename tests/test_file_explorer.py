import re
from html import unescape
from io import BytesIO
from zipfile import ZipFile

import pytest
from test_app import create

from design_palette import contrast
from explorer import explorer_colors
from exports import DESIGN_FORMATS, FORMATS

pytest_plugins = ("test_app",)


def visible_source(response):
    assert response.status_code == 200 and response.cache_control.no_store
    source = re.search(rb'<pre tabindex="0" aria-label="([^"]+)"><code>(.*?)</code></pre>',
                       response.data, re.DOTALL)
    return tuple(unescape(value.decode()) for value in source.groups())


@pytest.mark.parametrize("mode", ("light", "dark"))
@pytest.mark.parametrize("slug", ("evergreen", "rialto"))
def test_source_matches_export_bytes(app, slug, mode):
    visitor = app.test_client()
    base = f"/themes/{slug}"
    for kind in (*FORMATS, *DESIGN_FORMATS):
        attachment = visitor.get(f"{base}/export/{kind}", query_string={"mode": mode})
        assert attachment.status_code == 200
        if kind == "vscode":
            with ZipFile(BytesIO(attachment.data)) as archive:
                folder = f"evergreen-{slug}-{mode}"
                for file in ("package.json", "theme.json"):
                    path, text = visible_source(visitor.get(f"{base}/downloads", query_string={
                        "mode": mode, "format": kind, "file": file,
                    }))
                    assert path == f"{folder}/{file}"
                    assert text.encode() == archive.read(path)
            continue
        design = kind in DESIGN_FORMATS
        path, text = visible_source(visitor.get(
            f"{base}/{'design' if design else 'downloads'}",
            query_string={"mode": mode, "format": kind.removeprefix("design-")},
        ))
        assert f"attachment; filename={path}" == attachment.headers["Content-Disposition"]
        assert text.encode() == attachment.data


@pytest.mark.parametrize("mode", ("light", "dark"))
def test_download_preview_visibility_and_zip_members(app, mode):
    visitor = app.test_client()
    path = "/themes/evergreen/downloads"
    initial = visitor.get(path, query_string={"mode": mode})
    assert b"data-file-disclosure>" in initial.data
    assert b"<summary>Preview files</summary>" in initial.data
    assert b'aria-label="Download VS Code"' in initial.data

    for explicit in ({"format": "vscode"}, {"file": "theme.json"},
                     {"format": "vscode", "file": "theme.json"}):
        selected = visitor.get(path, query_string={"mode": mode, **explicit})
        assert b"data-file-disclosure open>" in selected.data
        assert selected.data.count(f"<code>evergreen-evergreen-{mode}/</code>".encode()) == 1
        assert b"<code>package.json</code>" in selected.data and b"<code>theme.json</code>" in selected.data
        name = explicit.get("file", "package.json")
        assert f"<h3><code>{name}</code></h3>".encode() in selected.data
        assert visible_source(selected)[0] == f"evergreen-evergreen-{mode}/{name}"


def test_native_and_fragment_requests_use_the_same_scope(app, author):
    theme = create(author, "File browser <test>")
    visitor = app.test_client()
    base = f'/themes/{theme["slug"]}'
    visible, hidden = theme["photos"]
    href = f"{base}/downloads?mode=dark&format=vscode&file=theme.json"
    fragment = {"X-Evergreen-View": "files"}
    full = author.get(href)
    partial = author.get(href, headers=fragment)
    assert b"<!doctype html>" in full.data and b"<!doctype html>" not in partial.data
    assert visible_source(full) == visible_source(partial)
    assert visitor.get(href, headers=fragment).status_code == 404
    for query in ("format=invalid", "format=vscode&file=hidden.json", "format=wallpapers"):
        assert author.get(f"{base}/downloads?{query}", headers=fragment).status_code == 404

    edit = {"slug": visible["slug"], "wallpaper": True, "attribution": "Author archive"}
    assert author.patch(base, json={"domain": "source.test", "published": True, "photos": [edit]}).status_code == 200
    host = "https://source.test"
    selected = visitor.get("/downloads?format=wallpapers", headers=fragment, base_url=host)
    assert selected.status_code == 200
    assert b"data-file-disclosure open>" in selected.data and b"data-file-editor" not in selected.data
    assert visible["thumbnail"].encode() in selected.data and b"Author archive" in selected.data
    assert hidden["thumbnail"].encode() not in selected.data
    assert visitor.get(
        f'/downloads?format=wallpapers&file={hidden["slug"]}', headers=fragment, base_url=host,
    ).status_code == 404
    assert visitor.get("/themes/evergreen/downloads", headers=fragment, base_url=host).status_code == 404
    assert author.patch(base, json={"photos": [{**edit, "wallpaper": False}]}).status_code == 200
    assert visitor.get("/downloads?format=wallpapers", headers=fragment, base_url=host).status_code == 404


def test_editor_text_and_focus_stay_readable_with_monochrome_saved_palette():
    roles = dict.fromkeys(
        ("background", "surface", "foreground", "muted", "accent", "purple", "green", "cyan", "orange"),
        "#727272",
    )
    colors = explorer_colors(roles)
    assert colors["background"] == colors["surface"] == "#727272"
    assert colors["selection"] == "#727272"
    for key in ("ink", "comment", "keyword", "string", "type", "number"):
        assert contrast(colors[key], colors["background"]) >= 4.5
    assert contrast(colors["gutter"], colors["surface"]) >= 4.5
    assert contrast(colors["focus"], colors["background"]) >= 3
    assert contrast(colors["selection-ink"], colors["selection"]) >= 4.5
