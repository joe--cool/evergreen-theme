import json
import re
from base64 import urlsafe_b64decode
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from limits.errors import StorageError
from openapi_schema_validator import OAS30Validator
from openapi_spec_validator import validate
from test_access import USERS, instance, sign_in
from test_app import create, image

from exports import DESIGN_FORMATS, FORMATS
from public_api import PROBLEM_TYPE

ROOT = "/api/v1/themes"
API_CONFIG = {
    "EVERGREEN_API_HOST": "localhost",
    "EVERGREEN_API_LIMIT_STORAGE": "memory://",
    "EVERGREEN_API_CLIENT_LIMIT": "1000/minute",
    "EVERGREEN_API_EXPENSIVE_LIMIT": "1000/minute",
    "EVERGREEN_API_INSTANCE_LIMIT": "1000/minute",
}


@pytest.fixture
def public_app(tmp_path):
    return instance(tmp_path, **API_CONFIG, EVERGREEN_USERS=USERS, AUTHOR_HOST="localhost,alias.test")


def assert_problem(response, status, code):
    assert response.status_code == status
    assert response.mimetype == PROBLEM_TYPE
    if response.data:
        assert response.json["status"] == status
        assert response.json["code"] == code
    assert response.headers["Cache-Control"] == "private, no-store"
    assert "Set-Cookie" not in response.headers


def test_api_opt_in_and_canonical_host(tmp_path, public_app):
    disabled = instance(tmp_path / "disabled").test_client()
    assert_problem(disabled.get(ROOT), 404, "not_found")
    with pytest.raises(ValueError, match="author hostname"):
        instance(tmp_path / "host", **{**API_CONFIG, "EVERGREEN_API_HOST": "outside.test"})
    with pytest.raises(ValueError, match="shared Redis or Valkey"):
        instance(tmp_path / "store", **{**API_CONFIG, "EVERGREEN_API_LIMIT_STORAGE": ""})

    client = public_app.test_client()
    for path in (ROOT, "/api/openapi.json", "/api/docs/", "/api/docs/swagger-ui-bundle.js", "/api/missing"):
        assert_problem(client.get(path, base_url="http://alias.test"), 404, "not_found")
        assert_problem(client.get(path, base_url="http://foreign.test"), 404, "not_found")
    assert client.get("/", base_url="http://alias.test").status_code == 200
    assert client.get("/api/docs/").status_code == 200


def test_api_cookie_independence_and_public_media(public_app):
    owner = sign_in(public_app.test_client(), "alice")
    administrator = sign_in(public_app.test_client(), "admin")
    visitor = public_app.test_client()
    record = create(owner, "Public example")
    slug = record["slug"]
    route = f"{ROOT}/{slug}"
    photo = record["photos"][0]
    for actor in (owner, administrator, visitor):
        for path in (route, f"{route}/design", f"{route}/exports/css", f"{route}/wallpapers/{photo['slug']}"):
            assert_problem(actor.get(path), 404, "not_found")
    assert owner.patch(f"/themes/{slug}", json={
        "published": True, "domain": "mapped.test",
        "photos": [{"slug": photo["slug"], "wallpaper": True, "attribution": "Public credit"}],
    }).status_code == 200

    detail = visitor.get(route).json
    assert set(detail) == {"slug", "name", "description", "artwork", "links", "palettes", "wallpapers"}
    assert detail == owner.get(route).json == administrator.get(route).json
    serialized = json.dumps(detail)
    for private in ("/media/", "owner", "mapped.test", "private-IMG999", "samples"):
        assert private not in serialized
    (wallpaper,) = detail["wallpapers"]
    assert wallpaper["credit"] == "Public credit"
    download = visitor.get(wallpaper["download"])
    assert download.status_code == 200 and download.mimetype == "image/jpeg"
    assert download.data == visitor.get(photo["url"]).data
    assert visitor.head(wallpaper["download"]).status_code == 200
    assert f"{ROOT}/evergreen/wallpapers/{wallpaper['key']}" != wallpaper["download"]
    assert_problem(visitor.get(f"{ROOT}/evergreen/wallpapers/{wallpaper['key']}"), 404, "not_found")
    assert_problem(visitor.get(route, base_url="http://mapped.test"), 404, "not_found")
    assert_problem(visitor.get(wallpaper["download"], base_url="http://mapped.test"), 404, "not_found")
    assert visitor.get("/", base_url="http://mapped.test").status_code == 200

    assert owner.patch(f"/themes/{slug}", json={
        "photos": [{"slug": photo["slug"], "wallpaper": False}],
    }).status_code == 200
    assert_problem(visitor.head(wallpaper["download"]), 404, "not_found")
    assert visitor.get(route).json["wallpapers"] == []
    assert owner.patch(f"/themes/{slug}", json={"published": False}).status_code == 200
    assert_problem(visitor.get(route), 404, "not_found")
    assert_problem(owner.get(route), 404, "not_found")


