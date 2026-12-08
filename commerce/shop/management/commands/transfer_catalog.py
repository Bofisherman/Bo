"""One-time local catalog migration to an empty cloud database."""
from copy import deepcopy
from getpass import getpass
from uuid import uuid4
import dj_database_url
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from shop.cloud_media import encode_photo
from shop.models import Product, Variant, ProductAsset


def copy_catalog(source, target):
    if source == target:
        raise ValueError("Source and destination must differ.")
    with transaction.atomic(using=target):
        if Product.objects.using(target).exists():
            raise ValueError("Destination already has products. Nothing was overwritten.")
        count = 0
        for old in Product.objects.using(source).order_by("created", "pk"):
            photo_name = ""
            if old.photo:
                with old.photo.open("rb") as image:
                    data = encode_photo(image)
                photo_name = f"products/{uuid4().hex}.webp"
                ProductAsset.objects.using(target).create(name=photo_name, data=data)
            product = Product.objects.using(target).create(
                name=old.name, slug=old.slug, category=old.category, description=old.description,
                photo=photo_name, image_url=old.image_url, active=old.active)
            Variant.objects.using(target).bulk_create([
                Variant(product=product, sku=v.sku, colour=v.colour, size=v.size,
                        price=v.price, stock=v.stock, active=v.active)
                for v in old.variants.using(source).all()])
            count += 1
        return count


class Command(BaseCommand):
    help = "Copy local products, variants and photos into a new, empty PostgreSQL database. No users or orders."

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
            raise CommandError("Run this only from the local SQLite Studio.")
        url = getpass("Cloud PostgreSQL connection URL (hidden): ")
        try:
            target = deepcopy(connections.databases["default"])
            target.update(dj_database_url.parse(url, conn_max_age=0))
        except Exception:
            raise CommandError("Invalid connection URL.") from None
        if target["ENGINE"] != "django.db.backends.postgresql":
            raise CommandError("PostgreSQL is required.")
        target.setdefault("OPTIONS", {})["sslmode"] = "require"
        connections.databases["boz_cloud"] = target
        try:
            count = copy_catalog("default", "boz_cloud")
        except ValueError as exc:
            raise CommandError(str(exc)) from None
        except Exception:
            raise CommandError("Transfer failed. Verify the new database is migrated, credentials are correct, and photos are readable. No products were committed.") from None
        finally:
            connections["boz_cloud"].close()
        self.stdout.write(self.style.SUCCESS(f"Transferred {count} products with variants and photos."))
