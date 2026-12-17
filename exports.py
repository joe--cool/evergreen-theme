"""Trusted exporters. Each gets only validated colors and display metadata."""

from dataclasses import dataclass
from io import BytesIO
from json import dumps
from plistlib import dumps as dump_plist
from pprint import pformat
from zipfile import ZIP_DEFLATED, ZipFile

from flask import abort, current_app, send_file

from design_palette import design_palette, swatch

FORMATS = {
    "css": "css",
    "json": "json",
    "alacritty": "toml",
    "kitty": "conf",
    "iterm2": "itermcolors",
    "neovim": "lua",
    "wezterm": "toml",
    "windows-terminal": "json",
    "vscode": "zip",
}
ANSI = ("black", "red", "green", "yellow", "blue", "purple", "cyan", "white")
CHART_GROUPS = (
    ("Cedar", 80),
    ("Fir", 65),
    ("Hemlock", 54),
    ("Pine", 43),
    ("Spruce", 32),
    ("Yew", 22),
    ("Alder", 73),
    ("Ash", 58),
    ("Birch", 49),
    ("Maple", 37),
    ("Oak", 29),
    ("Willow", 16),
)
DESIGN_FORMATS = {
    "design-css": ("css", "text/css"),
    "design-json": ("json", "application/json"),
    "design-vega": ("vl.json", "application/json"),
    "design-plotly": ("py", "text/plain"),
}


def export_metadata(kind):
    if kind in DESIGN_FORMATS:
        return DESIGN_FORMATS[kind]
    return FORMATS[kind], "application/octet-stream"


def render_export(template, **values):
    return current_app.jinja_env.get_template(template).render(**values)


@dataclass(frozen=True)
class ExportFile:
    key: str
    path: str
    content: bytes


@dataclass(frozen=True)
class ExportArtifact:
    filename: str
    content_type: str
    files: tuple[ExportFile, ...]
    archived: bool = False

    def attachment(self):
        if not self.archived:
            return self.files[0].content
        data = BytesIO()
        with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
            for file in self.files:
                archive.writestr(file.path, file.content)
        return data.getvalue()


def download(theme, kind, mode, *, conditional=True):
    artifact = render_artifact(theme, kind, mode)
    return send_file(
        BytesIO(artifact.attachment()),
        as_attachment=True,
        mimetype=artifact.content_type,
        download_name=artifact.filename,
        conditional=conditional,
    )


def render_artifact(theme, kind, mode, design=None):
    """Render only the chosen export; previews and attachments share these files."""
    if mode not in ("light", "dark"):
        abort(404)
    if kind in DESIGN_FORMATS:
        _, content_type = DESIGN_FORMATS[kind]
        filename = design_export_filename(theme["slug"], kind, mode)
        content = design_export_text(design if design is not None else design_palette(theme, mode), kind)
        return ExportArtifact(filename, content_type, (ExportFile(filename, filename, content.encode()),))
    if kind not in FORMATS:
        abort(404)
    slug = theme["slug"]
    label = f"{theme['name']} {mode.title()}"
    colors = theme[mode]
    black, white = ("muted", "foreground") if mode == "dark" else ("foreground", "muted")
    normal = {**colors, "black": colors[black], "white": colors[white]}
    bright = {**normal, "blue": colors["accent"]}
    args = {
        "c": colors,
        "label": label,
        "mode": mode,
        "slug": slug,
        "ansi": ANSI,
        "normal": normal,
        "bright": bright,
    }
    if kind == "iterm2":
        body = iterm2_palette(colors, normal, bright)
    else:
        if kind == "wezterm":
            # UTF-8 TOML strings cannot represent non-BMP characters with JSON surrogate pairs.
            args["toml_label"] = dumps(label, ensure_ascii=False).replace("\x7f", r"\u007f")
        body = render_export(f"exports/{kind}.j2", **args).encode()
    filename = f"{slug}-{mode}-{kind}.{FORMATS[kind]}"
    if kind == "vscode":
        folder = f"evergreen-{slug}-{mode}"
        manifest = render_export(
            "exports/package.j2", folder=folder, label=label, mode=mode
        ).encode()
        return ExportArtifact(
            filename,
            "application/octet-stream",
            (
                ExportFile("package.json", f"{folder}/package.json", manifest),
                ExportFile("theme.json", f"{folder}/theme.json", body),
            ),
            archived=True,
        )
    return ExportArtifact(filename, "application/octet-stream", (ExportFile(filename, filename, body),))


