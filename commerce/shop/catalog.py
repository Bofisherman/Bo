"""Storefront read-model boundary, independent of Django models in templates.

Local catalog is the only configured provider. A future Shopify implementation
must return these display records and use its own purchase/cart/account flows.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from django.db.models import Exists, Min, OuterRef, Q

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


@dataclass(frozen=True)
class VariantDisplay:
    reference: str
    sku: str
    colour: str
    size: str
    price: Decimal
    available: bool


@dataclass(frozen=True)
class ProductDetail:
    product: ProductDisplay
    variants: tuple[VariantDisplay, ...]


class CatalogProvider(Protocol):
    categories: tuple[tuple[str, str], ...]

    def list_products(self, *, category: str = "", query: str = "",
                      sort: str = "new", limit: int | None = None) -> list[ProductDisplay]: ...

    def detail(self, slug: str) -> ProductDetail | None: ...


SORT_ORDERS = {
    "new": ("-created", "pk"),
    "price-asc": ("from_price", "pk"),
    "price-desc": ("-from_price", "pk"),
}


class LocalCatalog:
    categories = tuple(Product.Category.choices)

    @staticmethod
    def _display(product, *, from_price, in_stock):
        return ProductDisplay(
            slug=product.slug, name=product.name, category=product.category,
            category_label=product.get_category_display(),
            description=product.description,
            image_url=product.photo.url if product.photo else product.image_url,
            illustration=product.illustration, from_price=from_price, in_stock=in_stock,
        )

    def list_products(self, *, category="", query="", sort="new", limit=None):
        products = Product.objects.filter(active=True, variants__active=True).annotate(
            from_price=Min("variants__price", filter=Q(variants__active=True)),
            in_stock=Exists(Variant.objects.filter(
                product_id=OuterRef("pk"), active=True, stock__gt=0)),
        )
        if category in dict(self.categories):
            products = products.filter(category=category)
        if query:
            products = products.filter(Q(name__icontains=query) | Q(description__icontains=query))
        products = products.order_by(*SORT_ORDERS.get(sort, SORT_ORDERS["new"]))
        if limit is not None:
            products = products[:limit]
        return [self._display(p, from_price=p.from_price, in_stock=p.in_stock) for p in products]

    def detail(self, slug):
        product = Product.objects.filter(slug=slug, active=True).first()
        if product is None:
            return None
        rows = list(product.variants.filter(active=True).order_by("price", "sku"))
        variants = tuple(VariantDisplay(
            reference=str(v.pk), sku=v.sku, colour=v.colour, size=v.size,
            price=v.price, available=v.stock > 0,
        ) for v in rows)
        display = self._display(product, from_price=rows[0].price if rows else None,
                                in_stock=any(v.available for v in variants))
        return ProductDetail(display, variants)


def get_catalog() -> CatalogProvider:
    return LocalCatalog()
