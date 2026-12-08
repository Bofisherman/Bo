from unittest.mock import Mock, patch
from django.core.management.base import CommandError
from django.db import OperationalError
from django.test import SimpleTestCase
from .management.commands.transfer_catalog import (
    check_local_photos, destination_config, safe_failure,
)


class TransferSafetyTests(SimpleTestCase):
    def test_correct_database(self):
        target = destination_config(
            "postgresql://user:example@db.example/boz_commerce", "boz_commerce"
        )
        self.assertEqual(target["NAME"], "boz_commerce")
        self.assertEqual(target["OPTIONS"]["sslmode"], "require")

    def test_reject_legacy_database(self):
        with self.assertRaisesMessage(CommandError, "Wrong destination database"):
            destination_config(
                "postgresql://user:example@db.example/legacy", "boz_commerce"
            )

    def test_reject_duplicate_and_hide_password(self):
        url = "postgresql://user:example@db.example/boz_commerce"
        with self.assertRaises(CommandError) as ctx:
            destination_config(url + url, "boz_commerce")
        self.assertIn("duplicated", str(ctx.exception))
        self.assertNotIn("example", str(ctx.exception))

    def test_safe_failure_omits_connection_error(self):
        err = safe_failure("Cloud connection", OperationalError("secret password"))
        self.assertIn("OperationalError", str(err))
        self.assertNotIn("secret", str(err))

    @patch("shop.management.commands.transfer_catalog.Product")
    def test_missing_photo_identifies_local_product(self, model):
        product = Mock(pk=42)
        product.photo.open.side_effect = FileNotFoundError("private/path")
        model.objects.using.return_value.order_by.return_value = [product]
        with self.assertRaisesMessage(CommandError, "product #42") as ctx:
            check_local_photos("default")
        self.assertNotIn("private/path", str(ctx.exception))
