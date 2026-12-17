from io import BytesIO
from urllib.parse import parse_qs, urlsplit

from test_access import USERS, instance, sign_in
from test_app import create, image, token


def test_open_guest_standalone_form_preserves_appearance_and_draft_access(tmp_path):
    app = instance(tmp_path, EVERGREEN_ACCESS="open")
    browser = app.test_client()
    home = browser.get("/?appearance=dark")
    assert b'href="/create?appearance=dark">Create a theme' in home.data
    assert b'id="create"' in home.data
    assert b"data-photo-form" not in home.data
    page = browser.get("/create?appearance=dark")
    assert page.status_code == 200 and b'data-appearance="dark"' in page.data
    assert b'name="description"' in page.data and b'data-photo-form' in page.data
    assert b'action="/themes?appearance=dark"' in page.data

    created = browser.post(
        "/themes?appearance=dark",
        data={
            "name": "Standalone coastal draft",
            "description": "Pines above the water",
            "photos": image(),
            "csrf_token": token(browser, "/create"),
        },
    )
    assert created.status_code == 302
    assert created.location == "/themes/standalone-coastal-draft?appearance=dark"
    studio = browser.get(created.location)
    assert b'data-appearance="dark"' in studio.data
    assert b"Pines above the water" in studio.data
    assert b'href="/#library"' in studio.data
    fresh = app.test_client()
    assert fresh.get("/themes/standalone-coastal-draft").status_code == 404


def test_locked_sign_in_only_continues_to_the_allowed_creation_page(tmp_path):
    app = instance(tmp_path, EVERGREEN_ACCESS="locked", EVERGREEN_USERS=USERS)
    visitor = app.test_client()
    assert b"Sign in to create" in visitor.get("/").data
    page = visitor.get("/create?appearance=dark")
    target = urlsplit(page.location)
    assert page.status_code == 302 and target.path == "/login"
    assert parse_qs(target.query) == {"appearance": ["dark"], "continue": ["create"]}

    values = {"username": "alice", "csrf_token": token(visitor, page.location)}
    failed = visitor.post(page.location, data={**values, "password": "wrong"})
    assert failed.status_code == 401 and b'data-appearance="dark"' in failed.data
    assert b'action="/login?appearance=dark&amp;continue=create"' in failed.data
    assert b'continue=create' in failed.data
    success = visitor.post(page.location, data={**values, "password": "test"})
    assert success.location == "/create?appearance=dark"
    assert b'data-photo-form' in visitor.get(success.location).data

    foreign = app.test_client()
    attempt = "/login?continue=https://destination.test/&next=//destination.test/"
    response = foreign.post(attempt, data={
        "username": "alice", "password": "test", "csrf_token": token(foreign, attempt),
    })
    assert response.location == "/"


def test_native_validation_retains_text_and_does_not_create_a_partial_theme(tmp_path):
    app = instance(tmp_path, EVERGREEN_ACCESS="open")
    client = app.test_client()
    common = {
        "name": "Tentative & <summit>",
        "description": 'Morning "light"',
        "csrf_token": token(client, "/create"),
    }
    for data, message in (
        ({"photos": [image(), (BytesIO(b"This is not an image."), "damaged.png")]}, b"Image 2."),
        ({}, b"Choose 1 to 24 images."),
        ({"name": "x" * 81, "photos": image()}, b"Enter 1 to 80 characters."),
    ):
        response = client.post("/themes?appearance=dark", data={**common, **data})
        assert response.status_code == 400
        assert message in response.data and b"Reselect your images" in response.data
        assert b"Morning &#34;light&#34;" in response.data
        assert b'data-appearance="dark"' in response.data
        if "name" not in data:
            assert b'value="Tentative &amp; &lt;summit&gt;"' in response.data
    assert b"Tentative" not in client.get("/").data
    assert client.post("/themes", data={"name": "No csrf", "photos": image()}).status_code == 403
    invalid = client.post("/themes", data={**common, "photos": (BytesIO(b"This is not an image."), "invalid.png")},
                          headers={"Accept": "application/json"})
    assert invalid.is_json and invalid.status_code == 400


def test_oversized_native_upload_offers_a_new_form(tmp_path):
    app = instance(tmp_path, EVERGREEN_ACCESS="open")
    browser = app.test_client()
    csrf = token(browser, "/create")
    app.config["MAX_CONTENT_LENGTH"] = 512
    response = browser.post("/themes", data={
        "name": "Over upload capacity", "photos": (BytesIO(b"0" * 1024), "large.png"),
        "csrf_token": csrf,
    })
    assert response.status_code == 413
    assert b"The selected files exceed the upload limit." in response.data
    assert b"Reselect your images" in response.data and b"data-photo-form" in response.data


def test_paused_public_and_mapped_hosts_keep_creation_boundaries(tmp_path):
    app = instance(tmp_path, EVERGREEN_ACCESS="open", EVERGREEN_USERS=USERS)
    admin = sign_in(app.test_client(), "admin")
    record = create(admin, "Mapped example")
    assert admin.patch(f"/themes/{record['slug']}", json={
        "domain": "mapped.test", "publication_action": "publish",
    }).status_code == 200
    assert admin.post("/admin/settings", data={
        "publication_policy": "author-choice", "creation_enabled": "0",
    }).status_code == 303
    guest = app.test_client()
    paused = guest.get("/create")
    assert paused.status_code == 403 and b"New theme creation is paused" in paused.data
    assert b"Explore the library" in paused.data and b"data-photo-form" not in paused.data
    assert b"data-photo-form" in admin.get("/create").data
    assert guest.post("/themes", data={
        "name": "Paused", "photos": image(), "csrf_token": token(guest, "/login"),
    }).status_code == 403
    # The native creation route remains absent from both kinds of non-author host.
    for host in ("mapped.test", "foreign.test"):
        assert guest.get("/create", base_url=f"https://{host}").status_code == 404
        assert guest.post("/themes", base_url=f"https://{host}").status_code == 404
