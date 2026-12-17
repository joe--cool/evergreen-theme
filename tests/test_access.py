import json
import sqlite3
from contextlib import contextmanager

from flask import template_rendered
from test_app import create, image, token

from app import create_app

USERS = {
    "alice": {"password": "test", "role": "author"},
    "bob": {"password": "test", "role": "author"},
    "admin": {"password": "test", "role": "admin"},
}


def instance(path, **settings):
    return create_app(
        {"TESTING": True, "DATA_DIR": path, "SECRET_KEY": "test key", **settings}
    )


def ready(client, page="/create"):
    client.get(page)
    with client.session_transaction() as current:
        client.environ_base["HTTP_X_CSRF_TOKEN"] = current["csrf"]
    client.environ_base["HTTP_ACCEPT"] = "application/json"
    return client


def sign_in(client, username="", password="test"):
    response = client.post(
        "/login",
        data={
            "username": username,
            "password": password,
            "csrf_token": token(client, "/login"),
        },
    )
    assert response.status_code == 302
    return ready(client, "/")


@contextmanager
def template_context(app):
    contexts = []

    def record(sender, template, context, **extra):
        contexts.append(context)

    with template_rendered.connected_to(record, app):
        yield contexts


def test_locked_author_ownership_and_safe_public_library(tmp_path):
    app = instance(tmp_path, EVERGREEN_USERS=USERS)
    visitor = app.test_client()
    assert visitor.post("/themes", data={"photos": image()}).status_code == 403
    alice = sign_in(app.test_client(), "alice")
    bob = sign_in(app.test_client(), "bob")
    admin = sign_in(app.test_client(), "admin")
    theme = create(alice, "Alice’s theme")
    assert "owner" not in theme
    base = f"/themes/{theme['slug']}"
    preview = f"/preview/{theme['slug']}"
    first, second = theme["photos"]

    for endpoint in (
        base,
        preview,
        f"{base}/downloads",
        f"{base}/design",
        f"{base}/export/json",
        first["url"],
    ):
        assert alice.get(endpoint).status_code == admin.get(endpoint).status_code == 200
        assert bob.get(endpoint).status_code == 404
    assert bob.patch(base, json={"name": "Changed"}).status_code == 404
    assert bob.get("/admin").status_code == 403
    assert (
        bob.post(
            "/admin/settings", data={"publication_policy": "all-public"}
        ).status_code
        == 403
    )
    assert (
        alice.patch(
            base,
            json={
                "photos": [
                    {"slug": second["slug"], "wallpaper": True, "attribution": "Alice"}
                ],
                "publication_action": "publish",
            },
        ).json["publication_status"]
        == "published"
    )
    assert bob.get(base).status_code == 404
    assert bob.get(preview).status_code == 200
    assert bob.get(first["url"]).status_code == 404
    assert bob.get(second["url"]).status_code == 200
    assert bob.post(f"{base}/photos", data={"photos": image()}).status_code == 404
    with template_context(app) as contexts:
        assert visitor.get("/").status_code == 200
        (public,) = (card for card in contexts[-1]["cards"] if not card["preset"])
        assert public["published"] and not public["can_edit"]
        assert (
            "owner" not in public
            and "samples" not in public
            and "suggestions" not in public
        )
        assert [photo["url"] for photo in public["photos"]] == [second["url"]]
        assert "samples" not in public["photos"][0]


def test_open_guest_session_and_csrf_isolation(tmp_path):
    app = instance(tmp_path, EVERGREEN_ACCESS="open", EVERGREEN_USERS=USERS)
    first = ready(app.test_client())
    second = ready(app.test_client())
    assert (
        app.test_client().post("/themes", data={"photos": image()}).status_code == 403
    )
    assert (
        first.post(
            "/themes", data={"photos": image()}, headers={"X-CSRF-Token": "wrong"}
        ).status_code
        == 403
    )
    theme = create(first, "Guest’s theme")
    base = f"/themes/{theme['slug']}"
    assert first.get(base).status_code == 200
    assert second.get(base).status_code == 404
    assert second.get(theme["photos"][0]["thumbnail"]).status_code == 404
    assert second.patch(base, json={"published": True}).status_code == 404
    assert second.get("/admin").status_code == 403
    sign_in(first, "admin")
    assert first.get(base).status_code == 200
    assert first.post("/logout").status_code == 302
    assert first.get(base).status_code == 200


