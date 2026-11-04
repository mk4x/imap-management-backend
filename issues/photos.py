from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

MAX_PHOTOS = 3
MAX_PHOTO_SIZE = 10 * 1024 * 1024  # 10mb
EXTENSIONS = {"JPEG": "jpg", "PNG": "png"}


def clean_photo(data: bytes) -> ContentFile:
    try:
        image = Image.open(BytesIO(data))
        image.load()
    except OSError as error:
        raise ValueError("Invalid image") from error

    image_format = image.format or ""
    if image_format not in EXTENSIONS:
        raise ValueError("Invalid filetype, only jpg or png")

    image = ImageOps.exif_transpose(image)
    image = image.convert("RGBA" if image_format == "PNG" else "RGB")
    clean = Image.frombytes(
        image.mode, image.size, image.tobytes()
    )  # raw pixel image with no metadata

    output = BytesIO()
    clean.save(output, format=image_format)
    name = f"{uuid4().hex}.{EXTENSIONS[image_format]}"
    return ContentFile(output.getvalue(), name=name)
