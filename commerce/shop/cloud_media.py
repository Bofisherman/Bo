"""Small development-catalog media stored in the persistent database."""
from io import BytesIO
from uuid import uuid4
from PIL import Image, ImageOps
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.urls import reverse


def encode_photo(source):
    with Image.open(source) as image:
        if image.format not in {"JPEG", "PNG", "WEBP"} or image.width * image.height > 40_000_000:
            raise ValueError("Unsupported image or dimensions.")
        image = ImageOps.exif_transpose(image)
        image.thumbnail((1800, 1800))
        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
        buffer = BytesIO()
        image.save(buffer, "WEBP", quality=85, method=4)
        return buffer.getvalue()


class DatabasePhotoStorage(Storage):
    def _save(self, name, content):
        from .models import ProductAsset
        data = encode_photo(content)
        name = f"products/{uuid4().hex}.webp"
        ProductAsset.objects.create(name=name, data=data)
        return name

    def _open(self, name, mode="rb"):
        from .models import ProductAsset
        try:
            return ContentFile(bytes(ProductAsset.objects.get(name=name).data), name=name)
        except ProductAsset.DoesNotExist as exc:
            raise FileNotFoundError(name) from exc

    def exists(self, name):
        from .models import ProductAsset
        return ProductAsset.objects.filter(name=name).exists()

    def delete(self, name):
        from .models import ProductAsset
        ProductAsset.objects.filter(name=name).delete()

    def size(self, name):
        from .models import ProductAsset
        return len(ProductAsset.objects.get(name=name).data)

    def url(self, name):
        return reverse("cloud_photo", kwargs={"name": name})
