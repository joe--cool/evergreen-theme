"""Evergreen Theme. Authoring is confined to a configured host and signed session."""

import json
import os
import re
import secrets
import sqlite3
import unicodedata
from contextlib import closing
from copy import deepcopy
from functools import lru_cache
from hmac import compare_digest
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from flask import (
    Flask,
    abort,
    flash,
    g,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from PIL import Image, ImageOps
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

from catalog import ThemeCatalog, approved_wallpapers, effectively_public
from design_palette import (
    design_palette,
    text_pair_example,
    theme_chrome,
    uses_source_roles,
)
from explorer import APPLICATION_FORMATS, export_explorer, wallpaper_explorer
from exports import CHART_GROUPS, DESIGN_FORMATS, FORMATS, download
from library import COLOR_FAMILIES, LIBRARY_ACCENT_ROLES, WARMTHS, matching_cards
from palette import PREVIEW_ROLES, samples
from public_api import is_api_request, problem_response, register_public_api
from regional_palette import regional_colors
from source_palette import VERSION as SOURCE_VERSION
from source_palette import sample_populations, source_suggestions

DEFAULT_ART = "mountains"
ART = {
    "mountains": {"name": "Cascade ridgelines", "template": "art/mountains.html"},
    "city-lights": {"name": "City lights", "template": "art/city-lights.html"},
    "orbital-station": {"name": "Orbital station", "template": "art/orbital-station.html"},
    "printed-geometry": {"name": "Printed geometry", "template": "art/printed-geometry.html"},
    "woven-study": {"name": "Woven study", "template": "art/woven-study.html"},
    "ceramic-still-life": {"name": "Ceramic still life", "template": "art/ceramic-still-life.html"},
    "workshop-bench": {"name": "Workshop bench", "template": "art/workshop-bench.html"},
    "center-court": {"name": "Center court", "template": "art/center-court.html"},
    "tidal-glass": {"name": "Tidal glass", "template": "art/tidal-glass.html"},
    "after-hours-stage": {"name": "After-hours stage", "template": "art/after-hours-stage.html"},
}
APPEARANCES = {"light", "dark"}
ACCESS_MODES = {"locked", "open"}
PUBLICATION_POLICIES = {"author-choice", "private-only", "admin-approval", "all-public"}
ACCOUNT_ROLES = ("admin", "author")
PRESETS = [
    ("Evergreen", "reflecting-rainier.jpg", "Reflection Lake · Vulturesong · CC0 1.0"),
    (
        "Rialto",
        "rialto-afterglow.jpg",
        "Rialto Beach · M. Garland / Olympic National Park · U.S. public domain",
    ),
]
PRESET_DESCRIPTIONS = {
    "evergreen": "Clear blues from the sky above Reflection Lake in Mount Rainier National Park.",
    "rialto": "A coastal palette drawn from the sky and surf at Rialto Beach in Olympic National Park.",
}
PRESET_ARTWORK = {"rialto": "tidal-glass"}
PRESET_GENERATIONS = dict.fromkeys(("evergreen", "rialto"), SOURCE_VERSION)
PRESET_LIBRARY_ACCENTS = {"evergreen": ["green"], "rialto": ["orange"]}
LIMIT = 24
DESCRIPTION_LIMIT = 2000


def slugify(name):
    base = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[\s_-]+", "-", re.sub(r"[^a-z0-9\s_-]", "", base.lower())).strip("-") or "theme"


def unique_slug(base, taken):
    value, n = base, 1
    while value in taken:
        n += 1
        value = f"{base}-{n}"
    return value


def field(value, length, required=False):
    if not isinstance(value, str) or len(value) > length or (required and not value.strip()):
        abort(400, f"Enter {'1 to' if required else 'up to'} {length} characters.")
    return value.strip()


def boolean(value):
    if type(value) is not bool:
        abort(400, "Use true or false for this setting.")
    return value


def photo_data(stream):
    try:
        with Image.open(stream, formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > 50_000_000:
                abort(400, "Images must be at most 50 megapixels.")
            ImageOps.exif_transpose(source, in_place=True)
            image = source.convert("RGB")
            image.info.clear()
            full, small = BytesIO(), BytesIO()
            image.save(full, "JPEG", quality=94)
            image.thumbnail((720, 720))
            image.save(small, "JPEG", quality=85)
            return full.getvalue(), small.getvalue(), samples(image)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        abort(400, "Choose a valid JPEG, PNG or WebP image.")


def new_theme(name, slug, preset=False):
    return {
        "name": name,
        "slug": slug,
        "description": "",
        "domain": "",
        "published": preset,
        "photos": [],
        "art": DEFAULT_ART,
        "preset": preset,
    }


def selected_art(theme):
    key = theme.get("art")
    return key if isinstance(key, str) and key in ART else DEFAULT_ART


def attach(theme, role, data, credit=""):
    slug = theme["slug"]
    key = unique_slug(slug, {p["slug"] for p in theme["photos"]})
    theme["photos"].append(
        {
            "slug": key,
            "role": role,
            "wallpaper": bool(credit),
            "attribution": credit,
            "samples": data[2],
            "url": f"/media/{slug}/{key}.jpg",
            "thumbnail": f"/media/{slug}/{key}/thumb.jpg",
        }
    )
    return key


def initialize_suggested_colors(theme):
    first = theme["suggestions"][0]
    if "light" not in theme and "dark" not in theme:
        theme["palette_version"] = theme["source_analysis"]["version"]
    for mode in ("light", "dark"):
        theme.setdefault(mode, first[mode].copy())


def record_palette_application(theme, recipe_name):
    recipe = next((item for item in theme["suggestions"] if item["name"] == recipe_name), None)
    if (
        theme.get("source_analysis", {}).get("version") != SOURCE_VERSION
        or not recipe
        or any(theme[mode] != recipe[mode] for mode in APPEARANCES)
    ):
        abort(409, "These suggestions changed. Open Studio and apply a current suggestion before saving.")
    theme["palette_version"] = SOURCE_VERSION


def update(theme, values, hosts):
    if not isinstance(values, dict):
        abort(400, "Expected a theme object.")
    if "name" in values:
        theme["name"] = field(values["name"], 80, True)
    if "description" in values:
        theme["description"] = field(values["description"], DESCRIPTION_LIMIT)
    if "domain" in values:
        domain = field(values["domain"], 253).lower()
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if domain in hosts or (domain and not re.fullmatch(rf"{label}(?:\.{label})+", domain)):
            abort(400, "Use a separate hostname without a scheme, port or path.")
        theme["domain"] = domain
    if "art" in values:
        art = field(values["art"], 50)
        if art not in ART:
            abort(400, "Select a registered artwork.")
        theme["art"] = art
    if "library_accents" in values:
        accents = values["library_accents"]
        if (
            not isinstance(accents, list)
            or len(accents) > 2
            or any(not isinstance(role, str) or role not in LIBRARY_ACCENT_ROLES for role in accents)
            or len(set(accents)) != len(accents)
        ):
            abort(400, "Choose up to two distinct roles for Library accents.")
        if accents or "library_accents" in theme:
            theme["library_accents"] = accents
    for mode in ("light", "dark"):
        colors = values.get(mode, {})
        if not isinstance(colors, dict):
            abort(400, "Expected a color mapping.")
        for key, value in colors.items():
            if (
                key not in theme[mode]
                or not isinstance(value, str)
                or not re.fullmatch("#[0-9a-fA-F]{6}", value)
            ):
                abort(400, "Provide a six-digit hex color for a known role.")
            theme[mode][key] = value.lower()
    photos = values.get("photos", [])
    if not isinstance(photos, list):
        abort(400, "Expected a list of images.")
    for change in photos:
        if not isinstance(change, dict):
            abort(400, "Expected image settings.")
        photo = next((p for p in theme["photos"] if p["slug"] == change.get("slug")), None)
        if not photo:
            abort(400, "Unknown image.")
        photo["wallpaper"] = boolean(change.get("wallpaper", photo["wallpaper"]))
        photo["attribution"] = field(change.get("attribution", photo["attribution"]), 500)
        if photo["wallpaper"] and not photo["attribution"]:
            abort(400, "Add a credit or ownership statement for each wallpaper.")


def author_accounts(config):
    accounts = config["EVERGREEN_USERS"]
    if not isinstance(accounts, dict):
        raise TypeError("EVERGREEN_USERS must map usernames to credentials")
    users = {}
    for name, account in accounts.items():
        if isinstance(account, str):
            # Existing named accounts already had full catalog access.
            account = {"password": account, "role": "admin"}
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(account, dict)
            or set(account) != {"password", "role"}
            or not isinstance(account["password"], str)
            or not account["password"]
            or account["role"] not in ACCOUNT_ROLES
        ):
            raise ValueError("Each named account needs a password and a role of admin or author")
        users[name] = account
    if not users and config["EVERGREEN_PASSWORD"]:
        users[""] = {"password": config["EVERGREEN_PASSWORD"], "role": "admin"}
    return users


def publication_status(theme):
    if theme["published"]:
        return "published"
    return theme.get("publication_status", "draft")


def set_publication_status(theme, status):
    theme["published"] = status == "published"
    theme["publication_status"] = status


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        DATA_DIR=os.getenv("DATA_DIR", "data"),
        AUTHOR_HOST=os.getenv("AUTHOR_HOST", "localhost,127.0.0.1"),
        EVERGREEN_USERS=json.loads(os.getenv("EVERGREEN_USERS") or "{}"),
        EVERGREEN_PASSWORD=os.getenv("EVERGREEN_PASSWORD", ""),
        EVERGREEN_ACCESS=os.getenv("EVERGREEN_ACCESS", "locked"),
        EVERGREEN_PUBLICATION=os.getenv("EVERGREEN_PUBLICATION", "author-choice"),
        EVERGREEN_CREATION_ENABLED=os.getenv("EVERGREEN_CREATION_ENABLED", "1"),
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
        MAX_CONTENT_LENGTH=64 * 1024 * 1024,
        MAX_FORM_PARTS=64,
        EVERGREEN_API_HOST=os.getenv("EVERGREEN_API_HOST", ""),
        EVERGREEN_API_LIMIT_STORAGE=os.getenv("EVERGREEN_API_LIMIT_STORAGE", ""),
        EVERGREEN_API_CLIENT_LIMIT=os.getenv("EVERGREEN_API_CLIENT_LIMIT", "60/minute"),
        EVERGREEN_API_EXPENSIVE_LIMIT=os.getenv("EVERGREEN_API_EXPENSIVE_LIMIT", "12/minute"),
        EVERGREEN_API_INSTANCE_LIMIT=os.getenv("EVERGREEN_API_INSTANCE_LIMIT", "600/minute"),
    )
    app.config.update(config or {})
    hosts = {h.strip().lower() for h in app.config["AUTHOR_HOST"].split(",") if h.strip()}
    api_host = app.config["EVERGREEN_API_HOST"].strip().lower()
    if api_host and api_host not in hosts:
        raise ValueError("EVERGREEN_API_HOST must be one configured author hostname")
    configured_users = author_accounts(app.config)
    access_mode = app.config["EVERGREEN_ACCESS"]
    if access_mode not in ACCESS_MODES:
        raise ValueError("EVERGREEN_ACCESS must be locked or open")
    fallback_policy = app.config["EVERGREEN_PUBLICATION"]
    if fallback_policy not in PUBLICATION_POLICIES:
        raise ValueError("Invalid EVERGREEN_PUBLICATION policy")
    creation_setting = app.config["EVERGREEN_CREATION_ENABLED"]
    if type(creation_setting) is not bool and creation_setting not in ("0", "1"):
        raise ValueError("EVERGREEN_CREATION_ENABLED must be 0 or 1")
    fallback_creation = creation_setting in (True, "1")
    path = Path(app.config["DATA_DIR"])
    path.mkdir(parents=True, exist_ok=True)
    database = path / "evergreen.sqlite3"
    with closing(sqlite3.connect(database)) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS themes(slug TEXT PRIMARY KEY, domain TEXT UNIQUE, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS media(theme TEXT, photo TEXT, full BLOB, thumb BLOB,
                                         PRIMARY KEY(theme, photo));
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS accounts(
            username TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin', 'author')),
            enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1)),
            revision INTEGER NOT NULL DEFAULT 1
        );
        """)

    presets, assets = {}, {}
    for name, filename, credit in PRESETS:
        slug = slugify(name)
        item = new_theme(name, slug, True)
        item["description"] = PRESET_DESCRIPTIONS[slug]
        item["art"] = PRESET_ARTWORK.get(slug, DEFAULT_ART)
        item["library_accents"] = PRESET_LIBRARY_ACCENTS[slug]
        data = photo_data(Path(app.static_folder) / "photos" / filename)
        key = attach(item, "inspiration", data, credit)
        assets[slug, key] = data
        version = PRESET_GENERATIONS[slug]
        item["samples"], item["suggestions"], item["source_analysis"] = source_suggestions(
            [sample_populations(data[0])],
            version=version,
            regions=[regional_colors(data[0])] if version == SOURCE_VERSION else (),
        )
        initialize_suggested_colors(item)
        presets[slug] = item
    catalog = ThemeCatalog(presets, assets)

    def csrf_token():
        return session.setdefault("csrf", secrets.token_hex(32))

    def manual_appearance():
        saved = request.cookies.get("evergreen_appearance")
        return saved if saved in APPEARANCES else None

    def system_appearance():
        hint = request.args.get("_scheme")
        if hint is None and request.headers.get("X-Evergreen-View") == "files":
            hint = request.headers.get("X-Evergreen-System-Appearance")
        return hint if hint in APPEARANCES else None

    def saved_appearance():
        return manual_appearance() or system_appearance() or "light"

    def page_appearance_parameter():
        if request.endpoint in ("show_public", "downloads", "theme_downloads", "design", "theme_design"):
            return "mode"
        if request.endpoint == "index":
            return "appearance" if g.author_host else "mode"
        if request.endpoint in ("login", "admin", "editor", "create_theme"):
            return "appearance"
        return None

    def explicit_page_appearance():
        parameter = page_appearance_parameter()
        value = request.args.get(parameter) if parameter else None
        return value if value in APPEARANCES else None

    def preview_mode():
        requested = request.args.get("mode")
        return requested if requested in APPEARANCES else saved_appearance()

    def load_settings():
        settings = dict(g.db.execute("SELECT key, value FROM settings"))
        g.publication_policy = settings.get("publication_policy", fallback_policy)
        g.creation_enabled = settings.get("creation_enabled", str(int(fallback_creation))) == "1"
        g.can_create = g.can_author and (g.creation_enabled or g.is_admin)

    def managed_account(username):
        row = g.db.execute(
            "SELECT password_hash, role, enabled, revision FROM accounts WHERE username=?", (username,)
        ).fetchone()
        if row:
            return dict(zip(("password_hash", "role", "enabled", "revision"), row, strict=True))
        return None

    def load_actor():
        username = session.get("user") if g.author_host else None
        account = None
        if username in configured_users and session.get("account_revision") is None:
            account = configured_users[username]
        elif username is not None and username not in configured_users:
            managed = managed_account(username)
            if managed and managed["enabled"] and session.get("account_revision") == managed["revision"]:
                account = managed
        g.signed_in = account is not None
        g.is_admin = g.signed_in and account["role"] == "admin"
        g.username = username if g.signed_in else None
        g.owner = None
        if g.signed_in:
            g.owner = f"user:{username}"
        elif g.author_host and access_mode == "open":
            guest = session.get("guest")
            if not guest:
                guest = session["guest"] = secrets.token_urlsafe(24)
            g.owner = f"guest:{guest}"
        g.can_author = g.owner is not None

    def begin_write():
        g.db.execute("BEGIN IMMEDIATE")
        previous_owner = g.owner
        load_actor()
        if previous_owner != g.owner:
            abort(403, "Your session changed. Sign in again.")
        load_settings()

    def begin_admin_write():
        if not g.is_admin:
            abort(403)
        begin_write()
        if not g.is_admin:
            abort(403)

    def account_rows():
        accounts = [
            {
                "username": username,
                "role": account["role"],
                "enabled": True,
                "source": "configuration",
                "is_current": username == g.username,
                "actions": [],
            }
            for username, account in configured_users.items()
        ]
        managed = [
            (username, role, enabled)
            for username, role, enabled in g.db.execute("SELECT username, role, enabled FROM accounts")
            if username not in configured_users
        ]
        admin_count = sum(account["role"] == "admin" for account in accounts)
        admin_count += sum(role == "admin" and enabled for _, role, enabled in managed)
        for username, role, enabled in managed:
            last_admin = role == "admin" and enabled and admin_count == 1
            actions = ["reset-password"] if last_admin else [
                "role", "disable" if enabled else "enable", "reset-password"
            ]
            accounts.append({
                "username": username,
                "role": role,
                "enabled": bool(enabled),
                "source": "managed",
                "is_current": username == g.username,
                "is_last_admin": bool(last_admin),
                "actions": actions,
            })
        return sorted(accounts, key=lambda account: account["username"].casefold())

    def other_admin_exists(username):
        if any(account["role"] == "admin" for account in configured_users.values()):
            return True
        rows = g.db.execute(
            "SELECT username FROM accounts WHERE username!=? AND role='admin' AND enabled=1",
            (username,),
        )
        return any(name not in configured_users for (name,) in rows)

    def form_role():
        role = request.form.get("role")
        if role not in ACCOUNT_ROLES:
            abort(400, "Choose an author or administrator role.")
        return role

    def form_password_hash():
        password = request.form.get("password", "")
        if not 1 <= len(password) <= 256:
            abort(400, "Enter a password of up to 256 characters.")
        return generate_password_hash(password)

    def is_public(theme):
        return effectively_public(theme, g.publication_policy)

    def can_edit(theme):
        return g.can_author and not theme["preset"] and (
            g.is_admin or theme.get("owner") == g.owner
        )

    def publication_actions(theme):
        if not can_edit(theme):
            return []
        status = publication_status(theme)
        if status == "published":
            return ["unpublish"]
        policy = g.publication_policy
        if policy == "private-only":
            return ["withdraw"] if status == "pending" else []
        if policy == "admin-approval":
            if status == "draft":
                return ["request"]
            return ["approve", "reject", "withdraw"] if g.is_admin else ["withdraw"]
        return ["publish", "withdraw"] if status == "pending" else ["publish"]

    def author_theme(theme):
        stored = publication_status(theme)
        return {
            **{key: value for key, value in theme.items() if key != "owner"},
            "published": is_public(theme),
            "publication_status": "draft" if g.publication_policy == "private-only" else stored,
            "stored_publication_status": stored,
            "publication_actions": publication_actions(theme),
            "can_edit": can_edit(theme),
        }

    def apply_publication(theme, action):
        status_by_action = {
            "request": "pending",
            "publish": "published",
            "approve": "published",
            "reject": "draft",
            "withdraw": "draft",
            "unpublish": "draft",
        }
        if not isinstance(action, str) or action not in status_by_action:
            abort(400, "Choose a publication action.")
        if action not in publication_actions(theme):
            abort(403, "This publication action is unavailable.")
        set_publication_status(theme, status_by_action[action])

    def queue_public_revision(theme):
        if g.publication_policy == "admin-approval" and not g.is_admin and theme["published"]:
            set_publication_status(theme, "pending")

    @app.before_request
    def scope():
        if request.endpoint == "static":
            return
        host = urlsplit("//" + request.host).hostname
        if is_api_request():
            if not api_host or host != api_host:
                abort(404)
            check_public_api_limits()
            g.db = sqlite3.connect(database, timeout=10)
            g.db.execute("BEGIN")
            setting = g.db.execute("SELECT value FROM settings WHERE key='publication_policy'").fetchone()
            g.publication_policy = setting[0] if setting else fallback_policy
            return
        g.db = sqlite3.connect(database, timeout=10)
        g.author_host = host in hosts
        if request.method in ("GET", "HEAD"):
            g.db.execute("BEGIN")
        load_actor()
        load_settings()
        g.public_slug = None
        if not g.author_host:
            public_endpoints = (
                "index", "downloads", "theme_downloads", "design", "theme_design", "media", "export"
            )
            row = g.db.execute("SELECT slug, body FROM themes WHERE domain=?", (host,)).fetchone()
            if (
                not row
                or not is_public(json.loads(row[1]))
                or request.endpoint not in public_endpoints
            ):
                abort(404)
            g.public_slug = row[0]
            if request.view_args.get("slug", row[0]) != row[0]:
                abort(404)
        if request.method in ("POST", "PATCH"):
            if request.endpoint != "login" and not g.can_author:
                abort(403)
            token = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
            if not token or not compare_digest(token.encode(), session.get("csrf", "").encode()):
                abort(403, "Refresh the page and try again.")

    @app.teardown_appcontext
    def close_db(error):
        if "db" in g:
            g.db.close()

    @app.after_request
    def headers(response):
        requested = explicit_page_appearance()
        if (
            response.status_code == 200
            and response.mimetype == "text/html"
            and request.method == "GET"
            and requested
            and request.args.get("remember_appearance") == "1"
            and request.headers.get("Sec-Fetch-Site") not in ("cross-site", "same-site")
        ):
            if request.headers.get("X-Evergreen-Appearance") == "store":
                response = make_response("", 204)
            else:
                arguments = request.args.to_dict(flat=False)
                arguments.pop("remember_appearance", None)
                arguments.pop("_scheme", None)
                for argument in request.view_args:
                    arguments.pop(argument, None)
                path = url_for(request.endpoint, **request.view_args)
                query = urlencode(arguments, doseq=True)
                response = redirect(f"{path}?{query}", code=303)
            if requested != manual_appearance():
                response.set_cookie(
                    "evergreen_appearance",
                    requested,
                    max_age=365 * 24 * 60 * 60,
                    secure=app.config["SESSION_COOKIE_SECURE"],
                    httponly=True,
                    samesite="Lax",
                )
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "private, no-store"
        if request.endpoint in ("downloads", "theme_downloads", "design", "theme_design"):
            response.vary.add("X-Evergreen-View")
            response.vary.add("X-Evergreen-System-Appearance")
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.context_processor
    def context():
        if is_api_request():
            return {}
        named_users = any(configured_users) or g.db.execute(
            "SELECT 1 FROM accounts WHERE enabled=1 LIMIT 1"
        ).fetchone() is not None
        return {
            "can_author": g.can_author,
            "author_host": g.author_host,
            "signed_in": g.signed_in,
            "allow_sign_in": bool(configured_users) or named_users,
            "is_admin": g.is_admin,
            "access_mode": access_mode,
            "publication_policy": g.publication_policy,
            "creation_enabled": g.creation_enabled,
            "can_create": g.can_create,
            "named_users": named_users,
            "password_only_available": "" in configured_users,
            "csrf_token": csrf_token,
            "default_theme": presets["evergreen"],
            "presets": list(presets.values()),
            "art_registry": ART,
            "formats": FORMATS,
            "site_appearance": requested_entry_appearance() or saved_appearance(),
            "follows_system_appearance": (
                request.method == "GET" and page_appearance_parameter() is not None
                and explicit_page_appearance() is None and manual_appearance() is None
            ),
            "linked_mode": explicit_page_appearance() or manual_appearance(),
        }

    def get_theme(slug, *, edit=False):
        theme = catalog.record(g.db, slug)
        if theme is None:
            abort(404)
        if theme["preset"]:
            return theme
        if not can_edit(theme) and (edit or not is_public(theme)):
            abort(404)
        return theme

    def wants_json():
        return request.is_json or request.accept_mimetypes.best == "application/json"

    @app.errorhandler(HTTPException)
    def error(exc):
        if is_api_request():
            return problem_response(exc)
        if wants_json():
            return {"error": exc.description}, exc.code
        if (
            request.endpoint == "upload" and not request.view_args
            and g.can_create and exc.code in (400, 413)
        ):
            if exc.code == 413:
                return create_page(status=413, error="The selected files exceed the upload limit.")
            return create_page(
                status=400,
                error=exc.description,
                name=request.form.get("name", "")[:80],
                description=request.form.get("description", "")[:DESCRIPTION_LIMIT],
            )
        return exc

    def requested_entry_appearance():
        if (
            request.method != "GET"
            or request.endpoint not in ("index", "login", "admin", "editor", "create_theme")
            or not g.author_host
        ):
            return None
        requested = request.args.get("appearance")
        return requested if requested in APPEARANCES else None

    def entry_page(template, status=200, *, appearance=None, **values):
        return make_response(
            render_template(
                template,
                appearance=appearance or requested_entry_appearance() or saved_appearance(),
                entry_art_template=ART[DEFAULT_ART]["template"],
                **values,
            ),
            status,
        )

    def create_appearance():
        appearance = request.args.get("appearance")
        return appearance if appearance in APPEARANCES else None

    def create_page(status=200, **values):
        appearance = create_appearance()
        return entry_page(
            "create.html",
            status=status,
            appearance=appearance,
            create_appearance=appearance,
            appearance_links={
                mode: url_for("create_theme", appearance=mode, remember_appearance=1)
                for mode in APPEARANCES
            },
            **values,
        )

    @app.get("/create")
    def create_theme():
        if not g.creation_enabled and not g.is_admin:
            return create_page(status=403)
        if not g.can_author:
            return redirect(url_for("login", appearance=explicit_page_appearance(), **{"continue": "create"}))
        return create_page()

    @app.route("/login", methods=["GET", "POST"])
    def login():
        continuation = {"continue": "create"} if request.args.get("continue") == "create" else {}
        appearance = explicit_page_appearance()
        page = {
            "appearance": appearance,
            "login_target": url_for("login", appearance=appearance, **continuation),
            "appearance_links": {
                mode: url_for("login", appearance=mode, remember_appearance=1, **continuation)
                for mode in APPEARANCES
            },
        }
        if request.method == "GET":
            return entry_page("login.html", **page)
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        configured = configured_users.get(username)
        managed = None if configured else managed_account(username)
        if configured:
            valid = compare_digest(configured["password"].encode(), password.encode())
        else:
            valid = managed and managed["enabled"] and len(password) <= 256 and check_password_hash(
                managed["password_hash"], password
            )
        if not valid:
            return entry_page("login.html", status=401, error="Invalid credentials.", **page)
        guest = session.get("guest")
        session.clear()
        if guest and access_mode == "open":
            session["guest"] = guest
        session["user"] = username
        if managed:
            session["account_revision"] = managed["revision"]
        if continuation:
            return redirect(url_for("create_theme", appearance=appearance))
        return redirect("/")

    @app.post("/logout")
    def logout():
        guest = session.get("guest")
        session.clear()
        if guest and access_mode == "open":
            session["guest"] = guest
        return redirect("/")

    def library_records():
        return catalog.records(g.db)

    @app.get("/")
    def index():
        if g.public_slug:
            return show_public(g.public_slug)
        themes = [
            {
                **(author_theme(theme) if can_edit(theme) else presentation_theme(theme)),
                "library_accents": theme.get("library_accents", ()),
            }
            for theme in library_records()
            if can_edit(theme) or is_public(theme)
        ]
        filters = {}
        for key in ("name", "q"):
            term = request.args.get(key, "").strip()[:80]
            if term:
                filters[key] = term
        for key, choices in (("color", COLOR_FAMILIES), ("warmth", WARMTHS)):
            requested = set(request.args.getlist(key))
            selected = [value for value in choices if value in requested]
            if selected:
                filters[key] = selected
        appearance = requested_entry_appearance() or saved_appearance()
        cards = list(matching_cards([*presets.values(), *themes], appearance, filters))
        appearance_links = {
            mode: url_for("index", appearance=mode, **filters, remember_appearance=1,
                          _anchor="library" if filters else None)
            for mode in APPEARANCES
        }
        return entry_page(
            "index.html",
            cards=cards,
            filters=filters,
            color_families=COLOR_FAMILIES,
            warmths=WARMTHS,
            appearance_links=appearance_links,
        )

    def presentation_theme(theme):
        # Templates can expose every value passed here, including to signed-in authors.
        public = {
            key: theme[key]
            for key in (
                "name",
                "slug",
                "light",
                "dark",
                "preset",
            )
        }
        public.update(
            description=theme.get("description") or "",
            art=selected_art(theme),
            published=is_public(theme),
            can_edit=can_edit(theme),
        )
        public["photos"] = [
            {key: p[key] for key in ("slug", "url", "thumbnail", "attribution", "wallpaper")}
            for p in approved_wallpapers(theme)
        ]
        return public

    @app.get("/admin")
    def admin():
        if not g.is_admin:
            abort(403)
        return render_template(
            "admin.html", themes=[author_theme(theme) for theme in library_records()],
            accounts=account_rows(),
        )

    @app.post("/admin/settings")
    def admin_settings():
        if not g.is_admin:
            abort(403)
        policy = request.form.get("publication_policy")
        creation = request.form.get("creation_enabled", "0")
        if policy not in PUBLICATION_POLICIES or creation not in ("0", "1", "false", "true", "on"):
            abort(400, "Choose a publication and creation policy.")
        enabled = "1" if creation in ("1", "true", "on") else "0"
        with g.db:
            begin_admin_write()
            g.db.executemany(
                "INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (("publication_policy", policy), ("creation_enabled", enabled)),
            )
        flash("Instance settings saved.")
        return redirect(url_for("admin"), code=303)

    @app.post("/admin/themes/<slug>/publication")
    def admin_publication(slug):
        if not g.is_admin:
            abort(403)
        action = request.form.get("publication_action")
        if action not in ("approve", "reject", "unpublish"):
            abort(400, "Choose a moderation action.")
        with g.db:
            begin_admin_write()
            theme = get_theme(slug, edit=True)
            apply_publication(theme, action)
            g.db.execute("UPDATE themes SET body=? WHERE slug=?", (json.dumps(theme), slug))
        flash({"approve": "Theme approved.", "reject": "Theme returned to draft.", "unpublish": "Theme unpublished."}[action])
        return redirect(url_for("admin"), code=303)

    @app.post("/admin/accounts")
    def admin_add_account():
        if not g.is_admin:
            abort(403)
        username = request.form.get("username", "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", username):
            abort(400, "Enter a username using letters, numbers, dots, hyphens or underscores.")
        role = form_role()
        password_hash = form_password_hash()
        with g.db:
            begin_admin_write()
            if any(name.casefold() == username.casefold() for name in configured_users) or g.db.execute(
                "SELECT 1 FROM accounts WHERE username=? COLLATE NOCASE", (username,)
            ).fetchone():
                abort(409, "That username is already in use.")
            g.db.execute(
                "INSERT INTO accounts(username, password_hash, role) VALUES(?,?,?)",
                (username, password_hash, role),
            )
        flash("Account created.")
        return redirect(url_for("admin"), code=303)

    @app.post("/admin/accounts/<username>")
    def admin_update_account(username):
        if not g.is_admin:
            abort(403)
        if username in configured_users:
            abort(403, "Change configured accounts in the instance configuration.")
        action = request.form.get("account_action")
        if action not in ("role", "disable", "enable", "reset-password"):
            abort(400, "Choose an account action.")
        with g.db:
            begin_admin_write()
            account = managed_account(username)
            if not account:
                abort(404)
            role, enabled = account["role"], account["enabled"]
            password_hash = account["password_hash"]
            if action == "role":
                role = form_role()
            elif action == "reset-password":
                password_hash = form_password_hash()
            else:
                enabled = int(action == "enable")
            if (
                account["role"] == "admin"
                and account["enabled"]
                and (role != "admin" or not enabled)
                and not other_admin_exists(username)
            ):
                abort(409, "Keep at least one enabled administrator.")
            changed = (role, enabled, password_hash) != (
                account["role"], account["enabled"], account["password_hash"]
            )
            if changed:
                g.db.execute(
                    "UPDATE accounts SET role=?, enabled=?, password_hash=?, revision=revision+1 WHERE username=?",
                    (role, enabled, password_hash, username),
                )
        session_ended = changed and username == g.username
        if session_ended:
            session.pop("user", None)
            session.pop("account_revision", None)
        flash("Account updated. Sign in again." if session_ended else "Account updated.")
        destination = "index" if session_ended else "admin"
        return redirect(url_for(destination), code=303)

    @app.get("/preview/<slug>")
    def show_public(slug):
        theme = presentation_theme(get_theme(slug))
        return render_template(
            "public.html",
            theme=theme,
            can_edit_theme=theme["can_edit"],
            preview_roles=PREVIEW_ROLES,
            art_template=ART[theme["art"]]["template"],
            initial_mode=preview_mode(),
            chrome={mode: theme_chrome(theme[mode]) for mode in ("light", "dark")},
        )

    def downloads_page(slug):
        theme = presentation_theme(get_theme(slug))
        mode = request.args.get("mode", saved_appearance())
        if mode not in APPEARANCES:
            abort(404)
        selected_format = request.args.get("format", "vscode")
        file_key = request.args.get("file")
        if selected_format == "wallpapers":
            files = wallpaper_explorer(theme, mode, file_key)
        elif selected_format in FORMATS:
            files = export_explorer(theme, selected_format, mode, file_key)
        else:
            abort(404)
        return render_template(
            "_download_files.html" if wants_files_section() else "downloads.html",
            appearance=mode,
            chrome=theme_chrome(theme[mode]),
            theme=theme,
            mode=mode,
            art_template=ART[theme["art"]]["template"],
            application_formats=APPLICATION_FORMATS,
            preview_open="format" in request.args or file_key is not None,
            selected_format=selected_format,
            files=files,
        )

    def wants_files_section():
        return request.headers.get("X-Evergreen-View") == "files"

    @app.get("/downloads")
    def downloads():
        return downloads_page(g.public_slug or "evergreen")

    @app.get("/themes/<slug>/downloads")
    def theme_downloads(slug):
        return downloads_page(slug)

    def design_page(slug):
        record = get_theme(slug)
        theme = presentation_theme(record)
        mode = request.args.get("mode", saved_appearance())
        if mode not in APPEARANCES:
            abort(404)
        design = design_palette(record, mode)
        selection = request.args.get("format", "css")
        kind = f"design-{selection}"
        selected_format = selection if kind in DESIGN_FORMATS else None
        key = request.args.get("file")
        files = export_explorer(theme, kind, mode, key, design) if selected_format else None
        if key is not None and files is None:
            abort(404)
        return render_template(
            "_design_files.html" if wants_files_section() else "design.html",
            appearance=mode,
            chrome=theme_chrome(theme[mode]),
            theme=theme,
            mode=mode,
            art_template=ART[theme["art"]]["template"],
            design=design,
            source_derived=uses_source_roles(record),
            contrast_example=text_pair_example(design["roles"]),
            chart_groups=CHART_GROUPS,
            selected_format=selected_format,
            files=files,
        )

    @app.get("/design")
    def design():
        return design_page(g.public_slug or "evergreen")

    @app.get("/themes/<slug>/design")
    def theme_design(slug):
        return design_page(slug)

    @app.get("/themes/<slug>")
    def editor(slug):
        if not g.can_author:
            return redirect("/login")
        if slug in presets:
            return redirect(url_for("show_public", slug=slug, mode=preview_mode()))
        active = get_theme(slug, edit=True)
        analysis = studio_analysis(active)
        theme = author_theme({**active, **analysis}) if analysis else author_theme(active)
        if analysis is None:
            theme["source_refresh"] = "unavailable"
        theme["art"] = selected_art(theme)
        return render_template(
            "editor.html",
            theme=theme,
            art_template=ART[theme["art"]]["template"],
            initial_mode=preview_mode(),
            library_accent_roles=LIBRARY_ACCENT_ROLES,
        )

    def inspiration_photos(theme):
        return [photo for photo in theme["photos"] if photo["role"] == "inspiration"]

    def analyze_inspiration(theme, *, reuse_populations=False):
        groups = []
        populations = {}
        regions = []
        for photo in inspiration_photos(theme):
            key = photo["slug"]
            counts = photo.get("sample_populations") if reuse_populations else None
            regional = photo.get("regional_samples") if reuse_populations else None
            if not counts or regional is None:
                data = catalog.media(g.db, theme["slug"], key)
                if data is not None:
                    try:
                        counts = sample_populations(data)
                        regional = regional_colors(data)
                    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                        counts = None
                        regional = None
            if counts:
                populations[key] = (counts, regional)
                groups.append(counts)
                regions.append(regional or {})
            elif photo.get("samples"):
                # Preserve relative rank when the normalized image cannot be read.
                groups.append([[value, 1 / rank] for rank, value in enumerate(photo["samples"], 1)])
            else:
                abort(422, "An inspiration image has no stored colors to analyze.")

        if not groups:
            abort(400, "Add an inspiration image before reanalyzing.")
        method = "normalized" if len(populations) == len(groups) else "mixed" if populations else "ranked"
        swatches, suggestions, analysis = source_suggestions(groups, method, regions=regions)
        return populations, {"samples": swatches, "suggestions": suggestions, "source_analysis": analysis}

    def inspiration_key(theme):
        # These source rows are append-only. The signature excludes editable theme fields
        # and wallpaper-only images, so ordinary edits cannot restart legacy analysis.
        return tuple((photo["slug"], tuple(photo.get("samples", ()))) for photo in inspiration_photos(theme))

    @lru_cache(maxsize=24)
    def legacy_studio_analysis(slug, key):
        theme = get_theme(slug, edit=True)
        if inspiration_key(theme) != key:
            abort(409, "The inspiration images changed. Reopen Studio and try again.")
        try:
            return analyze_inspiration(theme)[1]
        except HTTPException as exc:
            if exc.code not in (400, 422):
                raise
            return None

    def studio_analysis(theme):
        if theme.get("source_analysis", {}).get("version") == SOURCE_VERSION:
            return {}
        return legacy_studio_analysis(theme["slug"], inspiration_key(theme))

    def save_analysis(theme, populations, values):
        for photo in inspiration_photos(theme):
            if photo["slug"] in populations:
                counts, regional = populations[photo["slug"]]
                photo["sample_populations"] = counts
                if regional is not None:
                    photo["regional_samples"] = regional
            else:
                photo.pop("sample_populations", None)
                photo.pop("regional_samples", None)
        theme.update(values)

    @app.post("/themes/<slug>/suggestions")
    def rebuild_suggestions(slug):
        if slug in presets:
            abort(403)
        theme = get_theme(slug, edit=True)
        original_photos = [photo["slug"] for photo in inspiration_photos(theme)]
        populations, values = analyze_inspiration(theme)
        with g.db:
            begin_write()
            theme = get_theme(slug, edit=True)
            if original_photos != [photo["slug"] for photo in inspiration_photos(theme)]:
                abort(409, "The inspiration images changed. Reopen Studio and try again.")
            save_analysis(theme, populations, values)
            g.db.execute("UPDATE themes SET body=? WHERE slug=?", (json.dumps(theme), slug))
        if wants_json():
            if request.headers.get("X-Evergreen-View") == "studio-suggestions":
                values["options_html"] = render_template("_studio_suggestions.html", theme=author_theme(theme))
            return values
        flash("Palette suggestions updated. Your saved colors are unchanged.")
        mode = request.args.get("mode")
        return redirect(url_for(
            "editor", slug=slug, mode=mode if mode in APPEARANCES else None,
            appearance=create_appearance(), _anchor="palettes",
        ), code=303)

    @app.post("/themes")
    @app.post("/themes/<slug>/photos")
    def upload(slug=None):
        new_theme_upload = slug is None
        role = request.form.get("role", "inspiration")
        if role not in ("inspiration", "wallpaper") or (not slug and role != "inspiration"):
            abort(400, "Start with inspiration images.")
        files = [f for f in request.files.getlist("photos") if f.filename]
        if not 1 <= len(files) <= LIMIT:
            abort(400, f"Choose 1 to {LIMIT} images.")
        if slug in presets:
            abort(403)
        with g.db:
            begin_write()
            if slug:
                theme = get_theme(slug, edit=True)
            else:
                if not g.can_create:
                    abort(403, "New theme creation is unavailable.")
                name = field(request.form.get("name"), 80, True)
                used = set(presets) | {r[0] for r in g.db.execute("SELECT slug FROM themes")}
                slug = unique_slug(slugify(name), used)
                theme = new_theme(name, slug)
                theme["description"] = field(request.form.get("description", ""), DESCRIPTION_LIMIT)
                theme["owner"] = g.owner
                if g.publication_policy == "all-public":
                    set_publication_status(theme, "published")
            if len(theme["photos"]) + len(files) > LIMIT:
                abort(400, f"A theme can hold up to {LIMIT} images.")
            for position, file in enumerate(files, 1):
                try:
                    data = photo_data(file.stream)
                except HTTPException as exc:
                    abort(exc.code, f"Image {position}. {exc.description}")
                key = attach(theme, role, data)
                g.db.execute("INSERT INTO media VALUES(?,?,?,?)", (slug, key, *data[:2]))
            if role == "inspiration":
                populations, values = analyze_inspiration(theme, reuse_populations=True)
                save_analysis(theme, populations, values)
                initialize_suggested_colors(theme)
            queue_public_revision(theme)
            g.db.execute(
                """INSERT INTO themes(slug,body) VALUES(?,?)
                            ON CONFLICT(slug) DO UPDATE SET body=excluded.body""",
                (slug, json.dumps(theme)),
            )
        if wants_json():
            return author_theme(theme)
        return redirect(url_for("editor", slug=slug, appearance=create_appearance() if new_theme_upload else None))

    @app.patch("/themes/<slug>")
    def save(slug):
        if slug in presets:
            abort(403)
        values = request.get_json()
        applied = isinstance(values, dict) and "palette_recipe" in values
        if applied:
            candidate = get_theme(slug, edit=True)
            key = inspiration_key(candidate)
            analysis = studio_analysis(candidate)
        with g.db:
            begin_write()
            theme = get_theme(slug, edit=True)
            original = deepcopy(theme)
            update(theme, values, hosts)
            if applied:
                if inspiration_key(theme) != key:
                    abort(409, "The inspiration images changed. Reopen Studio and try again.")
                if analysis and theme.get("source_analysis", {}).get("version") != SOURCE_VERSION:
                    theme.update(analysis)
                record_palette_application(theme, values["palette_recipe"])
            if "publication_action" in values:
                apply_publication(theme, values["publication_action"])
            elif "published" in values:
                requested = boolean(values["published"])
                status = publication_status(theme)
                if requested and status == "draft":
                    action = "request" if g.publication_policy == "admin-approval" else "publish"
                    apply_publication(theme, action)
                if not requested and status != "draft":
                    apply_publication(theme, "unpublish" if status == "published" else "withdraw")
            if theme != original:
                queue_public_revision(theme)
            try:
                g.db.execute(
                    "UPDATE themes SET domain=?,body=? WHERE slug=?",
                    (theme["domain"] or None, json.dumps(theme), slug),
                )
            except sqlite3.IntegrityError:
                abort(409, "That domain belongs to another theme.")
        return author_theme(theme)

    @app.get("/media/<slug>/<photo>.jpg")
    @app.get("/media/<slug>/<photo>/thumb.jpg", defaults={"thumb": True})
    def media(slug, photo, thumb=False):
        theme = get_theme(slug)
        if not any(
            p["slug"] == photo and (p["wallpaper"] or can_edit(theme)) for p in theme["photos"]
        ):
            abort(404)
        body = catalog.media(g.db, slug, photo, thumb)
        if body is None:
            abort(404)
        return send_file(
            BytesIO(body),
            mimetype="image/jpeg",
            download_name=f"{photo}.jpg",
            as_attachment=request.args.get("download") == "1",
        )

    @app.get("/themes/<slug>/export/<kind>")
    def export(slug, kind):
        return download(get_theme(slug), kind, request.args.get("mode", "dark"))

    if api_host:
        check_public_api_limits = register_public_api(app, catalog, selected_art)

    return app
