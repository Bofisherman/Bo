"""Storefront read-model boundary, independent of Django models in templates.

Local catalog is the only configured provider. A future Shopify implementation
must return these display records and use its own purchase/cart/account flows.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from django.db.models import Exists, F, Min, OuterRef, Q, Subquery

from .models import Product, Variant


@dataclass(frozen=True)
class ProductDisplay:
    slug: str
    name: str
    category: str
    category_label: str
    description: str
    image_url: str
    illustration: str
    from_price: Decimal | None
    in_stock: bool
    bestseller: bool = False
    on_sale: bool = False
    compare_at_price: Decimal | None = None


@dataclass(frozen=True)
class VariantDisplay:
    reference: str
    sku: str
    colour: str
    size: str
    price: Decimal
    available: bool
    compare_at_price: Decimal | None = None


@dataclass(frozen=True)
class ProductDetail:
    product: ProductDisplay
    variants: tuple[VariantDisplay, ...]


class CatalogProvider(Protocol):
    categories: tuple[tuple[str, str], ...]

    def list_products(self, *, category: str = "", query: str = "",
                      sort: str = "new", limit: int | None = None, collection: str = "") -> list[ProductDisplay]: ...

    def detail(self, slug: str) -> ProductDetail | None: ...


SORT_ORDERS = {
    "new": ("-created", "pk"),
    "price-asc": ("from_price", "pk"),
    "price-desc": ("-from_price", "pk"),
}


class LocalCatalog:
    categories = tuple(Product.Category.choices)

    @staticmethod
    def _display(product, *, from_price, in_stock, on_sale=False, compare_at_price=None):
        return ProductDisplay(
            slug=product.slug, name=product.name, category=product.category,
            category_label=product.get_category_display(),
            description=product.description,
            image_url=product.photo.url if product.photo else product.image_url,
            illustration=product.illustration, from_price=from_price, in_stock=in_stock,
            bestseller=product.bestseller, on_sale=on_sale, compare_at_price=compare_at_price,
        )

    def list_products(self, *, category="", query="", sort="new", limit=None, collection=""):
        active_variants = Variant.objects.filter(product_id=OuterRef("pk"), active=True)
        cheapest = active_variants.order_by("price", "sku")
        products = Product.objects.filter(active=True, variants__active=True).annotate(
            from_price=Min("variants__price", filter=Q(variants__active=True)),
            reference_price=Subquery(cheapest.values("compare_at_price")[:1]),
            on_sale=Exists(active_variants.filter(compare_at_price__gt=F("price"))),
            in_stock=Exists(Variant.objects.filter(
                product_id=OuterRef("pk"), active=True, stock__gt=0)),
        )
        if category in dict(self.categories):
            products = products.filter(category=category)
        if collection == "bestsellers":
            products = products.filter(bestseller=True)
        elif collection == "sale":
            products = products.filter(on_sale=True)
        if query:
            products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))
        products = products.order_by(*SORT_ORDERS.get(sort, SORT_ORDERS["new"]))
        if limit is not None:
            products = products[:limit]
        return [self._display(p, from_price=p.from_price, in_stock=p.in_stock, on_sale=p.on_sale, compare_at_price=p.reference_price) for p in products]

    def detail(self, slug):
        product = Product.objects.filter(slug=slug, active=True).first()
        if product is None:
            return None
        rows = list(product.variants.filter(active=True).order_by("price", "sku"))
        variants = tuple(VariantDisplay(
            reference=str(v.pk), sku=v.sku, colour=v.colour, size=v.size,
            price=v.price, available=v.stock > 0, compare_at_price=v.compare_at_price,
        ) for v in rows)
        display = self._display(product, from_price=rows[0].price if rows else None,
                                in_stock=any(v.available for v in variants),
                                on_sale=any(v.compare_at_price is not None for v in variants),
                                compare_at_price=rows[0].compare_at_price if rows else None)
        return ProductDetail(display, variants)


def get_catalog() -> CatalogProvider:
    return LocalCatalog()
