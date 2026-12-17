"""Versioned, anonymous adapters for the Evergreen Theme public catalog."""

import json
import re
from base64 import urlsafe_b64decode, urlsafe_b64encode
from binascii import Error as BadEncoding
from copy import deepcopy
from hashlib import sha256
from http import HTTPStatus
from io import BytesIO
from math import ceil
from time import time

from flask import abort, g, jsonify, request, send_file, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_smorest import Api, Blueprint
from flask_swagger_ui import get_swaggerui_blueprint
from limits import parse
from limits.errors import StorageError
from marshmallow import RAISE, Schema, fields, validate
from werkzeug.exceptions import ServiceUnavailable, TooManyRequests

from catalog import approved_wallpapers, effectively_public, matches_theme_text
from design_palette import design_palette
from exports import DESIGN_FORMATS, FORMATS, download, export_metadata
from library import COLOR_FAMILIES, WARMTHS, palette_accents
from palette import PREVIEW_ROLES

API_PREFIX = "/api"
MODES = ("light", "dark")
EXPORTS = (*FORMATS, *DESIGN_FORMATS)
SCAN_SIZE = 400
SLUG_PATTERN = r"^[a-z0-9](?:[a-z0-9-]{0,127})$"
PROBLEM_TYPE = "application/problem+json"


def is_api_request():
    return request.path == API_PREFIX or request.path.startswith(f"{API_PREFIX}/")


def hexcolor():
    return fields.String(required=True, validate=validate.Regexp(r"^#[0-9A-Fa-f]{6}$"))


def slug_field():
    return fields.String(required=True, validate=validate.Regexp(SLUG_PATTERN))


class Problem(Schema):
    type = fields.String(required=True, metadata={"format": "uri"})
    title = fields.String(required=True)
    status = fields.Integer(required=True)
    detail = fields.String(required=True)
    code = fields.String(required=True)


class QueryEmpty(Schema):
    pass


class ModeQuery(Schema):
    mode = fields.String(load_default="dark", validate=validate.OneOf(MODES))


class ThemeQuery(ModeQuery):
    name = fields.String(load_default="", validate=validate.Length(max=80))
    q = fields.String(load_default="", validate=validate.Length(max=80))
    color = fields.List(fields.String(validate=validate.OneOf(COLOR_FAMILIES)), load_default=list)
    warmth = fields.List(fields.String(validate=validate.OneOf(WARMTHS)), load_default=list)
    limit = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))
    cursor = fields.String(load_default="", validate=validate.Length(max=200))


class ThemeLinks(Schema):
    self = fields.String(required=True)
    design = fields.String(required=True)
    exports = fields.String(required=True)


class ThemeSummary(Schema):
    slug = slug_field()
    name = fields.String(required=True)
    description = fields.String(required=True)
    artwork = fields.String(required=True)
    links = fields.Nested(ThemeLinks, required=True)


class ThemeList(Schema):
    items = fields.List(fields.Nested(ThemeSummary), required=True)
    next = fields.String(required=True, allow_none=True)


Palette = Schema.from_dict({role: hexcolor() for role in PREVIEW_ROLES}, name="Palette")
NeutralRoles = Schema.from_dict(
    {role: fields.Integer(required=True) for role in ("background", "surface", "muted", "foreground")},
    name="NeutralRoles",
)


class Appearances(Schema):
    light = fields.Nested(Palette, required=True)
    dark = fields.Nested(Palette, required=True)


class Wallpaper(Schema):
    key = fields.String(required=True)
    credit = fields.String(required=True)
    download = fields.String(required=True)


class ThemeDetail(ThemeSummary):
    palettes = fields.Nested(Appearances, required=True)
    wallpapers = fields.List(fields.Nested(Wallpaper), required=True)


class DesignTheme(Schema):
    slug = slug_field()
    name = fields.String(required=True)


class Swatch(Schema):
    step = fields.Integer(required=True)
    color = hexcolor()
    ink = hexcolor()
    ink_ratio = fields.Float(required=True)


