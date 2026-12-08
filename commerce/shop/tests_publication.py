import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Product, Variant
from .publication import prepare_catalog, load_catalog


class PublicationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("publisher", "private@example.invalid", "secret")
        self.product = Product.objects.create(name="Public lure", slug="public-lure", category="hard",
                                              description="Public description")
        self.hidden = Product.objects.create(name="Unselected draft", slug="draft", category="gear",
                                             description="PRIVATE DRAFT")
        Variant.objects.create(product=self.product, sku="PRIVATE-SKU", colour="Silver", size="7 cm",
                               price="9.99", stock=42)
        Variant.objects.create(product=self.product, sku="PRIVATE-INACTIVE", colour="Hidden", size="9 cm",
                               price="5.00", active=False)

    def test_admin_export_selected_only_and_photo_import(self):
        with TemporaryDirectory() as temp, override_settings(MEDIA_ROOT=temp, DEBUG=True):
            directory = Path(temp)
            output = directory / "output"
            snapshot = directory / "published_catalog.json"
            data = BytesIO()
            Image.new("RGB", (32, 20)).save(data, "PNG", pnginfo=None)
            self.product.photo.save("private-filename.png", ContentFile(data.getvalue()))
            self.client.force_login(self.user)
            with patch("shop.publication.snapshot_path", return_value=snapshot):
                response = self.client.post(reverse("admin:shop_product_changelist"),
                                            {"action": "prepare_website_release",
                                             "_selected_action": [self.product.pk], "index": "0"})
            self.assertEqual(response.status_code, 302)
            text = snapshot.read_text()
            for private in ("private@example.invalid", "PRIVATE-SKU", "PRIVATE-INACTIVE",
                            "PRIVATE DRAFT", "private-filename", "9.99"):
                self.assertNotIn(private, text)
            record = json.loads(text)["products"][0]
            self.assertEqual(record["slug"], "public-lure")
            self.assertEqual(record["variants"], [{"colour": "Silver", "size": "7 cm"}])
            self.assertTrue(record["photo_webp"])
            # Import must not target the normal application database.
            with self.assertRaises(RuntimeError):
                load_catalog(snapshot, output)
            Variant.objects.filter(product=self.product).delete()
            self.product.delete()
            from django.conf import settings
            with override_settings(BOZ_BRAND_PREVIEW=True), patch.dict(settings.DATABASES["default"], {"NAME": ":memory:"}):
                load_catalog(snapshot, output)
            imported = Product.objects.get(slug="public-lure")
            self.assertTrue(imported.image_url.startswith("/catalog-images/"))
            file = output / imported.image_url.lstrip("/")
            self.assertTrue(file.is_file())
            with Image.open(file) as image:
                self.assertEqual(image.format, "WEBP")
            self.assertEqual(imported.variants.count(), 1)
            self.assertEqual(imported.variants.first().stock, 0)

    def test_incomplete_selection_does_not_overwrite_previous_release(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "published_catalog.json"
            prepare_catalog(Product.objects.filter(pk=self.product.pk), path)
            original = path.read_bytes()
            with self.assertRaises(ValueError):
                prepare_catalog(Product.objects.all(), path)
            self.assertEqual(path.read_bytes(), original)

    @override_settings(DEBUG=True)
    def test_non_superuser_cannot_export(self):
        staff = get_user_model().objects.create_user("staff", is_staff=True)
        from django.contrib.auth.models import Permission
        staff.user_permissions.add(Permission.objects.get(codename="change_product"))
        self.client.force_login(staff)
        response = self.client.get(reverse("admin:shop_product_changelist"))
        self.assertNotContains(response, "Prepare website release")
