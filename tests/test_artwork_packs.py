import json
import re
import sqlite3
from contextlib import closing

import pytest
from test_access import instance, sign_in
from test_app import create

from app import ART, DEFAULT_ART


def get_artwork(response):
    assert response.status_code == 200
    return re.findall(
        r'<svg class="landscape" data-artwork="([^"]+)"',
        response.get_data(as_text=True),
    )


@pytest.mark.parametrize(
    ("pack", "label"),
    [(key, artwork["name"]) for key, artwork in ART.items() if key != DEFAULT_ART],
)
def test_artwork_selection_survives_restart_and_uses_public_access_rules(
    tmp_path, pack, label
):
    app = instance(tmp_path, EVERGREEN_PASSWORD="test")
    author = sign_in(app.test_client())
    theme = create(author, "Art pack fixture")
    slug = theme["slug"]
    target = f"/themes/{slug}"
    assert theme["art"] == "mountains"
    studio = author.get(target)
    assert get_artwork(studio) == [DEFAULT_ART, *ART]
    assert studio.data.count(b'<select id="studio-artwork" name="art" form="theme-settings">') == 1
    assert studio.data.count(b'id="studio-artwork-scene"') == 1
    assert b'<use href="#studio-artwork-scene"' in studio.data
    exports = {
        mode: author.get(f"{target}/export/json?mode={mode}").data
        for mode in ("light", "dark")
    }
    assert author.patch(target, json={"art": "../external.svg"}).status_code == 400
    assert author.patch(target, json={"art": pack}).json["art"] == pack
    assert all(
        author.get(f"{target}/export/json?mode={mode}").data == source
        for mode, source in exports.items()
    )
    assert app.test_client().get(f"/preview/{slug}").status_code == 404
    published = author.patch(
        target, json={"published": True, "domain": "art-pack.example"}
    ).json
    assert published["art"] == pack
    assert published["light"] == theme["light"] and published["dark"] == theme["dark"]

    restarted = instance(tmp_path, EVERGREEN_PASSWORD="test")
    owner = sign_in(restarted.test_client())
    studio = owner.get(f"{target}?mode=dark")
    assert get_artwork(studio)[0] == pack
    assert f'<option value="{pack}" selected>{label}</option>'.encode() in studio.data
    assert (
        restarted.test_client().get(published["photos"][0]["thumbnail"]).status_code
        == 404
    )
    visitor = restarted.test_client()
    for mode in ("light", "dark"):
        preview = visitor.get(f"/preview/{slug}?mode={mode}")
        assert get_artwork(preview) == [pack, pack]
        assert (
            b"// Apply the selected theme" in preview.data
            and b"Cascade Range" not in preview.data
        )
        assert get_artwork(visitor.get(f"{target}/downloads?mode={mode}")) == [pack]
        assert get_artwork(visitor.get(f"{target}/design?mode={mode}")) == [pack]
        for endpoint in ("/", "/downloads", "/design"):
            mapped = visitor.get(
                f"{endpoint}?mode={mode}", base_url="https://art-pack.example"
            )
            assert get_artwork(mapped) == ([pack, pack] if endpoint == "/" else [pack])
        assert (
            visitor.get(
                "/themes/evergreen/design", base_url="https://art-pack.example"
            ).status_code
            == 404
        )
    assert get_artwork(visitor.get("/")) == ["mountains"]


@pytest.mark.parametrize("art", [None, "unsupported-pack"])
def test_legacy_artwork_falls_back_without_rewriting_stored_record(tmp_path, art):
    app = instance(tmp_path, EVERGREEN_PASSWORD="test")
    author = sign_in(app.test_client())
    theme = create(author, "Legacy artwork")
    target = f"/themes/{theme['slug']}"
    assert author.patch(target, json={"published": True}).status_code == 200
    with closing(sqlite3.connect(tmp_path / "evergreen.sqlite3")) as db, db:
        key = (theme["slug"],)
        record = json.loads(
            db.execute("SELECT body FROM themes WHERE slug=?", key).fetchone()[0]
        )
        record.pop("art")
        if art:
            record["art"] = art
        raw = json.dumps(record)
        db.execute("UPDATE themes SET body=? WHERE slug=?", (raw, *key))
    assert get_artwork(app.test_client().get(f"/preview/{theme['slug']}")) == [
        "mountains",
        "mountains",
    ]
    assert get_artwork(author.get(target))[0] == "mountains"
    with closing(sqlite3.connect(tmp_path / "evergreen.sqlite3")) as db:
        assert (
            db.execute("SELECT body FROM themes WHERE slug=?", key).fetchone()[0] == raw
        )
