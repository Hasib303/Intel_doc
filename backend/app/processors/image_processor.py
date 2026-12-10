import pytesseract
from PIL import Image, ImageOps, ImageSequence

from app.processors.errors import ProcessingError


def _preprocess(img: Image.Image) -> Image.Image:
    img = ImageOps.exif_transpose(img).convert("L")
    img = ImageOps.autocontrast(img)
    if min(img.size) < 1000:  # upscale small / poor-quality images
        img = img.resize((img.width * 2, img.height * 2))
    return img


def extract_image(path: str) -> tuple[str, int]:
    try:
        with Image.open(path) as im:
            frames = [f.copy() for f in ImageSequence.Iterator(im)]  # multi-page TIFF
    except Exception as e:
        raise ProcessingError(f"Corrupted or unreadable image: {e}")
    parts = []
    for i, f in enumerate(frames):
        parts.append(f"--- page {i + 1} ---\n{pytesseract.image_to_string(_preprocess(f))}")
    return "\n".join(parts), len(frames)