def test_approval_and_revisions_reapply_visibility(tmp_path):
    app = instance(
        tmp_path, EVERGREEN_USERS=USERS, EVERGREEN_PUBLICATION="admin-approval"
    )
    alice = sign_in(app.test_client(), "alice")
    admin = sign_in(app.test_client(), "admin")
    guest = app.test_client()
    theme = create(alice, "Moderated")
    base = f"/themes/{theme['slug']}"
    public = f"/preview/{theme['slug']}"
    domain = "moderated.test"
    dashboard_action = f"/admin{base}/publication"
    assert alice.patch(base, json={"publication_action": "publish"}).status_code == 403
    pending = alice.patch(base, json={"domain": domain, "published": True}).json
    assert pending["publication_status"] == "pending" and not pending["published"]
    assert pending["publication_actions"] == ["withdraw"]
    assert alice.patch(base, json={"publication_action": "approve"}).status_code == 403
    assert (
        guest.get(public).status_code
        == guest.get("/", base_url=f"https://{domain}").status_code
        == 404
    )
    assert (
        admin.post(dashboard_action, data={"publication_action": "approve"}).status_code
        == 303
    )
    assert (
        guest.get(public).status_code
        == guest.get("/", base_url=f"https://{domain}").status_code
        == 200
    )
    assert admin.get("/admin", base_url=f"https://{domain}").status_code == 404
    assert (
        admin.post(
            dashboard_action,
            data={"publication_action": "unpublish"},
            base_url=f"https://{domain}",
        ).status_code
        == 404
    )
    assert (
        alice.patch(base, json={"published": True}).json["publication_status"]
        == "published"
    )
    assert (
        alice.patch(base, json={"description": "New revision"}).json[
            "publication_status"
        ]
        == "pending"
    )
    assert guest.get(public).status_code == 404
    assert guest.get(f"{base}/export/design-json").status_code == 404
    assert (
        admin.post(dashboard_action, data={"publication_action": "reject"}).status_code
        == 303
    )
    assert alice.patch(base, json={}).json["publication_status"] == "draft"


def test_settings_persist_and_public_default_is_not_retroactive(tmp_path):
    app = instance(tmp_path, EVERGREEN_USERS=USERS)
    alice = sign_in(app.test_client(), "alice")
    admin = sign_in(app.test_client(), "admin")
    # Existing private drafts stay private when using public-by-default.
    old = create(alice, "Private when created")
    old_base = f"/themes/{old['slug']}"
    assert (
        admin.post("/admin/settings", data={"publication_policy": "no"}).status_code
        == 400
    )
    assert (
        admin.post(
            "/admin/settings",
            data={"publication_policy": "all-public", "creation_enabled": "1"},
        ).status_code
        == 303
    )
    fresh = create(alice, "Public when created")
    assert fresh["published"] and not old["published"]
    guest = app.test_client()
    assert guest.get(f"/preview/{old['slug']}").status_code == 404
    assert guest.get(f"/preview/{fresh['slug']}").status_code == 200
    assert guest.get(fresh["photos"][0]["url"]).status_code == 404
    assert (
        admin.post(
            "/admin/settings",
            data={"publication_policy": "private-only", "creation_enabled": "0"},
        ).status_code
        == 303
    )

    restarted = instance(
        tmp_path, EVERGREEN_USERS=USERS, EVERGREEN_PUBLICATION="all-public"
    )
    guest = restarted.test_client()
    alice = sign_in(restarted.test_client(), "alice")
    admin = sign_in(restarted.test_client(), "admin")
    assert guest.get(f"/preview/{fresh['slug']}").status_code == 404
    assert (
        alice.post("/themes", data={"name": "Disabled", "photos": image()}).status_code
        == 403
    )
    assert alice.post(f"{old_base}/photos", data={"photos": image()}).status_code == 200
    assert alice.patch(old_base, json={"published": True}).status_code == 403
    assert create(admin, "Admin override")["published"] is False


def test_legacy_records_keep_admin_and_shared_password_access(tmp_path):
    legacy = instance(tmp_path, EVERGREEN_PASSWORD="test")
    client = sign_in(legacy.test_client())
    theme = create(client, "Legacy draft")
    base = f"/themes/{theme['slug']}"
    with sqlite3.connect(tmp_path / "evergreen.sqlite3") as db:
        row = db.execute(
            "SELECT body FROM themes WHERE slug=?", (theme["slug"],)
        ).fetchone()
        original = json.loads(row[0])
        original.pop("owner")
        db.execute(
            "UPDATE themes SET body=? WHERE slug=?",
            (json.dumps(original), theme["slug"]),
        )
    app = instance(tmp_path, EVERGREEN_USERS={**USERS, "legacy": "test"})
    assert sign_in(app.test_client(), "alice").get(base).status_code == 404
    assert sign_in(app.test_client(), "legacy").get(base).status_code == 200
    assert sign_in(app.test_client(), "admin").get(base).status_code == 200
