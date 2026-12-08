from io import BytesIO
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from .models import Product, ProductAsset, Variant


@override_settings(ROOT_URLCONF="config.dynamic_urls", BOZ_DYNAMIC_PREVIEW=True,
                   BOZ_BRAND_PREVIEW=True, STORAGES={
                       "default": {"BACKEND": "shop.cloud_media.DatabasePhotoStorage"},
                       "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
                   })
class DynamicPreviewTests(TestCase):
    def test_database_photo_and_live_catalog(self):
        product = Product.objects.create(name="Cloud lure", slug="cloud-lure", category="hard",
                                         description="Live preview")
        Variant.objects.create(product=product, sku="CLOUD", colour="Silver", size="7 cm", price="5", stock=3)
        buffer = BytesIO()
        Image.new("RGB", (20, 20)).save(buffer, "PNG")
        product.photo.save("sample.png", ContentFile(buffer.getvalue()))
        self.assertTrue(ProductAsset.objects.filter(name=product.photo.name).exists())
        self.assertContains(self.client.get("/shop/"), "Cloud lure")
        self.assertEqual(self.client.get(product.photo.url)["Content-Type"], "image/webp")
        product.name = "New name"
        product.save()
        self.assertContains(self.client.get("/shop/"), "New name")
        product.active = False
        product.save()
        self.assertNotContains(self.client.get("/shop/"), "New name")
        self.assertEqual(self.client.get(product.photo.url).status_code, 404)
        for url in ["/account/register/", "/bag/", "/checkout/", "/payments/webhook/"]:
            self.assertEqual(self.client.get(url).status_code, 404)
        admin = get_user_model().objects.create_superuser("cloudadmin", password="test-password-123")
        self.client.force_login(admin)
        self.assertEqual(self.client.get(product.photo.url).status_code, 200)
        self.assertContains(self.client.get(reverse("admin:shop_product_changelist")), "Live catalog")
