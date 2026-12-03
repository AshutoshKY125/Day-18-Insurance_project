"""Uploaded images: check, clean, measure.

Every image is decoded and **re-encoded** as JPEG before it is stored:

* decoding proves it really is an image (the file name and Content-Type prove nothing);
* re-encoding drops EXIF metadata (camera, time, GPS location of the person's home);
* resizing to ``max_side`` keeps files small and the model's input predictable.

Three cheap local measurements tell the customer at once if a photo is unusable, before the
model is ever called: brightness, glare (share of almost-white pixels) and sharpness
(variance of an edge filter: blurry photos have weak edges).
"""

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps, ImageStat, UnidentifiedImageError

from insurewise_common.errors import PayloadTooLargeError, ValidationFailedError

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
OUTPUT_TYPE = "image/jpeg"
JPEG_QUALITY = 90
MIN_SIDE = 320  # smaller than this cannot show a readable ID
#: Thresholds for the local quality checks (0-255 scale).
TOO_DARK = 40
TOO_BRIGHT = 235
GLARE_PIXEL = 250
GLARE_SHARE_WARN = 0.08  # 8% of the picture burnt out
SHARPNESS_WARN = 60.0
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse decompression bombs


@dataclass(frozen=True)
class CleanImage:
    data: bytes
    width: int
    height: int
    sha256: str
    quality: dict[str, float | bool]


def _reject(message: str, code: str) -> ValidationFailedError:
    return ValidationFailedError(message, code=code)


def clean(raw: bytes, *, max_bytes: int, max_side: int) -> CleanImage:
    """Decode, normalise and measure one uploaded image, or raise a clear 4xx."""
    if len(raw) > max_bytes:
        raise PayloadTooLargeError(
            f"Images can be at most {max_bytes // (1024 * 1024)} MB.",
            details={"max_bytes": max_bytes},
        )
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise _reject("Please upload a JPEG, PNG or WebP photo.", "UNSUPPORTED_IMAGE")
            probe.verify()  # structural check; the image must be reopened afterwards
        image = Image.open(io.BytesIO(raw))
        image = ImageOps.exif_transpose(image)  # respect the phone's rotation, then drop EXIF
        image = image.convert("RGB")
    except ValidationFailedError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise _reject(
            "We could not read this image. Please try another photo.", "BAD_IMAGE"
        ) from exc
    if min(image.size) < MIN_SIDE:
        raise _reject(
            "This photo is too small. Please use a clearer, larger photo.", "IMAGE_TOO_SMALL"
        )
    image.thumbnail((max_side, max_side))

    quality = measure(image)
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)  # no EXIF written
    data = out.getvalue()
    return CleanImage(
        data=data,
        width=image.width,
        height=image.height,
        sha256=hashlib.sha256(data).hexdigest(),
        quality=quality,
    )


def measure(image: Image.Image) -> dict[str, float | bool]:
    gray = image.convert("L")
    brightness = ImageStat.Stat(gray).mean[0]
    histogram = gray.histogram()
    glare_share = sum(histogram[GLARE_PIXEL:]) / max(1, gray.width * gray.height)
    edges = gray.filter(ImageFilter.FIND_EDGES)
    sharpness = ImageStat.Stat(edges).var[0]
    return {
        "brightness": round(brightness, 1),
        "glare_share": round(glare_share, 4),
        "sharpness": round(sharpness, 1),
        "too_dark": brightness < TOO_DARK,
        "too_bright": brightness > TOO_BRIGHT,
        "glare": glare_share > GLARE_SHARE_WARN,
        "blurry": sharpness < SHARPNESS_WARN,
    }
