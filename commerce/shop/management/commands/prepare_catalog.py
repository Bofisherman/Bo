from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from shop.models import Product
from shop.publication import prepare_catalog


class Command(BaseCommand):
    help = "Prepare a replacement public preview collection from explicit product slugs."

    def add_arguments(self, parser):
        parser.add_argument("slugs", nargs="*")
        parser.add_argument("--empty", action="store_true", help="Prepare an empty public collection.")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Only prepare releases in the local development environment.")
        slugs = set(options["slugs"])
        if bool(slugs) == options["empty"]:
            raise CommandError("Specify product slugs, or --empty, but not both.")
        products = Product.objects.filter(slug__in=slugs)
        missing = slugs - set(products.values_list("slug", flat=True))
        if missing:
            raise CommandError("Unknown products: " + ", ".join(sorted(missing)))
        try:
            count = prepare_catalog(products)
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"Prepared {count} product(s). Review and commit published_catalog.json."))
