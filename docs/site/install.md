# Install Evergreen Theme

Run the project with Docker Engine and Compose.

```sh
cp .env.example .env
openssl rand -hex 32
```

Set `SECRET_KEY` to the generated value in `.env`. Set `EVERGREEN_PASSWORD` to a strong bootstrap administrator password. For named configuration accounts, use `EVERGREEN_USERS`, for example:

```dotenv
EVERGREEN_USERS='{"owner":{"password":"replace-with-a-strong-password","role":"admin"}}'
```

Legacy username-to-password entries retain administrator access. When both settings are configured, use the named configuration accounts. Keep at least one administrator credential. The default locked mode still allows visitors to browse the public themes. To enable session-based authoring without a sign-in, set `EVERGREEN_ACCESS=open`. See [Administration](admin.md).

```sh
docker compose up --build -d
```

Visit [localhost:8000](http://localhost:8000). The default port binds to the host loopback interface.

## Host with HTTPS

Set `AUTHOR_HOST` to the bare hostname of your authoring site and `COOKIE_SECURE=1`. Terminate HTTPS in your reverse proxy, forward to the Evergreen Theme service, and preserve the incoming `Host` header. Keep the backend port private. Use your proxy or identity gateway to rate limit sign-in and restrict access to the author hostname when appropriate.

A published theme is available at `/preview/<slug>` on the author host. Public theme links can be shared from a public-facing author host. To serve a theme on its own host:

1. Enter the dedicated hostname under **Publishing and wallpapers**, publish, and save.
2. Point the domain to your proxy in DNS and configure a certificate for it.
3. Forward that hostname to the same backend while preserving `Host`. Open the domain root to verify the theme.

Keep the custom hostname out of `AUTHOR_HOST` so it serves its assigned public theme.

## Retain your library

The named Docker volume `data` holds the SQLite catalog, managed accounts, administration settings, full-size normalized photos and thumbnails. Stop the app before copying the volume, or use SQLite’s online backup tooling for a consistent live copy. Restore the volume before starting the replacement container. Keep the same `SECRET_KEY` to preserve existing sessions.

Uploads accept up to 24 images per theme and 64 MiB per request. Individual images can have up to 50 megapixels. Evergreen applies camera rotation, preserves image proportions, normalizes uploads to JPEG and strips photo metadata.

## Update

Back up the volume before updating the checked-out source. Rebuild with `docker compose up --build -d`, then sign in as an administrator and check the existing library, a public link and a private draft. Administrators can access legacy drafts without an assigned owner. Preserve the Compose project name and volume when moving or updating the service.
