# Evergreen Theme product principles

Evergreen Theme is a small self-hosted app for making light and dark themes from photographs, AI-generated images and original digital artwork. It lets authors compare colors in an actual interface, save and edit them, and download settings for editors, terminals, websites and charts.

## Author and visitor experience

- Add inspiration, compare **Balanced**, **Muted**, **Vivid** and **Varied**, and inspect the source swatch behind each role. Preview both appearances with the same artwork and realistic interface and syntax examples.
- Keep pending edits visible and recoverable. A suggestion changes the draft when applied. Saving keeps both appearances. Reopening the theme or adding inspiration retains saved role values until the author chooses to change them.
- Let authors download a saved theme privately. Sharing colors and sharing a photograph are separate choices. Every shared wallpaper carries source credit or an ownership statement.
- Keep appearance and local file choices in place with JavaScript, and give direct, useful routes to people using native links. Make the current choice, focus, file and visibility easy to identify by keyboard and on a narrow screen.
- Keep site administration, authoring and public browsing distinct. An anonymous visitor receives only published themes, eligible wallpaper files and the documented public read API.

## Principles for changing the palette

Start with representative colors in the actual image. Coherent small regions can supply a role, such as gold in a cloud. A few stray pixels should not change the main accent. Stable source anchors and established surface/ink relationships deserve stronger protection than a borrowed color that does poorly beside another role. If the image lacks a named hue, use and identify a faithful tonal substitute. Preserve neutrality when evidence is neutral.

Choose the smallest useful source-backed adjustment after checking the fitted color in both appearances and in the actual interface, target editor or terminal. Keep pair-specific contrast, compare shared roles near one another, and provide labels or another cue wherever color carries meaning. A perceptual distance and color-vision simulation inform comparisons, but readability still depends on text size, context and the viewer. Require a visible improvement worth the change before releasing a replacement generator.

Recipe choices share source rules. Balanced reflects the main image colors, Muted softens them, Vivid gives a supported accent more emphasis, and Varied uses a distinct observed color or useful tonal variation. Keep existing authored palettes and versioned exports stable when generation evolves. See [architecture](architecture.md) for implemented rules.

## Quality and scope

Review changes with both appearances, keyboard navigation and narrow and wide layouts. Exercise a failed upload or save when the flow changes. Test actual saved and downloaded values, direct links, and signed-out access to approved and private media on a disposable data directory. Verify application compatibility in the target app when claiming it. The guide describes current behavior and installation. Report defects and proposals through GitHub Issues when available.
