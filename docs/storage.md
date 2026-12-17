# Storage and recovery

Mount a writable, persistent local volume at `DATA_DIR`. The default is `data/` relative to the process working directory. Keep this directory outside the static web root. The database `evergreen.sqlite3` contains all author-created themes, photo metadata, full-size JPEGs, thumbnails, administrator settings and managed accounts. Keep the deployment credentials and signing secret with the instance configuration. The two read-only examples come from the bundled source photos and are regenerated at startup.

## Why one database

SQLite stores photo bytes in a separate media table as binary objects. The theme record contains the photo names, credits, color samples and sharing choices. One transaction covers a whole upload batch. If a file fails validation, none of that batch is saved. Reading the library does not load the full images. This arrangement also keeps private files away from a web server's static file handling.

The tradeoff is a larger database. Each upload batch holds the SQLite write lock during conversion, and other writers may need to retry during heavy use. This design suits a small shared studio. A larger deployment could move images to separate protected storage and add a way to recover interrupted uploads.

## Photos and permissions

- The application accepts JPEG, PNG and WebP. Each request can contain up to 64 MiB including form data, each photo can contain up to 50 megapixels, and each theme can hold up to 24 photos.
- The app applies EXIF orientation and saves a full-resolution JPEG plus a thumbnail with metadata removed. Conversion is lossy. Keep your originals separately.
- Photo names are based on the initial theme slug, with numeric suffixes for collisions within a theme. Renaming a theme preserves its URLs.
- An owner or administrator can access a saved theme's private files. Other visitors can download an uploaded image only while its theme is publicly available and the image is marked as wallpaper with a credit. Media responses instruct browsers and proxies not to store them. Revoking access cannot recall prior downloads.

## Backup and recovery

For an offline backup, stop all app workers, copy the complete data directory to a restricted backup location, then restart the workers. For a live backup, use SQLite's online backup API to write a fresh snapshot outside the web root. A plain copy of the live database file may miss changes in its journal.

To verify recovery, start a separate instance on a private address using a copy of the backup as its data directory. Configure its author credentials separately. Check a saved palette, open a photo, and export a theme before replacing live data. Keep the previous volume intact for rollback. Treat every backup as private, including backups made before wallpaper permission was revoked.
