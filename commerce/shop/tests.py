from decimal import Decimal
from unittest.mock import patch
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from .models import Product, Variant, Order
from .services import reserve_order, settle_order, CartError

class ShopTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(name="Shad", slug="shad", category="soft", description="Demo")
        self.variant = Variant.objects.create(product=self.product, sku="T1", colour="Olive", size="9 cm", stock=3, price=Decimal("7.90"))
        self.address = {"name":"Test Person", "email":"test@example.invalid", "address":"Test 1", "postcode":"47051", "city":"Duisburg", "country":"DE"}
    def add(self, qty=1):
        return self.client.post(reverse("add"), {"variant":self.variant.pk, "quantity":qty})
    def test_pages(self):
        for url in ("/", "/shop/", "/shop/shad/", "/bag/"):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get("/shop/"), "Shad")
    def test_cart_and_quantity(self):
        self.assertRedirects(self.add(2), "/bag/")
        self.assertContains(self.client.get("/bag/"), "15.80")
        self.client.post(reverse("update", args=[self.variant.pk]), {"quantity":0})
        self.assertContains(self.client.get("/bag/"), "Your bag is empty")
    def test_reject_excess_and_negative(self):
        self.add(4); self.add(-1)
        self.assertEqual(self.client.session.get("cart", {}), {})
        self.assertEqual(self.client.post(reverse("add"), {"variant":"bad"}).status_code, 400)
    @override_settings(SHOP_DEMO_PAYMENTS=True, STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET="")
    def test_demo_checkout(self):
        self.add(2)
        response = self.client.post("/checkout/", self.address)
        order = Order.objects.get()
        self.assertRedirects(response, reverse("receipt", args=[order.pk]))
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 1)
        self.assertEqual(order.total, Decimal("20.70"))
        self.assertEqual(order.status, "paid")
        self.assertEqual(Client().get(reverse("receipt", args=[order.pk])).status_code, 404)
        self.assertEqual(self.client.session["cart"], {})
        self.assertRedirects(self.client.post("/checkout/", self.address), "/bag/")
        self.assertEqual(Order.objects.count(), 1)
    def test_reservation_atomic(self):
        with self.assertRaises(CartError):
            reserve_order({str(self.variant.pk):4}, self.address, "stripe")
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 3)
        self.assertFalse(Order.objects.exists())
    def test_duplicate_checkout_token_rolls_back_reservation(self):
        import uuid
        from django.db import IntegrityError
        token = uuid.uuid4()
        reserve_order({str(self.variant.pk):1}, self.address, "demo", token)
        with self.assertRaises(IntegrityError):
            reserve_order({str(self.variant.pk):1}, self.address, "demo", token)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 2)
        self.assertEqual(Order.objects.count(), 1)
    def test_expiry_idempotent(self):
        order = reserve_order({str(self.variant.pk):2}, self.address, "stripe")
        order.stripe_session = "cs_test_fake"
        order.save()
        for _ in range(2): settle_order(order.pk, order.stripe_session, False)
        self.variant.refresh_from_db(); order.refresh_from_db()
        self.assertEqual(self.variant.stock, 3)
        self.assertEqual(order.status, "cancelled")
    def test_payment_amount_and_idempotence(self):
        order = reserve_order({str(self.variant.pk):2}, self.address, "stripe")
        order.stripe_session = "cs_test_fake"; order.save()
        with self.assertRaises(CartError):
            settle_order(order.pk, order.stripe_session, True, 1, "eur")
        for _ in range(2): settle_order(order.pk, order.stripe_session, True, 2070, "eur")
        order.refresh_from_db(); self.variant.refresh_from_db()
        self.assertEqual(order.status, "paid")
        self.assertEqual(self.variant.stock, 1)
    def test_csrf_and_post_only(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get(reverse("add")).status_code, 405)
        self.assertEqual(client.post(reverse("add"), {"variant":self.variant.pk}).status_code, 403)
    @override_settings(SHOP_DEMO_PAYMENTS=False, STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET="")
    def test_payment_disabled(self):
        self.add()
        self.client.post("/checkout/", self.address)
        self.assertFalse(Order.objects.exists())
    @override_settings(STRIPE_SECRET_KEY="sk_test_fake", STRIPE_WEBHOOK_SECRET="whsec_fake")
    @patch("shop.views.stripe.checkout.Session.create")
    def test_stripe_session(self, create):
        create.return_value.id = "cs_test_mock"
        create.return_value.url = "https://checkout.stripe.com/test"
        self.add()
        response = self.client.post("/checkout/", self.address)
        self.assertEqual(response.url, create.return_value.url)
        order = Order.objects.get()
        self.assertEqual(order.status, "pending")
        self.assertEqual(order.stripe_session, "cs_test_mock")
        self.assertEqual(create.call_args.kwargs["line_items"][0]["price_data"]["unit_amount"], 790)
        self.assertEqual(self.client.post(reverse("webhook"), "bad", content_type="application/json").status_code, 400)

    def test_catalog_search_sort_and_category(self):
        other = Product.objects.create(name="Minnow", slug="minnow", category="hard", description="River")
        Variant.objects.create(product=other, sku="T2", colour="Silver", size="11 cm", stock=2, price=Decimal("14.90"))
        self.assertEqual(list(self.client.get("/shop/?q=minnow").context["products"]), [other])
        self.assertEqual(list(self.client.get("/shop/?category=soft").context["products"]), [self.product])
        self.assertEqual(list(self.client.get("/shop/?sort=price-desc").context["products"]), [other, self.product])
        self.assertEqual(list(self.client.get("/shop/?sort=price-asc").context["products"]), [self.product, other])
        self.assertEqual(self.client.get("/shop/?sort=invalid&category=invalid").context["sort"], "new")

    def test_sold_out_display(self):
        self.variant.stock = 0
        self.variant.save()
        self.assertContains(self.client.get("/shop/"), "Sold out")
        response = self.client.get("/shop/shad/")
        self.assertContains(response, "Sold out")
        self.assertNotContains(response, "Add to bag")

    def test_uploaded_product_photo_preferred(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            buffer = BytesIO()
            Image.new("RGB", (8, 8), "white").save(buffer, format="PNG")
            self.product.photo = SimpleUploadedFile("own-photo.png", buffer.getvalue(), content_type="image/png")
            self.product.image_url = "https://example.invalid/old.png"
            self.product.save()
            for address in ("/", "/shop/", "/shop/shad/"):
                response = self.client.get(address)
                self.assertContains(response, self.product.photo.url)
                self.assertNotContains(response, self.product.image_url)

    def test_home_editorial_assets(self):
        from django.contrib.staticfiles import finders
        response = self.client.get("/")
        for filename in ("open-water.jpg", "last-light.jpg", "bank-side.jpg"):
            relative = f"shop/photography/{filename}"
            self.assertTrue(finders.find(relative))
            self.assertContains(response, relative)

    def test_brand_identity(self):
        response = self.client.get("/")
        self.assertContains(response, "Boz — Born to cast")
        self.assertContains(response, "BORN TO CAST")
        self.assertContains(response, "<h1>Born to cast</h1>", html=True)
        self.assertContains(response, 'href="/shop/#q"')
        self.assertContains(response, 'id="collection"')
        self.assertContains(self.client.get("/shop/"), "Collection — Boz")
        self.assertContains(self.client.get("/admin/login/"), "Boz / Studio")