def test_api_open_has_no_sessions_before_or_after_failures(tmp_path):
    app = instance(tmp_path, **API_CONFIG, EVERGREEN_ACCESS="open")
    client = app.test_client()
    for route in (ROOT, f"{ROOT}/missing", "/api/absent", "/api/docs/", f"{ROOT}/evergreen/exports/design-css"):
        for method in (client.get, client.head):
            response = method(route)
            assert "Set-Cookie" not in response.headers
            assert "Cookie" not in response.vary
    assert client.get("/").headers.get("Set-Cookie")


def test_filters_cursor_and_unknown_query_parameters(public_app):
    client = public_app.test_client()
    for mode in ("dark", "light"):
        first = client.get(f"{ROOT}?mode={mode}&limit=1").json
        assert [item["slug"] for item in first["items"]] == ["evergreen"]
        following = client.get(first["next"]).json
        assert [item["slug"] for item in following["items"]] == ["rialto"]
        assert following["next"] is None
        wrong_mode = first["next"].replace(f"mode={mode}", f"mode={'dark' if mode == 'light' else 'light'}")
        assert_problem(client.get(wrong_mode), 400, "invalid_request")
    assert [item["slug"] for item in client.get(f"{ROOT}?color=orange&color=green").json["items"]] == ["evergreen", "rialto"]
    assert [item["slug"] for item in client.get(f"{ROOT}?name=ever&color=orange&color=yellow&warmth=warm").json["items"]] == []
    for arguments in ("cursor=invalid", "limit=500", "mode=night", "mode=dark&mode=light", "bogus=true", "color=no-color"):
        assert_problem(client.get(f"{ROOT}?{arguments}"), 400, "invalid_request")
    rejected = client.post(ROOT)
    assert_problem(rejected, 405, "method_not_allowed")
    assert {"GET", "HEAD"} <= {value.strip() for value in rejected.headers["Allow"].split(",")}


@pytest.mark.parametrize("mode", ("dark", "light"))
def test_all_export_outputs_unchanged(public_app, mode):
    client = public_app.test_client()
    for slug in ("evergreen", "rialto"):
        detail = client.get(f"{ROOT}/{slug}").json
        assert detail["palettes"][mode] == json.loads(client.get(f"/themes/{slug}/export/json?mode={mode}").data)
        assert client.get(f"{ROOT}/{slug}/design?mode={mode}").json == client.get(
            f"/themes/{slug}/export/design-json?mode={mode}"
        ).json
        exports = client.get(detail["links"]["exports"]).json["items"]
        assert {item["format"] for item in exports} == set(FORMATS) | set(DESIGN_FORMATS)
        for entry in exports:
            actual = client.get(entry[mode])
            legacy = client.get(f"/themes/{slug}/export/{entry['format']}?mode={mode}")
            assert actual.status_code == 200
            if entry["format"] == "vscode":
                with ZipFile(BytesIO(actual.data)) as actual_zip, ZipFile(BytesIO(legacy.data)) as legacy_zip:
                    assert actual_zip.namelist() == legacy_zip.namelist()
                    assert [actual_zip.read(member) for member in actual_zip.namelist()] == [
                        legacy_zip.read(member) for member in legacy_zip.namelist()
                    ]
            else:
                assert actual.data == legacy.data
            assert actual.mimetype == legacy.mimetype == entry["media_type"]
            assert actual.headers["Content-Disposition"] == legacy.headers["Content-Disposition"]
            head = client.head(entry[mode])
            assert head.status_code == 200 and head.content_length == actual.content_length
            assert not head.data


