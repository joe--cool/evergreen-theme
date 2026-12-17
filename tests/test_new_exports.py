from json import loads as load_json
from plistlib import loads as load_plist
from tomllib import loads as load_toml

import pytest
from test_app import create

pytest_plugins = ("test_app",)


def terminal_colors(palette, mode):
    neutral = ("muted", "foreground") if mode == "dark" else ("foreground", "muted")
    roles = (neutral[0], "red", "green", "yellow", "blue", "purple", "cyan", neutral[1])
    normal = [palette[role] for role in roles]
    bright = [palette["accent"] if role == "blue" else palette[role] for role in roles]
    return normal, bright


def plist_color(value):
    assert value["Color Space"] == "sRGB"
    assert value["Alpha Component"] == 1.0
    return "#" + "".join(
        f"{round(255 * value[channel + ' Component']):02x}" for channel in ("Red", "Green", "Blue")
    )


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize("preset", [True, False], ids=["bundled", "custom"])
def test_new_application_files(author, mode, preset):
    # Include TOML quoting and a non-BMP character in a user-supplied display name.
    slug, name = "evergreen", "Evergreen"
    if not preset:
        theme = create(author, 'Bench "Café" 🌲 \\ cutoff\x7f')
        slug, name = theme["slug"], theme["name"]
    url = f"/themes/{slug}/export"

    def download(kind, extension):
        response = author.get(f"{url}/{kind}", query_string={"mode": mode})
        assert response.status_code == 200
        assert response.headers["Content-Disposition"] == (
            f"attachment; filename={slug}-{mode}-{kind}.{extension}"
        )
        assert response.cache_control.no_store
        return response.data

    palette = load_json(download("json", "json"))
    normal, bright = terminal_colors(palette, mode)

    iterm = load_plist(download("iterm2", "itermcolors"))
    assert [plist_color(iterm[f"Ansi {index} Color"]) for index in range(16)] == normal + bright
    for key, role in {
        "Background Color": "background",
        "Foreground Color": "foreground",
        "Selection Color": "accent",
        "Selected Text Color": "background",
        "Cursor Color": "accent",
        "Cursor Text Color": "background",
    }.items():
        assert plist_color(iterm[key]) == palette[role]

    wezterm = load_toml(download("wezterm", "toml").decode())
    assert wezterm["metadata"]["name"] == f"{name} {mode.title()}"
    assert wezterm["colors"] == {
        "foreground": palette["foreground"],
        "background": palette["background"],
        "cursor_bg": palette["accent"],
        "cursor_border": palette["accent"],
        "cursor_fg": palette["background"],
        "selection_bg": palette["accent"],
        "selection_fg": palette["background"],
        "ansi": normal,
        "brights": bright,
    }

    neovim = download("neovim", "lua").decode()
    assert f'vim.g.colors_name = "{slug}-{mode}-neovim"' in neovim
    assert f'vim.o.background = "{mode}"' in neovim
    if not preset:
        assert name not in neovim
    for group, foreground, background in (
        ("Normal", "foreground", "background"),
        ("Visual", "background", "accent"),
    ):
        definition = f'{group} = {{ fg = "{palette[foreground]}", bg = "{palette[background]}" }}'
        assert definition in neovim
    assert f'String = {{ fg = "{palette["green"]}" }}' in neovim
    for index, color in enumerate(normal + bright):
        assert f'vim.g.terminal_color_{index} = "{color}"' in neovim


def test_new_downloads_respect_publication_and_hostname(app, author):
    theme = create(author, "Export visibility")
    path = f"/themes/{theme['slug']}"
    host = "https://exports.test"
    visitor = app.test_client()

    for kind in ("iterm2", "neovim", "wezterm"):
        assert visitor.get(f"{path}/export/{kind}").status_code == 404

    assert author.patch(path, json={"domain": "exports.test", "published": True}).status_code == 200
    for kind in ("iterm2", "neovim", "wezterm"):
        url = f"{path}/export/{kind}"
        assert visitor.get(url).status_code == 200
        assert visitor.get(url, base_url=host).status_code == 200
        assert visitor.get(f"/themes/evergreen/export/{kind}", base_url=host).status_code == 404

    assert author.patch(path, json={"published": False}).status_code == 200
    for kind in ("iterm2", "neovim", "wezterm"):
        url = f"{path}/export/{kind}"
        assert visitor.get(url).status_code == 404
        assert visitor.get(url, base_url=host).status_code == 404
