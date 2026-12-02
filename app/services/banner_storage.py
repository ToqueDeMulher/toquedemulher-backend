"""Validated banner uploads to Supabase Storage.

The content type is decided from the file's bytes, never from the client's
declaration, and image dimensions are read from headers without decoding.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

import httpx
from fastapi import HTTPException, UploadFile

from app.core.settings import settings
from app.services.service import get_supabase_settings, read_upload_bytes

# Desktop banners fill a wide hero; mobile variants are portrait-ish crops.
MIN_WIDTH = {"desktop": 1200, "mobile": 600}
MAX_DIMENSION = 8000


@dataclass(frozen=True)
class ImageInfo:
    content_type: str
    extension: str
    width: int
    height: int


def _png(data: bytes) -> ImageInfo | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        return ImageInfo("image/png", ".png", width, height)
    return None


def _jpeg(data: bytes) -> ImageInfo | None:
    if not data.startswith(b"\xff\xd8\xff"):
        return None
    index = 2
    while index + 9 < len(data):
        if data[index] != 0xFF:
            return None
        marker = data[index + 1]
        if marker == 0xFF:  # Fill byte.
            index += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        length = int.from_bytes(data[index + 2:index + 4], "big")
        if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
            height, width = struct.unpack(">HH", data[index + 5:index + 9])
            return ImageInfo("image/jpeg", ".jpg", width, height)
        if length < 2:
            return None
        index += 2 + length
    return None


def _webp(data: bytes) -> ImageInfo | None:
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8X":
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
    elif chunk == b"VP8L":
        bits = int.from_bytes(data[21:25], "little")
        width, height = (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    elif chunk == b"VP8 ":
        width = int.from_bytes(data[26:28], "little") & 0x3FFF
        height = int.from_bytes(data[28:30], "little") & 0x3FFF
    else:
        return None
    return ImageInfo("image/webp", ".webp", width, height)


def inspect_image(data: bytes) -> ImageInfo:
    info = _png(data) or _jpeg(data) or _webp(data)
    if info is None:
        raise HTTPException(status_code=400, detail="Formato de imagem invalido. Use JPG, PNG ou WEBP.")
    if not (0 < info.width <= MAX_DIMENSION and 0 < info.height <= MAX_DIMENSION):
        raise HTTPException(status_code=400, detail="Dimensoes da imagem invalidas.")
    return info


def validate_variant(info: ImageInfo, variant: str) -> None:
    minimum = MIN_WIDTH[variant]
    if info.width < minimum:
        label = "computador" if variant == "desktop" else "celular"
        raise HTTPException(
            status_code=422,
            detail=(f"A imagem para {label} precisa ter ao menos {minimum}px de largura "
                    f"(recebida: {info.width}px)."),
        )


async def upload_banner_image(file: UploadFile, variant: str, now: datetime):
    """Return (storage_path, public_url, info, size) after storing the validated file."""
    storage = get_supabase_settings()
    data = await read_upload_bytes(file=file, max_bytes=settings.BANNER_IMAGE_MAX_BYTES)
    info = inspect_image(data)
    validate_variant(info, variant)

    folder = settings.SUPABASE_BANNER_FOLDER.strip("/") or "banners"
    path = f"{folder}/{now:%Y/%m}/{uuid4().hex}{info.extension}"
    headers = {
        "Authorization": f"Bearer {storage.key}", "apikey": storage.key,
        "Content-Type": info.content_type,
        # File names are unique per upload, so long-lived caching is safe.
        "cache-control": "max-age=31536000", "x-upsert": "false",
    }
    try:
        async with httpx.AsyncClient(timeout=storage.timeout) as client:
            response = await client.post(
                f"{storage.url}/storage/v1/object/{storage.bucket}/{path}", headers=headers, content=data)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Armazenamento de imagens indisponivel. Tente novamente.") from exc
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Falha ao enviar imagem para o armazenamento.")
    public_url = f"{storage.url}/storage/v1/object/public/{storage.bucket}/{path}"
    return path, public_url, info, len(data)


async def delete_banner_object(path: str) -> None:
    storage = get_supabase_settings()
    headers = {"Authorization": f"Bearer {storage.key}", "apikey": storage.key}
    try:
        async with httpx.AsyncClient(timeout=storage.timeout) as client:
            response = await client.delete(
                f"{storage.url}/storage/v1/object/{storage.bucket}/{path}", headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Armazenamento de imagens indisponivel. Tente novamente.") from exc
    # A missing object is already gone; anything else must keep the database row.
    if response.status_code >= 400 and response.status_code != 404:
        raise HTTPException(status_code=502, detail="Falha ao remover imagem do armazenamento.")