def test_rate_limit_is_scoped_and_fails_closed(tmp_path, monkeypatch):
    app = instance(tmp_path, **{**API_CONFIG, "EVERGREEN_API_CLIENT_LIMIT": "1/minute"})
    client = app.test_client()
    assert client.get(ROOT, environ_overrides={"REMOTE_ADDR": "192.0.2.10"}).status_code == 200
    over = client.get("/api/openapi.json", environ_overrides={"REMOTE_ADDR": "192.0.2.10"},
                      headers={"X-Forwarded-For": "192.0.2.11"})
    assert_problem(over, 429, "rate_limited")
    assert 0 < int(over.headers["Retry-After"]) <= 61
    assert client.get(ROOT, environ_overrides={"REMOTE_ADDR": "192.0.2.11"}).status_code == 200

    def unavailable(*_arguments):
        raise StorageError("Sensitive backing store details")

    (limiter,) = app.extensions["limiter"]
    monkeypatch.setattr(limiter.limiter, "hit", unavailable)
    outage = client.get(ROOT)
    assert_problem(outage, 503, "unavailable")
    assert b"Sensitive" not in outage.data
    assert client.get("/").status_code == 200


def test_generated_spec_and_json_responses(public_app):
    client = public_app.test_client()
    spec = client.get("/api/openapi.json").json
    validate(spec)
    assert spec["openapi"] == "3.0.3"
    values = {"slug": "evergreen", "kind": "css", "key": "missing"}
    for path, operations in spec["paths"].items():
        assert path.startswith(ROOT)
        assert set(operations) >= {"get", "head"}
        actual_path = path.format(**values)
        response = client.get(actual_path)
        schema = operations["get"]["responses"][str(response.status_code)]["content"][response.mimetype]["schema"]
        if response.is_json:
            OAS30Validator({"components": spec["components"], **schema}).validate(response.json)

    docs = client.get("/api/docs/").get_data(as_text=True)
    assert re.search(r'"validatorUrl": null', docs)
    assert client.get("/api/docs/swagger-ui-bundle.js").status_code == 200
    source = Path("contracts/public-api-v1.json")
    assert json.loads(source.read_text()) == spec



def test_sparse_pages_never_use_private_slug_as_cursor(public_app, monkeypatch):
    import public_api

    monkeypatch.setattr(public_api, "SCAN_SIZE", 1)
    owner = sign_in(public_app.test_client(), "alice")
    create(owner, "Albatross secret")
    create(owner, "Jupiter secret")
    client = public_app.test_client()
    first = client.get(f"{ROOT}?name=rialto").json
    assert first["items"] == []
    cursor = first["next"].split("cursor=", 1)[1]
    decoded = urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    assert decoded.startswith("1.evergreen.")
    following = client.get(first["next"]).json
    assert [entry["slug"] for entry in following["items"]] == ["rialto"]
    assert following["next"] is None


