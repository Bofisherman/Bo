from io import BytesIO
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from .models import Product, ProductAsset, Variant, Order
from decimal import Decimal
from django.db import IntegrityError, transaction
from unittest.mock import patch


@override_settings(ROOT_URLCONF="config.dynamic_urls", BOZ_DYNAMIC_PREVIEW=True,
                   BOZ_BRAND_PREVIEW=False, SHOP_DEMO_PAYMENTS=False, STORAGES={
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
        for url in ["/account/register/", "/payments/webhook/"]:
            self.assertEqual(self.client.get(url).status_code, 404)
        admin = get_user_model().objects.create_superuser("cloudadmin", password="test-password-123")
        self.client.force_login(admin)
        self.assertEqual(self.client.get(product.photo.url).status_code, 200)
        self.assertContains(self.client.get(reverse("admin:shop_product_changelist")), "Live catalog")


    def test_curated_collections_and_safe_cart_preview(self):
        product = Product.objects.create(name="Field rod", slug="field-rod", category="rods",
                                         description="Rod", bestseller=True)
        variant = Variant.objects.create(product=product, sku="ROD", colour="Black", size="2 m",
                                         price=Decimal("25.00"), compare_at_price=Decimal("40.00"), stock=4)
        other = Product.objects.create(name="Field reel", slug="field-reel", category="reels", description="Reel")
        Variant.objects.create(product=other, sku="REEL", colour="Black", size="2500", price="30", stock=2)
        self.assertContains(self.client.get("/"), "Bestsellers")
        self.assertContains(self.client.get("/shop/?category=rods"), "Field rod")
        for collection in ("bestsellers", "sale"):
            response = self.client.get("/shop/?collection=" + collection)
            self.assertContains(response, "Field rod")
            self.assertNotContains(response, "Field reel")
            self.assertContains(response, "€25.00")
            self.assertContains(response, "€40.00")
        self.assertContains(self.client.get("/shop/field-rod/"), "Add to cart")
        self.assertRedirects(self.client.post("/bag/add/", {"variant": variant.pk, "quantity": 2}), "/bag/")
        self.assertContains(self.client.get("/bag/"), "€50.00")
        self.assertContains(self.client.get("/checkout/"), "No payment or personal details are collected")
        with patch("shop.views.reserve_order") as reserve, patch("shop.views.stripe.checkout.Session.create") as pay:
            self.assertEqual(self.client.post("/checkout/", {"email": "test@example.invalid"}).status_code, 405)
            reserve.assert_not_called()
            pay.assert_not_called()
        self.assertFalse(Order.objects.exists())
        variant.refresh_from_db()
        self.assertEqual(variant.stock, 4)
        self.assertRedirects(self.client.post(f"/bag/{variant.pk}/", {"quantity": 0}), "/bag/")
        self.assertContains(self.client.get("/bag/"), "Your cart is empty")
        self.assertEqual(self.client.get("/bag/add/").status_code, 405)

    def test_reference_price_must_exceed_current_price(self):
        product = Product.objects.create(name="Lure", slug="lure", category="hard", description="Lure")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Variant.objects.create(product=product, sku="INVALID", colour="Black", size="7 cm", price="10", compare_at_price="9", stock=1)

    def test_story_cover_admin_and_public_image(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import StoryCover
        self.assertEqual(self.client.get("/story-cover/").status_code, 404)
        self.assertContains(self.client.get("/"), "open-water.jpg")
        admin = get_user_model().objects.create_superuser("storyadmin", password="test-password-123")
        self.client.force_login(admin)
        url = reverse("admin:shop_storycover_add")
        self.assertContains(self.client.get(url), "never committed to GitHub")
        buffer = BytesIO()
        Image.new("RGB", (192, 108)).save(buffer, "PNG")
        import json
        header = json.dumps({"fields": [["_save", "Save"]], "filename": "real-photo.png"}).encode()
        response = self.client.post(url, len(header).to_bytes(4, "big") + header + buffer.getvalue(), content_type="application/octet-stream")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("redirect", response.json())
        self.assertEqual(StoryCover.objects.count(), 1)
        self.client.logout()
        self.assertContains(self.client.get("/"), "/story-cover/")
        response = self.client.get("/story-cover/")
        self.assertEqual(response["Content-Type"], "image/webp")
        self.assertEqual(Image.open(BytesIO(response.content)).size, (192, 108))
        self.assertEqual(self.client.get(url).status_code, 302)
