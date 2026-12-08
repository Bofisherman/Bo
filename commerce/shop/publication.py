"""Explicit public catalog snapshots. Never serialize accounts, orders or the DB."""
import base64
import hashlib
import json
import os
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.conf import settings
from django.db import transaction
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Product, Variant


def snapshot_path():
    return settings.BASE_DIR / "published_catalog.json"


def prepare_catalog(queryset, destination=None):
    """Replace the local release file with only the selected, active products."""
    destination = Path(destination or snapshot_path())
    products = []
    for product in queryset.order_by("created", "pk"):
        if not product.active:
            raise ValueError(f"{product.name}: activate this product before publishing.")
        variants = list(product.variants.filter(active=True).order_by("pk"))
        if not variants:
            raise ValueError(f"{product.name}: add an active variant before publishing.")
        record = {"name": product.name, "slug": product.slug, "category": product.category,
                  "description": product.description, "variants": [
                      {"colour": v.colour, "size": v.size} for v in variants
                  ]}
        if product.photo:
            try:
                with product.photo.open("rb") as source, Image.open(source) as image:
                    if image.width * image.height > 40_000_000:
                        raise ValueError("Image dimensions are too large.")
                    image = ImageOps.exif_transpose(image)
                    image.thumbnail((1800, 1800))
                    image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                    data = BytesIO()
                    # Re-encode to remove original metadata and file names.
                    image.save(data, "WEBP", quality=86, method=4)
                    record["photo_webp"] = base64.b64encode(data.getvalue()).decode("ascii")
            except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
                raise ValueError(f"{product.name}: photo cannot be read. Choose a valid image.") from exc
        products.append(record)
    payload = json.dumps({"version": 1, "products": products}, ensure_ascii=False, indent=2) + "\n"
    # Atomic replacement; invalid product/failed photo never destroys the previous release.
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent,
                                prefix=".boz-catalog-", delete=False) as handle:
            temp = Path(handle.name)
            handle.write(payload)
        os.replace(temp, destination)
    finally:
        if temp and temp.exists():
            temp.unlink()
    return len(products)


@transaction.atomic
def load_catalog(source, output):
    """Import into the isolated in-memory build database; copy only public images."""
    if settings.DATABASES["default"]["NAME"] != ":memory:" or not getattr(settings, "BOZ_BRAND_PREVIEW", False):
        raise RuntimeError("Catalog import is restricted to the isolated preview builder.")
    payload = json.loads(Path(source).read_text(encoding="utf-8"))
    if payload["version"] != 1:
        raise ValueError("Unsupported published catalog version.")
    for record in payload["products"]:
        image_url = ""
        if record.get("photo_webp"):
            data = base64.b64decode(record["photo_webp"], validate=True)
            with Image.open(BytesIO(data)) as image:
                if image.format != "WEBP":
                    raise ValueError("Published photo is not WebP.")
                image.verify()
            filename = hashlib.sha256(data).hexdigest() + ".webp"
            path = Path(output) / "catalog-images" / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            image_url = "/catalog-images/" + filename
        product = Product(name=record["name"], slug=record["slug"], category=record["category"],
                          description=record["description"], image_url=image_url, active=True)
        product.full_clean(exclude=["image_url"])
        product.save()
        for index, entry in enumerate(record["variants"], 1):
            # Public pages display colour/size only. No actual stock, SKU or price exported.
            variant = Variant(product=product, sku=f"PREVIEW-{product.pk}-{index}",
                              colour=entry["colour"], size=entry["size"], price="1.00", stock=0)
            variant.full_clean()
            variant.save()
