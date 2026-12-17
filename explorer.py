"""Theme-scoped presentation of trusted export files and approved wallpapers."""

from dataclasses import dataclass

from coloraide import Color
from flask import abort, url_for

from design_palette import contrast, swatch
from exports import render_artifact

APPLICATION_FORMATS = (
    ("vscode", "VS Code"),
    ("neovim", "Neovim"),
    ("alacritty", "Alacritty"),
    ("kitty", "Kitty"),
    ("windows-terminal", "Windows Terminal"),
    ("iterm2", "iTerm2"),
    ("wezterm", "WezTerm"),
    ("css", "CSS"),
    ("json", "Palette JSON"),
)

LANGUAGES = {
    "css": "css",
    "itermcolors": "xml",
    "json": "json",
    "lua": "lua",
    "py": "python",
    "toml": "toml",
}


@dataclass(frozen=True)
class PreviewFile:
    key: str
    path: str
    text: str = ""
    language: str = "text"
    image: str | None = None
    credit: str | None = None

    @property
    def name(self):
        return self.path.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class FileExplorer:
    files: tuple[PreviewFile, ...]
    current: PreviewFile
    download: str
    filename: str
    colors: dict[str, str]

    @property
    def folder(self):
        return self.current.path.rpartition("/")[0]

    @property
    def use_file_query(self):
        return self.current.image is not None or len(self.files) > 1


def readable(color, background, minimum=4.5):
    if contrast(color, background) >= minimum:
        return color
    fallback = swatch(0, background)["ink"]
    for amount in (0.25, 0.5, 0.75):
        sample = Color(color).mix(fallback, amount, space="srgb").to_string(hex=True)
        if contrast(sample, background) >= minimum:
            return sample
    return fallback


def explorer_colors(roles):
    background, surface, accent = (roles[role] for role in ("background", "surface", "accent"))
    return {
        "background": background,
        "surface": surface,
        "ink": readable(roles["foreground"], background),
        "gutter": readable(roles["muted"], surface),
        "comment": readable(roles["muted"], background),
        "keyword": readable(roles["purple"], background),
        "string": readable(roles["green"], background),
        "type": readable(roles["cyan"], background),
        "number": readable(roles["orange"], background),
        "focus": readable(accent, background, 3),
        "selection": accent,
        "selection-ink": swatch(0, accent)["ink"],
    }


def choose_file(files, file_key):
    if file_key is None:
        return files[0]
    selected = next((item for item in files if item.key == file_key), None)
    if selected is None:
        abort(404)
    return selected


def export_explorer(theme, kind, mode, file_key, design=None):
    artifact = render_artifact(theme, kind, mode, design)
    files = tuple(
        PreviewFile(member.key, member.path, member.content.decode(),
                    LANGUAGES.get(member.path.rsplit(".", 1)[-1], "text"))
        for member in artifact.files
    )
    return FileExplorer(
        files, choose_file(files, file_key),
        url_for("export", slug=theme["slug"], kind=kind, mode=mode),
        artifact.filename, explorer_colors(theme[mode]),
    )


def wallpaper_explorer(theme, mode, file_key):
    files = tuple(
        PreviewFile(photo["slug"], f'{photo["slug"]}.jpg', image=photo["thumbnail"],
                    credit=photo["attribution"])
        for photo in theme["photos"]
    )
    if not files:
        abort(404)
    selected = choose_file(files, file_key)
    photo = next(item for item in theme["photos"] if item["slug"] == selected.key)
    return FileExplorer(
        files, selected, f'{photo["url"]}?download=1', selected.path,
        explorer_colors(theme[mode]),
    )