class ChartSwatch(Swatch):
    canvas_ratio = fields.Float(required=True)
    canvas_passes = fields.Boolean(required=True)


class Pairing(Schema):
    label = fields.String(required=True)
    foreground_role = fields.String(required=True)
    background_role = fields.String(required=True)
    foreground = hexcolor()
    background = hexcolor()
    ratio = fields.Float(required=True)
    minimum = fields.Float(required=True)
    passes = fields.Boolean(required=True)


class Design(Schema):
    schema_version = fields.Integer(required=True)
    theme = fields.Nested(DesignTheme, required=True)
    mode = fields.String(required=True, validate=validate.OneOf(MODES))
    roles = fields.Nested(Palette, required=True)
    ramps = fields.Dict(values=fields.List(fields.Nested(Swatch)), required=True)
    neutral_roles = fields.Nested(NeutralRoles, required=True)
    contrast = fields.List(fields.Nested(Pairing), required=True)
    charts = fields.Dict(values=fields.List(fields.Nested(ChartSwatch)), required=True)


class Export(Schema):
    format = fields.String(required=True, validate=validate.OneOf(EXPORTS))
    extension = fields.String(required=True)
    media_type = fields.String(required=True)
    light = fields.String(required=True)
    dark = fields.String(required=True)


class ExportList(Schema):
    items = fields.List(fields.Nested(Export), required=True)


class PublicApi(Api):
    DEFAULT_ERROR_RESPONSE_NAME = None

    def _register_error_handlers(self):
        # The app handles route and framework errors together with hidden hosts.
        pass

    def _openapi_json(self):
        document = deepcopy(self.spec.to_dict())
        for operations in document["paths"].values():
            head = deepcopy(operations["get"])
            head["summary"] = "Check response headers without a body"
            for response in head["responses"].values():
                response.pop("content", None)
            operations["head"] = head
        return jsonify(document)


def problem_response(exc):
    status = exc.code
    codes = {
        400: ("invalid_request", "Provide supported query parameters and valid values."),
        404: ("not_found", "The requested resource is unavailable."),
        405: ("method_not_allowed", "Use one of the methods in the Allow header."),
        429: ("rate_limited", "Retry after the interval in the Retry-After header."),
        503: ("unavailable", "The public API is temporarily unavailable."),
    }
    code, detail = codes.get(status, ("request_failed", "The request could not be completed."))
    response = exc.get_response()
    response.set_data(json.dumps({
        "type": f"urn:evergreen-theme:problem:{code.replace('_', '-')}",
        "title": HTTPStatus(status).phrase,
        "status": status,
        "detail": detail,
        "code": code,
    }))
    response.mimetype = PROBLEM_TYPE
    return response


def enforce_query_budget():
    if len(request.query_string) > 2048:
        abort(400)
    if any(len(request.args.getlist(key)) > 1 for key in request.args if key not in ("color", "warmth")):
        abort(400)
    if len(request.args.getlist("color")) > len(COLOR_FAMILIES) or len(request.args.getlist("warmth")) > len(WARMTHS):
        abort(400)


def make_limiter(app):
    storage = app.config["EVERGREEN_API_LIMIT_STORAGE"]
    if storage == "memory://" and app.testing:
        options = {}
    elif storage.startswith(("redis://", "rediss://", "valkey://", "valkeys://")):
        options = {"socket_connect_timeout": 0.5, "socket_timeout": 0.5, "wrap_exceptions": True}
    else:
        raise ValueError("An enabled public API requires shared Redis or Valkey rate-limit storage")
    extension = Limiter(get_remote_address, app=app, storage_uri=storage, storage_options=options)
    backend = extension.limiter
    general = parse(app.config["EVERGREEN_API_INSTANCE_LIMIT"])
    client = parse(app.config["EVERGREEN_API_CLIENT_LIMIT"])
    expensive = parse(app.config["EVERGREEN_API_EXPENSIVE_LIMIT"])
    namespace = app.config["EVERGREEN_API_HOST"].strip().lower()

    def check():
        peer = get_remote_address()
        buckets = [(general, "instance", "all"), (client, "client", peer)]
        if re.fullmatch(r"/api/v1/themes/[^/]+/(?:design|exports/[^/]+|wallpapers/[^/]+)", request.path):
            buckets.append((expensive, "expensive", peer))
        try:
            for rate, bucket, identity in buckets:
                if not backend.hit(rate, namespace, bucket, identity):
                    reset, _ = backend.get_window_stats(rate, namespace, bucket, identity)
                    raise TooManyRequests(retry_after=max(1, ceil(reset - time())))
        except StorageError:
            raise ServiceUnavailable(retry_after=5) from None
        enforce_query_budget()

    return check


