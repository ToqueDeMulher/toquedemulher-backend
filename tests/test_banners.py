"""Homepage banner CMS: drafts, explicit publication, validated uploads and safe file removal."""
import struct
import zlib
from datetime import timedelta

import httpx
import pytest
from sqlmodel import Session, SQLModel, select

from app.core.settings import settings
from app.core.time import utc_now
from app.models.banner import BannerAsset
from app.services import banner_storage
from tests.test_auth import client, create_admin_token, create_logged_user, engine


@pytest.fixture(autouse=True)
def reset_database():
    SQLModel.metadata.drop_all(bind=engine)
    SQLModel.metadata.create_all(bind=engine)
    yield


@pytest.fixture
def storage(monkeypatch):
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://storage.example.test")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "test-storage-key")
    requests: list[httpx.Request] = []

    def handle(request):
        requests.append(request)
        return httpx.Response(200, json={"Key": "stored"})

    original = httpx.AsyncClient
    monkeypatch.setattr(banner_storage.httpx, "AsyncClient",
                        lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    return requests


def auth():
    return {"Authorization": f"Bearer {create_admin_token()}"}


def png(width, height):
    raw = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(1))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def webp_vp8x(width, height):
    payload = b"VP8X" + struct.pack("<I", 10) + b"\x00\x00\x00\x00"
    payload += (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    return b"RIFF" + struct.pack("<I", len(payload) + 4) + b"WEBP" + payload


def jpeg(width, height):
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x00" * 9 + sof + b"\xff\xd9"


def upload(headers, data, name="banner.png", variant="desktop", content_type="image/png"):
    return client.post("/api/v1/banners/admin/assets", headers=headers,
                       data={"variant": variant}, files={"file": (name, data, content_type)})


def slide(url, order=1, **extra):
    return {"title": "Novidades de verão", "subtitle": "Cores para o seu ritual",
            "button_label": "Ver coleção", "destination": "/categoria/maquiagem",
            "alt_text": "Batons e gloss em tons rosados", "desktop_image_url": url,
            "active": True, "sort_order": order, **extra}


def test_public_endpoint_keeps_storefront_fallback_before_first_publication():
    response = client.get("/api/v1/banners")
    assert response.status_code == 200
    assert response.json() == {"source": "fallback", "slides": []}
    assert response.headers["cache-control"] == "no-store"


def test_oversize_banner_is_rejected_before_contacting_storage(storage, monkeypatch):
    monkeypatch.setattr(settings, "BANNER_IMAGE_MAX_BYTES", 128)
    response = upload(auth(), png(1600, 600) + b"x" * 256)
    assert response.status_code == 413
    assert storage == []


@pytest.mark.parametrize("data,expected", [
    (png(1600, 600), ("image/png", 1600, 600)),
    (webp_vp8x(2400, 900), ("image/webp", 2400, 900)),
    (jpeg(1920, 720), ("image/jpeg", 1920, 720)),
])
def test_upload_detects_real_type_and_dimensions(storage, data, expected):
    response = upload(auth(), data, content_type="application/octet-stream")

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["content_type"], body["width"], body["height"]) == expected
    request = storage[0]
    assert request.url.path.startswith("/storage/v1/object/product-images/banners/")
    assert request.headers["content-type"] == expected[0]
    assert request.headers["x-upsert"] == "false"
    assert body["url"].startswith("https://storage.example.test/storage/v1/object/public/product-images/banners/")


def test_upload_rejects_disguised_small_and_oversized_files(storage, monkeypatch):
    headers = auth()
    assert upload(headers, b"<svg onload=alert(1)>", name="x.png").status_code == 400
    small = upload(headers, png(800, 300))
    assert small.status_code == 422 and "1200px" in small.json()["detail"]
    assert upload(headers, png(700, 900), variant="mobile").status_code == 201
    assert upload(headers, png(1600, 600), variant="tablet").status_code == 422
    monkeypatch.setattr(settings, "BANNER_IMAGE_MAX_BYTES", 64)
    assert upload(headers, png(1600, 600)).status_code == 413
    assert len(storage) == 1  # Only the valid mobile upload reached the storage.


