"""Private BOZ Studio admin. Public preview URLs never include this site."""
from django.contrib.admin import AdminSite
from django.contrib.admin.apps import AdminConfig
from django.urls import reverse


class BozAdminSite(AdminSite):
    site_header = "Boz / Studio"
    site_title = "BOZ Studio"
    index_title = "Overview"
    index_template = "admin/boz_index.html"

    def index(self, request, extra_context=None):
        from .models import Product, Variant, Order

        def allowed(model):
            return request.user.has_perm(f"shop.view_{model}") or request.user.has_perm(
                f"shop.change_{model}"
            )

        cards = []
        if allowed("product"):
            cards.append({
                "label": "Active products",
                "value": Product.objects.filter(active=True).count(),
                "url": reverse("admin:shop_product_changelist") + "?active__exact=1",
                "detail": "Manage collection",
            })
        if allowed("variant"):
            cards.extend([
                {
                    "label": "Low-stock variants",
                    "value": Variant.objects.filter(active=True, product__active=True,
                                                    stock__gt=0, stock__lte=5).count(),
                    "url": reverse("admin:shop_variant_changelist") + "?stock_level=low",
                    "detail": "1–5 units remaining",
                },
                {
                    "label": "Sold-out variants",
                    "value": Variant.objects.filter(active=True, product__active=True,
                                                    stock=0).count(),
                    "url": reverse("admin:shop_variant_changelist") + "?stock_level=out",
                    "detail": "Review inventory",
                },
            ])
        if allowed("order"):
            cards.append({
                "label": "Paid, awaiting shipment",
                "value": Order.objects.filter(status=Order.Status.PAID).count(),
                "url": reverse("admin:shop_order_changelist") + "?status__exact=paid",
                "detail": "Development orders",
            })
        return super().index(request, extra_context={**(extra_context or {}), "studio_cards": cards})


class BozAdminConfig(AdminConfig):
    default_site = "shop.admin_site.BozAdminSite"
