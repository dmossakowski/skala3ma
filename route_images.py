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

# Route color swatch photos: a small crop of a hold photo stored in route['color_img'] and shown
# instead of the flat color. The crop is done in the browser; the server only re-encodes it.
# Swatches are never deleted automatically because activity attempts keep a snapshot of the route.

import io
import os
import re
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 1024 * 1024
SWATCH_WIDTH = 180   # 2x the 90x40 swatch for high-density screens
SWATCH_HEIGHT = 80

SWATCH_IMG_ID_RE = re.compile(r'^swatch_[0-9a-f]{32}\.webp$')


def save_route_swatch(stream, upload_folder):
    """Store an uploaded crop as a SWATCH_WIDTH x SWATCH_HEIGHT WebP (metadata stripped).

    Returns the image id; raises ValueError for invalid uploads.
    """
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

    img_id = 'swatch_' + uuid.uuid4().hex + '.webp'
    img.save(os.path.join(upload_folder, img_id), 'WEBP', quality=80, method=6)
    return img_id


def valid_swatch_id(img_id, upload_folder):
    """True when img_id names a swatch created by save_route_swatch."""
    return (isinstance(img_id, str) and bool(SWATCH_IMG_ID_RE.match(img_id))
            and os.path.isfile(os.path.join(upload_folder, img_id)))
