# Nord reference and review

Evergreen Theme is inspired by [Nord](https://www.nordtheme.com/), the arctic color palette by Sven Greb. Evergreen Theme applies the general idea of reusable color roles and application-specific themes to a photo-to-palette workshop with Pacific Northwest imagery.

## Reference inventory

Baseline reviewed December 15, 2026. Nord's public footer reported website v0.23.0. The source baseline is [nordtheme/web at 60ecf4d](https://github.com/nordtheme/web/tree/60ecf4d9e17a84b81c961fac942e4c4a3ffa90ed). Its [robots file](https://www.nordtheme.com/robots.txt) permits crawling and advertises the [79-URL sitemap](https://www.nordtheme.com/sitemap.xml). All 79 routes returned HTML during a bounded crawl. The 78 paths beyond home normalized to the trailing-slash form. The crawl found no additional page paths in ordinary same-site links after dropping fragments and normalizing trailing slashes. The source also defines a landing alias and an error page, both outside the sitemap. Dynamically injected routes and browser interactions were outside the HTML crawl.

| Public area | Purpose and structure | Evergreen Theme application |
| --- | --- | --- |
| [Home](https://www.nordtheme.com/) | Palette introduction and four swatch groups, then sections demonstrating contrast, application ports, native swatches, and syntax. Shared navigation and footer link to documentation and community. | Put photo import first, then make saved themes and exports easy to find. Show color roles and a small interactive example. |
| [Ports](https://www.nordtheme.com/ports/) | Searchable application directory with version/repository information. Full detail pages such as [VS Code](https://www.nordtheme.com/ports/visual-studio-code/) combine screenshots, install links, source and documentation. Some, such as [Alacritty](https://www.nordtheme.com/ports/alacritty/), show a short repository referral. | Give each supported target an export with a clear format and brief application instructions. |
| [Documentation](https://www.nordtheme.com/docs/) | Getting-started hub with [semantic palette guidance](https://www.nordtheme.com/docs/colors-and-palettes/), [native swatches](https://www.nordtheme.com/docs/swatches/), and [installation/usage](https://www.nordtheme.com/docs/usage/). Per-port docs cover activation, configuration, customization and development where relevant. | Keep setup and use on a concise docs site. Describe the role system and link to each target application's configuration manual. |
| [Blog](https://www.nordtheme.com/blog/) and [Community](https://www.nordtheme.com/community/) | Blog currently shows an empty state. Community groups chat channels and outside resources. | Acknowledge the inspiration in the project footer and documentation. |

### Route manifest

- The five top-level routes are `/`, `/blog`, `/community`, `/docs`, and `/ports`.
- The three `/docs/` articles are `colors-and-palettes`, `swatches`, and `usage`.
- The 33 `/ports/{port}` slugs are alacritty, atom-syntax, atom-ui, brackets, coda, conemu, dircolors, eclipse-syntax, emacs, gedit, gnome-terminal, guake, highlightjs, hyper, iterm2, java, jetbrains, konsole, mintty, notepadplusplus, putty, slack, sublime-text, terminal-app, terminator, termite, tilix, tmux, vim, visual-studio-code, xcode, xfce-terminal, and xresources. Twenty-one display the repository referral placeholder.
- Twelve `/docs/ports/{port}` hubs and their 26 topic suffixes follow.

| Port docs hub | Topic suffixes |
| --- | --- |
| atom-syntax | development, installation |
| atom-ui | configuration, development, installation |
| dircolors | installation, type-support |
| emacs | configuration, installation |
| highlightjs | installation |
| jetbrains | development, installation |
| slack | installation |
| sublime-text | development, installation |
| tmux | configuration, installation, plugin-support |
| vim | configuration, customization, installation |
| visual-studio-code | customization, development, installation |
| xcode | asset_catalog, installation |

### Source and design

- **Templates and navigation.** Gatsby combines hand-authored React pages and generated pages. The home page composes seven feature sections inside a shared layout. A build hook creates routes for MDX content, then reusable DocsPage and BlogPost templates render the page shell and map content elements to site components. The [page tree](https://github.com/nordtheme/web/tree/60ecf4d9e17a84b81c961fac942e4c4a3ffa90ed/src/pages), [build hook](https://github.com/nordtheme/web/blob/60ecf4d9e17a84b81c961fac942e4c4a3ffa90ed/.gatsby/createPages.js), and [template directory](https://github.com/nordtheme/web/tree/60ecf4d9e17a84b81c961fac942e4c4a3ffa90ed/src/components/templates) serve different purposes.
- **Appearance and art.** Styled Components handles site styling. A header theme-mode control and themed-mode selectors support the website appearance. SVGR imports SVGs as components, and at least one landing cloud applies its fill through the theme-linked CSS styling. Repository graphics include scene decorations, swatch and tool illustrations, icons and logos. Photos and application screenshots are also used, with Sharp configured for image processing. [Gatsby configuration](https://github.com/nordtheme/web/blob/60ecf4d9e17a84b81c961fac942e4c4a3ffa90ed/gatsby-config.js), [style directory](https://github.com/nordtheme/web/tree/60ecf4d9e17a84b81c961fac942e4c4a3ffa90ed/src/styles/theme), [hero cloud example](https://github.com/nordtheme/web/blob/60ecf4d9e17a84b81c961fac942e4c4a3ffa90ed/src/components/organisms/page/landing/SectionHero/styled/Cloud1.jsx).
- **Palette roles.** Nord groups 16 colors as four dark neutrals (Polar Night), three light neutrals (Snow Storm), four cold accents (Frost), and five syntax and state colors (Aurora). The documentation discusses dark and bright ambiance, elevated surfaces, selection and text, highlights, syntax and status. A website appearance toggle, palette role guidance and a target application's available modes are distinct concerns. Evergreen Theme generates its own mode-specific roles and validates contrast against the colors those roles sit on. [Nord palette guidance](https://www.nordtheme.com/docs/colors-and-palettes/), [WCAG 2.2 contrast guidance](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html).

## Export targets

Use the application's documented format as the contract for each exporter. Review role mapping against both generated modes and parse the generated file before trying it in the application.

| Target | Contract |
| --- | --- |
| Alacritty | TOML color tables for primary, normal and bright, with optional cursor and selection. Current import syntax belongs in the install instructions. [Configuration reference](https://alacritty.org/config-alacritty.html), [official scheme examples](https://github.com/alacritty/alacritty-theme). |
| Windows Terminal | Named JSON color-scheme object in the `schemes` array. Include primary colors and the 16 ANSI slots. Windows Terminal calls magenta `purple`. Profiles select a scheme by name and can name separate dark and light schemes. [Scheme format](https://learn.microsoft.com/en-us/windows/terminal/customize-settings/color-schemes), [profile appearance](https://learn.microsoft.com/en-us/windows/terminal/customize-settings/profile-appearance). |
| VS Code | Workbench keys and syntax colors use separate fields. An extension-style theme needs an extension contribution to appear in the picker. Label a standalone settings fragment and a complete installable extension accurately. [Color theme guide](https://code.visualstudio.com/api/extension-guides/color-theme), [theme color reference](https://code.visualstudio.com/api/references/theme-color). |
| CSS | CSS custom properties for semantic roles can be copied or served as a reusable stylesheet. [Custom properties specification](https://www.w3.org/TR/css-variables-1/). |

## Review future upstream changes

1. Record the date, deployed footer version, and public web and core-palette commit IDs. Check [robots.txt](https://www.nordtheme.com/robots.txt) and enumerate the [sitemap](https://www.nordtheme.com/sitemap.xml). Fetch only public same-site pages, use bounded rate and timeouts, and capture status, redirects, and headings. Compare canonical paths with the last review and follow primary same-site navigation to check for routes excluded from the sitemap.
2. Sample Home, Docs, the palette guide, the Ports index, a detailed port and a placeholder. Check what changed for the reader on desktop and mobile, including navigation, swatches, contrast, previews, downloads and installation.
3. Inspect changes in the public [website source](https://github.com/nordtheme/web) and [palette source](https://github.com/nordtheme/nord), focusing on navigation/route generation, theme styles, graphic integration, role guidance, and port links. Read each target's own documentation for any relevant format changes.
4. Record the observed behavior, source link or commit, Evergreen impact, and an acceptance check in the local product roadmap. Prioritize updated accessibility or format compatibility and workflow improvements that apply to photo-generated themes. Preserve Evergreen's visual identity.

## Rights and provenance review

- Evergreen Theme uses its own interface, copy, illustrations and export mappings. The Nord website repository publishes an MIT license for its software and documentation and requires its copyright and license notice with copies or substantial portions. The U.S. Copyright Office distinguishes functional ideas from expressive material such as source, prose, photographs and illustrations. [Nord web license](https://github.com/nordtheme/web/blob/main/license), [U.S. Copyright Office on websites](https://www.copyright.gov/circs/circ66.pdf).
- Keep a file-level source, creator, license and modification record for any shipped photo, font, icon or other third-party asset. Check the asset record itself before enabling downloads, and preserve any required credit with the asset. Inspiration images and publicly downloadable wallpapers are distinct permissions.
- Before public launch, review the finished screens and asset manifest for originality and licensing. Bring any disputed derivation or ambiguous media rights to counsel and run name clearance for Evergreen Theme across related software and services. This baseline records public rights information. Formal legal review and trademark clearance remain open. [USPTO clearance guidance](https://www.uspto.gov/trademarks/search/comprehensive-clearance-search-similar-trademarks).

A preliminary name check found an existing VS Code extension titled **Adapta Evergreen Theme**. Keep that nearby name in scope when reviewing Evergreen Theme for public distribution. [Visual Studio Marketplace listing](https://marketplace.visualstudio.com/items?itemName=SagarPaul.adapta-evergreen-theme)
