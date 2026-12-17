FROM node:24.14.0-alpine AS editor
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/editor.js frontend/build.mjs ./
RUN npm run build

FROM python:3.14-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 evergreen \
    && useradd --uid 10001 --gid evergreen --no-create-home evergreen \
    && install -d -o evergreen -g evergreen /data
COPY app.py palette.py source_palette.py regional_palette.py design_palette.py exports.py library.py explorer.py catalog.py public_api.py ./
COPY LICENSE ASSET_CREDITS.md ./
COPY static/ static/
COPY templates/ templates/
COPY --from=editor /build/static/explorer-editor/ static/explorer-editor/
USER evergreen
EXPOSE 8000
CMD ["gunicorn", "--preload", "--workers", "2", "--bind", "0.0.0.0:8000", "app:create_app()"]
