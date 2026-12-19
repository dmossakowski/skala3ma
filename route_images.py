#    Copyright (C) 2023 David Mossakowski
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.

#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.

#    You should have received a copy of the GNU General Public License
#    along with this program.  If not, see <https://www.gnu.org/licenses/>.

# Route photos: a small square crop of a hold photo stored in route['color_img'], independent
# of the route colors. The crop is done in the browser; the server only re-encodes it.
# Each route has at most one file, swatch_<route id>.webp, overwritten on every new upload and
# deleted with the photo or the route, so the uploads folder only holds photos of current routes.
# Older swatches are named swatch_<random uuid>.webp and are 180x80; displays cover-fit both sizes.

import io
import os
import re
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 1024 * 1024
SWATCH_WIDTH = 360   # 2x the 180x180 route details photo for high-density screens
SWATCH_HEIGHT = 360

ROUTE_ID_RE = re.compile(r'^[0-9A-Za-z-]{1,64}$')
SWATCH_IMG_ID_RE = re.compile(r'^swatch_[0-9A-Za-z-]{1,64}\.webp$')


def swatch_id_for_route(route_id):
    """The photo file name of a route, or None when the id can't be used in a file name."""
    if not isinstance(route_id, str) or not ROUTE_ID_RE.match(route_id):
        return None
    return 'swatch_' + route_id + '.webp'


def save_route_swatch(stream, upload_folder, route_id):
    """Store an uploaded crop as the route's SWATCH_WIDTH x SWATCH_HEIGHT WebP (metadata stripped),
    replacing the route's previous photo.

    Returns the image id; raises ValueError for invalid uploads.
    """
    img_id = swatch_id_for_route(route_id)
    if img_id is None:
        raise ValueError('invalid route id')
    data = stream.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError('file too large (max %d KB)' % (MAX_UPLOAD_BYTES // 1024))
    if not data:
        raise ValueError('empty file')

    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValueError('not a supported image')

    img = ImageOps.exif_transpose(img).convert('RGB')
    img = ImageOps.fit(img, (SWATCH_WIDTH, SWATCH_HEIGHT), Image.LANCZOS)

    # written next to the target and renamed so readers never see a half-written file
    tmp_path = os.path.join(upload_folder, '.' + img_id + '.' + uuid.uuid4().hex + '.tmp')
    try:
        img.save(tmp_path, 'WEBP', quality=80, method=6)
        os.replace(tmp_path, os.path.join(upload_folder, img_id))
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
    return img_id


def delete_route_swatch(img_id, upload_folder):
    """Remove a swatch file; anything that is not a swatch id is ignored."""
    if isinstance(img_id, str) and SWATCH_IMG_ID_RE.match(img_id):
        path = os.path.join(upload_folder, img_id)
        if os.path.isfile(path):
            os.remove(path)


def valid_swatch_id(img_id, upload_folder):
    """True when img_id names an existing swatch file."""
    return (isinstance(img_id, str) and bool(SWATCH_IMG_ID_RE.match(img_id))
            and os.path.isfile(os.path.join(upload_folder, img_id)))
