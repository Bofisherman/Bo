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
        self.assertContains(self.client.get("/bag/"), "Your cart is empty")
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
        self.assertEqual([p.slug for p in self.client.get("/shop/?q=minnow").context["products"]], [p.slug for p in [other]])
        self.assertEqual([p.slug for p in self.client.get("/shop/?category=soft").context["products"]], [p.slug for p in [self.product]])
        self.assertEqual([p.slug for p in self.client.get("/shop/?sort=price-desc").context["products"]], [p.slug for p in [other, self.product]])
        self.assertEqual([p.slug for p in self.client.get("/shop/?sort=price-asc").context["products"]], [p.slug for p in [self.product, other]])
        self.assertEqual(self.client.get("/shop/?sort=invalid&category=invalid").context["sort"], "new")

    def test_sold_out_display(self):
        self.variant.stock = 0
        self.variant.save()
        self.assertContains(self.client.get("/shop/"), "Sold out")
        response = self.client.get("/shop/shad/")
        self.assertContains(response, "Sold out")
        self.assertNotContains(response, "Add to cart")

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
        for filename in ("ocean-hero.webp", "open-water.jpg", "bank-side.jpg"):
            relative = f"shop/photography/{filename}"
            self.assertTrue(finders.find(relative))
            self.assertContains(response, relative)

    def test_ocean_hero_motion_is_optional(self):
        from django.contrib.staticfiles import finders
        response = self.client.get("/")
        self.assertContains(response, 'class="hero hero-ocean"')
        self.assertContains(response, 'class="ocean-wordmark"')
        self.assertContains(response, 'href="#collection"')
        self.assertContains(response, 'type="button" hidden aria-pressed="false"')
        self.assertContains(response, "shop/ocean-motion.js")
        self.assertTrue(finders.find("shop/ocean-motion.js"))

    def test_brand_identity(self):
        response = self.client.get("/")
        self.assertContains(response, "Boz — Born to cast")
        self.assertContains(response, "BORN TO CAST")
        self.assertContains(response, "<h1>Born to cast</h1>", html=True)
        self.assertContains(response, 'href="/shop/#q"')
        self.assertContains(response, 'id="collection"')
        self.assertContains(self.client.get("/shop/"), "Collection — Boz")
        self.assertContains(self.client.get("/admin/login/"), "Boz / Studio")

    def _registration_link(self, email):
        import re
        from django.core import mail
        response = self.client.post("/account/register/", {"email": email})
        self.assertRedirects(response, "/account/check-email/")
        return re.search(r"/account/verify/[A-Za-z0-9_-]+/", mail.outbox[-1].body).group()

    def test_customer_registration_login_logout(self):
        from django.contrib.auth import get_user_model
        password = "My-Test-Passphrase-867!"
        self.assertRedirects(self.client.get("/account/"), "/account/login/?next=/account/")
        self.assertContains(self.client.get("/account/register/"), "Join BOZ")
        link = self._registration_link("Angler@example.invalid")
        self.assertFalse(get_user_model().objects.filter(email="angler@example.invalid").exists())
        self.assertContains(self.client.get(link), "Make it yours")
        response = self.client.post(link, {"username": "angler", "password1": password, "password2": password})
        self.assertRedirects(response, "/account/")
        user = get_user_model().objects.get(username="angler")
        self.assertTrue(user.check_password(password))
        self.assertEqual(user.verified_email.email_key, "angler@example.invalid")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertContains(self.client.get("/account/"), "Hello, angler")
        self.assertEqual(self.client.get("/account/logout/").status_code, 405)
        self.assertRedirects(self.client.post("/account/logout/"), "/")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(link).status_code, 400)
        self.assertContains(self.client.post("/account/login/", {"username": "angler", "password": "wrong"}), "Please enter a correct username and password")
        self.assertRedirects(self.client.post("/account/login/", {"username": "angler", "password": password, "next": "https://example.invalid/"}), "/account/")
        self.assertRedirects(self.client.post("/account/password/", {
            "old_password": password, "new_password1": "Another-Passphrase-951!", "new_password2": "Another-Passphrase-951!",
        }), "/account/")
        user.refresh_from_db()
        self.assertTrue(user.check_password("Another-Passphrase-951!"))

    def test_unverified_and_changed_email_cannot_login_but_staff_can(self):
        from django.contrib.auth import get_user_model
        from .models import VerifiedEmail
        from django.contrib.auth import authenticate
        user = get_user_model().objects.create_user("unverified", email="other@example.invalid", password="Test-password-864!")
        staff = get_user_model().objects.create_superuser("staff", email="staff@example.invalid", password="Test-password-864!")
        self.assertIsNone(authenticate(username=user.username, password="Test-password-864!"))
        self.assertEqual(authenticate(username=staff.username, password="Test-password-864!"), staff)
        VerifiedEmail.objects.create(user=user, email_key=user.email)
        self.assertEqual(authenticate(username=user.username, password="Test-password-864!"), user)
        self.client.force_login(user)
        user.email = "changed@example.invalid"
        user.save(update_fields=["email"])
        self.assertIsNone(authenticate(username=user.username, password="Test-password-864!"))
        self.assertRedirects(self.client.get("/account/"), "/account/login/?next=/account/")

    def test_duplicate_expired_and_invalid_verification(self):
        from django.core import mail
        from django.utils import timezone
        from .models import EmailChallenge, VerifiedEmail
        from datetime import timedelta
        link = self._registration_link("a@example.invalid")
        self.client.post("/account/register/", {"email": "A@example.invalid"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.client.get("/account/verify/fake-token/").status_code, 400)
        EmailChallenge.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.post(link, {"username":"fake","password1":"Test-password-864!","password2":"Test-password-864!"}).status_code, 400)
        self.assertFalse(VerifiedEmail.objects.exists())
        EmailChallenge.objects.update(sent_at=timezone.now() - timedelta(minutes=3))
        new_link = self._registration_link("a@example.invalid")
        self.assertNotEqual(link, new_link)
        self.assertRedirects(self.client.post(new_link, {"username":"real","password1":"Test-password-864!","password2":"Test-password-864!"}), "/account/")
        self.client.post("/account/logout/")
        before = len(mail.outbox)
        self.assertRedirects(self.client.post("/account/register/", {"email":"A@example.invalid"}), "/account/check-email/")
        self.assertEqual(len(mail.outbox), before)
        self.assertEqual(self.client.get(new_link).status_code, 400)
        self.assertEqual(VerifiedEmail.objects.count(), 1)

    @override_settings(SHOP_REGISTRATION_ENABLED=False)
    def test_registration_disabled_without_mail_configuration(self):
        self.assertEqual(self.client.get("/account/register/").status_code, 503)
        self.assertEqual(self.client.post("/account/register/", {"email":"test@example.invalid"}).status_code, 503)

    def test_registration_validation_and_csrf(self):
        from django.contrib.auth import get_user_model
        response = self.client.post("/account/register/", {
            "username": "angler", "email": "invalid", "password1": "123", "password2": "123",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username="angler").exists())
        client = Client(enforce_csrf_checks=True)
        for url in ("/account/register/", "/account/login/", "/account/logout/", "/account/verify/fake/"):
            self.assertEqual(client.post(url, {}).status_code, 403)

    @override_settings(SHOP_DEMO_PAYMENTS=True, STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET="")
    def test_account_order_isolation_and_cart_survives_login(self):
        from django.contrib.auth import get_user_model
        owner = get_user_model().objects.create_user("owner", email="same@example.invalid", password="Test-password-864!")
        other = get_user_model().objects.create_user("other", email="other@example.invalid", password="Test-password-864!")
        from .models import VerifiedEmail
        VerifiedEmail.objects.create(user=owner, email_key=owner.email)
        VerifiedEmail.objects.create(user=other, email_key=other.email)
        self.add()
        self.client.post("/account/login/", {"username": "owner", "password": "Test-password-864!"})
        self.assertEqual(self.client.session["cart"], {str(self.variant.pk): 1})
        self.assertContains(self.client.get("/checkout/"), owner.email)
        self.client.post("/checkout/", self.address)
        order = Order.objects.get()
        self.assertEqual(order.customer, owner)
        receipt_url = reverse("receipt", args=[order.pk])
        self.assertContains(self.client.get("/account/"), receipt_url)
        self.assertEqual(self.client.get(receipt_url).status_code, 200)
        other_client = Client()
        other_client.force_login(other)
        self.assertNotContains(other_client.get("/account/"), receipt_url)
        self.assertEqual(other_client.get(receipt_url).status_code, 404)
        self.assertEqual(Client().get(receipt_url).status_code, 404)
        self.client.post("/account/logout/")
        self.client.force_login(owner)
        self.assertEqual(self.client.get(receipt_url).status_code, 200)

    def test_email_delivery_failure_does_not_create_account_or_challenge(self):
        from django.contrib.auth import get_user_model
        from .models import EmailChallenge
        with patch("shop.accounts.send_mail", side_effect=RuntimeError("Mail unavailable")):
            response = self.client.post("/account/register/", {"email": "fake@example.invalid"})
        self.assertEqual(response.status_code, 503)
        self.assertFalse(EmailChallenge.objects.exists())
        self.assertFalse(get_user_model().objects.exists())

    def test_registration_ignores_preselected_password_and_token_is_hashed(self):
        from django.contrib.auth import get_user_model
        from django.core import mail
        from .models import EmailChallenge
        import hashlib, re
        registration = self.client.post("/account/register/", {
            "email":"victim@example.invalid", "username":"attacker",
            "password1":"Attacker-password-123!", "password2":"Attacker-password-123!",
        })
        self.assertRedirects(registration, "/account/check-email/")
        self.assertFalse(get_user_model().objects.exists())
        token = re.search(r"/account/verify/([A-Za-z0-9_-]+)/", mail.outbox[-1].body).group(1)
        self.assertEqual(EmailChallenge.objects.get().token_digest, hashlib.sha256(token.encode()).hexdigest())
        response = self.client.get(reverse("verify_email", args=[token]))
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(get_user_model().objects.exists())