def slug_cursor(query):
    selected = {
        "mode": query["mode"],
        "name": query["name"].strip().casefold(),
        "color": sorted(set(query["color"])),
        "warmth": sorted(set(query["warmth"])),
    }
    term = query["q"].strip().casefold()
    if term:
        selected["q"] = term
    fingerprint = sha256(json.dumps(selected, sort_keys=True).encode()).hexdigest()[:16]
    cursor = query["cursor"]
    if not cursor:
        return "", fingerprint, selected
    if not re.fullmatch(r"[A-Za-z0-9_-]+", cursor):
        abort(400)
    try:
        value = urlsafe_b64decode(cursor.encode() + b"=" * (-len(cursor) % 4))
        version, _, tail = value.decode("ascii").partition(".")
    except (BadEncoding, UnicodeError):
        abort(400)
    slug, _, binding = tail.partition(".")
    if version != "1" or binding != fingerprint or not re.fullmatch(SLUG_PATTERN, slug):
        abort(400)
    return slug, fingerprint, selected


def wallpaper_key(slug, photo):
    return sha256(f"{slug}:{photo}".encode()).hexdigest()[:32]


def register_public_api(app, catalog, artwork):
    check_limits = make_limiter(app)
    app.config.update(
        API_TITLE="Evergreen Theme public API",
        API_VERSION="1.0.0",
        OPENAPI_VERSION="3.0.3",
        OPENAPI_URL_PREFIX=API_PREFIX,
        OPENAPI_JSON_PATH="openapi.json",
    )
    api = PublicApi(app)
    routes = Blueprint("public_catalog", __name__, url_prefix=f"{API_PREFIX}/v1",
                       description="Read published theme colors and attachments.")

    def documented(schema=QueryEmpty):
        def decorate(view):
            for status in (400, 404, 405, 429, 503):
                response_headers = {}
                if status in (429, 503):
                    response_headers["Retry-After"] = {"schema": {"type": "integer"}}
                if status == 405:
                    response_headers["Allow"] = {"schema": {"type": "string"}}
                view = routes.alt_response(status, schema=Problem, content_type=PROBLEM_TYPE,
                                           description=HTTPStatus(status).phrase, headers=response_headers)(view)
            return routes.arguments(schema, location="query", unknown=RAISE, error_status_code=400)(view)
        return decorate

    def resolve(slug):
        record = catalog.public_record(g.db, slug, g.publication_policy)
        if record is None:
            abort(404)
        return record

    def summary(theme):
        slug = theme["slug"]
        return {
            "slug": slug, "name": theme["name"], "description": theme.get("description") or "",
            "artwork": artwork(theme),
            "links": {key: url_for(f".{endpoint}", slug=slug) for key, endpoint in (
                ("self", "theme"), ("design", "design"), ("exports", "exports"),
            )},
        }

    @routes.get("/themes", provide_automatic_options=False)
    @documented(ThemeQuery)
    @routes.response(200, ThemeList)
    def themes(query):
        """List effectively published themes with optional Library filters."""
        after, fingerprint, selected = slug_cursor(query)
        items, last = [], after
        candidates = catalog.candidates(g.db, after, SCAN_SIZE + 1, g.publication_policy)
        for index, (slug, theme) in enumerate(candidates):
            if index == SCAN_SIZE or len(items) == query["limit"]:
                cursor = urlsafe_b64encode(f"1.{last}.{fingerprint}".encode()).decode().rstrip("=")
                combined = {**selected, "limit": query["limit"], "cursor": cursor}
                return {"items": items, "next": url_for(".themes", **combined)}
            last = slug
            if not effectively_public(theme, g.publication_policy) or not matches_theme_text(
                theme, selected["name"], selected.get("q", "")
            ):
                continue
            if selected["color"] or selected["warmth"]:
                accents, warmth = palette_accents(theme[selected["mode"]], theme.get("library_accents", ()))
                if selected["color"] and not set(selected["color"]).intersection(accents):
                    continue
                if selected["warmth"] and warmth not in selected["warmth"]:
                    continue
            items.append(summary(theme))
        return {"items": items, "next": None}

    @routes.get("/themes/<slug>", provide_automatic_options=False)
    @documented()
    @routes.response(200, ThemeDetail)
    def theme(_query, slug):
        """Read exact saved palettes for both appearances and approved wallpapers."""
        record = resolve(slug)
        wallpapers = []
        for photo in approved_wallpapers(record):
            key = wallpaper_key(slug, photo["slug"])
            wallpapers.append({"key": key, "credit": photo["attribution"],
                               "download": url_for(".wallpaper", slug=slug, key=key)})
        return {**summary(record), "palettes": {mode: record[mode] for mode in MODES}, "wallpapers": wallpapers}

    @routes.get("/themes/<slug>/design", provide_automatic_options=False)
    @documented(ModeQuery)
    @routes.response(200, Design)
    def design(query, slug):
        """Get generated Design ramps, contrast and chart palettes."""
        return design_palette(resolve(slug), query["mode"])

    @routes.get("/themes/<slug>/exports", provide_automatic_options=False)
    @documented()
    @routes.response(200, ExportList)
    def exports(_query, slug):
        """Discover supported exports and appearance-specific attachment links."""
        resolve(slug)
        items = []
        for kind in EXPORTS:
            extension, media_type = export_metadata(kind)
            links = {mode: url_for(".attachment", slug=slug, kind=kind, mode=mode) for mode in MODES}
            items.append({"format": kind, "extension": extension, "media_type": media_type, **links})
        return {"items": items}

    @routes.get("/themes/<slug>/exports/<kind>", provide_automatic_options=False)
    @documented(ModeQuery)
    @routes.doc(responses={"200": {
        "description": "Existing theme file attachment",
        "headers": {"Content-Disposition": {"schema": {"type": "string"}}},
        "content": {mime: {"schema": {"type": "string", "format": "binary"}}
                    for mime in ("application/octet-stream", "application/json", "text/css", "text/plain")},
    }})
    def attachment(query, slug, kind):
        """Download the selected existing application or Design attachment."""
        return download(resolve(slug), kind, query["mode"], conditional=False)

    @routes.get("/themes/<slug>/wallpapers/<key>", provide_automatic_options=False)
    @documented()
    @routes.response(200, {"type": "string", "format": "binary"}, content_type="image/jpeg",
                     headers={"Content-Disposition": {"schema": {"type": "string"}}})
    def wallpaper(_query, slug, key):
        """Download one currently approved wallpaper as a normalized JPEG."""
        record = resolve(slug)
        photo = next((entry for entry in approved_wallpapers(record)
                      if wallpaper_key(slug, entry["slug"]) == key), None)
        if photo is None:
            abort(404)
        body = catalog.media(g.db, slug, photo["slug"])
        if body is None:
            abort(404)
        return send_file(BytesIO(body), mimetype="image/jpeg", download_name=f"{photo['slug']}.jpg",
                         as_attachment=True, conditional=False)

    api.register_blueprint(routes)
    app.register_blueprint(get_swaggerui_blueprint(
        f"{API_PREFIX}/docs", f"{API_PREFIX}/openapi.json",
        config={"validatorUrl": None, "persistAuthorization": False, "supportedSubmitMethods": ["get", "head"]},
    ))
    return check_limits
