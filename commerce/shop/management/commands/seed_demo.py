from django.core.management.base import BaseCommand, CommandError
from django.conf import settings
from shop.models import Product, Variant
from decimal import Decimal
class Command(BaseCommand):
    help = "Create fictional products for local development without overwriting inventory."
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Only run with DJANGO_DEBUG=1 on a development database.")
        data = [
            ("drift-shad", "DRIFT / Shad", "soft", "A versatile paddle-tail concept for predator fishing.", "7.90", "9 cm", ["Olive", "Pearl"]),
            ("current-minnow", "CURRENT / Minnow", "hard", "A streamlined hardbait concept for searching open water.", "14.90", "11 cm", ["Silver", "Perch"]),
            ("field-box", "FIELD / Tackle Box", "gear", "A compact concept box for everyday gear.", "19.90", "Medium", ["Graphite"]),
        ]
        for slug, name, category, desc, price, size, colours in data:
            product, _ = Product.objects.get_or_create(slug=slug, defaults={"name":name,"category":category,"description":desc})
            for idx, colour in enumerate(colours, 1):
                Variant.objects.get_or_create(sku=f"DEMO-{slug.upper()}-{idx}", defaults={"product":product,"colour":colour,"size":size,"price":Decimal(price),"stock":20})
        self.stdout.write(self.style.SUCCESS("Sample collection created."))
