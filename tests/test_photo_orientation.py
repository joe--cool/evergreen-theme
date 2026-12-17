from io import BytesIO

from PIL import Image, ImageDraw
from test_access import instance, sign_in


def fixture_photo(size, *, rotated=False):
    image = Image.new("RGB", size, "#164f6a")
    ImageDraw.Draw(image).rectangle((0, 0, size[0] // 2, size[1]), fill="#fdb135")
    stream = BytesIO()
    if rotated:
        exif = Image.Exif()
        exif[274] = 6
        image.save(stream, "JPEG", exif=exif)
    else:
        image.save(stream, "PNG")
    stream.seek(0)
    return stream, "source.jpg" if rotated else "source.png"


def check_photo(client, path, size, *, check_rotation=False):
    response = client.get(path)
    assert response.status_code == 200
    assert response.mimetype == "image/jpeg"
    with Image.open(BytesIO(response.data)) as image:
        assert image.size == size
        assert 274 not in image.getexif()
        if check_rotation:
            top = image.getpixel((size[0] // 2, 5))
            bottom = image.getpixel((size[0] // 2, size[1] - 5))
            assert top[0] > top[2] and bottom[0] < bottom[2]


def test_photo_roles_keep_orientation_privacy_and_palette(tmp_path):
    app = instance(tmp_path, EVERGREEN_PASSWORD="test", EVERGREEN_ACCESS="locked")
    author = sign_in(app.test_client())
    guest = app.test_client()
    response = author.post(
        "/themes",
        data={
            "name": "Orientation gallery",
            "photos": [fixture_photo((160, 90), rotated=True), fixture_photo((80, 120))],
        },
    )
    assert response.status_code == 200
    theme = response.json
    turned, portrait = theme["photos"]
    studio = f"/themes/{theme['slug']}"
    response = author.post(
        f"{studio}/photos",
        data={"role": "wallpaper", "photos": fixture_photo((160, 80))},
    )
    assert response.status_code == 200
    updated = response.json
    landscape = updated["photos"][-1]
    assert landscape["role"] == "wallpaper"
    for key in ("samples", "suggestions", "dark", "light"):
        assert updated[key] == theme[key]

    for photo, size in ((turned, (90, 160)), (portrait, (80, 120)), (landscape, (160, 80))):
        for field in ("url", "thumbnail"):
            check_photo(author, photo[field], size, check_rotation=photo is turned)
            assert guest.get(photo[field]).status_code == 404

    response = author.patch(
        studio,
        json={
            "publication_action": "publish",
            "photos": [
                {"slug": photo["slug"], "wallpaper": True, "attribution": "Original fixture"}
                for photo in (turned, landscape)
            ],
        },
    )
    assert response.status_code == 200
    preview = guest.get(f"/preview/{theme['slug']}")
    downloads = guest.get(f"{studio}/downloads")
    assert preview.status_code == downloads.status_code == 200
    for photo, size in ((turned, (90, 160)), (landscape, (160, 80))):
        path = f"{photo['url']}?download=1"
        check_photo(guest, path, size, check_rotation=photo is turned)
        assert guest.get(path).headers["Content-Disposition"].startswith("attachment;")
        for page in (preview, downloads):
            assert photo["thumbnail"].encode() in page.data
    for field in ("url", "thumbnail"):
        assert guest.get(portrait[field]).status_code == 404
        assert all(portrait[field].encode() not in page.data for page in (preview, downloads))
