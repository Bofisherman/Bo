"""One-time local catalog migration to an empty cloud database."""
from copy import deepcopy
from getpass import getpass
from uuid import uuid4
from urllib.parse import urlsplit
import dj_database_url
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from shop.cloud_media import encode_photo
from shop.models import Product, Variant, ProductAsset


def destination_config(url, expected_name):
    """Reject pasted-twice or legacy URLs before attempting a connection."""
    try:
        url = url.strip()
        parsed = urlsplit(url)
        if (url.count("postgresql://") + url.count("postgres://") != 1
                or parsed.scheme not in {"postgres", "postgresql"}
                or not parsed.hostname or not parsed.username):
            raise ValueError
        target = deepcopy(connections.databases["default"])
        target.update(dj_database_url.parse(url, conn_max_age=0))
    except Exception:
        raise CommandError("Invalid or duplicated connection URL. Copy the external URL once.") from None
    if target["ENGINE"] != "django.db.backends.postgresql":
        raise CommandError("PostgreSQL is required.")
    if target["NAME"] != expected_name:
        raise CommandError("Wrong destination database. Change only the database name at the end of the URL to the intended BOZ database.")
    target.setdefault("OPTIONS", {})["sslmode"] = "require"
    return target


def safe_failure(stage, exc):
    """Only disclose exception class and SQLSTATE; never connection details."""
    cause = exc.__cause__ or exc
    state = getattr(cause, "sqlstate", None)
    suffix = f"; SQLSTATE {state}" if isinstance(state, str) and len(state) == 5 and state.isalnum() else ""
    return CommandError(f"{stage} failed ({type(exc).__name__}{suffix}). No products were committed.")


def check_local_photos(source):
    products = Product.objects.using(source).order_by("pk")
    for product in products:
        if product.photo:
            try:
                with product.photo.open("rb") as image:
                    encode_photo(image)
            except FileNotFoundError:
                raise CommandError(f"Local product #{product.pk} has a missing photo file. Re-upload that photo in local Studio before retrying.") from None
            except Exception as exc:
                raise safe_failure(f"Local photo for product #{product.pk}", exc) from None
    return products.count()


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
                photo=photo_name, image_url=old.image_url, active=old.active, bestseller=old.bestseller)
            Variant.objects.using(target).bulk_create([
                Variant(product=product, sku=v.sku, colour=v.colour, size=v.size,
                        price=v.price, compare_at_price=v.compare_at_price, stock=v.stock, active=v.active)
                for v in old.variants.using(source).all()])
            count += 1
        return count


class Command(BaseCommand):
    help = "Copy local products, variants and photos into a new, empty PostgreSQL database. No users or orders."

    def add_arguments(self, parser):
        parser.add_argument("--check", action="store_true", help="Check local photos and remote database without copying.")
        parser.add_argument("--database-name", default="boz_commerce", help="Expected cloud database name.")

    def handle(self, *args, **options):
        if not settings.DEBUG or settings.DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
            raise CommandError("Run this only from the local SQLite Studio.")
        try:
            count = check_local_photos("default")
        except CommandError:
            raise
        except Exception as exc:
            raise safe_failure("Local catalog check", exc) from None
        self.stdout.write(f"Local catalog: {count} products; photo files readable.")
        url = getpass("Cloud PostgreSQL connection URL (hidden): ")
        target = destination_config(url, options["database_name"])
        connections.databases["boz_cloud"] = target
        stage = "Cloud connection"
        try:
            with connections["boz_cloud"].cursor() as cursor:
                cursor.execute("SELECT current_database()")
                if cursor.fetchone()[0] != options["database_name"]:
                    raise CommandError("Connected to an unexpected database.")
            self.stdout.write("Cloud connection successful.")
            stage = "Cloud table check"
            tables = set(connections["boz_cloud"].introspection.table_names())
            required = {model._meta.db_table for model in (Product, Variant, ProductAsset)}
            if not required <= tables:
                raise CommandError("Cloud shop tables are missing. Deploy the dynamic service and complete migrations first.")
            if Product.objects.using("boz_cloud").exists():
                raise CommandError("Destination already has products. Nothing was overwritten.")
            self.stdout.write("Cloud shop tables ready; catalog empty.")
            if options["check"]:
                self.stdout.write(self.style.SUCCESS("Preflight passed. No data written."))
                return
            stage = "Catalog copy"
            count = copy_catalog("default", "boz_cloud")
        except CommandError:
            raise
        except Exception as exc:
            raise safe_failure(stage, exc) from None
        finally:
            connections["boz_cloud"].close()
        self.stdout.write(self.style.SUCCESS(f"Transferred {count} products with variants and photos."))
