# Evergreen Theme

A fresh theme with every new image. Evergreen Theme creates light and dark palettes for code editors, terminals and websites from photographs, AI-generated images and original digital artwork. It is a small self-hosted app inspired by [Nord Theme](https://www.nordtheme.com/).

## Run with Docker

```sh
cp .env.example .env
openssl rand -hex 32
```

Set `SECRET_KEY` in `.env` to the generated value and choose a strong bootstrap administrator password for `EVERGREEN_PASSWORD`. Start the service with Compose.

```sh
docker compose up --build -d
```

Open [Evergreen Theme](http://localhost:8000), browse the two examples, or sign in to create a theme.

- [User guide](docs/site/index.md)
- [Install, host, and back up](docs/site/install.md)
- [Manage accounts, access, and publishing](docs/site/admin.md)
- [Use a downloaded theme](docs/site/export.md)
- [Asset credits](ASSET_CREDITS.md)
- [Product principles](docs/PRODUCT.md)
- [Architecture and operational model](docs/architecture.md)
- [Nord research and upstream review instructions](docs/nord-reference.md)
- [Contribute](CONTRIBUTING.md)
- [Release notes](docs/site/releases.md)

## Develop locally

```sh
uv venv --python 3.14
uv pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build
uv run python -m pytest -q
uv run python -m mkdocs build --strict
EVERGREEN_PASSWORD=local-dev uv run flask --app app run
```

The optional local editor build uses Node 24. Downloads and native code previews also work without a generated editor bundle.

## Contributing

Use GitHub Issues for bug reports and proposals. For a bug, include the app revision, browser or export target, appearance, minimal reproduction steps and the expected and actual behavior. Use disposable images and data in examples. Keep local configuration and private deployment details out of reports.

## GitHub Pages

The Documentation workflow builds the static MkDocs guide from `docs/site` and uploads only the generated `site` directory. To publish after the project owner approves the repository and hosting, connect the repository on GitHub, choose **GitHub Actions** under **Settings → Pages**, and set the repository variable `ENABLE_PAGES` to `true`. Run **Documentation** from `main`, then verify the URL reported by the deployment. Verified changes on `main` trigger subsequent builds, including generated release notes. [GitHub Pages setup](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)

[MIT license](LICENSE). Photo rights are listed in [asset credits](ASSET_CREDITS.md).