class CatalogBoundaryTests(TestCase):
    def test_provider_contract_and_inactive_records(self):
        from .catalog import get_catalog, ProductDisplay, VariantDisplay
        product = Product.objects.create(name="Field lure", slug="field-lure",
                                         category="hard", description="River")
        Variant.objects.create(product=product, sku="H1", colour="Silver",
                               size="10 cm", price=Decimal("12.50"), stock=0)
        Variant.objects.create(product=product, sku="H2", colour="Black",
                               size="12 cm", price=Decimal("15.00"), stock=2)
        Variant.objects.create(product=product, sku="H3", colour="White",
                               size="8 cm", price=Decimal("1.00"), stock=2, active=False)
        provider = get_catalog()
        records = provider.list_products()
        self.assertEqual(len(records), 1)
        self.assertIsInstance(records[0], ProductDisplay)
        self.assertEqual(records[0].from_price, Decimal("12.50"))
        self.assertTrue(records[0].in_stock)
        detail = provider.detail("field-lure")
        self.assertEqual(detail.product, records[0])
        self.assertEqual([v.sku for v in detail.variants], ["H1", "H2"])
        self.assertTrue(all(isinstance(v, VariantDisplay) for v in detail.variants))
        self.assertEqual([v.available for v in detail.variants], [False, True])
        product.active = False
        product.save()
        self.assertEqual(provider.list_products(), [])
        self.assertIsNone(provider.detail("field-lure"))


class StudioAdminTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        self.User = get_user_model()
        self.admin = self.User.objects.create_superuser("studio-admin", "admin@example.invalid", "Test-password-123!")
        self.product = Product.objects.create(name="Test product", slug="studio-product",
                                              category="hard", description="Local sample")
        Variant.objects.create(product=self.product, sku="STUDIO-L", colour="Silver", size="7 cm",
                               stock=3, price=Decimal("5.00"))
        Variant.objects.create(product=self.product, sku="STUDIO-O", colour="Black", size="8 cm",
                               stock=0, price=Decimal("6.00"))

    def test_admin_guard_and_dashboard(self):
        self.assertRedirects(self.client.get("/admin/"), "/admin/login/?next=/admin/")
        self.client.force_login(self.admin)
        response = self.client.get("/admin/")
        self.assertContains(response, "Collection control")
        cards = {card["label"]: card["value"] for card in response.context["studio_cards"]}
        self.assertEqual(cards, {"Active products": 1, "Low-stock variants": 1,
                                 "Sold-out variants": 1, "Paid, awaiting shipment": 0})
        for card in response.context["studio_cards"]:
            self.assertEqual(self.client.get(card["url"]).status_code, 200)
        self.assertContains(self.client.get("/admin/shop/product/"), "Active variants")
        self.assertEqual(self.client.get("/admin/shop/product/add/").status_code, 200)
        result = self.client.get("/admin/shop/variant/?stock_level=low").context["cl"].result_list
        self.assertEqual([v.sku for v in result], ["STUDIO-L"])

    def test_staff_metrics_respect_model_permissions(self):
        from django.contrib.auth.models import Permission
        staff = self.User.objects.create_user("restricted", password="Test-password-123!", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_product", content_type__app_label="shop"))
        self.client.force_login(staff)
        response = self.client.get("/admin/")
        self.assertEqual([c["label"] for c in response.context["studio_cards"]], ["Active products"])
        self.assertEqual(self.client.get("/admin/shop/order/").status_code, 403)

    def test_customer_not_staff_cannot_view_studio(self):
        from .models import VerifiedEmail
        customer = self.User.objects.create_user("studio-customer", email="customer@example.invalid",
                                                password="Test-password-123!")
        VerifiedEmail.objects.create(user=customer, email_key=customer.email)
        self.client.force_login(customer)
        self.assertRedirects(self.client.get("/admin/"), "/admin/login/?next=/admin/")

    def test_one_step_product_photo_and_variant_save(self):
        import json
        import re
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from PIL import Image

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        url = reverse("admin:shop_product_add")
        add = client.get(url)
        self.assertContains(add, "studio-photo.js")
        self.assertNotContains(add, "Upload photo separately")
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"',
                          add.content.decode()).group(1)
        fields = {"csrfmiddlewaretoken": token, "name": "Photo test", "slug": "photo-test",
                  "category": "hard", "description": "Test", "active": "on",
                  "variants-TOTAL_FORMS": "1", "variants-INITIAL_FORMS": "0",
                  "variants-MIN_NUM_FORMS": "0", "variants-MAX_NUM_FORMS": "1000",
                  "variants-0-sku": "ONE-STEP", "variants-0-colour": "Blue",
                  "variants-0-size": "7 cm", "variants-0-price": "5.00",
                  "variants-0-stock": "3", "variants-0-active": "on", "_save": "Save"}
        buffer = BytesIO()
        Image.new("RGB", (12, 12)).save(buffer, format="PNG")
        data = buffer.getvalue()

        def envelope(values, image=data, filename="photo.png"):
            header = json.dumps({"fields": list(values.items()), "filename": filename}).encode()
            return len(header).to_bytes(4, "big") + header + image

        def save(path, values, image=data, csrf=token, filename="photo.png"):
            kwargs = {"HTTP_X_CSRFTOKEN": csrf} if csrf else {}
            return client.post(path, envelope(values, image, filename),
                               content_type="application/octet-stream", **kwargs)

        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            self.assertEqual(save(url, fields, csrf=None).status_code, 403)
            self.assertEqual(save(url, fields, b"not an image").status_code, 400)
            self.assertEqual(save(url, fields, filename="..").status_code, 400)
            invalid = save(url, {**fields, "variants-0-price": "bad"})
            self.assertEqual(invalid.status_code, 400)
            self.assertTrue(invalid.json()["errors"])
            self.assertFalse(Product.objects.filter(slug="photo-test").exists())
            self.assertEqual(list(__import__("pathlib").Path(directory).iterdir()), [])
            response = save(url, fields)
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["redirect"], reverse("admin:shop_product_changelist"))
            product = Product.objects.get(slug="photo-test")
            variant = product.variants.get(sku="ONE-STEP")
            self.assertEqual(variant.stock, 3)
            self.assertTrue(product.photo.name.endswith(".png"))
            self.assertEqual(product.photo.read(), data)
            product.photo.close()
            change_url = reverse("admin:shop_product_change", args=[product.pk])
            self.assertContains(client.get(reverse("admin:shop_product_changelist")), change_url)
            updated = {**fields, "name": "Updated photo test", "variants-INITIAL_FORMS": "1",
                       "variants-0-id": str(variant.pk), "variants-0-product": str(product.pk),
                       "variants-0-stock": "9"}
            updated.pop("_save")
            updated["_continue"] = "Save and continue editing"
            response = save(change_url, updated, filename="replacement.png")
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["redirect"], change_url)
            product.refresh_from_db()
            variant.refresh_from_db()
            self.assertEqual(product.name, "Updated photo test")
            self.assertIn("replacement", product.photo.name)
            self.assertEqual(variant.stock, 9)
            self.assertEqual(product.variants.count(), 1)
            staff = self.User.objects.create_user("read-only", password="Test-pass-123!", is_staff=True)
            other = Client(enforce_csrf_checks=True)
            other.force_login(staff)
            other.get("/admin/")
            self.assertEqual(other.post(change_url, envelope(updated),
                                        content_type="application/octet-stream",
                                        HTTP_X_CSRFTOKEN=other.cookies["csrftoken"].value).status_code, 403)