def test_draft_publish_and_public_carousel(storage):
    headers = auth()
    desktop = upload(headers, png(1600, 600)).json()["url"]
    mobile = upload(headers, png(800, 1000), variant="mobile").json()["url"]
    second = upload(headers, png(1600, 600)).json()["url"]

    saved = client.put("/api/v1/banners/admin/draft", headers=headers, json={"slides": [
        slide(desktop, 1, mobile_image_url=mobile),
        slide(second, 2, title="Rascunho oculto", active=False),
    ]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["has_unpublished_changes"] is True
    assert client.get("/api/v1/banners").json()["source"] == "fallback"  # Saving never publishes.

    published = client.post("/api/v1/banners/admin/publish", headers=headers)
    assert published.status_code == 200
    next_draft = published.json()
    assert next_draft["status"] == "draft" and next_draft["has_unpublished_changes"] is False
    assert [item["banner_key"] for item in next_draft["slides"]] == [
        item["banner_key"] for item in next_draft["published"]["slides"]]

    public = client.get("/api/v1/banners").json()
    assert public["source"] == "published"
    assert [(item["title"], item["mobile_image_url"]) for item in public["slides"]] == [
        ("Novidades de verão", mobile)]


def test_discard_restores_published_slides(storage):
    headers = auth()
    url = upload(headers, png(1600, 600)).json()["url"]
    client.put("/api/v1/banners/admin/draft", headers=headers, json={"slides": [slide(url)]})
    client.post("/api/v1/banners/admin/publish", headers=headers)
    key = client.get("/api/v1/banners/admin/draft", headers=headers).json()["slides"][0]["banner_key"]

    client.put("/api/v1/banners/admin/draft", headers=headers, json={"slides": [
        slide(url, banner_key=key, title="Título alterado")]})
    discarded = client.post("/api/v1/banners/admin/discard", headers=headers).json()

    assert discarded["slides"][0]["title"] == "Novidades de verão"
    assert discarded["has_unpublished_changes"] is False


def test_draft_validation(storage):
    headers = auth()
    url = upload(headers, png(1600, 600)).json()["url"]
    mobile = upload(headers, png(800, 1000), variant="mobile").json()["url"]
    put = lambda slides: client.put("/api/v1/banners/admin/draft", headers=headers,
                                    json={"slides": slides})

    assert put([slide("https://evil.example/x.png")]).status_code == 422
    assert put([slide(mobile)]).status_code == 422  # Mobile file used as desktop image.
    assert put([slide(url, destination="https://evil.example")]).status_code == 422
    assert put([slide(url, destination="//evil.example")]).status_code == 422
    assert put([slide(url, title="   ")]).status_code == 422
    assert put([slide(url, 1), slide(url, 3)]).status_code == 422
    assert put([slide(url, order) for order in range(1, 10)]).status_code == 422
    assert put([slide(url, active=False)]).status_code == 200
    assert client.post("/api/v1/banners/admin/publish", headers=headers).status_code == 422


def test_files_in_use_are_never_deleted(storage):
    headers = auth()
    live = upload(headers, png(1600, 600)).json()
    orphan = upload(headers, png(1600, 600)).json()
    client.put("/api/v1/banners/admin/draft", headers=headers, json={"slides": [slide(live["url"])]})
    client.post("/api/v1/banners/admin/publish", headers=headers)
    client.put("/api/v1/banners/admin/draft", headers=headers, json={"slides": []})

    assert client.delete(f"/api/v1/banners/admin/assets/{live['id']}", headers=headers).status_code == 409
    listed = {item["id"]: item["in_use"] for item in
              client.get("/api/v1/banners/admin/assets", headers=headers).json()}
    assert listed == {live["id"]: True, orphan["id"]: False}

    # Fresh uploads are kept for an hour so an unsaved editor does not lose them.
    assert client.post("/api/v1/banners/admin/assets/cleanup", headers=headers).json() == {
        "deleted": 0, "kept_in_use": 1}
    with Session(engine) as session:
        for asset in session.exec(select(BannerAsset)).all():
            asset.created_at = utc_now() - timedelta(hours=2)
            session.add(asset)
        session.commit()
    assert client.post("/api/v1/banners/admin/assets/cleanup", headers=headers).json() == {
        "deleted": 1, "kept_in_use": 1}
    assert storage[-1].method == "DELETE" and storage[-1].url.path.endswith(orphan["url"].rsplit("/", 1)[1])


def test_admin_routes_require_an_administrator(storage):
    customer = {"Authorization": f"Bearer {create_logged_user()}"}
    routes = [("get", "/api/v1/banners/admin/draft"), ("put", "/api/v1/banners/admin/draft"),
              ("post", "/api/v1/banners/admin/publish"), ("post", "/api/v1/banners/admin/discard"),
              ("get", "/api/v1/banners/admin/assets"), ("post", "/api/v1/banners/admin/assets/cleanup")]
    for method, url in routes:
        assert getattr(client, method)(url).status_code == 401, url
        assert getattr(client, method)(url, headers=customer).status_code == 403, url
    assert upload(customer, png(1600, 600)).status_code == 403
    assert storage == []