def design_export_text(palette, kind):
    if kind == "design-json":
        return dumps(palette, ensure_ascii=False, indent=2) + "\n"
    if kind == "design-vega":
        return dumps(vega_spec(palette), ensure_ascii=False, indent=2) + "\n"
    if kind == "design-css":
        return render_export("exports/design-css.j2", design=palette)
    if kind == "design-plotly":
        return render_export(
            "exports/design-plotly.j2",
            example=pformat(chart_example(palette), sort_dicts=False),
        )
    abort(404)


def design_export_filename(slug, kind, mode):
    extension, _ = DESIGN_FORMATS[kind]
    return f"{slug}-{mode}-{kind}.{extension}"


def chart_example(palette):
    charts = palette["charts"]
    canvas = palette["roles"]["background"]
    categories = [{"label": label, "value": value} for label, value in CHART_GROUPS]
    return {
        "name": f"{palette['theme']['name']} · {palette['mode'].title()}",
        "background": canvas,
        "foreground": swatch(0, canvas)["ink"],
        "palettes": {
            family: [item["color"] for item in items]
            for family, items in charts.items()
        },
        "categories": categories[:6],
        "categories_extended": categories,
        "sequential": [1, 2, 3, 4, 5],
        "diverging": [-3, -2, -1, 0, 1, 2, 3],
    }


def vega_spec(palette):
    example = chart_example(palette)
    canvas, ink = example["background"], example["foreground"]
    categories = [item["label"] for item in example["categories"]]
    categorical = {
        "title": "Categorical · counts",
        "width": 240,
        "height": 115,
        "data": {"values": example["categories"]},
        "mark": {"type": "bar", "stroke": ink, "strokeWidth": 0.6},
        "encoding": {
            "x": {"field": "label", "type": "nominal", "title": "Group"},
            "y": {"field": "value", "type": "quantitative", "title": "Count"},
            "color": {
                "field": "label",
                "type": "nominal",
                "legend": None,
                "scale": {
                    "domain": categories,
                    "range": example["palettes"]["categorical"],
                },
            },
        },
    }
    extended_categories = [item["label"] for item in example["categories_extended"]]
    extended = {
        "title": "Extended categorical · 12 groups",
        "width": 240,
        "height": 245,
        "data": {"values": example["categories_extended"]},
        "mark": categorical["mark"],
        "encoding": {
            "x": categorical["encoding"]["y"],
            "y": {
                "field": "label",
                "type": "nominal",
                "title": "Group",
                "sort": extended_categories,
            },
            "color": {
                "field": "label",
                "type": "nominal",
                "legend": None,
                "scale": {
                    "domain": extended_categories,
                    "range": example["palettes"]["categorical_extended"],
                },
            },
        },
    }
    continuous = []
    for family, title in (
        ("sequential", "Sequential · level"),
        ("diverging", "Diverging · change"),
    ):
        values = example[family]
        colors = example["palettes"][family]
        continuous.append(
            {
                "title": title,
                "width": 240,
                "height": 30,
                "data": {"values": [{"value": value} for value in values]},
                "mark": {"type": "rect", "stroke": ink, "strokeWidth": 0.6},
                "encoding": {
                    "x": {
                        "field": "value",
                        "type": "ordinal",
                        "sort": values,
                        "title": None,
                    },
                    "color": {
                        "field": "value",
                        "type": "quantitative",
                        "legend": None,
                        "scale": {"domain": values, "range": colors, "clamp": True},
                    },
                },
            }
        )
    return {
        "$schema": "https://vega.github.io/schema/vega-lite/v6.json",
        "title": example["name"],
        "background": canvas,
        "config": {
            "title": {"color": ink},
            "axis": {
                "labelColor": ink,
                "titleColor": ink,
                "domainColor": ink,
                "tickColor": ink,
            },
            "view": {"stroke": None},
        },
        "vconcat": [categorical, *continuous, extended],
    }


def iterm2_palette(colors, normal, bright):
    entries = {
        "Background Color": colors["background"],
        "Foreground Color": colors["foreground"],
        "Bold Color": colors["foreground"],
        "Cursor Color": colors["accent"],
        "Cursor Text Color": colors["background"],
        "Selection Color": colors["accent"],
        "Selected Text Color": colors["background"],
        "Link Color": colors["blue"],
    }
    for offset, palette in ((0, normal), (8, bright)):
        entries.update(
            {
                f"Ansi {index} Color": palette[key]
                for index, key in enumerate(ANSI, offset)
            }
        )

    data = {}
    for name, color in entries.items():
        red, green, blue = bytes.fromhex(color[1:])
        data[name] = {
            "Color Space": "sRGB",
            "Red Component": red / 255,
            "Green Component": green / 255,
            "Blue Component": blue / 255,
            "Alpha Component": 1.0,
        }
    return dump_plist(data)
