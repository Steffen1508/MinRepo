"""Billed-hjælpere: sikker Base64-dekodning og tegning af bokse."""
import base64
import binascii
import io

from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageOps, UnidentifiedImageError

from .config import settings

Image.MAX_IMAGE_PIXELS = 40_000_000  # beskyt mod "decompression bombs" (lille fil, enormt billede)
PALETTE = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#46f0f0", "#f032e6", "#bcf60c"]


def decode_image(b64: str) -> Image.Image:
    if b64.startswith("data:"):
        b64 = b64.split(",", 1)[-1]
    # Base64 fylder 4/3 af de rå bytes – afvis store billeder FØR vi dekoder dem
    if len(b64) * 3 // 4 > settings.max_image_bytes:
        raise HTTPException(413, f"Billedet er større end {settings.max_image_bytes // 1024 // 1024} MB")
    try:
        raw = base64.b64decode(b64, validate=True)
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)  # telefonbilleder: respektér rotationen i EXIF
        return img.convert("RGB")
    except (binascii.Error, ValueError) as e:
        raise HTTPException(400, "Feltet 'image' er ikke gyldig Base64") from e
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        raise HTTPException(400, f"Kunne ikke læse billedet: {e.__class__.__name__}") from e


def annotate(img: Image.Image, detections: list[dict]) -> str:
    img = img.copy()
    draw = ImageDraw.Draw(img)
    width = max(2, img.width // 400)
    labels = sorted({d["label"] for d in detections})
    colors = {label: PALETTE[i % len(PALETTE)] for i, label in enumerate(labels)}
    for d in detections:
        color = colors[d["label"]]
        draw.rectangle(d["box"], outline=color, width=width)
        text = f"{d['label']} {d['score']:.2f}"
        x, y = d["box"][0], max(0, d["box"][1] - 14 * width // 2 - 4)
        tb = draw.textbbox((x, y), text)
        draw.rectangle(tb, fill=color)
        draw.text((x, y), text, fill="white")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()