def test_private_only_policy_hides_previously_public_records(public_app):
    owner = sign_in(public_app.test_client(), "alice")
    administrator = sign_in(public_app.test_client(), "admin")
    saved = create(owner, "Before policy")
    slug = saved["slug"]
    assert owner.patch(f"/themes/{slug}", json={"published": True}).status_code == 200
    guest = public_app.test_client()
    assert guest.get(f"{ROOT}/{slug}").status_code == 200
    assert administrator.post("/admin/settings", data={"publication_policy": "private-only",
                                                      "creation_enabled": "1"}).status_code in (302, 303)
    assert_problem(guest.get(f"{ROOT}/{slug}"), 404, "not_found")
    assert [item["slug"] for item in guest.get(ROOT).json["items"]] == ["evergreen", "rialto"]


def test_description_search_matches_library_and_keeps_legacy_cursors(public_app):
    author = sign_in(public_app.test_client(), "alice")
    visitor = public_app.test_client()
    public_slugs = []
    for name in ("Alpine sunset", "Alpine meadow"):
        response = author.post("/themes", data={
            "name": name, "description": '  Unique Straße <ridge>  ', "photos": image(),
        })
        assert response.status_code == 200
        theme = response.json
        public_slugs.append(theme["slug"])
        assert theme["description"] == "Unique Straße <ridge>"
        assert author.patch(f"/themes/{theme['slug']}", json={
            "publication_action": "publish", "dark": {"accent": "#006c33"},
        }).status_code == 200
    draft = create(author, "Private finding")
    assert author.patch(
        f"/themes/{draft['slug']}", json={"description": "Unique Straße private-only-marker"},
    ).status_code == 200
    page = visitor.get("/?q=STRASSE&name=Alpine&appearance=dark&color=green&warmth=cool")
    api = visitor.get(f"{ROOT}?q=STRASSE&name=Alpine&mode=dark&color=green&warmth=cool")
    assert {theme["slug"] for theme in api.json["items"]} == set(public_slugs)
    assert all(f"/preview/{slug}?mode=dark".encode() in page.data for slug in public_slugs)
    assert draft["slug"].encode() not in page.data and draft["slug"].encode() not in api.data
    assert b"private-only-marker" not in page.data and b"private-only-marker" not in api.data
    assert visitor.get(f"{ROOT}?name=strasse").json["items"] == []
    assert visitor.get(f"{ROOT}?q=private-only-marker").json["items"] == []
    assert b"No themes match" in visitor.get("/?q=private-only-marker").data
    assert b"private-only-marker" not in visitor.get(f"/preview/{draft['slug']}").data
    assert b"Unique Stra" in visitor.get(f"/preview/{public_slugs[0]}").data
    assert b"&lt;ridge&gt;" in visitor.get(f"/preview/{public_slugs[0]}").data

    legacy = visitor.get(f"{ROOT}?name=alpine&limit=1").json["next"]
    assert visitor.get(legacy).status_code == 200
    assert visitor.get(f"{legacy}&q=STRASSE").status_code == 400
    bound = visitor.get(f"{ROOT}?q=STRASSE&limit=1").json["next"]
    assert "q=strasse" in bound
    assert visitor.get(bound).status_code == 200
    assert visitor.get(bound.replace("q=strasse", "q=alpine")).status_code == 400
    assert visitor.get(ROOT, query_string={"q": "x" * 81}).status_code == 400
    assert visitor.get(f"{ROOT}?q=%20").json == visitor.get(ROOT).json


def test_create_description_bound_edit_and_clear(public_app):
    author = sign_in(public_app.test_client(), "alice")
    bad = author.post("/themes", data={
        "name": "A rejected description", "description": "x" * 2001, "photos": image(),
    })
    assert bad.status_code == 400
    good = author.post("/themes", data={
        "name": "A supported description", "description": "x" * 2000, "photos": image(),
    })
    assert good.status_code == 200
    theme = good.json
    path = f"/themes/{theme['slug']}"
    assert theme["description"] == "x" * 2000
    edited = author.patch(path, json={"description": "  Edited in Studio  "})
    assert edited.json["description"] == "Edited in Studio"
    assert author.patch(path, json={"description": ""}).json["description"] == ""
