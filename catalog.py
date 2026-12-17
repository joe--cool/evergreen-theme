"""Theme records, public publication policy and approved media."""

from json import loads


def effectively_public(theme, policy):
    return theme["published"] and (theme["preset"] or policy != "private-only")


def matches_theme_text(theme, name="", query=""):
    theme_name = theme["name"].casefold()
    query = query.casefold()
    return name.casefold() in theme_name and (
        not query
        or query in theme_name
        or query in (theme.get("description") or "").casefold()
    )


def approved_wallpapers(theme):
    return (photo for photo in theme["photos"] if photo["wallpaper"])


class ThemeCatalog:
    def __init__(self, presets, assets):
        self.presets = presets
        self.assets = assets

    def record(self, db, slug):
        if slug in self.presets:
            return self.presets[slug]
        row = db.execute("SELECT body FROM themes WHERE slug=?", (slug,)).fetchone()
        return loads(row[0]) if row else None

    def public_record(self, db, slug, policy):
        theme = self.record(db, slug)
        return theme if theme and effectively_public(theme, policy) else None

    def records(self, db):
        return (loads(row[0]) for row in db.execute("SELECT body FROM themes ORDER BY rowid DESC"))

    def candidates(self, db, after, size, policy):
        keys = {}
        if policy != "private-only":
            rows = db.execute(
                """SELECT slug, body FROM themes
                   WHERE slug > ? AND json_extract(body, '$.published') = 1
                   ORDER BY slug LIMIT ?""",
                (after, size),
            )
            keys.update((key, loads(body)) for key, body in rows)
        keys.update((slug, theme) for slug, theme in self.presets.items() if slug > after)
        return [(slug, keys[slug]) for slug in sorted(keys)[:size]]

    def media(self, db, slug, key, thumb=False):
        if slug in self.presets:
            return self.assets[slug, key][int(thumb)]
        column = "thumb" if thumb else "full"
        row = db.execute(f"SELECT {column} FROM media WHERE theme=? AND photo=?", (slug, key)).fetchone()
        return row[0] if row else None
