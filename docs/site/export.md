# Use a downloaded theme

Open a theme from the Library and choose **Downloads**. You can also use the download link from Studio. Use the sun or moon in the header to switch the theme’s appearance. A selected format and file stay open when you switch appearances, and the header choice is remembered for later visits. A link with a specific appearance opens in that mode without changing your saved choice. The filename includes the theme’s short name, the mode and the format. Save your changes in the studio before downloading to include your latest edits. You can download saved drafts while signed in.

## Preview files before downloading

Expand **Preview files** to choose an application or format. If it includes several files, select one under **Files**. **Copy code** copies the displayed file. For VS Code, you can inspect either JSON file and download the whole ZIP. Choose **Wallpapers** to preview an approved image and see its credit.

## Code editors

| Download | How to use it |
| --- | --- |
| VS Code (.zip) | Extract the enclosed folder directly into `~/.vscode/extensions`. On Windows use `%USERPROFILE%\.vscode\extensions`. Restart VS Code and run **Preferences: Color Theme**. Select the downloaded name and mode. Both built-in Evergreen modes were selected and checked in the VS Code 1.146.0 GUI. [VS Code themes](https://code.visualstudio.com/docs/configure/themes) |
| Neovim (.lua) | Run `:echo stdpath('config')` in Neovim to find your configuration directory. Save the file in its `colors` subdirectory. Run `:colorscheme <filename-stem>` with the downloaded name and without `.lua`. The scheme sets true color and covers built-in editor and syntax highlights. Both modes loaded in Neovim 0.11.6 in a headless check. [Neovim colorscheme command](https://neovim.io/doc/user/syntax.html#%3Acolorscheme) |

## Terminals

The iTerm2 and WezTerm files set the terminal background, text, cursor, selection and 16 ANSI color entries.

| Download | How to use it |
| --- | --- |
| Alacritty (.toml) | Save the file, then add its path to the `[general]` table’s `import` array in `alacritty.toml`. Both modes imported and rendered in Alacritty 0.16.1 in a virtual display. [Alacritty configuration](https://alacritty.org/config-alacritty.html#import) |
| iTerm2 (.itermcolors) | In **Settings → Profiles → Colors → Color Presets**, choose **Import** and open the downloaded file. Select the imported preset for the profile. iTerm2 uses the filename to name the imported preset. File checks cover both modes. Import and visual checks on macOS are pending. [iTerm2 color presets](https://iterm2.com/documentation-preferences-profiles-colors.html) |
| Kitty (.conf) | Save the file alongside `kitty.conf` and add an `include filename.conf` line to `kitty.conf`. Reload its configuration or restart Kitty. [Kitty includes](https://sw.kovidgoyal.net/kitty/conf/#include) |
| WezTerm (.toml) | On Linux or macOS, save the file in `~/.config/wezterm/colors/`. On Windows, use the `colors` folder alongside `wezterm.exe`. In your WezTerm Lua configuration, set `config.color_scheme` to the name shown in the file’s `[metadata]` section. Both modes loaded in WezTerm `20240203-110809-5046fc22` in a CLI check. [WezTerm scheme files](https://wezterm.org/config/appearance.html#defining-a-color-scheme-in-a-separate-file) |
| Windows Terminal (.json) | Add the downloaded JSON object to the `schemes` array in Windows Terminal’s settings JSON. Set the profile’s `colorScheme` to the downloaded scheme name. [Windows Terminal schemes](https://learn.microsoft.com/windows/terminal/customize-settings/color-schemes) |

## Web and data

| Download | How to use it |
| --- | --- |
| CSS (.css) | Include the stylesheet in your project and reference its `--evergreen-…` variables. |
| Palette JSON (.json) | Read the role-to-color values in your own app or template. |

## Wallpapers

Download an approved image from **Wallpapers** on the theme preview or Downloads page. Choose the downloaded image in your operating system’s wallpaper settings.

## Design guide files

Open **Design guide** for a theme and select its appearance. **Files and examples** opens with the complete CSS tokens file. Choose another format for its instructions and source. You can copy the source or download it. The filename includes the theme and appearance. For a basic stylesheet or a file containing only the main roles, use **CSS** or **Palette JSON** under **Downloads**.

| File | Use |
| --- | --- |
| CSS tokens | Include the stylesheet on a website, then reference variables such as `var(--evergreen-foreground)` in your styles. The file also includes ramps, their matching `-ink` colors, and chart colors. [CSS custom properties](https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Cascading_variables/Using_custom_properties) |
| Extended palette JSON | Read the theme in your own script or tool. Start with the saved colors in `roles`. The file also includes ramps, contrast pairings and chart palettes. [Working with JSON](https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Scripting/JSON) |
| Vega-Lite chart | Paste the downloaded JSON into Vega Editor or load it with Vega-Lite 6. It includes sample data for simple and extended categorical charts, a sequential scale and a diverging scale. [Vega-Lite documentation](https://vega.github.io/vega-lite/) and [Vega Editor](https://vega.github.io/editor/) |
| Plotly for Python | Install Plotly, then run the downloaded Python file to open the charts in your browser. Replace the sample values to chart your own data. [Plotly setup](https://plotly.com/python/getting-started/) |

For themes saved with the photo-derived palette method, ramps and chart colors draw from the saved palette. A muted or grayscale theme may yield colors that are hard to distinguish on their own. Keep visible group labels and values, and use markers, outlines or small multiples when the colors are similar.

For Spark data, group and aggregate in Spark first. Sort and bound the result before collecting it. In the Python example, pass up to six groups to `EXAMPLE["categories"]` or twelve to `EXAMPLE["categories_extended"]`, with each row shaped like `{"label": "...", "value": number}`. Keep labels or markers alongside the colors as your chart grows.
