import sqlite3

from test_access import instance, sign_in, template_context
from test_app import create, token
from werkzeug.security import check_password_hash


def add(admin, username, role="author", password="initial password"):
    return admin.post(
        "/admin/accounts",
        data={"username": username, "role": role, "password": password},
    )


def change(admin, username, action, **fields):
    return admin.post(
        f"/admin/accounts/{username}", data={"account_action": action, **fields}
    )


def test_account_actions_hash_passwords_and_revoke_sessions(tmp_path):
    app = instance(tmp_path, EVERGREEN_PASSWORD="test")
    bootstrap = sign_in(app.test_client())
    assert (
        bootstrap.post("/admin/accounts", headers={"X-CSRF-Token": "wrong"}).status_code
        == 403
    )
    assert add(bootstrap, "Mira").status_code == 303
    assert add(bootstrap, "mira").status_code == 409
    assert add(bootstrap, "invalid name").status_code == 400
    with sqlite3.connect(tmp_path / "evergreen.sqlite3") as db:
        (password_hash,) = db.execute(
            "SELECT password_hash FROM accounts WHERE username='Mira'"
        ).fetchone()
    assert password_hash != "initial password" and check_password_hash(
        password_hash, "initial password"
    )
    with template_context(app) as contexts:
        dashboard = bootstrap.get("/admin")
        assert dashboard.status_code == 200
        assert (
            password_hash.encode() not in dashboard.data
            and b"initial password" not in dashboard.data
        )
        rows = contexts[-1]["accounts"]
        assert [(row["username"], row["source"]) for row in rows] == [
            ("", "configuration"),
            ("Mira", "managed"),
        ]
        assert not any("password_hash" in row or "password" in row for row in rows)

    mira = sign_in(app.test_client(), "Mira", "initial password")
    theme = create(mira, "Mira’s private draft")
    draft = f"/themes/{theme['slug']}"
    assert mira.get("/admin").status_code == 403
    assert add(mira, "Intrusion").status_code == 403
    assert change(bootstrap, "Mira", "role", role="admin").status_code == 303
    assert mira.get("/admin").status_code == 403
    mira = sign_in(app.test_client(), "Mira", "initial password")
    assert mira.get("/admin").status_code == 200
    assert change(bootstrap, "Mira", "disable").status_code == 303
    assert mira.get(draft).status_code == 302
    assert mira.get("/admin").status_code == 403
    assert bootstrap.get(draft).status_code == 200
    assert change(bootstrap, "Mira", "enable").status_code == 303
    assert mira.get("/admin").status_code == 403

    mira = sign_in(app.test_client(), "Mira", "initial password")
    assert (
        change(bootstrap, "Mira", "reset-password", password="new password").status_code
        == 303
    )
    assert mira.get("/admin").status_code == 403
    client = app.test_client()
    invalid = client.post(
        "/login",
        data={
            "username": "Mira",
            "password": "initial password",
            "csrf_token": token(client, "/login"),
        },
    )
    assert invalid.status_code == 401
    assert sign_in(client, "Mira", "new password").get(draft).status_code == 200
    assert sign_in(app.test_client()).get("/admin").status_code == 200


def test_configured_accounts_are_read_only_and_last_admin_cannot_be_removed(tmp_path):
    app = instance(tmp_path, EVERGREEN_USERS={"Owner": "test"})
    owner = sign_in(app.test_client(), "Owner")
    assert add(owner, "owner").status_code == 409
    assert (
        change(owner, "Owner", "reset-password", password="new password").status_code
        == 403
    )
    assert add(owner, "Next", "admin").status_code == 303

    restarted = instance(tmp_path)
    admin = sign_in(restarted.test_client(), "Next", "initial password")
    with template_context(restarted) as contexts:
        assert admin.get("/admin").status_code == 200
        assert contexts[-1]["accounts"][0]["actions"] == ["reset-password"]
    assert change(admin, "Next", "disable").status_code == 409
    assert change(admin, "Next", "role", role="author").status_code == 409
    assert admin.get("/admin").status_code == 200
    assert add(admin, "Second", "admin").status_code == 303
    assert change(admin, "Next", "role", role="author").status_code == 303
    assert admin.get("/admin").status_code == 403
    assert (
        sign_in(restarted.test_client(), "Second", "initial password")
        .get("/admin")
        .status_code
        == 200
    )


def test_managed_admin_write_routes_are_unavailable_on_mapped_hosts(tmp_path):
    app = instance(tmp_path, EVERGREEN_PASSWORD="test")
    admin = sign_in(app.test_client())
    theme = create(admin, "Custom host")
    assert (
        admin.patch(
            f"/themes/{theme['slug']}",
            json={"domain": "public.test", "published": True},
        ).status_code
        == 200
    )
    assert (
        admin.post(
            "/admin/accounts",
            data={"username": "Hidden", "role": "author", "password": "test"},
            base_url="https://public.test",
        ).status_code
        == 404
    )
    assert (
        admin.post(
            "/admin/accounts/Hidden",
            data={"account_action": "disable"},
            base_url="https://public.test",
        ).status_code
        == 404
    )
