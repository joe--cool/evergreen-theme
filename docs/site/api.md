# Public API

Use the Evergreen Theme API to find published themes, read their colors and download ready-to-use files. Public reads need no account, API key or browser cookies. A theme or wallpaper that stops being public becomes unavailable through the API.

## Enable the API on your instance

Complete the standard [installation](install.md) first. The API is disabled until you opt in. Configure one canonical API hostname and a private shared Valkey or Redis instance for rate limits. Use the same limiter store for every Evergreen worker.

For a local Docker installation using the provided Valkey override, set these values in `.env`.

```dotenv
AUTHOR_HOST=localhost,127.0.0.1
EVERGREEN_API_HOST=localhost
```

Start with both Compose files. The override adds Valkey on a private Docker network and supplies its connection URL.

```sh
docker compose -f compose.yaml -f compose.api.yaml up --build -d
```

If you already run a private shared limiter store, use the base Compose file and set `EVERGREEN_API_LIMIT_STORAGE` to its Redis or Valkey URI in `.env`, for example `valkey://limiter:6379/0` when that hostname is reachable from Evergreen. Configure the same store for every worker. Keep separate stores or logical databases for independent instances that use the same canonical hostname.

`EVERGREEN_API_HOST` must match one hostname in `AUTHOR_HOST`. Keep both values as bare hostnames. In this example, use `http://localhost:8000` for the API even though `127.0.0.1` remains available for the web app. The API and its documentation return 404 on hostname aliases and custom theme domains. Those domains continue to serve their existing theme pages and web downloads.

For a remote installation, use HTTPS and preserve the real `Host` at your reverse proxy. Restrict access to the Evergreen service port and limiter service. The API uses the connecting peer for per-client limits by default. When a reverse proxy is the connecting peer, traffic through it shares a per-client budget. Configure a separate per-client policy at your trusted ingress if needed. Preserve the original Host header for authorization. [Valkey network security](https://valkey.io/topics/security/)

After starting the service, open `/api/docs/` on the API host. Choose an operation and use **Try it out** to make a request in the browser. Download the live [OpenAPI](https://spec.openapis.org/oas/) description from `/api/openapi.json` for tooling or client generation.

## Find a theme and download a file

The following examples target a locally enabled API. Replace the origin with your instance's canonical HTTPS origin when connecting remotely. The examples use `curl`. The download examples also use `jq`.

```sh
api_origin=http://localhost:8000
curl --fail-with-body --silent --show-error "$api_origin/api/v1/themes?mode=light"
curl --fail-with-body --silent --show-error "$api_origin/api/v1/themes/rialto"
curl --fail-with-body --silent --show-error "$api_origin/api/v1/themes/rialto/design?mode=light"
```

The detail response includes both saved palettes. The Design response gives role values, color ramps, contrast checks and chart palettes in the requested appearance. When an operation accepts `mode`, it defaults to `dark` even if you have selected Light in the web app.

Fetch the format catalog and follow its returned download link. This example saves the Light-mode CSS attachment with the filename supplied by Evergreen.

```sh
export_path=$(
  curl --fail-with-body --silent --show-error "$api_origin/api/v1/themes/rialto/exports" |
    jq -er '.items[] | select(.format == "css") | .light'
)
curl --fail-with-body --show-error --remote-name --remote-header-name "$api_origin$export_path"
```

Likewise, follow a wallpaper link from the theme detail. A theme can publish without sharing any wallpapers, so check that an entry exists before downloading.

```sh
wallpaper_path=$(
  curl --fail-with-body --silent --show-error "$api_origin/api/v1/themes/rialto" |
    jq -r '.wallpapers[0].download // empty'
)
if [ -n "$wallpaper_path" ]; then
  curl --fail-with-body --show-error --remote-name --remote-header-name "$api_origin$wallpaper_path"
fi
```

## Filter and page through the library

Use `q` to search theme names and descriptions, or `name` to search names only. Both are case-insensitive substring searches and accept up to 80 characters. When both are set, a theme must match both. Repeat `color` or `warmth` to select multiple values. A result can match any value within a filter and must match each filter you supply. Colors are evaluated in the requested appearance.

```sh
curl --fail-with-body --silent --show-error \
  "$api_origin/api/v1/themes?mode=light&color=blue&color=green&warmth=cool"
```

Use `limit` to request 1–100 results per page. The default is 20. Follow the relative `next` link verbatim until it is null. A filtered page may have no matching items and still have another page. The API orders results by slug and pages over the current public library, so changes between requests can affect later results. Start again at the first page when changing filters or appearance.

## Handle failures

Errors on enabled API routes use [Problem Details](https://www.rfc-editor.org/rfc/rfc9457.html) JSON. Use the HTTP status and the response's `type` to decide what to do. A bad mode such as `sepia` returns 400.

```sh
curl --include "$api_origin/api/v1/themes?mode=sepia"
```

A 404 indicates a resource is unavailable at that URL. Drafts and withdrawn records return the same response as missing records. Check the canonical hostname first if all API routes return 404. A 429 includes a `Retry-After` response header. Wait at least that long before retrying and limit client concurrency. The default budgets apply across workers. Requests for the docs and HEAD requests also count.

| Scope | Default | Setting |
| --- | --- | --- |
| Requests per connecting peer | 60 per minute | `EVERGREEN_API_CLIENT_LIMIT` |
| Design reads and file downloads per connecting peer | 12 per minute | `EVERGREEN_API_EXPENSIVE_LIMIT` |
| Requests across the entire instance | 600 per minute | `EVERGREEN_API_INSTANCE_LIMIT` |

A 503 can indicate that the shared limiter store is unreachable. Wait for the `Retry-After` interval and back off if the problem continues. If you administer the instance, check limiter availability and connectivity. The web app is separate from this API availability check.

Keep integrations on `/api/v1`. Allow additional fields and new catalog formats, and consume the returned links so your client does not depend on attachment filenames or pagination internals.
