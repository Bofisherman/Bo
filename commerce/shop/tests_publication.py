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

    @override_settings(DEBUG=True)
    def test_publish_page_requires_confirmation_and_local_superuser(self):
        self.client.force_login(self.user)
        url = reverse("admin:shop_product_publish")
        self.assertContains(self.client.get(url), "Publish to website")
        with patch("shop.admin.publish_catalog", return_value=(1, "a" * 40)) as publish:
            self.client.post(url, {"products": [self.product.pk]})
            publish.assert_not_called()
            response = self.client.post(url, {"products": [self.product.pk], "confirm": "yes"})
            self.assertEqual(response.status_code, 302)
            self.assertEqual(list(publish.call_args.args[0]), [self.product])
            self.assertEqual(self.client.post(url, {"products": [self.product.pk], "confirm": "yes"},
                                              REMOTE_ADDR="192.0.2.1").status_code, 403)
        staff = get_user_model().objects.create_user("another-staff", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code, 403)

    @override_settings(DEBUG=True)
    def test_real_git_release_only_pushes_snapshot_and_rejects_unrelated_commits(self):
        import subprocess
        from .git_publish import publish_catalog, PublishError, BRANCH, CATALOG

        def run(path, *args):
            return subprocess.check_output(["git", *args], cwd=path, text=True,
                                           stderr=subprocess.STDOUT).strip()

        with TemporaryDirectory() as temp:
            parent = Path(temp)
            remote = parent / "remote.git"
            root = parent / "repo"
            root.mkdir()
            (root / "commerce").mkdir()
            run(parent, "init", "--bare", str(remote))
            run(root, "init", "-b", BRANCH)
            run(root, "config", "user.email", "test@example.invalid")
            run(root, "config", "user.name", "BOZ test")
            (root / "code.txt").write_text("Original")
            run(root, "add", "code.txt")
            run(root, "commit", "-m", "Initial")
            run(root, "remote", "add", "origin", str(remote))
            run(root, "push", "origin", BRANCH)
            with override_settings(BASE_DIR=root / "commerce"), patch(
                    "shop.git_publish.REMOTES", {str(remote).lower().removesuffix(".git")}):
                selected = Product.objects.filter(pk=self.product.pk)
                count, sha = publish_catalog(selected)
                self.assertEqual(count, 1)
                self.assertEqual(run(root, "rev-parse", "HEAD"), sha)
                self.assertEqual(run(remote, "rev-parse", BRANCH), sha)
                self.assertEqual(run(root, "diff-tree", "--no-commit-id", "--name-only", "-r", sha), CATALOG)
                self.assertEqual(publish_catalog(selected), (1, sha))
                (root / "code.txt").write_text("Unrelated change")
                run(root, "add", "code.txt")
                with self.assertRaises(PublishError):
                    publish_catalog(selected)
                run(root, "commit", "-m", "Unrelated")
                with self.assertRaises(PublishError):
                    publish_catalog(selected)
                self.assertEqual(run(remote, "rev-parse", BRANCH), sha)
